<?php
/*
 * « Explorer » : photos par date, par lieu, par mot-clé, par personne ou par texte, à partir de
 * l'index de Synology Photos.
 * Chargé par api.php après le code PIN ; ouvert directement, ce fichier ne fait rien.
 *
 * L'API de Synology Photos n'est pas documentée par Synology. Elle n'est appelée que sur
 * ce NAS (127.0.0.1). Tout est en lecture, sauf SynologyPhotos::write(), réservée à edit.php.
 */
declare(strict_types=1);

const SYNOLOGY_SEARCH = 'SYNO.FotoTeam.Search.Search';
const SYNOLOGY_PEOPLE = 'SYNO.FotoTeam.Browse.Person';
// Seules fonctions appelables par read(). Aucune n'écrit dans Synology Photos.
const SYNOLOGY_READ_ONLY = [
    'SYNO.API.Info' => ['query'],
    'SYNO.API.Auth' => ['login', 'logout'],
    'SYNO.Foto.UserInfo' => ['me'],
    'SYNO.FotoTeam.Browse.Item' => ['get', 'list', 'list_with_filter'],
    'SYNO.FotoTeam.Browse.Folder' => ['get'],
    'SYNO.FotoTeam.Browse.Timeline' => ['get'],
    'SYNO.FotoTeam.Browse.Geocoding' => ['list'],
    'SYNO.FotoTeam.Browse.GeneralTag' => ['list'],
    SYNOLOGY_PEOPLE => ['list'],
    SYNOLOGY_SEARCH => ['list_item'],
];
// Seules écritures possibles, avec leurs seuls paramètres : ni suppression, ni déplacement, ni renommage.
const SYNOLOGY_WRITE = [
    'description' => ['SYNO.FotoTeam.Browse.Item', 'set', 2, ['id', 'description']],
    'create_tag' => ['SYNO.FotoTeam.Browse.GeneralTag', 'create', 1, ['name']],
    'add_tag' => ['SYNO.FotoTeam.Browse.Item', 'add_tag', 1, ['id', 'tag']],
    'remove_tag' => ['SYNO.FotoTeam.Browse.Item', 'remove_tag', 1, ['id', 'tag']],
];
// Durée totale d'une demande de la TV, reconnexion comprise (secondes).
const SYNOLOGY_SECONDS = 10.0;
// Informations d'une photo : réponse courte, ou rien. Un dépassement ne met pas « Explorer » en pause.
const SYNOLOGY_INFO_SECONDS = 4.0;
const SYNOLOGY_NO_RATING_AGE = 86400;
const SYNOLOGY_INFO = ['description', 'tag', 'exif', 'resolution', 'gps', 'address', 'rating', 'person'];
// Textes et dates d'un dossier : une photo absente de la liste la fait relire après ce délai ; un échec n'est pas réessayé avant le second.
const SYNOLOGY_CAPTIONS_RECHECK = 600;
const SYNOLOGY_CAPTIONS_PAUSE = 60;
// Garde-fou : éléments d'un dossier lus au plus pour y retrouver une photo.
const SYNOLOGY_FIND_MAX = 5000;
// Au-delà, une recherche longue rend la main : la TV la poursuit avec une nouvelle demande.
const SYNOLOGY_STEP_SECONDS = 4.0;
// Après un échec, ne plus essayer pendant ce temps (secondes).
const SYNOLOGY_PAUSE_DOWN = 60;
const SYNOLOGY_PAUSE_REFUSED = 600;
const SYNOLOGY_RESULTS_AGE = 3600;
const SYNOLOGY_FOLDERS_AGE = 86400;
// Dossier peut-être renommé depuis : âge à partir duquel un chemin sans photo est redemandé.
const SYNOLOGY_FOLDER_RECHECK = 600;
const SYNOLOGY_PAGE = 500;
// Garde-fou : photos retenues au plus pour « Ce jour-là ».
const SYNOLOGY_DAY_MAX = 5000;
// Garde-fou : pages lues au plus pour la liste des lieux, des mots-clés ou des personnes.
const SYNOLOGY_LIST_PAGES = 20;
// Lieux, mots-clés et personnes : fonction qui les liste, et paramètre qui en choisit un.
const SYNOLOGY_GROUPS = [
    'place' => ['SYNO.FotoTeam.Browse.Geocoding', 'geocoding_id'],
    'tag' => ['SYNO.FotoTeam.Browse.GeneralTag', 'general_tag_id'],
    'person' => [SYNOLOGY_PEOPLE, 'person_id'],
];
// Numéro et texte qui ne peuvent rien donner : servent à vérifier que Synology Photos en tient compte.
const SYNOLOGY_NO_ID = 2147483647;
const SYNOLOGY_NO_TEXT = 'zzqxwvkj';
// Texte cherché : 80 caractères au plus, même écrits « \uXXXX » dans la demande.
const SEARCH_BODY_MAX = 2048;
const FRENCH_MONTHS = [1 => 'janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];

/** Panne à montrer sur la TV. Le message ne contient jamais ni identifiant, ni mot de passe, ni jeton. */
final class SynologyError extends RuntimeException
{
    public function __construct(public readonly string $reason, string $message)
    {
        parent::__construct($message);
    }
}

/** Fichiers gardés entre deux demandes, illisibles et introuvables par le navigateur. */
final class PrivateCache
{
    // Nginx ignore .htaccess : un fichier .php qui commence par exit ne montre rien.
    private const GUARD = "<?php exit; ?>\n";

    public function __construct(private string $dir, private string $secret)
    {
    }

    public function path(string $key, string $suffix = '.php'): string
    {
        return $this->dir . '/' . hash_hmac('sha256', 'synology|' . $key, $this->secret) . $suffix;
    }

    public function read(string $key, int $maxAge, string $suffix = '.php'): ?array
    {
        $file = $this->path($key, $suffix);
        $age = time() - (int)@filemtime($file);
        $text = $age >= 0 && $age <= $maxAge ? @file_get_contents($file) : false;
        $data = is_string($text) && str_starts_with($text, self::GUARD) ? json_decode(substr($text, strlen(self::GUARD)), true) : null;
        return is_array($data) ? $data : null;
    }

    public function write(string $key, array $data, string $suffix = '.php'): bool
    {
        $file = $this->path($key, $suffix);
        $tmp = $file . '.' . getmypid() . '.tmp.php';
        // JSON_HEX_TAG : un nom de dossier ne peut pas contenir de balise PHP.
        $text = self::GUARD . json_encode($data, JSON_HEX_TAG | JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
        if (@file_put_contents($tmp, $text) === strlen($text) && @rename($tmp, $file)) {
            return true;
        }
        @unlink($tmp);
        return false;
    }
}

/**
 * Identifiant et mot de passe, lus comme du texte dans un fichier hors du site.
 * @return array{string, string}
 */
function synologyAccount(mixed $setting, string $photosReal): array
{
    $path = is_string($setting) ? $setting : '';
    if (!str_starts_with($path, '/') || str_contains($path, '/../') || str_contains($path, "\0")) {
        throw new SynologyError('account_setting', 'Réglage « synology_account » incorrect dans config.php : indiquez le chemin complet du fichier du compte.');
    }
    // Avant toute ouverture : PHP répondrait seulement que le fichier n'existe pas.
    $dir = dirname($path);
    $allowed = array_filter(explode(PATH_SEPARATOR, (string)ini_get('open_basedir')));
    if ($allowed !== [] && !array_filter($allowed, static fn(string $one): bool => str_starts_with($path, rtrim($one, '/') . '/'))) {
        throw new SynologyError('account_basedir', "PHP n’a pas le droit d’ouvrir ce dossier. Dans Web Station, ajoutez à la fin de open_basedir, sans rien enlever : :$dir");
    }
    if (@is_dir($dir) && !@is_executable($dir)) {
        throw new SynologyError('account_unreadable', "Dossier $dir illisible : donnez au groupe http le droit de lecture sur ce dossier partagé.");
    }
    $file = @realpath($path);
    if ($file === false || !is_file($file)) {
        throw new SynologyError('account_missing', basename($path) . " introuvable dans $dir : vérifiez le numéro de volume et le nom exact du fichier.");
    }
    $served = array_filter([realpath(__DIR__), realpath((string)($_SERVER['DOCUMENT_ROOT'] ?? '')) ?: null, $photosReal]);
    foreach ($served as $dir) {
        if (str_starts_with($file, rtrim($dir, '/') . '/')) {
            throw new SynologyError('account_exposed', 'Le fichier du compte doit être dans un dossier privé, hors du dossier de l’application et du dossier photo.');
        }
    }
    if (preg_match('~^/volume\d+/web/~', $file)) {
        throw new SynologyError('account_exposed', 'Le fichier du compte doit être dans un dossier privé, hors du dossier web.');
    }
    $text = @file_get_contents($file, false, null, 0, 4096);
    if ($text === false) {
        throw new SynologyError('account_unreadable', basename($path) . ' illisible : donnez au groupe http le droit de lecture sur ce fichier.');
    }
    $account = parseSynologyAccount($text);
    if ($account === null) {
        throw new SynologyError('account_invalid', 'Fichier du compte mal rempli : il faut une ligne « identifiant=… » et une ligne « mot_de_passe=… ».');
    }
    return $account;
}

/** Le mot de passe est tout ce qui suit le premier « = », espaces compris. */
function parseSynologyAccount(#[SensitiveParameter] string $text): ?array
{
    // Bloc-notes de Windows : UTF-8 avec marque, UTF-16 ou ANSI selon le choix fait à l'enregistrement.
    if (str_starts_with($text, "\xFF\xFE") || str_starts_with($text, "\xFE\xFF")) {
        $text = (string)@iconv('UTF-16', 'UTF-8', $text);
    } elseif (!preg_match('//u', $text)) {
        $text = (string)@iconv('WINDOWS-1252', 'UTF-8', $text);
    }
    $text = preg_replace('/^\x{FEFF}/u', '', $text) ?? '';
    $values = [];
    foreach (preg_split('/\r\n|\r|\n/', $text) ?: [] as $line) {
        [$key, $value] = explode('=', $line, 2) + [1 => null];
        $key = strtolower(trim($key));
        if ($value !== null && ($key === 'identifiant' || $key === 'mot_de_passe')) {
            $values[$key] ??= $value;
        }
    }
    $account = trim($values['identifiant'] ?? '');
    $password = $values['mot_de_passe'] ?? '';
    return $account === '' || trim($password) === '' ? null : [$account, $password];
}

/** Connexion à Synology Photos et session partagée entre les demandes de la TV. */
final class SynologyPhotos
{
    private const SESSION = '.session.php'; // gardé plus longtemps que les résultats par cleanCache()
    public readonly string $stamp; // change avec le fichier du compte ou les ports
    private readonly string $version;
    private readonly float $asked; // début de la demande de la TV : limite des recherches par texte
    private float $start;          // début de l'étape en cours, limite des autres lectures
    private array $session;
    private bool $renewed = false;
    private bool $timedOut = false; // dernière demande : connexion établie, mais réponse trop lente
    private float $seconds = SYNOLOGY_SECONDS;
    private ?CurlHandle $curl = null;
    private ?array $folders = null;
    private bool $foldersChanged = false;

    public function __construct(private array $config, private string $photosReal, private PrivateCache $cache, string $secret)
    {
        $this->asked = $this->start = microtime(true);
        if (!function_exists('curl_init')) {
            throw new SynologyError('curl_missing', 'Extension PHP « curl » inactive sur le NAS : cochez-la dans Web Station.');
        }
        $account = synologyAccount($config['synology_account'] ?? null, $photosReal);
        $ports = [$this->port('synology_port', 5000), $this->port('synology_https_port', 5001)];
        $this->stamp = hash_hmac('sha256', json_encode([$account, $ports]), $secret);
        // Enregistrer de nouveau le fichier, même sans rien y changer, permet un nouvel essai.
        $file = (string)$config['synology_account'];
        $this->version = $this->stamp . '|' . (int)@filemtime($file) . '|' . (int)@filectime($file);
        $this->session = $this->savedSession();
    }

    private function port(string $name, int $default): int
    {
        return filter_var($this->config[$name] ?? $default, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1, 'max_range' => 65535]]) ?: $default;
    }

    public function elapsed(): float
    {
        return microtime(true) - $this->start;
    }

    /** Temps écoulé depuis la demande de la TV, toutes étapes comprises. */
    public function total(): float
    {
        return microtime(true) - $this->asked;
    }

    /** Demande facultative : peu de temps, et une lenteur n'arrête pas les autres écrans. */
    public function beQuick(): void
    {
        $this->seconds = SYNOLOGY_INFO_SECONDS;
    }

    /** Étape d'une modification : son propre délai, et jamais de pause d'« Explorer ». */
    public function step(float $seconds): void
    {
        $this->seconds = min($seconds, SYNOLOGY_SECONDS - 1);
        $this->start = microtime(true);
    }

    /** Le temps de la recherche ne compte pas dans celui des photos à préparer. */
    public function startPhotos(): void
    {
        $this->start = microtime(true);
    }

    /** Résultat gardé en cache pour ce compte. */
    public function cached(string $key, int $maxAge = SYNOLOGY_RESULTS_AGE): ?array
    {
        return $this->cache->read($key . '|' . $this->stamp, $maxAge);
    }

    /** Efface du NAS un résultat trop ancien, sans attendre le nettoyage du cache. */
    public function dropOld(string $key, int $maxAge = SYNOLOGY_RESULTS_AGE): void
    {
        $file = $this->cache->path($key . '|' . $this->stamp);
        $saved = @filemtime($file);
        if ($saved !== false && abs(time() - $saved) > $maxAge) {
            @unlink($file);
        }
    }

    public function forget(string $key): void
    {
        @unlink($this->cache->path($key . '|' . $this->stamp));
    }

    public function keep(string $key, array $data): void
    {
        $this->cache->write($key . '|' . $this->stamp, $data);
    }

    /** Lecture dans Synology Photos ; une seule reconnexion par demande de la TV. */
    public function read(string $api, string $method, array $params, int $version = 2): array
    {
        $answer = $this->ask($api, $method, $params, $version, false);
        if ($answer['code'] !== 0 && $api === SYNOLOGY_PEOPLE) {
            // Les autres écrans d'« Explorer » n'en dépendent pas.
            throw new SynologyError('people_denied', "Synology Photos ne donne pas les personnes à ce compte (code {$answer['code']}) : il lui faut « Accès complet » dans Synology Photos, et la reconnaissance des visages.");
        }
        return match ($answer['code']) {
            0 => $answer['data'],
            105, 160 => throw new SynologyError('photos_denied', 'Le compte n’a pas le droit d’utiliser Synology Photos : autorisez cette application pour lui dans DSM.'),
            801 => throw new SynologyError('space_denied', 'Le compte n’a pas accès à l’espace partagé de Synology Photos.'),
            106, 107, 119 => $this->fail('session_lost', 'Synology Photos ferme la session aussitôt. Réessayez dans une minute.', SYNOLOGY_PAUSE_DOWN),
            default => throw new SynologyError('unexpected', "Réponse inattendue de Synology Photos (code {$answer['code']}), peut-être après une mise à jour."),
        };
    }

    /**
     * Seul endroit qui écrit dans Synology Photos. Rend le code et la réponse : une réussite annoncée ne prouve rien,
     * il faut relire. Une exception « slow », « down » ou « unreadable » ne dit pas non plus si l'écriture a eu lieu.
     * @return array{code: int, data: array}
     */
    public function write(string $what, array $params): array
    {
        [$api, $method, $version] = allowedWrite(SYNOLOGY_WRITE, $what, $params);
        return $this->ask($api, $method, $params, $version, true);
    }

    /** Une session refusée n'a rien fait : dans ce seul cas, la même demande repart une fois. */
    private function ask(string $api, string $method, array $params, int $version, bool $write): array
    {
        $this->checkPause();
        if (($this->session['sid'] ?? '') === '') {
            $this->connect('');
        }
        $encoded = array_map(static fn($value): string => json_encode($value, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | ($write ? JSON_THROW_ON_ERROR : 0)), $params);
        $answer = $this->call($api, $method, $encoded, $version, $write);
        if (in_array($answer['code'], [106, 107, 119], true) && !$this->renewed) {
            $this->connect($this->session['sid']);
            $answer = $this->call($api, $method, $encoded, $version, $write);
        }
        return $answer;
    }

    /* ---- Session ---- */

    private function savedSession(): array
    {
        $saved = $this->cache->read('session', PHP_INT_MAX, self::SESSION) ?? [];
        return ($saved['version'] ?? '') === $this->version ? $saved : [];
    }

    private function saveSession(array $data): void
    {
        $this->session = ['version' => $this->version] + $data;
        if (!$this->cache->write('session', $this->session, self::SESSION)) {
            // Sans trace des refus, chaque demande relancerait une connexion : s'arrêter là.
            throw new SynologyError('cache_not_writable', 'Dossier cache non inscriptible : donnez au groupe http les droits d’écriture.');
        }
    }

    private function checkPause(): void
    {
        if (!isset($this->session['reason'])) {
            return;
        }
        $until = $this->session['until']; // null : jusqu'à la modification du fichier
        // Une date trop lointaine (horloge du NAS changée) ne compte pas.
        if ($until === null || ($until > time() && $until <= time() + SYNOLOGY_PAUSE_REFUSED)) {
            throw new SynologyError((string)$this->session['reason'], (string)$this->session['message']);
        }
    }

    /** Retient l'échec pour les demandes suivantes ; $pause null : jusqu'à la modification du fichier du compte. */
    private function fail(string $reason, string $message, ?int $pause): never
    {
        if ($this->seconds < SYNOLOGY_SECONDS && in_array($reason, ['down', 'unreadable'], true)) {
            throw new SynologyError($reason, $message); // demande facultative : elle n'arrête pas « Explorer »
        }
        // Une panne ne ferme pas la session, sauf pendant la connexion (sans « version ») :
        // on ne sait alors pas encore si le compte est administrateur.
        $sid = $reason === 'down' && isset($this->session['version']) ? ($this->session['sid'] ?? '') : '';
        $this->saveSession(['sid' => $sid, 'base' => $this->session['base'] ?? '', 'reason' => $reason, 'message' => $message,
            'until' => $pause === null ? null : time() + $pause]);
        throw new SynologyError($reason, $message);
    }

    /** Ouvre une session, ou reprend celle qu'une autre demande vient d'ouvrir à la place de $expired. */
    private function connect(string $expired): void
    {
        // Même pour une demande courte : une connexion coupée laisserait une session ouverte dans DSM, puis recommencerait.
        $seconds = $this->seconds;
        $this->seconds = SYNOLOGY_SECONDS;
        $this->reconnect($expired);
        $this->seconds = $seconds;
        if ($seconds < SYNOLOGY_SECONDS) {
            $this->start = microtime(true);
        }
    }

    private function reconnect(string $expired): void
    {
        $this->renewed = true;
        $lock = @fopen($this->cache->path('connexion', '.lock'), 'c');
        while ($lock !== false && !flock($lock, LOCK_EX | LOCK_NB)) {
            if ($this->elapsed() > $this->seconds) {
                throw new SynologyError('down', 'Synology Photos ne répond pas assez vite. Réessayez dans une minute.');
            }
            usleep(50000);
        }
        try {
            $this->session = $this->savedSession();
            $this->checkPause();
            if (($this->session['sid'] ?? '') === '' || $this->session['sid'] === $expired) {
                $this->login();
            }
        } finally {
            if ($lock !== false) {
                fclose($lock);
            }
        }
    }

    private function login(): void
    {
        $this->session = ['base' => ''];
        $this->renewed = true;
        // Choisit HTTP ou HTTPS avant d'envoyer le mot de passe.
        $info = $this->call('SYNO.API.Info', 'query', ['query' => 'SYNO.API.Auth'], 1);
        $json = ($info['data']['SYNO.API.Auth']['requestFormat'] ?? '') === 'JSON';
        $encode = static fn(array $params): array => $json
            ? array_map(static fn(string $value): string => json_encode($value, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES), $params) : $params;
        [$account, $password] = synologyAccount($this->config['synology_account'] ?? null, $this->photosReal);
        // Un nom de session inconnu de DSM est refusé (402) à un compte non administrateur : celui de DSM, puis aucun.
        foreach ([['session' => 'webui'], []] as $name) {
            $answer = $this->call('SYNO.API.Auth', 'login', $encode(['account' => $account, 'passwd' => $password, 'format' => 'sid'] + $name), 6);
            if ($answer['code'] !== 402) {
                break;
            }
        }
        match ($answer['code']) {
            0 => null,
            400 => $this->fail('login_refused', 'Identifiant ou mot de passe refusé par DSM : corrigez le fichier du compte.', null),
            401 => $this->fail('login_disabled', 'Le compte de Synology Photos est désactivé dans DSM.', SYNOLOGY_PAUSE_REFUSED),
            402 => $this->fail('login_denied', 'DSM refuse la connexion à ce compte : vérifiez ses applications autorisées.', SYNOLOGY_PAUSE_REFUSED),
            403, 404, 406 => $this->fail('login_otp', 'DSM demande une double authentification : désactivez-la pour ce compte.', SYNOLOGY_PAUSE_REFUSED),
            407 => $this->fail('login_blocked', 'DSM a bloqué les connexions de l’application : voyez la liste de blocage dans Sécurité.', SYNOLOGY_PAUSE_REFUSED),
            408, 409, 410 => $this->fail('login_expired', 'Le mot de passe du compte a expiré : changez-le dans DSM et dans le fichier du compte.', SYNOLOGY_PAUSE_REFUSED),
            default => $this->fail('login_unexpected', "Connexion à DSM impossible (code {$answer['code']}).", SYNOLOGY_PAUSE_REFUSED),
        };
        $sid = $answer['data']['sid'] ?? null;
        if (!is_string($sid) || !preg_match('/^[A-Za-z0-9._~+\/=-]{1,512}$/D', $sid)) {
            $this->fail('login_unexpected', 'Connexion à DSM impossible (session illisible).', SYNOLOGY_PAUSE_REFUSED);
        }
        $this->session['sid'] = $sid;
        $me = $this->call('SYNO.Foto.UserInfo', 'me', [], 1);
        if (($me['data']['is_admin'] ?? false) === true) {
            $this->call('SYNO.API.Auth', 'logout', $encode($name), 6);
            $this->fail('login_admin', 'Ce compte est administrateur du NAS : choisissez un compte sans ce droit.', null);
        }
        $this->saveSession(['sid' => $sid, 'base' => $this->session['base']]);
    }

    /* ---- Appels ---- */

    /** @return array{code: int, data: array} code 0 : réussite */
    private function call(string $api, string $method, #[SensitiveParameter] array $params, int $version, bool $write = false): array
    {
        $allowed = $write ? in_array([$api, $method, $version], array_map(static fn(array $one): array => array_slice($one, 0, 3), SYNOLOGY_WRITE), true)
            : in_array($method, SYNOLOGY_READ_ONLY[$api] ?? [], true);
        if (!$allowed) {
            throw new LogicException('fonction non autorisée');
        }
        $body = http_build_query(['api' => $api, 'method' => $method, 'version' => $version] + $params);
        $secure = 'https://127.0.0.1:' . $this->port('synology_https_port', 5001);
        if ($api === SYNOLOGY_SEARCH && $this->total() > SYNOLOGY_SECONDS - 0.05) {
            throw self::searchTooLong();
        }
        $base = ($this->session['base'] ?? '') ?: 'http://127.0.0.1:' . $this->port('synology_port', 5000);
        $search = $api === SYNOLOGY_SEARCH;
        $time = $search ? $this->total(...) : $this->elapsed(...);
        [$status, $text] = $this->post($base, $body, $this->seconds - $time(), $write);
        // DSM peut renvoyer vers HTTPS : seule cette adresse fixe est essayée, la redirection n'est pas suivie.
        if ($base !== $secure && ($status === 0 || ($status >= 300 && $status < 400)) && $api === 'SYNO.API.Info'
            && $time() < $this->seconds - 0.05) {
            $base = $secure;
            [$status, $text] = $this->post($base, $body, $this->seconds - $time(), $write);
        }
        if ($status === 0 && $this->timedOut && $search) {
            // Recherche longue, et non panne : ne pas mettre le reste d'« Explorer » en pause.
            throw self::searchTooLong();
        }
        if ($status === 0 && $this->timedOut && $this->seconds < SYNOLOGY_SECONDS) {
            throw self::slow();
        }
        if ($status === 0) {
            $this->fail('down', 'Synology Photos ne répond pas : il est arrêté, trop lent, ou le port de DSM a changé.', SYNOLOGY_PAUSE_DOWN);
        }
        $this->session['base'] = $base;
        $json = json_decode($text, true);
        if (!is_array($json) || !is_bool($json['success'] ?? null)) {
            $this->fail('unreadable', "Réponse illisible de Synology Photos (HTTP $status) : vérifiez qu’il est démarré.", SYNOLOGY_PAUSE_DOWN);
        }
        return ['code' => $json['success'] ? 0 : ((int)($json['error']['code'] ?? 0) ?: 100), 'data' => is_array($json['data'] ?? null) ? $json['data'] : []];
    }

    private static function slow(): SynologyError
    {
        return new SynologyError('slow', 'Synology Photos ne répond pas assez vite. Réessayez dans une minute.');
    }

    private static function searchTooLong(): SynologyError
    {
        return new SynologyError('search_slow', 'Recherche trop longue : arrêtée après 10 secondes. Réessayez, ou tapez un texte plus précis.');
    }

    private function post(string $base, #[SensitiveParameter] string $body, float $left, bool $write): array
    {
        if ($left < 0.05) {
            // Rien n'est envoyé : ce n'est pas une panne de Synology Photos, donc pas de pause.
            throw self::slow();
        }
        $headers = ['Content-Type: application/x-www-form-urlencoded', 'Expect:'];
        if (($this->session['sid'] ?? '') !== '') {
            $headers[] = 'Cookie: id=' . $this->session['sid']; // DSM lit mal certains jetons passés en paramètre
        }
        $this->curl ??= curl_init();
        curl_setopt_array($this->curl, [
            CURLOPT_URL => $base . '/webapi/entry.cgi',
            CURLOPT_POST => true,
            CURLOPT_POSTFIELDS => $body,
            CURLOPT_HTTPHEADER => $headers,
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_FOLLOWLOCATION => false,
            // Sur une connexion réutilisée puis coupée, curl renvoie de lui-même la demande : jamais pour une écriture.
            CURLOPT_FRESH_CONNECT => $write,
            CURLOPT_PROXY => '',
            CURLOPT_CONNECTTIMEOUT_MS => 2000,
            CURLOPT_TIMEOUT_MS => (int)($left * 1000),
            // Certificat émis pour le nom du NAS. L'adresse est toujours 127.0.0.1 : rien ne sort du NAS.
            CURLOPT_SSL_VERIFYPEER => false,
            CURLOPT_SSL_VERIFYHOST => 0,
        ]);
        $text = curl_exec($this->curl);
        $this->timedOut = curl_errno($this->curl) === CURLE_OPERATION_TIMEDOUT && curl_getinfo($this->curl, CURLINFO_PRETRANSFER_TIME) > 0; // vrai aussi pour une connexion réutilisée
        return is_string($text) ? [(int)curl_getinfo($this->curl, CURLINFO_RESPONSE_CODE), $text] : [0, ''];
    }

    /* ---- Photos ---- */

    /** Éléments de ces intervalles, du plus ancien au plus récent : [dossier, nom, heure], sans les vidéos. */
    public function items(array $ranges, int $offset, int $limit): array
    {
        return self::parseItems($this->read('SYNO.FotoTeam.Browse.Item', 'list_with_filter', [
            'offset' => $offset, 'limit' => $limit, 'sort_by' => 'takentime', 'sort_direction' => 'asc',
            'time' => array_map(static fn(array $range): array => ['start_time' => $range[0], 'end_time' => $range[1]], $ranges),
        ]));
    }

    /** Éléments d'un lieu, d'un mot-clé ou d'une personne (« place », « tag » ou « person »), du plus récent au plus ancien. */
    public function groupItems(string $kind, int $id, int $offset, int $limit): array
    {
        return self::parseItems($this->read('SYNO.FotoTeam.Browse.Item', 'list', [
            'offset' => $offset, 'limit' => $limit, 'sort_by' => 'takentime', 'sort_direction' => 'desc', SYNOLOGY_GROUPS[$kind][1] => $id,
        ], 1));
    }

    /** Éléments trouvés pour ce texte, du plus récent au plus ancien. Une seule recherche à la fois sur le NAS. */
    public function searchItems(string $text, int $offset, int $limit): array
    {
        // La TV peut abandonner une recherche, mais pas le NAS : ne pas les accumuler.
        $lock = @fopen($this->cache->path('recherche', '.lock'), 'c');
        while ($lock !== false && !flock($lock, LOCK_EX | LOCK_NB)) {
            if ($this->total() > SYNOLOGY_SECONDS) {
                throw new SynologyError('search_busy', 'Une autre recherche est en cours. Réessayez dans quelques secondes.');
            }
            usleep(50000);
        }
        try {
            $data = $this->read(SYNOLOGY_SEARCH, 'list_item', [
                'keyword' => $text, 'offset' => $offset, 'limit' => $limit, 'sort_by' => 'takentime', 'sort_direction' => 'desc',
            ], 1);
        } finally {
            if ($lock !== false) {
                fclose($lock);
            }
        }
        return self::parseItems($data);
    }

    /**
     * Rien dans une photo ne prouve qu'elle répond à la demande. Une fois par jour, une demande
     * impossible ne doit rien donner ; sinon Synology Photos renverrait toutes les photos.
     */
    public function checkFilter(string $kind): void
    {
        if ($this->cached("filter|$kind", SYNOLOGY_FOLDERS_AGE) !== null) {
            return;
        }
        $items = $kind === 'search' ? $this->searchItems(SYNOLOGY_NO_TEXT, 0, 1) : $this->groupItems($kind, SYNOLOGY_NO_ID, 0, 1);
        if ($items !== []) {
            throw new SynologyError('unexpected', 'Synology Photos ne filtre plus les photos demandées, peut-être après une mise à jour.');
        }
        $this->keep("filter|$kind", ['works' => true]);
    }

    /** Lieux, mots-clés ou personnes bruts, sans doublon. Les personnes masquées ou peu sûres ne sont pas données par défaut. */
    public function groups(string $kind): array
    {
        $found = [];
        for ($page = 0; $page < SYNOLOGY_LIST_PAGES; $page++) {
            $data = $this->read(SYNOLOGY_GROUPS[$kind][0], 'list', ['offset' => $page * SYNOLOGY_PAGE, 'limit' => SYNOLOGY_PAGE], 1);
            if (!is_array($data['list'] ?? null)) {
                throw new SynologyError('unexpected', 'Réponse inattendue de Synology Photos, peut-être après une mise à jour.');
            }
            $before = count($found);
            foreach ($data['list'] as $entry) {
                if (is_array($entry) && is_int($entry['id'] ?? null) && is_string($entry['name'] ?? null)) {
                    $found[$entry['id']] ??= $entry;
                }
            }
            if (count($data['list']) < SYNOLOGY_PAGE || count($found) === $before) {
                break;
            }
        }
        return array_values($found);
    }

    private static function parseItems(array $data): array
    {
        if (!is_array($data['list'] ?? null)) {
            throw new SynologyError('unexpected', 'Réponse inattendue de Synology Photos, peut-être après une mise à jour.');
        }
        $items = [];
        foreach ($data['list'] as $item) {
            $valid = is_array($item) && is_string($item['filename'] ?? null) && is_int($item['folder_id'] ?? null) && is_int($item['time'] ?? null);
            // null garde la position des éléments ignorés.
            $items[] = $valid && in_array(strtolower(pathinfo($item['filename'], PATHINFO_EXTENSION)), KNOWN_IMAGE_EXT, true)
                ? [$item['folder_id'], $item['filename'], $item['time'], is_int($item['id'] ?? null) ? $item['id'] : null] : null;
        }
        return $items;
    }

    /**
     * Synology Photos traite-t-il plusieurs intervalles à la fois ? Essayé une fois par jour : le premier
     * et le dernier mois demandés ensemble doivent donner un élément de chacun. $oldest et $newest : intervalles.
     */
    public function acceptsSeveralRanges(array $oldest, array $newest): bool
    {
        $known = $this->cached('ranges', SYNOLOGY_FOLDERS_AGE);
        if ($known === null) {
            $known = ['accepted' => true];
            foreach (['asc' => $oldest, 'desc' => $newest] as $direction => $expected) {
                $data = $this->read('SYNO.FotoTeam.Browse.Item', 'list_with_filter', [
                    'offset' => 0, 'limit' => 1, 'sort_by' => 'takentime', 'sort_direction' => $direction,
                    'time' => array_map(static fn(array $range): array => ['start_time' => $range[0], 'end_time' => $range[1]], [$oldest, $newest]),
                ]);
                $time = $data['list'][0]['time'] ?? null;
                $known['accepted'] = $known['accepted'] && is_int($time) && $time >= $expected[0] && $time <= $expected[1];
            }
            $this->keep('ranges', $known);
        }
        return $known['accepted'];
    }

    /** Photo telle que l'interface l'attend, ou null si l'application ne peut pas l'afficher. */
    public function photo(array $item): ?array
    {
        [$folderId, $name, $time] = $item;
        $file = $this->file($folderId, $name);
        if ($file === null || !is_file($file) || !isDisplayable($file)) {
            return null;
        }
        $real = relativePath($this->photosReal, $file);
        return photoItem(['name' => displayName(basename($file)), 'path' => encodePath($real), 'supported' => true, 'full' => $file])
            + ['year' => (int)gmdate('Y', $time)] + (isset($item[3]) ? ['item' => $item[3]] : []);
    }

    /**
     * Élément de Synology Photos qui correspond à ce fichier, avec ses informations, ou null.
     * $id : numéro connu de la TV, toujours vérifié ; $taken : date EXIF du fichier, qui évite de lire tout le dossier.
     */
    public function itemOf(string $file, ?int $id, ?string $taken): ?array
    {
        $dir = '/' . relativePath($this->photosReal, dirname($file));
        $name = basename($file);
        $same = fn(?array $item): bool => $item !== null && ($item['filename'] ?? null) === $name && is_int($item['folder_id'] ?? null)
            && $this->knownPath($item['folder_id']) === $dir;
        $item = $id === null ? null : $this->item($id);
        if ($same($item)) {
            return $item;
        }
        $folder = $this->folderId($dir);
        if ($folder === null) {
            return null;
        }
        $found = null;
        $search = static function (array $data) use ($folder, $name, &$found): int {
            $list = is_array($data['list'] ?? null) ? $data['list'] : [];
            foreach ($list as $one) {
                if (is_array($one) && ($one['folder_id'] ?? null) === $folder && ($one['filename'] ?? null) === $name && is_int($one['id'] ?? null)) {
                    $found = $one['id'];
                }
            }
            return count($list);
        };
        // Synology Photos garde l'heure de l'appareil comme si elle était en UTC. Un intervalle d'un seul instant est refusé.
        $time = $taken === null ? false : strtotime($taken . ' UTC');
        if ($time !== false) {
            $search($this->read('SYNO.FotoTeam.Browse.Item', 'list_with_filter', [
                'offset' => 0, 'limit' => SYNOLOGY_PAGE, 'time' => [['start_time' => $time - 1, 'end_time' => $time + 1]],
            ]));
        }
        for ($offset = 0; $found === null && $offset < SYNOLOGY_FIND_MAX; $offset += SYNOLOGY_PAGE) {
            $count = $search($this->read('SYNO.FotoTeam.Browse.Item', 'list', [
                'folder_id' => $folder, 'offset' => $offset, 'limit' => SYNOLOGY_PAGE, 'sort_by' => 'filename', 'sort_direction' => 'asc',
            ], 1));
            if ($count < SYNOLOGY_PAGE) {
                break;
            }
        }
        $item = $found === null ? null : $this->item($found);
        return $item !== null && ($item['filename'] ?? null) === $name ? $item : null;
    }

    /**
     * Description et heure d'une photo, ou null si Synology Photos ne la connaît pas ; « pending » si son dossier,
     * trop long à lire, demande une suite. Le dossier est lu en une fois et gardé : un diaporama ne fait pas
     * une recherche par photo.
     * @return array{string, int}|null|'pending'
     */
    public function caption(string $file): array|string|null
    {
        $dir = '/' . relativePath($this->photosReal, dirname($file));
        $key = 'captions|' . $dir;
        $name = self::captionKey(basename($file));
        if (is_array($answer = $this->knownCaption($key, $name)) || $answer === 'unknown') {
            return $answer === 'unknown' ? null : $answer;
        }
        // La photo affichée et la suivante arrivent ensemble : une seule lecture du dossier. Peu de verrous, car ils restent sur le disque.
        $lock = @fopen($this->cache->path('textes' . md5($dir)[0], '.lock'), 'c');
        while ($lock !== false && !flock($lock, LOCK_EX | LOCK_NB)) {
            if ($this->elapsed() > $this->seconds - 0.5) {
                return 'pending';
            }
            usleep(50000);
        }
        try {
            $answer = $this->knownCaption($key, $name);
            if ($answer === null) {
                $this->readCaptions($dir, $key);
                $answer = $this->knownCaption($key, $name) ?? 'pending';
            }
            return $answer === 'unknown' ? null : $answer;
        } finally {
            if ($lock !== false) {
                fclose($lock);
            }
        }
    }

    /** Texte et heure gardés, « unknown » si tout le dossier a été lu sans trouver la photo, ou null s'il faut lire. */
    private function knownCaption(string $key, string $name): array|string|null
    {
        $known = $this->cached($key);
        if (isset($known['files'][$name])) {
            return $known['files'][$name];
        }
        $whole = $known !== null && $known['next'] === null;
        // Au-delà du garde-fou, relire le début du dossier ne donnerait rien de plus.
        return $whole && ($known['limit'] || $this->cached($key, SYNOLOGY_CAPTIONS_RECHECK) !== null) ? 'unknown' : null;
    }

    /** Lit le dossier à partir de la dernière position gardée, et garde les pages reçues même si le temps manque. */
    private function readCaptions(string $dir, string $key): void
    {
        if ($this->cached('captions_failed', SYNOLOGY_CAPTIONS_PAUSE) !== null) {
            throw self::slow();
        }
        $known = $this->cached($key);
        ['next' => $offset, 'files' => $files] = ($known['next'] ?? null) !== null ? $known : ['next' => 0, 'files' => []];
        $begin = $offset;
        $next = null;
        try {
            $folder = $this->folderId($dir);
            while ($folder !== null && $offset < SYNOLOGY_FIND_MAX) {
                $next = $offset;
                $list = $this->read('SYNO.FotoTeam.Browse.Item', 'list', ['folder_id' => $folder, 'offset' => $offset, 'limit' => SYNOLOGY_PAGE,
                    'sort_by' => 'filename', 'sort_direction' => 'asc', 'additional' => ['description']], 1)['list'] ?? null;
                if (!is_array($list)) {
                    throw new SynologyError('unexpected', 'Réponse inattendue de Synology Photos.');
                }
                foreach ($list as $one) {
                    if (is_array($one) && ($one['folder_id'] ?? null) === $folder && is_string($one['filename'] ?? null)) {
                        $text = $one['additional']['description'] ?? '';
                        $files[self::captionKey($one['filename'])] = [is_string($text) ? descriptionText(['ImageDescription' => $text], [], pathinfo($one['filename'], PATHINFO_FILENAME)) : '',
                            is_int($one['time'] ?? null) ? $one['time'] : 0];
                    }
                }
                $offset += SYNOLOGY_PAGE;
                $next = null;
                if (count($list) < SYNOLOGY_PAGE) {
                    break;
                }
            }
        } catch (SynologyError $error) {
            if ($error->reason !== 'slow' || $offset === $begin) {
                $this->keep('captions_failed', []); // les autres photos n'attendent pas à leur tour
                throw $error;
            }
        }
        $this->keep($key, ['next' => $next, 'limit' => $offset >= SYNOLOGY_FIND_MAX, 'files' => $files]);
    }

    /** Un nom fait de chiffres deviendrait un nombre, et un nom mal encodé serait perdu, dans le fichier gardé. */
    private static function captionKey(string $name): string
    {
        return 'n' . md5($name);
    }

    public function item(int $id): ?array
    {
        $ask = fn(array $fields): array => $this->read('SYNO.FotoTeam.Browse.Item', 'get', ['id' => [$id], 'additional' => $fields]);
        $sure = array_values(array_diff(SYNOLOGY_INFO, ['rating']));
        if ($this->cached('no_rating', SYNOLOGY_NO_RATING_AGE) !== null) {
            $data = $ask($sure);
        } else {
            try {
                $data = $ask(SYNOLOGY_INFO);
            } catch (SynologyError $error) {
                if ($error->reason !== 'unexpected') {
                    throw $error;
                }
                // Synology Photos refuse toute la demande pour un seul champ inconnu : la note est le moins sûr.
                $data = $ask($sure);
                $this->keep('no_rating', []); // pas de second appel à chaque photo
            }
        }
        $item = $data['list'][0] ?? null;
        return is_array($item) && ($item['id'] ?? null) === $id ? $item : null;
    }

    /** Chemin d'un dossier de Synology Photos, gardé une journée. */
    private function knownPath(int $id): ?string
    {
        $this->folders ??= $this->cached('folders', SYNOLOGY_FOLDERS_AGE) ?? [];
        if (!isset($this->folders[$id])) {
            $this->folders[$id] = [$this->folderPath($id), time()];
            $this->foldersChanged = true;
        }
        return $this->folders[$id][0];
    }

    /** Numéro du dossier qui a ce chemin. */
    private function folderId(string $path): ?int
    {
        $this->folders ??= $this->cached('folders', SYNOLOGY_FOLDERS_AGE) ?? [];
        foreach ($this->folders as $id => [$known, $since]) {
            if ($known === $path && time() - $since < SYNOLOGY_FOLDER_RECHECK) {
                return (int)$id;
            }
        }
        try {
            $folder = $this->read('SYNO.FotoTeam.Browse.Folder', 'get', ['name' => $path])['folder'] ?? null;
        } catch (SynologyError $error) {
            if ($error->reason === 'unexpected') {
                return null; // dossier inconnu de Synology Photos, ou interdit à ce compte
            }
            throw $error;
        }
        if (!is_array($folder) || ($folder['name'] ?? null) !== $path || !is_int($folder['id'] ?? null)) {
            return null;
        }
        $this->folders[$folder['id']] = [$path, time()];
        $this->foldersChanged = true;
        return $folder['id'];
    }

    /** Mêmes contrôles que pour un chemin demandé par la TV. */
    private function file(int $folderId, string $name): ?string
    {
        if (str_contains($name, '/') || isHidden($name)) {
            return null;
        }
        $this->folders ??= $this->cached('folders', SYNOLOGY_FOLDERS_AGE) ?? [];
        $known = $this->folders[$folderId] ?? null;
        for ($try = 0; $try < 2; $try++) {
            if ($known === null) {
                $known = [$this->folderPath($folderId), time()];
                $this->folders[$folderId] = $known;
                $this->foldersChanged = true;
            }
            $file = $known[0] === null ? null : resolveInside($this->photosReal, '/' . trim($known[0], '/') . '/' . $name);
            if ($file !== null || time() - $known[1] < SYNOLOGY_FOLDER_RECHECK) {
                return $file;
            }
            $known = null;
        }
        return null;
    }

    private function folderPath(int $id): ?string
    {
        try {
            $data = $this->read('SYNO.FotoTeam.Browse.Folder', 'get', ['id' => $id]);
        } catch (SynologyError $error) {
            if ($error->reason === 'unexpected') {
                return null; // dossier supprimé (642) ou interdit à ce compte (803)
            }
            throw $error;
        }
        $name = $data['folder']['name'] ?? null;
        return is_string($name) ? $name : null;
    }

    /**
     * Le compte peut-il modifier les photos de ce dossier ? Sans ce droit, Synology Photos répond « réussi » sans rien
     * écrire : c'est donc à vérifier avant. Jamais gardé. Tout ce qui n'est pas un oui clair vaut non.
     * @param int|string $folder numéro, ou chemin
     */
    public function manages(int|string $folder, string $dir): bool
    {
        try {
            $found = $this->read('SYNO.FotoTeam.Browse.Folder', 'get', [is_int($folder) ? 'id' : 'name' => $folder, 'additional' => ['access_permission']])['folder'] ?? null;
        } catch (SynologyError $error) {
            if ($error->reason === 'unexpected') {
                return false;
            }
            throw $error;
        }
        return is_array($found) && ($found['name'] ?? null) === $dir && ($found['additional']['access_permission']['manage'] ?? null) === true;
    }

    /** Texte changé depuis la TV : montré aussitôt sous la photo, sans relire tout le dossier. */
    public function updateCaption(string $file, string $text): void
    {
        $key = 'captions|/' . relativePath($this->photosReal, dirname($file));
        $name = self::captionKey(basename($file));
        $known = $this->cached($key);
        if (isset($known['files'][$name])) {
            $known['files'][$name][0] = descriptionText(['ImageDescription' => $text], [], pathinfo($file, PATHINFO_FILENAME));
            $this->keep($key, $known);
        }
    }

    public function keepFolders(): void
    {
        if ($this->foldersChanged) {
            $this->keep('folders', $this->folders);
            $this->foldersChanged = false;
        }
    }
}

/* ---------------- Demandes de la TV ---------------- */

/** Vues « Explorer ». La TV choisit une vue et des nombres vérifiés, jamais une fonction de Synology Photos. */
function handleExplore(array $config, string $photosReal, string $cacheDir, string $secret, string $pinHash): void
{
    $photos = null;
    try {
        $photos = new SynologyPhotos($config, $photosReal, new PrivateCache($cacheDir, $secret), $secret);
        $offset = exploreNumber('offset', 0, 10000000) ?? 0;
        $limit = exploreNumber('limit', 1, 50) ?? 10;
        $photos->dropOld('groups|person'); // des noms de personnes : pas plus d'une heure sur le disque
        $grouped = exploreGroupKinds() !== [];
        $answer = match ($_GET['view'] ?? '') {
            'day' => exploreDay($photos, is_string($_GET['date'] ?? null) ? $_GET['date'] : '', $offset, $limit),
            'months' => ['years' => exploreMonths($photos)],
            'photos' => $grouped ? exploreGroup($photos, exploreGroupId(), $offset, $limit) : exploreRange($photos, exploreMonth(), $offset, $limit),
            'cover' => $grouped ? exploreGroupCover($photos, exploreGroupId()) : exploreCover($photos, exploreMonth()),
            'places' => ['places' => exploreGroups($photos, 'place')],
            'tags' => ['tags' => exploreGroups($photos, 'tag')],
            'people' => ['people' => exploreGroups($photos, 'person')],
            'info' => exploreInfo($photos, $photosReal, ($_GET['edit'] ?? '') === '1' && loadEdit() ? new EditSettings($config, $photosReal, $cacheDir, $pinHash) : null),
            'caption' => exploreCaption($photos, $photosReal),
            'search' => exploreSearch($photos),
            'search_check' => exploreSearchCheck($photos),
            default => null,
        };
        $photos->keepFolders();
    } catch (SynologyError $error) {
        jsonOut(['error' => $error->reason, 'message' => $error->getMessage()], 502);
    }
    if ($answer === null) {
        jsonOut(['error' => 'unknown_view'], 404);
    }
    jsonOut($answer);
}

function exploreNumber(string $name, int $min, int $max): ?int
{
    $value = filter_var($_GET[$name] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => $min, 'max_range' => $max]]);
    return $value === false ? null : $value;
}

/** Intervalle du mois demandé, ou de l'année entière sans « month ». */
function exploreMonth(): array
{
    $year = exploreNumber('year', 1800, 2200);
    $month = exploreNumber('month', 1, 12);
    if ($year === null || ($month === null && isset($_GET['month']))) {
        jsonOut(['error' => 'bad_request', 'message' => 'Date invalide.'], 400);
    }
    return monthRange($year, $month);
}

function monthRange(int $year, ?int $month): array
{
    return [gmmktime(0, 0, 0, $month ?? 1, 1, $year), gmmktime(0, 0, 0, $month === null ? 13 : $month + 1, 1, $year) - 1];
}

/** Photos suivantes d'un intervalle. */
function exploreRange(SynologyPhotos $photos, array $range, int $offset, int $limit): array
{
    $page = explorePage($photos, static fn(int $from, int $count): array => $photos->items([$range], $from, $count), $offset, $limit);
    return ['photos' => $page['photos'], 'next' => $page['next']];
}

/**
 * Photos suivantes d'une liste lue par $read(position, nombre). « next » est la position chez
 * Synology Photos : des éléments ont pu être ignorés, et « ignored » les compte.
 */
function explorePage(SynologyPhotos $photos, callable $read, int $offset, int $limit): array
{
    $batch = max(20, $limit * 2);
    $found = [];
    $ignored = 0;
    do {
        $items = $read($offset, $batch);
        foreach ($items as $item) {
            $offset++;
            $photo = $item === null ? null : $photos->photo($item);
            if ($photo !== null) {
                $found[] = $photo;
            } else {
                $ignored++;
            }
            if (count($found) >= $limit || $photos->elapsed() > SYNOLOGY_STEP_SECONDS) {
                return ['photos' => $found, 'next' => $offset, 'ignored' => $ignored];
            }
        }
        // Recherche déjà longue : la TV poursuit avec une nouvelle demande, qui aura tout son temps.
    } while (count($items) === $batch && $photos->total() <= SYNOLOGY_STEP_SECONDS);
    return ['photos' => $found, 'next' => count($items) === $batch ? $offset : null, 'ignored' => $ignored];
}

/* ---- Lieux, mots-clés et personnes ---- */

/** Sortes de groupes demandées dans l'adresse. */
function exploreGroupKinds(): array
{
    return array_values(array_filter(array_keys(SYNOLOGY_GROUPS), static fn(string $kind): bool => isset($_GET[$kind])));
}

/** @return array{string, int} « place », « tag » ou « person », et son numéro */
function exploreGroupId(): array
{
    $kinds = exploreGroupKinds();
    $kind = $kinds[0];
    $id = exploreNumber($kind, 0, SYNOLOGY_NO_ID - 1);
    if ($id === null || count($kinds) > 1) {
        jsonOut(['error' => 'bad_request', 'message' => 'Lieu, mot-clé ou personne invalide.'], 400);
    }
    return [$kind, $id];
}

/** Lieux, mots-clés ou personnes qui contiennent des éléments, par ordre alphabétique : numéro, nom, nombre. */
function exploreGroups(SynologyPhotos $photos, string $kind, int $maxAge = SYNOLOGY_RESULTS_AGE): array
{
    $known = $photos->cached("groups|$kind", $maxAge);
    if ($known !== null) {
        return $known;
    }
    $same = [];
    foreach ($photos->groups($kind) as $entry) {
        $entry['name'] = trim($entry['name']);
        // « show » à faux : personne masquée dans Synology Photos.
        if ($entry['name'] !== '' && (int)($entry['item_count'] ?? 0) > 0 && ($entry['show'] ?? true) !== false) {
            $same[strtolower(sortKey($entry['name']))][] = $entry;
        }
    }
    $groups = [];
    foreach ($same as $entries) {
        $names = $kind === 'person' ? numberedNames($entries) : groupNames($entries);
        foreach ($entries as $i => $entry) {
            $groups[] = ['id' => $entry['id'], 'name' => $names[$i], 'count' => (int)$entry['item_count'], 'key' => sortKey($names[$i])];
        }
    }
    usort($groups, static fn(array $a, array $b): int => strnatcasecmp($a['key'], $b['key']) ?: $a['id'] <=> $b['id']);
    $groups = array_map(static fn(array $group): array => array_diff_key($group, ['key' => 0]), $groups);
    $photos->keep("groups|$kind", $groups);
    return $groups;
}

/** Personnes du même nom : « Nom », « Nom (2) »… toujours dans le même ordre. */
function numberedNames(array &$entries): array
{
    usort($entries, static fn(array $a, array $b): int => $a['id'] <=> $b['id']);
    return array_map(static fn(array $entry, int $i): string => $entry['name'] . ($i === 0 ? '' : ' (' . ($i + 1) . ')'), $entries, array_keys($entries));
}

/** Noms à afficher pour des lieux homonymes : la région ou le pays qui les distingue, sinon tout ce qui est connu. */
function groupNames(array $entries): array
{
    $names = array_column($entries, 'name');
    if (count($entries) === 1) {
        return $names;
    }
    foreach ([['first_level'], ['country'], ['first_level', 'country'], ['second_level', 'first_level', 'country']] as $levels) {
        $full = array_map(static function (array $entry) use ($levels): string {
            $parts = array_map(static fn(string $level): string => is_string($entry[$level] ?? null) ? trim($entry[$level]) : '', $levels);
            $parts = array_unique(array_filter($parts, static fn(string $part): bool => $part !== '' && $part !== $entry['name']));
            return $entry['name'] . ($parts === [] ? '' : ' (' . implode(', ', $parts) . ')');
        }, $entries);
        if (count(array_unique($full)) === count($full)) {
            return $full;
        }
    }
    return $full;
}

function exploreGroup(SynologyPhotos $photos, array $group, int $offset, int $limit): array
{
    [$kind, $id] = $group;
    // Seulement un numéro de la liste : un numéro inventé ne coûte ni demande ni fichier de cache.
    if (!in_array($id, array_column(exploreGroups($photos, $kind), 'id'), true)) {
        return ['photos' => [], 'next' => null];
    }
    $photos->checkFilter($kind);
    $page = explorePage($photos, static fn(int $from, int $count): array => $photos->groupItems($kind, $id, $from, $count), $offset, $limit);
    return ['photos' => $page['photos'], 'next' => $page['next']];
}

function exploreGroupCover(SynologyPhotos $photos, array $group): array
{
    [$kind, $id] = $group;
    if (!in_array($id, array_column(exploreGroups($photos, $kind), 'id'), true)) {
        return ['cover' => null];
    }
    return coverOf($photos, "$kind-$id", static fn(): array => exploreGroup($photos, $group, 0, 1));
}

/* ---- Informations d'une photo ---- */

/** Ce que Synology Photos sait d'une photo, et numéro des mots-clés qui ont une liste de photos. Rien n'est gardé sur le NAS. */
function exploreInfo(SynologyPhotos $photos, string $photosReal, ?EditSettings $edit): array
{
    $file = resolveInside($photosReal, is_string($_GET['path'] ?? null) ? $_GET['path'] : '');
    $extension = $file === null ? '' : strtolower(pathinfo($file, PATHINFO_EXTENSION));
    if ($file === null || !is_file($file) || !in_array($extension, KNOWN_IMAGE_EXT, true)) {
        jsonOut(['error' => 'not_found', 'message' => 'Photo introuvable.'], 404);
    }
    $photos->beQuick();
    $item = $photos->itemOf($file, exploreNumber('item', 0, SYNOLOGY_NO_ID - 1), takenDate(fileExif($file))[2]);
    $rows = $item === null ? [] : synologyRows($item);
    $tags = synologyTags($item);
    $segments = [];
    if (in_array($extension, ['jpg', 'jpeg'], true)) {
        @getimagesize($file, $segments);
    }
    $written = iptcTags(iptcOf($segments));
    $links = array_column($tags, null, 'name');
    foreach (knownTags($photos, $tags, array_diff($written, array_keys($links)) !== []) as $group) {
        if (in_array($group['name'], $written, true)) {
            $links[$group['name']] ??= ['id' => $group['id'], 'name' => $group['name']];
        }
    }
    return ['known' => $item !== null, 'details' => $rows, 'links' => array_values($links)]
        + ($edit === null ? [] : editInfo($photos, $edit, $file, $item));
}

/** Texte et date affichés sur la photo quand le fichier n'en contient pas. */
function exploreCaption(SynologyPhotos $photos, string $photosReal): array
{
    $file = resolveInside($photosReal, is_string($_GET['path'] ?? null) ? $_GET['path'] : '');
    if ($file === null || !is_file($file) || !in_array(strtolower(pathinfo($file, PATHINFO_EXTENSION)), KNOWN_IMAGE_EXT, true)) {
        jsonOut(['error' => 'not_found', 'message' => 'Photo introuvable.'], 404);
    }
    $photos->beQuick();
    $caption = $photos->caption($file);
    if ($caption === 'pending') {
        return ['pending' => true]; // la TV redemande, et la lecture du dossier continue
    }
    [$text, $time] = $caption ?? ['', 0];
    return ['description' => $text, 'taken' => $time === 0 ? null : gmdate('Y-m-d', $time)];
}

/**
 * Liste des mots-clés de Synology Photos, pour relier ceux qui sont écrits dans le fichier.
 * Relue au plus une fois par minute si un mot-clé de la photo n'y est pas encore : sa liste de photos serait vide.
 */
function knownTags(SynologyPhotos $photos, array $tags, bool $needed): array
{
    $known = $photos->cached('groups|tag');
    $new = $known !== null && array_diff(array_column($tags, 'id'), array_column($known, 'id')) !== [];
    if ((!$new && ($known !== null || !$needed)) || $photos->cached('tags_failed', 60) !== null) {
        return $known ?? [];
    }
    try {
        return exploreGroups($photos, 'tag', $new ? 60 : SYNOLOGY_RESULTS_AGE);
    } catch (SynologyError) {
        $photos->keep('tags_failed', []); // les infos de la photo restent, sans ces liens
        return $known ?? [];
    }
}

/**
 * Écriture d'une liste fermée, avec exactement ses champs et pour une seule photo.
 * @return array{string, string, int} API, fonction et version
 */
function allowedWrite(array $list, string $what, array $params): array
{
    [$api, $method, $version, $names] = $list[$what] ?? throw new LogicException('écriture non autorisée');
    $number = static fn(mixed $value): bool => is_int($value) && $value > 0 && $value < SYNOLOGY_NO_ID;
    foreach ($names as $name) {
        $value = $params[$name] ?? null;
        $valid = match ($name) {
            'id' => is_array($value) && array_is_list($value) && count($value) === 1 && $number($value[0]),
            'tag' => is_array($value) && array_is_list($value) && $value !== [] && $value === array_filter($value, $number),
            default => is_string($value),
        };
        if (!$valid) {
            throw new LogicException('écriture mal formée');
        }
    }
    if (count($params) !== count($names)) {
        throw new LogicException('écriture mal formée');
    }
    return [$api, $method, $version];
}

/** @return list<array{id: int, name: string}> */
function synologyTags(?array $item): array
{
    $tags = [];
    foreach (is_array($item['additional']['tag'] ?? null) ? $item['additional']['tag'] : [] as $tag) {
        $name = is_array($tag) ? metaText($tag['name'] ?? '') : '';
        if ($name !== '' && is_int($tag['id'] ?? null)) {
            $tags[] = ['id' => $tag['id'], 'name' => $name];
        }
    }
    return $tags;
}

/** Lignes « Dans Synology Photos » : champs choisis un par un, dans l'ordre de ceux du fichier. */
function synologyRows(array $item): array
{
    $more = is_array($item['additional'] ?? null) ? $item['additional'] : [];
    $names = static fn(array $list): array => array_values(array_filter(array_map(static fn(mixed $one): string => is_array($one) ? metaText($one['name'] ?? '') : '', $list),
        static fn(string $name): bool => $name !== ''));
    $tags = array_column(synologyTags($item), 'name');
    $rows = photosRows($item) + [
        'Mots-clés' => implode(', ', $tags),
        // Comme dans « Par personne » : une personne masquée dans Synology Photos n'est pas nommée.
        'Personnes' => implode(', ', $names(array_filter(is_array($more['person'] ?? null) ? $more['person'] : [],
            static fn(mixed $one): bool => is_array($one) && ($one['show'] ?? true) !== false))),
    ];
    $details = [];
    foreach ($rows as $label => $value) {
        if ($value !== '') {
            $details[] = ['label' => $label, 'value' => $value] + ($label === 'Mots-clés' ? ['tags' => $tags] : []);
        }
    }
    return $details;
}

/* ---- Recherche par texte ---- */

/** Texte reçu dans le corps de la demande : il n'apparaît ni dans les journaux du serveur web, ni dans le cache. */
function exploreSearch(SynologyPhotos $photos): array
{
    if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
        jsonOut(['error' => 'method_not_allowed'], 405);
    }
    $body = (string)file_get_contents('php://input', false, null, 0, SEARCH_BODY_MAX + 1);
    $asked = strlen($body) > SEARCH_BODY_MAX ? null : json_decode($body, true);
    $text = searchText(is_array($asked) ? $asked['text'] ?? null : null);
    $number = static fn(string $name, int $default, int $min, int $max): int => is_int($asked[$name] ?? null) ? max($min, min($max, $asked[$name])) : $default;
    if ($text === null) {
        jsonOut(['error' => 'bad_request', 'message' => 'Tapez un texte de 2 à 80 caractères.'], 400);
    }
    $checked = false;
    return explorePage($photos, static function (int $from, int $count) use ($photos, $text, &$checked): array {
        $items = $photos->searchItems($text, $from, $count);
        if ($items !== [] && !$checked) {
            $photos->checkFilter('search');
            $checked = true;
        }
        $photos->startPhotos();
        return $items;
    }, $number('offset', 0, 0, 10000000), $number('limit', 10, 1, 50));
}

