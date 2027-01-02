#!/usr/bin/env python3
"""Test automatique de la description et de la date données par Synology Photos quand le fichier n'en contient pas, côté NAS.

Usage : python3 tests/test-textes.py   (requiert PHP avec GD, exif et curl, et Pillow)
Données fictives, dans un dossier temporaire. L'affichage sur la TV est vérifié par test-ecran.py.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('infos', os.path.join(HERE, 'test-infos.py'))
infos = importlib.util.module_from_spec(spec)
spec.loader.exec_module(infos)
base = infos.base
check = base.check

NOTHING = {'description': '', 'taken': None}
MANY = 1200  # trois pages de 500


class App(infos.App):
    def fill(self):
        day = '2015-06-07 08:09:10'
        self.photo('a/texte.jpg', known=day, description='Un été à <b>Évian</b>')
        self.photo('a/sans texte.jpg', known=day)
        self.photo('a/automatique.jpg', known=day, description='SAMSUNG CAMERA PICTURES')
        self.photo('a/IMG_0001.jpg', known=day, description='img_0001.JPG')
        self.photo('a/0123.jpg', known=day, description='nom en chiffres')
        self.photo('a/Été & co.jpg', known=day, description='accents')
        self.photo('a/bizarre.jpg', known=day, description=['x'])
        self.photo('a/double.jpg', known=day, description='celle de a')
        self.photo('b/double.jpg', known='2016-01-02 03:04:05', description='celle de b')
        self.photo('a/inconnue.jpg', known=False)
        self.photo('neuf/seule.jpg', known=False)
        self.photo('c/autre.jpg', known=day, description='autre dossier')
        self.photo('grand/0000.jpg', known=day, description='première')
        self.photo(f'grand/{MANY - 1:04}.jpg', known=day, description='dernière')
        for i in range(1, MANY - 1):
            self.fake.add(f'grand/{i:04}.jpg', day)

    def text(self, path):
        return self.ask(view='caption', path=path)

    def lists(self):
        return self.fake.count('Browse.Item', 'list')


def fields(app):
    taken = '2015-06-07'
    check('texte et date, et rien d’autre', app.text('a/texte.jpg'), {'description': 'Un été à <b>Évian</b>', 'taken': taken})
    for label, path in (('sans description', 'sans texte'), ('description automatique d’un appareil', 'automatique'), ('description qui répète le nom du fichier', 'IMG_0001'), ('description inattendue', 'bizarre')):
        check(f'{label} : date seule', app.text(f'a/{path}.jpg'), {'description': '', 'taken': taken})
    check('nom fait de chiffres, nom avec accents', [app.text(p)['description'] for p in ('a/0123.jpg', 'a/Été & co.jpg')], ['nom en chiffres', 'accents'])
    check('même nom dans deux dossiers : chacun son texte', [app.text(p) for p in ('a/double.jpg', 'b/double.jpg')],
          [{'description': 'celle de a', 'taken': taken}, {'description': 'celle de b', 'taken': '2016-01-02'}])
    check('photo ou dossier pas encore indexés : rien, sans erreur', [app.request(view='caption', path=p) for p in ('a/inconnue.jpg', 'neuf/seule.jpg')], [(200, NOTHING)] * 2)


def speed(app):
    """Un diaporama ne doit pas faire une recherche par photo."""
    app.restart()
    for path in ('a/texte.jpg', 'a/sans texte.jpg', 'a/0123.jpg', 'a/inconnue.jpg', 'a/inconnue.jpg'):
        app.text(path)
    check('cinq demandes dans un dossier : une seule lecture', app.lists(), 1)
    app.restart()
    app.text('b/double.jpg')  # connexion faite
    before, found = app.lists(), []
    app.fake.delay = .3
    threads = [threading.Thread(target=lambda p=p: found.append(app.text(p).get('description'))) for p in ('a/texte.jpg', 'a/double.jpg', 'a/0123.jpg')]
    [t.start() for t in threads]
    [t.join() for t in threads]
    app.fake.delay = 0
    check('trois demandes en même temps : une seule lecture, trois réponses', (app.lists() - before, sorted(found)), (1, ['Un été à <b>Évian</b>', 'celle de a', 'nom en chiffres']))


def big(app):
    app.restart()
    last = f'grand/{MANY - 1:04}.jpg'
    check('dossier de 1 200 photos : la dernière aussi', (app.text(last)['description'], app.lists()), ('dernière', 3))
    app.restart()
    app.text('b/double.jpg')
    app.fake.delay = 1.6  # trop lent pour tout lire en une demande
    answers, longest = [], 0
    for _ in range(10):
        start = time.time()
        answers.append(app.text(last))
        longest = max(longest, time.time() - start)
        if 'pending' not in answers[-1]:
            break
    app.fake.delay = 0
    check(f'dossier lent : lu en plusieurs demandes, sans tout recommencer ({longest:.1f} s au plus)', (answers[0], answers[-1].get('description'), app.lists() <= 5, longest < 5), ({'pending': True}, 'dernière', True, True))


def changes(app):
    """Photo ajoutée, ou texte corrigé, dans Synology Photos."""
    app.restart()
    app.text('a/inconnue.jpg')
    app.fake.add('a/inconnue.jpg', '2017-01-01 00:00:00')
    app.fake.details[app.fake.items[-1][:2]] = {'description': 'arrivée depuis'}
    key = next(iter(k for k in app.fake.details if k[1] == 'texte.jpg'))
    app.fake.details[key]['description'] = 'corrigé'
    check('dossier déjà lu : pas relu aussitôt', (app.text('a/inconnue.jpg'), app.text('a/texte.jpg')['description']), (NOTHING, 'Un été à <b>Évian</b>'))
    age(app, 601)
    check('dix minutes après : photo nouvelle trouvée', app.text('a/inconnue.jpg')['description'], 'arrivée depuis')
    check('et texte corrigé', app.text('a/texte.jpg')['description'], 'corrigé')
    app.fake.details[key]['description'] = 'corrigé encore'
    age(app, 3601)
    check('une heure après : texte relu', app.text('a/texte.jpg')['description'], 'corrigé encore')


def age(app, seconds):
    for name in os.listdir(app.cache):
        if name.endswith('.php') and not name.endswith('.session.php'):
            os.utime(os.path.join(app.cache, name), (time.time() - seconds,) * 2)


def failures(app):
    fake = app.fake
    app.restart()
    app.text('b/double.jpg')
    fake.delay = 7
    start = time.time()
    code, data = app.request(view='caption', path='a/texte.jpg')
    check(f'réponse lente : abandon en 5 secondes au plus ({time.time() - start:.1f} s)', (code, 'description' in data, time.time() - start < 5), (502, False, True))
    start = time.time()
    code = app.request(view='caption', path='c/autre.jpg')[0]
    check('photo suivante : refus immédiat, sans attendre à son tour', (code, time.time() - start < 1), (502, True))
    check('texte déjà connu : toujours donné', app.text('b/double.jpg').get('description'), 'celle de b')
    fake.delay = 0
    check('Explorer et les infos marchent toujours', (app.request(view='tags')[0], app.rows('a/texte.jpg').get('Prise de vue')), (200, '7 juin 2015 à 08:09'))
    age(app, 61)
    check('une minute après : nouvel essai', app.text('a/texte.jpg').get('taken'), '2015-06-07')
    for label, raw in (('panne', (500, 'panne')), ('réponse illisible', (200, '<html>'))):
        app.restart()
        app.text('b/double.jpg')
        fake.raw = raw
        code, data = app.request(view='caption', path='a/texte.jpg')
        fake.raw = None
        check(f'{label} : message, rien de gardé, Explorer marche', (code, bool(data.get('message')), app.request(view='places')[0]), (502, True, 200))
        age(app, 61)
        check(f'{label} : tout repart une minute après', app.text('a/texte.jpg').get('taken'), '2015-06-07')
    app.restart()
    app.text('b/double.jpg')
    fake.raw = (200, '{"success":true,"data":{}}')
    check('réponse vide : comme un dossier inconnu, sans erreur', app.request(view='caption', path='a/texte.jpg'), (200, NOTHING))
    fake.raw = None
    age(app, 601)
    check('réponse vide : texte retrouvé dix minutes après', app.text('a/texte.jpg').get('taken'), '2015-06-07')


def protection(app):
    for path in ('', 'a', '../a/texte.jpg', 'absente.jpg', '/etc/passwd', '@eaDir/x.jpg'):
        check(f'chemin refusé : {path!r}', app.request(view='caption', path=path)[0], 404)
    check('chemin en liste refusé', app.request(view='caption', **{'path[]': 'a/texte.jpg'})[0], 404)
    try:
        code = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://{app.base}/api.php?action=explore&view=caption&path=a/texte.jpg').status
    except urllib.error.HTTPError as error:
        code = error.code
    check('code PIN exigé', code, 401)
    app.restart()
    app.text('a/0123.jpg')
    stored = {n: open(os.path.join(app.cache, n), 'rb').read() for n in os.listdir(app.cache)}
    holders = [n for n, c in stored.items() if b'nom en chiffres' in c]
    check('cache : textes dans un seul fichier, illisible depuis le navigateur', (len(holders), [n.endswith('.php') and stored[n].startswith(b'<?php') for n in holders]), (1, [True]))
    check('cache : aucun nom de photo', [n for n, c in stored.items() if b'0123.jpg' in c], [])


def order(app):
    """La date de Synology Photos s'affiche, mais le tri garde ses propres règles."""
    names = lambda: [p['path'] for p in json.loads(app.get(action='list', path='a', sort='date'))['photos']]
    app.forget()
    before = names()
    app.text('a/texte.jpg')
    check('tri du dossier inchangé', names(), before)


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-textes-')
    app = None
    try:
        app = App(tmp, 'app')
        refused, leaks = [], []  # reset() vide les listes
        for test in (fields, speed, big, failures, protection, order, changes):
            test(app)
            refused += app.fake.refused
            leaks += app.fake.leaks
            app.fake.reset()
        check('lecture seulement, rien dans les adresses', (refused, leaks), ([], []))
    finally:
        if app:
            app.process.terminate()
        shutil.rmtree(tmp)
    print(f'\n{len(base.failures)} échec(s)' if base.failures else '\nTout est correct.')
    return 1 if base.failures else 0


if __name__ == '__main__':
    sys.exit(main())
