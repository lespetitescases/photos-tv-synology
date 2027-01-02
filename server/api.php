<?php
declare(strict_types=1);

/*
 * API photos pour TV LG webOS — serveur léger PHP (Web Station).
 * Lecture seule sur le dossier photos. Aucune écriture hors du cache.
 */

// Seul endroit où changer la version (avec « ?v= » dans web/index.html, pour que la
// TV recharge l'interface). tools/mettre-a-jour-nas.sh la lit ici sous cette forme.
const APP = ['app' => 'photos-webos-synology', 'version' => '1.1.0'];
const SUPPORTED_EXT = ['jpg', 'jpeg', 'png', 'webp', 'gif'];
const KNOWN_IMAGE_EXT = ['jpg', 'jpeg', 'png', 'webp', 'gif', 'heic', 'heif', 'tif', 'tiff', 'bmp', 'avif', 'dng', 'cr2', 'cr3', 'nef', 'arw', 'orf', 'rw2'];
const COOKIE_NAME = 'photos_tv';
// Code PIN : attente (secondes) après chaque série de codes faux, commune à tous les appareils.
const PIN_TRIES = 5;
const PIN_WAITS = [60, 300, 900, 3600];
const PIN_FORGET = 86400;
// Hash public du code 1234 (config.example.php) : jamais accepté.
const EXAMPLE_PIN_HASH = '$2y$10$V80Ej5WW7/56GFSY7KUQt.CfXPc2NBDFGS0D/Kv1pTsUZfe4CrcFO';
// Images redimensionnées en même temps au maximum (mémoire du NAS).
const MAX_PARALLEL_RESIZES = 2;
// Taille maximale d'une image décodée par GD (4 octets par pixel, soit 67 Mpx).
const MAX_DECODED_BYTES = 256 * 1024 * 1024;
// Lecture des dates d'un gros dossier : durée par requête, pour rester sous le délai de PHP.
const DATE_SCAN_SECONDS = 4.0;
// Nettoyage du cache : durée d'un passage, sans et avec la TV qui attend (secondes).
const CLEANUP_SECONDS = 2.0;
const CLEANUP_SECONDS_WAITING = 0.3;
// Diaporama avec sous-dossiers : durée de recherche par requête (secondes).
const SLIDES_SECONDS = 1.5;
// Carte : taille en pixels, et zoom assez large pour ne pas désigner une adresse.
const MAP_WIDTH = 500;
const MAP_HEIGHT = 220;
const MAP_ZOOM = 13;
const TILE_SIZE = 256;
const TILE_MAX_BYTES = 1024 * 1024;
const MAP_TIMEOUT = 3;
// Après un échec (NAS sans Internet), ne plus essayer pendant ce temps (secondes).
const MAP_PAUSE = 180;

ini_set('display_errors', '0'); // un message de PHP montrerait des chemins du NAS

$configFile = __DIR__ . '/config.php';
if (!is_file($configFile)) {
    jsonOut(['error' => 'config_missing', 'message' => 'Copiez config.example.php en config.php et adaptez-le.'], 500);
}
$config = require $configFile;
if (!is_array($config)) {
    jsonOut(['error' => 'config_invalid', 'message' => 'config.php est incomplet : repartez de config.example.php.'], 500);
}
requireKnownHost($config['allowed_hosts'] ?? []);

$photosDir = rtrim((string)($config['photos_dir'] ?? ''), '/');
$cacheDir  = rtrim((string)($config['cache_dir'] ?? (__DIR__ . '/cache')), '/');
$pinHash   = (string)($config['pin_hash'] ?? '');
$sessionDays = max(1, (int)($config['session_days'] ?? 30));
$cacheDays = cacheDays($config['cache_days'] ?? 180);

if ($photosDir === '' || !is_dir($photosDir)) {
    jsonOut(['error' => 'photos_dir_missing', 'message' => 'photos_dir introuvable : vérifiez config.php, open_basedir et les permissions du dossier photos.'], 500);
}
$photosReal = realpath($photosDir);
if ($photosReal === false) {
    jsonOut(['error' => 'photos_dir_missing'], 500);
}
if (!is_dir($cacheDir)) {
    @mkdir($cacheDir, 0775, true);
}

// Clé secrète dérivée du hash du PIN : changer le PIN déconnecte tous les appareils.
$secret = hash('sha256', 'photos-tv|' . $pinHash);
$pinConfigured = $pinHash !== '' && $pinHash !== EXAMPLE_PIN_HASH;
$authenticated = $pinConfigured && checkAuthCookie($secret, $sessionDays);

$action = $_GET['action'] ?? 'status';

switch ($action) {
    case 'status':
        jsonOut(['authenticated' => $authenticated, 'app' => APP['app'], 'version' => APP['version']]);
        break;

    case 'login':
        handleLogin($pinHash, $pinConfigured, $cacheDir, $secret, $sessionDays);
        break;

    case 'logout':
        sendAuthCookie('', 1);
        if (isset($_COOKIE['__Host-photos_edit']) && loadEdit()) {
            sendEditCookie('', 1);
        }
        if (isset($_COOKIE['__Host-photos_perso']) && loadPersonal()) {
            try {
                quitPersonal($config, new PersonalStore($cacheDir));
            } catch (PersonalError) {
                // Le code PIN est oublié dans tous les cas, et la session se ferme d'elle-même.
            }
        }
        jsonOut(['ok' => true]);
        break;

    case 'list':
        requireAuth($authenticated);
        scheduleCleanup($photosReal, $cacheDir, $cacheDays);
        if (is_file($cacheDir . '/personal-session.php') && loadPersonal()) {
            tidyPersonal($config, new PersonalStore($cacheDir)); // oubliée par une TV débranchée
        }
        handleList($photosReal, $cacheDir, $secret, musicUrl($config), array_key_exists('synology_account', $config), personalEnabled($config));
        break;

    case 'info':
        requireAuth($authenticated);
        handleInfo($photosReal, mapSettings($config));
        break;

    case 'slides':
        requireAuth($authenticated);
        handleSlides($photosReal, $cacheDir, $secret);
        break;

    case 'map':
        requireAuth($authenticated);
        handleMap($photosReal, $cacheDir, $secret, mapSettings($config));
        break;

    case 'explore':
        requireAuth($authenticated);
        if (!array_key_exists('synology_account', $config)) {
            jsonOut(['error' => 'explorer_disabled', 'message' => 'Explorer n’est pas réglé : voyez « synology_account » dans le guide d’installation.'], 404);
        }
        if (!is_file(__DIR__ . '/synology.php')) {
            jsonOut(['error' => 'file_missing', 'message' => 'Le fichier synology.php manque à côté de api.php : copiez-le sur le NAS.'], 500);
        }
        require_once __DIR__ . '/synology.php';
        handleExplore($config, $photosReal, $cacheDir, $secret, $pinHash);
        break;

    case 'edit': // ses propres contrôles
        if (!loadEdit()) {
            jsonOut(['error' => 'file_missing', 'message' => 'Le fichier edit.php manque à côté de api.php : copiez-le sur le NAS.'], 500);
        }
        handleEdit($config, $authenticated, $photosReal, $cacheDir, $secret, $pinHash);
        break;

    case 'personal': // ses propres contrôles, HTTPS d'abord
        if (!loadPersonal()) {
            jsonOut(['error' => 'file_missing', 'message' => 'Le fichier personal.php manque à côté de api.php : copiez-le sur le NAS.'], 500);
        }
        handlePersonal($config, $authenticated, $cacheDir, $secret);
        break;

    case 'thumb':
        requireAuth($authenticated);
        handleImage($photosReal, $cacheDir, $secret, [320, 480, 640], 480);
        break;

    case 'photo':
        requireAuth($authenticated);
        handleImage($photosReal, $cacheDir, $secret, [1280, 1920, 2560, 0], 1920);
        break;

    default:
        jsonOut(['error' => 'unknown_action'], 404);
}

/* ------------------------------------------------------------------ */

/** « Espace personnel » proposé, sauf si config.php contient 'personal_space' => false. */
function personalEnabled(array $config): bool
{
    return filter_var($config['personal_space'] ?? true, FILTER_VALIDATE_BOOLEAN);
}

function loadPersonal(): bool
{
    return is_file(__DIR__ . '/personal.php') && (bool)require_once __DIR__ . '/personal.php';
}

function loadEdit(): bool
{
    return is_file(__DIR__ . '/edit.php') && is_file(__DIR__ . '/synology.php')
        && (require_once __DIR__ . '/synology.php') && (require_once __DIR__ . '/edit.php');
}

function jsonOut(array $data, int $status = 200): void
{
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}

function requireAuth(bool $authenticated): void
{
    if (!$authenticated) {
        jsonOut(['error' => 'unauthorized', 'message' => 'Code PIN requis.'], 401);
    }
}

/*
 * Authentification par cookie signé « expiration.signature », sans session PHP :
 * la durée ne dépend pas du nettoyage des sessions du serveur, et les requêtes
 * d'images ne se bloquent pas entre elles.
 */
function checkAuthCookie(string $secret, int $days): bool
{
    $cookie = $_COOKIE[COOKIE_NAME] ?? '';
    if (!is_string($cookie) || !preg_match('/^(\d{1,12})\.([0-9a-f]{64})$/', $cookie, $m)) {
        return false;
    }
    if (!hash_equals(hash_hmac('sha256', $m[1], $secret), $m[2]) || (int)$m[1] <= time()) {
        return false;
    }
    // Prolongation au plus une fois par heure tant que l'application est utilisée.
    if ((int)$m[1] < time() + $days * 86400 - 3600) {
        issueAuthCookie($secret, $days);
    }
    return true;
}

function issueAuthCookie(string $secret, int $days): void
{
    $expires = time() + $days * 86400;
    sendAuthCookie($expires . '.' . hash_hmac('sha256', (string)$expires, $secret), $expires);
}

function isHttps(): bool
{
    return in_array(strtolower((string)($_SERVER['HTTPS'] ?? '')), ['on', '1'], true);
}

/**
 * En HTTP, un site malveillant peut faire pointer son propre nom vers le NAS et se faire
 * passer pour l'application. Seules les adresses qu'il ne peut pas prendre sont acceptées.
 * En HTTPS, le certificat joue ce rôle.
 */
