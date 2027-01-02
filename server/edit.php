<?php
/*
 * Modifier les textes d'une photo depuis la TV : qui en a le droit, et comment ne rien perdre.
 * Chargé par api.php ; ouvert directement, ce fichier ne fait rien.
 *
 * L'application n'écrit jamais dans le dossier photo. Synology Photos enregistre le texte et l'écrit lui-même dans
 * le fichier. Avant : copie de l'original. Après : relecture, et contrôle que l'image n'a pas changé.
 */
declare(strict_types=1);

const EDIT_COOKIE = '__Host-photos_edit';
const EDIT_UNLOCKED = 1800;      // durée du code de modification sur un appareil (secondes)
const EDIT_BODY_MAX = 16384;
const EDIT_TEXT_MAX = 1000;      // caractères
const EDIT_TAG_MAX = 60;         // caractères d'un mot-clé
const EDIT_TAG_CUT = [56, 64];   // octets : un mot-clé IPTC en a 64 au plus ; coupé, il perd aussi ses espaces et son dernier caractère
const EDIT_TAGS_MAX = 20;        // mots-clés ajoutés ou retirés en une fois
const EDIT_CHECK_SECONDS = 4.0;  // vérification au démarrage, en tout
const EDIT_RIGHT_AGE = 600;
const EDIT_REFUSED_AGE = 60;     // droit tout juste donné au compte : ne pas attendre dix minutes
const EDIT_READ_SECONDS = 4.0;
const EDIT_WRITE_SECONDS = 9.0;
const EDIT_SEND_SECONDS = 20.0;  // tous les envois d'une modification : la TV attend 60 s en tout
const EDIT_LOCK_SECONDS = 5.0;
const EDIT_FILE_SECONDS = 4.0;   // attente du fichier avant de répondre ; la TV redemande ensuite
const EDIT_STABLE_SECONDS = 1.0; // un fichier inchangé pendant ce temps n'est plus en cours d'écriture
const EDIT_UNREADABLE = 60;      // un fichier qui ne change plus et reste impossible à contrôler est un écart après ce délai
const EDIT_BUSY = 60;            // attente avant de modifier de nouveau une photo pas encore contrôlée
const EDIT_SETTLE_SECONDS = 4.0; // contrôles restés en attente, tous ensemble, avant une nouvelle modification
const EDIT_LATE = 86400;         // un fichier pas encore modifié reste surveillé pendant ce temps
const EDIT_FILE_MAX = 64 * 1024 * 1024;
const EDIT_COPY_DAYS = 30;
const EDIT_COPIES_MAX = 2 * 1024 * 1024 * 1024;
const EDIT_DISK_FREE = 1024 * 1024 * 1024; // place à laisser sur le volume
const EDIT_JOURNAL_MAX = 1024 * 1024;
const EDIT_GUARD = "<?php exit; ?>\n"; // Nginx ignore .htaccess : ouvert, le fichier ne montre rien
const EDIT_SUSPENDED = 'modifications-suspendues.txt';
// Formats modifiables, et ceux dont Synology Photos modifie aussi le fichier.
const EDIT_KINDS = ['jpg' => 'jpeg', 'jpeg' => 'jpeg', 'png' => 'png', 'webp' => 'webp', 'gif' => 'gif'];
const EDIT_WRITTEN_KINDS = ['jpeg', 'png'];
// Photo animée, HDR, profondeur, panorama : ces repères relient plusieurs images, et Synology Photos récrit ce bloc.
const EDIT_LINKED_IMAGES = ['http://ns.google.com/photos/', 'http://ns.adobe.com/hdr-gain-map/', 'http://ns.apple.com/HDRGainMap/'];
const EDIT_LINKED_BLOCK = 'urn:iso:std:iso:ts:21496'; // HDR sans XMP
// Seconde image placée après la principale (HDR d'iPhone) : ses propres repères suffisent.
const EDIT_LINKED_AFTER = ['http://ns.google.com/photos/', 'http://ns.adobe.com/hdr-gain-map/', 'http://ns.apple.com/', EDIT_LINKED_BLOCK];
const XMP_TEXTS = ['http://purl.org/dc/elements/1.1/:description' => 'description', 'http://purl.org/dc/elements/1.1/:subject' => 'tags'];

/** Refus ou panne à montrer sur la TV. */
final class EditError extends RuntimeException
{
    public function __construct(public readonly string $reason, string $message, public readonly int $status = 502, public readonly array $more = [])
    {
        parent::__construct($message);
    }
}

/* ---------------- Qui peut modifier, et quoi ---------------- */

final class EditSettings
{
    /** @var list<string> chemins réels */
    public readonly array $folders;
    public readonly string $hash; // vide : pas de code de modification, donc rien n'est modifiable

    public function __construct(public readonly array $config, public readonly string $photosReal, public readonly string $cacheDir, public readonly string $pinHash)
    {
        $folders = [];
        foreach (is_array($config['edit_folders'] ?? null) ? $config['edit_folders'] : [] as $folder) {
            $name = is_string($folder) ? trim(str_replace('\\', '/', trim($folder)), '/') : '';
            // « . » et « .. » sont refusés avec les noms cachés : le dossier photo entier ne peut pas être dans la liste.
            if ($name === '' || str_starts_with($name, 'b64:') || array_filter(explode('/', $name), isHidden(...)) !== []) {
                continue;
            }
            $real = resolveInside($photosReal, $name);
            if ($real !== null && $real !== $photosReal && is_dir($real)) {
                $folders[] = $real;
            }
        }
        $this->folders = array_values(array_unique($folders));
        $hash = is_string($config['edit_hash'] ?? null) ? $config['edit_hash'] : '';
        $this->hash = password_get_info($hash)['algo'] !== null && $hash !== $pinHash && $hash !== EXAMPLE_PIN_HASH ? $hash : '';
    }

    /** Sans dossier, sans compte ou en http://, l'application reste exactement celle qui ne modifie rien. */
    public function active(): bool
    {
        return $this->folders !== [] && isHttps() && array_key_exists('synology_account', $this->config);
    }

    /** Comparaison par dossier entier : « Vacances » n'ouvre pas « Vacances 2 ». */
    public function covers(string $file): bool
    {
        return array_filter($this->folders, static fn(string $folder): bool => str_starts_with($file, $folder . '/')) !== [];
    }

    public function suspended(): bool
    {
        $file = $this->cacheDir . '/' . EDIT_SUSPENDED;
        clearstatcache(true, $file);
        return file_exists($file);
    }

    /** Lié aux deux codes : changer l'un ou l'autre redemande le code de modification partout. */
    private function key(): string
    {
        return hash('sha256', 'photos-tv-edit|' . $this->hash . '|' . $this->pinHash);
    }

    public function unlocked(): bool
    {
        $cookie = $_COOKIE[EDIT_COOKIE] ?? '';
        return $this->hash !== '' && is_string($cookie) && preg_match('/^(\d{1,12})\.([0-9a-f]{64})$/D', $cookie, $m) === 1
            && hash_equals(hash_hmac('sha256', $m[1], $this->key()), $m[2])
            && (int)$m[1] > time() && (int)$m[1] <= time() + EDIT_UNLOCKED;
    }

    public function unlock(): void
    {
        $expires = time() + EDIT_UNLOCKED;
        sendEditCookie($expires . '.' . hash_hmac('sha256', (string)$expires, $this->key()), $expires);
    }
}

function sendEditCookie(string $value, int $expires): void
{
    setcookie(EDIT_COOKIE, $value, ['expires' => $expires, 'path' => '/', 'secure' => true, 'httponly' => true, 'samesite' => 'Strict']);
}

/* ---------------- Ce que contient un fichier ---------------- */

/** Empreinte d'une partie du fichier, sans la recopier en mémoire. */
function partHash(string $raw, int $from, int $length): string
{
    $hash = hash_init('sha256');
    for ($end = $from + $length; $from < $end; $from += 1048576) {
        hash_update($hash, substr($raw, $from, min(1048576, $end - $from)));
    }
    return hash_final($hash);
}

/**
 * Blocs d'un JPEG. « image » : empreinte de tout ce qui n'est pas une information annexe ; « end » : fin de l'image,
 * null si seul le début a été demandé. Null si le fichier est incomplet ou abîmé.
 * @return array{segments: list<array{int, string}>, image: string, end: ?int}|null
 */
function jpegParts(string $raw, bool $startOnly): ?array
{
    [$segments, $image, $at, $size] = [[], '', 2, strlen($raw)];
    while (str_starts_with($raw, "\xFF\xD8") && $at + 2 <= $size && $raw[$at] === "\xFF") {
        $marker = ord($raw[$at + 1]);
        if ($marker === 0xFF) { // remplissage permis
            $at++;
            continue;
        }
        if ($marker === 0xD9) {
            return ['segments' => $segments, 'image' => $image === '' ? '' : hash('sha256', $image), 'end' => $at + 2];
        }
        if ($at + 4 > $size) {
            return null;
        }
        $length = unpack('n', $raw, $at + 2)[1];
        if ($length < 2 || $at + 2 + $length > $size) {
            return null;
        }
        if (($marker >= 0xE0 && $marker <= 0xEF) || $marker === 0xFE) {
            $segments[] = [$marker, substr($raw, $at + 4, $length - 2)];
            $at += 2 + $length;
            continue;
        }
        if ($marker === 0xDA && $startOnly) {
            return ['segments' => $segments, 'image' => '', 'end' => null];
        }
        $start = $at;
        $at += 2 + $length;
        if ($marker === 0xDA) { // données compressées, jusqu'au marqueur suivant
            while (($at = strpos($raw, "\xFF", $at)) !== false && $at + 1 < $size && ($raw[$at + 1] === "\0" || (ord($raw[$at + 1]) >= 0xD0 && ord($raw[$at + 1]) <= 0xD7))) {
                $at += 2;
            }
            if ($at === false) {
                return null;
            }
        }
        $image .= partHash($raw, $start, $at - $start);
    }
    return null;
}