/** Vérification du jour, faite dès l'ouverture de l'écran de saisie pour ne pas ralentir la première recherche. */
function exploreSearchCheck(SynologyPhotos $photos): array
{
    $photos->checkFilter('search');
    return ['ready' => true];
}

/** Texte à chercher, sans espaces de bord, ou null s'il est refusé. */
function searchText(mixed $text): ?string
{
    if (!is_string($text) || !preg_match('/^\P{Cc}*$/uD', $text)) {
        return null;
    }
    $text = (string)preg_replace('/^[\s\p{Z}]+|[\s\p{Z}]+$/u', '', $text);
    return preg_match('/^.{2,80}$/uD', $text) ? $text : null;
}

/** Première photo affichable du mois ou de l'année. */
function exploreCover(SynologyPhotos $photos, array $range): array
{
    return coverOf($photos, implode('-', $range), static fn(): array => exploreRange($photos, $range, 0, 1));
}

/** Première photo donnée par $read(), gardée en cache une journée. */
function coverOf(SynologyPhotos $photos, string $name, callable $read): array
{
    $known = $photos->cached("cover|$name", SYNOLOGY_FOLDERS_AGE);
    if ($known === null) {
        $page = $read();
        $known = ['cover' => $page['photos'][0] ?? null];
        if ($known['cover'] !== null || $page['next'] === null) {
            $photos->keep("cover|$name", $known);
        }
    }
    return $known;
}

