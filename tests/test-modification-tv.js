/* Test de l'écran de la TV pour modifier la description d'une photo.
   Lancé par « python3 tests/test-modification.py --tv ». Un relais HTTPS remplace Web Station.
   Le clavier virtuel de LG n'existe pas ici : il reste à essayer sur la TV. */
const fs = require('fs');
const http = require('http');
const https = require('https');
const { chromium } = require('playwright');

const [,, BASE, KEY, CERT, CONTROL, CODE, ONLY = ''] = process.argv;
const BACK = 461, RED = 403, GREEN = 404, YELLOW = 405, BLUE = 406;
const ADD = 'Ajouter une description', UNDO = 'Rétablir le texte précédent';
const ADD_TAGS = 'Ajouter des mots-clés', EDIT_TAGS = 'Modifier les mots-clés', UNDO_TAGS = 'Annuler la dernière modification des mots-clés';
const HARD = 'L’été d\'Anaïs : « cœur » "guillemets" \\ & <b>gras</b> 😀';
const failures = [];
let address;

function check(name, got, expected) {
  const ok = JSON.stringify(got) === JSON.stringify(expected);
  console.log((ok ? 'ok    ' : 'ECHEC ') + name + (ok ? '' : ` : obtenu ${JSON.stringify(got)}, attendu ${JSON.stringify(expected)}`));
  if (!ok) failures.push(name);
}

/* Un enregistrement à la fois : plusieurs essais menés ensemble se gêneraient, car le NAS refuse après 5 secondes d'attente. */
let saving = Promise.resolve();
const relay = https.createServer({ key: fs.readFileSync(KEY), cert: fs.readFileSync(CERT) }, (request, response) => {
  const [hostname, port] = BASE.split(':');
  const send = () => new Promise((done) => {
    const up = http.request({ hostname, port, path: request.url, method: request.method, agent: false, headers: { ...request.headers, 'x-essai-tls': '1' } }, (answer) => {
      delete answer.headers.connection; // celle de PHP se ferme, pas celle du navigateur
      response.writeHead(answer.statusCode, answer.headers);
      answer.pipe(response);
      answer.on('close', done);
    });
    up.on('error', () => { response.destroy(); done(); });
    request.pipe(up);
  });
  if (request.url.includes('view=save')) saving = saving.then(send);
  else send();
});
relay.keepAliveTimeout = 0; // sinon, fermer une connexion au moment où la page s'en sert ferait échouer un envoi
const sleep = (ms) => new Promise((done) => { setTimeout(done, ms); });

/* Ce que savent vraiment Synology Photos et le fichier : { known, file } ; text : changé ailleurs. */
const real = async (path, text) => (await fetch(CONTROL, { method: 'POST', body: JSON.stringify({ path, text }) })).json();
/* De même pour les mots-clés : [Synology Photos, fichier]. */
const realTags = async (path) => {
  const { known, file } = await (await fetch(CONTROL, { method: 'POST', body: JSON.stringify({ path, tags: true }) })).json();
  return [known, file];
};

