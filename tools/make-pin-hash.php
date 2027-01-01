<?php
declare(strict_types=1);
// Usage : php tools/make-pin-hash.php VOTRE_CODE_PIN
// Affiche la ligne pin_hash à coller dans server/config.php (sur le NAS, hors Git).
if (PHP_SAPI !== 'cli' || $argc < 2) {
    fwrite(STDERR, "Usage : php tools/make-pin-hash.php VOTRE_CODE_PIN\n");
    exit(1);
}
$pin = $argv[1];
if (!preg_match('/^\d{6,10}$/D', $pin)) {
    fwrite(STDERR, "Le code PIN doit contenir 6 à 10 chiffres.\n");
    exit(1);
}
echo "    'pin_hash' => '" . password_hash($pin, PASSWORD_DEFAULT) . "',\n";