/** Années et mois qui contiennent des éléments, du plus récent au plus ancien. */
function exploreMonths(SynologyPhotos $photos): array
{
    $known = $photos->cached('months');
    if ($known !== null) {
        return $known;
    }
    $data = $photos->read('SYNO.FotoTeam.Browse.Timeline', 'get', ['timeline_group_unit' => 'month']);
    if (!is_array($data['section'] ?? null)) {
        throw new SynologyError('unexpected', 'Réponse inattendue de Synology Photos, peut-être après une mise à jour.');
    }
    $counts = [];
    foreach ($data['section'] as $section) {
        foreach (is_array($section['list'] ?? null) ? $section['list'] : [] as $entry) {
            [$year, $month, $count] = [(int)($entry['year'] ?? 0), (int)($entry['month'] ?? 0), (int)($entry['item_count'] ?? 0)];
            if ($year >= 1800 && $year <= 2200 && $month >= 1 && $month <= 12 && $count > 0) {
                $counts[$year][$month] = ($counts[$year][$month] ?? 0) + $count;
            }
        }
    }
    krsort($counts);
    $years = [];
    foreach ($counts as $year => $months) {
        krsort($months);
        $years[] = ['year' => $year, 'count' => array_sum($months),
            'months' => array_map(static fn(int $month, int $count): array => ['month' => $month, 'count' => $count], array_keys($months), $months)];
    }
    $photos->keep('months', $years);
    return $years;
}

