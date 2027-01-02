'use strict';
/* Interface TV — navigation télécommande (flèches/OK/Retour 461) + Magic Remote. */

const $ = (id) => document.getElementById(id);
const API = 'api.php';

const state = {
  screen: 'pin',          // pin | gallery | search | personal | viewer
  editable: false,        // le NAS permet de modifier des photos : voir checkEditable
  edit: null,             // texte en cours de modification : voir openEdit
  pin: '',
  pinFocus: 0,            // index dans le pavé (0-11)
  path: '',
  breadcrumb: [],         // celui du dossier affiché
  parent: null,           // chemin du dossier parent (null à la racine)
  folders: [],
  photos: [],
  totalFolders: 0,
  totalPhotos: 0,
  totalSupported: 0,
  hasMore: false,
  openSeq: 0,             // numéro de la dernière ouverture de dossier demandée
  folderToken: null,      // identifie le dossier affiché (ignore les réponses périmées)
  loadPromise: null,      // chargement de page en cours
  sortIndex: 0,           // tri du dossier affiché, dans SORTS
  headerIndex: -1,        // élément de l'en-tête qui a le focus (-1 : la grille)
  menu: null,             // menu ouvert : { count, columns, index, current, onChoose }
  moving: false,
  tiles: [],              // éléments focusables de la grille, dans l'ordre
  focusIndex: 0,
  viewerIndex: 0,         // index dans viewerPhotos() (supportées uniquement pour l'affichage)
  tree: null,             // diaporama avec sous-dossiers, ou d'une année : { photos, next, load, promise, … }
  explorer: false,        // « Explorer » réglé sur le NAS
  personalEnabled: false, // « Espace personnel » proposé par le NAS
  personal: null,         // espace personnel ouvert : voir personalOpened
  exploring: false,       // écran « Explorer » en cours de chargement
  exploreAbort: null,     // arrête la recherche par texte en cours
  explore: null,          // écran « Explorer » affiché, sinon null : voir openExplore
  infoOpen: false,        // panneau d'informations affiché en plein écran
  slideshow: false,
  slideSeconds: 8, // une des valeurs de SLIDE_SECONDS
  advancing: false, // passage automatique à la photo suivante en cours
  slideshowTimer: null,
  ending: false,          // dernière photo du diaporama : attente avant de recommencer
};

const PIN_MIN = 6;        // comme sur le NAS
const PIN_KEYS = ['1','2','3','4','5','6','7','8','9','⌫','0','OK'];
const COLUMNS = 5;
const TEXT_SECONDS = 5;   // textes affichés sur une photo, hors diaporama
const SLIDE_SECONDS = [5, 8, 12, 20]; // durées proposées pour le diaporama
const RESTART_SECONDS = 10; // après la durée de la dernière photo, sans action, le diaporama recommence
const SLIDE_TEXT_SECONDS = 3; // description et date de chaque photo du diaporama
const TREE_KEEP = 200;    // photos gardées en mémoire par un diaporama avec sous-dossiers
const SORTS = [
  { label: 'Automatique (années récentes, puis noms)', sort: 'auto', order: 'asc', short: 'automatique' },
  { label: 'Nom, de A à Z', sort: 'name', order: 'asc', short: 'nom A → Z' },
  { label: 'Nom, de Z à A', sort: 'name', order: 'desc', short: 'nom Z → A' },
  { label: 'Date, récentes d’abord', sort: 'date', order: 'desc', short: 'date ↓ récentes' },
  { label: 'Date, anciennes d’abord', sort: 'date', order: 'asc', short: 'date ↑ anciennes' },
];
const PAGE_SIZE = 10;     // dossiers et photos chargés à la fois

/* ---------------- API ---------------- */

async function api(action, params = {}, options = {}) {
  const qs = new URLSearchParams({ action, ...params });
  const res = await fetch(`${API}?${qs}`, { credentials: 'same-origin', ...options });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.message || data.error || `HTTP ${res.status}`);
    err.status = res.status;
    err.data = data;
    checkPersonalClosed(data);
    throw err;
  }
  return data;
}

/* « v » écarte les images que la TV garde en cache : à augmenter si leur rendu
   change ; la date du fichier s'y ajoute quand elle est connue. */
const IMAGE_VERSION = 2;
function imageUrl(action, path, w, version = 0) {
  return `${API}?action=${action}&w=${w}&v=${IMAGE_VERSION}-${version}&path=${encodeURIComponent(path)}`;
}
function thumbUrl(path, w = 480, version = 0) { return imageUrl('thumb', path, w, version); }
function photoUrl(photo) { return photo.thumb ? personalUrl(photo.thumb, 1920) : imageUrl('photo', photo.path, 1920, photo.version); }
/* Image de l'espace personnel : « thumb » vient du NAS, qui n'en garde aucune copie. */
function personalUrl({ unit, key }, w) { return `${API}?action=personal&view=image&id=${unit}&key=${encodeURIComponent(key)}&w=${w}`; }

/* Cause d'une image qui ne s'affiche pas, demandée au NAS.
   Photo personnelle disparue de Synology Photos (404) : le diaporama l'ignore ensuite ; une panne passagère ne change rien. */
async function imageFailure(url, photo = null) {
  try {
    const res = await fetch(url, { credentials: 'same-origin' });
    if (res.ok) {
      if (res.body) res.body.cancel();
      return 'La TV ne parvient pas à décoder cette image.';
    }
    const data = await res.json().catch(() => ({}));
    checkPersonalClosed(data);
    if (res.status === 404 && photo && photo.thumb) photo.supported = false;
    return data.message || `Erreur ${res.status} du NAS (mémoire ou délai PHP dépassé ?).`;
  } catch (err) {
    return 'NAS injoignable.';
  }
}

let toastTimer = null;
function toast(message, seconds = 3.5) {
  const el = $('toast');
  el.textContent = message;
  el.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), seconds * 1000);
}

function hideToast() {
  clearTimeout(toastTimer);
  $('toast').classList.add('hidden');
}

function showScreen(name) {
  state.screen = name;
  $('pin-screen').classList.toggle('hidden', name !== 'pin');
  $('gallery-screen').classList.toggle('hidden', name !== 'gallery');
  $('viewer-screen').classList.toggle('hidden', name !== 'viewer');
  $('search-screen').classList.toggle('hidden', name !== 'search');
  $('personal-screen').classList.toggle('hidden', name !== 'personal');
  if (name !== 'search') $('search-input').blur(); // referme le clavier de la TV
  if (name !== 'personal') clearPersonalForm();
}

/* ---------------- PIN ---------------- */

function buildPinPad() {
  const pad = $('pin-pad');
  pad.innerHTML = '';
  PIN_KEYS.forEach((key, i) => {
    const el = document.createElement('div');
    el.className = 'pin-key';
    el.textContent = key;
    el.addEventListener('click', () => { state.pinFocus = i; pressPinKey(key); renderPin(); });
    el.addEventListener('mouseenter', () => { state.pinFocus = i; renderPin(); });
    pad.appendChild(el);
  });
}

function renderPin() {
  const dots = $('pin-dots');
  dots.innerHTML = '';
  const total = Math.max(PIN_MIN, state.pin.length);
  for (let i = 0; i < total; i++) {
    const d = document.createElement('div');
    d.className = 'dot' + (i < state.pin.length ? ' filled' : '');
    dots.appendChild(d);
  }
  [...$('pin-pad').children].forEach((el, i) => {
    el.classList.toggle('focused', i === state.pinFocus);
  });
}

function pressPinKey(key) {
  if (key === '⌫') {
    state.pin = state.pin.slice(0, -1);
  } else if (key === 'OK') {
    submitPin();
    return;
  } else if (state.pin.length < 10) {
    state.pin += key;
  }
  renderPin();
}

async function submitPin() {
  if (!state.pin || submitPin.busy) return;
  if (state.pin.length < PIN_MIN) { // le NAS le refuserait ; les chiffres tapés restent
    $('pin-error').textContent = `Le code PIN doit avoir au moins ${PIN_MIN} chiffres. Si le vôtre est plus court, changez-le sur le NAS (voir le guide d’installation).`;
    return;
  }
  submitPin.busy = true;
  try {
    await api('login', {}, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin: state.pin }),
    });
    state.pin = '';
    $('pin-error').textContent = '';
    forgetPersonal();
    await openFolder('');
  } catch (err) {
    state.pin = '';
    $('pin-error').textContent = err.message || 'Code PIN incorrect.';
    state.pinFocus = 0;
    renderPin();
  } finally {
    submitPin.busy = false;
  }
}

/* ---------------- Galerie ---------------- */

/* Une page de dossier dans l'ordre choisi. Le NAS lit les dates d'un gros dossier
   en plusieurs fois : rappeler tant qu'il le demande et que le dossier est attendu. */
async function listPage(params, sortIndex, stillWanted) {
  const { sort, order } = SORTS[sortIndex];
  for (;;) {
    const data = await api('list', { ...params, limit: PAGE_SIZE, sort, order });
    if (!data.pending) return data;
    if (!stillWanted()) return null;
    toast(`Lecture des dates des photos : ${data.done} / ${data.total}…`);
  }
}

async function openFolder(path, focusPath = null, sortIndex = state.sortIndex) {
  cancelExplore();
  const seq = ++state.openSeq;
  try {
    const data = await listPage({ path, offset: 0, focus: focusPath || '' }, sortIndex, () => seq === state.openSeq);
    if (!data || seq !== state.openSeq) return; // un autre dossier a été demandé entre-temps
    state.folderToken = {};
    state.explore = null;
    state.explorer = data.explorer;
    state.personalEnabled = Boolean(data.personal);
    if (sortIndex !== state.sortIndex) applySort(sortIndex);
    state.loadPromise = null;
    state.path = data.path;
    state.parent = data.breadcrumb.length > 1 ? data.breadcrumb[data.breadcrumb.length - 2].path : null;
    state.folders = data.folders;
    state.photos = data.photos;
    state.totalFolders = data.totalFolders;
    state.totalPhotos = data.totalPhotos;
    state.totalSupported = data.totalSupported;
    state.hasMore = data.hasMore;
    state.breadcrumb = data.breadcrumb;
    renderGallery(data.breadcrumb);
    renderVersion(data);
    setMusicUrl(data.music);
    showScreen('gallery');
    checkEditable();
    let idx = 0;
    if (focusPath) {
      const found = state.tiles.findIndex((t) => t.dataset.path === focusPath);
      if (found >= 0) idx = found;
    }
    setFocus(idx);
  } catch (err) {
    if (seq !== state.openSeq) return;
    if (err.status === 401) { showScreen('pin'); renderPin(); return; }
    toast(err.message || 'Erreur de chargement du dossier.');
  }
}

/* Charge la page suivante ; renvoie true si des éléments ont été ajoutés. */
function loadMore() {
  if (!state.hasMore) return Promise.resolve(false);
  if (!state.loadPromise) {
    const fetchPage = state.explore ? fetchExplorePage : fetchNextPage;
    const promise = fetchPage(state.folderToken).finally(() => {
      if (state.loadPromise === promise) state.loadPromise = null;
    });
    state.loadPromise = promise;
  }
  return state.loadPromise;
}

async function fetchNextPage(token) {
  try {
    const offset = state.folders.length + state.photos.length;
    const data = await listPage({ path: state.path, offset }, state.sortIndex, () => token === state.folderToken);
    if (!data || token !== state.folderToken) return false; // on a changé de dossier
    const firstPhoto = state.photos.length;
    state.folders = state.folders.concat(data.folders);
    state.photos = state.photos.concat(data.photos);
    const added = data.folders.length + data.photos.length;
    state.hasMore = data.hasMore && added > 0;
    appendTiles(data.folders, firstPhoto);
    renderMeta();
    return added > 0;
  } catch (err) {
    if (token === state.folderToken) toast(err.message || 'Erreur de chargement.');
    return false;
  }
}

function renderGallery(breadcrumb) {
  renderBreadcrumb(breadcrumb.map(({ name, path }, i) => {
    // À l'arrivée, le focus va sur le sous-dossier d'où l'on vient.
    const child = breadcrumb[i + 1];
    return { name, open: child && (() => openFolder(path, child.path)) };
  }));
  resetGrid();
  appendTiles(state.folders, 0);
  if (state.tiles.length === 0) showEmpty('Dossier vide');
  renderMeta();
}

/* Éléments { name, open } ; sans « open », c'est l'écran déjà affiché. */
function renderBreadcrumb(crumbs) {
  const bc = $('breadcrumb');
  bc.innerHTML = '';
  crumbs.forEach((crumb, i) => {
    if (i > 0) {
      const sep = document.createElement('span');
      sep.className = 'sep'; sep.textContent = '›';
      bc.appendChild(sep);
    }
    const el = document.createElement('span');
    el.className = 'crumb header-item';
    el.textContent = crumb.name;
    el.addEventListener('click', () => {
      if (crumb.open) crumb.open();
      else setFocus(state.focusIndex);
    });
    el.addEventListener('mouseenter', () => setHeaderFocus(headerItems().indexOf(el), false));
    bc.appendChild(el);
  });
  bc.scrollLeft = bc.scrollWidth; // chemin très long : montrer la fin
}

function resetGrid() {
  state.headerIndex = -1;
  $('grid').innerHTML = '';
  $('grid').scrollTop = 0;
  state.tiles = [];
  coverQueue = [];
  coverObserver.disconnect();
  resetThumbs();
  const personal = state.personal !== null;
  $('explore-button').classList.toggle('hidden', !state.explorer && !personal);
  $('explore-hint').classList.toggle('hidden', !state.explorer && !personal);
  $('personal-button').classList.toggle('hidden', !state.personalEnabled && !personal);
  $('personal-button').textContent = personal ? 'Fermer l’espace personnel' : 'Espace personnel';
  // « Explorer » a son propre ordre, et les listes n'ont pas de photo à faire défiler.
  const view = state.explore && state.explore.view;
  $('sort-button').classList.toggle('hidden', view !== null);
  $('sort-hint').classList.toggle('hidden', view !== null && !GROUPS[view]);
  $('sort-hint').textContent = GROUPS[view] ? 'Bouton jaune / T : lettre' : 'Bouton jaune / T : trier';
  $('letter-button').classList.toggle('hidden', !GROUPS[view]);
  for (const id of ['slideshow-button', 'slideshow-hint']) $(id).classList.toggle('hidden', view === 'years' || Boolean(GROUPS[view]));
}

function showEmpty(message) {
  const empty = document.createElement('div');
  empty.className = 'tile unsupported';
  empty.textContent = message;
  $('grid').appendChild(empty);
}

function renderMeta() {
  if (state.explore) { $('gallery-meta').textContent = state.explore.meta; return; }
  const { totalFolders, totalPhotos } = state;
  $('gallery-meta').textContent =
    `${totalFolders} dossier${totalFolders > 1 ? 's' : ''} · ${totalPhotos} photo${totalPhotos > 1 ? 's' : ''}`
    + (state.hasMore ? ` · ${state.tiles.length} affichés` : '');
}

