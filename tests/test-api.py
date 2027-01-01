#!/usr/bin/env python3
"""Test automatique de l'API : rotation EXIF, informations, pages, tri, diaporama, carte et nettoyage du cache.

Usage : python3 tests/test-api.py   (requiert PHP avec GD et exif, et Pillow)
Tout est créé dans un dossier temporaire ; deux serveurs PHP locaux sont
lancés, le second sans la fonction exif_read_data (extension non cochée).
"""
import http.server
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from calendar import timegm

from PIL import Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
from faux_synology import FakeSynology  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Une fois à l'endroit : rouge, vert / bleu, jaune.
COLORS = {'R': (220, 30, 30), 'V': (30, 180, 60), 'B': (40, 70, 220), 'J': (235, 210, 40)}
T = Image.Transpose
INVERSE = {1: None, 2: T.FLIP_LEFT_RIGHT, 3: T.ROTATE_180, 4: T.FLIP_TOP_BOTTOM,
           5: T.TRANSPOSE, 6: T.ROTATE_90, 7: T.TRANSVERSE, 8: T.ROTATE_270}
failures = []


def check(name, got, expected):
    ok = got == expected
    print(('ok    ' if ok else 'ECHEC ') + name + ('' if ok else f' : obtenu {got!r}, attendu {expected!r}'))
    if not ok:
        failures.append(name)