/**
 * Blocs d'un PNG. « texts » : textes des autres blocs, un par un ; « xmp » : bloc XMP, faux s'il est compressé.
 * @return array{image: string, end: int, texts: list<string>, xmp: string|false, animated: bool}|null
 */
function pngParts(string $raw): ?array
{
    [$at, $image, $texts, $xmp, $animated] = [8, '', [], '', false];
    while (str_starts_with($raw, "\x89PNG\r\n\x1A\n") && $at + 12 <= strlen($raw)) {
        $length = unpack('N', $raw, $at)[1];
        $type = substr($raw, $at + 4, 4);
        if ($at + 12 + $length > strlen($raw)) {
            return null;
        }
        if (in_array($type, ['IHDR', 'PLTE', 'IDAT', 'tRNS', 'iCCP', 'gAMA', 'cHRM', 'sRGB', 'cICP'], true)) {
            $image .= $type . partHash($raw, $at + 8, $length);
        } else {
            $text = substr($raw, $at + 8, $length);
            if (str_starts_with($text, "XML:com.adobe.xmp\0")) {
                // Après le nom : compression, méthode, langue et nom traduit, séparés par des octets nuls.
                $xmp = ($text[18] ?? '') === "\0" ? (explode("\0", substr($text, 20), 3)[2] ?? false) : false;
            } elseif (in_array($type, ['tEXt', 'iTXt', 'eXIf'], true)) {
                array_push($texts, ...explode("\0", $text)); // nom, texte et octets de service, séparés par des octets nuls
            }
        }
        $animated = $animated || $type === 'acTL';
        $at += 12 + $length;
        if ($type === 'IEND') {
            return ['image' => hash('sha256', $image), 'end' => $at, 'texts' => $texts, 'xmp' => $xmp, 'animated' => $animated];
        }
    }
    return null;
}

/** Bloc XMP d'un JPEG, suites comprises, à lire séparément. Null s'il manque un morceau. */
function jpegXmp(array $segments): ?array
{
    $packets = [];
    $extended = [];
    foreach ($segments as [$marker, $data]) {
        if ($marker === 0xE1 && str_starts_with($data, "http://ns.adobe.com/xap/1.0/\0")) {
            $packets[] = substr($data, 29);
        } elseif ($marker === 0xE1 && str_starts_with($data, "http://ns.adobe.com/xmp/extension/\0")) {
            if (strlen($data) < 75) {
                return null;
            }
            ['size' => $size, 'from' => $from] = unpack('Nsize/Nfrom', $data, 67);
            $extended[substr($data, 35, 32)][$from] = [$size, substr($data, 75)];
        }
    }
    foreach ($extended as $pieces) {
        ksort($pieces);
        $whole = '';
        foreach ($pieces as $from => [$size, $piece]) {
            if ($from !== strlen($whole)) {
                return null;
            }
            $whole .= $piece;
        }
        if (strlen($whole) !== $size) {
            return null;
        }
        $packets[] = $whole;
    }
    return $packets;
}

/**
 * Description (« » si elle manque) et mots-clés lus dans un bloc XMP, ou null si la photo ne doit pas être modifiée :
 * bloc illisible, ou qui relie plusieurs images. Les espaces de noms comptent, pas leurs abréviations.
 * @return array{description: string, tags: list<string>}|null
 */
function xmpTexts(array $packets): ?array
{
    $found = ['description' => '', 'tags' => []];
    foreach ($packets as $packet) {
        $packet = trim($packet, "\0 \t\r\n");
        if ($packet === '') {
            continue;
        }
        if (!function_exists('xml_parser_create_ns') || preg_match('/<!(?:DOCTYPE|ENTITY)/i', $packet)) {
            return null;
        }
        $linked = false;
        $field = '';  // champ où l'on se trouve
        $depth = 0;   // 2 : dans sa liste, 3 : dans un de ses textes
        $values = ['description' => [], 'tags' => []];
        $see = static function (string $name) use (&$linked): void {
            foreach (EDIT_LINKED_IMAGES as $space) {
                $linked = $linked || stripos($name, $space) !== false;
            }
        };
        $parser = xml_parser_create_ns('UTF-8', ':');
        xml_parser_set_option($parser, XML_OPTION_CASE_FOLDING, 0);
        xml_set_element_handler($parser, static function ($parser, string $name, array $attributes) use ($see, &$field, &$depth, &$values): void {
            $see($name);
            foreach ($attributes as $attribute => $value) {
                $see((string)$attribute);
            }
            $field = $depth === 0 ? XMP_TEXTS[$name] ?? '' : $field;
            $depth += (int)($field !== '');
            if ($depth === 3) {
                $values[$field][] = '';
            }
        }, static function () use (&$depth, &$field): void {
            $depth = max(0, $depth - 1);
            $field = $depth === 0 ? '' : $field;
        });
        xml_set_character_data_handler($parser, static function ($parser, string $data) use (&$field, &$depth, &$values): void {
            if ($depth >= 3) {
                $values[$field][array_key_last($values[$field])] .= $data;
            }
        });
        $see($packet); // déclaré sans être utilisé
        if (xml_parse($parser, $packet, true) !== 1 || $linked) {
            return null;
        }
        $found['description'] = $found['description'] === '' ? implode('', $values['description']) : $found['description'];
        array_push($found['tags'], ...$values['tags']);
    }
    return $found;
}

/** Mot-clé de la liste égal à celui-ci sans compter les majuscules ; « été » et « ete » restent différents. */
function tagIn(array $names, string $name): ?string
{
    foreach ($names as $one) {
        if ($one === $name || preg_match('/^' . preg_quote($name, '/') . '$/iuD', $one) === 1) {
            return $one;
        }
    }
    return null;
}

/** Mots-clés de la première liste absents de la seconde, sans doublon. */
function tagsOut(array $names, array $known): array
{
    $out = [];
    foreach ($names as $name) {
        if (tagIn($known, $name) === null && tagIn($out, $name) === null) {
            $out[] = $name;
        }
    }
    return $out;
}

/** Mots-clés du fichier, sans les noms coupés par l'IPTC dont le nom entier est connu. */
function wholeTags(array $written, array $known): array
{
    $names = [...$written, ...$known];
    return array_values(array_filter($written, static function (string $name) use ($names): bool {
        $longer = static fn(string $one): bool => strlen($one) > strlen($name) && preg_match('/^' . preg_quote($name, '/') . '/iu', $one) === 1;
        return strlen($name) < EDIT_TAG_CUT[0] || strlen($name) > EDIT_TAG_CUT[1] || array_filter($names, $longer) === [];
    }));
}

/**
 * Ce que l'application sait contrôler dans un fichier, ou null si elle ne doit pas le modifier : illisible, type
 * différent de son extension, incomplet, photo animée ou HDR. « keep » : ce qu'une modification ne doit pas changer.
 * $startOnly : réponse rapide pour la fenêtre d'infos, le fichier entier étant relu avant d'écrire.
 */
function editDigest(string $file, bool $startOnly = false): ?array
{
    clearstatcache(true, $file);
    $kind = EDIT_KINDS[strtolower(pathinfo($file, PATHINFO_EXTENSION))] ?? null;
    $size = (int)@filesize($file);
    if ($kind === null || $size < 12 || $size > EDIT_FILE_MAX || !is_readable($file)) {
        return null;
    }
    $stat = [$size, (int)filemtime($file), (int)fileinode($file)];
    $raw = (string)@file_get_contents($file, false, null, 0, $startOnly ? 1048576 : null);
    $type = match (true) {
        str_starts_with($raw, "\xFF\xD8\xFF") => 'jpeg',
        str_starts_with($raw, "\x89PNG\r\n\x1A\n") => 'png',
        str_starts_with($raw, 'RIFF') && substr($raw, 8, 4) === 'WEBP' => 'webp',
        preg_match('/^GIF8[79]a/', $raw) === 1 => 'gif',
        default => '',
    };
    if ($type !== $kind) {
        return null;
    }
    $digest = ['kind' => $kind, 'stat' => $stat, 'texts' => [], 'tags' => [], 'keep' => []];
    if ($kind === 'jpeg') {
        $parts = jpegParts($raw, $startOnly);
        if ($parts === null && $startOnly && $size > strlen($raw)) { // informations annexes très longues
            $raw = (string)@file_get_contents($file);
            $parts = jpegParts($raw, true);
        }
        $packets = $parts === null ? null : jpegXmp($parts['segments']);
        $described = $packets === null ? null : xmpTexts($packets);
        $icc = '';
        $iptc = '';
        foreach ($parts['segments'] ?? [] as [$marker, $data]) {
            if ($marker === 0xE2 && str_starts_with($data, EDIT_LINKED_BLOCK)) {
                return null;
            }
            $icc .= $marker === 0xE2 && str_starts_with($data, "ICC_PROFILE\0") ? $data : '';
            $iptc .= $marker === 0xED ? $data : '';
        }
        if ($described === null) {
            return null;
        }
        if ($startOnly && array_filter($parts['segments'], static fn(array $one): bool => $one[0] === 0xE2 && str_starts_with($one[1], "MPF\0")) !== []) {
            return editDigest($file); // une autre image suit : regarder laquelle
        }
        foreach ($startOnly ? [] : EDIT_LINKED_AFTER as $mark) {
            if (strpos($raw, $mark, $parts['end']) !== false) {
                return null;
            }
        }
        $iptc = $iptc === '' ? [] : (@iptcparse($iptc) ?: []);
        $digest['tags'] = fileTags([...iptcTags($iptc), ...$described['tags']]);
        if (!$startOnly) {
            $exif = readExif($file);
            $digest['texts'] = [$described['description'], $exif['ImageDescription'] ?? '', $iptc['2#120'][0] ?? ''];
            $digest['keep'] = ['image' => $parts['image'], 'suite' => partHash($raw, $parts['end'], strlen($raw) - $parts['end']), 'couleurs' => hash('sha256', $icc),
                'sens' => (int)($exif['Orientation'] ?? 1), 'prise de vue' => takenDate($exif)[2]];
        }
    } elseif ($kind === 'png') {
        $parts = pngParts($startOnly && $size > strlen($raw) ? $raw = (string)@file_get_contents($file) : $raw);
        if ($parts === null || $parts['animated'] || $parts['xmp'] === false || ($described = xmpTexts([$parts['xmp']])) === null) {
            return null;
        }
        $digest['tags'] = fileTags($described['tags']);
        $digest['texts'] = [$described['description'], ...$parts['texts']];
        $digest['keep'] = ['image' => $parts['image'], 'suite' => partHash($raw, $parts['end'], strlen($raw) - $parts['end'])];
    }
    if (!$startOnly) {
        $digest['whole'] = partHash($raw, 0, strlen($raw));
        if (strlen($raw) !== $size) {
            return null; // fichier en cours d'écriture
        }
        $digest['keep'] += in_array($kind, EDIT_WRITTEN_KINDS, true) ? [] : ['fichier' => $digest['whole']];
    }
    return $digest;
}

