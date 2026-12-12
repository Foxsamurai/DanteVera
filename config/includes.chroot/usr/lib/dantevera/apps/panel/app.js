const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
let st = null, dragging = false;

const TILES = [
  ['wifi', 'Wi-Fi', 'wifi', 'wifi'], ['bt', 'Bluetooth', 'bluetooth', 'bt'], ['airplane', 'Airplane mode', 'airplane'],
  ['nightlight', 'Night light', 'night', 'display'], ['dnd', 'Do not disturb', 'bell'], ['mic', 'Microphone', 'mic', 'sound'],
  ['awake', 'Stay awake', 'awake'], ['profile', 'Power mode', 'power', 'power-settings'], ['shot', 'Screenshot', 'look'],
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
  return t[key] ? 'On' : 'Off';
}

function render() {
  const b = st.battery;
  $('bat').textContent = b ? `${b.percent}% · ${b.status === 'Charging' ? 'charging' : b.status === 'Full' ? 'full' : 'on battery'}` : '';
  const tiles = $('tiles');
  tiles.innerHTML = '';
  TILES.forEach(([key, name, icon, more]) => {
    const isOn = key === 'profile' ? st.profile && st.profile !== 'balanced' : key === 'shot' ? false : st.toggles[key];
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
  if (more) return open(more.dataset.more);
  try {
    if (key === 'shot') return open('screenshot');
    if (key === 'profile') { if (st.profile) st = await call('profile', { profile: NEXT[st.profile] || 'balanced' }); }
    else st = await call('toggle', { key, on: !st.toggles[key] });
    render();
  } catch (err) { toast(err.message); }
}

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
on('shown', () => { const q = $('qs'); q.classList.remove('opening'); void q.offsetWidth; q.classList.add('opening'); refresh(); });
setInterval(() => { if (document.hasFocus() && !dragging) refresh(); }, 3000);  // keep it live while it's open
refresh();
