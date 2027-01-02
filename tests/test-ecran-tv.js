/* Test de l'écran de la TV : page du code PIN, diaporama qui recommence au début, infos en deux parties, mots-clés, texte et date affichés.
   Lancé par « python3 tests/test-ecran.py », qui fournit les données et l'adresse. */
const { chromium } = require('playwright');

const ADDRESS = process.argv[2];
const ONLY = process.argv[3] || '';
const PIN = '246813';
const BACK = 461, RED = 403, GREEN = 404, BLUE = 406;
const AGAIN = 'Fin du diaporama. Il recommence dans 10 secondes.';
const FILE = 'Dans le fichier', SYNOLOGY = 'Dans Synology Photos';
const failures = [];

function check(name, got, expected) {
  const ok = JSON.stringify(got) === JSON.stringify(expected);
  console.log((ok ? 'ok    ' : 'ECHEC ') + name + (ok ? '' : ` : obtenu ${JSON.stringify(got)}, attendu ${JSON.stringify(expected)}`));
  if (!ok) failures.push(name);
}

/* Une TV : sa page et ses gestes. Plusieurs à la fois, sans rien partager. */
class Tv {
  constructor(page) { this.page = page; }

  /* Touche de la télécommande : Playwright ne connaît pas ces codes. */
  remote(code) {
    return this.page.evaluate((keyCode) => {
      const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Unidentified' });
      Object.defineProperty(event, 'keyCode', { value: keyCode });
      (document.activeElement || document.body).dispatchEvent(event);
    }, code);
  }

  async press(...keys) { for (const key of keys) await this.page.keyboard.press(key); }

  /* Attente réelle, même quand l'heure de la page est arrêtée. */
  async until(test, arg, what = String(test)) {
    for (const end = Date.now() + 5000; Date.now() < end;) {
      if (await this.page.evaluate(test, arg)) return;
      await new Promise((done) => setTimeout(done, 15));
    }
    throw new Error(`jamais obtenu : ${what.slice(0, 120)}`);
  }

  visible(selector) { return this.page.$$eval(selector, (all) => all.some((el) => el.getClientRects().length > 0)); }
  async toast() { return await this.visible('#toast') ? this.page.textContent('#toast') : ''; }

  async open() {
    await this.page.goto(ADDRESS);
    await this.until(() => document.querySelectorAll('#grid .tile').length > 0);
  }

  async choose(label) {
    await this.remote(BLUE);
    await this.pick(label);
  }
  async pick(hasText) { await this.page.locator('.menu-choice', { hasText }).dispatchEvent('click', {}, { timeout: 2000 }); }
  async tile(name) {
    const find = (n) => [...document.querySelectorAll('#grid .tile')].find((t) => t.querySelector('.label') && t.querySelector('.label').firstChild.textContent === n);
    await this.until(`(${find})(${JSON.stringify(name)}) !== undefined || (loadMore(), false)`, undefined, `tuile ${name}`);
    await this.page.evaluate(`(${find})(${JSON.stringify(name)}).click()`);
  }
  folder(path) { return path.split('/').reduce((before, name) => before.then(() => this.tile(name)), Promise.resolve()); }
  photos() { return this.until(() => state.photos.length > 0); }

  /* ---- Diaporama, avec l'heure de la page arrêtée ---- */

  async freeze() {
    await this.page.clock.pauseAt(await this.page.evaluate(() => Date.now() + 1000));
    await this.page.evaluate(() => { state.slideSeconds = 5; });
  }
  now() { return this.page.evaluate(() => [state.screen, state.slideshow, state.screen === 'viewer' ? viewerPhoto().path : null]); }
  /* L'image visible est bien celle de la photo courante, et elle est chargée. */
  async settled() {
    await this.until(() => state.advancing === false && !state.moving && shownImage().getAttribute('src') === photoUrl(viewerPhoto()) && shownImage().complete && shownImage().naturalWidth > 0);
  }
  async wait(seconds) {
    await this.page.clock.runFor(Math.round(seconds * 1000));
  }
  /* Va à la dernière photo avec ▶ ; renvoie les photos vues. La durée de la dernière commence alors. */
  async toLast() {
    await this.settled();
    const seen = [(await this.now())[2]];
    for (let i = 0; i < 400; i++) {
      const last = await this.page.evaluate(async () => {
        while (neighbourIndex(1) === null && viewerHasMore() && await viewerLoadMore());
        return neighbourIndex(1) === null;
      });
      if (last) { await this.settled(); return seen; }
      await this.wait(.25); // plus vite, seule la dernière photo demandée est chargée
      await this.press('ArrowRight');
      await this.until((p) => viewerPhoto().path !== p && !state.moving, seen[seen.length - 1]);
      seen.push((await this.now())[2]);
    }
    throw new Error('dernière photo jamais atteinte');
  }
  /* Dernière photo, pendant les 10 secondes ajoutées. */
  async toEnd() {
    const seen = await this.toLast();
    await this.wait(5.1);
    await this.until(() => document.getElementById('toast').textContent.startsWith('Fin du diaporama'), undefined, 'message de fin');
    return seen;
  }
  shows(path) { return this.until((p) => state.screen === 'viewer' && viewerPhoto().path === p && !state.advancing, path, `photo ${path}`); }

  /* ---- Infos ---- */

  /* Réponses choisies par le test, à la place de celles du NAS ; « asked » compte les demandes à Synology Photos. */
  async infos({ file = {}, synology = {}, delay = () => 0 } = {}) {
    this.asked = [];
    const answer = (route, body) => (body.status ? route.fulfill({ status: body.status, contentType: 'application/json', body: JSON.stringify(body) })
      : route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) })).catch(() => {});
    const of = (url, kind) => (typeof kind === 'function' ? kind(new URL(url).searchParams.get('path')) : kind);
    await this.page.route(/action=info/, (route) => answer(route, { taken: '2020-01-02', description: '', map: null, mapCredit: '', exifAvailable: true,
      details: [{ label: 'Appareil', value: 'Boîtier fictif' }], ...of(route.request().url(), file) }));
    await this.page.route(/view=info/, async (route) => {
      const url = route.request().url(), path = new URL(url).searchParams.get('path');
      this.asked.push(path);
      await new Promise((done) => setTimeout(done, delay(path)));
      await answer(route, { known: true, links: [], details: [{ label: 'Note', value: '4 sur 5' }], ...of(url, synology) });
    });
  }
  parts() { return this.page.$$eval('#info-list h3', (all) => all.map((el) => el.textContent)); }
  panel() { return this.page.$eval('#info-list', (el) => el.textContent); }
  hasPart(title) { return this.until((t) => [...document.querySelectorAll('#info-list h3')].some((el) => el.textContent === t), title, `partie « ${title} »`); }
  chosen() { return this.page.$$eval('.info-tag.focused', (all) => all.map((el) => el.textContent)); }
  links() { return this.until(() => document.querySelectorAll('.info-tag.link').length > 0, undefined, 'mots-clés cliquables'); }
  where() { return this.page.evaluate(() => [state.screen, state.screen === 'viewer' ? viewerPhoto().path : null, state.infoOpen, state.slideshow]); }
  /* Texte et date choisis par le test : « file » et « synology » donnent ceux d'une photo ; « wanted » compte les demandes à Synology Photos. */
  async texts({ file = () => ({}), synology = () => ({}), delay = () => 0 } = {}) {
    await this.infos({ file: (path) => ({ taken: null, description: '', ...file(path) }) });
    this.wanted = [];
    await this.page.route(/view=caption/, async (route) => {
      const path = new URL(route.request().url()).searchParams.get('path');
      this.wanted.push(path);
      await new Promise((done) => setTimeout(done, delay(path)));
      const body = { description: '', taken: null, ...synology(path, this.wanted.filter((one) => one === path).length) };
      await route.fulfill({ status: body.status || 200, contentType: 'application/json', body: JSON.stringify(body) }).catch(() => {});
    });
  }
  caption() { return this.page.evaluate(() => document.getElementById('caption-text').textContent + document.getElementById('caption-date').textContent); }
  says(text) { return this.until((t) => document.getElementById('caption-text').textContent + document.getElementById('caption-date').textContent === t, text, `texte « ${text} »`).then(() => text, () => this.caption()); }
  async douze(steps = 1) {
    await this.open();
    await this.folder('douze');
    await this.photos();
    for (let i = 0; i < steps; i++) await this.press('ArrowRight');
  }

  /* Diaporama du dossier « douze », lancé à partir de la deuxième photo. */
  async twelve() {
    await this.open();
    await this.folder('douze');
    await this.photos();
    await this.press('ArrowRight');
    await this.freeze();
    await this.remote(GREEN);
    await this.shows('douze/01.jpg');
  }
}

