const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);

let state = null;
let busy = false;
let waiting = false;
let look = false;
let working = null;
let draft = {};
const runs = {};
const counts = { cmds: 0, wait: 0, shots: 0 };

const SUGGESTIONS = [
  ['settings', 'Why is my computer slow right now?'],
  ['look', 'Look at my screen and tell me what went wrong'],
  ['games', 'Help me get a Windows game running'],
  ['files', 'Write a script that backs up my Documents every night'],
];
const VERBS = { run_command: 'Run', read_file: 'Read', write_file: 'Write', list_files: 'List', look_at_screen: 'Look', lab_action: 'Action', remember: 'Remembered' };
const MODE_NOTES = {
  careful: 'Looking around runs on its own. Every change asks first. sudo, deleting and disks always ask.',
  trusted: 'Everyday changes run on their own. sudo, deleting, disks and system settings still ask.',
};

/* ---------------------------------------------------------------- state */
const normal = (m) => (m && !m.includes(':') ? m + ':latest' : m);
const shortPath = (p) => (p || '').replace(/^\/home\/[^/]+/, '~').replace(/^\/root/, '~');

const CLOUD = {
  gemini: { name: 'Gemini', about: 'Google’s Gemini, free with a Google account. Much smarter and faster than a model on this computer. On the free tier, Google may use what you send (chats and screenshots) to improve its products, and there’s a limit per minute and per day.' },
  groq: { name: 'Groq', about: 'Groq runs large open models very fast, free with an account. There’s a limit per minute and per day, and most of its models can’t see screenshots.' },
};

function ready() {
  const s = state.settings, e = state.engine;
  if (s.provider === 'ollama') return e.installed && e.running && e.models.includes(normal(s.model));
  if (s.provider === 'anthropic') return s.has_key;
  if (CLOUD[s.provider]) return s.has_key && !!s.model;
  if (s.provider === 'auto') return !!s.auto && (s.auto.local_ready || s.auto.cloud_ready);
  return !!s.model;
}
// The chosen model runs on this computer, but isn't (or not whole) on its disk
function missing() {
  const s = state.settings, e = state.engine;
  return s.provider === 'ollama' && e.running && !e.models.includes(normal(s.model));
}
function where() {
  const p = state.settings.provider;
  if (p === 'auto') return 'Auto · ' + CLOUD[state.settings.auto?.cloud || 'gemini'].name + ' + this computer';
  return p === 'ollama' ? 'this computer' : p === 'anthropic' ? 'Claude · cloud' : CLOUD[p] ? CLOUD[p].name + ' · cloud' : 'your server';
}

async function refresh() {
  state = await call('state');
  const s = state.settings;
  $('r-model').textContent = s.provider === 'auto' ? 'Auto' : s.model || (s.provider === 'anthropic' ? 'Claude' : '—');
  $('r-where').textContent = where() + (missing() ? ' · not downloaded' : '');
  const v = $('r-vision');
  v.textContent = state.vision == null ? '—' : state.vision ? 'yes' : 'no';
  v.className = state.vision ? 'yes' : state.vision === false ? 'no' : '';
  $('r-ram').textContent = state.ram_gb ? state.ram_gb.toFixed(1) + ' GB' : '—';
  $('workspace').textContent = shortPath(state.workspace);
  document.querySelectorAll('.seg').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === s.mode)));
  $('mode-note').textContent = s.mode === 'trusted' ? 'Trusted' : 'Careful';
  $('mode-btn').textContent = s.mode === 'trusted' ? 'Trusted' : 'Careful';
  $('mode-btn').classList.toggle('trusted', s.mode === 'trusted');
  $('mode-btn').title = MODE_NOTES[s.mode] || MODE_NOTES.careful;
  if (document.body.classList.contains('empty')) hello();
  renderSetup();
  showSpeech(state.speech);
  setBusy(state.busy);
  return state;
}

function setStatus(text, led) {
  $('status').textContent = text;
  $('status-led').className = 'led' + (led ? ' ' + led : '');
}

