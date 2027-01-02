/* Test de l'écran de la TV pour modifier ses photos dans l'espace personnel.
   Lancé par « python3 tests/test-modification-perso.py --tv ». Un relais HTTPS remplace Web Station.
   Les essais se suivent : le NAS n'accepte qu'un espace personnel ouvert à la fois. */
const fs = require('fs');
const http = require('http');
const https = require('https');
const { chromium } = require('playwright');

const [,, BASE, KEY, CERT, CONTROL, PEOPLE, CODE, ONLY = ''] = process.argv;
const PASSWORDS = JSON.parse(PEOPLE), [ALICE, BRUNO] = Object.keys(PASSWORDS);
const BACK = 461;
const ADD = 'Ajouter une description', UNDO = 'Rétablir le texte précédent', ADD_TAGS = 'Ajouter des mots-clés', EDIT_TAGS = 'Modifier les mots-clés';
const failures = [], urls = [];
let page, address;

function check(name, got, expected) {
  const ok = JSON.stringify(got) === JSON.stringify(expected);
  console.log((ok ? 'ok    ' : 'ECHEC ') + name + (ok ? '' : ` : obtenu ${JSON.stringify(got)}, attendu ${JSON.stringify(expected)}`));
  if (!ok) failures.push(name);
}

const relay = https.createServer({ key: fs.readFileSync(KEY), cert: fs.readFileSync(CERT) }, (request, response) => {
  const [hostname, port] = BASE.split(':');
  urls.push(`${request.method} ${decodeURIComponent(request.url)}`);
  const up = http.request({ hostname, port, path: request.url, method: request.method, agent: false, headers: { ...request.headers, 'x-essai-tls': '1' } }, (answer) => {
    delete answer.headers.connection;
    response.writeHead(answer.statusCode, answer.headers);
    answer.pipe(response);
  });
  up.on('error', () => response.destroy());
  request.pipe(up);
});
relay.keepAliveTimeout = 0;

const sleep = (ms) => new Promise((done) => { setTimeout(done, ms); });
const control = async (body) => (await fetch(CONTROL, { method: 'POST', body: JSON.stringify(body) })).json();
/* [[description, mots-clés] de Synology Photos, ceux du fichier] */
const real = async (name) => (await control({ path: `Essai/${name}` })).texts;
const until = async (test, arg, what = String(test)) => {
  try { await page.waitForFunction(test, arg, { timeout: 9000 }); } catch (error) { throw new Error(`jamais obtenu : ${what.slice(0, 120)}`); }
};
const press = async (...keys) => { for (const key of keys) await page.keyboard.press(key); };
const remote = (code) => page.evaluate((keyCode) => {
  const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Unidentified' });
  Object.defineProperty(event, 'keyCode', { value: keyCode });
  (document.activeElement || document.body).dispatchEvent(event);
}, code);
const all = (selector) => page.$$eval(selector, (found) => found.map((el) => el.textContent));
const lines = () => all('#info-list .info-edit');
const hasLines = (...wanted) => until((l) => JSON.stringify([...document.querySelectorAll('#info-list .info-edit')].map((el) => el.textContent)) === l, JSON.stringify(wanted), `lignes ${wanted.join(' | ')}`);
const message = () => page.textContent('#edit-message');
const says = (text) => until((t) => document.getElementById('edit-message').textContent.includes(t), text, `message « ${text} »`);
const toast = (text) => until((t) => !document.getElementById('toast').classList.contains('hidden') && document.getElementById('toast').textContent.includes(t), text, `annonce « ${text} »`);
const value = () => page.$eval('#edit-input', (el) => el.value);
const editing = () => until(() => state.edit !== null, undefined, 'saisie ouverte');
const closed = () => until(() => !state.edit && document.getElementById('edit-panel').classList.contains('hidden'), undefined, 'saisie fermée');
const hasTags = (...names) => until((l) => state.edit && !state.edit.busy && JSON.stringify([...document.querySelectorAll('#edit-tags button')].map((el) => el.textContent).sort()) === l, JSON.stringify([...names].sort()), `mots-clés ${names.join(' | ')}`);
const saves = () => urls.filter((url) => url.includes('view=save')).length;
const type = async (text) => { await press('Control+A', 'Delete'); if (text) await page.keyboard.insertText(text); };
const pick = async (text) => { await page.locator('.info-edit', { hasText: text }).first().click(); await editing(); };

