const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
let apps = [], pins = { start: [], taskbar: [] }, sel = 0, shownList = [];

// Our own apps get the DanteVera glyphs when their icon file is missing.
const GLYPH = { 'dantevera-vera.desktop': 'vera', 'firefox-esr.desktop': 'browser', 'thunar.desktop': 'files', 'dantevera-glove-studio.desktop': 'glove',
  'dantevera-flash-station.desktop': 'flash', 'dantevera-games.desktop': 'games', 'dantevera-terminal.desktop': 'terminal', 'dantevera-setup.desktop': 'settings', 'dantevera-settings.desktop': 'settings',
  'dantevera-get-apps.desktop': 'update', 'timeshift-gtk.desktop': 'snapshot', 'org.kde.kdeconnect.app.desktop': 'phone' };

function icon(a, size) {
  if (a.icon) return el('img', { src: a.icon, alt: '', decoding: 'async' });
  if (GLYPH[a.id]) return dvIcon(GLYPH[a.id], size);
  return el('span', { class: 'letter-ic' }, (a.name[0] || '?').toUpperCase());
}

function score(a, q) {
  const n = a.name.toLowerCase();
  if (n.startsWith(q)) return 0;
  if (n.split(/[\s-]+/).some((w) => w.startsWith(q))) return 1;
  if (n.includes(q)) return 2;
  const text = (a.generic + ' ' + a.keywords + ' ' + a.comment + ' ' + a.id).toLowerCase();
  if (text.includes(q)) return 3;
  // Everyday words for apps that describe themselves differently ("camera" finds guvcview's "UVC viewer")
  if ((SYNONYMS[q] || []).some((w) => n.includes(w) || text.includes(w))) return 3;
  return -1;
}
const SYNONYMS = {
  camera: ['webcam', 'uvc', 'snapshot', 'photo booth'], webcam: ['camera', 'uvc', 'snapshot'],
  calculator: ['calc'], notes: ['text editor', 'mousepad'], notepad: ['text editor', 'mousepad'],
  explorer: ['file manager', 'thunar', 'files'], 'task manager': ['system monitor', 'taskman'],
  paint: ['image editor', 'gimp', 'drawing'], 'control panel': ['settings'], store: ['get apps', 'software'],
  pdf: ['document viewer', 'evince'], music: ['audio', 'spotify'], video: ['mpv', 'media player'],
  zip: ['archive', 'file roller'], 'snipping tool': ['screenshot'], screenshot: ['capture'],
};

function renderList() {
  const q = $('q').value.trim().toLowerCase();
  const list = $('list');
  list.innerHTML = '';
  $('list-head').textContent = q ? 'Best match' : 'All apps';
  if (q) {
    shownList = apps.map((a) => [score(a, q), a]).filter(([s]) => s >= 0).sort((x, y) => x[0] - y[0] || x[1].name.localeCompare(y[1].name)).map(([, a]) => a);
  } else {  // A to Z, so the letter headings each appear once
    shownList = [...apps].sort((x, y) => x.name.localeCompare(y.name, undefined, { sensitivity: 'base' }));
  }
  sel = Math.min(sel, Math.max(0, shownList.length - 1));
  if (q) settingsHits(q, list);
  if (!shownList.length) { list.append(el('div', { class: 'empty' }, 'No app matches “' + $('q').value + '”.')); webRow(list); askVeraRow(list); return; }
  let letter = null;
  shownList.forEach((a, i) => {
    const L = /[a-z]/i.test(a.name[0]) ? a.name[0].toUpperCase() : '#';
    if (!q && L !== letter) { letter = L; list.append(el('div', { class: 'lbl letter' }, L)); }
    list.append(el('button', {
      type: 'button', class: 'entry' + (q && i === sel ? ' sel' : ''), role: 'option', 'data-i': i,
      onclick: () => launch(a), oncontextmenu: (e) => menu(e, a),
    }, el('span', { class: 'ic' }, icon(a, 15)), el('span', { class: 'nm' }, a.name, q && a.comment ? el('span', { class: 'sub' }, a.comment) : null)));
  });
  if (q) { webRow(list); askVeraRow(list); }
}