/**
 * Intervalles de « Ce jour-là » pour ces années : le jour même, ou 3 jours avant et après.
 * @return array<int, array{int, int}>
 */
function dayRanges(int $year, int $month, int $day, array $years, bool $near): array
{
    $ranges = [];
    foreach ($years as $past) {
        if ($past >= $year) {
            continue;
        }
        // 28 février d'une année non bissextile : aussi les 29 février passés.
        $leap = $month === 2 && $day === 28 && !checkdate(2, 29, $year) && checkdate(2, 29, $past);
        if (!$near && !checkdate($month, $day, $past)) {
            continue; // 29 février d'une année qui n'en a pas
        }
        $margin = $near ? 3 : 0;
        $from = gmmktime(0, 0, 0, $month, $day - $margin, $past);
        $to = gmmktime(0, 0, 0, $month, $day + $margin + ($leap ? 2 : 1), $past) - 1;
        $ranges[$past] = [$from, min($to, gmmktime(0, 0, 0, 1, 1, $year) - 1)]; // année en cours exclue
    }
    krsort($ranges);
    return $ranges;
}

function exploreDay(SynologyPhotos $photos, string $date, int $offset, int $limit): array
{
    // Jour de la TV. S'il s'écarte trop de celui du NAS, une des deux horloges est fausse : garder celui du NAS.
    $valid = preg_match('/^(\d{4})-(\d\d)-(\d\d)$/D', $date, $m) && checkdate((int)$m[2], (int)$m[3], (int)$m[1])
        && abs(gmmktime(0, 0, 0, (int)$m[2], (int)$m[3], (int)$m[1]) - gmmktime(0, 0, 0, (int)date('n'), (int)date('j'), (int)date('Y'))) <= 86400;
    [$year, $month, $day] = array_map('intval', explode('-', $valid ? $date : date('Y-m-d')));

    $key = "day|$year-$month-$day";
    $result = $photos->cached($key);
    if ($result === null || isset($result['left'])) {
        $result = searchDay($photos, $year, $month, $day, $result);
        $photos->keep($key, $result);
        if (isset($result['left'])) {
            return ['pending' => true, 'photos' => [], 'next' => $offset];
        }
    }

    $found = [];
    $total = count($result['items']);
    while ($offset < $total && count($found) < $limit) {
        $photo = $photos->photo($result['items'][$offset++]);
        if ($photo !== null) {
            $found[] = $photo;
        }
        if ($photos->elapsed() > SYNOLOGY_STEP_SECONDS) {
            break; // au moins un élément avance à chaque demande
        }
    }
    $text = ($day === 1 ? '1er' : $day) . ' ' . FRENCH_MONTHS[$month];
    return [
        'title' => $result['near'] ? "Autour du $text" : "Ce jour-là : $text",
        'near' => $result['near'],
        'count' => $total,
        'years' => count(array_unique(array_map(static fn(array $item): string => gmdate('Y', $item[2]), $result['items']))),
        'photos' => $found,
        'next' => $offset < $total ? $offset : null,
    ];
}

