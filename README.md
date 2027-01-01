# Photos — Synology sur TV LG webOS

Application pour regarder sur une TV LG les photos rangées dans le dossier partagé
`photo` d'un NAS Synology, à la télécommande et sur le réseau local.

Il vous faut un **NAS Synology sous DSM 7**, avec Web Station et PHP 8.2, et une **TV LG
sous webOS**. Aucun logiciel n'est à installer sur la TV depuis la boutique de LG, hormis
son application Developer Mode, qui permet d'ajouter l'icône.

> **Projet personnel, fourni sans garantie.** L'application n'a été essayée que sur très
> peu d'appareils : elle peut ne pas fonctionner avec votre modèle de NAS ou de TV. Elle
> n'est ni affiliée à Synology ou à LG, ni approuvée par ces sociétés.

## Ce que fait l'application

- Navigation par dossiers à la télécommande ou à la Magic Remote, avec un code
  PIN à l'ouverture.
- Photos en plein écran et diaporama avec fondu, sous-dossiers compris si vous le
  souhaitez, et musique d'une webradio.
- Photos en portrait redressées automatiquement.
- Informations de prise de vue : date, appareil, réglages, lieu sur une petite
  carte, description…
- Tri par nom ou par date.
- En option, grâce à Synology Photos : photos de « Ce jour-là », classement par année
  et par mois, recherche par lieu, par mot-clé ou par texte.
- En option, en HTTPS : chacun voit son espace personnel Synology Photos avec son propre
  compte, sans que le mot de passe soit enregistré.
- Lecture seule : les photos du NAS ne sont jamais modifiées.

## Installer et mettre à jour

