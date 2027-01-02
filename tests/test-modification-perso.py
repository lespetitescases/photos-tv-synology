#!/usr/bin/env python3
"""Test automatique de la modification des textes dans l'espace personnel : réglage, photos de la personne seulement,
contrôle du fichier, pannes, session, et rien de personnel gardé sur le NAS.

Usage : python3 tests/test-modification-perso.py [groupe…]      API (mêmes besoins que test-modification.py)
        python3 tests/test-modification-perso.py --tv [texte]   écran de la TV (requiert en plus Node, Playwright et openssl)
Comptes et photos fictifs, dans un dossier temporaire.
"""
import http.server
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
spec = importlib.util.spec_from_file_location('modification', os.path.join(HERE, 'test-modification.py'))
modification = importlib.util.module_from_spec(spec)
spec.loader.exec_module(modification)
personnel, base, faux_fichiers, TEXT = modification.personnel, modification.base, modification.faux_fichiers, modification.TEXT
check, ALICE, BRUNO = base.check, personnel.ALICE, personnel.BRUNO
SUSPENDED = 'modifications-personnelles-suspendues.txt'
NEW_ASKS = ('SYNO.Foto.Browse.GeneralTag', 'SYNO.Foto.Download')


class App(personnel.App):
    def __init__(self, tmp, name, settings="'personal_edit' => true,", **options):
        super().__init__(tmp, name, settings=settings, **options)
        self.files = os.path.join(tmp, name + '-homes')
        self.fake.allow_personal_writing(self.files)
        for path in ('un', 'deux', 'trois'):
            self.photo(f'Essai/{path}.jpg')
        self.photo('Bruno/lui.jpg', user=BRUNO)

    def full(self, path):
        return os.path.join(self.files, self.item(path)['file'])

    def item(self, path):
        return next(u['items'][self.ids[path]] for u in self.fake.users.values() if self.ids[path] in u['items'])

    def photo(self, path, text='', tags=(), user=ALICE, file=None, **more):
        """file : (description, mots-clés) du fichier, s'ils sont différents."""
        relative = os.path.join('compte' + str(self.fake.users[user]['id']), path)
        full = os.path.join(self.files, relative)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if path.endswith(('.jpg', '.heic', '.mp4')):
            base.make_photo(full, size=(40, 30), ifd={0x9003: '2020:07:02 10:00:00'})
            modification.distinct(full, path)
        else:
            base.Image.new('RGB', (40, 30), (len(path), 90, 30)).save(full)
        faux_fichiers.write_texts(full, *(file or (text, tags)))
        self.ids[path] = self.fake.add_personal(user, path, '2020-07-02 10:00:00', file=relative, description=text, tags=list(tags), **more)
        return full

    def texts(self, path):
        """[(description, mots-clés) de Synology Photos, ceux du fichier]"""
        item = self.item(path)
        found = faux_fichiers.read_texts(self.full(path))
        if path.endswith('.jpg'):
            return [(item['description'], sorted(item['tags'])), (found['exif'], sorted(found['tags']))]
        described = re.search(r'<dc:description>.*?<rdf:li[^>]*>([^<]*)<', found['xmp'], re.S)
        return [(item['description'], sorted(item['tags'])), (described.group(1) if described else '', sorted(re.findall(r'<rdf:li>([^<]*)</rdf:li>', found['xmp'])))]

    def sent(self, method=None):
        return sum(1 for name, _ in self.fake.writes if method in (None, name))

    def suspended(self):
        return os.path.exists(os.path.join(self.cache, SUSPENDED))

    def asked(self):
        """Fonctions demandées à Synology Photos."""
        return {c[0] for c in self.fake.calls}