/* Ajoute à la grille ces dossiers, puis les photos à partir de l'index donné. */
function appendTiles(folders, firstPhoto) {
  for (const folder of folders) {
    const tile = document.createElement('div');
    tile.className = 'tile folder' + (folder.cover ? '' : ' no-cover');
    tile.dataset.type = 'folder';
    tile.dataset.path = folder.path;
    if (folder.cover) {
      const img = document.createElement('img');
      img.alt = '';
      tile.appendChild(img);
      if (folder.id) {
        img.addEventListener('error', () => img.remove(), { once: true });
        queueThumb(img, personalUrl(folder.cover, 480));
      } else {
        img.loading = 'lazy';
        img.src = thumbUrl(folder.cover, 640);
      }
    } else {
      const big = document.createElement('div');
      big.className = 'big'; big.textContent = '▦';
      tile.appendChild(big);
    }
    const label = document.createElement('div');
    label.className = 'label';
    label.textContent = folder.name;
    const sub = document.createElement('div');
    sub.className = 'sub';
    sub.textContent = folder.photoCount > 0 ? `${folder.photoCount} photo${folder.photoCount > 1 ? 's' : ''}` : 'Dossier';
    label.appendChild(sub);
    tile.appendChild(label);
    if (folder.id) addTile(tile, () => openExplore({ view: 'folder', id: folder.id, name: folder.name, back: herePersonal() }));
    else addTile(tile, () => openFolder(folder.path));
  }

  state.photos.slice(firstPhoto).forEach((photo, i) => {
    const index = firstPhoto + i;
    const tile = document.createElement('div');
    tile.dataset.type = 'photo';
    tile.dataset.path = photo.path;
    tile.dataset.index = String(index);
    if (!photo.supported) {
      tile.className = 'tile unsupported';
      tile.textContent = `${photo.name}\nFormat ${photo.format.toUpperCase()} : aperçu manquant`;
      addTile(tile, () => toast(`Format ${photo.format.toUpperCase()} : Synology Photos n'a pas encore créé l'aperçu de cette photo.`));
      return;
    }
    tile.className = 'tile';
    const img = document.createElement('img');
    img.alt = '';
    if (photo.thumb) queueThumb(img, personalUrl(photo.thumb, 480));
    else {
      img.loading = 'lazy';
      img.src = thumbUrl(photo.path, 480, photo.version);
    }
    img.addEventListener('error', async () => {
      const reason = await imageFailure(img.src, photo);
      tile.classList.add('unsupported');
      tile.textContent = `${photo.name}\n${reason}`;
    }, { once: true });
    tile.appendChild(img);
    if (state.explore && state.explore.view === 'day') {
      const label = document.createElement('div');
      label.className = 'label';
      label.textContent = photo.year;
      tile.appendChild(label);
    }
    addTile(tile, () => { state.tree = null; openViewer(index); });
  });

}

function addTile(tile, onActivate) {
  const index = state.tiles.length;
  tile.addEventListener('click', () => { setFocus(index); onActivate(); });
  tile.addEventListener('mouseenter', () => setFocus(index, false));
  $('grid').appendChild(tile);
  state.tiles.push(tile);
}

function setFocus(index, scroll = true) {
  if (state.tiles.length === 0) return;
  state.focusIndex = Math.max(0, Math.min(index, state.tiles.length - 1));
  setHeaderFocus(-1);
  state.tiles.forEach((tile, i) => tile.classList.toggle('focused', i === state.focusIndex));
  if (scroll) {
    state.tiles[state.focusIndex].scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
  // Dernière ligne affichée : charger la suite.
  if (state.focusIndex >= state.tiles.length - COLUMNS) loadMore();
}

/* Déplacement à la télécommande ; attend la suite si elle n'est pas encore là. */
async function moveFocus(delta) {
  const from = state.focusIndex;
  const token = state.folderToken;
  if (from + delta >= state.tiles.length && state.hasMore) {
    await loadMore();
    if (state.screen !== 'gallery' || state.folderToken !== token || state.focusIndex !== from) return;
  }
  setFocus(from + delta);
}

/* Magic Remote : la molette charge aussi la suite, même si la grille ne défile pas encore. */
function setupGridScroll() {
  const grid = $('grid');
  const loadNearEnd = () => {
    if (grid.scrollTop + grid.clientHeight >= grid.scrollHeight - 300) loadMore();
  };
  grid.addEventListener('wheel', (event) => { if (event.deltaY > 0) loadNearEnd(); }, { passive: true });
  grid.addEventListener('scroll', loadNearEnd, { passive: true });
}

/* ---------------- Version ---------------- */

/* Version répondue par le NAS, donc toujours celle qui est installée. */
function renderVersion(data) {
  $('app-version').textContent = state.parent === null ? `Version ${data.appVersion}` : '';
  // Interface plus ancienne que le NAS (mise à jour faite TV allumée) : recharger, une seule fois.
  const loaded = new URL(document.querySelector('script[src*="app.js"]').src).searchParams.get('v');
  if (loaded === data.appVersion) return;
  try {
    if (sessionStorage.getItem('photos-tv-reload') === data.appVersion) return;
    sessionStorage.setItem('photos-tv-reload', data.appVersion);
  } catch (err) { return; }
  location.reload();
}

/* ---------------- En-tête : fil d'Ariane, diaporama, tri ---------------- */

function headerItems() {
  return [...document.querySelectorAll('#gallery-screen .header-item:not(.hidden)')];
}

function setHeaderFocus(index, scroll = true) {
  state.headerIndex = index;
  headerItems().forEach((el, i) => {
    el.classList.toggle('focused', i === index);
    if (i === index && scroll) el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  });
  if (index >= 0) state.tiles.forEach((tile) => tile.classList.remove('focused'));
}

/* Depuis la première rangée : l'élément de l'en-tête le plus proche au-dessus. */
function focusHeaderAbove() {
  const center = (el) => { const r = el.getBoundingClientRect(); return (r.left + r.right) / 2; };
  const tile = state.tiles[state.focusIndex];
  const from = tile ? center(tile) : 0;
  let best = 0;
  headerItems().forEach((el, i, all) => {
    if (Math.abs(center(el) - from) < Math.abs(center(all[best]) - from)) best = i;
  });
  setHeaderFocus(best);
}

/* ---------------- Menus ---------------- */

function openMenu(title, choices, current, onChoose, columns = 1) {
  state.menu = { index: Math.max(0, current), current, onChoose, count: choices.length, columns };
  $('menu-list').classList.toggle('columns', columns > 1);
  $('menu-title').textContent = title;
  $('menu-list').innerHTML = '';
  choices.forEach((label, i) => {
    const el = document.createElement('div');
    el.className = 'menu-choice';
    el.textContent = label;
    el.addEventListener('click', () => chooseMenu(i));
    el.addEventListener('mouseenter', () => moveMenu(i));
    $('menu-list').appendChild(el);
  });
  $('menu').classList.remove('hidden');
  moveMenu(state.menu.index);
}

function moveMenu(index) {
  if (!state.menu) return;
  state.menu.index = Math.max(0, Math.min(index, state.menu.count - 1));
  [...$('menu-list').children].forEach((el, i) => {
    el.classList.toggle('focused', i === state.menu.index);
    el.classList.toggle('current', i === state.menu.current);
  });
}

function closeMenu() {
  state.menu = null;
  $('menu').classList.add('hidden');
}

function chooseMenu(index) {
  const { onChoose } = state.menu;
  closeMenu();
  onChoose(index);
}

/* ---------------- Tri ---------------- */

function openSortMenu() {
  openMenu('Trier par', SORTS.map((choice) => choice.label), state.sortIndex, chooseSort);
}

function renderSort() {
  $('sort-button').textContent = `Tri : ${SORTS[state.sortIndex].short}`;
}

/* Le nouveau tri n'est adopté qu'avec la liste triée : si l'ouverture d'une photo
   annule la demande, la suite du dossier garde l'ordre affiché. */
function chooseSort(index) {
  if (index !== state.sortIndex) openFolder(state.path, null, index);
}

function applySort(index) {
  state.sortIndex = index;
  try { localStorage.setItem('photos-tv-sort', String(index)); } catch (err) { /* choix gardé jusqu'à la fermeture */ }
  renderSort();
}

function setupHeader() {
  let saved = 0;
  try { saved = Number(localStorage.getItem('photos-tv-sort')); } catch (err) { /* stockage indisponible */ }
  state.sortIndex = SORTS[saved] ? saved : 0;
  renderSort();
  $('sort-button').addEventListener('click', openSortMenu);
  $('slideshow-button').addEventListener('click', () => chooseSlideshow());
  $('explore-button').addEventListener('click', openExploreMenu);
  $('personal-button').addEventListener('click', () => { if (state.personal) closePersonal(); else openPersonalLogin(); });
  $('letter-button').addEventListener('click', openLetterMenu);
  for (const id of ['explore-button', 'personal-button', 'letter-button', 'slideshow-button', 'sort-button']) {
    $(id).addEventListener('mouseenter', () => setHeaderFocus(headerItems().indexOf($(id)), false));
  }
  $('menu').addEventListener('click', (event) => { if (event.target === $('menu')) closeMenu(); });
}

function activateFocused() {
  const tile = state.tiles[state.focusIndex];
  if (tile) tile.click();
}

/* ---------------- Explorer ---------------- */

/* Écrans : « day » (ce jour-là), « years », « year » (ses mois), « month », « places », « place »,
   « tags », « tag », « people », « person » et « search » (résultats d'un texte). Dans l'espace personnel : « folder »,
   « years », « year » et « month ».
   Chacun garde « back », pour revenir à l'écran précédent à la même position. */
const MONTHS = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin', 'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'];
/* Listes de noms : écran des photos d'un nom, titre, et message si la liste est vide. */
const GROUPS = {
  places: { one: 'place', title: 'Lieux', word: 'lieu', words: 'lieux', none: 'Aucun lieu dans Synology Photos' },
  tags: { one: 'tag', title: 'Mots-clés', word: 'mot-clé', words: 'mots-clés', none: 'Aucun mot-clé dans Synology Photos' },
  people: { one: 'person', title: 'Personnes', word: 'personne', words: 'personnes', none: 'Aucune personne nommée : donnez un nom aux visages dans Synology Photos' },
};
const ONE_OF = Object.fromEntries(Object.entries(GROUPS).map(([view, { one }]) => [one, view]));
const EXPLORE_CHOICES = [
  ['Ce jour-là', () => openExplore({ view: 'day' })],
  ['Par année et par mois', () => openExplore({ view: 'years' })],
  ['Par lieu', () => openExplore({ view: 'places' })],
  ['Par mot-clé', () => openExplore({ view: 'tags' })],
  ['Par personne', () => openExplore({ view: 'people' })],
  ['Rechercher un texte', () => openSearch()],
];

function openExploreMenu() {
  if (state.personal) { openPersonalMenu(); return; }
  if (!state.explorer) return;
  openMenu('Explorer', EXPLORE_CHOICES.map(([label]) => label), -1, (index) => EXPLORE_CHOICES[index][1]());
}

/* Première lettre sans accent ; « # » pour un chiffre ou un signe. */
function firstLetter(name) {
  const first = [...name.normalize('NFD')][0] || '';
  return /\p{L}/u.test(first) ? first.replace('œ', 'o').replace('Œ', 'O').toUpperCase() : '#';
}

/* Va au premier nom de la lettre choisie, parmi celles de la liste affichée. */
function openLetterMenu() {
  const group = state.explore && GROUPS[state.explore.view];
  if (!group || state.tiles.length === 0) return;
  const starts = new Map();
  state.explore.list.forEach(({ name }, i) => { if (!starts.has(firstLetter(name))) starts.set(firstLetter(name), i); });
  const letters = [...starts.keys()];
  const { name } = state.explore.list[state.focusIndex];
  openMenu(`${group.title} : première lettre`, letters, letters.indexOf(firstLetter(name)), (index) => setFocus(starts.get(letters[index])), 7);
}

function plural(count, word) { return `${count} ${word}${count > 1 ? 's' : ''}`; }
/* Synology Photos compte aussi des fichiers que l'application n'affiche pas. */
function about(count) { return `environ ${plural(count, 'photo')}`; }

/* Dossier d'où l'on est entré dans « Explorer ». */
function leaveExplore() {
  const { path, focus } = state.explore.folder;
  openFolder(path, focus);
}

function exploreBack() {
  const { back, view } = state.explore;
  if (view === 'search') openSearch();
  else if (back && back.view === 'photo') backToPhoto(back);
  else if (back) openExplore(back);
  else if (state.personal) openMenu('Fermer l’espace personnel ?', ['Fermer', 'Rester'], -1, (index) => { if (index === 0) closePersonal(); });
  else leaveExplore();
}

/* Abandonne l'écran « Explorer » en cours de chargement ; renvoie false s'il n'y en a pas. */
function cancelExplore() {
  if (!state.exploring) return false;
  state.exploring = false;
  state.openSeq++;
  if (state.exploreAbort) state.exploreAbort.abort();
  state.exploreAbort = null;
  hideToast();
  return true;
}

async function openExplore(screen) {
  cancelExplore();
  const seq = ++state.openSeq;
  state.exploring = true;
  const tile = state.tiles[state.focusIndex];
  const folder = state.explore ? state.explore.folder : { path: state.path, focus: tile ? tile.dataset.path : null };
  const wanted = () => seq === state.openSeq;
  try {
    let first = null;
    let { years, list } = screen;
    let folders = [];
    if (screen.view === 'years' && !years) {
      toast('Lecture des années…', 10);
      years = (await api(state.personal ? 'personal' : 'explore', { view: 'months' })).years;
    } else if (GROUPS[screen.view]) {
      if (!list) {
        toast(`Lecture des ${GROUPS[screen.view].words}…`, 10);
        list = (await api('explore', { view: screen.view }))[screen.view];
      }
    } else if (screen.view !== 'years' && screen.view !== 'year') {
      toast('Recherche des photos…', 15);
      if (screen.view === 'search') state.exploreAbort = new AbortController();
      // Retour à un écran déjà chargé en partie : recharger jusqu'à la même position.
      const count = (screen.focus || 0) + 1;
      if (screen.view === 'folder') [folders, first] = await Promise.all([personalFolders(screen.id, wanted), explorePhotos(screen, 0, count, wanted)]);
      else first = await explorePhotos(screen, 0, count, wanted);
    }
    if (!wanted()) return;
    state.exploring = false;
    state.exploreAbort = null;
    hideToast();
    state.folderToken = {};
    state.loadPromise = null;
    state.folders = folders;
    state.photos = first ? first.photos : [];
    state.totalFolders = folders.length;
    state.totalPhotos = state.totalSupported = state.photos.length;
    state.hasMore = first !== null && first.next !== null;
    // De quoi redessiner l'écran sans redemander les photos.
    const summary = first && { title: first.title, count: first.count, years: first.years, ignored: first.ignored };
    state.explore = { ...screen, folder, years, list, next: first ? first.next : null, first: summary };
    if (state.screen === 'viewer') closeViewer();
    renderExplore(first);
    showScreen('gallery');
    setFocus(screen.focus || 0);
  } catch (err) {
    if (!wanted()) return;
    state.exploring = false;
    state.exploreAbort = null;
    exploreError(err);
  }
}

function exploreError(err) {
  if (err.data && err.data.error === 'personal_closed') return; // déjà signalé
  if (err.status === 401 && state.screen !== 'viewer') { hideToast(); showScreen('pin'); renderPin(); return; }
  toast(err.message || 'Erreur de chargement.', 12); // le temps de lire quoi corriger sur le NAS
}

/* Au moins « count » photos à partir de la position offset, sauf fin de la liste. */
async function explorePhotos(screen, offset, count, wanted) {
  const result = { photos: [], next: offset };
  let ignored = 0;
  do {
    const limit = Math.min(50, Math.max(PAGE_SIZE, count - result.photos.length));
    const data = await explorePage(screen, result.next, limit);
    ignored += data.ignored || 0;
    result.photos.push(...data.photos);
    Object.assign(result, { ...data, ignored, photos: result.photos });
  } while (wanted() && result.next !== null && result.photos.length < count);
  return result;
}

/* Une demande au NAS : photos d'un jour, d'un mois, d'un lieu, d'un mot-clé, d'une personne ou d'un texte. */
function explorePage({ view, year, month, id, text }, offset, limit) {
  if (state.personal) return personalPhotos(view === 'folder' ? { folder: id } : { year, month }, offset, limit);
  if (view === 'search') { // dans le corps de la demande : rien dans l'adresse, ni dans les journaux du NAS
    const signal = state.exploreAbort ? state.exploreAbort.signal : null;
    return api('explore', { view }, { method: 'POST', body: JSON.stringify({ text, offset, limit }), signal });
  }
  const params = view === 'day' ? { view, date: localDate() }
    : view === 'month' ? { view: 'photos', year, month } : { view: 'photos', [view]: id };
  return api('explore', { ...params, offset, limit });
}

function localDate() {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
}

async function fetchExplorePage(token) {
  const { explore } = state;
  try {
    const firstPhoto = state.photos.length;
    const data = await explorePhotos(explore, explore.next, 1, () => token === state.folderToken);
    if (token !== state.folderToken) return false;
    explore.next = data.next;
    state.photos = state.photos.concat(data.photos);
    state.totalPhotos = state.totalSupported = state.photos.length;
    state.hasMore = data.next !== null;
    appendTiles([], firstPhoto);
    return data.photos.length > 0;
  } catch (err) {
    if (token === state.folderToken) exploreError(err);
    return false;
  }
}

function renderExplore(first) {
  const { explore } = state;
  const { view, years, year, month, list, name, text } = explore;
  const group = GROUPS[view];
  // Écran affiché, avec la position à retrouver en y revenant.
  const here = (focus) => ({ view, years, year, month, list, back: explore.back, focus });
  const crumbs = state.personal ? [{ name: 'Espace personnel', open: view === 'folder' && !explore.back ? null : openPersonalRoot }]
    : [{ name: 'Photos', open: leaveExplore }];
  if (view === 'folder') {
    // Du dossier affiché jusqu'au premier, qui porte déjà le titre « Espace personnel ».
    const parents = [];
    for (let one = explore.back; one && one.back; one = one.back) parents.unshift({ name: one.name, open: () => openExplore(one) });
    if (explore.back) crumbs.push(...parents, { name });
    const { length } = state.folders;
    explore.meta = length ? plural(length, 'dossier') : '';
  } else if (view === 'day') {
    crumbs.push({ name: first.title });
    explore.meta = first.count ? `${about(first.count)} · ${plural(first.years, 'année')}` : '';
  } else if (group) {
    crumbs.push({ name: group.title });
    explore.meta = `${list.length} ${list.length > 1 ? group.words : group.word}`;
  } else if (ONE_OF[view]) {
    // Ouvert depuis une photo : la liste complète n'a pas encore été lue.
    const all = explore.back.view === 'photo' ? { view: ONE_OF[view] } : explore.back;
    crumbs.push({ name: GROUPS[ONE_OF[view]].title, open: () => openExplore(all) }, { name });
    explore.meta = explore.count ? about(explore.count) : '';
  } else if (view === 'search') {
    crumbs.push({ name: `Résultats pour « ${text} »` });
    explore.meta = '';
  } else {
    crumbs.push({ name: 'Années', open: view === 'years' ? null : () => openExplore(view === 'year' ? explore.back : explore.back.back) });
    if (view === 'years') explore.meta = plural(years.length, 'année');
  }
  if (year) {
    const entry = years.find((y) => y.year === year);
    crumbs.push({ name: String(year), open: view === 'month' ? () => openExplore(explore.back) : null });
    explore.meta = about(month ? entry.months.find((m) => m.month === month).count : entry.count);
    if (month) crumbs.push({ name: MONTHS[month - 1] });
  }
  renderBreadcrumb(crumbs);
  resetGrid();
  if (view === 'years') {
    years.forEach((y, i) => addCoverTile(String(y.year), y.count, { year: y.year },
      () => openExplore({ view: 'year', years, year: y.year, back: here(i) })));
  } else if (view === 'year') {
    years.find((y) => y.year === year).months.forEach((m, i) => addCoverTile(MONTHS[m.month - 1], m.count, { year, month: m.month },
      () => openExplore({ view: 'month', years, year, month: m.month, back: here(i) })));
  } else if (group) {
    list.forEach((one, i) => addCoverTile(one.name, one.count, { [group.one]: one.id },
      () => openExplore({ view: group.one, id: one.id, name: one.name, count: one.count, back: here(i) })));
  } else {
    appendTiles(state.folders, 0);
  }
  if (state.tiles.length === 0) {
    showEmpty(group ? group.none
      : view === 'day' ? 'Aucune photo autour de cette date les années passées'
      : view === 'search' && first.ignored === 0 ? 'Aucun résultat. Vérifiez les accents ou essayez un autre mot.'
      : view === 'search' ? 'Synology Photos a trouvé des éléments, mais l’application ne peut pas les afficher (vidéos ou fichiers disparus).'
      : 'Aucune photo à afficher');
  }
  renderMeta();
  $('app-version').textContent = '';
}

/* Tuile d'une année, d'un mois, d'un lieu ou d'un mot-clé ; « cover » : ce qui désigne sa couverture. */
function addCoverTile(name, count, cover, open) {
  const tile = document.createElement('div');
  tile.className = 'tile folder no-cover';
  const big = document.createElement('div');
  big.className = 'big'; big.textContent = '▦';
  const label = document.createElement('div');
  label.className = 'label';
  label.textContent = name;
  const sub = document.createElement('div');
  sub.className = 'sub';
  sub.textContent = about(count);
  label.appendChild(sub);
  tile.append(big, label);
  tile.coverOf = cover;
  addTile(tile, open);
  coverObserver.observe(tile);
}

/* ---------------- Recherche par texte ---------------- */

/* Écran affiché avant la saisie, pour y revenir : { token, explore, folder }. */
let searchFrom = null;
let keyboardOpen = false;  // clavier de la TV affiché
let keyboardClosedAt = 0;

function openSearch() {
  const { explore } = state;
  // Depuis des résultats, garder l'écran d'avant la première saisie.
  if (!explore || explore.view !== 'search' || !searchFrom) {
    const tile = state.tiles[state.focusIndex];
    searchFrom = {
      token: state.folderToken,
      explore: explore && explore.view !== 'search' ? { ...explore, focus: state.focusIndex } : null,
      folder: explore ? explore.folder : { path: state.path, focus: tile ? tile.dataset.path : null },
    };
  }
  cancelExplore();
  showScreen('search');
  $('search-input').focus();
  // Vérification du jour, pendant la saisie ; une panne sera signalée par la recherche elle-même.
  api('explore', { view: 'search_check' }).catch(() => {});
}

function closeSearch() {
  const { token, explore, folder } = searchFrom;
  if (state.folderToken === token) showScreen('gallery'); // rien n'a changé dessous
  else if (explore) {
    searchFrom.explore = null; // en cas d'échec, un nouvel appui revient aux dossiers
    openExplore(explore);
  } else openFolder(folder.path, folder.focus);
}

function submitSearch() {
  const text = $('search-input').value.normalize('NFC').trim();
  const { length } = [...text];
  if (length < 2 || length > 80) {
    toast(length < 2 ? 'Tapez au moins 2 caractères.' : 'Texte trop long : 80 caractères au plus.');
    return;
  }
  $('search-button').focus(); // referme le clavier de la TV
  openExplore({ view: 'search', text });
}

function clearSearch() {
  $('search-input').value = '';
  $('search-input').focus();
}

function setupSearch() {
  $('search-button').addEventListener('click', submitSearch);
  $('search-clear').addEventListener('click', clearSearch);
  document.addEventListener('keyboardStateChange', (event) => {
    keyboardOpen = Boolean(event.detail && event.detail.visibility);
    if (!keyboardOpen) keyboardClosedAt = Date.now();
  });
}

/* Écran de saisie : tout ce qui n'est pas traité ici va dans le champ. */
function searchKey(event, { isBack, isOk }) {
  const { keyCode: code, key } = event;
  if (event.isComposing || code === 229) return; // lettre en cours de composition
  const input = $('search-input');
  const typing = document.activeElement === input;
  if (isBack && !(typing && key === 'Backspace')) {
    if (cancelExplore()) { /* le texte reste, pour le corriger */ }
    else if (keyboardOpen) $('search-button').focus();
    // La TV a peut-être déjà fermé le clavier avec ce même appui.
    else if (key !== 'Backspace' && Date.now() - keyboardClosedAt > 400) closeSearch();
  } else if (isOk) {
    if (event.repeat) { /* OK encore appuyé depuis le menu */ }
    else if (document.activeElement === $('search-clear')) clearSearch();
    else submitSearch();
  } else if (code === 40) {
    if (typing) $('search-button').focus();
  } else if (code === 38) input.focus();
  else if (!typing && code === 39) $('search-clear').focus();
  else if (!typing && code === 37) $('search-button').focus();
  else if (!typing && !document.activeElement.closest('#search-buttons')) input.focus();
  else if (code < 403 || code > 406) return; // les touches de couleur n'ont pas d'effet ici
  event.preventDefault();
}

/* Couvertures : seulement celles visibles, deux demandes à la fois au plus. */
const MAX_COVER_REQUESTS = 2;
let coverQueue = [];
let coverRequests = 0;
const coverObserver = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries) {
    coverQueue = coverQueue.filter((tile) => tile !== target);
    if (isIntersecting) coverQueue.push(target);
  }
  loadCovers();
});