/** Même texte, aux espaces de bord et aux fins de ligne près. */
function editText(mixed $text): string
{
    return trim(str_replace(["\r\n", "\r"], "\n", is_string($text) ? $text : ''), "\0 \n\t");
}

/** Mots-clés d'un fichier, nettoyés comme ceux qui sont affichés. */
function fileTags(array $tags): array
{
    return tagsOut(array_filter(array_map(metaText(...), $tags), static fn(string $tag): bool => $tag !== ''), []);
}

/**
 * Le fichier contient-il ces textes ? « description » et « tags » valent null s'ils n'ont pas changé.
 * Ce qui est effacé ne doit plus y être ; un mot-clé inconnu en plus ne gêne pas.
 */
function fileMatches(array $digest, array $new, array $old): bool
{
    if ($new['tags'] !== null && (tagsOut($new['tags'], $digest['tags']) !== []
        || count(tagsOut($removed = tagsOut($old['tags'], $new['tags']), $digest['tags'])) !== count($removed))) {
        return false;
    }
    if ($new['description'] === null) {
        return true;
    }
    $texts = array_map(editText(...), $digest['texts']);
    if ($new['description'] !== '') {
        return in_array($new['description'], $texts, true);
    }
    return $digest['kind'] === 'png' ? $texts[0] === '' && ($old['description'] === '' || !in_array($old['description'], $texts, true)) : array_filter($texts) === [];
}

/* ---------------- Ce que le NAS garde ---------------- */

/**
 * Copies des originaux, modifications à contrôler et journal, dans un sous-dossier du cache au nom impossible à deviner.
 * cleanCache() ne supprime que des fichiers placés directement dans le cache : ce dossier a ses propres règles.
 * Tout se fait avec le verrou, pris une fois par demande.
 */
final class EditStore
{
    private string $dir = '';
    private array $index = ['copies' => [], 'open' => []];
    /** @var resource|null */
    private $lock = null;
    public bool $sent = false; // écriture envoyée : ne plus jamais dire que rien n'est modifié

    public function __construct(private EditSettings $settings)
    {
    }

    /** Une seule modification à la fois sur tout le NAS. Faux si une autre est en cours. */
    public function open(float $seconds): bool
    {
        $lock = @fopen($this->settings->cacheDir . '/edit.lock', 'c');
        if ($lock === false) {
            throw self::notWritable();
        }
        $until = microtime(true) + $seconds;
        while (!flock($lock, LOCK_EX | LOCK_NB)) {
            if (microtime(true) >= $until) {
                return false;
            }
            usleep(50000);
        }
        $this->lock = $lock;
        foreach (@scandir($this->settings->cacheDir) ?: [] as $name) {
            if (preg_match('/^modifications-[0-9a-f]{32}$/D', $name) && is_dir($this->settings->cacheDir . '/' . $name) && !is_link($this->settings->cacheDir . '/' . $name)) {
                $this->dir = $this->settings->cacheDir . '/' . $name;
                break;
            }
        }
        $file = $this->dir . '/index.php';
        if ($this->dir !== '' && file_exists($file)) {
            $saved = json_decode(substr((string)@file_get_contents($file), strlen(EDIT_GUARD)), true);
            if (!is_array($saved['copies'] ?? null) || !is_array($saved['open'] ?? null)) {
                throw new EditError('edit_store', 'La liste des copies des originaux est illisible : rien n’est modifié. Voyez le guide.');
            }
            $this->index = $saved;
        }
        return true;
    }

    private static function notWritable(): EditError
    {
        return new EditError('cache_not_writable', 'Dossier cache non inscriptible ou plein : rien n’est modifié.');
    }