/**
 * Une seule demande pour toutes les années. Si Synology Photos ne traite pas bien plusieurs
 * intervalles à la fois, chaque année est demandée à part.
 * « left » : années restant à vérifier à la demande suivante de la TV.
 */
function searchDay(SynologyPhotos $photos, int $year, int $month, int $day, ?array $partial): array
{
    $calendar = exploreMonths($photos);
    $known = array_column($calendar, 'year');
    $near = $partial['near'] ?? false;
    do {
        // Autour du 1er janvier, l'intervalle d'une année commence dans la précédente.
        $candidates = $near ? array_unique(array_merge($known, array_map(static fn(int $y): int => $y + 1, $known))) : $known;
        $ranges = dayRanges($year, $month, $day, $candidates, $near);
        $items = $partial['items'] ?? [];
        $left = $partial['left'] ?? null;
        if ($left === null && $ranges !== []) {
            $left = [];
            [$items, $exact] = searchRanges($photos, array_values($ranges));
            $answered = array_filter($ranges, static fn(array $range): bool => (bool)array_filter($items, static fn(array $item): bool => inRanges($item, [$range])));
            // Plusieurs années ont répondu : rien à vérifier.
            if (!$exact || (count($answered) < 2 && count($ranges) > 1 && !severalRangesWork($photos, $calendar))) {
                $left = array_keys($exact ? array_diff_key($ranges, $answered) : $ranges);
            }
        }
        $partial = null;
        while ($left) {
            if ($photos->elapsed() > SYNOLOGY_STEP_SECONDS) {
                return ['near' => $near, 'items' => $items, 'left' => $left];
            }
            $range = $ranges[array_shift($left)] ?? null;
            if ($range !== null) {
                array_push($items, ...searchRanges($photos, [$range])[0]);
            }
        }
    } while ($items === [] && !$near && ($near = true));
    // Années récentes d'abord ; dans une année, ordre de prise de vue.
    usort($items, static fn(array $a, array $b): int => (int)gmdate('Y', $b[2]) <=> (int)gmdate('Y', $a[2]) ?: $a[2] <=> $b[2] ?: strcmp($a[1], $b[1]));
    return ['near' => $near, 'items' => $items];
}

