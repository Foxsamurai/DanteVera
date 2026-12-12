const { el, call, toast } = DV;
const addr = new URLSearchParams(location.search).get('addr') || 'demo';
(async () => {
  const layouts = await call('layouts');
  const box = document.getElementById('layouts');
  layouts.forEach((l) => {
    const frame = el('div', { class: 'layout', 'aria-label': l.name });
    l.zones.forEach(([a, b, c, d], i) => frame.append(el('button', {
      type: 'button', class: 'zone', 'aria-label': `${l.name}, spot ${i + 1}`,
      style: `left:calc(${a * 100}% + 4px);top:calc(${b * 100}% + 4px);width:calc(${(c - a) * 100}% - 8px);height:calc(${(d - b) * 100}% - 8px)`,
      onclick: async () => { try { await call('place', { addr, rect: [a, b, c, d] }); window.close(); } catch (e) { toast(e.message); } },
    })));
    box.append(el('div', {}, frame, el('div', { class: 'name' }, l.name)));
  });
  box.querySelector('.zone').focus();
})();
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') window.close(); });