const login = async (account = ALICE) => {
  await page.evaluate(async ([name, password]) => personalOpened(await personalPost('login', { account: name, password, otp: '' })), [account, PASSWORDS[account]]);
  await until(() => state.personal && state.folders.length > 0 && !state.exploring, undefined, 'espace personnel');
};
/* Ouvre un dossier de l'espace personnel, une photo, puis ses infos. */
const open = async (name, folder = 'Essai') => {
  await page.evaluate((wanted) => { openExplore({ view: 'folder', id: state.folders.find((f) => f.name === wanted).id, name: wanted, back: herePersonal() }); }, folder);
  await until((n) => state.photos.some((photo) => photo.name === n), name);
  await show(name);
};
const show = async (name) => {
  await page.evaluate((n) => openViewer(state.photos.findIndex((photo) => photo.name === n)), name);
  await until((n) => state.screen === 'viewer' && viewerPhoto().name === n, name);
  await page.evaluate(() => setInfoOpen(true));
  await until(() => (viewerPhoto().synology || viewerPhoto().synologyError) && !document.querySelector('.info-wait'), undefined, 'infos');
};
const idle = () => page.evaluate(() => { state.personal.idleEnd = performance.now(); watchPersonal(); });
const shared = () => until(() => !state.personal && state.screen === 'gallery' && state.tiles.length > 0, undefined, 'retour au partagé');
/* Textes personnels encore dans la page. */
const remains = (source) => page.evaluate((text) => [document.documentElement.outerHTML + [...document.querySelectorAll('input')].map((el) => el.value).join()].filter((html) => html.includes(text)).length, source);