async function loadCovers() {
  if (coverRequests >= MAX_COVER_REQUESTS || coverQueue.length === 0) return;
  const tile = coverQueue.shift();
  coverObserver.unobserve(tile);
  coverRequests++;
  loadCovers();
  try {
    const cover = state.personal ? (await personalPhotos(tile.coverOf, 0, 1)).photos[0]
      : (await api('explore', { view: 'cover', ...tile.coverOf })).cover;
    if (cover && tile.isConnected) {
      const img = document.createElement('img');
      img.alt = '';
      img.addEventListener('load', () => { tile.classList.remove('no-cover'); tile.firstChild.replaceWith(img); }, { once: true });
      if (cover.thumb) img.src = personalUrl(cover.thumb, 480);
      else if (cover.path) img.src = thumbUrl(cover.path, 640, cover.version);
      await img.decode();
    }
  } catch (err) { /* la tuile garde son symbole */ }
  coverRequests--;
  loadCovers();
}

/* ---------------- Espace personnel ---------------- */

/* Photos de la personne connectée, lues par le NAS avec son compte. Les listes et les images ne sont que
   dans la mémoire de la page, effacées à la fermeture. Les délais sont ceux du NAS : ici, on les annonce. */
const PERSONAL_ALIVE_SECONDS = 60;    // au plus un signal par minute au NAS
const PERSONAL_WARNING_SECONDS = 30;
const PERSONAL_FIELDS = ['personal-account', 'personal-password', 'personal-otp'];
let personalLogin = 0;  // numéro de la connexion en cours, 0 sinon
let personalLogins = 0;