class Tv(personnel.Tv):
    def __init__(self, app, user=ALICE):
        super().__init__(app)
        if user:
            self.login(user, app.fake.users[user]['password'])

    def info(self, path):
        code, data = self.ask('edit', {'id': self.app.ids.get(path, path)})
        return data.get('edit') or (code, data.get('error'))

    def allowed(self, path):
        found = self.info(path)
        return found.get('allowed') if isinstance(found, dict) else found

    def send_save(self, path, **body):
        code, self.last = self.ask('save', {'id': self.app.ids.get(path, path), **body})
        return self.last.get('result') or (code, self.last.get('error'))

    def save(self, path, new, old=None):
        return self.send_save(path, old=self.app.item(path).get('description', '') if old is None else old, new=new)

    def tag(self, path, add=(), remove=()):
        return self.send_save(path, add=list(add), remove=list(remove))


def without_setting(app):
    """Réglage absent ou mal écrit : l'espace personnel d'avant."""
    tv = Tv(app, None)
    for label, value in (('absent', None), ('false', 'false'), ('1', '1'), ('« true » en texte', "'true'"), ('null', 'null')):
        name = os.path.join(os.path.dirname(app.cache), 'config.php')
        text = open(name).read()
        if value:
            open(name, 'w').write(text.replace("'synology_account'", f"'personal_edit' => {value}, 'synology_account'"))
        app.fake.calls.clear()
        answers = [tv.login()[1], tv.ask('status')[1], tv.ask('alive', {})[1]]
        check(f'réglage {label} : connexion et état comme avant', [sorted(a) for a in answers], [['idle_left', 'open', 'root', 'total_left']] * 3)
        tv.ask('folders')
        tv.ask('photos', folder=app.item('Essai/un.jpg')['folder'], limit=50)
        check(f'réglage {label} : modification refusée', [tv.ask('edit', {'id': app.ids['Essai/un.jpg']})[0], tv.save('Essai/un.jpg', 'x')[0], tv.ask('tags')[0]], [404] * 3)
        check(f'réglage {label} : aucune demande nouvelle, aucune écriture', (app.asked() & set(NEW_ASKS), app.fake.writes), (set(), []))
        open(name, 'w').write(text)
    check('sans réglage : aucun fichier de modification', [n for n in app.stored() if 'edit' in n or 'modif' in n], [])


