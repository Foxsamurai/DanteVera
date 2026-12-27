// Settings → Display: your screens, drawn to scale. Drag one to where it stands on your desk, then Apply.
// dvapps/screens.py decides the exact fit (no overlaps, no holes); this only shows it.
const Screens = (() => {
  const { el, call, toast } = DV;
  const root = el('div', { class: 'scr' });
  let list = [], at = {}, chosen = '', changed = false, tools = null, sections = [], k = 0.1, off = [0, 0], busy = false;

  const btn = (label, fn, cls = '', more = {}) => el('button', { type: 'button', class: cls, onclick: fn, ...more }, label);
  const one = (name) => list.find((s) => s.name === name);
  const label = (s) => `${s.w} × ${s.h}`;

  function view(screens, t) {
    tools = t;
    list = screens;
    at = Object.fromEntries(list.map((s) => [s.name, [s.x, s.y]]));
    changed = false;
    sections = [];
    if (!one(chosen)) chosen = (list.find((s) => s.here) || list[0]).name;
    draw();
    return root;
  }

  // Each screen's own settings: only the chosen one's are shown.
  function owns(box, name) {
    sections.push([box, name]);
    box.hidden = name !== chosen;
  }

  function choose(name) {
    chosen = name;
    sections.forEach(([box, n]) => { box.hidden = n !== name; });
    root.querySelectorAll('.slab').forEach((b) => { const on = b.dataset.name === name; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
    foot();
  }

  // ---------------------------------------------------------------- the picture
  const desk = el('div', { class: 'deskmap' });
  const bar = el('div', { class: 'scr-foot' });

  function measure() {
    const W = desk.clientWidth || 800, H = desk.clientHeight || 330;
    const x0 = Math.min(...list.map((s) => at[s.name][0])), y0 = Math.min(...list.map((s) => at[s.name][1]));
    const x1 = Math.max(...list.map((s) => at[s.name][0] + s.w)), y1 = Math.max(...list.map((s) => at[s.name][1] + s.h));
    k = Math.min((W * 0.8) / (x1 - x0), (H * 0.78) / (y1 - y0), 0.14);
    off = [(W - (x1 - x0) * k) / 2 - x0 * k, (H - (y1 - y0) * k) / 2 - y0 * k];
  }

  function place(b, s) {
    const [x, y] = at[s.name];
    Object.assign(b.style, { left: `${x * k + off[0]}px`, top: `${y * k + off[1]}px`, width: `${s.w * k - 3}px`, height: `${s.h * k - 3}px` });
  }

  function layout() {
    measure();
    root.querySelectorAll('.slab').forEach((b) => place(b, one(b.dataset.name)));
  }

  function draw() {
    root.innerHTML = '';
    desk.innerHTML = '';
    root.append(desk, bar);
    list.forEach((s) => {
      const b = el('button', { type: 'button', class: 'slab' + (s.name === chosen ? ' on' : ''), 'data-name': s.name, 'aria-pressed': String(s.name === chosen),
        'aria-label': `Screen ${s.n}, ${s.desc}, ${label(s)}` + (list.length > 1 ? '. Arrow keys move it.' : '') },
      el('b', {}, String(s.n)), el('span', {}, s.desc), s.here ? el('i', {}, 'You’re here') : null);
      b.addEventListener('pointerdown', (e) => grab(e, b, s));
      b.addEventListener('keydown', (e) => nudge(e, s));
      b.addEventListener('click', () => choose(s.name));
      desk.append(b);
    });
    foot();
    requestAnimationFrame(layout);
  }

  function foot() {
    const s = one(chosen);
    bar.innerHTML = '';
    const text = changed ? 'Not applied yet.' : list.length > 1 ? 'Drag the screens to match your desk. The pointer crosses where they touch.' : 'Plug in another screen to arrange them here.';
    bar.append(el('p', {}, text), el('div', { class: 'acts' }, changed
      ? [btn('Put back', () => { at = Object.fromEntries(list.map((x) => [x.name, [x.x, x.y]])); changed = false; draw(); }), btn('Apply', apply, 'primary')]
      : btn(`Turn screen ${s.n}`, () => tools.set({ id: 'transform:' + s.name, value: s.transform }, (s.transform + 1) % 4))));
  }

  // ---------------------------------------------------------------- moving
  // Edges pull towards the other screens' edges when they're close.
  function pull(s, x, y) {
    const near = 14 / k;
    const best = (v, size, spots) => spots.reduce((a, p) => [p, p - size].reduce((q, c) => (Math.abs(c - v) < Math.abs(q - v) ? c : q), a), Infinity);
    const others = list.filter((o) => o !== s);
    const sx = best(x, s.w, others.flatMap((o) => [at[o.name][0], at[o.name][0] + o.w]));
    const sy = best(y, s.h, others.flatMap((o) => [at[o.name][1], at[o.name][1] + o.h]));
    return [Math.abs(sx - x) < near ? sx : x, Math.abs(sy - y) < near ? sy : y];
  }

  function grab(e, b, s) {
    if (e.button || busy) return;
    choose(s.name);
    if (list.length < 2) return;
    const start = [...at[s.name]], from = [e.clientX, e.clientY];
    let moved = false;
    b.setPointerCapture(e.pointerId);
    const move = (ev) => {
      const dx = ev.clientX - from[0], dy = ev.clientY - from[1];
      if (!moved && Math.hypot(dx, dy) < 5) return;
      moved = true;
      b.classList.add('held');
      at[s.name] = pull(s, start[0] + dx / k, start[1] + dy / k);
      place(b, s);
    };
    const end = (ev) => {
      ['pointermove', 'pointerup', 'pointercancel'].forEach((n) => b.removeEventListener(n, n === 'pointermove' ? move : end));
      b.classList.remove('held');
      if (!moved) return;
      if (ev.type === 'pointercancel') { at[s.name] = start; layout(); } else drop();
    };
    b.addEventListener('pointermove', move);
    b.addEventListener('pointerup', end);
    b.addEventListener('pointercancel', end);
  }

  function nudge(e, s) {
    const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!way || e.altKey || list.length < 2 || busy) return;
    e.preventDefault();
    choose(s.name);
    // Past the nearest screen that way; with none that way, to that side of the others.
    const mid = (o) => (way[0] ? at[o.name][0] + o.w / 2 : at[o.name][1] + o.h / 2) * (way[0] || way[1]);
    const others = list.filter((o) => o !== s).sort((a, b) => mid(a) - mid(b));
    const next = others.find((o) => mid(o) > mid(s) + 1) || others[others.length - 1];
    const [nx, ny] = at[next.name];
    at[s.name] = way[0] ? [way[0] > 0 ? nx + next.w : nx - s.w, ny] : [nx, way[1] > 0 ? ny + next.h : ny - s.h];
    drop();
  }

  async function drop() {
    busy = true;
    try {
      at = await call('arrange_try', { layout: at });
      changed = list.some((s) => at[s.name][0] - at[list[0].name][0] !== s.x - list[0].x || at[s.name][1] - at[list[0].name][1] !== s.y - list[0].y);
    } catch (e) { toast(e.message); }
    busy = false;
    layout();
    foot();
  }

  async function apply() {
    if (busy) return;
    busy = true;
    try {
      await call('arrange', { layout: at });
      let n = 15;
      const keep = await tools.ask({ title: 'Keep this arrangement?', text: () => `Changing back in ${n} seconds.`, yes: 'Keep changes', no: 'Change back', countdown: () => --n });
      tools.show(keep ? await call('page', { id: 'display' }) : await call('arrange_back'));
    } catch (e) { toast(e.message); }
    busy = false;
  }

  window.addEventListener('resize', () => { if (root.isConnected) layout(); });

  // A screen was plugged in, unplugged or turned while this page is open: show how it is now, unless you're
  // in the middle of moving one.
  const waiting = () => busy || changed || document.hidden || !root.isConnected || !!root.querySelector('.held') || !document.getElementById('modal').hidden;
  setInterval(async () => {
    if (waiting()) return;
    const shown = list;
    try {
      const now = await call('screens');
      if (!now.length || JSON.stringify(now) === JSON.stringify(list.map((s) => [s.name, s.x, s.y, s.w, s.h]))) return;
      const page = await call('page', { id: 'display' });
      if (!waiting() && list === shown) tools.show(page);
    } catch (e) { /* keep what's shown */ }
  }, 3000);
  return { view, owns };
})();