| Vous voulez… | Guide |
|---|---|
| Installer l'application sur le NAS et l'icône sur la TV | [Guide d'installation](docs/INSTALLATION.md) |
| Installer une nouvelle version sur le NAS | [Mise à jour en un clic](docs/MISE-A-JOUR-NAS.md), la méthode normale, ou [à la main](docs/INSTALLATION.md#mettre-lapplication-à-jour) |
| Activer « Explorer » : Ce jour-là, années et mois, recherche | [Relier l'application à Synology Photos](docs/SYNOLOGY-PHOTOS.md) |
| Chiffrer les échanges entre la TV et le NAS | [Ouvrir l'application en HTTPS](docs/HTTPS.md) |
| Voir ses photos personnelles | [Espace personnel](docs/ESPACE-PERSONNEL.md) |
| Garder l'icône sur la TV | [Prolonger le mode développeur](docs/INSTALLATION.md#prolonger-le-mode-développeur), toutes les 4 à 5 semaines |
| Retrouver l'icône disparue | [Réinstaller l'icône](docs/INSTALLATION.md#licône-a-disparu--la-réinstaller) |
| Résoudre un problème | [Dépannage](docs/INSTALLATION.md#dépannage) |

## Utilisation

### Dans un dossier

| Touche | Effet |
|---|---|
| Flèches, OK | Se déplacer, ouvrir |
| Haut, depuis la première rangée | Atteindre l'en-tête : chemin du dossier, boutons Explorer, Espace personnel, Diaporama et Tri |
| Retour | Dossier parent ; à la racine, quitter l'application |
| Bouton vert ou P | Lancer le diaporama |
| Bouton jaune ou T | Choisir le tri ; dans une liste de [lieux ou de mots-clés](#explorer), choisir une lettre |
| Bouton bleu ou I | Ouvrir [Explorer](#explorer), s'il est activé |

Un dossier affiche d'abord 10 éléments, sous-dossiers puis photos. Les suivants
arrivent par 10 quand vous atteignez la dernière rangée, ou à la molette.

Dans l'en-tête, gauche et droite changent d'élément, OK l'active et bas revient
aux photos. Chaque dossier du chemin affiché s'ouvre directement, aussi d'un clic.

Le numéro de version de l'application est affiché en bas du dossier principal.

### En plein écran

| Touche | Effet |
|---|---|
| Gauche, droite | Photo précédente, suivante |
| OK, bouton vert ou P | Lancer le diaporama ou le mettre en pause |
| Haut, bas | Ouvrir, fermer le panneau d'informations |
| Bas, pendant le diaporama | Changer la [durée de chaque photo](#diaporama) |
| Bouton bleu ou I | Ouvrir ou fermer ce panneau |
| Bouton rouge ou M, pendant le diaporama | Couper ou remettre la [musique](#musique) |
| Retour | Fermer le panneau, puis la photo |

En bas à gauche s'affiche la description de la photo, ou à défaut le nom du
fichier, suivi de la date de prise de vue si elle est connue. Le nom du fichier
reste toujours en tête du panneau d'informations.

Les textes affichés sur la photo s'effacent après 5 secondes ; une touche ou le
pointeur les fait revenir. Le [diaporama](#diaporama) a son propre affichage. Le
panneau d'informations, lui, reste ouvert d'une photo à l'autre.

Avec la Magic Remote, bougez le pointeur pour afficher les boutons ‹ › i ✕. Un
clic sur la photo équivaut à OK. Pendant le diaporama, deux boutons s'ajoutent :
♪ coupe ou remet la musique, et « 8 s » indique la durée de chaque photo et la change.

### Diaporama

Il se lance avec le bouton vert, la touche P ou le bouton **▶ Diaporama** de
l'en-tête, et change de photo toutes les 8 secondes, avec un fondu.

- Si le dossier contient des photos et des sous-dossiers, un menu propose ce
  dossier seulement, ou ce dossier et tous ses sous-dossiers. S'il ne contient que
  des sous-dossiers, leurs photos sont parcourues directement.
- L'ordre est celui du tri choisi : photos du dossier, puis chaque sous-dossier.
- Il part de la photo sélectionnée, sinon de la première, et s'arrête à la dernière.
- La flèche bas, ou le bouton « 8 s » au pointeur, passe à la durée suivante : 5, 8,
  12 ou 20 secondes, puis de nouveau 5. Un message indique la durée choisie, qui
  reste mémorisée sur la TV. Si le panneau d'informations est ouvert, la flèche bas
  le ferme.
- Chaque photo affiche pendant 3 secondes, en bas à gauche, sa description si elle
  en a une et sa date de prise de vue, ou à défaut la date du fichier. Le nom du
  fichier et le numéro de la photo restent masqués.

#### Musique

Le diaporama est accompagné par [Code Radio](https://coderadio.freecodecamp.org/),
la webradio de musique instrumentale de freeCodeCamp.

- Elle démarre avec le diaporama et s'arrête en pause, à la dernière photo, avec
  Retour ou quand l'application passe en arrière-plan. À la reprise, elle repart
  sur le direct.
- Le bouton rouge, la touche M ou le bouton ♪ la coupe ou la remet. Ce choix reste
  mémorisé sur la TV. Le volume se règle avec la télécommande de la TV.
- Si la radio ne répond pas, le message « Musique indisponible, le diaporama
  continue. » s'affiche, puis l'application réessaie d'elle-même.
- La TV a besoin d'Internet et reçoit environ 58 Mo par heure d'écoute.

Pour choisir une autre station ou ne pas avoir de musique du tout, voyez
[`music`](#réglages). La musique est diffusée en direct, sans enregistrement ni
rediffusion. Aucune condition d'utilisation propre à ce flux n'a été trouvée :
gardez-le pour un usage privé.

#### Économiseur d'écran de la TV

Pendant le diaporama, l'application demande à la TV de ne pas lancer son
économiseur d'écran. Pour protéger l'écran, elle le laisse démarrer :

- hors du diaporama : en pause, dans les dossiers ou sur une photo ;
- quand le panneau d'informations est ouvert ;
- si aucune nouvelle photo ne s'est affichée depuis 60 secondes ;
- après 4 heures sans toucher à la télécommande.

LG ne propose pas de réglage officiel pour cela. La méthode utilisée peut donc ne pas
fonctionner sur certaines TV, ou s'arrêter après une mise à jour. Si la TV refuse, [un message l'indique](docs/INSTALLATION.md#économiseur-décran-pendant-le-diaporama)
et le diaporama continue.

### Explorer

Explorer retrouve les photos par date, par lieu, par mot-clé ou par texte, quel que
soit leur dossier. Il n'apparaît qu'après
[un réglage sur le NAS](docs/SYNOLOGY-PHOTOS.md). Le bouton **Explorer** de l'en-tête, le bouton bleu ou la touche I ouvre un menu :

- **Ce jour-là** : photos prises le même jour les années passées, de l'année la plus
  récente à la plus ancienne. L'année est écrite sur chaque miniature, et l'année en
  cours est exclue. S'il n'y a rien, l'écran propose les 3 jours avant et après, sous
  le titre « Autour du… ». Les photos du 29 février sont aussi montrées le 28 des
  années non bissextiles.
- **Par année et par mois** : années, puis mois, du plus récent au plus ancien. Les
  photos d'un mois sont dans l'ordre de prise de vue.
- **Par lieu** et **Par mot-clé** : liste alphabétique, puis photos des plus récentes
  aux plus anciennes. Le bouton jaune, la touche T ou le bouton **Lettre** de l'en-tête
  va à une première lettre ; « # » regroupe les chiffres et les signes. Si deux lieux
  portent le même nom, leur région ou leur pays est ajouté.
- **Rechercher un texte** : voir [ci-dessous](#rechercher-un-texte).

Le plein écran, les informations et le diaporama fonctionnent comme dans un dossier.
Le diaporama part de la photo sélectionnée ; depuis la liste des mois, il parcourt
toute l'année. Retour revient à l'écran précédent, à la même place.

- Les nombres sont précédés de « environ » : Synology Photos compte aussi des fichiers
  que l'application n'affiche pas.
- Les listes de dates, de lieux et de mots-clés sont gardées une heure : une nouveauté
  peut mettre ce temps à y apparaître. Une couverture est gardée un jour.
- Les lieux et les mots-clés sont ceux de Synology Photos ; l'application ne les modifie
  pas. Une photo sans position GPS n'est dans aucun lieu.
- Les dates sont celles de Synology Photos. Une photo numérisée ou sans date de prise
  de vue peut être au mauvais endroit.

#### Rechercher un texte

Tapez de 2 à 80 caractères, puis validez avec **OK** ou **Rechercher**. Synology Photos
cherche dans les descriptions, les lieux, les mots-clés et les noms de fichiers. Les
résultats vont des plus récents aux plus anciens.

| Touche | Effet |
|---|---|
| OK | Lancer la recherche, ou activer le bouton **Effacer** s'il est sélectionné |
| Bas, haut | Aller aux boutons **Rechercher** et **Effacer**, revenir au champ |
| Effacement d'un clavier | Retirer une lettre |
| Retour | Fermer le clavier, puis l'écran ; pendant une recherche, l'annuler |
| Retour, depuis les résultats | Revenir au texte saisi, pour le corriger |

- **Les accents comptent** : « ete » ne trouve pas « été ».
- La première recherche d'un mot peut prendre plusieurs secondes ; la refaire est bien
  plus rapide. Au-delà de 10 secondes, elle s'arrête avec un message.
- Le dernier texte reste dans le champ jusqu'à la fermeture de l'application.
- Le clavier à l'écran est celui de la TV.

### Espace personnel

Le bouton **Espace personnel** de l'en-tête ouvre un écran de connexion. Avec votre compte
Synology, vous parcourez vos dossiers personnels, ou vos photos par année et par mois. Il
faut ouvrir l'application [en HTTPS](docs/HTTPS.md).

L'espace se ferme avec le bouton **Fermer l'espace personnel**, après 10 minutes sans
action ou après 2 heures au plus, avec un avertissement 30 secondes avant. Le bouton bleu
ouvre son menu. Tout est expliqué dans le [guide](docs/ESPACE-PERSONNEL.md).

### Code PIN

Saisissez-le au pavé affiché ou avec les chiffres de la télécommande, puis
validez avec **OK**. Il n'est redemandé qu'après 30 jours sans utilisation.

## Fonctionnement détaillé

### Tri

| Choix | Ordre |
|---|---|
| Automatique (par défaut) | Années récentes d'abord, puis autres dossiers et photos par nom |
| Nom | De A à Z, ou de Z à A, sans tenir compte des accents |
| Date | Récentes d'abord, ou anciennes d'abord |

Le menu s'ouvre aussi avec le bouton **Tri**, en haut à droite : flèche haut
depuis la première rangée, puis OK, ou clic. Les sous-dossiers restent toujours
avant les photos. Le choix vaut pour tous les dossiers et reste mémorisé sur la TV.

La date utilisée est, dans cet ordre :

- pour une photo : la prise de vue, sinon la date complète contenue dans son nom
  (`IMG_20240714_183205.jpg`), sinon la date de modification du fichier ;
- pour un dossier : la date au début de son nom (`2024`, `2024-07 Mariage`),
  sinon celle de sa première photo par nom.

Le premier tri par date d'un gros dossier affiche « Lecture des dates des
photos… ». Les dates sont ensuite conservées.

### Informations des photos

Une information absente du fichier n'a pas de ligne dans le panneau.

| Ligne | Contenu | Source |
|---|---|---|
| Prise de vue | Date et heure | EXIF |
| Appareil, Objectif | Marque et modèle | EXIF |
| Réglages | Vitesse, ouverture, ISO, focale, flash déclenché | EXIF |
| Dimensions | Largeur × hauteur après rotation, poids | Fichier |
| Lieu | Ville, coordonnées GPS et petite carte | IPTC, EXIF |
| Description, Auteur | Texte | IPTC ou EXIF |
| Mots-clés | Liste | IPTC |

Les données EXIF demandent l'extension PHP `exif` ; si elle est inactive, le
panneau le signale. Les métadonnées XMP ne sont pas lues. Les descriptions que les
appareils inscrivent d'eux-mêmes, comme « OLYMPUS DIGITAL CAMERA », sont ignorées.

### Carte

Quand une photo contient des coordonnées GPS, le panneau d'informations affiche
une petite carte avec un repère. Le fond vient
d'[OpenStreetMap](https://www.openstreetmap.org/copyright), sans compte ni clé. Le
NAS le demande à l'ouverture du panneau et le garde dans `cache/` au moins 7 jours.

Sans accès à Internet, un message remplace la carte et les coordonnées restent
affichées en texte. Le NAS réessaie au bout de 3 minutes.

Pour savoir ce qui est transmis, voyez [Sécurité et vie privée](#sécurité-et-vie-privée).

### Rotation

Les 8 orientations EXIF sont gérées, même sans l'extension `exif`. Une photo dont
le fichier n'indique pas d'orientation s'affiche telle quelle.

### Formats

| Format | Affichage | Informations |
|---|---|---|
| JPEG | Direct | Toutes |
| PNG, WebP, GIF | Direct | Dimensions et poids |
| HEIC | Aperçu créé par Synology Photos | EXIF et poids |
| RAW, TIFF, AVIF, BMP | Aperçu créé par Synology Photos | Poids, et dimensions si PHP sait les lire |

Ni PHP ni la TV ne décodent le HEIC : l'application reprend l'aperçu JPEG que
Synology Photos range dans `@eaDir`, moins net (1 280 px au plus). Sans aperçu, la
vignette indique « aperçu manquant » :
[comment le créer](docs/INSTALLATION.md#photos-heic-dun-téléphone).

Au-delà de 67 Mpx, ou moins si le profil PHP limite davantage la mémoire (environ
26 Mpx avec 128 Mo), une photo est trop grande pour être réduite par le NAS.
L'application utilise alors le même aperçu s'il existe, sinon la miniature incluse
dans le JPEG pour la grille, sinon l'original.

### Cache

Les miniatures sont créées à la première ouverture d'un dossier et les aperçus à
celle d'une photo, puis conservés dans `cache/`, comme les fonds de carte. Ceux qui n'ont pas été affichés depuis 180 jours sont
supprimés, puis recréés au besoin. Ce nettoyage a lieu au plus une
fois par jour et ne touche ni aux photos, ni à `config.php`, ni aux dates du tri.

## Réglages

Ils sont dans `config.php`, sur le NAS, à partir du modèle
[`config.example.php`](server/config.example.php).

| Réglage | Rôle | Par défaut |
|---|---|---|
| `photos_dir` | Dossier des photos | `/volume1/photo` dans le modèle |
| `pin_hash` | Empreinte du code PIN (4 à 10 chiffres, 6 au moins conseillés, `1234` refusé) | À définir |
| `cache_dir` | Dossier du cache | `cache/` |
| `allowed_hosts` | [Autres noms acceptés en HTTP](docs/INSTALLATION.md#adresse-refusée-en-http) pour ouvrir l'application | Aucun |
| `session_days` | Durée sans redemander le code PIN, prolongée à l'usage | 30 |
| `cache_days` | Conservation des miniatures non affichées ; 30 au minimum, `0` pour ne jamais nettoyer | 180 |
| `map` | Carte du lieu des photos ; `false` pour la désactiver | `true` |
| `map_tiles` | Autre service de fonds de carte : adresse en `https://` avec `{z}`, `{x}` et `{y}` | OpenStreetMap |
| `map_credit` | Mention affichée sous la carte, demandée par ce service | Mention d'OpenStreetMap |
| `map_contact` | Adresse de contact jointe aux demandes de fonds de carte | Aucune |
| `music` | Musique du diaporama ; `false` pour la désactiver, ou adresse directe d'un flux MP3 ou AAC en `https://`, ou en `http://` si l'application est elle-même en HTTP | `true` : Code Radio |
| `synology_account` | Chemin du fichier du compte Synology Photos, qui active [Explorer](docs/SYNOLOGY-PHOTOS.md) | Absent : pas d'Explorer |
| `personal_space` | Bouton [Espace personnel](docs/ESPACE-PERSONNEL.md) ; `false` pour le masquer et refuser les connexions | `true` |
| `synology_port`, `synology_https_port` | Ports HTTP et HTTPS de DSM, s'ils ont été changés | 5000, 5001 |

La TV reçoit l'adresse indiquée dans `music` : n'y mettez ni mot de passe ni clé
privée. Une adresse invalide, ou contenant un identifiant, donne un diaporama sans
musique et sans message.

Seuls `photos_dir` et `pin_hash` sont indispensables.

Changer `pin_hash` déconnecte tous les appareils. C'est la seule façon sûre de retirer
l'accès à l'un d'eux.

## Sécurité et vie privée

- **N'ouvrez et ne redirigez aucun port de votre box vers l'application**, même en
  HTTPS : elle n'est prévue que pour le réseau local.
- **Chiffrement.** Après l'installation, l'application est en HTTP : le code PIN et les
  photos passent en clair sur le réseau local. Pour les chiffrer, [passez en
  HTTPS](docs/HTTPS.md).
- **Essais du code PIN.** Après 5 codes faux, il faut attendre 1 minute, puis 5, 15 et 60
  minutes si les erreurs continuent. Cette attente vaut pour tous les appareils à la fois ;
  ceux qui sont déjà connectés ne sont pas concernés.
- **Adresse d'ouverture.** En HTTP, l'application n'accepte que l'adresse IP du NAS, un nom
  sans point ou un nom en `.local`, pour qu'un site malveillant ne puisse pas se faire passer
  pour elle. En HTTPS, le certificat joue ce rôle.
- Seuls les fichiers du dossier des photos sont accessibles. Les dossiers système
  et la corbeille sont masqués.
- **Deux fonctions utilisent Internet : la carte et la musique.**
- **Carte.** Quand vous ouvrez le
  panneau d'une photo géolocalisée, le NAS demande à OpenStreetMap les morceaux de
  carte voisins, d'environ 3 km de côté en France. Le service peut donc connaître
  cette zone, l'adresse Internet de votre box et le nom et la version de
  l'application, ainsi que `map_contact` si vous l'avez rempli. Il ne reçoit ni la
  photo, ni son nom, ni ses coordonnées exactes. La TV ne le contacte pas.
- **Musique.** Pendant le diaporama, la TV se connecte elle-même à la radio, sans
  passer par le NAS. La radio peut donc connaître l'adresse Internet de votre box,
  le navigateur de la TV et les heures d'écoute. Elle ne reçoit ni photo, ni nom,
  ni adresse du NAS. Couper la musique avec la télécommande ferme la connexion.
- **Pour que l'application n'utilise plus Internet**, ajoutez `'map' => false,` et
  `'music' => false,` dans `config.php`. Les coordonnées restent affichées en
  texte. Seule la [mise à jour en un clic](docs/MISE-A-JOUR-NAS.md), si vous l'avez
  mise en place, contacte encore GitHub quand vous la lancez.
- **Explorer** se connecte à Synology Photos à l'intérieur du NAS, sans Internet ni
  port à ouvrir, avec un compte réservé qui peut seulement consulter les photos. Son
  mot de passe est **en clair** dans un fichier, à garder dans un dossier partagé
  privé. Un compte administrateur est refusé quand DSM permet de le reconnaître. Le
  mot de passe n'est ni transmis à la TV, ni écrit dans le cache.
- **Texte recherché.** L'application ne l'enregistre pas et ne le met pas dans l'adresse
  de la page, pour qu'il ne figure pas dans les journaux du serveur web. Il est transmis
  à Synology Photos, à l'intérieur du NAS.
- **Espace personnel.** Il est refusé en HTTP. L'identifiant, le mot de passe et le code ne
  sont écrits nulle part, et les photos personnelles n'entrent pas dans le cache du NAS.
  **Avec un compte administrateur, la session ouverte a tous les droits de ce compte** :
  voyez [les limites](docs/ESPACE-PERSONNEL.md#limites-à-connaître).
- Ne publiez jamais `config.php` ni `compte.txt`. Git les ignore.

## Limites connues

- Pas de vidéos, pas d'albums de Synology Photos.
- La recherche porte sur un seul critère à la fois, et pas sur les personnes.
- L'espace personnel n'a ni recherche, ni « Ce jour-là », ni tri, et ne s'ouvre que pour
  une personne à la fois.
- La première ouverture d'un dossier est plus lente, le temps de créer ses
  miniatures.
- L'interface affiche des aperçus de 1 920 px au plus, pas les originaux.
- Le blocage de l'[économiseur d'écran](#économiseur-décran-de-la-tv) repose sur une
  méthode non officielle.
- Explorer et l'espace personnel utilisent une API que Synology ne documente pas : une
  mise à jour de DSM ou de Synology Photos peut les arrêter, sans gêner le reste.

## Pour les développeurs

### Architecture

```text
TV LG webOS
  ├─ webradio, sur Internet : musique du diaporama, lue directement par la TV
  └─ lanceur (webos/) : icône du menu, ouvre l'adresse du NAS
       └─ Web Station, PHP 8.2 : interface (web/) et API (server/api.php)
            ├─ dossier photo, en lecture seule
            ├─ Synology Photos, sur 127.0.0.1 : Explorer (server/synology.php), facultatif,
            │          et espace personnel (server/personal.php), en HTTPS seulement
            └─ cache/ : miniatures, aperçus, dates du tri, fonds de carte, essais de PIN,
                       session et résultats de Synology Photos, session personnelle chiffrée
```

Docker n'est pas nécessaire, car tous les NAS ne le proposent pas. Web Station et PHP, avec
les extensions `gd`, `exif`, `curl` et `openssl`, suffisent sans Composer ni autre dépendance.
L'interface n'utilise aucun framework.

| Dossier | Contenu |
|---|---|
| `changelogs/` | Texte de la release de chaque version |
| `server/` | API et modèle de configuration |
| `web/` | Interface de la TV |
| `webos/` | Lanceur à installer sur la TV |
| `tools/` | Assemblage des fichiers, empreinte du PIN, icônes, mise à jour du NAS, modèle de `compte.txt` |
| `tests/` | Serveur d'essai et tests automatiques |
| `docs/` | Guides d'installation, de mise à jour, de réglage d'Explorer, de passage en HTTPS et d'espace personnel |

### API

Les requêtes passent par `api.php?action=…`. Hormis `status`, `login` et `logout`,
elles exigent le cookie obtenu avec le code PIN.

| Action | Paramètres | Réponse |
|---|---|---|
| `status` | | `authenticated`, `app`, `version` |
| `login` | POST JSON `{"pin": "…"}` | `ok` et cookie de session |
| `logout` | | `ok` |
| `list` | `path`, `offset`, `limit` (200 par défaut, 500 au plus), `sort` (`auto`, `name`, `date`), `order` (`asc`, `desc`), `focus` | `path`, `breadcrumb`, `folders`, `photos`, `totalFolders`, `totalPhotos`, `totalSupported`, `offset`, `hasMore`, `appVersion`, `music` (adresse du flux, vide sans musique), `explorer` (réglé ou non), `personal` (proposé ou non) |
| `slides` | `path`, `sort`, `order`, `limit` (10 par défaut, 50 au plus), `start`, puis `folder` et `offset` | `photos` du dossier et de ses sous-dossiers, `next` : paramètres de la suite, ou `null` à la fin |
| `info` | `path` | `taken` (`AAAA-MM-JJ` ou `null`), `description`, `details` (liste de `label` et `value`), `map`, `mapCredit`, `exifAvailable` |
| `map` | `path` | Image de la carte |
| `explore` | `view=day` avec `date`, ou `view=photos` avec `year` et `month` facultatif ; `offset`, `limit` (10 par défaut, 50 au plus) | `photos`, `next` (position suivante ou `null`) ; pour `day`, aussi `title`, `near`, `count`, `years` |
| `explore` | `view=months` | `years` : années, mois et nombres |
| `explore` | `view=cover` avec `year` et `month` facultatif | `cover` : première photo affichable, ou `null` |
| `explore` | `view=places` ou `view=tags` | `places` ou `tags` : liste de `id`, `name` et `count`, par ordre alphabétique |
| `explore` | `view=photos` avec `place` ou `tag` (un `id` de ces listes) ; `offset`, `limit` | `photos`, `next` |
| `explore` | `view=cover` avec `place` ou `tag` | `cover` |
| `explore` | `view=search` dans l'adresse, et POST JSON `{"text": "…", "offset": 0, "limit": 10}` | `photos`, `next`, `ignored` (résultats non affichables de cette page) |
| `explore` | `view=search_check` | `ready` : vérification, une fois par jour, que Synology Photos filtre bien les recherches ; demandée à l'ouverture de l'écran de saisie |
| `personal` | `view=login`, et POST JSON `{"account": "…", "password": "…", "otp": ""}` | `open`, `root` (premier dossier), `idle_left` et `total_left` (secondes restantes), et cookie de session |
| `personal` | `view=alive`, en POST : action de l'utilisateur ou diaporama en marche | Comme `login` ; prolonge les 10 minutes |
| `personal` | `view=close`, en POST | `open` à `false` |
| `personal` | `view=status` | Comme `login`, sans prolonger, ou `open` à `false` |
| `personal` | `view=folders` avec `id` (premier dossier par défaut), `offset`, `limit` (200 au plus) | `folders` : `id`, `name`, `cover` ; `next` |
| `personal` | `view=months` | `years` : années, mois et nombres |
| `personal` | `view=photos` avec `folder`, ou `year` et `month` facultatif ; `offset`, `limit` (10 par défaut, 50 au plus) | `photos`, informations comprises, et `next` |
| `personal` | `view=image` avec `id` et `key` (`thumb` d'une photo), `w` (480, 1920) | Image |
| `personal` | `view=map` avec `id` d'une photo | Image de la carte |
| `thumb` | `path`, `w` (320, 480, 640) | Image |
| `photo` | `path`, `w` (1280, 1920, 2560, 0 = original) | Image |

- En cas d'échec, la réponse est un JSON avec `error` et, le plus souvent,
  `message`. L'interface affiche ce message à la place d'une photo illisible.
- `offset` et `limit` comptent les dossiers puis les photos, dans une seule suite.
  `focus` prolonge la page jusqu'à l'élément de ce chemin.
- Avec `sort=date`, la réponse de `list` et de `slides` peut contenir
  `"pending": true`, `done` et `total` tant que des dates restent à lire.
  Refaites la même requête, avec les paramètres de `next` pour `slides`.
- `personal` exige HTTPS, le code PIN et une demande venant de l'application. Une session
  fermée donne une erreur 401 `personal_closed`. Aucune réponse n'est gardée en cache.
- `explore` et `personal` peuvent répondre avec peu ou pas de photos alors que `next` n'est pas `null` :
  poursuivez à cette position. Une panne de Synology Photos ou une recherche trop longue
  donne une erreur 502.
- Un `id` absent de la liste donne `photos` vide, sans erreur. Un texte refusé donne une
  erreur 400. Une seule recherche par texte s'exécute à la fois.

### Essayer et tester

```bash
./tests/run-local.sh            # http://127.0.0.1:8088/, PIN 2468, photos de test
python3 tests/test-api.py       # API
python3 tests/test-recherche.py # recherche par lieu, mot-clé et texte ; --tv : écran
python3 tests/test-personnel.py # espace personnel ; --tv : écran
python3 tests/test-connexion.py # code PIN et adresses acceptées
bash tests/test-mise-a-jour.sh  # script de mise à jour du NAS
```

Les cinq premiers demandent PHP avec `gd`, `exif` et `curl`, Python et Pillow ;
`test-personnel.py` et `test-connexion.py` demandent aussi gcc, et l'option `--tv`, Node et Playwright, plus
openssl pour `test-personnel.py`. Le dernier demande PHP, git, curl, openssl, Python et un serveur OpenSSH,
et se lance sans être root.

Pour proposer une correction, lisez [CONTRIBUTING.md](CONTRIBUTING.md).

## Signaler un problème

Ouvrez un ticket, sans y mettre l'adresse ou le nom de votre NAS, `config.php`,
`compte.txt`, ni de capture montrant vos photos. **Une faille de sécurité ne se signale pas
dans un ticket** : suivez [SECURITY.md](SECURITY.md).

## Licence

Le code est sous licence [MIT](LICENSE).

Les fonds de carte viennent d'[OpenStreetMap](https://www.openstreetmap.org/copyright) et
la musique de [Code Radio](https://coderadio.freecodecamp.org/) : ces services ont leurs
propres conditions d'utilisation. Synology, DSM et Synology Photos sont des marques de
Synology Inc. ; LG et webOS sont des marques de LG Electronics Inc.
