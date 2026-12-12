const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
const native = !!(window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.dv);
let S = null, i = 0;
const picked = new Set();

const STEPS = [
  { id: 'hello', skip: false, back: false },
  { id: 'wifi' },
  { id: 'look' },
  { id: 'pin' },
  { id: 'safety' },
  { id: 'apps' },
  { id: 'done', skip: false, next: 'Start using DanteVera' },
];

// ------------------------------------------------------------------ steps
const VIEWS = {
  hello: () => [
    el('img', { class: 'hero-mark', src: '../shared/lens-mark.svg', alt: '' }),
    el('h1', {}, `Welcome, ${S.user}`),
    el('p', { class: 'lead' }, S.live
      ? "You're trying DanteVera from the USB stick. A few quick choices and you're ready, and when you like it, install it from the Start menu. Nothing here is permanent until you do."
      : "Let's get your computer ready. A few quick choices, about two minutes. You can change all of it later in Settings (Super + I)."),
  ],

  wifi: () => {
    const w = S.wifi;
    const out = [el('h1', {}, "Let's connect you"), el('p', { class: 'lead' }, 'Pick your Wi-Fi so updates, apps and Vera\'s models can download. No Wi-Fi or using a cable? Skip.')];
    if (S.wifi_problems.length) {
      out.push(el('div', { class: 'list', style: 'margin-bottom:14px' }, S.wifi_problems.map((p) => el('div', { class: 'item' }, el('span', { class: 'led amber' }),
        el('div', {}, el('div', { class: 'n' }, p.title), el('div', { class: 'd' }, p.text)),
        p.fix ? el('button', { type: 'button', class: 'primary', onclick: (e) => run('wifi_fix', p.fix, e.currentTarget) }, p.fix_label) : el('span')))));
    }
    if (!w.available) return out.concat(el('p', { class: 'lead' }, 'No Wi-Fi adapter was found. If you use a cable, you’re already connected.'));
    if (!w.enabled) return out.concat(el('button', { type: 'button', class: 'primary', onclick: () => change('wifi', true) }, 'Turn on Wi-Fi'));
    const list = el('div', { class: 'list' });
    w.networks.slice(0, 7).forEach((n) => {
      const strength = n.signal >= 70 ? 'Strong' : n.signal >= 45 ? 'Good' : 'Weak';
      list.append(el('div', { class: 'item' }, dvIcon('wifi', 20), el('div', {}, el('div', { class: 'n' }, n.ssid), el('div', { class: 'd' }, `${strength} signal · ${n.secure ? 'secured' : 'open'}`)),
        n.active ? el('span', { class: 'ok' }, el('span', { class: 'led on' }), 'Connected')
          : el('button', { type: 'button', class: 'primary', onclick: (e) => join(n, e.currentTarget) }, 'Connect')));
    });
    if (!w.networks.length) list.append(el('div', { class: 'item' }, el('span'), el('div', {}, 'No networks found yet.'), el('button', { type: 'button', onclick: load }, 'Look again')));
    return out.concat(list);
  },

  look: () => {
    const scales = [['Auto', 'auto'], ['100%', '1'], ['125%', '1.25'], ['150%', '1.5'], ['175%', '1.75'], ['200%', '2']];
    return [
      el('h1', {}, 'Make it yours'),
      el('p', { class: 'lead' }, 'Size, color and picture. Try them: they change right away.'),
      el('h2', {}, 'Size of everything' + (S.scale_now.length ? ` (now ${S.scale_now.join(' / ')}%)` : '')),
      seg('scale', S.desk.scale, scales),
      el('h2', {}, 'Accent color'),
      el('div', { class: 'swatches' }, S.themes.map((t) => el('button', { type: 'button', class: 'swatch' + (t.id === S.theme ? ' on' : ''), onclick: () => change('theme', t.id) }, el('i', { style: `background:${t.color}` }), t.name))),
      el('h2', {}, 'Background'),
      el('div', { class: 'walls' }, S.wallpapers.map((p, k) => el('button', {
        type: 'button', class: 'thumb' + (p === S.wallpaper ? ' on' : ''), 'aria-label': p.split('/').pop(), onclick: () => change('wallpaper', p),
        style: native ? `background-image:url("file://${encodeURI(p)}")` : `background-image:linear-gradient(${135 + k * 40}deg,#2A2E33,#111315 60%,#E0301E)`,
      }))),
      el('h2', {}, 'Windows and taskbar'),
      el('div', { style: 'display:flex;gap:12px;flex-wrap:wrap' },
        seg('mode', S.desk.mode, [['Floating, like Windows', 'floating'], ['Tiled', 'tiled']]),
        seg('taskbar', S.desk.taskbar, [['Taskbar on top', 'top'], ['At the bottom', 'bottom']])),
    ];
  },

  pin: () => [
    el('h1', {}, 'Unlock faster with a PIN'),
    el('p', { class: 'lead' }, 'A short number for the lock screen instead of your whole password. Restarting, installing software and sudo still use your password, and after 5 wrong PINs only the password works for 15 minutes.'),
    el('div', { class: 'list' },
      el('div', { class: 'item' }, el('span', { class: 'n' }, '#'), el('div', {}, el('div', { class: 'n' }, 'PIN'), el('div', { class: 'd' }, S.pin ? 'Set. You can change it in Settings → Accounts.' : '4 to 12 digits')),
        S.pin ? el('span', { class: 'ok' }, el('span', { class: 'led on' }), 'Set') : el('button', { type: 'button', class: 'primary', onclick: (e) => setPin(e.currentTarget) }, 'Set up a PIN')),
      S.fingerprint_reader ? el('div', { class: 'item' }, dvIcon('awake', 20), el('div', {}, el('div', { class: 'n' }, 'Fingerprint'), el('div', { class: 'd' }, 'Touch the reader a few times when asked.')),
        el('button', { type: 'button', onclick: (e) => run('setup', 'fingerprint', e.currentTarget) }, 'Set up')) : null),
  ],

  safety: () => {
    const s = S.safety, g = S.gpu;
    const line = (on, name, desc, key, label) => el('div', { class: 'item' }, el('span', { class: 'led ' + (on ? 'on' : 'amber') }), el('div', {}, el('div', { class: 'n' }, name), el('div', { class: 'd' }, desc)),
      on ? el('span', { class: 'ok' }, 'On') : key ? el('button', { type: 'button', class: 'primary', onclick: (e) => run('setup', key, e.currentTarget) }, label) : el('span', { class: 'd' }, S.live ? 'After you install' : 'Needs a Btrfs install'));
    return [
      el('h1', {}, 'Stay safe, without thinking about it'),
      el('p', { class: 'lead' }, 'DanteVera turns these on for you. Green means it’s done.'),
      el('div', { class: 'list' },
        line(s.snapshots, 'Snapshots', 'Undo any update or change, from Settings or the boot menu.', null),
        line(s.auto_updates, 'Automatic security updates', 'Security fixes install in the background, after a snapshot.', 'auto_updates', 'Turn on'),
        line(s.firewall, 'Firewall', 'Blocks connections coming in from the network.', 'firewall', 'Turn on'),
        S.surface && !S.surface_kernel ? line(false, `${S.surface}: touch screen and pen`, 'Needs the Surface kernel (about 5 minutes, needs internet). Your current kernel stays as a backup.', 'surface', 'Install') : null,
        g.vendor === 'nvidia' && !g.nvidia_loaded ? line(false, 'NVIDIA graphics driver', `${g.names[0] || 'NVIDIA card'}: needed for games and smooth graphics.`, 'nvidia', 'Install') : null),
    ];
  },

  apps: () => {
    const a = S.apps;
    const grid = el('div', { class: 'apps' }, a.apps.map((x) => el('button', {
      type: 'button', class: 'app-pick', 'aria-pressed': String(picked.has(x.id) || x.installed), disabled: x.installed || a.busy ? true : false,
      onclick: (e) => { picked.has(x.id) ? picked.delete(x.id) : picked.add(x.id); e.currentTarget.setAttribute('aria-pressed', String(picked.has(x.id))); nextLabel(); },
    }, el('span', { class: 'box' }), el('span', {}, x.name, el('small', {}, x.installed ? 'Installed' : x.desc)))));
    return [el('h1', {}, 'Pick some apps'), el('p', { class: 'lead' }, 'Tick what you want; it installs while you look around. Firefox, Files, Vera, Glove Studio and more are already here. The app store has thousands more later.'), grid];
  },

  done: () => [
    el('h1', {}, "You're all set"),
    el('p', { class: 'lead' }, 'Three keys to remember:'),
    el('div', { class: 'tips' },
      el('div', { class: 'tip' }, el('span', { class: 'key' }, 'Super'), el('p', {}, 'Tap it for Start: every app, search, and power.')),
      el('div', { class: 'tip' }, el('span', { class: 'key' }, 'Super  I'), el('p', {}, 'Settings: display, Wi-Fi, sound, Bluetooth, everything.')),
      el('div', { class: 'tip' }, el('span', { class: 'key' }, 'Super  A'), el('p', {}, 'Ask Vera, your assistant. She runs on this computer.'))),
    S.live ? el('p', { class: 'lead', style: 'margin-top:22px' }, 'Like it? Installing takes about 10 minutes, and DanteVera picks the easiest way for your computer.') : null,
    S.live ? el('button', { type: 'button', class: 'primary', onclick: () => call('open_installer') }, 'Install DanteVera') : null,
  ],
};

