# Activer « Explorer » : relier l'application à Synology Photos

Le menu **Explorer** montre les photos de **Ce jour-là**, le classement **par année et par
mois**, et permet de chercher **par lieu**, **par mot-clé**, **par personne** et **par texte**. Pour cela,
l'application interroge Synology Photos, sur le NAS, avec un compte réservé à cet usage.

Le même réglage ajoute au [panneau d'informations](../README.md#informations-des-photos) une
partie **Dans Synology Photos**, et permet d'ouvrir les photos d'un mot-clé depuis ce panneau.

Ce réglage est **facultatif** et se fait **une seule fois**, après
l'[installation](INSTALLATION.md). Sans lui, le reste de l'application fonctionne et le
bouton Explorer n'apparaît pas.

| Étape | Où | Ce que vous faites |
|---|---|---|
| [0](#0-avant-de-commencer) | File Station | Relever le volume, sauvegarder `config.php` |
| [1](#1-préparer-le-compte-réservé-à-lapplication) | Panneau de configuration, Synology Photos | Préparer un compte qui ne sert qu'à l'application |
| [2](#2-créer-le-dossier-partagé-privé) | Panneau de configuration | Créer le dossier partagé `photos-tv-prive` |
| [3](#3-déposer-le-fichier-comptetxt) | Ordinateur, File Station | Y déposer l'identifiant et le mot de passe |
| [4](#4-autoriser-php-à-ouvrir-ce-dossier-open_basedir) | Web Station | Autoriser PHP à ouvrir ce dossier (`open_basedir`) |
| [5](#5-indiquer-le-fichier-à-lapplication) | File Station | Ajouter une ligne dans `config.php` |
| [6](#6-vérifier) | Ordinateur, TV | Vérifier |

> L'API de Synology Photos utilisée ici n'est pas documentée par Synology : une mise à
> jour du NAS peut l'arrêter, sans gêner le reste de l'application.

Les intitulés des menus sont ceux de l'aide de Synology pour DSM 7 : ils peuvent différer un
peu sur votre NAS.

## Pourquoi un dossier partagé à part ?

Le mot de passe du compte doit être écrit dans un fichier, pour que l'application
puisse se connecter seule. Ce fichier ne doit pas être dans `web` : ce dossier est
servi par Web Station, et un fichier qui s'y trouve peut être ouvert avec un
navigateur. On le range donc dans un dossier que seuls vous et l'application pouvez
lire.

Trois verrous protègent ce dossier. C'est pourquoi il y a trois réglages :

| Verrou | Question posée par le NAS | Réglé à l'étape |
|---|---|---|
| Autorisations du dossier | Le groupe `http`, qui fait tourner l'application, a-t-il le droit de le lire ? | 2 |
| `open_basedir` | PHP a-t-il le droit d'ouvrir ce dossier ? | 4 |
| `config.php` | Où est le fichier ? | 5 |

## 0. Avant de commencer

**Trouver le bon volume.** Un *volume* est l'espace de stockage où DSM range vos
dossiers. Les chemins de ce guide commencent par `/volume1`, le cas le plus courant.

1. Dans **File Station**, faites un clic droit sur le dossier `photo`, puis
   **Propriétés**.
2. Lisez l'emplacement : `/volume1/photo` ou, par exemple,
   `/volume2/photo`.

S'il commence par `/volume2`, créez aussi le nouveau dossier sur le volume 2, et
écrivez `volume2` partout où ce guide écrit `volume1`.

**Sauvegarder.** Téléchargez `web/photos-tv/config.php` sur votre ordinateur. En cas
d'erreur, il suffira de le remettre.

## 1. Préparer le compte réservé à l'application

N'utilisez **ni votre compte personnel, ni un compte administrateur** : le mot de
passe sera écrit dans un fichier. Pour voir vos photos personnelles, utilisez plutôt le
bouton [Espace personnel](ESPACE-PERSONNEL.md), qui n'enregistre pas votre mot de passe. Ce
compte aura accès à toutes les photos de l'espace partagé : lisez d'abord
[ce qu'il permet](#ce-quil-faut-savoir-sur-la-sécurité).

1. **Panneau de configuration → Utilisateur et groupe → Créer**. Nom, par exemple :
   `photos-tv`.
2. Choisissez un mot de passe long, utilisé nulle part ailleurs. Notez-le pour
   l'étape 3.
3. **Rejoindre les groupes** : laissez seulement `users`, jamais `administrators`.
4. **Attribuer les autorisations des dossiers partagés** : **Pas d'accès** sur tous,
   `photo` compris : ce compte ne peut alors pas ouvrir les photos avec File Station.
   Explorer passe par Synology Photos, qui a ses propres autorisations. S'il ne montre
   aucune photo à l'étape 6, mettez **Lecture seule** sur `photo`. Si vous changez ce
   réglage plus tard, [cherchez](../README.md#rechercher-un-texte) un mot que vos photos
   contiennent, mais jamais cherché jusque-là : les listes d'Explorer sont gardées une
   heure et peuvent cacher un refus. Vérifiez aussi la colonne **Aperçu** : elle doit
   afficher **Pas d'accès** partout. Un groupe peut donner plus de droits que ce que vous avez coché pour
   le compte, et c'est l'Aperçu qui montre le résultat.
5. **Attribuer des autorisations d'applications** : **Autoriser** pour Synology
   Photos, **Refuser** pour les autres.
6. Terminez avec **Appliquer**. N'activez pas la double authentification pour ce
   compte : l'application ne peut pas saisir de code.

Autorisez ensuite ce compte dans Synology Photos :

1. Ouvrez **Synology Photos** avec votre compte administrateur, cliquez sur l'icône
   **Compte**, puis **Paramètres → Espace partagé**.
2. Vérifiez que **Activer l'espace partagé** est coché, puis cliquez sur **Définir
   les autorisations d'accès**.
3. Donnez au compte le niveau **Accès complet**. Synology Photos refuse à un compte
   **Personnalisé** les dates, les lieux, les personnes et la recherche, même sur les dossiers
   qu'on lui attribue : Explorer ne montrerait que des messages d'erreur.

> **⚠️ Ce que permet l'Accès complet.** Avec l'identifiant et le mot de passe de ce compte, on
> peut voir, modifier, déplacer et supprimer toutes les photos de l'espace partagé dans Synology
> Photos, et y régler les droits des autres utilisateurs. Les autorisations de dossiers de DSM n'y
> changent rien. L'application, elle, ne fait que lire, sauf si vous [activez la
> modification](MODIFIER-LES-PHOTOS.md). Gardez donc `compte.txt` dans un dossier
> privé, et une sauvegarde de vos photos. **Si ce risque ne vous convient pas, n'activez pas
> Explorer** : les dossiers, le diaporama et les infos écrites dans les photos marchent sans lui.

**Votre compte est déjà en « Personnalisé »**, comme ce guide le demandait avant ? Si vous
acceptez ce que permet l'Accès complet, changez seulement son niveau, puis rouvrez Explorer.
S'il refuse encore, déposez de nouveau `compte.txt`, sans rien y changer : l'application se
reconnecte. `config.php` ne change pas.

Pour que **Par personne** montre quelque chose, la reconnaissance des visages doit être active
pour l'espace partagé dans Synology Photos, et vous devez y
[donner un nom](https://kb.synology.com/fr-fr/DSM/help/SynologyPhotos/managing_albums?version=7)
aux personnes.

## 2. Créer le dossier partagé privé

1. **Panneau de configuration → Dossier partagé → Créer → Créer un dossier
   partagé**.
2. Nom : **`photos-tv-prive`**, sans accent ni espace.
3. **Emplacement** : le même volume que `photo` (étape 0).
4. Ne cochez **pas** le chiffrement : après un redémarrage du NAS, l'application ne
   pourrait plus lire le dossier tant qu'il n'est pas monté.
5. Terminez la création. Si DSM ne vous propose pas les autorisations, sélectionnez
   le dossier, puis **Modifier → Autorisations**.
6. Dans le menu déroulant, choisissez **Utilisateurs locaux** :
   - votre compte administrateur : **Lecture/écriture** ;
   - tous les autres, y compris le compte de l'étape 1 : aucune case de lecture, ou
     **Pas d'accès**.
7. Dans le même menu déroulant, choisissez **Groupes locaux** :
   - `http` : **Lecture seule** ;
   - `users` : aucune case cochée. **Ne cochez pas « Pas d'accès » pour `users` ni
     pour `administrators`** : ce choix l'emporte sur tous les autres et vous
     bloquerait vous-même.
8. Validez avec **OK**.

> **Pourquoi donner un droit à `http` ?** C'est le groupe sous lequel Web Station
> fait tourner l'application. La lecture lui suffit : il n'écrit jamais ici.

## 3. Déposer le fichier `compte.txt`

1. Si vous avez le code de l'application, copiez
   [`tools/compte.exemple.txt`](../tools/compte.exemple.txt) et remplissez la copie.
   Sinon, créez un fichier vide. Ouvrez-le avec un éditeur de texte simple :
   **Bloc-notes** sous Windows, **TextEdit** sous macOS (**Format → Convertir au
   format Texte**), pas Word.
2. Le fichier doit contenir ces deux lignes, avec votre identifiant et votre mot de passe :

   ```text
   identifiant=photos-tv
   mot_de_passe=le mot de passe du compte
   ```

   Le mot de passe est **tout ce qui suit le signe `=`** : n'ajoutez ni guillemets,
   ni espace avant ou après. Les accents, les espaces et le signe `=` qui font partie
   du mot de passe sont acceptés.
3. Enregistrez sous le nom exact **`compte.txt`**.
4. Dans **File Station**, ouvrez `photos-tv-prive` et déposez-y le fichier.
5. Vérifiez son nom dans File Station. S'il s'appelle `compte.txt.txt`, renommez-le :
   Windows masque souvent la fin des noms.
6. **Supprimez le fichier de votre ordinateur** et videz la corbeille.

Ne le mettez jamais dans `web`, sur GitHub, ni dans une conversation.

## 4. Autoriser PHP à ouvrir ce dossier (`open_basedir`)

**À quoi ça sert ?** `open_basedir` est la liste des dossiers que PHP a le droit
d'ouvrir ; tout le reste lui est interdit, même si les autorisations du dossier sont
bonnes. Vous y avez déjà inscrit les photos et l'application pendant l'installation.
Il faut maintenant y ajouter le dossier privé.

**Où cliquer :**

1. Ouvrez **Web Station**, puis **Paramètres du langage de script** à gauche, et
   l'onglet **PHP**.
2. Sélectionnez le profil **`photos-tv`**, puis **Modifier**.
3. Ouvrez l'onglet **Paramètres** et cherchez **open_basedir**. Le choix
   **Personnalisé** est déjà sélectionné ; n'y touchez pas.
4. Cliquez dans la zone de texte, sélectionnez tout (`Ctrl + A`, ou `Cmd + A` sur
   Mac) et copiez. **Collez cette valeur dans un fichier texte sur l'ordinateur** :
   c'est votre sauvegarde.
5. Revenez dans la zone, allez **tout à la fin** (touche `Fin`, ou `Cmd + →` sur Mac)
   et collez ceci, sans rien effacer, avec les deux-points du début :

   ```text
   :/volume1/photos-tv-prive
   ```

6. Comparez avec l'exemple, puis cliquez sur **Enregistrer**.

**Avant et après.** Le début, noté `…`, est propre à votre NAS : ne recopiez pas les
points de suspension et ne changez pas ce qui est à cette place.

| | Fin de la valeur |
|---|---|
| Avant | `…:/volume1/web/photos-tv:/volume1/photo` |
| Après | `…:/volume1/web/photos-tv:/volume1/photo:/volume1/photos-tv-prive` |

Le deux-points `:` sépare deux dossiers. Les erreurs possibles :

| Erreur | Exemple | Effet |
|---|---|---|
| Deux-points oublié | `/volume1/photo/volume1/photos-tv-prive` | **Les photos ne s'affichent plus** |
| Point-virgule ou virgule | `/volume1/photo;/volume1/photos-tv-prive` | **Les photos ne s'affichent plus** |
| Espace après le deux-points | `/volume1/photo: /volume1/photos-tv-prive` | Photos affichées, mais Explorer répond que PHP n'a pas le droit d'ouvrir ce dossier |
| Début de la valeur effacé | `/volume1/photos-tv-prive` seul | **L'application ne fonctionne plus** |

**Vérifier tout de suite.** Rechargez l'application sur l'ordinateur et entrez dans un
dossier. Si les photos s'affichent, continuez à l'étape 5.

**Si les photos ne s'affichent plus**, rien n'est perdu, seule cette ligne est en
cause :

1. Revenez dans le même onglet **Paramètres** du profil `photos-tv`.
2. Effacez tout le contenu de `open_basedir` et collez la valeur sauvegardée au point 4.
3. Cliquez sur **Enregistrer** et rechargez l'application : les photos reviennent.
4. Recommencez l'ajout en comparant avec le tableau des erreurs.

Dans le même profil, onglet **Extensions**, vérifiez que **`curl`** est cochée.

## 5. Indiquer le fichier à l'application

1. Ouvrez votre copie de `config.php` dans l'éditeur de texte simple.
2. Juste **avant** la dernière ligne `];`, ajoutez :

   ```php
   'synology_account' => '/volume1/photos-tv-prive/compte.txt',
   ```

   Gardez les apostrophes simples et la virgule finale. La fin du fichier ressemble
   alors à ceci :

   ```php
       'session_days' => 30,
       'synology_account' => '/volume1/photos-tv-prive/compte.txt',
   ];
   ```

3. Dans **File Station**, déposez `config.php` dans `web/photos-tv/` en acceptant de
   remplacer l'ancien.

`config.php` contient seulement le chemin du fichier, jamais le mot de passe.

Si DSM n'utilise pas ses ports habituels, 5000 et 5001, ajoutez aussi
`'synology_port' => …,` (HTTP) et `'synology_https_port' => …,` (HTTPS) avec les
numéros que vous utilisez, sans apostrophes autour du nombre.

## 6. Vérifier

1. Sur l'ordinateur, rechargez l'application et saisissez le code PIN si elle le
   demande : les dossiers s'affichent comme avant.
2. Le bouton **Explorer** apparaît en haut de l'écran. Cliquez dessus, puis sur **Par
   année et par mois**.
3. Si les années s'affichent, tout est en place. Sur la TV, fermez complètement
   l'application, puis rouvrez-la. Le **bouton bleu** ouvre aussi Explorer.

Si un message s'affiche, cherchez-le ci-dessous. Il indique la première chose à
corriger ; une autre peut apparaître ensuite.

## En cas de problème

### L'application elle-même ne marche plus

| Ce que vous voyez | Que faire |
|---|---|
| Plus aucune photo, ou « photos_dir introuvable… » après l'étape 4 | Remettez l'ancienne valeur de `open_basedir` ([étape 4](#4-autoriser-php-à-ouvrir-ce-dossier-open_basedir)) |
| Erreur 500 ou page blanche après l'étape 5 | Apostrophe ou virgule manquante : remettez votre copie de `config.php`, et vérifiez que `http` peut la lire ([2.7 du guide](INSTALLATION.md#27-créer-configphp)) |
| Pas de bouton Explorer | Ligne `synology_account` absente de `config.php` (étape 5) |

### Le fichier du compte

| Message | Que faire |
|---|---|
| « PHP n'a pas le droit d'ouvrir ce dossier… ajoutez à la fin de open_basedir… » | Étape 4. Le message donne le texte exact à ajouter, deux-points du début compris. S'il y est déjà, cherchez un espace en trop |
| « … introuvable dans /volume1/photos-tv-prive… » | Nom exact du fichier, sans `.txt.txt` (étape 3) ; numéro de volume (étape 0), le même dans `open_basedir` et dans `config.php` |
| « Dossier … illisible… » ou « … illisible : donnez au groupe http… » | **Lecture seule** pour `http`, dans **Groupes locaux** (étape 2). Si le dossier est chiffré, il doit être monté |
| « Fichier du compte mal rempli… » | Deux lignes, `identifiant=` et `mot_de_passe=`, avec une valeur après chaque `=` (étape 3) |
| « Le fichier du compte doit être dans un dossier privé… » | Le fichier est dans `web`, dans l'application ou dans `photo` : déplacez-le dans `photos-tv-prive` |
| « Réglage « synology_account » incorrect… » | Chemin complet, commençant par `/` (étape 5) |
| « Extension PHP « curl » inactive… » | Cochez `curl` dans l'onglet **Extensions** du profil `photos-tv` |
| « Dossier cache non inscriptible… » | Écriture du groupe `http` sur `cache` ([2.5 du guide](INSTALLATION.md#25-donner-les-droits-au-groupe-http)) |
| « Le fichier synology.php manque… » | Copiez `server/synology.php` dans `web/photos-tv/`, à côté de `api.php` |

### La connexion du compte

Après un refus, l'application cesse d'essayer, pour que DSM ne la bloque pas. **Une
fois le problème corrigé, déposez de nouveau `compte.txt`** en remplaçant l'ancien,
même sans rien y changer : elle réessaie aussitôt.

| Message | Que faire |
|---|---|
| « Identifiant ou mot de passe refusé par DSM… » | Corrigez `compte.txt` et déposez-le de nouveau. Aucun nouvel essai sinon |
| « Ce compte est administrateur du NAS… » | Utilisez un compte hors du groupe `administrators` (étape 1). Aucun nouvel essai tant que `compte.txt` n'est pas déposé de nouveau |
| « Le compte de Synology Photos est désactivé… » | Réactivez-le dans **Utilisateur et groupe** |
| « DSM refuse la connexion à ce compte… » | **Autoriser** pour Synology Photos (étape 1). Si cela ne suffit pas, le compte a peut-être besoin d'une autre autorisation : essayez d'autoriser aussi DSM |
| « DSM demande une double authentification… » | Désactivez-la pour ce compte seulement |
| « DSM a bloqué les connexions de l'application… » | **Panneau de configuration → Sécurité → Protection → Blocage automatique → Liste des autorisations/blocages**, onglet **Liste des blocages** : supprimez `127.0.0.1`, l'adresse du NAS lui-même |
| « Le mot de passe du compte a expiré… » | Changez-le dans DSM, puis dans `compte.txt` |
| « Connexion à DSM impossible… » | Réessayez après 10 minutes ; notez le code s'il y en a un |
| « Le compte n'a pas le droit d'utiliser Synology Photos… » | **Autoriser** pour Synology Photos (étape 1) |
| « Le compte n'a pas accès à l'espace partagé… » | Niveau **Accès complet** dans Synology Photos (fin de l'étape 1) |

Sinon, l'application réessaie d'elle-même après 10 minutes, sauf dans les deux
premiers cas.

### Synology Photos ne répond pas

| Message | Que faire |
|---|---|
| « Synology Photos ne répond pas… » ou « … pas assez vite… » | Vérifiez que le paquet **Synology Photos** est démarré dans le **Centre de paquets**, et les ports de DSM (étape 5). Nouvel essai après une minute |
| « Réponse illisible de Synology Photos… » | Comme ci-dessus |
| « Synology Photos ferme la session aussitôt… » | Réessayez après une minute |
| « Réponse inattendue de Synology Photos… », « … ne filtre plus les photos par date… » ou « … ne filtre plus les photos demandées… » | Synology a peut-être changé son fonctionnement dans une mise à jour. Le reste de l'application marche toujours ; notez le message |

### Lieux, mots-clés, personnes et recherche

| Ce que vous voyez | Que faire |
|---|---|
| « Aucun lieu… » ou « Aucun mot-clé dans Synology Photos » | Les photos visibles par le compte n'en ont pas, ou Synology Photos ne les a pas encore indexées |
| Un lieu ou un mot-clé manque | Attendez une heure après son ajout. Une photo sans position GPS n'a pas de lieu |
| « Aucune personne nommée… » | Donnez un nom aux visages dans l'espace partagé de Synology Photos, puis attendez une heure |
| Une personne manque | Elle n'a pas de nom, elle est masquée dans Synology Photos, ou elle a été nommée il y a moins d'une heure |
| « Synology Photos ne donne pas les personnes à ce compte… » | Vérifiez que le compte est en **Accès complet** (étape 1) et que la reconnaissance des visages est active |
| « Aucun résultat. Vérifiez les accents… » | « ete » ne trouve pas « été ». Essayez aussi un autre mot |
| « Synology Photos a trouvé des éléments, mais l'application ne peut pas les afficher… » | Ce sont des vidéos, des formats non pris en charge ou des fichiers déplacés depuis |
| « Recherche trop longue : arrêtée après 10 secondes… » | Réessayez, ou tapez un texte plus précis. Le reste d'Explorer continue de fonctionner |
| « Une autre recherche est en cours… » | Attendez quelques secondes : le NAS n'en fait qu'une à la fois, même si vous avez annulé la précédente |

### Informations d'une photo

Si la partie **Dans Synology Photos** manque, une ligne du panneau dit pourquoi. Les
informations du fichier restent affichées dans tous les cas.

| Cause | Que faire |
|---|---|
| Synology Photos arrêté ou trop lent (plus de 4 secondes) | Fermez puis rouvrez le panneau ; sinon, voyez [ci-dessus](#synology-photos-ne-répond-pas) |
| « Synology Photos ne connaît pas encore cette photo. » | Attendez qu'il ait fini de l'indexer |
| Même message, pour tout un dossier | Dossier pas encore indexé, ou compte qui n'est pas en **Accès complet** (fin de l'étape 1) |
| Un mot-clé ne s'ouvre pas | Il est écrit dans le fichier, mais absent de Synology Photos |

### Des photos manquent

- Une photo ajoutée peut mettre **une heure** à apparaître dans Explorer, le temps que
  l'application redemande la liste. Elle doit aussi avoir été indexée par Synology
  Photos.
- Le compte doit être en **Accès complet** dans Synology Photos (étape 1).
- Les nombres sont annoncés avec « environ » : Synology Photos compte aussi des
  fichiers que l'application n'affiche pas, comme les vidéos.
- Les dates sont celles de Synology Photos. Une photo numérisée ou sans date de prise
  de vue peut apparaître au mauvais jour.

## Désactiver ou supprimer

- **Désactiver Explorer** : retirez la ligne `synology_account` de `config.php`. Le
  reste ne change pas.
- **Supprimer le compte** : en plus, effacez `compte.txt`, puis désactivez ou supprimez
  le compte dans **Utilisateur et groupe**. Vous pouvez ensuite supprimer le dossier
  `photos-tv-prive` et retirer `:/volume1/photos-tv-prive` de `open_basedir`.
- **Changer le mot de passe** : changez-le dans DSM, puis déposez un nouveau
  `compte.txt`.

## Ce qu'il faut savoir sur la sécurité

- Le mot de passe est écrit **en clair** dans `compte.txt`. Un administrateur du NAS
  peut le lire, ainsi qu'un autre site de Web Station si son `open_basedir` contient ce
  dossier. Les sauvegardes de ce dossier le contiennent aussi. Or ce compte
  peut modifier et supprimer les photos de l'espace partagé dans Synology Photos.
- Pour limiter ce risque : un mot de passe long, utilisé nulle part ailleurs, aucune autre
  application autorisée que Synology Photos, **Pas d'accès** sur les dossiers partagés, et une
  sauvegarde des photos.
- L'application n'envoie le mot de passe qu'à DSM, à l'intérieur du NAS. Il n'est ni
  transmis à la TV, ni écrit dans le cache ou dans un message.
- L'application ne demande que des lectures à Synology Photos, sauf si vous [activez la
  modification](MODIFIER-LES-PHOTOS.md). Aucun port n'est à
  ouvrir, ni sur le NAS ni sur la box.

## Sources

Aide de Synology :
[open_basedir et profils PHP](https://kb.synology.com/fr-fr/DSM/help/WebStation/application_webserv_php?version=7),
[créer un dossier partagé](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/file_share_create?version=7),
[autorisations d'un dossier partagé](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/file_share_privilege?version=7),
[blocage automatique](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/connection_security_protection?version=7),
[créer un utilisateur](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/file_user_create?version=7),
[espace partagé de Synology Photos](https://kb.synology.com/fr-fr/DSM/tutorial/How_do_I_set_access_permissions_for_Synology_Photos_Shared_Space).