function requireKnownHost(mixed $allowed): void
{
    $host = strtolower((string)($_SERVER['HTTP_HOST'] ?? ''));
    $name = rtrim((string)preg_replace('/:\d*$/D', '', $host), '.');
    if (isHttps() || $host === ''
        || filter_var(trim($name, '[]'), FILTER_VALIDATE_IP) !== false
        || preg_match('/^[a-z0-9_-]+(\.local)?$/D', $name) === 1) {
        return;
    }
    foreach (is_array($allowed) ? $allowed : [$allowed] as $other) {
        if (is_string($other) && $name !== '' && $name === rtrim(strtolower(trim($other)), '.')) {
            return;
        }
    }
    jsonOut(['error' => 'host_refused', 'message' => 'Adresse refusée en http:// : ouvrez l’application avec l’adresse IP du NAS, ou en https://. Pour un autre nom, voyez « allowed_hosts » dans le guide d’installation.'], 403);
}

/** « 45 secondes », « 1 minute », « 15 minutes » : arrondi au-dessus. */
function waitText(int $seconds): string
{
    $minutes = (int)ceil($seconds / 60);
    return $seconds < 60 ? $seconds . ($seconds > 1 ? ' secondes' : ' seconde') : $minutes . ($minutes > 1 ? ' minutes' : ' minute');
}

function sendAuthCookie(string $value, int $expires): void
{
    setcookie(COOKIE_NAME, $value, [
        'expires' => $expires,
        'path' => '/',
        'secure' => isHttps(),
        'httponly' => true,
        'samesite' => 'Lax',
    ]);
}

function handleLogin(string $pinHash, bool $pinConfigured, string $cacheDir, string $secret, int $sessionDays): void
{
    if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
        jsonOut(['error' => 'method_not_allowed'], 405);
    }
    $origin = $_SERVER['HTTP_ORIGIN'] ?? null;
    if ($origin !== null && strtolower((string)$origin) !== (isHttps() ? 'https://' : 'http://') . strtolower((string)($_SERVER['HTTP_HOST'] ?? ''))) {
        jsonOut(['error' => 'origin_refused', 'message' => 'Demande refusée : elle ne vient pas de l’application.'], 403);
    }
    if (!$pinConfigured || password_verify('1234', $pinHash)) {
        jsonOut(['error' => 'pin_not_configured', 'message' => 'Définissez un vrai code PIN dans config.php (voir le guide d’installation, le code d’exemple 1234 est refusé).'], 500);
    }

    $body = json_decode((string)file_get_contents('php://input'), true);
    $pin = is_array($body) ? ($body['pin'] ?? null) : ($_POST['pin'] ?? null);
    if (!is_string($pin) || $pin === '' || strlen($pin) > 72) {
        jsonOut(['error' => 'bad_request', 'message' => 'Code PIN attendu.'], 400);
    }
    // Avant toute comparaison et sans compter d'essai : la réponse ne dit pas si un code court était le bon.
    if (!preg_match('/^\d{6,10}$/D', $pin)) {
        jsonOut(['error' => 'pin_length', 'message' => strlen($pin) < 6
            ? 'Le code PIN doit avoir au moins 6 chiffres. Si le vôtre est plus court, changez-le sur le NAS (voir le guide d’installation).'
            : 'Le code PIN doit avoir 6 à 10 chiffres.'], 400);
    }

    [$ok, $wait] = countedCheck($cacheDir . '/login_attempts.php', static fn(): bool => password_verify($pin, $pinHash));
    if ($ok) {
        issueAuthCookie($secret, $sessionDays);
        jsonOut(['ok' => true]);
    }
    usleep(400000); // ralentit les essais en force brute
    jsonOut(['error' => 'bad_pin', 'message' => 'Code PIN incorrect.' . ($wait > 0 ? ' Réessayez dans ' . waitText($wait) . '.' : '')], 401);
}

/**
 * Code à vérifier avec une limite d'essais, commune à tous les appareils. S'arrête là si l'attente n'est pas finie.
 * @return array{bool, int} code juste, et attente imposée (secondes)
 */
function countedCheck(string $file, callable $right): array
{
    // Un seul compteur, car un attaquant peut changer d'adresse. Le verrou est gardé pendant toute la
    // vérification : des essais simultanés ne peuvent pas contourner la limite.
    // Fichier .php commençant par exit : illisible par HTTP, même sous Nginx.
    $guard = "<?php exit; ?>\n";
    $handle = @fopen($file, 'c+');
    if ($handle === false || !flock($handle, LOCK_EX)) {
        jsonOut(['error' => 'cache_not_writable', 'message' => 'Dossier cache non inscriptible : donnez au groupe http les droits d’écriture (voir le guide d’installation).'], 500);
    }
    $saved = json_decode(substr((string)stream_get_contents($handle), strlen($guard)), true);
    $number = static fn(string $key): int => is_array($saved) && is_int($saved[$key] ?? null) ? max(0, $saved[$key]) : 0;
    $now = time();
    $left = $number('until') - $now;
    // Plus que la plus longue attente : l'horloge du NAS a reculé, cette date ne vaut plus rien.
    if ($left > 0 && $left <= max(PIN_WAITS)) {
        jsonOut(['error' => 'too_many_attempts', 'message' => 'Trop d’essais. Réessayez dans ' . waitText($left) . '.', 'retry_after' => $left], 429);
    }

    $state = null;
    $wait = 0;
    $ok = $right();
    if (!$ok) {
        $recent = abs($now - $number('last')) < PIN_FORGET;
        $count = ($recent ? $number('count') : 0) + 1;
        $series = $recent ? $number('series') : 0;
        if ($count >= PIN_TRIES) {
            $wait = PIN_WAITS[min($series, count(PIN_WAITS) - 1)];
            $series = min($series + 1, count(PIN_WAITS));
            $count = 0;
        }
        $state = ['count' => $count, 'series' => $series, 'until' => $wait > 0 ? $now + $wait : 0, 'last' => $now];
    }
    ftruncate($handle, 0);
    rewind($handle);
    $written = fwrite($handle, $guard . json_encode($state));
    fclose($handle); // libère le verrou
    if ($written === false || $written === 0) {
        jsonOut(['error' => 'cache_not_writable', 'message' => 'Écriture impossible dans le dossier cache : espace libre du NAS ?'], 500);
    }
    return [$ok, $wait];
}

/** Fichiers cachés, dossiers système Synology (@eaDir…) et corbeille (#recycle). */
function isHidden(string $name): bool
{
    return $name === '' || $name[0] === '.' || $name[0] === '@' || strcasecmp($name, '#recycle') === 0;
}

/**
 * Le JSON impose l'UTF-8 : un chemin contenant un nom mal encodé (anciens
 * fichiers accentués) est transmis en base64, décodé par resolveInside().
 */
function encodePath(string $path): string
{
    return preg_match('//u', $path) ? $path : 'b64:' . base64_encode($path);
}

function displayName(string $name): string
{
    if (!preg_match('//u', $name) && function_exists('mb_convert_encoding')) {
        return mb_convert_encoding($name, 'UTF-8', 'Windows-1252');
    }
    return $name;
}

/**
 * Résout un chemin relatif demandé par le client en chemin réel
 * strictement contenu dans le dossier photos (anti path-traversal,
 * liens symboliques sortants refusés).
 */
function resolveInside(string $baseReal, string $relative): ?string
{
    if (str_starts_with($relative, 'b64:')) {
        $relative = (string)base64_decode(substr($relative, 4), true);
    }
    $relative = str_replace('\\', '/', $relative);
    $relative = trim($relative, '/');
    if (str_contains($relative, "\0")) {
        return null;
    }
    $candidate = $relative === '' ? $baseReal : $baseReal . '/' . $relative;
    $real = realpath($candidate);
    if ($real === false) {
        return null;
    }
    if ($real !== $baseReal && !str_starts_with($real, $baseReal . '/')) {
        return null;
    }
    foreach (explode('/', relativePath($baseReal, $real)) as $part) {
        if ($part !== '' && isHidden($part)) {
            return null;
        }
    }
    return $real;
}

function relativePath(string $baseReal, string $real): string
{
    if ($real === $baseReal) {
        return '';
    }
    return substr($real, strlen($baseReal) + 1);
}

/**
 * Dossiers et photos d'un dossier, dans l'ordre demandé (sort, order). Renvoie
 * null si le dossier est illisible, ou « pending » si des dates restent à lire.
 */
function readFolder(string $baseReal, string $dir, string $cacheDir, string $secret, bool $foldersOnly = false): ?array
{
    $sort = (string)($_GET['sort'] ?? 'auto');
    $descending = ($_GET['order'] ?? 'asc') === 'desc';
    $entries = @scandir($dir);
    if ($entries === false) {
        return null;
    }
    $folders = [];
    $photos = [];
    foreach ($entries as $name) {
        if (isHidden($name)) {
            continue;
        }
        $full = $dir . '/' . $name;
        $isFolder = is_dir($full);
        if (!$isFolder && (!in_array(strtolower(pathinfo($name, PATHINFO_EXTENSION)), KNOWN_IMAGE_EXT, true)
            || ($foldersOnly && $sort !== 'date') || !is_file($full))) {
            continue; // le cache des dates a besoin de toutes les entrées
        }
        $real = realpath($full);
        if ($real === false || ($isFolder && $real !== $baseReal && !str_starts_with($real, $baseReal . '/'))) {
            continue;
        }
        $entry = ['name' => displayName($name), 'key' => sortKey(displayName($name)), 'path' => encodePath(relativePath($baseReal, $real)), 'full' => $full];
        if ($isFolder) {
            $folders[] = $entry;
        } else {
            $photos[] = $entry + ['supported' => isDisplayable($full)];
        }
    }

    if ($sort === 'date') {
        $progress = addDates($baseReal, $dir, $folders, $photos, $cacheDir, $secret);
        if ($progress !== null) {
            return $progress; // lecture à poursuivre : la TV rappelle la même adresse
        }
    }
    $byName = static fn(array $a, array $b): int => strnatcasecmp($a['key'], $b['key']) ?: strcmp($a['path'], $b['path']);
    $compare = match ($sort) {
        'date' => static fn(array $a, array $b): int => strcmp($a['date'], $b['date']) ?: $byName($a, $b),
        default => $byName,
    };
    if ($descending && $sort !== 'auto') {
        $ascending = $compare;
        $compare = static fn(array $a, array $b): int => $ascending($b, $a);
    }
    usort($photos, $compare);
    // Tri automatique : années en ordre décroissant, puis autres dossiers par nom.
    usort($folders, $sort === 'date' || $sort === 'name' ? $compare : static function (array $a, array $b) use ($byName): int {
        $aNum = is_numeric($a['name']);
        $bNum = is_numeric($b['name']);
        if ($aNum && $bNum) {
            return (int)$b['name'] <=> (int)$a['name'];
        }
        return $aNum !== $bNum ? ($aNum ? -1 : 1) : $byName($a, $b);
    });
    return ['folders' => $folders, 'photos' => $photos];
}

