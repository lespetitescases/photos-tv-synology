<?php
declare(strict_types=1);
// Usage : php tools/make-pin-hash.php VOTRE_CODE_PIN
// Affiche la ligne pin_hash à coller dans server/config.php (sur le NAS, hors Git).
if (PHP_SAPI !== 'cli' || $argc < 2) {
    fwrite(STDERR, "Usage : php tools/make-pin-hash.php VOTRE_CODE_PIN\n");
    exit(1);
}
$pin = $argv[1];
if (!preg_match('/^\d{4,10}$/', $pin)) {
    fwrite(STDERR, "Le code PIN doit contenir 4 à 10 chiffres.\n");
    exit(1);
}
if ($pin === '1234') {
    fwrite(STDERR, "Choisissez un autre code que 1234 (refusé par l'application).\n");
    exit(1);
}
if (strlen($pin) < 6) {
    fwrite(STDERR, "Conseil : 6 chiffres au moins sont bien plus difficiles à deviner.\n");
}
echo "    'pin_hash' => '" . password_hash($pin, PASSWORD_DEFAULT) . "',\n";
