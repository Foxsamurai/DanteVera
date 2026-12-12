const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
let snap = null, sel = null, tab = 'procs', res = 'cpu';
const hist = { cpu: [], mem: [], disk: [], net: [] };

const fmtB = (n) => (n >= 1e9 ? (n / 1e9).toFixed(1) + ' GB' : n >= 1e6 ? (n / 1e6).toFixed(0) + ' MB' : (n / 1e3).toFixed(0) + ' KB');
const fmtRate = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + ' MB/s' : (n / 1e3).toFixed(0) + ' KB/s');
const fmtUp = (s) => `${Math.floor(s / 86400)}:${String(Math.floor(s / 3600) % 24).padStart(2, '0')}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}`;

// ------------------------------------------------------------------ Processes
// Rows are kept and updated in place every 2 seconds, so clicks never land on a row that's being replaced.
const rowCache = new Map();
function procRow(key, item, isApp) {
  let tr = rowCache.get(key);
  if (!tr) {
    const icon = isApp && item.icon ? el('img', { src: item.icon, alt: '' }) : el('span', { class: 'ph' }, isApp ? (item.name[0] || '?').toUpperCase() : '·');
    tr = el('tr', { class: 'p', 'data-key': key },
      el('td', { class: 'nm' }, el('div', { class: 'cell' }, icon, el('span', { class: 't' }))), el('td', { class: 'num' }), el('td', { class: 'num' }));
    tr.addEventListener('click', () => select(key, tr._item));
    if (isApp) tr.addEventListener('dblclick', () => call('switch', { address: tr._item.address }));
    rowCache.set(key, tr);
  }
  tr._item = item;
  const t = tr.querySelector('.t');
  t.replaceChildren(item.name, isApp && item.count > 1 ? el('small', {}, `(${item.count})`) : '', isApp && item.title && item.title !== item.name ? el('small', {}, item.title) : '');
  if (!isApp) tr.title = item.cmd;
  const [, cpu, mem] = tr.children;
  cpu.className = 'num' + (item.cpu >= 50 ? ' burn' : item.cpu >= 15 ? ' hot' : '');
  cpu.textContent = item.cpu.toFixed(1) + '%';
  mem.textContent = fmtB(item.mem);
  tr.classList.toggle('sel', sel === key);
  return tr;
}

function renderProcs() {
  const q = $('q').value.toLowerCase();
  const match = (s) => !q || s.toLowerCase().includes(q);
  const apps = snap.apps.filter((a) => match(a.name + ' ' + a.title));
  const bg = snap.background.filter((b) => match(b.name + ' ' + b.cmd));
  const want = [el('tr', { class: 'sec' }, el('td', { colspan: '3' }, `Apps (${apps.length})`)),
    ...apps.map((a) => procRow('a' + a.pid, a, true)),
    el('tr', { class: 'sec' }, el('td', { colspan: '3' }, `Background processes (${bg.length})`)),
    ...bg.map((b) => procRow('b' + b.pid, b, false))];
  const rows = $('rows');
  want.forEach((tr, i) => { if (rows.children[i] !== tr) rows.insertBefore(tr, rows.children[i] || null); });
  while (rows.children.length > want.length) rows.lastChild.remove();
  const live = new Set([...apps.map((a) => 'a' + a.pid), ...bg.map((b) => 'b' + b.pid)]);
  for (const k of rowCache.keys()) if (!live.has(k)) rowCache.delete(k);
  if (sel && !live.has(sel)) { sel = null; selItem = null; }
  $('end').disabled = !sel;
}

let selItem = null;
function select(key, item) { sel = key; selItem = item; rowCache.forEach((tr, k) => tr.classList.toggle('sel', k === key)); $('end').disabled = false; }

$('end').addEventListener('click', async () => {
  if (!selItem) return;
  try { await call('end', { pid: selItem.pid, tree: sel.startsWith('a') }); toast(`Ending ${selItem.name}`); sel = null; selItem = null; setTimeout(tick, 500); }
  catch (e) { toast(e.message); }
});
document.addEventListener('keydown', (e) => { if (e.key === 'Delete' && selItem && tab === 'procs') $('end').click(); });

// ------------------------------------------------------------------ Performance
const RES = {
  cpu: { title: 'CPU', val: (p) => p.cpu, max: () => 100, line: (p) => `${p.cpu.toFixed(0)}%`, sub: (p) => p.cpu_name,
    facts: (p) => [['Utilization', p.cpu.toFixed(0) + '%'], ['Cores', p.ncpu], ['Processes', p.procs], ['Up time', fmtUp(p.uptime)]] },
  mem: { title: 'Memory', val: (p) => (100 * p.mem_used) / p.mem_total, max: () => 100, line: (p) => `${fmtB(p.mem_used)} / ${fmtB(p.mem_total)}`, sub: (p) => fmtB(p.mem_total),
    facts: (p) => [['In use', fmtB(p.mem_used)], ['Available', fmtB(p.mem_total - p.mem_used)], ['Swap in use', fmtB(p.swap_used)], ['Swap size', fmtB(p.swap_total)]] },
  disk: { title: 'Disk', val: (p) => (p.disk_r + p.disk_w) / 1e6, max: (h) => Math.max(10, ...h) * 1.2, line: (p) => fmtRate(p.disk_r + p.disk_w), sub: () => 'Read + write',
    facts: (p) => [['Read', fmtRate(p.disk_r)], ['Write', fmtRate(p.disk_w)]] },
  net: { title: 'Network', val: (p) => (p.net_rx + p.net_tx) / 1e6, max: (h) => Math.max(1, ...h) * 1.2, line: (p) => fmtRate(p.net_rx + p.net_tx), sub: () => 'Wi-Fi and wired',
    facts: (p) => [['Receive', fmtRate(p.net_rx)], ['Send', fmtRate(p.net_tx)]] },
};