function personalPost(view, body = {}) {
  return api('personal', { view }, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}

function openPersonalLogin() {
  if (location.protocol !== 'https:') {
    toast('L’espace personnel demande l’adresse en https:// de l’application. Voyez le guide HTTPS.', 10);
    return;
  }
  cancelExplore();
  state.openSeq++; // annule une ouverture de dossier en attente
  showScreen('personal');
  $('personal-error').textContent = '';
  $('personal-account').focus();
}

/* Rien de ce qui a été tapé ne reste dans la page. */
function clearPersonalForm() {
  for (const id of PERSONAL_FIELDS) { $(id).value = ''; $(id).blur(); }
  showPersonalPassword(false);
}

function showPersonalPassword(shown) {
  $('personal-password').type = shown ? 'text' : 'password';
  $('personal-show').textContent = shown ? 'Masquer le mot de passe' : 'Afficher le mot de passe';
}

function closePersonalLogin() {
  personalLogin = 0; // une réponse tardive refermera la session
  showScreen('gallery');
}

async function submitPersonal() {
  if (personalLogin) return;
  const [account, password, otp] = PERSONAL_FIELDS.map((id) => $(id).value);
  if (!account.trim() || !password) { $('personal-error').textContent = 'Tapez votre identifiant et votre mot de passe.'; return; }
  if (!/^(\d{6})?$/.test(otp.replace(/\s/g, ''))) { $('personal-error').textContent = 'Le code a 6 chiffres. Laissez la case vide si votre compte n’en demande pas.'; return; }
  const body = { account: account.trim(), password, otp: otp.replace(/\s/g, '') };
  clearPersonalForm();
  $('personal-submit').focus(); // referme le clavier de la TV
  $('personal-error').textContent = 'Connexion…';
  const attempt = personalLogin = ++personalLogins;
  try {
    const session = await personalPost('login', body);
    if (attempt !== personalLogin) { forgetPersonal(); return; } // écran quitté entre-temps
    personalLogin = 0;
    personalOpened(session);
  } catch (err) {
    if (attempt !== personalLogin) return;
    personalLogin = 0;
    if (err.status === 401) { showScreen('pin'); renderPin(); return; }
    $('personal-error').textContent = err.message || 'Connexion impossible.';
    $('personal-account').focus();
  }
}

/* Écran de connexion : ▲ ▼ passent d'un élément à l'autre, OK passe au champ suivant ou valide. */
function personalKey(event, { isBack, isOk }) {
  const { keyCode: code, key } = event;
  if (event.isComposing || code === 229) return;
  const order = [...PERSONAL_FIELDS, 'personal-submit', 'personal-show'];
  const at = order.indexOf(document.activeElement.id);
  const typing = at >= 0 && at < PERSONAL_FIELDS.length;
  const go = (index) => $(order[Math.max(0, Math.min(index, order.length - 1))]).focus();
  if (isBack && !(typing && key === 'Backspace')) {
    if (keyboardOpen) $('personal-submit').focus();
    else if (key !== 'Backspace' && Date.now() - keyboardClosedAt > 400) closePersonalLogin();
  } else if (isOk) {
    if (event.repeat) { /* OK encore appuyé depuis la galerie */ }
    else if (typing && at < PERSONAL_FIELDS.length - 1) go(at + 1);
    else if (order[at] === 'personal-show') showPersonalPassword($('personal-password').type === 'password');
    else submitPersonal();
  } else if (code === 40) go(at + 1);
  else if (code === 38) go(at === 4 ? 2 : at - 1); // depuis les deux boutons : dernier champ
  else if (!typing && code === 39) go(4);
  else if (!typing && code === 37) go(3);
  else if (!typing && at < 0) go(0);
  else if (code < 403 || code > 406) return; // lettres et chiffres : dans le champ
  event.preventDefault();
}

/* ---- Session ---- */

function personalOpened(session) {
  state.personal = { root: session.root, editable: session.editable === true, idleEnd: 0, totalEnd: 0, aliveAt: performance.now(), asking: false, timer: setInterval(watchPersonal, 1000) };
  keepDelays(session);
  if (editDraft && (editDraft.root !== session.root || performance.now() > editDraft.end)) editDraft = null;
  openPersonalRoot();
}

function keepDelays({ idle_left: idle, total_left: total }) {
  const now = performance.now();
  state.personal.idleEnd = now + idle * 1000;
  state.personal.totalEnd = now + total * 1000;
}

/* Action sur la télécommande, ou diaporama en marche : au plus un signal par minute au NAS. */
async function personalAction(now = false) {
  const { personal } = state;
  if (!personal || personal.asking || (!now && performance.now() - personal.aliveAt < PERSONAL_ALIVE_SECONDS * 1000)) return;
  personal.asking = true;
  personal.aliveAt = performance.now();
  try {
    const session = await personalPost('alive');
    if (state.personal === personal) { keepDelays(session); watchPersonal(); }
  } catch (err) { /* fermée : déjà signalé ; NAS injoignable : nouvel essai à la prochaine action */ }
  personal.asking = false;
}

/* Chaque seconde : avertissement, puis fermeture. */
function watchPersonal() {
  const { personal } = state;
  if (!personal) return;
  if (state.slideshow && !document.hidden && !personal.looped) personalAction();
  const left = (end) => Math.ceil((end - performance.now()) / 1000);
  const [idle, total] = [left(personal.idleEnd), left(personal.totalEnd)];
  if (Math.min(idle, total) <= 0) {
    closePersonal(total <= 0 ? 'Espace personnel fermé : 2 heures au plus.' : 'Espace personnel fermé après 10 minutes sans action.');
    return;
  }
  const last = total <= PERSONAL_WARNING_SECONDS; // rien ne peut repousser cette limite
  personal.warning = !last && idle <= PERSONAL_WARNING_SECONDS;
  $('personal-warning').classList.toggle('hidden', !last && !personal.warning);
  $('personal-warning').classList.toggle('last', last);
  $('personal-warning-text').textContent = last ? `L’espace personnel se ferme dans ${total} s, après 2 heures d’utilisation.`
    : `L’espace personnel se ferme dans ${idle} s. Appuyez sur une touche pour rester.`;
}

/* Pendant l'avertissement, la touche garde la session ouverte et ne fait rien d'autre. */
function personalInput(event) {
  if (!state.personal || event !== lastAction) return;
  state.personal.looped = false;
  const { warning } = state.personal;
  personalAction(warning);
  if (!warning || event.type === 'mousemove' || event.type === 'wheel') return;
  event.stopImmediatePropagation();
  event.preventDefault();
}

/* Réponse du NAS : la session n'existe plus. */
function checkPersonalClosed(data) {
  if (state.personal && ['personal_closed', 'unauthorized'].includes(data.error)) wipePersonal(data.message);
}

/* Ferme une session restée ouverte, sans attendre la réponse ; le NAS la ferme aussi après ses délais. */
function forgetPersonal() {
  if (location.protocol === 'https:') personalPost('close').catch(() => {});
}

/* Sans message : fermeture demandée, rien n'est gardé. */
function closePersonal(message) {
  forgetPersonal();
  wipePersonal(message || 'Espace personnel fermé.', !message);
}

/* Retire de la page tout ce qui est personnel, puis revient au dossier partagé quitté. */
function wipePersonal(message, asked = false) {
  const folder = state.explore ? state.explore.folder : { path: state.path, focus: null };
  clearInterval(state.personal.timer);
  const draft = !asked && keepDraft();
  if (state.edit) closeEdit();
  editLibrary = null;
  $('edit-input').value = '';
  for (const id of ['edit-message', 'edit-suggestions', 'edit-tags']) $(id).textContent = '';
  state.hasMore = false; // plus aucune suite à demander
  cancelExplore();
  state.openSeq++;
  if (state.screen === 'viewer') closeViewer();
  if (state.menu) closeMenu();
  state.personal = null;
  $('personal-warning').classList.add('hidden');
  state.folderToken = {};
  state.loadPromise = null;
  state.explore = null;
  state.tree = null;
  state.folders = [];
  state.photos = [];
  state.totalFolders = state.totalPhotos = state.totalSupported = 0;
  saver.photoPath = null;
  for (const id of ['caption-text', 'caption-date', 'viewer-counter', 'viewer-error', 'info-name', 'info-list', 'info-note', 'map-note', 'menu-list', 'breadcrumb', 'gallery-meta']) $(id).textContent = '';
  infoShown = [];
  resetGrid();
  showScreen('gallery');
  openFolder(folder.path, folder.focus).then(() => toast(draft ? `${message} Votre texte est gardé : reconnectez-vous, puis rouvrez-le sur la même photo.` : message, draft ? 10 : 6));
}

/* ---- Écrans ---- */

function openPersonalRoot() { openExplore({ view: 'folder', id: state.personal.root, name: '' }); }

/* Dossier personnel affiché, avec la position à retrouver en y revenant. */
function herePersonal() {
  const { view, id, name, back } = state.explore;
  return { view, id, name, back, focus: state.focusIndex };
}

function openPersonalMenu() {
  openMenu('Espace personnel', ['Par dossier', 'Par année et par mois', 'Fermer l’espace personnel'], -1, (index) => {
    if (index === 0) openPersonalRoot();
    else if (index === 1) openExplore({ view: 'years', back: { view: 'folder', id: state.personal.root, name: '' } });
    else closePersonal();
  });
}

async function personalFolders(id, wanted) {
  const folders = [];
  for (let next = 0; next !== null && wanted();) {
    const data = await api('personal', { view: 'folders', id, offset: next });
    folders.push(...data.folders);
    next = data.next;
  }
  return folders;
}

async function personalPhotos(where, offset, limit) {
  const params = Object.fromEntries(Object.entries({ ...where, offset, limit }).filter(([, value]) => value !== undefined));
  const data = await api('personal', { view: 'photos', ...params });
  for (const photo of data.photos) photo.path = `personnel-${photo.id}`; // sert seulement à la reconnaître dans la page
  return data;
}

/* Diaporama d'un dossier et de ses sous-dossiers : chaque dossier, puis ceux qu'il contient. */
function startPersonalTree() {
  const focused = focusedPhoto();
  const wanted = () => Boolean(state.personal);
  const load = async ({ queue: [id, ...rest], offset }) => {
    const data = await personalPhotos({ folder: id }, offset, PAGE_SIZE);
    if (data.next !== null) return { ...data, next: { queue: [id, ...rest], offset: data.next } };
    const queue = [...(await personalFolders(id, wanted)).map((folder) => folder.id), ...rest];
    return { ...data, next: queue.length ? { queue, offset: 0 } : null };
  };
  const first = { queue: [state.explore.id], offset: 0 };
  openTree(load, focused ? { ...first, offset: focused.at } : first, first, 'Aucune photo à afficher dans ce dossier ni ses sous-dossiers.');
}

/* ---- Images de la grille ---- */

/* Chaque image occupe le NAS pendant la réponse de Synology Photos : seulement les tuiles proches
   de l'écran, quatre à la fois au plus, et plus aucune en changeant d'écran. */
const MAX_THUMBS = 4;
let thumbQueue = [];
const thumbsLoading = new Set();
const thumbObserver = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries) {
    thumbQueue = thumbQueue.filter((img) => img !== target);
    if (isIntersecting) thumbQueue.push(target);
  }
  loadThumbs();
}, { rootMargin: '300px' });

function queueThumb(img, url) {
  img.wantedUrl = url;
  const done = () => { if (thumbsLoading.delete(img)) loadThumbs(); };
  img.addEventListener('load', done);
  img.addEventListener('error', done);
  thumbObserver.observe(img);
}

function loadThumbs() {
  while (thumbsLoading.size < MAX_THUMBS && thumbQueue.length > 0) {
    const img = thumbQueue.shift();
    thumbObserver.unobserve(img);
    thumbsLoading.add(img);
    img.src = img.wantedUrl;
  }
}

function resetThumbs() {
  thumbObserver.disconnect();
  thumbQueue = [];
  const stopped = [...thumbsLoading];
  thumbsLoading.clear();
  for (const img of stopped) img.removeAttribute('src');
}

function setupPersonal() {
  $('personal-submit').addEventListener('click', submitPersonal);
  $('personal-show').addEventListener('click', () => showPersonalPassword($('personal-password').type === 'password'));
  for (const type of ['keydown', 'mousedown', 'click', 'mousemove', 'wheel']) document.addEventListener(type, personalInput, { capture: true });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) watchPersonal(); });
  // Application quittée : demande envoyée si la TV en laisse le temps.
  window.addEventListener('pagehide', () => { if (state.personal) navigator.sendBeacon(`${API}?action=personal&view=close`); });
}

/* ---------------- Plein écran / diaporama ---------------- */

/* Photos parcourues : celles du dossier affiché, ou du diaporama avec sous-dossiers. */
function viewerPhotos() { return state.tree ? state.tree.photos : state.photos; }
function viewerPhoto() { return viewerPhotos()[state.viewerIndex]; }
function viewerHasMore() { return state.tree ? state.tree.next !== null : state.hasMore; }
function viewerLoadMore() { return state.tree ? loadTree(state.tree) : loadMore(); }

function supportedIndexes() {
  return viewerPhotos().map((p, i) => (p.supported ? i : -1)).filter((i) => i >= 0);
}

/* Suite d'un diaporama avec sous-dossiers ; renvoie true si des photos ont été ajoutées. */
function loadTree(tree) {
  if (tree.next === null) return Promise.resolve(false);
  tree.promise = tree.promise || fetchTree(tree).finally(() => { tree.promise = null; });
  return tree.promise;
}

/* Diaporama affiché, ou celui qui va le remplacer pour recommencer au début. */
function treeWanted(tree) { return state.tree === tree || (state.tree !== null && state.tree.restart === tree); }

async function fetchTree(tree) {
  try {
    while (tree.next !== null && treeWanted(tree)) {
      const data = await tree.load(tree.next);
      if (!treeWanted(tree)) return false; // diaporama quitté
      tree.next = data.next;
      tree.photos.push(...data.photos);
      if (data.photos.length > 0) return true;
      if (data.pending) toast(`Lecture des dates des photos : ${data.done} / ${data.total}…`);
      await new Promise((resolve) => setTimeout(resolve, 200)); // longue suite de dossiers vides
    }
  } catch (err) {
    if (treeWanted(tree)) toast(err.message || 'Erreur de chargement.');
  }
  return false;
}

/* Après des heures de diaporama, oublier les photos les plus anciennes. */
function trimTree() {
  const extra = state.tree ? state.viewerIndex - TREE_KEEP : 0;
  if (extra <= 0) return;
  state.tree.photos.splice(0, extra);
  state.tree.dropped += extra;
  state.viewerIndex -= extra;
}

function openViewer(index) {
  cancelExplore();
  state.openSeq++; // annule une ouverture de dossier encore en attente
  state.viewerIndex = index;
  showScreen('viewer');
  renderViewer();
  wakeTexts();
}

/* ---- Textes affichés sur la photo ---- */

/* Visibles 5 s après la dernière action, puis en fondu ; voir showSlideText pour le diaporama. */
let textTimer = null;
function wakeTexts() {
  clearTimeout(textTimer);
  $('viewer-screen').classList.toggle('quiet', state.slideshow);
  $('viewer-screen').classList.remove('fading-texts');
  if (state.slideshow) return;
  textTimer = setTimeout(() => $('viewer-screen').classList.add('fading-texts'), TEXT_SECONDS * 1000);
}

/* Diaporama : description et date seules, 3 s à partir du moment où la photo et ses informations sont là. */
let slideTextTimer = null;
let slideTextSeq = null; // photo dont le texte a déjà été montré
function showSlideText() {
  const photo = viewerPhoto();
  const img = shownImage();
  if (!state.slideshow || !photo || slideTextSeq === viewerSeq || !(photo.info || photo.infoFailed)
    || img.getAttribute('src') !== photoUrl(photo) || !img.complete || !img.naturalWidth) return;
  slideTextSeq = viewerSeq;
  $('viewer-screen').classList.add('slide-text');
  slideTextTimer = setTimeout(hideSlideText, SLIDE_TEXT_SECONDS * 1000);
}

function hideSlideText() {
  clearTimeout(slideTextTimer);
  $('viewer-screen').classList.remove('slide-text');
}

/* ---- Affichage d'une photo ---- */

let viewerTimer = null;
let viewerChangedAt = 0;
let viewerSeq = 0; // numéro de la dernière photo demandée

/* Affiche la photo courante ; avec fade, attend qu'elle soit chargée et fond l'ancienne. */
function renderViewer(fade = false) {
  trimTree();
  const photo = viewerPhoto();
  if (!photo) return Promise.resolve();
  const seq = ++viewerSeq;
  hideSlideText();
  const supported = supportedIndexes();
  const rank = supported.filter((i) => i <= state.viewerIndex).length;
  $('viewer-counter').textContent = state.tree ? `Photo ${rank + state.tree.dropped}`
    : state.explore ? `Photo ${rank}` : `${rank} / ${state.totalSupported}`;
  // Appuis rapides : ne demander au NAS que la photo sur laquelle on s'arrête.
  const now = Date.now();
  const rapid = now - viewerChangedAt < 200;
  viewerChangedAt = now;
  clearTimeout(viewerTimer);
  // La suite est demandée un peu avant la fin des photos chargées.
  if (rank > supported.length - 5) viewerLoadMore();
  if (fade) return fadeToPhoto(photo, seq);
  if (rapid) {
    showInfo(photo);
    viewerTimer = setTimeout(() => loadViewerPhoto(photo), 200);
  } else {
    loadViewerPhoto(photo);
  }
  return Promise.resolve();
}

/* Deux images superposées, réutilisées : « shown » est celle qu'on voit. */
function shownImage() { return document.querySelector('.viewer-img.shown'); }
function hiddenImage() { return document.querySelector('.viewer-img:not(.shown)'); }

function loadViewerPhoto(photo) {
  $('viewer-screen').classList.remove('fade');
  $('viewer-error').textContent = '';
  hiddenImage().removeAttribute('src');
  shownImage().src = photoUrl(photo);
  renderInfo(photo);
}

async function fadeToPhoto(photo, seq) {
  const next = hiddenImage();
  if (next.getAttribute('src') !== photoUrl(photo)) next.src = photoUrl(photo);
  try {
    await next.decode();
  } catch (err) {
    if (seq !== viewerSeq) return;
    if (photo.thumb && state.personal) {
      await imageFailure(photoUrl(photo), photo);
      if (seq !== viewerSeq || !state.personal) return;
      const following = photo.supported ? null : neighbourIndex(1); // disparue : passer à la suivante
      if (following !== null) { state.viewerIndex = following; await renderViewer(true); return; }
    }
    loadViewerPhoto(photo); // affiche la cause de l'échec
    return;
  }
  if (seq !== viewerSeq) return; // une autre photo a été demandée entre-temps
  $('viewer-screen').classList.add('fade');
  $('viewer-error').textContent = '';
  shownImage().classList.remove('shown');
  next.classList.add('shown');
  photoShown(photo);
  renderInfo(photo);
  preloadNeighbours();
}

/* Voisines préparées une fois la photo courante affichée, pour ne pas la retarder. */
function preloadNeighbours() {
  if (state.screen !== 'viewer') return;
  if (state.personal) {
    // La TV ne garde pas ces images : préparer la suivante dans l'image cachée, après le fondu.
    const seq = viewerSeq;
    const n = state.slideshow ? neighbourIndex(1) : null;
    if (n !== null) setTimeout(() => { if (seq === viewerSeq && state.slideshow) hiddenImage().src = photoUrl(viewerPhotos()[n]); }, 1200);
    return;
  }
  for (const delta of state.slideshow ? [1] : [1, -1]) {
    const n = neighbourIndex(delta);
    if (n === null) continue;
    const photo = viewerPhotos()[n];
    const pre = new Image();
    pre.src = photoUrl(photo);
    if (state.slideshow) loadInfo(photo).then(() => { if (state.slideshow && needsCaption(photo)) loadCaption(photo); }); // le texte arrive ainsi avec la photo
  }
}

/* ---- Légende et panneau d'informations ---- */

async function renderInfo(photo) {
  showInfo(photo);
  if (!photo.info) {
    await loadInfo(photo);
    if (viewerPhoto() !== photo) return;
    showInfo(photo);
  }
  if (!needsCaption(photo)) return;
  await loadCaption(photo);
  if (viewerPhoto() === photo) showInfo(photo);
}

/* Texte ou date absents du fichier : Synology Photos les connaît peut-être. Après un échec, aucun essai pendant une minute. */
const CAPTION_PAUSE_MS = 60000;
let captionPausedUntil = 0;
function needsCaption(photo) {
  return Boolean(state.explorer && !photo.thumb && photo.info && !(photo.info.description && photo.info.taken) && !photo.caption && Date.now() >= captionPausedUntil);
}

function loadCaption(photo) {
  photo.captionLoading = photo.captionLoading || askCaption(photo).then(() => { photo.captionLoading = null; });
  return photo.captionLoading;
}

/* Très gros dossier : le NAS le lit en plusieurs demandes, poursuivies seulement pour la photo affichée. */
const CAPTION_TRIES = 10;
async function askCaption(photo) {
  try {
    for (let i = 0; i < CAPTION_TRIES; i++) {
      const caption = await api('explore', { view: 'caption', path: photo.path });
      if (!caption.pending) { photo.caption = caption; return; }
      if (viewerPhoto() !== photo) return;
    }
  } catch (err) { /* facultatif */ }
  captionPausedUntil = Date.now() + CAPTION_PAUSE_MS;
}

