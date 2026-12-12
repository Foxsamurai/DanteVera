const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
let st = null, dragging = false;

const TILES = [
  ['wifi', 'Wi-Fi', 'wifi', 'wifi'], ['bt', 'Bluetooth', 'bluetooth', 'bt'], ['airplane', 'Airplane mode', 'airplane'],
  ['nightlight', 'Night light', 'night', 'display'], ['dnd', 'Do not disturb', 'bell'], ['mic', 'Microphone', 'mic', 'sound'],
  ['awake', 'Stay awake', 'awake'], ['profile', 'Power mode', 'power', 'power-settings'], ['shot', 'Screenshot', 'look'],
  ['kbd', 'Keyboard', 'desktop'], ['rotlock', 'Rotation lock', 'restart'],
];
const PROFILES = { 'power-saver': 'Best battery', balanced: 'Balanced', performance: 'Best performance' };
const NEXT = { 'power-saver': 'balanced', balanced: 'performance', performance: 'power-saver' };

function sub(key) {
  const t = st.toggles;
  if (key === 'wifi') return t.wifi ? (st.wifi_name || 'Not connected') : 'Off';
  if (key === 'bt') return t.bt ? (st.bt_count ? st.bt_count + ' connected' : 'On') : 'Off';
  if (key === 'mic') return t.mic ? 'On' : 'Muted';
  if (key === 'profile') return PROFILES[st.profile] || 'Unavailable';
  if (key === 'shot') return 'Pick an area';
  if (key === 'kbd') return 'On-screen';
  if (key === 'rotlock') return st.rotation_lock ? 'On' : 'Off';
  return t[key] ? 'On' : 'Off';
}

function render() {
  const b = st.battery;
  $('bat').textContent = b ? `${b.percent}% · ${b.status === 'Charging' ? 'charging' : b.status === 'Full' ? 'full' : 'on battery'}` : '';
  const tiles = $('tiles');
  tiles.innerHTML = '';
  TILES.forEach(([key, name, icon, more]) => {
    if (key === 'rotlock' && !st.rotate) return;
    const isOn = key === 'profile' ? st.profile && st.profile !== 'balanced' : key === 'rotlock' ? st.rotation_lock : (key === 'shot' || key === 'kbd') ? false : st.toggles[key];
    const t = el('button', { type: 'button', class: 'tile' + (isOn ? ' on' : ''), 'aria-pressed': key in st.toggles ? String(!!isOn) : false, onclick: (e) => tap(key, e) },
      dvIcon(icon, 18), el('span', {}, el('span', { class: 't-name' }, name), el('span', { class: 't-sub' }, sub(key))));
    if (more) t.append(el('span', { class: 'more', title: name + ' settings', 'data-more': more }, '›'));
    tiles.append(t);
  });
  if (!dragging) {
    paint($('vol'), st.volume); $('vol-out').textContent = st.muted ? 'Muted' : st.volume + '%';
    if (st.brightness != null) { paint($('bright'), st.brightness); $('bright-out').textContent = st.brightness + '%'; }
  }
  $('mute').classList.toggle('muted', st.muted);
  $('output').textContent = st.output + '  ›';
  $('bright-row').hidden = st.brightness == null;
  const m = st.media;
  $('media').hidden = !m;
  if (m) { $('m-title').textContent = m.title; $('m-artist').textContent = m.artist; $('m-play').textContent = m.playing ? '⏸' : '▶'; }
  $('n-count').textContent = st.notifications || '';
  $('n-text').textContent = st.notifications ? 'Notifications' : 'No new notifications';
}

function paint(input, v) { input.value = v; input.style.setProperty('--p', ((v - input.min) / (input.max - input.min)) * 100 + '%'); }

async function tap(key, e) {
  const more = e.target.closest('[data-more]');
  if (more && more.dataset.more === 'wifi') return showWifi();
  if (more) return open(more.dataset.more);
  try {
    if (key === 'shot') return open('screenshot');
    if (key === 'kbd') { await call('keyboard'); return window.close(); }
    if (key === 'rotlock') { st = await call('rotation_lock', { on: !st.rotation_lock }); return render(); }
    if (key === 'profile') { if (st.profile) st = await call('profile', { profile: NEXT[st.profile] || 'balanced' }); }
    else st = await call('toggle', { key, on: !st.toggles[key] });
    render();
  } catch (err) { toast(err.message); }
}

