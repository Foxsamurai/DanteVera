// The Installing window: a progress bar and plain words while DanteVera installs or updates.
const { call, on } = DV;
const $ = (id) => document.getElementById(id);
const fill = $('fill');

function paint(s) {
  if (s.title) { $('title').textContent = s.title; document.title = s.title; }
  if (s.what !== undefined) $('what').textContent = s.what;
  $('status').textContent = s.status || '';
  const pct = s.percent || 0;
  fill.classList.toggle('busy', !!s.running && pct === 0);
  fill.style.width = pct + '%';
  $('fill').parentElement.setAttribute('aria-valuenow', String(pct));
  if (s.done) {
    fill.classList.remove('busy');
    fill.classList.add(s.ok ? 'ok' : 'bad');
    if (s.ok) fill.style.width = '100%';
    $('message').hidden = !s.message;
    $('message').textContent = s.message || '';
    $('led').className = 'led ' + (s.ok ? 'on' : 'red');
    $('hint').textContent = s.ok ? '' : 'You can simply try again.';
    $('close').hidden = false;
    $('close').focus();
    if (!s.ok && s.status !== 'Cancelled') { $('details').open = true; $('askvera').hidden = false; }
  }
}

on('progress', paint);
on('log', ({ line }) => {
  const log = $('log');
  log.textContent += line + '\n';
  log.scrollTop = log.scrollHeight;
});
on('finished', async () => paint(await call('info')));
$('close').addEventListener('click', () => window.close());
$('askvera').addEventListener('click', async () => { await call('ask_vera'); window.close(); });

(async () => {
  const s = await call('info');
  $('log').textContent = s.log ? s.log + '\n' : '';
  paint(s);
  await call('start');
})();
