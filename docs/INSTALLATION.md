# Installer Photos pas à pas : NAS Synology et TV LG

Ce guide vise un **NAS Synology sous DSM 7** et une **TV LG sous webOS**.
L'installation se fait dans cet ordre, car la TV ne fait qu'ouvrir une page
servie par le NAS :

1. [Préparer l'ordinateur et les fichiers](#partie-1--préparer-lordinateur)
2. [Installer l'application sur le NAS](#partie-2--le-nas-synology)
3. [Installer l'icône sur la TV](#partie-3--la-tv-lg)

Les menus de DSM et de la TV changent un peu d'un modèle et d'une version à l'autre : un
intitulé peut différer de celui du guide.

## À noter avant de commencer

| Information | Dans le guide |
|---|---|
| Adresse IP locale du NAS | `ADRESSE-DU-NAS` |
| Adresse IP locale de la TV | `ADRESSE-DE-LA-TV` |
| Port de l'application | `8088` |
| Dossier des photos | `/volume1/photo` |
| Code PIN : 6 à 10 chiffres, obligatoirement, et aucun code cité en exemple dans ce dépôt | `VOTRE_CODE` |

Remplacez ces repères par vos valeurs dans toutes les commandes. Une adresse IP est faite de
quatre nombres séparés par des points ; celle du NAS est affichée dans **Panneau de
configuration → Réseau**.

Il vous faut un compte administrateur DSM, un ordinateur sur le même réseau
que le NAS et la TV, et un compte LG (gratuit).

---

## Partie 1 — Préparer l'ordinateur

### 1.1 Récupérer le code

Sur la page GitHub du dépôt, cliquez sur **Code → Download ZIP**, puis décompressez
l'archive.

Toutes les commandes du guide se lancent dans un terminal ouvert **dans le
dossier décompressé**.

### 1.2 Assembler les fichiers destinés au NAS

**Sous Linux ou macOS :**

```bash
bash tools/build-nas-app.sh
```

Le résultat est dans `dist/nas-app/`.

**Sous Windows**, ou sans terminal : créez un dossier `nas-app` et copiez-y ces
fichiers, tous au même niveau :

- depuis `server/` : `api.php`, `synology.php`, `personal.php`, `edit.php` et `config.example.php` ;
- depuis `web/` : `index.html`, `style.css` et `app.js` ;
- un sous-dossier vide nommé `cache`.

Le script copie aussi des fichiers `.htaccess`. Ils ne servent qu'avec Apache ;
ce guide utilise Nginx.

> Application déjà installée ? Passez directement à
> [Mettre l'application à jour](#mettre-lapplication-à-jour).

---

## Partie 2 — Le NAS Synology

### 2.1 Fixer l'adresse IP du NAS

Dans l'interface de votre box, réservez une adresse IP pour le NAS (« bail DHCP
statique » ou « réservation DHCP »). Si l'adresse changeait, l'icône de la TV ne
trouverait plus le NAS.

### 2.2 Installer les paquets

Dans **Centre de paquets**, installez :

- **Web Station** ;
- **PHP 8.2**.

S'ils sont déjà présents, **mettez-les à jour**. Vérifiez que le paquet PHP 8.2
est en version **8.2.35-0171 ou plus récente** : les versions antérieures ont une
faille critique
([Synology-SA-26:14](https://www.synology.com/en-global/security/advisory/Synology_SA_26_14)).

### 2.3 Repérer le dossier des photos

Dans **File Station**, faites un clic droit sur le dossier `photo` →
**Propriétés** et relevez l'emplacement, en général `/volume1/photo`.

> Les photos doivent être dans le dossier partagé `photo`. L'espace personnel
> de Synology Photos, rangé dans le dossier `homes`, ne convient pas : Web Station
> [interdit l'accès à `homes`](https://kb.synology.com/en-af/DSM/help/WebStation/application_webserv_php?version=7).
> Ces photos se regardent avec le bouton [Espace personnel](ESPACE-PERSONNEL.md).

### 2.4 Copier l'application

1. Dans **File Station**, ouvrez le dossier partagé `web` (créé par Web Station).
2. Créez-y un dossier **`photos-tv`**.
3. Déposez-y le **contenu** de `nas-app`, pas le dossier lui-même.

Vous devez obtenir :

```text
web/photos-tv/
├── api.php
├── app.js
├── cache/
├── config.example.php
├── edit.php
├── index.html
├── personal.php
├── style.css
└── synology.php
```

### 2.5 Donner les droits au groupe `http`

Web Station accède aux fichiers avec le **groupe système `http`**.

**Photos, en lecture seule :**

1. **Panneau de configuration → Dossier partagé**, sélectionnez `photo`, puis
   **Modifier → Autorisations**.
2. Dans le menu déroulant, choisissez **Groupes locaux**.
3. Sur la ligne `http`, cochez **Lecture seule** et enregistrez. Si le groupe a
   déjà **Lecture/écriture** (Synology Photos peut en avoir besoin), n'y touchez
   pas : l'application n'écrit jamais elle-même dans ce dossier.

Les photos envoyées par un téléphone peuvent échapper à ce réglage. Si elles
s'affichent vides ou avec « Lecture refusée », voyez
[Donner la lecture des photos au groupe `http`](#donner-la-lecture-des-photos-au-groupe-http).

**Application, en lecture :** le groupe `http` lit par défaut le dossier partagé
`web`. Vérifiez-le au même endroit, sur `web`.

**Cache, en lecture et écriture :**

1. Dans **File Station**, sélectionnez `web/photos-tv/cache`, puis **Action →
   Propriétés → Autorisation → Créer**.
2. Utilisateur ou groupe : **`http`** (le groupe). Type : **Autoriser**.
   Appliquer à : tout. Cochez **Lecture** et **Écriture**, puis enregistrez.

### 2.6 Choisir le code PIN

Choisissez **de 6 à 10 chiffres**, sans date de naissance ni suite évidente comme `123456`.
L'application refuse un code plus court, qui se devine trop vite.

L'application ne stocke pas le code mais son empreinte (« hash »).
Obtenez-la par l'une de ces deux méthodes.

**A. PHP est installé sur votre ordinateur** (remplacez `VOTRE_CODE`) :

```bash
php tools/make-pin-hash.php VOTRE_CODE
```

**B. Sinon, sur le NAS :**

1. **Panneau de configuration → Terminal & SNMP** : cochez **Activer le
   service SSH**.
2. Depuis l'ordinateur, connectez-vous avec votre compte administrateur DSM :

   ```bash
   ssh VOTRE_COMPTE@ADRESSE-DU-NAS
   ```

3. Lancez cette commande, tapez le code (il ne s'affiche pas), puis Entrée :

   ```bash
   read -rs PIN; export PIN; php82 -r '$p = getenv("PIN"); echo preg_match("/^[0-9]{6,10}$/D", $p) ? password_hash($p, PASSWORD_DEFAULT) : "Code refusé : il faut 6 à 10 chiffres.", PHP_EOL;'; unset PIN
   ```

   Si « Code refusé » s'affiche, relancez la commande avec un autre code.

   Si `php82` est introuvable, cherchez le nom exact avec
   `ls /usr/local/bin/php*`.
4. Copiez le résultat, puis **désactivez SSH** si vous ne l'utilisez pas.

Dans les deux cas, l'empreinte commence par `$2y$`.

### 2.7 Créer `config.php`

1. Sur l'ordinateur, copiez `config.example.php` et nommez la copie
   **`config.php`**.
2. Ouvrez-la dans un éditeur de texte brut et modifiez deux lignes :

   ```php
   'photos_dir' => '/volume1/photo',
   'pin_hash' => '$2y$10$…votre empreinte…',
   ```

   Gardez les **apostrophes simples** autour de l'empreinte et la virgule finale.
3. Déposez `config.php` dans `web/photos-tv/` sur le NAS.
4. Vérifiez que le groupe `http` peut **lire** ce fichier : dans **File
   Station**, sélectionnez `config.php`, puis **Action → Propriétés →
   Autorisation**. Si `http` n'y a pas la **Lecture**, ajoutez-la avec
   **Créer** (utilisateur ou groupe : `http`, type : **Autoriser**). L'écriture
   n'est pas nécessaire.

> Sans ce droit de lecture, l'application répond par une **erreur 500**, même
> si le contenu de `config.php` est correct.

Ne publiez jamais ce fichier sur GitHub.

### 2.8 Créer le profil PHP

Dans **Web Station → Paramètres du langage de script → PHP → Créer** :

1. Nom : `photos-tv`. Version : **PHP 8.2**.
2. Onglet **Extensions** : cochez **`gd`** (miniatures), **`exif`** (date, appareil,
   réglages et GPS des photos), **`curl`** et **`openssl`** (fonds de carte) et, si elle est proposée,
   **`mbstring`** (anciens noms accentués).
3. Onglet **Paramètres**, `open_basedir` : choisissez **Personnalisé**.
   **Conservez** la valeur présente et ajoutez à la fin, avec les deux-points :

   ```text
   :/volume1/web/photos-tv:/volume1/photo
   ```

   `open_basedir` est la liste des dossiers que PHP a le droit d'ouvrir, séparés par
   des deux-points. Sans cet ajout, il ne peut pas lire les photos. Adaptez `volume1`
   si besoin.
4. Cliquez sur **Créer**.

### 2.9 Créer le service, puis le portail

Web Station demande deux éléments : un *service* (quoi servir) et un *portail*
(à quelle adresse).

**Le service : Web Station → Service Web → Créer**

1. Type : **Site Web en langage de script natif**.
2. Langage : **PHP 8.2**, profil **`photos-tv`**.
3. Nom : `photos-tv`. Racine du document : `web/photos-tv`.
4. Serveur principal HTTP : **Nginx**.
5. Validez.

**Le portail : Web Station → Portail Web → Créer**

1. Choisissez **Portail de services Web**, puis le service `photos-tv`.
2. Type de portail : **Basée sur un port**.
3. Cochez **HTTP** et saisissez **`8088`**. Laissez HTTPS et HSTS décochés : vous
   pourrez [passer en HTTPS](HTTPS.md) une fois l'application en marche.
4. Validez.

> **Web Station vous demande un nom d'hôte ?** Le type choisi est « Basée sur un
> nom », qui exige un nom que votre réseau sache résoudre. Choisissez **Basée
> sur un port** : aucun nom d'hôte n'est demandé. Si le portail existe déjà,
> supprimez-le et recréez-le.

Si le pare-feu de DSM est actif (**Panneau de configuration → Sécurité →
Pare-feu**), autorisez le port `8088` pour votre réseau local seulement.

> **N'ouvrez et ne redirigez jamais ce port sur votre box.** L'application est
> conçue pour rester sur le réseau local.

### 2.10 Vérifier avant de passer à la TV

1. Sur l'ordinateur, ouvrez `http://ADRESSE-DU-NAS:8088/api.php`.
   Vous devez voir :

   ```json
   {"authenticated":false,"app":"photos-webos-synology","version":"1.1.0"}
   ```

2. Ouvrez `http://ADRESSE-DU-NAS:8088/`, saisissez le code PIN et ouvrez un
   dossier. Les premières miniatures sont lentes à venir, c'est normal.
3. Ouvrez la même adresse dans le **navigateur de la TV**.

Si ces trois points fonctionnent, le NAS est prêt et l'application est déjà
utilisable sur la TV. La partie 3 ajoute l'icône dans le menu. En cas de
problème, voyez le [dépannage du NAS](#côté-nas).

---

## Partie 3 — La TV LG

### 3.1 Activer le mode développeur

1. Créez un compte sur <https://webostv.developer.lge.com>.
2. Sur la TV, ouvrez la boutique d'applications, cherchez **Developer Mode**
   (de LG) et installez-la.
3. Ouvrez-la et connectez-vous avec ce compte.
4. Activez **Dev Mode Status**. La TV redémarre.
5. Rouvrez **Developer Mode** et activez **Key Server**.
6. Notez l'**adresse IP** et la **Passphrase** de 6 caractères. Laissez
   l'application ouverte jusqu'à l'étape 3.4.

### 3.2 Installer l'outil LG sur l'ordinateur

Installez [Node.js](https://nodejs.org) **version 20 ou plus**, puis :

```bash
npm install -g @webos-tools/cli
```

Si Linux ou macOS refuse avec `EACCES`, lancez
`npm config set prefix ~/.local`, recommencez, et vérifiez que `~/.local/bin`
est dans votre `PATH`.

### 3.3 Préparer l'icône et l'adresse du NAS

1. Ouvrez `webos/index.html` dans un éditeur de texte. Remplacez l'adresse d'exemple par
   celle de **votre** NAS, avec `http://`, le port et la barre finale (ou votre adresse en
   `https://` si vous avez suivi le [guide HTTPS](HTTPS.md)) :

   ```js
   var NAS_URL = 'http://ADRESSE-DU-NAS:8088/';
   ```

2. Placez deux images PNG dans `webos/` : **`icon.png`** (80 × 80) et
   **`largeIcon.png`** (130 × 130). Elles sont obligatoires. Avec Python, vous
   pouvez en générer des provisoires :

   ```bash
   python3 -m pip install Pillow
   ```

   ```bash
   python3 tools/make-icons.py
   ```

### 3.4 Relier l'ordinateur à la TV

Déclarez la TV, avec **son** adresse IP :

```bash
ares-setup-device -a tv -i "username=prisoner" -i "host=ADRESSE-DE-LA-TV" -i "port=9922"
```

Le tableau affiché doit contenir `prisoner@ADRESSE-DE-LA-TV:9922`. S'il indique
`127.0.0.1`, supprimez l'entrée avec `ares-setup-device -r tv` et recommencez.

Récupérez ensuite la clé. La commande demande la Passphrase affichée sur la TV ;
respectez les majuscules :

```bash
ares-novacom --device tv --getkey
```

Vérifiez la liaison ; le modèle de la TV doit s'afficher :

```bash
ares-device --system-info --device tv
```

### 3.5 Fabriquer, installer et lancer

```bash
ares-package webos/ -o dist/
```

Un avertissement `requiredACG` peut s'afficher. Seul le mot `Success` à la fin
compte.

```bash
ares-install --device tv dist/fr.lespetitescases.photos_0.1.0_all.ipk
```

```bash
ares-launch --device tv fr.lespetitescases.photos
```

L'application s'ouvre sur la TV et l'icône **Photos** figure parmi les
applications. C'est terminé.

---

## Entretien

### Prolonger le mode développeur

La session dure environ 1 000 heures, soit **6 semaines**. Le temps restant est
affiché dans l'application Developer Mode de la TV. Mettez un rappel **toutes
les 4 à 5 semaines** : ouvrez **Developer Mode** sur la TV et appuyez sur
**EXTEND**.

On peut aussi l'essayer depuis l'ordinateur, d'après
[le forum LG](https://forum.webostv.developer.lge.com/t/whats-the-way-to-extend-dev-time-with-webos-cli/28033) ;
vérifiez ensuite le compteur sur la TV :

```bash
ares-launch com.palmdts.devmode -p "extend=true" -d tv
```

La TV doit être connectée au réseau pour la prolongation. Une session expirée ne
peut plus être prolongée : il faut [réinstaller l'icône](#licône-a-disparu--la-réinstaller).

### L'icône a disparu : la réinstaller

Quand le mode développeur se désactive, la TV supprime les applications installées
par ce moyen. Rien n'est perdu sur le NAS. En attendant, ouvrez l'adresse de
l'application (`http://ADRESSE-DU-NAS:8088/` dans ce guide) dans le **navigateur de
la TV**.

1. Sur la TV, ouvrez **Developer Mode** et reconnectez-vous avec votre compte LG.
   Si l'application n'y est plus, réinstallez-la (3.1).
2. Activez **Dev Mode Status**. La TV redémarre.
3. Rouvrez **Developer Mode**, activez **Key Server** et laissez l'application
   ouverte.
4. Sur l'ordinateur, dans le dossier du code, récupérez la clé avec la Passphrase
   affichée sur la TV :

   ```bash
   ares-novacom --device tv --getkey
   ```

5. Réinstallez et lancez l'application :

   ```bash
   ares-install --device tv dist/fr.lespetitescases.photos_0.1.0_all.ipk
   ```

   ```bash
   ares-launch --device tv fr.lespetitescases.photos
   ```

Si le fichier `.ipk` n'existe plus, refaites les étapes 3.3 et 3.5. Si la TV ne
répond pas, vérifiez son adresse IP (3.4).

#### Éviter que cela se reproduise

D'après [LG](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app),
le mode développeur se désactive dans deux cas : au redémarrage après la fin de la
session, ou après dix redémarrages de la TV sans réseau.

- **Prolongez la session** toutes les 4 à 5 semaines, comme ci-dessus.
- **Gardez la TV connectée au réseau**, surtout au démarrage.

Des sources non officielles conseillent aussi :

- de n'utiliser votre compte LG en mode développeur que sur **une seule TV** : une
  connexion sur une autre le désactive sur la première
  ([webOS Brew](https://www.webosbrew.org/devmode/)) ;
- de **ne pas désinstaller Developer Mode** et de ne pas couper souvent le courant
  de la TV, par exemple avec une multiprise
  ([analyse d'un développeur](https://github.com/lennylxx/lg-devmode-forever)).

Aucune de ces précautions ne garantit que l'icône ne disparaîtra plus.

### Mettre l'application à jour

Lisez d'abord le texte de la nouvelle version, dans la page **Releases** du dépôt : il
signale les réglages à faire, s'il y en a.

> **Vous passez de la 1.0.0 à une version plus récente ?** Le code PIN doit maintenant avoir
> au moins 6 chiffres. Si le vôtre est plus court, [changez-le](#changer-le-code-pin)
> **avant** la mise à jour.

**En un clic.** Après une mise en place unique, le NAS installe lui-même la
dernière version : voir
[Mettre à jour l'application sur le NAS en un clic](MISE-A-JOUR-NAS.md).

**À la main**, sans réglage préalable ou si la méthode en un clic échoue :

Votre code PIN et vos réglages sont dans `config.php`. **Ne supprimez pas le
dossier `photos-tv`** : remplacez seulement les fichiers de l'application.

1. Par précaution, téléchargez sur votre ordinateur, depuis **File Station**, les
   fichiers actuels de `web/photos-tv/`, `config.php` compris.
2. Téléchargez la nouvelle version du code (étape 1.1).
3. Dans **File Station**, ouvrez `web/photos-tv/` et déposez-y ces sept
   fichiers en acceptant de **remplacer** les anciens :

   | Fichier | Dossier du code téléchargé |
   |---|---|
   | `api.php`, `synology.php`, `personal.php`, `edit.php` | `server/` |
   | `index.html`, `app.js`, `style.css` | `web/` |

   Ne touchez ni à `config.php`, ni à `cache/`.
4. Sur l'ordinateur, ouvrez `http://ADRESSE-DU-NAS:8088/api.php` : le numéro de
   `version` doit être celui de la nouvelle version.
5. Sur la TV, fermez complètement l'application Photos, puis rouvrez-la.

En cas de problème, remettez les fichiers sauvegardés à l'étape 1 : vous retrouvez la
version précédente. `config.php` peut rester tel quel, car une version ignore les réglages
qu'elle ne connaît pas.

Le lanceur de la TV n'est à réinstaller (3.3 et 3.5) que si l'adresse du NAS ou
le contenu de `webos/` change.

### Carte du lieu des photos

Quand une photo contient des coordonnées GPS, son panneau d'informations affiche
une petite carte. Le NAS demande pour cela des fonds de carte à OpenStreetMap, qui
peut connaître la zone, à quelques kilomètres près, et l'adresse Internet de votre
box. Ni la photo, ni son nom, ni ses coordonnées exactes ne sont transmis.

Pour désactiver la carte, ajoutez une ligne dans `config.php`, avant `];` :

```php
'map' => false,
```

Les coordonnées restent alors affichées en texte. Les autres réglages de la carte
sont décrits dans le [README](../README.md#réglages).

### Musique du diaporama

Pendant le diaporama, la TV écoute directement sur Internet la webradio Code Radio.
La radio peut connaître l'adresse Internet de votre box, le navigateur de la TV et
les heures d'écoute, mais ne reçoit ni photo, ni nom, ni adresse du NAS. Comptez
environ 58 Mo par heure.

Pour la couper depuis la TV, appuyez sur le **bouton rouge** pendant le diaporama,
ou cliquez sur ♪ avec la Magic Remote. Pour la désactiver entièrement, ajoutez une
ligne dans `config.php`, avant `];` :

```php
'music' => false,
```

Pour une autre station, indiquez plutôt l'adresse directe de son flux MP3 ou AAC,
et non celle de son site. Préférez `https://`, et n'y mettez ni mot de passe ni clé
privée :

```php
'music' => 'https://exemple.org/flux.mp3',
```

Si une ligne `'music'` existe déjà, modifiez-la au lieu d'en ajouter une. Fermez et
rouvrez ensuite l'application sur la TV.

### Nettoyer le cache

Vous n'avez rien à faire : l'application supprime les miniatures et aperçus non
affichés depuis 180 jours, et les recrée si vous rouvrez la photo. Vos photos ne
sont jamais touchées. Après une première installation, rien n'est supprimé avant
environ six mois.

Pour changer cette durée, ajoutez une ligne dans `config.php`, avant `];` :

```php
'cache_days' => 90,
```

Le minimum est de 30 jours ; `0` désactive le nettoyage.

Pour libérer la place tout de suite, videz le **contenu** de `web/photos-tv/cache`
dans File Station, sans supprimer le dossier lui-même : il porte les droits du
groupe `http`. Les miniatures et les dates du tri seront recréées, plus lentement
la première fois.

> Si vous avez [modifié des photos depuis la TV](MODIFIER-LES-PHOTOS.md), le cache contient aussi
> les copies de leurs originaux et, après un problème, l'arrêt des modifications. Mettez ces
> copies de côté et vérifiez vos photos avant de le vider.

### Photos HEIC d'un téléphone

Les téléphones récents peuvent enregistrer les photos en **HEIC** (ou HEIF) au
lieu de JPEG. L'application affiche alors l'aperçu créé par Synology Photos. Si
la tuile indique « aperçu manquant », il faut le créer.

**Photos déjà sur le NAS.** Installez sur un ordinateur
[Synology Image Assistant](https://www.synology.com/en-global/dsm/7.2/software_spec/image_assistant),
qui crée les aperçus HEIC pour Synology Photos. Il demande :

- sur le NAS : une version récente de DSM 7, indiquée sur cette page, et le paquet
  **Synology Photos** ;
- sur l'ordinateur : Windows 11 22H2 (hors ARM) ou macOS 12.3, ou plus récent.
  Sous Windows, il peut demander d'installer un codec HEVC.

Vérifiez ensuite que la photo s'affiche dans Synology Photos, puis rouvrez son
dossier sur la TV.

**Prochaines photos.** Pour obtenir directement des JPEG, plus nets sur la TV,
désactivez le format haute efficacité (HEIF) dans les paramètres de
l'application Appareil photo du téléphone. L'intitulé varie selon les modèles. Les
photos déjà prises ne sont pas converties.

### Changer le code PIN

Refaites l'étape 2.6 et remplacez `pin_hash` dans `config.php`. Tous les
appareils devront saisir le nouveau code. C'est aussi la seule façon sûre de retirer
l'accès à un appareil perdu, vendu ou prêté.

#### Code de moins de 6 chiffres

Depuis la version 1.0.1, un code de 4 ou 5 chiffres est refusé, même s'il est juste.
L'application ne peut pas vous prévenir avant : l'empreinte ne dit pas combien de chiffres a le
code.

| Votre code | Après la mise à jour |
|---|---|
| 6 chiffres ou plus | Rien ne change |
| Plus court, appareil déjà connecté | Il reste connecté tant qu'il sert au moins une fois tous les 30 jours (réglage `session_days`) |
| Plus court, nouvel appareil ou session finie | Connexion impossible jusqu'au changement de code |

Changez le code avant la mise à jour, car la version 1.0.0 accepte déjà 6 chiffres. Si la mise
à jour est déjà faite, la marche à suivre est la même : créez une empreinte (2.6) et
remplacez `pin_hash` dans `config.php`. Il n'y a pas à revenir en arrière, et ni les photos ni
le cache ne sont touchés.

---

## Dépannage

### Côté NAS

| Ce que vous voyez | À vérifier |
|---|---|
| La page ne répond pas | Adresse IP, port `8088`, portail actif, pare-feu DSM |
| L'adresse en `https://` ne s'ouvre pas, ou affiche un avertissement | [Guide HTTPS](HTTPS.md#en-cas-de-problème) |
| Web Station demande un nom d'hôte, ou le nom du portail est introuvable dans le navigateur | Portail de type « Basée sur un nom » : recréez-le en « Basée sur un port » (2.9) |
| Erreur 403 ou 404 | Racine du document (2.9) ; `index.html` directement dans `photos-tv`, sans sous-dossier `nas-app` |
| Le code PHP s'affiche ou se télécharge | Le service n'est pas de type « langage de script natif » ou n'a pas de profil PHP (2.9) |
| Page blanche ou erreur 500 sans message | Droit de lecture du groupe `http` sur `config.php` (2.7) ; virgule ou apostrophe manquante dans `config.php` (2.7) ; profil en PHP 8.2 |
| « Copiez config.example.php en config.php… » | `config.php` absent ou mal nommé, par exemple `config.php.txt` |
| « photos_dir introuvable… » | Chemin dans `config.php` (2.7), `open_basedir` (2.8), droits du groupe `http` sur `photo` (2.5) |
| « Dossier illisible… » | Droits du groupe `http` sur `photo` (2.5) |
| « Dossier cache non inscriptible… » | Droits d'écriture du groupe `http` sur `cache` (2.5) |
| « Définissez un vrai code PIN… » | `pin_hash` encore égal à l'exemple, ou code `1234` (2.6) |
| « Le code PIN doit avoir au moins 6 chiffres… » | Tapez les 6 à 10 chiffres de votre code. S'il en a moins, [changez-le](#code-de-moins-de-6-chiffres) |
| « Trop d'essais. Réessayez dans … » ou « Code PIN incorrect. Réessayez dans … » | Attendez le temps indiqué, ou [levez l'attente](#code-pin-bloqué) |
| « Adresse refusée en http://… » | Voir [ci-dessous](#adresse-refusée-en-http) |
| « config.php est incomplet… » | Repartez de `config.example.php` (2.7) : la dernière ligne `];` et le `return [` du début doivent y être |
| « Demande refusée : elle ne vient pas de l'application. » | Ouvrez l'application directement par son adresse, pas depuis une autre page |
| Images toujours lentes | Extension `gd` active (2.8) ; droits d'écriture sur `cache` (2.5) |
| Photo couchée | Son fichier n'indique sans doute pas d'orientation : tournez-la dans un logiciel photo |
| Date, appareil ou réglages absents | Extension `exif` active (2.8) ; sinon, le fichier ne contient pas ces informations (photo retouchée ou reçue par messagerie, par exemple) |
| Ordre par date inattendu | Extension `exif` active (2.8) ; les dates sont ensuite relues sans vider `cache`. Une photo sans date de prise de vue est classée d'après son nom, puis d'après la date du fichier |
| Tri par date lent à chaque ouverture, ou incomplet dans un gros dossier | Droits d'écriture du groupe `http` sur `cache` (2.5) : sans eux, les dates lues ne sont pas conservées |
| « Carte indisponible : … » | Voir [ci-dessous](#carte-indisponible) |
| Explorer affiche un message, ou son bouton manque | [Messages d'Explorer](SYNOLOGY-PHOTOS.md#en-cas-de-problème) |
| L'espace personnel affiche un message, ou son bouton manque | [Messages de l'espace personnel](ESPACE-PERSONNEL.md#en-cas-de-problème) |
| Aucune carte, sans message | La photo ne contient pas de coordonnées, `map` vaut `false` dans `config.php`, ou l'extension `gd` ou `exif` est inactive (2.8) |
| Le panneau d'informations ne s'ouvre pas après une mise à jour | Tous les fichiers du [tableau](#mettre-lapplication-à-jour) sont remplacés, puis fermez et rouvrez l'application sur la TV |
| « Format HEIC : aperçu manquant » | Créez les aperçus ([Photos HEIC](#photos-heic-dun-téléphone)). S'ils existent dans Synology Photos, vérifiez que le groupe `http` lit aussi les sous-dossiers de `photo` (2.5) |
| Photo HEIC moins nette que les autres | Normal : l'aperçu de Synology Photos mesure 1 280 px au plus |

#### Code PIN bloqué

Après 5 codes faux, l'application fait attendre 1 minute. Si les erreurs continuent, chaque
série de 5 fait attendre 5, 15, puis 60 minutes. Le compteur est commun à tous les appareils
qui demandent le code ; ceux qui sont déjà connectés continuent de fonctionner. Il revient à
zéro après un code juste, ou après 24 heures sans erreur.

Pour ne pas attendre, supprimez `web/photos-tv/cache/login_attempts.php` dans **File
Station**. Si vous ne vous êtes pas trompé vous-même, un autre appareil du réseau essaie des
codes : cherchez lequel avant de lever l'attente.

#### Adresse refusée en http://

En HTTP, l'application s'ouvre avec l'adresse IP du NAS, `localhost`, un nom sans point, ou un
nom en `.local`. Les autres noms sont refusés, y compris en `synology.me`.

- **Vous avez un certificat pour ce nom** : ouvrez-le en `https://`, avec son port
  ([guide HTTPS](HTTPS.md)). Aucun réglage n'est nécessaire.
- **Vous utilisez votre propre nom sur le réseau local, en HTTP** : ajoutez-le dans
  `config.php`, avant `];`, sans `http://` ni port :

  ```php
  'allowed_hosts' => ['photos.exemple.org'],
  ```

#### Photo remplacée par un message

La cause s'affiche sur la vignette et en plein écran.

| Message | Que faire |
|---|---|
| « Lecture refusée : donnez au groupe http le droit de lire ce fichier. » | Voir [ci-dessous](#donner-la-lecture-des-photos-au-groupe-http) |
| « Fichier vide (0 octet) : copie incomplète ? » | Copiez de nouveau la photo sur le NAS |
| « Photo HEIC, sans aperçu créé par Synology Photos. » | Créez l'aperçu ([Photos HEIC](#photos-heic-dun-téléphone)) |
| « Fichier abîmé ou qui n'est pas une image. » | Ouvrez le fichier sur un ordinateur ; s'il est illisible, recopiez l'original |
| « Erreur 500 du NAS (mémoire ou délai PHP dépassé ?). » | Réessayez ; si l'erreur persiste, augmentez `memory_limit` dans le profil PHP |
| « La TV ne parvient pas à décoder cette image. » | Photo trop grande ou abîmée : réduisez-la ou exportez-la de nouveau en JPEG |
| « NAS injoignable. » | NAS allumé, connexion réseau de la TV |

#### Carte indisponible

La suite du message indique la cause :

| Message | Que faire |
|---|---|
| « cochez l'extension « curl »… » | Cochez `curl` et `openssl` dans le profil PHP `photos-tv` (2.8), puis rouvrez le panneau |
| « le NAS ne trouve pas l'adresse du service… » | Serveur DNS du NAS : **Panneau de configuration → Réseau** |
| « connexion au service de cartes impossible… » | Accès du NAS à Internet, pare-feu |
| « n'a pas répondu à temps » | Connexion lente ou service surchargé : réessayez plus tard |
| « ne peut pas vérifier le certificat… » | Date et heure du NAS ; mises à jour de DSM et du paquet PHP |
| « a refusé la demande (code …) » | Réessayez plus tard ; vérifiez `map_tiles` si vous l'avez changé |
| « a envoyé une réponse illisible » | Réessayez plus tard ; vérifiez `map_tiles` si vous l'avez changé |
| « n'a pas pu joindre le service de cartes (curl …) » | Autre erreur : notez le numéro indiqué |

Sauf pour l'extension manquante, le NAS attend 3 minutes avant de réessayer.

#### Donner la lecture des photos au groupe `http`

Une photo peut apparaître dans la liste sans être lisible : le groupe `http` voit
le dossier, mais n'a pas le droit d'ouvrir le fichier. Cela peut arriver avec des
photos envoyées par un téléphone.

1. **Vérifiez le droit de la photo.** Dans **File Station**, sélectionnez-la,
   puis **Action → Propriétés → Autorisation → Options avancées → Inspecteur
   d'autorisation**, et choisissez le groupe `http`.
2. **Contrôlez le dossier partagé.** Dans **Panneau de configuration → Dossier
   partagé → `photo` → Modifier → Autorisations → Groupes locaux**, la ligne
   `http` doit être en **Lecture seule** ou **Lecture/écriture**, comme en 2.5.
3. **Si la photo reste refusée**, essayez de donner le droit au dossier qui la
   contient :
   1. dans **File Station**, sélectionnez ce dossier, puis **Action → Propriétés
      → Autorisation → Créer** ;
   2. Utilisateur ou groupe : **`http`**. Type : **Autoriser**. Appliquer à :
      **tout**. Cochez **Lecture** seulement, puis **Effectué** ;
   3. si la case **Appliquer à ce dossier, ces sous-dossiers et ces fichiers**
      est proposée, cochez-la, puis enregistrez.
4. Rouvrez le dossier sur la TV.

> **L'étape 3 peut être indisponible.** Synology indique que les droits des
> sous-dossiers et fichiers de `photo`
> [ne se modifient pas dans File Station](https://kb.synology.com/fr-fr/DSM/help/FileStation/privilege?version=7),
> et que l'espace partagé de Synology Photos
> [suit ses propres réglages](https://kb.synology.com/en-global/DSM/help/SynologyPhotos/photos_desc?version=7).
> Si l'onglet est bloqué, seule l'étape 2 s'applique.

**Et les prochaines photos ?** En règle générale, un nouveau fichier
[hérite des droits de son dossier](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/file_share_privilege?version=7).
Mais Synology exclut `photo` de ce système et ne précise pas les droits du groupe
`http` sur les photos envoyées par un téléphone. Après la correction, envoyez une
nouvelle photo et vérifiez qu'elle s'affiche sur la TV.

### Côté TV

| Ce que vous voyez | À vérifier |
|---|---|
| `--getkey` échoue ou ne fait rien | Voir [ci-dessous](#--getkey-ne-fait-rien) |
| Passphrase refusée | Majuscules et minuscules ; elle a pu changer, relisez-la sur la TV |
| `The specified value already exists` | La TV est déjà déclarée : `ares-setup-device -r tv`, puis recommencez 3.4 |
| `The specified path does not exist <icon.png>` | Icônes absentes de `webos/` (3.3) |
| `ares-install` ne se connecte plus | IP de la TV changée, **Key Server** désactivé, ou mode développeur désactivé ([réinstaller l'icône](#licône-a-disparu--la-réinstaller)) |
| L'application reste sur « Ouverture de Photos… » | NAS allumé ; `NAS_URL` correcte (3.3), puis refaites 3.5 |
| L'icône a disparu | Mode développeur désactivé : [réinstaller l'icône](#licône-a-disparu--la-réinstaller) |
| « Musique indisponible, le diaporama continue. » | Accès de **la TV** à Internet, et non du NAS. L'application réessaie après 10 s, 30 s, puis toutes les 60 s. Si vous avez changé de station, vérifiez que l'adresse est celle du flux MP3 ou AAC |
| Pas de musique, sans message | Si le bouton ♪ est barré, appuyez sur le bouton rouge pendant le diaporama. S'il est absent, `music` vaut `false` ou contient une adresse invalide dans `config.php`. Sinon, vérifiez le volume de la TV |
| « La TV ne permet pas de bloquer l'économiseur d'écran (…) », ou l'économiseur démarre pendant le diaporama | Voir [ci-dessous](#économiseur-décran-pendant-le-diaporama) |
| Le clavier ne s'ouvre pas, ou Retour ne fait pas ce qui est prévu, dans « Rechercher un texte » | Voir [ci-dessous](#recherche-par-texte) |

#### Recherche par texte

Si le clavier ne s'ouvre pas, appuyez sur **bas**, puis sur **haut** pour revenir au
champ, ou cliquez dans le champ avec la Magic Remote. S'il ne s'ouvre toujours pas,
signalez-le dans un ticket, avec la version de webOS. Les listes **Par lieu**, **Par mot-clé** et **Par personne** n'ont
pas besoin du clavier.

Pour une recherche sans résultat ou trop longue, voyez
[Lieux, mots-clés, personnes et recherche](SYNOLOGY-PHOTOS.md#lieux-mots-clés-personnes-et-recherche).

#### Économiseur d'écran pendant le diaporama

Si la TV refuse, un message s'affiche peu après le début du diaporama, une seule
fois par ouverture de l'application. Le diaporama continue, mais l'économiseur peut
démarrer.

| Fin du message | Que faire |
|---|---|
| « (service absent) » | La page n'a pas accès au service de la TV, par exemple dans son navigateur : ouvrez l'application par son icône |
| « (code -1) » | La TV a refusé l'accès, ou n'offre pas cette fonction. Il n'y a rien à régler sur le NAS : signalez-le dans un ticket, avec la version de webOS |
| Autre code, ou « (appel impossible) » | Fermez et rouvrez l'application ; si le message revient, notez-le |

Sans message, l'économiseur démarre normalement en pause, hors du diaporama, panneau
d'informations ouvert, sans nouvelle photo depuis 60 secondes ou après 4 heures sans
télécommande. S'il démarre dans un autre cas, la TV ne tient pas compte de la
demande : la méthode n'est pas officielle et peut cesser de fonctionner après une
mise à jour de la TV.

#### `--getkey` ne fait rien

Dans cet ordre :

1. Sur la TV, ouvrez **Developer Mode** et vérifiez que **Key Server** est activé,
   surtout après un redémarrage. Laissez l'application ouverte.
2. Comparez l'adresse IP affichée sur la TV à celle enregistrée :

   ```bash
   ares-setup-device --list
   ```

   Si elle a changé, corrigez-la avec l'adresse de **votre** TV :

   ```bash
   ares-setup-device --modify tv -i "host=ADRESSE-DE-LA-TV"
   ```

3. Testez les deux ports utilisés, `9991` (Key Server) et `9922` (connexion). Sous
   Linux ou macOS :

   ```bash
   nc -vz -w 3 ADRESSE-DE-LA-TV 9991
   ```

   ```bash
   nc -vz -w 3 ADRESSE-DE-LA-TV 9922
   ```

   Sous Windows, dans PowerShell : `Test-NetConnection ADRESSE-DE-LA-TV -Port 9991`,
   puis la même commande avec `9922`.

Si `9991` ne répond pas, revenez au point 1. Si aucun des deux ne répond, vérifiez
que l'ordinateur et la TV sont sur le même réseau, sans Wi-Fi invité ni VPN.

> **Ne vous fiez pas au `ping`.** Une TV peut ne pas y répondre et rester
> joignable.

---

## Sources

- Synology : [Service Web](https://kb.synology.com/fr-fr/DSM/help/WebStation/application_webserv_webservice?version=7),
  [Portail Web](https://kb.synology.com/fr-fr/DSM/help/WebStation/application_webserv_virtualhost?version=7),
  [Paramètres du langage de script](https://kb.synology.com/fr-fr/DSM/help/WebStation/application_webserv_php?version=7),
  [autorisations des dossiers partagés](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/file_share_privilege?version=7),
  [héberger un site sur un NAS](https://kb.synology.com/fr-fr/DSM/tutorial/How_to_host_a_website_on_Synology_NAS)
- LG : [application Developer Mode](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app),
  [guide des commandes](https://webostv.developer.lge.com/develop/tools/cli-dev-guide)
