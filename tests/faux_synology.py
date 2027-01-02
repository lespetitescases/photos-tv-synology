"""Faux serveur Synology Photos, avec des données fictives : connexion, éléments par date, dossiers, mois,
lieux, mots-clés, personnes et recherche par texte.

Espace personnel : d'autres comptes, chacun avec ses dossiers et ses photos, voir add_user().
Noms et formes des réponses SYNO.Foto.* : ceux d'un vrai Synology Photos, sauf gps, address, rating et description, supposés.

Ne répond qu'aux fonctions de lecture utilisées par l'application ; toute autre demande est notée dans « refused ».
L'écriture d'une description et de mots-clés n'existe qu'après allow_writing(). Comme le vrai, il répond alors
« réussi » même sans droit sur le dossier, sans rien changer, et un mot-clé encore sans photo peut changer de numéro.
Dans l'espace personnel, elle n'existe qu'après allow_personal_writing(), et modifie toute photo demandée : empêcher
d'écrire chez quelqu'un d'autre est le travail de l'application.
"""
import http.server
import io
import json
import os
import threading
import time
import urllib.parse
from calendar import timegm

import faux_fichiers

ACCOUNT = 'lecture'


# Fonctions de l'espace personnel, toutes de lecture.
PERSONAL = {'SYNO.Foto.Browse.Folder': ('get', 'list', 'count'), 'SYNO.Foto.Browse.Item': ('count', 'get', 'list', 'list_with_filter'),
            'SYNO.Foto.Browse.Timeline': ('get',), 'SYNO.Foto.Thumbnail': ('get',)}
# Dans l'espace personnel, seulement après allow_personal_writing().
PERSONAL_EDIT = ('SYNO.Foto.Browse.GeneralTag list 1', 'SYNO.Foto.Download download 1')
PERSONAL_WRITES = ('SYNO.Foto.Browse.Item set 2', 'SYNO.Foto.Browse.Item add_tag 1', 'SYNO.Foto.Browse.Item remove_tag 1', 'SYNO.Foto.Browse.GeneralTag create 1')
WRITES = ('SYNO.FotoTeam.Browse.Item set 2', 'SYNO.FotoTeam.Browse.Item add_tag 1', 'SYNO.FotoTeam.Browse.Item remove_tag 1', 'SYNO.FotoTeam.Browse.GeneralTag create 1')
FIRST_ITEM = 500  # numéro de la première photo partagée
SIZES = {'sm': 240, 'm': 320, 'xl': 1280}


def stamp(text):
    return timegm(time.strptime(text, '%Y-%m-%d %H:%M:%S'))


