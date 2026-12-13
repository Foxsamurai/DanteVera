const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
let state = { games: [], launchers: [], power: null }, pins = { start: [], taskbar: [] }, sel = 0, shown = [];

const LAUNCHER_GLYPH = { steam: 'games', heroic: 'games', minecraft: 'games', lutris: 'games', bottles: 'desktop', protonplus: 'update' };

function icon(g, size = 16) {
  if (g.icon) return el('img', { src: g.icon, alt: '' });
  if (g.source === 'Windows program') return dvIcon('desktop', size);
  return el('span', { class: 'letter-ic' }, (g.name[0] || '?').toUpperCase());
}

function ago(t) {
  const s = Date.now() / 1000 - t;
  if (s < 3600) return 'Just now';
  if (s < 86400) return Math.round(s / 3600) + ' h ago';
  const d = Math.round(s / 86400);
  return d === 1 ? 'Yesterday' : d < 30 ? d + ' days ago' : 'A while ago';
}

function score(g, q) {
  const n = g.name.toLowerCase();
  if (n.startsWith(q)) return 0;
  if (n.split(/[\s:'-]+/).some((w) => w.startsWith(q))) return 1;
  if (n.includes(q)) return 2;
  if (g.source.toLowerCase().includes(q)) return 3;
  return -1;
}

function renderList() {
  const q = $('q').value.trim().toLowerCase();
  const list = $('list');
  list.innerHTML = '';
  $('list-head').textContent = q ? 'Best match' : 'Library';
  $('count').textContent = state.games.length ? state.games.length : '';
  shown = q
    ? state.games.map((g) => [score(g, q), g]).filter(([s]) => s >= 0).sort((a, b) => a[0] - b[0] || a[1].name.localeCompare(b[1].name)).map(([, g]) => g)
    : [...state.games].sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }));
  sel = Math.min(sel, Math.max(0, shown.length - 1));
  if (!state.games.length) {
    list.append(el('div', { class: 'empty' }, 'No games yet. Get a launcher on the right, install games in it, and they show up here. Windows programs you add to Start show up here too.'));
    return;
  }
  if (!shown.length) {
    list.append(el('div', { class: 'empty' }, 'No game matches “' + $('q').value + '”.'),
      el('button', { type: 'button', class: 'entry', onclick: () => willItRun($('q').value) },
        el('span', { class: 'ic' }, dvIcon('look', 15)), el('span', { class: 'nm' }, 'Will it run?', el('span', { class: 'sub' }, 'Check “' + $('q').value + '” on ProtonDB'))));
    return;
  }
  let letter = null;
  shown.forEach((g, i) => {
    const L = /[a-z]/i.test(g.name[0]) ? g.name[0].toUpperCase() : '#';
    if (!q && L !== letter) { letter = L; list.append(el('div', { class: 'lbl letter' }, L)); }
    list.append(el('button', {
      type: 'button', class: 'entry' + (q && i === sel ? ' sel' : ''), role: 'option', title: 'Play ' + g.name,
      onclick: () => play(g), oncontextmenu: (e) => menu(e, g),
    }, el('span', { class: 'ic' }, icon(g)), el('span', { class: 'nm' }, g.name, el('span', { class: 'sub' }, g.source))));
  });
}

function renderRecent() {
  const box = $('recent');
  box.innerHTML = '';
  const recent = state.games.filter((g) => g.played).sort((a, b) => b.played - a.played).slice(0, 3);
  if (!recent.length) {
    box.append(el('div', { class: 'recent-empty' }, state.games.length ? 'Games you play from here show up here, newest first.' : 'Nothing played yet.'));
    return;
  }
  recent.forEach((g) => box.append(el('button', { type: 'button', class: 'key-tile', title: 'Play ' + g.name, onclick: () => play(g), oncontextmenu: (e) => menu(e, g) },
    el('span', { class: 'ic' }, icon(g, 18)),
    el('span', { class: 'nm' }, g.name, el('span', { class: 'when' }, ago(g.played))),
    el('span', { class: 'play' }, 'PLAY'))));
}

function renderLaunchers() {
  const box = $('launchers');
  box.innerHTML = '';
  state.launchers.forEach((l) => {
    const cls = l.installing ? 'busy' : l.installed ? '' : 'get';
    const st = l.installing ? [el('span', { class: 'led amber' }), 'GETTING'] : l.installed ? [el('span', { class: 'led on' })] : ['GET'];
    box.append(el('button', { type: 'button', class: 'key-tile ' + cls, title: l.desc, onclick: () => launcher(l) },
      el('span', { class: 'ic' }, l.icon ? el('img', { src: l.icon, alt: '' }) : dvIcon(LAUNCHER_GLYPH[l.key] || 'games', 16)),
      el('span', { class: 'nm' }, l.name, el('span', { class: 'sub' }, l.desc)),
      el('span', { class: 'state' }, ...st)));
  });
}

function renderPower() {
  const p = state.power;
  $('power-row').hidden = !p || !p.modes.length;
  if (!p) return;
  const names = { 'power-saver': 'Battery saver', balanced: 'Balanced', performance: 'Performance' };
  const seg = $('power');
  seg.innerHTML = '';
  p.modes.filter((m) => names[m]).forEach((m) => seg.append(el('button', {
    type: 'button', role: 'radio', 'aria-checked': String(m === p.mode), class: m === p.mode ? 'on' : '',
    onclick: async () => { try { state.power = await call('power', { mode: m }); renderPower(); } catch (e) { toast(e.message); } },
  }, names[m])));
  $('power-hint').textContent = p.mode === 'performance' ? 'Fastest; uses more battery' : p.modes.includes('performance') ? 'Performance helps games run smoother' : '';
}