const tests = {
  async 'réglage absent'() {
    await page.route(/view=login/, async (route) => { const answer = await route.fetch(); const body = await answer.json(); delete body.editable; await route.fulfill({ response: answer, json: body }); });
    urls.length = 0;
    await login();
    await page.evaluate(() => { openExplore({ view: 'folder', id: state.folders.find((f) => f.name === 'Essai').id, name: 'Essai', back: herePersonal() }); });
    await until(() => state.photos.length > 5);
    await page.evaluate(() => { openViewer(state.photos.findIndex((photo) => photo.name === 'avant.jpg')); setInfoOpen(true); });
    await sleep(1200);
    check('réglage absent : infos comme avant, aucune demande nouvelle', [await lines(), (await all('#info-list')).join().includes('avant'), urls.filter((url) => /view=(edit|save|tags)/.test(url))], [[], true, []]);
  },

  async 'description'() {
    await login();
    await open('un.jpg');
    check('photo sans texte : deux lignes', await lines(), [ADD, ADD_TAGS]);
    await pick(ADD);
    check('prévient : fichier d’origine modifié, sans copie', [/fichier d’origine.*aucune copie/.test(await message()), await value()], [true, '']);
    await type('mon texte <b>à moi</b>');
    await press('Enter');
    await toast('Enregistré.');
    await hasLines('mon texte <b>à moi</b>', ADD_TAGS);
    check('enregistré des deux côtés, sans code demandé, montré sur la photo', [await real('un.jpg'), await page.textContent('#caption-text')], [[['mon texte <b>à moi</b>', []], ['mon texte <b>à moi</b>', []]], 'mon texte <b>à moi</b>']);
    await pick('mon texte');
    await type('deuxième');
    await press('Enter');
    await hasLines('deuxième', ADD_TAGS, UNDO);
    await pick(UNDO);
    check('rétablir : ancien texte proposé', await value(), 'mon texte <b>à moi</b>');
    await type('');
    await press('Enter');
    await until(() => state.edit.mode === 'erase');
    await press('Enter');
    await hasLines(ADD, ADD_TAGS, UNDO);
    check('effacé des deux côtés', await real('un.jpg'), [['', []], ['', []]]);
    await page.evaluate(() => setInfoOpen(false));
    await show('un.jpg');
    check('fenêtre rouverte : plus rien à rétablir', await lines(), [ADD, ADD_TAGS]);
    await show('deux.jpg');
    await press('ArrowDown', 'Enter');
    await editing();
    await type('à la télécommande');
    await press('ArrowDown', 'Enter');
    await hasLines('à la télécommande', ADD_TAGS);
    check('à la télécommande', (await real('deux.jpg'))[1][0], 'à la télécommande');
  },

  async 'image après une modification'() {
    await login();
    await open('un.jpg');
    const key = () => page.evaluate(() => viewerPhoto().thumb.key);
    const before = await key();
    await page.locator('.info-edit').first().click();
    await editing();
    await type('nouvelle clé');
    await press('Enter');
    await toast('Enregistré.');
    await until((old) => viewerPhoto().thumb.key !== old, before, 'nouvelle clé de l’image');
    const refused = [];
    page.on('response', (answer) => { if (answer.url().includes('view=image') && answer.status() !== 200) refused.push(answer.status()); });
    await page.evaluate(() => { setInfoOpen(false); });
    await show('deux.jpg');
    await show('un.jpg');
    await sleep(600);
    check('photo modifiée, quittée puis revue : image visible', [refused, await page.$$eval('.viewer-img.shown', (found) => found.some((el) => el.getClientRects().length > 0 && el.complete && el.naturalWidth > 0))], [[], true]);
    await page.evaluate(() => { setInfoOpen(false); });
    await remote(BACK);
    await until(() => state.screen === 'gallery');
    await sleep(600);
    check('retour à la grille : aucune image refusée', refused, []);
  },

  async 'mots-clés'() {
    await login();
    await open('mots.jpg');
    await pick(EDIT_TAGS);
    await type('commun');
    await until(() => editLibrary !== null);
    await sleep(200);
    check('propositions : jamais un mot-clé de l’espace partagé ou d’une autre personne', [await page.evaluate(() => editLibrary.filter((name) => /partage|bruno/.test(name))), await all('#edit-suggestions button')], [[], []]);
    await type('secr');
    await until(() => document.querySelector('#edit-suggestions button'), undefined, 'proposition');
    await page.click('#edit-suggestions button');
    await hasTags('commun perso ✕', 'secret ✕');
    await type('vue, mer');
    await press('Enter');
    await hasTags('commun perso ✕', 'secret ✕', 'vue ✕', 'mer ✕');
    await page.locator('#edit-tags button', { hasText: 'secret' }).click();
    await until(() => state.edit.mode === 'remove');
    await press('Enter');
    await hasTags('commun perso ✕', 'vue ✕', 'mer ✕');
    const names = ['commun perso', 'mer', 'vue'];
    check('ajoutés et retiré, des deux côtés', await real('mots.jpg'), [['', names], ['', names]]);
    await page.click('#edit-cancel');
    await closed();
    await until(() => document.querySelector('#info-list').textContent.includes('vue'));
    check('infos à jour', (await lines()).includes('Annuler la dernière modification des mots-clés'), true);
    await page.locator('.info-edit', { hasText: 'Annuler' }).click();
    await hasTags('commun perso ✕', 'vue ✕', 'mer ✕', 'secret ✕');
    await page.click('#edit-cancel');
    await closed();
  },

  async 'autres photos'() {
    await login();
    await open('seul.jpg');
    check('texte différent dans le fichier : montré à part', await lines(), ['du fichier', 'de Synology', EDIT_TAGS]);
    await pick('du fichier');
    check('prévient que les deux seront remplacés', [await value(), (await message()).includes('les deux seront remplacés')], ['du fichier', true]);
    await press('Enter');
    await hasLines('du fichier', EDIT_TAGS, UNDO);
    check('mot-clé du fichier gardé', await real('seul.jpg'), [['du fichier', ['ancien']], ['du fichier', ['ancien']]]);
    await show('image.webp');
    await pick(ADD);
    check('WebP : annoncé avant', (await message()).includes('Synology Photos seulement'), true);
    await press('Escape');
    await page.click('#edit-cancel').catch(() => {});
    await closed();
    for (const name of ['autre.jpg', 'iphone.heic']) {
      await show(name);
      check(`${name} : aucune commande`, await lines(), []);
    }
    await control({ suspend: true });
    await page.evaluate(() => { state.photos.forEach((photo) => { photo.synology = null; }); });
    await show('avant.jpg');
    await control({ suspend: false });
    check('modifications arrêtées : raison donnée, aucune commande', [await lines(), (await all('#info-list')).join().includes('Modifications arrêtées')], [[], true]);
  },

  async 'réponse perdue'() {
    await login();
    await open('trois.jpg');
    await pick(ADD);
    await type('perdu');
    await page.route(/view=save/, (route) => route.abort());
    await press('Enter');
    await says('non confirmée');
    check('rien d’enregistré : dit, texte gardé', [await value(), (await real('trois.jpg'))[0][0]], ['perdu', '']);
    await page.unroute(/view=save/);
    await page.route(/view=save/, async (route) => { await route.fetch(); await route.abort(); });
    const { sent } = await control({});
    await press('Enter');
    await toast('pas pu être contrôlé');
    await hasLines('perdu', ADD_TAGS);
    check('enregistré quand même : reconnu, une seule écriture', (await control({})).sent - sent, 1);
  },

  async 'fermeture pendant la saisie'() {
    await login();
    await open('avant.jpg');
    await pick('avant');
    await type('texte en cours');
    await idle();
    await shared();
    await toast('Votre texte est gardé');
    check('dix minutes sans action : rien dans la page', [await remains('texte en cours'), await remains('avant.jpg'), await page.evaluate(() => state.edit)], [0, 0, null]);
    await login(BRUNO);
    check('autre personne : texte oublié', await page.evaluate(() => editDraft), null);
    await page.evaluate(() => closePersonal());
    await shared();
    await login();
    await open('avant.jpg');
    await pick('avant');
    check('puis la première : rien à retrouver', await value(), 'avant');
    await type('texte en cours');
    await idle();
    await shared();
    await login();
    await open('deux.jpg');
    await page.locator('.info-edit').first().click();
    await editing();
    check('même personne, autre photo : rien de mélangé', (await value()).includes('en cours'), false);
    await page.click('#edit-cancel');
    await closed();
    await show('avant.jpg');
    await pick('avant');
    check('même personne, même photo : texte retrouvé, et dit', [await value(), (await message()).includes('pas encore enregistré')], ['texte en cours', true]);
    await press('Enter');
    await toast('Enregistré.');
    check('texte retrouvé : enregistré', (await real('avant.jpg'))[0][0], 'texte en cours');

    await hasLines('texte en cours', ADD_TAGS, UNDO);
    await pick('texte en cours');
    await type('après DSM');
    await control({ closed: true });
    await press('Enter');
    await shared();
    await toast('Votre texte est gardé');
    await login();
    await open('avant.jpg');
    await pick('texte en cours');
    check('fermée par DSM à l’envoi : texte retrouvé, rien écrit', [await value(), (await real('avant.jpg'))[0][0]], ['après DSM', 'texte en cours']);
    await type('encore autre');
    await page.evaluate(() => closePersonal());
    await shared();
    check('fermeture demandée : tout est effacé', [await page.evaluate(() => editDraft), await remains('encore autre')], [null, 0]);

    await login();
    await open('avant.jpg');
    await pick('texte en cours');
    await type('trop tard');
    await idle();
    await shared();
    await page.evaluate(() => { editDraft.end = performance.now() - 1; });
    await login();
    check('dix minutes après : texte oublié', await page.evaluate(() => editDraft), null);
  },

  async 'fermeture pendant l’enregistrement'() {
    await login();
    await open('trois.jpg');
    await page.locator('.info-edit').first().click();
    await editing();
    await type('tardif');
    await control({ set: { write_delay: 1.5 } });
    await press('Enter');
    await says('Enregistrement…');
    await idle();
    await shared();
    await sleep(3500);
    await control({ set: { write_delay: 0 } });
    check('réponse arrivée après : aucun texte personnel dans la page', [await remains('tardif'), await page.evaluate(() => [state.personal, state.edit, state.screen])], [0, [null, null, 'gallery']]);
  },

  async 'deux espaces'() {
    await login();
    await open('mots.jpg');
    await pick(EDIT_TAGS);
    await until(() => editLibrary !== null);
    await page.evaluate(() => closePersonal());
    await shared();
    check('fermé : mots-clés oubliés', [await page.evaluate(() => editLibrary), await remains('commun perso')], [null, 0]);
    await login();
    await open('mots.jpg');
    await page.route(/action=personal&view=tags/, async (route) => { const answer = await route.fetch(); await sleep(900); await route.fulfill({ response: answer }); });
    await pick(EDIT_TAGS);
    await page.evaluate(() => closePersonal());
    await shared();
    await sleep(1300);
    check('liste reçue après la fermeture : ignorée', await page.evaluate(() => editLibrary), null);
    await page.evaluate(async (code) => { await editRequest('unlock', { code }); await openFolder('partage'); }, CODE);
    await until(() => state.photos.length === 1);
    await page.evaluate(() => { openViewer(0); setInfoOpen(true); });
    await until(() => document.querySelector('.info-edit.tags'), undefined, 'modification dans l’espace partagé');
    await page.click('.info-edit.tags');
    await editing();
    await type('commun');
    await until(() => editLibrary !== null);
    check('espace partagé : ses mots-clés seulement', await page.evaluate(() => editLibrary), ['commun partage']);
    check('espace partagé : pas l’avertissement des photos personnelles', (await message()).includes('aucune copie'), false);
  },
};

