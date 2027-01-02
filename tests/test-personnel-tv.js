/* Test de l'écran de la TV pour l'espace personnel.
   Lancé par « python3 tests/test-personnel.py --tv ». Un relais HTTPS remplace Web Station.
   Le clavier virtuel de LG n'existe pas ici : il reste à essayer sur la TV. */
const fs = require('fs');
const http = require('http');
const https = require('https');
const { chromium } = require('playwright');

const [,, BASE, KEY, CERT, CLOCK, ACCOUNT, PASSWORD, ONLY = ''] = process.argv;
const BACK = 461, YELLOW = 405, GREEN = 404, BLUE = 406;
const PERSONAL = /mer\.jpg|plage|Secrets|Vacances|racine\.jpg|p\d\d\.jpg|view=image|view=map|Ville fictive|alice/i;
const failures = [], urls = [];
let page, context, address;

function check(name, got, expected) {
  const ok = JSON.stringify(got) === JSON.stringify(expected);
  console.log((ok ? 'ok    ' : 'ECHEC ') + name + (ok ? '' : ` : obtenu ${JSON.stringify(got)}, attendu ${JSON.stringify(expected)}`));
  if (!ok) failures.push(name);
}

const images = { now: 0, most: 0 };
const relay = https.createServer({ key: fs.readFileSync(KEY), cert: fs.readFileSync(CERT) }, (request, response) => {
  const [hostname, port] = BASE.split(':');
  const image = request.url.includes('view=image');
  urls.push(decodeURIComponent(request.url));
  if (image) images.most = Math.max(images.most, ++images.now);
  response.on('close', () => { if (image) images.now--; });
  const up = http.request({ hostname, port, path: request.url, method: request.method, headers: { ...request.headers, 'x-essai-tls': '1' } }, (answer) => {
    response.writeHead(answer.statusCode, answer.headers);
    answer.pipe(response);
  });
  up.on('error', () => response.destroy());
  request.pipe(up);
});

const remote = (code) => page.evaluate((keyCode) => {
  const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Unidentified' });
  Object.defineProperty(event, 'keyCode', { value: keyCode });
  (document.activeElement || document.body).dispatchEvent(event);
}, code);
const press = (...keys) => keys.reduce((before, key) => before.then(() => page.keyboard.press(key)), Promise.resolve());
const visible = (selector) => page.$$eval(selector, (all) => all.some((el) => el.getClientRects().length > 0));
const text = (selector) => page.textContent(selector);
const names = () => page.$$eval('#grid .tile .label', (all) => all.map((el) => el.firstChild.textContent));
const until = (test, arg) => page.waitForFunction(test, arg, { timeout: 5000 });
const photos = () => page.evaluate(() => state.photos.map((photo) => photo.name)); // leurs tuiles n'ont pas de nom
const untilTile = (name) => until((n) => [...document.querySelectorAll('#grid .tile .label')].some((el) => el.textContent.includes(n)), name);
const untilPhoto = (name) => until((n) => state.photos.some((photo) => photo.name.startsWith(n)), name);
const fields = () => page.evaluate(() => ['account', 'password', 'otp'].map((id) => document.getElementById(`personal-${id}`).value));
const pick = (hasText) => page.locator('.menu-choice', { hasText }).dispatchEvent('click', {}, { timeout: 2000 });
const openTile = (name) => page.evaluate((n) => [...document.querySelectorAll('#grid .tile')].find((t) => t.textContent.includes(n)).click(), name);
const cookie = async () => (await context.cookies()).some((c) => c.name.includes('perso'));
const closed = () => until(() => !state.personal && state.screen === 'gallery' && state.tiles.length > 0);
const delays = (idle, total) => page.evaluate(([i, t]) => {
  if (i) state.personal.idleEnd = performance.now() + i * 1000;
  if (t) state.personal.totalEnd = performance.now() + t * 1000;
  watchPersonal();
}, [idle, total]);