class Tv {
  constructor(page, context) {
    Object.assign(this, { page, context, sent: [], urls: [] });
    page.on('request', (request) => {
      const url = new URL(request.url());
      if (!url.pathname.endsWith('api.php')) return;
      this.urls.push(url.search);
      if (url.searchParams.get('action') === 'edit') this.sent.push(url.searchParams.get('view'));
    });
  }
  saves() { return this.sent.filter((view) => view === 'save').length; }
  remote(code) {
    return this.page.evaluate((keyCode) => {
      const event = new KeyboardEvent('keydown', { bubbles: true, cancelable: true, key: 'Unidentified' });
      Object.defineProperty(event, 'keyCode', { value: keyCode });
      (document.activeElement || document.body).dispatchEvent(event);
    }, code);
  }
  async press(...keys) { for (const key of keys) await this.page.keyboard.press(key); }
  async until(test, arg, what = String(test)) {
    try { await this.page.waitForFunction(test, arg, { timeout: 9000 }); } catch (error) { throw new Error(`jamais obtenu : ${what.slice(0, 120)}`); }
  }
  text(selector) { return this.page.textContent(selector); }
  visible(selector) { return this.page.$$eval(selector, (all) => all.some((el) => el.getClientRects().length > 0)); }
  panel() { return this.visible('#edit-panel'); }
  value() { return this.page.$eval('#edit-input', (el) => el.value); }
  message() { return this.text('#edit-message'); }
  says(text) { return this.until((t) => document.getElementById('edit-message').textContent.includes(t), text, `message « ${text} »`); }
  toast(text) { return this.until((t) => !document.getElementById('toast').classList.contains('hidden') && document.getElementById('toast').textContent.includes(t), text, `annonce « ${text} »`); }
  async closed() { await this.until(() => !state.edit && document.getElementById('edit-panel').classList.contains('hidden'), undefined, 'saisie fermée'); }
  lines() { return this.page.$$eval('#info-list .info-edit:not(.tags)', (all) => all.map((el) => el.textContent)); }
  focused() { return this.page.$$eval('#info-list .focused', (all) => all.map((el) => el.textContent)); }
  hasLines(...lines) { return this.until((l) => JSON.stringify([...document.querySelectorAll('#info-list .info-edit:not(.tags)')].map((el) => el.textContent)) === l, JSON.stringify(lines), `lignes ${lines.join(' | ')}`); }
  tagLines() { return this.page.$$eval('#info-list .info-edit.tags', (all) => all.map((el) => el.textContent)); }
  hasTagLines(...lines) { return this.until((l) => JSON.stringify([...document.querySelectorAll('#info-list .info-edit.tags')].map((el) => el.textContent)) === l, JSON.stringify(lines), `lignes ${lines.join(' | ')}`); }
  /* Mots-clés montrés dans l'écran de saisie, et propositions. */
  tags() { return this.page.$$eval('#edit-tags button', (all) => all.map((el) => el.textContent)); }
  async hasTags(...names) {
    try {
      await this.until((l) => state.edit && !state.edit.busy && JSON.stringify([...document.querySelectorAll('#edit-tags button')].map((el) => el.textContent).sort()) === l, JSON.stringify([...names].sort()));
    } catch (error) { throw new Error(`mots-clés ${names.join(' | ')} jamais obtenus : ${JSON.stringify([await this.tags(), await this.message(), await this.value()])}`); }
  }
  suggestions() { return this.page.$$eval('#edit-suggestions button', (all) => all.map((el) => el.textContent)); }
  proposed(name) { return this.until((n) => [...document.querySelectorAll('#edit-suggestions button')].some((el) => el.textContent === n), name, `proposition ${name}`); }
  active() { return this.page.evaluate(() => document.activeElement.id || document.activeElement.textContent); }
  /* ▼ jusqu'à ce bouton de la saisie, puis ▶. */
  async reach(text) {
    for (const key of ['ArrowDown', 'ArrowDown', 'ArrowDown', 'ArrowDown', ...Array(8).fill('ArrowRight')]) {
      if (await this.active() === text) return;
      await this.press(key);
    }
    if (await this.active() !== text) throw new Error(`bouton jamais atteint : ${text}`);
  }
  unlock() { return this.page.evaluate((code) => editRequest('unlock', { code }), CODE); }

  /* Ouvre la photo d'un dossier, puis ses infos ; attend la partie Synology Photos. */
  async open(folder, name = '1.jpg', { unlocked = true, infos = true } = {}) {
    await this.page.goto(address);
    await this.until(() => state.tiles.length > 0);
    if (unlocked) await this.unlock();
    await this.page.evaluate((path) => openFolder(path), `m/${folder}`);
    await this.until((path) => state.path === path && state.photos.length > 0, `m/${folder}`);
    await this.page.evaluate((n) => [...document.querySelectorAll('#grid .tile')].find((t) => (t.dataset.path || '').endsWith(`/${n}`)).click(), name);
    await this.until(() => state.screen === 'viewer');
    if (!infos) return;
    await this.press('ArrowUp');
    await this.ready();
  }
  ready() { return this.until(() => viewerPhoto().synology && !document.querySelector('.info-wait'), undefined, 'infos de Synology Photos'); }
  /* Choisit une ligne avec ▼, puis OK. */
  async choose(text, times = 1) {
    for (let i = 0, seen = 0; i < 15; i++) {
      if ((await this.focused())[0] === text && ++seen === times) { await this.press('Enter'); await this.until(() => state.edit !== null, undefined, 'saisie ouverte'); return; }
      await this.press('ArrowDown');
    }
    throw new Error(`ligne jamais atteinte avec ▼ : ${text}`);
  }
  async type(text) { await this.page.keyboard.press('Control+A'); await this.page.keyboard.press('Delete'); if (text) await this.page.keyboard.insertText(text); }
  caption() { return this.text('#caption-text'); }
  answer(pattern, body, status = 200) { return this.page.route(pattern, (route) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })); }
}

