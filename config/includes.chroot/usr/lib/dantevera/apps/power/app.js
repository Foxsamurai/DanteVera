const { el, call, toast } = DV;
const $ = (id) => document.getElementById(id);
const svg = (d) => { const n = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); n.setAttribute('viewBox', '0 0 24 24'); n.setAttribute('fill', 'none'); n.setAttribute('stroke', 'currentColor'); n.setAttribute('stroke-width', '1.7'); n.innerHTML = d; return n; };
const ICONS = {
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="1"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
  sleep: '<path d="M19.5 14.5A8 8 0 1 1 9.5 4.5a6.2 6.2 0 0 0 10 10z"/>',
  logout: '<path d="M14 4H5v16h9M10 12h11M17 8l4 4-4 4"/>',
  restart: '<path d="M4 12a8 8 0 1 0 2.4-5.7M4 4v4h4"/>',
  shutdown: '<path d="M12 3v9M7 6.3a8 8 0 1 0 10 0"/>',
  'update-restart': '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  windows: '<path d="M4 5.5l7-1v7H4zM13 4.2l7-1.2v8.5h-7zM4 12.5h7v7l-7-1zM13 12.5h7V21l-7-1.2z"/>',
  clover: '<circle cx="12" cy="8" r="3.2"/><circle cx="8" cy="12.5" r="3.2"/><circle cx="16" cy="12.5" r="3.2"/><path d="M12 14v7"/>',
};
const KEYS = [['lock', 'Lock'], ['sleep', 'Sleep'], ['logout', 'Sign out'], ['restart', 'Restart'], ['shutdown', 'Shut down']];

async function go(action) {
  try { await call('do', { action }); window.close(); } catch (e) { toast(e.message); }
}

(async () => {
  const info = await call('info');
  let keys = info.updates ? [['update-restart', `Update (${info.updates}) and restart`], ...KEYS] : [...KEYS];
  if (info.windows) keys.splice(keys.length - 1, 0, ['windows', 'Restart into Windows']);
  if (info.clover) keys.splice(keys.length - 1, 0, ['clover', 'Restart into Clover']);
  keys.forEach(([a, label]) => $('keys').append(el('button', { type: 'button', class: 'pk' + (a === 'shutdown' ? ' danger' : '') + (a === 'update-restart' ? ' update' : ''), onclick: () => go(a) }, svg(ICONS[a]), label)));
  $('keys').querySelector('.pk:not(.update)').focus();
})();
$('dim').addEventListener('click', (e) => { if (e.target === $('dim')) window.close(); });
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') window.close();
  if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    const all = [...document.querySelectorAll('.pk')]; const i = all.indexOf(document.activeElement);
    all[(i + (e.key === 'ArrowRight' ? 1 : all.length - 1)) % all.length].focus();
  }
});
