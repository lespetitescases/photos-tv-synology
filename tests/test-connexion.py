#!/usr/bin/env python3
"""Test automatique du code PIN et de l'adresse d'ouverture : longueur, attentes, compteur commun, adresses
acceptées en HTTP et en HTTPS, demandes venues d'un autre site, demandes mal formées.

Usage : python3 tests/test-connexion.py [groupe…]   (requiert PHP avec GD, exif et curl, Pillow et gcc)
Le HTTPS et l'horloge sont simulés hors de l'application, comme dans test-personnel.py.
"""
import concurrent.futures
import hashlib
import hmac
import http.client
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('base', os.path.join(HERE, 'test-api.py'))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
check = base.check

PIN, FAUX = '246813', '135792'
GARDE = b'<?php exit; ?>\n'
JOUR = 86400
LOCAL = 'nas' + '.local'


class App(base.Server):
    def __init__(self, tmp, name, settings=''):
        photos = os.path.join(tmp, name + '-photos')
        os.mkdir(photos)
        base.make_photo(os.path.join(photos, 'a.jpg'), size=(40, 30))
        prepend, self.clock = os.path.join(tmp, name + '-https.php'), os.path.join(tmp, name + '-horloge')
        with open(prepend, 'w') as f:
            f.write("<?php if (($_SERVER['HTTP_X_ESSAI_TLS'] ?? '') === '1') { $_SERVER['HTTPS'] = 'on'; }")
        self.now(0)
        super().__init__(tmp, name, photos, workers=8, settings=settings,
                         env={'LD_PRELOAD': os.path.join(tmp, 'horloge.so'), 'HORLOGE': self.clock},
                         php_options=('-d', f'auto_prepend_file={prepend}', '-d', 'display_errors=1', '-d', 'error_reporting=-1'))
        self.attempts = os.path.join(self.cache, 'login_attempts.php')

    def now(self, seconds):
        """Horloge de PHP, en secondes depuis le début du test."""
        self.offset = seconds
        with open(self.clock + '.tmp', 'w') as f:
            f.write(str(seconds))
        os.replace(self.clock + '.tmp', self.clock)

    def later(self, seconds):
        self.now(self.offset + seconds)

    def forget(self):
        if os.path.exists(self.attempts):
            os.remove(self.attempts)

    def ask(self, action='login', body=None, host=None, tls=False, source='127.0.0.1', headers=None):
        """(code, réponse, cookies, texte brut)"""
        address, port = self.base.split(':')
        link = http.client.HTTPConnection(address, int(port), timeout=30, source_address=(source, 0))
        sent = {'Host': self.base if host is None else host, **({'X-Essai-TLS': '1'} if tls else {}), **(headers or {})}
        link.request('GET' if body is None else 'POST', f'/api.php?action={action}', body, sent)
        answer = link.getresponse()
        text = answer.read().decode()
        try:
            data = json.loads(text)
        except ValueError:
            data = {}
        return answer.status, data, answer.headers.get_all('Set-Cookie') or [], text

    def pin(self, pin, **more):
        return self.ask(body=json.dumps({'pin': pin}), **more)

    def series(self, **more):
        """Cinq codes faux, puis l'attente annoncée au sixième essai."""
        codes = [self.pin(FAUX, **more)[0] for _ in range(5)]
        status, data, _, _ = self.pin(FAUX, **more)
        return codes == [401] * 5 and status == 429 and data.get('retry_after')


def near(value, expected):
    """Quelques secondes ont pu passer entre deux demandes."""
    return expected if isinstance(value, int) and expected - 6 <= value <= expected else value


def waits(app):
    for expected in (60, 300, 900, 3600, 3600):
        check(f'5 codes faux : attente de {expected} s', near(app.series(), expected), expected)
        status, data, cookies, _ = app.pin(PIN)
        check(f'attente de {expected} s : même le bon code attend', (status, cookies), (429, []))
        app.later(expected - 15)
        check(f'attente de {expected} s : pas finie avant', app.pin(PIN)[0], 429)
        app.later(16)
    check('après l’attente : bon code accepté', app.pin(PIN)[0], 200)
    check('bon code : retour à la première attente', near(app.series(), 60), 60)
    message = app.pin(PIN)[1].get('message', '')
    check('message : temps restant', 'minute' in message or 'seconde' in message, True)

    app.forget()
    app.series()
    app.later(JOUR - 600)
    check('moins de 24 heures : la série suivante attend plus', near(app.series(), 300), 300)
    app.later(JOUR + 1)
    check('24 heures sans erreur : retour à la première attente', near(app.series(), 60), 60)

    app.forget()
    for _ in range(4):
        app.pin(FAUX)
    app.pin(PIN)
    check('bon code au cinquième essai : compteur remis à zéro', [app.pin(FAUX)[0] for _ in range(4)] + [app.pin(PIN)[0]], [401] * 4 + [200])


