const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
let state = null, tab = 'help', busy = false;

function show(t) {
  tab = t;
  document.querySelectorAll('.tabs button').forEach((b) => b.classList.toggle('on', b.dataset.tab === t || (t === 'session' && b.dataset.tab === 'help')));
  for (const id of ['help', 'get', 'session']) $(id).hidden = id !== t;
}
document.querySelectorAll('.tabs button').forEach((b) => b.addEventListener('click', () => {
  if (state && state.session && b.dataset.tab === 'help') show('session'); else show(b.dataset.tab);
  if (b.dataset.tab === 'help' && !(state && state.session)) peers();
}));

// ------------------------------------------------------------------ state
async function load() {
  state = await call('state');
  const ts = $('ts');
  ts.textContent = state.tailscale === 'on' ? 'Tailscale on' : state.tailscale === 'off' ? 'Tailscale off' : 'No Tailscale';
  ts.classList.toggle('on', state.tailscale === 'on');
  $('no-ts').hidden = state.tailscale === 'on';
  $('ts-setup').textContent = state.tailscale === 'missing' ? 'Set up Tailscale' : 'Turn on Tailscale';
  if (state.windows) {   // RemoteHelp.exe on Windows: you can help others; getting help needs DanteVera
    document.querySelector('.tabs [data-tab="get"]').hidden = true;
    $('s-browser').hidden = true;
    $('ts-setup').textContent = 'Download Tailscale for Windows';
    $('ts-setup').hidden = state.tailscale !== 'missing';   // installed but off: the text says to turn it on
    $('ts-win').hidden = false;
  }
  $('me').textContent = state.me;
  $('myip').textContent = state.ip ? ` (${state.ip} on Tailscale)` : '';
  const sw = $('accept');
  sw.classList.toggle('on', state.accept);
  sw.setAttribute('aria-checked', state.accept);
  $('daemon-note').hidden = state.daemon || !state.accept;
  const list = $('helpers');
  list.replaceChildren(...(state.helpers.length ? state.helpers.map(helperRow) : [el('p', { class: 'muted' }, 'Nobody has helped you through Remote Help yet.')]));
}

function helperRow(h) {
  const always = el('button', { type: 'button', class: 'switch' + (h.always ? ' on' : ''), role: 'switch', 'aria-checked': h.always, 'aria-label': 'Always allow ' + h.name }, el('span'));
  always.addEventListener('click', async () => { await call('set_always', { id: h.id, on: !h.always }); load(); });
  const forget = el('button', { type: 'button', title: 'Forget this PC: it has to ask (and get a new key) next time' }, 'Remove');
  forget.addEventListener('click', async () => { await call('forget_helper', { id: h.id }); toast(`${h.name} removed`); load(); });
  return el('div', { class: 'helper' },
    el('div', {}, el('div', { class: 'nm' }, h.name), el('div', { class: 'sub' }, h.always ? 'Connects without asking' : 'Asks every time')),
    el('span', { class: 'grow' }), el('span', { class: 'sub' }, 'Always allow'), always, forget);
}

$('accept').addEventListener('click', async () => { await call('set_accept', { on: !state.accept }); load(); });
$('ts-setup').addEventListener('click', () => call('setup_tailscale').then(() => setTimeout(load, 4000)));
on('changed', load);

// ------------------------------------------------------------------ helping someone
async function peers() {
  const box = $('peers');
  if (!state || state.tailscale !== 'on') { box.replaceChildren(el('p', { class: 'muted' }, 'Turn on Tailscale to see your computers.')); return; }
  box.replaceChildren(el('p', { class: 'muted' }, 'Looking…'));
  const list = await call('peers');
  if (!list.length) { box.replaceChildren(el('p', { class: 'muted' }, 'No other computers on your Tailscale yet.')); return; }
  box.replaceChildren(...list.map((p) => {
    const btn = el('button', { type: 'button', class: p.ready ? 'primary' : '', disabled: !p.ready }, 'Help');
    btn.addEventListener('click', () => connect(p.host, p.name));
    const sub = !p.online ? 'Offline' : p.ready ? 'Remote Help ready' : p.os === 'windows' ? 'Windows PC (Remote Help needs DanteVera there)' : 'No Remote Help there (needs the latest DanteVera update)';
    return el('div', { class: 'peer' + (p.online ? '' : ' off') }, el('span', { class: 'led' + (p.online ? ' on' : '') }),
      el('div', {}, el('div', { class: 'nm' }, p.name), el('div', { class: 'sub' }, `${sub} · ${p.host}`)), el('span', { class: 'grow' }), btn);
  }));
}
$('refresh').addEventListener('click', peers);
$('go').addEventListener('click', () => { const h = $('host').value.trim(); if (h) connect(h, h); });
$('host').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('go').click(); });

async function connect(host, name) {
  if (busy) return;
  busy = true;
  waiting('Connecting…', `Reaching ${name}…`, '');
  const r = await call('connect', { host });
  if (!r.ok) { busy = false; toast(r.error || 'Could not start'); back(); }
}

function waiting(title, text, code) {
  $('pick').hidden = true; $('wait').hidden = false;
  $('wait-title').textContent = title; $('wait-text').textContent = text;
  $('code').textContent = code || ''; $('code-hint').hidden = !code;
}
function back() { $('pick').hidden = false; $('wait').hidden = true; show('help'); }
$('cancel').addEventListener('click', () => { call('end'); busy = false; back(); });

on('status', (s) => {
  if (s.state === 'waiting' || s.state === 'asking') {
    waiting(s.state === 'asking' ? `Waiting for ${s.friend} to click Allow…` : `Connecting to ${s.friend}…`,
      'Their PC shows a question. If they always allow this PC, it connects by itself.', s.code);
  } else if (s.state === 'connected') {
    busy = false;
    $('s-name').textContent = `Connected to ${s.friend} · your mouse and keyboard work on their screen`;
    $('view').src = s.url;
    show('session');
    load();
  } else if (s.state === 'refused' || s.state === 'ended') {
    busy = false;
    $('view').src = 'about:blank';
    back();
    load();
    const ended = { stopped: 'Your friend clicked Stop.', left: 'You ended the session.', lost: 'The connection was lost.', unused: 'The viewer didn\u2019t open in time.', screen: 'Their screen sharing stopped.' };
    toast(s.state === 'refused' ? s.text : (ended[s.why] || 'The session ended.'));
  }
});

$('s-end').addEventListener('click', () => call('end'));
$('s-next').addEventListener('click', () => call('next_screen'));
$('s-browser').addEventListener('click', () => call('open_browser'));
$('s-full').addEventListener('click', () => { const v = $('view'); (v.requestFullscreen || v.webkitRequestFullscreen).call(v); });

if (new URLSearchParams(location.search).get('tab') === 'get') show('get');
load().then(() => { if (state.session) { $('view').src = state.session.url; $('s-name').textContent = `Connected to ${state.session.friend}`; show('session'); } else peers(); });