function render() { renderList(); renderRecent(); renderLaunchers(); renderPower(); }

async function play(g) {
  hideMenus();
  try { await call('play', { id: g.id }); toast('Starting ' + g.name + '…'); g.played = Date.now() / 1000; renderRecent(); } catch (e) { toast(e.message); }
}

async function launcher(l) {
  try {
    const r = await call('launcher', { key: l.key });
    if (r.opened) toast('Opening ' + l.name + '…');
    else { l.installing = true; renderLaunchers(); toast('Getting ' + l.name + '. The Installing window shows how far along it is.'); }
  } catch (e) { toast(e.message); }
}

async function willItRun(q) {
  try { await call('will_it_run', { q }); toast('Opened in Firefox: player reports, and whether its anti-cheat allows Linux'); } catch (e) { toast(e.message); }
}

function hideMenus() { $('ctx').hidden = true; }

function menu(e, g) {
  e.preventDefault();
  hideMenus();
  const c = $('ctx');
  const pinned = (w) => pins[w].includes(g.id);
  const item = (label, f) => el('button', { type: 'button', onclick: async () => { hideMenus(); try { await f(); } catch (err) { toast(err.message); } } }, label);
  c.innerHTML = '';
  c.append(
    item('Play', () => play(g)),
    item(pinned('start') ? 'Unpin from Start' : 'Pin to Start', async () => { pins = await call('pin', { id: g.id, where: 'start', on: !pinned('start') }); toast(pinned('start') ? 'Pinned to Start' : 'Unpinned from Start'); }),
    item(pinned('taskbar') ? 'Unpin from taskbar' : 'Pin to taskbar', async () => { pins = await call('pin', { id: g.id, where: 'taskbar', on: !pinned('taskbar') }); toast(pinned('taskbar') ? 'Pinned to the taskbar' : 'Removed from the taskbar'); }),
  );
  if (/^windows-[0-9a-f]{8}\.desktop$/.test(g.id)) {
    c.append(item('Remove from Games', async () => { await call('forget', { id: g.id }); await load(); toast(g.name + ' removed (the program itself is still there)'); }));
  }
  c.hidden = false;
  const box = $('games').getBoundingClientRect();
  c.style.left = Math.min(e.clientX - box.left, box.width - 210) + 'px';
  c.style.top = Math.min(e.clientY - box.top, box.height - c.offsetHeight - 6) + 'px';
}

async function openExes() {
  $('sheet').hidden = false;
  const box = $('exes');
  box.innerHTML = '';
  box.append(el('div', { class: 'empty' }, 'Looking…'));
  const exes = await call('exes');
  box.innerHTML = '';
  if (!exes.length) { box.append(el('div', { class: 'empty' }, 'No .exe files in Downloads, Desktop or Games. Put the game there, or double-click it in Files.')); return; }
  exes.forEach((x) => box.append(el('button', {
    type: 'button', class: 'entry', title: x.path,
    onclick: async () => { try { await call('run_exe', { path: x.path }); $('sheet').hidden = true; toast('Starting ' + x.name + '…'); } catch (e) { toast(e.message); } },
    oncontextmenu: (e) => { e.preventDefault(); call('run_exe', { path: x.path, ask: true }).then(() => { $('sheet').hidden = true; }); },
  }, el('span', { class: 'ic' }, dvIcon('desktop', 15)),
  el('span', { class: 'nm' }, x.name, el('span', { class: 'sub' }, x.path.replace(/^\/home\/[^/]+/, '~'))),
  x.known ? el('span', { class: 'tag' }, 'RUN BEFORE') : null)));
}

async function load() {
  [state, pins] = await Promise.all([call('state'), call('pins')]);
  render();
}

$('q').addEventListener('input', () => { sel = 0; renderList(); });
$('t-exe').addEventListener('click', openExes);
$('sheet-close').addEventListener('click', () => { $('sheet').hidden = true; });
$('sheet').addEventListener('click', (e) => { if (e.target === $('sheet')) $('sheet').hidden = true; });
$('t-check').addEventListener('submit', (e) => { e.preventDefault(); const q = $('check-q').value.trim(); if (q) { willItRun(q); $('check-q').value = ''; } });
document.querySelectorAll('[data-tool]').forEach((b) => b.addEventListener('click', async () => {
  try { await call('tool', { name: b.dataset.tool }); } catch (e) { toast(e.message); }
}));
document.addEventListener('click', (e) => { if (!e.target.closest('.ctx')) hideMenus(); });
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (!$('ctx').hidden) hideMenus(); else if (!$('sheet').hidden) $('sheet').hidden = true; else if ($('q').value) { $('q').value = ''; renderList(); }
    return;
  }
  const typing = ['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName);
  // Typing anywhere searches the library, like Start
  if (!typing && e.key.length === 1 && !e.ctrlKey && !e.altKey && $('sheet').hidden) { $('q').focus(); return; }
  if (document.activeElement !== $('q') || !$('q').value.trim()) return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    sel = Math.max(0, Math.min(shown.length - 1, sel + (e.key === 'ArrowDown' ? 1 : -1)));
    renderList();
    const n = $('list').querySelector('.sel'); if (n) n.scrollIntoView({ block: 'nearest' });
  } else if (e.key === 'Enter' && shown[sel]) {
    play(shown[sel]);
  }
});
on('changed', (d) => {
  load();
  const l = state.launchers.find((x) => x.key === d.key);
  if (l) toast(d.installed ? l.name + ' is ready. Click it to open.' : l.name + ' didn\'t install. Try again, or check the Installing window.');
});
// Coming back to the window (after installing a game in Steam, say) refreshes the library.
window.addEventListener('focus', load);

load().then(() => $('q').focus());
