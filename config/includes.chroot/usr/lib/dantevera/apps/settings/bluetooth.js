// Settings → Bluetooth: a radar of what's around, cards for your devices, and adding a device step by step.
// The program (dvapps/bluetooth.py) sends the whole state as "bt" whenever something changes; draw() shows it.
const Bluetooth = (() => {
  const { el, call, on, toast } = DV;
  const PATHS = {
    headphones: 'M4 14v-2a8 8 0 0 1 16 0v2 M4 13h3.5v7H5.5L4 18.5z M20 13h-3.5v7h2l1.5-1.5z',
    speaker: 'M7 3h10l1 1v16l-1 1H7l-1-1V4z M12 11.5a3 3 0 1 0 .01 0z M12 6.5h.01',
    controller: 'M7 8h10l3 2 1 6-1.5 2.5h-2L15 16H9l-2.5 2.5h-2L3 16l1-6z M7.5 11.5v3.5 M5.75 13.25h3.5 M15.5 12h.01 M17.5 14h.01',
    keyboard: 'M3 7h18v10H3z M6.5 10.5h.01 M10 10.5h.01 M14 10.5h.01 M17.5 10.5h.01 M8 14h8',
    mouse: 'M9 3h6l2.5 2.5v13L15 21H9l-2.5-2.5v-13z M12 3v6 M6.5 9.5h11',
    pen: 'M4 20l1.2-4.8L16 4.5l3.5 3.5L8.8 18.8z M13.5 7l3.5 3.5',
    phone: 'M8.5 2.5h7L17 4v16l-1.5 1.5h-7L7 20V4z M10.5 18.5h3',
    computer: 'M5 5h14v10H5z M2.5 19h19',
    tv: 'M3 5h18v12H3z M8 20.5h8',
    watch: 'M8 7h8l1.5 1.5v7L16 17H8l-1.5-1.5v-7z M9 7l.7-4h4.6L15 7 M9 17l.7 4h4.6l.7-4 M12 10v2.5h2',
    printer: 'M7 8V3.5h10V8 M4 8h16v8h-3 M7 16H4V8 M7 13.5h10v7H7z',
    glove: 'M7 21v-7.5L4.5 11l1.5-1.5 2 1.8V5h2v6 M10 11V3.5h2V11 M12 11V4.5h2V11 M14 11V6.5h2v7.5L14.5 21z',
    other: 'M7 7.5l10 9-5 4.5V3l5 4.5-10 9',
  };
  const KINDS = { headphones: 'Headphones', speaker: 'Speaker', controller: 'Controller', keyboard: 'Keyboard', mouse: 'Mouse', pen: 'Pen', phone: 'Phone',
    computer: 'Computer', tv: 'TV', watch: 'Watch', printer: 'Printer', glove: 'Your glove', other: 'Bluetooth device' };
  const HELP = [
    ['Headphones', 'Turn them off. Then hold the power button for about 5 seconds, until the light flashes. Earbuds: leave them in the open case and hold the case’s button.'],
    ['Xbox controller', 'Turn it on, then hold the small button on the top edge until the Xbox button flashes fast.'],
    ['PlayStation controller', 'With the controller off, hold Create (or Share) and the PS button together until the light flashes.'],
    ['Keyboard or mouse', 'Hold its Bluetooth or connect button (often on the bottom) until a light flashes.'],
    ['Phone', 'Open Settings → Bluetooth on the phone and leave that screen open. Or press “Let a phone find this PC” here and choose this PC on the phone.'],
  ];
  const root = el('div', { class: 'bt' });
  let s = null, ask = null, openMac = '', tip = -1, unnamed = false, order = [], drawn = '', sound = {};

  const NS = 'http://www.w3.org/2000/svg';
  function pic(kind, size = 24) {
    const v = document.createElementNS(NS, 'svg');
    for (const [k, x] of Object.entries({ width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.6, 'stroke-linecap': 'square', 'aria-hidden': 'true' })) v.setAttribute(k, x);
    const p = document.createElementNS(NS, 'path');
    p.setAttribute('d', PATHS[kind] || PATHS.other);
    v.append(p);
    return v;
  }
  const btn = (label, fn, cls = '', more = {}) => el('button', { type: 'button', class: cls, onclick: fn, ...more }, label);
  const nameOf = (d) => d.name || 'Unnamed device';

  async function run(what, mac = '', value = null) {
    try {
      const r = await call('bt', { do: what, mac, value });
      if (r && 'devices' in r) draw(r);
      return r;
    } catch (e) { toast(e.message); return null; }
  }

  // ---------------------------------------------------------------- the radar
  const scope = el('div', { class: 'scope' }, el('div', { class: 'sweep' }), el('div', { class: 'rings' }), el('div', { class: 'blips' }), el('div', { class: 'hub' }, pic('computer', 26)));
  const blips = scope.querySelector('.blips');
  const dots = {};
  // The same device always sits in the same direction; how far out it sits is how weak its signal is.
  const angle = (mac) => [...mac].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 100003, 7) * 137.508 % 360;
  function place(list) {
    const used = [];
    const seen = new Set();
    list.forEach((d) => {
      const far = d.connected ? 34 : Math.max(48, Math.min(92, 48 + (-45 - (d.rssi ?? -70)) * 1.05));
      let a = angle(d.mac), tries = 0, x, y;
      do { x = 50 + Math.cos(a * Math.PI / 180) * far / 2; y = 50 + Math.sin(a * Math.PI / 180) * far / 2; a += 29; }
      while (used.some(([p, q]) => Math.hypot(p - x, q - y) < 13) && ++tries < 14);
      used.push([x, y]); seen.add(d.mac);
      let b = dots[d.mac];
      if (!b) {
        b = dots[d.mac] = el('button', { type: 'button', class: 'blip', onmouseenter: () => mark(d.mac, true), onmouseleave: () => mark(d.mac, false), onclick: () => choose(d.mac) });
        blips.append(b);
      }
      b.className = 'blip' + (d.connected ? ' live' : d.paired ? ' mine' : '');
      b.title = nameOf(d); b.setAttribute('aria-label', nameOf(d) + (d.connected ? ', connected' : ''));
      if (b.dataset.kind !== d.kind) { b.dataset.kind = d.kind; b.replaceChildren(pic(d.kind, 18)); }
      b.style.left = x + '%'; b.style.top = y + '%';
    });
    Object.keys(dots).forEach((m) => { if (!seen.has(m)) { dots[m].remove(); delete dots[m]; } });
  }
  function mark(mac, yes) {
    root.querySelectorAll('[data-mac]').forEach((n) => n.classList.toggle('lit', yes && n.dataset.mac === mac));
    if (dots[mac]) dots[mac].classList.toggle('lit', yes);
  }
  function choose(mac) {
    const d = s.devices.find((x) => x.mac === mac);
    if (!d) return;
    if (!d.paired) { run('pair', mac); return; }
    toggle(mac, true);
    const c = root.querySelector(`.dev[data-mac="${mac}"]`);
    if (c) c.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  // ---------------------------------------------------------------- adding a device
  function signal(n) {
    return el('span', { class: 'sig', role: 'img', 'aria-label': ['No signal', 'Far away', 'Weak signal', 'Good signal', 'Very close'][n] }, [1, 2, 3, 4].map((i) => el('i', { class: i <= n ? 'on' : '' })));
  }
  function nearby() {
    const all = s.devices.filter((d) => !d.paired);
    all.forEach((d) => { if (!order.includes(d.mac)) order.push(d.mac); });      // new ones go last: rows never move under your mouse
    all.sort((a, b) => order.indexOf(a.mac) - order.indexOf(b.mac));
    const named = all.filter((d) => d.name), rest = all.filter((d) => !d.name);
    const row = (d) => el('button', { type: 'button', class: 'near', 'data-mac': d.mac, onclick: () => run('pair', d.mac), onmouseenter: () => mark(d.mac, true), onmouseleave: () => mark(d.mac, false) },
      pic(d.kind, 22), el('span', { class: 'n' }, el('b', {}, nameOf(d)), el('small', {}, KINDS[d.kind])), signal(d.bars), el('span', { class: 'add' }, 'Add'));
    return el('div', { class: 'list' }, named.map(row), unnamed ? rest.map(row) : null,
      rest.length ? btn(unnamed ? 'Hide the ones without a name' : `${rest.length} without a name · show`, () => { unnamed = !unnamed; redraw(); }, 'link') : null,
      !named.length ? el('p', { class: 'hint' }, s.scanning ? 'Looking around… Put your device in pairing mode.' : 'Nothing new found.') : null);
  }
  function help() {
    return el('div', { class: 'help' }, el('span', { class: 'q' }, 'Not in the list? How to make it show up:'),
      el('div', { class: 'chips' }, HELP.map(([n], i) => btn(n, () => { tip = tip === i ? -1 : i; redraw(); }, 'chip' + (tip === i ? ' on' : ''), { 'aria-expanded': String(tip === i) }))),
      tip >= 0 ? el('p', {}, HELP[tip][1]) : null);
  }
  function searching() {
    return [el('h2', {}, s.scanning ? 'Choose your device' : 'Search finished'), nearby(), help(),
      el('div', { class: 'acts' }, s.scanning ? btn('Stop searching', () => run('scan', '', false)) : [btn('Search again', find, 'primary'), btn('Close', () => { order = []; redraw(); })])];
  }
  function idle() {
    const n = s.devices.filter((d) => d.connected).length;
    return [el('h2', {}, n ? `${n} ${n === 1 ? 'device' : 'devices'} connected` : 'Nothing connected'),
      el('p', { class: 'hint' }, 'Headphones, controllers, keyboards, mice, pens and phones.'),
      el('div', { class: 'acts' }, btn('Add a device', find, 'primary big'), btn(s.visible ? 'Hide this PC' : 'Let a phone find this PC', () => run('visible', '', !s.visible))),
      s.visible ? el('p', { class: 'seen' }, el('span', { class: 'led on' }), el('span', {}, 'For 3 minutes, other devices see this PC as ', el('b', {}, s.me), '. Choose it there.')) : null];
  }
  function flow(f) {
    const close = (label, cls) => btn(label, () => run('close'), cls);
    const head = el('div', { class: 'who' }, el('span', { class: 'tile' }, pic(f.kind, 34)), el('div', {}, el('h2', {}, f.name), el('small', {}, KINDS[f.kind])));
    const say = (t) => el('p', { class: 'say' }, t);
    const code = (c, typed) => el('div', { class: 'code', 'aria-label': 'Code ' + [...c].join(' ') }, [...c].map((x, i) => el('i', { class: i < typed ? 'ok' : '' }, x)));
    if (f.step === 'done') {
      const d = s.devices.find((x) => x.mac === f.mac);
      return [head, el('p', { class: 'say' + (f.error ? ' warn' : ' good') }, f.error || (d && d.connected ? 'Ready to use. It connects by itself next time.' : 'Added.')),
        el('div', { class: 'acts' }, close('Done', 'primary'), btn('Add another', async () => { await run('close'); find(); }))];
    }
    if (f.step === 'failed') {
      return [head, el('p', { class: 'say warn' }, f.error),
        el('div', { class: 'acts' }, f.incoming ? null : btn('Try again', async () => { await run('close'); run('pair', f.mac); }, 'primary'), close(f.incoming ? 'OK' : 'Close'))];
    }
    const a = f.ask;
    if (!a) return [head, say(f.step === 'connecting' ? 'Connecting…' : 'Pairing…'), el('div', { class: 'busy' }), el('div', { class: 'acts' }, close('Cancel'))];
    const yes = (label) => btn(label, () => run('answer', '', true), 'primary');
    const no = (label) => btn(label, () => run('answer', '', false));
    if (a.type === 'show') return [head, say(`Type this on the ${f.kind === 'keyboard' ? 'keyboard' : 'device'}, then press Enter there:`), code(a.code, a.typed), el('div', { class: 'acts' }, close('Cancel'))];
    if (a.type === 'confirm') return [head, say('Does it show the same code?'), code(a.code, 0), el('div', { class: 'acts' }, yes('Yes, same code'), no('No'))];
    if (a.type === 'allow') return [head, say('It wants to pair with this PC. Only allow it if you just started this.'), el('div', { class: 'acts' }, yes('Allow'), no('Don’t allow'))];
    const input = el('input', { class: 'pin', maxlength: 16, autocomplete: 'off', 'aria-label': 'Code', placeholder: '0000' });
    const go = () => run('answer', '', input.value.trim() || '0000');
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
    return [head, say('It asks for a code. It’s in its manual, and usually 0000 or 1234.'), input, el('div', { class: 'acts' }, btn('Pair', go, 'primary'), close('Cancel'))];
  }
  async function find() { order = []; unnamed = false; await run('scan', '', true); }

  // ---------------------------------------------------------------- your devices
  function battery(p) {
    return el('span', { class: 'bat' + (p <= 20 ? ' low' : ''), role: 'img', 'aria-label': `Battery ${p}%` }, el('span', { class: 'cell' }, el('i', { style: `width:${p}%` })), `${p}%`);
  }
  async function toggle(mac, open) {
    openMac = openMac === mac && !open ? '' : mac;
    redraw();
    const d = s.devices.find((x) => x.mac === openMac);
    if (d && d.connected && (d.kind === 'headphones' || d.kind === 'speaker')) { sound[mac] = await run('sound', mac); redraw(); }
  }
  function device(d) {
    const open = d.mac === openMac;
    const status = d.busy ? (d.busy === 'connecting' ? 'Connecting…' : 'Disconnecting…') : d.connected ? 'Connected' : 'Not connected';
    return el('article', { class: 'dev' + (d.connected ? ' live' : '') + (open ? ' open' : '') + (d.busy ? ' wait' : ''), 'data-mac': d.mac, onmouseenter: () => mark(d.mac, true), onmouseleave: () => mark(d.mac, false) },
      el('div', { class: 'top' }, el('span', { class: 'tile' }, pic(d.kind, 28)),
        el('div', { class: 'n' }, el('b', {}, nameOf(d)), el('span', { class: 'st' }, el('span', { class: 'led' + (d.busy ? ' amber' : d.connected ? ' on' : '') }), status, d.connected && d.battery != null ? battery(d.battery) : null))),
      d.failed ? el('p', { class: 'why' }, d.failed) : null,
      el('div', { class: 'keys' }, btn(d.connected ? 'Disconnect' : 'Connect', () => run(d.connected ? 'disconnect' : 'connect', d.mac), '', { disabled: !!d.busy }),
        btn('Options', () => toggle(d.mac), open ? 'on' : '', { 'aria-expanded': String(open) })),
      open ? options(d) : null);
  }
  function options(d) {
    const line = (name, desc, ...ctl) => el('div', { class: 'opt' }, el('div', {}, el('b', {}, name), desc ? el('small', {}, desc) : null), el('div', { class: 'ctl' }, ctl));
    const snd = d.connected && sound[d.mac];
    return el('div', { class: 'opts' },
      snd && snd.sink ? line('Sound', snd.default ? 'This PC’s sound plays here.' : null, snd.default ? null : btn('Play sound here', async () => { sound[d.mac] = await run('play', d.mac); redraw(); })) : null,
      snd && snd.modes.length ? line('Sound mode', 'With its microphone, music sounds flatter. That’s how Bluetooth works.', el('div', { class: 'seg', role: 'group' }, snd.modes.map((m) =>
        btn(m.label, async () => { const r = await run('mode', d.mac, m.index); if (r) { sound[d.mac] = r; redraw(); } }, m.on ? 'on' : '', { 'aria-pressed': String(m.on) })))) : null,
      line('Connect by itself', 'When it’s on and close to this PC.', el('button', { type: 'button', class: 'switch' + (d.auto ? ' on' : ''), role: 'switch', 'aria-checked': String(d.auto), 'aria-label': 'Connect by itself', onclick: () => run('auto', d.mac, !d.auto) }, el('span'))),
      d.files ? line('Send a file', 'It has to be on and close by.', btn('Choose a file', () => run('send', d.mac))) : null,
      line('Name', null, btn('Rename', async () => {
        const v = await ask({ title: 'Rename ' + nameOf(d), text: 'Only this PC shows the new name. Leave it empty for its own name.', yes: 'Save', no: 'Cancel', input: 'text', value: d.name });
        if (v !== false) run('rename', d.mac, v);
      })),
      line('Forget this device', 'To use it again, you add it again.', btn('Forget', async () => {
        if (await ask({ title: `Forget ${nameOf(d)}?`, text: d.connected ? 'It disconnects now. To use it again, add it again.' : 'To use it again, add it again.', yes: 'Forget', no: 'Cancel' })) { openMac = ''; run('forget', d.mac); }
      }, 'danger')));
  }

  // ---------------------------------------------------------------- the page
  const redraw = () => { drawn = ''; draw(s); };
  const side = el('div', { class: 'side-panel', 'aria-live': 'polite' }), cards = el('div', { class: 'devs' }), head = el('div'), yours = el('section', { class: 'yours' });
  const top = el('div', { class: 'bench' }, scope, side);
  root.append(head, top, yours);
  function fill(node, key, make) {               // only touch what changed: keeps the focus, the scroll position and what you're typing
    if (node.dataset.key === key) return;
    const act = document.activeElement, inside = node.contains(act), at = inside ? [...node.querySelectorAll('button,input')].indexOf(act) : -1;
    const near = inside && act.closest('[data-mac]'), text = inside && act.textContent;
    node.dataset.key = key;
    node.replaceChildren(...[make()].flat().filter(Boolean));
    if (inside) {
      const all = [...node.querySelectorAll('button,input')];
      const same = all.filter((b) => b.textContent === text && (!near || (b.closest('[data-mac]') || {}).dataset?.mac === near.dataset.mac));
      (same[0] || all[Math.min(at, all.length - 1)])?.focus({ preventScroll: true });
    }
  }
  function draw(next) {
    s = next;
    const key = JSON.stringify(s);
    if (key === drawn) return;
    drawn = key;
    const ui = JSON.stringify([tip, unnamed, order.length > 0]);
    top.hidden = yours.hidden = !s.available || !s.powered;
    fill(head, [s.available, s.service, s.powered].join(), () => !s.available
      ? el('div', { class: 'none' }, el('h2', {}, s.service ? 'No Bluetooth found' : 'Bluetooth isn’t running'), el('p', {}, s.service ? 'This PC has no Bluetooth, or it’s turned off in the PC’s own setup (BIOS). A small USB Bluetooth adapter works too: plug it in and it shows up here.' : 'Restart the PC. If this stays, ask Vera to look at the Bluetooth service.'))
      : el('div', { class: 'onoff' }, el('div', {}, el('b', {}, 'Bluetooth'), el('small', {}, s.powered ? 'On' : 'Off. Turn it on to see your devices.')),
        el('button', { type: 'button', class: 'switch' + (s.powered ? ' on' : ''), role: 'switch', 'aria-checked': String(s.powered), 'aria-label': 'Bluetooth', onclick: () => run('power', '', !s.powered) }, el('span'))));
    if (top.hidden) { place([]); return; }
    scope.classList.toggle('scan', s.scanning);
    const list = s.scanning || order.length;
    place(s.devices.filter((d) => d.connected || (list && !d.paired && (d.name || unnamed))));
    const f = s.flow;
    const news = s.devices.filter((d) => !d.paired).map((d) => [d.mac, d.name, d.kind, d.bars]);
    fill(side, f ? JSON.stringify([f, s.devices.some((d) => d.mac === f.mac && d.connected)]) : list ? 'list' + ui + s.scanning + JSON.stringify(news) : 'idle' + s.visible + s.devices.filter((d) => d.connected).length + s.me,
      () => (f ? flow(f) : list ? searching() : idle()));
    const inp = side.querySelector('.pin');
    if (inp && document.activeElement === document.body) inp.focus();
    const mine = s.devices.filter((d) => d.paired);
    fill(yours, JSON.stringify([mine.map((d) => ({ ...d, rssi: 0, bars: 0 })), openMac, sound[openMac] || 0]), () => {
      cards.replaceChildren(...mine.map(device));
      return [el('h2', {}, 'Your devices'), mine.length ? cards : el('p', { class: 'hint' }, 'No devices yet. Press “Add a device”.')];
    });
  }

  on('bt', (next) => { if (s && root.isConnected) draw(next); });
  return {
    view(state, askFn) { ask = askFn; drawn = ''; draw(state); return root; },
    leave() {                                    // another page: stop searching
      if (s && s.scanning) call('bt', { do: 'scan', value: false }).catch(() => {});
      if (s && s.flow && (s.flow.step === 'done' || s.flow.step === 'failed')) call('bt', { do: 'close' }).catch(() => {});
      order = []; openMac = ''; tip = -1; unnamed = false;
    },
  };
})();