/* Une seule demande par photo ; après un échec, nouvel essai au prochain affichage. */
function loadInfo(photo) {
  if (photo.info) return Promise.resolve();
  photo.infoLoading = photo.infoLoading || api('info', { path: photo.path })
    .then((info) => { photo.info = info; photo.infoFailed = false; }, () => { photo.infoFailed = true; })
    .then(() => { photo.infoLoading = null; });
  return photo.infoLoading;
}

function showInfo(photo) {
  const info = photo.info;
  const failed = !info && photo.infoFailed;
  if (info || failed) showCaption(photo);
  else $('caption-text').textContent = $('caption-date').textContent = '';

  $('info-name').textContent = photo.name;
  renderInfoList(photo);
  $('info-note').textContent = failed ? 'Informations indisponibles.'
    : !info ? 'Lecture des informations…'
      : !info.exifAvailable ? 'Extension PHP « exif » inactive sur le NAS : date, appareil et réglages ne peuvent pas être lus.'
        : '';
  renderMap(photo);
  wantSynology(photo);
  showSlideText();
}

/* Texte et date : ceux du fichier, sinon ceux de Synology Photos, sinon le nom et la date du fichier. */
function showCaption(photo) {
  // En diaporama, le texte déjà montré ne change plus : une réponse tardive servira au prochain passage.
  if (state.slideshow && slideTextSeq === viewerSeq) return;
  const info = photo.info || {};
  const more = photo.caption || {};
  const waiting = !state.slideshow && (photo.captionLoading || needsCaption(photo)); // la date du fichier serait peut-être remplacée aussitôt
  const taken = info.taken || more.taken;
  const date = taken ? taken.split('-').reverse().join('/')
    : photo.version && !waiting ? new Date((photo.date || photo.version) * 1000).toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '';
  $('caption-text').textContent = info.description || more.description || photo.name;
  $('caption-date').textContent = date ? ` · ${date}` : '';
}

/* Deux parties : ce que contient le fichier, puis ce que sait Synology Photos. Dans l'espace
   personnel, la première se limite à une description différente, lue seulement si l'on peut la modifier. */
function renderInfoList(photo) {
  const { info, synology } = photo;
  const shown = [photo, info, synology, photo.synologyError, editUndo];
  if (infoShown.length && shown.every((value, i) => value === infoShown[i])) return; // garde le mot-clé choisi
  const samePhoto = infoShown[0] === photo;
  infoShown = shown;
  const list = $('info-list');
  const { scrollTop } = list;
  const chosen = samePhoto && tagCursor.inside ? infoTags()[tagCursor.index] : null;
  const key = chosen && `${chosen.dataset.part} ${chosen.textContent}`;
  list.innerHTML = '';
  if (!samePhoto) tagCursor = { index: -1, inside: false };
  if (info) {
    const links = new Map(((synology && synology.links) || []).map(({ name, id }) => [name, id]));
    if (photo.thumb) personalInfo(list, photo, links);
    else {
      const edit = (synology && synology.edit) || {};
      const change = edit.allowed ? (part) => openEdit(photo, part) : null;
      infoPart(list, 'Dans le fichier', info.details, links, '', change && (() => change('file')));
      if (state.explorer) {
        infoPart(list, 'Dans Synology Photos', synology ? synology.details : [], links,
          photo.synologyError || (!synology ? '' : !synology.known ? 'Synology Photos ne connaît pas encore cette photo.' : synology.details.length ? '' : 'Aucune information.'), change && (() => change('synology')));
        if (change) editLines(list, photo);
        else if (edit.message && edit.reason !== 'unknown_photo') infoLine(list, 'p', edit.message, 'info-missing');
        if (!synology && !photo.synologyError) infoLine(list, 'p', 'Lecture…', 'info-wait');
      }
    }
  }
  list.scrollTop = samePhoto ? scrollTop : 0;
  if (key) tagCursor.index = infoTags().findIndex((tag) => `${tag.dataset.part} ${tag.textContent}` === key);
  renderTagCursor();
  showInfoMore();
}

/* Espace personnel : ce que sait Synology Photos, et la description du fichier si elle est différente. */
function personalInfo(list, photo, links) {
  const edit = (photo.synology && photo.synology.edit) || {};
  const written = edit.allowed && edit.file_description !== edit.description && edit.file_description;
  if (written) infoPart(list, 'Dans le fichier', [{ label: 'Description', value: written }], links, '', () => openEdit(photo, 'file'));
  infoPart(list, 'Dans Synology Photos', photo.info.details, links, '', edit.allowed && (() => openEdit(photo, 'synology')));
  if (edit.allowed) editLines(list, photo);
  else if (edit.message || photo.synologyError) infoLine(list, 'p', edit.message || photo.synologyError, 'info-missing');
}

/* « Suite » en bas de la liste, tant qu'il reste quelque chose à lire. */
function showInfoMore() {
  const list = $('info-list');
  list.classList.toggle('more', list.scrollHeight - list.clientHeight - list.scrollTop > 8);
}

function infoLine(parent, name, text, className = '') {
  const el = document.createElement(name);
  el.textContent = text;
  el.className = className;
  parent.appendChild(el);
  return el;
}

function infoPart(list, title, details, links, note = '', change = null) {
  infoLine(list, 'h3', title);
  const rows = infoLine(list, 'dl', '');
  for (const { label, value, tags } of details) {
    infoLine(rows, 'dt', label);
    if (change && label === 'Description') { infoAction(rows, 'dd', value, title, change); continue; }
    if (!tags || !tags.some((name) => links.has(name))) { infoLine(rows, 'dd', value); continue; }
    const dd = infoLine(rows, 'dd', '', 'info-tags');
    for (const name of tags) {
      const tag = infoLine(dd, 'span', name, links.has(name) ? 'info-tag link' : 'info-tag');
      if (!links.has(name)) continue;
      followPointer(tag, title, () => openTag({ id: links.get(name), name }));
    }
  }
  if (note) infoLine(list, 'p', note, 'info-missing');
}

function followPointer(el, part, action) {
  el.dataset.part = part;
  el.addEventListener('click', action);
  el.addEventListener('mouseenter', () => { tagCursor = { index: infoTags().indexOf(el), inside: true }; renderTagCursor(); });
  el.addEventListener('mouseleave', () => { tagCursor.inside = false; renderTagCursor(); });
}

/* Ligne qui se choisit comme un mot-clé, pour modifier un texte. */
function infoAction(parent, name, text, part, action, className = '') {
  followPointer(infoLine(parent, name, text, `info-edit ${className}`), part, action);
}

/* Partie « Synology Photos » : demandée seulement fenêtre ouverte, et pour la photo sur laquelle on s'arrête. */
const SYNOLOGY_WAIT_MS = 400;
let synologyTimer = null;
let synologyAbort = null;
function wantSynology(photo) {
  clearTimeout(synologyTimer);
  if (synologyAbort && synologyAbort.photo !== photo) { synologyAbort.abort(); synologyAbort = null; }
  if (!state.infoOpen || !photo || !(photo.thumb ? state.personal && state.personal.editable : state.explorer) || photo.synology || synologyAbort) return;
  synologyTimer = setTimeout(() => loadSynology(photo), SYNOLOGY_WAIT_MS);
}

async function loadSynology(photo) {
  const request = new AbortController();
  request.photo = photo;
  synologyAbort = request;
  photo.synologyError = '';
  try {
    photo.synology = photo.thumb ? await api('personal', { view: 'edit' }, { ...editBody({ id: photo.id }), signal: request.signal })
      : await api('explore', { view: 'info', path: photo.path, ...(photo.item ? { item: photo.item } : {}), ...(state.editable ? { edit: 1 } : {}) }, { signal: request.signal });
  } catch (err) {
    if (request.signal.aborted) return;
    photo.synologyError = err.message || 'Synology Photos ne répond pas.'; // nouvel essai à la prochaine ouverture
  }
  if (synologyAbort === request) synologyAbort = null;
  if (viewerPhoto() === photo) renderInfoList(photo);
}

/* ---- Mots-clés de la fenêtre d'infos ---- */

let infoShown = [];
let tagCursor = { index: -1, inside: false }; // dernier mot-clé atteint ; « inside » : il est choisi
const INFO_SCROLL = 260;

function infoTags() { return [...document.querySelectorAll('#info-list .info-tag.link, #info-list .info-edit')]; }

function renderTagCursor() {
  infoTags().forEach((tag, i) => tag.classList.toggle('focused', tagCursor.inside && i === tagCursor.index));
}

function tagVisible(tag) {
  const [box, view] = [tag.getBoundingClientRect(), $('info-list').getBoundingClientRect()];
  return box.top >= view.top - 1 && (box.bottom <= view.bottom + 1 || box.height > view.height && box.top < view.bottom - 60);
}

function chooseTag(index) {
  tagCursor = { index, inside: true };
  renderTagCursor();
  infoTags()[index].scrollIntoView({ block: 'nearest' });
  if (state.slideshow) { stopSlideshow(); toast('Diaporama en pause.'); }
}

/* ▼ et ▲ : ligne de mots-clés suivante si elle est à l'écran, sinon la liste défile. Renvoie false s'il n'y a plus rien. */
function moveInfo(direction) {
  const tags = infoTags();
  const list = $('info-list');
  const { index, inside } = tagCursor;
  const top = (i) => tags[i].offsetTop;
  let next = -1;
  if (direction > 0) next = index < 0 ? (tags.length ? 0 : -1) : tags.findIndex((_, i) => i > index && top(i) > top(index));
  else if (index >= 0 && !inside) next = index; // remonte sur le dernier mot-clé quitté
  else if (index >= 0) next = tags.findIndex((tag, i) => i < index && top(i) < top(index) && !tags.some((_, j) => j < index && top(j) > top(i) && top(j) < top(index)));
  const before = list.scrollTop;
  if (next < 0 || !tagVisible(tags[next])) list.scrollTop += direction * INFO_SCROLL;
  if (next >= 0 && tagVisible(tags[next])) { chooseTag(next); return true; }
  const moved = Math.abs(list.scrollTop - before) >= 1;
  if (inside) {
    tagCursor = { index: direction < 0 && next < 0 ? -1 : index, inside: false };
    renderTagCursor();
    return moved || direction < 0;
  }
  return moved;
}

function sideTag(delta) {
  const index = tagCursor.index + delta;
  if (infoTags()[index]) chooseTag(index);
}

/* Photos du mot-clé. Retour ramène à la photo de départ, telle qu'on l'a quittée, sans rien redemander au NAS. */
async function openTag({ id, name }) {
  if (state.exploring) return;
  const photo = viewerPhoto();
  stopSlideshow();
  const { path, parent, folders, photos, totalFolders, totalPhotos, totalSupported, hasMore, explore, tree, viewerIndex, focusIndex, breadcrumb, sortIndex } = state;
  const from = { view: 'photo', photo, scroll: $('info-list').scrollTop, tag: tagCursor.index,
    saved: { path, parent, folders, photos, totalFolders, totalPhotos, totalSupported, hasMore, explore, tree, viewerIndex, focusIndex, breadcrumb, sortIndex } };
  await openExplore({ view: 'tag', id, name, back: from });
}

function backToPhoto({ photo, scroll, tag, saved }) {
  cancelExplore();
  state.openSeq++;
  const sorted = saved.sortIndex === state.sortIndex;
  Object.assign(state, saved, { sortIndex: state.sortIndex, folderToken: {}, loadPromise: null, hasMore: saved.hasMore && (sorted || saved.explore !== null) });
  if (state.explore) renderExplore({ ...state.explore.first, photos: state.photos });
  else renderGallery(state.breadcrumb);
  showScreen('gallery');
  setFocus(saved.focusIndex);
  openViewer(saved.viewerIndex);
  setInfoOpen(true);
  $('info-list').scrollTop = scroll;
  if (infoTags()[tag]) chooseTag(tag);
  // La TV peut montrer de mémoire une photo effacée entre-temps : seul le NAS le sait.
  api('info', { path: photo.path }).catch((err) => {
    if (err.status === 404 && state.screen === 'viewer' && viewerPhoto() === photo) { closeViewer(); toast('Cette photo n’est plus disponible.'); }
  });
}

/* Carte du lieu : demandée au NAS seulement quand le panneau est ouvert. */
let mapPath = null;
function renderMap(photo) {
  const wanted = state.infoOpen && photo.info && photo.info.map ? photo.path : null;
  if (wanted === mapPath) return;
  mapPath = wanted;
  $('info-map').classList.toggle('hidden', wanted === null);
  $('map-note').textContent = '';
  $('map-credit').textContent = '';
  $('map-img').removeAttribute('src');
  if (wanted === null) return;
  $('map-img').src = photo.thumb ? `${API}?action=personal&view=map&id=${photo.id}` : `${API}?action=map&v=${photo.version}&path=${encodeURIComponent(wanted)}`;
}

function setupMap() {
  const img = $('map-img');
  img.addEventListener('load', () => { if (mapPath !== null) $('map-credit').textContent = viewerPhoto().info.mapCredit; });
  img.addEventListener('error', async () => {
    const path = mapPath;
    if (path === null) return;
    const url = img.src;
    img.removeAttribute('src'); // pas d'icône d'image cassée
    const reason = await imageFailure(url);
    if (path === mapPath) $('map-note').textContent = reason;
  });
}

function setInfoOpen(open) {
  state.infoOpen = open;
  if (!open) editUndo = null;
  $('viewer-screen').classList.toggle('info', open);
  if (open) $('info-list').scrollTop = 0; // le navigateur garde sinon la position d'avant la fermeture
  tagCursor = { index: -1, inside: false };
  renderTagCursor();
  const photo = viewerPhoto();
  if (photo) renderMap(photo);
  if (photo && open) renderInfoList(photo); // sans l'annulation proposée avant la fermeture
  wantSynology(photo);
  if (open) showInfoMore();
}

/* ---------------- Modifier la description ---------------- */

/* Le NAS fait tous les contrôles et écrit ; ici, la saisie et les messages. Sans réponse « oui » du NAS au
   démarrage, rien de tout cela n'apparaît. */
const EDIT_MAX = 1000;                       // comme sur le NAS
const EDIT_TAG_MAX = 60;
const EDIT_SAVE_SECONDS = 60, EDIT_SECONDS = 10; // sans réponse du NAS après ce délai : Wi-Fi coupé
const EDIT_SUGGESTIONS = 6;
const EDIT_CHECKS_MS = [3000, 6000, 12000, 30000]; // fichier pas encore à jour : quand redemander
let editAsked = false;
const EDIT_DRAFT_MS = 600000;
let editDraft = null; // texte pas encore enregistré quand l'espace personnel s'est fermé de lui-même : { root, id, base, text, end }
let editUndo = null; // dernière modification, annulable jusqu'à la fermeture de la fenêtre : { photo, text } ou { photo, add, remove }
let editLibrary = null; // mots-clés de la photothèque, proposés pendant la saisie

/* Après l'accueil, sans le retarder, et en https:// seulement. Une panne ne se voit pas. */
function checkEditable() {
  if (editAsked || !state.explorer || window.location.protocol !== 'https:') return;
  editAsked = true;
  api('edit', { view: 'status' }).then(({ editable }) => {
    state.editable = editable === true;
    const photo = state.editable && state.infoOpen && viewerPhoto();
    if (photo && !photo.thumb) { photo.synology = null; wantSynology(photo); } // infos ouvertes avant la réponse
  }, () => {});
}

function editBody(body) { return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }; }

async function editRequest(view, body, seconds = EDIT_SECONDS, action = 'edit') { return timedApi(action, { view }, seconds, editBody(body)); }