/** Photo telle que l'interface l'attend, à partir d'une entrée de readFolder(). */
function photoItem(array $entry): array
{
    return [
        'name' => $entry['name'],
        'path' => $entry['path'],
        'supported' => $entry['supported'],
        'format' => strtolower(pathinfo($entry['full'], PATHINFO_EXTENSION)),
        'version' => $version = (int)@filemtime($entry['full']), // change l'adresse de l'image si le fichier change
    ] + (($date = keptTime($entry['full'], $version)) === $version ? [] : ['date' => $date]);
}

/**
 * Contenu d'un dossier par pages : dossiers puis photos, dans une seule suite.
 * Couvertures et compteurs ne sont calculés que pour la page demandée.
 */
function handleList(string $baseReal, string $cacheDir, string $secret, string $music, bool $explorer, bool $personal): void
{
    $dir = resolveInside($baseReal, (string)($_GET['path'] ?? ''));
    if ($dir === null || !is_dir($dir)) {
        jsonOut(['error' => 'not_found', 'message' => 'Dossier introuvable.'], 404);
    }
    $offset = max(0, (int)($_GET['offset'] ?? 0));
    $limit = min(500, max(1, (int)($_GET['limit'] ?? 200)));
    $content = readFolder($baseReal, $dir, $cacheDir, $secret);
    if ($content === null) {
        jsonOut(['error' => 'unreadable', 'message' => 'Dossier illisible : vérifiez les permissions du groupe http sur le dossier photos.'], 500);
    }
    if (isset($content['pending'])) {
        jsonOut($content);
    }
    ['folders' => $folders, 'photos' => $photos] = $content;

    $items = array_merge($folders, $photos);
    // Retour d'un sous-dossier : prolonger la page jusqu'à lui, par lots entiers.
    $focus = (string)($_GET['focus'] ?? '');
    $position = $focus === '' ? false : array_search($focus, array_column($items, 'path'), true);
    if ($position !== false && $position >= $offset + $limit) {
        $limit = $limit * intdiv($position - $offset + $limit, $limit);
    }

    $pageFolders = [];
    $pagePhotos = [];
    foreach (array_slice($items, $offset, $limit) as $item) {
        if (isset($item['supported'])) {
            $pagePhotos[] = photoItem($item);
        } else {
            $pageFolders[] = [
                'name' => $item['name'],
                'path' => $item['path'],
                'photoCount' => countDirectPhotos($item['full']),
                'cover' => firstPhotoPath($baseReal, $item['full']),
            ];
        }
    }

    $rel = relativePath($baseReal, $dir);
    $breadcrumb = [['name' => 'Photos', 'path' => '']];
    if ($rel !== '') {
        $acc = '';
        foreach (explode('/', $rel) as $part) {
            $acc = $acc === '' ? $part : $acc . '/' . $part;
            $breadcrumb[] = ['name' => displayName($part), 'path' => encodePath($acc)];
        }
    }

    jsonOut([
        'path' => encodePath($rel),
        'breadcrumb' => $breadcrumb,
        'folders' => $pageFolders,
        'photos' => $pagePhotos,
        'totalFolders' => count($folders),
        'totalPhotos' => count($photos),
        'totalSupported' => count(array_filter($photos, static fn(array $p): bool => $p['supported'])),
        'offset' => $offset,
        'hasMore' => $offset + count($pageFolders) + count($pagePhotos) < count($items),
        'appVersion' => APP['version'],
        'music' => $music,
        'explorer' => $explorer, // aucune demande à Synology Photos ici : une panne ne ralentit pas les dossiers
        'personal' => $personal,
    ]);
}

/** Webradio du diaporama, lue par la TV elle-même : adresse du flux, ou '' si elle est désactivée ou invalide. */
function musicUrl(array $config): string
{
    $url = $config['music'] ?? true;
    if ($url === true) {
        return 'https://coderadio-admin-v2.freecodecamp.org/listen/coderadio/radio.mp3';
    }
    $parts = is_string($url) && filter_var($url, FILTER_VALIDATE_URL) ? parse_url($url) : [];
    $valid = in_array(strtolower($parts['scheme'] ?? ''), ['http', 'https'], true) && !isset($parts['user']) && !isset($parts['pass']);
    return $valid ? $url : '';
}

/* ---------------- Diaporama avec sous-dossiers ---------------- */

/**
 * Photos suivantes d'un dossier et de tous ses sous-dossiers : celles du dossier,
 * puis chaque sous-dossier, dans l'ordre du tri. La position (folder, offset)
 * vient de la réponse précédente : un dossier n'est lu que lorsqu'on y arrive.
 */
function handleSlides(string $baseReal, string $cacheDir, string $secret): void
{
    $root = resolveInside($baseReal, (string)($_GET['path'] ?? ''));
    $dir = isset($_GET['folder']) ? resolveInside($baseReal, (string)$_GET['folder']) : $root;
    if ($root === null || !is_dir($root)) {
        jsonOut(['error' => 'not_found', 'message' => 'Dossier introuvable.'], 404);
    }
    if ($dir === null || !is_dir($dir) || !str_starts_with($dir . '/', $root . '/')) {
        jsonOut(['error' => 'not_found', 'message' => 'Le dossier en cours du diaporama a disparu.'], 404);
    }
    $offset = max(0, (int)($_GET['offset'] ?? 0));
    $limit = min(50, max(1, (int)($_GET['limit'] ?? 10)));
    $start = (string)($_GET['start'] ?? '');
    $next = static fn(string $dir, int $offset): array => ['folder' => encodePath(relativePath($baseReal, $dir)), 'offset' => $offset];
    $deadline = microtime(true) + SLIDES_SECONDS;
    $found = [];
    do {
        $content = readFolder($baseReal, $dir, $cacheDir, $secret);
        if (isset($content['pending'])) {
            jsonOut(['photos' => $found, 'next' => $next($dir, $offset) + ($start === '' ? [] : ['start' => $start])] + $content);
        }
        $photos = array_values(array_filter($content['photos'] ?? [], static fn(array $p): bool => $p['supported']));
        if ($start !== '') {
            $offset = (int)array_search($start, array_column($photos, 'path'), true);
            $start = '';
        }
        $page = array_slice($photos, $offset, $limit - count($found));
        array_push($found, ...array_map('photoItem', $page));
        $offset += count($page);
        if ($offset < count($photos)) {
            jsonOut(['photos' => $found, 'next' => $next($dir, $offset)]);
        }
        $following = nextFolder($baseReal, $root, $dir, $content['folders'] ?? [], $cacheDir, $secret);
        if (isset($following['pending'])) {
            jsonOut(['photos' => $found, 'next' => $next($dir, $offset)] + $following);
        }
        $dir = $following['dir'];
        $offset = 0;
    } while ($dir !== null && count($found) < $limit && microtime(true) < $deadline);
    jsonOut(['photos' => $found, 'next' => $dir === null ? null : $next($dir, 0)]);
}

/** Dossier suivant : premier sous-dossier, sinon voisin suivant, sinon celui d'un parent. */
function nextFolder(string $baseReal, string $root, string $dir, array $children, string $cacheDir, string $secret): array
{
    // Un lien ramènerait à un dossier déjà vu, voire à un parent : boucle sans fin.
    $real = static fn(array $folders): array => array_values(array_filter(array_column($folders, 'full'), static fn(string $f): bool => !is_link($f)));
    $children = $real($children);
    if ($children !== []) {
        return ['dir' => $children[0]];
    }
    while ($dir !== $root) {
        $content = readFolder($baseReal, dirname($dir), $cacheDir, $secret, true);
        if (isset($content['pending'])) {
            return $content;
        }
        $siblings = $real($content['folders'] ?? []);
        $position = array_search($dir, $siblings, true);
        if ($position !== false && isset($siblings[$position + 1])) {
            return ['dir' => $siblings[$position + 1]];
        }
        $dir = dirname($dir);
    }
    return ['dir' => null];
}

/** Nom sans accents pour le classement : « Été » avant « Zoo ». */
function sortKey(string $name): string
{
    static $plain = null;
    if ($plain === null) {
        $plain = ['œ' => 'oe', 'Œ' => 'Oe', 'æ' => 'ae', 'Æ' => 'Ae'];
        foreach (['a' => 'àáâãäå', 'c' => 'ç', 'e' => 'èéêë', 'i' => 'ìíîï', 'n' => 'ñ', 'o' => 'òóôõö', 'u' => 'ùúûü', 'y' => 'ýÿ',
            'A' => 'ÀÁÂÃÄÅ', 'C' => 'Ç', 'E' => 'ÈÉÊË', 'I' => 'ÌÍÎÏ', 'N' => 'Ñ', 'O' => 'ÒÓÔÕÖ', 'U' => 'ÙÚÛÜ', 'Y' => 'ÝŸ'] as $letter => $accented) {
            foreach (preg_split('//u', $accented, -1, PREG_SPLIT_NO_EMPTY) as $character) {
                $plain[$character] = $letter;
            }
        }
    }
    // Accents séparés de leur lettre : noms de fichiers venant d'un Mac.
    return (string)preg_replace('/\p{Mn}+/u', '', strtr($name, $plain)) ?: $name;
}

/**
 * Ajoute à chaque élément sa date « AAAA-MM-JJ HH:MM:SS ». Les dates lues sont
 * gardées dans le cache, et relues seulement si le fichier change. Renvoie null
 * quand tout est prêt, ou l'avancement si le temps imparti est écoulé.
 */
