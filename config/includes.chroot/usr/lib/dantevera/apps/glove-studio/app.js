// Glove Studio: live glove view + gesture mapping editor.
const { el, toast } = DV;
const $ = (id) => document.getElementById(id);

let cfg = null;          // {device, hold_ms, grab, mappings:[{key,name,tap,hold,enabled}]}
let presets = [];
let recordTarget = null; // index of the gesture being re-recorded, or 'new'
let saveTimer = null;
const CUSTOM = '__custom__';

// ---------------------------------------------------------------- saving
function scheduleSave() {
  $('saved').textContent = 'Saving…';
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    try {
      await DV.call('save', { config: cfg });
      $('saved').textContent = 'Saved · active now';
    } catch (e) {
      $('saved').textContent = '';
      toast('Couldn’t save: ' + e.message);
    }
  }, 450);
}

// ---------------------------------------------------------------- action picker
function actionPicker(which, value, onChange) {
  const known = presets.find((p) => p.command === (value || ''));
  const select = el('select', { 'aria-label': which + ' action' },
    presets.map((p) => el('option', { value: p.command, selected: known && known.command === p.command }, p.label)),
    el('option', { value: CUSTOM, selected: !known }, 'Custom command…'));
  const input = el('input', { class: 'mono', value: known ? '' : value || '', placeholder: 'Type a command, e.g. notify-send Hi', 'aria-label': which + ' command' });
  input.hidden = !!known;
  select.addEventListener('change', () => {
    if (select.value === CUSTOM) { input.hidden = false; input.focus(); onChange(input.value); }
    else { input.hidden = true; onChange(select.value); }
  });
  input.addEventListener('input', () => onChange(input.value));
  return el('div', { class: 'action' }, el('span', { class: 'which' }, which), select, input);
}

// ---------------------------------------------------------------- gesture list
function render() {
  const list = $('list');
  list.replaceChildren();
  $('empty').hidden = cfg.mappings.length > 0;
  cfg.mappings.forEach((m, i) => {
    const toggle = el('button', { class: 'switch' + (m.enabled ? ' on' : ''), 'aria-pressed': String(m.enabled), 'aria-label': 'Enable ' + (m.name || m.key) },
      el('span'));
    toggle.addEventListener('click', () => { m.enabled = !m.enabled; scheduleSave(); render(); });

    const name = el('input', { value: m.name, placeholder: 'Name this gesture', 'aria-label': 'Gesture name' });
    name.addEventListener('input', () => { m.name = name.value; scheduleSave(); });
    const keyBtn = el('button', { class: 'keybtn' + (recordTarget === i ? ' waiting' : ''), title: 'Click, then press a glove button to change it' },
      recordTarget === i ? 'press a glove button…' : m.key);
    keyBtn.addEventListener('click', () => startRecording(i));

    const tap = actionPicker('Tap', m.tap, (v) => { m.tap = v; scheduleSave(); });
    const hold = actionPicker('Hold', m.hold, (v) => { m.hold = v; scheduleSave(); });

    const test = el('button', { class: 'icon small', title: 'Try the tap action now', 'aria-label': 'Try ' + (m.name || m.key) }, '▶');
    test.addEventListener('click', async () => {
      const r = await DV.call('test', { command: m.tap });
      toast(r.ran ? 'Ran: ' + r.ran : 'This gesture has no tap action');
    });
    const del = el('button', { class: 'icon small danger', title: 'Delete gesture', 'aria-label': 'Delete ' + (m.name || m.key) }, '✕');
    del.addEventListener('click', () => {
      cfg.mappings.splice(i, 1);
      scheduleSave(); render();
      toast('Gesture deleted');
    });

    list.append(el('div', { class: 'card gesture' + (m.enabled ? '' : ' off'), 'data-key': m.key },
      toggle, el('div', { class: 'name' }, name, keyBtn), tap, hold, el('div', { class: 'tools' }, test, del)));
  });
}

// ---------------------------------------------------------------- recording
async function startRecording(target) {
  recordTarget = target;
  $('record').classList.add('recording');
  await DV.call('record', { on: true });
  toast('Press a button on your glove…');
  render();
}