async function fresh() {
  await page.goto(address);
  await untilTile('partage');
}
async function openLogin() {
  await page.locator('#personal-button').dispatchEvent('click');
  await page.waitForSelector('#personal-screen:not(.hidden)', { timeout: 2000 });
}
async function fill(password = PASSWORD) {
  await page.keyboard.type(ACCOUNT);
  await press('Enter');
  await page.keyboard.type(password);
}
async function login() {
  await openLogin();
  await fill();
  await press('Enter', 'Enter');
  await untilTile('Secrets');
}
/* Ce qui reste de personnel dans la page et dans la mémoire du script. */
const remains = () => page.evaluate((source) => {
  const wanted = new RegExp(source, 'i');
  const memory = JSON.stringify([state.photos, state.folders, state.explore, state.tree, state.personal, { ...localStorage }, { ...sessionStorage }]);
  const html = document.documentElement.outerHTML + [...document.querySelectorAll('input')].map((el) => el.value).join();
  return [(html.match(wanted) || [''])[0], (memory.match(wanted) || [''])[0]];
}, PERSONAL.source);

const tests = {
  async 'HTTP'() {
    await page.goto(`http://${BASE}/`);
    await untilTile('partage');
    await page.locator('#personal-button').dispatchEvent('click');
    check('HTTP : explication, sans écran de connexion', [/https/.test(await text('#toast')), await visible('#personal-screen')], [true, false]);
  },

  async 'saisie'() {
    await press('ArrowUp');
    for (let i = 0; i < 6 && await page.evaluate(() => !document.getElementById('personal-button').classList.contains('focused')); i++) await press(i < 3 ? 'ArrowLeft' : 'ArrowRight');
    check('bouton atteint avec les flèches', await page.evaluate(() => document.getElementById('personal-button').classList.contains('focused')), true);
    await press('Enter');
    check('écran ouvert avec OK, champ prêt', [await visible('#personal-screen'), await page.evaluate(() => document.activeElement.id)], [true, 'personal-account']);
    check('champs et boutons au-dessus du clavier de la TV', await page.$$eval('#personal-screen input, #personal-screen button', (all) => all.every((el) => el.getBoundingClientRect().bottom <= innerHeight * 2 / 3)), true);
    await page.keyboard.type('tpim');
    await press('ArrowDown');
    await page.keyboard.type('tpimTP 4é');
    await remote(YELLOW); await remote(GREEN); await remote(BLUE);
    check('lettres et touches de couleur : ni tri, ni diaporama, ni menu', [await fields(), await visible('#menu'), await page.evaluate(() => state.slideshow)], [['tpim', 'tpimTP 4é', ''], false, false]);
    check('mot de passe masqué, champs sans mémoire', await page.evaluate(() => [document.getElementById('personal-password').type,
      ...['account', 'password', 'otp'].map((id) => document.getElementById(`personal-${id}`).autocomplete)]), ['password', 'off', 'off', 'off']);
    await press('ArrowDown', 'ArrowDown', 'ArrowRight', 'Enter');
    check('mot de passe affiché sur demande', await page.evaluate(() => document.getElementById('personal-password').type), 'text');
    for (let i = 0; i < 3 && await visible('#personal-screen'); i++) { await page.waitForTimeout(450); await remote(BACK); }
    check('Retour : dossiers partagés', await visible('#gallery-screen'), true);
    check('sortie : champs vidés', await fields(), ['', '', '']);
    await openLogin();
    check('retour à l’écran : rien de proposé, mot de passe masqué', [await fields(), await page.evaluate(() => document.getElementById('personal-password').type)], [['', '', ''], 'password']);
  },

  async 'connexion refusée'() {
    await page.route(/view=login/, (route) => route.fulfill({ status: 422, contentType: 'application/json', body: '{"error":"x","message":"Refus <b>essai</b>"}' }));
    await openLogin();
    await fill('faux');
    await press('Enter', 'Enter');
    await until(() => document.getElementById('personal-error').textContent.includes('Refus'));
    check('refus : message en texte, champs vidés', [await text('#personal-error'), await fields()], ['Refus <b>essai</b>', ['', '', '']]);
    await page.unrouteAll();
    await fill();
    await press('Enter', 'Enter');
    await untilTile('Secrets');
    check('refus : l’essai suivant aboutit', await page.evaluate(() => state.personal !== null), true);
  },

  async 'sortie pendant une connexion lente'() {
    let release;
    await page.route(/view=login/, async (route) => { const answer = await route.fetch(); await new Promise((done) => { release = done; }); await route.fulfill({ response: answer }); });
    await openLogin();
    await fill();
    const ending = page.waitForRequest(/view=close/, { timeout: 8000 });
    await press('Enter', 'Enter');
    check('envoi : champs vidés aussitôt', await fields(), ['', '', '']);
    await until(() => document.getElementById('personal-error').textContent.includes('Connexion'));
    while (!release) await page.waitForTimeout(50);
    for (let i = 0; i < 3 && await visible('#personal-screen'); i++) { await page.waitForTimeout(450); await remote(BACK); }
    release();
    await ending;
    await page.waitForTimeout(400);
    check('réponse tardive : session refermée, écran partagé', [await cookie(), await page.evaluate(() => state.personal), (await names()).includes('partage')], [false, null, true]);
  },

  async 'dossiers'() {
    await login();
    check('racine : dossiers puis photo', [await names(), await photos()], [['Films', 'Secrets', 'Vacances'], ['racine.jpg']]);
    check('titre et bouton de fermeture visibles', [await text('#breadcrumb'), await text('#personal-button'), await visible('#personal-button')], ['Espace personnel', 'Fermer l’espace personnel', true]);
    await openTile('Vacances');
    await untilTile('Ete');
    await openTile('Ete');
    await untilPhoto('p00');
    check('sous-dossier : titre toujours là', /Espace personnel.*Vacances.*Ete/.test(await text('#breadcrumb')), true);
    images.most = 0;
    for (let i = 0; i < 8; i++) { await press('ArrowDown'); await page.waitForTimeout(120); }
    check('grille : toutes les photos en descendant', (await photos()).length, 30);
    await page.waitForTimeout(600);
    check('images : quatre à la fois au plus', images.most <= 4, true);
    await press('Enter');
    check('plein écran', await page.evaluate(() => state.screen), 'viewer');
    await remote(BACK); await remote(BACK);
    await untilTile('Ete');
    await remote(BACK);
    await untilTile('Secrets');
    check('Retour : dossier quitté encore choisi', await page.$eval('#grid .tile.focused .label', (el) => el.firstChild.textContent), 'Vacances');
    await openTile('Films');
    await untilPhoto('z.jpg');
    check('dossier de vidéos : la photo seule', await photos(), ['z.jpg']);
    await remote(BACK);
    await untilTile('Secrets');
    await remote(BACK);
    check('Retour au premier dossier : propose de fermer', [await visible('#menu'), await page.$$eval('.menu-choice', (all) => all.map((el) => el.textContent))], [true, ['Fermer', 'Rester']]);
    await pick('Rester');
    check('Rester : toujours ouvert', await page.evaluate(() => state.personal !== null), true);
    await remote(BACK);
    await pick('Fermer');
    await closed();
    await page.waitForTimeout(400);
    check('Fermer : dossiers partagés, cookie effacé, rien ne reste', [(await names()).includes('partage'), await cookie(), await remains()], [true, false, ['', '']]);
    check('Fermer : bouton Explorer revenu', await visible('#explore-button'), true);
  },

  async 'années, infos et carte'() {
    await login();
    await remote(BLUE);
    await pick('Par année et par mois');
    await untilTile('2023');
    check('années', await names(), ['2023', '2022', '2020', '2019', '2015']);
    await openTile('2020');
    await untilTile('Juillet');
    await openTile('Juillet');
    await untilPhoto('mer.jpg');
    check('mois : titre', /Espace personnel.*2020.*Juillet/.test(await text('#breadcrumb')), true);
    await press('Enter', 'ArrowUp');
    await until(() => document.getElementById('map-img').naturalWidth > 0);
    check('informations : description en texte', [/Plage <b>privée<\/b>/.test(await text('#info-list')), await page.$$eval('#info-list b', (all) => all.length)], [true, 0]);
    check('informations : une seule partie, avec la note', [await page.$$eval('#info-list h3', (all) => all.map((el) => el.textContent)), (await text('#info-list')).includes('★★★☆☆')], [['Dans Synology Photos'], true]);
    check('mots-clés personnels : simple texte', [(await text('#info-list')).includes('<i>mer</i>'), await page.$$eval('.info-tag.link, #info-list i', (all) => all.length)], [true, 0]);
    await page.evaluate(() => closePersonal());
    await closed();
    check('fermeture depuis le plein écran : rien ne reste', await remains(), ['', '']);
    check('adresses : ni nom, ni compte, ni position', urls.filter((url) => /alice|Secrets|mer\.jpg|Mot de|48\.8/.test(url)), []);
  },

  async 'diaporama'() {
    await login();
    await page.evaluate(() => { SLIDE_SECONDS.unshift(1); state.slideSeconds = 1; });
    await remote(GREEN);
    await pick('sous-dossiers');
    await until(() => state.slideshow);
    const seen = new Set(), texts = {};
    for (let i = 0; i < 40 && seen.size < 6; i++) {
      const [name, caption] = await page.evaluate(() => [state.screen === 'viewer' ? viewerPhoto().name : '', $('caption-text').textContent + $('caption-date').textContent]);
      seen.add(name);
      texts[name] = caption;
      await page.waitForTimeout(200);
    }
    check('diaporama : avance, d’un dossier à l’autre, sans la photo disparue', [seen.has('racine.jpg'), seen.has('z.jpg'), seen.size >= 6, await text('#viewer-error')], [true, true, true, '']);
    check('diaporama, photo sans description : nom et date', texts['z.jpg'], 'z.jpg · 02/01/2015');
    const alive = page.waitForResponse(/view=alive/, { timeout: 3000 });
    await page.evaluate(() => { state.personal.aliveAt -= 61000; });
    check('diaporama : signalé au NAS', await alive.then(() => true, () => false), true);
    await until(() => !state.personal.asking);
    await delays(0, 20);
    check('deux heures : avertissement pendant le diaporama', [await visible('#personal-warning'), /2 heures/.test(await text('#personal-warning-text'))], [true, true]);
    await delays(0, 1);
    await closed();
    check('deux heures : diaporama arrêté, rien ne reste', [await page.evaluate(() => state.slideshow), await remains()], [false, ['', '']]);
  },

  async 'diaporama qui recommence'() {
    await login();
    await page.evaluate(() => { SLIDE_SECONDS.unshift(1); state.slideSeconds = 1; });
    await openTile('Secrets');
    await untilPhoto('plage');
    await remote(GREEN);
    await pick('Ce dossier seulement');
    await until(() => state.slideshow);
    let asked = 0;
    page.on('request', (request) => { if (/view=alive/.test(request.url())) asked++; });
    const first = await page.evaluate(() => state.photos.find((photo) => photo.supported && photo.name !== 'disparue.jpg').path);
    await page.evaluate(() => { state.personal.aliveAt -= 61000; });
    await page.waitForTimeout(1500);
    check('premier tour : compte comme une action', asked, 1);
    await until(() => document.getElementById('toast').textContent.startsWith('Fin du diaporama'));
    await page.waitForFunction((path) => state.slideshow && viewerPhoto().path === path, first, { timeout: 14000 });
    check('diaporama personnel : recommence à la première photo', await text('#viewer-error'), '');
    await page.evaluate(() => { state.personal.aliveAt -= 61000; });
    await page.waitForTimeout(2500);
    check('recommencé tout seul : ne compte plus', asked, 1);
    await delays(29);
    check('recommencé tout seul : avertissement', [await visible('#personal-warning'), await page.evaluate(() => state.slideshow)], [true, true]);
    await press('ArrowUp');
    await until(() => document.getElementById('personal-warning').classList.contains('hidden'));
    check('touche : prolonge, le diaporama continue', [asked, await page.evaluate(() => [state.slideshow, state.infoOpen, state.personal.idleEnd - performance.now() > 500000])], [2, [true, false, true]]);
    await until(() => document.getElementById('toast').textContent.startsWith('Fin du diaporama') && !document.getElementById('toast').classList.contains('hidden'));
    await page.waitForFunction((path) => state.slideshow && !state.ending && viewerPhoto().path === path, first, { timeout: 14000 });
    await delays(1);
    await closed();
    check('10 minutes sans touche : fermé, rien ne reste', [/10 minutes/.test(await text('#toast')), await page.evaluate(() => state.slideshow), await remains()], [true, false, ['', '']]);
  },

  async 'images en panne ou disparues'() {
    await login();
    await openTile('Vacances');
    await untilTile('Ete');
    await openTile('Ete');
    await untilPhoto('p00');
    const unit = await page.evaluate(() => state.photos.find((photo) => photo.name === 'p04.jpg').thumb.unit);
    await page.evaluate(() => { SLIDE_SECONDS.unshift(1); state.slideSeconds = 1; });
    let asked = 0, down = false;
    await page.route(/view=image.*w=1920/, (route) => {
      asked++;
      if (down) return route.fulfill({ status: 502, contentType: 'application/json', body: '{"error":"down","message":"Panne essai"}' });
      return route.request().url().includes(`id=${unit}&`) ? route.fulfill({ status: 404, contentType: 'application/json', body: '{"error":"not_found","message":"Disparue"}' }) : route.continue();
    });
    const names = [];
    const watch = async (enough) => {
      for (let i = 0; i < 100 && !enough(); i++) {
        const name = await page.evaluate(() => (viewerPhoto() && state.screen === 'viewer' ? viewerPhoto().name.slice(0, 3) : ''));
        if (name && names[names.length - 1] !== name) names.push(name);
        await page.waitForTimeout(100);
      }
    };
    await press('Enter');
    await remote(GREEN);
    await watch(() => names.includes('p06'));
    const shown = names.filter((name) => name !== 'p04'); // demandée, puis sautée
    check('photo disparue : sautée, le diaporama continue dans l’ordre', shown.slice(0, 6), ['p00', 'p01', 'p02', 'p03', 'p05', 'p06']);
    check('photo disparue : écartée, pas les autres', await page.evaluate(() => viewerPhotos().filter((photo) => !photo.supported).map((photo) => photo.name)), ['p04.jpg']);
    down = true;
    asked = 0;
    const before = names.length, start = Date.now();
    await watch(() => Date.now() - start > 4000);
    down = false;
    check(`panne de 4 secondes : pas de demandes ni de photos enchaînées (${asked} demandes, ${names.length - before} photos)`, [asked <= 30, names.length - before <= 5], [true, true]);
    check('panne : aucune photo retirée, diaporama toujours en marche', await page.evaluate(() => [viewerPhotos().filter((photo) => !photo.supported).length, state.slideshow]), [1, true]);
    const after = names.length;
    await watch(() => names.length >= after + 2);
    await until(() => document.getElementById('viewer-error').textContent === '' && document.querySelector('.viewer-img.shown').naturalWidth > 0);
    check('après la panne : images revenues, dans l’ordre, sans repartir au début', names.join() === [...names].sort().join(), true);
  },

  async 'avertissement'() {
    await login();
    await delays(45);
    check('45 secondes : aucun avertissement', await visible('#personal-warning'), false);
    await delays(29);
    check('29 secondes : avertissement', [await visible('#personal-warning'), /29 s/.test(await text('#personal-warning-text'))], [true, true]);
    const position = await page.evaluate(() => state.focusIndex);
    await press('ArrowRight');
    await until(() => document.getElementById('personal-warning').classList.contains('hidden'));
    check('touche : prolonge et ne fait rien d’autre', await page.evaluate((p) => [state.focusIndex === p, state.personal.idleEnd - performance.now() > 500000], position), [true, true]);
    await press('ArrowRight');
    check('touche suivante : normale', await page.evaluate((p) => state.focusIndex === p + 1, position), true);
    await delays(600, 25);
    await press('ArrowRight');
    check('deux heures : la touche agit, l’avertissement reste', [await page.evaluate((p) => state.focusIndex === p + 2, position), await visible('#personal-warning')], [true, true]);
    await delays(1, 3000);
    await closed();
    await until(() => /10 minutes/.test(document.getElementById('toast').textContent));
    await page.waitForTimeout(300);
    check('10 minutes : fermé, rien ne reste', [await visible('#personal-warning'), await cookie(), await remains()], [false, false, ['', '']]);
  },

  async 'fermée par le NAS'() {
    await login();
    const now = Number(fs.readFileSync(CLOCK, 'utf8'));
    fs.writeFileSync(CLOCK, String(now + 700));
    await openTile('Secrets');
    await closed();
    await page.waitForTimeout(300);
    check('délai dépassé au NAS : message, dossiers partagés, rien ne reste', [(await text('#toast')) !== '', (await names()).includes('partage'), await remains()], [true, true, ['', '']]);
  },

  async 'application rouverte'() {
    await login();
    await page.reload();
    await untilTile('partage');
    await page.waitForTimeout(500);
    check('application rouverte : il faut se reconnecter', [await cookie(), await text('#personal-button'), await remains()], [false, 'Espace personnel', ['', '']]);
  },

  async 'webradio'() {
    let asked = 0;
    const silence = Buffer.alloc(8044, 128);
    silence.write('RIFF'); silence.writeUInt32LE(8036, 4); silence.write('WAVEfmt ', 8); silence.writeUInt32LE(16, 16); silence.writeUInt16LE(1, 20);
    silence.writeUInt16LE(1, 22); silence.writeUInt32LE(8000, 24); silence.writeUInt32LE(8000, 28); silence.writeUInt16LE(1, 32); silence.writeUInt16LE(8, 34);
    silence.write('data', 36); silence.writeUInt32LE(8000, 40);
    await page.route(/coderadio/, (route) => { asked++; return route.fulfill({ contentType: 'audio/wav', body: silence }); });
    await openTile('partage');
    await untilPhoto('commune');
    await remote(GREEN);
    await page.waitForTimeout(1500);
    check('webradio : demandée malgré la protection de la page', asked > 0, true);
  },
};

