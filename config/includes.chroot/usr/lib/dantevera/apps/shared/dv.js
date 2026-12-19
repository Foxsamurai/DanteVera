// DanteVera app bridge: DV.call(method, params) → Promise, DV.on(event, handler).
// Works inside the native window (WebKit message handler) and in a browser (--serve mode).
const DV = (() => {
  const native = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.dv;
  const pending = {};
  const handlers = {};
  let next = 0;

  window.dvResolve = (id, ok, payload) => {
    const p = pending[id];
    if (!p) return;
    delete pending[id];
    ok ? p.resolve(payload) : p.reject(new Error(payload));
  };
  window.dvEvent = (name, data) => (handlers[name] || []).forEach((f) => f(data));

  async function call(method, params = {}) {
    if (native) {
      return new Promise((resolve, reject) => {
        const id = ++next;
        pending[id] = { resolve, reject };
        native.postMessage(JSON.stringify({ id, method, params }));
      });
    }
    const r = await fetch('/rpc', { method: 'POST', body: JSON.stringify({ method, params }) });
    const j = await r.json();
    if (j.error) throw new Error(j.error);
    return j.result;
  }

  function on(name, f) { (handlers[name] = handlers[name] || []).push(f); }

  if (!native) {
    document.documentElement.classList.add('browser');
    document.addEventListener('DOMContentLoaded', () => document.body.classList.add('browser'));
    let since = -1;   // only events from now on (a reloaded page must not replay old ones)
    (async function poll() {
      for (;;) {
        try {
          const r = await fetch('/events?since=' + since);
          const j = await r.json();
          since = j.next;
          j.events.forEach((e) => window.dvEvent(e.name, e.data));
        } catch (e) {
          await new Promise((r) => setTimeout(r, 1000));
        }
      }
    })();
  }

  // Right-click menu for text, like Windows: Cut, Copy, Paste, Select all.
  // Apps that draw their own menu (Start's pin menu) call preventDefault first and win.
  (function textMenu() {
    let menu = null;
    const hide = () => { if (menu) { menu.remove(); menu = null; } };
    const editable = (n) => n && (n.isContentEditable || (n.tagName === 'TEXTAREA') ||
      (n.tagName === 'INPUT' && /^(text|search|url|email|tel|number|password|)$/i.test(n.type)));
    async function paste(target) {
      target.focus();
      if (document.execCommand('paste')) return;
      try {  // browser test mode
        const t = await navigator.clipboard.readText();
        document.execCommand('insertText', false, t);
      } catch (e) { /* not allowed here */ }
    }
    document.addEventListener('contextmenu', (e) => {
      if (e.defaultPrevented) return;
      const target = e.target;
      const ed = editable(target);
      const sel = String(window.getSelection() || '') ||
        (ed && target.selectionStart !== target.selectionEnd ? 'x' : '');
      e.preventDefault();
      hide();
      if (!ed && !sel) return;
      const pw = ed && target.type === 'password';
      const items = [
        ['Cut', 'Ctrl+X', ed && sel && !pw, () => { target.focus(); document.execCommand('cut'); }],
        ['Copy', 'Ctrl+C', sel && !pw, () => document.execCommand('copy')],
        ['Paste', 'Ctrl+V', ed, () => paste(target)],
        ['Select all', 'Ctrl+A', true, () => { if (ed) { target.focus(); target.select ? target.select() : document.execCommand('selectAll'); } else document.execCommand('selectAll'); }],
      ];
      menu = document.createElement('div');
      menu.className = 'dv-menu';
      menu.setAttribute('role', 'menu');
      items.forEach(([label, keys, enabled, fn]) => {
        const b = document.createElement('button');
        b.type = 'button'; b.setAttribute('role', 'menuitem'); b.disabled = !enabled;
        b.innerHTML = '<span></span><kbd></kbd>';
        b.firstChild.textContent = label; b.lastChild.textContent = keys;
        b.addEventListener('mousedown', (ev) => ev.preventDefault());  // keep the text selected
        b.addEventListener('click', () => { hide(); fn(); });
        menu.append(b);
      });
      document.body.append(menu);
      const r = menu.getBoundingClientRect();
      menu.style.left = Math.min(e.clientX, innerWidth - r.width - 6) + 'px';
      menu.style.top = Math.min(e.clientY, innerHeight - r.height - 6) + 'px';
    });
    document.addEventListener('mousedown', (e) => { if (menu && !menu.contains(e.target)) hide(); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') hide(); });
    window.addEventListener('blur', hide);
  })();

  // Small helpers shared by the apps.
  function el(tag, attrs = {}, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === 'class') n.className = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else if (v !== false && v != null) n.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) if (kid != null) n.append(kid.nodeType ? kid : document.createTextNode(kid));
    return n;
  }

  let toastTimer;
  function toast(text) {
    let t = document.querySelector('.toast');
    if (!t) { t = el('div', { class: 'toast', role: 'status' }); document.body.append(t); }
    t.textContent = text;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
  }

  // A progress ring; returns {node, set(pct, label, caption)}.
  function ring(size = 180, width = 12) {
    const r = size / 2 - width - 4;
    const c = 2 * Math.PI * r;
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('width', size); svg.setAttribute('height', size);
    svg.innerHTML = `<defs><linearGradient id="dvRing" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FF8A7A"/><stop offset="1" stop-color="#B3170E"/></linearGradient></defs>
      <circle class="track" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke-width="${width}"/>
      <circle class="bar" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke-width="${width}" stroke-dasharray="0 ${c}"/>`;
    const label = el('div', { class: 'label' }, el('b', {}, '0%'), el('span', {}, ''));
    const node = el('div', { class: 'ring', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100 }, svg, label);
    function set(pct, big, caption) {
      const p = Math.max(0, Math.min(100, pct));
      svg.querySelector('.bar').setAttribute('stroke-dasharray', `${(c * p) / 100} ${c}`);
      node.setAttribute('aria-valuenow', Math.round(p));
      label.querySelector('b').textContent = big != null ? big : Math.round(p) + '%';
      label.querySelector('span').textContent = caption || '';
    }
    return { node, set };
  }

  return { call, on, el, toast, ring, native: !!native };
})();

// Entrance animations play once; after that the page is 'settled' (see dv.css).
window.addEventListener('load', () => setTimeout(() => document.body.classList.add('settled'), 700));