(async () => {
  await new Promise((done) => { relay.listen(0, '127.0.0.1', done); });
  address = `https://127.0.0.1:${relay.address().port}/`;
  const browser = await chromium.launch();
  const errors = [], seen = [];
  for (const [name, test] of Object.entries(tests).filter(([title]) => title.includes(ONLY))) {
    const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, ignoreHTTPSErrors: true });
    await context.request.post(`${address}api.php?action=login`, { data: { pin: '246813' } });
    page = await context.newPage();
    await page.route(/jamais-demandee/, (route) => route.continue()); // interception prête avant l'ouverture
    page.on('pageerror', (error) => errors.push(`${name} : ${error.message}`));
    page.on('console', (entry) => { if (/Content Security Policy/.test(entry.text())) errors.push(`${name} : ${entry.text()}`); });
    try {
      await page.goto(address);
      await until(() => state.tiles.length > 0);
      await test();
    } catch (error) {
      check(`${name} : test mené au bout`, error.message.split('\n')[0], 'oui');
    }
    seen.push(...urls.splice(0));
    await context.close();
  }
  check('aucune erreur JavaScript, rien de bloqué par la protection de la page', errors, []);
  check('adresses : ni numéro, ni texte pour modifier', seen.filter((url) => /action=personal/.test(url) && /view=(edit|save|tags)/.test(url) && !/^(POST|GET) \/api\.php\?action=personal&view=(edit|save|tags)$/.test(url)), []);
  await browser.close();
  console.log(failures.length ? `\n${failures.length} échec(s)` : '\nTout est correct.');
  process.exit(failures.length ? 1 : 0);
})();
