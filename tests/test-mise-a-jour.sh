#!/usr/bin/env bash
# Test de tools/mettre-a-jour-nas.sh, sans NAS ni GitHub : un vrai serveur SSH local
# tient lieu de GitHub et le serveur intégré de PHP tient lieu de Web Station.
# Un serveur HTTPS local tient lieu du dépôt public, lu sans clé.
# Prérequis : git, php, curl, openssl, python3, openssh-client, openssh-server. À lancer sans root.
set -euo pipefail
cd "$(dirname "$0")/.."
RACINE="$PWD"
[ "$(id -u)" -ne 0 ] || { echo "Lancez ce test sans root."; exit 1; }
T="$(mktemp -d)"
PIDS=()
trap 'kill "${PIDS[@]}" 2>/dev/null || true; rm -rf "${T:?}"' EXIT
SSHP="${SSHP:-22022}"; WEBP="${WEBP:-18088}"; HTTPSP="${HTTPSP:-18443}"
export GIT_CONFIG_GLOBAL="$T/gitconfig"
printf '[user]\n name=t\n email=t@example.org\n[init]\n defaultBranch=main\n[safe]\n directory=*\n' > "$GIT_CONFIG_GLOBAL"

APP="$T/web/photos-tv"; MAJ="$T/mise a jour"; SRC="$T/src"
mkdir -p "$APP/cache" "$MAJ" "$SRC" "$T/photo"
cp -R server web "$SRC/"
rm -f "$SRC/server/config.php"
git -C "$SRC" init -q; git -C "$SRC" add -A -f; git -C "$SRC" commit -qm v1
cp tools/mettre-a-jour-nas.sh "$MAJ/"

# « NAS » : installation existante, avec sa configuration et son cache.
RACINE="$RACINE" bash -c 'cp "$RACINE"/server/api.php "$RACINE"/web/* "$0/"' "$APP"
echo "<?php return ['photos_dir' => '$T/photo', 'pin_hash' => 'secret-du-nas'];" > "$APP/config.php"
echo miniature > "$APP/cache/x.jpg"
echo '// ancienne' >> "$APP/app.js"
CONF="$(sha256sum "$APP/config.php")"

ssh-keygen -q -t ed25519 -N '' -f "$T/hote"
: > "$T/autorisees"
"$(command -v sshd || echo /usr/sbin/sshd)" -D -e -f /dev/null -h "$T/hote" -o Port="$SSHP" -o ListenAddress=127.0.0.1 \
    -o AuthorizedKeysFile="$T/autorisees" -o StrictModes=no -o UsePAM=no -o PidFile=none 2> "$T/sshd.log" & PIDS+=($!)
php -S "127.0.0.1:$WEBP" -t "$APP" > "$T/php.log" 2>&1 & PIDS+=($!)
sleep 1

export APP_DIR="$APP" APP_URL="http://127.0.0.1:$WEBP" ATTENTE=0
export DEPOT="ssh://$(id -un)@127.0.0.1:$SSHP$SRC"
HOTE_CONNU="[127.0.0.1]:$SSHP $(cut -d' ' -f1,2 "$T/hote.pub")"; export HOTE_CONNU
export GIT_CONFIG_COUNT=0

n=0
# essai NOM CODE TEXTE [options] : lance le script, vérifie son code et son message.
essai() {
    local nom="$1" code="$2" texte="$3" sortie rc=0; shift 3
    sortie="$(bash "$MAJ/mettre-a-jour-nas.sh" "$@" 2>&1)" || rc=$?
    [ "$rc" = "$code" ] && grep -qF -- "$texte" <<< "$sortie" || { echo "ÉCHEC $nom (code $rc) : $sortie"; exit 1; }
    ok "$nom"
}
ok() { n=$((n + 1)); echo "ok $n - $1"; }
exige() { local nom="$1"; shift; "$@" || { echo "ÉCHEC $nom"; exit 1; }; ok "$nom"; }
publier() { git -C "$SRC" add -A -f; git -C "$SRC" commit -qm "$1"; }
identique() { cmp -s "$SRC/$1" "$APP/$2"; }
contient() { grep -qF "$1" "$APP/$2"; }
sans() { ! grep -qF "$1" "$APP/$2"; }
absent() { [ ! -e "$1" ]; }