// ------------------------------------------------------------------ helpers
function seg(id, value, options) {
  return el('div', { class: 'seg', role: 'group' }, options.map(([label, v]) =>
    el('button', { type: 'button', class: String(v) === String(value) ? 'on' : '', 'aria-pressed': String(String(v) === String(value)), onclick: () => change(id, v) }, label)));
}

async function change(id, value) {
  try { await call('set', { id, value }); await load(); } catch (e) { toast(e.message); }
}

async function run(action, arg, btn, input) {
  const label = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = 'Working'; }
  try { await call('act', { action, arg, input }); await load(); } catch (e) { toast(e.message); if (btn) { btn.disabled = false; btn.textContent = label; } }
}

async function join(n, btn) {
  let pw = null;
  if (n.secure) {
    pw = await ask(`Password for ${n.ssid}`, 'Type the Wi-Fi password.', false);
    if (pw === false) return;
  }
  run('wifi', 'join ' + n.ssid, btn, pw);
}

async function setPin(btn) {
  const a = await ask('Choose a PIN', '4 to 12 digits.', true);
  if (a === false) return;
  if (!/^\d{4,12}$/.test(a)) return toast('A PIN is 4 to 12 digits');
  const b = await ask('Type it again', 'Then DanteVera asks for your password to save it.', true);
  if (b === false) return;
  if (a !== b) return toast("The two PINs don't match");
  run('pin', 'set', btn, a);
}