function addDates(string $baseReal, string $dir, array &$folders, array &$photos, string $cacheDir, string $secret): ?array
{
    $cacheFile = $cacheDir . '/' . hash_hmac('sha256', 'dates|' . $dir, $secret) . '.json';
    $known = json_decode((string)@file_get_contents($cacheFile), true);
    $known = is_array($known) ? $known : [];
    $dates = [];
    $deadline = microtime(true) + DATE_SCAN_SECONDS;
    $missing = 0;
    $changed = false;
    // Activer l'extension exif fait relire les dates.
    $reader = function_exists('exif_read_data') ? 'exif' : 'nom';
    foreach ([&$folders, &$photos] as $isPhotos => &$entries) {
        foreach ($entries as &$entry) {
            $full = $entry['full'];
            $mtime = (int)filemtime($full);
            $stamp = $mtime . '|' . ($isPhotos ? filesize($full) : 'd') . '|' . $reader;
            $entry['date'] = date('Y-m-d H:i:s', $isPhotos ? keptTime($full, $mtime) : $mtime);
            $cached = $known[$entry['path']] ?? null;
            if (is_array($cached) && $cached[0] === $stamp) {
                $date = $cached[1];
            } elseif (microtime(true) > $deadline) {
                $missing++;
                continue;
            } elseif (!is_readable($full)) {
                continue; // à relire quand les droits seront corrigés
            } else {
                $date = $isPhotos ? photoDate($full) : folderDate($baseReal, $full);
                if ($date === '') {
                    continue; // première photo illisible : même raison
                }
                $changed = true;
            }
            $dates[$entry['path']] = [$stamp, $date];
            $entry['date'] = $date ?? $entry['date'];
        }
        unset($entry);
    }
    unset($entries);

    $saved = !$changed;
    if ($changed) {
        $tmp = $cacheFile . '.' . getmypid() . '.tmp';
        $saved = @file_put_contents($tmp, json_encode($dates)) !== false && @rename($tmp, $cacheFile);
    }
    // Cache non inscriptible : ne pas boucler, garder la date des fichiers restants.
    $total = count($folders) + count($photos);
    return $missing > 0 && $saved ? ['pending' => true, 'done' => $total - $missing, 'total' => $total] : null;
}

/** Date de prise de vue, sinon date inscrite dans le nom, sinon null. */
function photoDate(string $file): ?string
{
    $exif = isHeif($file) ? readHeicExif($file) : readExif($file);
    return takenDate($exif)[2] ?? nameDate(basename($file), false);
}

/** Date au début du nom (« 2024 », « 2024-07 Mariage »), sinon celle de la première photo (« » si elle est illisible). */
function folderDate(string $baseReal, string $dir): ?string
{
    $date = nameDate(basename($dir), true);
    if ($date !== null) {
        return $date;
    }
    $first = firstPhotoPath($baseReal, $dir);
    $file = $first === null ? null : resolveInside($baseReal, $first);
    if ($file !== null && !is_readable($file)) {
        return '';
    }
    return $file === null ? null : photoDate($file) ?? date('Y-m-d H:i:s', keptTime($file, (int)filemtime($file)));
}

/**
 * Date d'un fichier, sans compter une modification faite depuis la TV (edit.php) : une photo sans date de prise de vue
 * garde sa place et sa date. Si le fichier a changé autrement depuis, sa date actuelle est la bonne.
 */
function keptTime(string $file, int $time): int
{
    static $kept = null;
    $kept ??= json_decode(substr((string)@file_get_contents($GLOBALS['cacheDir'] . '/edit-dates.php'), strlen("<?php exit; ?>\n")), true) ?: [];
    $known = $kept['f' . md5($file)] ?? null;
    return is_array($known) && ($known[1] ?? null) === $time && is_int($known[0] ?? null) ? $known[0] : $time;
}

/** Date complète (« IMG_20240714_183205 ») ou, au début d'un nom de dossier, année ou mois. */
function nameDate(string $name, bool $partial): ?string
{
    $year = '((?:19|20)\d\d)';
    $month = '(0[1-9]|1[0-2])';
    $day = '(0[1-9]|[12]\d|3[01])';
    if (preg_match("/(?<!\\d)$year([-_. ]?)$month\\2$day(?:[-_ ]?([01]\\d|2[0-3])([0-5]\\d)([0-5]\\d))?(?!\\d)/", $name, $m)) {
        return "$m[1]-$m[3]-$m[4] " . (isset($m[7]) ? "$m[5]:$m[6]:$m[7]" : '00:00:00');
    }
    if ($partial && preg_match("/^$year(?:[-_. ]?$month)?(?!\\d)/", $name, $m)) {
        return "$m[1]-" . ($m[2] ?? '00') . '-00 00:00:00';
    }
    return null;
}

/** Format lu directement, ou autre image (HEIC…) dont Synology Photos a créé l'aperçu. */
function isDisplayable(string $file): bool
{
    $ext = strtolower(pathinfo($file, PATHINFO_EXTENSION));
    return in_array($ext, SUPPORTED_EXT, true)
        || (in_array($ext, KNOWN_IMAGE_EXT, true) && hasSynologyPreview($file));
}

/** Aperçus JPEG que Synology Photos range dans @eaDir, du plus grand au plus petit. */
function synologyPreviewPaths(string $file): array
{
    $base = dirname($file) . '/@eaDir/' . basename($file) . '/SYNOPHOTO_THUMB_';
    return [$base . 'XL.jpg', $base . 'M.jpg', $base . 'SM.jpg'];
}

/** Présence seulement, sans ouvrir de fichier : appelée pour tout un dossier. */
function hasSynologyPreview(string $file): bool
{
    foreach (synologyPreviewPaths($file) as $preview) {
        if (is_file($preview)) {
            return true;
        }
    }
    return false;
}

/** Plus grand aperçu lisible. */
function synologyPreview(string $file): ?string
{
    foreach (synologyPreviewPaths($file) as $preview) {
        if (is_file($preview) && @getimagesize($preview) !== false) {
            return $preview;
        }
    }
    return null;
}

function countDirectPhotos(string $dir): int
{
    $count = 0;
    $entries = @scandir($dir);
    if ($entries === false) {
        return 0;
    }
    foreach ($entries as $name) {
        if (isHidden($name)) {
            continue;
        }
        if (is_file($dir . '/' . $name) && isDisplayable($dir . '/' . $name)) {
            $count++;
        }
    }
    return $count;
}

function firstPhotoPath(string $baseReal, string $dir): ?string
{
    $entries = @scandir($dir);
    if ($entries === false) {
        return null;
    }
    sort($entries, SORT_NATURAL | SORT_FLAG_CASE);
    foreach ($entries as $name) {
        if (isHidden($name)) {
            continue;
        }
        $full = $dir . '/' . $name;
        if (is_file($full) && isDisplayable($full)) {
            $real = realpath($full);
            return $real === false ? null : encodePath(relativePath($baseReal, $real));
        }
    }
    // Pas de photo directe : chercher un niveau plus bas (année > événement).
    foreach ($entries as $name) {
        if (isHidden($name)) {
            continue;
        }
        $full = $dir . '/' . $name;
        if (is_dir($full)) {
            $found = firstPhotoPath($baseReal, $full);
            if ($found !== null) {
                return $found;
            }
        }
    }
    return null;
}

/**
 * Informations d'une photo, lues à son ouverture seulement :
 * « taken » (date AAAA-MM-JJ ou null) et « details », lignes prêtes à afficher.
 * Une information absente du fichier ne produit pas de ligne.
 */
function handleInfo(string $baseReal, array $map): void
{
    $file = resolveInside($baseReal, (string)($_GET['path'] ?? ''));
    if ($file === null || !is_file($file) || !in_array(strtolower(pathinfo($file, PATHINFO_EXTENSION)), KNOWN_IMAGE_EXT, true)) {
        jsonOut(['error' => 'not_found'], 404);
    }
    $isJpeg = in_array(strtolower(pathinfo($file, PATHINFO_EXTENSION)), ['jpg', 'jpeg'], true);
    $exif = fileExif($file);
    $segments = [];
    $size = @getimagesize($file, $segments);
    $iptc = iptcOf($segments);
    $tags = iptcTags($iptc);

    [$taken, $takenText] = takenDate($exif);

    $dimensions = '';
    if ($size !== false && $size[0] > 0 && $size[1] > 0) {
        [$w, $h] = orientationSwapsSides($isJpeg ? jpegOrientation($file, $exif) : 1) ? [$size[1], $size[0]] : $size;
        $dimensions = "$w × $h";
        if ($w * $h >= 1e6) {
            $dimensions .= ' (' . frenchNumber($w * $h / 1e6) . ' Mpx)';
        }
    }
    $bytes = (int)filesize($file);
    $weight = $bytes >= 1e6 ? frenchNumber($bytes / 1e6) . ' Mo' : max(1, (int)round($bytes / 1e3)) . ' ko';

    $description = descriptionText($exif, $iptc, pathinfo($file, PATHINFO_FILENAME));
    if (strtolower(pathinfo($file, PATHINFO_EXTENSION)) === 'png') {
        [$description, $tags] = pngTexts($file);
    }

    $rows = [
        'Prise de vue' => $takenText,
        'Appareil' => cameraName($exif),
        // Nom du champ selon la version de PHP.
        'Objectif' => metaText($exif['LensModel'] ?? $exif['UndefinedTag:0xA434'] ?? ''),
        'Réglages' => exposureText($exif),
        $dimensions !== '' ? 'Dimensions' : 'Poids' => implode(' · ', array_filter([$dimensions, $weight])),
        'Lieu' => implode(' · ', array_filter([metaText($iptc['2#090'][0] ?? ''), gpsText($exif)])),
        'Description' => $description,
        'Mots-clés' => implode(', ', $tags),
        'Auteur' => metaText($exif['Artist'] ?? '') ?: metaText($iptc['2#080'][0] ?? ''),
    ];
    $details = [];
    foreach ($rows as $label => $value) {
        if ($value !== '') {
            $details[] = ['label' => $label, 'value' => $value] + ($label === 'Mots-clés' ? ['tags' => $tags] : []);
        }
    }
    jsonOut([
        'taken' => $taken,
        'description' => $description,
        'details' => $details,
        'map' => $map['enabled'] && mapPosition($exif) !== null,
        'mapCredit' => $map['credit'],
        'exifAvailable' => function_exists('exif_read_data'),
    ]);
}

/** Bloc IPTC d'une image, d'après les segments lus par getimagesize(). */
function iptcOf(array $segments): array
{
    $iptc = isset($segments['APP13']) ? @iptcparse($segments['APP13']) : false;
    return is_array($iptc) ? $iptc : [];
}

/** Mots-clés écrits dans le fichier, sans doublon. */
function iptcTags(array $iptc): array
{
    return array_values(array_unique(array_filter(array_map('metaText', $iptc['2#025'] ?? []), static fn(string $tag): bool => $tag !== '')));
}

/* ---- Informations données par Synology Photos, espace partagé ou personnel ---- */

