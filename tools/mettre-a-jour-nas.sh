#!/bin/bash
# Met à jour l'application sur le NAS à partir de la branche main de GitHub.
# À lancer SUR LE NAS par le Planificateur de tâches de DSM, jamais en root.
# Mise en place : docs/MISE-A-JOUR-NAS.md
#
#   bash mettre-a-jour-nas.sh            installe la dernière version de main
#   bash mettre-a-jour-nas.sh --retour   remet la version précédente
#   bash mettre-a-jour-nas.sh --reessayer   retente une version écartée
#
# Ce fichier vit dans un dossier partagé dédié, hors de web/. Il y range sa clé
# éventuelle, sa copie du dépôt, sa sauvegarde et son journal. Rien de ce qui vient du dépôt
# n'est exécuté ici, et ce script ne se met pas à jour lui-même.
set -uo pipefail
umask 022
export LC_ALL=C
PATH="${PATH:-/usr/bin:/bin}:/usr/local/bin:/usr/bin:/bin:/var/packages/Git/target/bin"
export PATH

# Réglages, modifiables ici ou devant la commande dans la tâche planifiée.
APP_DIR="${APP_DIR:-/volume1/web/photos-tv}"
APP_URL="${APP_URL:-http://127.0.0.1:8088}"
# Dépôt public en https://, lu sans clé. Une adresse « git@… » ou « ssh://… », pour un
# dépôt privé, fait créer et utiliser une clé de déploiement en lecture seule.
DEPOT="${DEPOT:-https://github.com/lespetitescases/photos-tv-synology.git}"
BRANCHE="${BRANCHE:-main}"

# Avec une clé seulement. Clé publique officielle de GitHub : une autre machine ne peut pas se faire passer
# pour lui. https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
HOTE_CONNU="${HOTE_CONNU:-github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl}"

ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)" || exit 1
CLE_DIR="${CLE_DIR:-$ICI/cle}"
CLE="$CLE_DIR/id_ed25519"
GIT_NU="$ICI/depot.git"
NOUVEAU="$ICI/nouveau"
SAUVE="$ICI/precedent"
ETAT="$ICI/etat"
JOURNAL="$ICI/journal.txt"
VERROU="$ICI/verrou"

dire() {
    printf '%s\n' "$*"
    printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$JOURNAL"
}
echouer() { dire "ÉCHEC : $*"; exit 1; }
lire_etat() { cat "$ETAT/$1" 2>/dev/null; }
noter() { printf '%s\n' "$2" > "$ETAT/$1.tmp" && mv -f "$ETAT/$1.tmp" "$ETAT/$1"; }

# Fichier temporaire de poser() pour la destination $1.
temporaire() { printf '%s/.maj-%s.tmp' "$(dirname "$1")" "$(basename "$1")"; }

# Copie $1 vers $2 sans état intermédiaire visible. Le fichier temporaire est créé
# dans le dossier d'arrivée pour hériter de ses droits (ACL Synology) : c'est ce
# qui laisse le groupe http le lire. Ni cp -p ni chmod, qui les effaceraient.
poser() {
    local tmp
    tmp="$(temporaire "$2")"
    rm -f "${tmp:?}" && cp "$1" "$tmp" && mv -f "$tmp" "$2" && return 0
    rm -f "${tmp:?}"
    return 1
}

