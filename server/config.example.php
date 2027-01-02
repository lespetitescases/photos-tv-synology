<?php
/*
 * Configuration — copiez ce fichier en config.php (dans le même dossier,
 * sur le NAS) et adaptez les valeurs. Ne commitez jamais config.php.
 */
return [
    // Dossier photos du NAS, en lecture seule. Vérifiez le numéro de volume
    // (en général /volume1/photo, parfois /volume2/photo).
    'photos_dir' => '/volume1/photo',

    // Cache des miniatures (doit être inscriptible par le groupe http).
    'cache_dir' => __DIR__ . '/cache',

    // Hash de VOTRE code PIN (6 à 10 chiffres, sinon il est refusé), à générer avec :
    //   php tools/make-pin-hash.php VOTRE_CODE
    // La valeur ci-dessous correspond au code d'exemple 1234, qui est
    // REFUSÉ par l'application : remplacez-la obligatoirement.
    'pin_hash' => '$2y$10$V80Ej5WW7/56GFSY7KUQt.CfXPc2NBDFGS0D/Kv1pTsUZfe4CrcFO',

    // Facultatif, autres noms acceptés en http:// pour ouvrir l'application. Sans réglage :
    // adresse IP, nom sans point ou en .local. En https://, tous les noms marchent.
    // 'allowed_hosts' => ['photos.exemple.org'],

    // Durée de la session après saisie du PIN, en jours.
    'session_days' => 30,

    // Miniatures non affichées depuis ce nombre de jours : supprimées du cache
    // (elles se recréent à la demande). 30 au minimum, 0 pour ne jamais nettoyer.
    'cache_days' => 180,

    // Petite carte dans les informations d'une photo géolocalisée. Le NAS demande
    // alors des fonds de carte à OpenStreetMap ; false pour ne rien demander.
    'map' => true,
    // Facultatif, autre service de tuiles (la clé éventuelle reste sur le NAS) :
    // 'map_tiles' => 'https://exemple.org/{z}/{x}/{y}.png?key=VOTRE_CLE',
    // 'map_credit' => '© mention demandée par ce service',
    // Facultatif, adresse de contact ajoutée aux demandes de fonds de carte :
    // 'map_contact' => 'https://exemple.org',

    // Musique pendant le diaporama : webradio Code Radio (freeCodeCamp), que la TV
    // écoute directement sur Internet ; false pour ne pas en avoir.
    'music' => true,
    // Ou une autre station, par l'adresse directe de son flux MP3 ou AAC. La TV
    // reçoit cette adresse : n'y mettez ni mot de passe ni clé privée.
    // 'music' => 'https://exemple.org/flux.mp3',

    // Facultatif, bouton « Explorer » (dates, lieux, mots-clés, personnes, texte) : fichier contenant
    // l'identifiant et le mot de passe d'un compte DSM réservé à l'application, dans un
    // dossier partagé privé, hors de « web ». Droits de ce compte : voir docs/SYNOLOGY-PHOTOS.md.
    // 'synology_account' => '/volume1/photos-tv-prive/compte.txt',
    // Bouton « Espace personnel » : chacun voit ses propres photos en tapant son compte Synology
    // sur la TV. Il demande une adresse en https:// ; false pour masquer le bouton.
    'personal_space' => true,
    // Facultatif, permettre à chacun de modifier la description et les mots-clés de ses propres photos dans cet
    // espace. Aucune copie des originaux n'est gardée : sauvegardez vos photos avant.
    // 'personal_edit' => true,

    // Facultatif, modifier les textes des photos depuis la TV, en https:// seulement. Dossiers où c'est permis,
    // avec leurs sous-dossiers, par leur chemin dans le dossier photos. Liste vide : rien n'est modifiable.
    // Le compte ci-dessus doit aussi en avoir le droit dans Synology Photos. Sauvegardez vos photos avant.
    // 'edit_folders' => ['Vacances', 'Famille/2024'],
    // Hash du code demandé avant de modifier, 6 à 10 chiffres et différent du code PIN, à générer avec :
    //   php tools/make-pin-hash.php --modification VOTRE_CODE
    // 'edit_hash' => '',

    // Ports de DSM, s'ils ont été changés :
    // 'synology_port' => 5000,
    // 'synology_https_port' => 5001,
];
