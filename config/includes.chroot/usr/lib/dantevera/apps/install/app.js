const { el, call, toast } = DV;
const $ = (id) => document.getElementById(id);
let S = null;

function driveCard(d) {
  const tags = [];
  if (d.windows) tags.push('Windows');
  if (d.bitlocker) tags.push('BitLocker on');
  if (d.linux) tags.push('Linux');
  if (!d.windows && !d.linux && !d.parts) tags.push('Empty');
  if (d.free > 1e9) tags.push(`${d.free_text} free space`);
  if (d.usb) tags.push('USB');
  return el('div', { class: 'drive' }, el('b', {}, d.model), el('div', { class: 'meta' }, `${d.path} · ${d.size_text}`),
    el('div', { class: 'tags' }, tags.map((t) => el('span', { class: 'pill' }, t))));
}

function render() {
  const m = $('main');
  m.innerHTML = '';
  const w = el('div', { class: 'wrap' });
  if (!S.live) {
    w.append(el('h2', { class: 'big' }, 'DanteVera is already installed'), el('p', { class: 'lead' }, 'To install it on another computer, start that computer from the DanteVera USB stick.'));
    m.append(w); return;
  }
  const best = S.options[0];
  const noRoom = best.id === 'manual';
  w.append(el('h2', { class: 'big' }, noRoom ? "There isn't room yet" : 'Here’s the easiest way'),
    el('p', { class: 'lead' }, noRoom ? 'DanteVera needs 30 GB. Free up space in Windows (shrink a drive) or add a drive, then press Check again.'
      : 'DanteVera looked at your drives and picked the simplest safe option. It opens the installer already set up for it.'),
    el('div', { class: 'drives' }, S.disks.map(driveCard)));
  if (!noRoom) {
    const card = el('section', { class: 'best' }, el('span', { class: 'tag' }, 'Recommended'), el('h3', {}, best.title), el('p', {}, best.why),
      el('ol', {}, best.steps.map((s) => el('li', {}, s))));
    if (best.choice) card.append(el('button', { type: 'button', class: 'primary go', onclick: () => start(best) }, 'Open the installer'));
    else if (S.has_windows_entry) card.append(el('button', { type: 'button', class: 'primary go', onclick: restartWindows }, 'Restart into Windows'));
    w.append(card);
  }
  const rest = S.options.slice(noRoom ? 0 : 1);
  if (rest.length) {
    w.append(el('div', { class: 'others' }, el('h4', {}, 'Other ways'), rest.map((o) => el('div', { class: 'opt' + (o.danger ? ' danger' : '') },
      el('div', {}, el('div', { class: 't' }, o.title), el('div', { class: 'w' }, o.why)),
      o.choice ? el('button', { type: 'button', class: 'small', onclick: () => start(o) }, 'Use this') : el('span')))));
  }
  m.append(w);
}

async function start(o) {
  if (o.danger && !confirm(`${o.title}?\n\nEverything on that drive will be deleted.`)) return;
  try { await call('start', { choice: o.choice }); } catch (e) { toast(e.message); return; }
  const m = $('main');
  m.innerHTML = '';
  m.append(el('div', { class: 'wrap' }, el('section', { class: 'opened' }, el('h2', { class: 'big' }, 'The installer is open'),
    el('p', { class: 'lead' }, 'Keep this window beside it. Do this:'), el('ol', { class: 'lead' }, o.steps.map((s) => el('li', {}, s))),
    el('p', { class: 'lead' }, 'When it finishes, restart and take out the USB stick. Your first login walks you through the rest.'),
    el('button', { type: 'button', onclick: render }, 'Back'))));
}

async function restartWindows() {
  if (!confirm('Restart into Windows now? Save anything open first.')) return;
  try { await call('windows'); } catch (e) { toast(e.message); }
}

async function load() { $('main').innerHTML = '<div class="loading">Looking at your drives…</div>'; S = await call('state'); render(); }
$('rescan').addEventListener('click', load);
load();
