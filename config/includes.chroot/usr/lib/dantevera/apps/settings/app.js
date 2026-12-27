const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
const native = !!(window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.dv);
let nav = null, current = null, stack = [];

const icon = (name, size = 20) => (typeof DV_ICONS !== 'undefined' && DV_ICONS[name] ? dvIcon(name, size) : dvIcon('settings', size));
const fileUrl = (p) => (native ? 'file://' + encodeURI(p) : '');

// ------------------------------------------------------------------ sidebar
function renderNav() {
  const cats = $('cats');
  cats.innerHTML = '';
  const top = current && (nav.categories.find((c) => c.id === current.id || c.subs.some((s) => s.id === current.id)) || {}).id;
  nav.categories.forEach((c) => cats.append(el('button', { type: 'button', class: 'cat' + (c.id === top ? ' on' : ''), onclick: () => go(c.id, true) }, icon(c.icon, 20), c.name)));
}

// ------------------------------------------------------------------ pages
async function go(id, fresh) {
  if (fresh) stack = [];
  else if (current && current.id !== id) stack.push(current.id);
  const page = $('page');
  if (!current || current.id !== id) page.innerHTML = '<div class="loading">Loading…</div>';
  try {
    show(await call('page', { id }), true);
  } catch (e) {
    toast(e.message);
  }
}

function show(p, enter) {
  if (current && current.id === 'bluetooth' && p.id !== 'bluetooth') Bluetooth.leave();
  current = p;
  const page = $('page');
  page.innerHTML = '';
  const crumbs = el('div', { class: 'crumbs' });
  p.crumbs.forEach(([name, id], i) => {
    if (i) crumbs.append(el('span', { class: 'sep' }, '›'));
    crumbs.append(i === p.crumbs.length - 1 ? el('h1', {}, name) : el('button', { type: 'button', onclick: () => go(id, true) }, name));
  });
  page.append(crumbs);
  p.groups.forEach((g) => page.append(group(g)));
  if (enter) { page.classList.remove('enter'); void page.offsetWidth; page.classList.add('enter'); $('content').scrollTop = 0; }
  renderNav();
}

function group(g) {
  const box = el('section', { class: 'group' });
  if (g.bt) box.append(Bluetooth.view(g.bt, ask));
  if (g.screens) box.append(Screens.view(g.screens, { ask, set: setConfirm, show }));
  if (g.screen) Screens.owns(box, g.screen);
  if (g.title) box.append(el('h2', {}, g.title));
  if (g.hero) {
    const h = g.hero;
    box.append(el('div', { class: 'hero' }, el('span', { class: 'avatar' }, (h.title[0] || '?').toUpperCase()),
      el('div', {}, el('h3', {}, h.title), el('p', {}, h.sub), el('div', { class: 'facts' }, h.facts.map((f) => el('span', { class: 'pill' }, f))))));
  }
  if (g.preview) {
    const mini = el('div', { class: 'mini', style: `--acc:${g.preview.accent};` + (native && g.preview.wallpaper ? `background-image:url("${fileUrl(g.preview.wallpaper)}")` : '') });
    box.append(el('div', { class: 'hero' }, mini, el('div', {}, el('h3', {}, 'Your desktop'), el('p', {}, 'Change the picture, the accent color and how the taskbar and windows behave.'))));
  }
  if (g.gallery) {
    const gl = g.gallery;
    box.append(el('div', { class: 'gallery' }, gl.items.map((path, i) => el('button', {
      type: 'button', class: 'thumb' + (path === gl.value ? ' on' : ''), title: path.split('/').pop(), 'aria-label': path.split('/').pop(),
      style: native ? `background-image:url("${fileUrl(path)}")` : `background-image:linear-gradient(${135 + i * 40}deg,#2A2E33,#111315 60%,#E0301E)`,
      onclick: () => set(gl.id, path),
    }))));
  }
  if (g.notes != null) box.append(notes(g.notes));
  if (g.rows) {
    const rows = el('div', { class: 'rows' });
    if (g.filter) {
      const f = el('input', { class: 'filter', type: 'search', placeholder: 'Search apps', 'aria-label': 'Search apps' });
      f.addEventListener('input', () => { const q = f.value.toLowerCase(); rows.querySelectorAll('.r').forEach((r) => { r.hidden = q && !r.dataset.name.includes(q); }); });
      box.append(f);
    }
    g.rows.forEach((r) => rows.append(rowEl(r)));
    box.append(rows);
  }
  return box;
}