(async () => {
  await new Promise((done) => { relay.listen(0, '127.0.0.1', done); });
  address = `https://127.0.0.1:${relay.address().port}/`;
  const browser = await chromium.launch();
  const errors = [];
  for (const [name, test] of Object.entries(tests).filter(([one]) => one.includes(ONLY))) {
    context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, ignoreHTTPSErrors: true });
    for (const url of [address, `http://${BASE}/`]) await context.request.post(`${url}api.php?action=login`, { data: { pin: '246813' } });
    page = await context.newPage();
    page.on('pageerror', (error) => errors.push(`${name} : ${error.message}`));
    page.on('console', (message) => { if (/Content Security Policy/.test(message.text())) errors.push(`${name} : ${message.text()}`); });
    try {
      await fresh();
      await test();
      await page.evaluate(() => { if (state.personal) closePersonal(); });
      await page.waitForTimeout(200);
    } catch (error) {
      check(`${name} : test mené au bout`, error.message.split('\n')[0], 'oui');
      await page.evaluate(() => { if (state.personal) closePersonal(); }).catch(() => {});
    }
    await context.close();
  }
  check('aucune erreur JavaScript, rien de bloqué par la protection de la page', errors, []);
  await browser.close();
  console.log(failures.length ? `\n${failures.length} échec(s)` : '\nTout est correct.');
  process.exit(failures.length ? 1 : 0);
})();
