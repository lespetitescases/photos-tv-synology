#!/usr/bin/env python3
"""Test automatique de la modification des textes d'une photo, côté NAS : droits, code de modification, origine des
demandes, écriture dans Synology Photos, contrôle du fichier, copies des originaux et pannes.

Usage : python3 tests/test-modification.py [groupe…]      API (requiert PHP avec GD, exif, curl et xml, Pillow et gcc)
        python3 tests/test-modification.py --tv [texte]   écran de la TV (requiert en plus Node, Playwright et openssl)
Comptes et photos fictifs, dans un dossier temporaire. Le HTTPS et l'horloge sont simulés, comme pour test-personnel.py.
"""
import hashlib
import http.server
import importlib.util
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

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('personnel', os.path.join(HERE, 'test-personnel.py'))
personnel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(personnel)
base = personnel.base
check = base.check
import faux_fichiers  # noqa: E402  (chemin ajouté par test-api.py)

CODE, PIN = '975310', '246813'
TEXT = 'L’été d\'Anaïs : « cœur » "guillemets" \\ & <b> 😀'
OLD_DATE = 1331204400  # 8 mars 2012


def hashed(code, edit=True):
    out = subprocess.run(['php', os.path.join(base.ROOT, 'tools', 'make-pin-hash.php'), *(['--modification'] if edit else []), code], capture_output=True, text=True, check=True).stdout
    return re.search(r"'(?:edit|pin)_hash' => '([^']+)'", out).group(1)


def distinct(full, path):
    """Commentaire JPEG propre à chaque photo : la copie d'une autre ne peut pas passer pour son original."""
    with open(full, 'rb') as f:
        segments, image = faux_fichiers.split_jpeg(f.read())
    with open(full, 'wb') as f:
        f.write(faux_fichiers.join_jpeg(segments + [(0xFE, path.encode())], image))


