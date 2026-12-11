// Tiny, safe Markdown → DOM for Vera's replies (no HTML from the model is ever trusted).
const MD = (() => {
  const el = DV.el;

  function inline(text) {
    const out = [];
    const re = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|(\[[^\]]+\]\((https?:\/\/[^)\s]+)\))/g;
    let last = 0, m;
    while ((m = re.exec(text))) {
      if (m.index > last) out.push(text.slice(last, m.index));
      const s = m[0];
      if (m[1]) out.push(el('code', {}, s.slice(1, -1)));
      else if (m[2]) out.push(el('strong', {}, s.slice(2, -2)));
      else if (m[3]) out.push(el('em', {}, s.slice(1, -1)));
      else if (m[4]) out.push(el('a', { href: m[5], target: '_blank', rel: 'noopener' }, s.slice(1, s.indexOf(']'))));
      last = m.index + s.length;
    }
    if (last < text.length) out.push(text.slice(last));
    return out;
  }

  function render(src) {
    const root = el('div', { class: 'md' });
    const lines = String(src || '').replace(/\r/g, '').split('\n');
    let i = 0, para = [];
    const flush = () => { if (para.length) { root.append(el('p', {}, inline(para.join(' ')))); para = []; } };
    while (i < lines.length) {
      const line = lines[i];
      const fence = line.match(/^```(\w*)/);
      if (fence) {
        flush();
        const code = [];
        i++;
        while (i < lines.length && !lines[i].startsWith('```')) code.push(lines[i++]);
        i++;
        const text = code.join('\n');
        const copy = el('button', { class: 'small copy', type: 'button', onclick: () => {
          navigator.clipboard && navigator.clipboard.writeText(text).then(() => DV.toast('Copied'), () => {});
        } }, 'Copy');
        root.append(el('div', { class: 'codeblock' }, copy, el('pre', {}, el('code', {}, text))));
        continue;
      }
      const h = line.match(/^(#{1,3})\s+(.*)/);
      if (h) { flush(); root.append(el('h' + (h[1].length + 2), {}, inline(h[2]))); i++; continue; }
      if (/^\s*([-*]|\d+[.)])\s+/.test(line)) {
        flush();
        const ordered = /^\s*\d/.test(line);
        const list = el(ordered ? 'ol' : 'ul');
        while (i < lines.length && /^\s*([-*]|\d+[.)])\s+/.test(lines[i])) {
          list.append(el('li', {}, inline(lines[i].replace(/^\s*([-*]|\d+[.)])\s+/, ''))));
          i++;
        }
        root.append(list);
        continue;
      }
      if (!line.trim()) { flush(); i++; continue; }
      para.push(line.trim());
      i++;
    }
    flush();
    return root;
  }
  return { render };
})();