essai "premier lancement : crée la clé" 1 "Clé créée"
exige "clé privée en 600" test "$(stat -c %a "$MAJ/cle/id_ed25519")" = 600
essai "clé pas encore acceptée : rien ne change" 1 "clé refusée"
exige "ancienne interface intacte" contient "// ancienne" app.js
cp "$MAJ/cle-publique.txt" "$T/autorisees"
HOTE_CONNU="[127.0.0.1]:$SSHP ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl" \
    essai "serveur qui n'est pas GitHub : refusé" 1 "GitHub injoignable"
essai "première mise à jour" 0 "Mise à jour installée"
exige "interface remplacée" identique web/app.js app.js
essai "relance sans nouveauté" 0 "Déjà à jour"

# Même résultat que l'installation manuelle, hors cache/.
bash "$RACINE/tools/build-nas-app.sh" > /dev/null
exige "mêmes fichiers que build-nas-app.sh" test -z "$(cd "$RACINE/dist/nas-app" && find . -path ./cache -prune -o -type f -print | while read -r f; do cmp -s "$f" "$APP/$f" || echo "$f"; done)"

echo '// v2' >> "$SRC/web/app.js"; echo '// nouveau' > "$SRC/web/extra.js"; publier v2
essai "version 2, avec un fichier en plus" 0 "Mise à jour installée"
exige "fichier ajouté" identique web/extra.js extra.js
mv "$MAJ/precedent/app.js" "$T/app.js"
essai "sauvegarde abîmée : retour refusé" 1 "Rien n'a changé" --retour
exige "application intacte après ce refus" contient "// v2" app.js
exige "aucune reprise en attente après ce refus" absent "$MAJ/etat/en-cours"
mv "$T/app.js" "$MAJ/precedent/app.js"
essai "retour à la version précédente" 0 "Version précédente remise" --retour
exige "version 1 remise" sans "// v2" app.js
exige "fichier ajouté retiré" absent "$APP/extra.js"
essai "la version écartée ne revient pas" 0 "écartée"
essai "un seul retour possible" 1 "aucune version précédente" --retour

echo '// v3' >> "$SRC/web/app.js"; publier v3
essai "une version plus récente s'installe" 0 "Mise à jour installée"

echo '<?php http_response_code(500);' > "$SRC/server/api.php"; echo '// v4' >> "$SRC/web/app.js"; publier v4
essai "version en panne : retour automatique" 1 "L'ancienne version a été remise"
exige "api.php d'origine" cmp -s "$RACINE/server/api.php" "$APP/api.php"
exige "interface d'origine" sans "// v4" app.js

essai "version en panne : pas retentée" 0 "écartée"
essai "--reessayer la retente" 1 "L'ancienne version a été remise" --reessayer

echo '<?php if (' > "$SRC/server/api.php"; publier v5
essai "erreur de syntaxe : refusée avant copie" 1 "erreur de syntaxe PHP"
cp "$RACINE/server/api.php" "$SRC/server/"; ln -s /etc/passwd "$SRC/web/lien.js"; publier v6
essai "lien symbolique refusé" 1 "lien ou sous-module refusé"
rm "$SRC/web/lien.js"; echo x > "$SRC/web/a b.js"; publier v7
essai "nom inattendu refusé" 1 "nom de fichier refusé"
rm "$SRC/web/a b.js"; echo x > "$SRC/web/config.php"; mkdir "$SRC/web/cache"; echo x > "$SRC/web/cache/x.jpg"; echo '// v8' >> "$SRC/web/app.js"; publier v8

# Coupure brutale une fois les fichiers remplacés, pendant le contrôle.
ATTENTE=30 setsid bash "$MAJ/mettre-a-jour-nas.sh" > /dev/null 2>&1 & coupe=$!
for _ in $(seq 100); do contient "// v8" app.js && [ -f "$MAJ/etat/en-cours" ] && break; sleep 0.1; done
essai "second lancement simultané refusé" 1 "déjà en cours"
kill -9 -- "-$coupe"; wait "$coupe" 2>/dev/null || true
exige "coupure : nouvelle version en place, non validée" contient "// v8" app.js
SAIN="$DEPOT"; DEPOT="$DEPOT-absent"
essai "reprise après coupure, GitHub absent" 1 "remise en état"
exige "ancienne version remise après la coupure" sans "// v8" app.js
DEPOT="$SAIN"
essai "puis installation normale" 0 "Mise à jour installée"