// Search the web (Google), like the Windows search box
function webRow(list) {
  const q = $('q').value.trim();
  list.append(el('button', { type: 'button', class: 'entry web' + (shownList.length ? '' : ' sel'), onclick: () => web(q) },
    el('span', { class: 'ic' }, dvIcon('browser', 15)), el('span', { class: 'nm' }, 'Search Google', el('span', { class: 'sub' }, '“' + q + '”'))));
}
async function web(q) { await call('web', { q }); close(); }

// Last row of a search: hand the words to Vera instead
function askVeraRow(list) {
  const q = $('q').value.trim();
  list.append(el('button', { type: 'button', class: 'entry ask-vera', onclick: async () => { await call('ask_vera', { q }); close(); } },
    el('span', { class: 'ic' }, dvIcon('vera', 15)), el('span', { class: 'nm' }, 'Ask Vera', el('span', { class: 'sub' }, '“' + q + '”'))));
}

// Settings pages that match, shown under the apps (newest query wins)
let settingsQ = '', firstSetting = null;
async function settingsHits(q, list) {
  settingsQ = q; firstSetting = null;
  const hits = await call('settings', { q });
  if (settingsQ !== q || !hits.length) return;
  firstSetting = hits[0];
  const empty = list.querySelector('.empty');
  if (empty) { empty.remove(); $('list-head').textContent = 'Best match'; }
  const box = el('div', { class: 'set-hits' }, el('div', { class: 'lbl letter' }, 'Settings'),
    hits.map((h) => el('button', { type: 'button', class: 'entry', onclick: async () => { await call('open_settings', { page: h.page }); close(); } },
      el('span', { class: 'ic' }, dvIcon(h.icon, 15)), el('span', { class: 'nm' }, h.name, el('span', { class: 'sub' }, h.desc)))));
  const av = list.querySelector('.web') || list.querySelector('.ask-vera');
  if (av) list.insertBefore(box, av); else list.append(box);
}

function renderTiles() {
  const t = $('tiles');
  t.innerHTML = '';
  const byId = Object.fromEntries(apps.map((a) => [a.id, a]));
  pins.start.filter((id) => byId[id]).forEach((id, i) => {
    const a = byId[id];
    t.append(el('button', { type: 'button', class: 'tile' + (i === 0 ? ' wide' : ''), title: a.comment || a.name, onclick: () => launch(a), oncontextmenu: (e) => menu(e, a) },
      icon(a, 24), el('span', { class: 'lbl' }, a.name.replace(/ ESR$/, ''))));
  });
}

async function launch(a) {
  try { await call('launch', { id: a.id }); close(); } catch (e) { toast(e.message); }
}

function close() { hideMenus(); window.close(); }

function hideMenus() { $('powermenu').hidden = true; $('ctx').hidden = true; }

function menu(e, a) {
  e.preventDefault();
  hideMenus();
  const c = $('ctx');
  const pinned = (w) => pins[w].includes(a.id);
  const item = (label, f) => el('button', { type: 'button', onclick: async () => { hideMenus(); await f(); } }, label);
  c.innerHTML = '';
  c.append(
    item('Open', () => launch(a)),
    item(pinned('start') ? 'Unpin from Start' : 'Pin to Start', async () => { pins = await call('pin', { id: a.id, where: 'start', on: !pinned('start') }); renderTiles(); }),
    item(pinned('taskbar') ? 'Unpin from taskbar' : 'Pin to taskbar', async () => { pins = await call('pin', { id: a.id, where: 'taskbar', on: !pinned('taskbar') }); toast(pinned('taskbar') ? 'Pinned to the taskbar' : 'Removed from the taskbar'); }),
    item('Add to desktop', async () => { await call('add_desktop', { id: a.id }); toast('Shortcut added to the desktop'); }),
  );
  if (pinned('start') && pins.start.indexOf(a.id) > 0) c.append(item('Move to the front', async () => { pins = await call('move_pin', { id: a.id, to: 0 }); renderTiles(); }));
  c.hidden = false;
  const box = $('start').getBoundingClientRect();
  c.style.left = Math.min(e.clientX - box.left, box.width - 200) + 'px';
  c.style.top = Math.min(e.clientY - box.top, box.height - c.offsetHeight - 6) + 'px';
}