/** Lignes communes aux deux espaces, vides si le champ manque. */
function photosRows(array $item): array
{
    $more = is_array($item['additional'] ?? null) ? $item['additional'] : [];
    $text = static fn(mixed $value): string => is_scalar($value) ? metaText((string)$value) : '';
    $exif = is_array($more['exif'] ?? null) ? $more['exif'] : [];
    $time = is_int($item['time'] ?? null) ? $item['time'] : 0;
    $iso = $text($exif['iso'] ?? '');
    $sizes = [(int)($more['resolution']['width'] ?? 0), (int)($more['resolution']['height'] ?? 0)];
    $bytes = is_int($item['filesize'] ?? null) ? $item['filesize'] : 0;
    $address = is_array($more['address'] ?? null) ? $more['address'] : [];
    $town = $text($address['village'] ?? '') ?: $text($address['town'] ?? '') ?: $text($address['city'] ?? '');
    $position = photosPosition($more);
    $rating = is_int($more['rating'] ?? null) ? max(0, min(5, $more['rating'])) : 0;
    return [
        'Prise de vue' => $time === 0 ? '' : takenDate(['DateTimeOriginal' => gmdate('Y:m:d H:i:s', $time)])[1],
        'Appareil' => $text($exif['camera'] ?? ''),
        'Objectif' => $text($exif['lens'] ?? ''),
        'Réglages' => implode(' · ', array_filter([$text($exif['exposure_time'] ?? ''), $text($exif['aperture'] ?? ''),
            ctype_digit($iso) ? "ISO $iso" : $iso, $text($exif['focal_length'] ?? '')])),
        min($sizes) > 0 ? 'Dimensions' : 'Poids' => implode(' · ', array_filter([min($sizes) > 0 ? implode(' × ', $sizes) : '',
            $bytes === 0 ? '' : ($bytes >= 1e6 ? frenchNumber($bytes / 1e6) . ' Mo' : max(1, (int)round($bytes / 1e3)) . ' ko')])),
        'Lieu' => implode(' · ', array_filter([implode(', ', array_filter([$town, $text($address['state'] ?? ''), $text($address['country'] ?? '')])),
            $position === null ? '' : positionText($position)])),
        'Description' => $text($more['description'] ?? ''),
        'Note' => $rating === 0 ? '' : str_repeat('★', $rating) . str_repeat('☆', 5 - $rating),
    ];
}

/** @return array{float, float}|null latitude et longitude */
function photosPosition(array $more): ?array
{
    [$latitude, $longitude] = [$more['gps']['latitude'] ?? null, $more['gps']['longitude'] ?? null];
    if (!is_numeric($latitude) || !is_numeric($longitude) || abs($latitude) > 90 || abs($longitude) > 180 || ((float)$latitude === 0.0 && (float)$longitude === 0.0)) {
        return null;
    }
    return [(float)$latitude, (float)$longitude];
}

/** EXIF d'un JPEG ou d'un HEIC. Le contenu fait foi : un HEIC peut porter l'extension .jpg. */
function fileExif(string $file): array
{
    $isJpeg = in_array(strtolower(pathinfo($file, PATHINFO_EXTENSION)), ['jpg', 'jpeg'], true);
    return isHeif($file) ? readHeicExif($file) : ($isJpeg ? readExif($file) : []);
}

function readExif(string $file): array
{
    $exif = function_exists('exif_read_data') ? @exif_read_data($file) : false;
    return is_array($exif) ? $exif : [];
}

function isHeif(string $file): bool
{
    return substr((string)@file_get_contents($file, false, null, 0, 12), 4, 4) === 'ftyp';
}

/** PHP 8.2 ne lit pas les HEIC : leur bloc EXIF est présenté comme celui d'un JPEG. */
function readHeicExif(string $file): array
{
    if (!function_exists('exif_read_data') || filesize($file) > 64 * 1024 * 1024) {
        return [];
    }
    // Bloc en général au début : lire tout le fichier seulement s'il n'y est pas entier.
    $pattern = '/Exif\0\0(?:II\x2A\0|MM\0\x2A)/';
    $data = (string)@file_get_contents($file, false, null, 0, 512 * 1024);
    $found = preg_match($pattern, $data, $m, PREG_OFFSET_CAPTURE);
    if ((!$found || $m[0][1] + 65533 > strlen($data)) && filesize($file) > strlen($data)) {
        $data = (string)@file_get_contents($file);
        $found = preg_match($pattern, $data, $m, PREG_OFFSET_CAPTURE);
    }
    if (!$found) {
        return [];
    }
    $block = substr($data, $m[0][1], 65533);
    $stream = fopen('php://memory', 'w+b');
    fwrite($stream, "\xFF\xD8\xFF\xE1" . pack('n', strlen($block) + 2) . $block . "\xFF\xDA\0\x02\xFF\xD9");
    rewind($stream);
    $exif = @exif_read_data($stream);
    fclose($stream);
    return is_array($exif) ? $exif : [];
}

/** Texte issu d'une photo : UTF-8 valide, sans caractères de contrôle, longueur bornée. */
function metaText($value): string
{
    if (!is_string($value)) {
        return '';
    }
    $text = displayName(rtrim($value, "\0 "));
    $text = trim((string)preg_replace('/[\p{Cc}\s]+/u', ' ', $text));
    return preg_match('/^.{0,300}/u', $text, $m) ? $m[0] : '';
}

/** Nombre EXIF : entier, ou fraction « 18/10 ». Null si absent ou invalide. */
function exifNumber($value): ?float
{
    if (is_array($value)) {
        $value = reset($value);
    }
    if (is_int($value) || is_float($value)) {
        return (float)$value;
    }
    if (!is_string($value) || !preg_match('~^\s*(-?\d+(?:\.\d+)?)(?:/(-?\d+))?\s*$~', $value, $m)) {
        return null;
    }
    $divisor = isset($m[2]) ? (float)$m[2] : 1.0;
    return $divisor === 0.0 ? null : (float)$m[1] / $divisor;
}

/** « 2,8 », « 50 » : virgule française, sans décimale inutile. */
function frenchNumber(float $value, int $decimals = 1): string
{
    $text = number_format($value, $decimals, ',', '');
    return str_contains($text, ',') ? rtrim(rtrim($text, '0'), ',') : $text;
}

/** [date AAAA-MM-JJ ou null, texte français avec l'heure, date et heure triables ou null]. */
function takenDate(array $exif): array
{
    foreach (['DateTimeOriginal', 'DateTimeDigitized'] as $field) {
        $raw = $exif[$field] ?? '';
        if (!is_string($raw) || !preg_match('/^(\d{4}):(\d{2}):(\d{2})(?: ([01]\d|2[0-3]):([0-5]\d))?/', $raw, $m)
            || !checkdate((int)$m[2], (int)$m[3], (int)$m[1])) {
            continue;
        }
        $months = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
        $day = (int)$m[3] === 1 ? '1er' : (string)(int)$m[3];
        $text = $day . ' ' . $months[(int)$m[2] - 1] . ' ' . $m[1];
        if (isset($m[5])) {
            $text .= " à $m[4]:$m[5]";
        }
        $time = isset($m[5]) && preg_match('/^:[0-5]\d/', substr($raw, 16)) ? substr($raw, 11, 8) : '00:00:00';
        return ["$m[1]-$m[2]-$m[3]", $text, "$m[1]-$m[2]-$m[3] $time"];
    }
    return [null, '', null];
}

/** Marque et modèle, sans répéter la marque (« Canon » + « Canon EOS 80D »). */
function cameraName(array $exif): string
{
    $make = metaText($exif['Make'] ?? '');
    $model = metaText($exif['Model'] ?? '');
    $brand = explode(' ', $make)[0]; // « MARQUE CORPORATION » + « MARQUE X100 »
    if ($model !== '' && $brand !== '' && stripos($model, $brand) === 0) {
        return $model;
    }
    return trim($make . ' ' . $model);
}

/** « 1/250 s · f/1,8 · ISO 100 · 26 mm · flash ». */
function exposureText(array $exif): string
{
    $parts = [];
    $time = exifNumber($exif['ExposureTime'] ?? null);
    if ($time !== null && $time > 0) {
        $parts[] = ($time < 0.4 ? '1/' . round(1 / $time) : frenchNumber($time)) . ' s';
    }
    $aperture = exifNumber($exif['FNumber'] ?? null);
    if ($aperture !== null && $aperture > 0) {
        $parts[] = 'f/' . frenchNumber($aperture);
    }
    $iso = exifNumber($exif['ISOSpeedRatings'] ?? null);
    if ($iso !== null && $iso > 0) {
        $parts[] = 'ISO ' . (int)$iso;
    }
    $focal = exifNumber($exif['FocalLength'] ?? null);
    $focal35 = exifNumber($exif['FocalLengthIn35mmFilm'] ?? null);
    if ($focal !== null && $focal > 0) {
        $text = frenchNumber($focal) . ' mm';
        if ($focal35 !== null && $focal35 > 0 && abs($focal35 - $focal) >= 1) {
            $text .= ' (équiv. ' . (int)$focal35 . ' mm)';
        }
        $parts[] = $text;
    }
    if (is_int($exif['Flash'] ?? null) && ($exif['Flash'] & 1)) {
        $parts[] = 'flash';
    }
    return implode(' · ', $parts);
}

/** [latitude, longitude] en degrés, négatives au sud et à l'ouest, ou null. */
function gpsPosition(array $exif): ?array
{
    $latitude = gpsDegrees($exif['GPSLatitude'] ?? null);
    $longitude = gpsDegrees($exif['GPSLongitude'] ?? null);
    if ($latitude === null || $longitude === null || $latitude > 90 || $longitude > 180
        || ($latitude === 0.0 && $longitude === 0.0)) {
        return null;
    }
    return [
        strtoupper(metaText($exif['GPSLatitudeRef'] ?? '')) === 'S' ? -$latitude : $latitude,
        strtoupper(metaText($exif['GPSLongitudeRef'] ?? '')) === 'W' ? -$longitude : $longitude,
    ];
}

/** Coordonnées « 48,8584° N, 2,2945° E ». */
function gpsText(array $exif): string
{
    $position = gpsPosition($exif);
    return $position === null ? '' : positionText($position);
}

function positionText(array $position): string
{
    [$latitude, $longitude] = $position;
    return frenchNumber(abs($latitude), 4) . '° ' . ($latitude < 0 ? 'S' : 'N') . ', '
        . frenchNumber(abs($longitude), 4) . '° ' . ($longitude < 0 ? 'O' : 'E');
}

function gpsDegrees($parts): ?float
{
    if (!is_array($parts) || count($parts) < 3) {
        return null;
    }
    [$degrees, $minutes, $seconds] = array_map('exifNumber', array_values($parts));
    if ($degrees === null || $degrees < 0) {
        return null;
    }
    return $degrees + ($minutes ?? 0) / 60 + ($seconds ?? 0) / 3600;
}