function setBusy(b) {
  busy = b;
  $('send').hidden = b;
  $('stop').hidden = !b;
  $('lens').classList.toggle('working', b && !waiting);
  if (!b) {
    waiting = false;
    if (ready()) setStatus('Ready', 'on'); else setStatus('Needs setup', 'amber');
  }
}

function updateCounts() {}  // (the old side panel counted these; kept for the calls below)

/* ---------------------------------------------------------------- setup banner */
function renderSetup() {
  const box = $('setup');
  box.innerHTML = '';
  const s = state.settings, e = state.engine;
  let title, text, btn;
  if (s.provider === 'ollama' && !e.installed) {
    title = 'Install the engine';
    text = 'Vera runs on Ollama, so your chats stay on this computer. Installing opens a terminal and asks for your password.';
    btn = el('button', { class: 'amber', onclick: async () => { await call('install_engine'); toast('Follow the terminal, then come back'); } }, 'Install');
  } else if (s.provider === 'ollama' && !e.running) {
    title = 'Engine stopped';
    text = 'Start it in a terminal with: ollama serve (or restart the computer).';
    btn = el('button', { onclick: refresh }, 'Check again');
  } else if (e.pulling) {
    title = `Downloading ${e.pulling}`;
    text = 'Keep this window open and the computer on until it’s done.';
    btn = el('button', { onclick: openSettings }, 'Show');
  } else if ((s.provider === 'ollama' || s.provider === 'auto') && (e.broken || (e.unfinished && !e.models.includes(normal(s.model))))) {
    title = `The download of ${s.model} was cut off`;
    text = (e.broken ? 'The model is broken, so Vera can’t use it. This removes it and downloads it again.' : 'Vera can’t use the model until it’s all there.')
      + ' Keep the computer on until it’s done.';
    btn = el('button', { class: 'amber', onclick: () => pull(s.model) }, e.broken ? 'Download again' : 'Finish download');
  } else if (missing()) {
    title = `Download ${s.model}`;
    text = `This computer has ${state.ram_gb} GB of memory, so the best fit is ${state.recommended_note}.`;
    btn = el('button', { class: 'amber', onclick: () => pull(s.model) }, 'Download');
  } else if (s.provider === 'auto' && s.auto && !s.auto.local_ready && !s.auto.cloud_ready) {
    title = 'Auto needs a brain';
    text = 'Set up the cloud key (choose Gemini in Settings first) or download a model for this computer.';
    btn = el('button', { class: 'amber', onclick: openSettings }, 'Settings');
  } else if (CLOUD[s.provider] && !s.has_key) {
    title = CLOUD[s.provider].name + ' key needed';
    text = 'Get a free key and paste it in Settings.';
    btn = el('button', { class: 'amber', onclick: openSettings }, 'Add key');
  } else if (s.provider === 'anthropic' && !s.has_key) {
    title = 'Anthropic API key needed';
    text = 'Vera will use Claude in the cloud. The key is stored only on this computer.';
    btn = el('button', { class: 'amber', onclick: openSettings }, 'Add key');
  }
  box.hidden = !title;
  if (title) box.append(el('span', { class: 'led amber' }), el('div', { class: 'grow' }, el('b', {}, title), el('span', {}, text)), btn);
}

/* ---------------------------------------------------------------- log */
const chat = $('chat');
function scroll() { chat.scrollTop = chat.scrollHeight; }

function lensMark(cls) {
  const m = $('lens').cloneNode(true);
  m.removeAttribute('id');
  m.setAttribute('class', cls);
  return m;
}

function greeting() {
  const h = new Date().getHours();
  const part = h < 5 ? 'Up late' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
  const name = state && state.user;
  return name ? `${part}, ${name}` : part;
}

function hello() {
  document.body.classList.add('empty');
  chat.innerHTML = '';
  chat.append(el('div', { class: 'hello' }, lensMark('mark'), el('h2', {}, greeting()),
    el('p', {}, 'Ask about this computer, your files or your code. Press Look to show Vera your screen.')));
  renderSuggestions(true);
}