let appsStamp = null, typing = null;
async function load() {
  const [got, p] = await Promise.all([call('apps', { have: appsStamp }), call('pins')]);
  const changed = !got.same || JSON.stringify(p) !== JSON.stringify(pins);
  if (!got.same) { apps = got.apps; appsStamp = got.stamp; }
  pins = p;
  if (!changed) return;            // nothing new: leave what's on screen (and what you're typing) alone
  renderList();
  renderTiles();
}

function opened() {
  $('q').value = '';
  sel = 0;
  hideMenus();
  $('list').scrollTop = 0;
  const s = $('start');
  s.classList.remove('opening'); void s.offsetWidth; s.classList.add('opening');
  $('q').focus();
  load();  // picks up apps installed since last time (cached on the other side)
}

// Redraw the results once typing pauses for a moment, not on every key.
$('q').addEventListener('input', () => { sel = 0; clearTimeout(typing); typing = setTimeout(renderList, 70); });
document.addEventListener('keydown', (e) => {
  if (typing && (e.key === 'Enter' || e.key.startsWith('Arrow'))) { clearTimeout(typing); typing = null; renderList(); }  // results for what's typed now
  if (e.key === 'Escape') { if (!$('powermenu').hidden || !$('ctx').hidden) hideMenus(); else close(); return; }
  if (!$('q').value.trim()) {
    // Typing anywhere starts a search, like Windows.
    if (e.key.length === 1 && !e.ctrlKey && !e.altKey && document.activeElement !== $('q')) $('q').focus();
    return;
  }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    sel = Math.max(0, Math.min(shownList.length - 1, sel + (e.key === 'ArrowDown' ? 1 : -1)));
    renderList();
    const n = $('list').querySelector('.sel'); if (n) n.scrollIntoView({ block: 'nearest' });
  } else if (e.key === 'Enter' && shownList[sel]) {
    launch(shownList[sel]);
  } else if (e.key === 'Enter' && firstSetting) {
    call('open_settings', { page: firstSetting.page }).then(close);
  } else if (e.key === 'Enter') {  // nothing on this computer matches: search the web
    web($('q').value.trim());
  }
});
document.addEventListener('click', (e) => { if (!e.target.closest('.powermenu, .ctx, #power')) hideMenus(); });
document.querySelectorAll('[data-place]').forEach((b) => b.addEventListener('click', async () => { await call('open', { place: b.dataset.place }); close(); }));
$('user').addEventListener('click', async () => { await call('open', { place: 'home' }); close(); });
$('power').addEventListener('click', () => { $('ctx').hidden = true; $('powermenu').hidden = !$('powermenu').hidden; });
document.querySelectorAll('[data-power]').forEach((b) => b.addEventListener('click', async () => {
  hideMenus();
  // Send the request before hiding: a hidden menu's page can be paused, so it would never arrive.
  try { await call('power', { action: b.dataset.power }); } catch (err) { toast('Couldn\'t do that: ' + err.message); return; }
  close();
}));
on('shown', opened);

(async () => {
  const u = await call('user');
  $('avatar').textContent = (u.name[0] || 'D').toUpperCase();
  $('user').title = u.name;
  if (new URLSearchParams(location.search).get('bar') === 'bottom') document.body.classList.add('bottom');
  await load();
  $('q').focus();
})();