def write(app):
    fake, tv = app.fake, Tv(app)
    check('annoncé à la connexion, à l’état et à la prolongation', [d.get('editable') for d in (tv.login()[1], tv.ask('status')[1], tv.ask('alive', {})[1])], [True] * 3)
    full = app.full('Essai/un.jpg')
    with open(full, 'ab') as f:
        f.write(b'DONNEES DU TELEPHONE')
    image = faux_fichiers.image_data(full)
    others = {p: open(app.full(p), 'rb').read() for p in ('Essai/deux.jpg', 'Essai/trois.jpg', 'Bruno/lui.jpg')}
    check('infos', tv.info('Essai/un.jpg'), {'allowed': True, 'unlocked': True, 'copy': False, 'writes_file': True, 'description': '', 'file_description': '', 'tags': []})
    check('description : enregistrée des deux côtés', (tv.save('Essai/un.jpg', f' {TEXT} '), tv.last['message'], tv.last['description'], app.texts('Essai/un.jpg')), ('saved', 'Enregistré.', TEXT, [(TEXT, [])] * 2))
    check('une seule écriture, sur une seule photo', fake.writes, [('set', {'id': [app.ids['Essai/un.jpg']], 'description': TEXT})])
    check('infos aussitôt à jour', (tv.info('Essai/un.jpg')['description'], tv.info('Essai/un.jpg')['file_description']), (TEXT, TEXT))
    check('texte inchangé : aucune écriture', (tv.save('Essai/un.jpg', TEXT), app.sent()), ('same', 1))
    check('changé ailleurs : refusé, texte actuel donné', (tv.save('Essai/un.jpg', 'x', old='ancien'), tv.last.get('description'), app.sent()), ((409, 'conflict'), TEXT, 1))
    check('mots-clés : ajoutés en une fois, description gardée', (tv.tag('Essai/un.jpg', ['mer', 'Été', 'MER']), app.texts('Essai/un.jpg'), app.sent('add_tag')), ('saved', [(TEXT, ['mer', 'Été'])] * 2, 1))
    check('mot-clé connu, autres majuscules : réutilisé', (tv.tag('Essai/deux.jpg', ['ÉTÉ']), app.texts('Essai/deux.jpg')), ('saved', [('', ['Été'])] * 2))
    check('mot-clé retiré', (tv.tag('Essai/un.jpg', remove=['mer']), app.texts('Essai/un.jpg')), ('saved', [(TEXT, ['Été'])] * 2))
    check('description effacée', (tv.save('Essai/un.jpg', ''), app.texts('Essai/un.jpg')), ('saved', [('', ['Été'])] * 2))
    check('image et données ajoutées intactes', faux_fichiers.image_data(full) == image, True)
    check('autres photos intactes', [p for p in others if p != 'Essai/deux.jpg' and open(app.full(p), 'rb').read() != others[p]], [])
    app.photo('Essai/seul.jpg', file=('du fichier', ['ancien', 'commun']), tags=['commun'])
    check('texte du fichier seulement : montré', [tv.info('Essai/seul.jpg')[k] for k in ('description', 'file_description', 'tags')],
          ['', 'du fichier', [{'name': 'commun', 'synology': True, 'file': True}, {'name': 'ancien', 'synology': False, 'file': True}]])
    check('texte du fichier seulement : jamais perdu', (tv.tag('Essai/seul.jpg', remove=['commun']), app.texts('Essai/seul.jpg')), ('saved', [('du fichier', ['ancien'])] * 2))
    for name in ('image.png', 'image.webp', 'image.gif'):
        app.photo(f'Essai/{name}')
    check('PNG : enregistré des deux côtés', (tv.save('Essai/image.png', 'un texte'), tv.tag('Essai/image.png', ['mer']), app.texts('Essai/image.png')), ('saved', 'saved', [('un texte', ['mer'])] * 2))
    for name in ('image.webp', 'image.gif'):
        before = open(app.full(f'Essai/{name}'), 'rb').read()
        check(f'{name} : annoncé, puis dans Synology Photos seulement', (tv.info(f'Essai/{name}')['writes_file'], tv.save(f'Essai/{name}', 'x'), 'Ce format' in tv.last['message'], app.item(f'Essai/{name}')['description'], open(app.full(f'Essai/{name}'), 'rb').read() == before),
              (False, 'saved_photos_only', True, 'x', True))
    big = app.photo('Essai/annexes.jpg')
    with open(big, 'rb') as f:
        data = f.read()
    with open(big, 'wb') as f:
        f.write(data[:2] + (b'\xff\xfe\xff\xff' + b'c' * 65533) * 20 + data[2:])
    check('informations annexes de plus de 1 Mo : modifiable', (tv.allowed('Essai/annexes.jpg'), tv.save('Essai/annexes.jpg', 'x')), (True, 'saved'))
    check('jamais une fonction de l’espace partagé', [a for a in app.asked() if 'FotoTeam' in a], [])