class FakeSynology(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=0):
        super().__init__(('127.0.0.1', port), Handler)
        self.password = 'secret'
        self.folders = {}     # id -> chemin dans l'espace partagé
        self.items = []       # (dossier, nom, heure)
        # id -> {name, country, first_level, count, items, show} ; items : ensemble de (dossier, nom)
        self.groups = {'geocoding': {}, 'general_tag': {}, 'person': {}}
        self.descriptions = {}  # (dossier, nom) -> texte
        self.details = {}       # (dossier, nom) -> champs de « additional », ou de la photo elle-même
        self.photos = None      # dossier des photos, quand l'écriture est permise
        self.rights = {}        # dossier -> droit de modifier ; vaut pour ses sous-dossiers, comme « / » pour tout
        self.users = {}         # comptes de l'espace personnel, gardés par reset()
        self.personal_photos = None  # dossier des fichiers personnels, quand leur écriture est permise
        self.reset()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def reset(self):
        self.calls = []       # (api, méthode, paramètres sans mot de passe)
        self.refused = []
        self.leaks = []       # mot de passe ou jeton vu dans une adresse
        self.logins = 0
        self.sessions = {}    # jeton -> compte
        self.answers = []     # codes rendus aux connexions
        self.login_error_for = {}  # compte -> code d'erreur
        self.personal_error = 0
        self.personal_delay = 0
        self.login_error = 0
        self.admin = False
        self.photos_error = 0
        self.person_error = 0       # personnes refusées, le reste marche
        self.no_rating = False      # note inconnue de cette version : toute la demande est refusée
        self.info_delay = 0
        self.tags_error = 0         # liste des mots-clés refusée
        self.ignore_folder = False  # espace personnel : dossier demandé sans effet avec la version 2
        self.only_first_range = False
        self.ignore_many = False
        self.ignore_time = False
        self.ignore_group = False   # lieu ou mot-clé demandé sans effet
        self.ignore_keyword = False  # texte demandé sans effet
        self.search_delay = 0
        self.delay = 0
        self.login_delay = 0
        self.me_delay = 0
        self.writes = []      # (méthode, paramètres) des écritures reçues
        self.rights_raw = None     # valeur donnée à la place du champ des droits ; 'absent' : champ retiré
        self.rights_delay = 0
        self.write_delay = 0
        self.write_error = {}      # méthode -> code d'erreur
        self.write_list = {}       # méthode -> nombre de réponses « réussies » avec une liste d'erreurs, sans rien écrire
        self.write_ignored = ()    # méthodes acceptées sans effet
        self.write_lost = ()       # méthodes exécutées, mais dont la réponse se perd
        self.write_files = True    # False : Synology Photos à jour, fichier jamais modifié
        self.file_delay = 0        # secondes avant la modification du fichier
        self.apply_delay = 0       # secondes entre la réponse « réussi » et l'effet, fichier compris
        self.after_write = None    # appelée avec le chemin du fichier modifié, par exemple pour l'abîmer
        self.before_write = None   # appelée avec la méthode, juste avant l'écriture
        self.renumber = False      # un mot-clé encore sans photo change de numéro à chaque lecture de la liste
        self.me_id = True          # False : numéro de la personne absent de la réponse
        self.no_download = False   # fichiers personnels impossibles à relire
        self.on_download = None    # appelée avec la photo personnelle dont le fichier vient d'être demandé
        self.raw = None       # (code HTTP, texte) à la place de toute réponse
        self.auth_json = True

    def handle_error(self, request, client_address):
        pass  # l'application n'attend plus une réponse trop lente

    def add(self, path, when):
        folder, _, name = ('/' + path).rpartition('/')
        folder = folder or '/'
        ids = {v: k for k, v in self.folders.items()}
        if folder not in ids:
            ids[folder] = len(self.folders) + 1
            self.folders[ids[folder]] = folder
        self.items.append((ids[folder], name, stamp(when)))

    def add_user(self, name, password, admin=False, otp=None, space=True):
        """Compte personnel. otp : code à 6 chiffres exigé ; space : espace personnel activé."""
        place = len(self.users)
        # Numéros propres à chacun : premier dossier, personne et mots-clés.
        self.users[name] = {'password': password, 'admin': admin, 'otp': otp, 'space': space, 'id': 2 + place, 'root': 1 + 1000 * place,
                            'folders': {1 + 1000 * place: (0, '/')}, 'items': {}, 'tags': {}}

    def add_personal(self, user, path, when, **more):
        """Photo ou vidéo de l'espace personnel ; renvoie son numéro. more : description, gps, rating, tags, color, missing."""
        folders, parent, full = self.users[user]['folders'], self.users[user]['root'], ''
        for part in path.split('/')[:-1]:
            full += '/' + part
            known = [k for k, v in folders.items() if v[1] == full]
            if not known:
                known = [max(folders) + 1]
                folders[known[0]] = (parent, full)
            parent = known[0]
        # Numéros propres à chaque compte : un mélange entre deux comptes se voit.
        number = 1000 * (list(self.users).index(user) + 1) + len(self.users[user]['items'])
        self.users[user]['items'][number] = {'folder': parent, 'name': path.rpartition('/')[2], 'time': stamp(when), 'owner': self.users[user]['id'], **more}
        for name in more.get('tags', ()):
            self.personal_tag(self.users[user], name)
        return number

    def personal_tag(self, user, name):
        """Numéro d'un mot-clé de cet espace, créé s'il manque."""
        if name not in user['tags']:
            user['tag_count'] = user.get('tag_count', 0) + 1
            user['tags'][name] = user['root'] * 10 + user['tag_count']
        return user['tags'][name]

    def allow_personal_writing(self, photos):
        """photos : dossier des fichiers ; celui d'une photo est donné par « file », relatif à ce dossier."""
        self.personal_photos = photos

    def personal_file(self, item):
        path = self.personal_photos and item.get('file') and os.path.join(self.personal_photos, item['file'])
        return path if path and os.path.exists(path) else None

    def write_personal(self, user, method, params):
        if method == 'create':
            return {'tag': {'id': self.personal_tag(user, params['name']), 'name': params['name'], 'item_count': 0}}
        errors = []
        names = {number: name for name, number in user['tags'].items()}
        for number in params['id']:
            item = user['items'].get(number)
            if item is None or any(one not in names for one in params.get('tag', ())):
                errors.append({'id': number, 'code': 120})
                continue
            if method == 'set':
                item['description'] = params['description']
            wanted = {names[one] for one in params.get('tag', ())}
            tags = set(item.get('tags', ()))
            item['tags'] = sorted(tags | wanted if method == 'add_tag' else tags - wanted)
            for name in wanted:
                if not any(name in i.get('tags', ()) for i in user['items'].values()):
                    del user['tags'][name]
            path = self.personal_file(item)
            if path and self.write_files:
                write = lambda path=path, item=item: self.write_path(path, (item.get('description', ''), item['tags']))
                threading.Timer(self.file_delay, write).start() if self.file_delay else write()
        return {'error_list': errors}

    def allow_writing(self, photos, **rights):
        """photos : dossier des fichiers ; rights : {'/dossier': True} avec **."""
        self.photos, self.rights = photos, rights

    def can_write(self, folder):
        """Droit du dossier le plus proche, en remontant."""
        while folder not in self.rights and folder != '/':
            folder = folder.rpartition('/')[0] or '/'
        return self.rights.get(folder, False)

    def text(self, path):
        """(description, mots-clés) connus pour cette photo."""
        return self.texts(self.key(path))

    def key(self, path):
        folder, _, name = ('/' + path).rpartition('/')
        return ({v: k for k, v in self.folders.items()}[folder or '/'], name)

    def texts(self, key):
        return (self.details.get(key, {}).get('description', self.descriptions.get(key, '')),
                sorted(g['name'] for g in self.groups['general_tag'].values() if key in g['items']))

    def tag_number(self, name):
        return next((n for n, g in self.groups['general_tag'].items() if g['name'] == name), None)

    def new_number(self):
        self.last_number = max([getattr(self, 'last_number', 0), *self.groups['general_tag']]) + 1
        return self.last_number

    def write(self, method, params):
        """Exécute une écriture ; renvoie la réponse."""
        tags = self.groups['general_tag']
        if method == 'create':
            number = self.tag_number(params['name'])
            if number is None:
                number = self.new_number()
                tags[number] = {'name': params['name'], 'items': set(), 'count': 0}
            return {'tag': {'id': number, 'name': params['name'], 'item_count': 0}}
        errors = []
        for number in params['id']:
            if not 0 <= number - FIRST_ITEM < len(self.items):
                errors.append({'id': number, 'code': 120})
                continue
            key = self.items[number - FIRST_ITEM][:2]
            if not self.can_write(self.folders[key[0]]):
                continue  # « réussi », sans rien écrire
            if method == 'set':
                self.details.setdefault(key, {})['description'] = params['description']
            elif any(one not in tags for one in params['tag']):
                errors += [{'id': number, 'code': 120}]
                continue
            for one in params.get('tag', ()):
                tags[one]['items'] = tags[one]['items'] | {key} if method == 'add_tag' else tags[one]['items'] - {key}
                tags[one]['count'] = len(tags[one]['items'])
                if not tags[one]['items']:
                    del tags[one]  # comme le vrai : un mot-clé retiré de sa dernière photo disparaît
            if self.write_files:
                threading.Timer(self.file_delay, self.write_file, (key,)).start() if self.file_delay else self.write_file(key)
        return {'error_list': errors}

    def write_file(self, key):
        path = os.path.join(self.photos, self.folders[key[0]].lstrip('/'), key[1])
        if os.path.exists(path):
            self.write_path(path, self.texts(key))

    def write_path(self, path, texts):
        # Date changée à chaque écriture, même deux fois dans la même seconde.
        before = os.stat(path).st_mtime
        if faux_fichiers.write_texts(path, *texts):
            os.utime(path, (max(time.time(), before + 1),) * 2)
            if self.after_write:
                self.after_write(path)

    def open_sessions(self, user):
        return [sid for sid, name in self.sessions.items() if name == user]

    def group(self, kind, number, name, paths=(), count=None, **levels):
        """Lieu (« geocoding »), mot-clé (« general_tag ») ou personne (« person », show=False : masquée) ; count remplace le nombre réel d'éléments."""
        ids = {v: k for k, v in self.folders.items()}
        items = {(ids['/' + path.rpartition('/')[0]], path.rpartition('/')[2]) for path in paths}
        self.groups[kind][number] = {'name': name, 'items': items, 'count': len(items) if count is None else count, **levels}

    def matches(self, item, keyword):
        """Texte trouvé dans la description, le nom, le lieu ou les mots-clés."""
        key = item[:2]
        texts = [item[1], self.descriptions.get(key, '')]
        texts += [g['name'] for kind in self.groups.values() for g in kind.values() if key in g['items']]
        return any(keyword.casefold() in text.casefold() for text in texts)

    def count(self, api, method=None):
        return sum(1 for call in self.calls if call[0].endswith(api) and method in (None, call[1]))


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def reply(self, data=None, code=0, http=None):
        server = self.server
        status, text = 200, json.dumps({'success': True, 'data': data} if not code else {'success': False, 'error': {'code': code}})
        if server.raw or http:
            status, text = server.raw or http
        body = text.encode()
        self.send_response(status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.refused.append('GET ' + self.path)
        self.reply(code=101)

    def do_POST(self):
        server = self.server
        form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers['Content-Length'])).decode()))
        if '?' in self.path:
            server.leaks.append(self.path)
        api, method, version = form.pop('api', ''), form.pop('method', ''), form.pop('version', '')
        secret = form.pop('passwd', None)
        server.calls.append((api, method, form))
        if server.delay:
            time.sleep(server.delay)
        name = f'{api} {method} {version}'
        if name == 'SYNO.API.Info query 1':
            return self.reply({'SYNO.API.Auth': {'minVersion': 1, 'maxVersion': 7, 'path': 'entry.cgi', **({'requestFormat': 'JSON'} if server.auth_json else {})}})
        if name == 'SYNO.API.Auth login 6':
            server.logins += 1
            time.sleep(server.login_delay)
            decode = json.loads if server.auth_json else str
            account = decode(form['account'])
            code = self.login_code(account, decode(secret), decode(form['otp_code']) if form.get('otp_code') else '')
            server.answers.append(code)
            if code:
                return self.reply(code=code)
            sid = f'jeton-{time.time_ns()}'
            server.sessions[sid] = account
            return self.reply({'sid': sid})
        if name == 'SYNO.API.Auth logout 6':
            server.sessions.pop(self.sid(), None)
            return self.reply({})
        known = {'SYNO.Foto.UserInfo me 1', 'SYNO.FotoTeam.Browse.Item list_with_filter 2', 'SYNO.FotoTeam.Browse.Item get 2', 'SYNO.FotoTeam.Browse.Folder get 2', 'SYNO.FotoTeam.Browse.Timeline get 2',
                 # Valeurs d'un vrai Synology Photos.
                 'SYNO.FotoTeam.Browse.Item list 1',
                 'SYNO.FotoTeam.Browse.Person list 1', 'SYNO.FotoTeam.Browse.Geocoding list 1', 'SYNO.FotoTeam.Browse.GeneralTag list 1', 'SYNO.FotoTeam.Search.Search list_item 1'}
        personal = method in PERSONAL.get(api, ()) or server.personal_photos is not None and name in PERSONAL_EDIT + PERSONAL_WRITES
        writing = server.photos is not None and name in WRITES
        if name not in known and not personal and not writing:
            server.refused.append(name)
            return self.reply(code=103)
        if self.sid() not in server.sessions:
            return self.reply(code=119)
        if method == 'me':
            time.sleep(server.me_delay)
            account = server.sessions[self.sid()]
            number = server.users[account]['id'] if account in server.users else 2
            return self.reply({**({'id': number} if server.me_id else {}), 'name': account, 'is_admin': server.users[account]['admin'] if account in server.users else server.admin})
        if personal:
            return self.personal(api, method, version, {key: self.decoded(value) for key, value in form.items()})
        if server.photos_error:
            return self.reply(code=server.photos_error)
        params = {key: json.loads(value) for key, value in form.items()}
        if writing:
            return self.write(method, params, server.write)
        if 'rating' in params.get('additional', ()) and server.no_rating:
            return self.reply(code=120)
        if server.person_error and (api.endswith('Person') or 'person_id' in params):
            return self.reply(code=server.person_error)
        if api.endswith('Person'):
            entries = [{'id': number, 'name': g['name'], 'item_count': g['count'], 'cover': number * 10, 'show': g.get('show', True)}
                       for number, g in server.groups['person'].items()]
            return self.reply({'list': entries[params['offset']:params['offset'] + min(params['limit'], 500)]})
        if api.endswith('Folder'):
            # Un dossier sans photo, mais avec des sous-dossiers, existe aussi.
            wanted = params.get('name')
            if wanted and wanted not in server.folders.values() and any(f.startswith(wanted + '/') for f in server.folders.values()):
                server.folders[len(server.folders) + 1] = wanted
            number = params['id'] if 'id' in params else {v: k for k, v in server.folders.items()}.get(params['name'])
            path = server.folders.get(number)
            more = {}
            if 'access_permission' in (params.get('additional') or ()):
                time.sleep(server.rights_delay)
                manage = server.can_write(path or '/')
                rights = {'view': True, 'download': True, 'upload': manage, 'manage': manage, 'own': False} if server.rights_raw is None else server.rights_raw
                more = {'additional': {} if rights == 'absent' else {'access_permission': rights}}
            return self.reply({'folder': {'id': number, 'name': path, **more}}, 0 if path else 642)
        if api.endswith('Timeline'):
            months = {}
            for _, _, when in server.items:
                key = time.gmtime(when)[:2]
                months[key] = months.get(key, 0) + 1
            entries = [{'year': y, 'month': m, 'item_count': n} for (y, m), n in sorted(months.items(), reverse=True)]
            # Plusieurs sections, et un mois partagé entre deux, comme pour une grande photothèque.
            if entries and entries[0]['item_count'] > 1:
                entries[0]['item_count'] -= 1
                entries.insert(0, {**entries[0], 'item_count': 1})
            return self.reply({'section': [{'list': entries[:1], 'limit': 1, 'offset': 0}, {'list': entries[1:], 'limit': 1, 'offset': 1}]})
        if method == 'list' and not api.endswith('Item'):
            if server.tags_error and api.endswith('GeneralTag'):
                return self.reply(code=server.tags_error)
            groups = server.groups['geocoding' if api.endswith('Geocoding') else 'general_tag']
            if server.renumber and api.endswith('GeneralTag'):
                for number in [n for n, g in groups.items() if not g['items']]:
                    groups[server.new_number()] = groups.pop(number)
            entries = [{'id': number, 'name': g['name'], 'item_count': g['count'],
                        **{key: g.get(key, '') for key in ('country', 'first_level', 'second_level') if api.endswith('Geocoding')},
                        **({'country_id': 1} if api.endswith('Geocoding') else {})}
                       for number, g in groups.items()]
            return self.reply({'list': entries[params['offset']:params['offset'] + min(params['limit'], 500)]})
        if api.endswith('Search'):
            time.sleep(server.search_delay)
            return self.items([i for i in server.items if server.ignore_keyword or server.matches(i, params['keyword'])], params)
        if method == 'get':
            time.sleep(server.info_delay)
            return self.items([i for n, i in enumerate(server.items) if n + FIRST_ITEM in params['id']], {'offset': 0, 'limit': 500, **params})
        if method == 'list':
            found = server.items
            if 'rating' in params.get('additional', ()):
                return self.reply(code=120)
            if 'folder_id' in params:
                found = [i for i in found if i[0] == params['folder_id']]
            for key, kind in (('geocoding_id', 'geocoding'), ('general_tag_id', 'general_tag'), ('person_id', 'person')):
                if key in params and not server.ignore_group:
                    wanted = server.groups[kind].get(params[key], {'items': ()})['items']
                    found = [i for i in found if i[:2] in wanted]
            return self.items(found, params)
        # Comme Synology Photos : ces filtres ne marchent pas avec list_with_filter.
        if 'general_tag' in params:
            return self.reply(code=120)
        if 'geocoding' in params:
            return self.reply({'list': []})
        ranges = [(r['start_time'], r['end_time']) for r in params['time']]
        if any(a >= b for a, b in ranges):
            return self.reply(code=120)
        if server.only_first_range:
            ranges = ranges[:1]
        found = [i for i in server.items if server.ignore_time or (server.ignore_many and len(ranges) > 1) or any(a <= i[2] <= b for a, b in ranges)]
        self.items(found, params)

    def write(self, method, params, run):
        server = self.server
        server.writes.append((method, params))
        if server.before_write:
            server.before_write(method)
        time.sleep(server.write_delay)
        if server.write_error.get(method):
            return self.reply(code=server.write_error[method])
        if server.write_list.get(method):
            server.write_list[method] -= 1
            return self.reply({'error_list': [{'id': number, 'code': 120} for number in params.get('id', ())]})
        if server.apply_delay and method != 'create':
            threading.Timer(server.apply_delay, run, (method, params)).start()
            return self.reply({'error_list': []})
        answer = run(method, params) if method not in server.write_ignored else {'tag': {'id': 999999}} if method == 'create' else {'error_list': []}
        if method in server.write_lost:
            self.close_connection = True
            return self.connection.close()
        self.reply(answer)

    @staticmethod
    def decoded(value):
        try:
            return json.loads(value)
        except ValueError:
            return value

    def login_code(self, account, secret, otp):
        """Code d'erreur de DSM, 0 si la connexion est acceptée."""
        server = self.server
        if account not in server.users:
            return server.login_error or (0 if (account, secret) == (ACCOUNT, server.password) else 400)
        user = server.users[account]
        if account in server.login_error_for:
            return server.login_error_for[account]
        if secret != user['password']:
            return 400
        return 0 if not user['otp'] or otp == user['otp'] else 404 if otp else 403

    def personal(self, api, method, version, params):
        server = self.server
        account = server.sessions[self.sid()]
        time.sleep(server.personal_delay)
        user = server.users.get(account)
        if server.personal_error or user is None or not user['space']:
            return self.reply(code=server.personal_error or 801)
        if f'{api} {method} {version}' in PERSONAL_WRITES:
            return self.write(method, params, lambda *args: server.write_personal(user, *args))
        folders, items = user['folders'], user['items']
        page = lambda found: found[params.get('offset', 0):params.get('offset', 0) + params.get('limit', 100)]
        if api.endswith('GeneralTag'):
            return self.reply({'list': page([{'id': n, 'name': name, 'item_count': sum(name in i.get('tags', ()) for i in items.values())} for name, n in user['tags'].items()])})
        if method == 'download':
            return self.download(items, params)
        if api.endswith('Folder'):
            def entry(k):
                # Le nom est le chemin complet ; les couvertures, une liste de 4 au plus.
                covers = [{**self.thumbnail(n, i), 'cache_key': self.key(n, i)} for n, i in items.items() if i['folder'] == k][:4]
                return {'id': k, 'name': folders[k][1], 'parent': folders[k][0], 'owner_user_id': 2, 'passphrase': '', 'shared': False,
                        'sort_by': 'default', 'sort_direction': 'default',
                        **({'additional': {'thumbnail': covers}} if 'thumbnail' in (params.get('additional') or []) else {})}
            number = params.get('id', 0) or user['root']  # 0 ou rien : la racine
            if number not in folders:
                return self.reply(code=642)
            if method == 'get':
                return self.reply({'folder': entry(number)})
            inside = [k for k, v in folders.items() if v[0] == number]
            if params.get('sort_by') == 'filename':
                inside.sort(key=lambda k: folders[k][1], reverse=params.get('sort_direction') == 'desc')
            return self.reply({'count': len(inside)} if method == 'count' else {'list': [entry(k) for k in page(inside)]})
        if api.endswith('Timeline'):
            months = {}
            for item in items.values():
                key = time.gmtime(item['time'])[:2]
                months[key] = months.get(key, 0) + 1
            entries = [{'year': y, 'month': m, 'item_count': n} for (y, m), n in sorted(months.items(), reverse=True)]
            # Un mois à cheval sur deux sections y figure deux fois, avec son nombre complet.
            shared = next((n for n, e in enumerate(entries) if e['item_count'] > 1), 0)
            return self.reply({'section': [{'list': part, 'limit': len(part), 'offset': 0} for part in (entries[:shared + 1], entries[shared:])]})
        if api.endswith('Thumbnail'):
            item = items.get(params.get('id'))
            # Une photo d'un autre compte, ou disparue, n'est jamais rendue.
            if (item is None or item.get('missing') or params.get('size') not in SIZES or params.get('type') != 'unit'
                    or params.get('cache_key') != self.key(params['id'], item)):
                return self.reply(http=(404, '<html>404</html>'))
            return self.picture(item, SIZES[params.get('size', 'sm')])
        found = items.items()
        if 'rating' in (params.get('additional') or []) and (server.no_rating or (method == 'list' and version == '1')):
            return self.reply(code=120)
        if method == 'get':
            wanted = params.get('id')
            found = [i for i in found if i[0] in (wanted if isinstance(wanted, list) else [wanted])]
        elif 'folder_id' in params:
            if params['folder_id'] not in folders:
                return self.reply(code=642)
            if not (server.ignore_folder and version == '2'):
                found = [i for i in found if i[1]['folder'] == params['folder_id']]
        if 'time' in params:
            found = [i for i in found if any(r['start_time'] <= i[1]['time'] <= r['end_time'] for r in params['time'])]
        elif 'start_time' in params:
            found = [i for i in found if params['start_time'] <= i[1]['time'] <= params['end_time']]
        if method == 'count':
            return self.reply({'count': len(found)})
        found = sorted(found, key=lambda i: i[1]['time'] if params.get('sort_by') == 'takentime' else i[1]['name'],
                       reverse=params.get('sort_direction') == 'desc')
        self.reply({'list': [self.entry(user, k, item, params.get('additional') or []) for k, item in page(found)]})

    @staticmethod
    def thumbnail(number, item):
        # L'image se demande avec unit_id et cache_key, pas avec le numéro de la photo.
        return {'sm': 'ready', 'm': 'ready', 'xl': 'ready', 'preview': 'broken', 'cache_key': f'{number}_{item["time"]}', 'unit_id': number}

    def download(self, items, params):
        """Fichier d'origine, ou son début avec « Range »."""
        server = self.server
        numbers = params.get('unit_id')
        item = items.get(numbers[0]) if isinstance(numbers, list) and len(numbers) == 1 else None
        path = item and server.personal_file(item)
        if not path or server.no_download or params.get('cache_key') != self.key(numbers[0], item):
            return self.reply(code=642)
        if server.on_download:
            server.on_download(item)
        with open(path, 'rb') as f:
            data = f.read()
        part = self.headers.get('Range')
        if part:
            data = data[:int(part.rpartition('-')[2]) + 1]
        self.send_response(206 if part else 200)
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def key(self, number, item):
        """Clé actuelle : elle change avec le fichier, et l'ancienne ne donne plus d'image."""
        path = self.server.personal_file(item)
        first = self.thumbnail(number, item)['cache_key']
        return f'{first}_{int(os.stat(path).st_mtime)}' if path else first

    def entry(self, user, number, item, wanted):
        """« additional » : seulement ce qui est demandé, comme Synology Photos."""
        extra = {'description': item.get('description', ''), 'resolution': {'width': 1600, 'height': 1200}, 'orientation': 1,
                 'exif': {'camera': 'Appareil fictif', 'lens': '', 'iso': '100', 'aperture': 'F2.8', 'exposure_time': '1/250 s', 'focal_length': '50 mm'},
                 'thumbnail': {**Handler.thumbnail(number, item), 'cache_key': self.key(number, item)}}
        extra['rating'] = item.get('rating', 0)
        extra['tag'] = [{'id': user['tags'][name], 'name': name} for name in item.get('tags', ())]
        if item.get('gps'):
            extra['gps'] = {'latitude': item['gps'][0], 'longitude': item['gps'][1]}
            extra['address'] = {'country': 'France', 'city': 'Ville fictive'}
        kind = 'video' if item['name'].lower().endswith(('.mp4', '.mov')) else 'photo'
        path = self.server.personal_file(item)
        return {'id': number, 'filename': item['name'], 'filesize': os.path.getsize(path) if path else 1, 'time': item['time'], 'indexed_time': item['time'] * 1000,
                'folder_id': item['folder'], 'owner_user_id': item['owner'], 'type': kind, 'additional': {k: extra[k] for k in wanted if k in extra}}

    def picture(self, item, size):
        from PIL import Image  # seulement pour l'espace personnel
        out = io.BytesIO()
        Image.new('RGB', (size * 4 // 3, size), item.get('color', (120, 40, 160))).save(out, 'JPEG')
        self.send_response(200)
        self.send_header('Content-Type', 'image/jpeg')
        self.send_header('Content-Length', str(out.tell()))
        self.end_headers()
        self.wfile.write(out.getvalue())

    def items(self, found, params):
        # Sans tri demandé, l'ordre n'est pas garanti.
        found = sorted(found, key=(lambda item: item[2]) if params.get('sort_by') == 'takentime' else (lambda item: item[1]),
                       reverse=params.get('sort_direction') != 'asc')
        page = found[params['offset']:params['offset'] + min(params['limit'], 5000)]
        ids = {item: n + FIRST_ITEM for n, item in enumerate(self.server.items)}
        self.reply({'list': [self.shared_entry(ids[item], item, params.get('additional') or []) for item in page]})

    def shared_entry(self, number, item, wanted):
        """Photo de l'espace partagé. Sans details, les champs sont vides, comme pour une photo sans information."""
        server, key = self.server, item[:2]
        entry = {'id': number, 'filename': item[1], 'filesize': 1, 'time': item[2], 'folder_id': item[0], 'type': 'photo'}
        named = lambda kind: [{'id': k, 'name': g['name'], 'item_count': g['count'], 'show': g.get('show', True)} for k, g in server.groups[kind].items() if key in g['items']]
        extra = {'description': server.descriptions.get(key, ''), 'tag': named('general_tag'), 'person': named('person'), 'rating': 0, 'address': {},
                 'exif': {'camera': '', 'lens': '', 'iso': '', 'aperture': '', 'exposure_time': '', 'focal_length': ''}, **server.details.get(key, {})}
        entry.update({k: extra[k] for k in ('filesize',) if k in extra})
        return {**entry, **({'additional': {k: extra[k] for k in wanted if k in extra}} if wanted else {})}

    def sid(self):
        cookie = self.headers.get('Cookie', '')
        return cookie[3:] if cookie.startswith('id=') else ''
