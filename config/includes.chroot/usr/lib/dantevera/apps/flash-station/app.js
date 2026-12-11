// Flash Station: pick a board, pick firmware, flash it, watch the serial output.
const { el, toast } = DV;
const $ = (id) => document.getElementById(id);

const state = { ports: [], port: null, chip: null, firmware: [], fw: null, flashing: false, monitor: false };
const ring = DV.ring(190, 13);
$('ring-slot').append(ring.node);
ring.set(0, 'Ready', 'pick a board and firmware');

// ---------------------------------------------------------------- helpers
function ago(t) {
  const s = Date.now() / 1000 - t;
  if (s < 90) return 'just now';
  if (s < 3600) return Math.round(s / 60) + ' min ago';
  if (s < 86400) return Math.round(s / 3600) + ' h ago';
  return Math.round(s / 86400) + ' d ago';
}
const kb = (n) => (n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.round(n / 1024) + ' KB');

function log(line, cls) {
  const box = $('log');
  const atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
  box.append(el('div', { class: cls || '' }, line));
  while (box.children.length > 800) box.firstChild.remove();
  if (atBottom) box.scrollTop = box.scrollHeight;
}

function updateSteps() {
  const s1 = !!state.port, s2 = !!state.fw;
  $('step1').className = s1 ? 'done' : 'now';
  $('step2').className = s2 ? 'done' : s1 ? 'now' : '';
  $('step3').className = s1 && s2 ? 'now' : '';
  $('flash').disabled = !(s1 && s2) || state.flashing;
}

// ---------------------------------------------------------------- board
async function loadPorts() {
  try {
    state.ports = await DV.call('ports');
  } catch (e) { toast(e.message); state.ports = []; }
  const sel = $('port');
  if (!state.ports.length) {
    sel.replaceChildren(el('option', { value: '' }, 'No board found'));
    state.port = null;
    $('board-info').textContent = 'Plug in a board with a USB cable, then press Refresh.';
  } else {
    if (!state.ports.find((p) => p.port === state.port)) state.port = state.ports[0].port;
    sel.replaceChildren(...state.ports.map((p) => el('option', { value: p.port, selected: p.port === state.port }, `${p.port} · ${p.description}`)));
    showBoard();
  }
  updateSteps();
}

function showBoard() {
  const p = state.ports.find((x) => x.port === state.port);
  $('board-info').textContent = p ? p.guess : '';
  const pill = $('chip-pill');
  pill.hidden = !state.chip;
  if (state.chip) {
    pill.classList.add('on');
    pill.lastElementChild.textContent = [state.chip.chip, state.chip.flash && state.chip.flash + ' flash'].filter(Boolean).join(' · ');
  }
}

$('port').addEventListener('change', () => { state.port = $('port').value; state.chip = null; showBoard(); updateSteps(); });
$('refresh').addEventListener('click', loadPorts);
$('identify').addEventListener('click', async () => {
  if (!state.port) return toast('Plug in a board first');
  const b = $('identify');
  b.disabled = true; b.textContent = 'Asking the board…';
  setMonitorButton(false);
  try {
    state.chip = await DV.call('identify', { port: state.port });
    showBoard();
    toast('Found ' + (state.chip.chip || 'a board'));
  } catch (e) { toast(e.message); }
  b.disabled = false; b.textContent = 'Identify chip';
});

// ---------------------------------------------------------------- firmware
async function loadFirmware() {
  state.firmware = await DV.call('firmware');
  renderFirmware();
}
function renderFirmware() {
  const list = $('fw-list');
  list.replaceChildren();
  $('fw-count').textContent = state.firmware.length ? state.firmware.length + ' found' : '';
  if (!state.firmware.length) {
    list.append(el('div', { class: 'empty-fw' }, 'No firmware files found yet. Build one with PlatformIO, or type the path to a .bin file below.'));
  }
  state.firmware.forEach((f) => {
    const b = el('button', { class: 'fw' + (state.fw && state.fw.path === f.path ? ' selected' : ''), title: f.path },
      el('b', {}, f.name), el('span', { class: 'meta' }, `${f.detail} · ${kb(f.size)} · ${ago(f.mtime)}`));
    b.addEventListener('click', () => chooseFirmware(f));
    list.append(b);
  });
}
function chooseFirmware(f) {
  state.fw = f;
  $('offset').value = f.offset;
  renderFirmware(); updateSteps();
  ring.set(0, 'Ready', f.name);
}
$('fw-use').addEventListener('click', async () => {
  const path = $('fw-path').value.trim();
  if (!path) return;
  try {
    const f = await DV.call('check_file', { path });
    chooseFirmware({ ...f, detail: 'chosen by path', mtime: Date.now() / 1000 });
  } catch (e) { toast(e.message); }
});