function rowEl(r) {
  const c = r.control;
  const lead = r.appicon ? el('span', { class: 'ri' }, el('img', { src: r.appicon, alt: '' })) : r.icon ? el('span', { class: 'ri' }, icon(r.icon, 20)) : el('span');
  const text = el('div', { class: 'rt' }, el('div', { class: 'rn' }, r.name), r.desc ? el('div', { class: 'rd' }, r.desc) : null,
    r.status ? el('div', { class: 'rs ' + (r.status.cls || '') }, r.status.cls ? el('span', { class: 'led ' + (r.status.cls === 'ok' ? 'on' : 'amber') }) : null, r.status.text) : null);
  if (c && c.type === 'meter') text.append(el('div', { class: 'meter' }, el('i', { style: `width:${Math.round((c.used / c.total) * 100)}%` })));
  const ctl = el('div', { class: 'rc' }, control(c));
  const node = el('div', { class: 'r' + (c && c.type === 'open' ? ' open' : '') + (c && (c.type === 'swatches') ? ' wide-control' : ''), 'data-name': r.name.toLowerCase() }, lead, text, ctl);
  if (c && c.type === 'open') {
    node.tabIndex = 0;
    node.setAttribute('role', 'link');
    node.addEventListener('click', () => go(c.page));
    node.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(c.page); });
  }
  return node;
}

function control(c) {
  if (!c) return null;
  switch (c.type) {
    case 'open': return el('span', { class: 'chev', 'aria-hidden': 'true' }, '›');
    case 'switch': {
      const b = el('button', { type: 'button', class: 'switch' + (c.value ? ' on' : ''), role: 'switch', 'aria-checked': String(c.value), onclick: () => set(c.id, !c.value) }, el('span'));
      return el('span', { class: 'sw' }, c.value ? 'On' : 'Off', b);
    }
    case 'segment':
      return el('div', { class: 'seg', role: 'group' }, c.options.map(([label, value]) =>
        el('button', { type: 'button', class: String(value) === String(c.value) ? 'on' : '', 'aria-pressed': String(String(value) === String(c.value)), onclick: () => set(c.id, value) }, label)));
    case 'select': {
      const s = el('select', { class: 'sel', 'aria-label': c.id });
      c.options.forEach(([label, value]) => { const o = el('option', { value: String(value) }, label); if (String(value) === String(c.value)) o.selected = true; s.append(o); });
      s.addEventListener('change', () => (c.confirm ? setConfirm(c, s.value) : set(c.id, s.value)));
      return s;
    }
    case 'slider': {
      const out = el('output', {}, c.value + c.unit);
      const input = el('input', { type: 'range', min: c.min, max: c.max, step: c.step, value: c.value, 'aria-label': c.id });
      const paint = () => input.style.setProperty('--p', ((input.value - c.min) / (c.max - c.min)) * 100 + '%');
      paint();
      let timer = null;
      input.addEventListener('input', () => {
        out.textContent = input.value + c.unit; paint();
        clearTimeout(timer); timer = setTimeout(() => set(c.id, +input.value, true), 160);  // live, but not on every pixel
      });
      return el('div', { class: 'sl' }, input, out);
    }
    case 'buttons':
      return c.buttons.map((b) => el('button', { type: 'button', class: b.primary ? 'primary' : '', onclick: (e) => act(b, e.currentTarget) }, b.label));
    case 'text': {
      const input = el('input', { value: c.value, 'aria-label': c.id, spellcheck: 'false' });
      const btn = el('button', { type: 'button', onclick: () => set(c.id, input.value) }, c.button || 'Save');
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter') btn.click(); });
      return el('div', { class: 'tx' }, input, btn);
    }
    case 'swatches':
      return el('div', { class: 'swatches' }, c.options.map(([label, value, color]) =>
        el('button', { type: 'button', class: 'swatch' + (value === c.value ? ' on' : ''), 'aria-pressed': String(value === c.value), onclick: () => set(c.id, value) },
          el('i', { style: `background:${color}` }), label)));
    default: return null;
  }
}

function notes(md) {
  const box = el('div', { class: 'notes' });
  let ul = null;
  md.split('\n').forEach((line) => {
    if (line.startsWith('## ')) { ul = null; box.append(el('h4', {}, line.slice(3))); }
    else if (/^\s*- /.test(line)) { if (!ul) { ul = el('ul'); box.append(ul); } ul.append(el('li', {}, line.replace(/^\s*- /, ''))); }
    else if (line.trim() && ul && /^\s/.test(line)) { ul.lastChild.append(' ' + line.trim()); }
  });
  return box;
}

// ------------------------------------------------------------------ changes
async function set(id, value, quiet) {
  try {
    const p = await call('set', { id, value, page: current.id });
    if (!quiet) show(p);
    else current = p;
  } catch (e) {
    toast(e.message);
    if (!quiet) show(await call('page', { id: current.id }));
  }
}

// Display changes you might not be able to see: keep them only if you say so, like Windows.
async function setConfirm(c, value) {
  const old = c.value;
  await set(c.id, value);
  let n = 15;
  const keep = await ask({
    title: 'Keep these display settings?', text: () => `Changing back in ${n} seconds.`, yes: 'Keep changes', no: 'Change back', countdown: () => --n,
  });
  if (!keep) await set(c.id, old);
}