class App(personnel.App):
    def __init__(self, tmp, name, folders=('a', 'd/e'), code=CODE, settings='', **options):
        listed = '' if folders is None else "'edit_folders' => [" + ', '.join(f"'{f}'" for f in folders) + '],'
        super().__init__(tmp, name, settings=f"{listed} {'' if code is None else chr(39) + 'edit_hash' + chr(39) + ' => ' + chr(39) + hashed(code) + chr(39) + ','} {settings}", **options)
        for path in ('a/1.jpg', 'a/2.jpg', 'a/3.jpg', 'a/sous/1.jpg', 'a 2/1.jpg', 'b/1.jpg', 'd/1.jpg', 'd/e/1.jpg'):
            self.photo(path)
        self.fake.allow_writing(self.photos, **{'/': True})

    def path(self, path):
        return os.path.join(self.photos, path)

    def photo(self, path, text='', known=True, taken='2020:01-02 03:04:05'.replace('-', ':'), old=False, size=(40, 30)):
        full = self.path(path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if path.endswith(('.jpg', '.heic')):
            base.make_photo(full, size=size, ifd={0x9003: taken} if taken else None)
            distinct(full, path)
        else:
            Image.new('RGB', size, tuple(hashlib.md5(path.encode()).digest()[:3])).save(full)
        if old:
            os.utime(full, (OLD_DATE,) * 2)
        if known:
            self.fake.add(path, '2020-01-02 03:04:05')
            if text:
                self.fake.details[self.fake.key(path)] = {'description': text}
        return full

    def config(self, old, new):
        name = os.path.join(os.path.dirname(self.cache), 'config.php')
        with open(name) as f:
            text = f.read()
        assert old in text, old
        with open(name, 'w') as f:
            f.write(text.replace(old, new))

    def room(self, size):
        """Place libre du disque vue par PHP ; None : la vraie."""
        if size is None:
            os.unlink(self.clock + '.place')
        else:
            with open(self.clock + '.place', 'w') as f:
                f.write(str(size))

    def store(self):
        return next((os.path.join(self.cache, n) for n in os.listdir(self.cache) if n.startswith('modifications-') and not n.endswith('.txt')), None)

    def copies(self):
        """{nom : contenu} des originaux gardés."""
        found = self.store()
        return {n: open(os.path.join(found, n), 'rb').read() for n in sorted(os.listdir(found)) if not n.endswith('.php')} if found else {}

    def journal(self):
        file = os.path.join(self.store() or '', 'journal.php')
        return [json.loads(line) for line in open(file).read().splitlines()[1:]] if self.store() and os.path.exists(file) else []

    def sent(self, method='set'):
        return sum(1 for name, _ in self.fake.writes if name == method)

    def kept(self, original):
        return original in self.copies().values()

    def results(self):
        return [j['resultat'] for j in self.journal()]

    def arrive(self, path, damaged=False):
        """Le fichier est enfin modifié, avec le texte que connaît Synology Photos."""
        faux_fichiers.write_texts(self.path(path), *self.fake.text(path))
        if damaged:
            faux_fichiers.damage(self.path(path))

    def slow_disk(self, seconds):
        """Chaque lecture complète d'une photo prend ce temps, comme sur un petit NAS."""
        name = os.path.join(os.path.dirname(self.cache), 'edit.php')
        with open(name) as f:
            text, count = re.subn(r'(function editDigest\([^)]*\)[^{]*\{)', rf'\1 if (!$startOnly) {{ usleep({int(seconds * 1e6)}); }}', f.read())
        assert count == 1
        with open(name, 'w') as f:
            f.write(text)

    def suspended(self):
        return os.path.exists(os.path.join(self.cache, 'modifications-suspendues.txt'))


class Tv(personnel.Tv):
    def __init__(self, app, code=CODE):
        super().__init__(app)
        if code:
            self.edit('unlock', {'code': code})

    def edit(self, view, body=None, **options):
        return self.ask(view, body, action='edit', **options)

    def info(self, path, **options):
        return self.ask('info', action='explore', path=path, **{'edit': 1, **options})[1]

    def allowed(self, path):
        """Vrai : modifiable ; sinon la raison, ou None si la photo est montrée comme sans modification."""
        edit = self.info(path).get('edit')
        return edit and (edit['allowed'] or edit.get('reason'))

    def save(self, path, new, old=None, **more):
        """old : par défaut, le texte reçu avec les infos."""
        if old is None:
            old = self.info(path).get('edit', {}).get('description', '')
        return self.edit('save', {'path': path, 'old': old, 'new': new, **more})

    def tag(self, path, add=(), remove=(), **more):
        """Résultat, ou (code HTTP, erreur) ; la réponse entière reste dans « last »."""
        code, self.last = self.edit('save', {'path': path, **({'add': list(add)} if add else {}), **({'remove': list(remove)} if remove else {}), **more})
        return self.last.get('result') or (code, self.last.get('error'))

    def library(self):
        """Liste « Par mot-clé » d'Explorer : {nom : nombre de photos}."""
        return {t['name']: t['count'] for t in json.loads(self.send('explore', view='tags')[2])['tags']}

    def result(self, *args, **more):
        code, data = self.save(*args, **more)
        return data.get('result') or (code, data.get('error'))

    def finish(self, path, seconds=8):
        """Redemande comme la TV tant que le fichier n'est pas à jour."""
        end = time.time() + seconds
        while True:
            code, data = self.edit('check', {'path': path})
            if data.get('result') != 'pending' or time.time() > end:
                return data.get('result') or (code, data.get('error'))


def in_file(app, path):
    texts = faux_fichiers.read_texts(app.path(path))
    return texts['exif'], texts['iptc']


# ---------------- Qui, et quoi ----------------

def without_setting(app):
    """Liste absente ou vide, code absent : comme une application qui ne modifie rien."""
    tv = Tv(app, code=None)
    plain = tv.info('a/1.jpg', edit=0)
    for label, change in (('liste absente', None), ('liste vide', "'edit_folders' => [],"), ('liste mal écrite', "'edit_folders' => 'a',"),
                          ('entrées vides, racine ou hors du dossier photos', "'edit_folders' => ['', ' ', '/', '.', './', '..', 'a/..', '../x', '/etc', 'absent', null, 3, ['a'], 'a/1.jpg', '@eaDir'],")):
        if change:
            app.config("'synology_account'", change + " 'synology_account'")
        app.fake.calls.clear()
        check(f'{label} : rien de modifiable, aucune question à Synology Photos', (tv.edit('status'), app.fake.calls), ((200, {'editable': False}), []))
        check(f'{label} : infos identiques', tv.info('a/1.jpg'), plain)
        check(f'{label} : enregistrement refusé', [tv.edit(v, b)[1].get('error') for v, b in (('unlock', {'code': CODE}), ('save', {'path': 'a/1.jpg', 'old': '', 'new': 'x'}))], ['edit_disabled'] * 2)
        if change:
            app.config(change + ' ', '')
    check('sans réglage : rien d’écrit dans le cache', [n for n in os.listdir(app.cache) if 'edit' in n or 'modif' in n], [])
    app.config("'synology_account'", "'edit_folders' => ['a'], 'synology_account'")
    check('liste sans code : raison donnée, rien de modifiable', (tv.edit('status')[1], tv.allowed('a/1.jpg'), tv.edit('unlock', {'code': CODE})[1].get('error')), ({'editable': True}, 'no_edit_code', 'no_edit_code'))
    for label, value in (('code identique au PIN, même empreinte', re.search(r"'pin_hash' => '([^']+)'", open(os.path.join(os.path.dirname(app.cache), 'config.php')).read()).group(1)), ('empreinte illisible', 'abc')):
        app.config("'synology_account'", f"'edit_hash' => '{value}', 'synology_account'")
        check(f'{label} : rien de modifiable', tv.allowed('a/1.jpg'), 'no_edit_code')
        app.config(f"'edit_hash' => '{value}', ", '')
    app.config("'synology_account'", f"'edit_hash' => '{hashed(PIN)}', 'synology_account'")
    check('code identique au PIN, autre empreinte : refusé', (tv.edit('unlock', {'code': PIN})[1].get('error'), [c for c in tv.cookies if 'edit' in c]), ('same_code', []))
    check('rien écrit', app.fake.writes, [])


def folders(app):
    tv = Tv(app)
    check('dossiers de la liste et leurs sous-dossiers seulement', [tv.allowed(p) for p in ('a/1.jpg', 'a/sous/1.jpg', 'd/e/1.jpg', 'a 2/1.jpg', 'b/1.jpg', 'd/1.jpg')], [True] * 3 + [None] * 3)
    for path in ('a 2/1.jpg', 'b/1.jpg', 'd/1.jpg'):
        check(f'hors de la liste : refusé par le NAS ({path})', tv.result(path, 'x', old=''), (403, 'not_editable'))
    for path in ('a/../b/1.jpg', '/a/../b/1.jpg'):
        check(f'chemin détourné : jamais hors de la liste ({path})', tv.result(path, 'x', old='')[0] in (403, 404), True)
    for path in ('', 'a', 'a/absente.jpg', '../config.php', None, ['a/1.jpg']):
        check(f'chemin refusé : {path!r}', tv.edit('save', {'path': path, 'old': '', 'new': 'x'})[0], 404)
    os.symlink(app.path('b'), app.path('a/lien'))
    check('lien vers un autre dossier : refusé', tv.result('a/lien/1.jpg', 'x', old='')[0] in (403, 404), True)
    check('rien écrit', app.fake.writes, [])
    check('numéro d’une autre photo envoyé par la TV : la bonne photo modifiée', (tv.result('a/1.jpg', 'un', item=app.fake.items.index(next(i for i in app.fake.items if i[:2] == app.fake.key('b/1.jpg'))) + 500),
          app.fake.text('a/1.jpg')[0], app.fake.text('b/1.jpg')[0], app.fake.text('a/sous/1.jpg')[0]), ('saved', 'un', '', ''))


def kinds(app):
    """Ce que l'application ne sait pas modifier sans risque."""
    spaces = {'animée': 'xmlns:Cam="http://ns.google.com/photos/1.0/camera/" Cam:MotionPhoto="1"', 'contenant': 'xmlns:X="http://ns.google.com/photos/1.0/container/" X:V="1"',
              'hdr': 'xmlns:autre="http://ns.adobe.com/hdr-gain-map/1.0/" autre:Version="1.0"'}
    for name, attributes in spaces.items():
        block = f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description {attributes}/></rdf:RDF></x:xmpmeta>'.encode()
        faux_fichiers.add_xmp(app.photo(f'a/{name}.jpg'), block)
        full = app.photo(f'a/{name} etendu.jpg')
        faux_fichiers.add_xmp(full, faux_fichiers.xmp('simple'))
        faux_fichiers.add_xmp(full, block, extended=True)
    faux_fichiers.add_xmp(app.photo('a/illisible xmp.jpg'), b'<x:xmpmeta><pas ferme')
    faux_fichiers.add_xmp(app.photo('a/simple.jpg'), faux_fichiers.xmp('simple', ['mer']))
    app.photo('a/iphone.heic')
    shutil.copy(app.path('a/1.jpg'), app.path('a/faux.png'))
    app.fake.add('a/faux.png', '2020-01-01 00:00:00')
    whole = open(app.photo('a/coupee.jpg', size=(400, 300)), 'rb').read()
    open(app.path('a/coupee.jpg'), 'wb').write(whole[:len(whole) // 2])
    Image.new('RGB', (40, 30)).save(app.path('a/animee.png'), save_all=True, append_images=[Image.new('RGB', (40, 30), (255, 0, 0))])
    app.fake.add('a/animee.png', '2020-01-01 00:00:00')
    app.photo('a/inconnue.jpg', known=False)
    tv = Tv(app)
    check('JPEG avec un XMP ordinaire : modifiable', tv.allowed('a/simple.jpg'), True)
    for name in [*(f'{n}{e}.jpg' for n in spaces for e in ('', ' etendu')), 'illisible xmp.jpg', 'iphone.heic', 'faux.png', 'animee.png']:
        check(f'{name} : ni commande, ni message, ni écriture', (tv.allowed(f'a/{name}'), tv.result(f'a/{name}', 'x', old='')), (None, (403, 'not_editable')))
    check('JPEG incomplet : jamais écrit', tv.result('a/coupee.jpg', 'x', old=''), (403, 'not_editable'))
    check('photo inconnue de Synology Photos : message, jamais écrite', (tv.allowed('a/inconnue.jpg'), tv.result('a/inconnue.jpg', 'x', old='')), ('unknown_photo', (409, 'unknown_photo')))
    if os.geteuid():  # l'administrateur du système lit tout
        os.chmod(app.path('a/2.jpg'), 0)
        check('fichier illisible : rien de proposé', tv.allowed('a/2.jpg'), None)
    check('rien écrit, aucune copie', (app.fake.writes, app.copies()), ([], {}))


def without_xml(app):
    """Extension « xml » non cochée dans Web Station."""
    faux_fichiers.add_xmp(app.path('a/1.jpg'), faux_fichiers.xmp('simple'))
    tv = Tv(app)
    check('sans l’extension xml : raison donnée, rien d’écrit', (tv.allowed('a/1.jpg'), tv.result('a/1.jpg', 'x', old=''), app.fake.writes), ('xml_missing', (403, 'not_editable'), []))


def rights(app):
    fake, tv = app.fake, Tv(app)
    status = lambda: tv.edit('status')
    asked = lambda: sum(1 for c in fake.calls if 'access_permission' in str(c[2].get('additional')))
    fake.rights = {'/': False}
    check('compte en lecture seule : non, sans erreur', status(), (200, {'editable': False}))
    check('compte en lecture seule : infos identiques', tv.info('a/1.jpg'), tv.info('a/1.jpg', edit=0))
    fake.calls.clear()
    check('compte en lecture seule : enregistrement refusé, sans rien écrire', (tv.result('a/1.jpg', 'x', old=''), fake.writes), ((403, 'right_lost'), []))
    fake.rights = {'/': False, '/d/e': True}
    app.later(61)
    fake.calls.clear()
    check('droit donné : vu une minute après, dossier par dossier', (status()[1], asked()), ({'editable': True}, 2))
    fake.calls.clear()
    check('réponse gardée : rien de redemandé', (status()[1], asked()), ({'editable': True}, 0))
    app.later(601)
    check('droits différents selon les dossiers', [tv.allowed(p) for p in ('a/1.jpg', 'd/e/1.jpg')], [None, True])
    fake.rights = {'/': False}
    check('droit retiré juste avant d’écrire : refusé', (tv.result('d/e/1.jpg', 'x', old=''), fake.writes), ((403, 'right_lost'), []))
    check('droit retiré : aussitôt plus rien de proposé', tv.allowed('d/e/1.jpg'), None)
    fake.rights = {'/': True}
    for label, raw in (('champ absent', 'absent'), ('champ inattendu', 'oui'), ('droit écrit « 1 »', {'manage': 1}), ('droit vide', {})):
        app.later(601)
        tv.edit('unlock', {'code': CODE})
        fake.rights_raw = raw
        check(f'{label} : non, sans erreur', (status(), tv.allowed('a/1.jpg'), tv.result('a/1.jpg', 'x', old='')), ((200, {'editable': False}), None, (403, 'right_lost')))
    fake.rights_raw = None
    app.later(601)
    fake.rights_delay = 7
    start = time.time()
    check('réponse trop lente : non, sans erreur', status(), (200, {'editable': False}))
    check(f'réponse trop lente : 5 secondes au plus ({time.time() - start:.1f} s)', time.time() - start < 5, True)
    check('réponse trop lente : Explorer marche toujours', tv.send('explore', view='tags')[0], 200)
    fake.rights_delay = 0
    check('réponse trop lente : nouvel essai dès l’ouverture suivante', status()[1], {'editable': True})
    for label, raw in (('panne', (500, 'panne')), ('réponse illisible', (200, '<html>'))):
        app.later(601)
        fake.raw = raw
        check(f'{label} : non, sans erreur', status(), (200, {'editable': False}))
        fake.raw = None
        app.later(61)
        check(f'{label} : retrouvé ensuite', status()[1], {'editable': True})
    check('rien écrit', fake.writes, [])


def administrator(app):
    app.fake.admin = True
    tv = Tv(app)
    check('compte administrateur : rien de modifiable', (tv.edit('status'), tv.save('a/1.jpg', 'x', old='')[1].get('error'), app.fake.writes), ((200, {'editable': False}), 'login_admin', []))


# ---------------- Code et origine ----------------

def code(app):
    tv, other = Tv(app, code=None), Tv(app, code=None)
    check('sans code de modification : refusé', (tv.result('a/1.jpg', 'x', old=''), tv.edit('check', {'path': 'a/1.jpg'})[1].get('error'), tv.info('a/1.jpg')['edit']['unlocked']), ((403, 'code_required'), 'code_required', False))
    check('code trop court, trop long ou pas un texte', [tv.edit('unlock', {'code': c})[1].get('error') for c in ('12345', '1' * 11, 975310, None, '97531a')], ['code_length'] * 5)
    check('le code PIN n’ouvre pas la modification', tv.edit('unlock', {'code': PIN})[1].get('error'), 'bad_code')
    check('bon code', tv.edit('unlock', {'code': CODE}), (200, {'ok': True, 'seconds': 1800}))
    name = next((n for n in tv.cookies if 'edit' in n), '')
    flags = tv.raw.get(name, '').lower()
    check('cookie : réservé au HTTPS, au NAS et à l’application', [f in flags for f in ('secure', 'httponly', 'samesite=strict', 'path=/')] + [name.startswith('__Host-'), CODE in flags], [True] * 5 + [False])
    check('valable sur cet appareil seulement', [t.info('a/1.jpg')['edit']['unlocked'] for t in (tv, other)], [True, False])
    value = tv.cookies[name]
    stamp, _, sign = value.partition('.')
    for label, fake in (('date prolongée', f'{int(stamp) + 900}.{sign}'), ('signature changée', f'{stamp}.{"0" * 64}'), ('vide', '')):
        other.cookies[name] = fake
        check(f'cookie fabriqué, {label} : refusé', other.result('a/1.jpg', 'x', old=''), (403, 'code_required'))
    other.cookies.pop(name, None)
    other.cookies[name] = value
    other.cookies = {name: value}
    check('code de modification sans code PIN : refusé', other.save('a/1.jpg', 'x', old='')[0], 401)
    app.later(1790)
    check('toujours valable avant 30 minutes', tv.info('a/1.jpg')['edit']['unlocked'], True)
    app.later(20)
    check('fini après 30 minutes', (tv.info('a/1.jpg')['edit']['unlocked'], tv.result('a/1.jpg', 'x', old='')), (False, (403, 'code_required')))
    tv.edit('unlock', {'code': CODE})
    tv.send('logout', body={})
    check('déconnexion : code oublié', [n for n in tv.cookies if 'edit' in n], [])
    tv = Tv(app)
    app.config(re.search(r"'edit_hash' => '[^']+'", open(os.path.join(os.path.dirname(app.cache), 'config.php')).read()).group(0), f"'edit_hash' => '{hashed('864209')}'")
    check('code changé dans config.php : à redonner', tv.result('a/1.jpg', 'x', old=''), (403, 'code_required'))
    check('rien écrit', app.fake.writes, [])


def attempts(app):
    """Compteur séparé de celui du code PIN."""
    tv = Tv(app, code=None)
    answers = []
    for _ in range(12):
        answers.append(tv.edit('unlock', {'code': '000000'}))
        if answers[-1][0] == 429:
            break
    check('codes faux : attente imposée', (answers[-1][0], answers[-1][1].get('error'), answers[-1][1].get('retry_after', 0) > 0, len(answers) <= 11), (429, 'too_many_attempts', True, True))
    check('attente : même le bon code doit patienter, sur tous les appareils', [t.edit('unlock', {'code': CODE})[0] for t in (tv, Tv(app, code=None))], [429, 429])
    check('ouverture de l’application jamais bloquée', tv.send('login', body={'pin': PIN})[0], 200)
    app.later(61)
    check('une minute après : bon code accepté', tv.edit('unlock', {'code': CODE})[0], 200)
    for _ in range(12):
        if tv.send('login', body={'pin': '000000'})[0] == 429:
            break
    check('PIN bloqué : code de modification toujours accepté', (tv.send('login', body={'pin': PIN})[0], tv.edit('unlock', {'code': CODE})[0]), (429, 200))


def origin(app):
    tv = Tv(app)
    body = {'path': 'a/1.jpg', 'old': '', 'new': 'x'}
    check('en http:// : rien de proposé, rien d’accepté', (tv.edit('status', https=False), 'edit' in tv.info('a/1.jpg', https=False), tv.edit('save', body, https=False)[1].get('error'), tv.edit('unlock', {'code': CODE}, https=False)[1].get('error')),
          ((200, {'editable': False}), False, 'https_required', 'https_required'))
    check('GET refusé', [tv.edit(v)[0] for v in ('save', 'unlock', 'check')], [405] * 3)
    for label, headers in (('autre site', {'Origin': 'https://ailleurs.example'}), ('origine vide', {'Origin': ''}), ('origine « null »', {'Origin': 'null'}), ('même nom en http', {'Origin': f'http://{app.base}'}),
                           ('nom qui commence pareil', {'Origin': f'https://{app.base}.example'}), ('annoncé par le navigateur', {'Sec-Fetch-Site': 'cross-site'}), ('autre port', {'Sec-Fetch-Site': 'same-site'})):
        check(f'{label} : refusé', [tv.edit(v, b, headers=headers) [1].get('error') for v, b in (('save', body), ('unlock', {'code': CODE}), ('check', body))], ['other_site'] * 3)
    for label, kind in (('formulaire', 'application/x-www-form-urlencoded'), ('texte', 'text/plain'), ('sans type', '')):
        check(f'{label} : refusé', tv.edit('save', body, headers={'Content-Type': kind})[1].get('error'), 'bad_request')
    for label, raw in (('pas du JSON', b'{'), ('un nombre', b'3'), ('trop long', json.dumps({**body, 'x': 'y' * 20000}).encode())):
        check(f'{label} : refusé', tv.edit('save', raw)[1].get('error'), 'bad_request')
    check('sans ancien texte : refusé', tv.edit('save', {'path': 'a/1.jpg', 'new': 'x'})[1].get('error'), 'bad_request')
    check('sans code PIN : refusé', [personnel.Tv(app, pin=False).ask(v, body, action='edit')[0] for v in ('status', 'save', 'unlock')], [401] * 3)
    check('vue inconnue', tv.edit('delete', body)[0], 404)
    check('rien écrit', app.fake.writes, [])


# ---------------- Écriture ----------------

def write(app):
    fake = app.fake
    full = app.photo('a/complete.jpg', text='avant')
    exif = {0x9003: '2024:07:14 18:32:05', 0x8827: 400}
    base.make_photo(full, orientation=6, size=(60, 40), base={0x010F: 'Marque', 0x010E: 'avant'}, ifd=exif, gps={1: 'N', 2: (48.0, 51.0, 30.0)})
    faux_fichiers.add_tags(full, ['vieux'], 'avant')
    with open(full, 'ab') as f:
        f.write(b'DONNEES DU TELEPHONE')
    fake.group('general_tag', 1, 'vieux', ['a/complete.jpg'])
    tv = Tv(app)
    image, original = faux_fichiers.image_data(full), open(full, 'rb').read()
    others = {p: open(app.path(p), 'rb').read() for p in ('a/1.jpg', 'b/1.jpg')}
    check('infos : ancien texte, et fichier modifiable', tv.info('a/complete.jpg')['edit'], {'allowed': True, 'unlocked': True, 'writes_file': True, 'description': 'avant', 'file_description': 'avant', 'tags': [{'name': 'vieux', 'synology': True, 'file': True}]})
    fake.calls.clear()
    code, data = tv.save('a/complete.jpg', f'  {TEXT}  ')
    check('JPEG : enregistré', (code, data.get('result'), data.get('message'), data.get('description')), (200, 'saved', 'Enregistré.', TEXT))
    check('JPEG : version du fichier donnée à la TV', data.get('version'), int(os.stat(full).st_mtime))
    check('JPEG : dans Synology Photos et dans le fichier', (fake.text('a/complete.jpg'), in_file(app, 'a/complete.jpg'), faux_fichiers.read_texts(full)['tags']), ((TEXT, ['vieux']), (TEXT, TEXT), ['vieux']))
    check('JPEG : image et données ajoutées intactes', faux_fichiers.image_data(full) == image, True)
    check('une seule écriture, sur une seule photo', fake.writes, [('set', {'id': [500 + next(n for n, i in enumerate(fake.items) if i[:2] == fake.key('a/complete.jpg'))], 'description': TEXT})])
    check('autres photos intactes', {p: open(app.path(p), 'rb').read() == c for p, c in others.items()}, {p: True for p in others})
    check('copie de l’original, identique', list(app.copies().values()) == [original], True)
    shown = tv.info('a/complete.jpg')
    check('nouveau texte aussitôt dans les deux parties des infos', (shown['edit']['description'], [d['value'] for d in shown['details'] if d['label'] == 'Description'], json.loads(tv.send('info', path='a/complete.jpg')[2])['description']), (TEXT, [TEXT], TEXT))
    check('journal : avant, après, résultat', [(j['resultat'], j['avant'], j['apres'], j['photo']) for j in app.journal()], [('demandée', 'avant', TEXT, 'complete.jpg'), ('enregistrée', 'avant', TEXT, 'complete.jpg')])
    before = len(fake.writes)
    check('texte inchangé : aucune écriture', (tv.result('a/complete.jpg', TEXT), len(fake.writes) - before), ('same', 0))
    check('effacé aux deux endroits', (tv.result('a/complete.jpg', ''), fake.text('a/complete.jpg')[0], in_file(app, 'a/complete.jpg')), ('saved', '', ('', '')))
    check('rétabli', (tv.result('a/complete.jpg', 'avant'), fake.text('a/complete.jpg')[0], in_file(app, 'a/complete.jpg')), ('saved', 'avant', ('avant', 'avant')))
    check('après trois modifications : seul le premier original est gardé', list(app.copies().values()) == [original], True)
    check('photo sans aucun texte : ajouté', (tv.result('a/2.jpg', 'premier'), in_file(app, 'a/2.jpg')), ('saved', ('premier', 'premier')))


def formats(app):
    fake = app.fake
    for name in ('image.png', 'image.webp', 'image.gif'):
        app.photo(f'a/{name}', text='avant')
    faux_fichiers.write_texts(app.path('a/image.png'), 'avant', [])
    tv = Tv(app)
    png = app.path('a/image.png')
    image, original = faux_fichiers.image_data(png), open(png, 'rb').read()
    check('PNG : proposé, fichier modifiable', tv.info('a/image.png')['edit'].get('writes_file'), True)
    check('PNG : enregistré', tv.result('a/image.png', TEXT), 'saved')
    check('PNG : texte dans le fichier, image intacte, original gardé', ('L’été d\'Anaïs' in faux_fichiers.read_texts(png)['xmp'], faux_fichiers.image_data(png) == image, list(app.copies().values()) == [original]), (True, True, True))
    check('PNG : effacé', (tv.result('a/image.png', ''), faux_fichiers.read_texts(png)['xmp'], faux_fichiers.image_data(png) == image), ('saved', '', True))
    for name in ('image.webp', 'image.gif'):
        before = open(app.path(f'a/{name}'), 'rb').read()
        check(f'{name} : annoncé sans modification du fichier', tv.info(f'a/{name}')['edit'].get('writes_file'), False)
        code, data = tv.save(f'a/{name}', TEXT)
        check(f'{name} : dans Synology Photos seulement, et dit', (data.get('result'), 'Ce format' in data.get('message', ''), fake.text(f'a/{name}')[0], open(app.path(f'a/{name}'), 'rb').read() == before), ('saved_photos_only', True, TEXT, True))


def texts(app):
    tv, fake = Tv(app), app.fake
    for label, text in (('retour à la ligne', 'un\ndeux'), ('tabulation', 'un\tdeux'), ('octet nul', 'un\0deux'), ('caractère de contrôle', 'un\x1bdeux'), ('séparateur de ligne', 'un\u2028deux'), ('pas un texte', ['x']), ('absent', None), ('nombre', 3)):
        check(f'{label} : refusé', tv.edit('save', {'path': 'a/1.jpg', 'old': '', 'new': text})[1].get('error'), 'bad_text')
    check('1001 caractères : refusé', tv.result('a/1.jpg', 'é' * 1001, old=''), (400, 'long_text'))
    check('rien écrit', fake.writes, [])
    long = 'é😀' * 500
    check('1000 caractères, accents et emoji : enregistrés en entier', (tv.result('a/1.jpg', long), fake.text('a/1.jpg')[0] == long, in_file(app, 'a/1.jpg')[0] == long), ('saved', True, True))
    fake.details[fake.key('a/2.jpg')] = {'description': 'ligne 1\nligne 2\n' + 'z' * 400}
    check('texte long de plusieurs lignes : reçu en entier', tv.info('a/2.jpg')['edit']['description'], 'ligne 1\nligne 2\n' + 'z' * 400)
    fake.details[fake.key('a/3.jpg')] = {'description': 'changé ailleurs'}
    before = len(fake.writes)
    code, data = tv.save('a/3.jpg', 'le mien', old='ancien')
    check('changé ailleurs entre-temps : rien n’est écrit, texte actuel donné', (code, data.get('error'), data.get('description'), len(fake.writes) - before), (409, 'conflict', 'changé ailleurs', 0))


def same_time(app):
    """Deux TV à la fois."""
    one, two = Tv(app), Tv(app)
    app.fake.write_delay = .5
    found = {}
    threads = [threading.Thread(target=lambda n=n, t=t, p=p: found.update({n: t.result(p, f'texte {n}', old='')})) for n, t, p in (('a', one, 'a/1.jpg'), ('b', two, 'a/1.jpg'))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check('deux TV, même photo : une seule écrit, l’autre est prévenue', (sorted(map(str, found.values())), app.sent()), (["(409, 'conflict')", 'saved'], 1))
    check('texte final : celui de la TV qui a réussi', app.fake.text('a/1.jpg')[0], f'texte {next((n for n, r in found.items() if r == "saved"), None)}')
    app.fake.write_delay = 0
    threads = [threading.Thread(target=lambda n=n, t=t, p=p: found.update({n: t.result(p, 'x', old='')})) for n, t, p in (('c', one, 'a/2.jpg'), ('d', two, 'a/3.jpg'))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check('deux TV, deux photos : l’une après l’autre', (found['c'], found['d']), ('saved', 'saved'))


def dates(app):
    """Photo sans date de prise de vue : sa place et sa date ne bougent pas."""
    full = app.photo('a/sans date.jpg', taken=None, old=True)
    app.photo('a/datee.jpg', taken='2011:01:01 00:00:00', old=True)
    tv = Tv(app)
    listing = lambda **more: [(p['name'], p.get('date', p['version'])) for p in json.loads(tv.send('list', path='a', sort='date', **more)[2])['photos']]
    place = lambda: [n for n, _ in listing()].index('sans date.jpg')
    before, dated = place(), dict(listing())['sans date.jpg']
    code, data = tv.save('a/sans date.jpg', 'texte')
    check('fichier vraiment plus récent, ancienne date donnée à la TV', (os.stat(full).st_mtime > OLD_DATE + 1000, data.get('date'), data.get('version')), (True, OLD_DATE, int(os.stat(full).st_mtime)))
    check('même place dans le tri, même date', (place(), dict(listing())['sans date.jpg']), (before, dated))
    tv.save('a/sans date.jpg', 'encore')
    check('deuxième modification : toujours la première date', (place(), dict(listing())['sans date.jpg']), (before, dated))
    found = [p for p in json.loads(tv.send('explore', view='photos', year=2020, month=1, limit=50)[2])['photos'] if p['name'] == 'sans date.jpg']
    check('même date dans Explorer', [p.get('date') for p in found], [OLD_DATE])
    check('photo datée : rien à retenir', 'date' in tv.save('a/datee.jpg', 'texte')[1], False)
    os.utime(full, (1400000000,) * 2)
    check('fichier remplacé ensuite autrement : sa vraie date', dict(listing())['sans date.jpg'], 1400000000)


# ---------------- Mots-clés ----------------

def file_tags(app, path):
    """Mots-clés vraiment écrits dans le fichier, lus sans l'application."""
    texts = faux_fichiers.read_texts(app.path(path))
    return sorted(texts['tags'] or re.findall(r'<rdf:li>([^<]*)</rdf:li>', texts['xmp']))


def both_tags(app, path):
    return app.fake.text(path)[1], file_tags(app, path)


def tags(app):
    fake = app.fake
    fake.group('general_tag', 7, 'Plage', ['b/1.jpg'])
    fake.group('general_tag', 8, 'été', ['b/1.jpg'])
    tv, other = Tv(app), Tv(app)
    original = open(app.path('a/1.jpg'), 'rb').read()
    image = faux_fichiers.image_data(app.path('a/1.jpg'))
    check('avant : liste d’Explorer', other.library(), {'Plage': 1, 'été': 1})
    check('premier mot-clé, nouveau', (tv.tag('a/1.jpg', ['mer']), both_tags(app, 'a/1.jpg')), ('saved', (['mer'], ['mer'])))
    check('réponse : état relu', (tv.last['tags'], tv.last['description'], tv.last['message']), (['mer'], '', 'Enregistré.'))
    check('Explorer aussitôt à jour, sur toutes les TV', other.library(), {'Plage': 1, 'été': 1, 'mer': 1})
    number = next(t['id'] for t in json.loads(other.send('explore', view='tags')[2])['tags'] if t['name'] == 'mer')
    check('nouveau mot-clé : ses photos s’ouvrent tout de suite', [p['path'] for p in json.loads(other.send('explore', view='photos', tag=number)[2])['photos']], ['a/1.jpg'])
    check('infos à jour des deux côtés', (tv.info('a/1.jpg')['edit']['tags'], [d['tags'] for d in json.loads(tv.send('info', path='a/1.jpg')[2])['details'] if 'tags' in d]), ([{'name': 'mer', 'synology': True, 'file': True}], [['mer']]))
    check('mot-clé existant, autres majuscules : réutilisé', (tv.tag('a/1.jpg', ['PLAGE']), both_tags(app, 'a/1.jpg'), fake.tag_number('PLAGE')), ('saved', (['Plage', 'mer'],) * 2, None))
    check('accents : « ete » reste différent de « été »', (tv.tag('a/1.jpg', ['ete']), fake.text('b/1.jpg')[1], fake.text('a/1.jpg')[1]), ('saved', ['Plage', 'été'], ['Plage', 'ete', 'mer']))
    before = len(fake.writes)
    check('déjà sur la photo, mêmes lettres ou autres majuscules : aucune écriture', ([tv.tag('a/1.jpg', [n]) for n in ('mer', 'MER')], len(fake.writes) - before), (['same'] * 2, 0))
    fake.writes.clear()
    check('plusieurs à la fois, doublons compris', (tv.tag('a/2.jpg', ['un', 'Un', '  deux   mots ', TEXT[:39], 'plage']), both_tags(app, 'a/2.jpg')), ('saved', (sorted(['un', 'deux mots', TEXT[:39], 'Plage']),) * 2))
    check('plusieurs à la fois : un seul ajout à la photo', (app.sent('add_tag'), app.sent('remove_tag'), app.sent('set')), (1, 0, 0))
    check('retrait, avec d’autres majuscules', (tv.tag('a/1.jpg', remove=['MER']), both_tags(app, 'a/1.jpg')), ('saved', (['Plage', 'ete'],) * 2))
    check('mot-clé retiré de sa dernière photo : plus dans Explorer', 'mer' in other.library(), False)
    check('sa liste de photos, encore ouverte : vide, sans panne', (other.send('explore', view='photos', tag=number)[0], json.loads(other.send('explore', view='photos', tag=number)[2])['photos']), (200, []))
    check('ajout et retrait ensemble', (tv.tag('a/1.jpg', ['mer'], ['ete']), both_tags(app, 'a/1.jpg')), ('saved', (['Plage', 'mer'],) * 2))
    check('retirer un mot-clé absent : aucun changement', tv.tag('a/1.jpg', remove=['absent']), 'same')
    check('tous retirés', (tv.tag('a/1.jpg', remove=['mer', 'Plage']), both_tags(app, 'a/1.jpg')), ('saved', ([], [])))
    check('image intacte, et un seul original gardé pour cette photo', (faux_fichiers.image_data(app.path('a/1.jpg')) == image, len(app.copies()), app.kept(original)), (True, 2, True))
    check('autres photos : rien ne change', (fake.text('b/1.jpg')[1], fake.text('a/3.jpg')[1]), (['Plage', 'été'], []))
    check('description et mots-clés ensemble', (tv.tag('a/3.jpg', ['mer'], old='', new='texte'), fake.text('a/3.jpg'), in_file(app, 'a/3.jpg')[0], file_tags(app, 'a/3.jpg')), ('saved', ('texte', ['mer']), 'texte', ['mer']))
    check('mots-clés changés : description gardée', (tv.tag('a/3.jpg', ['port']), fake.text('a/3.jpg'), in_file(app, 'a/3.jpg')[0]), ('saved', ('texte', ['mer', 'port']), 'texte'))
    last = app.journal()[-1]
    check('journal : champ, avant, après', (last['champ'], last['avant'], sorted(last['apres'].split(', ')), last['resultat']), ('mots-clés', 'mer', ['mer', 'port'], 'enregistrée'))


def tag_limits(app):
    tv = Tv(app)
    for label, names in (('vide', ['']), ('espaces', ['  ']), ('virgule', ['a,b']), ('61 caractères', ['é' * 61]), ('21 à la fois', [f'n{i}' for i in range(21)])):
        check(f'{label} : refusé', [tv.tag('a/1.jpg', **{side: names}) for side in ('add', 'remove')], [(400, 'bad_tag')] * 2)
    for label, names in (('retour à la ligne', ['a\nb']), ('caractère de contrôle', ['a\x1bb']), ('nombre', [3]), ('liste', [['a']]), ('absent', [None])):
        check(f'{label} : refusé', tv.tag('a/1.jpg', names)[0], 400)
    for label, value in (('un texte', 'mer'), ('un objet', {'a': 'mer'}), ('rien', None)):
        check(f'pas une liste, {label} : jamais écrit', tv.edit('save', {'path': 'a/1.jpg', 'add': value})[0], 400)
    check('même nom ajouté et retiré : refusé', tv.tag('a/1.jpg', ['mer'], ['MER']), (400, 'bad_request'))
    check('ni texte ni mot-clé : refusé', tv.tag('a/1.jpg'), (400, 'bad_request'))
    check('hors de la liste des dossiers : refusé', tv.tag('b/1.jpg', ['mer']), (403, 'not_editable'))
    app.fake.rights = {'/': False}
    check('droit retiré : aucun mot-clé créé', tv.tag('a/1.jpg', ['mer']), (403, 'right_lost'))
    app.fake.rights = {'/': True}
    check('rien écrit, aucun mot-clé créé', (app.fake.writes, app.fake.groups['general_tag']), ([], {}))
    check('60 caractères, 20 à la fois : acceptés', (tv.tag('a/1.jpg', ['é' * 58 + f'{i:02}' for i in range(20)]), [len(t) for t in both_tags(app, 'a/1.jpg')]), ('saved', [20, 20]))


def file_only(app):
    """Mot-clé ou description présents seulement dans le fichier : Synology Photos récrit le fichier avec ce qu'il connaît."""
    fake = app.fake
    paths = [f'a/seul{i}.jpg' for i in range(6)]
    for path in paths:
        faux_fichiers.write_texts(app.photo(path), 'du fichier', ['ancien', 'Mer'])
    fake.group('general_tag', 1, 'mer', ['b/1.jpg', paths[0], paths[4]])
    fake.group('general_tag', 2, 'commun', [paths[1]])
    tv = Tv(app)
    check('signalé dans les infos', sorted(((t['name'].lower(), t['synology'], t['file']) for t in tv.info(paths[0])['edit']['tags'])), [('ancien', False, True), ('mer', True, True)])
    low = lambda path: tuple(sorted(n.lower() for n in names) for names in both_tags(app, path))
    check('ajout d’un autre : gardé, avec la description du fichier', (tv.tag(paths[0], ['neuf']), low(paths[0]), fake.text(paths[0])[0], in_file(app, paths[0])[0]), ('saved', (['ancien', 'mer', 'neuf'],) * 2, 'du fichier', 'du fichier'))
    check('retrait d’un autre : gardé', (tv.tag(paths[1], remove=['commun']), low(paths[1]), in_file(app, paths[1])[0]), ('saved', (['ancien', 'mer'],) * 2, 'du fichier'))
    check('description changée : gardé', (tv.result(paths[2], 'nouvelle'), low(paths[2]), in_file(app, paths[2])[0]), ('saved', (['ancien', 'mer'],) * 2, 'nouvelle'))
    check('description effacée : gardé', (tv.result(paths[3], ''), low(paths[3]), fake.text(paths[3])[0], in_file(app, paths[3])[0]), ('saved', (['ancien', 'mer'],) * 2, '', ''))
    check('le retirer lui-même : parti des deux côtés, l’autre gardé', (tv.tag(paths[4], remove=['ancien']), low(paths[4])), ('saved', (['mer'],) * 2))
    check('l’ajouter : donné à Synology Photos', (tv.tag(paths[5], ['ancien']), low(paths[5])), ('saved', (['ancien', 'mer'],) * 2))
    check('mot-clé connu avec d’autres majuscules : un seul dans la photothèque', sorted(n for n in tv.library() if n.lower() == 'mer'), ['mer'])
    faux_fichiers.write_texts(app.photo('a/seul.png'), 'du fichier', ['ancien'])
    check('PNG : gardé', (tv.tag('a/seul.png', ['neuf']), both_tags(app, 'a/seul.png'), 'du fichier' in faux_fichiers.read_texts(app.path('a/seul.png'))['xmp']), ('saved', (['ancien', 'neuf'],) * 2, True))
    app.photo('a/image.webp')
    before = open(app.path('a/image.webp'), 'rb').read()
    check('WebP : Synology Photos seulement, et dit', (tv.tag('a/image.webp', ['neuf']), 'Ce format' in tv.last['message'], fake.text('a/image.webp')[1], open(app.path('a/image.webp'), 'rb').read() == before), ('saved_photos_only', True, ['neuf'], True))
    # Synology Photos refuse de prendre le mot-clé du fichier : le retrait demandé ne doit pas l'effacer.
    faux_fichiers.write_texts(app.photo('a/garde.jpg'), '', ['ancien', 'commun'])
    faux_fichiers.write_texts(app.photo('a/garde2.jpg'), '', ['ancien', 'commun'])
    faux_fichiers.write_texts(app.photo('a/garde3.jpg'), '', ['ancien', 'commun'])
    fake.group('general_tag', 9, 'commun', ['a/garde.jpg', 'a/garde2.jpg', 'a/garde3.jpg'])
    fake.write_list = {'add_tag': 9}
    check('ajout refusé pendant un retrait : rien de retiré, fichier inchangé', (tv.tag('a/garde.jpg', remove=['commun'])[0], both_tags(app, 'a/garde.jpg')), (502, (['commun'], ['ancien', 'commun'])))
    fake.write_ignored, fake.write_list = ('add_tag',), {}
    check('« réussi » sans ajouter, pendant un retrait : mot-clé du fichier gardé', (tv.tag('a/garde2.jpg', remove=['commun'])[0], 'ancien' in file_tags(app, 'a/garde2.jpg')), (502, True))
    check('« réussi » sans ajouter, description changée : mot-clé du fichier gardé', (tv.save('a/garde3.jpg', 'x')[0], 'ancien' in file_tags(app, 'a/garde3.jpg')), (502, True))


def tag_failures(app):
    fake, tv = app.fake, Tv(app)
    status = lambda: (app.sent('create'), app.sent('add_tag'))
    fake.write_error = {'create': 120}
    check('création refusée : rien sur la photo', (tv.tag('a/1.jpg', ['mer']), both_tags(app, 'a/1.jpg'), app.sent('add_tag')), ((502, 'refused'), ([], []), 0))
    fake.write_error, fake.write_list = {}, {'add_tag': 1}
    fake.writes.clear()
    check('ajout refusé une fois : numéro redemandé, un seul nouvel essai', (tv.tag('a/1.jpg', ['mer']), both_tags(app, 'a/1.jpg'), status()), ('saved', (['mer'],) * 2, (2, 2)))
    fake.write_list = {'add_tag': 9}
    fake.writes.clear()
    check('créé, mais jamais ajouté : dit, avec son nom', (tv.tag('a/2.jpg', ['port']), 'port' in tv.last['message'], both_tags(app, 'a/2.jpg'), status()), ((502, 'tag_not_added'), True, ([], []), (2, 2)))
    check('mot-clé sans photo : pas dans Explorer', 'port' in tv.library(), False)
    fake.write_list = {}
    check('nouvel essai : pas de doublon', (tv.tag('a/2.jpg', ['Port']), [g['name'] for g in fake.groups['general_tag'].values()].count('port'), fake.tag_number('Port')), ('saved', 1, None))

    def moved(method):
        """Numéro changé entre la création et l'ajout."""
        empty = [n for n, g in fake.groups['general_tag'].items() if not g['items']]
        if method == 'add_tag' and empty:
            fake.before_write = None
            for number in empty:
                fake.groups['general_tag'][fake.new_number()] = fake.groups['general_tag'].pop(number)
    fake.before_write, fake.renumber = moved, True
    check('numéro changé juste avant l’ajout : bon mot-clé quand même', (tv.tag('a/2.jpg', ['phare']), both_tags(app, 'a/2.jpg')), ('saved', (['phare', 'port'],) * 2))
    fake.before_write, fake.renumber = None, False
    fake.write_list = {'remove_tag': 1}
    check('retrait refusé une fois : nouvel essai', (tv.tag('a/2.jpg', remove=['port']), both_tags(app, 'a/2.jpg')), ('saved', (['phare'],) * 2))
    fake.write_error = {'remove_tag': 803}
    check('retrait refusé : dit, mot-clé toujours là', (tv.tag('a/2.jpg', remove=['phare']), both_tags(app, 'a/2.jpg')), ((502, 'refused'), (['phare'],) * 2))
    fake.write_error = {}
    for method, more, known in (('add_tag', {'add': ['cap']}, ['phare']), ('remove_tag', {'remove': ['phare']}, ['phare'])):
        fake.write_ignored = (method,)
        app.later(61)
        check(f'« réussi » sans rien faire ({method}) : jamais annoncé comme enregistré', (tv.tag('a/2.jpg', **more)[0], fake.text('a/2.jpg')[1]), (502, known))
    fake.write_ignored = ()
    app.later(61)
    fake.write_error = {'set': 803}
    code = tv.tag('a/3.jpg', ['mer'], old='', new='texte')
    check('mot-clé ajouté, description refusée : dit en partie, avec l’état relu', (code, tv.last.get('description'), tv.last.get('tags'), fake.text('a/3.jpg')), ((502, 'partial'), '', ['mer'], ('', ['mer'])))
    fake.write_error = {}
    check('en partie : la suite marche, sans attente', (tv.result('a/3.jpg', 'texte'), fake.text('a/3.jpg'), in_file(app, 'a/3.jpg')[0], file_tags(app, 'a/3.jpg')), ('saved', ('texte', ['mer']), 'texte', ['mer']))
    fake.writes.clear()
    fake.write_lost = ('add_tag',)
    check('réponse perdue, mais ajouté : relu, un seul ajout', (tv.tag('d/e/1.jpg', ['mer']), both_tags(app, 'd/e/1.jpg'), app.sent('add_tag')), ('saved', (['mer'],) * 2, 1))
    fake.write_ignored = ('add_tag',)
    check('réponse perdue, rien d’ajouté : pas de second ajout à l’aveugle', (tv.tag('a/sous/1.jpg', ['mer']), app.sent('add_tag')), ((502, 'unsure'), 2))
    fake.write_lost = fake.write_ignored = ()
    check('aucun arrêt, Explorer jamais en pause', (app.suspended(), tv.send('explore', view='tags')[0]), (False, 200))


def cut_tags(app):
    """IPTC limite un mot-clé à 64 octets : le nom coupé du fichier n'est pas un autre mot-clé."""
    fake = app.fake
    names = {'a/accents.jpg': 'Anniversaire de mariage à Évian-les-Bains avec toute la famille réunie', 'a/simple.jpg': 'Randonnee de printemps dans les montagnes avec les amis du club de marche'}
    for number, (path, name) in enumerate(names.items(), 1):
        faux_fichiers.add_tags(app.photo(path), [name.encode()[:64].decode(errors='ignore')])
        fake.group('general_tag', number, name, [path])
    tv = Tv(app)
    for path, name in names.items():
        check(f'nom coupé ({path}) : montré une seule fois', [t['name'] for t in tv.info(path)['edit']['tags']], [name])
        check(f'nom coupé ({path}), description changée : aucun mot-clé créé', (tv.result(path, 'texte'), fake.text(path), app.sent('create')), ('saved', ('texte', [name]), 0))
    faux_fichiers.add_tags(app.photo('a/court.jpg'), ['mer'])
    fake.group('general_tag', 5, 'mer et plage', ['a/court.jpg'])
    check('nom court qui commence pareil : bien un autre mot-clé', (tv.result('a/court.jpg', 'texte'), fake.text('a/court.jpg')[1]), ('saved', ['mer', 'mer et plage']))
    whole = names['a/accents.jpg']
    faux_fichiers.add_xmp(app.photo('a/partout.jpg'), faux_fichiers.xmp('', [whole]))
    faux_fichiers.add_tags(app.path('a/partout.jpg'), [whole.encode()[:64].decode(errors='ignore')])
    check('entier en XMP, coupé en IPTC, inconnu de Synology Photos : seul le nom entier est donné', (tv.tag('a/partout.jpg', ['neuf']), fake.text('a/partout.jpg')[1]), ('saved', sorted([whole, 'neuf'])))
    long = 'x' * 70
    faux_fichiers.write_texts(app.photo('a/longs.jpg'), '', [long])
    fake.group('general_tag', 6, long + ' 2026', ['a/longs.jpg'])
    check('nom trop long pour être coupé, début d’un autre : jamais perdu', (tv.tag('a/longs.jpg', ['neuf']), long in file_tags(app, 'a/longs.jpg')), ('saved', True))


def two_descriptions(app):
    """Synology Photos récrit aussi la description : celle du fichier ne doit pas disparaître sans trace."""
    faux_fichiers.write_texts(app.photo('a/deux.jpg', text='texte de Synology'), 'texte du fichier', [])
    tv = Tv(app)
    check('deux descriptions, mot-clé ajouté : enregistré', tv.tag('a/deux.jpg', ['mer']), 'saved')
    kept = in_file(app, 'a/deux.jpg')[0] == 'texte du fichier'
    check('deux descriptions : texte du fichier gardé, ou noté dans le journal', kept or [j.get('description_du_fichier') for j in app.journal()][-1:] == ['texte du fichier'], True)


def many_tags(app):
    """80 mots-clés inconnus de Synology Photos, qui met une seconde à chaque écriture. La TV abandonne après 60 secondes."""
    names = [f'mot {i}' for i in range(80)]
    faux_fichiers.write_texts(app.path('a/1.jpg'), '', names)
    tv = Tv(app)
    tv.timeout, app.fake.write_delay = 150, 1
    start = time.time()
    code = tv.tag('a/1.jpg', ['neuf'])
    spent = time.time() - start
    check(f'80 mots-clés du fichier, réponses lentes : réponse avant 60 secondes ({spent:.0f} s, {code})', spent < 60, True)
    created = [p['name'] for m, p in app.fake.writes if m == 'create']
    check('80 mots-clés du fichier : aucun créé deux fois, aucun perdu', (len(created) - len(set(created)), set(names) - set(file_tags(app, 'a/1.jpg'))), (0, set()))


def tags_together(app):
    """Ajouts rapprochés, depuis deux TV, et fichier en retard ou abîmé."""
    fake, one, two = app.fake, Tv(app), Tv(app)
    fake.write_delay = .3
    found = {}
    threads = [threading.Thread(target=lambda t=t, n=n: found.update({n: t.tag('a/1.jpg', [n])})) for t, n in ((one, 'un'), (two, 'deux'))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check('deux TV, même photo : les deux mots-clés', (found, both_tags(app, 'a/1.jpg')), ({'un': 'saved', 'deux': 'saved'}, (['deux', 'un'],) * 2))
    fake.write_delay = 0
    fake.write_files = False
    check('fichier pas encore modifié : en attente', (one.tag('a/2.jpg', ['mer']), one.edit('check', {'path': 'a/2.jpg'})[1].get('result')), ('pending', 'pending'))
    app.arrive('a/2.jpg')
    check('fichier modifié ensuite : à jour', (one.finish('a/2.jpg'), file_tags(app, 'a/2.jpg')), ('saved', ['mer']))
    check('retrait, fichier pas encore modifié : en attente', one.tag('a/2.jpg', remove=['mer']), 'pending')
    app.arrive('a/2.jpg')
    check('retrait, fichier modifié ensuite : à jour', (one.finish('a/2.jpg'), file_tags(app, 'a/2.jpg')), ('saved', []))
    fake.write_files = True
    original = open(app.path('a/3.jpg'), 'rb').read()
    fake.after_write = faux_fichiers.damage
    check('image abîmée par un mot-clé : arrêt, original gardé', (one.tag('a/3.jpg', ['mer']), app.suspended(), app.kept(original)), ((409, 'suspended'), True, True))


# ---------------- Pannes ----------------

def refused(app):
    fake, tv = app.fake, Tv(app)
    originals = {p: open(app.path(p), 'rb').read() for p in ('a/1.jpg', 'a/2.jpg', 'a/3.jpg')}
    fake.write_list = {'set': 1}
    check('liste d’erreurs : refusé', tv.result('a/1.jpg', 'x'), (502, 'refused'))
    fake.write_error = {'set': 803}
    code, data = tv.save('a/2.jpg', 'x')
    check('code d’erreur : refusé, avec le code', (code, data.get('error'), '803' in data.get('message', '')), (502, 'refused', True))
    fake.write_error = {}
    check('refus clairs : journal, et originaux gardés malgré tout', (app.results(), sorted(app.copies().values()) == sorted([originals['a/1.jpg'], originals['a/2.jpg']])), (['demandée', 'refusée'] * 2, True))
    # Peut-être seulement en retard (voir late_text) : la copie peut rester.
    fake.write_ignored = ('set',)
    code, data = tv.save('a/3.jpg', 'x')
    check('« réussi » sans rien écrire : jamais annoncé comme enregistré', (code, bool(data.get('message')), data.get('result')), (502, True, None))
    fake.write_ignored = ()
    check('une seule écriture par essai', app.sent(), 3)
    check('rien n’est changé, sans arrêt', ([fake.text(p)[0] for p in originals], {p: open(app.path(p), 'rb').read() == c for p, c in originals.items()}, app.suspended()), ([''] * 3, {p: True for p in originals}, False))
    check('Explorer jamais en pause', tv.send('explore', view='tags')[0], 200)
    check('nouvel essai après un refus clair : enregistré', tv.result('a/1.jpg', 'x'), 'saved')
    app.later(61)
    check('nouvel essai une minute après : enregistré', tv.result('a/3.jpg', 'x'), 'saved')


def lost(app):
    fake, tv = app.fake, Tv(app)
    fake.write_lost = ('set',)
    check('réponse perdue, mais texte enregistré : relu, une seule écriture', (tv.result('a/1.jpg', 'un'), app.sent(), fake.text('a/1.jpg')[0]), ('saved', 1, 'un'))
    fake.write_ignored = ('set',)
    code, data = tv.save('a/2.jpg', 'deux')
    check('réponse perdue, rien d’enregistré : pas de seconde écriture à l’aveugle', (code, data.get('error'), data.get('description'), app.sent()), (502, 'unsure', '', 2))
    fake.write_lost = fake.write_ignored = ()
    fake.write_delay = 11
    start = time.time()
    found = tv.result('a/3.jpg', 'trois')
    check(f'réponse trop lente : une seule écriture, fin en 20 secondes au plus ({time.time() - start:.1f} s)', (found, app.sent(), time.time() - start < 20), ((502, 'unsure'), 3, True))
    check('panne de l’écriture : Explorer jamais en pause', tv.send('explore', view='tags')[0], 200)
    fake.write_delay = 0
    fake.sessions.clear()
    check('session expirée : reconnexion, puis enregistré', tv.result('d/e/1.jpg', 'x', old=''), 'saved')


def late_file(app):
    """Synology Photos à jour, fichier modifié plus tard, ou jamais."""
    fake, tv = app.fake, Tv(app)
    fake.file_delay = 6
    code, data = tv.save('a/1.jpg', 'un')
    check('fichier en retard : dit, sans attendre', (code, data.get('result')), (200, 'pending'))
    check('fichier en retard : même photo à terminer d’abord', tv.result('a/1.jpg', 'deux', old='un'), (409, 'edit_busy'))
    check('fichier en retard : vérifié ensuite', (tv.finish('a/1.jpg'), in_file(app, 'a/1.jpg')[0]), ('saved', 'un'))
    check('plus rien à vérifier', tv.edit('check', {'path': 'a/1.jpg'})[1], {'result': 'nothing'})
    fake.file_delay = 0
    fake.write_files = False
    check('fichier jamais modifié : toujours en attente', (tv.result('a/2.jpg', 'x'), tv.edit('check', {'path': 'a/2.jpg'})[1].get('result')), ('pending', 'pending'))
    app.later(86500)
    tv = Tv(app)
    check('un jour après : dit, sans tout arrêter', (tv.finish('a/2.jpg'), app.suspended()), ('late', False))
    fake.write_files = True
    check('une autre modification marche', tv.result('a/3.jpg', 'x'), 'saved')


def damaged(app):
    """L'image n'est plus la même après l'écriture."""
    fake, tv = app.fake, Tv(app)
    original = open(app.path('a/1.jpg'), 'rb').read()
    fake.after_write = faux_fichiers.damage
    code, data = tv.save('a/1.jpg', 'x')
    fake.after_write = None
    check('image changée : message et arrêt', (code, data.get('error'), bool(data.get('message')), app.suspended()), (409, 'suspended', True, True))
    check('original gardé', original in app.copies().values(), True)
    check('tout l’espace partagé est arrêté', (tv.allowed('d/e/1.jpg'), tv.result('d/e/1.jpg', 'x', old=''), app.sent()), ('suspended', (409, 'suspended'), 1))
    app.later(40 * 86400)
    tv = Tv(app)
    tv.edit('status')
    check('quarante jours après : toujours arrêté, original toujours là', (tv.allowed('d/e/1.jpg'), original in app.copies().values()), ('suspended', True))
    os.unlink(os.path.join(app.cache, 'modifications-suspendues.txt'))
    check('fichier d’arrêt supprimé à la main : tout repart, original toujours là', (tv.result('d/e/1.jpg', 'x'), original in app.copies().values()), ('saved', True))


def damaged_others(app):
    """Autres écarts : données ajoutées par un téléphone, PNG, et fichier WebP ou GIF qui change quand même."""
    fake, tv = app.fake, Tv(app)
    app.photo('a/image.png')
    app.photo('a/image.webp')

    def cut(path):
        with open(path, 'rb') as f:
            data = f.read()
        with open(path, 'wb') as f:
            f.write(data[:data.rindex(b'SUITE')])

    def touched(path):
        with open(path, 'ab') as f:
            f.write(b'x')
    with open(app.path('a/2.jpg'), 'ab') as f:
        f.write(b'SUITE')
    for label, path, change in (('données après l’image perdues', 'a/2.jpg', cut), ('PNG', 'a/image.png', faux_fichiers.damage), ('WebP modifié', 'a/image.webp', None)):
        fake.after_write = change
        fake.before_write = None if change else lambda method: touched(app.path('a/image.webp'))
        check(f'{label} : arrêt', (tv.result(path, 'x'), app.suspended()), ((409, 'suspended'), True))
        fake.after_write = fake.before_write = None
        if app.suspended():
            os.unlink(os.path.join(app.cache, 'modifications-suspendues.txt'))


def interrupted(app):
    """TV éteinte au milieu : les contrôles se font quand même."""
    fake, tv = app.fake, Tv(app)

    def leave(path, new):
        body = json.dumps({'path': path, 'old': '', 'new': new}).encode()
        host, port = app.base.split(':')
        with socket.create_connection((host, int(port))) as s:
            s.sendall((f'POST /api.php?action=edit&view=save HTTP/1.1\r\nHost: {app.base}\r\nOrigin: https://{app.base}\r\nX-Essai-Tls: 1\r\nContent-Type: application/json\r\n'
                       f'Cookie: {"; ".join(f"{k}={v}" for k, v in tv.cookies.items())}\r\nContent-Length: {len(body)}\r\n\r\n').encode() + body)
            time.sleep(.6)
    fake.write_delay = 1.5
    leave('a/1.jpg', 'un')
    for _ in range(80):
        if app.journal() and app.journal()[-1]['resultat'] == 'enregistrée':
            break
        time.sleep(.1)
    check('TV coupée : enregistré et contrôlé jusqu’au bout', (fake.text('a/1.jpg')[0], in_file(app, 'a/1.jpg')[0], [j['resultat'] for j in app.journal()]), ('un', 'un', ['demandée', 'enregistrée']))
    # Fichier abîmé après le départ de la TV : vu à l'ouverture suivante.
    fake.write_delay, fake.file_delay, fake.after_write = 0, 6, faux_fichiers.damage
    check('fichier en retard, TV éteinte ensuite', tv.result('a/2.jpg', 'x'), 'pending')
    time.sleep(3)
    tv.edit('status')
    check('fichier abîmé entre-temps : arrêt dès l’ouverture suivante', (app.suspended(), tv.allowed('a/3.jpg')), (True, 'suspended'))


def refused_after_late(app):
    """Fichier pas encore écrit, puis deuxième modification refusée : l'original et le contrôle du fichier restent."""
    fake, tv = app.fake, Tv(app)
    original = open(app.path('a/1.jpg'), 'rb').read()
    fake.write_files = False
    check('première modification : fichier en attente, original gardé', (tv.result('a/1.jpg', 'un'), app.kept(original)), ('pending', True))
    app.later(120)
    fake.write_ignored = ('set',)
    check('deuxième refusée deux minutes après : original toujours gardé', (tv.result('a/1.jpg', 'deux', old='un')[0], app.kept(original)), (502, True))
    app.arrive('a/1.jpg', damaged=True)
    tv.edit('status')
    check('fichier écrit ensuite, abîmé : arrêt, original gardé', (app.suspended(), app.kept(original)), (True, True))


def late_text(app):
    """« Réussi », mais le texte n'arrive que trois secondes après."""
    tv = Tv(app)
    original = open(app.path('a/1.jpg'), 'rb').read()
    app.fake.apply_delay = 3
    code, data = tv.save('a/1.jpg', 'tard')
    check('texte pas encore visible : jamais annoncé « rien n’est changé »', 'ien n’est' in data.get('message', ''), False)
    time.sleep(3.5)
    check('texte arrivé ensuite : original gardé', (app.fake.text('a/1.jpg')[0], in_file(app, 'a/1.jpg')[0], app.kept(original)), ('tard', 'tard', True))
    tv.edit('status')
    check('fichier contrôlé au passage suivant', (app.results()[-1:], app.suspended()), (['enregistrée'], False))


def slow_disk(app):
    fake, tv = app.fake, Tv(app)
    original = open(app.path('a/1.jpg'), 'rb').read()
    fake.write_files = False
    check('disque lent : fichier en attente', tv.result('a/1.jpg', 'un'), 'pending')
    app.slow_disk(1.2)
    app.arrive('a/1.jpg', damaged=True)
    start = time.time()
    tv.edit('status')
    check(f'disque lent, image abîmée : arrêt dès le passage suivant ({time.time() - start:.1f} s)', (app.suspended(), app.kept(original)), (True, True))
    app.later(90000)
    tv.edit('status')
    check('un jour après : jamais pris pour un fichier non mis à jour', [r for r in app.results() if 'non mis' in r], [])


def many_waiting(app):
    """Plusieurs fichiers à contrôler : l'ouverture de l'application n'attend pas."""
    tv = Tv(app)
    paths = ('a/1.jpg', 'a/2.jpg', 'a/3.jpg', 'd/e/1.jpg')
    app.fake.write_files = False
    check('quatre fichiers en attente', [tv.result(p, 'x') for p in paths], ['pending'] * 4)
    for path in paths:
        app.arrive(path)
    longest = 0
    for _ in range(8):
        start = time.time()
        answer = tv.edit('status')
        longest = max(longest, time.time() - start)
        if app.results().count('enregistrée') == 4:
            break
    check(f'quatre contrôles en attente : réponse en 4 secondes au plus ({longest:.1f} s)', (answer, longest < 4.3), ((200, {'editable': True}), True))
    check('tous contrôlés en quelques ouvertures', (app.results().count('enregistrée'), app.suspended()), (4, False))


def still_changing(app):
    """Fichier encore en cours d'écriture après une minute."""
    tv = Tv(app)
    path = app.path('a/1.jpg')
    app.fake.write_files = False
    check('fichier en attente', tv.result('a/1.jpg', 'un'), 'pending')
    app.arrive('a/1.jpg')
    whole, going = open(path, 'rb').read(), True

    def grow():
        size = 200
        while going:
            with open(path, 'wb') as f:
                f.write(whole[:size])
            size = 200 + (size + 37) % (len(whole) - 300)
            time.sleep(.15)
    thread = threading.Thread(target=grow)
    thread.start()
    app.later(120)
    answers = [tv.edit('status')[0], tv.edit('check', {'path': 'a/1.jpg'})[1].get('result')]
    going = False
    thread.join()
    check('encore en écriture après une minute : on attend, sans arrêt', (answers, app.suspended()), ([200, 'pending'], False))
    with open(path, 'wb') as f:
        f.write(whole)
    check('écriture finie : contrôlé normalement', (tv.finish('a/1.jpg'), app.suspended()), ('saved', False))


def second_image(app):
    """HDR de certains téléphones : repère seulement dans une deuxième image, placée après la première."""
    def both(path, more):
        with open(app.photo(path), 'rb') as f:
            data = f.read()
        segments, image = faux_fichiers.split_jpeg(data)
        with open(app.path(path), 'wb') as f:
            f.write(data + faux_fichiers.join_jpeg([(0xE1, faux_fichiers.XMP + more)] + segments, image))
    both('a/hdr.jpg', b'<x xmlns:HDRGainMap="http://ns.apple.com/HDRGainMap/1.0/"/>')
    both('a/apercu.jpg', faux_fichiers.xmp('simple'))
    tv = Tv(app)
    check('repère HDR dans la deuxième image : jamais écrit', (tv.result('a/hdr.jpg', 'x', old=''), app.fake.writes), ((403, 'not_editable'), []))
    check('deuxième image ordinaire : enregistré', tv.result('a/apercu.jpg', 'x', old=''), 'saved')


def one_letter(app):
    """Un texte si court qu'il se trouve partout dans le bloc du PNG."""
    app.photo('a/image.png')
    app.fake.group('general_tag', 1, 'vacances', ['a/image.png'])
    tv = Tv(app)
    app.fake.write_files = False
    check('PNG, une lettre, fichier pas encore modifié : pas annoncé à jour', tv.result('a/image.png', 'x'), 'pending')
    app.arrive('a/image.png')
    check('PNG, une lettre : à jour', tv.finish('a/image.png'), 'saved')
    app.fake.write_files = True
    check('PNG, une lettre remplacée, puis effacée', [tv.result('a/image.png', t) for t in ('a', '')], ['saved', 'saved'])


def full_after(app):
    """Cache devenu impossible à écrire juste après l'enregistrement."""
    tv = Tv(app)
    store = []

    def block(path):
        store.append(app.store())
        os.rename(store[0], store[0] + '.cote')
        open(store[0], 'w').close()
    app.fake.after_write = block
    code, data = tv.save('a/1.jpg', 'un')
    app.fake.after_write = None
    check('cache plein après l’écriture : texte bien enregistré', app.fake.text('a/1.jpg')[0], 'un')
    check('cache plein après l’écriture : erreur propre à ce cas', data.get('error'), 'cache_full')
    check('cache plein après l’écriture : le message ne dit pas que rien n’est modifié', (bool(data.get('message')), 'ien n’est' in data.get('message', '')), (True, False))
    os.unlink(store[0])
    os.rename(store[0] + '.cote', store[0])
    tv.edit('status')
    check('cache revenu : contrôle repris', app.results()[-1:], ['enregistrée'])


def copies(app):
    fake, tv = app.fake, Tv(app)
    originals = {p: open(app.path(p), 'rb').read() for p in ('a/1.jpg', 'a/2.jpg')}
    app.room(500 * 1024 * 1024)
    check('disque presque plein : refusé, rien d’écrit', (tv.result('a/1.jpg', 'x'), fake.writes, app.copies()), ((502, 'copies_full'), [], {}))
    app.room(None)
    check('place retrouvée : enregistré', tv.result('a/1.jpg', 'x'), 'saved')
    index = os.path.join(app.store(), 'index.php')
    text = open(index).read()
    with open(index, 'w') as f:
        f.write(re.sub(r'"size":\d+', f'"size":{2 * 1024 ** 3}', text))
    check('limite des copies atteinte : refusé, sans effacer de copie récente', (tv.result('a/2.jpg', 'x'), list(app.copies().values()) == [originals['a/1.jpg']], app.sent()), ((502, 'copies_full'), True, 1))
    with open(index, 'w') as f:
        f.write(text)
    app.later(20 * 86400)
    tv = Tv(app)
    check('vingt jours après : deuxième photo, deux copies', (tv.result('a/2.jpg', 'x'), len(app.copies())), ('saved', 2))
    app.later(11 * 86400)
    tv.edit('status')
    check('trente et un jours après : seule la plus ancienne est effacée', list(app.copies().values()) == [originals['a/2.jpg']], True)
    with open(index, 'w') as f:
        f.write('abc')
    before = app.sent()
    tv = Tv(app)
    check('liste des copies illisible : refusé, rien d’effacé', (tv.result('a/3.jpg', 'x'), len(app.copies()), app.sent() - before), ((502, 'edit_store'), 1, 0))


def secrecy(app):
    tv = Tv(app)
    tv.save('a/1.jpg', 'texte tres prive')
    tv.edit('unlock', {'code': '111111'})
    store = app.store()
    check('dossier des copies : nom impossible à deviner', bool(re.fullmatch(r'modifications-[0-9a-f]{32}', os.path.basename(store))), True)
    answers = []
    for name in ['journal.php', 'index.php']:
        status, _, content = tv.opener_get(f'/cache/{os.path.basename(store)}/{name}')
        answers.append((status, content))
    check('journal et liste ouverts dans un navigateur : vides', answers, [(200, b''), (200, b'')])
    files = {n: open(os.path.join(app.cache, n), 'rb').read() for n in os.listdir(app.cache) if os.path.isfile(os.path.join(app.cache, n))}
    check('fichiers du cache : textes et dates illisibles sans PHP', [n for n, c in files.items() if (b'tres prive' in c or 'edit' in n and c) and not (n.endswith('.php') and c.startswith(b'<?php'))], [])
    log = open(app.log, 'rb').read() if os.path.exists(app.log) else b''
    check('journaux de PHP : ni texte, ni code, ni erreur', log, b'')
    check('code de modification nulle part', [n for n, c in files.items() if CODE.encode() in c], [])


def opener_get(self, path):
    import urllib.request
    answer = self.opener.open(urllib.request.Request(f'http://{self.app.base}{path}'), timeout=10)
    return answer.status, answer.headers, answer.read()


Tv.opener_get = opener_get

GROUPS = {'sans-reglage': without_setting, 'dossiers': folders, 'types': kinds, 'sans-xml': without_xml, 'droits': rights, 'administrateur': administrator, 'code': code, 'essais': attempts, 'origine': origin,
          'ecriture': write, 'formats': formats, 'textes': texts, 'deux-tv': same_time, 'dates': dates, 'refus': refused, 'reponse-perdue': lost, 'fichier-tardif': late_file,
          'image-changee': damaged, 'autres-ecarts': damaged_others, 'tv-coupee': interrupted, 'copies': copies, 'refus-apres-retard': refused_after_late, 'texte-tardif': late_text, 'disque-lent': slow_disk, 'controles-en-attente': many_waiting,
          'encore-en-ecriture': still_changing, 'deuxieme-image': second_image, 'une-lettre': one_letter, 'cache-plein-apres': full_after, 'secret': secrecy,
          'mots-cles': tags, 'mots-cles-limites': tag_limits, 'mots-cles-du-fichier': file_only, 'mots-cles-pannes': tag_failures, 'mots-cles-ensemble': tags_together, 'mots-cles-coupes': cut_tags, 'deux-descriptions': two_descriptions, 'mots-cles-nombreux': many_tags}
OPTIONS = {'sans-reglage': {'folders': None, 'code': None}, 'sans-xml': {'php': ('-d', 'disable_functions=xml_parser_create_ns')}}


def run(tmp, name):
    app = None
    try:
        app = App(tmp, name, **OPTIONS.get(name, {}))
        GROUPS[name](app)
        check(f'{name} : rien d’autre demandé à Synology Photos, rien dans les adresses', (app.fake.refused, app.fake.leaks), ([], []))
    except Exception as error:  # un groupe interrompu est un échec, pas un arrêt des autres
        import traceback
        check(f'{name} : test mené au bout', repr(error) + ' ligne ' + str(traceback.extract_tb(error.__traceback__)[1:2]), 'oui')
    finally:
        if app:
            app.process.terminate()


def screens(tmp):
    app = App(tmp, 'tv', folders=('m',))
    try:
        web = os.path.join(base.ROOT, 'web')
        for name in os.listdir(web):
            shutil.copy(os.path.join(web, name), os.path.dirname(app.cache))

        def both(path, text='', file=None):
            app.photo(path, text=text)
            faux_fichiers.write_texts(app.path(path), text if file is None else file, [])
        for folder in ('lecture', 'lent', 'suite', 'pannes', 'occupe', 'retard'):
            for name in ('1.jpg', '2.jpg'):
                both(f'm/{folder}/{name}')
        for folder in ('annuler', 'souris', 'conflit', 'diaporama', 'motscles'):
            for name in ('1.jpg', '2.jpg'):
                both(f'm/{folder}/{name}', 'avant')
        for name in ('1.jpg', '2.jpg'):
            both(f'm/differents/{name}', 'texte de Synology', 'texte du fichier')
        for name, text in (('lignes', 'ligne 1\nligne 2'), ('long', 'mot ' * 300 + 'fin'), ('moyen', 'mot ' * 99 + 'fin.')):
            both(f'm/long/{name}.jpg', text)
        for name in ('1.png', '2.webp', '3.heic'):
            app.photo(f'm/formats/{name}')
        preview = app.path('m/formats/@eaDir/3.heic')  # affichée grâce à l'aperçu de Synology Photos
        os.makedirs(preview)
        base.make_photo(os.path.join(preview, 'SYNOPHOTO_THUMB_XL.jpg'), size=(960, 1280))
        app.fake.group('general_tag', 1, 'mer', ['m/motscles/1.jpg'])
        faux_fichiers.write_texts(app.path('m/motscles/1.jpg'), 'avant', ['mer'])

        for name in ('ajout', 'souris', 'panne', 'retour'):
            both(f'm/cles-{name}/1.jpg')
            both(f'm/cles-{name}/2.jpg')
        both('m/cles-fichier/1.jpg', 'avant')
        faux_fichiers.write_texts(app.path('m/cles-fichier/1.jpg'), 'avant', ['deux cotes', 'du fichier'])
        app.fake.group('general_tag', 2, 'deux cotes', ['m/cles-fichier/1.jpg'])
        app.fake.group('general_tag', 3, 'Plage d’Évian', ['m/lent/1.jpg'])
        app.fake.group('general_tag', 4, 'parcouru', ['m/cles-retour/1.jpg', 'm/cles-retour/2.jpg'])
        app.photo('m/cles-fichier/2.webp')

        class Control(http.server.BaseHTTPRequestHandler):
            """Ce que contiennent vraiment Synology Photos et le fichier ; « text » le change, comme depuis un autre appareil."""
            def log_message(self, *args):
                pass

            def do_POST(self):
                asked = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if 'text' in asked:
                    app.fake.details.setdefault(app.fake.key(asked['path']), {})['description'] = asked['text']
                found = both_tags(app, asked['path']) if 'tags' in asked else None
                body = json.dumps({'known': found[0], 'file': found[1]} if found else {'known': app.fake.text(asked['path'])[0], 'file': in_file(app, asked['path'])[0]}).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        control = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Control)
        threading.Thread(target=control.serve_forever, daemon=True).start()
        cert = [os.path.join(tmp, n) for n in ('cle.pem', 'certificat.pem')]
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', cert[0], '-out', cert[1], '-days', '2', '-subj', '/CN=essai'], check=True, capture_output=True)
        code = subprocess.run(['node', os.path.join(HERE, 'test-modification-tv.js'), app.base, *cert, f'http://127.0.0.1:{control.server_port}/', CODE, *sys.argv[2:]]).returncode
        check('écran : rien d’autre demandé à Synology Photos, rien dans les adresses, aucun arrêt', (app.fake.refused, app.fake.leaks, app.suspended()), ([], [], False))
        log = open(app.log).read() if os.path.exists(app.log) else ''
        check('écran : journaux de PHP vides', log[:500], '')
        return code or (1 if base.failures else 0)
    finally:
        app.process.terminate()


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-modification-')
    try:
        subprocess.run(['gcc', '-shared', '-fPIC', '-o', os.path.join(tmp, 'horloge.so'), os.path.join(HERE, 'horloge.c')], check=True)
        if '--tv' in sys.argv:
            return screens(tmp)
        names = sorted(sys.argv[1:] or GROUPS, key=lambda name: name != 'mots-cles-nombreux')  # le plus long d'abord
        # Quatre à la fois : plus de serveurs ralentirait les délais mesurés.
        def work():
            while names:
                run(tmp, names.pop(0))
        threads = [threading.Thread(target=work) for _ in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
    finally:
        shutil.rmtree(tmp)
    print(f'\n{len(base.failures)} échec(s)' if base.failures else '\nTout est correct.')
    return 1 if base.failures else 0


if __name__ == '__main__':
    sys.exit(main())
