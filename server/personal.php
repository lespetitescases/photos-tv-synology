<?php
/*
 * « Espace personnel » : chacun voit ses propres photos avec son compte Synology.
 * Chargé par api.php ; ouvert directement, ce fichier ne fait rien.
 *
 * - HTTPS obligatoire. L'identifiant, le mot de passe et le code servent une fois et ne sont écrits nulle part.
 * - Le NAS garde seulement le jeton donné par DSM, chiffré avec une clé qui n'existe que dans le cookie de la TV.
 * - Un compte administrateur est accepté, et DSM donne alors tous ses droits au jeton : la protection
 *   vient des deux listes fermées ci-dessous. La TV ne choisit jamais la fonction appelée.
 * - Les écritures (description et mots-clés) n'existent qu'avec 'personal_edit' => true dans config.php : voir edit.php.
 * - Aucune photo, liste ni carte n'est écrite dans le cache.
 */
declare(strict_types=1);

const PERSONAL_READ_ONLY = [
    'SYNO.API.Info' => ['query'],
    'SYNO.API.Auth' => ['login', 'logout'],
    'SYNO.Foto.UserInfo' => ['me'],
    'SYNO.Foto.Browse.Folder' => ['get', 'list'],
    'SYNO.Foto.Browse.Item' => ['count', 'list', 'list_with_filter', 'get'],
    'SYNO.Foto.Browse.Timeline' => ['get'],
    'SYNO.Foto.Thumbnail' => ['get'],
    'SYNO.Foto.Browse.GeneralTag' => ['list'],
    'SYNO.Foto.Download' => ['download'],
];
// Seules écritures, chacune avec ses champs exacts. Jamais « FotoTeam » : l'espace partagé a ses propres règles.
const PERSONAL_WRITE = [
    'description' => ['SYNO.Foto.Browse.Item', 'set', 2, ['id', 'description']],
    'create_tag' => ['SYNO.Foto.Browse.GeneralTag', 'create', 1, ['name']],
    'add_tag' => ['SYNO.Foto.Browse.Item', 'add_tag', 1, ['id', 'tag']],
    'remove_tag' => ['SYNO.Foto.Browse.Item', 'remove_tag', 1, ['id', 'tag']],
];
// « __Host- » : le navigateur refuse ce cookie s'il ne vient pas de cette adresse, en HTTPS.
const PERSONAL_COOKIE = '__Host-photos_perso';
const PERSONAL_IDLE = 600;    // sans action (secondes)
const PERSONAL_TOTAL = 7200;  // dans tous les cas
const PERSONAL_SECONDS = 10.0; // durée totale d'une demande de la TV
// Longue suite de vidéos : au-delà, rendre la main ; la TV poursuit avec une nouvelle demande.
const PERSONAL_STEP_SECONDS = 4.0;
const PERSONAL_ATTEMPTS = 3;  // refus avant l'attente, pour tous les appareils ensemble
const PERSONAL_WAIT = 600;
const PERSONAL_BODY_MAX = 4096;
const PERSONAL_IMAGE_MAX = 16 * 1024 * 1024;
const PERSONAL_FILE_MAX = 40 * 1024 * 1024; // fichier d'origine contrôlé en mémoire
const PERSONAL_SIZES = [480 => 'm', 1920 => 'xl']; // largeur demandée par la TV => taille de Synology Photos
const PERSONAL_GUARD = "<?php exit; ?>\n"; // Nginx ignore .htaccess : ouvert, le fichier ne montre rien

/** Refus ou panne à montrer sur la TV. Le message ne contient jamais ce qui a été saisi. */
final class PersonalError extends RuntimeException
{
    public function __construct(public readonly string $reason, string $message, public readonly int $status = 502)
    {
        parent::__construct($message);
    }
}

/* ---------------- Synology Photos ---------------- */

/** Une demande de la TV. Jamais de reconnexion automatique : le mot de passe n'existe plus. */
final class PersonalPhotos
{
    private float $end;
    private ?CurlHandle $curl = null;

    /** @param array{base: string, json: bool, sid: string} $access */
    public function __construct(private array $config, public array $access = ['base' => '', 'json' => false, 'sid' => ''])
    {
        if (!function_exists('curl_init')) {
            throw new PersonalError('curl_missing', 'Extension PHP « curl » inactive sur le NAS : cochez-la dans Web Station.', 500);
        }
        $this->end = microtime(true) + PERSONAL_SECONDS;
    }