// ------------------------------------------------------------------ Wi-Fi list, right in the panel
let picked = null;
async function showWifi() {
  $('tiles').hidden = true; $('wifi').hidden = false;
  $('w-list').replaceChildren(el('div', { class: 'st', style: 'padding:10px' }, 'Looking for networks…'));
  drawWifi(await call('wifi'));
}
function bars(sig) { const n = sig >= 75 ? 4 : sig >= 50 ? 3 : sig >= 30 ? 2 : 1; return el('span', { class: 'bars', 'aria-label': `signal ${sig}%` }, [5, 8, 11, 14].map((h, k) => el('i', { class: k < n ? 'lit' : '', style: `height:${h}px` }))); }
function drawWifi(w) {
  $('w-state').textContent = w.enabled ? '' : 'Off';
  const list = $('w-list');
  list.innerHTML = '';
  if (!w.enabled) { list.append(el('button', { type: 'button', class: 'primary', onclick: async () => { st = await call('toggle', { key: 'wifi', on: true }); showWifi(); } }, 'Turn on Wi-Fi')); return; }
  if (!w.networks.length) list.append(el('div', { class: 'st', style: 'padding:10px' }, 'No networks found.'));
  w.networks.forEach((n) => {
    const box = el('div', { class: 'net' + (n.active ? ' on' : ''), tabindex: '0' },
      el('div', { class: 'top' }, bars(n.signal), el('span', { class: 'nm' }, n.ssid), el('span', { class: 'st' }, n.active ? 'Connected' : n.secure ? (n.saved ? 'Saved' : 'Secured') : 'Open')));
    if (picked === n.ssid) {
      const pw = el('input', { type: 'password', placeholder: 'Password', 'aria-label': `Password for ${n.ssid}` });
      const go = async (btn) => {
        btn.textContent = 'Connecting'; btn.disabled = true;
        try { const r = await call('wifi_connect', { ssid: n.ssid, password: pw.value || null, saved: n.saved }); picked = null; drawWifi(r); refresh(); }
        catch (e) { toast(e.message.includes('Secrets') || e.message.includes('password') ? 'Wrong password' : e.message); btn.textContent = 'Connect'; btn.disabled = false; }
      };
      const btn = el('button', { type: 'button', class: 'primary', onclick: (e) => go(e.currentTarget) }, n.active ? 'Connected' : 'Connect');
      if (n.active) box.append(el('div', { class: 'form' }, el('button', { type: 'button', onclick: async () => { drawWifi(await call('wifi_disconnect', { ssid: n.ssid })); refresh(); } }, 'Disconnect')));
      else if (n.secure && !n.saved) { pw.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(btn); }); box.append(el('div', { class: 'form' }, pw, btn)); setTimeout(() => pw.focus(), 30); }
      else box.append(el('div', { class: 'form' }, btn));
    }
    box.addEventListener('click', (e) => { if (e.target.closest('.form')) return; picked = picked === n.ssid ? null : n.ssid; drawWifi(w); });
    list.append(box);
  });
}
$('w-back').addEventListener('click', () => { $('wifi').hidden = true; $('tiles').hidden = false; picked = null; });
$('w-more').addEventListener('click', () => open('wifi'));

async function open(what) { await call('open', { what }); window.close(); }

function slider(id, method, out) {
  const input = $(id);
  let timer = null;
  input.addEventListener('input', () => {
    dragging = true;
    paint(input, +input.value); $(out).textContent = input.value + '%';
    clearTimeout(timer);
    timer = setTimeout(async () => { await call(method, { pct: +input.value }); dragging = false; }, 90);
  });
}
slider('vol', 'volume', 'vol-out');
slider('bright', 'brightness', 'bright-out');
$('mute').addEventListener('click', async () => { st = await call('mute', { on: !st.muted }); render(); });
$('output').addEventListener('click', () => open('sound'));
$('notifs').addEventListener('click', () => open('notifications'));
$('b-settings').addEventListener('click', () => open('settings'));
$('b-lock').addEventListener('click', () => open('lock'));
$('b-power').addEventListener('click', () => open('power'));
document.querySelectorAll('[data-media]').forEach((b) => b.addEventListener('click', async () => { st = await call('media', { cmd: b.dataset.media }); render(); }));
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') window.close(); });

async function refresh() { st = await call('state'); render(); }
on('shown', () => { $('wifi').hidden = true; $('tiles').hidden = false; picked = null; const q = $('qs'); q.classList.remove('opening'); void q.offsetWidth; q.classList.add('opening'); refresh(); });
setInterval(() => { if (document.hasFocus() && !dragging) refresh(); }, 3000);  // keep it live while it's open
refresh();