function drawChart(canvas, data, max, big) {
  const c = canvas.getContext('2d');
  const w = canvas.width, h = canvas.height;
  c.clearRect(0, 0, w, h);
  if (big) {
    c.strokeStyle = '#1C1F22'; c.lineWidth = 1;
    for (let i = 1; i < 10; i++) { c.beginPath(); c.moveTo((w / 10) * i, 0); c.lineTo((w / 10) * i, h); c.stroke(); }
    for (let i = 1; i < 4; i++) { c.beginPath(); c.moveTo(0, (h / 4) * i); c.lineTo(w, (h / 4) * i); c.stroke(); }
  }
  if (data.length < 2) return;
  const step = w / 59;
  const x0 = w - (data.length - 1) * step;
  c.beginPath();
  data.forEach((v, i) => { const x = x0 + i * step, y = h - Math.min(1, v / max) * (h - 4) - 2; i ? c.lineTo(x, y) : c.moveTo(x, y); });
  const accent = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#E0301E';
  c.strokeStyle = accent; c.lineWidth = big ? 2 : 1.5; c.stroke();
  c.lineTo(w, h); c.lineTo(x0, h); c.closePath();
  c.fillStyle = accent + '33'; c.fill();
}

function renderPerf() {
  const p = snap.perf;
  const side = $('side');
  if (!side.children.length) {
    Object.entries(RES).forEach(([k, r]) => side.append(el('button', { type: 'button', class: 'res', 'data-res': k, onclick: () => { res = k; renderPerf(); } },
      el('b', {}, r.title), el('span', {}), el('canvas', { width: 220, height: 34 }))));
  }
  side.querySelectorAll('.res').forEach((b) => {
    const k = b.dataset.res, r = RES[k];
    b.classList.toggle('on', k === res);
    b.querySelector('span').textContent = r.line(p);
    drawChart(b.querySelector('canvas'), hist[k], r.max(hist[k]), false);
  });
  const r = RES[res];
  $('d-title').textContent = r.title; $('d-sub').textContent = r.sub(p);
  drawChart($('chart'), hist[res], r.max(hist[res]), true);
  $('facts').replaceChildren(...r.facts(p).map(([l, v]) => el('div', { class: 'fact' }, el('span', { class: 'lbl' }, l), el('b', {}, String(v)))));
}

// ------------------------------------------------------------------ Startup apps
async function renderStartup() {
  const list = await call('startup');
  const box = $('st-rows');
  box.innerHTML = '';
  if (!list.length) { box.append(el('p', { class: 'empty' }, 'No apps start by themselves. Apps like Discord or Steam add themselves here when you tick “start on login” in them.')); return; }
  list.forEach((s) => box.append(el('div', { class: 'st' }, el('div', {}, el('div', {}, s.name), el('div', { class: 'd' }, s.comment)),
    el('button', { type: 'button', class: 'switch' + (s.on ? ' on' : ''), role: 'switch', 'aria-checked': String(s.on), 'aria-label': s.name,
      onclick: async () => { await call('set_startup', { id: s.id, on: !s.on }); renderStartup(); } }, el('span')))));
}

// ------------------------------------------------------------------ loop
async function tick() {
  try { snap = await call('snapshot'); } catch (e) { return; }
  const p = snap.perf;
  Object.entries(RES).forEach(([k, r]) => { hist[k].push(r.val(p)); if (hist[k].length > 60) hist[k].shift(); });
  if (tab === 'procs') renderProcs();
  if (tab === 'perf') renderPerf();
}
document.querySelectorAll('[data-tab]').forEach((b) => b.addEventListener('click', () => {
  tab = b.dataset.tab;
  document.querySelectorAll('[data-tab]').forEach((x) => x.classList.toggle('on', x === b));
  ['procs', 'perf', 'startup'].forEach((t) => { $(t).hidden = t !== tab; });
  $('end').hidden = tab !== 'procs'; $('q').parentNode.hidden = tab !== 'procs';
  if (tab === 'startup') renderStartup(); else if (snap) (tab === 'perf' ? renderPerf : renderProcs)();
}));
$('q').addEventListener('input', () => snap && renderProcs());
on('changed', tick);
tick(); setTimeout(tick, 600); setInterval(tick, 2000);