async function timedApi(action, params, seconds, options = {}) {
  const request = new AbortController();
  const timer = setTimeout(() => request.abort(), seconds * 1000);
  try {
    return await api(action, params, { ...options, signal: request.signal });
  } finally {
    clearTimeout(timer);
  }
}

/* Infos de Synology Photos demandées tout de suite, avec ce qui est modifiable. */
async function readEdit(photo) {
  const synology = photo.thumb ? await editRequest('edit', { id: photo.id }, EDIT_SECONDS, 'personal') : await timedApi('explore', { view: 'info', path: photo.path, ...(photo.item ? { item: photo.item } : {}), edit: 1 }, EDIT_SECONDS);
  photo.synology = synology;
  if (photo.thumb && synology.thumb) photo.thumb = synology.thumb; // sa clé peut changer avec le fichier
  return synology.edit || null;
}

function shownDescription(part) {
  const row = ((part && part.details) || []).find(({ label }) => label === 'Description');
  return row ? row.value : '';
}

function editLines(list, photo) {
  const part = 'Dans Synology Photos';
  const line = (text, action, kind = '') => infoAction(list, 'p', text, part, action, `add ${kind}`);
  if (!shownDescription(photo.info) && !shownDescription(photo.synology) && !(photo.thumb && photo.synology.edit.file_description)) line('Ajouter une description', () => openEdit(photo, 'synology'));
  line(photo.synology.edit.tags.length ? 'Modifier les mots-clés' : 'Ajouter des mots-clés', () => openTags(photo), 'tags');
  if (!editUndo || editUndo.photo !== photo) return;
  if (editUndo.text !== undefined) line('Rétablir le texte précédent', () => openEdit(photo, 'synology', editUndo.text));
  else line('Annuler la dernière modification des mots-clés', () => { const { add, remove } = editUndo; if (openTags(photo)) sendEdit({ add, remove }); }, 'tags');
}

/* Synology Photos récrit le fichier avec ce qu'il connaît : sa description peut donc remplacer celle du fichier. */
function differentTexts({ description, file_description: written }) {
  return description && written && description !== written ? 'La description du fichier, différente, peut être remplacée par celle de Synology Photos.' : '';
}

/* Espace personnel fermé de lui-même pendant une saisie : le texte attend la même personne, dix minutes au plus. */
function keepDraft() {
  const { edit } = state;
  const text = $('edit-input').value.trim();
  if (!edit || !edit.photo.thumb || !text || text === edit.start) return false;
  editDraft = { root: state.personal.root, id: edit.photo.id, base: edit.base, text, end: performance.now() + EDIT_DRAFT_MS };
  setTimeout(() => { if (editDraft && performance.now() >= editDraft.end) editDraft = null; }, EDIT_DRAFT_MS + 1000);
  return true;
}

function takeDraft(photo, base) {
  const draft = editDraft;
  if (!draft || !photo.thumb || draft.id !== photo.id || draft.base !== base) return '';
  editDraft = null;
  return draft.text;
}

/* Dans l'espace personnel, l'application ne garde rien sur le NAS. */
function noCopy(edit) { return edit.copy === false && edit.writes_file ? 'Synology Photos modifie votre fichier d’origine, et aucune copie n’est gardée. ' : ''; }

/* part : ligne choisie, dont le texte entier est repris. */
function openEdit(photo, part, text = null) {
  const edit = photo.synology && photo.synology.edit;
  if (state.edit || state.exploring || !edit || !edit.allowed) return; // infos en cours de relecture
  const sides = photo.thumb ? { file: edit.file_description, synology: edit.description }
    : { file: shownDescription(photo.info) && edit.file_description, synology: shownDescription(photo.synology) && edit.description };
  const draft = takeDraft(photo, 'text');
  const start = draft || (text !== null ? text : sides[part] || '');
  if (/[\n\u2028\u2029]/.test(start) || [...start].length > EDIT_MAX) {
    toast('Cette description a plusieurs lignes ou est trop longue pour être modifiée sur la TV.', 6);
    return;
  }
  if (state.slideshow) { stopSlideshow(); toast('Diaporama en pause.'); }
  state.edit = { photo, base: 'text', old: edit.description, visible: sides.synology || sides.file || '', start: draft ? '' : start, mode: 'text', busy: false };
  $('edit-input').value = start;
  const other = sides[part === 'file' ? 'synology' : 'file'];
  editMode('text', draft ? `${noCopy(edit)}Texte retrouvé, pas encore enregistré.` : edit.writes_file && other && other !== start ? noCopy(edit) + 'Le fichier et Synology Photos n’ont pas le même texte : les deux seront remplacés.'
    : edit.writes_file ? noCopy(edit) : 'Ce format ne permet pas de modifier le fichier : le texte ira dans Synology Photos seulement.');
  $('edit-panel').classList.remove('hidden');
  $('edit-input').focus();
}

/* Mots-clés : chaque ajout ou retrait est enregistré aussitôt, et l'écran reste ouvert. */
function openTags(photo) {
  const edit = photo.synology && photo.synology.edit;
  if (state.edit || state.exploring || !edit || !edit.allowed) return false;
  if (state.slideshow) { stopSlideshow(); toast('Diaporama en pause.'); }
  state.edit = { photo, base: 'tags', mode: 'tags', busy: false, tag: null, start: '' };
  $('edit-input').value = takeDraft(photo, 'tags');
  editLibrary = null;
  editMode('tags', edit.writes_file ? noCopy(edit) + differentTexts(edit) : 'Ce format ne permet pas de modifier le fichier : les mots-clés iront dans Synology Photos seulement.');
  $('edit-panel').classList.remove('hidden');
  $('edit-input').focus();
  api(photo.thumb ? 'personal' : 'explore', { view: 'tags' }).then(({ tags }) => {
    if (!state.edit || state.edit.photo !== photo) return; // jamais les mots-clés d'un espace dans l'autre
    editLibrary = tags.map(({ name }) => name);
    suggestTags();
  }, () => {});
  return true;
}

const EDIT_MODES = { // titre, et bouton qui valide
  text: ['Description', 'Enregistrer'],
  erase: ['Effacer la description ?', 'Effacer'],
  tags: ['Mots-clés', 'Ajouter'],
  remove: ['Retirer ce mot-clé de la photo ?', 'Retirer'],
  code: ['Code de modification', 'Valider'],
};

/* « text » et « tags » : saisie ; « erase » et « remove » : confirmation ; « code » : code de modification. Le texte tapé reste toujours. */
function editMode(mode, message = '', error = false) {
  state.edit.mode = mode;
  [$('edit-title').textContent, $('edit-save').textContent] = EDIT_MODES[mode];
  $('edit-cancel').textContent = mode === 'tags' ? 'Fermer' : 'Annuler';
  $('edit-input').maxLength = EDIT_MAX;
  $('edit-input').placeholder = mode === 'tags' ? 'Nouveau mot-clé (une virgule en sépare plusieurs)' : '';
  $('edit-input').setAttribute('aria-label', EDIT_MODES[mode][0]);
  $('edit-input').classList.toggle('hidden', mode !== 'text' && mode !== 'tags');
  $('edit-code').classList.toggle('hidden', mode !== 'code');
  renderEditTags();
  suggestTags();
  editMessage(message, error);
}

function editMessage(message, error = false) {
  $('edit-message').textContent = message;
  $('edit-message').classList.toggle('error', error);
}

function editButton(parent, text, action, note = '') {
  const button = infoLine(parent, 'button', text);
  button.type = 'button';
  if (note) infoLine(button, 'small', note);
  button.addEventListener('click', () => { if (!state.edit.busy) action(); });
}

function renderEditTags() {
  const { mode, photo } = state.edit;
  const edit = photo.synology && photo.synology.edit;
  $('edit-tags').innerHTML = '';
  if (mode !== 'tags' || !edit) return;
  for (const { name, file, synology } of edit.tags) {
    editButton($('edit-tags'), `${name} ✕`, () => {
      state.edit.tag = name;
      editMode('remove', `« ${name} »`);
      $('edit-save').focus();
    }, !synology ? 'fichier seulement' : !file && edit.writes_file ? 'Synology Photos seulement' : '');
  }
}

/* « Plage » est proposé dès « pl », pour ne pas créer « plages ». Les accents ne comptent pas ici. */
function suggestTags() {
  const box = $('edit-suggestions');
  box.innerHTML = '';
  if (!state.edit || state.edit.mode !== 'tags' || !editLibrary) return;
  const plain = (text) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const typed = $('edit-input').value.split(',');
  const wanted = plain(typed.pop().trim());
  if (!wanted) return;
  const edit = state.edit.photo.synology && state.edit.photo.synology.edit;
  const mine = ((edit && edit.tags) || []).filter(({ synology }) => synology).map(({ name }) => name);
  const found = editLibrary.filter((name) => plain(name).includes(wanted) && !mine.includes(name));
  found.sort((a, b) => plain(b).startsWith(wanted) - plain(a).startsWith(wanted));
  for (const name of found.slice(0, EDIT_SUGGESTIONS)) {
    editButton(box, name, () => { $('edit-input').value = [...typed, name].join(', '); submitEdit(); });
  }
}

function editInput() { return state.edit.mode === 'code' ? $('edit-code') : $('edit-input'); }

function closeEdit() {
  state.edit = null;
  $('edit-code').value = '';
  $('edit-input').blur();
  $('edit-code').blur();
  $('edit-panel').classList.add('hidden');
  editBusy(false);
}

function editBusy(busy) {
  if (state.edit) state.edit.busy = busy;
  $('edit-panel').classList.toggle('busy', busy);
}

function cancelEdit() {
  const { mode, base, busy, photo } = state.edit;
  if (busy) return;
  if (mode === base) { closeEdit(); if (base === 'tags' && viewerPhoto() === photo) showInfo(photo); return; }
  $('edit-code').value = '';
  editMode(base);
  $('edit-input').focus();
}

function submitEdit() {
  const { edit } = state;
  if (!edit || edit.busy) return;
  const text = $('edit-input').value.normalize('NFC').trim();
  if (edit.mode === 'code') unlockEdit(edit);
  else if (edit.mode === 'erase') sendEdit({ old: edit.old, new: '' });
  else if (edit.mode === 'remove') sendEdit({ add: [], remove: [edit.tag] });
  else if (edit.mode === 'tags') {
    const add = [...new Set(text.split(',').map((name) => name.trim().replace(/\s+/g, ' ')).filter(Boolean))];
    if (!add.length) { editMessage('Tapez un mot-clé, ou choisissez-en un pour le retirer.'); return; }
    if (add.some((name) => [...name].length > EDIT_TAG_MAX)) { editMessage(`Mot-clé trop long : ${EDIT_TAG_MAX} caractères au plus.`, true); return; }
    sendEdit({ add, remove: [] });
  } else submitText(edit, text);
}

function submitText(edit, text) {
  if (!text && !edit.visible) { closeEdit(); return; } // rien avant, rien après
  const known = edit.photo.synology && edit.photo.synology.edit;
  if (known && text === edit.old && (!known.writes_file || text === known.file_description)) { closeEdit(); toast('Aucun changement.'); return; }
  if (text) { sendEdit({ old: edit.old, new: text }); return; }
  editMode('erase', known && known.writes_file ? 'Elle sera effacée du fichier et de Synology Photos.' : 'Elle sera effacée de Synology Photos.');
  $('edit-save').focus();
}

async function unlockEdit(edit) {
  const code = $('edit-code').value.trim();
  $('edit-code').value = '';
  $('edit-save').focus(); // referme le clavier de la TV
  editBusy(true);
  editMessage('Vérification du code…');
  try {
    await editRequest('unlock', { code });
  } catch (err) {
    editBusy(false);
    editMessage(err.status ? err.message : 'Le NAS ne répond pas.', true);
    $('edit-code').focus();
    return;
  }
  editBusy(false);
  sendEdit(edit.body);
}

async function sendEdit(body) {
  const { edit } = state;
  const { photo } = edit;
  edit.before = ((photo.synology && photo.synology.edit && photo.synology.edit.tags) || []).map(({ name }) => name.toLowerCase());
  edit.body = body; // renvoyé seulement après la saisie du code, car rien n'a été fait avant
  $('edit-save').focus();
  editBusy(true);
  editMessage('Enregistrement…');
  let answer;
  try {
    answer = photo.thumb ? await editRequest('save', { id: photo.id, ...body }, EDIT_SAVE_SECONDS, 'personal')
      : await editRequest('save', { path: photo.path, ...(photo.item ? { item: photo.item } : {}), ...body }, EDIT_SAVE_SECONDS);
  } catch (err) {
    if (state.edit === edit) await editFailed(edit, err);
    return;
  }
  if (state.edit !== edit) return; // espace personnel fermé entre-temps
  await editDone(edit, answer);
}

/* Modification enregistrée : la description ferme l'écran, les mots-clés le laissent ouvert pour le suivant. */
async function editDone(edit, answer) {
  const { photo, body, base } = edit;
  if (answer.date) photo.date = answer.date;
  if (base === 'text') {
    const before = edit.visible; // ce que l'on voyait, même si seul le fichier l'avait
    if (before && before !== body.new && !/[\u0000-\u001f\u2028\u2029]/.test(before)) editUndo = { photo, text: before };
    closeEdit();
    toast(answer.message, 6);
  } else {
    const added = body.add.filter((name) => !edit.before.includes(name.toLowerCase()));
    if (added.length || body.remove.length) editUndo = { photo, add: body.remove, remove: added };
    if (body.add.length) $('edit-input').value = '';
    try { await readEdit(photo); } catch (err) { /* la liste se mettra à jour à la prochaine ouverture */ }
    if (state.edit !== edit) return;
    editBusy(false);
    editMode('tags', answer.message);
    $('edit-input').focus();
  }
  refreshInfo(photo, base === 'tags');
  if (answer.result === 'pending') checkEdit(photo);
}

/* Infos du fichier et de Synology Photos relues après une modification ; l'image, elle, n'a pas changé. */
async function refreshInfo(photo, keep = false) {
  if (!keep) photo.synology = null;
  photo.caption = null;
  if (synologyAbort && synologyAbort.photo === photo) { synologyAbort.abort(); synologyAbort = null; }
  try {
    if (photo.thumb) personalTexts(photo, keep && photo.synology ? photo.synology.edit : await readEdit(photo));
    else photo.info = await api('info', { path: photo.path });
  } catch (err) { /* l'ancien texte du fichier reste affiché */ }
  if (state.screen !== 'viewer' || viewerPhoto() !== photo) return;
  if (needsCaption(photo)) loadCaption(photo).then(() => { if (viewerPhoto() === photo) showCaption(photo); });
  showInfo(photo);
}

/* Les infos d'une photo personnelle sont venues avec la liste : seuls ses textes changent. */
function personalTexts(photo, edit) {
  if (!edit || !edit.allowed) return;
  const names = edit.tags.filter(({ synology }) => synology).map(({ name }) => name).join(', ');
  const details = photo.info.details.filter(({ label }) => label !== 'Description' && label !== 'Mots-clés');
  if (edit.description) details.push({ label: 'Description', value: edit.description.replace(/\s+/g, ' ').slice(0, 300) });
  if (names) details.push({ label: 'Mots-clés', value: names });
  photo.info = { ...photo.info, description: edit.description, details };
}

/* Ce que le NAS dit maintenant correspond-il à la demande ? */
function editReached(now, body) {
  if (body.new !== undefined) return now.description === body.new;
  const names = now.tags.filter(({ synology }) => synology).map(({ name }) => name.toLowerCase());
  return body.add.every((name) => names.includes(name.toLowerCase())) && !body.remove.some((name) => names.includes(name.toLowerCase()));
}

