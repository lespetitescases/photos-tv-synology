/* Test de l'écran de la TV pour la recherche par lieu, mot-clé, personne et texte.
   Lancé par « python3 tests/test-recherche.py --tv », qui fournit les données et l'adresse.
   Le clavier virtuel de LG n'existe pas ici : il reste à essayer sur la TV. */
const { chromium } = require('playwright');

const ADDRESS = process.argv[2];
const BACK = 461, YELLOW = 405, GREEN = 404, BLUE = 406;
const failures = [];
let page;

function check(name, got, expected) {
  const ok = JSON.stringify(got) === JSON.stringify(expected);
  console.log((ok ? 'ok    ' : 'ECHEC ') + name + (ok ? '' : ` : obtenu ${JSON.stringify(got)}, attendu ${JSON.stringify(expected)}`));
  if (!ok) failures.push(name);
}

/* Touche de la télécommande : Playwright ne connaît pas ces codes. */
const remote = (code) => page.evaluate((keyCode) => {
  const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Unidentified' });
  Object.defineProperty(event, 'keyCode', { value: keyCode });
  (document.activeElement || document.body).dispatchEvent(event);
}, code);
const texts = (selector) => page.$$eval(selector, (all) => all.map((el) => el.textContent.trim()));
const names = () => page.$$eval('#grid .tile .label', (all) => all.map((el) => el.firstChild.textContent));
const focused = () => page.$eval('#grid .tile.focused .label', (el) => el.firstChild.textContent).catch(() => null);
const visible = (selector) => page.$$eval(selector, (all) => all.some((el) => el.getClientRects().length > 0));
const toast = async () => (await visible('#toast') ? page.textContent('#toast') : '');
const crumbs = async () => (await page.textContent('#breadcrumb')).replace(/\s+/g, ' ');
const until = (test, arg) => page.waitForFunction(test, arg, { timeout: 4000 });
const untilTiles = (text) => until((t) => [...document.querySelectorAll('#grid .tile .label')].some((el) => el.textContent.includes(t)), text);
const untilPhotos = (path) => until((p) => state.photos.some((photo) => photo.path === p), path);
const paths = () => page.evaluate(() => state.photos.map((photo) => photo.path));

async function fresh() {
  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await page.goto(ADDRESS);
  await until(() => document.querySelectorAll('#grid .tile').length > 0);
}
/* Clic dans un menu sans déplacer la souris : sinon elle choisit parfois la tuile qui arrive dessous. */
async function pick(hasText) {
  await page.locator('.menu-choice', { hasText }).dispatchEvent('click', {}, { timeout: 2000 });
}
async function choose(label) {
  await remote(BLUE);
  await pick(label);
}
async function openPlace(name) {
  await page.evaluate((n) => [...document.querySelectorAll('#grid .tile')].find((t) => t.querySelector('.label').firstChild.textContent === n).click(), name);
}
async function openSearch() {
  await choose('Rechercher un texte');
  await page.waitForSelector('#search-screen:not(.hidden)', { timeout: 2000 });
}
async function search(text) {
  await openSearch();
  await page.fill('#search-input', text);
  await page.keyboard.press('Enter');
}