    public function login(#[SensitiveParameter] string $account, #[SensitiveParameter] string $password, #[SensitiveParameter] string $otp): void
    {
        $params = ['account' => $account, 'passwd' => $password, 'format' => 'sid', 'session' => 'webui'] + ($otp === '' ? [] : ['otp_code' => $otp]);
        $answer = $this->call('SYNO.API.Auth', 'login', $params, 6);
        if ($answer['code'] !== 0) {
            throw self::refusal($answer['code'], $answer['errors']);
        }
        $sid = $answer['data']['sid'] ?? null;
        if (!is_string($sid) || !preg_match('/^[A-Za-z0-9._~+\/=-]{1,512}$/D', $sid)) {
            throw new PersonalError('login_unexpected', 'Connexion à DSM impossible (session illisible).');
        }
        $this->access['sid'] = $sid;
    }

    /**
     * Vérifie que l'espace personnel est accessible.
     * @return array{root: int, user: ?int} numéros de son premier dossier et de son propriétaire
     */
    public function space(): array
    {
        $me = $this->read('SYNO.Foto.UserInfo', 'me', [], 1);
        if (($me['enabled'] ?? true) === false) {
            throw self::spaceOff();
        }
        $id = $this->read('SYNO.Foto.Browse.Folder', 'get', [])['folder']['id'] ?? null;
        if (!is_int($id)) {
            throw self::unexpected();
        }
        return ['root' => $id, 'user' => is_int($me['id'] ?? null) ? $me['id'] : null];
    }

    /** Ferme la session dans DSM ; une panne n'empêche pas de l'oublier ici. */
    public function logout(): void
    {
        if ($this->access['sid'] === '') {
            return;
        }
        $this->end = microtime(true) + 3;
        try {
            $this->call('SYNO.API.Auth', 'logout', ['session' => 'webui'], 6);
        } catch (PersonalError) {
            // DSM la fermera après son propre délai d'inactivité.
        }
        $this->access['sid'] = '';
    }

    public function read(string $api, string $method, array $params, int $version = 2): array
    {
        $answer = $this->call($api, $method, $params, $version);
        return match ($answer['code']) {
            0 => $answer['data'],
            default => throw self::readError($answer['code']),
        };
    }

    /** @return array{string, string} type et contenu de l'image */
    public function image(int $unit, string $key, string $size): array
    {
        [$status, $text] = $this->post('SYNO.Foto.Thumbnail', 'get', ['id' => $unit, 'cache_key' => $key, 'type' => 'unit', 'size' => $size], 2);
        $json = str_starts_with($text, '{') ? json_decode($text, true) : null;
        if (is_array($json)) {
            throw self::readError((int)($json['error']['code'] ?? 0));
        }
        if ($status === 0) {
            throw self::down();
        }
        if ($status === 404) {
            throw self::notFound();
        }
        $type = $status === 200 ? (@getimagesizefromstring($text)['mime'] ?? '') : '';
        if (!in_array($type, ['image/jpeg', 'image/png', 'image/webp'], true)) {
            throw self::unexpected();
        }
        return [$type, $text];
    }

    /* ---- Modifier une photo : mêmes étapes que dans l'espace partagé, voir edit.php ---- */

    /** Étape d'une modification : son propre délai. */
    public function step(float $seconds): void
    {
        $this->end = microtime(true) + $seconds;
    }

    /** Une seule photo à la fois, jamais renvoyée. @return array{code: int, data: array} code 0 : réussite */
    public function write(string $what, array $params): array
    {
        [$api, $method, $version] = allowedWrite(PERSONAL_WRITE, $what, $params);
        $answer = $this->call($api, $method, $params, $version, true);
        if (in_array($answer['code'], [106, 107, 119], true)) {
            throw self::readError($answer['code']);
        }
        return $answer;
    }

    public function item(int $id): ?array
    {
        $item = personalList($this->read('SYNO.Foto.Browse.Item', 'get', ['id' => [$id], 'additional' => ['thumbnail', 'description', 'tag']], 1))[0] ?? null;
        return ($item['id'] ?? null) === $id ? $item : null;
    }

    /** @return list<string> mots-clés de cet espace */
    public function tags(): array
    {
        $names = [];
        for ($offset = 0; $offset < 5000; $offset += 500) {
            $list = personalList($this->read('SYNO.Foto.Browse.GeneralTag', 'list', ['offset' => $offset, 'limit' => 500], 1));
            array_push($names, ...array_filter(array_map(metaText(...), array_column($list, 'name')), static fn(string $name): bool => $name !== ''));
            if (count($list) < 500) {
                break;
            }
        }
        return $names;
    }

    /** Fichier d'origine, ou son début seulement, lu par Synology Photos. Null s'il ne le donne pas ou s'il est trop gros. */
    public function original(array $item, int $bytes = 0): ?string
    {
        $thumb = $item['additional']['thumbnail'] ?? null;
        if (!is_int($thumb['unit_id'] ?? null) || !is_string($thumb['cache_key'] ?? null)) {
            return null;
        }
        [$status, $text] = $this->post('SYNO.Foto.Download', 'download', ['unit_id' => [$thumb['unit_id']], 'cache_key' => $thumb['cache_key']], 1, false, $bytes);
        $json = str_starts_with($text, '{') ? json_decode($text, true) : null;
        if (is_array($json)) {
            throw self::readError((int)($json['error']['code'] ?? 0));
        }
        return in_array($status, [200, 206], true) && $text !== '' ? $text : null;
    }

    /** DSM peut renvoyer vers HTTPS : seules ces deux adresses fixes sont essayées, avant d'envoyer le mot de passe. */
    public function findDsm(): void
    {
        $port = fn(string $name, int $default): int => filter_var($this->config[$name] ?? $default, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1, 'max_range' => 65535]]) ?: $default;
        foreach (['http://127.0.0.1:' . $port('synology_port', 5000), 'https://127.0.0.1:' . $port('synology_https_port', 5001)] as $base) {
            $this->access['base'] = $base;
            [$status, $text] = $this->post('SYNO.API.Info', 'query', ['query' => 'SYNO.API.Auth'], 1);
            if ($status !== 0 && ($status < 300 || $status >= 400)) {
                break;
            }
        }
        $json = json_decode($text, true);
        if (($json['success'] ?? null) !== true) {
            throw self::down();
        }
        $this->access['json'] = ($json['data']['SYNO.API.Auth']['requestFormat'] ?? '') === 'JSON';
    }

    /** @return array{code: int, data: array, errors: array} code 0 : réussite */
    private function call(string $api, string $method, #[SensitiveParameter] array $params, int $version, bool $write = false): array
    {
        [$status, $text] = $this->post($api, $method, $params, $version, $write);
        $json = json_decode($text, true);
        if ($status === 0 || !is_array($json) || !is_bool($json['success'] ?? null)) {
            throw self::down();
        }
        $list = static fn(mixed $value): array => is_array($value) ? $value : [];
        return ['code' => $json['success'] ? 0 : ((int)($json['error']['code'] ?? 0) ?: 100),
            'data' => $list($json['data'] ?? null), 'errors' => $list($json['error']['errors'] ?? null)];
    }

    /** @return array{int, string} code HTTP (0 : pas de réponse) et contenu */
    private function post(string $api, string $method, #[SensitiveParameter] array $params, int $version, bool $write = false, int $bytes = 0): array
    {
        $allowed = $write ? in_array([$api, $method, $version], array_map(static fn(array $one): array => array_slice($one, 0, 3), PERSONAL_WRITE), true)
            : in_array($method, PERSONAL_READ_ONLY[$api] ?? [], true);
        if (!$allowed) {
            throw new LogicException('fonction non autorisée');
        }
        $left = $this->end - microtime(true);
        if ($left < 0.05) {
            throw self::down();
        }
        if ($this->access['json'] || !str_starts_with($api, 'SYNO.API.')) {
            $params = array_map(static fn(mixed $value): string => (string)json_encode($value, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES), $params);
        }
        $headers = ['Content-Type: application/x-www-form-urlencoded', 'Expect:'];
        if ($this->access['sid'] !== '') {
            $headers[] = 'Cookie: id=' . $this->access['sid'];
        }
        if ($bytes > 0) {
            $headers[] = 'Range: bytes=0-' . ($bytes - 1);
        }
        $max = $api === 'SYNO.Foto.Download' ? PERSONAL_FILE_MAX : PERSONAL_IMAGE_MAX;
        $text = '';
        $this->curl ??= curl_init();
        curl_setopt_array($this->curl, [
            CURLOPT_URL => $this->access['base'] . '/webapi/entry.cgi',
            CURLOPT_POST => true,
            CURLOPT_POSTFIELDS => http_build_query(['api' => $api, 'method' => $method, 'version' => $version] + $params),
            CURLOPT_HTTPHEADER => $headers,
            CURLOPT_WRITEFUNCTION => static function (CurlHandle $curl, string $part) use (&$text, $max): int {
                $text .= $part;
                return strlen($text) > $max ? 0 : strlen($part); // 0 : arrêt
            },
            CURLOPT_FRESH_CONNECT => $write, // sur une connexion déjà fermée par DSM, curl renverrait la demande de lui-même
            CURLOPT_FOLLOWLOCATION => false,
            CURLOPT_PROXY => '',
            CURLOPT_CONNECTTIMEOUT_MS => 2000,
            CURLOPT_TIMEOUT_MS => (int)($left * 1000),
            // Certificat émis pour le nom du NAS. L'adresse est toujours 127.0.0.1 : rien ne sort du NAS.
            CURLOPT_SSL_VERIFYPEER => false,
            CURLOPT_SSL_VERIFYHOST => 0,
        ]);
        return curl_exec($this->curl) === false ? [0, ''] : [(int)curl_getinfo($this->curl, CURLINFO_RESPONSE_CODE), $text];
    }

    private static function readError(int $code): PersonalError
    {
        return match ($code) {
            105, 160 => new PersonalError('photos_denied', 'Ce compte n’a pas le droit d’utiliser Synology Photos : autorisez cette application pour lui dans DSM.', 422),
            106, 107, 119 => personalClosed('DSM a fermé votre session. Connectez-vous de nouveau.'),
            642 => self::notFound(),
            801, 803 => self::spaceOff(),
            default => self::unexpected($code),
        };
    }

    private static function refusal(int $code, array $errors): PersonalError
    {
        $types = array_column(array_filter(is_array($errors['types'] ?? null) ? $errors['types'] : [], 'is_array'), 'type');
        $code = $code === 403 && $types !== [] && !in_array('otp', $types, true) ? 406 : $code;
        [$reason, $message] = match ($code) {
            400 => ['login_refused', 'Identifiant ou mot de passe refusé par DSM.'],
            401 => ['login_disabled', 'Ce compte est désactivé dans DSM.'],
            402 => ['login_denied', 'DSM refuse la connexion à ce compte : vérifiez ses applications autorisées.'],
            403 => ['otp_needed', 'Ce compte demande un code à 6 chiffres : recommencez en remplissant aussi cette case.'],
            404 => ['otp_refused', 'Code à 6 chiffres refusé. Attendez le code suivant, puis recommencez.'],
            406 => ['login_method', 'Ce compte doit se connecter avec un code à 6 chiffres, à régler d’abord dans DSM. La validation sur téléphone et la clé de sécurité ne sont pas prévues ici.'],
            407 => ['login_blocked', 'DSM a bloqué les connexions de l’application : voyez la liste de blocage dans Sécurité.'],
            408, 409, 410 => ['login_expired', 'Le mot de passe de ce compte a expiré : changez-le dans DSM.'],
            default => ['login_unexpected', "Connexion à DSM impossible (code $code)."],
        };
        return new PersonalError($reason, $message, 422);
    }

    private static function down(): PersonalError
    {
        return new PersonalError('down', 'Synology Photos ne répond pas, ou pas assez vite. Réessayez dans une minute.');
    }

    private static function spaceOff(): PersonalError
    {
        return new PersonalError('space_off', 'L’espace personnel n’est pas activé pour ce compte dans Synology Photos.', 422);
    }

    public static function notFound(): PersonalError
    {
        return new PersonalError('not_found', 'Cette photo ou ce dossier n’existe plus dans Synology Photos.', 404);
    }

    public static function unexpected(int $code = 0): PersonalError
    {
        return new PersonalError('unexpected', 'Réponse inattendue de Synology Photos' . ($code ? " (code $code)" : '') . ', peut-être après une mise à jour.');
    }
}

/* ---------------- Session ---------------- */

function personalClosed(string $message = 'Votre espace personnel est fermé. Connectez-vous de nouveau.'): PersonalError
{
    return new PersonalError('personal_closed', $message, 401);
}

/**
 * Une seule session à la fois. Le fichier contient l'heure limite, lisible mais protégée contre une
 * modification, puis le jeton de DSM et les heures, chiffrés (AES-256-GCM).
 */
final class PersonalStore
{
    private string $file;

    public function __construct(private string $cacheDir)
    {
        $this->file = $cacheDir . '/personal-session.php';
    }

    public static function available(): bool
    {
        return function_exists('openssl_encrypt') && in_array('aes-256-gcm', openssl_get_cipher_methods(), true);
    }

    /** Clé du cookie, ou '' s'il est absent ou mal formé. */
    public static function key(): string
    {
        $cookie = $_COOKIE[PERSONAL_COOKIE] ?? '';
        return is_string($cookie) && preg_match('/^[0-9a-f]{64}$/D', $cookie) ? (string)hex2bin($cookie) : '';
    }

    public static function sendCookie(#[SensitiveParameter] string $key): void
    {
        setcookie(PERSONAL_COOKIE, $key === '' ? '' : bin2hex($key), ['expires' => $key === '' ? 1 : 0, 'path' => '/', 'secure' => true, 'httponly' => true, 'samesite' => 'Strict']);
    }

    /** Session ouverte par cette clé, même si son délai est dépassé, ou null. */
    public function load(#[SensitiveParameter] string $key): ?array
    {
        $text = $key === '' ? false : @file_get_contents($this->file);
        if (!is_string($text) || !preg_match('/^(\d{1,12}) (\S+)$/D', substr($text, strlen(PERSONAL_GUARD)), $m)) {
            return null;
        }
        $sealed = (string)base64_decode($m[2], true);
        if (strlen($sealed) < 29) {
            return null;
        }
        $plain = openssl_decrypt(substr($sealed, 28), 'aes-256-gcm', $key, OPENSSL_RAW_DATA, substr($sealed, 0, 12), substr($sealed, 12, 16), $m[1]);
        $data = is_string($plain) ? json_decode($plain, true) : null;
        return is_array($data) ? $data : null;
    }

    public function save(#[SensitiveParameter] string $key, #[SensitiveParameter] array $data): bool
    {
        $limit = (string)min($data['active'] + PERSONAL_IDLE, $data['opened'] + PERSONAL_TOTAL);
        $iv = random_bytes(12);
        $sealed = openssl_encrypt((string)json_encode($data), 'aes-256-gcm', $key, OPENSSL_RAW_DATA, $iv, $tag, $limit);
        if (!is_string($sealed)) {
            return false;
        }
        $tmp = $this->file . '.' . getmypid() . '.tmp.php';
        $text = PERSONAL_GUARD . $limit . ' ' . base64_encode($iv . $tag . $sealed);
        if (@file_put_contents($tmp, $text) === strlen($text) && @rename($tmp, $this->file)) {
            return true;
        }
        @unlink($tmp);
        return false;
    }

    public function delete(): void
    {
        @unlink($this->file);
    }

    /** Verrou court, jamais tenu pendant une demande à DSM. */
    public function locked(callable $work): mixed
    {
        $lock = @fopen($this->cacheDir . '/personal-session.lock', 'c');
        if ($lock === false || !flock($lock, LOCK_EX)) {
            throw personalCacheError();
        }
        try {
            return $work();
        } finally {
            fclose($lock);
        }
    }

    /** Secondes restantes avant la fermeture : sans action, et dans tous les cas. Négatif si l'horloge a reculé. */
    public static function left(array $data): array
    {
        $now = time();
        return $now < $data['active'] - 5 ? ['idle_left' => -1, 'total_left' => -1]
            : ['idle_left' => $data['active'] + PERSONAL_IDLE - $now, 'total_left' => $data['opened'] + PERSONAL_TOTAL - $now];
    }

    /** Délai dépassé ? L'heure limite se lit sans la clé. */
    public function expired(): bool
    {
        $limit = (int)substr((string)@file_get_contents($this->file), strlen(PERSONAL_GUARD), 12);
        return $limit <= time() || $limit - PERSONAL_IDLE > time() + 5;
    }

    /** Session d'une TV débranchée, dont la clé est perdue, et écritures interrompues. */
    public function purge(): void
    {
        $this->locked(function (): void {
            if ($this->expired()) {
                array_map('unlink', glob($this->file . '*') ?: []);
            }
        });
    }
}

function personalCacheError(): PersonalError
{
    return new PersonalError('cache_not_writable', 'Dossier cache non inscriptible : donnez au groupe http les droits d’écriture.', 500);
}

/** Ferme la session de cette TV : d'abord ici, puis dans DSM. Rend faux si sa clé n'en ouvrait aucune. */
function closePersonal(array $config, PersonalStore $store): bool
{
    $key = PersonalStore::key();
    if ($key === '') {
        return false;
    }
    ignore_user_abort(true);
    $data = $store->locked(static function () use ($store, $key): ?array {
        $data = $store->load($key);
        if ($data !== null) {
            $store->delete();
        }
        return $data;
    });
    if ($data === null) {
        return false; // le cookie reste : une connexion plus récente a pu le remplacer entre-temps
    }
    PersonalStore::sendCookie('');
    (new PersonalPhotos($config, $data['access']))->logout();
    return true;
}

/** Fermeture demandée par la TV : son cookie n'a plus d'utilité. */
function quitPersonal(array $config, PersonalStore $store): void
{
    if (!closePersonal($config, $store) && PersonalStore::key() !== '') {
        PersonalStore::sendCookie('');
    }
}

/** À l'ouverture d'un dossier partagé, qui ne doit jamais en être empêchée. */
function tidyPersonal(array $config, PersonalStore $store): void
{
    try {
        if ($store->expired() && !closePersonal($config, $store)) {
            $store->purge();
        }
    } catch (PersonalError) {
        // Nouvel essai à la prochaine liste ; la session est refusée de toute façon.
    }
}

/** Session ouverte et dans ses délais, sinon elle est fermée. */
function openPersonal(array $config, PersonalStore $store): array
{
    $data = $store->load(PersonalStore::key());
    if ($data !== null && min(PersonalStore::left($data)) > 0) {
        return $data;
    }
    closePersonal($config, $store);
    throw personalClosed();
}

/** Seule une action sur la télécommande ou un diaporama en marche prolonge la session. */
function prolongPersonal(array $config, PersonalStore $store): array
{
    openPersonal($config, $store);
    return $store->locked(static function () use ($store): array {
        $key = PersonalStore::key();
        $data = $store->load($key); // relue : elle a pu être fermée entre-temps
        if ($data === null) {
            throw personalClosed();
        }
        if ($data['active'] < time() - 30) {
            $data['active'] = time();
            if (!$store->save($key, $data)) {
                throw personalCacheError();
            }
        }
        return $data;
    });
}

/* ---------------- Connexion ---------------- */

/**
 * Une connexion à la fois, comptée AVANT l'appel à DSM : des essais simultanés ne dépassent pas la limite.
 * L'attente ne concerne que l'espace personnel, pas « Explorer ».
 */
function loginPersonal(array $config, PersonalStore $store, string $cacheDir): array
{
    [$account, $password, $otp] = personalCredentials();
    if (!PersonalStore::available()) {
        throw new PersonalError('openssl_missing', 'Extension PHP « openssl » inactive sur le NAS : cochez-la dans Web Station.', 500);
    }
    $handle = @fopen($cacheDir . '/personal-attempts.php', 'c+');
    for ($start = microtime(true); $handle !== false && !flock($handle, LOCK_EX | LOCK_NB); usleep(50000)) {
        if (microtime(true) - $start > PERSONAL_SECONDS) {
            throw new PersonalError('busy', 'Une autre connexion est en cours. Réessayez dans quelques secondes.', 503);
        }
    }
    $write = static function (int $count, int $until) use ($handle): bool {
        $text = PERSONAL_GUARD . json_encode(['count' => $count, 'until' => $until]);
        return ftruncate($handle, 0) && rewind($handle) && fwrite($handle, $text) === strlen($text) && fflush($handle);
    };
    $known = $handle === false ? null : json_decode(substr((string)stream_get_contents($handle), strlen(PERSONAL_GUARD)), true);
    [$count, $until] = [(int)($known['count'] ?? 0), (int)($known['until'] ?? 0)];
    // Une date trop lointaine (horloge du NAS changée) ne compte pas.
    if ($until > time() && $until <= time() + PERSONAL_WAIT) {
        $minutes = (int)ceil(($until - time()) / 60);
        throw new PersonalError('too_many_attempts', "Trop d’essais refusés. Réessayez dans $minutes minute" . ($minutes > 1 ? 's' : '') . '.', 429);
    }
    ignore_user_abort(true);
    $photos = new PersonalPhotos($config);
    $photos->findDsm(); // DSM arrêté : rien n'est envoyé, l'essai ne compte pas
    $last = $count + 1 >= PERSONAL_ATTEMPTS;
    if ($handle === false || !$write($last ? 0 : $count + 1, $last ? time() + PERSONAL_WAIT : 0)) {
        throw personalCacheError();
    }
    try {
        $photos->login($account, $password, $otp);
    } catch (PersonalError $error) {
        if ($error->reason === 'otp_needed') {
            $write($count, 0); // code oublié : ni un refus, ni une réussite
        }
        throw $error;
    }
    $write(0, 0);
    try {
        $data = ['access' => $photos->access] + $photos->space() + ['opened' => time(), 'active' => time()];
        closePersonal($config, $store); // session précédente de cette TV
        $key = random_bytes(32);
        if (!$store->locked(static fn(): bool => $store->save($key, $data))) {
            throw personalCacheError();
        }
    } catch (Throwable $error) {
        $photos->logout();
        throw $error;
    }
    PersonalStore::sendCookie($key);
    return $data;
}

/** @return array{string, string, string} identifiant, mot de passe et code, lus dans le corps de la demande */
function personalCredentials(): array
{
    $body = (string)file_get_contents('php://input', false, null, 0, PERSONAL_BODY_MAX + 1);
    $sent = strlen($body) > PERSONAL_BODY_MAX ? null : json_decode($body, true);
    $valid = static fn(mixed $text, int $max): bool => is_string($text) && strlen($text) <= $max && preg_match('/^\P{Cc}+$/uD', $text) === 1;
    $account = is_string($sent['account'] ?? null) ? trim($sent['account']) : '';
    $password = $sent['password'] ?? null;
    $otp = $sent['otp'] ?? '';
    if (!$valid($account, 256) || !$valid($password, 1024) || !is_string($otp) || !preg_match('/^(?:\d{6})?$/D', $otp)) {
        throw new PersonalError('bad_request', 'Saisie incomplète : identifiant, mot de passe, et code de 6 chiffres si votre compte en demande un.', 400);
    }
    return [$account, $password, $otp];
}

/* ---------------- Demandes de la TV ---------------- */

/** @param bool $authenticated code PIN saisi */
function handlePersonal(array $config, bool $authenticated, string $cacheDir, string $secret): void
{
    ini_set('zend.exception_ignore_args', '1');
    try {
        $view = is_string($_GET['view'] ?? null) ? $_GET['view'] : '';
        checkPersonalRequest($config, $authenticated, in_array($view, ['login', 'close', 'alive', 'edit', 'save'], true));
        $store = new PersonalStore($cacheDir);
        if ($view === 'close') {
            quitPersonal($config, $store);
            jsonOut(['open' => false]);
        }
        if ($view === 'login' || $view === 'alive') {
            jsonOut(personalState($config, $view === 'login' ? loginPersonal($config, $store, $cacheDir) : prolongPersonal($config, $store)));
        }
        if ($view === 'status') {
            try {
                jsonOut(personalState($config, openPersonal($config, $store)));
            } catch (PersonalError) {
                jsonOut(['open' => false]);
            }
        }
        $session = openPersonal($config, $store);
        $photos = new PersonalPhotos($config, $session['access']);
        $answer = match ($view) {
            'folders' => personalFolders($photos, personalNumber('id') ?? $session['root']),
            'months' => ['years' => personalMonths($photos)],
            'photos' => personalPage($photos, mapSettings($config), $cacheDir),
            'image' => personalImage($photos),
            'map' => personalMap($photos, mapSettings($config), $cacheDir, $secret),
            default => personalEditable($config) ? handlePersonalEdit($view, $photos, $session, $cacheDir) : null,
        };
    } catch (EditError $error) {
        jsonOut(['error' => $error->reason, 'message' => $error->getMessage()] + $error->more, $error->status);
    } catch (PersonalError $error) {
        if ($error->reason === 'personal_closed' && isset($session)) { // fermée par DSM
            try {
                closePersonal($config, $store);
            } catch (PersonalError) {
                // La réponse ci-dessous suffit à la TV.
            }
        }
        jsonOut(['error' => $error->reason, 'message' => $error->getMessage()], $error->status);
    }
    if ($answer === null) {
        jsonOut(['error' => 'unknown_view'], 404);
    }
    jsonOut($answer);
}

/** Avant de lire quoi que ce soit : HTTPS, code PIN, méthode, puis origine de la demande. */
function checkPersonalRequest(array $config, bool $authenticated, bool $writes): void
{
    // Renseigné par le serveur web. Les en-têtes X-Forwarded-… viennent du navigateur : ils ne comptent pas.
    if (!in_array(strtolower((string)($_SERVER['HTTPS'] ?? '')), ['on', '1'], true)) {
        throw new PersonalError('https_required', 'L’espace personnel demande une adresse en https:// (voir le guide HTTPS).', 403);
    }
    if (!personalEnabled($config)) {
        throw new PersonalError('personal_disabled', 'L’espace personnel est désactivé dans config.php.', 404);
    }
    requireAuth($authenticated);
    if ($writes && ($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
        throw new PersonalError('method_not_allowed', 'Demande refusée.', 405);
    }
    $site = $_SERVER['HTTP_SEC_FETCH_SITE'] ?? 'same-origin';
    if ($site !== 'same-origin' || ($writes && ($_SERVER['HTTP_ORIGIN'] ?? '') !== 'https://' . ($_SERVER['HTTP_HOST'] ?? ''))) {
        throw new PersonalError('other_site', 'Demande refusée : elle ne vient pas de l’application.', 403);
    }
}

function personalState(array $config, array $session): array
{
    return ['open' => true, 'root' => $session['root']] + (personalEditable($config) ? ['editable' => true] : []) + PersonalStore::left($session);
}

/** Modifier ses propres photos : seulement si config.php contient 'personal_edit' => true. */
function personalEditable(array $config): bool
{
    return ($config['personal_edit'] ?? false) === true && loadEdit();
}

/** Nombre facultatif de l'adresse ; présent mais invalide, il est refusé. */
function personalNumber(string $name, int $min = 1, int $max = 2147483647): ?int
{
    if (!isset($_GET[$name])) {
        return null;
    }
    $value = filter_var($_GET[$name], FILTER_VALIDATE_INT, ['options' => ['min_range' => $min, 'max_range' => $max]]);
    return $value === false ? throw personalBadValue() : $value;
}

function personalBadValue(): PersonalError
{
    return new PersonalError('bad_request', 'Demande invalide.', 400);
}

function personalList(array $data): array
{
    return is_array($data['list'] ?? null) ? array_values(array_filter($data['list'], 'is_array')) : throw PersonalPhotos::unexpected();
}

/** Sous-dossiers, par 200, avec la photo de couverture choisie par Synology Photos. */
function personalFolders(PersonalPhotos $photos, int $id): array
{
    $offset = personalNumber('offset', 0) ?? 0;
    $limit = personalNumber('limit', 1, 200) ?? 200;
    $list = personalList($photos->read('SYNO.Foto.Browse.Folder', 'list', ['id' => $id, 'offset' => $offset, 'limit' => $limit,
        'sort_by' => 'filename', 'sort_direction' => 'asc', 'additional' => ['thumbnail']]));
    $folders = [];
    foreach ($list as $one) {
        if (is_int($one['id'] ?? null) && is_string($one['name'] ?? null)) {
            $covers = is_array($one['additional']['thumbnail'] ?? null) ? $one['additional']['thumbnail'] : [];
            $name = (string)strrchr('/' . $one['name'], '/'); // « name » est le chemin complet
            $folders[] = ['id' => $one['id'], 'name' => displayName(substr($name, 1)), 'cover' => personalThumb($covers[0] ?? null)];
        }
    }
    return ['folders' => $folders, 'next' => count($list) === $limit ? $offset + $limit : null];
}

/** Ce qui désigne une image chez Synology Photos, ou null si elle n'est pas prête. */
function personalThumb(mixed $thumb): ?array
{
    $ready = is_array($thumb) && is_int($thumb['unit_id'] ?? null) && is_string($thumb['cache_key'] ?? null)
        && preg_match('/^\w{1,64}$/D', $thumb['cache_key']) && ($thumb['xl'] ?? '') === 'ready';
    return $ready ? ['unit' => $thumb['unit_id'], 'key' => $thumb['cache_key']] : null;
}

/**
 * Années et mois qui contiennent des éléments, du plus récent au plus ancien. Synology Photos répète un mois
 * à cheval sur deux groupes, avec son nombre complet : le total de l'espace personnel permet de le savoir.
 */
function personalMonths(PersonalPhotos $photos): array
{
    $sections = $photos->read('SYNO.Foto.Browse.Timeline', 'get', ['timeline_group_unit' => 'month'])['section'] ?? null;
    if (!is_array($sections)) {
        throw PersonalPhotos::unexpected();
    }
    $found = [];
    $sum = 0;
    foreach ($sections as $section) {
        foreach (is_array($section['list'] ?? null) ? $section['list'] : [] as $entry) {
            [$year, $month, $count] = [(int)($entry['year'] ?? 0), (int)($entry['month'] ?? 0), (int)($entry['item_count'] ?? 0)];
            if ($year >= 1800 && $year <= 2200 && $month >= 1 && $month <= 12 && $count > 0) {
                $found[$year][$month][] = $count;
                $sum += $count;
            }
        }
    }
    $repeated = $sum > (int)($photos->read('SYNO.Foto.Browse.Item', 'count', [], 1)['count'] ?? $sum);
    krsort($found);
    $years = [];
    foreach ($found as $year => $months) {
        krsort($months);
        $months = array_map(static fn(array $counts): int => $repeated ? max($counts) : array_sum($counts), $months);
        $years[] = ['year' => $year, 'count' => array_sum($months),
            'months' => array_map(static fn(int $month, int $count): array => ['month' => $month, 'count' => $count], array_keys($months), $months)];
    }
    return $years;
}

/** Photos d'un dossier (par nom), d'un mois ou d'une année (par date), avec leurs informations. Vidéos ignorées. */
function personalPage(PersonalPhotos $photos, array $map, string $cacheDir): array
{
    [$folder, $year, $month] = [personalNumber('folder'), personalNumber('year', 1800, 2200), personalNumber('month', 1, 12)];
    if (($folder === null) === ($year === null) || ($month !== null && $year === null)) {
        throw personalBadValue();
    }
    $offset = personalNumber('offset', 0) ?? 0;
    $limit = personalNumber('limit', 1, 50) ?? 10;
    $batch = max(20, $limit); // ensuite 100 : longues suites de vidéos
    $start = microtime(true);
    // Synology Photos peut refuser toute la demande s'il ne sait pas donner la note : les photos passent avant elle.
    // Refus retenu une journée par la date d'un fichier vide.
    $refused = $cacheDir . '/personal-no-rating';
    clearstatcache(true, $refused);
    $rating = abs(time() - (int)@filemtime($refused)) > 86400;
    $read = static function (int $offset, int $batch, bool $rating) use ($photos, $folder, $year, $month): array {
        $params = ['offset' => $offset, 'limit' => $batch, 'sort_direction' => 'asc',
            'additional' => ['thumbnail', 'resolution', 'description', 'exif', 'gps', 'address', 'tag', ...($rating ? ['rating'] : [])]];
        [$method, $version, $params] = $folder !== null ? ['list', $rating ? 2 : 1, $params + ['folder_id' => $folder, 'sort_by' => 'filename']]
            : ['list_with_filter', 2, $params + ['sort_by' => 'takentime', 'time' => [[
                'start_time' => gmmktime(0, 0, 0, $month ?? 1, 1, $year), 'end_time' => gmmktime(0, 0, 0, $month === null ? 13 : $month + 1, 1, $year) - 1]]]];
        return personalList($photos->read('SYNO.Foto.Browse.Item', $method, $params, $version));
    };
    $found = [];
    do {
        try {
            $list = $read($offset, $batch, $rating);
            // Autre version de la fonction : s'assurer qu'elle ne donne que les photos de ce dossier.
            $right = !$rating || $folder === null || array_filter($list, static fn(array $item): bool => ($item['folder_id'] ?? null) !== $folder) === [];
        } catch (PersonalError $error) {
            if ($error->reason !== 'unexpected' || !$rating) {
                throw $error;
            }
            $right = false;
        }
        if (!$right) {
            $rating = false;
            $list = $read($offset, $batch, false);
            @touch($refused);
        }
        $more = count($list) === $batch;
        $batch = 100;
        foreach ($list as $item) {
            $offset++;
            if (($item['type'] ?? '') !== 'video' && is_int($item['id'] ?? null) && is_string($item['filename'] ?? null)) {
                $found[] = personalPhoto($item, $map) + ['at' => $offset - 1];
                if (count($found) === $limit) {
                    return ['photos' => $found, 'next' => $offset];
                }
            }
        }
    } while ($more && microtime(true) - $start < PERSONAL_STEP_SECONDS);
    return ['photos' => $found, 'next' => $more ? $offset : null];
}

/** Photo telle que l'interface l'attend. Ses informations viennent avec elle : aucune autre demande n'est utile. */
function personalPhoto(array $item, array $map): array
{
    $more = is_array($item['additional'] ?? null) ? $item['additional'] : [];
    $text = static fn(mixed $value): string => is_scalar($value) ? metaText((string)$value) : '';
    $time = is_int($item['time'] ?? null) ? $item['time'] : 0;
    $position = photosPosition($more);
    $description = descriptionText(['ImageDescription' => $text($more['description'] ?? '')], [], pathinfo($item['filename'], PATHINFO_FILENAME));
    $tags = is_array($more['tag'] ?? null) ? array_column(array_filter($more['tag'], 'is_array'), 'name') : [];
    $rows = photosRows($item) + ['Mots-clés' => implode(', ', array_filter(array_map($text, $tags)))];
    $details = [];
    foreach (array_filter($rows, static fn(string $value): bool => $value !== '') as $label => $value) {
        $details[] = ['label' => $label, 'value' => $value];
    }
    $thumb = personalThumb($more['thumbnail'] ?? null);
    return ['id' => $item['id'], 'name' => displayName($item['filename']), 'format' => strtolower(pathinfo($item['filename'], PATHINFO_EXTENSION)),
        'supported' => $thumb !== null, 'thumb' => $thumb,
        'info' => ['taken' => $time === 0 ? null : gmdate('Y-m-d', $time), 'description' => $description, 'details' => $details,
            'map' => $map['enabled'] && $position !== null && mapPixels($position) !== null, 'mapCredit' => $map['credit'], 'exifAvailable' => true]];
}

/** Image préparée par Synology Photos, transmise sans être écrite ici ni gardée par la TV. */
function personalImage(PersonalPhotos $photos): never
{
    $unit = personalNumber('id') ?? throw personalBadValue();
    $size = PERSONAL_SIZES[personalNumber('w', 1, 9999) ?? 480] ?? throw personalBadValue();
    $key = $_GET['key'] ?? null;
    if (!is_string($key) || !preg_match('/^\w{1,64}$/D', $key)) {
        throw personalBadValue();
    }
    [$type, $content] = $photos->image($unit, $key, $size);
    header('Content-Type: ' . $type);
    header('Content-Length: ' . strlen($content));
    header('Cache-Control: no-store');
    header('X-Content-Type-Options: nosniff');
    echo $content;
    exit;
}

/** La TV donne le numéro de la photo ; le NAS lit lui-même sa position, qui ne figure donc dans aucune adresse. */
function personalMap(PersonalPhotos $photos, array $map, string $cacheDir, string $secret): never
{
    $id = personalNumber('id') ?? throw personalBadValue();
    $item = personalList($photos->read('SYNO.Foto.Browse.Item', 'get', ['id' => [$id], 'additional' => ['gps']], 1))[0] ?? throw PersonalPhotos::notFound();
    $position = photosPosition(is_array($item['additional'] ?? null) ? $item['additional'] : []);
    $pixels = $position === null ? null : mapPixels($position);
    if (!$map['enabled'] || $pixels === null || ($item['id'] ?? null) !== $id) {
        throw PersonalPhotos::notFound();
    }
    sendMap($pixels, $cacheDir, $secret, $map, false);
}