async function editFailed(edit, err) {
  const { photo, base, body } = edit;
  const { error, description } = err.data || {};
  const stay = (message) => {
    editBusy(false);
    editMode(base, message, true);
    $('edit-input').focus();
  };
  const leave = (message) => {
    closeEdit();
    toast(message, 10);
    refreshInfo(photo);
  };
  if (error === 'code_required') {
    editBusy(false);
    editMode('code', 'Il reste valable 30 minutes sur cet appareil.');
    $('edit-code').focus();
  } else if (error === 'conflict') {
    edit.old = edit.visible = description;
    stay(`La description vient d’être changée ailleurs : « ${description || 'aucun texte'} ». Enregistrer de nouveau la remplacera.`);
  } else if (['right_lost', 'not_editable', 'edit_disabled', 'suspended', 'no_edit_code', 'not_found', 'unknown_photo'].includes(error)) {
    leave(err.message);
  } else if (!err.status || !error || ['unsure', 'cache_full', 'partial', 'tag_not_added', 'slow'].includes(error)) {
    // Réponse perdue : peut-être enregistré. Relire, et ne jamais renvoyer de soi-même.
    editMessage('Pas de confirmation : vérification…');
    const same = body.new !== undefined && body.new === edit.old; // relire ne prouverait rien
    let now = null;
    try {
      now = await readEdit(photo) || { allowed: false, message: 'Cette photo n’est plus modifiable.' };
    } catch (failure) { /* NAS toujours injoignable */ }
    if (state.edit !== edit) return;
    if (now && !now.allowed) leave(now.message || 'Cette photo n’est plus modifiable.');
    else if (now && !same && editReached(now, body)) {
      await editDone(edit, photo.thumb ? { message: 'Enregistré dans Synology Photos. Le fichier n’a pas pu être contrôlé.' }
        : { result: 'pending', message: 'Enregistré dans Synology Photos, fichier en cours de mise à jour.' });
    } else if (now) {
      edit.old = now.description;
      stay(['partial', 'tag_not_added', 'cache_full', 'slow'].includes(error) ? err.message : 'Modification non confirmée. Attendez une minute, puis vérifiez les infos de la photo avant de recommencer.');
    } else stay('Le NAS ne répond pas : la modification a peut-être été faite. Vérifiez les infos de la photo avant de recommencer.');
  } else stay(err.message);
}

/* Fichier pas encore à jour : redemandé quelques fois, même si l'on est passé à une autre photo. */
async function checkEdit(photo) {
  for (const wait of EDIT_CHECKS_MS) {
    await new Promise((resolve) => { setTimeout(resolve, wait); });
    try {
      const { result } = await editRequest('check', { path: photo.path }, EDIT_SAVE_SECONDS);
      if (result === 'pending') continue;
      if (result === 'saved') toast('Le fichier de la photo est à jour.');
    } catch (err) {
      if (!err.data || err.data.error !== 'suspended') continue;
      toast(err.message, 10);
    }
    refreshInfo(photo, Boolean(state.edit)); // un écran de saisie ouvert garde ses infos
    return;
  }
}

function setupEdit() {
  $('edit-save').addEventListener('click', submitEdit);
  $('edit-cancel').addEventListener('click', cancelEdit);
  $('edit-input').addEventListener('input', suggestTags);
}

/* ▲ ▼ : champ, boutons, propositions, mots-clés ; ◀ ▶ dans une ligne. */
function moveEdit(code) {
  const rows = [[editInput()], ...['edit-buttons', 'edit-suggestions', 'edit-tags'].map((id) => [...$(id).children])]
    .filter((row) => row.length && !row[0].classList.contains('hidden'));
  const at = rows.findIndex((row) => row.includes(document.activeElement));
  if (at < 0) { rows[0][0].focus(); return; }
  const row = rows[at];
  const step = code === 37 || code === 38 ? -1 : 1;
  const next = code === 37 || code === 39 ? row[row.indexOf(document.activeElement) + step] : (rows[at + step] || [])[0];
  if (next) next.focus();
}

/* Tout ce qui n'est pas traité ici va dans le champ. */
function editKey(event, { isBack, isOk }) {
  const { keyCode: code, key } = event;
  if (event.isComposing || code === 229) return; // lettre en cours de composition
  const active = document.activeElement;
  const typing = active === editInput();
  if (state.edit.busy) { /* attendre la réponse du NAS */ }
  else if (isBack && !(typing && key === 'Backspace')) {
    if (keyboardOpen) $('edit-save').focus(); // le premier Retour ferme le clavier, le second annule
    else if (key !== 'Backspace' && Date.now() - keyboardClosedAt > 400) cancelEdit();
  } else if (isOk) {
    if (event.repeat) { /* OK encore appuyé depuis la fenêtre d'infos */ }
    else if (active.tagName === 'BUTTON') active.click();
    else submitEdit();
  } else if (code === 38 || code === 40 || (!typing && (code === 37 || code === 39))) moveEdit(code);
  else if (!typing && !active.closest('#edit-box')) editInput().focus();
  else if (code < 403 || code > 406) return; // les touches de couleur n'ont pas d'effet ici
  event.preventDefault();
}

function neighbourIndex(delta) {
  // La photo affichée peut avoir disparu entre-temps : partir de sa place, pas de son rang.
  const supported = supportedIndexes();
  const next = delta > 0 ? supported.find((i) => i > state.viewerIndex) : supported.reverse().find((i) => i < state.viewerIndex);
  return next === undefined ? null : next;
}

async function moveViewer(delta, fade = false) {
  if (state.moving) return;
  let next = neighbourIndex(delta);
  if (next === null && delta > 0 && viewerHasMore()) {
    // Fin de la page chargée, mais pas du dossier : charger la suite.
    const from = state.viewerIndex;
    const token = state.folderToken;
    const tree = state.tree;
    state.moving = true;
    while (next === null && viewerHasMore() && await viewerLoadMore()) next = neighbourIndex(delta);
    state.moving = false;
    if (state.screen !== 'viewer' || state.viewerIndex !== from || state.folderToken !== token || state.tree !== tree) return;
    if (next === null && viewerHasMore()) { stopSlideshow(); return; } // échec déjà signalé
  }
  if (next === null && delta > 0 && state.slideshow) {
    if (fade) waitRestart(); // arrivé seul à la fin
    else await restartSlideshow();
    return;
  }
  if (next === null) {
    toast(delta > 0 ? 'Dernière photo du dossier.' : 'Première photo du dossier.');
    stopSlideshow();
    return;
  }
  state.viewerIndex = next;
  await renderViewer(fade);
}

/* Depuis la grille : ce dossier, ou aussi ses sous-dossiers si on le souhaite. */
function chooseSlideshow() {
  const { totalSupported, totalFolders, explore } = state;
  if (explore && explore.view !== 'folder') {
    if (explore.view === 'year') startYearSlideshow(explore.year);
    else if (explore.view !== 'years' && !GROUPS[explore.view]) startFolderSlideshow();
    return;
  }
  if (totalFolders === 0) startFolderSlideshow();
  else if (totalSupported === 0) startTreeSlideshow();
  else {
    openMenu('Diaporama', [
      explore ? 'Ce dossier seulement' : `Ce dossier seulement (${totalSupported} photo${totalSupported > 1 ? 's' : ''})`,
      'Ce dossier et tous ses sous-dossiers',
    ], -1, (index) => (index === 0 ? startFolderSlideshow() : startTreeSlideshow()));
  }
}

/* Photo de la grille qui a le focus : le diaporama commence par elle. */
function focusedPhoto() {
  const tile = state.headerIndex < 0 ? state.tiles[state.focusIndex] : null;
  const photo = tile && tile.dataset.type === 'photo' ? state.photos[Number(tile.dataset.index)] : null;
  return photo && photo.supported ? photo : null;
}

async function startFolderSlideshow() {
  if (state.moving) return;
  state.tree = null;
  const focused = focusedPhoto();
  const token = state.folderToken;
  // Dossiers affichés avant les photos : charger jusqu'à la première photo.
  state.moving = true;
  while (state.totalSupported > 0 && supportedIndexes().length === 0 && await loadMore());
  state.moving = false;
  if (state.screen !== 'gallery' || state.folderToken !== token) return;
  const first = supportedIndexes()[0];
  if (first === undefined) {
    if (!state.totalSupported) toast('Aucune photo à afficher dans ce dossier.');
    return; // sinon, échec de chargement déjà signalé
  }
  openViewer(focused ? state.photos.indexOf(focused) : first);
  startSlideshow();
}

function startTreeSlideshow() {
  if (state.personal) { startPersonalTree(); return undefined; }
  const focused = focusedPhoto();
  const { path } = state;
  const { sort, order } = SORTS[state.sortIndex];
  const first = {};
  return openTree((next) => api('slides', { path, sort, order, limit: PAGE_SIZE, ...next }), focused ? { start: focused.path } : first, first,
    'Aucune photo à afficher dans ce dossier ni ses sous-dossiers.');
}

function startYearSlideshow(year) {
  return openTree((offset) => (state.personal ? personalPhotos({ year }, offset, PAGE_SIZE) : api('explore', { view: 'photos', year, offset, limit: PAGE_SIZE })), 0, 0, 'Aucune photo à afficher pour cette année.');
}

/* Diaporama chargé au fur et à mesure par load(next), à partir de la position next ; « first » est celle du début. */
async function openTree(load, next, first, emptyMessage) {
  const tree = { load, next, first, whole: next === first, photos: [], dropped: 0, promise: null, restart: null };
  const token = state.folderToken;
  state.tree = tree;
  toast('Recherche des photos…');
  const found = await loadTree(tree);
  if (state.tree !== tree) return;
  if (!found || state.screen !== 'gallery' || state.folderToken !== token) {
    state.tree = null;
    if (!found && tree.next === null) toast(emptyMessage);
    return;
  }
  openViewer(0);
  startSlideshow();
}

/* Un lieu, un mot-clé, une personne ou un texte peut donner des milliers de photos : le diaporama continue à partir
   des photos déjà chargées, sans ajouter les suivantes à la grille, et oublie les plus anciennes. */
function detachSlideshow() {
  const { explore } = state;
  if (state.tree || !explore || !(state.personal || (ONE_OF[explore.view] || explore.view === 'search'))) return;
  state.tree = { load: (offset) => explorePage(explore, offset, PAGE_SIZE), next: explore.next, first: 0, whole: true,
    photos: state.photos.slice(), dropped: 0, promise: null, restart: null };
}

function startSlideshow() {
  detachSlideshow();
  state.slideshow = true;
  slideTextSeq = null;
  wakeTexts();
  if (viewerPhoto()) renderInfo(viewerPhoto());
  scheduleSlideshow();
  toast(`Diaporama — OK : pause, ▼ : durée (${state.slideSeconds} s)${music.url ? ', rouge : musique' : ''}, Retour : arrêter`);
  updateMusic();
  watchSaver();
}

function loadSlideSeconds() {
  let saved = null;
  try { saved = Number(localStorage.getItem('photos-tv-slide-seconds')); } catch (err) { /* stockage indisponible */ }
  if (SLIDE_SECONDS.includes(saved)) state.slideSeconds = saved;
  $('viewer-time').textContent = `${state.slideSeconds} s`;
}

/* Passe à la durée suivante ; la photo affichée repart pour cette durée. */
function changeSlideSeconds() {
  state.slideSeconds = SLIDE_SECONDS[(SLIDE_SECONDS.indexOf(state.slideSeconds) + 1) % SLIDE_SECONDS.length];
  try { localStorage.setItem('photos-tv-slide-seconds', String(state.slideSeconds)); } catch (err) { /* choix gardé jusqu'à la fermeture */ }
  $('viewer-time').textContent = `${state.slideSeconds} s`;
  toast(`Diaporama : ${state.slideSeconds} secondes par photo`
    + (state.ending ? `. Il recommence dans ${RESTART_SECONDS} secondes.` : ''), state.ending ? RESTART_SECONDS : undefined);
  if (!state.advancing && !state.ending) scheduleSlideshow(); // sinon relancé dès que la photo suivante est affichée
}

function scheduleSlideshow() {
  clearEnding();
  clearTimeout(state.slideshowTimer);
  if (!state.slideshow) return;
  state.slideshowTimer = setTimeout(async () => {
    const timer = state.slideshowTimer;
    state.advancing = true;
    await moveViewer(1, true);
    state.advancing = false;
    if (timer === state.slideshowTimer) scheduleSlideshow(); // sinon déjà relancé par une touche
  }, state.slideSeconds * 1000);
}

/* ---- Fin du diaporama ---- */

/* Dernière photo, sa durée terminée : encore 10 secondes, puis retour au début. Toute action fait repartir ces 10 secondes. */
function waitRestart() {
  if (onlyPhoto()) { loopedAlone(); return; } // rien à recommencer : elle reste affichée
  clearTimeout(state.slideshowTimer);
  state.ending = true;
  toast(`Fin du diaporama. Il recommence dans ${RESTART_SECONDS} secondes.`, RESTART_SECONDS);
  state.slideshowTimer = setTimeout(async () => {
    if (document.hidden) { waitRestart(); return; } // application en arrière-plan : ne rien demander au NAS
    const timer = state.slideshowTimer;
    clearEnding();
    loopedAlone();
    state.advancing = true;
    await restartSlideshow(true);
    state.advancing = false;
    if (timer === state.slideshowTimer) scheduleSlideshow(); // sinon déjà relancé par une touche
  }, RESTART_SECONDS * 1000);
}

function clearEnding() {
  if (!state.ending) return;
  state.ending = false;
  hideToast();
}

/* Espace personnel : un diaporama qui tourne seul ne repousse plus la fermeture, jusqu'à la prochaine action. */
function loopedAlone() {
  if (state.personal) state.personal.looped = true;
}

/* Les premières photos sont-elles encore en mémoire ? */
function startKept() { return !state.tree || (state.tree.whole && state.tree.dropped === 0); }
function onlyPhoto() { return startKept() && !viewerHasMore() && supportedIndexes().length === 1; }

/* Revient à la première photo du dossier ou de la liste, même si le diaporama a commencé plus loin. */
async function restartSlideshow(fade = false) {
  if (state.moving || onlyPhoto()) return;
  const { tree } = state;
  if (!startKept()) {
    // La photo affichée reste en place tant que les premières ne sont pas arrivées.
    const again = { ...tree, next: tree.first, whole: true, photos: [], dropped: 0, promise: null, restart: null };
    const ready = () => again.photos.some((photo) => photo.supported);
    tree.restart = again;
    state.moving = true;
    while (!ready() && await loadTree(again));
    state.moving = false;
    tree.restart = null;
    if (state.tree !== tree || state.screen !== 'viewer' || !state.slideshow) return; // quitté ou mis en pause
    if (!ready()) {
      if (again.next === null) toast('Aucune photo à afficher.'); // sinon, échec déjà signalé
      stopSlideshow();
      return;
    }
    state.tree = again;
  } else {
    // Rien à recharger : vérifier que le NAS répond, pour ne pas tourner sans fin sur des photos en erreur.
    state.moving = true;
    const failure = await api('status').then(() => '', (err) => (err.status ? err.message : 'NAS injoignable.'));
    state.moving = false;
    if (state.tree !== tree || state.screen !== 'viewer' || !state.slideshow) return;
    if (failure) { toast(failure); stopSlideshow(); return; }
  }
  state.viewerIndex = supportedIndexes()[0];
  await renderViewer(fade);
}

/* Dernière action réelle : Chromium signale aussi un mouvement quand l'écran change sous un pointeur immobile. */
let lastAction = null;
let pointerAt = '';
function setupActions() {
  const acted = (event) => {
    if (event.type === 'mousemove') {
      const at = `${event.screenX},${event.screenY}`;
      if (at === pointerAt) return;
      pointerAt = at;
    }
    lastAction = event;
    if (state.ending) waitRestart();
  };
  for (const type of ['keydown', 'mousemove', 'mousedown', 'click', 'wheel']) {
    document.addEventListener(type, acted, { capture: true, passive: true });
  }
}