function renderSuggestions(show) {
  const box = $('suggest');
  box.innerHTML = '';
  if (!show) return;
  SUGGESTIONS.forEach(([ic, t]) => box.append(el('button', { type: 'button', onclick: () => { if (t.startsWith('Look')) setLook(true); send(t); } }, dvIcon(ic, 16), el('span', {}, t))));
}

function clearHello() {
  const h = chat.querySelector('.hello');
  if (h) h.remove();
  document.body.classList.remove('empty');
  renderSuggestions(false);
}

function row(kind, content) {
  clearHello();
  const r = kind === 'vera'
    ? el('div', { class: 'msg vera' }, lensMark('avatar'), el('div', { class: 'text' }, content))
    : el('div', { class: 'msg ' + kind }, content);
  chat.append(r);
  scroll();
  return r;
}

function addUser(text, looked) {
  row('user', [text, looked ? el('div', { class: 'looked' }, dvIcon('look', 13), 'Screenshot attached') : null]);
  if (looked) { counts.shots++; updateCounts(); }
}
// An answer being written: shown as it arrives, then replaced by the finished one.
let live = null;
function addDelta(t) {
  if (!live) { showWorking(false); live = { text: '', row: row('vera', el('div')) }; live.row.classList.add('writing'); }
  live.text += t;
  const box = live.row.querySelector('.text');
  box.innerHTML = '';
  box.append(MD.render(live.text));
  scroll();
}
function addAssistant(text, by) {
  let r;
  if (live) {
    r = live.row; r.classList.remove('writing');
    const box = r.querySelector('.text');
    box.innerHTML = '';
    box.append(MD.render(text));
    live = null;
  } else {
    r = row('vera', MD.render(text));
  }
  if (by) r.querySelector('.text').append(el('div', { class: 'by' }, by));
  scroll();
}
function addError(text) { row('error', text); }

function showWorking(on) {
  if (on && !working) {
    clearHello();
    working = el('div', { class: 'thinking-dots', 'aria-label': 'Vera is working' }, el('i'), el('i'), el('i'));
    chat.append(working);
    setStatus('Working', 'amber');
    scroll();
  } else if (!on && working) {
    working.remove();
    working = null;
  }
}

function addRun(t) {
  const state = el('span', { class: 'state' }, 'Running');
  const card = el('div', { class: 'run running' },
    el('div', { class: 'head' }, el('span', { class: 'verb' }, t.name === 'delegate' ? t.label : VERBS[t.name] || 'Tool'), el('code', { title: t.detail || '' }, t.detail || t.label), el('span', { class: 'led amber' }), state),
    t.name === 'run_command' && t.label && t.label !== 'Run a command' ? el('div', { class: 'why' }, t.label) : null);
  runs[t.id] = card;
  chat.append(card);
  if (t.name === 'run_command') { counts.cmds++; updateCounts(); }
  setStatus((VERBS[t.name] || 'Tool') + ': ' + (t.detail || t.label).slice(0, 40), 'amber');
  scroll();
}

function updateRun(u) {
  const card = runs[u.id];
  if (!card) return;
  card.className = 'run ' + u.status;
  card.querySelector('.state').textContent = { done: 'Done', failed: 'Failed', denied: 'Not allowed' }[u.status] || u.status;
  card.querySelector('.led').className = 'led ' + (u.status === 'done' ? 'on' : 'red');
  if (u.output) {
    const lines = u.output.split('\n').length;
    card.append(el('details', { open: lines <= 8 }, el('summary', {}, `Output · ${lines} line${lines === 1 ? '' : 's'}`), el('pre', {}, u.output)));
  }
  scroll();
}