def shared(app):
    app.forget()
    codes = [app.pin(FAUX, source=f'127.0.0.{n}')[0] for n in range(2, 8)]
    check('compteur commun à toutes les adresses', codes, [401] * 5 + [429])
    check('taille de la liste des essais bornée', os.path.getsize(app.attempts) < 200, True)
    app.forget()
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        codes = sorted(pool.map(lambda _: app.pin(FAUX)[0], range(12)))
    check('essais simultanés : cinq vérifiés, pas un de plus', codes, [401] * 5 + [429] * 7)
    check('appareil déjà connecté : pas touché par l’attente', json.loads(app.get(action='status'))['authenticated'], True)


def php_hash(pin):
    return subprocess.run(['php', '-r', 'echo password_hash($argv[1], PASSWORD_BCRYPT, ["cost" => 4]);', pin], capture_output=True, text=True, check=True).stdout


def length(app):
    """6 à 10 chiffres. Un code plus court est refusé sans dire s'il est juste, et sans compter comme un essai."""
    config = os.path.join(os.path.dirname(app.cache), 'config.php')
    with open(config) as f:
        original = f.read()

    def install(pin):
        known = php_hash(pin)
        with open(config, 'w') as f:
            f.write(re.sub(r"'pin_hash' => '[^']+'", lambda _: f"'pin_hash' => '{known}'", original))
        app.forget()
        return known

    for pin in ('1357', '24681'):
        known = install(pin)
        right, wrong = app.pin(pin), app.pin('9' * len(pin))
        message = right[1].get('message', '')
        check(f'code de {len(pin)} chiffres, même juste : refusé', (400 <= right[0] < 500, right[2]), (True, []))
        check(f'code de {len(pin)} chiffres : message et renvoi au guide', ('Le code PIN doit avoir au moins 6 chiffres.' in message, 'guide' in message), (True, True))
        check(f'code de {len(pin)} chiffres : même réponse, juste ou faux', wrong, right)
        check(f'code de {len(pin)} chiffres : jamais compté', ([app.pin(pin)[0] for _ in range(7)], near(app.series(), 60)), ([right[0]] * 7, 60))
        # Appareil connecté avant la mise à jour : son cookie, signé avec l'empreinte, reste bon.
        until = str(int(time.time()) + 86400)
        secret = hashlib.sha256(f'photos-tv|{known}'.encode()).hexdigest()
        value = until + '.' + hmac.new(secret.encode(), until.encode(), 'sha256').hexdigest()
        name = re.search(r"COOKIE_NAME = '([^']+)'", open(os.path.join(base.ROOT, 'server', 'api.php')).read()).group(1)
        check(f'code de {len(pin)} chiffres : appareil déjà connecté conservé', app.ask('status', headers={'Cookie': f'{name}={value}'})[1].get('authenticated'), True)

    install(PIN)
    for _ in range(4):
        app.pin(FAUX)
    for short in ('1', '12345', '24681'):
        app.pin(short)
    check('codes courts entre des codes faux : compteur inchangé', (app.pin(FAUX)[0], app.pin(FAUX)[0]), (401, 429))
    app.forget()
    for _ in range(4):
        app.pin(FAUX)
    app.pin('24681')
    check('code court : ne remet pas le compteur à zéro', (app.pin(FAUX)[0], app.pin(FAUX)[0]), (401, 429))
    for pin in ('246813', '2468135790'):
        install(pin)
        check(f'code de {len(pin)} chiffres accepté', app.pin(pin)[0], 200)
    status, _, sent, _ = app.pin('24681357901')
    check('code de 11 chiffres refusé', (status != 200, sent), (True, []))
    install('1234')
    for pin in ('1234', PIN):
        check(f'empreinte d’exemple, code {pin} : message actuel', app.pin(pin)[1].get('error'), 'pin_not_configured')
    with open(config, 'w') as f:
        f.write(original)
    app.forget()