# Coupure pendant la copie elle-même : un faux « mv » tue le script au 1er, 2e…
# remplacement dans photos-tv. La version ajoute un fichier et en retire un.
rm "$SRC/web/extra.js"; mkdir "$SRC/web/sous"; echo '// ajout' > "$SRC/web/ajout.js"; echo '// ajout' > "$SRC/web/sous/a.js"
echo '// v8b' >> "$SRC/web/app.js"; publier v8b
empreintes() { (cd "$APP" && find . -type f | sort | xargs sha256sum); }
AVANT="$(empreintes)"
mkdir "$T/bin"
cat > "$T/bin/mv" <<'FAUX'
#!/bin/bash
case "${*: -1}" in "$APP_DIR"/*) echo x >> "$COMPTE"; [ "$(wc -l < "$COMPTE")" -lt "$COUPE" ] || kill -9 "$PPID" ;; esac
exec /bin/mv "$@"
FAUX
# Dernier point : coupure pendant le contrôle, une fois tout copié.
printf '#!/bin/bash\nkill -9 "$PPID"\n' > "$T/bin/sleep"
chmod +x "$T/bin/mv" "$T/bin/sleep"
points=0
for COUPE in $(seq 20); do
    : > "$T/compte"
    rc=0; COMPTE="$T/compte" COUPE="$COUPE" PATH="$T/bin:$PATH" bash "$MAJ/mettre-a-jour-nas.sh" > /dev/null 2>&1 || rc=$?
    [ "$rc" = 137 ] || { echo "ÉCHEC : pas de coupure au point $COUPE (code $rc)"; exit 1; }
    points="$COUPE"
    fin="$(wc -l < "$T/compte")"
    DEPOT="$SAIN-absent" bash "$MAJ/mettre-a-jour-nas.sh" > /dev/null 2>&1 || true
    [ "$(empreintes)" = "$AVANT" ] || { echo "ÉCHEC : état différent après une coupure au remplacement $COUPE"; diff <(echo "$AVANT") <(empreintes); exit 1; }
    [ "$fin" -ge "$COUPE" ] || break
done
exige "coupure à chacun des remplacements ($points points) : état exact remis" test "$points" -gt 5
essai "puis version avec ajout et retrait" 0 "Mise à jour installée"
exige "fichier retiré du dépôt : retiré" absent "$APP/extra.js"
essai "retour après un retrait" 0 "Version précédente remise" --retour
exige "retour après un retrait : état exact" test "$(empreintes)" = "$AVANT"
essai "retenter une version écartée par --retour" 0 "Mise à jour installée" --reessayer

mkdir "$MAJ/verrou"; echo "$$ avant-redemarrage" > "$MAJ/verrou/pid"
essai "verrou d'avant un redémarrage ignoré" 0 "Déjà à jour"

chmod 555 "$APP"
echo '// v9' >> "$SRC/web/app.js"; publier v9
essai "dossier non modifiable" 1 "ne peut pas écrire"
chmod 755 "$APP"
git -C "$SRC" checkout -q --orphan autre; git -C "$SRC" commit -qm reecrit; git -C "$SRC" branch -qM main
essai "historique réécrit : refusé" 1 "réécrit"
# Dépôt public lu en HTTPS, sans clé, depuis une installation neuve du script.
MAJ2="$T/mise a jour publique"; mkdir "$MAJ2"; cp tools/mettre-a-jour-nas.sh "$MAJ2/"
git clone -q --bare "$SRC" "$T/public.git"; git -C "$T/public.git" update-server-info
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=127.0.0.1 -addext subjectAltName=IP:127.0.0.1,DNS:localhost \
    -keyout "$T/tls.key" -out "$T/tls.crt" 2> /dev/null
python3 - "$T" "$HTTPSP" "$WEBP" 2> "$T/https.log" <<'PY' & PIDS+=($!)
import functools, http.server, ssl, sys, urllib.request
racine, port = sys.argv[1], int(sys.argv[2])
class Depot(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if '.git/' not in self.path:   # Web Station en HTTPS, devant la même application
            demande = urllib.request.Request(f'http://127.0.0.1:{sys.argv[3]}{self.path}', headers={'Host': self.headers['Host']})
            corps = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(demande).read()
            self.send_response(200); self.send_header('Content-Length', str(len(corps))); self.end_headers(); self.wfile.write(corps); return
        if self.path.startswith('/deplace.git/'):
            self.send_response(302); self.send_header('Location', self.path.replace('deplace', 'public'))
            self.send_header('Content-Length', '0'); self.end_headers(); return
        # Un dépôt privé ou absent : GitHub demande un mot de passe.
        if not self.path.startswith('/public.git/'):
            self.send_response(401); self.send_header('WWW-Authenticate', 'Basic realm="x"')
            self.send_header('Content-Length', '0'); self.end_headers(); return
        super().do_GET()
s = http.server.ThreadingHTTPServer(('127.0.0.1', port), functools.partial(Depot, directory=racine))
c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(f'{racine}/tls.crt', f'{racine}/tls.key')
s.socket = c.wrap_socket(s.socket, server_side=True); s.serve_forever()
PY
sleep 1
MAJ="$MAJ2"; export DEPOT="https://127.0.0.1:$HTTPSP/public.git"
AVANT="$(empreintes)"
essai "HTTPS, certificat inconnu : refusé" 1 "Rien n'a changé"
export GIT_SSL_CAINFO="$T/tls.crt"
DEPOT="https://127.0.0.1:$HTTPSP/prive.git" essai "HTTPS, dépôt qui demande un mot de passe : refus sans attente" 1 "Rien n'a changé"
DEPOT="https://127.0.0.1:$HTTPSP/deplace.git" essai "HTTPS, redirection : non suivie" 1 "Rien n'a changé"
DEPOT="http://127.0.0.1:$HTTPSP/public.git" essai "adresse http:// : refusée" 1 "DEPOT doit commencer par"
DEPOT="$T/public.git" essai "dossier local : refusé" 1 "DEPOT doit commencer par"
DEPOT="https://nom:jeton@localhost:$HTTPSP/public.git" essai "identifiant dans l'adresse : refusé" 1 "ni identifiant ni jeton"
GIT_SSL_NO_VERIFY=1 GIT_SSL_CAINFO=/dev/null essai "HTTPS, vérification du certificat impossible à couper" 1 "Rien n'a changé"
exige "application intacte après ces refus" test "$(empreintes)" = "$AVANT"
essai "HTTPS : mise à jour sans clé" 0 "Mise à jour installée"
exige "HTTPS : version publique en place" identique web/app.js app.js
exige "HTTPS : aucune clé créée" test -z "$(find "$MAJ2" -name 'id_ed25519*' -o -name 'cle-publique.txt')"
essai "HTTPS : relance sans nouveauté" 0 "Déjà à jour"
echo '// v10' >> "$SRC/web/app.js"; publier v10; git -C "$SRC" push -q "$T/public.git" main; git -C "$T/public.git" update-server-info
APP_URL="https://localhost:$HTTPSP" essai "application contrôlée en HTTPS, certificat inconnu : retour automatique" 1 "L'ancienne version a été remise"
APP_URL="https://localhost:$HTTPSP" CURL_CA_BUNDLE="$T/tls.crt" essai "application contrôlée en HTTPS : mise à jour" 0 "Mise à jour installée" --reessayer
exige "HTTPS : version 10 en place" contient "// v10" app.js
git -C "$SRC" checkout -q --orphan prive; git -C "$SRC" commit -qm prive; git clone -q --bare -b prive "$SRC" "$T/autre.git"
git -C "$T/autre.git" branch -qM prive main; git -C "$T/autre.git" update-server-info; mv "$T/public.git" "$T/ancien.git"; mv "$T/autre.git" "$T/public.git"
essai "passage à un dépôt sans histoire commune : refusé" 1 "DEPOT désigne un autre dépôt"
mkdir "$T/web/maj"; cp tools/mettre-a-jour-nas.sh "$T/web/maj/"
if bash "$T/web/maj/mettre-a-jour-nas.sh" > /dev/null 2>&1; then echo "ÉCHEC : accepté sous web/"; exit 1; fi
exige "refusé sous web/, sans rien y écrire" test "$(ls "$T/web/maj")" = mettre-a-jour-nas.sh
exige "config.php jamais touché" test "$(sha256sum "$APP/config.php")" = "$CONF"
exige "cache jamais touché" test "$(cat "$APP/cache/x.jpg")" = miniature
exige "aucun fichier temporaire oublié" test -z "$(find "$APP" -name '.maj-*')"
echo "Tout est bon : $n vérifications."