const tests = {
  async 'compte en lecture seule'(tv) {
    await tv.answer(/action=edit&view=status/, { editable: false });
    await tv.open('lecture', '1.jpg', { unlocked: false });
    check('lecture seule : aucune commande, aucune demande en plus', [await tv.lines(), await tv.visible('.info-edit'), tv.sent, tv.urls.filter((url) => url.includes('edit=1'))], [[], false, ['status'], []]);
    await tv.press('ArrowDown');
    check('lecture seule : ▼ ferme la fenêtre, comme avant', await tv.page.evaluate(() => [state.infoOpen, state.screen]), [false, 'viewer']);
  },

  async 'en http'(tv) {
    await tv.context.request.post(`http://${BASE}/api.php?action=login`, { data: { pin: '246813' } });
    await tv.page.goto(`http://${BASE}/`);
    await tv.until(() => state.tiles.length > 0);
    await sleep(300);
    check('http : aucune demande', tv.sent, []);
  },

  async 'vérification lente ou en panne'(tv) {
    await tv.page.route(/action=edit&view=status/, async (route) => { await sleep(2500); await route.continue(); });
    const start = Date.now();
    await tv.page.goto(address);
    await tv.until(() => state.tiles.length > 0);
    check('vérification lente : accueil affiché sans attendre', Date.now() - start < 2000, true);
    await tv.page.evaluate(() => openFolder('m/lent'));
    await tv.until(() => state.path === 'm/lent' && state.photos.length > 0);
    await tv.press('ArrowRight');
    await tv.page.evaluate(() => [...document.querySelectorAll('#grid .tile')].find((t) => (t.dataset.path || '').endsWith('/1.jpg')).click());
    await tv.until(() => state.screen === 'viewer');
    await tv.press('ArrowUp');
    await tv.ready();
    check('réponse pas encore là : infos comme avant', await tv.lines(), []);
    await tv.hasLines(ADD);
    check('réponse arrivée, fenêtre déjà ouverte : commande ajoutée, une seule vérification', tv.sent, ['status']);
    await tv.page.unrouteAll({ behavior: 'ignoreErrors' });
    await tv.page.route(/action=edit&view=status/, (route) => route.fulfill({ status: 500, body: 'panne' }));
    await tv.open('lent', '2.jpg', { unlocked: false });
    check('vérification en panne : comme avant, sans message', [await tv.lines(), await tv.visible('#toast') && /panne|rreur/.test(await tv.text('#toast'))], [[], false]);
  },

  async 'télécommande : ajouter, modifier, rétablir, effacer'(tv) {
    await tv.open('suite', '1.jpg', { unlocked: false });
    const path = 'm/suite/1.jpg';
    check('photo sans texte : une ligne pour en ajouter un', await tv.lines(), [ADD]);
    check('rien de choisi à l’ouverture', await tv.focused(), []);
    await tv.choose(ADD);
    check('saisie : champ vide et prêt', [await tv.value(), await tv.page.evaluate(() => document.activeElement.id), await tv.text('#edit-title')], ['', 'edit-input', 'Description']);
    check('saisie : tout est au-dessus du clavier de la TV', await tv.page.$$eval('#edit-box *', (all) => all.filter((el) => el.getClientRects().length).every((el) => el.getBoundingClientRect().bottom <= innerHeight * 2 / 3)), true);
    await tv.page.keyboard.type('123 tpim');
    for (const key of [RED, GREEN, YELLOW, BLUE]) await tv.remote(key);
    check('lettres, chiffres et couleurs : aucun raccourci', [await tv.value(), await tv.page.evaluate(() => [state.slideshow, state.infoOpen]), await tv.visible('#menu')], ['123 tpim', [false, true], false]);
    await tv.type(`  ${HARD} `);
    await tv.press('Enter');
    await tv.until(() => state.edit && state.edit.mode === 'code');
    check('code demandé, masqué, champ prêt', await tv.page.evaluate(() => [document.activeElement.id, document.getElementById('edit-code').type, document.getElementById('edit-code').value]), ['edit-code', 'password', '']);
    await tv.page.keyboard.type('111111');
    await tv.press('Enter');
    await tv.says('incorrect');
    check('code faux : message, champ vidé, rien d’enregistré', [await tv.page.$eval('#edit-code', (el) => el.value), (await real(path)).known], ['', '']);
    await tv.page.keyboard.type(CODE);
    await tv.press('Enter');
    await tv.toast('Enregistré');
    check('bon code : texte gardé et enregistré aux deux endroits', await real(path), { known: HARD, file: HARD });
    await tv.hasLines(HARD, HARD);
    check('texte affiché sur la photo, sans effet sur la page', [await tv.caption(), await tv.page.$$eval('#info-list b, #caption-text b', (all) => all.length)], [HARD, 0]);
    check('premier texte : rien à rétablir', (await tv.lines()).includes(UNDO), false);

    await tv.choose(HARD);
    check('modifier : texte actuel dans le champ', await tv.value(), HARD);
    await tv.type('Deuxième');
    await tv.press('Enter');
    await tv.hasLines('Deuxième', 'Deuxième', UNDO);
    check('modifié, code pas redemandé', [await real(path), tv.sent.filter((v) => v === 'unlock').length], [{ known: 'Deuxième', file: 'Deuxième' }, 2]);
    await tv.choose(UNDO);
    check('rétablir : ancien texte proposé', await tv.value(), HARD);
    await tv.press('Enter');
    await tv.hasLines(HARD, HARD, UNDO);
    check('rétabli aux deux endroits', await real(path), { known: HARD, file: HARD });

    await tv.choose(HARD);
    await tv.type('');
    const before = tv.saves();
    await tv.press('Enter');
    await tv.until(() => state.edit.mode === 'erase');
    check('champ vidé : confirmation demandée avant', [/ffacer/.test(await tv.text('#edit-title')), tv.saves() - before], [true, 0]);
    await tv.remote(BACK);
    await tv.until(() => state.edit && state.edit.mode === 'text');
    check('Retour : revient à la saisie, rien d’effacé', (await real(path)).known, HARD);
    await tv.press('Enter');
    await tv.until(() => state.edit.mode === 'erase');
    await tv.press('Enter');
    await tv.hasLines(ADD, UNDO);
    check('effacé aux deux endroits, nom affiché sur la photo', [await real(path), await tv.caption()], [{ known: '', file: '' }, '1.jpg']);
    await tv.remote(BACK);
    await tv.until(() => !state.infoOpen);
    await tv.press('ArrowUp');
    await tv.ready();
    await sleep(300);
    check('fenêtre rouverte : plus de « Rétablir »', await tv.lines(), [ADD]);
  },

  async 'annuler'(tv) {
    await tv.open('annuler');
    await tv.choose('avant');
    await tv.type('autre');
    await sleep(450);
    await tv.remote(BACK);
    if (await tv.panel()) { await sleep(450); await tv.remote(BACK); } // premier Retour : ferme le clavier
    await tv.closed();
    check('Retour : rien d’enregistré, fenêtre d’infos toujours ouverte', [tv.saves(), await tv.page.evaluate(() => state.infoOpen), await tv.lines()], [0, true, ['avant', 'avant']]);
    await tv.choose('avant');
    check('rouvert : texte enregistré, pas celui abandonné', await tv.value(), 'avant');
    await tv.type('autre');
    await tv.press('ArrowDown', 'ArrowRight', 'Enter');
    await tv.closed();
    await tv.choose('avant');
    await tv.press('Enter');
    await tv.closed();
    check('bouton « Annuler », puis texte inchangé : aucune écriture', [tv.saves(), (await real('m/annuler/1.jpg')).known], [0, 'avant']);
    await tv.press('ArrowRight');
    await tv.until(() => viewerPhoto().name === '2.jpg' || tagCursor.inside);
    check('télécommande rendue à la fenêtre d’infos', await tv.page.evaluate(() => [state.screen, state.edit]), ['viewer', null]);
  },

  async 'souris'(tv) {
    await tv.open('souris');
    await tv.page.locator('.info-edit').first().hover();
    check('survol visible', (await tv.focused()).length, 1);
    await tv.page.locator('.info-edit').first().click();
    await tv.until(() => state.edit !== null);
    await tv.type('à la souris');
    await tv.page.click('#edit-cancel');
    await tv.closed();
    await tv.page.locator('.info-edit').first().click();
    await tv.type('à la souris');
    await tv.page.click('#edit-save');
    await tv.hasLines('à la souris', 'à la souris', UNDO);
    check('enregistré à la souris', await real('m/souris/1.jpg'), { known: 'à la souris', file: 'à la souris' });
  },

  async 'pendant un diaporama'(tv) {
    await tv.open('diaporama', '1.jpg', { infos: false });
    await tv.page.evaluate(() => { SLIDE_SECONDS.unshift(3); state.slideSeconds = 3; });
    await tv.remote(GREEN);
    if (await tv.visible('#menu')) await tv.press('Enter');
    await tv.until(() => state.slideshow);
    await tv.press('ArrowUp');
    await tv.ready();
    const path = await tv.page.evaluate(() => viewerPhoto().path);
    await tv.press('ArrowDown');
    if (!(await tv.focused()).length) throw new Error('aucune ligne choisie');
    await tv.press('Enter');
    await tv.until(() => state.edit !== null);
    await sleep(3600);
    check('diaporama : en pause, la photo ne change plus', await tv.page.evaluate(() => [state.slideshow, viewerPhoto().path]), [false, path]);
  },

  async 'textes différents'(tv) {
    await tv.open('differents');
    check('chaque partie montre son texte', await tv.lines(), ['texte du fichier', 'texte de Synology']);
    for (const [start, side] of [['texte du fichier', 'fichier'], ['texte de Synology', 'Synology Photos']]) {
      await tv.choose(start);
      check(`ligne ${side} choisie : son texte, et avertissement`, [await tv.value(), (await tv.message()).includes('les deux seront remplacés')], [start, true]);
      if (side === 'fichier') { await tv.page.click('#edit-cancel'); await tv.closed(); }
    }
    await tv.press('Enter');
    await tv.hasLines('texte de Synology', 'texte de Synology');
    check('même texte que Synology Photos : écrit aussi dans le fichier', await real('m/differents/1.jpg'), { known: 'texte de Synology', file: 'texte de Synology' });
    await tv.open('differents', '2.jpg');
    await tv.choose(ADD_TAGS);
    check('mots-clés : prévient que la description du fichier peut être remplacée', /description du fichier.*remplacée/.test(await tv.message()), true);
  },

  async 'changé ailleurs'(tv) {
    await tv.open('conflit');
    await real('m/conflit/1.jpg', 'changé par quelqu’un');
    await tv.choose('avant');
    await tv.type('le mien');
    await tv.press('Enter');
    await tv.says('changé par quelqu’un');
    check('conflit : rien d’écrit, texte tapé gardé', [(await real('m/conflit/1.jpg')).known, await tv.value()], ['changé par quelqu’un', 'le mien']);
    await tv.press('Enter');
    await tv.toast('Enregistré');
    check('enregistré de nouveau : remplace', await real('m/conflit/1.jpg'), { known: 'le mien', file: 'le mien' });
    await tv.hasLines('le mien', 'le mien', UNDO);
    await tv.choose(UNDO);
    check('rétablir après un conflit : texte vraiment remplacé', await tv.value(), 'changé par quelqu’un');
  },

  async 'texte trop long ou de plusieurs lignes'(tv) {
    for (const name of ['lignes.jpg', 'long.jpg']) {
      await tv.open('long', name);
      for (let i = 0; i < 6 && !(await tv.focused()).length; i++) await tv.press('ArrowDown');
      await tv.press('Enter');
      await tv.toast('trop longue');
      check(`${name} : affiché, mais non modifiable ici`, [await tv.panel(), (await tv.lines()).length > 0], [false, true]);
    }
    await tv.open('long', 'moyen.jpg');
    await tv.press('ArrowDown', 'Enter');
    await tv.until(() => state.edit !== null);
    check('texte de 400 caractères : repris en entier', (await tv.value()).length, 400);
    await tv.type('é'.repeat(1200));
    check('champ limité à 1000 caractères', (await tv.value()).length <= 1000, true);
  },

  async 'pannes'(tv) {
    await tv.open('pannes');
    const path = 'm/pannes/1.jpg', save = /action=edit&view=save/;
    await tv.choose(ADD);
    await tv.type('mon texte');
    for (const [status, error] of [[502, 'refused'], [409, 'edit_busy'], [502, 'copies_full']]) {
      await tv.answer(save, { error, message: `Refus ${error} <b>essai</b>` }, status);
      await tv.press('Enter');
      await tv.says(`Refus ${error} <b>essai</b>`);
      check(`${error} : message, texte gardé, prêt à réessayer`, [await tv.value(), await tv.page.evaluate(() => [state.edit.busy, document.activeElement.id])], ['mon texte', [false, 'edit-input']]);
      await tv.page.unroute(save);
    }
    // Réponse perdue sans rien d'enregistré, puis réponse perdue après l'enregistrement.
    await tv.page.route(save, (route) => route.abort());
    let before = tv.saves();
    await tv.press('Enter');
    await tv.says('non confirmée');
    check('réponse perdue, rien d’enregistré : dit, une seule demande, texte gardé', [tv.saves() - before, await tv.value(), (await real(path)).known], [1, 'mon texte', '']);
    await tv.page.unroute(save);
    await tv.page.route(save, async (route) => { await route.fetch(); await route.abort(); });
    before = tv.saves();
    await tv.press('Enter');
    await tv.closed();
    check('réponse perdue, texte enregistré : reconnu, une seule demande', [tv.saves() - before, (await real(path)).known], [1, 'mon texte']);
    await tv.page.unroute(save);
    await tv.hasLines('mon texte', 'mon texte');
    await tv.choose('mon texte');
    await tv.type('encore');
    await tv.answer(save, { error: 'right_lost', message: 'Droit retiré' }, 403);
    await tv.answer(/action=explore&view=info/, { known: true, links: [], details: [{ label: 'Description', value: 'mon texte' }] });
    await tv.press('Enter');
    await tv.toast('Droit retiré');
    await tv.until(() => viewerPhoto().synology && !document.querySelector('.info-edit'), undefined, 'commandes retirées');
    check('droit retiré : saisie fermée, plus aucune commande', [await tv.panel(), await tv.lines()], [false, []]);
  },

  async 'pendant l’enregistrement'(tv) {
    await tv.open('occupe');
    await tv.choose(ADD);
    await tv.type('lent');
    await tv.page.route(/action=edit&view=save/, async (route) => { await sleep(1500); await route.continue(); });
    await tv.press('Enter');
    await tv.says('Enregistrement…');
    await tv.press('Enter', 'Enter', 'ArrowRight');
    await tv.remote(BACK);
    await tv.remote(BLUE);
    check('touches sans effet : même photo, saisie toujours là', await tv.page.evaluate(() => [viewerPhoto().name, state.edit !== null, state.infoOpen]), ['1.jpg', true, true]);
    await tv.page.mouse.click(1800, 600);
    await tv.page.mouse.click(300, 800);
    check('souris sans effet', await tv.page.evaluate(() => [viewerPhoto().name, state.edit !== null, state.slideshow]), ['1.jpg', true, false]);
    await tv.closed();
    check('une seule écriture', [tv.saves(), (await real('m/occupe/1.jpg')).known], [1, 'lent']);
  },

  async 'fichier en retard'(tv) {
    await tv.open('retard');
    await tv.choose(ADD);
    await tv.type('en retard');
    await tv.answer(/action=edit&view=save/, { result: 'pending', message: 'Enregistré dans Synology Photos, fichier en cours de mise à jour.', description: 'en retard', version: 1 });
    await tv.page.route(/action=edit&view=check/, async (route) => { await sleep(2500); await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ result: 'saved', message: 'Enregistré.', description: 'en retard', version: 2 }) }); });
    await tv.press('Enter');
    await tv.toast('en cours de mise à jour');
    await tv.press('ArrowRight');
    await tv.until(() => viewerPhoto().name === '2.jpg' || tagCursor.inside);
    await tv.toast('est à jour');
    check('fichier en retard : annoncé une fois à jour, même sur une autre photo', tv.sent.filter((v) => v === 'check').length, 1);
  },

  async 'autres formats'(tv) {
    await tv.open('formats', '1.png');
    await tv.choose(ADD);
    await tv.type(HARD);
    await tv.press('Enter');
    await tv.hasLines(HARD, HARD);
    check('PNG : texte aussi dans la partie du fichier', (await real('m/formats/1.png')).known, HARD);
    await tv.open('formats', '2.webp');
    await tv.choose(ADD);
    check('WebP : annoncé avant', (await tv.message()).includes('Synology Photos seulement'), true);
    await tv.type('webp');
    await tv.press('Enter');
    await tv.toast('Ce format ne permet pas');
    await tv.hasLines('webp');
    check('WebP : texte montré sur la photo', await tv.caption(), 'webp');
    await tv.open('formats', '3.heic');
    check('HEIC : aucune commande, aucun message', [await tv.lines(), (await tv.page.$$eval('.info-missing', (all) => all.length))], [[], 0]);
  },

  async 'modification impossible'(tv) {
    for (const [reason, message] of [['no_edit_code', 'Réglez un code <b>essai</b>'], ['suspended', 'Modifications arrêtées']]) {
      await tv.page.unrouteAll();
      await tv.answer(/action=explore&view=info/, { known: true, links: [], details: [], edit: { allowed: false, reason, message } });
      await tv.open('lecture', '1.jpg', { unlocked: false });
      check(`${reason} : raison donnée, aucune commande`, [(await tv.text('#info-list')).includes(message), await tv.lines()], [true, []]);
    }
  },

  async 'avec des mots-clés'(tv) {
    await tv.open('motscles');
    await tv.until(() => document.querySelectorAll('.info-tag.link').length > 0);
    const seen = [];
    for (let i = 0; i < 12 && await tv.page.evaluate(() => state.infoOpen); i++) { await tv.press('ArrowDown'); seen.push((await tv.focused())[0]); }
    check('▼ passe par la description et les mots-clés, puis ferme', [[...new Set(seen.filter(Boolean))].sort(), await tv.page.evaluate(() => state.infoOpen)], [['Modifier les mots-clés', 'avant', 'mer'], false]);
    await tv.press('ArrowUp');
    await tv.ready();
    await tv.page.locator('.info-tag.link').first().click();
    await tv.until(() => state.screen === 'gallery' && state.explore && state.explore.view === 'tag');
    check('mot-clé : ouvre toujours ses photos', await tv.page.evaluate(() => state.explore.name), 'mer');
  },

  async 'mots-clés à la télécommande'(tv) {
    const path = 'm/cles-ajout/1.jpg';
    await tv.open('cles-ajout', '1.jpg', { unlocked: false });
    check('photo sans mot-clé : une ligne pour en ajouter', await tv.tagLines(), [ADD_TAGS]);
    await tv.choose(ADD_TAGS);
    check('saisie : champ vide et prêt', [await tv.value(), await tv.active(), await tv.text('#edit-title'), await tv.tags()], ['', 'edit-input', 'Mots-clés', []]);
    await tv.press('Enter');
    check('rien de tapé : rien d’envoyé', tv.saves(), 0);
    await tv.type('evian');
    await tv.proposed('Plage d’Évian');
    await tv.reach('Plage d’Évian');
    await tv.press('Enter');
    await tv.until(() => state.edit && state.edit.mode === 'code');
    await tv.page.keyboard.type(CODE);
    await tv.press('Enter');
    await tv.hasTags('Plage d’Évian ✕');
    check('proposé sans compter les accents, code demandé une fois, puis enregistré', await realTags(path), [['Plage d’Évian'], ['Plage d’Évian']]);
    check('saisie toujours ouverte, champ vidé et prêt', [await tv.value(), await tv.active(), (await tv.message()).includes('Enregistré')], ['', 'edit-input', true]);
    await tv.type('evian');
    await sleep(200);
    check('déjà sur la photo : plus proposé', (await tv.suggestions()).includes('Plage d’Évian'), false);
    await tv.type('<b>gras</b>,  cap  Vert , ,Été');
    await tv.press('Enter');
    await tv.hasTags('Plage d’Évian ✕', '<b>gras</b> ✕', 'cap Vert ✕', 'Été ✕');
    const four = ['<b>gras</b>', 'Plage d’Évian', 'cap Vert', 'Été'];
    check('plusieurs séparés par des virgules : une seule demande', [await realTags(path), tv.saves()], [[four, four], 3]);
    check('texte sans effet sur la page', await tv.page.$$eval('#edit-tags b, #info-list b', (all) => all.length), 0);
    await tv.reach('cap Vert ✕');
    await tv.press('Enter');
    await tv.until(() => state.edit.mode === 'remove');
    check('retrait : confirmation, avec le nom', [(await tv.message()).includes('cap Vert'), /etirer/.test(await tv.text('#edit-title')), tv.saves()], [true, true, 3]);
    await tv.remote(BACK);
    await tv.until(() => state.edit && state.edit.mode === 'tags');
    check('Retour : revient à la saisie, rien de retiré', [tv.saves(), (await realTags(path))[0].length], [3, 4]);
    await tv.reach('cap Vert ✕');
    await tv.press('Enter');
    await tv.until(() => state.edit.mode === 'remove');
    await tv.press('Enter');
    await tv.hasTags('Plage d’Évian ✕', '<b>gras</b> ✕', 'Été ✕');
    const three = four.filter((name) => name !== 'cap Vert');
    check('retiré des deux côtés', await realTags(path), [three, three]);
    await sleep(450);
    await tv.remote(BACK);
    if (await tv.panel()) { await sleep(450); await tv.remote(BACK); }
    await tv.closed();
    await tv.hasTagLines(EDIT_TAGS, UNDO_TAGS);
    check('fermé : fenêtre d’infos toujours ouverte, mots-clés cliquables', [await tv.page.evaluate(() => state.infoOpen), (await tv.page.$$eval('.info-tag.link', (all) => all.map((el) => el.textContent))).includes('Été')], [true, true]);
    await tv.choose(UNDO_TAGS);
    await tv.hasTags('Plage d’Évian ✕', '<b>gras</b> ✕', 'Été ✕', 'cap Vert ✕');
    check('annulé : mot-clé remis des deux côtés', await realTags(path), [four, four]);
    await tv.page.click('#edit-cancel');
    await tv.closed();
    await tv.page.evaluate(() => setInfoOpen(false));
    await tv.press('ArrowUp');
    await tv.ready();
    await sleep(300);
    check('fenêtre rouverte : plus rien à annuler', await tv.tagLines(), [EDIT_TAGS]);
    await tv.page.locator('.info-tag.link', { hasText: 'Été' }).first().click();
    await tv.until(() => state.screen === 'gallery' && state.explore && state.explore.view === 'tag' && state.photos.length > 0);
    check('nouveau mot-clé : ouvre ses photos', await tv.page.evaluate(() => [state.explore.name, state.photos.map(({ name }) => name)]), ['Été', ['1.jpg']]);
  },

  async 'mots-clés à la souris'(tv) {
    await tv.open('cles-souris');
    await tv.page.click('.info-edit.tags');
    await tv.until(() => state.edit !== null);
    await tv.type('sourisette');
    await tv.page.click('#edit-save');
    await tv.hasTags('sourisette ✕');
    await tv.page.click('#edit-tags button');
    await tv.until(() => state.edit.mode === 'remove');
    await tv.page.click('#edit-save');
    await tv.hasTags();
    check('ajouté, puis dernier mot-clé retiré à la souris', await realTags('m/cles-souris/1.jpg'), [[], []]);
    await tv.page.click('#edit-cancel');
    await tv.closed();
    await tv.hasTagLines(ADD_TAGS, UNDO_TAGS);
    check('description : aucune ligne en plus', await tv.lines(), [ADD]);
  },

  async 'mot-clé du fichier seulement'(tv) {
    const path = 'm/cles-fichier/1.jpg';
    await tv.open('cles-fichier');
    await tv.choose(EDIT_TAGS);
    check('signalé', (await tv.tags()).sort(), ['deux cotes ✕', 'du fichier ✕fichier seulement']);
    await tv.type('nouveau');
    await tv.press('Enter');
    await tv.hasTags('deux cotes ✕', 'du fichier ✕', 'nouveau ✕');
    const all = ['deux cotes', 'du fichier', 'nouveau'];
    check('ajout d’un autre : gardé, et donné à Synology Photos', [await realTags(path), (await real(path)).file], [[all, all], 'avant']);
    await tv.open('cles-fichier', '2.webp');
    await tv.choose(ADD_TAGS);
    check('WebP : annoncé avant', (await tv.message()).includes('Synology Photos seulement'), true);
    await tv.type('webp');
    await tv.press('Enter');
    await tv.hasTags('webp ✕');
    check('WebP : pas signalé comme manquant', (await tv.message()).includes('Ce format ne permet pas'), true);
  },

  async 'mots-clés, pannes'(tv) {
    const path = 'm/cles-panne/1.jpg', save = /action=edit&view=save/;
    await tv.open('cles-panne');
    await tv.choose(ADD_TAGS);
    await tv.type('x'.repeat(61));
    await tv.press('Enter');
    await tv.says('trop long');
    check('trop long : rien d’envoyé, texte gardé', [tv.saves(), (await tv.value()).length], [0, 61]);
    await tv.type('pannette');
    for (const [status, error] of [[502, 'tag_not_added'], [502, 'slow'], [502, 'refused'], [409, 'edit_busy']]) {
      await tv.answer(save, { error, message: `Refus ${error} <b>essai</b>` }, status);
      await tv.press('Enter');
      await tv.says(`Refus ${error} <b>essai</b>`);
      check(`${error} : message, texte gardé, prêt à réessayer`, [await tv.value(), await tv.page.evaluate(() => [state.edit.busy, document.activeElement.id])], ['pannette', [false, 'edit-input']]);
      await tv.page.unroute(save);
    }
    await tv.page.route(save, (route) => route.abort());
    let before = tv.saves();
    await tv.press('Enter');
    await tv.says('non confirmée');
    check('réponse perdue, rien d’ajouté : dit, une seule demande', [tv.saves() - before, await tv.value(), await realTags(path)], [1, 'pannette', [[], []]]);
    await tv.page.unroute(save);
    await tv.page.route(save, async (route) => { await route.fetch(); await route.abort(); });
    before = tv.saves();
    await tv.press('Enter');
    await tv.hasTags('pannette ✕');
    check('réponse perdue, mais ajouté : reconnu, une seule demande', [tv.saves() - before, await realTags(path)], [1, [['pannette'], ['pannette']]]);
    await tv.page.unroute(save);
    await tv.type('lentement');
    await tv.page.route(save, async (route) => { await sleep(1200); await route.continue(); });
    before = tv.saves();
    await tv.press('Enter');
    await tv.says('Enregistrement…');
    await tv.press('Enter', 'ArrowDown', 'Enter');
    await tv.remote(BACK);
    await tv.hasTags('pannette ✕', 'lentement ✕');
    check('pendant l’enregistrement : touches sans effet, une seule demande', tv.saves() - before, 1);
  },

  async 'retirer le mot-clé que l’on parcourt'(tv) {
    await tv.open('cles-retour');
    await tv.until(() => document.querySelectorAll('.info-tag.link').length > 0);
    await tv.page.locator('.info-tag.link', { hasText: 'parcouru' }).first().click();
    await tv.until(() => state.screen === 'gallery' && state.explore && state.explore.view === 'tag' && state.photos.length === 2);
    for (const left of [1, 0]) {
      await tv.page.evaluate(() => document.querySelector('#grid .tile[data-path]').click());
      await tv.until(() => state.screen === 'viewer');
      if (!await tv.page.evaluate(() => state.infoOpen)) await tv.press('ArrowUp');
      await tv.ready();
      await tv.choose(EDIT_TAGS);
      await tv.page.click('#edit-tags button');
      await tv.until(() => state.edit.mode === 'remove');
      await tv.press('Enter');
      await tv.hasTags();
      await tv.page.click('#edit-cancel');
      await tv.closed();
      await tv.remote(BACK);
      await tv.until(() => !state.infoOpen);
      await tv.remote(BACK);
      await tv.until(() => state.screen === 'gallery', undefined, 'retour à la liste');
      await sleep(400);
      check(`retour à la liste, ${left} photo encore marquée : écran utilisable`, await tv.page.evaluate(() => [state.screen, state.edit, document.activeElement !== null]), ['gallery', null, true]);
      if (left) await tv.page.evaluate(() => { const { id, name } = state.explore; return openExplore({ view: 'tag', id, name }); });
    }
    await tv.remote(BACK);
    await sleep(500);
    check('puis Retour : sort de la liste sans erreur', await tv.page.evaluate(() => Boolean(state.explore && state.explore.view === 'tag')), false);
  },
};