/** Légende IPTC ou EXIF, hors textes que les appareils et logiciels inscrivent partout. */
function descriptionText(array $exif, array $iptc, string $fileName, bool $whole = false): string
{
    $candidates = [
        $iptc['2#120'][0] ?? '', $exif['ImageDescription'] ?? '', $exif['COMPUTED']['UserComment'] ?? '',
        $iptc['2#005'][0] ?? '', $exif['Title'] ?? '', $exif['Comments'] ?? '', // deux derniers : Windows
    ];
    $automatic = '/^(?:.*\bDIGITAL CAMERA|SAMSUNG CAMERA PICTURES|SONY DSC|DCIM\b.*|EXIF[ _]JPEG.*|binary comment|screenshot'
        . '|untitled|default|(?:created|processed|edited|made) (?:with|by) .*|charset=.*|\{.*|<\?xml.*|<x:.*)\s*$/i';
    foreach ($candidates as $candidate) {
        $text = metaText($candidate);
        if (preg_match('/\p{L}/u', $text) && !preg_match($automatic, $text)
            && strcasecmp(pathinfo($text, PATHINFO_FILENAME), $fileName) !== 0) {
            return $whole ? wholeText($candidate) : $text;
        }
    }
    return '';
}

/** Texte complet pour le modifier : retours à la ligne gardés. */
function wholeText(mixed $text): string
{
    return trim(str_replace(["\r\n", "\r"], "\n", is_string($text) ? displayName(rtrim($text, "\0 ")) : ''));
}

/**
 * Description d'un PNG, dans son bloc XMP ou un bloc de texte « Description », et mots-clés de son bloc XMP.
 * Les données de l'image ne sont pas lues.
 * @return array{string, list<string>}
 */
function pngTexts(string $file, bool $whole = false): array
{
    $handle = @fopen($file, 'rb');
    if ($handle === false || fread($handle, 8) !== "\x89PNG\r\n\x1A\n") {
        return ['', []];
    }
    $found = ['', ''];
    $tags = [];
    while (strlen($head = (string)fread($handle, 8)) === 8) {
        ['size' => $size, 'type' => $type] = unpack('Nsize/a4type', $head);
        if ($type === 'IEND' || $size > 64 * 1024 * 1024) {
            break;
        }
        $text = in_array($type, ['tEXt', 'iTXt'], true) && $size > 0 && $size < 1048576 ? (string)fread($handle, $size) : null;
        fseek($handle, $text === null ? $size + 4 : 4, SEEK_CUR);
        [$name, $value] = explode("\0", $text ?? '', 2) + ['', ''];
        if ($type === 'iTXt') { // compression, méthode, langue et nom traduit avant le texte
            $value = ($value[0] ?? '') === "\0" ? (explode("\0", substr($value, 2), 3)[2] ?? '') : '';
        }
        if ($name === 'XML:com.adobe.xmp' && loadEdit()) {
            ['description' => $found[0], 'tags' => $tags] = xmpTexts([$value]) ?? ['description' => '', 'tags' => []];
        } elseif (strcasecmp($name, 'Description') === 0) {
            $found[1] = $value;
        }
    }
    fclose($handle);
    return [descriptionText(['ImageDescription' => $found[0], 'Title' => $found[1]], [], pathinfo($file, PATHINFO_FILENAME), $whole),
        array_values(array_unique(array_filter(array_map('metaText', $tags), static fn(string $tag): bool => $tag !== '')))];
}

/* ---------------- Carte ---------------- */

/** Réglages facultatifs de config.php. Une éventuelle clé reste ici : jamais envoyée à la TV. */
function mapSettings(array $config): array
{
    $tiles = (string)($config['map_tiles'] ?? 'https://tile.openstreetmap.org/{z}/{x}/{y}.png');
    $valid = preg_match('~^(?:https://|http://127\.0\.0\.1[:/])~', $tiles)
        && str_contains($tiles, '{z}') && str_contains($tiles, '{x}') && str_contains($tiles, '{y}');
    return [
        'enabled' => filter_var($config['map'] ?? true, FILTER_VALIDATE_BOOLEAN) && $valid && extension_loaded('gd'),
        'tiles' => $tiles,
        'credit' => (string)($config['map_credit'] ?? '© OpenStreetMap contributors · openstreetmap.org/copyright'),
        'contact' => (string)preg_replace('/[^\x21-\x7e]/', '', (string)($config['map_contact'] ?? '')),
    ];
}

function mapPosition(array $exif): ?array
{
    $position = gpsPosition($exif);
    return $position === null ? null : mapPixels($position);
}

/** Position en pixels sur la carte du monde au zoom choisi, ou null hors de la projection. */
function mapPixels(array $position): ?array
{
    if (abs($position[0]) > 85.05) {
        return null;
    }
    $world = TILE_SIZE * 2 ** MAP_ZOOM;
    return [
        ($position[1] + 180) / 360 * $world,
        (1 - asinh(tan(deg2rad($position[0]))) / M_PI) / 2 * $world,
    ];
}

/**
 * Petite carte du lieu d'une photo. Le NAS demande les images de fond lui-même :
 * seuls des numéros de tuiles (environ 3 km de côté en France) sortent du réseau,
 * jamais la photo, son nom ni ses coordonnées. Le repère est dessiné ici.
 */
function handleMap(string $baseReal, string $cacheDir, string $secret, array $map): void
{
    $file = resolveInside($baseReal, (string)($_GET['path'] ?? ''));
    if (!$map['enabled'] || $file === null || !is_file($file)
        || !in_array(strtolower(pathinfo($file, PATHINFO_EXTENSION)), KNOWN_IMAGE_EXT, true)) {
        jsonOut(['error' => 'not_found'], 404);
    }
    $position = mapPosition(isHeif($file) ? readHeicExif($file) : readExif($file));
    if ($position === null) {
        jsonOut(['error' => 'no_position'], 404);
    }
    sendMap($position, $cacheDir, $secret, $map);
}

/** $keep à faux : rien n'est écrit dans le cache, et la TV ne garde pas l'image. */
function sendMap(array $position, string $cacheDir, string $secret, array $map, bool $keep = true): never
{
    [$x, $y] = $position;
    $count = 2 ** MAP_ZOOM;
    $left = (int)round($x - MAP_WIDTH / 2);
    $top = max(0, min($count * TILE_SIZE - MAP_HEIGHT, (int)round($y - MAP_HEIGHT / 2)));

    $canvas = imagecreatetruecolor(MAP_WIDTH, MAP_HEIGHT);
    for ($ty = intdiv($top, TILE_SIZE); $ty * TILE_SIZE < $top + MAP_HEIGHT; $ty++) {
        for ($tx = (int)floor($left / TILE_SIZE); $tx * TILE_SIZE < $left + MAP_WIDTH; $tx++) {
            $tile = mapTile((($tx % $count) + $count) % $count, $ty, $cacheDir, $secret, $map, $failure, $keep);
            if ($tile === null) {
                jsonOut(['error' => 'map_unavailable', 'message' => mapFailure($failure)], 503);
            }
            imagecopyresampled($canvas, $tile, $tx * TILE_SIZE - $left, $ty * TILE_SIZE - $top, 0, 0,
                TILE_SIZE, TILE_SIZE, imagesx($tile), imagesy($tile));
        }
    }
    drawPin($canvas, (int)round($x) - $left, (int)round($y) - $top);

    header('Content-Type: image/jpeg');
    header('Cache-Control: ' . ($keep ? 'private, max-age=86400' : 'no-store'));
    imagejpeg($canvas, null, 88);
    exit;
}

/** Repère dont la pointe est au point donné, dessiné en grand puis réduit (bords lisses). */
function drawPin($canvas, int $x, int $y): void
{
    $pin = imagecreatetruecolor(160, 200);
    imagealphablending($pin, false);
    imagefill($pin, 0, 0, imagecolorallocatealpha($pin, 255, 255, 255, 127));
    foreach ([[0, [255, 255, 255]], [10, [214, 40, 40]]] as [$inset, $rgb]) {
        $color = imagecolorallocate($pin, ...$rgb);
        imagefilledpolygon($pin, [14 + $inset, 100, 146 - $inset, 100, 80, 199 - 2 * $inset], $color);
        imagefilledellipse($pin, 80, 78, 150 - 2 * $inset, 150 - 2 * $inset, $color);
    }
    imagefilledellipse($pin, 80, 78, 50, 50, imagecolorallocate($pin, 255, 255, 255));
    imagecopyresampled($canvas, $pin, $x - 16, $y - 40, 0, 0, 32, 40, 160, 200);
}

/**
 * Une tuile, depuis le cache ou le service. Règles d'OpenStreetMap : garder chaque
 * tuile au moins 7 jours (ou selon ses en-têtes), puis demander si elle a changé.
 * Fichier : une ligne JSON (etag, expiration), puis l'image.
 */
function mapTile(int $x, int $y, string $cacheDir, string $secret, array $map, ?string &$failure = null, bool $keep = true): ?GdImage
{
    $url = strtr($map['tiles'], ['{z}' => (string)MAP_ZOOM, '{x}' => (string)$x, '{y}' => (string)$y]);
    $cacheFile = $cacheDir . '/' . hash_hmac('sha256', 'tile|' . $url, $secret) . '.tile';
    [$head, $image] = explode("\n", (string)@file_get_contents($cacheFile), 2) + ['', ''];
    $known = json_decode($head, true);
    $tile = is_array($known) ? decodeTile($image) : null;
    $known = $tile === null ? null : $known; // tuile abîmée : à redemander
    if ($known !== null) {
        if ($keep && (int)@filemtime($cacheFile) < time() - 7 * 86400) {
            @touch($cacheFile); // encore utilisée : pas à nettoyer
        }
        if ((int)($known['expires'] ?? 0) > time()) {
            return $tile;
        }
    }
    $pauseFile = $cacheDir . '/map-pause.lock';
    [$since, $cause] = explode(' ', (string)@file_get_contents($pauseFile), 2) + ['', ''];
    $paused = time() - (int)$since;
    if ($paused >= 0 && $paused < MAP_PAUSE) {
        $failure = $cause;
        return $tile;
    }
    $agent = APP['app'] . '/' . APP['version'] . ($map['contact'] === '' ? '' : ' (+' . $map['contact'] . ')');
    [$status, $headers, $body, $failure] = httpGet($url, $agent, (string)($known['etag'] ?? ''));
    if ($status === 304 && $known !== null) {
        $body = $image;
    } else {
        $fresh = $status === 200 ? decodeTile($body) : null;
        if ($fresh === null) {
            $failure = $failure ?: ($status === 200 ? 'image' : 'http' . $status);
            if ($keep && $failure !== 'extension') { // rien n'est parti : inutile d'attendre
                @file_put_contents($pauseFile, time() . ' ' . $failure);
            }
            return $tile;
        }
        $tile = $fresh;
    }
    if (!$keep) {
        return $tile;
    }
    $seconds = preg_match('/^cache-control:.*\bmax-age=(\d{1,9})/im', $headers, $m) ? (int)$m[1] : 0;
    $etag = preg_match('/^etag:\s*(\S.*?)\s*$/im', $headers, $m) ? $m[1] : (string)($known['etag'] ?? '');
    $tmp = $cacheFile . '.' . getmypid() . '.tmp';
    $head = json_encode(['etag' => $etag, 'expires' => time() + max(7 * 86400, $seconds)], JSON_INVALID_UTF8_SUBSTITUTE);
    if (@file_put_contents($tmp, $head . "\n" . $body) === false || !@rename($tmp, $cacheFile)) {
        @unlink($tmp);
    }
    return $tile;
}