async function act(b, btn) {
  let input = null;
  if (b.prompt === 'PIN') {
    const first = await ask({ title: 'Choose a PIN', text: '4 to 12 digits. You\'ll use it to unlock the lock screen.', yes: 'Next', no: 'Cancel', input: 'pin' });
    if (first === false) return;
    if (!/^\d{4,12}$/.test(first)) { toast('A PIN is 4 to 12 digits'); return; }
    const again = await ask({ title: 'Type it again', text: 'Next, DanteVera asks for your password to save it.', yes: 'Save PIN', no: 'Cancel', input: 'pin' });
    if (again === false) return;
    if (again !== first) { toast("The two PINs don't match"); return; }
    input = first;
  } else if (b.prompt) {
    input = await ask({ title: b.prompt, text: 'Type the network password.', yes: 'Connect', no: 'Cancel', input: true });
    if (input === false) return;
  }
  const label = btn.textContent;
  btn.classList.add('working'); btn.textContent = 'Working'; btn.disabled = true;
  try {
    const r = await call('act', { action: b.action, arg: b.arg, input, page: current.id });
    if (r.goto) go(r.goto); else if (r.groups) show(r);
  } catch (e) {
    toast(e.message);
    btn.classList.remove('working'); btn.textContent = label; btn.disabled = false;
  }
}

function ask({ title, text, yes, no, input, countdown, value }) {
  return new Promise((resolve) => {
    const m = $('modal'), inp = $('modal-input');
    $('modal-title').textContent = title;
    const paint = () => { $('modal-text').textContent = typeof text === 'function' ? text() : text; };
    paint();
    $('modal-yes').textContent = yes; $('modal-no').textContent = no;
    inp.hidden = !input; inp.value = value || '';
    inp.type = input === 'text' ? 'text' : 'password';
    inp.inputMode = input === 'pin' ? 'numeric' : 'text';
    inp.placeholder = input === 'pin' ? 'PIN' : input === 'text' ? '' : 'Password';
    m.hidden = false;
    (input ? inp : $('modal-yes')).focus();
    let timer = null;
    const done = (v) => { clearInterval(timer); m.hidden = true; $('modal-yes').onclick = $('modal-no').onclick = inp.onkeydown = null; resolve(v); };
    if (countdown) timer = setInterval(() => { if (countdown() <= 0) done(false); else paint(); }, 1000);
    $('modal-yes').onclick = () => done(input ? inp.value : true);
    $('modal-no').onclick = () => done(false);
    inp.onkeydown = (e) => { if (e.key === 'Enter') done(inp.value); if (e.key === 'Escape') done(false); };
  });
}

// ------------------------------------------------------------------ search
let hitSel = 0, hitList = [];
$('find').addEventListener('input', async () => {
  const q = $('find').value;
  hitList = q.trim() ? await call('search', { q }) : [];
  hitSel = 0;
  drawHits();
});
function drawHits() {
  const h = $('hits');
  h.innerHTML = '';
  h.hidden = !$('find').value.trim();
  if (!hitList.length) { h.append(el('div', { class: 'hit' }, 'Nothing found')); return; }
  hitList.forEach((x, i) => h.append(el('button', { type: 'button', class: 'hit' + (i === hitSel ? ' sel' : ''), onclick: () => pick(x) }, icon(x.icon, 18), el('span', {}, x.name, el('small', {}, x.desc)))));
}
function pick(x) { $('find').value = ''; $('hits').hidden = true; go(x.page, true); }
$('find').addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); hitSel = Math.max(0, Math.min(hitList.length - 1, hitSel + (e.key === 'ArrowDown' ? 1 : -1))); drawHits(); }
  if (e.key === 'Enter' && hitList[hitSel]) pick(hitList[hitSel]);
  if (e.key === 'Escape') { $('find').value = ''; $('hits').hidden = true; }
});

document.addEventListener('keydown', (e) => {
  if (e.altKey && e.key === 'ArrowLeft' && stack.length) { const back = stack.pop(); call('page', { id: back }).then((p) => show(p, true)); }
  if ((e.ctrlKey && e.key === 'f') || (e.key === '/' && document.activeElement.tagName !== 'INPUT')) { e.preventDefault(); $('find').focus(); }
});
$('me').addEventListener('click', () => go('accounts', true));
on('changed', async () => { if (current && current.id !== 'bluetooth' && $('modal').hidden) show(await call('page', { id: current.id })); });

(async () => {
  nav = await call('nav');
  $('me-name').textContent = nav.user;
  $('me-device').textContent = nav.hostname + ' · ' + nav.device;
  $('avatar').textContent = (nav.user[0] || 'D').toUpperCase();
  const start = new URLSearchParams(location.search).get('page') || (window.DV_START_PAGE) || 'system';
  go(start, true);
})();

// Coming back to Settings (for example after the Installing window closes): refresh pages that
// show live status, so "Install updates" turns into "You're up to date" without signing out.
const LIVE_PAGES = new Set(['update', 'apps', 'hardware', 'wifi']);
window.addEventListener('focus', async () => {
  if (!current || !LIVE_PAGES.has(current.id) || document.querySelector('.working')) return;
  try { const p = await call('page', { id: current.id }); if (current && p.id === current.id) show(p, false); } catch (e) { /* keep what's shown */ }
});