function stopSlideshow() {
  clearEnding();
  state.slideshow = false;
  clearTimeout(state.slideshowTimer);
  updateMusic();
  hideSlideText();
  wakeTexts();
  if (viewerPhoto()) renderInfo(viewerPhoto());
}

/* ---- Musique du diaporama ---- */

/* Webradio lue par la TV, jamais par le NAS. Un seul élément audio, réutilisé. */
const music = {
  url: '',        // adresse donnée par le NAS, vide si la musique est désactivée
  on: true,       // choix gardé sur la TV
  wanted: false,  // la musique doit jouer maintenant
  failures: 0,    // échecs depuis la dernière lecture réussie
  timer: null,    // surveillance du flux, ou nouvel essai
  fade: null,
  audio: new Audio(),
};
const MUSIC_RETRY_SECONDS = [10, 30, 60];
const MUSIC_CHECK_SECONDS = 15;

function setupMusic() {
  try { music.on = localStorage.getItem('photos-tv-music') !== 'off'; } catch (err) { /* stockage indisponible */ }
  $('viewer-music').classList.toggle('off', !music.on);
  $('viewer-music').addEventListener('click', toggleMusic);
  music.audio.addEventListener('playing', () => { if (music.wanted) fadeMusic(1); });
  music.audio.addEventListener('ended', musicFailed); // une radio ne se termine pas : connexion coupée
  music.audio.addEventListener('error', musicFailed);
  document.addEventListener('visibilitychange', updateMusic);
}

function setMusicUrl(url) {
  music.url = url || '';
  $('viewer-music').classList.toggle('hidden', !music.url);
}

function toggleMusic() {
  if (!state.slideshow || !music.url) return;
  music.on = !music.on;
  music.failures = 0;
  try { localStorage.setItem('photos-tv-music', music.on ? 'on' : 'off'); } catch (err) { /* choix gardé jusqu'à la fermeture */ }
  $('viewer-music').classList.toggle('off', !music.on);
  toast(music.on ? 'Musique remise.' : 'Musique coupée.');
  updateMusic();
}

/* La musique suit le diaporama : à appeler quand l'un de ces états change. */
function updateMusic() {
  const wanted = state.slideshow && music.on && music.url !== '' && !document.hidden;
  if (document.hidden) cutMusic(); // même pendant le fondu de fin
  if (wanted === music.wanted) return;
  music.wanted = wanted;
  clearTimeout(music.timer);
  if (wanted) playMusic();
  else if (!document.hidden) fadeMusic(0, cutMusic);
}

function playMusic() {
  const { audio } = music;
  clearInterval(music.fade);
  if (audio.paused || audio.error) {
    audio.volume = 0;
    audio.src = music.url;
    // Les pannes arrivent par « error » ; ici, seulement un refus de lire du son.
    audio.play().catch((err) => { if (err.name === 'NotAllowedError') musicFailed(); });
  } else {
    fadeMusic(1); // reprise pendant le fondu de fin
  }
  watchMusic();
}

/* Un flux figé ne signale pas toujours d'erreur : vérifier que la lecture avance. */
function watchMusic() {
  const before = music.audio.currentTime;
  clearTimeout(music.timer);
  music.timer = setTimeout(() => {
    if (music.audio.currentTime === before) { musicFailed(); return; }
    music.failures = 0;
    watchMusic();
  }, MUSIC_CHECK_SECONDS * 1000);
}

function musicFailed() {
  if (!music.wanted || !music.audio.hasAttribute('src')) return;
  cutMusic();
  if (music.failures === 0) toast('Musique indisponible, le diaporama continue.');
  const delay = MUSIC_RETRY_SECONDS[Math.min(music.failures, MUSIC_RETRY_SECONDS.length - 1)];
  music.failures++;
  clearTimeout(music.timer);
  music.timer = setTimeout(playMusic, delay * 1000);
}

/* Retirer l'adresse ferme la connexion ; pause() seul continuerait à télécharger. */
function cutMusic() {
  clearInterval(music.fade);
  music.audio.pause();
  music.audio.removeAttribute('src');
  music.audio.load();
}

/* Fondu d'une seconde ; done est appelé même si la TV ignore le volume. */
function fadeMusic(target, done = () => {}) {
  const from = music.audio.volume;
  let step = 0;
  clearInterval(music.fade);
  music.fade = setInterval(() => {
    step++;
    music.audio.volume = Math.min(1, Math.max(0, from + (target - from) * step / 20));
    if (step === 20) { clearInterval(music.fade); done(); }
  }, 50);
}

/* ---- Économiseur d'écran de la TV ---- */

/* Service non officiel de webOS, utilisé aussi par Kodi : avant de lancer l'économiseur,
   la TV interroge les applications inscrites, qui peuvent refuser (ack : false).
   Il faut le laisser démarrer dès que l'image ne change plus, pour ne pas marquer un écran OLED. */
const SAVER_SERVICE = 'luna://com.webos.service.tvpower/power/';
const SAVER_PHOTO_SECONDS = 60;   // sans nouvelle photo, l'économiseur est autorisé
const SAVER_REMOTE_HOURS = 4;     // de même sans télécommande : diaporama oublié
const saver = {
  client: `photos-tv-${Date.now()}`, // la TV refuse un nom déjà inscrit, même par une page fermée
  asked: false,       // une seule inscription par page, gardée jusqu'à sa fermeture
  subscription: null, // garder ces deux objets : la TV oublie l'appel s'ils sont détruits
  reply: null,
  lastRequest: null,
  warned: false,
  photoPath: null,
  photoAt: -Infinity, // dernière photo différente réellement affichée
  remoteAt: 0,        // dernière action à la télécommande
};

function setupSaver() {
  const active = (event) => { if (event === lastAction) saver.remoteAt = performance.now(); };
  for (const type of ['keydown', 'mousemove', 'mousedown', 'wheel']) {
    document.addEventListener(type, active, { capture: true, passive: true });
  }
}

function photoShown(photo) {
  if (!photo || photo.path === saver.photoPath) return;
  saver.photoPath = photo.path;
  saver.photoAt = performance.now();
}

function saverBlocked() {
  const now = performance.now();
  return state.slideshow && state.screen === 'viewer' && !state.infoOpen && !document.hidden
    && now - saver.photoAt < SAVER_PHOTO_SECONDS * 1000
    && now - saver.remoteAt < SAVER_REMOTE_HOURS * 3600 * 1000;
}

function watchSaver() {
  if (saver.asked) return;
  saver.asked = true;
  saver.subscription = callSaver('registerScreenSaverRequest', { subscribe: true }, answerSaver);
}

function answerSaver(request) {
  const { timestamp, state: step } = request;
  if (timestamp === undefined || timestamp === saver.lastRequest) return;
  if (step !== undefined && step !== 'Active') return; // absent sur certaines versions de webOS
  saver.lastRequest = timestamp;
  saver.reply = callSaver('responseScreenSaverRequest', { ack: !saverBlocked(), timestamp }, () => {});
}

function callSaver(method, params, onAnswer) {
  const Bridge = window.WebOSServiceBridge || window.PalmServiceBridge;
  if (!Bridge) { saverRefused('service absent'); return null; }
  try {
    const bridge = new Bridge();
    bridge.onservicecallback = (text) => {
      let answer = null;
      try { answer = JSON.parse(text); } catch (err) { /* illisible : ne rien bloquer */ }
      if (!answer) return;
      if (answer.returnValue === false) saverRefused(`code ${answer.errorCode}`);
      else onAnswer(answer);
    };
    bridge.call(SAVER_SERVICE + method, JSON.stringify({ clientName: saver.client, ...params }));
    return bridge;
  } catch (err) {
    saverRefused('appel impossible');
    return null;
  }
}

/* Sur la TV seulement, et après les consignes affichées au départ du diaporama. */
function saverRefused(reason) {
  if (saver.warned || !/web0s/i.test(navigator.userAgent)) return;
  saver.warned = true;
  setTimeout(() => toast(`La TV ne permet pas de bloquer l’économiseur d’écran (${reason}).`), 6000);
}

function toggleSlideshow() {
  if (state.slideshow) { stopSlideshow(); toast('Diaporama en pause.'); }
  else startSlideshow();
}

function stepViewer(delta) {
  clearEnding();
  moveViewer(delta);
  scheduleSlideshow(); // la durée repart de zéro
}

function closeViewer() {
  const photo = viewerPhoto();
  clearTimeout(viewerTimer);
  viewerSeq++; // annule un fondu en attente
  stopSlideshow();
  music.failures = 0; // le prochain diaporama signalera de nouveau une panne
  clearTimeout(textTimer);
  setInfoOpen(false);
  state.tree = null;
  for (const img of document.querySelectorAll('.viewer-img')) img.removeAttribute('src');
  showScreen('gallery');
  // Photo d'un sous-dossier : retour à la tuile d'où le diaporama est parti.
  const idx = photo ? state.tiles.findIndex((t) => t.dataset.path === photo.path) : -1;
  setFocus(idx >= 0 ? idx : state.focusIndex);
}

/* Magic Remote : boutons affichés quand le pointeur bouge, clic photo = OK. */
let pointerTimer = null;
function setupViewerPointer() {
  const viewer = $('viewer-screen');
  viewer.addEventListener('mousemove', () => {
    viewer.classList.add('pointer');
    wakeTexts();
    clearTimeout(pointerTimer);
    pointerTimer = setTimeout(() => viewer.classList.remove('pointer'), 3000);
  });
  for (const img of document.querySelectorAll('.viewer-img')) {
    img.addEventListener('click', toggleSlideshow);
    img.addEventListener('load', () => { if (img === shownImage()) { photoShown(viewerPhoto()); showSlideText(); preloadNeighbours(); } });
    img.addEventListener('error', async () => {
      const photo = viewerPhoto();
      if (img !== shownImage() || !photo || !img.src.endsWith(photoUrl(photo))) return; // déjà passé à une autre
      const reason = await imageFailure(photoUrl(photo), photo);
      if (state.screen === 'viewer' && viewerPhoto() === photo) $('viewer-error').textContent = reason;
    });
  }
  $('viewer-prev').addEventListener('click', () => stepViewer(-1));
  $('viewer-next').addEventListener('click', () => stepViewer(1));
  $('viewer-info').addEventListener('click', () => setInfoOpen(!state.infoOpen));
  $('viewer-time').addEventListener('click', changeSlideSeconds);
  $('info-list').addEventListener('scroll', showInfoMore, { passive: true });
  $('viewer-close').addEventListener('click', closeViewer);
}

/* ---------------- Télécommande / clavier ---------------- */

/* Le lanceur désactive le Retour automatique de webOS : rendre la main au système. */
function exitApp() {
  const system = window.webOSSystem || window.PalmSystem;
  if (system && system.platformBack) system.platformBack();
}

document.addEventListener('keydown', (event) => {
  const code = event.keyCode;
  const key = event.key;
  const isBack = code === 461 || key === 'Escape' || key === 'Backspace' || key === 'GoBack';
  const isOk = code === 13 || key === 'Enter';
  const isGreen = code === 404 || key === 'p' || key === 'P';
  const isYellow = code === 405 || key === 't' || key === 'T';
  const isRed = code === 403 || key === 'm' || key === 'M';
  const isBlue = code === 406 || key === 'i' || key === 'I';

  if (state.screen === 'pin') {
    if (/^[0-9]$/.test(key)) { state.pinFocus = PIN_KEYS.length - 1; pressPinKey(key); } // focus sur OK
    else if (code === 37) { state.pinFocus = Math.max(0, state.pinFocus - 1); renderPin(); }
    else if (code === 39) { state.pinFocus = Math.min(PIN_KEYS.length - 1, state.pinFocus + 1); renderPin(); }
    else if (code === 38) { state.pinFocus = Math.max(0, state.pinFocus - 3); renderPin(); }
    else if (code === 40) { state.pinFocus = Math.min(PIN_KEYS.length - 1, state.pinFocus + 3); renderPin(); }
    else if (isOk) { pressPinKey(PIN_KEYS[state.pinFocus]); }
    else if (isBack && !state.pin) { if (key !== 'Backspace') exitApp(); }
    else if (isBack) { state.pin = state.pin.slice(0, -1); renderPin(); }
    event.preventDefault();
    return;
  }

  if (state.menu) {
    const { index, count, columns } = state.menu;
    if (code === 38) { if (index >= columns) moveMenu(index - columns); }
    else if (code === 40) { if (index < count - 1) moveMenu(index + columns); }
    else if (code === 37 && columns > 1) moveMenu(index - 1);
    else if (code === 39 && columns > 1) moveMenu(index + 1);
    else if (isOk) chooseMenu(state.menu.index);
    else if (isBack || isYellow || isBlue) closeMenu();
    event.preventDefault();
    return;
  }

  if (state.edit) { editKey(event, { isBack, isOk }); return; }
  if (state.screen === 'search') { searchKey(event, { isBack, isOk }); return; }
  if (state.screen === 'personal') { personalKey(event, { isBack, isOk }); return; }

  if (state.screen === 'gallery') {
    const inHeader = state.headerIndex >= 0;
    if (isYellow) { if (state.explore) openLetterMenu(); else openSortMenu(); }
    else if (isBlue) openExploreMenu();
    else if (inHeader && isOk) headerItems()[state.headerIndex].click();
    else if (inHeader && code === 40) setFocus(state.focusIndex);
    else if (inHeader && code === 37) setHeaderFocus(Math.max(0, state.headerIndex - 1));
    else if (inHeader && code === 39) setHeaderFocus(Math.min(headerItems().length - 1, state.headerIndex + 1));
    else if (inHeader && code === 38) { /* déjà en haut */ }
    else if (code === 38 && state.focusIndex < COLUMNS) focusHeaderAbove();
    else if (code === 37) moveFocus(-1);
    else if (code === 39) moveFocus(1);
    else if (code === 38) moveFocus(-COLUMNS);
    else if (code === 40) moveFocus(COLUMNS);
    else if (isOk) activateFocused();
    else if (isGreen) chooseSlideshow();
    else if (isBack) {
      if (cancelExplore()) { /* l'écran affiché reste */ }
      else if (state.explore) exploreBack();
      else if (state.parent !== null) openFolder(state.parent, state.path);
      else exitApp();
    } else return;
    event.preventDefault();
    return;
  }

  if (state.screen === 'viewer') {
    wakeTexts();
    if (isBack && cancelExplore()) { event.preventDefault(); return; } // mot-clé en cours d'ouverture
    const onTag = state.infoOpen && tagCursor.inside;
    if (onTag && (code === 37 || code === 39)) sideTag(code - 38);
    else if (onTag && isOk) infoTags()[tagCursor.index].click();
    else if (state.infoOpen && code === 38) moveInfo(-1);
    else if (state.infoOpen && code === 40) { if (!moveInfo(1)) setInfoOpen(false); }
    else if (code === 37) stepViewer(-1);
    else if (code === 39) stepViewer(1);
    else if (code === 38) setInfoOpen(true);
    else if (code === 40 && state.slideshow) changeSlideSeconds();
    else if (isBlue) setInfoOpen(!state.infoOpen);
    else if (isRed) toggleMusic();
    else if (isOk || isGreen) toggleSlideshow();
    else if (isBack && state.infoOpen) setInfoOpen(false);
    else if (isBack) closeViewer();
    else return;
    event.preventDefault();
  }
});

/* ---------------- Démarrage ---------------- */

(async function init() {
  setupActions(); // avant les autres, qui utilisent lastAction
  buildPinPad();
  setupViewerPointer();
  setupGridScroll();
  setupHeader();
  setupSearch();
  setupEdit();
  setupPersonal();
  setupMap();
  loadSlideSeconds();
  setupMusic();
  setupSaver();
  renderPin();
  try {
    const status = await api('status');
    if (status.authenticated) {
      forgetPersonal();
      await openFolder('');
      return;
    }
  } catch (err) {
    $('pin-error').textContent = err.message || 'Serveur injoignable.';
  }
  showScreen('pin');
  renderPin();
})();