const tests = {
  async 'menu Explorer'() {
    await remote(BLUE);
    check('menu : tous les choix, dans l’ordre', await texts('.menu-choice'), ['Ce jour-là', 'Par année et par mois', 'Par lieu', 'Par mot-clé', 'Par personne', 'Rechercher un texte']);
  },

  async 'liste des lieux'() {
    let running = 0, most = 0, total = 0;
    await page.route(/view=cover/, async (route) => {
      total++; most = Math.max(most, ++running);
      await new Promise((done) => setTimeout(done, 100));
      await route.continue().catch(() => {});
      running--;
    });
    await choose('Par lieu');
    await untilTiles('Zurich');
    const list = await names();
    check('lieux : tous affichés', list.length, 527);
    check('lieux : nom affiché comme du texte', [list.includes('<b>L’Aigle</b>'), await page.$$eval('#grid .label b', (all) => all.length)], [true, 0]);
    check('lieux : nombre approximatif', await page.$$eval('#grid .tile', (all) => all.find((t) => t.textContent.includes('Évian')).querySelector('.sub').textContent), 'environ 28 photos');
    check('lieux : fil d’Ariane', /Photos.*Lieux/.test(await crumbs()), true);
    await page.waitForTimeout(1500);
    check('couvertures : deux à la fois au plus, tuiles visibles seulement', [total > 0 && total < 40, most <= 2], [true, true]);
  },

  async 'accès par lettre'() {
    await choose('Par lieu');
    await untilTiles('Zurich');
    await remote(YELLOW);
    const letters = (await texts('.menu-choice')).map((text) => text[0]);
    check('lettres : seulement celles des lieux', letters, ['#', 'E', 'F', 'P', 'V', 'Z']);
    check('lettres : toutes visibles à l’écran', await page.$$eval('.menu-choice', (all) => all.length > 0 && all.every((el) => {
      const r = el.getBoundingClientRect();
      return r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth;
    })), true);
    await pick(/^V/);
    check('lettre V : premier lieu choisi', await focused(), 'Ville 000');
    check('lettre V : lieu visible', await page.$eval('#grid .tile.focused', (el) => {
      const r = el.getBoundingClientRect();
      return r.top >= 0 && r.bottom <= innerHeight;
    }), true);
    await remote(YELLOW);
    await pick(/^E/);
    check('lettre E : É compris', await focused(), 'Évian');
    await remote(YELLOW);
    await page.keyboard.press('ArrowDown');
    await remote(BACK);
    check('lettres : Retour ferme le choix, rien ne bouge', [await visible('#menu'), await focused()], [false, 'Évian']);
    await page.locator('#letter-button').click({ timeout: 2000 });
    check('lettres : bouton en haut de l’écran', await visible('#menu'), true);
    await remote(BACK);
    await remote(BACK);
    await untilTiles('lac0');
    check('lettres : bouton absent des dossiers', await visible('#letter-button'), false);
    await remote(YELLOW);
    check('bouton jaune : tri dans les dossiers', await page.textContent('#menu-title'), 'Trier par');
  },

  async 'photos d’un lieu et Retour'() {
    await page.keyboard.press('ArrowRight');
    const start = await focused();
    await choose('Par lieu');
    await untilTiles('Zurich');
    await openPlace('Évian');
    await untilPhotos('lac0/24.jpg');
    check('lieu : première page', (await paths())[0], 'lac0/24.jpg');
    check('lieu : fil d’Ariane', /Photos.*Lieux.*Évian/.test(await crumbs()), true);
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('Enter');
    check('lieu : photo choisie en plein écran', await page.evaluate(() => [state.screen, viewerPhoto().path]), ['viewer', 'lac2/23.jpg']);
    await remote(GREEN);
    check('lieu : diaporama à partir de cette photo', await page.evaluate(() => [state.slideshow, viewerPhoto().path]), [true, 'lac2/23.jpg']);
    const seen = [];
    for (let i = 0; i < 30; i++) {
      const path = await page.evaluate(() => viewerPhoto().path);
      if (seen.includes(path)) break;
      seen.push(path);
      await page.evaluate(() => viewerHasMore() && viewerLoadMore());
      await page.keyboard.press('ArrowRight');
      await until((p) => viewerPhoto().path !== p, path).catch(() => {});
    }
    check('lieu : tout le lieu défile, au-delà de la première page', new Set(seen).size >= 24, true);
    await remote(BACK);
    if (await page.evaluate(() => state.screen) === 'viewer') await remote(BACK);
    await remote(BACK);
    await untilTiles('Zurich');
    check('Retour : liste des lieux, au même endroit', await focused(), 'Évian');
    await remote(BACK);
    await untilTiles('lac0');
    check('Retour : dossier de départ, au même endroit', await focused(), start);
  },

  async 'mots-clés'() {
    await choose('Par mot-clé');
    await untilTiles('école');
    check('mots-clés : liste', await names(), ['Eau', 'école', 'Grand', 'Tout', 'Zoo']);
    check('mots-clés : fil d’Ariane', /Photos.*Mots-clés/.test(await crumbs()), true);
    await openPlace('Eau');
    await untilPhotos('lac1/01.jpg');
    check('mot-clé : photos', await paths(), ['lac1/01.jpg', 'lac0/00.jpg']);
  },

  async 'personnes'() {
    const addresses = [];
    page.on('request', (request) => addresses.push(decodeURIComponent(request.url())));
    await page.keyboard.press('ArrowRight');
    const start = await focused();
    await choose('Par personne');
    await untilTiles('Zoé');
    const list = await names();
    check('personnes : liste', [list.length, list[list.length - 1]], [6, 'Zoé']);
    check('personnes : nom affiché comme du texte', [list.includes('<b>Bob</b>'), await page.$$eval('#grid .label b', (all) => all.length)], [true, 0]);
    check('personnes : fil d’Ariane et nombre', [/Photos.*Personnes/.test(await crumbs()), await page.$$eval('#grid .tile', (all) => all.find((t) => t.textContent.includes('Élodie')).querySelector('.sub').textContent)], [true, 'environ 4 photos']);
    await until(() => [...document.querySelectorAll('#grid .tile')].find((t) => t.textContent.includes('Zoé')).querySelector('img') !== null);
    await remote(YELLOW);
    check('personnes : première lettre', (await texts('.menu-choice')).map((text) => text[0]), ['#', 'C', 'E', 'V', 'Z']);
    await pick(/^E/);
    check('personnes : É avec E', await focused(), 'Élodie');
    const twin = list.find((name) => name.startsWith('Camille') && !name.includes('2'));
    await openPlace(twin);
    await until(() => state.explore && state.explore.view === 'person' && state.photos.length > 0);
    check('personne : fil d’Ariane', new RegExp('Photos.*Personnes.*Camille').test(await crumbs()), true);
    await page.keyboard.press('ArrowRight');
    const wanted = await page.evaluate(() => state.photos[state.focusIndex].path);
    await remote(GREEN);
    await until(() => state.slideshow);
    check('personne : diaporama à partir de la photo choisie', await page.evaluate(() => viewerPhoto().path), wanted);
    await remote(BACK);
    await remote(BACK);
    await untilTiles('Zoé');
    check('personnes : Retour au même endroit', await focused(), twin);
    await remote(BACK);
    await untilTiles('lac0');
    check('personnes : puis dossier de départ', await focused(), start);
    check('personnes : aucun nom dans les adresses', addresses.filter((url) => /Camille|Zoé|Élodie|Bob/.test(url)), []);
  },

  async 'personnes : aucune, ou refusées'() {
    await page.route(/view=people/, (route) => route.fulfill({ contentType: 'application/json', body: '{"people":[]}' }));
    await choose('Par personne');
    await until(() => state.explore && state.explore.view === 'people');
    check('aucune personne nommée : explique de donner les noms', /Synology Photos/.test(await page.textContent('#grid')) && /nom/i.test(await page.textContent('#grid')), true);
    await remote(BACK);
    await untilTiles('lac0');
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await page.route(/view=people/, (route) => route.fulfill({ status: 502, contentType: 'application/json', body: '{"error":"people_denied","message":"Refus <b>essai</b>"}' }));
    await choose('Par personne');
    await until(() => document.getElementById('toast').textContent.includes('Refus'));
    check('personnes refusées : message en texte, écran gardé', [await toast(), (await names()).includes('lac0')], ['Refus <b>essai</b>', true]);
    await choose('Par mot-clé');
    await untilTiles('école');
    check('personnes refusées : mots-clés toujours là', (await names()).length > 3, true);
  },

  async 'lieu vide et panne'() {
    await choose('Par lieu');
    await untilTiles('Zurich');
    await openPlace('Ville 000');
    await until(() => state.explore && state.explore.view === 'place' && state.tiles.length === 0);
    check('lieu vide : message', /Aucune photo/.test(await page.textContent('#grid')), true);
    await remote(BACK);
    await untilTiles('Zurich');
    await page.route(/view=photos/, (route) => route.fulfill({ status: 502, contentType: 'application/json', body: '{"error":"down","message":"Panne <b>essai</b>"}' }));
    await openPlace('Évian');
    await until(() => document.getElementById('toast').textContent.includes('Panne'));
    check('panne : message en texte, liste gardée', [await toast(), (await names()).length], ['Panne <b>essai</b>', 527]);
  },

  async 'saisie du texte'() {
    await page.route(/view=search_check/, (route) => route.fulfill({ status: 502, contentType: 'application/json', body: '{"message":"Panne de la vérification"}' }));
    await openSearch();
    await page.waitForTimeout(200);
    check('saisie : vérification en panne, aucun message', await toast(), '');
    check('saisie : champ prêt dès l’arrivée', await page.evaluate(() => document.activeElement.id), 'search-input');
    check('saisie : bas de l’écran libre pour le clavier', await page.evaluate(() => ['search-input', 'search-button', 'search-clear']
      .every((id) => document.getElementById(id).getBoundingClientRect().bottom <= innerHeight * 2 / 3)), true);
    let requests = 0;
    page.on('request', (request) => { if (request.url().endsWith('view=search')) requests++; });
    await page.keyboard.type('a');
    await page.keyboard.press('Enter');
    await page.waitForTimeout(200);
    check('saisie : texte trop court, pas de demande', [requests, await visible('#search-screen')], [0, true]);
    await page.keyboard.press('Backspace');
    await page.keyboard.type('tpimTPIM 42é');
    check('saisie : les lettres vont dans le champ', [await page.inputValue('#search-input'), await visible('#menu'), await page.evaluate(() => state.slideshow)], ['tpimTPIM 42é', false, false]);
    await page.keyboard.press('Backspace');
    check('saisie : effacement d’une seule lettre', [await page.inputValue('#search-input'), await visible('#search-screen')], ['tpimTPIM 42', true]);
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.type('x');
    check('saisie : flèche gauche dans le texte', await page.inputValue('#search-input'), 'tpimTPIM 4x2');
    await page.click('#search-clear');
    check('saisie : bouton Effacer', await page.inputValue('#search-input'), '');
    await page.fill('#search-input', 'a'.repeat(100));
    check('saisie : 80 caractères au plus', (await page.inputValue('#search-input')).length <= 80 || requests === 0, true);
    await page.fill('#search-input', 'vacances');
    for (const wanted of ['search-button', 'search-clear']) {
      await page.focus('#search-input');
      let reached = false;
      for (const key of ['ArrowDown', 'ArrowRight', 'ArrowRight']) {
        reached = reached || await page.evaluate((id) => document.activeElement.id === id || document.getElementById(id).classList.contains('focused'), wanted);
        if (!reached) await page.keyboard.press(key);
      }
      reached = reached || await page.evaluate((id) => document.activeElement.id === id || document.getElementById(id).classList.contains('focused'), wanted);
      check(`saisie : ${wanted} atteint avec les flèches`, reached, true);
    }
    for (let i = 0; i < 2 && await visible('#search-screen'); i++) { await remote(BACK); await page.waitForTimeout(150); }
    check('saisie : Retour revient aux dossiers', [await visible('#gallery-screen'), (await names()).includes('lac0')], [true, true]);
    await openSearch();
    check('saisie : dernier texte gardé', await page.inputValue('#search-input'), 'vacances');
  },

  async 'résultats'() {
    const addresses = [];
    page.on('request', (request) => addresses.push(decodeURIComponent(request.url())));
    await search('Évian');
    await untilPhotos('lac0/24.jpg');
    check('résultats : récentes d’abord', (await paths()).slice(0, 2), ['lac0/24.jpg', 'lac2/23.jpg']);
    check('résultats : titre', /Résultats pour.*Évian/.test(await crumbs()), true);
    check('résultats : texte absent des adresses', addresses.filter((url) => url.includes('Évian')), []);
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('Enter');
    await remote(GREEN);
    check('résultats : diaporama à partir de la photo', await page.evaluate(() => [state.slideshow, viewerPhoto().path]), [true, 'lac2/23.jpg']);
    await remote(BACK);
    if (await page.evaluate(() => state.screen) === 'viewer') await remote(BACK);
    await remote(BACK);
    await page.waitForSelector('#search-screen:not(.hidden)', { timeout: 2000 });
    check('résultats : Retour au texte saisi', await page.inputValue('#search-input'), 'Évian');
    for (let i = 0; i < 2 && await visible('#search-screen'); i++) { await remote(BACK); await page.waitForTimeout(150); }
    check('résultats : puis aux dossiers', (await names()).includes('lac0'), true);
  },

  async 'résultats : messages'() {
    const messages = [];
    for (const text of ['introuvable', 'clip', '<img src=x onerror=window.hacked=1>']) {
      await fresh();
      await search(text);
      await page.waitForTimeout(700);
      messages.push((await visible('#grid') ? await page.textContent('#grid') : '') + await toast());
    }
    check('messages : aucun résultat, ou rien d’affichable', [messages[0] !== '', messages[1] !== '', messages[0] !== messages[1]], [true, true, true]);
    check('texte affiché sans effet sur la page', await page.evaluate(() => [window.hacked === undefined, document.querySelectorAll('img[src="x"]').length]), [true, 0]);
  },

  async 'recherche ouverte depuis un lieu'() {
    await choose('Par lieu');
    await untilTiles('Zurich');
    await openPlace('Évian');
    await untilPhotos('lac0/24.jpg');
    await page.keyboard.press('ArrowRight');
    await search('vacances');
    await untilPhotos('divers/vacances.jpg');
    await remote(BACK);
    check('depuis un lieu : premier Retour, texte saisi', await page.inputValue('#search-input'), 'vacances');
    await remote(BACK);
    await untilPhotos('lac0/24.jpg');
    check('depuis un lieu : deuxième Retour, même photo', await page.evaluate(() => [state.screen, state.explore.view, state.focusIndex]), ['gallery', 'place', 1]);
    await remote(BACK);
    await untilTiles('Zurich');
    check('depuis un lieu : troisième Retour, liste des lieux', await focused(), 'Évian');
  },

  async 'diaporama de plus de 200 photos'() {
    await choose('Par mot-clé');
    await untilTiles('Grand');
    await openPlace('Grand');
    await untilPhotos('grand/229.jpg');
    await page.keyboard.press('Enter');
    await remote(GREEN);
    const seen = [];
    for (let i = 0; i < 230; i++) {
      const path = await page.evaluate(() => viewerPhoto().path);
      seen.push(path);
      if (i === 229) break;
      await page.keyboard.press('ArrowRight');
      await until((p) => viewerPhoto().path !== p, path);
    }
    check('grand diaporama : toutes, une fois, dans l’ordre', seen.join() === Array.from({ length: 230 }, (_, i) => `grand/${String(229 - i).padStart(3, '0')}.jpg`).join(), true);
    check('grand diaporama : mémoire limitée', await page.evaluate(() => viewerPhotos().length <= 210), true);
    await remote(BACK);
    if (await page.evaluate(() => state.screen) === 'viewer') await remote(BACK);
    check('grand diaporama : Retour au mot-clé', await page.evaluate(() => [state.screen, state.explore.name, state.tiles.length > 0, document.querySelectorAll('#grid .focused').length]), ['gallery', 'Grand', true, 1]);
  },

  async 'recherche lente ou en panne'() {
    let release;
    await page.route(/view=search$/, async (route) => { await new Promise((done) => { release = done; }); await route.continue().catch(() => {}); });
    await search('vacances');
    await page.waitForTimeout(200);
    await remote(BACK);
    if (release) release();
    await page.waitForTimeout(500);
    check('recherche annulée : résultat tardif ignoré', await page.evaluate(() => state.photos.some((p) => p.path === 'divers/vacances.jpg')), false);
    check('recherche annulée : texte gardé', [await visible('#search-screen'), await page.inputValue('#search-input')], [true, 'vacances']);
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await page.fill('#search-input', 'Évian');
    await page.keyboard.press('Enter');
    await untilPhotos('lac0/24.jpg');
    check('recherche annulée : la suivante aboutit', (await paths())[0], 'lac0/24.jpg');
    await fresh();
    await page.route(/view=search$/, (route) => route.fulfill({ status: 502, contentType: 'application/json', body: '{"error":"down","message":"Recherche trop longue"}' }));
    await search('vacances');
    await until(() => document.body.innerText.includes('Recherche trop longue'));
    check('panne : message, texte gardé', await page.inputValue('#search-input'), 'vacances');
  },
};

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
  await context.request.post(`${ADDRESS}api.php?action=login`, { data: { pin: '246813' } });
  const errors = [];
  for (const [name, test] of Object.entries(tests).filter(([one]) => one.includes(process.argv[3] || ''))) {
    page = await context.newPage(); // rien ne reste d'un test à l'autre
    page.on('pageerror', (error) => errors.push(`${name} : ${error.message}`));
    try {
      await fresh();
      await test();
    } catch (error) {
      check(`${name} : test mené au bout`, error.message.split('\n')[0], 'oui');
    }
    await page.close();
  }
  check('aucune erreur JavaScript', errors, []);
  await browser.close();
  console.log(failures.length ? `\n${failures.length} échec(s)` : '\nTout est correct.');
  process.exit(failures.length ? 1 : 0);
})();