def hash_tools(tmp):
    """Les deux façons de créer l'empreinte : l'outil, et la commande du guide à lancer sur le NAS."""
    with open(os.path.join(base.ROOT, 'docs', 'INSTALLATION.md')) as f:
        command = next((line.strip() for line in f if 'read -rs PIN' in line), 'false')
    path = os.path.join(tmp, 'php82')
    if not os.path.exists(path):
        os.symlink(shutil.which('php'), path)
    environment = {**os.environ, 'PATH': tmp + os.pathsep + os.environ['PATH']}
    tool = lambda pin: subprocess.run(['php', os.path.join(base.ROOT, 'tools', 'make-pin-hash.php'), pin], capture_output=True, text=True)
    guide = lambda pin: subprocess.run(['bash', '-c', command], input=pin + '\n', env=environment, capture_output=True, text=True)
    for label, run in (('outil', tool), ('commande du guide', guide)):
        for pin in ('246813', '2468135790'):
            found = re.search(r'\$2y\$[^\s\']+', run(pin).stdout)
            good = found and subprocess.run(['php', '-r', 'exit(password_verify($argv[1], $argv[2]) ? 0 : 1);', pin, found.group(0)]).returncode == 0
            check(f'{label} : {len(pin)} chiffres, empreinte juste', bool(good), True)
        for pin in ('', '1234', '24681', '24681357901', '24681a', '2468 13', '-24681'):
            answer = run(pin)
            check(f'{label} : {pin!r} refusé, avec un message', ('$2y$' in answer.stdout, (answer.stdout + answer.stderr).strip() != ''), (False, True))


def clock(app):
    app.forget()
    app.now(30 * JOUR)
    for _ in range(3):
        app.series()
        app.later(3601)
    app.series()
    app.now(0)
    status, data, _, _ = app.pin(PIN)
    check('horloge reculée : attente annoncée d’une heure au plus', status == 200 or data.get('retry_after', 0) <= 3600, True)
    app.later(3601)
    check('horloge reculée : débloqué après une heure au plus', app.pin(PIN)[0], 200)


def old_file(app):
    until = 4102444800
    for label, content in (('ancienne version', GARDE + json.dumps({'127.0.0.1': {'count': 4, 'until': until}}).encode()),
                           ('illisible', GARDE + b'{"count":'), ('vide', b''), ('valeurs inattendues', GARDE + b'{"count":"x","series":[],"until":null,"last":-5}')):
        with open(app.attempts, 'wb') as f:
            f.write(content)
        check(f'fichier d’essais, {label} : bon code accepté', app.pin(PIN)[0], 200)
        with open(app.attempts, 'wb') as f:
            f.write(content)
        check(f'fichier d’essais, {label} : la limite marche', near(app.series(), 60), 60)
    app.forget()
    app.pin(FAUX)
    check('fichier d’essais illisible par le navigateur', app.opener.open(f'http://{app.base}/cache/login_attempts.php').read(), b'')
    app.forget()


def hosts(app, listed):
    port = app.base.split(':')[1]
    private = '.'.join(map(str, (10, 0, 0, 5)))
    for host in (f'127.0.0.1:{port}', private, f'{private}:8088', '[::1]:8088', '[::1]', 'localhost:8088', 'NAS:8088', 'mon_nas-2', LOCAL + ':8088', LOCAL.upper() + '.'):
        check(f'HTTP, adresse acceptée : {host}', (app.ask('status', host=host)[0], app.pin(PIN, host=host)[0]), (200, 200))
    refused = ('photos.exemple.org', 'nom.synology.me:8088', '127.0.0.1.exemple.org', 'localhost.exemple.org', f'x.{LOCAL}', LOCAL + '.exemple.org',
               'exemple.org:127', 'exemple.org#' + LOCAL, 'a' + '@127.0.0.1', '127.0.0.1:80:80', '.')
    for host in refused:
        answers = [app.ask('status', host=host), app.pin(PIN, host=host), app.ask('list', host=host)]
        check(f'HTTP, adresse refusée : {host}', [(a[0], a[1].get('error'), a[2]) for a in answers], [(403, 'host_refused', [])] * 3)
    for host in ('photos.exemple.org', 'nom.synology.me:8443'):
        check(f'HTTPS, adresse acceptée : {host}', (app.ask('status', host=host, tls=True)[0], app.pin(PIN, host=host, tls=True)[0]), (200, 200))
    check('allowed_hosts : nom ajouté accepté', [listed.pin(PIN, host=h)[0] for h in ('photos.exemple.org', 'PHOTOS.exemple.org:8088')], [200, 200])
    check('allowed_hosts : les autres toujours refusés', [listed.ask('status', host=h)[0] for h in ('autre.exemple.org', 'x.photos.exemple.org', 'photos.exemple.org.exemple.com')], [403] * 3)