# L'API doit répondre avec la version attendue, et chaque fichier de l'interface
# être servi à l'identique : un droit de lecture manquant pour http est donc vu.
controler() {
    local reponse attendue f
    reponse="$(curl -sS --noproxy '*' --max-time 20 "$APP_URL/api.php" 2>&1)"
    PROBLEME="réponse inattendue de $APP_URL/api.php : ${reponse:0:300}"
    case "$reponse" in *'"app":"photos-webos-synology"'*) ;; *) return 1 ;; esac
    attendue="$(sed -n "s/.*'version' => '\([0-9.]*\)'.*/\1/p" "$APP_DIR/api.php" | head -n 1)"
    if [ -n "$attendue" ]; then
        case "$reponse" in *"\"version\":\"$attendue\""*) ;; *) return 1 ;; esac
    fi
    while IFS= read -r f; do
        case "$f" in *.html|*.js|*.css) ;; *) continue ;; esac
        PROBLEME="$APP_URL/$f ne renvoie pas le fichier installé (droits du groupe http ?)."
        [ "$(curl -sS --noproxy '*' --max-time 20 "$APP_URL/$f" 2>/dev/null | sha256sum)" = "$(sha256sum < "$APP_DIR/$f")" ] || return 1
    done < "$ETAT/liste"
}
verifier() {
    local essai
    for essai in 1 2 3; do
        sleep "${ATTENTE:-3}"   # PHP peut garder l'ancien api.php 2 s en mémoire (opcache)
        controler && return 0
    done
    dire "Contrôle échoué après $essai essais : $PROBLEME"
    return 1
}

# Dans etat/ : « liste » = fichiers installés par ce script ; « ajouts » = ceux que la
# dernière mise à jour a créés ; « retraits » = ceux qu'elle a enlevés.
est_ajout() { grep -qxF -- "$1" "$ETAT/ajouts"; }

# Un fichier absent de la sauvegarde sans être un ajout révèle une sauvegarde abîmée.
sauvegarde_complete() {
    local f
    [ -f "$ETAT/liste" ] && [ -f "$ETAT/ajouts" ] && [ -f "$ETAT/retraits" ] || return 1
    while IFS= read -r f; do
        [ -f "$SAUVE/$f" ] || est_ajout "$f" || { dire "$f manque dans $SAUVE."; return 1; }
    done < <(cat "$ETAT/liste" "$ETAT/retraits")
}

# Remet les fichiers sauvegardés et retire ceux que la mise à jour avait ajoutés.
# « en-cours » contient la version à laquelle on revient ; il n'est retiré qu'à la
# fin, donc une coupure ici est elle aussi reprise au lancement suivant.
restaurer() {
    local f tmp
    sauvegarde_complete || return 1
    while IFS= read -r f; do
        tmp="$(temporaire "$APP_DIR/$f")"
        rm -f "${tmp:?}"
        if est_ajout "$f"; then
            rm -f "${APP_DIR:?}/${f:?}" || return 1
        else
            poser "$SAUVE/$f" "$APP_DIR/$f" || return 1
        fi
    done < <(cat "$ETAT/liste" "$ETAT/retraits")
    # La liste redevient celle des fichiers en place.
    { grep -vxFf "$ETAT/ajouts" "$ETAT/liste"; cat "$ETAT/retraits"; } | sort -u > "$ETAT/liste.tmp"
    sync
    mv -f "$ETAT/liste.tmp" "$ETAT/liste" && noter installee "$(lire_etat en-cours)" \
        && rm -f "${ETAT:?}/precedente" && rm -f "${ETAT:?}/en-cours"
}