function severalRangesWork(SynologyPhotos $photos, array $calendar): bool
{
    [$first, $last] = [$calendar[count($calendar) - 1], $calendar[0]];
    return $photos->acceptsSeveralRanges(monthRange($first['year'], end($first['months'])['month']), monthRange($last['year'], $last['months'][0]['month']));
}

/** @return array{array, bool} photos de ces intervalles, ou faux si Synology Photos a mal traité plusieurs intervalles à la fois */
function searchRanges(SynologyPhotos $photos, array $ranges): array
{
    $found = [];
    for ($offset = 0; $offset < SYNOLOGY_DAY_MAX; $offset += SYNOLOGY_PAGE) {
        $page = $photos->items($ranges, $offset, SYNOLOGY_PAGE);
        foreach (array_filter($page) as $item) {
            if (!inRanges($item, $ranges)) {
                if (count($ranges) > 1) {
                    return [[], false];
                }
                throw new SynologyError('unexpected', 'Synology Photos ne filtre plus les photos par date, peut-être après une mise à jour.');
            }
            $found[] = $item;
        }
        if (count($page) < SYNOLOGY_PAGE) {
            break;
        }
    }
    return [$found, true];
}

function inRanges(array $item, array $ranges): bool
{
    foreach ($ranges as [$from, $to]) {
        if ($item[2] >= $from && $item[2] <= $to) {
            return true;
        }
    }
    return false;
}
