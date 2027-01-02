#!/usr/bin/env python3
"""Test automatique de l'espace personnel : refus sans HTTPS, connexion, limite des essais,
fermeture, effacement, séparation avec l'espace partagé, dossiers et mois.

Usage : python3 tests/test-personnel.py [groupe…]        API (requiert PHP avec GD, exif et curl, Pillow et gcc)
        python3 tests/test-personnel.py --tv [texte]     écran de la TV (requiert en plus Node, Playwright et openssl)
Comptes et photos fictifs, dans un dossier temporaire. Le HTTPS et l'horloge sont simulés hors de
l'application (HTTPS_TEST et horloge.c) : elle ne contient aucun réglage réservé aux tests.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('test_api', os.path.join(HERE, 'test-api.py'))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
check = base.check

# Web Station renseigne HTTPS ; ici, un en-tête que seul le test envoie.
HTTPS_TEST = "<?php if (($_SERVER['HTTP_X_ESSAI_TLS'] ?? '') === '1') { $_SERVER['HTTPS'] = 'on'; }"
ALICE, BRUNO = 'alice.admin', 'bruno'
PASSWORD = 'Mot de "passe" d\'Été & 100 % +\\/é'  # tout ce qui peut mal passer
OTP = '482913'
IDLE, TOTAL = 600, 7200
VIEWS = ('status', 'folders', 'months', 'photos', 'map', 'image')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class App(base.Server):
    """Application reliée à un faux Synology Photos, avec deux comptes personnels."""

    def __init__(self, tmp, name, settings='', explorer=True, php=(), tiles=False):
        self.photos = os.path.join(tmp, name + '-photos')
        private = os.path.join(tmp, name + '-prive')
        os.makedirs(os.path.join(self.photos, 'partage'))
        os.mkdir(private)
        base.make_photo(os.path.join(self.photos, 'partage/commune.jpg'), size=(40, 30))
        self.fake = fake = base.FakeSynology()
        fake.auth_json = False  # comme DSM
        fake.add('partage/commune.jpg', '2021-01-01 10:00:00')
        fake.add_user(ALICE, PASSWORD, admin=True)
        fake.add_user(BRUNO, 'autre secret')
        self.ids = {}
        for path, when, more in (
                ('racine.jpg', '2019-05-01 10:00:00', {}),
                ('Secrets/mer.jpg', '2020-07-02 10:00:00', {'description': 'Plage <b>privée</b>', 'gps': (48.85, 2.29), 'rating': 3, 'tags': ['secret', '<i>mer</i>']}),
                ('Secrets/plage.jpg', '2020-07-03 10:00:00', {}),
                ('Secrets/film.mp4', '2020-07-04 10:00:00', {}),
                ('Secrets/disparue.jpg', '2020-07-05 10:00:00', {'missing': True}),
                ('Secrets/Été/fond.jpg', '2022-08-01 10:00:00', {})):
            self.ids[path] = fake.add_personal(ALICE, path, when, **more)
        self.ids['bruno'] = fake.add_personal(BRUNO, 'Autre compte/a.jpg', '2018-01-01 10:00:00')
        with open(os.path.join(private, 'compte.txt'), 'w') as f:
            f.write('identifiant=lecture\nmot_de_passe=secret\n')
        prepend, self.clock = os.path.join(private, 'https.php'), os.path.join(private, 'horloge')
        self.log = os.path.join(private, 'php.log')
        with open(prepend, 'w') as f:
            f.write(HTTPS_TEST)
        self.now(0)
        if tiles:
            server = base.http.server.ThreadingHTTPServer(('127.0.0.1', 0), base.Tiles)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            settings += f"'map_tiles' => 'http://127.0.0.1:{server.server_port}/{{z}}/{{x}}/{{y}}.png',"
        account = f"'synology_account' => '{private}/compte.txt', " if explorer else ''
        super().__init__(tmp, name, self.photos, workers=8, env={'LD_PRELOAD': os.path.join(tmp, 'horloge.so'), 'HORLOGE': self.clock},
                         php_options=('-d', f'auto_prepend_file={prepend}', '-d', 'log_errors=1', '-d', 'display_errors=1', '-d', f'error_log={self.log}', *php),
                         settings=f"{account}'synology_port' => {fake.server_port}, 'synology_https_port' => 1, {settings}")
        self.initial = set(os.listdir(self.cache))

    def picture(self, path):
        """Numéro et clé d'une image, tels que view=photos les donne."""
        item = next(u['items'][self.ids[path]] for u in self.fake.users.values() if self.ids[path] in u['items'])
        thumb = base.sys.modules['faux_synology'].Handler.thumbnail(self.ids[path], item)
        return {'id': thumb['unit_id'], 'key': thumb['cache_key']}

    def now(self, seconds):
        """Avance l'horloge de PHP, en secondes depuis le début du test."""
        self.offset = seconds
        with open(self.clock + '.tmp', 'w') as f:
            f.write(str(seconds))
        os.replace(self.clock + '.tmp', self.clock)

    def later(self, seconds):
        self.now(self.offset + seconds)

    def stored(self):
        """Fichiers ajoutés au cache depuis le démarrage, avec leur contenu."""
        found = {}
        for name in set(os.listdir(self.cache)) - self.initial:
            try:
                found[name] = open(os.path.join(self.cache, name), 'rb').read()
            except FileNotFoundError:
                pass
        return found

    def traces(self, *more):
        """Ce qui est personnel et se trouve dans le cache ou les journaux de PHP."""
        texts = [ALICE, PASSWORD, OTP, 'jeton-', 'mer.jpg', 'plage', 'Secrets', 'Autre compte', *more]
        forms = {f.encode() for t in texts for f in (t, json.dumps(t)[1:-1], urllib.parse.quote(t), urllib.parse.quote_plus(t))}
        # .session.php : jeton du compte en lecture seule d'« Explorer », gardé depuis la 0.8.0.
        files = {n: c for n, c in self.stored().items() if not n.endswith('.session.php')}
        if os.path.exists(self.log):
            files['php.log'] = open(self.log, 'rb').read()
        found = sorted({f.decode() for n, c in files.items() for f in forms if f in c or f in n.encode()})
        return found + [n for n, c in files.items() if c.startswith(b'\xff\xd8') or b'JFIF' in c]


