#!/usr/bin/env python3
"""Test automatique de la recherche par lieu, par mot-clé, par personne et par texte.

Usage : python3 tests/test-recherche.py        API (requiert PHP avec GD, exif et curl, et Pillow)
        python3 tests/test-recherche.py --tv [texte]   écran de la TV (requiert en plus Node et Playwright)
Les deux peuvent être lancés en même temps. Données fictives, dans un dossier temporaire.
"""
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
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('test_api', os.path.join(HERE, 'test-api.py'))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
check = base.check

TEXT = 'l’été d\'Anaïs "à" la mer & 100 %'  # description, avec tout ce qui peut mal passer
CITIES = 520  # plus qu'une page de 500
ALL = 90      # mot-clé posé sur toutes les photos


class App(base.Server):
    """Application complète, reliée à un faux Synology Photos."""

    def __init__(self, tmp, name):
        self.photos = os.path.join(tmp, name + '-photos')
        private = os.path.join(tmp, name + '-prive')
        os.mkdir(self.photos)
        os.mkdir(private)
        self.fake = base.FakeSynology()
        with open(os.path.join(private, 'compte.txt'), 'w') as f:
            f.write('identifiant=lecture\nmot_de_passe=secret\n')
        super().__init__(tmp, name, self.photos, workers=8, settings=(
            f"'synology_account' => '{private}/compte.txt', 'synology_port' => {self.fake.server_port}, 'synology_https_port' => 1"))
        web = os.path.join(base.ROOT, 'web')
        for file in os.listdir(web):
            shutil.copy(os.path.join(web, file), os.path.dirname(self.cache))
        self.fill()

    def add(self, path, when, exists=True):
        full = os.path.join(self.photos, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if exists:
            base.make_photo(full, size=(40, 30))
        self.fake.add(path, when)

    def fill(self):
        fake = self.fake
        # Évian : 25 photos dans 3 dossiers, une vidéo, une photo disparue, une cachée.
        lake = [f'lac{i % 3}/{i:02}.jpg' for i in range(25)]
        for i, path in enumerate(lake):
            self.add(path, f'2020-03-{i + 1:02} 10:00:00')
        self.add('lac0/film.mp4', '2020-03-10 11:00:00')
        self.add('lac0/disparue.jpg', '2020-03-11 11:00:00', exists=False)
        self.add('@eaDir/cachee.jpg', '2020-03-12 11:00:00')
        self.lake = lake[::-1]
        self.add('paris/tour.jpg', '2021-01-01 10:00:00')
        self.add('paris/ranch.jpg', '2022-01-01 10:00:00')
        self.add('divers/vacances.jpg', '2023-01-01 10:00:00')
        self.add('divers/clip.mp4', '2023-01-02 10:00:00')
        ids = {v: k for k, v in fake.folders.items()}
        fake.descriptions[(ids['/divers'], 'vacances.jpg')] = TEXT
        place = lambda *args, **kwargs: fake.group('geocoding', *args, **kwargs)
        place(5, 'Zurich', ['divers/vacances.jpg'], country='Suisse', first_level='Zurich')
        place(1, 'Paris', ['paris/tour.jpg'], country='France', first_level='Île-de-France')
        place(2, 'Paris', ['paris/ranch.jpg'], country='États-Unis', first_level='Texas')
        place(3, 'Évian', lake + ['lac0/film.mp4', 'lac0/disparue.jpg', '@eaDir/cachee.jpg'], country='France', first_level='Haute-Savoie')
        place(4, 'Eze', ['paris/tour.jpg'], country='France')
        place(8, 'Fort', ['paris/tour.jpg'], country='France')
        place(6, 'Nulle part', country='France')
        place(7, '<b>L’Aigle</b>', ['paris/tour.jpg'], country='France')
        for i in range(CITIES):
            place(1000 + i, f'Ville {i:03}', count=1, country='France')  # vides entre-temps
        tag = lambda *args, **kwargs: fake.group('general_tag', *args, **kwargs)
        tag(3, 'école', ['divers/vacances.jpg'])
        tag(1, 'Eau', lake[:2])
        tag(2, 'Vide')
        tag(4, 'Zoo', ['divers/clip.mp4'])
        tag(ALL, 'Tout', [fake.folders[f].lstrip('/') + '/' + n for f, n, _ in fake.items])

        person = lambda *args, **kwargs: fake.group('person', *args, **kwargs)
        person(3, 'Zoé', ['paris/tour.jpg'])
        person(21, 'Camille', lake[:12])
        person(22, 'Camille', ['paris/ranch.jpg'])
        person(23, 'Élodie', ['divers/vacances.jpg', 'divers/clip.mp4', 'lac0/disparue.jpg', '@eaDir/cachee.jpg'])
        person(24, '<b>Bob</b>', ['paris/tour.jpg', 'paris/ranch.jpg'])
        person(25, '', lake)
        person(26, 'Masquée', lake, show=False)
        person(27, 'Sans photo')
        person(28, 'Vidéo seule', ['divers/clip.mp4'])

    def request(self, body=None, **params):
        """(code HTTP, réponse) ; avec body, demande POST en JSON."""
        url = f'http://{self.base}/api.php?' + urllib.parse.urlencode({'action': 'explore', **params})
        try:
            with self.opener.open(url, None if body is None else json.dumps(body).encode()) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            text = error.read()
            try:
                return error.code, json.loads(text)
            except ValueError:
                return error.code, {'error': f'réponse illisible {text[:80]!r}'}

    def ask(self, **params):
        return self.request(**params)[1]

    def search(self, text, offset=0, limit=10):
        return self.request({'text': text, 'offset': offset, 'limit': limit}, view='search')

    def forget(self):
        for name in os.listdir(self.cache):
            if re.fullmatch(r'[0-9a-f]{64}(\.session)?\.php', name):
                os.unlink(os.path.join(self.cache, name))

    def restart(self):
        self.fake.reset()
        self.forget()

    def everything(self, text=None, **params):
        names, offset = [], 0
        for _ in range(20):
            data = self.ask(view='photos', offset=offset, limit=10, **params) if text is None else self.search(text, offset)[1]
            if 'photos' not in data:
                return data.get('error', data)
            if len(data['photos']) > 10:
                return 'page trop longue'
            names += [photo['path'] for photo in data['photos']]
            offset = data.get('next')
            if offset is None:
                return names
        return 'sans fin'


def test_lists(app):
    fake = app.fake
    places = app.ask(view='places').get('places', [])
    names = [place['name'] for place in places]
    check('lieux : tous, au-delà de 500, sans les vides', (len(places), 'Nulle part' in names), (7 + CITIES, False))
    plain = [n for n in names if not n.startswith(('Ville', '<b>'))]
    check('lieux : ordre alphabétique, É avec E', [n.split()[0].rstrip(',') for n in plain], ['Évian', 'Eze', 'Fort', 'Paris', 'Paris', 'Zurich'])
    twins = [n for n in names if n.startswith('Paris')]
    check('lieux : homonymes distingués', (len(set(twins)), all(len(n) > 5 for n in twins)), (2, True))
    check('lieux : nom unique laissé seul', 'Fort' in names, True)
    found = {place['id']: place for place in places}
    check('lieux : numéro et nombre', (found.get(3, {}).get('name'), found.get(3, {}).get('count')), ('Évian', 28))
    tags = app.ask(view='tags').get('tags', [])
    check('mots-clés : ordre, nombre, sans les vides', [(t['id'], t['name'], t['count']) for t in tags],
          [(1, 'Eau', 2), (3, 'école', 1), (ALL, 'Tout', len(fake.items)), (4, 'Zoo', 1)])
    before = (fake.count('Geocoding'), fake.count('GeneralTag'))
    app.ask(view='places')
    app.ask(view='tags')
    check('listes gardées en cache', (min(before) > 0, (fake.count('Geocoding'), fake.count('GeneralTag'))), (True, before))

    # Cache de plus d'une heure : relu.
    for name in os.listdir(app.cache):
        if re.fullmatch(r'[0-9a-f]{64}\.php', name):
            os.utime(os.path.join(app.cache, name), (time.time() - 3700,) * 2)
    app.ask(view='places')
    check('lieux : relus après une heure', fake.count('Geocoding') > before[0] > 0, True)

    saved = fake.groups
    fake.groups = {'geocoding': {}, 'general_tag': {}, 'person': {}}
    app.restart()
    check('aucun lieu, aucun mot-clé, aucune personne', (app.ask(view='places'), app.ask(view='tags'), app.ask(view='people')), ({'places': []}, {'tags': []}, {'people': []}))
    fake.groups = saved
    app.restart()


def test_photos(app):
    fake = app.fake
    check('lieu : récentes d’abord, sans vidéo, ni disparue, ni cachée', app.everything(place=3), app.lake)
    check('lieu : homonymes, photos séparées', (app.everything(place=1), app.everything(place=2)), (['paris/tour.jpg'], ['paris/ranch.jpg']))
    check('mot-clé', app.everything(tag=1), ['lac1/01.jpg', 'lac0/00.jpg'])
    check('mot-clé : vidéo seulement', app.everything(tag=4), [])
    check('mot-clé posé sur toutes les photos : accepté', len(app.everything(tag=ALL)), 28)
    check('lieu : vide entre-temps', app.everything(place=1000), [])
    check('lieu : inconnu', app.ask(view='photos', place=999999).get('photos', []), [])
    cover = app.ask(view='cover', place=3).get('cover') or {}
    check('lieu : couverture, photo la plus récente', cover.get('path'), app.lake[0])
    count = fake.count('Item')
    app.ask(view='cover', place=3)
    check('lieu : couverture gardée en cache', (count > 0, fake.count('Item')), (True, count))
    check('mot-clé : couverture', (app.ask(view='cover', tag=3).get('cover') or {}).get('path'), 'divers/vacances.jpg')
    check('couverture : lieu et mot-clé de même numéro', (app.ask(view='cover', tag=1).get('cover') or {}).get('path'), 'lac1/01.jpg')
    check('mot-clé : sans couverture possible', app.ask(view='cover', tag=4), {'cover': None})
    for view in ('photos', 'cover'):
        for bad in ({'place': '1 OR 1'}, {'place': ''}, {'place': -1}, {'place': '1.5'}, {'place': 10 ** 30}, {'place[]': 1},
                    {'tag': 'Eau'}, {'tag': '[1]'}, {'place': 1, 'tag': 1}):
            code, data = app.request(view=view, **bad)
            check(f'{view} : valeur refusée {bad}', (code, data.get('error')), (400, 'bad_request'))
    for kind in ('place', 'tag'):
        app.restart()
        fake.ignore_group = True
        check(f'{kind} : filtre ignoré par Synology Photos, rien n’est montré', app.ask(view='photos', **{kind: 3}).get('error'), 'unexpected')
        check(f'{kind} : filtre ignoré, pas de couverture', app.ask(view='cover', **{kind: 3}).get('error'), 'unexpected')
    app.restart()
    shutil.move(os.path.join(app.photos, 'paris'), os.path.join(app.photos, 'ailleurs'))
    check('lieu : dossier déplacé', app.everything(place=1), [])
    shutil.move(os.path.join(app.photos, 'ailleurs'), os.path.join(app.photos, 'paris'))
    app.restart()


def test_people(app):
    fake = app.fake
    people = app.ask(view='people').get('people', [])
    names = [one['name'] for one in people]
    check('personnes : nommées seulement, ordre alphabétique, É avec E', [n for n in names if 'Camille' not in n], ['<b>Bob</b>', 'Élodie', 'Vidéo seule', 'Zoé'])
    twins = [n for n in names if n.startswith('Camille')]
    check('personnes : homonymes numérotés', (len(twins), len(set(twins)), any('2' in n for n in twins)), (2, 2, True))
    check('personnes : numéro et nombre, rien d’autre', {one['id']: one['count'] for one in people} | {'clés': sorted({k for one in people for k in one})},
          {3: 1, 21: 12, 22: 1, 23: 4, 24: 2, 28: 1, 'clés': ['count', 'id', 'name']})
    count = fake.count('Person')
    app.ask(view='people')
    check('personnes : gardées en cache', (count > 0, fake.count('Person')), (True, count))
    for name in os.listdir(app.cache):
        if re.fullmatch(r'[0-9a-f]{64}\.php', name):
            os.utime(os.path.join(app.cache, name), (time.time() - 3700,) * 2)
    app.ask(view='people')
    check('personnes : relues après une heure', fake.count('Person') > count, True)

    check('personne : récentes d’abord, par pages', app.everything(person=21), app.lake[-12:])
    check('personne : homonyme, ses propres photos', app.everything(person=22), ['paris/ranch.jpg'])
    check('personne : sans vidéo, ni disparue, ni cachée', app.everything(person=23), ['divers/vacances.jpg'])
    check('personne : inconnue', app.ask(view='photos', person=999999).get('photos', []), [])
    check('personne : couverture', (app.ask(view='cover', person=21).get('cover') or {}).get('path'), 'lac2/11.jpg')
    check('couverture : personne et mot-clé de même numéro', ((app.ask(view='cover', person=3).get('cover') or {}).get('path'), (app.ask(view='cover', tag=3).get('cover') or {}).get('path')),
          ('paris/tour.jpg', 'divers/vacances.jpg'))
    check('personne : sans couverture possible', app.ask(view='cover', person=28), {'cover': None})
    for view in ('photos', 'cover'):
        for bad in ({'person': '1 OR 1'}, {'person': ''}, {'person': -1}, {'person': '1.5'}, {'person': 10 ** 30}, {'person[]': 1}, {'person': 'Zoé'}, {'person': 21, 'tag': 1}, {'person': 21, 'place': 1}):
            code, data = app.request(view=view, **bad)
            check(f'{view} : valeur refusée {bad}', (code, data.get('error')), (400, 'bad_request'))
    # Une personne sans nom ou masquée n'est pas proposée ; son numéro, deviné, ne doit rien donner de plus.
    app.restart()
    fake.ignore_group = True
    check('personne : filtre ignoré par Synology Photos, rien n’est montré', app.ask(view='photos', person=21).get('error'), 'unexpected')
    check('personne : filtre ignoré, pas de couverture', app.ask(view='cover', person=21).get('error'), 'unexpected')
    for refusal in (105, 120, 801, 803):
        app.restart()
        fake.person_error = refusal
        code, data = app.request(view='people')
        check(f'personnes refusées (code {refusal}) : message clair', (code, data.get('error'), bool(data.get('message'))), (502, 'people_denied', True))
        check(f'personnes refusées (code {refusal}) : le reste d’Explorer marche', (len(app.ask(view='tags').get('tags', [])), app.everything(place=1)), (4, ['paris/tour.jpg']))
    app.restart()
    fake.photos_error = 120
    check('personnes : panne générale', app.request(view='people')[0], 502)
    app.restart()
    writes = [call for call in fake.calls if call[0].endswith('Person') and call[1] != 'list']
    check('personnes : lecture seulement', writes, [])


def test_search(app):
    fake = app.fake
    sent = lambda: [call[2].get('keyword') for call in fake.calls if call[0].endswith('Search')]
    check('texte : accents, apostrophes et guillemets', app.everything(TEXT), ['divers/vacances.jpg'])
    check('texte : transmis tel quel', [json.loads(k) for k in sent()][:1], [TEXT])
    count = len(sent())
    check('vérification du jour : déjà faite, gardée en cache', (app.ask(view='search_check'), len(sent())), ({'ready': True}, count))
    check('texte : trouvé dans un nom de fichier', app.everything('vacances'), ['divers/vacances.jpg'])
    check('texte : trouvé par le lieu, récentes d’abord, par pages', app.everything('Évian'), app.lake)
    check('texte : accents significatifs, comme dans Synology Photos', app.everything('Evian'), [])
    check('texte : espaces de bord retirés', app.everything('  Évian '), app.lake)
    nothing, hidden = app.search('introuvable')[1], app.search('clip')[1]
    answer = lambda data: (data.get('photos'), data.get('next'), data.get('ignored'))
    check('texte : aucun résultat', answer(nothing), ([], None, 0))
    check('texte : résultats non affichables, signalés', answer(hidden), ([], None, 1))
    ignored, offset = 0, 0
    while offset is not None:
        data = app.search('Évian', offset)[1]
        ignored, offset = ignored + data.get('ignored', 0), data.get('next')
    check('texte : vidéo, photo disparue et photo cachée comptées une fois', ignored, 3)
    for text in ('', ' ', 'a', ' a ', 'é', 'a' * 81, 'é' * 81, 42, None, ['ab'], {'a': 'b'}, True, 'deux\nlignes', 'nul\0', 'tab\tulation'):
        fake.calls.clear()
        code, data = app.search(text)
        check(f'texte refusé {str(text)[:12]!r} ({len(str(text))})', (code, data.get('error'), sent()), (400, 'bad_request', []))
    for text in ('ab', 'éé', 'a' * 80, 'é' * 80):
        check(f'texte accepté {text[:4]!r} ({len(text)})', app.search(text)[0], 200)
    url = f'http://{app.base}/api.php?action=explore&view=search'
    for label, data in (('vide', b''), ('illisible', b'{"text":'), ('UTF-8 incorrect', b'{"text":"\xff\xfe\xfd"}'), ('liste', b'["Evian"]')):
        try:
            code = app.opener.open(url, data).status
        except urllib.error.HTTPError as error:
            code = error.code
        check(f'texte : demande {label} refusée', code, 400)
    fake.calls.clear()
    check('texte : refusé dans l’adresse', (app.request(view='search', text='vacances')[0], sent()), (405, []))
    try:
        code = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, b'{"text":"vacances"}').status
    except urllib.error.HTTPError as error:
        code = error.code
    check('texte : code PIN exigé', (code, sent()), (401, []))

    app.restart()
    secret = 'zzyzx été'
    app.search(secret)
    app.search('vacances')
    files = {n: open(os.path.join(app.cache, n), 'rb').read() for n in os.listdir(app.cache)}
    forms = [f.encode() for f in (secret, json.dumps(secret)[1:-1], urllib.parse.quote(secret), 'vacances')]
    check('texte : jamais dans le cache', [n for n, content in files.items() if any(f in content or f in n.encode() for f in forms)], [])

    app.restart()
    fake.ignore_keyword = True
    shown = app.search('introuvable')[1]
    check('texte : ignoré par Synology Photos, rien n’est montré', (shown.get('photos'), shown.get('error')), (None, 'unexpected'))

    app.restart()
    fake.photos_error = 120
    check('texte : panne', app.search('vacances')[1].get('error'), 'unexpected')
    app.restart()
    app.ask(view='tags')
    fake.search_delay = 12
    start = time.time()
    code, data = app.search('vacances')
    check('texte : arrêt après 10 secondes, avec un message', (code, bool(data.get('message')), 9 < time.time() - start < 11.5), (502, True, True))
    fake.search_delay = 0
    check('texte : une recherche trop lente ne bloque pas les lieux', len(app.ask(view='places').get('places', [])), 7 + CITIES)

    # Premier texte de la journée : la vérification du filtre ne doit pas allonger l'attente.
    app.restart()
    app.ask(view='tags')
    fake.search_delay = 6
    start = time.time()
    code, _ = app.search('Évian')
    check(f'texte : réponse en moins de 11 secondes, même la première fois (code {code}, {time.time() - start:.1f} s)', time.time() - start < 11, True)
    fake.search_delay = 1
    found = {}
    threads = [threading.Thread(target=lambda t=text: found.update({t: app.search(t)[1]})) for text in ('Évian', 'vacances', 'ranch')]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check('texte : recherches simultanées, chacune son résultat', [[p['path'] for p in found[t].get('photos', [])[:1]] for t in ('Évian', 'vacances', 'ranch')],
          [['lac0/24.jpg'], ['divers/vacances.jpg'], ['paris/ranch.jpg']])