def make_photo(path, orientation=None, size=(750, 1000), base=None, ifd=None, gps=None):
    w, h = size
    img = Image.new('RGB', size)
    draw = ImageDraw.Draw(img)
    for i, color in enumerate(COLORS.values()):
        x, y = i % 2 * w // 2, i // 2 * h // 2
        draw.rectangle([x, y, x + w // 2, y + h // 2], fill=color)
    if INVERSE.get(orientation) is not None:
        img = img.transpose(INVERSE[orientation])
    exif = Image.Exif()
    if orientation is not None:
        exif[0x0112] = orientation
    exif.update(base or {})
    exif.get_ifd(0x8769).update(ifd or {})
    exif.get_ifd(0x8825).update(gps or {})
    img.save(path, 'JPEG', quality=88, **({'exif': exif} if len(exif) or ifd or gps else {}))


def corners(img):
    img = img.convert('RGB')
    w, h = img.size
    found = ''
    for x, y in ((.25, .25), (.75, .25), (.25, .75), (.75, .75)):
        pixel = img.getpixel((int(w * x), int(h * y)))
        found += min(COLORS, key=lambda c: sum((a - b) ** 2 for a, b in zip(pixel, COLORS[c])))
    return found


class Server:
    """Copie de l'application servie par PHP, avec son propre cache."""

    def __init__(self, tmp, name, photos, php_options=(), settings='', workers=1, env=None):
        app = os.path.join(tmp, name)
        self.cache = os.path.join(app, 'cache')
        os.makedirs(os.path.join(app, 'cache'))
        for name in os.listdir(os.path.join(ROOT, 'server')):
            if name.endswith('.php') and name != 'config.example.php':
                shutil.copy(os.path.join(ROOT, 'server', name), app)
        out = subprocess.run(['php', os.path.join(ROOT, 'tools', 'make-pin-hash.php'), '246813'],
                             capture_output=True, text=True, check=True).stdout
        pin_hash = re.search(r"'pin_hash' => '([^']+)'", out).group(1)
        with open(os.path.join(app, 'config.php'), 'w') as f:
            f.write(f"<?php return ['photos_dir' => '{photos}', 'pin_hash' => '{pin_hash}', {settings}];")
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.base = f'127.0.0.1:{s.getsockname()[1]}'
        # opcache relirait config.php en retard quand un test le modifie.
        self.process = subprocess.Popen(['php', '-d', 'opcache.enable=0', *php_options, '-S', self.base, '-t', app],
                                        env={**os.environ, **(env or {}), **({'PHP_CLI_SERVER_WORKERS': str(workers)} if workers > 1 else {})},
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(),
                                                  urllib.request.ProxyHandler({}))
        for _ in range(50):
            try:
                self.get(action='status')
                break
            except urllib.error.URLError:
                time.sleep(.1)
        self.opener.open(f'http://{self.base}/api.php?action=login', json.dumps({'pin': '246813'}).encode()).read()

    def get(self, **params):
        return self.opener.open(f'http://{self.base}/api.php?' + urllib.parse.urlencode(params)).read()

    def image(self, action, path, w):
        return Image.open(io.BytesIO(self.get(action=action, path=path, w=w)))

    def names(self, path, sort='auto', order='asc', limit=10):
        """Noms de tout un dossier, demandé par pages comme le fait la TV."""
        names, more = [], True
        while more:
            page = json.loads(self.get(action='list', path=path, sort=sort, order=order, offset=len(names), limit=limit))
            if page.get('pending'):
                continue
            items = page['folders'] + page['photos']
            if len(items) > limit:
                return f'page de {len(items)} éléments'
            names += [item['name'].removesuffix('.jpg') for item in items]
            more = page['hasMore'] and items
        return names

    def info(self, path):
        data = json.loads(self.get(action='info', path=path))
        data['details'] = {d['label']: d['value'] for d in data['details']}
        return data


def test_lists(server, photos):
    """Pages de 10, tri par nom et par date, dates relues quand il le faut."""
    def add(path, date=None, mtime=1700000000):
        full = os.path.join(photos, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        make_photo(full, size=(40, 30), ifd={0x9003: date} if date else None)
        os.utime(full, (mtime, mtime))

    orders = [('auto', 'asc'), ('name', 'asc'), ('name', 'desc'), ('date', 'asc'), ('date', 'desc')]
    os.mkdir(os.path.join(photos, 'vide'))
    folders = [f'Dossier {i}' for i in range(1, 8)]  # la première page finit au milieu des photos
    images = [f'IMG_{i}' for i in range(1, 24)]
    for name in folders:
        add(f'mixte/{name}/a.jpg')
    for name in images:
        add(f'mixte/{name}.jpg', '2022:02:02 02:02:02')  # mêmes dates : le nom départage
    for n in (9, 10, 11):
        for i in range(n):
            add(f'n{n}/{i}.jpg')
    for sort, order in orders:
        for n in (9, 10, 11):
            check(f'{n} photos, tri {sort} {order}', sorted(server.names(f'n{n}', sort, order), key=int),
                  [str(i) for i in range(n)])
        step = -1 if order == 'desc' else 1
        check(f'dossiers puis photos, tri {sort} {order}', server.names('mixte', sort, order),
              folders[::step] + images[::step])
    check('dossier vide', server.names('vide'), [])
    page = json.loads(server.get(action='list', path='mixte', limit=10, focus='mixte/IMG_10.jpg'))
    check("page prolongée jusqu'à l'élément attendu", len(page['folders'] + page['photos']), 20)

    for name in ('2019', '2024', 'Zoo', 'Été', 'école'):
        add(f'noms/{name}/a.jpg')
    check('tri automatique : années récentes, accents ignorés', server.names('noms'), ['2024', '2019', 'école', 'Été', 'Zoo'])
    check('tri par nom', server.names('noms', 'name'), ['2019', '2024', 'école', 'Été', 'Zoo'])

    add('dates/b.jpg', '2020:01:01 10:00:00')
    add('dates/a.jpg', '2022:01:01 10:00:00')
    add('dates/IMG_20210101_100000.jpg')  # date dans le nom
    add('dates/sans.jpg')  # date du fichier : novembre 2023
    expected = ['b', 'IMG_20210101_100000', 'a', 'sans']
    check('tri par date', server.names('dates', 'date'), expected)
    check('tri par date, dates en cache', server.names('dates', 'date', 'desc'), expected[::-1])
    add('dates/b.jpg', '2024:01:01 10:00:00', mtime=1700000001)
    check('photo modifiée : date relue', server.names('dates', 'date'), expected[1:] + ['b'])


class Tiles(http.server.BaseHTTPRequestHandler):
    """Faux service de cartes : tuiles unies, entières ou tronquées, ou refus."""
    truncated = False
    status = 200
    requests = []

    def do_GET(self):
        Tiles.requests.append(self.path)
        buffer = io.BytesIO()
        Image.effect_noise((256, 256), 20).convert('L').save(buffer, 'PNG')
        body = buffer.getvalue()
        body = body[:len(body) // 2] if Tiles.truncated else body
        self.send_response(Tiles.status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_version(server):
    with open(os.path.join(ROOT, 'web', 'index.html'), encoding='utf-8') as f:
        loaded = re.findall(r'(?:app\.js|style\.css)\?v=([\d.]+)', f.read())
    version = json.loads(server.get(action='status'))['version']
    check('version : ?v= de index.html égal à celle de api.php', loaded, [version, version])
    check('version : envoyée avec les dossiers', json.loads(server.get(action='list', path=''))['appVersion'], version)


def test_slides(server, photos):
    """Diaporama avec sous-dossiers : tout, une seule fois, dans l'ordre du tri."""
    def add(path):
        full = os.path.join(photos, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        make_photo(full, size=(40, 30))

    for path in ('1', '2', '2023/a', '2023/Sous/Profond/b', '2024/c', 'Été/d', '@eaDir/non', '2024/#recycle/non'):
        add(f'arbre/{path}.jpg')
    os.mkdir(os.path.join(photos, 'arbre', 'Vide'))
    os.symlink('..', os.path.join(photos, 'arbre', '2024', 'boucle'))

    def slides(path, sort='auto', order='asc', limit=2, **position):
        found = []
        for _ in range(50):
            page = json.loads(server.get(action='slides', path=path, sort=sort, order=order, limit=limit, **position))
            found += [photo['path'].removeprefix('arbre/').removesuffix('.jpg') for photo in page['photos']]
            if page['next'] is None:
                return found
            position = page['next']
        return 'sans fin'

    check('diaporama : tri automatique', slides('arbre'), ['1', '2', '2024/c', '2023/a', '2023/Sous/Profond/b', 'Été/d'])
    check('diaporama : nom de Z à A', slides('arbre', 'name', 'desc'),
          ['2', '1', 'Été/d', '2024/c', '2023/a', '2023/Sous/Profond/b'])
    check("diaporama : à partir d'une photo", slides('arbre', start='arbre/2.jpg')[:2], ['2', '2024/c'])
    check('diaporama : aucune photo', slides('arbre/Vide'), [])
    try:
        server.get(action='slides', path='arbre/2023', folder='arbre/2024')
        code = 200
    except urllib.error.HTTPError as error:
        code = error.code
    check('diaporama : ne sort pas du dossier', code, 404)


def test_description(server, photos):
    for name, text, expected in (('legende', 'Une belle promenade', 'Une belle promenade'), ('appareil', 'SAMSUNG DIGITAL CAMERA', ''),
                                 ('espaces', '   ', ''), ('meme-nom', 'meme-nom.JPG', '')):
        make_photo(os.path.join(photos, name + '.jpg'), size=(40, 30), base={0x010E: text})
        check(f'description : {name}', server.info(name + '.jpg')['description'], expected)


def test_map(server, without_curl):
    """complet.jpg : 33,8568° S, 70,6333° O ; carte centrée, repère compris."""
    def fetch(path):
        try:
            return server.image('map', path, 0).size
        except urllib.error.HTTPError as error:
            return error.code
    def failure(source):
        """Message affiché par la TV, et nombre de demandes parties."""
        count = len(Tiles.requests)
        try:
            source.get(action='map', path='complet.jpg')
            return 'carte servie'
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())['message'], len(Tiles.requests) - count
    pause = os.path.join(server.cache, 'map-pause.lock')
    stored = lambda: [f for f in os.listdir(server.cache) if f.endswith('.tile')]

    check('carte : annoncée avec une position', server.info('complet.jpg')['map'], True)
    check('carte : rien sans position', (server.info('sans.jpg')['map'], fetch('sans.jpg'), Tiles.requests), (False, 404, []))
    Tiles.truncated = True
    check('carte : tuile tronquée refusée', (fetch('complet.jpg'), stored()), (503, []))
    Tiles.truncated = False
    count = len(Tiles.requests)
    check('carte : pause après un échec', (fetch('complet.jpg'), len(Tiles.requests)), (503, count))
    os.unlink(pause)
    Tiles.status = 403
    refusal = ('Carte indisponible : le service de cartes a refusé la demande (code 403).'
               ' Nouvel essai possible au bout de 3 minutes.')
    check('carte : refus du service indiqué', failure(server), (503, refusal, 1))
    check('carte : même cause pendant la pause', failure(server), (503, refusal, 0))
    with open(pause, 'w') as f:  # format de la version 0.5.0
        f.write(str(int(time.time())))
    check('carte : pause sans cause connue', failure(server)[1:],
          ('Carte indisponible : le NAS n’a pas pu joindre le service de cartes. Nouvel essai possible au bout de 3 minutes.', 0))
    Tiles.status = 200
    missing = (503, 'Carte indisponible : cochez l’extension « curl » dans le profil PHP de Web Station.', 0)
    check('carte : extension absente, sans pause',
          (failure(without_curl), failure(without_curl), os.path.exists(os.path.join(without_curl.cache, 'map-pause.lock'))),
          (missing, missing, False))
    os.unlink(pause)
    check('carte : rétablie', fetch('complet.jpg'), (500, 220))
    check('carte : bonne tuile demandée', '/13/2488/4915.png' in Tiles.requests, True)
    count = len(Tiles.requests)
    check('carte : tuiles gardées en cache', (fetch('complet.jpg'), len(Tiles.requests), len(stored()) > 0), ((500, 220), count, True))


def test_music(server):
    """Adresse de la webradio transmise à la TV selon 'music' dans config.php."""
    config = os.path.join(os.path.dirname(server.cache), 'config.php')
    with open(config) as f:
        original = f.read()
    default = 'https://coderadio-admin-v2.freecodecamp.org/listen/coderadio/radio.mp3'
    for name, value, expected in [
            ('station par défaut sans réglage', None, default),
            ('true', 'true', default),
            ('désactivée', 'false', ''),
            ('autre station', "'https://exemple.org/flux.mp3?q=1'", 'https://exemple.org/flux.mp3?q=1'),
            ('station en http et port', "'http://exemple.org:8000/flux'", 'http://exemple.org:8000/flux'),
            ('ftp refusé', "'ftp://exemple.org/flux.mp3'", ''),
            ('javascript refusé', "'javascript://exemple.org/%0Aalert(1)'", ''),
            ('fichier local refusé', "'file:///etc/passwd'", ''),
            ('mot de passe refusé', "'https://nom:secret@exemple.org/flux.mp3'", ''),
            ('nom seul refusé', "'https://nom@exemple.org/flux.mp3'", ''),
            ('texte sans adresse refusé', "'lofi'", ''),
            ('type inattendu refusé', '42', '')]:
        with open(config, 'w') as f:
            f.write(original if value is None else original.replace("return [", f"return ['music' => {value}, ", 1))
        check(f'musique : {name}', json.loads(server.get(action='list', path=''))['music'], expected)
    with open(config, 'w') as f:
        f.write(original)


def test_cleanup(server):
    """Seules les vieilles images recréables disparaissent du cache."""
    cache = lambda name: os.path.join(server.cache, name)
    images = lambda: {f for f in os.listdir(server.cache) if re.fullmatch(r'[0-9a-f]{64}\.jpg', f)}
    old = time.time() - 400 * 86400

    def clean(state='0 '):
        with open(cache('cleanup.lock'), 'w') as f:
            f.write(state)
        server.get(action='list', path='vide')
        server.get(action='status')  # le serveur de test ne répond qu'une fois le nettoyage fini

    for name in images():
        os.unlink(cache(name))
    before = server.get(action='thumb', path='o6.jpg', w=480)
    (used,) = images()
    server.get(action='thumb', path='o1.jpg', w=480)
    (unused,) = images() - {used}
    kept = ['login_attempts.php', 'vacances.jpg', 'a' * 63 + '.jpg', 'b' * 64 + '.json', 'c' * 64 + '.png']
    kept.append('1' * 64 + '.php')  # résultat de Synology Photos encore récent
    for name in kept + ['2' * 64 + '.php', '3' * 64 + '.session.php', 'f' * 64 + '.tile', 'd' * 64 + '.jpg.1.tmp', 'e' * 64 + '.jpg.2.tmp']:
        open(cache(name), 'a').close()
        os.utime(cache(name), (old, old))
    os.utime(cache('e' * 64 + '.jpg.2.tmp'))  # création en cours
    os.utime(cache('1' * 64 + '.php'))
    for name in (used, unused):
        os.utime(cache(name), (old, old))

    clean(f'{int(time.time())} ')
    check('nettoyage : pas deux fois par jour', images(), {used, unused})
    server.get(action='thumb', path='o6.jpg', w=480)
    clean()
    check('nettoyage : image inutilisée supprimée, image utilisée gardée', images(), {used})
    check('nettoyage : autres fichiers gardés', [n for n in kept if not os.path.exists(cache(n))], [])
    check('nettoyage : vieux fond de carte supprimé', os.path.exists(cache('f' * 64 + '.tile')), False)
    check('nettoyage : vieux résultats de Synology Photos', [n for n in ('2' * 64 + '.php', '3' * 64 + '.session.php') if os.path.exists(cache(n))], [])
    check('nettoyage : écritures interrompues', [n[0] for n in os.listdir(server.cache) if n.endswith('.tmp')], ['e'])
    os.utime(cache(used), (old, old))
    clean()
    check('nettoyage : image supprimée après 400 jours', images(), set())
    check("nettoyage : image recréée à l'identique", server.get(action='thumb', path='o6.jpg', w=480) == before, True)


def test_explorer(tmp, photos, server):
    """« Explorer » : compte, connexion, pannes, « Ce jour-là », années et mois."""
    fake = FakeSynology()
    private = os.path.join(tmp, 'prive')
    os.mkdir(private)
    account = os.path.join(private, 'compte.txt')
    password = ' é"\\=<?php 12\' '
    config = os.path.join(os.path.dirname(server.cache), 'config.php')
    with open(config) as f:
        plain = f.read()

    def configure(path=account, extra=''):
        with open(config, 'w') as f:
            f.write(plain.rstrip('; ],') + f", 'synology_account' => '{path}', 'synology_port' => {fake.server_port}, 'synology_https_port' => 1, {extra}];")

    version = [0]

    def fill(text=None, encoding='utf-8'):
        with open(account, 'wb') as f:
            f.write((f'identifiant = lecture\r\nmot_de_passe={fake.password}\r\n' if text is None else text).encode(encoding))
        version[0] += 10
        os.utime(account, (1700000000 + version[0],) * 2)

    def ask(**params):
        try:
            return json.loads(server.get(action='explore', **params))
        except urllib.error.HTTPError as error:
            return json.loads(error.read())

    def reason(**params):
        return ask(**(params or {'view': 'months'})).get('error')

    def forget():
        for name in os.listdir(server.cache):
            if re.fullmatch(r'[0-9a-f]{64}(\.session)?\.php', name):
                os.unlink(os.path.join(server.cache, name))

    def everything(**params):
        names, offset = [], 0
        while offset is not None:
            data = ask(offset=offset, **params)
            names += [photo['path'].removeprefix('index/') for photo in data['photos']]
            offset = data['next']
        return names, data

    def add(path, when, exists=True):
        full = os.path.join(photos, 'index', path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if exists:
            shutil.copy(os.path.join(photos, 'sans.jpg'), full)
        fake.add('index/' + path, when)

    listed = lambda: json.loads(server.get(action='list', path='vide'))['explorer']
    check('explorer : absent sans réglage', (listed(), reason()), (False, 'explorer_disabled'))
    configure()
    check('explorer : bouton présent avec le réglage, même sans fichier', (listed(), reason()), (True, 'account_missing'))
    for path, expected in (('compte.txt', 'account_setting'), (private + '/../prive/compte.txt', 'account_setting'),
                           (os.path.join(photos, 'compte.txt'), 'account_exposed'),
                           (os.path.join(os.path.dirname(server.cache), 'compte.txt'), 'account_exposed')):
        if expected == 'account_exposed':
            shutil.copy(os.path.join(ROOT, 'tools', 'compte.exemple.txt'), path)
        configure(path)
        check(f'explorer : réglage refusé ({expected})', reason(), expected)
        if expected == 'account_exposed':
            os.unlink(path)
    configure()
    for text in ('', 'identifiant=lecture', 'identifiant=\nmot_de_passe=x', 'identifiant=lecture\nmot_de_passe= '):
        fill(text)
        check(f'explorer : fichier mal rempli {text!r}', reason(), 'account_invalid')
    if os.geteuid() != 0:
        os.chmod(account, 0)
        check('explorer : fichier illisible', reason(), 'account_unreadable')
        os.chmod(account, 0o600)
    check('explorer : aucune connexion sans compte valable', fake.calls, [])

    # Connexion et mots de passe particuliers
    fake.password = password
    for encoding in ('utf-8', 'utf-8-sig', 'utf-16', 'cp1252'):
        forget()
        fill(encoding=encoding)
        check(f'explorer : fichier en {encoding}', ask(view='months'), {'years': []})
    fake.auth_json = False
    forget()
    check('explorer : connexion sans format JSON', ask(view='months'), {'years': []})
    fake.reset()

    # Session partagée, expirée, puis refusée
    fill()
    forget()
    ask(view='months')
    ask(view='photos', year=2001)
    check('explorer : une seule connexion pour deux demandes', fake.logins, 1)
    fake.sessions.clear()
    ask(view='photos', year=2001)
    check('explorer : reconnexion si la session a expiré', fake.logins, 2)
    fake.sessions.clear()
    fake.login_delay = .3
    threads = [threading.Thread(target=ask, kwargs={'view': 'photos', 'year': 2001}) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check('explorer : demandes simultanées, une seule reconnexion', fake.logins, 3)

    def refusal(code, expected, tries, **settings):
        fake.reset()
        forget()
        fake.login_error = code
        for key, value in settings.items():
            setattr(fake, key, value)
        fill()
        check(f'explorer : {expected}', (reason(), reason(), fake.logins), (expected, expected, tries))

    refusal(400, 'login_refused', 1)
    fake.login_error = 0
    check('explorer : mot de passe refusé, aucun essai avant modification', (reason(), fake.logins), ('login_refused', 1))
    fill()
    check('explorer : nouvel essai après modification du fichier', (reason(), fake.logins), (None, 2))
    for code, expected, tries in ((401, 'login_disabled', 1), (402, 'login_denied', 2), (403, 'login_otp', 1), (407, 'login_blocked', 1), (410, 'login_expired', 1)):
        refusal(code, expected, tries)
    refusal(0, 'login_admin', 1, admin=True)
    check('explorer : session administrateur refermée', len(fake.sessions), 0)

    fake.reset()
    forget()
    fill()
    fake.admin, fake.me_delay = True, 10.5
    reason()
    fake.me_delay = 0
    session, = [n for n in os.listdir(server.cache) if n.endswith('.session.php')]
    with open(os.path.join(server.cache, session)) as f:
        saved = f.read()
    check('explorer : vérification du compte interrompue, session oubliée', '"sid":""' in saved, True)
    with open(os.path.join(server.cache, session), 'w') as f:
        f.write(re.sub(r'"until":\d+', '"until":1', saved))  # la pause est passée
    check('explorer : administrateur refusé au nouvel essai', reason(), 'login_admin')

    # Pannes : pause après un échec, et message différent selon la cause
    for error, expected in ((160, 'photos_denied'), (801, 'space_denied'), (103, 'unexpected')):
        fake.reset()
        forget()
        fake.photos_error = error
        check(f'explorer : erreur {error}', reason(), expected)
    for raw, expected in (((500, 'panne'), 'unreadable'), ((200, '<html>'), 'unreadable')):
        fake.reset()
        forget()
        fake.raw = raw
        before = (reason(), len(fake.calls))
        check(f'explorer : réponse {raw}, puis pause', (before[0], reason(), len(fake.calls)), (expected, expected, before[1]))
    fake.reset()
    forget()
    fake.delay = 12
    start = time.time()
    check('explorer : serveur trop lent', reason(), 'down')
    check('explorer : attente limitée à 10 s', time.time() - start < 11, True)
    start = time.time()
    json.loads(server.get(action='list', path='mixte'))
    check('explorer : panne sans effet sur les dossiers', (time.time() - start < 1, reason()), (True, 'down'))
    fake.reset()
    forget()
    configure(extra="'synology_port' => 1, ")
    check('explorer : Synology Photos arrêté', reason(), 'down')
    forget()
    configure()

    # Ce jour-là
    today = time.localtime()
    year = today.tm_year
    day = time.strftime('%m-%d', today)
    now = time.strftime('%Y-%m-%d', today)
    near = lambda past, days: time.strftime('%Y-%m-%d', time.gmtime(timegm((past, today.tm_mon, today.tm_mday + days, 12, 0, 0))))
    past = [y for y in range(year - 1, year - 12, -1) if day != '02-29' or y % 4 == 0]
    add('loin/a.jpg', f'{past[0]}-{"07" if today.tm_mon != 7 else "01"}-20 10:00:00')
    names, data = everything(view='day', date=now)
    check('ce jour-là : rien, même autour', (names, data['near'], data['count']), ([], True, 0))
    forget()
    add('proche/b.jpg', near(past[0], 2) + ' 10:00:00')
    add('proche/trop.jpg', near(past[0], 5) + ' 10:00:00')
    add('proche/futur.jpg', now + ' 00:00:00')
    names, data = everything(view='day', date=now)
    check('ce jour-là : 3 jours autour', (names, data['near'], data['title'].startswith('Autour du ')), (['proche/b.jpg'], True, True))
    forget()
    add('x/tard.jpg', f'{past[0]}-{day} 23:59:59')
    add('x/tot.jpg', f'{past[0]}-{day} 00:00:00')
    add('x/film.mp4', f'{past[0]}-{day} 12:00:00')
    add('x/disparue.jpg', f'{past[0]}-{day} 12:00:00', exists=False)
    add('@eaDir/cache.jpg', f'{past[0]}-{day} 12:00:00')
    for i in range(23):
        add(f'y{i % 3}/{i:02}.jpg', f'{past[1]}-{day} 10:{i:02}:00')
    expected = ['x/tot.jpg', 'x/tard.jpg'] + [f'y{i % 3}/{i:02}.jpg' for i in range(23)]
    fake.calls.clear()
    names, data = everything(view='day', date=now)
    check('ce jour-là : années récentes d’abord, ordre de prise de vue', names, expected)
    check('ce jour-là : titre et années', (data['title'].startswith('Ce jour-là : '), data['years'], data['near']), (True, 2, False))
    check('ce jour-là : une seule demande pour toutes les années', fake.count('Item'), 1)
    everything(view='day', date=now)
    check('ce jour-là : résultat gardé', fake.count('Item'), 1)
    counted = fake.items
    fake.items = [item for item in counted if time.gmtime(item[2])[0] != past[1]] + [(1, 'vieux.jpg', timegm((y, 7 if today.tm_mon != 7 else 1, 20, 12, 0, 0))) for y in range(1975, 2005)]
    forget()
    fake.calls.clear()
    check('ce jour-là : une seule année a des photos', everything(view='day', date=now)[0], expected[:2])
    check('ce jour-là : alors deux demandes de vérification, pas une par année', fake.count('Item'), 3)
    fake.items = counted
    check('ce jour-là : date mal formée sans effet', 'error' in ask(view='day', **{'date[]': 'x'}), False)
    for name in ('only_first_range', 'ignore_many'):
        forget()
        setattr(fake, name, True)
        names, _ = everything(view='day', date=now)
        check(f'ce jour-là : intervalles multiples mal traités ({name})', names, expected)
        setattr(fake, name, False)
    forget()
    fake.ignore_time = True
    check('ce jour-là : filtre par date disparu', reason(view='day', date=now), 'unexpected')
    fake.ignore_time = False
    forget()
    check('ce jour-là : date de la TV absurde, celle du NAS est gardée', everything(view='day', date='1999-13-45')[0], expected)
    code = "const KNOWN_IMAGE_EXT = []; require $argv[1]; foreach ([[2027,2,28],[2028,2,28],[2028,2,29],[2027,1,1]] as $d) { foreach ([false, true] as $n) { echo json_encode(array_map(fn($r) => gmdate('ymd', $r[0]).'-'.gmdate('ymd', $r[1]), dayRanges($d[0], $d[1], $d[2], [2027, 2026, 2024], $n))), ' '; } }"
    out = subprocess.run(['php', '-r', code, os.path.join(ROOT, 'server', 'synology.php')], capture_output=True, text=True, check=True).stdout.split()
    check('ce jour-là : 29 février et changement d’année', out, [
        '{"2026":"260228-260228","2024":"240228-240229"}', '{"2026":"260225-260303","2024":"240225-240303"}',
        '{"2027":"270228-270228","2026":"260228-260228","2024":"240228-240228"}', '{"2027":"270225-270303","2026":"260225-260303","2024":"240225-240302"}',
        '{"2024":"240229-240229"}', '{"2027":"270226-270304","2026":"260226-260304","2024":"240226-240303"}',
        '{"2026":"260101-260101","2024":"240101-240101"}', '{"2026":"251229-260104","2024":"231229-240104"}'])

    # Années et mois
    for i in range(45):
        add(f'mois/{i:02}.jpg', f'2003-05-{1 + i // 2:02} 10:{i:02}:00', exists=i not in range(12, 40))
    add('mois/juin.jpg', '2003-06-01 00:00:00')
    forget()
    years = ask(view='months')['years']
    check('mois : années récentes d’abord', [y['year'] for y in years], sorted({time.gmtime(i[2])[0] for i in fake.items}, reverse=True))
    check('mois : nombres, sans les mois vides', years[-1], {'year': 2003, 'count': 46, 'months': [{'month': 6, 'count': 1}, {'month': 5, 'count': 45}]})
    check('mois : un mois partagé entre deux sections', sum(y['count'] for y in years), len(fake.items))
    may = [f'mois/{i:02}.jpg' for i in range(45) if i not in range(12, 40)]
    check('mois : photos disparues ignorées, suite trouvée', everything(view='photos', year=2003, month=5)[0], may)
    check('mois : année entière', everything(view='photos', year=2003)[0], may + ['mois/juin.jpg'])
    check('mois : vide', everything(view='photos', year=1990)[0], [])
    check('mois : couverture', ask(view='cover', year=2003, month=6)['cover']['path'], 'index/mois/juin.jpg')
    check('mois : couverture absente', ask(view='cover', year=1990), {'cover': None})
    for bad in ({'year': '2003 OR 1'}, {'year': 2003, 'month': 13}, {'year': 99999}, {}):
        check(f'mois : valeur refusée {bad}', reason(view='photos', **bad), 'bad_request')
    check('explorer : vue inconnue', reason(view='SYNO.FotoTeam.Browse.Item'), 'unknown_view')
    os.rename(os.path.join(photos, 'index', 'mois'), os.path.join(photos, 'index', 'renomme'))
    check('mois : dossier déplacé', everything(view='photos', year=2003, month=6)[0], [])

    # Sécurité
    anonymous = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        anonymous.open(f'http://{server.base}/api.php?action=explore&view=months').read()
        code = 200
    except urllib.error.HTTPError as error:
        code = error.code
    check('explorer : code PIN exigé', code, 401)
    stored = [n for n in os.listdir(server.cache) if re.fullmatch(r'[0-9a-f]{64}(\.session)?\.php', n)]
    shown = b''.join(anonymous.open(f'http://{server.base}/cache/{n}').read() for n in stored)
    check('explorer : cache illisible par le navigateur', (len(stored) > 3, shown), (True, b''))
    content = b''.join(open(os.path.join(server.cache, n), 'rb').read() for n in os.listdir(server.cache))
    check('explorer : ni mot de passe ni identifiant dans le cache', [s for s in (password, json.dumps(password)[1:-1], 'lecture') if s.encode() in content], [])
    check('explorer : synology.php ouvert directement ne montre rien', anonymous.open(f'http://{server.base}/synology.php').read(), b'')
    check('explorer : lecture seulement', (fake.refused, fake.leaks), ([], []))
    with open(config, 'w') as f:
        f.write(plain)
    check('explorer : réglage retiré', (listed(), reason()), (False, 'explorer_disabled'))
    shutil.rmtree(os.path.join(photos, 'index'))


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-test-')
    servers = []
    try:
        photos = os.path.join(tmp, 'photos')
        os.mkdir(photos)
        file = lambda name: os.path.join(photos, name)
        for n in INVERSE:
            make_photo(file(f'o{n}.jpg'), n)
        make_photo(file('sans.jpg'))
        make_photo(file('complet.jpg'), 6,
                   base={0x010F: 'MARQUE CORPORATION', 0x0110: 'MARQUE X100', 0x010E: '<b>Été</b>'.encode('latin-1')},
                   ifd={0x9003: '2024:07:14 18:32:05', 0x829A: IFDRational(1, 250), 0x829D: IFDRational(28, 10),
                        0x8827: 400, 0x920A: IFDRational(50, 1), 0xA405: 75},
                   gps={1: 'S', 2: (33.0, 51.0, 24.6), 3: 'W', 4: (70.0, 38.0, 0.0)})
        make_photo(file('invalide.jpg'), 1, ifd={0x9003: '0000:00:00 00:00:00', 0x829A: IFDRational(0, 0),
                                                0x829D: IFDRational(5, 0), 0x8827: 0})
        make_photo(file('orientation99.jpg'), 99)
        with open(file('sans.jpg'), 'rb') as f:
            plain = f.read()
        with open(file('abime.jpg'), 'wb') as f:  # segment EXIF illisible
            f.write(plain[:2] + b'\xff\xe1\x01\x08Exif\0\0' + bytes(range(256)) + plain[2:])

        with open(file('illisible.jpg'), 'wb') as f:
            f.write(plain)
        os.chmod(file('illisible.jpg'), 0)

        tiles = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Tiles)
        threading.Thread(target=tiles.serve_forever, daemon=True).start()
        settings = "'map_tiles' => 'http://127.0.0.1:%d/{z}/{x}/{y}.png'" % tiles.server_port
        servers.append(Server(tmp, 'avec-exif', photos, settings=settings))
        servers.append(Server(tmp, 'sans-exif', photos, ['-d', 'disable_functions=exif_read_data']))
        servers.append(Server(tmp, 'sans-curl', photos, ['-d', 'disable_functions=curl_init', '-d', 'allow_url_fopen=0'], settings))
        for label, server in zip(('avec exif', 'sans exif'), servers):
            for name in [f'o{n}' for n in INVERSE] + ['sans', 'complet', 'orientation99', 'abime']:
                thumb = server.image('thumb', name + '.jpg', 480)
                check(f'{label} : miniature {name}', (thumb.size, corners(thumb)), ((360, 480), 'RVBJ'))
            check(f'{label} : dimensions redressées',
                  server.info('o6.jpg')['details']['Dimensions'].split(' · ')[0], '750 × 1000')

        info = servers[0].info('complet.jpg')
        check('date', info['taken'], '2024-07-14')
        for key, value in {'Prise de vue': '14 juillet 2024 à 18:32', 'Appareil': 'MARQUE X100',
                           'Réglages': '1/250 s · f/2,8 · ISO 400 · 50 mm (équiv. 75 mm)',
                           'Lieu': '33,8568° S, 70,6333° O', 'Description': '<b>Été</b>'}.items():
            check(key, info['details'].get(key), value)
        for name in ('sans', 'invalide', 'abime'):
            info = servers[0].info(name + '.jpg')
            check(f'{name} : aucune ligne inventée', (info['taken'], list(info['details'])), (None, ['Dimensions']))
        if os.geteuid() == 0:
            print('ignoré : droit de lecture refusé (root lit tout, relancer sans root)')
        else:
            listed = [p['name'] for p in json.loads(servers[0].get(action='list', path=''))['photos']]
            check('fichier illisible : présent dans la liste', 'illisible.jpg' in listed, True)
            try:
                servers[0].get(action='thumb', path='illisible.jpg')
                result = 'image servie'
            except urllib.error.HTTPError as error:
                result = (error.code, 'Lecture refusée' in json.loads(error.read()).get('message', ''))
            check('fichier illisible : cause indiquée', result, (500, True))
        test_version(servers[0])
        test_lists(servers[0], photos)
        test_slides(servers[0], photos)
        test_description(servers[0], photos)
        test_map(servers[0], servers[2])
        test_music(servers[0])
        servers.append(Server(tmp, 'explorer', photos, workers=8))
        test_explorer(tmp, photos, servers[3])
        private = os.path.join(tmp, 'prive')
        servers.append(Server(tmp, 'enferme', photos, ['-d', f"open_basedir={os.path.join(tmp, 'enferme')}:{photos}"],
                              f"'synology_account' => '{private}/compte.txt'"))
        try:
            servers[4].get(action='explore', view='months')
            answer = {}
        except urllib.error.HTTPError as error:
            answer = json.loads(error.read())
        check('explorer : dossier absent de open_basedir, valeur à ajouter', (answer.get('error'), answer.get('message', '').endswith(f' : :{private}')), ('account_basedir', True))
        test_cleanup(servers[0])
        check('extension exif absente signalée', servers[1].info('complet.jpg')['exifAvailable'], False)
    finally:
        for server in servers:
            server.process.terminate()
        shutil.rmtree(tmp)
    print(f'\n{len(failures)} échec(s)' if failures else '\nTout est correct.')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