/** L'image d'une tuile, ou null si elle est tronquée, trop grande ou d'un autre type. */
function decodeTile(string $data): ?GdImage
{
    $size = $data === '' ? false : @getimagesizefromstring($data);
    if ($size === false || $size[0] < 64 || $size[0] > 1024 || $size[1] !== $size[0]) {
        return null;
    }
    if ($size[2] === IMAGETYPE_JPEG && !str_contains(substr($data, -64), "\xFF\xD9")) {
        return null; // GD accepterait un JPEG sans sa fin
    }
    return @imagecreatefromstring($data) ?: null;
}

/** Explique un échec d'après son code ; ne cite jamais l'adresse, qui peut contenir une clé. */
function mapFailure(?string $code): string
{
    $code = (string)$code;
    return 'Carte indisponible : ' . match (true) {
        $code === 'extension' => 'cochez l’extension « curl » dans le profil PHP de Web Station.',
        $code === 'dns' => 'le NAS ne trouve pas l’adresse du service de cartes. Vérifiez son serveur DNS.',
        $code === 'connexion' => 'connexion au service de cartes impossible. Vérifiez l’accès du NAS à Internet et le pare-feu.',
        $code === 'delai' => 'le service de cartes n’a pas répondu à temps.',
        $code === 'certificat' => 'le NAS ne peut pas vérifier le certificat du service de cartes.',
        $code === 'image' => 'le service de cartes a envoyé une réponse illisible.',
        str_starts_with($code, 'http') => 'le service de cartes a refusé la demande (code ' . substr($code, 4) . ').',
        default => 'le NAS n’a pas pu joindre le service de cartes' . ($code === '' ? '.' : ' (' . $code . ').'),
    } . ($code === 'extension' ? '' : ' Nouvel essai possible au bout de 3 minutes.');
}

/** Requête sortante : durée et taille limitées, certificat vérifié, aucune redirection. */
function httpGet(string $url, string $agent, string $etag): array
{
    $request = $etag === '' ? [] : ['If-None-Match: ' . $etag];
    $headers = '';
    $body = '';
    if (function_exists('curl_init')) {
        static $curl = null; // même connexion pour toutes les tuiles
        static $reached = false;
        $curl ??= curl_init();
        curl_setopt_array($curl, [
            CURLOPT_URL => $url,
            CURLOPT_USERAGENT => $agent,
            CURLOPT_HTTPHEADER => $request,
            CURLOPT_FOLLOWLOCATION => false,
            CURLOPT_CONNECTTIMEOUT => MAP_TIMEOUT,
            CURLOPT_TIMEOUT => MAP_TIMEOUT,
            CURLOPT_HEADERFUNCTION => static function ($curl, string $line) use (&$headers): int {
                $headers .= $line;
                return strlen($line);
            },
            CURLOPT_WRITEFUNCTION => static function ($curl, string $part) use (&$body): int {
                $body .= $part;
                return strlen($body) > TILE_MAX_BYTES ? 0 : strlen($part);
            },
        ]);
        $ok = curl_exec($curl);
        $reached = $reached || $ok;
        $failure = $ok ? '' : match (curl_errno($curl)) {
            6 => 'dns',
            7 => 'connexion',
            28 => match (true) { // sans réponse : à quelle étape ?
                $reached => 'delai',
                curl_getinfo($curl, CURLINFO_NAMELOOKUP_TIME) <= 0 => 'dns',
                curl_getinfo($curl, CURLINFO_CONNECT_TIME) <= 0 => 'connexion',
                default => 'delai',
            },
            60, 77 => 'certificat',
            default => 'curl ' . curl_errno($curl),
        };
        return [$ok ? (int)curl_getinfo($curl, CURLINFO_RESPONSE_CODE) : 0, $headers, $body, $failure];
    }
    if (!ini_get('allow_url_fopen') || (str_starts_with($url, 'https:') && !extension_loaded('openssl'))) {
        return [0, '', '', 'extension'];
    }
    $warnings = '';
    set_error_handler(static function (int $level, string $message) use (&$warnings): bool {
        $warnings .= $message;
        return true;
    });
    $context = stream_context_create(['http' => [
        'user_agent' => $agent, 'header' => $request, 'timeout' => MAP_TIMEOUT, 'follow_location' => 0, 'ignore_errors' => true,
    ]]);
    $begin = microtime(true);
    $body = file_get_contents($url, false, $context, 0, TILE_MAX_BYTES);
    restore_error_handler();
    $headers = implode("\n", $http_response_header ?? []);
    $failure = $body !== false ? '' : match (true) {
        str_contains($warnings, 'getaddrinfo') => 'dns',
        str_contains($warnings, 'certificate verify failed') => 'certificat',
        microtime(true) - $begin >= MAP_TIMEOUT => 'delai',
        default => 'connexion',
    };
    return [$body !== false && preg_match('~^HTTP/\S+ (\d{3})~', $headers, $m) ? (int)$m[1] : 0, $headers, (string)$body, $failure];
}

/**
 * Attend l'un des emplacements de redimensionnement. Le verrou est libéré
 * à la fin de la requête.
 */
function acquireResizeSlot(string $cacheDir)
{
    for ($i = 0; $i < MAX_PARALLEL_RESIZES; $i++) {
        $handle = @fopen($cacheDir . '/resize-' . $i . '.lock', 'c');
        if ($handle !== false && flock($handle, LOCK_EX | LOCK_NB)) {
            return $handle;
        }
    }
    $handle = @fopen($cacheDir . '/resize-' . random_int(0, MAX_PARALLEL_RESIZES - 1) . '.lock', 'c');
    if ($handle !== false) {
        flock($handle, LOCK_EX);
    }
    return $handle;
}

function handleImage(string $baseReal, string $cacheDir, string $secret, array $allowedWidths, int $defaultWidth): void
{
    $relative = (string)($_GET['path'] ?? '');
    $file = resolveInside($baseReal, $relative);
    if ($file === null || !is_file($file)) {
        jsonOut(['error' => 'not_found'], 404);
    }
    $ext = strtolower(pathinfo($file, PATHINFO_EXTENSION));
    if (!in_array($ext, SUPPORTED_EXT, true)) {
        $preview = in_array($ext, KNOWN_IMAGE_EXT, true) ? synologyPreview($file) : null;
        if ($preview === null) {
            jsonOut(['error' => 'unsupported_format', 'message' => 'Format ' . $ext . ' : aucun aperçu créé par Synology Photos.'], 415);
        }
        [$file, $ext] = [$preview, 'jpg'];
    }

    $width = (int)($_GET['w'] ?? $defaultWidth);
    if (!in_array($width, $allowedWidths, true)) {
        $width = $defaultWidth;
    }

    $info = @getimagesize($file);
    $budget = decodeBudget();
    // Illisible (HEIC nommé .jpg…) ou trop grande pour la mémoire de PHP :
    // partir de l'aperçu Synology.
    if ($info === false || ($width !== 0 && $info[0] * $info[1] * 4 > $budget)) {
        $preview = synologyPreview($file);
        $previewInfo = $preview === null ? false : @getimagesize($preview);
        if ($previewInfo !== false) {
            [$file, $ext, $info] = [$preview, 'jpg', $previewInfo];
        }
    }
    if ($info === false) {
        jsonOut(['error' => 'unreadable_image', 'message' => unreadableReason($file)], 500);
    }
    [$srcW, $srcH] = $info;

    // Original demandé, ou image déjà plus petite que la cible : servir tel quel.
    $orientation = exifOrientation($file, $ext);
    if ($width === 0 || (max($srcW, $srcH) <= $width && $orientation === 1)) {
        serveFile($file, $info['mime'] ?? 'image/jpeg');
    }

    // Nom signé : impossible à deviner si le serveur expose le dossier cache.
    // L'orientation en fait partie : une image mise en cache sans rotation
    // (version précédente, extension exif inactive) est remplacée sans vider le cache.
    $cacheKey = hash_hmac('sha256', $file . '|' . filemtime($file) . '|' . filesize($file) . '|' . $width
        . ($orientation === 1 ? '' : '|o' . $orientation), $secret);
    $cacheFile = $cacheDir . '/' . $cacheKey . '.jpg';
    serveCached($cacheFile);

    if (!extension_loaded('gd')) {
        // Sans GD, on sert l’original : lent mais fonctionnel.
        serveFile($file, $info['mime'] ?? 'image/jpeg');
    }

    $slot = acquireResizeSlot($cacheDir);
    clearstatcache();
    serveCached($cacheFile); // générée pendant l'attente

    // GD utilise 4 octets par pixel : au-delà du budget, se contenter de la
    // miniature incluse dans le JPEG, ou servir l'original en plein écran.
    $img = false;
    if ($srcW * $srcH * 4 <= $budget) {
        $img = match ($info[2]) {
            IMAGETYPE_JPEG => @imagecreatefromjpeg($file),
            IMAGETYPE_PNG => @imagecreatefrompng($file),
            IMAGETYPE_WEBP => function_exists('imagecreatefromwebp') ? @imagecreatefromwebp($file) : false,
            IMAGETYPE_GIF => @imagecreatefromgif($file),
            default => false,
        };
    }
    if ($img === false && $width <= 640 && $info[2] === IMAGETYPE_JPEG && function_exists('exif_thumbnail')) {
        $embedded = @exif_thumbnail($file);
        $img = is_string($embedded) && $embedded !== '' ? @imagecreatefromstring($embedded) : false;
    }
    if ($img === false) {
        serveFile($file, $info['mime'] ?? 'image/jpeg');
    }

    $w = imagesx($img);
    $h = imagesy($img);
    if (max($w, $h) > $width) {
        $scale = $width / max($w, $h);
        $newW = max(1, (int)round($w * $scale));
        $newH = max(1, (int)round($h * $scale));
        $resized = imagescale($img, $newW, $newH, IMG_BILINEAR_FIXED);
        if ($resized !== false) {
            imagedestroy($img);
            $img = $resized;
        }
    }

    // Rotation après réduction : bien moins de mémoire et de calcul.
    $img = applyOrientation($img, $orientation);

    $tmp = $cacheFile . '.' . getmypid() . '.tmp';
    if (@imagejpeg($img, $tmp, 82)) {
        @rename($tmp, $cacheFile);
    } else {
        @unlink($tmp);
    }
    imagedestroy($img);

    serveCached($cacheFile);
    serveFile($file, $info['mime'] ?? 'image/jpeg');
}