function addApproval(a) {
  const danger = a.level === 'danger';
  waiting = true;
  counts.wait++; updateCounts();
  const answer = async (allow, remember) => {
    card.querySelectorAll('button').forEach((b) => (b.disabled = true));
    await call('approve', { id: a.id, allow, remember });
  };
  const card = el('div', { class: 'approval' + (danger ? ' danger' : ''), id: 'ap-' + a.id, role: 'alertdialog', 'aria-label': a.title },
    el('div', { class: 'bar-head' }, el('b', {}, danger ? 'This one is risky. Allow it?' : 'Vera would like to do this'), el('span', {}, { command: 'Command', write: 'Change a file', read: 'Read a private file', screen: 'See your screen', lab: 'Lab action' }[a.kind] || a.kind)),
    el('div', { class: 'what' }, a.detail),
    danger ? el('div', { class: 'warn' }, 'This can change your system or delete data. Allow it only if you understand it.') : null,
    el('div', { class: 'keys' },
      el('button', { class: danger ? 'primary' : 'amber', onclick: () => answer(true, false) }, danger ? 'Allow once' : 'Allow'),
      danger ? null : el('button', { onclick: () => answer(true, true), title: 'Don’t ask again for this exact thing in this chat' }, 'Allow for this chat'),
      el('button', { onclick: () => answer(false, false) }, 'Deny')),
    el('div', { class: 'result' }));
  chat.append(card);
  setStatus('Waiting for you', 'amber');
  $('lens').classList.remove('working');
  scroll();
  card.querySelector('.keys button').focus({ preventScroll: true });
}

function resolveApproval(d) {
  const card = $('ap-' + d.id);
  if (!card) return;
  waiting = false;
  counts.wait = Math.max(0, counts.wait - 1); updateCounts();
  card.classList.add('resolved');
  const r = card.querySelector('.result');
  r.textContent = d.allowed ? 'Allowed' : 'Denied';
  r.style.color = d.allowed ? 'var(--ok)' : 'var(--accent-hi)';
  if (busy) { setStatus('Working', 'amber'); $('lens').classList.add('working'); }
}

/* ---------------------------------------------------------------- sending */
// Look: off → whole screen → an area you drag → off. Vera steps aside while the picture is taken.
const LOOK_LABEL = { false: 'Look', true: 'Look: screen', area: 'Look: area' };
function setLook(v) {
  look = v;
  $('look').setAttribute('aria-pressed', String(!!v));
  $('look').lastChild.textContent = LOOK_LABEL[v];
  $('look').title = v === 'area' ? 'When you send, drag a box around what Vera should look at (up close)'
    : v ? 'Your screen is attached when you send' : 'Attach your screen (click again to pick just an area)';
}

// handed: a question from an "Ask Vera" button or the coat. It leaves what you're typing alone and never takes a screenshot.
async function send(text, handed = false) {
  text = (text ?? $('input').value).trim();
  const shot = handed ? false : look;
  if (!text || busy) return;
  if (!ready()) { toast('Finish setting Vera up first'); openSettings(); return; }
  if (!handed) { $('input').value = ''; autosize(); }
  setBusy(true);
  try {
    const r = await call('send', { text, look: shot });
    addUser(text, r.looked);
    if (shot && !r.looked) addError(shot === 'area' ? 'No area was picked, so Vera didn’t see your screen.' : 'Couldn’t take a screenshot, so Vera didn’t see your screen.');
  } catch (e) {
    addError(e.message);
    setBusy(false);
  }
  if (!handed) setLook(false);
}

on('thinking', (d) => showWorking(d.on));
on('delta', (d) => addDelta(d.text));
on('assistant', (d) => { showWorking(false); addAssistant(d.text, d.by); });
on('brain', (d) => { $('r-model').textContent = 'Auto · ' + (d.brain === 'cloud' ? d.label : 'this computer'); $('open-settings').title = 'Using ' + d.label + ': ' + d.reason; });
on('notice', (d) => { showWorking(false); const n = el('div', { class: 'notice' }, d.text); chat.append(n); scroll(); });
on('tool', (t) => { showWorking(false); addRun(t); });
on('tool_update', updateRun);
on('approval', (a) => { showWorking(false); addApproval(a); });
on('approval_done', resolveApproval);
on('error', (d) => addError(friendly(d.text)));
on('done', () => { showWorking(false); if (live) { live.row.classList.remove('writing'); live = null; } setBusy(false); $('input').focus(); pendingAsk(); });
on('ask', () => pendingAsk());

