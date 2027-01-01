#!/usr/bin/env python3
"""Test automatique des informations de Synology Photos ajoutées à celles du fichier, côté NAS.

Usage : python3 tests/test-infos.py   (requiert PHP avec GD, exif et curl, et Pillow)
Données fictives, dans un dossier temporaire.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('recherche', os.path.join(HERE, 'test-recherche.py'))
recherche = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recherche)
base = recherche.base
check = base.check

FULL = {'description': 'Texte <b>corrigé</b>', 'rating': 4, 'filesize': 2500000, 'resolution': {'width': 4000, 'height': 3000}, 'gps': {'latitude': 48.85, 'longitude': -2.29},
        'exif': {'camera': 'Boîtier fictif', 'lens': 'Objectif fictif', 'iso': '200', 'aperture': 'F2.8', 'exposure_time': '1/250 s', 'focal_length': '50 mm'},
        'address': {'city': 'Ville fictive', 'state': 'Région fictive', 'country': 'Pays fictif'}}


def write_tags(path, tags):
    """Ajoute des mots-clés IPTC à un JPEG."""
    block = b''.join(b'\x1c\x02\x19' + len(t.encode()).to_bytes(2, 'big') + t.encode() for t in tags)
    block += b'\0' * (len(block) % 2)
    content = b'Photoshop 3.0\0' + b'8BIM\x04\x04\0\0' + len(block).to_bytes(4, 'big') + block
    with open(path, 'rb') as f:
        photo = f.read()
    with open(path, 'wb') as f:
        f.write(photo[:2] + b'\xff\xed' + (len(content) + 2).to_bytes(2, 'big') + content + photo[2:])


class App(recherche.App):
    def photo(self, path, when=None, known=None, tags=(), **details):
        """when : date dans le fichier ; known : date dans Synology Photos, False si elle n'y est pas."""
        full = os.path.join(self.photos, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        base.make_photo(full, size=(40, 30), ifd={0x9003: when.replace('-', ':')} if when else None)
        if tags:
            write_tags(full, tags)
        if known is not False:
            self.fake.add(path, known or when or '2001-01-01 00:00:00')
            if details:
                self.fake.details[self.fake.items[-1][:2]] = details

    def fill(self):
        same = '2020-05-01 10:00:00'
        self.photo('a/pleine.jpg', '2019-07-14 09:08:07', tags=['mer', 'ailleurs', 'inconnu', 'Mer'], **FULL)
        self.photo('a/vide.jpg', '2018-03-04 05:06:07')
        self.photo('a/double.jpg', same, description='celle de a')
        self.photo('b/double.jpg', same, description='celle de b')
        self.photo('a/corrigee.jpg', '2010-01-01 00:00:00', known='2015-06-07 08:09:10', description='date corrigée')
        self.photo('a/sans date.jpg', description='sans date')
        self.photo('b/Été & co.jpg', same, description='accents')
        self.photo('a/nouvelle.jpg', same, known=False)
        self.photo('neuf/seule.jpg', same, known=False)
        self.photo('a/bizarre.jpg', '2017-01-02 03:04:05', description=['x'], rating=99, filesize='gros', resolution='grande', gps={'latitude': 'nord', 'longitude': None},
                   exif=None, address='ici', tag='mer', person=[1, None, {'nom': 'x'}, {'name': ['y']}])
        group = self.fake.group
        group('general_tag', 1, 'mer', ['a/pleine.jpg'])
        group('general_tag', 2, 'été', ['a/pleine.jpg'])
        group('general_tag', 3, 'ailleurs', ['b/double.jpg'])
        group('person', 11, 'Camille', ['a/pleine.jpg'])
        group('person', 12, '', ['a/pleine.jpg'])
        group('person', 14, 'Masquée', ['a/pleine.jpg'], show=False)
        group('person', 13, 'Zoé', ['a/pleine.jpg'])

    def number(self, path):
        folder, name = ('/' + path).rsplit('/', 1)
        return next(n + 500 for n, i in enumerate(self.fake.items) if (self.fake.folders[i[0]], i[1]) == (folder, name))

    def rows(self, path, **params):
        data = self.ask(view='info', path=path, **params)
        return {d['label']: d['value'] for d in data['details']} if 'details' in data else data


def fields(app):
    data = app.ask(view='info', path='a/pleine.jpg')
    check('réponse : champs prévus seulement', (sorted(data), sorted({k for d in data.get('details', []) for k in d})), (['details', 'known', 'links'], ['label', 'tags', 'value']))
    rows = app.rows('a/pleine.jpg')
    check('tous les champs', rows, {
        'Prise de vue': '14 juillet 2019 à 09:08', 'Appareil': 'Boîtier fictif', 'Objectif': 'Objectif fictif', 'Réglages': '1/250 s · F2.8 · ISO 200 · 50 mm',
        'Dimensions': '4000 × 3000 · 2,5 Mo', 'Lieu': 'Ville fictive, Région fictive, Pays fictif · 48,85° N, 2,29° O', 'Description': 'Texte <b>corrigé</b>',
        'Note': '★★★★☆', 'Mots-clés': 'mer, été', 'Personnes': 'Camille, Zoé'})
    check('champs vides : absents', app.rows('a/vide.jpg'), {'Prise de vue': '4 mars 2018 à 05:06', 'Poids': '1 ko'})
    code, odd = app.request(view='info', path='a/bizarre.jpg')
    check('champs inattendus : ignorés, sans erreur', (code, [d['label'] for d in odd.get('details', []) if d['label'] != 'Note']), (200, ['Prise de vue']))
    check('fichier : ses propres champs, inchangés', [d['value'] for d in json.loads(app.get(action='info', path='a/pleine.jpg'))['details'] if d['label'] == 'Prise de vue'], ['14 juillet 2019 à 09:08'])


def find(app):
    for params in ({}, {'item': 999999}, {'item': app.number('b/double.jpg')}):
        check(f'même nom, même heure, autre dossier : la bonne ({"item" in params and params["item"]})', app.rows('a/double.jpg', **params).get('Description'), 'celle de a')
    check('même nom, l’autre dossier', app.rows('b/double.jpg').get('Description'), 'celle de b')
    corrected = app.rows('a/corrigee.jpg')
    check('date corrigée dans Synology Photos : trouvée, date corrigée affichée', (corrected.get('Description'), corrected.get('Prise de vue')), ('date corrigée', '7 juin 2015 à 08:09'))
    check('sans date dans le fichier', app.rows('a/sans date.jpg').get('Description'), 'sans date')
    check('nom avec accents', app.rows('b/Été & co.jpg').get('Description'), 'accents')
    unknown = {'known': False, 'details': [], 'links': []}
    check('pas encore indexée : photo, puis dossier entier', [app.ask(view='info', path=p) for p in ('a/nouvelle.jpg', 'neuf/seule.jpg')], [unknown] * 2)
    app.restart()
    number = app.number('a/pleine.jpg')
    app.ask(view='info', path='a/pleine.jpg', item=number)
    check('numéro connu de la TV : aucune recherche dans le dossier', [c[1] for c in app.fake.calls if c[0].endswith('Browse.Item')], ['get'])


def links(app):
    app.restart()
    found = lambda path: sorted((l['id'], l['name']) for l in app.ask(view='info', path=path).get('links', []))
    fake = app.fake
    fake.tags_error = 120
    data = app.ask(view='info', path='a/pleine.jpg')
    check('liste des mots-clés refusée : infos reçues, avec les liens de la photo', (len(data.get('details', [])) > 5, [l['name'] for l in data.get('links', [])]), (True, ['mer', 'été']))
    app.ask(view='info', path='a/pleine.jpg')
    check('liste des mots-clés refusée : pas redemandée aussitôt', fake.count('GeneralTag'), 1)
    app.restart()
    check('mots-clés : ceux du fichier aussi, même avant d’avoir ouvert « Par mot-clé »', found('a/pleine.jpg'), [(1, 'mer'), (2, 'été'), (3, 'ailleurs')])
    app.ask(view='tags')
    check('mots-clés : autre casse ou inconnu de Synology Photos, sans lien', found('a/pleine.jpg'), [(1, 'mer'), (2, 'été'), (3, 'ailleurs')])
    written = next(d for d in json.loads(app.get(action='info', path='a/pleine.jpg'))['details'] if d['label'] == 'Mots-clés')
    check('mots-clés du fichier : un par un', written.get('tags'), ['mer', 'ailleurs', 'inconnu', 'Mer'])


def failures(app):
    fake = app.fake
    app.restart()
    app.rows('a/vide.jpg')  # connexion faite
    full = app.rows('a/pleine.jpg')
    fake.info_delay = 7
    start = time.time()
    code, data = app.request(view='info', path='a/pleine.jpg')
    check(f'réponse lente : abandon en 5 secondes au plus ({time.time() - start:.1f} s), avec un message', (code, bool(data.get('message')), time.time() - start < 5), (502, True, True))
    check('réponse lente : Explorer marche toujours', len(app.ask(view='tags').get('tags', [])), 3)
    fake.info_delay = 0
    for label, raw in (('panne', (500, 'panne')), ('réponse illisible', (200, '<html>'))):
        fake.raw = raw
        code, data = app.request(view='info', path='a/pleine.jpg')
        check(f'{label} : message', (code, bool(data.get('message'))), (502, True))
        check(f'{label} : infos du fichier toujours là', len(json.loads(app.get(action='info', path='a/pleine.jpg'))['details']) > 0, True)
        fake.raw = None
        check(f'{label} : tout repart aussitôt', (app.rows('a/pleine.jpg'), app.request(view='places')[0]), (full, 200))


def no_rating(app):
    """Le refus est retenu une journée : sur un cache à part."""
    fake = app.fake
    app.restart()
    full = app.rows('a/pleine.jpg')
    app.restart()
    fake.no_rating = True
    check('note refusée par Synology Photos : tout le reste est là', app.rows('a/pleine.jpg'), {k: v for k, v in full.items() if k != 'Note'})
    before = fake.count('Browse.Item', 'get')
    app.rows('a/vide.jpg')
    check('note refusée : une seule demande dès la deuxième photo', (before, fake.count('Browse.Item', 'get') - before), (2, 1))
    app.restart()


def slow_login(app):
    app.restart()
    app.fake.login_delay = 4.5
    found = [app.rows(p).get('Prise de vue') for p in ('a/pleine.jpg', 'a/vide.jpg', 'a/double.jpg')]
    check('connexion lente : infos reçues, une seule connexion pour trois photos', (None in found, app.fake.logins), (False, 1))
    app.restart()


def protection(app):
    for path in ('', 'a', '../a/pleine.jpg', 'a/../../x.jpg', 'absente.jpg', '/etc/passwd', '@eaDir/x.jpg'):
        check(f'chemin refusé : {path!r}', app.request(view='info', path=path)[0], 404)
    check('chemin en liste refusé', app.request(view='info', **{'path[]': 'a/pleine.jpg'})[0], 404)
    try:
        code = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://{app.base}/api.php?action=explore&view=info&path=a/pleine.jpg').status
    except urllib.error.HTTPError as error:
        code = error.code
    check('code PIN exigé', code, 401)
    app.restart()
    app.ask(view='info', path='a/pleine.jpg')
    stored = {n: open(os.path.join(app.cache, n), 'rb').read() for n in os.listdir(app.cache)}
    texts = ('corrigé', 'Camille', 'Boîtier', 'Ville fictive', 'pleine.jpg')
    check('informations : rien dans le cache', [(t, n) for n, c in stored.items() for t in texts if t.encode() in c or json.dumps(t)[1:-1].encode() in c], [])


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-infos-')
    app = None
    try:
        app = App(tmp, 'app')
        refused, leaks = [], []  # reset() vide les listes
        for test in (fields, find, links, failures, no_rating, slow_login, protection):
            test(app)
            refused += app.fake.refused
            leaks += app.fake.leaks
        check('lecture seulement, rien dans les adresses', (refused, leaks), ([], []))
    finally:
        if app:
            app.process.terminate()
        shutil.rmtree(tmp)
    print(f'\n{len(base.failures)} échec(s)' if base.failures else '\nTout est correct.')
    return 1 if base.failures else 0


if __name__ == '__main__':
    sys.exit(main())