def slow_case(tmp, name, run):
    """Cas lent, avec sa propre application : plusieurs à la fois."""
    app = App(tmp, name)
    try:
        run(app)
        check(f'{name} : lecture seulement', (app.fake.refused, app.fake.leaks), ([], []))
    except Exception as error:
        check(f'{name} : test mené au bout', repr(error), 'oui')
    finally:
        app.process.terminate()


def slow_without_session(app):
    app.fake.search_delay = 12
    start = time.time()
    code, data = app.search('vacances')
    check('lent, sans session : arrêt après 10 secondes', (code, bool(data.get('message')), 9 < time.time() - start < 11.5), (502, True, True))
    app.fake.search_delay = 0
    check('lent, sans session : les lieux répondent juste après', len(app.ask(view='places').get('places', [])), 7 + CITIES)


def slow_check(app):
    app.fake.search_delay = 12
    start = time.time()
    code, _ = app.request(view='search_check')
    check('vérification lente : arrêt après 10 secondes', (code, 9 < time.time() - start < 11.5), (502, True))
    app.fake.search_delay = 0
    check('vérification lente : les lieux répondent juste après', len(app.ask(view='places').get('places', [])), 7 + CITIES)
    check('vérification lente : la recherche suivante aboutit', app.everything('vacances'), ['divers/vacances.jpg'])