function friendly(t) {
  if (/Couldn't reach/.test(t)) return t + ' Is the engine running? Check Change model.';
  if (/not found/.test(t) && /model/.test(t)) return 'That model isn’t downloaded yet. Open Change model to download it.';
  return t;
}

/* ---------------------------------------------------------------- composer */
const input = $('input');
function autosize() { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 160) + 'px'; }
input.addEventListener('input', autosize);
input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
$('composer').addEventListener('submit', (e) => { e.preventDefault(); send(); });
$('look').addEventListener('click', () => setLook(look === false ? true : look === true ? 'area' : false));

/* ---------------------------------------------------------------- talk (voice typing) */
let talking = false;
$('talk').addEventListener('click', async () => {
  const btn = $('talk');
  if (!talking) {
    const r = await call('talk', { start: true });
    if (!r.ready) { toast('Setting up voice typing first: follow the terminal'); return; }
    talking = true;
    btn.setAttribute('aria-pressed', 'true');
    btn.lastChild.textContent = 'Stop';
    setStatus('Listening', 'red');
  } else {
    talking = false;
    btn.setAttribute('aria-pressed', 'false');
    btn.lastChild.textContent = 'Talk';
    setStatus('Writing it down', 'amber');
    const r = await call('talk', { start: false });
    setBusy(busy);
    if (r.text) { input.value = (input.value ? input.value + ' ' : '') + r.text; autosize(); input.focus(); }
    else toast('Didn’t catch that');
  }
});

/* ---------------------------------------------------------------- voice (answers read aloud) */
let speaking = false;
function showSpeech(s) {
  $('speech-on').checked = s.on;
  $('mute').hidden = !s.on;
  $('mute').setAttribute('aria-pressed', String(s.muted));
  $('mute').lastChild.textContent = s.muted ? 'Muted' : 'Voice';
  $('mute').title = s.muted ? 'Vera is muted. Click to hear her answers again' : 'Vera reads her answers aloud. Click to mute her';
  $('speech-note').textContent = !s.on ? '' : !s.ready ? 'Not set up yet: follow the terminal, or press Set up again.' : s.muted ? 'Muted right now.' : 'Ready.';
  $('speech-test').disabled = !s.on || !s.ready || s.muted;
  $('speech-setup').hidden = !s.on;
}
async function setSpeech(change) {
  const s = await call('speech', change);
  showSpeech(s);
  if (change.on && !s.ready) toast('Setting up Vera’s voice: follow the terminal');
}
$('speech-on').addEventListener('change', (e) => setSpeech({ on: e.target.checked }));
$('speech-setup').addEventListener('click', () => call('setup_voice'));
$('speech-test').addEventListener('click', () => call('test_voice'));
$('mute').addEventListener('click', () => setSpeech({ muted: $('mute').getAttribute('aria-pressed') !== 'true' }));
$('hush').addEventListener('click', () => call('hush'));
on('speaking', (d) => { speaking = d.on; $('hush').hidden = !d.on; });
window.addEventListener('focus', async () => { if (state) showSpeech(await call('speech')); });  // dantevera-say may have changed it

$('stop').addEventListener('click', async () => { await call('stop'); setStatus('Stopping', 'amber'); });
$('new-chat').addEventListener('click', async () => {
  await call('new_chat');
  Object.keys(runs).forEach((k) => delete runs[k]);
  counts.cmds = counts.wait = counts.shots = 0; updateCounts();
  hello();
  setBusy(false);
});
document.addEventListener('keydown', (e) => {
  if (e.ctrlKey && e.key.toLowerCase() === 'n') { e.preventDefault(); $('new-chat').click(); return; }
  if (e.key === 'Escape' && !$('chats').hidden) { $('chats').hidden = true; return; }
  if (e.key === 'Escape' && !$('mode-menu').hidden) modeMenu(false);
  else if (e.key === 'Escape' && !$('drawer').hidden) closeSettings();
  else if (e.key === 'Escape' && busy) $('stop').click();
  else if (e.key === 'Escape' && speaking) $('hush').click();
});

