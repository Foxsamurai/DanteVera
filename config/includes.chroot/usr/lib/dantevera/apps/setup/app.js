const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
let state = null;

const GPU_NAMES = { nvidia: 'NVIDIA', amd: 'AMD', intel: 'Intel', vm: 'Virtual machine', other: 'Unknown' };

// Each row: [name, description, readout(state) -> {text, cls}, actions(state) -> [[label, key, primary?]]]
function sections(s) {
  const g = s.gpu;
  const gpuRead = () => {
    if (g.vendor === 'nvidia') return g.nvidia_loaded ? { text: 'NVIDIA driver running', cls: 'ok' } : { text: `${g.nvidia_package} recommended`, cls: 'warn' };
    if (g.vendor === 'vm') return { text: 'Virtual machine · nothing to install', cls: 'ok' };
    if (g.vendor === 'amd' || g.vendor === 'intel') return { text: `${GPU_NAMES[g.vendor]} · built-in driver, nothing to install`, cls: 'ok' };
    return { text: 'No graphics card found', cls: '' };
  };
  const d = s.desk;
  const pct = (v) => Math.round(v * 100) + '%';
  const picked = d.monitors.length ? d.monitors.map((m) => pct(m.scale)).join(' / ') : '';
  const desktop = ['Desktop', [
    ['Window style', 'Floating: drag, resize and snap windows like Windows (Super + arrows). Tiled: windows arrange themselves side by side; Super+T floats one.',
      () => null, { seg: 'mode', value: d.mode, options: [['Floating', 'floating'], ['Tiled', 'tiled']] }],
    ['Display size', 'How big everything is. Auto picks the size Windows would recommend for this screen' + (d.scale === 'auto' && picked ? ` (${picked} here).` : '.'),
      () => (picked ? { text: 'Now ' + picked, cls: '' } : null),
      { seg: 'scale', value: d.scale, options: [['Auto', 'auto'], ['100%', '1'], ['125%', '1.25'], ['150%', '1.5'], ['175%', '1.75'], ['200%', '2']] }],
    ['Taskbar', 'Where the taskbar sits. Right-click any app in Start to pin it to the taskbar.',
      () => null, { seg: 'taskbar', value: d.taskbar, options: [['Top', 'top'], ['Bottom', 'bottom']] }],
    ['Start menu on the Super key', 'Tap Super on its own to open Start, like the Windows key. Super + S searches.', () => null, { sw: 'super_start', on: d.super_start }],
    ['Desktop icons', 'Icons and shortcuts from your Desktop folder.', () => null, { sw: 'icons', on: d.icons }],
    ['Title bars', d.titlebars_how === 'build'
        ? 'Minimize, maximize and close buttons on every floating window. Built once for your Hyprland version (about 10 minutes, needs internet).'
        : 'A bar on every window: drag it to move the window, with minimize, maximize and close. Made by DanteVera for your Hyprland version.',
      () => (d.titlebars ? { text: 'On', cls: 'ok' } : d.titlebars_possible ? null : { text: 'Not available on this Hyprland yet', cls: '' }),
      d.titlebars_possible ? [[d.titlebars ? 'Turn off' : { installed: 'Turn on', package: 'Install and turn on' }[d.titlebars_how] || 'Build and turn on', 'titlebars']] : []],
  ]];
  return [
    desktop,
    ['Hardware', [
      ['Graphics driver', (g.names[0] || 'Graphics card'), gpuRead,
        g.vendor === 'nvidia' && !g.nvidia_loaded ? [['Install NVIDIA driver', 'nvidia', true]] : []],
      ['Kernel', 'Newest kernel from Debian backports: helps with very new hardware. The current one stays as a backup.',
        () => ({ text: s.kernel + (s.secure_boot ? ' · Secure Boot on' : ''), cls: '' }), [['Use newer kernel', 'kernel']]],
      ['Displays and printers', 'Arrange monitors, add a printer or scanner.', () => null, [['Displays', 'displays'], ['Printers', 'printers']]],
      ['Glove', 'Pair and map your glove.', () => null, [['Glove Studio', 'glove']]],
    ]],
    ...(s.windows || s.shared ? [['Windows', [
      ['Windows', 'Installed next to DanteVera. Pick it in the boot menu, or restart straight into it.',
        () => (s.windows ? { text: 'Found · in the boot menu · clock synced', cls: 'ok' } : { text: 'Not found', cls: '' }),
        s.windows ? [['Restart into Windows', 'windows']] : []],
      ['Shared folder', 'A partition both systems can use. In Windows it’s a drive letter; here it’s ~/Shared. To make one: in Windows, Disk Management → shrink C: → New Simple Volume → exFAT, label it “Shared”.',
        () => (s.shared ? { text: 'Mounted at ~/Shared', cls: 'ok' } : { text: 'No partition labelled “Shared” yet', cls: 'warn' }),
        s.shared ? [['Open', 'shared']] : []],
    ]]] : []),
    ['Safety', [
      ['Snapshots', 'Undo any update or change from a snapshot (daily, at boot, before every software change).',
        () => (s.snapshots ? { text: 'On · Btrfs', cls: 'ok' } : { text: s.live ? 'Turns on after you install' : 'Off · needs a Btrfs install', cls: 'warn' }), [['Open', 'snapshots']]],
      ['Firewall', 'Blocks connections coming in from the network. Phone link and printers still work.',
        () => (s.firewall ? { text: 'On', cls: 'ok' } : { text: 'Off', cls: 'warn' }), [[s.firewall ? 'Turn off' : 'Turn on', 'firewall', !s.firewall]]],
      ['Automatic security updates', 'Installs security fixes in the background. A snapshot is taken first.',
        () => (s.auto_updates ? { text: 'On', cls: 'ok' } : { text: 'Off', cls: 'warn' }), [[s.auto_updates ? 'Turn off' : 'Turn on', 'auto_updates']]],
      ['Fingerprint', 'Use your finger for sudo and the login screen (laptops with a reader).',
        () => (s.fingerprint ? { text: 'Enrolled', cls: 'ok' } : null), [['Set up', 'fingerprint']]],
    ]],
    ['Apps', [
      ['Store', 'Discord, Spotify, VS Code, KiCad, Steam and more in one click, and every app on Flathub.', () => null, [['Open', 'getapps', true]]],
      ['Vera', 'Your AI assistant. She runs on this computer.',
        () => (s.vera ? { text: 'Engine installed', cls: 'ok' } : { text: 'Engine not installed yet', cls: 'warn' }), [['Open Vera', 'vera']]],
    ]],
    ['Connect', [
      ['Tailscale', 'Private network for your devices: reach this PC from your phone or anywhere, securely.',
        () => (!s.tailscale.installed ? null : s.tailscale.on ? { text: 'On', cls: 'ok' } : { text: 'Off', cls: 'warn' }),
        [[!s.tailscale.installed ? 'Install' : s.tailscale.on ? 'Turn off' : 'Turn on', 'tailscale']]],
      ['Remote Help', 'Let a friend see and use this PC to help you, or help them. They always choose Allow or Deny, and see a red bar with Stop.',
        () => (s.remote ? { text: 'Friends can ask', cls: 'ok' } : null), [['Open Remote Help', 'remote'], ['Connect to another PC', 'remmina']]],
      ['Phone', 'Notifications, files and clipboard between your phone and PC (KDE Connect).', () => null, [['Pair', 'phone']]],
    ]],
    ['You', [
      ['All settings', 'Display, sound, Wi-Fi, Bluetooth, background, apps and everything else (Super + I).', () => null, [['Open Settings', 'settings', true]]],
      ['Voice typing', 'Talk instead of type, anywhere. Runs on this computer. Super+Ctrl+D.',
        () => (s.dictation ? { text: 'Ready', cls: 'ok' } : null), [[s.dictation ? 'Ready' : 'Set up', 'dictation']]],
      ['Look', 'Colors and wallpaper.', () => null, [['Style', 'theme']]],
      ['Shortcuts', 'Every keyboard shortcut in one list.', () => null, [['Show', 'keys']]],
    ]],
  ];
}