function finishRecording(key) {
  $('record').classList.remove('recording');
  if (recordTarget === 'new' || recordTarget === null) {
    const existing = cfg.mappings.findIndex((m) => m.key === key);
    if (existing >= 0) { toast(key + ' is already a gesture'); flash(key); }
    else {
      cfg.mappings.push({ key, name: 'New gesture', tap: 'playerctl play-pause', hold: '', enabled: true });
      toast('Added ' + key + ' — give it a name and pick its actions');
    }
  } else {
    cfg.mappings[recordTarget].key = key;
    toast('Gesture now uses ' + key);
  }
  recordTarget = null;
  scheduleSave(); render();
}

// ---------------------------------------------------------------- live view
const BARS = 28;
const barHeights = Array(BARS).fill(4);
const barHot = Array(BARS).fill(false);
function pushBar(height, hot) {
  barHeights.shift(); barHeights.push(height);
  barHot.shift(); barHot.push(hot);
  const bars = $('bars');
  if (!bars.children.length) for (let i = 0; i < BARS; i++) bars.append(el('span'));
  [...bars.children].forEach((b, i) => { b.style.height = barHeights[i] + 'px'; b.classList.toggle('hot', barHot[i]); });
}
setInterval(() => pushBar(4 + Math.random() * 4, false), 900);

function flash(key) {
  document.querySelectorAll(`.gesture[data-key="${key}"]`).forEach((row) => {
    row.classList.add('flash');
    setTimeout(() => row.classList.remove('flash'), 700);
  });
}

function describe(key, heldMs) {
  const m = cfg && cfg.mappings.find((x) => x.key === key);
  if (!m) return 'not mapped yet — press Record gesture to use it';
  const isHold = heldMs >= cfg.hold_ms && m.hold;
  const cmd = isHold ? m.hold : m.tap;
  const p = presets.find((x) => x.command === cmd);
  const what = p ? p.label : cmd || 'nothing';
  return `${m.name || key} · ${isHold ? 'hold' : 'tap'} ${(heldMs / 1000).toFixed(2)} s → ${what}`;
}

DV.on('input', (e) => {
  const glove = document.querySelector('.glove');
  if (e.action === 'down') {
    glove.classList.add('pressed');
    $('last-key').textContent = e.key;
    $('last-what').textContent = 'pressed…';
    pushBar(36, true);
    flash(e.key);
  } else {
    glove.classList.remove('pressed');
    $('last-what').textContent = describe(e.key, e.held_ms || 0);
  }
});
DV.on('recorded', (e) => finishRecording(e.key));
DV.on('status', (s) => setStatus(s.connected, s.error));

function setStatus(name, error) {
  const st = $('status');
  st.classList.toggle('on', !!name);
  st.lastElementChild.textContent = name ? 'Connected' : (error || 'Glove not connected');
  $('device-name').textContent = name || '';
}

// ---------------------------------------------------------------- settings
function renderSettings(devices) {
  const sel = $('device');
  const opts = new Set([cfg.device, ...devices]);
  sel.replaceChildren(...[...opts].map((d) => el('option', { value: d, selected: d === cfg.device }, d === cfg.device ? `${d}` : d)));
  sel.onchange = () => { cfg.device = sel.value; scheduleSave(); };
  $('hold').value = cfg.hold_ms;
  $('hold-val').textContent = (cfg.hold_ms / 1000).toFixed(2) + ' s';
  $('hold').oninput = () => { cfg.hold_ms = +$('hold').value; $('hold-val').textContent = (cfg.hold_ms / 1000).toFixed(2) + ' s'; scheduleSave(); };
  const g = $('grab');
  g.classList.toggle('on', cfg.grab);
  g.setAttribute('aria-pressed', String(cfg.grab));
  g.onclick = () => { cfg.grab = !cfg.grab; renderSettings(devices); scheduleSave(); };
}

// ---------------------------------------------------------------- start
$('record').addEventListener('click', () => startRecording('new'));
$('add').addEventListener('click', () => startRecording('new'));

(async function init() {
  const s = await DV.call('state');
  cfg = s.config; presets = s.presets;
  setStatus(s.connected);
  renderSettings(s.devices);
  render();
  pushBar(4, false);
  $('saved').textContent = '';
})();
