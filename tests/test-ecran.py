#!/usr/bin/env python3
"""Test de l'écran de la TV : page du code PIN, diaporama qui recommence au début, infos en deux parties, mots-clés, texte et date affichés.

Usage : python3 tests/test-ecran.py [texte]   (requiert PHP avec GD, exif et curl, Pillow, Node et Playwright)
Données fictives, dans un dossier temporaire. L'heure de la page est simulée : les durées sont exactes, sans attendre.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('recherche', os.path.join(HERE, 'test-recherche.py'))
recherche = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recherche)
base = recherche.base


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-ecran-')
    app = None
    try:
        app = recherche.App(tmp, 'app')
        today = time.strftime('%m-%d')
        for year in (2012, 2016, 2020):  # bissextiles : le 29 février existe
            app.add(f'jours/{year}.jpg', f'{year}-{today} 10:00:00')
        app.add('seule/unique.jpg', '2011-06-01 10:00:00')
        for i in range(12):  # plus d'une page de 10
            app.add(f'douze/{i:02}.jpg', f'2009-05-01 10:{i:02}:00')
            os.utime(os.path.join(app.photos, f'douze/{i:02}.jpg'), (1331204400,) * 2)  # date du fichier : 8 mars 2012
        for name in ('0', '1', '2', 'sous/3'):
            app.add(f'mixte/{name}.jpg', '2007-05-01 10:00:00')
        for i in range(3):
            app.add(f'arbre/a/{i}.jpg', f'2008-05-01 10:{i:02}:00')
            app.add(f'arbre/b/{i}.jpg', f'2008-06-01 10:{i:02}:00')
        app.fake.group('person', 40, 'Douze', [f'douze/{i:02}.jpg' for i in range(12)])
        big = [f'grand/{i:03}.jpg' for i in range(230)]
        for i, path in enumerate(big):
            app.add(path, f'2010-01-01 {i // 60:02}:{i % 60:02}:00')
        app.fake.group('general_tag', 5, 'Grand', big)
        code = subprocess.run(['node', os.path.join(HERE, 'test-ecran-tv.js'), f'http://{app.base}/', *sys.argv[1:]]).returncode
        base.check('écran : lecture seulement, rien dans les adresses', (app.fake.refused, app.fake.leaks), ([], []))
        return code or (1 if base.failures else 0)
    finally:
        if app:
            app.process.terminate()
        shutil.rmtree(tmp)


if __name__ == '__main__':
    sys.exit(main())