function render() {
  const s = state;
  $('install').hidden = !s.live;
  if (s.live) {
    $('hello').textContent = 'Welcome to DanteVera · live session';
    $('hello-text').textContent = 'You are trying DanteVera without installing it. Install it to keep your files and turn on snapshots. Everything below works now too.';
  }
  const grid = $('grid');
  grid.innerHTML = '';
  sections(s).forEach(([title, items]) => {
    const sec = el('section', { class: 'panel screws sec' + (title === 'Desktop' ? ' wide' : '') }, el('h2', {}, title));
    items.forEach(([name, desc, readFn, acts]) => {
      const r = readFn();
      const read = r ? el('div', { class: 'read ' + (r.cls || '') }, r.cls ? el('span', { class: 'led ' + (r.cls === 'ok' ? 'on' : 'amber') }) : null, r.text) : null;
      const buttons = !Array.isArray(acts) ? [control(acts)] : acts.map(([label, key, primary]) => {
        const working = s.busy === key;
        return el('button', {
          type: 'button', class: (primary ? 'primary ' : '') + (working ? 'working' : ''),
          disabled: (s.busy && !working) || (key === 'dictation' && s.dictation) ? true : false,
          onclick: () => act(key),
        }, working ? 'Working' : label);
      });
      sec.append(el('div', { class: 'item' }, el('div', {}, el('div', { class: 'name' }, name), el('div', { class: 'desc' }, desc), read), el('div', { class: 'acts' }, buttons)));
    });
    grid.append(sec);
  });
  $('status').textContent = s.busy ? 'Working · see the terminal' : 'Ready';
  $('status-led').className = 'led ' + (s.busy ? 'amber' : 'on');
}

// Segmented switch (one of several) or a two-position toggle; both apply at once.
function control(c) {
  if (c.sw) {
    return el('button', { type: 'button', class: 'switch' + (c.on ? ' on' : ''), role: 'switch', 'aria-checked': String(c.on), onclick: () => setDesk(c.sw, !c.on) }, el('span'));
  }
  return el('div', { class: 'seg', role: 'group' }, c.options.map(([label, value]) =>
    el('button', { type: 'button', 'aria-pressed': String(c.value === value), class: c.value === value ? 'on' : '', onclick: () => setDesk(c.seg, value) }, label)));
}

async function setDesk(key, value) {
  try {
    state.desk = await call('desk', { key, value });
    render();
    if (key === 'scale') toast('Display size changed');
  } catch (e) {
    toast(e.message);
  }
}

async function act(key) {
  try {
    await call('action', { key });
    await refresh();
  } catch (e) {
    toast(e.message);
  }
}

async function refresh() { state = await call('state'); render(); }
on('changed', refresh);
$('close').addEventListener('click', async () => { await call('done'); window.close(); });
$('install').addEventListener('click', () => act('install'));
refresh();