def not_mine(app):
    """Alice est administratrice : DSM la laisserait écrire partout."""
    fake, tv = app.fake, Tv(app)
    app.photo('Essai/partagee.jpg', owner=fake.users[BRUNO]['id'])
    app.photo('Essai/inconnu.jpg', owner=None)
    app.photo('Essai/iphone.heic')
    app.photo('Essai/video.mp4')
    app.photo('Essai/absente.jpg')
    os.unlink(app.full('Essai/absente.jpg'))
    block = lambda space: f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:P="{space}" P:V="1"/></rdf:RDF></x:xmpmeta>'.encode()
    faux_fichiers.add_xmp(app.photo('Essai/animee.jpg'), block('http://ns.google.com/photos/1.0/camera/'))
    faux_fichiers.add_xmp(app.photo('Essai/hdr.jpg'), block('http://ns.adobe.com/hdr-gain-map/1.0/'))
    with open(app.photo('Essai/coupee.jpg'), 'r+b') as f:
        f.truncate(os.fstat(f.fileno()).st_size // 2)
    for path in ('Essai/partagee.jpg', 'Essai/inconnu.jpg', 'Essai/video.mp4'):
        check(f'{path}, pas à elle ou vidéo : refusé', (tv.info(path), tv.save(path, 'x'), tv.tag(path, ['x'])), ((403, 'not_editable'),) * 3)
    check('photo d’un autre compte, ou inconnue : introuvable', [f(p)[0] for p in ('Bruno/lui.jpg', 424242) for f in (tv.info, lambda p: tv.send_save(p, old='', new='x'))], [404] * 4)
    for path in ('Essai/iphone.heic', 'Essai/animee.jpg', 'Essai/hdr.jpg', 'Essai/absente.jpg'):
        check(f'{path} : ni commande, ni message, ni écriture', (tv.info(path), tv.save(path, 'x')[0] >= 400), ({'allowed': False}, True))
    check('fichier incomplet : jamais écrit', tv.save('Essai/coupee.jpg', 'x'), (403, 'not_editable'))
    with open(app.photo('Essai/geante.jpg'), 'ab') as f:
        f.truncate(41 * 1024 * 1024)
    fake.calls.clear()
    check('plus de 40 Mo : ni commande, ni fichier demandé', (tv.info('Essai/geante.jpg'), tv.save('Essai/geante.jpg', 'x'), 'SYNO.Foto.Download' in app.asked()), ({'allowed': False}, (403, 'not_editable'), False))
    for bad in ('1', -1, 0, [app.ids['Essai/un.jpg']], True, None, 1.5, 10 ** 30):
        check(f'numéro refusé {bad!r}', [tv.ask(v, {'id': bad, 'old': '', 'new': 'x'})[0] for v in ('edit', 'save')], [400, 400])
    for label, body in (('texte de deux lignes', {'old': '', 'new': 'a\nb'}), ('sans ancien texte', {'new': 'x'}), ('mot-clé avec une virgule', {'add': ['a,b']}), ('rien', {}), ('texte trop long', {'old': '', 'new': 'x' * 1001})):
        check(f'{label} : refusé', tv.send_save('Essai/un.jpg', **body)[0], 400)

    def change(**more):
        """Changement entre la lecture du fichier et l'écriture."""
        fake.on_download = lambda item: (item.update(more), setattr(fake, 'on_download', None))
    change(owner=fake.users[BRUNO]['id'])
    check('passée à quelqu’un d’autre juste avant l’écriture : refusé', tv.save('Essai/un.jpg', 'x'), (403, 'not_editable'))
    change(description='changée ailleurs')
    check('changée juste avant l’écriture : refusé', tv.save('Essai/deux.jpg', 'x'), (409, 'edit_busy'))
    fake.on_download = None
    fake.me_id = False
    old = Tv(app)
    check('personne sans numéro connu, comme une session ouverte avant la mise à jour : rien de modifiable, lecture intacte', (old.info('Essai/trois.jpg'), old.save('Essai/trois.jpg', 'x'), old.reads()), ((403, 'not_editable'),) * 2 + (True,))
    check('rien écrit, rien d’arrêté', (fake.writes, app.suspended()), ([], False))


def requests(app):
    """Qui peut demander : mêmes règles que le reste de l'espace personnel."""
    tv = Tv(app)
    body = {'id': app.ids['Essai/un.jpg'], 'old': '', 'new': 'x'}
    closed, no_pin = Tv(app, None), personnel.Tv(app, pin=False)
    no_pin.cookies = {k: v for k, v in tv.cookies.items() if k != 'photos_tv'}
    app.fake.calls.clear()
    for label, who, options, code in (('en http', tv, {'https': False}, 403), ('autre site', tv, {'headers': {'Origin': 'https://ailleurs.example'}}, 403), ('sans origine connue', tv, {'headers': {'Origin': 'null'}}, 403),
                                      ('formulaire', tv, {'headers': {'Content-Type': 'application/x-www-form-urlencoded'}}, 400), ('sans connexion', closed, {}, 401), ('sans code PIN', no_pin, {}, 401)):
        check(f'{label} : refusé', [who.ask(v, body, **options)[0] for v in ('edit', 'save')], [code] * 2)
    check('mots-clés sans connexion, sans code PIN ou en http : refusé', [closed.ask('tags')[0], no_pin.ask('tags')[0], tv.ask('tags', https=False)[0]], [401, 401, 403])
    check('en GET : refusé', [tv.ask(v, id=body['id'], old='', new='x')[0] for v in ('edit', 'save')], [405] * 2)
    check('pas du JSON, ou trop long : refusé', [tv.ask('save', b)[0] for b in (b'{', b'3', json.dumps({**body, 'x': 'y' * 20000}).encode())], [400] * 3)
    check('rien demandé à Synology Photos', app.fake.calls, [])
    app.later(601)
    check('dix minutes sans action : refusé', tv.ask('save', body)[0], 401)
    check('rien écrit', app.fake.writes, [])


def damaged(app):
    """L'image change pendant l'écriture, et aucune copie n'existe."""
    fake, tv = app.fake, Tv(app)
    fake.after_write = faux_fichiers.damage
    check('image abîmée : message et arrêt', (tv.save('Essai/un.jpg', 'texte prive'), bool(tv.last.get('message')), app.suspended()), ((409, 'suspended'), True, True))
    fake.after_write = None
    text = open(os.path.join(app.cache, SUSPENDED)).read()
    check('fichier d’arrêt : explique, sans rien de personnel', (len(text) > 100, [w for w in ('Essai', 'un.jpg', 'texte prive', ALICE, str(app.ids['Essai/un.jpg'])) if w in text]), (True, []))
    check('ensuite, tout est refusé', (tv.allowed('Essai/deux.jpg'), tv.info('Essai/deux.jpg')['reason'], tv.save('Essai/deux.jpg', 'x'), app.sent()), (False, 'suspended', (409, 'suspended'), 1))
    check('lecture toujours possible', tv.reads(), True)
    other = Tv(app, BRUNO)
    check('aussi pour les autres personnes', other.save('Bruno/lui.jpg', 'x'), (409, 'suspended'))
    os.unlink(os.path.join(app.cache, SUSPENDED))
    check('fichier supprimé à la main : tout repart', other.save('Bruno/lui.jpg', 'x'), 'saved')


def unreadable(app):
    """Fichier coupé, vide, réparé plus tard, ou impossible à relire après une modification."""
    fake, tv = app.fake, Tv(app)
    whole = {}

    def cut(path, keep=.5):
        with open(path, 'rb') as f:
            whole[path] = f.read()
        with open(path, 'wb') as f:
            f.write(whole[path][:int(len(whole[path]) * keep)])

    def repaired(path):
        cut(path)
        threading.Timer(4, lambda: open(path, 'wb').write(whole[path])).start()
    fake.after_write = repaired
    check('fichier coupé, puis entier 4 secondes après : enregistré, sans arrêt', (tv.save('Essai/un.jpg', 'x'), app.suspended()), ('saved', False))
    fake.after_write = lambda path: setattr(fake, 'no_download', True)
    check('fichier impossible à relire : dit, sans arrêt', (tv.save('Essai/deux.jpg', 'x'), 'pas pu être contrôlé' in tv.last.get('message', ''), app.suspended()), ('late', True, False))
    fake.no_download = False
    for label, change in (('coupé', cut), ('vide', lambda path: cut(path, 0))):
        path = f'Essai/{label}.jpg'
        app.photo(path)
        fake.after_write = change
        start = time.time()
        check(f'fichier {label} : arrêt', (tv.save(path, 'x'), app.suspended()), ((409, 'suspended'), True))
        check(f'fichier {label} : réponse en moins de 20 secondes ({time.time() - start:.0f} s)', time.time() - start < 20, True)
        if app.suspended():
            os.unlink(os.path.join(app.cache, SUSPENDED))


def failures(app):
    fake, tv = app.fake, Tv(app)
    for path in ('a', 'b', 'c', 'd', 'e', 'f', 'g'):
        app.photo(f'Essai/{path}.jpg')
    fake.write_error = {'set': 803}
    check('refus : dit, avec le code', (tv.save('Essai/a.jpg', 'x'), '803' in tv.last['message'], app.texts('Essai/a.jpg')), ((502, 'refused'), True, [('', [])] * 2))
    fake.write_error, fake.write_list = {}, {'set': 1}
    check('liste d’erreurs : refusé', tv.save('Essai/a.jpg', 'x'), (502, 'refused'))
    fake.write_ignored = ('set',)
    check('« réussi » sans rien écrire : jamais annoncé comme enregistré', tv.save('Essai/a.jpg', 'x'), (502, 'refused'))
    check('la consultation continue', tv.reads(), True)
    fake.write_ignored, fake.write_list = (), {'add_tag': 1}
    check('mot-clé refusé une fois : un seul nouvel essai', (tv.tag('Essai/a.jpg', ['mer']), app.texts('Essai/a.jpg'), app.sent('add_tag')), ('saved', [('', ['mer'])] * 2, 2))
    fake.write_list = {'add_tag': 9}
    check('mot-clé créé, jamais ajouté : dit', (tv.tag('Essai/b.jpg', ['port']), 'port' in tv.last['message']), ((502, 'tag_not_added'), True))
    fake.write_list, fake.write_error = {}, {'set': 803}
    check('une partie seulement : dit, avec l’état relu', (tv.send_save('Essai/c.jpg', add=['mer'], old='', new='x'), tv.last.get('tags'), tv.last.get('description')), ((502, 'partial'), ['mer'], ''))
    fake.write_error, fake.write_lost = {}, ('set',)
    fake.writes.clear()
    check('réponse perdue, mais enregistré : relu, une seule écriture', (tv.save('Essai/d.jpg', 'x'), app.sent()), ('saved', 1))
    fake.write_ignored = ('set',)
    check('réponse perdue, rien d’enregistré : une seule écriture', (tv.save('Essai/e.jpg', 'x'), app.sent()), ((502, 'unsure'), 2))
    fake.write_lost = fake.write_ignored = ()
    fake.file_delay = 4
    check('fichier modifié 4 secondes après : attendu', (tv.save('Essai/f.jpg', 'x'), app.texts('Essai/f.jpg')), ('saved', [('x', [])] * 2))
    fake.file_delay, fake.write_files = 0, False
    start = time.time()
    check('fichier jamais modifié : dit', (tv.save('Essai/g.jpg', 'x'), 'pas encore' in tv.last['message']), ('late', True))
    check(f'fichier jamais modifié : moins de 20 secondes ({time.time() - start:.0f} s)', time.time() - start < 20, True)
    check('aucun arrêt', app.suspended(), False)


def together(app):
    fake, tv = app.fake, Tv(app)
    fake.write_delay, found = 1, []
    threads = [threading.Thread(target=lambda p=p: found.append(Tv.save(tv_copy(app, tv), p, 'x'))) for p in ('Essai/un.jpg', 'Essai/deux.jpg')]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check('deux à la fois : une seule écrit, l’autre est prévenue', (sorted(map(str, found)), app.sent()), (["(409, 'edit_busy')", 'saved'], 1))


def tv_copy(app, tv):
    copy = Tv(app, None)
    copy.cookies = dict(tv.cookies)
    return copy


def session(app):
    """Session fermée pendant une modification."""
    fake, tv = app.fake, Tv(app)
    fake.before_write = lambda method: fake.sessions.clear()
    code = tv.save('Essai/un.jpg', 'x')
    check('fermée par DSM pendant l’écriture : jamais annoncé comme enregistré, une seule écriture', (code in ((401, 'personal_closed'), (502, 'unsure')), app.sent(), app.suspended()), (True, 1, False))
    fake.before_write = None
    check('ensuite : reconnexion demandée, jamais automatique', (tv.ask('edit', {'id': app.ids['Essai/un.jpg']})[0], tv.save('Essai/deux.jpg', 'x')[0], tv.open(), fake.open_sessions(ALICE)), (401, 401, False, []))
    tv.login()
    check('reconnexion : ce qui avait été enregistré se voit', tv.info('Essai/un.jpg')['description'], 'x')
    fake.sessions.clear()
    check('fermée par DSM avant : rien écrit', (tv.save('Essai/deux.jpg', 'x'), app.sent()), ((401, 'personal_closed'), 1))
    tv.login()
    fake.write_delay, found = 1.5, []
    late = tv_copy(app, tv)
    thread = threading.Thread(target=lambda: found.append(late.save('Essai/trois.jpg', 'x')))
    thread.start()
    time.sleep(.8)
    start = time.time()
    tv.ask('close', {})
    spent = time.time() - start
    thread.join()
    check(f'fermée sur la TV pendant l’écriture : sans attendre ({spent:.1f} s), et elle le reste', (spent < 1.5, late.reads(), tv.reads(), fake.open_sessions(ALICE)), (True, False, False, []))
    check('fermée sur la TV : aucun arrêt, une seule écriture de plus', (app.suspended(), app.sent()), (False, 2))


def secrecy(app):
    """Rien de personnel dans le cache, les journaux ou les adresses."""
    tv = Tv(app)
    before = set(app.stored())
    app.photo('Essai/Nom Prive.jpg', text='ancien prive', tags=['cle privee'])
    tv.info('Essai/Nom Prive.jpg')
    tv.ask('tags')
    tv.save('Essai/Nom Prive.jpg', 'nouveau prive')
    tv.tag('Essai/Nom Prive.jpg', ['autre privee'])
    app.fake.write_error = {'set': 803}
    tv.save('Essai/Nom Prive.jpg', 'refuse prive')
    words = ('Nom Prive', 'ancien prive', 'cle privee', 'nouveau prive', 'autre privee', 'refuse prive', 'Essai')
    check('pendant la session : aucune trace', app.traces(*words), [])
    added = {n: c for n, c in app.stored().items() if n not in before}
    check('seul fichier ajouté : un verrou vide', added, {'personal-edit.lock': b''})
    tv.ask('close', {})
    check('après : aucune trace', (app.traces(*words), personnel.leftovers(app, tv)), ([], []))
    log = open(app.log).read() if os.path.exists(app.log) else ''
    check('journal de PHP vide', log, '')
    answer = Tv(app).send('personal', {'id': app.ids['Essai/un.jpg']}, view='edit')
    check('réponses : à ne pas garder', 'no-store' in (answer[1].get('Cache-Control') or ''), True)


def spaces(app):
    """Espace partagé et espaces personnels : ni mots-clés, ni réglages en commun."""
    fake = app.fake
    fake.group('general_tag', 1, 'mot partage', ['partage/commune.jpg'])
    fake.add_personal(BRUNO, 'Bruno/b.jpg', '2020-01-01 10:00:00', tags=['mot de bruno'])
    tv = Tv(app)
    names = lambda who: sorted(t['name'] for t in who.ask('tags')[1]['tags'])
    explorer = lambda: [t['name'] for t in json.loads(tv.send('explore', view='tags')[2])['tags']]
    check('chacun ses mots-clés', (names(tv), explorer()), (['<i>mer</i>', 'secret'], ['mot partage']))
    check('même nom que dans l’espace partagé : créé ici seulement', (tv.tag('Essai/un.jpg', ['Mot Partage']), names(tv), explorer(), fake.groups['general_tag'][1]['items']), ('saved', ['<i>mer</i>', 'Mot Partage', 'secret'], ['mot partage'], {fake.key('partage/commune.jpg')}))
    other = Tv(app, BRUNO)
    check('autre personne : ses mots-clés et ses photos seulement', (names(other), other.info('Essai/un.jpg')[0], other.save('Bruno/lui.jpg', 'x')), (['mot de bruno'], 404, 'saved'))
    check('l’espace partagé reste en lecture seule', json.loads(tv.send('edit', view='status')[2]), {'editable': False})
    for i in range(600):
        fake.personal_tag(fake.users[BRUNO], f'n{i:03}')
    check('plus de 500 mots-clés : tous donnés', len(names(other)), 601)


def alone(app):
    tv = Tv(app)
    check('sans compte d’application : modifiable quand même', (tv.allowed('Essai/un.jpg'), tv.save('Essai/un.jpg', 'x'), tv.tag('Essai/un.jpg', ['mer']), app.texts('Essai/un.jpg')), (True, 'saved', 'saved', [('x', ['mer'])] * 2))


GROUPS = {'sans-reglage': without_setting, 'ecriture': write, 'pas-a-moi': not_mine, 'demandes': requests, 'image-changee': damaged, 'illisible': unreadable, 'pannes': failures, 'ensemble': together,
          'session': session, 'secret': secrecy, 'deux-espaces': spaces, 'sans-compte': alone}
OPTIONS = {'sans-reglage': {'settings': ''}, 'sans-compte': {'explorer': False}}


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
    app = App(tmp, 'tv', settings=f"'personal_edit' => true, 'edit_folders' => ['partage'], 'edit_hash' => '{modification.hashed(modification.CODE)}',")
    try:
        web = os.path.join(base.ROOT, 'web')
        for name in os.listdir(web):
            shutil.copy(os.path.join(web, name), os.path.dirname(app.cache))
        app.fake.allow_writing(app.photos, **{'/': True})
        app.fake.group('general_tag', 1, 'commun partage', ['partage/commune.jpg'])
        app.photo('Essai/seul.jpg', text='de Synology', file=('du fichier', ['ancien']))
        app.photo('Essai/avant.jpg', text='avant')
        app.photo('Essai/autre.jpg', owner=77)
        app.photo('Essai/image.webp')
        app.photo('Essai/iphone.heic')
        app.photo('Essai/mots.jpg', tags=['commun perso'])
        app.fake.add_personal(BRUNO, 'Bruno/mots.jpg', '2020-07-02 10:00:00', tags=['commun bruno'])

        class Control(http.server.BaseHTTPRequestHandler):
            """Ce que contiennent vraiment Synology Photos et le fichier ; « set » change un réglage du faux serveur."""
            def log_message(self, *args):
                pass

            def do_POST(self):
                asked = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                for key, value in asked.get('set', {}).items():
                    setattr(app.fake, key, value)
                if asked.get('closed'):
                    app.fake.sessions = {k: v for k, v in app.fake.sessions.items() if v == 'lecture'}
                if asked.get('suspend') is not None:
                    path = os.path.join(app.cache, SUSPENDED)
                    open(path, 'w').close() if asked['suspend'] else os.unlink(path)
                body = json.dumps({'texts': app.texts(asked['path']) if 'path' in asked else None, 'sent': app.sent()}).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        control = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Control)
        threading.Thread(target=control.serve_forever, daemon=True).start()
        cert = [os.path.join(tmp, n) for n in ('cle.pem', 'certificat.pem')]
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', cert[0], '-out', cert[1], '-days', '2', '-subj', '/CN=essai'], check=True, capture_output=True)
        people = json.dumps({name: app.fake.users[name]['password'] for name in (ALICE, BRUNO)})
        code = subprocess.run(['node', os.path.join(HERE, 'test-modification-perso-tv.js'), app.base, *cert, f'http://127.0.0.1:{control.server_port}/', people, modification.CODE, *sys.argv[2:]]).returncode
        words = ('Essai', 'mon texte', 'de Synology', 'commun perso', 'texte en cours')
        check('écran : rien d’autre demandé à Synology Photos, aucune trace sur le NAS', (app.fake.refused, app.fake.leaks, app.traces(*words), app.suspended()), ([], [], [], False))
        return code or (1 if base.failures else 0)
    finally:
        app.process.terminate()


def main():
    tmp = tempfile.mkdtemp(prefix='photos-tv-modification-perso-')
    try:
        subprocess.run(['gcc', '-shared', '-fPIC', '-o', os.path.join(tmp, 'horloge.so'), os.path.join(HERE, 'horloge.c')], check=True)
        if '--tv' in sys.argv:
            return screens(tmp)
        names = list(sys.argv[1:] or GROUPS)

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