class Tv:
    """Une TV : ses cookies, et ce qu'elle a reçu."""
    timeout = 30

    def __init__(self, app, pin=True):
        self.app, self.cookies, self.raw = app, {}, {}
        self.seen = []  # tout ce que le serveur a renvoyé
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        if pin:
            self.send('login', body={'pin': '246813'})

    def send(self, action='personal', body=None, https=True, headers=None, **params):
        """(code HTTP, en-têtes, contenu)"""
        request = urllib.request.Request(f'http://{self.app.base}/api.php?' + urllib.parse.urlencode({'action': action, **params}),
                                         None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode())
        if body is not None:
            request.add_header('Content-Type', 'application/json')
            request.add_header('Origin', ('https://' if https else 'http://') + self.app.base)
        if https:
            request.add_header('X-Essai-Tls', '1')
        if self.cookies:
            request.add_header('Cookie', '; '.join(f'{k}={v}' for k, v in self.cookies.items()))
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            answer = self.opener.open(request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            answer = error
        content = answer.read()
        for line in answer.headers.get_all('Set-Cookie') or []:
            name, _, value = line.partition(';')[0].partition('=')
            self.raw[name] = line
            if value in ('', 'deleted') or 'max-age=0' in line.lower():
                self.cookies.pop(name, None)
            else:
                self.cookies[name] = value
        self.seen.append(str(answer.headers).encode() + content)
        return answer.status, answer.headers, content

    def ask(self, view, body=None, **options):
        """(code HTTP, réponse JSON)"""
        code, _, content = self.send(view=view, body=body, **options)
        try:
            return code, json.loads(content)
        except ValueError:
            return code, {'error': f'réponse illisible {content[:120]!r}'}

    def login(self, account=ALICE, password=PASSWORD, otp='', **options):
        return self.ask('login', {'account': account, 'password': password, 'otp': otp}, **options)

    def open(self):
        """Session encore acceptée ? (sans compter comme une action)"""
        return self.ask('status')[1].get('open')

    def reads(self):
        return self.ask('folders')[0] == 200

    def personal_cookie(self):
        return next((name for name in self.cookies if name != 'photos_tv'), None)


def refused(app, name, answer, code):
    """Refusé avec ce code, et sans rien demander à Synology."""
    check(name, (answer[0], app.fake.calls), (code, []))
    app.fake.calls.clear()


def without_https(app):
    tv = Tv(app)
    tv.login()
    check('HTTPS : connexion possible', tv.open(), True)
    app.fake.calls.clear()
    for view in VIEWS:
        refused(app, f'HTTP : {view} refusé, même avec une session ouverte', tv.ask(view, https=False, id=app.ids['racine.jpg'], w=480), 403)
    for view in ('alive', 'close', 'login'):
        refused(app, f'HTTP : {view} refusé', tv.ask(view, {'account': ALICE, 'password': PASSWORD}, https=False), 403)
    for header in ({'X-Forwarded-Proto': 'https'}, {'X-Forwarded-Ssl': 'on'}, {'Forwarded': 'proto=https'}, {'X-Https': 'on'}, {'Https': 'on'}):
        refused(app, f'HTTP : {header} ne suffit pas', tv.login(https=False, headers=header), 403)
    check('HTTP : aucun cookie personnel donné', Tv.personal_cookie(http_only(app)), None)
    code, _, content = tv.send('list', https=False, path='partage')
    check('HTTP : dossiers partagés inchangés', (code, len(json.loads(content).get('photos', []))), (200, 1))
    check('HTTP : Explorer inchangé', tv.send('explore', https=False, view='months')[0], 200)


def http_only(app):
    tv = Tv(app)
    tv.login(https=False)
    return tv


def other_sites(app):
    tv = Tv(app)
    for header in ({'Origin': 'https://ailleurs.example'}, {'Origin': 'null'}, {'Origin': ''}, {'Origin': 'http://' + app.base}, {'Origin': 'https://' + app.base + '.ailleurs.example'},
                   {'Sec-Fetch-Site': 'cross-site', 'Origin': 'https://ailleurs.example'}):
        refused(app, f'autre site : connexion refusée {header}', tv.login(headers=header), 403)
    tv.login()
    app.fake.calls.clear()
    for view in ('close', 'alive'):
        refused(app, f'autre site : {view} refusé', tv.ask(view, {}, headers={'Origin': 'https://ailleurs.example'}), 403)
    refused(app, 'autre site : lecture refusée', tv.ask('folders', headers={'Sec-Fetch-Site': 'cross-site'}), 403)
    check('autre site : la session reste ouverte', tv.open(), True)
    app.fake.calls.clear()
    for view in ('login', 'close', 'alive'):
        refused(app, f'{view} refusé en GET', tv.ask(view, account=BRUNO, password='autre secret'), 405)

    stranger = Tv(app, pin=False)
    for view in VIEWS:
        refused(app, f'sans code PIN : {view} refusé', stranger.ask(view), 401)
    refused(app, 'sans code PIN : connexion refusée', stranger.login(), 401)
    stranger.cookies = {k: v for k, v in tv.cookies.items() if k != 'photos_tv'}
    refused(app, 'sans code PIN : session d’un autre refusée', stranger.ask('folders'), 401)


def login_answers(app):
    fake, tv = app.fake, Tv(app)
    reasons = {}
    for label, code in (('compte refusé', 400), ('compte désactivé', 401), ('connexion non autorisée', 402), ('validation ou clé demandée', 406),
                        ('adresse bloquée', 407), ('mot de passe expiré', 409), ('mot de passe à changer', 410)):
        fake.login_error_for = {ALICE: code}
        status, data = tv.login()
        reasons[label] = data.get('error')
        check(f'{label} : message, sans session', (status < 500 or status == 502, bool(data.get('message')), tv.personal_cookie()), (True, True, None))
        app.later(601)  # hors de la limite des essais
    fake.login_error_for = {}
    fake.users[ALICE]['otp'] = OTP
    status, data = tv.login()
    reasons['code à 6 chiffres demandé'] = data.get('error')
    reasons['code à 6 chiffres refusé'] = tv.login(otp='000000')[1].get('error')
    check('code à 6 chiffres : accepté', (tv.login(otp=OTP)[0], tv.open()), (200, True))
    check('code à 6 chiffres : appareil jamais mémorisé', [c for c in fake.calls if {'enable_device_token', 'device_id', 'device_name'} & set(c[2])], [])
    tv.ask('close', {})
    check('code à 6 chiffres : redemandé à chaque connexion', tv.login()[0] != 200, True)
    app.later(601)
    fake.users[ALICE]['otp'] = None
    for label, change in (('Synology Photos non autorisé', 105), ('espace personnel non activé', 801)):
        fake.personal_error = change
        status, data = tv.login()
        reasons[label] = data.get('error')
        check(f'{label} : message, aucune session laissée ouverte', (bool(data.get('message')), fake.open_sessions(ALICE), tv.personal_cookie()), (True, [], None))
        app.later(601)
    fake.personal_error = 0
    fake.login_delay = 12
    start = time.time()
    status, data = tv.login()
    reasons['trop lent'] = data.get('error')
    check('trop lent : arrêt en 11 secondes, avec un message', (bool(data.get('message')), time.time() - start < 11.5), (True, True))
    fake.login_delay = 0
    check('trop lent : Explorer répond juste après', tv.send('explore', view='months')[0], 200)
    same = {'adresse bloquée', 'mot de passe à changer', 'connexion non autorisée'}  # message commun accepté
    distinct = [r for label, r in reasons.items() if label not in same]
    check(f'messages distincts {reasons}', (None in distinct, len(set(distinct))), (False, len(distinct)))
    app.later(601)
    for body in ({}, {'account': ALICE}, {'account': '', 'password': 'x'}, {'account': ALICE, 'password': ''}, {'account': ['a'], 'password': 'x'},
                 {'account': ALICE, 'password': {'a': 1}}, {'account': 'a' * 5000, 'password': 'x'}, {'account': ALICE, 'password': 'x' * 100000},
                 {'account': ALICE, 'password': 'x', 'otp': 'abc'}, {'account': ALICE, 'password': 'x', 'otp': [1]},
                 {'account': ALICE, 'password': 'a\nb'}, {'account': 'al\0ice', 'password': 'x'}, b'{"account":"a","password":"\xff\xfe"}', b'{"account":', b'[]', b''):
        fake.calls.clear()
        refused(app, f'connexion mal formée refusée {str(body)[:45]}', tv.ask('login', body), 400)
    check('mot de passe : jamais écrit, ni en erreur', app.traces(), [])
    check('mot de passe : jamais renvoyé', [f for f in (PASSWORD, json.dumps(PASSWORD)[1:-1]) if any(f.encode() in s for s in tv.seen)], [])


def attempts(app):
    fake, tv, other = app.fake, Tv(app), Tv(app)
    explorer = lambda: tv.send('explore', view='months')[0]
    explorer()
    wrong = lambda who=tv: who.login(password='faux')
    wrong()
    wrong(other)
    check('deux refus : bonne connexion acceptée', tv.login()[0], 200)
    tv.ask('close', {})
    wrong()
    wrong()
    check('réussite : compteur remis à zéro', tv.login()[0], 200)
    tv.ask('close', {})
    wrong()
    wrong(other)
    wrong()
    logins = fake.logins
    code, data = other.login()
    check('trois refus : attente pour tous les appareils', (code, bool(data.get('message')), fake.logins), (429, True, logins))
    check('attente : autre compte refusé aussi', (other.login(BRUNO, 'autre secret')[0], fake.logins), (429, logins))
    check('attente : Explorer continue', explorer(), 200)
    check('attente : dossiers partagés', tv.send('list', path='partage')[0], 200)
    app.later(590)
    check('attente : toujours là après 9 min 50', tv.login()[0], 429)
    app.later(15)
    check('attente : finie après 10 minutes, sans être prolongée', tv.login()[0], 200)
    tv.ask('close', {})
    fake.users[ALICE]['otp'] = OTP
    for _ in range(3):
        tv.login(otp='000000')
    check('code à 6 chiffres refusé : compte comme un essai', tv.login(otp=OTP)[0], 429)
    app.later(605)
    wrong()
    wrong()
    for _ in range(3):
        tv.login()
    check('code à 6 chiffres oublié : ne compte pas comme un refus', wrong()[0] != 429, True)
    check('code à 6 chiffres oublié : ne remet pas le compteur à zéro', tv.login(otp=OTP)[0], 429)
    app.later(605)
    fake.users[ALICE]['otp'] = None
    fake.login_error_for = {ALICE: 407}
    tv.login()
    fake.login_error_for = {}
    check('DSM a bloqué l’adresse : Explorer garde sa session ouverte', explorer(), 200)
    app.later(605)
    fake.login_delay, before = .3, fake.logins
    threads = [threading.Thread(target=wrong, args=(Tv(app),)) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check('essais simultanés : trois au plus arrivent à DSM', fake.logins - before <= 3, True)
    app.later(605)
    fake.raw, before = (500, 'panne'), fake.logins
    for _ in range(3):
        tv.login()
    fake.raw = None
    check('DSM arrêté, mot de passe jamais envoyé : ne compte pas comme un refus', (fake.logins - before, tv.login()[0]), (0, 200))
    tv.ask('close', {})
    app.later(605)
    found = []
    threads = [threading.Thread(target=lambda who=who: (found.append(who) if who.login()[0] == 200 else None)) for who in [Tv(app) for _ in range(4)]]
    [t.start() for t in threads]
    [t.join() for t in threads]
    fake.login_delay = 0
    check('connexions simultanées : une seule session à la fin', (len(found) > 0, sum(who.reads() for who in found)), (True, 1))


def session(app):
    fake, tv, other = app.fake, Tv(app), Tv(app)
    tv.send('explore', view='months')
    code, data = tv.login()
    check('administrateur accepté', (code, tv.open()), (200, True))
    sids, name = fake.open_sessions(ALICE), tv.personal_cookie()
    line = tv.raw.get(name, '').lower()
    check('cookie : HTTPS seulement, illisible par la page, même site, sans durée',
          ['; secure' in line, '; httponly' in line, 'samesite=strict' in line, 'expires=' in line or 'max-age' in line], [True, True, True, False])
    check('cookie : réservé à cette adresse', [(name or '').startswith('__Host-'), 'path=/;' in line + ';', 'domain=' in line], [True, True, False])
    tv.ask('folders')
    check('un seul jeton DSM', len(sids), 1)
    check('jeton DSM : jamais envoyé à la TV', [s for s in sids if any(s.encode() in seen for seen in tv.seen)], [])
    check('jeton DSM, compte et photos : illisibles sur le NAS', app.traces(), [])
    check('autre TV : pas d’accès', (other.open(), other.reads()), (False, False))
    other.cookies[name] = 'x' + tv.cookies.get(name, '')[1:]
    check('cookie modifié : refusé, la vraie session reste ouverte', (other.reads(), tv.reads()), (False, True))
    other.cookies[name] = '../../config'
    check('cookie inventé : refusé', other.reads(), False)
    old = dict(tv.cookies)

    tv.login()
    check('nouvelle connexion, même TV : la précédente est fermée dans DSM', (len(fake.open_sessions(ALICE)), bool(set(sids) & set(fake.sessions))), (1, False))
    other.cookies = old
    check('nouvelle connexion : ancien cookie refusé', (other.reads(), tv.reads()), (False, True))
    second = Tv(app)
    check('nouvelle connexion, autre TV : une seule session', (second.login(BRUNO, 'autre secret')[0], tv.reads(), second.reads()), (200, False, True))
    old = dict(second.cookies)
    shared = fake.open_sessions('lecture')
    check('fermeture', second.ask('close', {})[0], 200)
    check('fermeture : session DSM et cookie effacés', (fake.open_sessions(BRUNO), second.personal_cookie()), ([], None))
    check('fermeture : Explorer garde sa session', (bool(shared), fake.open_sessions('lecture')), (True, shared))
    second.cookies = old
    check('fermeture : ancienne session refusée', (second.open(), second.reads()), (False, False))
    check('fermeture : aucune trace', (app.traces(), leftovers(app, tv)), ([], []))
    check('fermeture répétée : sans erreur', Tv(app).ask('close', {})[0], 200)

    # Ouverte sur une autre TV, celle d'Alice n'a pas pu être fermée dans DSM : limite connue.
    fake.sessions = {k: v for k, v in fake.sessions.items() if v != ALICE}

    # Réponse à une ancienne demande : elle arriverait après le nouveau cookie.
    tv.login()
    late = Tv(app)
    late.cookies.update({k: v for k, v in tv.cookies.items() if k != 'photos_tv'})
    tv.login()
    late.raw.clear()
    answers = [late.ask('folders')[0], late.ask('status')[0], late.ask('alive', {})[0]]
    check('ancien cookie : refusé sans effacer le nouveau', (answers, [k for k in late.raw if k != 'photos_tv'], tv.reads()), ([401, 200, 401], [], True))

    # Verrou impossible à ouvrir : l'espace partagé n'en dépend pas.
    lock = os.path.join(app.cache, 'personal-session.lock')
    kept = dict(tv.cookies)
    if os.path.exists(lock):
        os.unlink(lock)
    os.mkdir(lock)
    check('verrou impossible à ouvrir : dossiers partagés et déconnexion répondent', [tv.send('list', path='partage')[2][:8], tv.send('logout', body={})[2][:5]], [b'{"path":', b'{"ok"'])
    os.rmdir(lock)
    tv.cookies = kept
    tv.ask('close', {})
    fake.sessions = {k: v for k, v in fake.sessions.items() if v != ALICE}

    # Une image encore en chemin ne doit pas recréer la session.
    tv.login()
    old = dict(tv.cookies)
    app.later(60)  # dernière action à réécrire
    fake.personal_delay = 1
    late = Tv(app, pin=False)
    late.cookies = dict(old)
    threads = [threading.Thread(target=late.send, kwargs={'view': 'image', 'w': 480, **app.picture('racine.jpg')}) for _ in range(3)]
    [t.start() for t in threads]
    time.sleep(.3)
    start = time.time()
    tv.ask('close', {})
    check('fermeture : n’attend pas les images en cours', time.time() - start < .8, True)
    [t.join() for t in threads]
    fake.personal_delay = 0
    tv.cookies = old
    check('image en cours pendant la fermeture : session toujours fermée', (tv.reads(), leftovers(app, tv), fake.open_sessions(ALICE)), (False, [], []))

    tv = Tv(app)
    tv.login()
    for name, content in app.stored().items():
        if name in dict(leftovers(app, tv)):
            with open(os.path.join(app.cache, name), 'wb') as f:
                f.write(content[:-3] + bytes([content[-3] ^ 1]) + content[-2:])
    check('fichier de session modifié : refusé', tv.ask('folders')[0], 401)
    fake.sessions = {k: v for k, v in fake.sessions.items() if v != ALICE}

    tv = Tv(app)
    tv.login()
    old = dict(tv.cookies)
    tv.send('logout', body={})
    tv.cookies = old
    check('déconnexion du code PIN : ferme aussi l’espace personnel', (tv.reads(), fake.open_sessions(ALICE)), (False, []))

    tv.login()
    fake.raw = (500, 'panne')
    tv.ask('close', {})
    fake.raw = None
    check('fermeture pendant une panne de DSM : rien ne reste ici', (tv.personal_cookie(), leftovers(app, tv)), (None, []))


def leftovers(app, tv):
    """Fichiers restés après la fermeture, hors cache de l'espace partagé, verrous vides et compteur d'essais."""
    return [(n, len(c)) for n, c in app.stored().items() if len(c) > 100 and b'"version"' not in c and b'"section"' not in c
            and b'"year"' not in c and b'"count"' not in c]


def delays(app):
    fake, tv = app.fake, Tv(app)
    tv.login()
    left = tv.ask('status')[1]
    check('temps restant annoncé à la TV', (595 <= left.get('idle_left', 0) <= IDLE, 7195 <= left.get('total_left', 0) <= TOTAL), (True, True))
    app.later(IDLE - 20)
    left = tv.ask('status')[1].get('idle_left', -1)
    check('avertissement : 20 secondes annoncées, l’état ne prolonge pas', 10 <= left <= 20, True)
    check('action sur la télécommande : prolonge', (tv.ask('alive', {})[0], tv.ask('status')[1].get('idle_left', 0) > IDLE - 5), (200, True))
    app.later(IDLE - 20)
    check('sans action : encore ouverte après 9 min 40', tv.open(), True)
    old = dict(tv.cookies)
    tv.send(view='image', **app.picture('racine.jpg'), w=480)
    tv.ask('folders')
    app.later(25)
    check('image ou liste reçue seule : ne prolonge pas', tv.ask('status')[1].get('open'), False)
    tv.cookies = old
    check('sans action : refusée après 10 minutes, par le NAS', tv.ask('folders')[0], 401)
    check('10 minutes : session DSM fermée, rien ne reste', (fake.open_sessions(ALICE), app.traces(), leftovers(app, tv)), ([], [], []))
    tv.cookies = old
    check('10 minutes : ne se rouvre pas', (tv.ask('alive', {})[0], tv.reads()), (401, False))

    tv = Tv(app)
    tv.login()
    for _ in range(14):
        app.later(500)
        tv.ask('alive', {})
    check('1 h 56 avec des actions : encore ouverte', tv.open(), True)
    left = tv.ask('status')[1].get('total_left', -1)
    check('1 h 56 : fin annoncée', 180 <= left <= 200, True)
    app.later(205)
    check('2 heures : fermée malgré les actions', (tv.ask('folders')[0], fake.open_sessions(ALICE)), (401, []))

    tv = Tv(app)
    tv.login()
    image = lambda: tv.send(view='image', **app.picture('Secrets/mer.jpg'), w=1920)[0]
    codes = []
    for _ in range(3):
        app.later(400)
        codes += [tv.ask('alive', {})[0], image()]
    check('diaporama : garde la session ouverte', codes, [200] * 6)

    # Horloge reculée : ne doit pas prolonger la session au-delà des limites.
    app.later(-TOTAL)
    check('horloge reculée : session fermée', tv.open(), False)

    app.later(TOTAL)
    for ending in ('close', 'status'):
        fake.sessions.clear()
        tv = Tv(app)
        tv.login()
        app.later(IDLE + 5)
        tv.send('list', path='')
        tv.ask(ending, {} if ending == 'close' else None)
        check(f'délai dépassé, puis « list », puis « {ending} » : session DSM fermée', fake.open_sessions(ALICE), [])

    app.now(10 ** 6)
    tv = Tv(app)
    tv.login()
    app.later(IDLE + 5)  # TV débranchée, puis une autre TV utilise l'application
    other = Tv(app)
    other.send('list', path='')
    check('TV débranchée : rien ne reste à la demande suivante', leftovers(app, other), [])


def content(app):
    fake, tv = app.fake, Tv(app)
    everything = lambda **p: [x['id'] for x in tv.ask('photos', offset=0, limit=50, **p)[1].get('photos', [])]
    check('avant connexion : rien', [tv.ask(v, **app.picture('racine.jpg'))[0] for v in VIEWS[1:]], [401] * 5)
    tv.login()
    fake.calls.clear()
    root = tv.ask('folders')[1]
    check('dossiers : racine', [f['name'] for f in root.get('folders', [])], ['Secrets'])
    number = (root.get('folders') or [{}])[0].get('id', 0)
    check('dossiers : sous-dossier', [f['name'] for f in tv.ask('folders', id=number)[1].get('folders', [])], ['Été'])
    mine = [app.ids[p] for p in ('Secrets/mer.jpg', 'Secrets/plage.jpg')]
    check('photos d’un dossier : sans la vidéo', [i for i in everything(folder=number) if i != app.ids['Secrets/disparue.jpg']], mine)
    months = tv.ask('months')[1].get('years', [])
    check('années', [y['year'] for y in months], [2022, 2020, 2019])
    check('mois présent dans deux sections : compté une fois', [(y['year'], m['month'], m['count']) for y in months for m in y['months']],
          [(2022, 8, 1), (2020, 7, 4), (2019, 5, 1)])
    check('photos d’un mois : sans la vidéo', [i for i in everything(year=2020, month=7) if i != app.ids['Secrets/disparue.jpg']], mine)
    info = next((x['info'] for x in tv.ask('photos', folder=number, limit=50)[1].get('photos', []) if x['id'] == mine[0]), {})
    check('informations', ('2020-07-02' in json.dumps(info), 'Plage <b>privée</b>' in json.dumps(info, ensure_ascii=False)), (True, True))
    rows = lambda: {d['label']: d['value'] for x in tv.ask('photos', folder=number, limit=50)[1].get('photos', []) if x['id'] == mine[0] for d in x['info']['details']}
    full = rows()
    check('informations : note et mots-clés', (full.get('Note'), full.get('Mots-clés')), ('★★★☆☆', 'secret, <i>mer</i>'))
    item = fake.users[ALICE]['items'][mine[0]]
    written, described = item['description'], lambda: next(x['info']['description'] for x in tv.ask('photos', folder=number, limit=50)[1]['photos'] if x['id'] == mine[0])
    texts = [described()]
    for item['description'] in ('SAMSUNG CAMERA PICTURES', 'MER.JPG', ''):
        texts.append(described())
    item['description'] = written
    check('description automatique, ou qui répète le nom du fichier : écartée', texts, [written, '', '', ''])
    fake.no_rating = True
    check('note inconnue de Synology Photos : tout le reste est là', rows(), {k: v for k, v in full.items() if k != 'Note'})
    check('note inconnue : mois aussi', [i for i in everything(year=2020, month=7) if i != app.ids['Secrets/disparue.jpg']], mine)
    fake.no_rating = False
    fake.calls.clear()
    rows()
    check('note inconnue : refus retenu', [call for call in fake.calls if 'rating' in str(call[2].get('additional'))], [])
    refusal = os.path.join(app.cache, 'personal-no-rating')
    check('note inconnue : retenue par un fichier vide', os.path.exists(refusal) and os.path.getsize(refusal), 0)
    os.unlink(refusal)
    fake.ignore_folder = True
    check('dossier ignoré avec la note : seulement les photos du dossier, sans note', ([i for i in everything(folder=number) if i != app.ids['Secrets/disparue.jpg']], rows().get('Note')), (mine, None))
    fake.ignore_folder = False
    os.unlink(refusal)
    check('note de nouveau demandée ensuite', rows(), full)
    for w in (480, 1920):
        code, headers, data = tv.send(view='image', w=w, **app.picture('Secrets/mer.jpg'))
        check(f'image {w}', (code, headers.get('Content-Type'), data[:2]), (200, 'image/jpeg', b'\xff\xd8'))
        check(f'image {w} : à ne pas garder', 'no-store' in (headers.get('Cache-Control') or ''), True)
    check('photo disparue : erreur propre', tv.send(view='image', **app.picture('Secrets/disparue.jpg'), w=480)[0], 404)
    check('dossier inconnu : erreur propre', [tv.ask('folders', id=9999)[0], tv.ask('photos', folder=9999)[0]], [404, 404])
    check('photo d’un autre compte : refusée', tv.send(view='image', **app.picture('bruno'), w=480)[0], 404)
    for view, bad in (('image', {'id': '1 OR 1'}), ('image', {'id': -1}), ('image', {'id[]': 1}), ('image', {'id': ''}), ('map', {'id': '[1]'}),
                      ('image', {'id': 1}), ('image', {'id': 1, 'key': '../a'}), ('image', {'id': 1, 'key[]': 'a'}), ('image', {'id': 1, 'key': 'a', 'w': 7}),
                      ('folders', {'id': '../'}), ('photos', {'folder': 'x'}), ('photos', {'folder': 1, 'year': 2020, 'month': 7}),
                      ('photos', {'year': 2020, 'month': 13}), ('photos', {}), ('nimporte', {})):
        check(f'{view} : valeur refusée {bad}', tv.ask(view, **bad)[0] in (400, 404), True)
    fake.calls.clear()
    tv.ask('folders', api='SYNO.Core.User', method='list', version='1')
    check('la TV ne choisit pas la fonction appelée', [c for c in fake.calls if not c[0].startswith('SYNO.Foto.')], [])
    check('listes et images : jamais dans le cache', app.traces('fond.jpg'), [])

    names = lambda data: json.dumps(json.loads(data[2]), ensure_ascii=False)
    shared = names(tv.send('list', path='')) + names(tv.send('explore', view='photos', year=2020, month=7)) + names(tv.send('explore', view='months'))
    check('espace partagé : aucune photo personnelle', [n for n in ('Secrets', 'mer.jpg', '2022') if n in shared], [])
    check('espace personnel : aucune photo partagée', 'commune' in str(tv.ask('photos', folder=1)) + str(tv.ask('folders')), False)
    # Beaucoup de vidéos : chaque demande rend la main, et la suite aboutit.
    for i in range(2400):
        fake.add_personal(ALICE, f'Films/f{i:04}.mp4', '2015-01-01 10:00:00')
    fake.add_personal(ALICE, 'Films/z.jpg', '2015-01-02 10:00:00')
    films = next(k for k, v in fake.users[ALICE]['folders'].items() if v[1] == '/Films')
    fake.personal_delay, offset, found, longest = .1, 0, [], 0
    for _ in range(20):
        start = time.time()
        code, data = tv.ask('photos', folder=films, offset=offset, limit=10)
        longest = max(longest, time.time() - start)
        found += [x['name'] for x in data.get('photos', [])] if code == 200 else [data.get('error')]
        offset = data.get('next')
        if offset is None:
            break
    fake.personal_delay = 0
    check(f'2400 vidéos puis une photo : trouvée (au plus {longest:.1f} s par demande)', (found, longest < 6), (['z.jpg'], True))
    fake.personal_error = 119  # session fermée par DSM
    logins = fake.logins
    code, data = tv.ask('folders')
    check('session fermée par DSM : reconnexion demandée, jamais automatique', (code, data.get('error'), fake.logins), (401, 'personal_closed', logins))
    fake.personal_error = 0
    tv.login()
    fake.raw = (500, 'panne')
    check('panne : erreur propre', tv.ask('folders')[0], 502)
    check('panne : dossiers partagés intacts', tv.send('list', path='partage')[0], 200)
    fake.raw = None
    check('panne : Explorer repart aussitôt', tv.send('explore', view='places')[0], 200)


def traces(app):
    """Cache comparé fichier par fichier avant et après une session avec dossiers, mois, images et carte."""
    tv = Tv(app)
    shared = lambda: [tv.send('list', path='partage'), tv.send('thumb', path='partage/commune.jpg', w=480), tv.send('explore', view='months')]
    shared()
    before = app.stored()
    tv.login()
    sid = app.fake.open_sessions(ALICE)
    tv.ask('months')
    for path in ('racine.jpg', 'Secrets/mer.jpg', 'Secrets/plage.jpg'):
        for w in (480, 1920):
            tv.send(view='image', **app.picture(path), w=w)
    tv.ask('photos', year=2020, month=7)
    code, headers, _ = tv.send(view='map', id=app.ids['Secrets/mer.jpg'])
    check('carte : affichée, à ne pas garder', (code, 'no-store' in (headers.get('Cache-Control') or '')), (200, True))
    check('carte : aucune position dans les en-têtes', '48.85' in str(headers), False)
    during = app.stored()
    check('pendant la session : deux petits fichiers de plus au plus', [(n, len(c)) for n, c in during.items() if n not in before and c and len(c) > 2000], [])
    tv.ask('close', {})
    after = app.stored()
    changed = {n: c for n, c in after.items() if before.get(n) != c and c}
    check('après : seul le compteur des essais peut rester', [(n, len(c)) for n, c in changed.items() if len(c) > 100], [])
    check('après : rien de l’espace partagé n’est perdu', [n for n in before if n not in after], [])
    check('après : aucune trace', (len(sid), app.traces(*sid)), (1, []))


def without_openssl(app):
    check('sans chiffrement possible : connexion refusée, rien d’écrit', (Tv(app).login()[0] >= 400, app.fake.open_sessions(ALICE), app.traces()), (True, [], []))


def without_explorer(app):
    tv = Tv(app)
    check('sans compte.txt : connexion possible', (tv.login()[0], tv.reads()), (200, True))
    check('sans compte.txt : Explorer reste inactif', tv.send('explore', view='months')[0], 404)


def hidden(app):
    tv = Tv(app)
    refused(app, 'bouton masqué : connexion refusée par le NAS', tv.login(), 404)


GROUPS = {'https': without_https, 'autres-sites': other_sites, 'connexion': login_answers, 'essais': attempts, 'session': session,
          'delais': delays, 'contenu': content, 'traces': traces, 'sans-openssl': without_openssl, 'sans-explorer': without_explorer, 'masque': hidden}
OPTIONS = {'sans-openssl': {'php': ('-d', 'disable_functions=openssl_encrypt')}, 'traces': {'tiles': True}, 'sans-explorer': {'explorer': False}, 'masque': {'settings': "'personal_space' => false,"}}


def run(tmp, name):
    app = None
    try:
        app = App(tmp, name, **OPTIONS.get(name, {}))
        GROUPS[name](app)
        check(f'{name} : lecture seulement, rien dans les adresses', (app.fake.refused, app.fake.leaks), ([], []))
    except Exception as error:  # un groupe interrompu est un échec, pas un arrêt des autres
        check(f'{name} : test mené au bout', repr(error), 'oui')
    finally:
        if app:
            app.process.terminate()


def screens(tmp):
    app = App(tmp, 'tv', tiles=True)
    try:
        web = os.path.join(base.ROOT, 'web')
        for name in os.listdir(web):
            shutil.copy(os.path.join(web, name), os.path.dirname(app.cache))
        for i in range(30):
            app.fake.add_personal(ALICE, f'Vacances/Ete/p{i:02}.jpg', f'2023-01-{i + 1:02} 10:00:00')
        for i in range(250):
            app.fake.add_personal(ALICE, f'Films/f{i:03}.mp4', '2015-01-01 10:00:00')
        app.fake.add_personal(ALICE, 'Films/z.jpg', '2015-01-02 10:00:00')
        cert = [os.path.join(tmp, n) for n in ('cle.pem', 'certificat.pem')]
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', cert[0], '-out', cert[1], '-days', '2', '-subj', '/CN=essai'],
                       check=True, capture_output=True)
        code = subprocess.run(['node', os.path.join(HERE, 'test-personnel-tv.js'), app.base, *cert, app.clock, ALICE, PASSWORD, *sys.argv[2:]]).returncode
        time.sleep(1)  # dernière fermeture demandée par la page
        check('écran : plus aucune session DSM', app.fake.open_sessions(ALICE), [])
        check('écran : lecture seulement, aucune trace sur le NAS', (app.fake.refused, app.fake.leaks, app.traces('Vacances')), ([], [], []))
        return code or (1 if base.failures else 0)
    finally:
        app.process.terminate()


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-personnel-')
    try:
        subprocess.run(['gcc', '-shared', '-fPIC', '-o', os.path.join(tmp, 'horloge.so'), os.path.join(HERE, 'horloge.c')], check=True)
        if '--tv' in sys.argv:
            return screens(tmp)
        threads = [threading.Thread(target=run, args=(tmp, name)) for name in sys.argv[1:] or GROUPS]
        [t.start() for t in threads]
        [t.join() for t in threads]
    finally:
        shutil.rmtree(tmp)
    print(f'\n{len(base.failures)} échec(s)' if base.failures else '\nTout est correct.')
    return 1 if base.failures else 0


if __name__ == '__main__':
    sys.exit(main())
