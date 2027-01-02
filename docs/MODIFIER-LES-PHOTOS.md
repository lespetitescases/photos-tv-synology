# Modifier les textes des photos depuis la TV

L'application peut demander à Synology Photos de changer **la description et les mots-clés** d'une
photo de l'espace partagé, ou d'en ajouter à une photo qui n'en a pas. C'est **facultatif et désactivé au départ** : sans les réglages de ce guide,
l'application ne modifie rien et s'utilise comme avant.

Ce guide concerne l'espace partagé. Pour les photos personnelles, le réglage est séparé : voyez
[Modifier ses propres photos](ESPACE-PERSONNEL.md#modifier-ses-propres-photos).

> **⚠️ Sauvegardez vos photos avant d'activer cette fonction**, par exemple avec Hyper Backup, et
> gardez plusieurs versions. Synology Photos récrit le fichier de la photo. L'application en garde
> une copie pendant un temps limité, mais cette copie ne remplace pas une sauvegarde.

## Ce qui est modifié

L'application n'écrit jamais elle-même dans le dossier `photo` : elle demande le changement à
Synology Photos, qui écrit dans le fichier.

| Format | Dans Synology Photos | Dans le fichier |
|---|---|---|
| JPEG, PNG | Oui | Oui |
| WebP, GIF | Oui | Non : ce format ne le permet pas, et un message le dit |
| HEIC, TIFF, RAW et autres | Non | Non |

Une photo de plus de 64 Mo n'est pas modifiable. Certains JPEG et PNG ne le sont pas non plus :
photos animées, HDR, panoramas, et fichiers que l'application ne peut pas lire ou contrôler. Synology Photos pourrait y effacer des informations
utiles à l'image. Elles s'affichent comme d'habitude, sans possibilité de les modifier.

La date du fichier change à chaque modification. L'application retient l'ancienne : une photo
sans date de prise de vue garde sa place dans le tri par date.

## Ce qu'il faut avant de commencer

1. **Une sauvegarde de vos photos.**
2. **Explorer réglé et qui fonctionne**, avec un compte réservé en **Accès complet**
   ([guide](SYNOLOGY-PHOTOS.md)). Lisez-y
   [ce que ce compte permet](SYNOLOGY-PHOTOS.md#ce-quil-faut-savoir-sur-la-sécurité).
3. **L'application en HTTPS** ([guide](HTTPS.md)). En HTTP, rien n'est modifiable.
4. Le fichier **`edit.php`** à côté de `api.php`, dans `web/photos-tv/`. La mise à jour en un clic
   l'installe ; à la main, il est dans `server/`.
5. L'extension PHP **`xml`**. Elle est en général intégrée au PHP de Synology et absente de la
   liste des extensions : il n'y a alors rien à faire. Si elle manque, l'application
   [l'indique](#en-cas-de-problème).

## 1. Choisir un code de modification

Ce code est demandé avant la première modification, puis reste valable **30 minutes** sur
l'appareil où il a été saisi.

- Il a de **6 à 10 chiffres**.
- Il doit être **différent du code PIN** : sinon, toute personne qui ouvre l'application
  pourrait modifier les photos. L'application refuse un code identique.

Comme pour le code PIN, on n'enregistre que son empreinte.

**A. PHP est installé sur votre ordinateur** (remplacez `VOTRE_CODE`) :

```bash
php tools/make-pin-hash.php --modification VOTRE_CODE
```

La commande affiche la ligne `edit_hash` complète, prête à coller.

**B. Sinon**, suivez la [méthode B du code PIN](INSTALLATION.md#26-choisir-le-code-pin) avec votre
code de modification. Elle affiche seulement l'empreinte, à placer entre les apostrophes de la
ligne `edit_hash` ci-dessous.

## 2. Ajouter les deux réglages

Dans votre copie de `config.php`, juste **avant** la dernière ligne `];`, ajoutez :

```php
'edit_folders' => ['Vacances', 'Famille/2024'],
'edit_hash' => '$2y$10$…votre empreinte…',
```

- **`edit_folders`** est la liste des dossiers où les photos sont modifiables, **sous-dossiers
  compris**. Écrivez leur chemin à partir du dossier `photo`, sans `/volume1/photo` au début.
  `Vacances` ne donne pas accès à `Vacances 2`.
- Il n'est pas possible d'y mettre tout le dossier `photo`. Un dossier introuvable est
  ignoré : vérifiez l'orthographe et les accents.
- Commencez par **un seul dossier, contenant des copies** de quelques photos.
- Gardez les apostrophes simples et les virgules.

Déposez ensuite `config.php` dans `web/photos-tv/` en remplaçant l'ancien, puis fermez et rouvrez
l'application sur la TV.

Un droit ajouté ou retiré dans Synology Photos peut mettre jusqu'à 10 minutes à se voir à l'écran.
Il est toujours vérifié de nouveau juste avant d'écrire.

## Modifier une photo

Ouvrez la photo, puis son [panneau d'informations](../README.md#informations-des-photos). Si elle
est modifiable, sa description est entourée de pointillés et des lignes s'ajoutent dans la partie
**Dans Synology Photos**. Choisissez-les avec ▲ ▼ puis OK, ou cliquez avec la Magic Remote. Un
diaporama en marche se met en pause.

### La description

1. Choisissez la description, dans l'une ou l'autre partie, ou **Ajouter une description**.
2. Tapez le texte avec le clavier de la TV ou un clavier USB, puis validez avec **OK** ou
   **Enregistrer**.
3. Saisissez le **code de modification** s'il est demandé. Le texte tapé est gardé.

- Le texte est enregistré dans Synology Photos et dans le fichier. S'ils étaient différents, un
  message prévient que les deux seront remplacés.
- Pour effacer la description, videz le champ, validez, puis confirmez avec **Effacer**.
- **Rétablir le texte précédent** est proposé jusqu'à la fermeture du panneau : le champ
  s'ouvre avec l'ancien texte, à valider.
- Une description de plusieurs lignes ou de plus de 1 000 caractères s'affiche, mais ne se
  modifie pas sur la TV.

### Les mots-clés

Choisissez **Modifier les mots-clés** ou **Ajouter des mots-clés**. Cliquer sur un mot-clé du
panneau ouvre toujours ses photos.

- **Ajouter** : tapez un mot-clé, puis OK. Une virgule en sépare plusieurs, 20 au plus. Chacun a
  60 caractères au plus.
- **Propositions** : les mots-clés existants s'affichent pendant la saisie. Choisissez-en un pour
  éviter de créer « plages » à côté de « plage ».
- **Retirer** : choisissez le mot-clé marqué ✕, puis confirmez avec **Retirer**.
- Chaque ajout ou retrait est enregistré aussitôt, et l'écran reste ouvert pour le suivant.
  **Fermer** ou Retour le ferme.
- **Annuler la dernière modification des mots-clés** est proposé dans le panneau jusqu'à sa
  fermeture.

Un mot-clé présent d'un seul côté est signalé par « fichier seulement » ou « Synology Photos
seulement ». À la première modification de la photo, même de sa description, l'application ajoute
aussi à Synology Photos les mots-clés qui n'étaient que dans le fichier, pour qu'ils ne soient pas
perdus. De même pour la description, si Synology Photos n'en avait pas.

Si le fichier et Synology Photos ont **deux descriptions différentes**, l'écran des mots-clés
prévient que celle du fichier peut être remplacée par celle de Synology Photos. Pour la garder,
fermez cet écran et enregistrez d'abord la description de la partie **Dans le fichier** : elle ira
des deux côtés. Sinon, l'ancienne reste notée dans `journal.php`, sous `description_du_fichier`.

Retirer un mot-clé ne concerne que cette photo. L'application ne permet pas de le renommer ou de
le supprimer partout.

### Les touches

| Touche | Effet |
|---|---|
| OK | Valider le champ, ou activer le bouton choisi |
| Haut, bas | Passer du champ aux boutons, aux propositions et aux mots-clés |
| Gauche, droite | Passer d'un bouton à l'autre |
| Retour | Fermer le clavier, puis annuler ou fermer l'écran |

Pendant l'enregistrement, les touches sont sans effet jusqu'à la réponse du NAS.

## Ce que fait l'application pour protéger vos photos

1. Elle vérifie le dossier, le format et le droit du compte.
2. Elle **copie l'original** dans son cache. Sans copie possible, rien n'est modifié.
3. Elle demande la modification à Synology Photos, puis relit le résultat.
4. Elle contrôle que **l'image n'a pas changé** dans le fichier.

Si quelqu'un a changé la même description entre-temps, rien n'est écrit et le nouveau texte est
montré : enregistrer de nouveau le remplace. Une seule modification est
traitée à la fois.

Les copies sont dans `web/photos-tv/cache`, dans un sous-dossier dont le nom commence par
`modifications-`. Elles sont gardées **30 jours après la dernière modification** de la photo,
même si cette modification a été refusée. Si
elles atteignent 2 Go en tout, ou s'il reste moins de 1 Go libre sur le volume, les nouvelles
modifications sont refusées : aucune copie récente n'est effacée pour faire de la place. Le fichier
`journal.php` du même sous-dossier note la date, la photo, le nom de sa copie, l'ancien texte et
le nouveau.

Le journal ne s'ouvre pas avec un navigateur. Les copies sont protégées par le nom du
sous-dossier, impossible à deviner : ne le communiquez à personne.

> **⚠️ Vider le cache efface ces copies, même celles gardées sans limite, et permet de nouveau les
> modifications si elles étaient arrêtées.** Avant de le vider, téléchargez le sous-dossier
> `modifications-…` sur votre ordinateur et vérifiez les dernières photos modifiées.

### Remettre une photo d'origine

1. Dans **File Station**, ouvrez `web/photos-tv/cache`, puis le sous-dossier `modifications-…`.
2. Ouvrez `journal.php` avec un éditeur de texte et cherchez le nom de la photo. Vérifiez aussi
   `chemin`, car deux photos peuvent porter le même nom. Si `journal-ancien.php` existe, il
   contient les lignes plus anciennes : commencez par lui.
3. Si la photo a plusieurs lignes, prenez **la plus ancienne**, en haut : les suivantes peuvent
   désigner la copie d'une photo déjà modifiée. `copie` donne le nom du fichier gardé. S'il a
   déjà été effacé, prenez la ligne suivante dont la copie existe encore.
4. Copiez ce fichier sur votre ordinateur et donnez-lui le nom de la photo.
5. Déposez-le dans le dossier de la photo, en remplaçant le fichier actuel.

### Si les modifications sont arrêtées

Si l'image d'une photo n'est plus la même après une modification, ou si le contrôle est
impossible, l'application arrête **toutes** les modifications de l'espace partagé. Le reste
continue de fonctionner. Elle ne les permet jamais de nouveau d'elle-même :

1. Dans `journal.php`, cherchez la ligne qui contient **« ÉCART »** : elle donne la photo et sa
   copie. Cette copie n'a pas de limite de durée.
2. Ouvrez la photo et comparez-la à la copie. Si elle est abîmée, remettez l'original, comme
   ci-dessus.
3. Supprimez **seulement** le fichier `modifications-suspendues.txt`, dans `web/photos-tv/cache`.

Si cela se reproduit, retirez `edit_folders` : Synology a peut-être changé son fonctionnement.

## Désactiver

Retirez la ligne `edit_folders` de `config.php`, ou laissez la liste vide : `[]`. Les textes déjà
modifiés restent.

Changer `edit_hash` ou `pin_hash` redemande le code de modification sur tous les appareils.

## Ce qu'il faut savoir sur la sécurité

- La liste des dossiers et le code limitent **l'application**. Ils ne protègent pas contre
  quelqu'un qui aurait lu `compte.txt` : ce compte peut modifier et supprimer toutes les photos
  de l'espace partagé, même si vous n'activez pas la modification.
- L'application ne sait ni supprimer, ni déplacer, ni renommer une photo.
- Après 5 codes de modification faux, il faut attendre, de plus en plus longtemps. Ce compteur est
  séparé de celui du code PIN : se tromper ici n'empêche pas d'ouvrir l'application.
- Le journal contient les textes de vos photos. Un administrateur du NAS peut le lire.

## En cas de problème

| Ce que vous voyez | Que faire |
|---|---|
| Aucune possibilité de modifier | Vérifiez l'adresse en `https://`, `edit_folders`, le dossier de la photo et son [format](#ce-qui-est-modifié). Fermez et rouvrez l'application. Après un changement de droits, attendez 10 minutes |
| « Pour modifier les photos, réglez un code de modification… » ou « Aucun code de modification valable… » | `edit_hash` absent, mal copié ou identique à `pin_hash` ([étape 1](#1-choisir-un-code-de-modification)) |
| « Le code de modification est le même que le code PIN… » | Choisissez un autre code et remplacez `edit_hash` |
| « Code de modification incorrect… » | Ce n'est pas le code PIN. Attendez le délai indiqué |
| « Aucun dossier n'est modifiable… » | Vérifiez les noms dans `edit_folders` ([étape 2](#2-ajouter-les-deux-réglages)) |
| « Synology Photos ne connaît pas encore cette photo. » | Attendez qu'il ait fini de l'indexer |
| « La description vient d'être changée ailleurs… » | Rien n'est écrit. Le message montre le nouveau texte : enregistrez de nouveau seulement pour le remplacer |
| « Une autre modification est en cours… » ou « La modification précédente… n'est pas terminée… » | Réessayez après une minute |
| « Le compte de l'application n'a plus le droit de modifier ce dossier… » | Niveau **Accès complet** du compte ([guide](SYNOLOGY-PHOTOS.md#1-préparer-le-compte-réservé-à-lapplication)) |
| « Synology Photos n'a pas enregistré la modification… » | Vérifiez le niveau **Accès complet** du compte, puis rouvrez les infos de la photo : le texte peut arriver en retard. Ne recommencez qu'ensuite |
| « Synology Photos répond trop lentement : la modification n'est pas faite… » | Réessayez dans une minute |
| « Modification non confirmée… » ou « Le NAS ne répond pas : la modification a peut-être été faite… » | Attendez une minute, puis regardez les infos de la photo **avant** de recommencer |
| « Synology Photos n'a pas ajouté à la photo… » | Les mots-clés cités manquent : réessayez |
| « Une partie seulement est enregistrée… » | Regardez les infos de la photo, puis refaites ce qui manque |
| « Mot-clé refusé… » ou « Mot-clé trop long… » | 1 à 60 caractères, et la virgule sert à séparer |
| « Cette description a plusieurs lignes ou est trop longue… » | Modifiez-la dans Synology Photos |
| « … fichier en cours de mise à jour » | Rien : le contrôle continue |
| « … mais le fichier n'est pas mis à jour » | Le texte est dans Synology Photos, mais pas dans le fichier |
| « Plus assez de place pour garder une copie de l'original… » | Libérez de la place sur le volume, ou attendez que d'anciennes copies s'effacent |
| « La copie de l'original a échoué… » ou « Dossier cache non inscriptible ou plein… » | Espace libre et écriture du groupe `http` sur `cache` ([guide](INSTALLATION.md#25-donner-les-droits-au-groupe-http)) |
| « Modification envoyée à Synology Photos, mais le dossier cache est plein ou protégé… » | Libérez de la place, puis rouvrez l'application : elle contrôle alors la photo |
| « La liste des copies des originaux est illisible… » | Téléchargez le sous-dossier `modifications-…` sur votre ordinateur. Vérifiez les dernières photos notées dans `journal.php`, car leur contrôle sera oublié. Supprimez ensuite ce sous-dossier du NAS : l'application en crée un nouveau |
| « Extension PHP « xml » inactive… » | Si `xml` est proposée dans l'onglet **Extensions** du profil PHP `photos-tv`, cochez-la. Sinon, la modification n'est pas possible sur ce NAS ; le reste de l'application fonctionne |
| « Modifications arrêtées… » | [Voir ci-dessus](#si-les-modifications-sont-arrêtées) |
