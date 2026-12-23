const { el, call } = DV;

function update(u) {
  const title = u.title ? u.title[0].toUpperCase() + u.title.slice(1) : `Update ${u.n}`;
  return el('section', { class: 'up' }, el('h2', {}, title),
    el('ul', {}, u.items.map((i) => el('li', {}, el('span', { class: `k ${i.kind}` }, i.kind), el('span', {}, i.text)))));
}

call('state').then(({ version, updates }) => {
  document.getElementById('ver').textContent = version;
  const box = document.getElementById('notes');
  if (!updates.length) { box.replaceChildren(el('p', {}, 'No update notes on this PC yet.')); return; }
  // From the message after an update: everything since the last look. Opened by hand: the newest three.
  const since = Number(new URLSearchParams(location.search).get('since'));
  let fresh = since ? updates.filter((u) => u.n > since) : updates.slice(0, 3);
  if (!fresh.length) fresh = updates.slice(0, 1);
  const old = updates.filter((u) => !fresh.includes(u));
  box.replaceChildren(...fresh.map(update));
  if (old.length) box.append(el('details', {}, el('summary', {}, `Earlier updates (${old.length})`), old.map(update)));
  box.focus();
});
