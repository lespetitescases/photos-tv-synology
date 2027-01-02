<?php
declare(strict_types=1);
// Usage : php tools/make-pin-hash.php VOTRE_CODE_PIN
//     ou php tools/make-pin-hash.php --modification VOTRE_CODE
// Affiche la ligne pin_hash (ou edit_hash) à coller dans server/config.php (sur le NAS, hors Git).
$edit = ($argv[1] ?? '') === '--modification';
if (PHP_SAPI !== 'cli' || $argc < ($edit ? 3 : 2)) {
    fwrite(STDERR, "Usage : php tools/make-pin-hash.php [--modification] VOTRE_CODE\n");
    exit(1);
}
$pin = $argv[$edit ? 2 : 1];
if (!preg_match('/^\d{6,10}$/D', $pin)) {
    fwrite(STDERR, "Le code doit contenir 6 à 10 chiffres.\n");
    exit(1);
}
echo "    '" . ($edit ? 'edit_hash' : 'pin_hash') . "' => '" . password_hash($pin, PASSWORD_DEFAULT) . "',\n";