avec_cle() { case "$DEPOT" in https://*) return 1 ;; esac; }

preparer_cle() {
    local creee=
    command -v ssh >/dev/null && command -v ssh-keygen >/dev/null || echouer "ssh ou ssh-keygen introuvable sur ce NAS."
    mkdir -p "$CLE_DIR" && chmod 700 "$CLE_DIR" || echouer "$CLE_DIR n'est pas modifiable."
    if [ ! -f "$CLE" ]; then
        ssh-keygen -q -t ed25519 -N '' -C 'nas-photos-tv' -f "$CLE" || echouer "création de la clé impossible."
        creee=1
    fi
    # ssh refuse une clé que d'autres comptes peuvent lire, ce que ce test révèle.
    chmod 600 "$CLE"
    ssh-keygen -y -P '' -f "$CLE" >/dev/null 2>&1 \
        || echouer "ssh refuse la clé, sans doute à cause des droits de $CLE_DIR. Voyez le dépannage du guide."
    printf '%s\n' "$HOTE_CONNU" > "$CLE_DIR/hotes" || echouer "$CLE_DIR n'est pas modifiable."
    [ -n "$creee" ] || return 0
    cp "$CLE.pub" "$ICI/cle-publique.txt"
    dire "Clé créée. Ajoutez le contenu de cle-publique.txt aux « Deploy keys » du dépôt GitHub,"
    dire "SANS cocher « Allow write access », puis relancez la tâche. Clé publique :"
    dire "$(cat "$CLE.pub")"
    exit 1
}

telecharger() {
    local sortie cause='GitHub injoignable, ou dépôt introuvable'
    export GIT_TERMINAL_PROMPT=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=https:ssh
    unset GIT_ASKPASS SSH_ASKPASS GIT_SSL_NO_VERIFY
    avec_cle && cause='GitHub injoignable ou clé refusée'
    export GIT_SSH_COMMAND="ssh -F /dev/null -i '$CLE' -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o 'UserKnownHostsFile=\"$CLE_DIR/hotes\"' -o GlobalKnownHostsFile=/dev/null"
    [ -d "$GIT_NU" ] || git init -q --bare "$GIT_NU" || echouer "création de depot.git impossible."
    sortie="$(git -C "$GIT_NU" -c http.followRedirects=false -c http.sslVerify=true fetch -q --no-tags "$DEPOT" "+refs/heads/$BRANCHE:refs/heads/recu" 2>&1)" \
        || echouer "$cause. Rien n'a changé. Détail : $sortie"
}

# Extrait server/ et web/ de la version $1 à plat dans nouveau/, sans .git. Les
# fichiers sont lus un par un dans git : aucun attribut du dépôt ne s'applique.
assembler() {
    local mode type objet chemin f php
    rm -rf "${NOUVEAU:?}"
    mkdir -p "$NOUVEAU" || echouer "dossier nouveau/ non modifiable."
    git -C "$GIT_NU" ls-tree -r "$1" server web > "$ETAT/arbre" || echouer "version reçue illisible. Rien n'a changé."
    : > "$ETAT/liste.nouvelle"
    while IFS=$' \t' read -r mode type objet chemin; do
        # Ni lien symbolique, ni sous-module, ni nom inhabituel.
        case "$mode $type" in '100644 blob'|'100755 blob') ;; *) echouer "$chemin : lien ou sous-module refusé. Rien n'a changé." ;; esac
        case "$chemin" in *[!A-Za-z0-9._/-]*|*..*) echouer "$chemin : nom de fichier refusé. Rien n'a changé." ;; esac
        f="${chemin#*/}"
        # Jamais livrés : la configuration et le cache, qui appartiennent au NAS.
        case "$f" in config.php|cache/*) continue ;; esac
        [ ! -e "$NOUVEAU/$f" ] || echouer "$f existe dans server/ et dans web/. Rien n'a changé."
        [ ! -L "$APP_DIR/$f" ] && [ ! -L "$(dirname "$APP_DIR/$f")" ] || echouer "$f est un lien symbolique sur le NAS. Rien n'a changé."
        mkdir -p "$(dirname "$NOUVEAU/$f")" && git -C "$GIT_NU" cat-file blob "$objet" > "$NOUVEAU/$f" \
            || echouer "extraction de $f impossible. Rien n'a changé."
        [ "$f" = index.html ] || printf '%s\n' "$f" >> "$ETAT/liste.nouvelle"
    done < "$ETAT/arbre"
    printf 'index.html\n' >> "$ETAT/liste.nouvelle"   # en dernier : il appelle les autres
    for f in api.php index.html; do
        [ -s "$NOUVEAU/$f" ] || echouer "$f manque dans la version reçue. Rien n'a changé."
    done
    php="$(command -v php82 || command -v php)"
    [ -n "$php" ] || return 0
    while IFS= read -r f; do
        case "$f" in *.php) ;; *) continue ;; esac
        "$php" -l "$NOUVEAU/$f" >/dev/null 2>&1 || echouer "erreur de syntaxe PHP dans $f. Rien n'a changé."
    done < "$ETAT/liste.nouvelle"
}

installer() {
    local f
    rm -f "${ETAT:?}/precedente"
    rm -rf "${SAUVE:?}"
    { mkdir -p "$SAUVE" && : > "$ETAT/ajouts" && : > "$ETAT/retraits"; } || echouer "sauvegarde impossible. Rien n'a changé."
    # Fichiers installés autrefois par ce script et disparus du dépôt.
    if [ -f "$ETAT/liste" ]; then
        while IFS= read -r f; do
            [ ! -f "$APP_DIR/$f" ] || printf '%s\n' "$f" >> "$ETAT/retraits"
        done < <(grep -vxFf "$ETAT/liste.nouvelle" "$ETAT/liste")
    fi
    while IFS= read -r f; do
        if [ ! -f "$APP_DIR/$f" ]; then
            printf '%s\n' "$f" >> "$ETAT/ajouts"
            continue
        fi
        mkdir -p "$(dirname "$SAUVE/$f")" && cp "$APP_DIR/$f" "$SAUVE/$f" || echouer "sauvegarde de $f impossible. Rien n'a changé."
    done < <(cat "$ETAT/liste.nouvelle" "$ETAT/retraits")
    sync   # la sauvegarde doit être sur le disque avant le premier remplacement
    # À partir d'ici, une coupure sera réparée au prochain lancement.
    noter en-cours "$1" && mv -f "$ETAT/liste.nouvelle" "$ETAT/liste" || echouer "dossier etat/ non modifiable. Rien n'a changé."
    while IFS= read -r f; do
        if ! mkdir -p "$(dirname "$APP_DIR/$f")" || ! poser "$NOUVEAU/$f" "$APP_DIR/$f"; then
            dire "Copie de $f impossible."
            return 1
        fi
    done < "$ETAT/liste"
    while IFS= read -r f; do
        rm -f "${APP_DIR:?}/${f:?}" || return 1
    done < "$ETAT/retraits"
}

# ---------------------------------------------------------------------------

[ "$(id -u)" -ne 0 ] || { echo "ÉCHEC : ne lancez pas ce script en root ; choisissez votre compte dans la tâche." >&2; exit 1; }
[ -w "$ICI" ] || { echo "ÉCHEC : ce compte ne peut pas écrire dans $ICI." >&2; exit 1; }
# Tout ce qui est sous web/ peut être servi par Web Station : la clé n'y a pas sa place.
WEB="$(cd "$(dirname "$APP_DIR")" 2>/dev/null && pwd -P)" || { echo "ÉCHEC : $APP_DIR introuvable." >&2; exit 1; }
case "$ICI/" in
    "$WEB"/*|/volume*/web/*) echo "ÉCHEC : placez ce script hors du dossier web." >&2; exit 1 ;;
esac
[ -d "$APP_DIR" ] && [ ! -L "$APP_DIR" ] || echouer "$APP_DIR introuvable, ou c'est un lien symbolique."
[ -f "$APP_DIR/config.php" ] || echouer "$APP_DIR/config.php absent : faites d'abord l'installation du guide."
[ -w "$APP_DIR" ] || echouer "ce compte ne peut pas écrire dans $APP_DIR."
case "${1:-}" in ''|--retour|--reessayer) ;; *) echouer "option inconnue : $1" ;; esac

DEMARRAGE="$(cat /proc/sys/kernel/random/boot_id 2>/dev/null || echo inconnu)"
if ! mkdir "$VERROU" 2>/dev/null; then
    pid=; demarrage=
    read -r pid demarrage 2>/dev/null < "$VERROU/pid"
    # Un verrou posé avant le dernier démarrage du NAS ne vaut plus rien.
    if [ -n "$pid" ] && [ "$demarrage" != "$DEMARRAGE" ]; then
        :
    elif [ -z "$pid" ] || kill -0 "$pid" 2>/dev/null; then
        echouer "une mise à jour est déjà en cours. Si ce n'est pas le cas, supprimez le dossier « verrou »."
    fi
fi
echo "$$ $DEMARRAGE" > "$VERROU/pid"
trap 'rm -rf "${VERROU:?}" "${NOUVEAU:?}"' EXIT
trap 'exit 1' HUP INT TERM
mkdir -p "$ETAT" || echouer "dossier etat/ non modifiable."

if [ -f "$ETAT/en-cours" ]; then
    dire "La mise à jour précédente a été interrompue : remise en état."
    restaurer || echouer "remise en état incomplète. Copie des fichiers : $SAUVE. Si elle est perdue, supprimez etat/en-cours et relancez."
fi

if [ "${1:-}" = --retour ]; then
    [ -s "$ETAT/precedente" ] || echouer "aucune version précédente à remettre."
    sauvegarde_complete || echouer "la sauvegarde est incomplète, retour impossible. Rien n'a changé."
    noter ecartee "$(lire_etat installee)" && noter en-cours "$(lire_etat precedente)" || echouer "dossier etat/ non modifiable. Rien n'a changé."
    restaurer || echouer "retour incomplet. Copie des fichiers : $SAUVE"
    dire "Version précédente remise en place. La version écartée ne reviendra pas tant que $BRANCHE ne change pas."
    exit 0
fi

command -v git >/dev/null || echouer "git introuvable : installez le paquet « Git Server » dans le Centre de paquets."
case "$DEPOT" in
    https://*@*) echouer "DEPOT ne doit contenir ni identifiant ni jeton." ;;
    https://*|ssh://*|git@*:*) ;;
    *) echouer "DEPOT doit commencer par https://, ssh:// ou git@." ;;
esac
! avec_cle || preparer_cle
telecharger
version="$(git -C "$GIT_NU" rev-parse --verify 'refs/heads/recu^{commit}')" || echouer "version reçue illisible."
installee="$(lire_etat installee)"
installee="${installee:-inconnue}"
if [ "$version" = "$installee" ]; then
    dire "Déjà à jour (${version:0:7})."
    exit 0
fi
if [ "${1:-}" != --reessayer ] && [ "$version" = "$(lire_etat ecartee)" ]; then
    dire "La version ${version:0:7} a été écartée (panne ou --retour) : rien à faire. Pour la retenter : --reessayer."
    exit 0
fi
# Une branche réécrite n'est jamais installée sans une décision humaine.
if [ "$installee" != inconnue ] && ! git -C "$GIT_NU" merge-base --is-ancestor "$installee" "$version" 2>/dev/null; then
    echouer "l'historique de $BRANCHE a été réécrit, ou DEPOT désigne un autre dépôt. Rien n'a changé. Si c'est voulu, supprimez etat/installee et relancez."
fi

assembler "$version"
if installer "$installee" && verifier; then
    sync
    # « en-cours » part en dernier : une coupure avant cela ramène à l'ancienne version.
    noter precedente "$installee" && noter installee "$version" && rm -f "${ETAT:?}/en-cours" \
        || echouer "installation faite mais non notée ; relancez la tâche."
    rm -f "${ETAT:?}/ecartee"
    dire "Mise à jour installée : ${version:0:7}. Sur la TV, fermez puis rouvrez Photos."
    exit 0
fi
# Écartée, pour que la tâche planifiée ne la retente pas chaque nuit.
noter ecartee "$version"
if restaurer; then
    echouer "la version ${version:0:7} n'a pas fonctionné. L'ancienne version a été remise en place. Une fois la cause corrigée : --reessayer, ou une nouvelle version."
fi
echouer "la version ${version:0:7} n'a pas fonctionné et le retour est incomplet. Copie des fichiers : $SAUVE"
