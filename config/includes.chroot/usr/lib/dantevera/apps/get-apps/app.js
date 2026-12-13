const { el, call, on, toast } = DV;
const $ = (id) => document.getElementById(id);
let state = null;
const picked = new Set();
const rows = {};

function setStatus(text, led) {
  $('status').textContent = text;
  $('status-led').className = 'led ' + led;
}

function render() {
  const box = $('groups');
  box.innerHTML = '';
  state.groups.forEach((g) => {
    const grid = el('div', { class: 'grid' });
    state.apps.filter((a) => a.group === g).forEach((a) => {
      const st = el('span', { class: 'state' }, a.installed ? [el('span', { class: 'led on' }), 'Installed'] : ({ apt: 'Debian', anthropic: 'Anthropic' }[a.source] || 'Flathub'));
      const row = el('button', {
        type: 'button', class: 'app-row' + (a.installed ? ' installed' : ''), 'aria-pressed': String(picked.has(a.id)),
        disabled: a.installed || state.busy ? true : false,
        onclick: () => { picked.has(a.id) ? picked.delete(a.id) : picked.add(a.id); row.setAttribute('aria-pressed', String(picked.has(a.id))); count(); },
      }, el('span', { class: 'box', 'aria-hidden': 'true' }), el('div', {}, el('b', {}, a.name), el('span', { class: 'd' }, a.desc)), st);
      rows[a.id] = row;
      grid.append(row);
    });
    box.append(el('section', { class: 'group' }, el('div', { class: 'lbl head' }, g), grid));
  });
  count();
}

function count() {
  const n = picked.size;
  $('count').textContent = n ? `${n} ticked` : 'Nothing ticked';
  $('install').disabled = !n || state.busy;
}

async function refresh() {
  state = await call('state');
  render();
  setStatus(state.busy ? 'Installing' : 'Ready', state.busy ? 'amber' : 'on');
}

$('install').addEventListener('click', async () => {
  const ids = [...picked];
  await call('install', { ids });
  state.busy = true;
  setStatus('Installing · see the terminal', 'amber');
  document.querySelectorAll('.app-row').forEach((r) => (r.disabled = true));
  count();
});
$('later').addEventListener('click', () => window.close());

on('progress', (p) => {
  const r = rows[p.id];
  if (!r) return;
  r.classList.remove('working', 'failed');
  const st = r.querySelector('.state');
  if (p.status === 'installing') { r.classList.add('working'); st.textContent = 'Installing'; }
  else if (p.status === 'done') { r.classList.add('installed'); st.replaceChildren(el('span', { class: 'led on' }), 'Installed'); }
  else { r.classList.add('failed'); st.textContent = 'Not installed'; }
});
on('finished', async () => {
  picked.clear();
  await refresh();
  toast('Done');
});

// ------------------------------------------------------------------ search every app
let timer = null, lastQ = '';
$('q').addEventListener('input', () => {
  clearTimeout(timer);
  timer = setTimeout(search, 350);
});
async function search() {
  const q = $('q').value.trim();
  const searching = q.length >= 2;
  $('groups').hidden = searching; $('results').hidden = !searching;
  $('intro').hidden = searching;
  document.querySelector('.foot').hidden = searching;
  if (!searching || q === lastQ) return;
  lastQ = q;
  const box = $('results');
  box.replaceChildren(el('div', { class: 'lbl head' }, 'Searching Flathub…'));
  try {
    const hits = await call('search', { q });
    if ($('q').value.trim() !== q) return;
    box.replaceChildren(el('div', { class: 'lbl head' }, hits.length ? `${hits.length} app${hits.length === 1 ? '' : 's'}` : `Nothing found for “${q}”`));
    const list = el('div', { class: 'grid' });
    hits.forEach((h) => list.append(el('div', { class: 'app-row hit' + (h.installed ? ' installed' : '') }, el('span'),
      el('div', {}, el('b', {}, h.name), el('span', { class: 'd' }, h.desc)),
      el('div', { class: 'hit-acts' },
        el('button', { type: 'button', class: 'small', onclick: () => call('details', { ref: h.ref }) }, 'Details'),
        h.installed ? el('span', { class: 'state' }, el('span', { class: 'led on' }), 'Installed')
          : el('button', { type: 'button', class: 'small primary', onclick: async (e) => { e.currentTarget.textContent = 'Installing'; e.currentTarget.disabled = true; await call('install_ref', { ref: h.ref, name: h.name }); } }, 'Install')))));
    box.append(list);
  } catch (e) { box.replaceChildren(el('div', { class: 'lbl head' }, e.message)); }
}
$('q').addEventListener('keydown', (e) => { if (e.key === 'Escape') { $('q').value = ''; lastQ = ''; search(); } });

refresh();