function ask(title, text, pin) {
  return new Promise((resolve) => {
    $('modal-title').textContent = title; $('modal-text').textContent = text;
    const inp = $('modal-input'); inp.value = ''; inp.inputMode = pin ? 'numeric' : 'text'; inp.placeholder = pin ? 'PIN' : 'Password';
    $('modal').hidden = false; inp.focus();
    const done = (v) => { $('modal').hidden = true; resolve(v); };
    $('modal-yes').onclick = () => done(inp.value);
    $('modal-no').onclick = () => done(false);
    inp.onkeydown = (e) => { if (e.key === 'Enter') done(inp.value); if (e.key === 'Escape') done(false); };
  });
}

function nextLabel() {
  const st = STEPS[i];
  $('next').textContent = st.id === 'apps' && picked.size ? `Install ${picked.size} and continue` : st.next || 'Next';
}

function render(enter) {
  const st = STEPS[i];
  const box = $('step');
  box.innerHTML = '';
  VIEWS[st.id]().forEach((n) => n && box.append(n));
  if (enter) { box.classList.remove('enter'); void box.offsetWidth; box.classList.add('enter'); }
  $('dots').innerHTML = '';
  STEPS.forEach((_, k) => $('dots').append(el('li', { class: k < i ? 'done' : k === i ? 'now' : '' })));
  $('back').style.visibility = st.back === false ? 'hidden' : 'visible';
  $('skip').hidden = st.skip === false || st.id === 'apps' && !picked.size;
  nextLabel();
}

async function load() { S = await call('state'); render(false); }

async function next() {
  const st = STEPS[i];
  if (st.id === 'apps' && picked.size) { try { await call('install', { ids: [...picked] }); } catch (e) { toast(e.message); } }
  if (st.id === 'done') { await call('finish'); window.close(); return; }
  i += 1;
  S = await call('state');
  render(true);
}

$('next').addEventListener('click', next);
$('skip').addEventListener('click', () => { picked.clear(); next(); });
$('back').addEventListener('click', () => { if (i > 0) { i -= 1; render(true); } });
on('changed', () => { if ($('modal').hidden) load(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Enter' && $('modal').hidden && document.activeElement.tagName !== 'BUTTON') next(); });

(async () => { S = await call('state'); render(true); $('next').focus(); })();