/* Chaque sorte de diaporama : [nom, ouverture, première photo, nombre de photos] ; null : demandés au NAS. */
const KINDS = [
  ['dossier', async (tv) => { await tv.folder('douze'); await tv.photos(); await tv.press('ArrowRight', 'ArrowRight'); }, 'douze/00.jpg', 12],
  ['dossier et sous-dossiers', async (tv) => { await tv.folder('arbre'); await tv.until(() => state.path === 'arbre'); }, 'arbre/a/0.jpg', 6],
  ['sous-dossiers, lancé au milieu', async (tv) => {
    await tv.folder('mixte');
    await tv.photos();
    await tv.press('ArrowRight', 'ArrowRight');
    await tv.remote(GREEN);
    await tv.pick('sous-dossiers');
    await tv.until(() => state.screen === 'viewer' && state.slideshow);
    check('sous-dossiers : commence à la photo choisie', (await tv.now())[2], 'mixte/1.jpg');
  }, 'mixte/0.jpg', 4],
  ['ce jour-là', async (tv) => { await tv.choose('Ce jour-là'); await tv.photos(); await tv.press('ArrowRight'); }, null, null], // selon la date du jour
  ['mois', async (tv) => { await tv.choose('Par année'); await tv.tile('2009'); await tv.tile('Mai'); await tv.photos(); await tv.press('ArrowRight'); }, 'douze/00.jpg', 12],
  ['année', async (tv) => { await tv.choose('Par année'); await tv.tile('2008'); await tv.until(() => state.explore && state.explore.view === 'year'); }, 'arbre/a/0.jpg', 6],
  ['lieu', async (tv) => { await tv.choose('Par lieu'); await tv.tile('Évian'); await tv.photos(); await tv.press('ArrowRight'); }, 'lac0/24.jpg', 25],
  ['mot-clé', async (tv) => { await tv.choose('Par mot-clé'); await tv.tile('Eau'); await tv.photos(); await tv.press('ArrowRight'); }, 'lac1/01.jpg', 2],
  ['personne', async (tv) => { await tv.choose('Par personne'); await tv.tile('Douze'); await tv.until(() => state.explore && state.explore.view === 'person' && state.photos.length > 0); await tv.press('ArrowRight'); }, 'douze/11.jpg', 12],
  ['texte', async (tv) => {
    await tv.choose('Rechercher un texte');
    await tv.until(() => state.screen === 'search');
    await tv.page.fill('#search-input', 'Évian');
    await tv.press('Enter');
    await tv.until(() => state.screen === 'gallery' && state.photos.length > 0);
    await tv.press('ArrowRight');
  }, 'lac0/24.jpg', 25],
];

/* Un mot-clé du fichier inconnu de Synology Photos, un nom dangereux, et deux mots-clés des deux côtés. */
const TAGS = {
  file: { details: [{ label: 'Mots-clés', value: 'Eau, inconnu', tags: ['Eau', 'inconnu'] }] },
  synology: { details: [{ label: 'Mots-clés', value: 'école, Eau, <b>gras</b>', tags: ['école', 'Eau', '<b>gras</b>'] }], links: [{ id: 3, name: 'école' }, { id: 1, name: 'Eau' }, { id: 999, name: '<b>gras</b>' }] },
};

/* Texte en bas à gauche : ce que contient le fichier, ce que sait Synology Photos, et ce qui doit s'afficher.
   La date du fichier est le 8 mars 2012. */
const TEXTS = [
  ['fichier complet', { description: 'Du fichier', taken: '2001-02-03' }, { description: 'De Synology', taken: '2005-06-07' }, 'Du fichier · 03/02/2001', 0],
  ['description du fichier seule', { description: 'Du fichier' }, { description: 'De Synology', taken: '2005-06-07' }, 'Du fichier · 07/06/2005', 1],
  ['date du fichier seule', { taken: '2001-02-03' }, { description: 'De Synology', taken: '2005-06-07' }, 'De Synology · 03/02/2001', 1],
  ['rien dans le fichier', {}, { description: '<b>De</b> Synology', taken: '2005-06-07' }, '<b>De</b> Synology · 07/06/2005', 1],
  ['date de Synology Photos seule', {}, { taken: '2005-06-07' }, '05.jpg · 07/06/2005', 1],
  ['description de Synology Photos seule', {}, { description: 'De Synology' }, 'De Synology · 08/03/2012', 1],
  ['rien nulle part', {}, {}, '07.jpg · 08/03/2012', 1],
  ['date du fichier, aucune description', { taken: '2001-02-03' }, {}, '08.jpg · 03/02/2001', 1],
];
const textOf = (part) => (path) => (TEXTS[Number(path.slice(6, 8)) - 1] || [])[part] || {};