    private function save(): void
    {
        $file = $this->dir . '/index.php';
        $text = EDIT_GUARD . json_encode($this->index, JSON_HEX_TAG | JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
        if (@file_put_contents($file . '.tmp.php', $text) !== strlen($text) || !@rename($file . '.tmp.php', $file)) {
            throw $this->sent
                ? new EditError('cache_full', 'Modification envoyée à Synology Photos, mais le dossier cache est plein ou protégé : la photo sera contrôlée plus tard.')
                : self::notWritable();
        }
    }

    /** Copie vérifiée de la photo, avant toute modification. Rend son nom. */
    public function copy(string $file, string $whole): string
    {
        if ($this->dir === '') {
            $dir = $this->settings->cacheDir . '/modifications-' . bin2hex(random_bytes(16));
            // Droits habituels du cache : un administrateur doit pouvoir y reprendre un original avec File Station.
            if (!@mkdir($dir)) {
                throw self::notWritable();
            }
            $this->dir = $dir;
        }
        $this->tidy();
        $photo = encodePath(relativePath($this->settings->photosReal, $file));
        foreach ($this->index['copies'] as $name => $copy) {
            // Fichier laissé par notre dernière modification, ou déjà copié : l'original est là, et ne doit pas être remplacé.
            if ($copy['photo'] === $photo && in_array($whole, [$copy['before'], $copy['after']], true) && is_file($this->dir . '/' . $name)) {
                $this->index['copies'][$name]['time'] = time();
                return $name;
            }
        }
        $size = (int)filesize($file);
        $free = @disk_free_space($this->dir);
        if (array_sum(array_column($this->index['copies'], 'size')) + $size > EDIT_COPIES_MAX || ($free !== false && $free < $size + EDIT_DISK_FREE)) {
            throw new EditError('copies_full', 'Plus assez de place pour garder une copie de l’original : rien n’est modifié. Les copies s’effacent ' . EDIT_COPY_DAYS . ' jours après la dernière modification.');
        }
        $name = date('Ymd-His-') . bin2hex(random_bytes(4)) . '.' . strtolower(pathinfo($file, PATHINFO_EXTENSION));
        $target = $this->dir . '/' . $name;
        if (!@copy($file, $target) || @filesize($target) !== $size || @hash_file('sha256', $target) !== $whole) {
            @unlink($target);
            throw new EditError('copy_failed', 'La copie de l’original a échoué : rien n’est modifié.');
        }
        $this->index['copies'][$name] = ['photo' => $photo, 'time' => time(), 'size' => $size, 'before' => $whole, 'after' => null, 'kept' => false];
        $this->save();
        return $name;
    }

    /**
     * Modification commencée : notée avant d'écrire, pour être contrôlée même si tout s'arrête au milieu. Si la précédente
     * de cette photo n'est pas encore contrôlée, la nouvelle se compare au même original, et « was » la garde en cas de refus.
     */
    public function begin(string $file, array $digest, string $copy, array $old, array $new): string
    {
        $key = 'm' . md5($file);
        $was = $this->index['open'][$key] ?? null;
        $base = $was ?? ['photo' => encodePath(relativePath($this->settings->photosReal, $file)), 'copy' => $copy, 'kind' => $digest['kind'],
            'stat' => $digest['stat'], 'whole' => $digest['whole'], 'keep' => $digest['keep']];
        unset($was['was']);
        $this->index['open'][$key] = ['time' => time(), 'old' => $old, 'new' => $new, 'confirmed' => false, 'seen' => null, 'was' => $was] + $base;
        $this->save();
        if (!$this->journal($key, 'demandée')) {
            $this->cancel($key, 'abandonnée');
            throw self::notWritable();
        }
        return $key;
    }

    public function pending(string $key): ?array
    {
        return $this->index['open'][$key] ?? null;
    }

    /** Relue dans Synology Photos : il ne reste que le fichier à contrôler. */
    public function confirm(string $key, ?array $new = null): void
    {
        $this->index['open'][$key]['new'] = $new ?? $this->index['open'][$key]['new']; // enregistré en partie seulement
        $this->index['open'][$key]['confirmed'] = true;
        $this->save();
    }

    /** Refus clair de Synology Photos. La copie reste, et une modification précédente pas encore contrôlée reprend sa place. */
    public function cancel(string $key, string $result): void
    {
        $this->journal($key, $result);
        $was = $this->index['open'][$key]['was'];
        if ($was === null) {
            unset($this->index['open'][$key]);
        } else {
            $this->index['open'][$key] = ['was' => null] + $was;
        }
        $this->save();
    }

    /**
     * Contrôle du fichier d'une modification commencée. Il faut le lire deux fois à l'identique, car la date d'un fichier en
     * cours d'écriture peut ne pas bouger ; la première lecture est gardée, et la seconde peut venir d'une autre demande.
     * @return 'done'|'waiting'|'late'|'gap' à jour ; pas encore à jour ; toujours pas après un jour ; image changée
     */
    public function verify(string $key, float $seconds): string
    {
        $open = $this->index['open'][$key];
        $file = resolveInside($this->settings->photosReal, $open['photo']);
        $until = microtime(true) + $seconds;
        $written = in_array($open['kind'], EDIT_WRITTEN_KINDS, true);
        // « whole » : faux si pas encore lu, null si impossible à contrôler. « since » : depuis quand le fichier est dans cet état.
        $seen = $open['seen'];
        $stat = null;
        $checked = false; // image contrôlée et intacte pendant ce passage
        while (true) {
            $stat = $file === null ? null : self::stat($file);
            if ($stat === null || ($stat === $open['stat'] && $written)) {
                $seen = null; // pas encore modifié, ou introuvable
            } elseif ($seen === null || $seen['stat'] !== $stat || $seen['since'] > microtime(true)) {
                $seen = ['stat' => $stat, 'since' => microtime(true), 'whole' => false];
            } elseif (microtime(true) - $seen['since'] >= EDIT_STABLE_SECONDS) {
                $digest = editDigest($file);
                if ($digest === null) {
                    if (microtime(true) - $seen['since'] > EDIT_UNREADABLE && self::stat($file) === $stat) {
                        return $this->suspend($key, 'contrôle impossible');
                    }
                } elseif ($digest['whole'] === $seen['whole']) {
                    if ($digest['keep'] !== $open['keep']) {
                        return $this->suspend($key, 'image modifiée');
                    }
                    $checked = true;
                    if (!$written || fileMatches($digest, $open['new'], $open['old'])) {
                        $this->finish($key, $file, $digest);
                        return 'done';
                    }
                }
                $seen['whole'] = $digest['whole'] ?? null;
            }
            if (microtime(true) >= $until) {
                break;
            }
            usleep($checked ? 600000 : 200000);
        }
        $late = time() - $open['time'] > EDIT_LATE && ($checked || $seen === null);
        if ($late) { // jamais pour un fichier changé et pas encore contrôlé
            $this->journal($key, $stat === null ? 'photo introuvable' : 'fichier non mis à jour');
            unset($this->index['open'][$key]);
        } elseif ($seen !== $open['seen']) {
            $this->index['open'][$key]['seen'] = $seen;
        }
        $this->save();
        return $late ? 'late' : 'waiting';
    }

    /** @return array{int, int, int}|null taille, date et numéro du fichier */
    public static function stat(string $file): ?array
    {
        clearstatcache(true, $file);
        return is_file($file) ? [(int)@filesize($file), (int)@filemtime($file), (int)@fileinode($file)] : null;
    }

    private function finish(string $key, string $file, array $digest): void
    {
        $open = $this->index['open'][$key];
        if ($digest['stat'][1] !== $open['stat'][1] && takenDate(fileExif($file))[2] === null) {
            $this->keepDate($file, $open['stat'][1], $digest['stat'][1]);
        }
        $this->journal($key, 'enregistrée');
        if (isset($this->index['copies'][$open['copy']])) {
            $this->index['copies'][$open['copy']]['after'] = $digest['whole'];
        }
        unset($this->index['open'][$key]);
        $this->save();
    }

    /** Écart : plus aucune modification, jusqu'à ce que quelqu'un supprime le fichier d'arrêt sur le NAS. */
    private function suspend(string $key, string $cause): string
    {
        $text = "Les modifications depuis la TV sont arrêtées : après l'une d'elles, l'image d'une photo n'était plus la même.\r\n"
            . "L'original est gardé dans le sous-dossier « modifications-… » de ce dossier ; le fichier journal.php y donne le nom de la photo.\r\n"
            . "Vérifiez la photo, puis supprimez ce fichier pour permettre de nouveau les modifications.\r\n";
        $name = $this->index['open'][$key]['copy'];
        if (isset($this->index['copies'][$name])) {
            $this->index['copies'][$name]['kept'] = true;
        }
        if (@file_put_contents($this->settings->cacheDir . '/' . EDIT_SUSPENDED, $text) === strlen($text)) {
            $this->journal($key, 'ÉCART : ' . $cause);
            unset($this->index['open'][$key]);
        } // sinon elle reste à contrôler, et l'écart sera retrouvé avant la prochaine modification
        $this->save();
        return 'gap';
    }

    /** Modifications dont la TV n'a pas attendu la fin : contrôlées avant la suivante, dans ce délai pour toutes. Faux après un écart. */
    public function settle(float $seconds): bool
    {
        $until = microtime(true) + $seconds;
        $keys = array_keys($this->index['open']);
        // D'abord un passage rapide partout, qui conclut pour les fichiers déjà lus une fois ; puis deux attentes.
        foreach ([0.0, EDIT_STABLE_SECONDS + 0.5, EDIT_STABLE_SECONDS] as $wait) {
            foreach ($keys as $key) {
                $left = $until - microtime(true);
                if ($left <= 0) {
                    return true;
                }
                $seen = $this->index['open'][$key]['seen'] ?? null;
                if (isset($this->index['open'][$key]) && ($wait === 0.0 || $seen !== null) && $this->verify($key, min($wait, $left)) === 'gap') {
                    return false;
                }
            }
        }
        return true;
    }

    /** Copies assez anciennes, sauf celles d'un écart ou d'une modification à contrôler. */
    public function tidy(): void
    {
        $used = array_column($this->index['open'], 'copy');
        $gone = false;
        foreach ($this->index['copies'] as $name => $copy) {
            if (!$copy['kept'] && !in_array($name, $used, true) && $copy['time'] < time() - EDIT_COPY_DAYS * 86400) {
                @unlink($this->dir . '/' . $name);
                unset($this->index['copies'][$name]);
                $gone = true;
            }
        }
        if ($gone) {
            $this->save();
        }
    }

    public function close(): void
    {
        if ($this->lock !== null) {
            fclose($this->lock);
            $this->lock = null;
        }
    }

    /** Date, photo, ancien et nouveau texte : dans un fichier illisible par le navigateur, en deux parties au plus. */
    private function journal(string $key, string $result): bool
    {
        $open = $this->index['open'][$key];
        $file = $this->dir . '/journal.php';
        clearstatcache(true, $file);
        if ((int)@filesize($file) > EDIT_JOURNAL_MAX) {
            @rename($file, $this->dir . '/journal-ancien.php');
        }
        $changed = array_keys(array_filter($open['new'], static fn(mixed $value): bool => $value !== null));
        $text = static fn(array $values): string => implode(' | ', array_map(static fn(string $field): string => is_array($values[$field]) ? implode(', ', $values[$field]) : (string)$values[$field], $changed));
        $line = json_encode(['date' => date('Y-m-d H:i:s'), 'resultat' => $result, 'photo' => displayName((string)basename(resolveInside($this->settings->photosReal, $open['photo']) ?? $open['photo'])),
            'chemin' => $open['photo'], 'copie' => $open['copy'], 'champ' => implode(' | ', array_map(static fn(string $field): string => $field === 'tags' ? 'mots-clés' : $field, $changed)), 'avant' => $text($open['old']), 'apres' => $text($open['new'])]
            + (isset($open['old']['file']) ? ['description_du_fichier' => $open['old']['file']] : []),
            JSON_HEX_TAG | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
        $text = (file_exists($file) ? '' : EDIT_GUARD) . $line . "\n";
        return @file_put_contents($file, $text, FILE_APPEND) === strlen($text);
    }

    /** Ancienne date du fichier, pour keptTime() dans api.php. */
    private function keepDate(string $file, int $old, int $new): void
    {
        $target = $this->settings->cacheDir . '/edit-dates.php';
        $kept = json_decode(substr((string)@file_get_contents($target), strlen(EDIT_GUARD)), true) ?: [];
        $key = 'f' . md5($file);
        $kept[$key] = [($kept[$key][1] ?? null) === $old ? $kept[$key][0] : $old, $new];
        $text = EDIT_GUARD . json_encode($kept);
        if (@file_put_contents($target . '.tmp.php', $text) === strlen($text)) {
            @rename($target . '.tmp.php', $target);
        }
    }
}

/* ---------------- Demandes de la TV ---------------- */

/** « status » au démarrage ; « unlock » : code de modification ; « save » : nouveau texte ; « check » : fichier à jour ? */
function handleEdit(array $config, bool $authenticated, string $photosReal, string $cacheDir, string $secret, string $pinHash): void
{
    ini_set('zend.exception_ignore_args', '1');
    requireAuth($authenticated);
    $settings = new EditSettings($config, $photosReal, $cacheDir, $pinHash);
    $view = is_string($_GET['view'] ?? null) ? $_GET['view'] : '';
    if ($view === 'status') {
        // Les contrôles en attente se font après la réponse : l'ouverture de l'application n'attend pas.
        register_shutdown_function(static function () use ($settings): void {
            if (function_exists('fastcgi_finish_request')) {
                fastcgi_finish_request();
            }
            editTidy($settings);
        });
        jsonOut(editStatus($settings, $secret));
    }
    try {
        $body = editBody($settings);
        $answer = match ($view) {
            'unlock' => editUnlock($settings, $body),
            'save' => editSave($settings, $secret, $body),
            'check' => editCheck($settings, $body),
            default => jsonOut(['error' => 'unknown_view'], 404),
        };
    } catch (EditError $error) {
        jsonOut(['error' => $error->reason, 'message' => $error->getMessage()] + $error->more, $error->status);
    } catch (SynologyError $error) {
        jsonOut(['error' => $error->reason, 'message' => $error->getMessage()], 502);
    }
    jsonOut($answer);
}

/** Le compte peut-il modifier au moins un dossier de la liste ? À la moindre difficulté : non, sans message. */
function editStatus(EditSettings $settings, string $secret): array
{
    if (!$settings->active()) {
        return ['editable' => false];
    }
    try {
        $photos = new SynologyPhotos($settings->config, $settings->photosReal, new PrivateCache($settings->cacheDir, $secret), $secret);
        $key = 'editable|' . implode('|', $settings->folders);
        $known = $photos->cached($key, EDIT_RIGHT_AGE);
        if ($known === null || ($known['editable'] !== true && $photos->cached($key, EDIT_REFUSED_AGE) === null)) {
            $photos->step(EDIT_CHECK_SECONDS); // une seule limite pour tous les dossiers
            $known = ['editable' => false];
            foreach ($settings->folders as $folder) {
                $dir = '/' . relativePath($settings->photosReal, $folder);
                if ($photos->manages($dir, $dir)) {
                    $known = ['editable' => true];
                    break;
                }
            }
            $photos->keep($key, $known);
        }
        return ['editable' => $known['editable'] === true];
    } catch (SynologyError) {
        return ['editable' => false]; // nouvel essai à la prochaine ouverture
    }
}

/** Copies trop anciennes effacées même si plus personne ne modifie, et contrôles restés en attente. */
function editTidy(EditSettings $settings): void
{
    if (!file_exists($settings->cacheDir . '/edit.lock')) {
        return; // aucune modification n'a jamais été faite
    }
    $store = new EditStore($settings);
    try {
        if ($store->open(0.0)) {
            $store->settle(function_exists('fastcgi_finish_request') ? EDIT_SETTLE_SECONDS : 2.5);
            $store->tidy();
        }
    } catch (EditError) {
        // Sera dit à la prochaine modification.
    } finally {
        $store->close();
    }
}

/**
 * Ajouté aux infos de Synology Photos quand la TV le demande (edit=1). Rien si la photo n'est pas modifiable :
 * l'écran est alors celui d'une application en lecture seule.
 */
function editInfo(SynologyPhotos $photos, EditSettings $settings, string $file, ?array $item): array
{
    if (!$settings->active() || !$settings->covers($file)) {
        return [];
    }
    $digest = editDigest($file, true);
    if ($digest === null) {
        if (!function_exists('xml_parser_create_ns') && isset(EDIT_KINDS[strtolower(pathinfo($file, PATHINFO_EXTENSION))])) {
            return ['edit' => ['allowed' => false, 'reason' => 'xml_missing', 'message' => 'Extension PHP « xml » inactive sur le NAS : cette photo ne peut pas être contrôlée, donc pas modifiée.']];
        }
        return [];
    }
    if ($item === null) {
        return ['edit' => ['allowed' => false, 'reason' => 'unknown_photo', 'message' => 'Synology Photos ne connaît pas encore cette photo.']];
    }
    $dir = '/' . relativePath($settings->photosReal, dirname($file));
    try {
        $right = $photos->cached('manage|' . $dir, EDIT_RIGHT_AGE);
        if ($right === null) {
            $right = ['manage' => $photos->manages($item['folder_id'], $dir)];
            $photos->keep('manage|' . $dir, $right);
        }
    } catch (SynologyError) {
        return []; // les infos de la photo restent
    }
    if ($right['manage'] !== true) {
        return [];
    }
    if ($settings->hash === '') {
        return ['edit' => ['allowed' => false, 'reason' => 'no_edit_code', 'message' => 'Pour modifier les photos, réglez un code de modification (voir le guide).']];
    }
    if ($settings->suspended()) {
        return ['edit' => ['allowed' => false, 'reason' => 'suspended', 'message' => editSuspended()->getMessage()]];
    }
    return ['edit' => ['allowed' => true, 'unlocked' => $settings->unlocked(), 'writes_file' => in_array($digest['kind'], EDIT_WRITTEN_KINDS, true),
        'description' => editText($item['additional']['description'] ?? ''), 'file_description' => fileDescription($file),
        'tags' => editTags($known = array_column(synologyTags($item), 'name'), wholeTags($digest['tags'], $known))]];
}

/** Mots-clés du fichier et de Synology Photos réunis, et où se trouve chacun. */
function editTags(array $known, array $written): array
{
    return array_map(static fn(string $name): array => ['name' => $name, 'synology' => tagIn($known, $name) !== null, 'file' => tagIn($written, $name) !== null],
        tagsOut([...$known, ...$written], []));
}

/** Description du fichier, entière et avec ses retours à la ligne : l'affichage, lui, la raccourcit. */
function fileDescription(string $file): string
{
    $kind = EDIT_KINDS[strtolower(pathinfo($file, PATHINFO_EXTENSION))] ?? '';
    $segments = [];
    if ($kind === 'jpeg') {
        @getimagesize($file, $segments);
    }
    return $kind === 'png' ? pngTexts($file, true)[0] : descriptionText(fileExif($file), iptcOf($segments), pathinfo($file, PATHINFO_FILENAME), true);
}

function editSuspended(): EditError
{
    return new EditError('suspended', 'Modifications arrêtées : l’image d’une photo a changé après une modification. L’original est gardé sur le NAS, voyez le guide.', 409);
}

/** Avant toute modification : HTTPS, réglages, méthode, type, puis origine exacte de la demande. */
function editBody(EditSettings $settings): array
{
    if (!isHttps()) {
        throw new EditError('https_required', 'Modifier une photo demande une adresse en https:// (voir le guide HTTPS).', 403);
    }
    if (!$settings->active()) {
        throw new EditError('edit_disabled', 'Aucun dossier n’est modifiable : voyez « edit_folders » dans le guide.', 404);
    }
    if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
        throw new EditError('method_not_allowed', 'Demande refusée.', 405);
    }
    $host = (string)($_SERVER['HTTP_HOST'] ?? '');
    if ($host === '' || ($_SERVER['HTTP_ORIGIN'] ?? '') !== 'https://' . $host || ($_SERVER['HTTP_SEC_FETCH_SITE'] ?? 'same-origin') !== 'same-origin') {
        throw new EditError('other_site', 'Demande refusée : elle ne vient pas de l’application.', 403);
    }
    $text = (string)file_get_contents('php://input', false, null, 0, EDIT_BODY_MAX + 1);
    $body = strtolower(trim(explode(';', (string)($_SERVER['CONTENT_TYPE'] ?? ''))[0])) === 'application/json' && strlen($text) <= EDIT_BODY_MAX
        ? json_decode($text, true, 8) : null;
    if (!is_array($body)) {
        throw new EditError('bad_request', 'Demande refusée.', 400);
    }
    if ($settings->hash === '') {
        throw new EditError('no_edit_code', 'Aucun code de modification valable dans config.php : voyez « edit_hash » dans le guide.', 403);
    }
    return $body;
}

function editUnlock(EditSettings $settings, #[SensitiveParameter] array $body): array
{
    $code = $body['code'] ?? null;
    if (!is_string($code) || !preg_match('/^\d{6,10}$/D', $code)) {
        throw new EditError('code_length', 'Le code de modification doit avoir 6 à 10 chiffres.', 400);
    }
    [$right, $wait] = countedCheck($settings->cacheDir . '/edit_attempts.php', static fn(): bool => password_verify($code, $settings->hash));
    if (!$right) {
        usleep(400000);
        throw new EditError('bad_code', 'Code de modification incorrect.' . ($wait > 0 ? ' Réessayez dans ' . waitText($wait) . '.' : ''), 403);
    }
    if (password_verify($code, $settings->pinHash)) {
        throw new EditError('same_code', 'Le code de modification est le même que le code PIN : choisissez-en un autre dans config.php.', 403);
    }
    $settings->unlock();
    return ['ok' => true, 'seconds' => EDIT_UNLOCKED];
}

/** Photo demandée, dans un dossier de la liste. */
function editFile(EditSettings $settings, array $body): string
{
    $file = resolveInside($settings->photosReal, is_string($body['path'] ?? null) ? $body['path'] : '');
    if ($file === null || !is_file($file)) {
        throw new EditError('not_found', 'Photo introuvable.', 404);
    }
    if (!$settings->covers($file)) {
        throw new EditError('not_editable', 'Cette photo n’est pas dans un dossier modifiable.', 403);
    }
    return $file;
}

function editUnlocked(EditSettings $settings): void
{
    if (!$settings->unlocked()) {
        throw new EditError('code_required', 'Code de modification demandé.', 403);
    }
}

/** Texte tapé, contrôlé par le NAS et pas seulement par la TV. */
function editNewText(mixed $text): string
{
    if (!is_string($text) || !preg_match('//u', $text) || preg_match('/[\p{Cc}\p{Cs}\x{2028}\x{2029}]/u', trim($text))) {
        throw new EditError('bad_text', 'Ce texte contient des caractères refusés.', 400);
    }
    $text = trim($text);
    if (preg_match_all('/./u', $text) > EDIT_TEXT_MAX) {
        throw new EditError('long_text', 'Texte trop long : ' . EDIT_TEXT_MAX . ' caractères au plus.', 400);
    }
    return $text;
}

/** Mots-clés tapés ou choisis, contrôlés par le NAS. */
function editNewTags(mixed $tags): array
{
    $names = [];
    foreach (is_array($tags) && array_is_list($tags) ? $tags : [null] as $tag) {
        $name = editNewText($tag);
        $name = trim((string)preg_replace('/\s+/u', ' ', $name));
        if ($name === '' || str_contains($name, ',') || preg_match_all('/./u', $name) > EDIT_TAG_MAX) {
            throw new EditError('bad_tag', 'Mot-clé refusé : 1 à ' . EDIT_TAG_MAX . ' caractères, sans virgule.', 400);
        }
        $names[] = $name;
    }
    if (count($names) > EDIT_TAGS_MAX) {
        throw new EditError('bad_tag', 'Trop de mots-clés à la fois : ' . EDIT_TAGS_MAX . ' au plus.', 400);
    }
    return tagsOut($names, []);
}

/** @return array{?string, list<string>, list<string>} description ou null, mots-clés à ajouter et à retirer */
function editWanted(array $body): array
{
    $described = array_key_exists('new', $body);
    $new = $described ? editNewText($body['new']) : null;
    if ($described && !is_string($body['old'] ?? null)) {
        throw new EditError('bad_request', 'Demande refusée.', 400);
    }
    $add = editNewTags($body['add'] ?? []);
    $remove = editNewTags($body['remove'] ?? []);
    if (!$described && $add === [] && $remove === [] || tagsOut($add, $remove) !== $add) {
        throw new EditError('bad_request', 'Demande refusée.', 400);
    }
    return [$new, $add, $remove];
}

/**
 * Description : {path, item, old, new}, « old » étant le texte que la TV a reçu.
 * Mots-clés : {path, item, add: [noms], remove: [noms]}.
 */
function editSave(EditSettings $settings, string $secret, array $body): array
{
    editUnlocked($settings);
    [$new, $add, $remove] = editWanted($body);
    $file = editFile($settings, $body);
    ignore_user_abort(true); // une TV éteinte n'arrête pas les contrôles
    @set_time_limit(120);
    $store = new EditStore($settings);
    if (!$store->open(EDIT_LOCK_SECONDS)) {
        throw new EditError('edit_busy', 'Une autre modification est en cours. Réessayez dans quelques secondes.', 409);
    }
    try {
        if (!$store->settle(EDIT_SETTLE_SECONDS) || $settings->suspended()) {
            throw editSuspended();
        }
        if (($open = $store->pending('m' . md5($file))) !== null && abs(time() - $open['time']) < EDIT_BUSY) {
            throw new EditError('edit_busy', 'La modification précédente de cette photo n’est pas terminée. Réessayez dans une minute.', 409);
        }
        $digest = editDigest($file);
        if ($digest === null) {
            throw new EditError('not_editable', 'L’application ne peut pas modifier cette photo sans risque.', 403);
        }
        $photos = new SynologyPhotos($settings->config, $settings->photosReal, new PrivateCache($settings->cacheDir, $secret), $secret);
        $photos->step(EDIT_READ_SECONDS);
        $id = $body['item'] ?? null;
        $item = $photos->itemOf($file, is_int($id) && $id > 0 && $id < SYNOLOGY_NO_ID ? $id : null, takenDate(fileExif($file))[2]);
        $photos->keepFolders();
        if ($item === null) {
            throw new EditError('unknown_photo', 'Synology Photos ne connaît pas encore cette photo.', 409);
        }
        $current = ['description' => itemDescription($item), 'tags' => itemTags($item)];
        $plan = editPlan($file, $digest, $current, $new, $body['old'] ?? null, $add, $remove);
        if ($plan === null) {
            return ['result' => 'same', 'message' => 'Aucun changement.'] + $current + ['version' => $digest['stat'][1]];
        }
        return editApply($settings, $photos, $store, $file, $item, $digest, $current, $plan);
    } finally {
        $store->close();
    }
}

/**
 * Ce qui sera vraiment envoyé, ou null s'il n'y a rien à changer. « old » et « new » : ce que le fichier doit perdre et contenir.
 * @return array{description: ?string, add: list<string>, remove: list<string>, old: array, new: array}|null
 */
function editPlan(string $file, array $digest, array $current, ?string $new, mixed $old, array $add, array $remove): ?array
{
    $written = in_array($digest['kind'], EDIT_WRITTEN_KINDS, true);
    $inFile = wholeTags($digest['tags'], $current['tags']);
    // Le même texte peut manquer encore dans le fichier : l'enregistrer de nouveau l'y met.
    if ($new !== null && $current['description'] === $new
        && (!$written || fileMatches($digest, ['description' => $new, 'tags' => null], ['description' => $new, 'tags' => []]))) {
        $new = null;
    }
    if ($new !== null && $current['description'] !== $new && $current['description'] !== editText($old)) {
        throw new EditError('conflict', 'Cette description vient d’être changée ailleurs : rien n’est modifié.', 409, ['description' => $current['description']]);
    }
    $add = tagsOut($add, $current['tags']);
    $remove = array_values(array_filter($remove, static fn(string $name): bool => tagIn([...$current['tags'], ...$inFile], $name) !== null));
    if ($new === null && $add === [] && $remove === []) {
        return null;
    }
    if ($written) {
        // Synology Photos récrit le fichier avec ce qu'il connaît : ce qui n'est que dans le fichier lui est donné d'abord.
        $add = [...$add, ...tagsOut($inFile, [...$current['tags'], ...$add])];
        if ($new === null && $current['description'] === '') {
            $new = fileDescription($file) ?: null;
        }
    }
    // Autre description du fichier, que Synology Photos peut alors remplacer par la sienne.
    $replaced = $written && $new === null ? implode(' | ', array_diff(array_unique(array_map(editText(...), $digest['texts'])), ['', $current['description']])) : '';
    return ['description' => $new, 'add' => $add, 'remove' => $remove,
        'old' => ['description' => $current['description'], 'tags' => tagsOut([...$current['tags'], ...$inFile], [])] + ($replaced === '' ? [] : ['file' => $replaced]),
        'new' => ['description' => $new, 'tags' => $add !== [] || $remove !== [] ? tagsOut([...$current['tags'], ...$add], $remove) : null]];
}

/** Même mot-clé déjà connu avec d'autres majuscules : celui-là est pris. */
function editPlanNames(array $plan, array $library): array
{
    $plan['add'] = array_map(static fn(string $name): string => in_array($name, $library, true) ? $name : tagIn($library, $name) ?? $name, $plan['add']);
    return $plan;
}

/**
 * Envois dans l'ordre, puis relecture. Aucun envoi n'est répété de lui-même après une réponse perdue.
 * « state » : done ; partial, une partie seulement est faite ; refused, rien n'est fait ; unsure, rien ne le prouve.
 * @return array{state: string, now: ?array, failure: ?RuntimeException}
 */
function editExchange(SynologyPhotos|PersonalPhotos $photos, int $id, array $current, array $plan): array
{
    ['description' => $description, 'add' => $add, 'remove' => $remove, 'new' => $new] = $plan;
    $tagged = $new['tags'] !== null;
    $failure = null;
    $end = microtime(true) + EDIT_SEND_SECONDS;
    try {
        editAddTags($photos, $id, $add, $end);
        if ($remove !== []) {
            editRemoveTags($photos, $id, $remove, $end);
        }
        if ($description !== null) {
            editSend($photos, 'description', ['id' => [$id], 'description' => $description], $end);
        }
    } catch (SynologyError | PersonalError | EditError $error) {
        $failure = $error; // après une réponse perdue, peut-être enregistré quand même : relire, sans renvoyer
    }
    $lost = $failure !== null && !$failure instanceof EditError;
    $reached = static fn(array $now): bool => ($description === null || $now['description'] === $description)
        && (!$tagged || (tagsOut($new['tags'], $now['tags']) === [] && tagsOut($now['tags'], $remove) === tagsOut($now['tags'], [])));
    // Synology Photos avait déjà ce texte, seul le fichier ne l'a pas : relire ne prouve rien, la réponse et le fichier comptent.
    if (!$tagged && $description === $current['description'] && $failure !== null) {
        return ['state' => $lost ? 'unsure' : 'refused', 'now' => null, 'failure' => $failure];
    }
    $now = null;
    for ($try = 0; ($now === null || !$reached($now)) && $try < 4; $try++) {
        usleep($try === 0 ? 0 : 500000);
        try {
            $now = editRead($photos, $id);
        } catch (SynologyError | PersonalError | EditError) {
            $now = null;
            break;
        }
    }
    $state = match (true) {
        $now !== null && $reached($now) => 'done',
        $now === null || $lost => 'unsure',
        $now == $current => 'refused',
        default => 'partial',
    };
    return ['state' => $state, 'now' => $now, 'failure' => $failure];
}

/** Sans description reçue, rien ne prouve ce qui serait remplacé. */
function itemDescription(array $item): string
{
    $text = $item['additional']['description'] ?? null;
    if (!is_string($text)) {
        throw new EditError('unexpected', 'Synology Photos ne donne pas la description actuelle : rien n’est modifié.');
    }
    return editText($text);
}

/** @return list<string> */
function itemTags(array $item): array
{
    if (!is_array($item['additional']['tag'] ?? null)) {
        throw new EditError('unexpected', 'Synology Photos ne donne pas les mots-clés actuels : rien n’est modifié.');
    }
    return array_column(synologyTags($item), 'name');
}

/** Envoi à Synology Photos. Une liste d'erreurs vaut un échec, même avec « réussi ». $end : plus aucun envoi après cette heure. */
function editSend(SynologyPhotos|PersonalPhotos $photos, string $what, array $params, float $end): array
{
    $left = $end - microtime(true);
    if ($left < 1) {
        throw new EditError('slow', 'Synology Photos répond trop lentement : la modification n’est pas faite. Réessayez dans une minute.');
    }
    $photos->step(min(EDIT_WRITE_SECONDS, $left));
    $answer = $photos->write($what, $params);
    if ($answer['code'] !== 0 || ($answer['data']['error_list'] ?? []) !== []) {
        throw new EditError('refused', 'Synology Photos refuse la modification' . ($answer['code'] !== 0 ? " (code {$answer['code']})" : '') . ' : rien n’est changé.');
    }
    return $answer['data'];
}

/** @return array{description: string, tags: list<string>} */
function editRead(SynologyPhotos|PersonalPhotos $photos, int $id, ?array &$item = null): array
{
    $photos->step(EDIT_READ_SECONDS);
    $item = $photos->item($id) ?? throw new EditError('unknown_photo', 'Synology Photos ne trouve plus cette photo.', 409);
    return ['description' => itemDescription($item), 'tags' => itemTags($item)];
}

/** Le numéro d'un mot-clé peut changer à tout moment : il est demandé juste avant, et une seule fois de plus en cas d'erreur. */
function editAddTags(SynologyPhotos|PersonalPhotos $photos, int $id, array $names, float $end): void
{
    for ($try = 0; $names !== []; $try++) {
        $numbers = [];
        foreach ($names as $name) {
            // Rend le mot-clé existant, ou le crée.
            $number = editSend($photos, 'create_tag', ['name' => $name], $end)['tag']['id'] ?? null;
            if (!is_int($number)) {
                throw new EditError('unexpected', 'Réponse inattendue de Synology Photos, peut-être après une mise à jour.');
            }
            $numbers[] = $number;
        }
        try {
            editSend($photos, 'add_tag', ['id' => [$id], 'tag' => $numbers], $end);
            $reads = 4;
        } catch (EditError) {
            $reads = 1;
        }
        // Même après « réussi » : la suite ferait récrire le fichier sans les mots-clés qui manquent.
        do {
            $names = tagsOut($names, editRead($photos, $id)['tags']);
        } while ($names !== [] && --$reads > 0 && usleep(500000) === null);
        if ($names !== [] && $try > 0) {
            throw new EditError('tag_not_added', 'Synology Photos n’a pas ajouté à la photo : ' . implode(', ', $names) . '. Vous pouvez réessayer.');
        }
    }
}

/** Les numéros sont ceux que la photo porte à cet instant. */
function editRemoveTags(SynologyPhotos|PersonalPhotos $photos, int $id, array $names, float $end): void
{
    for ($try = 0; $try < 2; $try++) {
        editRead($photos, $id, $item);
        $numbers = array_column(array_filter(synologyTags($item), static fn(array $tag): bool => tagIn($names, $tag['name']) !== null), 'id');
        if ($numbers === []) {
            return;
        }
        try {
            editSend($photos, 'remove_tag', ['id' => [$id], 'tag' => $numbers], $end);
            return;
        } catch (EditError $error) {
            if ($try > 0) {
                throw $error;
            }
        }
    }
}

/** Copie, droit redemandé, envois, puis contrôle du fichier. */
function editApply(EditSettings $settings, SynologyPhotos $photos, EditStore $store, string $file, array $item, array $digest, array $current, array $plan): array
{
    $copy = $store->copy($file, $digest['whole']);
    $dir = '/' . relativePath($settings->photosReal, dirname($file));
    // Chemin actuel du dossier et droit, redemandés au dernier moment : sans droit, Synology Photos répondrait « réussi ».
    $photos->step(EDIT_READ_SECONDS);
    $manages = $photos->manages($item['folder_id'], $dir);
    $photos->keep('manage|' . $dir, ['manage' => $manages]);
    if (!$manages) {
        throw new EditError('right_lost', 'Le compte de l’application n’a plus le droit de modifier ce dossier : rien n’est modifié.', 403);
    }
    if ($plan['add'] !== []) {
        $photos->step(EDIT_READ_SECONDS);
        $plan = editPlanNames($plan, array_column($photos->groups('tag'), 'name'));
    }
    if (EditStore::stat($file) !== $digest['stat']) {
        throw new EditError('edit_busy', 'Le fichier de cette photo est en cours de changement : rien n’est modifié. Réessayez dans une minute.', 409);
    }
    $tagged = $plan['new']['tags'] !== null;
    $key = $store->begin($file, $digest, $copy, $plan['old'], $plan['new']);
    $store->sent = true;
    ['state' => $state, 'now' => $now, 'failure' => $failure] = editExchange($photos, $item['id'], $current, $plan);
    if ($tagged) {
        $photos->forget('groups|tag'); // liste d'« Explorer »
    }
    if ($state === 'unsure') {
        throw editUnsure($now ?? []); // « begin » l'a noté : le fichier sera contrôlé plus tard
    }
    if ($state === 'refused') {
        if ($failure !== null) {
            $store->cancel($key, 'refusée');
            throw $failure;
        }
        throw new EditError('refused', 'Synology Photos n’a pas enregistré la modification : vérifiez les droits du compte, puis rouvrez les infos de la photo.');
    }
    if ($state === 'partial') {
        // C'est ce qui est fait qui sera contrôlé dans le fichier.
        $store->confirm($key, ['description' => $plan['description'] === null ? null : $now['description'], 'tags' => $tagged ? $now['tags'] : null]);
        if ($store->verify($key, EDIT_FILE_SECONDS) === 'gap') {
            throw editSuspended();
        }
        throw editPartial($now);
    }
    if ($plan['description'] !== null) {
        $photos->updateCaption($file, $plan['description']);
    }
    $store->confirm($key);
    $result = editResult($settings, $file, $now, $store->verify($key, EDIT_FILE_SECONDS), $digest['kind']);
    return !$tagged && $plan['description'] === $current['description'] && $result['result'] === 'pending'
        ? ['message' => 'Synology Photos a ce texte, mais le fichier ne l’a pas encore.'] + $result : $result;
}

function editPartial(array $now): EditError
{
    return new EditError('partial', 'Une partie seulement est enregistrée : vérifiez les infos de la photo.', 502, $now);
}

function editUnsure(array $more = []): EditError
{
    return new EditError('unsure', 'Synology Photos n’a pas confirmé la modification. Rouvrez les infos de la photo avant de recommencer.', 502, $more);
}

function editResult(EditSettings $settings, string $file, array $now, string $state, string $kind): array
{
    clearstatcache(true, $file);
    $more = array_filter($now, static fn(mixed $value): bool => $value !== null) + array_diff_key(photoItem(['name' => '', 'path' => '', 'supported' => true, 'full' => $file]), ['name' => 0, 'path' => 0, 'supported' => 0, 'format' => 0]);
    if ($state === 'gap') {
        throw new EditError('suspended', editSuspended()->getMessage(), 409, $more);
    }
    return match (true) {
        $state === 'waiting' => ['result' => 'pending', 'message' => 'Enregistré dans Synology Photos, fichier en cours de mise à jour.'],
        $state === 'late' => ['result' => 'late', 'message' => 'Enregistré dans Synology Photos, mais le fichier n’est pas mis à jour.'],
        in_array($kind, EDIT_WRITTEN_KINDS, true) => ['result' => 'saved', 'message' => 'Enregistré.'],
        default => ['result' => 'saved_photos_only', 'message' => 'Enregistré dans Synology Photos. Ce format ne permet pas de modifier le fichier.'],
    } + $more;
}

/** Après « pending », la TV redemande où en est le fichier : {path}. */
function editCheck(EditSettings $settings, array $body): array
{
    editUnlocked($settings);
    $file = editFile($settings, $body);
    $store = new EditStore($settings);
    if (!$store->open(EDIT_LOCK_SECONDS)) {
        throw new EditError('edit_busy', 'Une autre modification est en cours. Réessayez dans quelques secondes.', 409);
    }
    try {
        $key = 'm' . md5($file);
        $open = $store->pending($key);
        if ($open === null) { // déjà contrôlée, par une autre demande
            if ($settings->suspended()) {
                throw editSuspended();
            }
            return ['result' => 'nothing'];
        }
        $store->sent = true;
        $state = $store->verify($key, EDIT_FILE_SECONDS);
        if (!$open['confirmed'] && ($state === 'waiting' || $state === 'late')) {
            throw editUnsure();
        }
        return editResult($settings, $file, $open['new'], $state, $open['kind']);
    } finally {
        $store->close();
    }
}

/* ---------------- Espace personnel ---------------- */

/*
 * Chacun modifie ses propres photos, avec sa session. Mêmes contrôles que dans l'espace partagé, mais rien n'est gardé
 * sur le NAS : ni copie, ni journal, ni nom. Le fichier est relu par Synology Photos et contrôlé en mémoire.
 */
const PERSONAL_EDIT_SUSPENDED = 'modifications-personnelles-suspendues.txt';
const PERSONAL_EDIT_START = 1048576 + 65536; // début du fichier, pour la fenêtre d'infos
const PERSONAL_EDIT_FILE_SECONDS = 12.0;     // attente du fichier : aucun contrôle plus tard
const PERSONAL_EDIT_READ_SECONDS = 8.0;

/** Contenu en mémoire, lu comme un fichier par les mêmes contrôles. « load » donne la suite quand seul le début est connu. */
final class MemoryFile
{
    public const SCHEME = 'photos-memoire';
    private static ?array $file = null;
    public mixed $context = null;
    private int $at = 0;

    /** @param callable(string): mixed $work reçoit un chemin, valable pendant cet appel seulement */
    public static function with(string $name, string $data, int $size, callable $load, callable $work): mixed
    {
        in_array(self::SCHEME, stream_get_wrappers(), true) || stream_wrapper_register(self::SCHEME, self::class);
        self::$file = ['data' => $data, 'size' => $size, 'load' => $load];
        try {
            return $work(self::SCHEME . '://photo/' . rawurlencode($name));
        } finally {
            self::$file = null;
        }
    }

    public function stream_open(string $path, string $mode): bool
    {
        return self::$file !== null && ($mode === 'r' || $mode === 'rb');
    }

    public function stream_read(int $count): string
    {
        if ($this->at + $count > strlen(self::$file['data']) && strlen(self::$file['data']) < self::$file['size']) {
            self::$file['data'] = '';
            self::$file['data'] = (string)(self::$file['load'])();
            self::$file['size'] = strlen(self::$file['data']);
        }
        $part = substr(self::$file['data'], $this->at, $count);
        $this->at += strlen($part);
        return $part;
    }

    public function stream_eof(): bool
    {
        return $this->at >= self::$file['size'];
    }

    public function stream_tell(): int
    {
        return $this->at;
    }

    public function stream_seek(int $offset, int $whence): bool
    {
        $to = $offset + match ($whence) { SEEK_CUR => $this->at, SEEK_END => self::$file['size'], default => 0 };
        if ($to < 0) {
            return false;
        }
        $this->at = $to;
        return true;
    }

    public function stream_stat(): array
    {
        return ['mode' => 0100444, 'size' => self::$file['size'] ?? 0, 'mtime' => 0, 'ino' => 0];
    }

    public function url_stat(string $path, int $flags): array|false
    {
        return self::$file === null ? false : $this->stream_stat();
    }
}

function handlePersonalEdit(string $view, PersonalPhotos $photos, array $session, string $cacheDir): ?array
{
    return match ($view) {
        'tags' => ['tags' => array_map(static fn(string $name): array => ['name' => $name], $photos->tags())],
        'edit' => personalEditInfo($photos, $session, personalEditBody(), $cacheDir),
        'save' => personalEditSave($photos, $session, personalEditBody(), $cacheDir),
        default => null,
    };
}

/** Numéro et textes dans le corps de la demande : rien dans l'adresse, donc rien dans les journaux du serveur web. */
function personalEditBody(): array
{
    $text = (string)file_get_contents('php://input', false, null, 0, EDIT_BODY_MAX + 1);
    $body = strtolower(trim(explode(';', (string)($_SERVER['CONTENT_TYPE'] ?? ''))[0])) === 'application/json' && strlen($text) <= EDIT_BODY_MAX
        ? json_decode($text, true, 8) : null;
    if (!is_array($body) || !is_int($body['id'] ?? null) || $body['id'] < 1 || $body['id'] >= SYNOLOGY_NO_ID) {
        throw new EditError('bad_request', 'Demande refusée.', 400);
    }
    return $body;
}

/** La photo, seulement si elle est dans l'espace de la personne connectée. Un administrateur n'y change rien. */
function personalOwnItem(PersonalPhotos $photos, array $session, int $id): array
{
    $item = $photos->item($id) ?? throw PersonalPhotos::notFound();
    if (!is_int($session['user'] ?? null) || ($item['owner_user_id'] ?? null) !== $session['user'] || !is_int($item['folder_id'] ?? null)
        || !is_string($item['filename'] ?? null) || ($item['type'] ?? '') === 'video') {
        throw new EditError('not_editable', 'Cette photo n’est pas modifiable.', 403);
    }
    return $item;
}

/** Ce que $work tire du fichier d'origine, ou null s'il n'est pas lisible. $startOnly : le début, et la suite seulement au besoin. */
function personalFile(PersonalPhotos $photos, array $item, bool $startOnly, callable $work): mixed
{
    $size = is_int($item['filesize'] ?? null) ? $item['filesize'] : 0;
    if (!isset(EDIT_KINDS[strtolower(pathinfo($item['filename'], PATHINFO_EXTENSION))]) || $size < 12 || $size > PERSONAL_FILE_MAX) {
        return null;
    }
    $part = $startOnly && $size > PERSONAL_EDIT_START;
    $photos->step(PERSONAL_EDIT_READ_SECONDS);
    $raw = $photos->original($item, $part ? PERSONAL_EDIT_START : 0);
    if ($raw === null) {
        return null;
    }
    $load = static fn(): ?string => $photos->original($item);
    return MemoryFile::with($item['filename'], $raw, $part && strlen($raw) === PERSONAL_EDIT_START ? $size : strlen($raw), $load, $work);
}

function personalSuspended(string $cacheDir): bool
{
    clearstatcache(true, $cacheDir . '/' . PERSONAL_EDIT_SUSPENDED);
    return file_exists($cacheDir . '/' . PERSONAL_EDIT_SUSPENDED);
}

function personalGap(): EditError
{
    return new EditError('suspended', 'Modifications arrêtées dans les espaces personnels : l’image d’une photo a changé après une modification. Comparez-la avec votre sauvegarde, et voyez le guide.', 409);
}

/** Ce qui est modifiable, pour la fenêtre d'infos. Une photo refusée n'explique rien de plus que dans l'espace partagé. */
function personalEditInfo(PersonalPhotos $photos, array $session, array $body, string $cacheDir): array
{
    $refused = static fn(string $reason, string $message): array => ['edit' => ['allowed' => false, 'reason' => $reason, 'message' => $message]];
    if (personalSuspended($cacheDir)) {
        return $refused('suspended', personalGap()->getMessage());
    }
    $item = personalOwnItem($photos, $session, $body['id']);
    if (!function_exists('xml_parser_create_ns')) {
        return $refused('xml_missing', 'Extension PHP « xml » inactive sur le NAS : cette photo ne peut pas être contrôlée, donc pas modifiée.');
    }
    $found = personalFile($photos, $item, true, static fn(string $file): ?array => ($digest = editDigest($file, true)) === null ? null : [$digest, fileDescription($file)]);
    if ($found === null) {
        return ['edit' => ['allowed' => false]];
    }
    [$digest, $description] = $found;
    // « thumb » : la clé de l'image peut changer avec le fichier.
    return ['thumb' => personalThumb($item['additional']['thumbnail'] ?? null), 'edit' => ['allowed' => true, 'unlocked' => true, 'copy' => false, 'writes_file' => in_array($digest['kind'], EDIT_WRITTEN_KINDS, true),
        'description' => itemDescription($item), 'file_description' => $description, 'tags' => editTags($known = itemTags($item), wholeTags($digest['tags'], $known))]];
}

/** Comme editSave(), sans copie ni journal. {id, old, new} ou {id, add, remove} */
function personalEditSave(PersonalPhotos $photos, array $session, array $body, string $cacheDir): array
{
    [$new, $add, $remove] = editWanted($body);
    ignore_user_abort(true);
    @set_time_limit(120);
    // Une modification à la fois. Ce fichier reste vide.
    $lock = @fopen($cacheDir . '/personal-edit.lock', 'c');
    if ($lock === false) {
        throw personalCacheError();
    }
    if (!flock($lock, LOCK_EX | LOCK_NB)) {
        throw new EditError('edit_busy', 'Une autre modification est en cours. Réessayez dans quelques secondes.', 409);
    }
    try {
        if (personalSuspended($cacheDir)) {
            throw personalGap();
        }
        $photos->step(EDIT_READ_SECONDS);
        $item = personalOwnItem($photos, $session, $body['id']);
        $current = ['description' => itemDescription($item), 'tags' => itemTags($item)];
        $found = personalFile($photos, $item, false, static fn(string $file): ?array => ($digest = editDigest($file)) === null ? null
            : [$digest, editPlan($file, $digest, $current, $new, $body['old'] ?? null, $add, $remove)]);
        if ($found === null) {
            throw new EditError('not_editable', 'L’application ne peut pas modifier cette photo sans risque.', 403);
        }
        [$digest, $plan] = $found;
        if ($plan === null) {
            return ['result' => 'same', 'message' => 'Aucun changement.'] + $current;
        }
        if ($plan['add'] !== []) {
            $photos->step(EDIT_READ_SECONDS);
            $plan = editPlanNames($plan, $photos->tags());
        }
        // Même photo, même dossier et même propriétaire juste avant d'écrire.
        $photos->step(EDIT_READ_SECONDS);
        $last = personalOwnItem($photos, $session, $item['id']);
        if ([$last['filename'], $last['folder_id'], $last['filesize'] ?? null, itemDescription($last), itemTags($last)]
            !== [$item['filename'], $item['folder_id'], $item['filesize'] ?? null, $current['description'], $current['tags']]) {
            throw new EditError('edit_busy', 'Cette photo est en cours de changement : rien n’est modifié. Réessayez dans une minute.', 409);
        }
        ['state' => $state, 'now' => $now, 'failure' => $failure] = editExchange($photos, $item['id'], $current, $plan);
        if ($state === 'refused') {
            throw $failure ?? new EditError('refused', 'Synology Photos n’a pas enregistré la modification. Rouvrez les infos de la photo.');
        }
        // Même sans confirmation, l'image est contrôlée si la session le permet encore.
        $wanted = $state === 'partial' ? ['description' => $plan['description'] === null ? null : $now['description'], 'tags' => $plan['new']['tags'] === null ? null : $now['tags']] : $plan['new'];
        $file = personalVerify($photos, $item, $digest, $wanted, $plan['old'], $cacheDir);
        if ($state === 'unsure') {
            throw $failure instanceof PersonalError && $failure->reason === 'personal_closed' ? $failure : editUnsure($now ?? []);
        }
        if ($state === 'partial') {
            throw editPartial($now);
        }
        return match (true) {
            !in_array($digest['kind'], EDIT_WRITTEN_KINDS, true) => ['result' => 'saved_photos_only', 'message' => 'Enregistré dans Synology Photos. Ce format ne permet pas de modifier le fichier.'],
            $file === 'done' => ['result' => 'saved', 'message' => 'Enregistré.'],
            $file === 'unknown' => ['result' => 'late', 'message' => 'Enregistré dans Synology Photos. Le fichier n’a pas pu être contrôlé.'],
            default => ['result' => 'late', 'message' => 'Enregistré dans Synology Photos, mais le fichier n’est pas encore à jour.'],
        } + $now;
    } finally {
        fclose($lock);
    }
}

/**
 * Le fichier a-t-il ces textes, avec une image intacte ? Il doit être lu deux fois à l'identique : il peut être en cours d'écriture.
 * Un fichier qui reste impossible à analyser jusqu'au bout vaut une image changée.
 * @return 'done'|'waiting'|'unknown' à jour ; pas encore à jour ; pas relu
 */
function personalVerify(PersonalPhotos $photos, array $item, array $digest, array $new, array $old, string $cacheDir): string
{
    $until = microtime(true) + PERSONAL_EDIT_FILE_SECONDS;
    $written = in_array($digest['kind'], EDIT_WRITTEN_KINDS, true);
    $seen = null;
    $twice = false;
    do {
        try {
            $photos->step(EDIT_READ_SECONDS);
            $item = $photos->item($item['id']) ?? $item; // taille et clé changent avec le fichier
            $now = is_int($item['filesize'] ?? null) && $item['filesize'] < 12 ? [null, 'vide']
                : personalFile($photos, $item, false, static fn(string $file): array => [editDigest($file), hash_file('sha256', $file)]);
        } catch (PersonalError $error) {
            if ($error->reason === 'personal_closed') {
                return 'unknown';
            }
            $now = null;
        }
        [$found, $whole] = $now ?? [null, null];
        $twice = $whole !== null && $whole === $seen;
        if ($twice && $found !== null) {
            if ($found['keep'] !== $digest['keep']) {
                throw personalSuspend($cacheDir);
            }
            if (!$written || fileMatches($found, $new, $old)) {
                return 'done';
            }
        }
        $seen = $whole;
        usleep((int)(EDIT_STABLE_SECONDS * 1000000));
    } while (microtime(true) < $until);
    if ($twice && $found === null) {
        throw personalSuspend($cacheDir);
    }
    return $whole === null ? 'unknown' : 'waiting';
}

/** Aucune copie n'existe : au premier écart, plus aucune modification dans les espaces personnels. */
function personalSuspend(string $cacheDir): EditError
{
    @file_put_contents($cacheDir . '/' . PERSONAL_EDIT_SUSPENDED, "Les modifications depuis la TV sont arrêtées dans les espaces personnels : après l'une d'elles, l'image d'une photo n'était plus la même.\r\n"
        . "Aucune copie n'est gardée pour ces photos : la personne qui a fait la modification doit comparer la photo avec sa sauvegarde.\r\n"
        . "Supprimez ensuite ce fichier pour permettre de nouveau ces modifications.\r\n");
    return personalGap();
}