/* ---------------------------------------------------------------- permission switch */
function modeMenu(open) {
  $('mode-menu').hidden = !open;
  $('mode-btn').setAttribute('aria-expanded', String(open));
}
$('mode-btn').addEventListener('click', (e) => { e.stopPropagation(); modeMenu($('mode-menu').hidden); });
document.addEventListener('click', (e) => { if (!e.target.closest('.mode-wrap')) modeMenu(false); });
document.querySelectorAll('.seg').forEach((b) => b.addEventListener('click', async () => {
  modeMenu(false);
  if (b.dataset.mode === state.settings.mode) return;
  await call('save_settings', { settings: { mode: b.dataset.mode } });
  await refresh();
  toast(b.dataset.mode === 'trusted' ? 'Trusted: everyday changes run on their own' : 'Careful: every change asks first');
}));
$('workspace').addEventListener('click', () => call('open_workspace'));

/* ---------------------------------------------------------------- model drawer */
/* ---------------------------------------------------------------- past chats */
function when(t) {
  const d = new Date(t * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  const days = Math.floor((now - d) / 86400000);
  return days < 7 ? d.toLocaleDateString([], { weekday: 'short' }) : d.toLocaleDateString([], { month: 'short', day: 'numeric' });
}
async function openChats() {
  $('chats').hidden = false;
  const list = $('chat-list');
  list.innerHTML = '';
  const chats = await call('chats');
  if (!chats.length) { list.append(el('p', { class: 'small-text muted' }, 'No saved chats yet.')); return; }
  chats.forEach((c) => {
    const item = el('div', { class: 'chat-item' },
      el('button', { type: 'button', class: 'open', onclick: () => loadChat(c.id) }, el('span', { class: 't' }, c.title), el('span', { class: 'w' }, when(c.updated))),
      el('button', { type: 'button', class: 'ghost del', title: 'Delete this chat', 'aria-label': 'Delete ' + c.title,
        onclick: async () => { await call('delete_chat', { id: c.id }); item.remove(); } }, '×'));
    list.append(item);
  });
}
async function loadChat(id) {
  try {
    const r = await call('open_chat', { id });
    chat.innerHTML = '';
    Object.keys(runs).forEach((k) => delete runs[k]);
    if (r.transcript.length) r.transcript.forEach((m) => (m.kind === 'user' ? addUser(m.text, m.looked) : addAssistant(m.text)));
    else hello();
    $('chats').hidden = true;
    input.focus();
  } catch (e) { toast(e.message); }
}
$('chats-btn').addEventListener('click', openChats);
$('close-chats').addEventListener('click', () => { $('chats').hidden = true; });

function openSettings() {
  const s = state.settings;
  draft = { provider: s.provider, model: s.model, endpoint: s.endpoint || '', cloud: s.cloud, local: (s.models || {}).ollama };
  $('provider').value = s.provider;
  $('endpoint').value = s.endpoint || '';
  $('api-key').value = '';
  $('drawer').hidden = false;
  renderDrawer();
  call('memory').then((m) => { $('memory').value = m.text; });
}
$('save-memory').addEventListener('click', async () => { await call('memory', { text: $('memory').value }); toast('Memory saved'); });
function closeSettings() { $('drawer').hidden = true; }

function renderDrawer() {
  const p = draft.provider;
  $('ollama-box').hidden = p !== 'ollama';
  $('auto-box').hidden = p !== 'auto';
  if (p === 'auto') {
    const keys = state.settings.keys_for || [];
    const svc = draft.cloud || state.settings.cloud || (keys.includes('gemini') || !keys.includes('groq') ? 'gemini' : 'groq');
    draft.cloud = svc;
    $('auto-cloud').value = svc;
    const models = state.settings.models || {};
    $('auto-cloud-note').textContent = keys.includes(svc) && models[svc]
      ? `Key saved · uses ${models[svc]}.` : `No ${CLOUD[svc].name} key yet: pick ${CLOUD[svc].name} in “Where Vera runs”, add the free key and save, then come back to Auto.`;
    const sel = $('auto-local');
    sel.innerHTML = '';
    const have = state.engine.models || [];
    const cur = draft.local || models.ollama || state.recommended;
    draft.local = cur;
    [...new Set([cur, ...have])].forEach((m) => sel.append(el('option', { value: m, selected: m === cur }, m + (have.includes(m) || have.includes(normal(m)) ? '' : '  (not downloaded yet)'))));
    $('auto-local-note').textContent = !state.engine.installed ? 'The local engine isn’t installed: Auto will use only the cloud until it is.'
      : have.includes(normal(cur)) ? 'Ready.' : 'Saving will download it.';
    $('cloud-box').hidden = true;
    $('remote-box').hidden = true;
    return;
  }
  $('cloud-box').hidden = !CLOUD[p];
  $('remote-box').hidden = p === 'ollama' || !!CLOUD[p];
  if (CLOUD[p]) {
    $('cloud-about').textContent = CLOUD[p].about;
    const have = (state.settings.keys_for || []).includes(p);
    $('cloud-key').placeholder = have ? 'A key is saved (paste a new one to replace it)' : 'Paste your key';
    const sel = $('cloud-model');
    const list = draft.models || (state.settings.provider === p && state.settings.model ? [state.settings.model] : []);
    sel.innerHTML = '';
    list.forEach((m) => sel.append(el('option', { value: m, selected: m === draft.model }, m + (m === draft.best ? '  (best free pick)' : ''))));
    sel.disabled = !list.length;
    if (!list.length) sel.append(el('option', {}, have ? 'Press Check to load the models' : 'Check your key first'));
    return;
  }
  if (p === 'ollama') {
    const e = state.engine;
    $('engine').textContent = !e.installed ? 'The engine (Ollama) isn’t installed yet.'
      : !e.running ? 'The engine is installed but not running.'
      : `Engine running · ${e.models.length} model${e.models.length === 1 ? '' : 's'} downloaded · ${state.ram_gb} GB memory`;
    const box = $('choices');
    box.innerHTML = '';
    const pick = (id) => { draft.model = id; $('ollama-model').value = ''; renderDrawer(); };
    state.choices.forEach((c) => {
      const have = e.models.includes(c.id);
      box.append(el('button', { type: 'button', class: 'choice' + (draft.model === c.id ? ' selected' : ''), onclick: () => pick(c.id) },
        el('div', { class: 'grow' }, el('b', {}, c.label + (c.id === state.recommended ? '  · best fit' : '')), el('span', {}, c.note)),
        el('span', { class: 'tag' + (have ? '' : ' get') }, have ? 'Ready' : 'Download')));
    });
    e.models.filter((m) => !state.choices.some((c) => c.id === m)).forEach((m) => {
      box.append(el('button', { type: 'button', class: 'choice' + (draft.model === m ? ' selected' : ''), onclick: () => pick(m) },
        el('div', { class: 'grow' }, el('b', {}, m), el('span', {}, 'downloaded')), el('span', { class: 'tag' }, 'Ready')));
    });
  } else {
    $('endpoint').placeholder = p === 'anthropic' ? 'https://api.anthropic.com' : 'http://127.0.0.1:8080/v1';
    $('remote-model').placeholder = p === 'anthropic' ? 'claude-sonnet-5-5' : 'model name';
    $('remote-model').value = state.settings.provider === p ? draft.model : '';
    $('key-note').textContent = state.settings.has_key ? 'A key is saved. Leave blank to keep it.' : (p === 'anthropic' ? 'Needed for Claude.' : 'Only if your server needs one.');
  }
}

$('provider').addEventListener('change', (e) => {
  draft.provider = e.target.value;
  draft.models = null; draft.best = null;
  draft.model = draft.provider === state.settings.provider ? state.settings.model
    : draft.provider === 'ollama' ? state.recommended : draft.provider === 'anthropic' ? 'claude-sonnet-5-5' : '';
  renderDrawer();
  if (CLOUD[draft.provider] && (state.settings.keys_for || []).includes(draft.provider)) checkKey();
});

async function checkKey() {
  const btn = $('check-key');
  btn.disabled = true; btn.textContent = 'Checking…';
  $('cloud-note').textContent = '';
  try {
    const r = await call('cloud_models', { provider: draft.provider, api_key: $('cloud-key').value });
    draft.models = r.models; draft.best = r.best;
    if (!r.models.includes(draft.model)) draft.model = r.best;
    $('cloud-note').textContent = 'Key works. ' + r.models.length + ' models available.';
    renderDrawer();
  } catch (err) {
    $('cloud-note').textContent = err.message;
  }
  btn.disabled = false; btn.textContent = 'Check';
}
$('check-key').addEventListener('click', checkKey);
$('auto-cloud').addEventListener('change', (e) => { draft.cloud = e.target.value; renderDrawer(); });
$('auto-local').addEventListener('change', (e) => { draft.local = e.target.value; renderDrawer(); });
$('cloud-model').addEventListener('change', (e) => { draft.model = e.target.value; });
$('key-page').addEventListener('click', () => call('open_key_page', { provider: draft.provider }));
$('ollama-model').addEventListener('input', (e) => { if (e.target.value.trim()) draft.model = e.target.value.trim(); });
$('open-settings').addEventListener('click', openSettings);
$('close-settings').addEventListener('click', closeSettings);

$('save-settings').addEventListener('click', async () => {
  const s = { provider: draft.provider };
  if (draft.provider === 'ollama') {
    s.model = draft.model;
    s.endpoint = '';
  } else if (draft.provider === 'auto') {
    s.cloud = draft.cloud;
    s.models = { ollama: draft.local };
    s.model = draft.local;
    s.endpoint = '';
  } else if (CLOUD[draft.provider]) {
    if (!draft.model) { toast('Check your key first, so Vera can pick a model'); return; }
    s.model = draft.model;
    s.endpoint = '';
    if ($('cloud-key').value.trim()) s.api_key = $('cloud-key').value.trim();
    $('cloud-key').value = '';
  } else {
    s.model = $('remote-model').value.trim() || draft.model || $('remote-model').placeholder;
    s.endpoint = $('endpoint').value.trim();
    if ($('api-key').value.trim()) s.api_key = $('api-key').value.trim();
  }
  await call('save_settings', { settings: s });
  await refresh();
  closeSettings();
  toast('Saved');
  if ((s.provider === 'ollama' || s.provider === 'auto') && state.engine.running && !state.engine.models.includes(normal(s.model))) pull(s.model);
});

/* ---------------------------------------------------------------- model download */
function pull(model) {
  if ($('drawer').hidden) openSettings();
  $('pull').hidden = false;
  $('pull-title').textContent = 'Downloading ' + model;
  $('pull-bar').style.width = '0%';
  $('pull-pct').textContent = '0%';
  $('pull-status').textContent = 'starting';
  setStatus('Downloading ' + model, 'amber');
  call('pull', { model }).then((r) => { if (r.started) { state.engine.pulling = model; renderSetup(); } });
}
on('pull', (ev) => {
  if (ev.total) {
    const pct = Math.round((ev.completed || 0) * 100 / ev.total);
    $('pull-bar').style.width = pct + '%';
    $('pull-pct').textContent = pct + '%';
  }
  $('pull-status').textContent = ev.status || '';
});
on('pull_done', async (d) => {
  $('pull-status').textContent = d.ok ? 'done · Vera is ready' : 'failed: ' + d.error;
  if (d.ok) { $('pull-bar').style.width = '100%'; $('pull-pct').textContent = '100%'; toast(d.model + ' ready'); }
  await refresh();
  if (!$('drawer').hidden) renderDrawer();
});

/* ---------------------------------------------------------------- start */
(async () => {
  await refresh();
  if (state.transcript.length) state.transcript.forEach((m) => (m.kind === 'user' ? addUser(m.text, m.looked) : addAssistant(m.text)));
  else hello();
  updateCounts();
  input.focus();
})();

// Questions handed over from elsewhere (Start search, failed installs, game reports, the coat's talk button)
let held = '';  // taken, but you pressed Send in the same moment
async function pendingAsk() {
  if (!state || busy || !ready()) return;
  const r = await call('pending_ask');
  held = [held, r.text].filter(Boolean).join('\n');
  if (!held || busy) return;
  const text = held;
  held = '';
  send(text, true);
}
window.addEventListener('focus', pendingAsk);
setTimeout(pendingAsk, 1200);