/**
 * Octets disponibles pour décoder une image. Le profil PHP du NAS peut interdire
 * de relever memory_limit : dépasser la limite réelle donnerait une image vide.
 */
function decodeBudget(): int
{
    if (function_exists('ini_set')) {
        @ini_set('memory_limit', '320M');
    }
    $limit = ini_parse_quantity((string)ini_get('memory_limit'));
    $reserve = 24 * 1024 * 1024; // image réduite, rotation et le reste du script
    return $limit <= 0 ? MAX_DECODED_BYTES : max(0, min(MAX_DECODED_BYTES, $limit - $reserve));
}

/** Cause affichée à la place d'une photo impossible à lire. */
function unreadableReason(string $file): string
{
    if (!is_readable($file)) {
        return 'Lecture refusée : donnez au groupe http le droit de lire ce fichier.';
    }
    if (filesize($file) === 0) {
        return 'Fichier vide (0 octet) : copie incomplète ?';
    }
    if (isHeif($file)) {
        return 'Photo HEIC, sans aperçu créé par Synology Photos.';
    }
    return 'Fichier abîmé ou qui n’est pas une image.';
}

function exifOrientation(string $file, string $ext): int
{
    return $ext === 'jpg' || $ext === 'jpeg' ? jpegOrientation($file, readExif($file)) : 1;
}

/** Orientation EXIF de 1 à 8 ; 1 (aucune correction) si absente ou invalide. */
function jpegOrientation(string $file, array $exif): int
{
    $orientation = (int)(exifNumber($exif['Orientation'] ?? null) ?? readOrientationTag($file));
    return $orientation >= 1 && $orientation <= 8 ? $orientation : 1;
}

/**
 * Lit la seule orientation directement dans l'en-tête du JPEG : la rotation
 * fonctionne ainsi même sans l'extension exif, ou si elle rejette le fichier.
 */
function readOrientationTag(string $file): ?int
{
    $handle = @fopen($file, 'rb');
    if ($handle === false) {
        return null;
    }
    $exif = null;
    if (fread($handle, 2) === "\xFF\xD8") {
        $padding = 0;
        // Segments « FF type longueur données », jusqu'au début de l'image (DA).
        while (strlen($head = (string)fread($handle, 4)) === 4 && $head[0] === "\xFF" && $head[1] !== "\xDA") {
            if ($head[1] === "\xFF") {
                if (++$padding > 64) {
                    break; // fichier abîmé ou piégé
                }
                fseek($handle, -3, SEEK_CUR); // octet de bourrage avant le segment
                continue;
            }
            $length = unpack('n', $head, 2)[1] - 2;
            if ($length < 0) {
                break;
            }
            $data = $length > 0 ? (string)stream_get_contents($handle, $length) : '';
            if ($head[1] === "\xE1" && str_starts_with($data, "Exif\0\0")) {
                $exif = substr($data, 6);
                break;
            }
        }
    }
    fclose($handle);
    if ($exif === null || strlen($exif) < 8) {
        return null;
    }
    [$short, $long] = str_starts_with($exif, 'II') ? ['v', 'V'] : ['n', 'N'];
    $ifd = unpack($long, $exif, 4)[1];
    if ($ifd + 2 > strlen($exif)) {
        return null;
    }
    $count = unpack($short, $exif, $ifd)[1];
    for ($i = 0, $entry = $ifd + 2; $i < $count && $entry + 12 <= strlen($exif); $i++, $entry += 12) {
        if (unpack($short, $exif, $entry)[1] === 0x0112) {
            return unpack($short, $exif, $entry + 8)[1];
        }
    }
    return null;
}

/** Orientations qui échangent largeur et hauteur (quart de tour). */
function orientationSwapsSides(int $orientation): bool
{
    return $orientation >= 5;
}

function applyOrientation($img, int $orientation)
{
    // Orientations 2, 4, 5 et 7 : image en miroir.
    if (in_array($orientation, [2, 5, 7], true)) {
        imageflip($img, IMG_FLIP_HORIZONTAL);
    } elseif ($orientation === 4) {
        imageflip($img, IMG_FLIP_VERTICAL);
    }
    // Angles GD : sens inverse des aiguilles d'une montre.
    $angle = [3 => 180, 5 => 90, 6 => -90, 7 => -90, 8 => 90][$orientation] ?? 0;
    $rotated = $angle === 0 ? false : imagerotate($img, $angle, 0);
    if ($rotated === false) {
        return $img;
    }
    imagedestroy($img);
    return $rotated;
}

/**
 * Sert une image du cache, ou rend la main si elle n'y est pas (ou plus : le
 * nettoyage peut la supprimer à tout moment, le fichier ouvert reste lisible).
 */
function serveCached(string $file): void
{
    $handle = @fopen($file, 'rb');
    if ($handle === false) {
        return;
    }
    $stat = fstat($handle);
    if ($stat['size'] === 0) {
        fclose($handle);
        return;
    }
    // La date du fichier indique sa dernière utilisation, à une semaine près
    // (bien moins que le minimum de cache_days).
    if ($stat['mtime'] < time() - 7 * 86400) {
        @touch($file);
    }
    // Sans date : le nom dépend déjà de la version de la photo.
    $etag = '"' . md5(basename($file) . '|' . $stat['size']) . '"';
    header('ETag: ' . $etag);
    header('Cache-Control: private, max-age=604800');
    if (($_SERVER['HTTP_IF_NONE_MATCH'] ?? '') === $etag) {
        http_response_code(304);
        exit;
    }
    header('Content-Type: image/jpeg');
    header('Content-Length: ' . $stat['size']);
    fpassthru($handle);
    exit;
}

/* ---------------- Nettoyage du cache ---------------- */

/** Réglage « cache_days » : 0 désactive, 30 au minimum, 180 si la valeur est invalide. */
function cacheDays($value): int
{
    $days = filter_var($value, FILTER_VALIDATE_INT, ['options' => ['min_range' => 0]]);
    return $days === false ? 180 : ($days === 0 ? 0 : max(30, $days));
}

/** Une date future (horloge du NAS déréglée) ne compte pas. */
function cleanedToday(string $state): bool
{
    $age = time() - (int)$state;
    return $age >= 0 && $age < 86400;
}

/** Au plus une fois par jour, après l'envoi de la liste d'un dossier. */
function scheduleCleanup(string $photosReal, string $cacheDir, int $days): void
{
    if ($days === 0 || cleanedToday((string)@file_get_contents($cacheDir . '/cleanup.lock'))) {
        return;
    }
    register_shutdown_function(static function () use ($photosReal, $cacheDir, $days): void {
        $released = function_exists('fastcgi_finish_request') && fastcgi_finish_request();
        cleanCache($photosReal, $cacheDir, $days, $released ? CLEANUP_SECONDS : CLEANUP_SECONDS_WAITING);
    });
}

/**
 * Supprime les images et fonds de carte non servis depuis $days jours, et, après un jour,
 * les résultats de Synology Photos (.php) et les écritures interrompues. Seuls ces noms exacts sont concernés, directement
 * dans le dossier cache : tout autre fichier est laissé intact. Un passage trop court reprend au suivant.
 */
function cleanCache(string $photosReal, string $cacheDir, int $days, float $seconds): void
{
    $cacheReal = realpath($cacheDir);
    // Dossier cache mal réglé, mêlé aux photos : ne rien supprimer.
    if ($cacheReal === false || str_starts_with($cacheReal . '/', $photosReal . '/')
        || str_starts_with($photosReal . '/', $cacheReal . '/')) {
        return;
    }
    $lock = @fopen($cacheReal . '/cleanup.lock', 'c+');
    if ($lock === false || !flock($lock, LOCK_EX | LOCK_NB)) {
        return;
    }
    // Contenu : date du dernier passage, puis début du nom où reprendre. Jamais le nom
    // entier : Nginx peut servir ce fichier, et ce nom suffirait à lire l'image sans PIN.
    $state = (string)stream_get_contents($lock);
    if (cleanedToday($state)) {
        return;
    }
    $resume = explode(' ', $state)[1] ?? '';
    $writeState = static function (string $position) use ($lock): void {
        ftruncate($lock, 0);
        rewind($lock);
        fwrite($lock, time() . ' ' . $position);
        fflush($lock);
    };
    $writeState($resume); // un passage interrompu ne recommence pas à chaque liste

    $deadline = microtime(true) + $seconds;
    $now = time();
    foreach (@scandir($cacheReal) ?: [] as $name) {
        if (strcmp($name, $resume) < 0 || !preg_match('/^[0-9a-f]{64}(?:\.(?:jpg|tile|session\.php)|(\.php|\.(?:jpg|json|tile)\.\d+\.tmp|(?:\.session)?\.php\.\d+\.tmp\.php))$/D', $name, $m)) {
            continue;
        }
        if (microtime(true) > $deadline) {
            $writeState(substr($name, 0, 8));
            return;
        }
        $file = $cacheReal . '/' . $name;
        $maxAge = isset($m[1]) ? 86400 : $days * 86400;
        clearstatcache(true, $file);
        if (!is_link($file) && is_file($file) && (int)@filemtime($file) < $now - $maxAge) {
            @unlink($file);
        }
    }
    $writeState('');
}

function serveFile(string $file, string $mime): void
{
    $size = filesize($file);
    $etag = '"' . md5($file . '|' . filemtime($file) . '|' . $size) . '"';
    if (($_SERVER['HTTP_IF_NONE_MATCH'] ?? '') === $etag) {
        http_response_code(304);
        exit;
    }
    header('Content-Type: ' . $mime);
    header('Content-Length: ' . $size);
    header('ETag: ' . $etag);
    header('Cache-Control: private, max-age=3600');
    readfile($file);
    exit;
}