const tests = {
  async 'texte affiché : chaque cas'(tv) {
    await tv.texts({ file: textOf(1), synology: textOf(2) });
    await tv.douze();
    await tv.press('Enter');
    for (const [i, [name, , , expected, asked]] of TEXTS.entries()) {
      const path = `douze/0${i + 1}.jpg`;
      await tv.shows(path);
      check(`texte, ${name}`, [await tv.says(expected), tv.wanted.filter((one) => one === path).length], [expected, asked]);
      await tv.press('ArrowRight');
    }
    check('texte : affiché sans effet sur la page', await tv.page.$$eval('#caption-text b', (all) => all.length), 0);
    await tv.press('ArrowLeft');
    await tv.shows('douze/08.jpg');
    await tv.press('ArrowLeft');
    await tv.says(TEXTS[6][3]);
    check('texte : photo revue, rien de redemandé', tv.wanted.filter((one) => one === 'douze/07.jpg').length, 1);
  },

  async 'texte affiché : chaque cas, en diaporama'(tv) {
    await tv.texts({ file: textOf(1), synology: textOf(2) });
    await tv.twelve();
    for (const [i, [name, , , expected]] of TEXTS.entries()) {
      const next = `douze/0${i + 2}.jpg`;
      await tv.shows(`douze/0${i + 1}.jpg`);
      await tv.settled();
      if (i) check(`diaporama, ${name}`, [await tv.caption(), await tv.page.$eval('#viewer-screen', (el) => el.classList.contains('slide-text'))], [expected, true]);
      if (i < TEXTS.length - 1 && TEXTS[i + 1][4]) await tv.until((p) => (viewerPhotos().find((photo) => photo.path === p) || {}).caption, next, `texte de ${next} demandé à l’avance`);
      else await new Promise((done) => setTimeout(done, 150));
      await tv.wait(5.1);
    }
    check('diaporama : une demande au plus par photo', tv.wanted.length, new Set(tv.wanted).size);
  },

  async 'texte affiché : réponse tardive en diaporama'(tv) {
    await tv.texts({ synology: () => ({ description: 'De Synology', taken: '2005-06-07' }), delay: () => 1500 });
    await tv.twelve();
    await tv.settled();
    await tv.until(() => document.getElementById('viewer-screen').classList.contains('slide-text'));
    const before = await tv.caption();
    check('diaporama, réponse pas encore là : nom et date du fichier, photo affichée sans attendre', before, '01.jpg · 08/03/2012');
    await tv.until(() => viewerPhoto().caption);
    await new Promise((done) => setTimeout(done, 100));
    check('diaporama : le texte montré ne change plus', await tv.caption(), before);
    await tv.press('Enter');
    check('pause : texte complété', await tv.says('De Synology · 07/06/2005'), 'De Synology · 07/06/2005');
  },

  async 'texte affiché : changement rapide de photo'(tv) {
    await tv.texts({ synology: (path) => ({ description: `texte de ${path.slice(6, 8)}` }), delay: (path) => (path === 'douze/01.jpg' ? 900 : 20) });
    await tv.page.route(/action=info/, async (route) => { await new Promise((done) => setTimeout(done, 300)); await route.fallback(); });
    await tv.douze();
    await tv.press('Enter');
    await tv.until(() => Boolean(viewerPhoto().captionLoading)); // la promesse elle-même serait attendue
    check('hors diaporama : nom affiché en attendant, sans date provisoire', await tv.caption(), '01.jpg');
    for (let i = 0; i < 4; i++) { await tv.press('ArrowRight'); await tv.until((n) => viewerPhoto().path === `douze/0${n}.jpg` && !state.moving, i + 2); }
    await tv.says('texte de 05 · 08/03/2012');
    await new Promise((done) => setTimeout(done, 1000));
    check('changement rapide : photos sautées jamais demandées, réponse tardive ignorée', [await tv.caption(), tv.wanted], ['texte de 05 · 08/03/2012', ['douze/01.jpg', 'douze/05.jpg']]);
  },

  async 'texte affiché : panne de Synology Photos'(tv) {
    await tv.texts({ synology: () => ({ status: 502, error: 'down', message: 'Panne essai' }) });
    await tv.douze();
    await tv.press('Enter');
    check('panne : nom et date du fichier', await tv.says('01.jpg · 08/03/2012'), '01.jpg · 08/03/2012');
    await tv.press('ArrowRight');
    await tv.shows('douze/02.jpg');
    check('panne : photo suivante aussi, sans message', [await tv.says('02.jpg · 08/03/2012'), await tv.toast(), await tv.page.textContent('#viewer-error')], ['02.jpg · 08/03/2012', '', '']);
    await new Promise((done) => setTimeout(done, 200));
    check('panne : pas de nouvel essai à chaque photo', tv.wanted, ['douze/01.jpg']);
    await tv.freeze();
    await tv.wait(61);
    await tv.press('ArrowRight');
    await tv.shows('douze/03.jpg');
    for (let i = 0; i < 50 && tv.wanted.length < 2; i++) await new Promise((done) => setTimeout(done, 20));
    check('panne : nouvel essai une minute après', tv.wanted, ['douze/01.jpg', 'douze/03.jpg']);
  },

  async 'texte affiché : très gros dossier'(tv) {
    await tv.texts({ synology: (path, times) => (times < 4 ? { pending: true } : { description: 'De Synology', taken: '2005-06-07' }) });
    await tv.douze();
    await tv.press('Enter');
    check('dossier lu en plusieurs fois : texte à la fin', [await tv.says('De Synology · 07/06/2005'), tv.wanted.length], ['De Synology · 07/06/2005', 4]);
  },

  async 'texte affiché : Explorer non réglé'(tv) {
    await tv.texts({ synology: () => ({ description: 'De Synology' }) });
    await tv.page.route(/action=list/, async (route) => { const answer = await route.fetch(); await route.fulfill({ response: answer, json: { ...await answer.json(), explorer: false } }); });
    await tv.douze();
    await tv.press('Enter');
    const text = await tv.says('01.jpg · 08/03/2012');
    await new Promise((done) => setTimeout(done, 200));
    check('sans Explorer : nom et date du fichier, aucune demande', [text, tv.wanted], ['01.jpg · 08/03/2012', []]);
  },

  async 'infos : deux parties'(tv) {
    await tv.infos({ synology: { details: [{ label: 'Description', value: '<i>Texte</i>' }, { label: 'Note', value: '4 sur 5' }] }, delay: () => 600 });
    await tv.douze();
    await tv.press('Enter');
    await tv.settled();
    await tv.press('ArrowRight');
    await tv.settled();
    await new Promise((done) => setTimeout(done, 200));
    check('infos : Synology Photos non interrogé, fenêtre fermée', tv.asked, []);
    await tv.press('ArrowUp');
    await tv.hasPart(FILE);
    check('infos : partie du fichier affichée sans attendre', [(await tv.panel()).includes('Boîtier fictif'), (await tv.panel()).includes('4 sur 5')], [true, false]);
    await tv.until(() => document.getElementById('info-list').textContent.includes('4 sur 5'));
    check('infos : les deux parties, dans l’ordre', await tv.parts(), [FILE, SYNOLOGY]);
    check('infos : texte affiché sans effet sur la page', [(await tv.panel()).includes('<i>Texte</i>'), await tv.page.$$eval('#info-list i', (all) => all.length)], [true, 0]);
    check('infos : nom du fichier en titre', await tv.page.textContent('#info-name'), '02.jpg');
    check('infos : une seule demande', tv.asked.length, 1);
  },

  async 'infos : changement rapide de photo'(tv) {
    await tv.infos({ synology: (path) => ({ details: [{ label: 'Description', value: `infos de ${path}` }] }), delay: (path) => (path === 'douze/01.jpg' ? 900 : 50) });
    await tv.douze();
    await tv.press('Enter', 'ArrowUp');
    await tv.until(() => document.querySelectorAll('#info-list h3').length > 0);
    await tv.press('ArrowRight');
    await tv.until(() => document.getElementById('info-list').textContent.includes('infos de douze/02.jpg'));
    await new Promise((done) => setTimeout(done, 1100));
    check('infos : réponse tardive de la photo précédente ignorée', [(await tv.panel()).includes('02.jpg'), (await tv.panel()).includes('01.jpg')], [true, false]);
  },

  async 'infos : liste plus longue que l’écran'(tv) {
    const long = Array.from({ length: 40 }, (_, i) => ({ label: `Champ ${i}`, value: `valeur ${i}` }));
    let synology = { details: long };
    await tv.infos({ file: { map: true }, synology: () => synology });
    await tv.page.route(/action=map/, (route) => route.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="500" height="220"/>' }));
    await tv.douze();
    await tv.press('Enter', 'ArrowUp');
    await tv.until(() => document.getElementById('info-list').textContent.includes('valeur 39'));
    await tv.until(() => document.getElementById('map-img').naturalWidth > 0);
    const at = () => tv.page.evaluate(() => {
      const list = document.getElementById('info-list'), view = list.getBoundingClientRect(), last = [...list.querySelectorAll('dd')].pop().getBoundingClientRect(), map = document.getElementById('info-map').getBoundingClientRect();
      return { top: list.scrollTop, last: last.bottom <= view.bottom + 1, map: map.top >= view.bottom && map.bottom <= innerHeight && map.height > 100 };
    });
    const first = await at();
    check('liste longue : début affiché, suite annoncée, carte visible', [first.top, first.last, first.map, await tv.page.$eval('#info-list', (el) => el.classList.contains('more'))], [0, false, true, true]);
    for (let i = 0; i < 30 && !(await at()).last; i++) await tv.press('ArrowDown');
    const end = await at();
    check('liste longue : ▼ va jusqu’à la dernière ligne, carte toujours visible', [end.last, end.map, (await tv.where())[2], await tv.page.$eval('#info-list', (el) => el.classList.contains('more'))], [true, true, true, false]);
    await tv.press('ArrowUp');
    check('liste longue : ▲ remonte', (await at()).top < end.top, true);
    for (let i = 0; i < 4 && (await tv.where())[2]; i++) await tv.press('ArrowDown');
    check('liste longue : ▼ en bas ferme la fenêtre', (await tv.where())[2], false);
    await tv.press('ArrowUp');
    check('liste longue : rouverte au début', (await at()).top, 0);
    await tv.page.locator('#info-list').hover();
    await tv.page.mouse.wheel(0, 400);
    await tv.until(() => document.getElementById('info-list').scrollTop > 0, undefined, 'défilement à la molette');
    // Mots-clés au bout d'une longue liste : atteints avec ▼ seulement.
    synology = { ...TAGS.synology, details: [...long, ...TAGS.synology.details] };
    await tv.press('ArrowRight', 'ArrowDown');
    await tv.links();
    for (let i = 0; i < 30 && !(await tv.chosen()).length && (await tv.where())[2]; i++) await tv.press('ArrowDown');
    check('liste longue : ▼ atteint les mots-clés du bas, visibles', [await tv.chosen(), await tv.page.evaluate(() => { const tag = document.querySelector('.info-tag.focused'); return tag !== null && tagVisible(tag); })], [['école'], true]);
  },

  async 'infos : pannes'(tv) {
    await tv.infos({ synology: (path) => (path === 'douze/01.jpg' ? { status: 502, error: 'down', message: 'Panne <b>essai</b>' } : { known: false, details: [], links: [] }) });
    await tv.douze();
    await tv.press('Enter', 'ArrowUp');
    await tv.until(() => document.querySelector('#info-list .info-missing') !== null);
    check('infos, panne : fichier gardé, raison en texte', [(await tv.panel()).includes('Boîtier fictif'), (await tv.page.textContent('.info-missing')).includes('<b>'), await tv.page.$$eval('#info-list b', (all) => all.length)], [true, true, 0]);
    await tv.press('ArrowRight');
    await tv.until(() => viewerPhoto().path === 'douze/02.jpg' && document.querySelector('#info-list .info-missing') !== null && !document.querySelector('.info-missing').textContent.includes('Panne'));
    check('infos, photo pas encore indexée : fichier gardé, raison donnée', [(await tv.panel()).includes('Boîtier fictif'), (await tv.page.textContent('.info-missing')).length > 10], [true, true]);
  },

  async 'infos : Explorer non réglé'(tv) {
    await tv.infos();
    await tv.page.route(/action=list/, async (route) => { const answer = await route.fetch(); await route.fulfill({ response: answer, json: { ...await answer.json(), explorer: false } }); });
    await tv.douze();
    await tv.press('Enter', 'ArrowUp');
    await tv.until(() => document.getElementById('info-list').textContent.includes('Boîtier fictif'));
    await new Promise((done) => setTimeout(done, 300));
    check('sans Explorer : partie du fichier seule, ni demande ni message', [(await tv.parts()).includes(SYNOLOGY), tv.asked.length, await tv.page.$$eval('.info-missing', (all) => all.length), await tv.toast()], [false, 0, 0, '']);
  },

  async 'infos : pendant un diaporama'(tv) {
    await tv.infos();
    await tv.twelve();
    for (let i = 0; i < 3; i++) { await tv.settled(); await tv.wait(5.1); await new Promise((done) => setTimeout(done, 200)); }
    check('diaporama, fenêtre fermée : Synology Photos jamais interrogé', tv.asked, []);
  },

  async 'mots-clés : affichage et télécommande'(tv) {
    await tv.infos(TAGS);
    await tv.douze(2);
    await tv.press('Enter', 'ArrowUp');
    await tv.links();
    const tags = () => tv.page.$$eval('.info-tag', (all) => all.map((el) => [el.textContent, el.classList.contains('link')]));
    check('mots-clés : cliquables seulement si Synology Photos les connaît', await tags(), [['Eau', true], ['inconnu', false], ['école', true], ['Eau', true], ['<b>gras</b>', true]]);
    check('mots-clés : aucun choisi à l’ouverture', await tv.chosen(), []);
    await tv.press('ArrowDown');
    check('▼ : premier mot-clé', [await tv.chosen(), (await tv.where())[2]], [['Eau'], true]);
    await tv.press('ArrowDown');
    const second = await tv.chosen();
    await tv.press('ArrowRight');
    const third = await tv.chosen();
    await tv.press('ArrowLeft');
    check('▼ puis ▶ ◀ : ligne suivante, d’un mot-clé à l’autre, même photo', [second.length, third.length, second[0] !== third[0], await tv.chosen(), (await tv.where())[1]], [1, 1, true, second, 'douze/02.jpg']);
    await tv.press('ArrowUp');
    check('▲ : remonte', await tv.chosen(), ['Eau']);
    await tv.press('ArrowUp');
    check('▲ encore : quitte les mots-clés, fenêtre ouverte', [await tv.chosen(), (await tv.where())[2]], [[], true]);
    await tv.press('ArrowRight');
    await tv.until(() => viewerPhoto().path === 'douze/03.jpg');
    check('▶ hors des mots-clés : photo suivante', (await tv.where())[2], true);
    await tv.links();
    for (let i = 0; i < 3; i++) await tv.press('ArrowDown');
    check('▼ après la dernière ligne : ferme la fenêtre', [(await tv.where())[0], (await tv.where())[2]], ['viewer', false]);
    for (const [name, close] of [['Retour', BACK], ['bouton bleu', BLUE]]) {
      await tv.press('ArrowUp');
      await tv.links();
      await tv.press('ArrowDown');
      await tv.remote(close);
      check(`${name} sur un mot-clé : ferme la fenêtre`, await tv.where(), ['viewer', 'douze/03.jpg', false, false]);
    }
    await tv.press('ArrowUp');
    check('fenêtre rouverte : aucun mot-clé choisi', await tv.chosen(), []);
  },

  async 'mots-clés : photo sans mot-clé cliquable'(tv) {
    await tv.infos({ file: TAGS.file });
    await tv.douze();
    await tv.press('Enter', 'ArrowUp');
    await tv.hasPart(SYNOLOGY);
    await tv.until(() => document.getElementById('info-list').textContent.includes('4 sur 5'));
    await tv.press('ArrowRight');
    await tv.until(() => viewerPhoto().path === 'douze/02.jpg');
    await tv.press('ArrowDown');
    check('sans mot-clé cliquable : ▶ change de photo, ▼ ferme', await tv.where(), ['viewer', 'douze/02.jpg', false, false]);
  },

  async 'mots-clés : OK et Retour'(tv) {
    await tv.infos(TAGS);
    await tv.douze(4);
    await tv.press('Enter', 'ArrowUp');
    await tv.links();
    await tv.press('ArrowDown', 'Enter');
    await tv.until(() => state.screen === 'gallery' && state.explore && state.explore.view === 'tag' && state.photos.length > 0);
    check('OK : mêmes photos que « Par mot-clé »', await tv.page.evaluate(() => state.photos.map((photo) => photo.path)), ['lac1/01.jpg', 'lac0/00.jpg']);
    check('OK : fil d’Ariane', /Photos.*Mots-clés.*Eau/.test((await tv.page.textContent('#breadcrumb')).replace(/\s+/g, ' ')), true);
    await tv.press('ArrowRight', 'Enter', 'ArrowUp');
    await tv.links();
    await tv.press('ArrowDown', 'ArrowDown', 'Enter');
    await tv.until(() => state.screen === 'gallery' && state.photos.some((photo) => photo.path === 'divers/vacances.jpg'));
    await tv.remote(BACK);
    await tv.until(() => state.screen === 'viewer');
    check('d’un mot-clé à l’autre, Retour : deuxième photo, fenêtre ouverte', await tv.where(), ['viewer', 'lac0/00.jpg', true, false]);
    await tv.remote(BACK);
    await tv.remote(BACK);
    await tv.until(() => state.screen === 'gallery');
    check('puis liste du premier mot-clé, même endroit', await tv.page.evaluate(() => [state.explore && state.explore.name, state.focusIndex]), ['Eau', 1]);
    await tv.remote(BACK);
    await tv.until(() => state.screen === 'viewer');
    check('puis photo de départ, fenêtre ouverte', await tv.where(), ['viewer', 'douze/04.jpg', true, false]);
    await tv.remote(BACK);
    await tv.remote(BACK);
    await tv.until(() => state.screen === 'gallery');
    check('puis dossier de départ, même endroit', await tv.page.evaluate(() => [state.path, state.explore, state.tiles[state.focusIndex].dataset.path]), ['douze', null, 'douze/04.jpg']);
    await tv.remote(BACK);
    await tv.until(() => state.path === '' && state.tiles.length > 0);
    check('puis premier dossier', (await tv.where())[0], 'gallery');
  },

  async 'mots-clés : depuis un diaporama'(tv) {
    await tv.infos(TAGS);
    await tv.twelve();
    await tv.settled();
    await tv.press('ArrowUp');
    await tv.wait(.5); // l'heure est arrêtée : Synology Photos n'est demandé que pour une photo où l'on reste
    await tv.links();
    check('diaporama : continue, fenêtre ouverte', (await tv.where())[3], true);
    await tv.press('ArrowDown');
    check('diaporama : pause en entrant dans les mots-clés', [(await tv.where())[3], await tv.chosen()], [false, ['Eau']]);
    await tv.wait(20);
    check('diaporama : la photo ne change plus', (await tv.where())[1], 'douze/01.jpg');
    await tv.press('Enter');
    await tv.until(() => state.screen === 'gallery' && state.explore && state.explore.view === 'tag');
    await tv.remote(BACK);
    await tv.until(() => state.screen === 'viewer');
    check('diaporama : Retour à la photo de départ', (await tv.where()).slice(0, 3), ['viewer', 'douze/01.jpg', true]);
  },

  async 'mots-clés : Magic Remote'(tv) {
    await tv.infos(TAGS);
    await tv.douze();
    await tv.press('Enter', 'ArrowUp');
    await tv.links();
    const tag = tv.page.locator('.info-tag.link', { hasText: 'école' });
    const look = () => tag.evaluate((el) => { const c = getComputedStyle(el); return [c.backgroundColor, c.borderColor, c.outline, c.color].join(); });
    const before = await look();
    await tag.hover();
    check('Magic Remote : survol visible', await look() !== before, true);
    await tag.click();
    await tv.until(() => state.screen === 'gallery' && state.photos.some((photo) => photo.path === 'divers/vacances.jpg'));
    check('Magic Remote : clic, liste ouverte sans lancer le diaporama', (await tv.where())[3], false);
  },

  async 'mots-clés : disparus entre-temps'(tv) {
    await tv.infos(TAGS);
    await tv.douze();
    await tv.press('Enter', 'ArrowUp');
    await tv.links();
    await tv.page.locator('.info-tag.link', { hasText: 'gras' }).click();
    await tv.until(() => state.explore && state.explore.view === 'tag' && state.tiles.length === 0);
    check('mot-clé supprimé : message clair', /Aucune photo|plus/.test(await tv.page.textContent('#grid') + await tv.toast()), true);
    await tv.page.route(/action=(list|photo|thumb|info)/, async (route) => {
      if (!route.request().url().includes('action=list')) { await route.fulfill({ status: 404, contentType: 'application/json', body: '{"error":"not_found","message":"Disparue"}' }); return; }
      const answer = await route.fetch(), data = await answer.json();
      await route.fulfill({ response: answer, json: { ...data, photos: data.photos.filter((photo) => photo.path !== 'douze/01.jpg'), totalPhotos: 11, totalSupported: 11 } });
    });
    await tv.remote(BACK);
    await tv.until(() => state.screen === 'gallery' && state.path === 'douze' && !state.explore && state.photos.length > 0, undefined, 'retour au dossier');
    check('photo de départ disparue : dossier, avec un message', (await tv.toast()) !== '', true);
  },

  async 'code PIN'(tv, context) {
    await context.clearCookies();
    const { page } = tv;
    let sent = 0;
    page.on('request', (request) => { if (request.url().includes('action=login')) sent++; });
    await page.goto(ADDRESS);
    await tv.until(() => state.screen === 'pin' && document.querySelectorAll('.pin-key').length === 12);
    const dots = () => page.$$eval('#pin-dots .dot', (all) => [all.length, all.filter((el) => el.classList.contains('filled')).length]);
    const aligned = () => page.$$eval('#pin-dots .dot', (all) => {
      const boxes = all.map((el) => el.getBoundingClientRect());
      const gaps = boxes.slice(1).map((box, i) => Math.round(box.left - boxes[i].right));
      return [new Set(boxes.map((box) => box.top)).size, new Set(gaps).size, Math.abs(boxes[0].left + boxes[boxes.length - 1].right - innerWidth) < 2, boxes.every((box) => Math.abs(box.width - box.height) < 1)];
    });
    check('PIN : 6 cercles vides à l’ouverture', await dots(), [6, 0]);
    check('PIN : 6 cercles alignés, réguliers, au centre', await aligned(), [1, 1, true, true]);
    const counts = [];
    for (const digit of '12345678901') { await tv.press(digit); counts.push((await dots()).join('/')); }
    check('PIN : un cercle rempli par chiffre, un de plus à partir du 7e, 10 au plus', counts, ['6/1', '6/2', '6/3', '6/4', '6/5', '6/6', '7/7', '8/8', '9/9', '10/10', '10/10']);
    check('PIN : 10 cercles alignés, réguliers, au centre', await aligned(), [1, 1, true, true]);
    for (let i = 0; i < 4; i++) await tv.remote(BACK);
    check('PIN : 6e chiffre, rien n’est envoyé sans OK', [await dots(), sent], [[6, 6], 0]);
    await tv.press('Enter');
    await tv.until(() => document.getElementById('pin-error').textContent !== '');
    check('PIN : code faux, 6 cercles vides', [sent, await dots()], [1, [6, 0]]);
    await page.evaluate(() => { document.getElementById('pin-error').textContent = ''; });
    await tv.press(...'13579', 'Enter');
    await tv.until(() => document.getElementById('pin-error').textContent !== '', undefined, 'message pour 5 chiffres');
    check('PIN : 5 chiffres, annoncé sans interroger le NAS', [/Le code PIN doit avoir au moins 6 chiffres\./.test(await page.textContent('#pin-error')), sent], [true, 1]);
    await page.reload();
    await tv.until(() => state.screen === 'pin' && document.querySelectorAll('.pin-key').length === 12);
    for (const digit of PIN) await page.locator('.pin-key', { hasText: new RegExp(`^${digit}$`) }).click();
    check('PIN : Magic Remote, 6 chiffres', await dots(), [6, 6]);
    await page.locator('.pin-key', { hasText: 'OK' }).click();
    await tv.until(() => state.screen === 'gallery');
    check('PIN : bon code accepté', sent, 2);
  },

  async 'durée exacte'(tv) {
    await tv.twelve();
    const seen = await tv.toLast();
    check('fin : toutes les photos du dossier', seen[seen.length - 1], 'douze/11.jpg');
    await tv.wait(4.8);
    check('dernière photo : durée normale, aucun message', [await tv.now(), (await tv.toast()).startsWith('Fin')], [['viewer', true, 'douze/11.jpg'], false]);
    await tv.wait(.3);
    await tv.until(() => document.getElementById('toast').textContent.startsWith('Fin'), undefined, 'message de fin');
    check('après 5 secondes : message', [await tv.toast(), await tv.now()], [AGAIN, ['viewer', true, 'douze/11.jpg']]);
    await tv.wait(9.6);
    check('9,7 secondes plus tard : toujours la dernière, message toujours là', [await tv.now(), await tv.toast()], [['viewer', true, 'douze/11.jpg'], AGAIN]);
    await tv.wait(.5);
    await tv.shows('douze/00.jpg');
    await tv.settled();
    check('puis première photo du dossier, même lancé au milieu', await tv.now(), ['viewer', true, 'douze/00.jpg']);
    check('même fondu, message retiré', [await tv.page.$eval('#viewer-screen', (el) => el.classList.contains('fade')), (await tv.toast()).startsWith('Fin')], [true, false]);
    await tv.wait(4.8);
    check('première photo : durée normale', (await tv.now())[2], 'douze/00.jpg');
    await tv.wait(.4);
    await tv.shows('douze/01.jpg');
    await tv.toEnd();
    await tv.wait(10.1);
    await tv.shows('douze/00.jpg');
    check('recommence aussi la deuxième fois', (await tv.now())[1], true);
  },

  async 'musique'(tv) {
    let asked = 0;
    const silence = Buffer.alloc(8044, 128);
    silence.write('RIFF'); silence.writeUInt32LE(8036, 4); silence.write('WAVEfmt ', 8); silence.writeUInt32LE(16, 16); silence.writeUInt16LE(1, 20);
    silence.writeUInt16LE(1, 22); silence.writeUInt32LE(8000, 24); silence.writeUInt32LE(8000, 28); silence.writeUInt16LE(1, 32); silence.writeUInt16LE(8, 34);
    silence.write('data', 36); silence.writeUInt32LE(8000, 40);
    await tv.page.route(/coderadio/, (route) => { asked++; return route.fulfill({ contentType: 'audio/wav', body: silence }); });
    await tv.twelve();
    await tv.until(() => music.wanted);
    await tv.page.evaluate(() => { music.audio.loop = true; window.cuts = 0; const cut = cutMusic; window.cutMusic = () => { window.cuts++; cut(); }; });
    await tv.toEnd();
    const during = await tv.page.evaluate(() => music.wanted);
    await tv.wait(10.1);
    await tv.shows('douze/00.jpg');
    check('musique : ni coupée, ni redemandée', [during, await tv.page.evaluate(() => [music.wanted, window.cuts]), asked], [true, [true, 0], 1]);
    await tv.toEnd();
    await tv.wait(8);
    await tv.remote(RED);
    check('musique : bouton rouge, effet habituel', await tv.page.evaluate(() => music.wanted), false);
    await tv.wait(9.5);
    check('musique : les 10 secondes repartent de zéro', (await tv.now())[2], 'douze/11.jpg');
    await tv.wait(.7);
    await tv.shows('douze/00.jpg');
  },

  async 'touches pendant les 10 secondes'(tv) {
    await tv.twelve();
    await tv.toEnd();
    await tv.wait(3);
    await tv.press('ArrowRight');
    await tv.shows('douze/00.jpg');
    await tv.settled();
    check('droite : recommence tout de suite', await tv.now(), ['viewer', true, 'douze/00.jpg']);
    await tv.wait(4.8);
    check('droite : durée normale ensuite', (await tv.now())[2], 'douze/00.jpg');
    await tv.wait(.4);
    await tv.shows('douze/01.jpg');

    await tv.toEnd();
    await tv.press('ArrowLeft');
    await tv.shows('douze/10.jpg');
    check('gauche : photo précédente, le diaporama continue', [(await tv.now())[1], (await tv.toast()).startsWith('Fin')], [true, false]);
    await tv.settled();
    await tv.wait(5.1);
    await tv.shows('douze/11.jpg');
    await tv.settled();
    await tv.wait(5.1);
    await tv.until(() => document.getElementById('toast').textContent.startsWith('Fin du diaporama'), undefined, 'message après Gauche');

    await tv.press('Enter');
    check('OK : pause sur la dernière photo', await tv.now(), ['viewer', false, 'douze/11.jpg']);
    await tv.wait(30);
    check('OK : toujours en pause 30 secondes après', await tv.now(), ['viewer', false, 'douze/11.jpg']);
    await tv.press('Enter');
    check('OK encore : diaporama repris', await tv.now(), ['viewer', true, 'douze/11.jpg']);
    await tv.wait(15.3);
    await tv.shows('douze/00.jpg');

    const resets = [
      ['infos', () => tv.press('ArrowUp'), () => state.infoOpen],
      ['fermer les infos', () => tv.press('ArrowDown'), () => !state.infoOpen],
      ['bouton bleu', () => tv.remote(BLUE), () => state.infoOpen],
      ['Retour ferme les infos', () => tv.remote(BACK), () => !state.infoOpen && state.screen === 'viewer'],
      ['durée', () => tv.press('ArrowDown'), () => state.slideSeconds === 8],
      ['pointeur', async () => { await tv.page.mouse.move(500, 500); await tv.page.mouse.move(520, 520); }, () => document.getElementById('viewer-screen').classList.contains('pointer')],
    ];
    for (const [name, act, done] of resets) {
      await tv.page.evaluate(() => { state.slideSeconds = 5; });
      await tv.toEnd();
      await tv.wait(8);
      await act();
      const worked = await tv.page.evaluate(done);
      await tv.wait(9.5);
      const still = (await tv.now())[2];
      await tv.wait(.8);
      const after = await tv.shows('douze/00.jpg').then(() => 'recommence', () => 'bloqué');
      check(`${name} : effet habituel, les 10 secondes repartent de zéro`, [worked, still, after], [true, 'douze/11.jpg', 'recommence']);
      if (after === 'bloqué') return;
    }
    await tv.toEnd();
    await tv.remote(BACK);
    check('Retour : ferme la photo', (await tv.now())[0], 'gallery');
    await tv.wait(30);
    check('Retour : rien ne redémarre', (await tv.now()).slice(0, 2), ['gallery', false]);
  },

  async 'droite avant la fin de la dernière photo'(tv) {
    await tv.twelve();
    await tv.toLast();
    await tv.wait(2);
    await tv.press('ArrowRight');
    await tv.shows('douze/00.jpg');
    check('droite sur la dernière photo, avant le message : recommence', (await tv.now())[1], true);
  },

  async 'NAS lent au moment de recommencer'(tv) {
    const held = [];
    for (const [name, act, expected] of [['OK', () => tv.press('Enter'), ['viewer', false, 'lac0/00.jpg']], ['Retour', () => tv.remote(BACK), ['gallery', false, null]]]) {
      await tv.open();
      await tv.choose('Par lieu');
      await tv.tile('Évian');
      await tv.photos();
      await tv.freeze();
      await tv.remote(GREEN);
      await tv.toEnd();
      // Comme après 200 photos : les premières ne sont plus en mémoire.
      await tv.page.evaluate(() => { const { photos } = state.tree; const extra = photos.length - 3; photos.splice(0, extra); state.tree.dropped += extra; state.viewerIndex -= extra; });
      await tv.page.route(/view=photos/, (route) => { held.push(route); });
      await tv.wait(10.1);
      for (let i = 0; i < 200 && !held.length; i++) await new Promise((done) => setTimeout(done, 20));
      check(`NAS lent : la dernière photo reste affichée (${name})`, (await tv.now())[2], 'lac0/00.jpg');
      await act();
      while (held.length) await held.pop().continue();
      await new Promise((done) => setTimeout(done, 500));
      await tv.wait(20);
      check(`NAS lent, ${name} pendant l’attente : la réponse tardive ne relance rien`, await tv.now(), expected);
      await tv.page.unrouteAll({ behavior: 'ignoreErrors' });
      await tv.page.clock.resume();
    }
  },

  async 'Magic Remote'(tv) {
    await tv.twelve();
    for (const [name, selector, expected] of [['bouton suivant', '#viewer-next', [true, 'douze/00.jpg']], ['bouton précédent', '#viewer-prev', [true, 'douze/10.jpg']], ['clic sur la photo', '.viewer-img.shown', [false, 'douze/11.jpg']]]) {
      await tv.toEnd();
      await tv.page.$eval(selector, (el) => el.click());
      await tv.shows(expected[1]);
      check(`Magic Remote, ${name}`, (await tv.now()).slice(1), expected);
    }
    await tv.press('Enter');
    await tv.toEnd();
    await tv.page.$eval('#viewer-close', (el) => el.click());
    check('Magic Remote, fermer', (await tv.now())[0], 'gallery');
  },

  async 'hors diaporama'(tv) {
    await tv.open();
    await tv.folder('douze');
    await tv.photos();
    await tv.freeze();
    await tv.press('Enter');
    await tv.toLast();
    await tv.press('ArrowRight');
    check('hors diaporama : message inchangé', await tv.toast(), 'Dernière photo du dossier.');
    await tv.wait(30);
    check('hors diaporama : rien ne recommence', await tv.now(), ['viewer', false, 'douze/11.jpg']);
  },

  async 'une seule photo'(tv) {
    await tv.open();
    await tv.folder('seule');
    await tv.photos();
    await tv.freeze();
    await tv.remote(GREEN);
    await tv.shows('seule/unique.jpg');
    await tv.settled();
    await tv.until(() => viewerPhoto().caption); // demandée une fois, après les infos du fichier
    const asked = [];
    tv.page.on('request', (request) => { if (request.url().includes('api.php')) asked.push(request.url()); });
    await tv.page.evaluate(() => {
      window.changes = 0;
      const observer = new MutationObserver((all) => { window.changes += all.length; });
      for (const img of document.querySelectorAll('.viewer-img')) observer.observe(img, { attributes: true });
    });
    for (let i = 0; i < 9; i++) await tv.wait(5);
    check('une seule photo : reste affichée, sans clignoter ni redemander au NAS', [await tv.now(), await tv.page.evaluate(() => window.changes), asked], [['viewer', true, 'seule/unique.jpg'], 0, []]);
    await tv.wait(30);
    check('une seule photo : économiseur de la TV autorisé après une minute', await tv.page.evaluate(() => saverBlocked()), false);
    await tv.press('Enter');
    check('une seule photo : OK met en pause', (await tv.now())[1], false);
  },

  async 'plus de 200 photos'(tv) {
    await tv.open();
    await tv.choose('Par mot-clé');
    await tv.tile('Grand');
    await tv.photos();
    await tv.freeze();
    await tv.remote(GREEN);
    const order = Array.from({ length: 230 }, (_, i) => `grand/${String(229 - i).padStart(3, '0')}.jpg`);
    check('230 photos : premier tour complet', (await tv.toEnd()).join() === order.join(), true);
    check('230 photos : les premières ne sont plus en mémoire', await tv.page.evaluate(() => viewerPhotos()[0].path !== 'grand/229.jpg'), true);
    await tv.wait(10.1);
    await tv.shows(order[0]);
    check('230 photos : compteur revenu à 1', /^Photo 1$|^1 \//.test(await tv.page.textContent('#viewer-counter')), true);
    check('230 photos : deuxième tour complet, dans l’ordre', (await tv.toEnd()).join() === order.join(), true);
    check('230 photos : mémoire toujours limitée', await tv.page.evaluate(() => viewerPhotos().length <= 210), true);
    await tv.remote(BACK);
    check('230 photos : Retour à la grille', [(await tv.now())[0], await tv.page.evaluate(() => state.tiles.length > 0 && document.querySelectorAll('#grid .focused').length)], ['gallery', 1]);
  },

  async 'NAS en panne'(tv) {
    await tv.open();
    await tv.choose('Par mot-clé');
    await tv.tile('Grand');
    await tv.photos();
    await tv.freeze();
    await tv.remote(GREEN);
    await tv.toEnd();
    let asked = 0;
    await tv.page.route(/api\.php/, (route) => { asked++; return route.abort(); });
    await tv.wait(10.1);
    await tv.until(() => !state.slideshow, undefined, 'arrêt après la panne');
    const message = await tv.toast();
    check('panne au moment de recommencer : message et arrêt', [message !== '' && message !== AGAIN, (await tv.now()).slice(0, 2)], [true, ['viewer', false]]);
    const before = asked;
    for (let i = 0; i < 12; i++) await tv.wait(5);
    check(`panne : pas d’essais en boucle (${before} demande(s), puis ${asked - before})`, [before <= 4, asked - before], [true, 0]);
    await tv.page.unrouteAll({ behavior: 'ignoreErrors' });
    await tv.press('ArrowLeft');
    await tv.until(() => !state.moving);
    check('après la panne : la photo répond toujours', (await tv.now())[0], 'viewer');
  },

  async 'NAS en panne, petit dossier'(tv) {
    await tv.twelve();
    await tv.toEnd();
    let asked = 0;
    await tv.page.route(/api\.php/, (route) => { asked++; return route.abort(); });
    // La TV peut garder les premières images : les oublier.
    await tv.page.evaluate(() => { for (const photo of state.photos) photo.version = 1; });
    await tv.wait(10.1);
    await tv.until(() => !state.slideshow, undefined, 'arrêt après la panne');
    for (let i = 0; i < 12; i++) await tv.wait(5);
    check(`panne, photos déjà connues : message et arrêt, sans boucle (${asked} demandes)`, [(await tv.now())[1], asked <= 6], [false, true]);
  },

  async 'diaporama oublié'(tv) {
    await tv.twelve();
    await tv.toEnd();
    await tv.wait(10.1);
    await tv.shows('douze/00.jpg');
    await tv.settled();
    check('après un tour : économiseur de la TV toujours bloqué', await tv.page.evaluate(() => saverBlocked()), true);
    await tv.page.evaluate(() => { saver.remoteAt -= 4 * 3600 * 1000; });
    check('4 heures sans télécommande : économiseur autorisé, le diaporama continue', [await tv.page.evaluate(() => saverBlocked()), (await tv.now())[1]], [false, true]);
    await tv.wait(5.1);
    await tv.shows('douze/01.jpg');
  },
};

/* Retour à la photo de départ depuis chaque écran. */
for (const [name, start] of KINDS.filter(([one]) => one !== 'année')) { // l'année n'a que des mois
  tests[`mots-clés depuis : ${name}`] = async (tv) => {
    await tv.infos(TAGS);
    await tv.open();
    await start(tv);
    if ((await tv.now())[0] !== 'viewer') {
      if (await tv.page.evaluate(() => state.photos.length > 0)) await tv.press('Enter'); else await tv.remote(GREEN);
      await tv.until(() => state.screen === 'viewer');
    }
    if ((await tv.now())[1]) await tv.press('Enter');
    const list = () => tv.page.evaluate(() => [state.path, state.explore && state.explore.view, state.explore && state.explore.name]);
    const [from, before] = [await tv.where(), await list()];
    await tv.press('ArrowUp');
    await tv.links();
    await tv.press('ArrowDown', 'Enter');
    await tv.until(() => state.screen === 'gallery' && state.explore && state.explore.view === 'tag' && state.photos.some((photo) => photo.path === 'lac0/00.jpg'));
    await tv.remote(BACK);
    await tv.until(() => state.screen === 'viewer', undefined, 'retour à la photo');
    check(`mot-clé depuis « ${name} » : Retour à la photo, fenêtre ouverte`, (await tv.where()).slice(0, 3), ['viewer', from[1], true]);
    await tv.remote(BACK);
    await tv.remote(BACK);
    await tv.until(() => state.screen === 'gallery');
    check(`mot-clé depuis « ${name} » : puis écran de départ`, await list(), before);
  };
}

for (const [name, start, ...expected] of KINDS) {
  tests[`sorte : ${name}`] = async (tv) => {
    await tv.open();
    await start(tv);
    let [first, count] = expected;
    if (first === null) {
      const all = await tv.page.evaluate(async () => (await explorePhotos(state.explore, 0, 1000, () => true)).photos.map((photo) => photo.path));
      [first, count] = [all[0], all.length];
    }
    await tv.freeze();
    if ((await tv.now())[0] !== 'viewer') await tv.remote(GREEN);
    await tv.until(() => state.screen === 'viewer' && state.slideshow);
    await tv.toEnd();
    await tv.wait(10.1);
    await tv.shows(first);
    const lap = await tv.toEnd();
    check(`${name} : recommence à la première photo, puis toutes, une fois`, [lap[0], lap.length, new Set(lap).size, (await tv.now())[1]], [first, count, count, true]);
  };
}

(async () => {
  const browser = await chromium.launch();
  const errors = [];
  const queue = Object.entries(tests).filter(([name]) => name.includes(ONLY));
  const worker = async () => {
    for (let next = queue.shift(); next; next = queue.shift()) {
      const [name, test] = next;
      const context = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
      await context.request.post(`${ADDRESS}api.php?action=login`, { data: { pin: PIN } });
      const page = await context.newPage();
      await page.route(/coderadio/, (route) => route.abort());
      await page.clock.install();
      page.on('pageerror', (error) => errors.push(`${name} : ${error.message}`));
      try {
        await test(new Tv(page), context);
      } catch (error) {
        check(`${name} : test mené au bout`, error.message.split('\n')[0], 'oui');
      }
      await context.close();
    }
  };
  await Promise.all([worker(), worker(), worker(), worker()]);
  check('aucune erreur JavaScript', errors, []);
  await browser.close();
  console.log(failures.length ? `\n${failures.length} échec(s)` : '\nTout est correct.');
  process.exit(failures.length ? 1 : 0);
})();