def origins(app):
    here = app.base
    origin = lambda value, **more: app.pin(PIN, headers={'Origin': value}, **more)
    check('origine : l’application elle-même', origin(f'http://{here}')[0], 200)
    check('origine : l’application en HTTPS', origin('https://nom.synology.me:8443', host='nom.synology.me:8443', tls=True)[0], 200)
    for value in ('http://photos.exemple.org', 'null', '', f'https://{here}', 'http://127.0.0.1:1', f'http://{here}.exemple.org'):
        status, data, cookies, _ = origin(value)
        check(f'origine étrangère refusée : {value!r}', (status, data.get('error'), cookies), (403, 'origin_refused', []))
    app.forget()
    for _ in range(6):
        app.pin(FAUX, headers={'Origin': 'http://photos.exemple.org'})
    check('origine étrangère : ne peut pas bloquer la saisie', app.pin(PIN)[0], 200)


def cookies(app):
    for tls in (False, True):
        cookie = app.pin(PIN, tls=tls)[2]
        flags = {part.strip().lower() for part in cookie[0].split(';')[1:]} if len(cookie) == 1 else set()
        check(f'cookie, {"HTTPS" if tls else "HTTP"} : Secure, HttpOnly, SameSite', ('secure' in flags, 'httponly' in flags, 'samesite=lax' in flags), (tls, True, True))


def malformed(app):
    app.forget()
    form = {'Content-Type': 'application/x-www-form-urlencoded'}
    bodies = [('tableau', '{"pin": ["246813"]}', {}), ('objet', '{"pin": {"a": 1}}', {}), ('nombre', '{"pin": 246813}', {}), ('vide', '{"pin": ""}', {}), ('absent', '{}', {}),
              ('null', '{"pin": null}', {}), ('très long', json.dumps({'pin': '1' * 100000}), {}), ('pas du JSON', '{"pin', {}), ('aucun corps', '', {}),
              ('formulaire, tableau', 'pin[]=246813', form)]
    for label, body, headers in bodies:
        status, data, cookie, text = app.ask(body=body, headers=headers)
        leaks = [s for s in ('Warning', 'Notice', 'Fatal', 'Deprecated', '.php', app.cache) if s in text]
        check(f'demande mal formée, {label}', (status, data.get('error'), cookie, leaks), (400, 'bad_request', [], []))
    check('demandes mal formées : aucun essai compté', app.pin(PIN)[0], 200)
    status, data, _, _ = app.ask('status')
    check('sans code PIN : nom et version seulement', (status, sorted(data)), (200, ['app', 'authenticated', 'version']))


GROUPS = {'longueur': length, 'attentes': waits, 'commun': shared, 'fichier': old_file, 'adresses': hosts,
          'origines': origins, 'cookies': cookies, 'formes': malformed, 'horloge': clock}


def run(tmp, name):
    """Un groupe de tests, avec sa propre application : plusieurs à la fois."""
    apps = []
    try:
        apps.append(App(tmp, name))
        if name == 'adresses':
            apps.append(App(tmp, 'noms', "'allowed_hosts' => ['photos.exemple.org']"))
        GROUPS[name](*apps)
    except Exception as error:  # un groupe interrompu est un échec, pas un arrêt des autres
        check(f'{name} : test mené au bout', repr(error), 'oui')
    finally:
        for app in apps:
            app.process.terminate()


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-test-')
    try:
        subprocess.run(['gcc', '-shared', '-fPIC', '-o', os.path.join(tmp, 'horloge.so'), os.path.join(HERE, 'horloge.c')], check=True)
        threads = [threading.Thread(target=run, args=(tmp, name)) for name in sys.argv[1:] or GROUPS]
        [t.start() for t in threads]
        hash_tools(tmp)
        [t.join() for t in threads]
    finally:
        shutil.rmtree(tmp)
    print(f'\n{len(base.failures)} échec(s)' if base.failures else '\nTout est correct.')
    return 1 if base.failures else 0


if __name__ == '__main__':
    sys.exit(main())