(async () => {
  await new Promise((done) => { relay.listen(0, '127.0.0.1', done); });
  address = `https://127.0.0.1:${relay.address().port}/`;
  const browser = await chromium.launch();
  const errors = [];
  const queue = Object.entries(tests).filter(([name]) => name.includes(ONLY));
  const worker = async () => {
    for (let next = queue.shift(); next; next = queue.shift()) {
      const [name, test] = next;
      const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, ignoreHTTPSErrors: true });
      await context.request.post(`${address}api.php?action=login`, { data: { pin: '246813' } });
      const page = await context.newPage();
      await page.route(/jamais-demandee/, (route) => route.continue()); // interception prête avant l'ouverture : posée juste avant un envoi, elle le manque parfois
      page.on('pageerror', (error) => errors.push(`${name} : ${error.message}`));
      page.on('console', (message) => { if (/Content Security Policy/.test(message.text())) errors.push(`${name} : ${message.text()}`); });
      try {
        await test(new Tv(page, context));
      } catch (error) {
        check(`${name} : test mené au bout`, error.message.split('\n')[0], 'oui');
      }
      await context.close();
    }
  };
  await Promise.all([worker(), worker(), worker()]);
  check('aucune erreur JavaScript, rien de bloqué par la protection de la page', errors, []);
  await browser.close();
  console.log(failures.length ? `\n${failures.length} échec(s)` : '\nTout est correct.');
  process.exit(failures.length ? 1 : 0);
})();