// ---------------------------------------------------------------- flashing
$('flash').addEventListener('click', async () => {
  if (!state.port || !state.fw) return;
  state.flashing = true; updateSteps();
  $('cancel').hidden = false;
  setMonitorButton(false);
  ring.set(0, '0%', 'connecting');
  log(`── Flashing ${state.fw.name} to ${state.port} ──`, 't');
  try {
    await DV.call('flash', { port: state.port, path: state.fw.path, offset: $('offset').value.trim(), baud: +$('baud').value, erase: $('erase').checked });
  } catch (e) {
    toast(e.message);
    state.flashing = false; updateSteps(); $('cancel').hidden = true;
  }
});
$('cancel').addEventListener('click', () => DV.call('cancel'));

DV.on('flash_log', (line) => log(line, /Writing at|Wrote/.test(line) ? 'hl' : /error|fail|fatal/i.test(line) ? 'err' : ''));
DV.on('flash_progress', (pct) => ring.set(pct, Math.round(pct) + '%', 'writing'));
DV.on('flash_done', (r) => {
  state.flashing = false; updateSteps(); $('cancel').hidden = true;
  if (r.ok) { ring.set(100, '✓', `done in ${r.seconds} s`); toast('Flashed! The board is restarting.'); }
  else { ring.set(0, '!', 'didn’t finish'); toast('Flashing failed — see the log. Tip: hold BOOT, tap RESET, try again.'); }
  loadHistory();
});

// ---------------------------------------------------------------- serial monitor
function setMonitorButton(on) {
  state.monitor = on;
  $('mon').textContent = on ? 'Disconnect' : 'Connect';
  $('mon').classList.toggle('live', on);
}
$('mon').addEventListener('click', async () => {
  try {
    if (state.monitor) { await DV.call('monitor_stop'); setMonitorButton(false); log('── disconnected ──', 't'); }
    else {
      if (!state.port) return toast('Plug in a board first');
      await DV.call('monitor_start', { port: state.port, baud: +$('mon-baud').value });
      setMonitorButton(true); log(`── ${state.port} at ${$('mon-baud').value} baud ──`, 't');
    }
  } catch (e) { toast(e.message); }
});
$('clear').addEventListener('click', () => $('log').replaceChildren());
$('send-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const v = $('send').value;
  if (!v) return;
  try { await DV.call('monitor_send', { text: v }); $('send').value = ''; } catch (e) { toast(e.message); }
});
DV.on('serial', (line) => log(line));

// ---------------------------------------------------------------- history
async function loadHistory() {
  const h = await DV.call('history');
  const box = $('history');
  box.replaceChildren();
  if (!h.length) { box.append(el('div', { class: 'muted', style: 'font-size:13px' }, 'Nothing flashed yet.')); return; }
  h.slice(0, 3).forEach((x) => box.append(el('div', { class: 'card h' },
    el('span', { class: x.ok ? 'ok' : 'bad' }, x.ok ? '✓' : '✕'), el('b', {}, x.name),
    el('span', { class: 'muted' }, `${x.port} · ${x.seconds} s`), el('span', { class: 'when' }, ago(x.when)))));
}

(async function init() {
  await Promise.all([loadPorts(), loadFirmware(), loadHistory()]);
  if (state.firmware[0]) chooseFirmware(state.firmware[0]);
  setInterval(() => { if (!state.flashing) loadPorts(); }, 4000);
})();
