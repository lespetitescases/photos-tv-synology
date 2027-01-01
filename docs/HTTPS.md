# Ouvrir l'application en HTTPS

En HTTPS, la TV et le NAS échangent de façon chiffrée, code PIN et photos compris.
Ce réglage est **facultatif** pour les dossiers, le diaporama et Explorer. Il est
**indispensable pour l'[espace personnel](ESPACE-PERSONNEL.md)**, où l'on saisit un mot
de passe Synology.

L'application doit déjà fonctionner en HTTP ([guide d'installation](INSTALLATION.md)).
L'adresse HTTP continue de marcher pendant tout le réglage.

| Étape | Où | Ce que vous faites |
|---|---|---|
| [1](#1-créer-le-nom-et-le-certificat) | Panneau de configuration de DSM | Créer un nom gratuit et son certificat |
| [2](#2-ajouter-https-au-portail) | Web Station | Ajouter HTTPS au portail |
| [3](#3-vérifier-sur-un-ordinateur) | Ordinateur | Vérifier |
| [4](#4-vérifier-sur-la-tv) | Navigateur de la TV | Vérifier |
| [5](#5-changer-ladresse-de-licône) | Ordinateur, TV | Réinstaller l'icône avec la nouvelle adresse |
| [6](#6-garder-ou-fermer-ladresse-http) | Web Station | Garder ou fermer l'adresse HTTP |

> **N'ouvrez et ne redirigez aucun port sur votre box**, ni pour l'application, ni pour
> le certificat. Le nom est public, mais il mène à une adresse qui n'existe que chez
> vous.

Les intitulés des menus sont ceux de l'aide de Synology pour DSM 7 : ils peuvent différer un
peu sur votre NAS.

## Pourquoi un nom en `synology.me` ?

La TV refuse un certificat fabriqué par le NAS lui-même, et
[LG ne permet pas d'en ajouter](https://forum.webostv.developer.lge.com/t/ssl-certificate-not-trusted/27444).
Il faut donc un certificat reconnu, et celui-ci vaut pour un nom, pas pour une adresse
IP. Synology fournit gratuitement un nom en `synology.me`, avec un
certificat Let's Encrypt. Les TV LG le
[reconnaissent](https://webostv.developer.lge.com/develop/specifications/tls) à partir
de webOS 5.0, ou sous webOS 3 et 4 avec les mises à jour installées.

## À noter avant de commencer

> **Le nom en `synology.me` est public.** Il figurera pour toujours dans des registres de
> certificats que chacun peut consulter, et qui le cherche obtient l'adresse locale du NAS.
> **N'y mettez ni votre nom, ni un pseudo, ni votre ville, ni le modèle du NAS**, et ne le
> publiez pas dans un ticket ou une capture d'écran.

| Information | Repère du guide, à remplacer |
|---|---|
| Adresse locale du NAS, celle qui sert déjà sur la TV | `ADRESSE-DU-NAS` |
| Nom choisi | `NOM-DU-NAS.synology.me` |
| Port HTTPS de l'application | `8443` |

- L'adresse locale du NAS doit être fixe ([2.1 du guide](INSTALLATION.md#21-fixer-ladresse-ip-du-nas)).
- **Vous avez déjà un nom `synology.me`** pour joindre le NAS depuis l'extérieur ?
  Arrêtez-vous ici : DSM n'accepte qu'un nom par fournisseur, et lui donner l'adresse
  locale couperait cet accès.

## 1. Créer le nom et le certificat

1. Ouvrez **Panneau de configuration → Accès externe → DDNS → Ajouter**.
2. **Fournisseur de service** : **Synology**. Connectez-vous à votre compte Synology si
   DSM le demande.
3. **Nom d'hôte** : le nom choisi.
4. **Adresse externe** : remplacez l'adresse proposée par **l'adresse locale du NAS**.
5. Cochez **Obtenir un certificat auprès de Let's Encrypt et le définir comme certificat
   par défaut**.
6. Cliquez sur **OK**.
7. Vérifiez que le certificat de ce nom apparaît dans **Panneau de configuration →
   Sécurité → Certificat**.

Si DSM refuse l'adresse locale ou le certificat, notez son message et arrêtez-vous là :
l'application continue de marcher en HTTP.

## 2. Ajouter HTTPS au portail

1. Dans **Web Station → Portail Web**, modifiez le portail `photos-tv`.
2. Laissez **HTTP** coché avec `8088`. Cochez aussi **HTTPS**, avec **`8443`**.
3. Laissez **HSTS décoché** : il obligerait le navigateur à rester en HTTPS pour ce nom,
   ce qui gênerait un retour en arrière. Enregistrez.
4. Si le pare-feu de DSM est actif (**Panneau de configuration → Sécurité →
   Pare-feu**), autorisez le port `8443` pour votre réseau local seulement.
5. Dans **Panneau de configuration → Sécurité → Certificat → Paramètres**, vérifiez que
   la ligne de ce portail utilise le nouveau certificat.

## 3. Vérifier sur un ordinateur

Sur un ordinateur de la maison, ouvrez `https://NOM-DU-NAS.synology.me:8443/`, avec votre nom.
Vous devez voir le code PIN **sans aucun avertissement**, puis les photos.

Ne passez pas outre un avertissement : la TV, elle, refusera d'ouvrir l'application.
Voyez plutôt [En cas de problème](#en-cas-de-problème).

## 4. Vérifier sur la TV

Ouvrez la même adresse dans le **navigateur de la TV**. Saisissez le code PIN, puis
ouvrez une photo et lancez un diaporama.

## 5. Changer l'adresse de l'icône

L'icône de la TV ouvre encore l'ancienne adresse. Sur l'ordinateur :

1. Si `dist/` contient encore l'ancien fichier `.ipk`, copiez-le ailleurs : il servira à
   revenir en arrière. Le nouveau portera le même nom.
2. Dans `webos/index.html`, mettez la nouvelle adresse, avec `https://`, le port et la
   barre finale :

   ```js
   var NAS_URL = 'https://NOM-DU-NAS.synology.me:8443/';
   ```

3. Refabriquez et réinstallez l'icône : étapes
   [3.4](INSTALLATION.md#34-relier-lordinateur-à-la-tv) et
   [3.5](INSTALLATION.md#35-fabriquer-installer-et-lancer) du guide d'installation.
   **Developer Mode** doit être ouvert sur la TV, avec **Key Server** activé.
4. Ouvrez Photos par son icône. Pour la TV, c'est une nouvelle adresse : **le code PIN,
   le tri, la durée du diaporama et le choix de la musique sont à refaire une fois.**
5. Vérifiez la télécommande, la carte, la musique et un diaporama, sans message sur
   l'économiseur d'écran.

**Recommencez le lendemain** : si l'application ne s'ouvre plus, DSM a peut-être
remplacé l'adresse locale ([En cas de problème](#en-cas-de-problème)).

Si vous avez choisi une autre webradio, son adresse doit maintenant commencer par
`https://` : une page en HTTPS peut refuser un flux en `http://`.

## 6. Garder ou fermer l'adresse HTTP

| | Garder HTTP en secours | Fermer HTTP |
|---|---|---|
| Code PIN et photos | En clair pour tout appareil qui utilise encore cette adresse | Toujours chiffrés |
| Panne d'Internet à la maison | `http://ADRESSE-DU-NAS:8088/` marche encore | L'application peut devenir injoignable : la TV a besoin d'Internet pour trouver le nom |
| Mise à jour en un clic | Rien à changer | **À régler d'abord**, voir ci-dessous |

L'espace personnel est refusé en HTTP dans les deux cas.

Pour fermer l'adresse HTTP, une fois HTTPS utilisé quelques jours sans souci :

1. **Si vous utilisez la [mise à jour en un clic](MISE-A-JOUR-NAS.md)**, changez la
   commande de la tâche, avec votre nom. Sinon, le script croirait l'application en
   panne et annulerait chaque mise à jour :

   ```bash
   APP_URL=https://NOM-DU-NAS.synology.me:8443 /bin/bash /volume1/photos-maj/mettre-a-jour-nas.sh
   ```

   Gardez HTTP jusqu'à la prochaine version de l'application : l'adresse n'est contrôlée
   que lorsqu'une version s'installe, pas quand le journal répond « Déjà à jour ».
   Continuez quand la fin de `photos-maj/journal.txt` indique « Mise à jour
   installée ». Si elle indique « Contrôle échoué », l'ancienne version est remise :
   retirez `APP_URL=…` et exécutez la tâche une fois avec
   [`--reessayer`](MISE-A-JOUR-NAS.md#revenir-à-la-version-précédente).
2. Dans **Web Station → Portail Web**, modifiez le portail `photos-tv` et décochez
   **HTTP**.

## Renouvellement du certificat

Un certificat Let's Encrypt dure 90 jours. DSM le renouvelle seul avant la fin, et
[aucun port n'est à ouvrir](https://kb.synology.com/en-us/DSM/tutorial/How_to_enable_HTTPS_and_create_a_certificate_signing_request_on_your_Synology_NAS)
pour un nom fourni par Synology. Le NAS doit seulement avoir accès à Internet.

**Vérifiez la première fois** : notez la date de fin affichée dans **Sécurité →
Certificat** et regardez, quelques jours avant, si elle a été repoussée. Un certificat
expiré empêcherait la TV d'ouvrir l'application.

## En cas de problème

| Ce que vous voyez | À vérifier |
|---|---|
| DSM refuse l'adresse locale ou le certificat | Notez le message ; restez en HTTP |
| L'adresse en HTTPS ne s'ouvre pas, celle en HTTP marche | Portail et port `8443` (étape 2), pare-feu de DSM, puis le nom ([ci-dessous](#le-nom-ne-mène-pas-au-nas)) |
| « Adresse refusée en http://… » | Le nom a été ouvert en `http://` : tapez `https://` et le port `8443` |
| « Connexion non privée » ou autre avertissement | Le nom tapé est celui du certificat, et non l'adresse IP ; certificat du portail (étape 2) ; date de fin du certificat |
| Cela marchait hier, plus aujourd'hui | Accès à Internet ; adresse du nom dans **Accès externe → DDNS**, qui doit être l'adresse locale ; date de fin du certificat |
| L'ordinateur marche, pas la TV | Date et heure de la TV ; ses mises à jour ; adresse de `webos/index.html` (étape 5) |
| Le code PIN est redemandé, les réglages ont disparu | Normal, une seule fois (étape 5) |
| Les mises à jour en un clic sont annulées | `APP_URL` dans la commande de la tâche (étape 6) |

### Le nom ne mène pas au NAS

Dans un terminal de l'ordinateur :

```bash
nslookup NOM-DU-NAS.synology.me
```

La réponse doit contenir l'adresse locale du NAS.

- **Une autre adresse s'affiche** : corrigez-la dans **Accès externe → DDNS**, puis
  attendez quelques minutes.
- **Aucune adresse** : la box bloque peut-être les noms qui mènent à une adresse locale.
  Cherchez dans ses réglages une option de protection DNS (« DNS rebinding »). Sinon, restez en HTTP.

## Revenir en arrière

1. Si vous l'aviez décoché, cochez de nouveau **HTTP** avec `8088` dans le portail, et
   retirez `APP_URL=…` de la tâche de mise à jour.
2. Réinstallez l'ancien `.ipk` mis de côté. Sans lui, remettez l'ancienne adresse dans
   `webos/index.html` et refaites l'étape 5.
3. Vérifiez que l'application s'ouvre sur la TV.
4. Décochez **HTTPS** dans le portail.
5. Dans **Sécurité → Certificat**, redonnez à l'ancien certificat le rôle de certificat
   par défaut, puis supprimez le nom dans **Accès externe → DDNS**.

## Sources

- Synology : [DDNS](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/connection_ddns?version=7),
  [certificats](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/connection_certificate?version=7),
  [certificat Let's Encrypt](https://kb.synology.com/en-us/DSM/tutorial/How_to_enable_HTTPS_and_create_a_certificate_signing_request_on_your_Synology_NAS),
  [Portail Web](https://kb.synology.com/fr-fr/DSM/help/WebStation/application_webserv_virtualhost?version=7)
- LG : [TLS et certificats racines](https://webostv.developer.lge.com/develop/specifications/tls)
