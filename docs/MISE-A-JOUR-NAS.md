# Mettre à jour l'application sur le NAS en un clic

Une fois ce réglage fait, mettre à jour se résume à cliquer sur **Exécuter** dans le
Planificateur de tâches de DSM.

Le NAS vient chercher lui-même la dernière version publiée, sur la branche `main` du dépôt,
sans compte GitHub ni clé. **Rien n'est à ouvrir sur Internet** : ni port, ni SSH du NAS.
`config.php` (code PIN) et `cache/` ne sont jamais touchés, et le lanceur de la TV n'est pas
à réinstaller.

## Avant de choisir cette méthode

**Mettre à jour en un clic, c'est installer sur votre NAS le code publié par quelqu'un
d'autre.** Si le dépôt ou le compte de son auteur était piraté, un code malveillant pourrait
s'installer. Il pourrait lire vos photos, votre code PIN au moment où vous le tapez, et le
compte de `compte.txt`. Le script vérifie que les fichiers viennent bien de GitHub, pas que
leur contenu est sans danger.

| Méthode | Ce qui décide du code installé |
|---|---|
| [À la main](INSTALLATION.md#mettre-lapplication-à-jour) | Vous, fichier par fichier |
| En un clic, tâche lancée à la main | L'auteur du dépôt, au moment où vous cliquez |
| En un clic, tâche programmée | L'auteur du dépôt, sans que vous le voyiez |
| [Depuis votre propre copie](#utiliser-votre-propre-copie) | Vous : rien ne change tant que vous n'avez pas repris les nouveautés |

Lisez le texte de la version, dans la page **Releases** du dépôt, avant de cliquer. La copie
personnelle est le choix le plus sûr si vous savez relire le code.

## Mise en place, une seule fois

Il faut que l'application soit déjà installée ([guide](INSTALLATION.md)) et un
compte administrateur DSM. N'activez pas SSH, il ne sert pas ici.

### 1. Installer git

**Centre de paquets** : installez **Git Server**, de Synology. Seule sa commande
`git` nous intéresse ; ne donnez d'accès à personne dans ses réglages.

### 2. Créer un dossier privé pour l'outil

1. **Panneau de configuration → Dossier partagé → Créer**, nom : **`photos-maj`**.
   Le chiffrement n'est pas nécessaire.
2. Autorisations : **Lecture/écriture** pour votre compte, et **aucun accès**
   pour les autres comptes ainsi que pour le groupe **`http`**.
3. Dans **File Station**, déposez-y le fichier
   [`tools/mettre-a-jour-nas.sh`](../tools/mettre-a-jour-nas.sh) du dépôt.

Ne le mettez pas dans `web` : ce dossier est servi par Web Station. Le script
refuse d'ailleurs d'y tourner.

### 3. Créer la tâche

**Panneau de configuration → Planificateur de tâches → Créer → Tâche planifiée →
Script défini par l'utilisateur** :

1. **Général** : nom `Mise a jour Photos TV` (DSM n'accepte ni accent ni tiret),
   utilisateur : **votre compte**, pas `root`. **Décochez Activé** pour ne lancer
   la tâche qu'à la main.
2. **Paramètres de la tâche → Exécuter la commande** :

   ```bash
   /bin/bash /volume1/photos-maj/mettre-a-jour-nas.sh
   ```

   Adaptez `volume1` si besoin.
3. Validez.

### 4. Première mise à jour

Sélectionnez la tâche, cliquez sur **Exécuter**, attendez une dizaine de secondes, puis ouvrez
`photos-maj/journal.txt`. La dernière ligne doit être :

```text
Mise à jour installée : a1b2c3d. Sur la TV, fermez puis rouvrez Photos.
```

## Ensuite, à chaque nouvelle version

> **Avant de quitter la version 1.0.0**, vérifiez que votre code PIN a au moins 6 chiffres.
> Plus court, il sera refusé : [changez-le d'abord](INSTALLATION.md#code-de-moins-de-6-chiffres).
> Le script ne peut ni le vérifier ni le changer.

1. Lisez le texte de la version, dans la page **Releases** du dépôt.
2. **Planificateur de tâches** → sélectionnez la tâche → **Exécuter**.
3. Sur la TV, fermez complètement Photos, puis rouvrez-la.

**Mise à jour automatique : déconseillée**, sauf depuis votre propre copie. Tout ce qui
arrive dans `main` s'installerait sans que vous le voyiez. Si vous la voulez quand même,
cochez **Activé** et choisissez un horaire, par exemple chaque nuit à 4 h. Dans les
paramètres de la tâche,
**Envoyer les détails d'exécution uniquement lorsque le script se termine de
manière anormale** vous prévient par e-mail en cas de problème.

## Utiliser votre propre copie

Votre NAS peut suivre une copie du dépôt qui vous appartient. Vous choisissez alors quand y
reprendre les nouveautés.

1. Sur GitHub, ouvrez le dépôt de l'application et cliquez sur **Fork**. Protégez votre
   compte par une double authentification : qui peut écrire dans votre copie décide du code
   installé sur votre NAS.
2. Dans la tâche du NAS, indiquez l'adresse de cette copie devant la commande :

   ```bash
   DEPOT=https://github.com/VOTRE_COMPTE/photos-tv-synology.git /bin/bash /volume1/photos-maj/mettre-a-jour-nas.sh
   ```

3. Pour reprendre une nouvelle version : sur la page de votre copie, **Sync fork**, lisez les
   changements, validez, puis lancez la tâche.

Une copie faite avec **Fork** est publique : n'y mettez ni `config.php`, ni `compte.txt`, ni
l'adresse de votre NAS.

### Copie privée

Si votre copie est un dépôt privé, le NAS a besoin d'une clé, limitée à la **lecture** de ce
**seul dépôt**.

1. Dans la tâche, mettez l'adresse SSH du dépôt :
   `DEPOT=git@github.com:VOTRE_COMPTE/VOTRE_DEPOT.git`.
2. Lancez la tâche. Ce premier lancement crée la clé et s'arrête là, c'est normal.
3. Dans **File Station**, ouvrez `photos-maj/cle-publique.txt` et copiez sa ligne, qui
   commence par `ssh-ed25519`.
4. Sur GitHub, dans votre dépôt : **Settings → Deploy keys → Add deploy key**. Titre : `NAS`.
   Collez la ligne. **Ne cochez pas « Allow write access ».** Validez, puis relancez la tâche.

Le dossier `photos-maj/cle/` contient la clé privée. Elle ne quitte jamais le NAS : ne la
copiez nulle part et ne l'envoyez à personne. Pour la révoquer, supprimez la clé `NAS` sur
cette même page de GitHub.

## Revenir à la version précédente

Si la nouvelle version ne répond pas correctement, le script remet **de lui-même**
l'ancienne et ne retente plus cette version. Si elle répond mais ne vous convient pas, ajoutez `--retour` à la fin de
la commande de la tâche, exécutez-la une fois, puis **retirez `--retour`** :

```bash
/bin/bash /volume1/photos-maj/mettre-a-jour-nas.sh --retour
```

Pour retenter une version écartée, par exemple après avoir corrigé un droit ou le
port, faites de même avec `--reessayer`.

La version écartée ne reviendra pas d'elle-même ; la suivante s'installera normalement. Une
seule version précédente est conservée.

## Ce que fait le script

1. Il télécharge `main` dans `photos-maj/depot.git`, après avoir vérifié
   l'identité de GitHub.
2. Il prépare les fichiers de `server/` et `web/`, sans `config.php` ni `cache/`,
   et vérifie la syntaxe PHP. Au moindre doute, il s'arrête sans rien changer.
3. Il sauvegarde les fichiers actuels dans `photos-maj/precedent/`, puis les
   remplace un par un. Il retire ceux qu'il avait installés et qui ont disparu du dépôt.
4. Il interroge l'application : `api.php` doit répondre et l'interface servie doit
   être celle qui vient d'être copiée. Sinon, il remet la sauvegarde. Une coupure
   de courant en plein remplacement est réparée au lancement suivant.

Il n'exécute lui-même rien de ce qu'il télécharge et ne se met pas à jour seul : si
`tools/mettre-a-jour-nas.sh` change un jour, redéposez-le dans `photos-maj`. En revanche,
Web Station exécute ensuite le code PHP installé : voyez
[Avant de choisir cette méthode](#avant-de-choisir-cette-méthode).

## Dépannage

Le message se trouve à la fin de `photos-maj/journal.txt`. Si ce fichier n'existe
pas, ouvrez **Planificateur de tâches → Paramètres**, cochez **Enregistrer les
résultats de sortie**, relancez, puis **Action → Afficher le résultat**.

| Message | À vérifier |
|---|---|
| « ne lancez pas ce script en root » | Utilisateur choisi dans la tâche (étape 3) |
| « git introuvable » | Paquet **Git Server** installé (étape 1) |
| « GitHub injoignable… » | Accès du NAS à Internet ; adresse du dépôt, si vous avez changé `DEPOT`. Pour une [copie privée](#copie-privée) : clé ajoutée au bon dépôt, et port 22 sortant |
| « DEPOT doit commencer par… » ou « DEPOT ne doit contenir… » | L'adresse commence par `https://` ou `git@`, sans mot de passe ni jeton |
| « ssh refuse la clé » | Copie privée seulement : voir ci-dessous |
| « ce compte ne peut pas écrire dans … » | Droits de votre compte sur `photos-maj` et sur `web/photos-tv` |
| « réponse inattendue de …/api.php » | Le message reçu figure dans le journal. Autre port que `8088` : voir ci-dessous |
| « ne renvoie pas le fichier installé » | Lecture du groupe `http` sur le **dossier** `web/photos-tv`, appliquée à tout son contenu ([guide, 2.5](INSTALLATION.md#25-donner-les-droits-au-groupe-http)) : les nouveaux fichiers héritent des droits du dossier |
| « l'historique de main a été réécrit, ou DEPOT désigne un autre dépôt » | Normal si vous venez de changer `DEPOT` : supprimez `photos-maj/etat/installee` et relancez. Sinon, c'est inhabituel : n'installez rien avant d'en connaître la raison |
| « a été écartée » | Corrigez la cause notée plus haut dans le journal, puis lancez une fois avec `--reessayer` |
| « la sauvegarde est incomplète » | `photos-maj/precedent/` a été modifié ou vidé. Rien n'a changé. Pour revenir en arrière, réinstallez une ancienne version [à la main](INSTALLATION.md#mettre-lapplication-à-jour) |
| « une mise à jour est déjà en cours » | Attendez une minute. Si cela persiste, supprimez le dossier `photos-maj/verrou` |

**Autre volume ou autre port.** Indiquez-les devant la commande de la tâche :

```bash
APP_DIR=/volume2/web/photos-tv APP_URL=http://127.0.0.1:9000 /bin/bash /volume2/photos-maj/mettre-a-jour-nas.sh
```

**Adresse HTTP fermée.** Si l'application ne répond plus qu'en HTTPS, indiquez cette
adresse de la même façon, avec `APP_URL=https://NOM-DU-NAS.synology.me:8443` : voir le
[guide HTTPS](HTTPS.md#6-garder-ou-fermer-ladresse-http).

**« ssh refuse la clé ».** ssh exige que votre compte soit seul à pouvoir lire la
clé, ce que certains droits de dossier partagé empêchent. Rangez-la alors dans
votre dossier personnel, si le service d'accueil des utilisateurs est actif, en
ajoutant devant la commande `CLE_DIR=/volume1/homes/VOTRE_COMPTE/cle-photos-maj`.
Une nouvelle clé sera créée : refaites les étapes de la [copie privée](#copie-privée).

## Sources

- Synology : [Planificateur de tâches](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/system_taskscheduler?version=7),
  [conseils pour les scripts](https://kb.synology.com/en-br/DSM/tutorial/common_mistake_in_task_scheduler_script),
  [Git Server](https://kb.synology.com/fr-fr/DSM/help/Git/git?version=7)
- GitHub : [clés de déploiement](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys),
  [empreintes SSH de GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints)