def many_videos(app):
    for i in range(1500):
        app.fake.add(f'films/soiree{i:04}.mp4', '2015-01-01 10:00:00')
    app.search('vacances')
    app.fake.delay = .1
    offset, ignored, longest = 0, 0, 0
    while offset is not None:
        start = time.time()
        data = app.search('soiree', offset)[1]
        longest = max(longest, time.time() - start)
        offset, ignored = data.get('next'), ignored + data.get('ignored', 0)
    check(f'1500 vidéos : chaque demande rend la main (au plus {longest:.1f} s)', longest < 5.5, True)
    check('1500 vidéos : toutes comptées, recherche menée au bout', ignored, 1500)


SLOW = {'sans-session': slow_without_session, 'verification': slow_check, 'videos': many_videos}


def test_protection(app):
    """Après tous les autres tests."""
    anonymous = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for view in ('places', 'tags', 'people', 'search_check'):
        try:
            code = anonymous.open(f'http://{app.base}/api.php?action=explore&view={view}').status
        except urllib.error.HTTPError as error:
            code = error.code
        check(f'{view} : code PIN exigé', code, 401)
    app.ask(view='places')
    app.ask(view='people')
    app.ask(view='cover', place=3)
    stored = [n for n in os.listdir(app.cache) if re.fullmatch(r'[0-9a-f]{64}(\.session)?\.php', n)]
    check('cache illisible par le navigateur', (len(stored) > 2, b''.join(anonymous.open(f'http://{app.base}/cache/{n}').read() for n in stored)), (True, b''))
    check('lecture seulement, rien dans les adresses', (app.fake.refused, app.fake.leaks), ([], []))


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-recherche-')
    app = None
    try:
        app = App(tmp, 'app')
        if '--tv' in sys.argv:
            big = [f'grand/{i:03}.jpg' for i in range(230)]
            for i, path in enumerate(big):
                app.add(path, f'2010-01-01 {i // 60:02}:{i % 60:02}:00')
            app.fake.group('general_tag', 5, 'Grand', big)
            return subprocess.run(['node', os.path.join(HERE, 'test-recherche-tv.js'), f'http://{app.base}/', *sys.argv[2:]]).returncode
        slow = [threading.Thread(target=slow_case, args=(tmp, name, run)) for name, run in SLOW.items()]
        [t.start() for t in slow]
        refused = []  # reset() vide la liste
        for test in (test_lists, test_photos, test_people, test_search):
            test(app)
            refused += app.fake.refused
        app.fake.refused = refused
        [t.join() for t in slow]
        test_protection(app)
    finally:
        if app:
            app.process.terminate()
        shutil.rmtree(tmp)
    print(f'\n{len(base.failures)} échec(s)' if base.failures else '\nTout est correct.')
    return 1 if base.failures else 0


if __name__ == '__main__':
    sys.exit(main())
