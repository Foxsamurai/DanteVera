const { el, call, on } = DV;
const $ = (id) => document.getElementById(id);
const hist = [];
let timer = null;

const GB = (b) => (b / 1024 ** 3).toFixed(b < 10 * 1024 ** 3 ? 1 : 0) + ' GB';
function level(barId, pct) {
  const b = $(barId);
  b.style.width = Math.max(0, Math.min(100, pct)) + '%';
  b.className = pct >= 90 ? 'hot' : pct >= 70 ? 'warm' : '';
}
function upFor(s) {
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return 'on for ' + (d ? d + 'd ' + h + 'h' : h ? h + 'h ' + m + 'm' : m + 'm');
}

function render(r) {
  $('uptime').textContent = upFor(r.uptime);
  $('cpu-pct').textContent = Math.round(r.cpu.pct) + '%';
  $('cpu-temp').textContent = r.temps.cpu ? r.temps.cpu + '°C' : '';
  level('cpu-bar', r.cpu.pct);
  hist.push(r.cpu.pct); if (hist.length > 30) hist.shift();
  $('spark').replaceChildren(...hist.map((v) => el('i', { style: 'height:' + Math.max(4, v) + '%' })));
  $('procs').replaceChildren(...r.cpu.top.map((p) => el('div', { class: 'proc' }, el('span', { class: 'n' }, p.name), el('span', { class: 'p' }, p.pct.toFixed(1) + '%'))));

  $('c-gpu').hidden = !r.gpu;
  if (r.gpu) {
    $('gpu-pct').textContent = r.gpu.pct + '%';
    $('gpu-temp').textContent = r.gpu.temp + '°C';
    $('gpu-name').textContent = r.gpu.name.replace(/^NVIDIA (GeForce )?/, '');
    $('gpu-vram').textContent = (r.gpu.vram_used / 1024).toFixed(1) + ' / ' + (r.gpu.vram_total / 1024).toFixed(0) + ' GB';
    level('gpu-bar', r.gpu.pct);
  }
  const mp = 100 * r.mem.used / r.mem.total;
  $('mem').textContent = Math.round(mp) + '%';
  $('mem-sub').textContent = GB(r.mem.used) + ' of ' + GB(r.mem.total);
  level('mem-bar', mp);
  const dp = 100 * r.disk.used / r.disk.total;
  $('disk').textContent = Math.round(dp) + '%';
  $('disk-sub').textContent = GB(r.disk.total - r.disk.used) + ' free';
  level('disk-bar', dp);

  const off = (t) => el('span', { class: 'off' }, t);
  const n = r.net;
  $('net').replaceChildren(!n ? off('Not connected') : n.type === 'wifi' ? `${n.name} · ${n.signal ?? '?'}% · ${n.ip}` : `Ethernet · ${n.ip}`);
  const bt = r.bt;
  $('bt').replaceChildren(!bt ? off('No adapter') : !bt.on ? off('Off') : bt.connected.length ? bt.connected.join(', ') : 'On · nothing connected');
  $('i-glove').hidden = !r.glove;
  if (r.glove) $('glove').replaceChildren(r.glove.tip || r.glove.text || '—');
  $('i-ts').hidden = !r.tailscale;
  if (r.tailscale) $('ts').replaceChildren(r.tailscale.tip || r.tailscale.text || '—');
}

async function tick() { try { render(await call('read')); } catch (e) { /* keep the last numbers */ } }
function start() {
  clearInterval(timer);
  tick(); timer = setInterval(tick, 2000);
  const s = $('st'); s.classList.remove('opening'); void s.offsetWidth; s.classList.add('opening');
}
on('shown', start);
document.addEventListener('visibilitychange', () => { if (document.hidden) clearInterval(timer); else start(); });
document.querySelectorAll('[data-open]').forEach((b) => b.addEventListener('click', async () => { await call('open', { what: b.dataset.open }); window.close(); }));
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') window.close(); });
if (new URLSearchParams(location.search).get('bar') === 'bottom') document.body.classList.add('bottom');
start();
