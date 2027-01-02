# Voir son espace personnel sur la TV

Le bouton **Espace personnel** permet à chacun de voir ses
propres photos de Synology Photos, en se connectant avec son compte. L'espace se
ferme tout seul, et ni l'identifiant ni le mot de passe ne sont enregistrés.

Le reste de l'application ne change pas : dossiers partagés, diaporama et Explorer
continuent d'utiliser le compte réservé de `compte.txt`, s'il existe.

> L'API de Synology Photos utilisée ici n'est pas documentée par Synology : une mise à
> jour du NAS peut l'arrêter, sans gêner le reste de l'application.

## Ce qu'il faut avant de commencer

1. **L'application en HTTPS** ([guide HTTPS](HTTPS.md)), et l'icône de la TV réinstallée
   avec cette adresse. En HTTP, le bouton affiche seulement un message.
2. **L'espace personnel activé dans DSM.** Si vous voyez déjà vos photos dans l'Espace
   personnel de Synology Photos, c'est fait. Sinon, un administrateur coche **Activer le
   service d'accueil de l'utilisateur** dans **Panneau de configuration → Utilisateur et
   groupe → Avancé**
   ([aide de Synology](https://kb.synology.com/fr-fr/DSM/help/SynologyPhotos/photos_desc?version=7)).
3. **Un compte autorisé à utiliser Synology Photos.**
4. Les extensions PHP `curl` et `openssl`, déjà cochées si la carte fonctionne
   ([2.8 du guide](INSTALLATION.md#28-créer-le-profil-php)).

`config.php`, `compte.txt` et `open_basedir` ne changent pas.

### Blocage automatique de DSM

Pour DSM, toutes les connexions de l'application viennent du NAS lui-même. Trop
d'erreurs de mot de passe pourraient donc bloquer aussi **Explorer**. L'application
s'arrête après 3 refus, pendant 10 minutes. Vérifiez que DSM est plus tolérant :

1. Ouvrez **Panneau de configuration → Sécurité → Protection → Blocage automatique**.
2. Si la case est cochée, il faut **au moins 7** dans **Tentatives de connexion** et **10
   au plus** dans **Dans les (minutes)**.

Ces valeurs s'appliquent à tout le NAS. Si vous préférez garder un réglage plus strict,
sachez que plusieurs séries d'erreurs peuvent bloquer Explorer. N'ajoutez pas
`127.0.0.1` à la liste des autorisations : cela retirerait cette protection à toutes les
applications du NAS.

## Se connecter

1. Saisissez d'abord le code PIN commun, comme d'habitude.
2. Dans l'en-tête, à côté d'Explorer, choisissez **Espace personnel**.
3. Remplissez **Identifiant Synology** et **Mot de passe** avec le clavier de la TV.
4. Si votre compte utilise la double authentification, remplissez aussi **Code à 6
   chiffres**, dans le même écran. Sinon, laissez la case vide.
5. Choisissez **Se connecter**.

| Touche | Effet |
|---|---|
| OK | Passer au champ suivant ; depuis le dernier, se connecter |
| Haut, bas | Changer de champ, atteindre les boutons |
| **Afficher le mot de passe** | Le montrer ou le masquer ; il est masqué au départ |
| Retour | Fermer le clavier, puis l'écran |

- Les trois cases se vident à chaque envoi, même en cas d'erreur, et en quittant
  l'écran : il faut tout retaper.
- Le code à 6 chiffres est demandé à chaque connexion. Tapez-le en dernier, car il change
  souvent.
- La validation sur téléphone et la clé de sécurité ne sont pas prévues.
- **Après 3 refus, il faut attendre 10 minutes**, quel que soit l'appareil. Un code à 6
  chiffres refusé compte, un code oublié ne compte pas. Explorer n'est pas concerné.

## Regarder ses photos

La connexion ouvre le premier dossier de votre espace personnel. Le titre **Espace
personnel** reste en haut de l'écran.

| Touche | Effet |
|---|---|
| Bouton bleu ou I | Menu : **Par dossier**, **Par année et par mois**, **Fermer l'espace personnel** |
| Bouton vert ou P | Diaporama |
| Retour | Écran précédent ; depuis le premier dossier, propose de fermer l'espace personnel |

Le plein écran, le panneau d'informations, la carte, le diaporama et la musique marchent
[comme dans les dossiers partagés](../README.md#utilisation), avec ces différences :

- Les photos sont rangées par nom dans un dossier, et par date dans un mois. Il n'y a pas
  de bouton **Tri**.
- Les images et les informations viennent de Synology Photos : le panneau n'a donc qu'une
  partie, **Dans Synology Photos**, et ses mots-clés ne s'ouvrent pas. Une seconde peut
  apparaître si la [modification](#modifier-ses-propres-photos) est activée. L'image mesure 1 280 pixels
  au plus sur son petit côté.
- Les vidéos sont ignorées. Une photo que Synology Photos n'a pas encore préparée ne peut
  pas s'afficher.
- Il n'y a ni albums, ni favoris, ni recherche, ni liste de personnes, ni « Ce jour-là ».

## Modifier ses propres photos

C'est **facultatif et désactivé au départ**. Une fois ce réglage actif, chaque personne connectée
peut modifier la description et les mots-clés de ses propres photos, depuis le panneau
d'informations.

> **⚠️ Sauvegardez d'abord les photos personnelles de chacun.** Synology Photos modifie le fichier
> d'origine, et l'application **n'en garde aucune copie**, car rien de personnel n'est écrit sur
> le NAS. Elle ne pourra pas remettre une photo abîmée.

**Activer.** Ajoutez cette ligne dans `config.php`, avant `];` :

```php
'personal_edit' => true,
```

Il faut aussi `edit.php` à côté de `api.php`, dans `web/photos-tv/`, et l'extension PHP `xml`, en général
déjà intégrée. Si un espace était ouvert, fermez-le et reconnectez-vous.

Ce réglage vaut pour tous les comptes. Il ne dépend ni d'Explorer, ni des
[réglages de l'espace partagé](MODIFIER-LES-PHOTOS.md). Aucun code de modification n'est demandé :
la connexion avec votre compte en tient lieu.

**Utiliser.** L'écran et les gestes sont [ceux de l'espace
partagé](MODIFIER-LES-PHOTOS.md#modifier-une-photo), avec ces différences :

- L'écran rappelle qu'aucune copie n'est gardée.
- La partie **Dans le fichier** n'apparaît que si la description du fichier est différente.
- Les mots-clés proposés sont ceux de votre espace seulement.
- Si l'espace se ferme pendant la saisie d'une description, votre texte reste 10 minutes dans la
  TV. Reconnectez-vous avec le même compte et rouvrez la même photo pour le retrouver. Si vous
  fermez l'espace vous-même, il est effacé.

Ne sont pas modifiables : les photos de plus de 40 Mo, les HEIC, TIFF et RAW, les photos animées,
HDR et les panoramas. Pour WebP et GIF, le texte n'est enregistré que dans Synology Photos.

**Désactiver.** Retirez la ligne `personal_edit`.

### Si les modifications sont arrêtées

Après chaque modification, l'application vérifie que l'image n'a pas changé. En cas d'écart, ou si
le fichier est devenu illisible, elle arrête les modifications dans **tous les espaces personnels** ; l'espace partagé n'est pas
concerné. Le message s'affiche au moment de l'écart : notez alors la photo, car l'application ne
garde pas son nom.

**Message manqué ?** Dans **File Station**, la date du fichier
`modifications-personnelles-suspendues.txt`, dans `web/photos-tv/cache`, donne l'heure de l'arrêt.
Dans le dossier **Photos** de la personne, cherchez la photo dont le fichier a été modifié juste
avant cette heure, en triant par date de modification.

1. Comparez cette photo avec votre sauvegarde, et remettez l'original si elle est abîmée.
2. Supprimez ensuite, dans `web/photos-tv/cache`, **seulement** le fichier
   `modifications-personnelles-suspendues.txt`. Vider tout le cache le supprime aussi.

Si cela se reproduit, retirez `personal_edit`.

## Fermer

| Quand | Ce qui se passe |
|---|---|
| Bouton **Fermer l'espace personnel**, en haut de l'écran ou dans le menu bleu | Fermeture immédiate |
| **10 minutes** sans toucher à la télécommande | Fermeture automatique, parfois jusqu'à une minute plus tôt. Un diaporama en marche garde l'espace ouvert jusqu'à sa dernière photo ; s'il recommence tout seul, l'espace se ferme 10 minutes après, sauf si vous touchez à la télécommande |
| **2 heures** après la connexion | Fermeture dans tous les cas, diaporama compris |
| Vous quittez l'application | La TV demande la fermeture, sans garantie qu'elle en ait le temps. Au pire, les délais ci-dessus s'appliquent, et l'espace ne se rouvre pas sans mot de passe |

**Un avertissement s'affiche 30 secondes avant** une fermeture automatique. Pour les 10
minutes, appuyez sur une touche pour rester : elle ne fait rien d'autre. Pour les 2
heures, l'avertissement annonce seulement la fermeture.

Après la fermeture, l'application revient au dossier partagé où vous étiez. Une seule
personne peut ouvrir son espace à la fois : une nouvelle connexion met fin à la
précédente.

> Quand vous vous éloignez de la TV, fermez l'espace avec le bouton plutôt que de
> compter sur les 10 minutes.

## Ce qui est gardé, et ce qui est effacé

L'identifiant, le mot de passe et le code servent une seule fois, pour la connexion à
DSM à l'intérieur du NAS. L'application ne les écrit nulle part.

| Pendant la session | Où | Effacé |
|---|---|---|
| Autorisation donnée par DSM, sans le mot de passe, et heures de la session | Un fichier de `cache/`, chiffré : seule la TV a la clé | À la fermeture ; si la TV a été coupée, à l'ouverture suivante d'un dossier partagé après le délai |
| Clé de ce fichier | Cookie de la TV | À la fermeture |
| Photos affichées et listes | Mémoire de la TV | À la fermeture |

Aucune photo, liste ou carte personnelle n'est écrite dans le cache du NAS, ni aucun texte
modifié. DSM peut, lui,
noter la connexion dans ses journaux. Comme pour les autres photos, ouvrir la carte
demande la zone à OpenStreetMap ([détail](../README.md#sécurité-et-vie-privée)).

## Limites à connaître

- **Compte administrateur : tous ses droits pendant la session.** L'application ne fait
  que lire, ou [modifier les textes](#modifier-ses-propres-photos) si vous l'activez, mais c'est elle
  qui s'y tient, pas DSM. Une faille exploitée à ce moment
  donnerait les droits d'administrateur sur le NAS. Le plus sûr est d'utiliser chaque jour
  un compte personnel **sans** droits d'administrateur, et un autre compte pour administrer
  le NAS.
- **Clé perdue.** Si la TV perd la clé, par exemple débranchée, ou si un autre appareil se
  connecte, le NAS efface son fichier et refuse l'ancienne session. Il ne peut plus la
  fermer dans DSM, qui le fera après son propre délai d'inactivité.
- **Limite des essais.** Toute connexion réussie remet le compteur à zéro. Quelqu'un qui
  a le code PIN et son propre compte pourrait donc essayer plus de mots de passe que prévu
  sur un autre compte. Choisissez un mot de passe long et la double authentification.
- **Cookie reçu aussi par DSM.** Si vous ouvrez DSM avec le même nom et le même
  navigateur pendant la session, DSM reçoit la clé. Elle ne sert à rien sans le fichier.

## Masquer le bouton

Ajoutez cette ligne dans `config.php`, avant `];`, ou remplacez `true` par `false` si elle
existe déjà :

```php
'personal_space' => false,
```

Le NAS refuse alors aussi toute connexion à un espace personnel.

## En cas de problème

| Message | Que faire |
|---|---|
| « L'espace personnel demande l'adresse en https:// de l'application… » ou « … une adresse en https://… » | Ouvrez l'application en HTTPS. Sur la TV, réinstallez l'icône avec cette adresse ([guide HTTPS, étape 5](HTTPS.md#5-changer-ladresse-de-licône)) |
| « Tapez votre identifiant et votre mot de passe. » ou « Saisie incomplète… » | Remplissez les deux premières cases |
| « Le code a 6 chiffres… » | Seulement des chiffres, ou une case vide si votre compte n'en demande pas |
| « Identifiant ou mot de passe refusé par DSM. » | Retapez-les, avec **Afficher le mot de passe**. Vérifiez-les dans Synology Photos sur un ordinateur avant le troisième essai |
| « Ce compte demande un code à 6 chiffres… » | Recommencez en remplissant les trois cases |
| « Code à 6 chiffres refusé… » | Attendez le code suivant. S'il est toujours refusé, vérifiez l'heure du NAS et du téléphone |
| « Ce compte doit se connecter avec un code à 6 chiffres, à régler d'abord dans DSM… » | Le compte utilise la validation sur téléphone ou une clé de sécurité, ou n'a pas terminé ce réglage : ajoutez-lui un code à 6 chiffres dans ses options personnelles de DSM |
| « Trop d'essais refusés. Réessayez dans … minutes. » | Attendez. Le reste de l'application fonctionne |
| « Ce compte est désactivé dans DSM. » | Un administrateur le réactive dans **Utilisateur et groupe** |
| « DSM refuse la connexion à ce compte… » ou « Ce compte n'a pas le droit d'utiliser Synology Photos… » | Autorisez Synology Photos pour ce compte, dans ses autorisations d'applications |
| « Le mot de passe de ce compte a expiré… » | Changez-le dans DSM |
| « DSM a bloqué les connexions de l'application… » | Supprimez `127.0.0.1` de la **Liste des blocages**, dans **Blocage automatique**, puis revoyez [ce réglage](#blocage-automatique-de-dsm) |
| « L'espace personnel n'est pas activé pour ce compte… » | Voir [Ce qu'il faut avant de commencer](#ce-quil-faut-avant-de-commencer), point 2 |
| « Synology Photos ne répond pas, ou pas assez vite… » | Réessayez après une minute ; vérifiez que le paquet est démarré. Si les ports de DSM ont été changés, voyez `synology_port` dans les [réglages](../README.md#réglages) |
| « Une autre connexion est en cours… » | Attendez quelques secondes |
| « Connexion à DSM impossible (…) » ou « Réponse inattendue de Synology Photos… » | Notez le code ; Synology a peut-être changé son fonctionnement |
| « DSM a fermé votre session… » ou « Votre espace personnel est fermé… » | Reconnectez-vous |
| « Cette photo ou ce dossier n'existe plus… » | Supprimé ou déplacé depuis l'affichage |
| « Extension PHP « curl » inactive… » ou « … « openssl » inactive… » | Cochez-la dans le profil PHP `photos-tv` ([2.8 du guide](INSTALLATION.md#28-créer-le-profil-php)) |
| « Dossier cache non inscriptible… » | Écriture du groupe `http` sur `cache` ([2.5 du guide](INSTALLATION.md#25-donner-les-droits-au-groupe-http)) |
| « Le fichier personal.php manque… » | Copiez `server/personal.php` dans `web/photos-tv/` |
| « Demande refusée : elle ne vient pas de l'application. » | Ouvrez l'application directement par son adresse |
| Aucune possibilité de modifier une photo | `personal_edit` absent, session ouverte avant le réglage ou la mise à jour (reconnectez-vous), ou photo [non modifiable](#modifier-ses-propres-photos) |
| « Extension PHP « xml » inactive… » | Si `xml` est proposée dans l'onglet **Extensions** du profil PHP `photos-tv`, cochez-la. Sinon, la modification n'est pas possible sur ce NAS ; le reste de l'application fonctionne |
| « Modifications arrêtées dans les espaces personnels… » | [Voir ci-dessus](#si-les-modifications-sont-arrêtées) |
| « … mais le fichier n'est pas encore à jour. » ou « … Le fichier n'a pas pu être contrôlé. » | Le texte est dans Synology Photos. Regardez la photo un peu plus tard |
| Un autre message pendant une modification | Voir le [tableau de l'espace partagé](MODIFIER-LES-PHOTOS.md#en-cas-de-problème) |
| Pas de bouton **Espace personnel** | `personal_space` vaut `false` dans `config.php`, ou la TV affiche une ancienne version : fermez et rouvrez l'application |

## Sources

Aide de Synology :
[espace personnel de Synology Photos](https://kb.synology.com/fr-fr/DSM/help/SynologyPhotos/photos_desc?version=7),
[blocage automatique](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/connection_security_protection?version=7).
