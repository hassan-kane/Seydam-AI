/* Seydam AI — interface */
'use strict';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const GB = 1024 ** 3;

// ── Icônes (tracés type Lucide) ───────────────────────────────────────────────
const ICONS = {
  plug: '<path d="M9 2v6M15 2v6"/><path d="M6 8h12v4a6 6 0 0 1-12 0V8Z"/><path d="M12 18v4"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  mic: '<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v3"/>',
  paperclip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
  'arrow-up': '<path d="m5 12 7-7 7 7M12 19V5"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="1.5" fill="currentColor"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  msg: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  chat: '<path d="M7.9 20A9 9 0 1 0 4 16.1L2.6 21.4Z"/><path d="M8.5 12h.01M12 12h.01M15.5 12h.01" stroke-width="2.6"/>',
  sheet: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8M12 11v8"/>',
  word: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/>',
  slides: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><rect x="8" y="12" width="8" height="6" rx="1"/>',
  pdf: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M9 18v-6h2a2 2 0 0 1 0 4H9"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  database: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/><path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3"/>',
  book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
  code: '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>',
  chart: '<path d="M3 3v18h18"/><path d="M18 17V9M13 17V5M8 17v-3"/>',
  eye: '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
  grad: '<path d="M22 10 12 5 2 10l10 5 10-5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/>',
  up: '<path d="M7 10v12"/><path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/>',
  down: '<path d="M17 14V2"/><path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/>',
  pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  volume: '<path d="M11 5 6 9H2v6h4l5 4V5z"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07M19.07 4.93a10 10 0 0 1 0 14.14"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
  trash: '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  sparkles: '<path d="M12 3l1.9 5.8L20 10l-6.1 1.2L12 17l-1.9-5.8L4 10l6.1-1.2z"/>',
  wrench: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  hammer: '<path d="m15 12-8.4 8.4a2.1 2.1 0 0 1-3-3L12 9"/><path d="M17.6 15 22 10.6 18.4 7l-1.1 1.1-2.2-2.2.8-.8A4 4 0 0 0 10.2 3L9 4.2l5.6 5.6L15 9.4l2.2 2.2-1.1 1.1z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  terminal: '<path d="m4 17 6-5-6-5M12 19h8"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  telescope: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3M8 11h6M11 8v6"/>',
  waves: '<path d="M2 12h2M6 8v8M10 4v16M14 7v10M18 10v4M22 12h0"/>',
  'mic-off': '<path d="m2 2 20 20M18.89 13.23A7 7 0 0 0 19 12v-2M5 10v2a7 7 0 0 0 12 5M15 9.34V5a3 3 0 0 0-5.68-1.33M9 9v3a3 3 0 0 0 5.12 2.12M12 19v3"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
  sidebar: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M9 3v18"/>',
  new: '<path d="M12 20h9"/><path d="M16.4 3.6a2.1 2.1 0 1 1 3 3L7 19l-4 1 1-4Z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
  'arrow-down': '<path d="M12 5v14M19 12l-7 7-7-7"/>',
  box: '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
  'chevron-right': '<path d="m9 18 6-6-6-6"/>',
  steps: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/>',
};
const icon = (n) => `<svg class="i" viewBox="0 0 24 24">${ICONS[n] || ''}</svg>`;
const hydrateIcons = (root = document) => $$('[data-icon]', root).forEach((el) => { if (!el.querySelector('svg')) el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon)); });

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmtSize = (b) => (b >= 1048576 ? (b / 1048576).toFixed(1) + ' Mo' : Math.max(1, Math.round(b / 1024)) + ' ko');
const fmtGB = (b) => (b >= GB ? (b / GB).toFixed(1) + ' Go' : Math.round(b / 1048576) + ' Mo');

async function api(path, opts = {}) {
  const init = { ...opts };
  if (opts.json !== undefined) { init.body = JSON.stringify(opts.json); init.headers = { 'Content-Type': 'application/json' }; init.method ??= 'POST'; }
  const r = await fetch(path, init);
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.detail) || data || r.statusText);
  return data;
}

function toast(text, { error = false, ms = 3500 } = {}) {
  const el = document.createElement('div');
  el.className = 'toast' + (error ? ' err' : '');
  el.setAttribute('role', error ? 'alert' : 'status');
  el.textContent = text;
  $('#toasts').append(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 220); }, ms);
}

// ── État ──────────────────────────────────────────────────────────────────────
const S = {
  status: null, convs: [], conv: null, pending: [], streaming: null, jobs: new Map(),
  gen: Object.assign({ temperature: 0.7, maxTokens: 4096, thinking: true, system: '', ttsVoice: '' }, JSON.parse(localStorage.getItem('seydam.gen') || '{}')),
};
const saveGen = () => localStorage.setItem('seydam.gen', JSON.stringify(S.gen));

// ── Markdown (tout est échappé avant mise en forme) ───────────────────────────
const R = window.SeydamRender;
function inline(s, cites) {
  // Code et formules mis de côté avant l'échappement, pour que * _ $ n'y soient pas interprétés.
  const keep = [], hold = (h) => `\u0001${keep.push(h) - 1}\u0001`;
  s = String(s ?? '')
    .replace(/`([^`]+)`/g, (_, c) => hold(`<code>${esc(c)}</code>`))
    .replace(/\\\((.+?)\\\)/g, (_, t) => hold(R.math(t)))
    .replace(/\$(?![\s\d])([^$\n]+?)(?<!\s)\$(?!\d)/g, (_, t) => hold(R.math(t)))
    .replace(/\$(\d[^$\n]*?[\\^_{}=+\-][^$\n]*?)(?<!\s)\$(?!\d)/g, (_, t) => hold(R.math(t)));
  return esc(s)
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/(^|[^*\w])\*([^*\n]+)\*(?!\w)/g, '$1<i>$2</i>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
    .replace(/\[(\d{1,2})\]/g, (m, n) => (cites.has(+n) ? `<a class="cite" data-n="${n}">${n}</a>` : m))
    .replace(/\u0001(\d+)\u0001/g, (_, k) => keep[+k]);
}
function codeBlock(code, lang) {
  return `<div class="codeblock"><div class="code-head"><span class="lang">${esc(R.langLabel(lang))}</span><button type="button" class="copy" title="Copier le code">${icon('copy')}<span>Copier</span></button></div>`
    + `<pre><code>${R.highlight(code, lang)}</code></pre></div>`;
}
function md(src, cites = new Set()) {
  const codes = [], maths = [];
  src = String(src || '').replace(/```([\w+#.-]*)[^\n]*\n?([\s\S]*?)(?:```|$)/g, (_, l, c) => { codes.push({ lang: l, code: c.replace(/\n$/, '') }); return `\n\u0000${codes.length - 1}\u0000\n`; });
  src = src.replace(/\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/g, (_, a, b) => { maths.push(a ?? b); return `\n\u0002${maths.length - 1}\u0002\n`; });
  const L = src.split('\n');
  let h = '', i = 0;
  const isBlock = (l) => /^\s*([-*+]\s|\d+[.)]\s|>|#{1,6}\s|\|)/.test(l) || /^[\u0000\u0002]\d+[\u0000\u0002]$/.test(l.trim());
  while (i < L.length) {
    const l = L[i];
    if (/^\u0000\d+\u0000$/.test(l.trim())) { const c = codes[+l.trim().slice(1, -1)]; h += codeBlock(c.code, c.lang); i++; continue; }
    if (/^\u0002\d+\u0002$/.test(l.trim())) { h += `<div class="math-wrap">${R.math(maths[+l.trim().slice(1, -1)], true)}</div>`; i++; continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { h += '<hr>'; i++; continue; }
    if (/^#{1,6}\s/.test(l)) { const t = l.match(/^#+/)[0].length <= 2 ? 'h3' : 'h4'; h += `<${t}>${inline(l.replace(/^#+\s*/, ''), cites)}</${t}>`; i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(l) && /^\s*\|?\s*:?-{2,}/.test(L[i + 1] || '')) {
      const row = (r) => r.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
      h += '<table><thead><tr>' + row(l).map((c) => `<th>${inline(c, cites)}</th>`).join('') + '</tr></thead><tbody>';
      i += 2;
      while (i < L.length && /^\s*\|.*\|\s*$/.test(L[i])) { h += '<tr>' + row(L[i]).map((c) => `<td>${inline(c, cites)}</td>`).join('') + '</tr>'; i++; }
      h += '</tbody></table>'; continue;
    }
    if (/^\s*>/.test(l)) { const b = []; while (i < L.length && /^\s*>/.test(L[i])) b.push(L[i++].replace(/^\s*>\s?/, '')); h += `<blockquote>${inline(b.join(' '), cites)}</blockquote>`; continue; }
    if (/^\s*[-*+]\s+/.test(l) || /^\s*\d+[.)]\s+/.test(l)) {
      const ordered = /^\s*\d/.test(l), re = ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*+]\s+/;
      const items = [];
      while (i < L.length && (re.test(L[i]) || (/^\s{2,}\S/.test(L[i]) && items.length))) {
        if (re.test(L[i])) items.push(L[i].replace(re, '')); else items[items.length - 1] += ' ' + L[i].trim();
        i++;
      }
      h += `<${ordered ? 'ol' : 'ul'}>` + items.map((t) => `<li>${inline(t, cites)}</li>`).join('') + `</${ordered ? 'ol' : 'ul'}>`; continue;
    }
    if (!l.trim()) { i++; continue; }
    const p = [];
    while (i < L.length && L[i].trim() && !(p.length && isBlock(L[i]))) p.push(L[i++]);
    h += `<p>${p.map((x) => inline(x, cites)).join('<br>')}</p>`;
  }
  return h;
}
function splitThink(text, reasoning = '') {
  let think = reasoning || '', answer = text || '';
  const m = answer.match(/<think>([\s\S]*?)(<\/think>|$)/);
  if (m) { think += m[1]; answer = answer.replace(m[0], ''); }
  answer = answer.replace(/<tool_call>[\s\S]*?(<\/tool_call>|$)/g, '');
  return { think: think.trim(), answer: answer.trim() };
}
const plain = (s) => splitThink(s).answer
  .replace(/```[\s\S]*?(```|$)/g, ' (bloc de code) ')
  .replace(/^\s*\|?\s*:?-{3,}.*$/gm, '')                 // séparateurs de tableau
  .replace(/^\s*([-*+]|\d+[.)])\s+/gm, '')               // puces de liste
  .replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, '$1').replace(/https?:\/\/\S+/g, '')
  .replace(/\[(\d+)\]/g, '').replace(/[#*_`>|~]/g, ' ')
  .replace(/\s+([.,;:!?])/g, '$1').replace(/\s+/g, ' ').trim();

// ── Graphiques SVG ────────────────────────────────────────────────────────────
const PALETTE = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)', 'var(--c6)', 'var(--c7)', 'var(--c8)'];
function niceMax(v) { if (v <= 0) return 1; const p = 10 ** Math.floor(Math.log10(v)); return Math.ceil(v / p) * p; }
function chartSVG(c) {
  const W = 600, H = 320, m = { l: 56, r: 16, t: c.title ? 34 : 14, b: 64 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const series = c.series || [], labels = c.labels || [];
  let g = c.title ? `<text class="title" x="${W / 2}" y="20" text-anchor="middle">${esc(c.title)}</text>` : '';
  if (c.type === 'pie') {
    const vals = (series[0]?.values || []).map((v) => Math.max(0, +v || 0)); const tot = vals.reduce((a, b) => a + b, 0) || 1;
    let a0 = -Math.PI / 2; const cx = 170, cy = m.t + ih / 2 + 10, r = Math.min(ih / 2 + 10, 130);
    vals.forEach((v, i) => {
      const a1 = a0 + (v / tot) * Math.PI * 2, large = a1 - a0 > Math.PI ? 1 : 0;
      g += `<path d="M${cx},${cy} L${cx + r * Math.cos(a0)},${cy + r * Math.sin(a0)} A${r},${r} 0 ${large} 1 ${cx + r * Math.cos(a1)},${cy + r * Math.sin(a1)} Z" style="fill:${PALETTE[i % 8]}"><title>${esc(labels[i])} : ${v}</title></path>`;
      g += `<rect x="340" y="${m.t + 6 + i * 20}" width="11" height="11" rx="2" style="fill:${PALETTE[i % 8]}"/><text x="358" y="${m.t + 15 + i * 20}">${esc(labels[i] ?? '')} — ${(v / tot * 100).toFixed(1)} %</text>`;
      a0 = a1;
    });
    return `<svg viewBox="0 0 ${W} ${H}" role="img">${g}</svg>`;
  }
  const all = series.flatMap((s) => s.values.map(Number)).filter(Number.isFinite);
  const lo = Math.min(0, ...all), hi = niceMax(Math.max(...all, 0));
  const y = (v) => m.t + ih - ((v - lo) / (hi - lo || 1)) * ih;
  for (let k = 0; k <= 4; k++) {
    const v = lo + ((hi - lo) * k) / 4, yy = y(v);
    g += `<line x1="${m.l}" x2="${W - m.r}" y1="${yy}" y2="${yy}" stroke="currentColor" stroke-opacity=".12"/><text x="${m.l - 6}" y="${yy + 4}" text-anchor="end">${+v.toFixed(2)}</text>`;
  }
  const n = Math.max(labels.length, ...series.map((s) => s.values.length), 1), step = iw / n;
  const every = Math.ceil(n / 14);
  labels.forEach((lb, i) => { if (i % every === 0) g += `<text x="${m.l + step * (i + 0.5)}" y="${H - m.b + 16}" text-anchor="end" transform="rotate(-30 ${m.l + step * (i + 0.5)} ${H - m.b + 16})">${esc(String(lb).slice(0, 16))}</text>`; });
  series.forEach((s, si) => {
    const col = PALETTE[si % 8];
    if (c.type === 'bar') {
      const bw = (step * 0.8) / series.length;
      s.values.forEach((v, i) => { const x = m.l + step * i + step * 0.1 + bw * si, y0 = y(Math.max(0, v)), y1 = y(Math.min(0, v));
        g += `<rect x="${x}" y="${y0}" width="${Math.max(bw - 1, 1)}" height="${Math.max(y1 - y0, 0.5)}" rx="2" style="fill:${col}"><title>${esc(labels[i] ?? i)} : ${v}</title></rect>`; });
    } else {
      const pts = s.values.map((v, i) => `${m.l + step * (i + 0.5)},${y(v)}`);
      if (c.type === 'line') g += `<polyline points="${pts.join(' ')}" fill="none" style="stroke:${col}" stroke-width="2.2"/>`;
      s.values.forEach((v, i) => { g += `<circle cx="${m.l + step * (i + 0.5)}" cy="${y(v)}" r="${c.type === 'scatter' ? 4 : 2.6}" style="fill:${col}"><title>${esc(labels[i] ?? i)} : ${v}</title></circle>`; });
    }
  });
  if (series.length > 1) series.forEach((s, si) => { g += `<rect x="${m.l + si * 130}" y="${H - 16}" width="10" height="10" rx="2" style="fill:${PALETTE[si % 8]}"/><text x="${m.l + 14 + si * 130}" y="${H - 7}">${esc(s.name)}</text>`; });
  if (c.yLabel) g += `<text x="14" y="${m.t + ih / 2}" transform="rotate(-90 14 ${m.t + ih / 2})" text-anchor="middle">${esc(c.yLabel)}</text>`;
  return `<svg viewBox="0 0 ${W} ${H}" role="img">${g}</svg>`;
}

// ── Historique ────────────────────────────────────────────────────────────────
async function loadConvs() {
  S.convs = await api('/api/conversations?q=' + encodeURIComponent($('#search').value));
  renderConvs();
}
function renderConvs() {
  const day = 86400000, now = new Date(); now.setHours(0, 0, 0, 0);
  const groupOf = (t) => { const d = t * 1000; return d >= now ? "Aujourd'hui" : d >= now - day ? 'Hier' : d >= now - 7 * day ? '7 derniers jours' : 'Plus ancien'; };
  let html = '', last = '';
  const inMode = (x) => S.mode === 'studio' ? !!x.studio && (!window.Studio?.cur || x.studio === Studio.cur.meta.id) : !x.studio && (S.mode === 'atelier') === !!x.workspace;
  for (const c of S.convs.filter(inMode)) {
    const g = groupOf(c.updated);
    if (g !== last) { html += `<div class="group">${g}</div>`; last = g; }
    html += `<div class="conv ${S.conv?.id === c.id ? 'on' : ''}" data-id="${c.id}" tabindex="0" title="${esc(c.title)}"><span class="t">${esc(c.title)}${c.workspace ? `<small class="conv-ws">${icon('folder')}${esc(c.workspace.split(/[\\/]/).pop())}</small>` : ''}</span>
      <span class="acts"><button data-act="rename" title="Renommer" aria-label="Renommer">${icon('pencil')}</button><button data-act="del" title="Supprimer" aria-label="Supprimer">${icon('trash')}</button></span></div>`;
  }
  $('#convList').innerHTML = html || `<div class="conv-empty">${$('#search').value ? 'Aucun résultat' : S.mode === 'atelier' ? 'Tes tâches d\'atelier apparaîtront ici' : S.mode === 'studio' ? 'Les conversations du projet ouvert apparaîtront ici' : 'Tes discussions apparaîtront ici'}</div>`;
}
$('#convList').addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && e.target.classList.contains('conv')) { e.preventDefault(); e.target.click(); } });
$('#convList').addEventListener('click', async (e) => {
  const row = e.target.closest('.conv'); if (!row) return;
  const act = e.target.closest('[data-act]')?.dataset.act, id = row.dataset.id;
  if (act === 'del') {
    if (!confirm('Supprimer cette conversation ?')) return;
    await api('/api/conversations/' + id, { method: 'DELETE' });
    if (S.conv?.id === id) { S.conv = null; rememberConv(); renderMessages(); }
    return loadConvs();
  }
  if (act === 'rename') {
    const t = prompt('Nouveau titre', row.querySelector('.t').textContent); if (!t) return;
    await api('/api/conversations/' + id, { method: 'PATCH', json: { title: t } }); return loadConvs();
  }
  await openConv(id);
});
// La conversation ouverte est gardée dans l'adresse (#/c/<id>) : un rechargement de la page la rouvre,
// et les boutons Précédent/Suivant du navigateur passent d'une conversation à l'autre.
function rememberConv() {
  const id = S.conv?.id || null, want = id ? '#/c/' + id : '';
  if (location.hash !== want) history.replaceState(null, '', want || location.pathname + location.search);
  if (id) localStorage.setItem('seydam.conv', id); else localStorage.removeItem('seydam.conv');
}
const convFromUrl = () => (location.hash.match(/^#\/c\/([\w-]+)$/) || [])[1] || null;
async function restoreConv() {
  const id = convFromUrl() || localStorage.getItem('seydam.conv');
  if (!id || S.conv?.id === id) return;
  try { await openConv(id); } catch { S.conv = null; rememberConv(); } // conversation supprimée ou d'un autre compte
}
window.addEventListener('hashchange', () => { const id = convFromUrl(); if (id && id !== S.conv?.id && !S.streaming) openConv(id).catch(() => {}); });
async function openConv(id) {
  if (S.streaming) return;
  S.conv = await api('/api/conversations/' + id); rememberConv();
  setMode(S.conv.studio ? 'studio' : S.conv.workspace?.path ? 'atelier' : 'chat', { keep: true });
  if (S.conv.studio) { renderConvs(); renderMessages(true); closeOverlays(); return; }
  if (S.conv.workspace?.path) setWorkspace({ ...S.conv.workspace, name: S.conv.workspace.path.split(/[\\/]/).pop() });
  renderConvs(); renderMessages(true); closeOverlays();
}
function newChat() { if (S.streaming) return; S.conv = null; rememberConv(); renderConvs(); renderMessages(); closeOverlays(); $('#input').focus(); }
$('#newChat').onclick = newChat;
$('#newChatTop').onclick = newChat;
let searchT; $('#search').oninput = () => { clearTimeout(searchT); searchT = setTimeout(loadConvs, 200); };

// ── Messages ──────────────────────────────────────────────────────────────────
const KIT_ICON = { web: 'globe', 'bibliothèque': 'book', code: 'code', 'données': 'chart', 'mémoire': 'database', vision: 'eye', apprentissage: 'grad', 'encyclopédie': 'book' };
const TOOL_LABEL = { research_plan: ['sparkles', 'Plan de recherche'], research_gaps: ['sparkles', 'Ce qui manque'], research_rank: ['book', 'Tri des passages'], switch_model: ['refresh', 'Changement de modèle'],
  web_search: ['globe', 'Recherche web'], search_documents: ['book', 'Recherche dans tes documents'], run_python: ['code', 'Exécution de code'],
  make_chart: ['chart', 'Graphique'], remember: ['database', 'Mémorisation'],
  list_files: ['folder', 'Exploration du dossier'], read_file: ['file', 'Lecture'], search_files: ['book', 'Recherche dans le dossier'],
  write_file: ['pencil', 'Écriture'], edit_file: ['pencil', 'Modification'], move_path: ['folder', 'Déplacement'],
  delete_path: ['trash', 'Mise à la corbeille'], run_command: ['terminal', 'Commande'], create_document: ['word', 'Création de document'] };
// Icône d'un fichier joint selon son extension (tableur, Word, PowerPoint, PDF)
const FILE_TYPES = [[/\.(xlsx|xlsm|xls|ods|csv|tsv)$/i, 'sheet'], [/\.(docx|docm|doc|odt|rtf)$/i, 'word'], [/\.(pptx|ppt|odp)$/i, 'slides'], [/\.pdf$/i, 'pdf']];
const fileIcon = (a) => { const t = (FILE_TYPES.find(([re]) => re.test(a.name || '')) || [, a.kind === 'data' ? 'sheet' : 'file'])[1]; return `<span class="ft ft-${t}">${icon(t)}</span>`; };

function userHTML(m) {
  const files = (m.attachments || []).map((a) => a.kind === 'image'
    ? `<img src="/api/uploads/${a.id}/${encodeURIComponent(a.name)}" alt="${esc(a.name)}">`
    : `<span class="chip">${fileIcon(a)}${esc(a.name)}</span>`).join('');
  return `${files ? `<div class="user-files">${files}</div>` : ''}${m.content ? `<div class="bubble">${esc(m.content)}</div>` : ''}`;
}
const CHEV = () => `<span class="chev">${icon('chevron')}</span>`;
const toolLabel = (n) => TOOL_LABEL[n] || window.MCPUI?.label(n) || ['wrench', n];
function toolHTML(t) {
  const [ic, label] = toolLabel(t.name);
  const a0 = t.args?.query || t.args?.path || t.args?.command || t.args?.source;
  const arg = a0 ? `<span class="t-arg">${t.args?.query ? `« ${esc(a0)} »` : `<code>${esc(String(a0).slice(0, 80))}</code>`}</span>` : '';
  const mark = t.running ? '<span class="spin"></span>' : icon(ic);
  const sec = (title, html, cls = '') => `<div class="tool-sec ${cls}"><div class="tool-sec-h">${title}</div><pre><code>${html}</code></pre></div>`;
  let body = '';
  if (t.code) body += sec('Code', R.highlight(t.code, t.name === 'run_python' ? 'python' : ''));
  if (t.command) body += sec('Commande', R.highlight(t.command, 'shell'));
  if (t.stdout) body += sec('Sortie', esc(t.stdout));
  if (t.stderr) body += sec('Erreurs', esc(t.stderr), 'err');
  return `<details class="tool${t.running ? ' running' : ''}${t.stderr ? ' has-err' : ''}"><summary><span class="t-ic">${mark}</span>`
    + `<span class="t-label"><b>${label}</b>${arg}${t.summary ? `<span class="t-sum">${esc(t.summary)}</span>` : ''}</span>${CHEV()}</summary>`
    + `<div class="tool-body">${body || '<small class="muted">Aucun détail.</small>'}</div></details>`;
}
function stepsHTML(tools, live) {
  if (!tools.length) return '';
  if (tools.length === 1) return `<div class="steps">${toolHTML(tools[0])}</div>`;
  const run = tools.find((t) => t.running);
  const lbl = run ? `${toolLabel(run.name)[1]}…` : `${tools.length} étapes`;
  const names = [...new Set(tools.map((t) => toolLabel(t.name)[1]))].slice(0, 3).join(' · ');
  return `<details class="steps-group${run ? ' running' : ''}" ${live ? 'open' : ''}><summary><span class="t-ic">${run ? '<span class="spin"></span>' : icon('steps')}</span>`
    + `<span class="t-label"><b>${esc(lbl)}</b><span class="t-sum">${esc(names)}</span></span>${CHEV()}</summary><div class="steps">${tools.map(toolHTML).join('')}</div></details>`;
}
function assistantHTML(m, idx, live = false) {
  const corrected = m.feedback?.correction;
  const { think, answer } = splitThink(corrected || m.content, corrected ? '' : m.reasoning);
  const cites = new Set((m.sources || []).map((s) => s.n));
  const skillBadge = m.skill ? `<span class="badge skill" title="${m.skill.auto ? 'Compétence choisie automatiquement' : 'Compétence appelée'}">${icon('sparkles')}@${esc(m.skill.slug)}${m.skill.auto ? ' · auto' : ''}</span>` : '';
  const badges = skillBadge + (m.kits || []).map((k) => `<span class="badge">${icon(KIT_ICON[k] || 'sparkles')}${esc(k)}</span>`).join('');
  const thinking = live && !answer && !(m.tools || []).length;
  if (live && m.waiting) return `<div class="msg-wait">${icon('sparkles')}<span>${esc(m.waiting)}</span></div>`;
  const thinkHTML = think ? `<details class="think${thinking ? ' running' : ''}" ${thinking ? 'open' : ''}><summary><span class="t-ic">${icon('sparkles')}</span><span class="t-label"><b>${thinking ? 'Réflexion en cours…' : 'Raisonnement'}</b></span>${CHEV()}</summary><div class="md think-body">${md(think)}</div></details>` : '';
  const tools = stepsHTML(m.tools || [], live);
  const charts = (m.charts || []).map((c) => `<div class="chart">${chartSVG(c)}</div>`).join('');
  const outs = m.outputs || [], url = (o) => `/api/uploads/${o.id}/${encodeURIComponent(o.name)}`;
  const images = outs.filter((o) => o.kind === 'image').map((o) => `<a class="figure" href="${url(o)}" target="_blank" title="Ouvrir en grand"><img src="${url(o)}" alt="${esc(o.name)}" loading="lazy"></a>`).join('');
  const files = outs.filter((o) => o.kind !== 'image').map((o) => `<a class="file-out" href="${url(o)}" download="${esc(o.name)}">${icon('download')}<span><b>${esc(o.name)}</b><small>${fmtSize(o.size)}</small></span></a>`).join('');
  const produced = images + (files ? `<div class="files-out">${files}</div>` : '');
  const sources = (m.sources || []).length ? `<div class="sources">${m.sources.map((s) => {
    const where = s.url ? new URL(s.url).hostname.replace(/^www\./, '') : s.kind === 'zim' ? s.packageTitle : (s.file || '').split(/[\\/]/).pop();
    const attrs = s.url ? `href="${esc(s.url)}" target="_blank" rel="noopener noreferrer"` : s.kind === 'zim' && s.link ? `href="${esc(s.link)}" target="_blank" rel="noopener"` : `data-doc="${s.n}"`;
    return `<a class="src" ${attrs} data-src="${s.n}" title="${esc((s.text || s.excerpt || s.snippet || '').slice(0, 400))}"><span class="src-n">${s.n}</span><span class="src-t"><b>${esc(s.title)}</b><small>${icon(s.url ? 'globe' : s.kind === 'zim' ? 'book' : 'file')}${esc(where)}</small></span></a>`;
  }).join('')}</div>` : '';
  const body = answer ? `<div class="md ${live ? 'cursor' : ''}">${md(answer, cites)}</div>` : (live && !think && !tools ? '<div class="typing"><i></i><i></i><i></i></div>' : '');
  const fb = m.feedback || {};
  const actions = live ? '' : `<div class="actions" data-i="${idx}">
    <button class="icon-btn ${fb.rating === 'up' ? 'on' : ''}" data-a="up" title="Utile">${icon('up')}</button>
    <button class="icon-btn ${fb.rating === 'down' ? 'on' : ''}" data-a="down" title="À revoir">${icon('down')}</button>
    <button class="icon-btn ${corrected ? 'on' : ''}" data-a="edit" title="Corriger la réponse">${icon('pencil')}</button>
    <button class="icon-btn" data-a="copy" title="Copier">${icon('copy')}</button>
    ${S.status?.kits?.voice ? `<button class="icon-btn" data-a="speak" title="Lire à voix haute">${icon('volume')}</button>` : ''}
    ${idx === S.conv?.messages.length - 1 ? `<button class="icon-btn" data-a="regen" title="Régénérer">${icon('refresh')}</button>` : ''}
    ${m.stats?.tps ? `<span class="stats">${m.stats.tps} tok/s</span>` : ''}${corrected ? '<span class="tag">corrigée par toi</span>' : ''}</div>`;
  const approvals = (m.approvals || []).filter((a) => a.state === 'pending').map(approvalHTML).join('');
  return `${badges ? `<div class="badges">${badges}</div>` : ''}<div class="card">${thinkHTML}${tools}${approvals}${body}${changesHTML(m, live)}${charts}${produced}${sources}</div>${actions}`;
}
// ── Mode agent : accords et modifications ─────────────────────────────────────
function diffHTML(d) {
  return (d || '').split('\n').map((l) => {
    const c = l.startsWith('+++') || l.startsWith('---') ? 'd-file' : l.startsWith('@@') ? 'd-hunk' : l.startsWith('+') ? 'd-add' : l.startsWith('-') ? 'd-del' : '';
    return `<span class="${c}">${esc(l) || ' '}</span>`;
  }).join('\n');
}
const APPROVE_TXT = { write_file: ['pencil', 'Écrire le fichier'], edit_file: ['pencil', 'Modifier le fichier'], move_path: ['folder', 'Déplacer'],
  delete_path: ['trash', 'Mettre à la corbeille'], run_command: ['terminal', 'Exécuter la commande'] };
function approvalHTML(a) {
  if (window.MCPUI?.isConnected(a.name)) return MCPUI.approvalHTML(a);
  const [ic, label] = APPROVE_TXT[a.name] || ['shield', a.name];
  const p = a.preview || {};
  const target = a.name === 'run_command' ? `<pre class="ap-cmd"><code>${R.highlight(p.target || '', 'shell')}</code></pre>` : `<code class="ap-target">${esc(p.target || '')}</code>${p.new ? '<span class="tag">nouveau</span>' : ''}`;
  const diff = p.diff ? `<pre class="diff"><code>${diffHTML(p.diff)}</code></pre>` : '';
  const always = a.name === 'run_command' ? 'Autoriser toutes les commandes' : 'Autoriser toutes les modifications';
  return `<div class="approval" data-ap="${a.id}"><div class="ap-head"><span class="ap-ic">${icon(ic)}</span><b>${label}</b> ${target}</div>
    ${p.error ? `<div class="ap-err">${esc(p.error)}</div>` : ''}${diff}
    <div class="ap-actions"><button type="button" class="btn primary" data-ok="1">Autoriser</button>
    <button type="button" class="btn" data-ok="1" data-always="1" title="Pour la suite de cette réponse">${always}</button>
    <button type="button" class="btn ghost" data-ok="0">Refuser</button></div></div>`;
}
const CHANGE_TXT = { create: 'créé', modify: 'modifié', delete: 'à la corbeille', move: 'déplacé' };
function changesHTML(m, live) {
  const ch = m.changes || [];
  if (!ch.length) return '';
  const rows = ch.map((c) => `<details class="change${c.undone ? ' undone' : ''}"><summary><span class="ch-kind k-${c.kind}">${CHANGE_TXT[c.kind] || c.kind}</span>
      <code>${esc(c.from ? `${c.from} → ${c.path}` : c.path)}</code>${c.undone ? '<span class="tag">annulé</span>' : ''}
      ${!live && !c.undone && S.conv?.id ? `<button type="button" class="icon-btn ch-undo" data-undo="${c.id}" title="Annuler cette modification">${icon('undo')}</button>` : ''}${CHEV()}</summary>
      ${c.diff ? `<pre class="diff"><code>${diffHTML(c.diff)}</code></pre>` : '<small class="muted">Pas de détail.</small>'}</details>`).join('');
  return `<div class="changes"><div class="changes-h">${icon('folder')}<b>${ch.length} fichier${ch.length > 1 ? 's' : ''} touché${ch.length > 1 ? 's' : ''}</b>
    ${S.ws ? `<span class="muted">dans ${esc(S.ws.name)}</span>` : ''}</div>${rows}</div>`;
}

const ATELIER_SUG = [
  ['book', 'Explique-moi ce dossier', 'structure, rôle de chaque fichier', 'Explore ce dossier et explique-moi ce qu\'il contient et comment il est organisé.'],
  ['folder', 'Range et renomme', 'propose un classement, puis applique', 'Propose un rangement plus clair de ce dossier (sous-dossiers, noms de fichiers), puis applique-le après mon accord.'],
  ['code', 'Écris ou corrige du code', 'lit, modifie, lance les tests', 'Trouve et corrige le problème suivant : '],
  ['file', 'Rédige un document', 'à partir des fichiers du dossier', 'À partir des fichiers de ce dossier, rédige un document de synthèse en Markdown : '],
];
function recentFolders() { try { return JSON.parse(localStorage.getItem('seydam.folders') || '[]'); } catch { return []; } }
function rememberFolder(ws) {
  const list = [{ path: ws.path, name: ws.name }, ...recentFolders().filter((f) => f.path !== ws.path)].slice(0, 5);
  localStorage.setItem('seydam.folders', JSON.stringify(list));
}
function atelierHome() {
  const ws = S.ws, recent = recentFolders().filter((f) => f.path !== ws?.path);
  const head = `<div class="logo atelier-logo">${icon('hammer')}</div>`;
  if (!ws) return `<div class="empty atelier">${head}<h2>Atelier</h2>
    <p class="empty-sub">Seydam lit, crée et modifie des fichiers et lance des commandes, <b>uniquement dans le dossier que tu choisis</b>.</p>
    <div class="ws-hero"><button type="button" class="btn primary big" data-home="pick">${icon('folder')} Choisir un dossier de travail</button>
      <small>Chaque modification est sauvegardée et peut être annulée · rien ne quitte ta machine</small></div>
    ${recent.length ? `<div class="recent"><div class="recent-h">${icon('clock')} Dossiers récents</div>${recent.map((f) => `<button type="button" class="recent-row" data-folder="${esc(f.path)}">${icon('folder')}<span><b>${esc(f.name)}</b><small>${esc(f.path)}</small></span></button>`).join('')}</div>` : ''}</div>`;
  const files = (ws.preview || []).slice(0, 8);
  return `<div class="empty atelier"><h2>Que fait-on dans « ${esc(ws.name)} » ?</h2>
    <div class="ws-card"><div class="ws-card-h">${icon('folder')}<span><b>${esc(ws.name)}</b><small>${esc(ws.path)}</small></span>
      <button type="button" class="btn ghost" data-home="pick">Changer</button></div>
      ${files.length ? `<div class="ws-files">${files.map((f) => `<span>${icon(/\/$/.test(f) ? 'folder' : 'file')}${esc(f)}</span>`).join('')}${(ws.preview || []).length > 8 ? `<span class="muted">+ ${ws.preview.length - 8}</span>` : ''}</div>` : '<div class="ws-files"><span class="muted">Dossier vide</span></div>'}
      <div class="ws-policy">${WS_POLICY.map(([k, t]) => `<label class="${ws.policy === k ? 'on' : ''}"><input type="radio" name="homePolicy" value="${k}" ${ws.policy === k ? 'checked' : ''}>${t}</label>`).join('')}</div></div>
    <div class="suggestions">${ATELIER_SUG.map(([ic, t, s, p]) => `<button type="button" data-p="${esc(p)}"><span class="sug-ic">${icon(ic)}</span><span><b>${esc(t)}</b><small>${esc(s)}</small></span></button>`).join('')}</div></div>`;
}

const SUGGESTIONS = [
  ['book', 'Résume mes notes sur un sujet', 'utilise tes documents', 'Résume mes notes sur '],
  ['chart', 'Analyse un fichier CSV', 'joins un fichier, j\'en tire des graphiques', 'Analyse ce fichier et fais un graphique des principales tendances.'],
  ['globe', 'Quoi de neuf sur…', 'recherche web avec sources', 'Quelles sont les dernières nouveautés sur '],
  ['code', 'Écris et teste un script', 'exécution en bac à sable', 'Écris une fonction Python qui '],
];
function greeting() { const h = new Date().getHours(); return h < 5 || h >= 18 ? 'Bonsoir' : 'Bonjour'; }
function renderMessages(scroll = true) {
  const box = $('#messages');
  const empty = !S.conv || !S.conv.messages.length;
  $('#chat').classList.toggle('is-empty', empty);
  if (empty && S.mode === 'atelier') { box.innerHTML = atelierHome(); updateToBottom(); return; }
  if (empty && S.mode === 'studio' && window.Studio?.cur) { box.innerHTML = Studio.emptyHTML(); updateToBottom(); return; }
  if (empty) {
    box.innerHTML = `<div class="empty"><div class="logo">${$('.logo').innerHTML}</div><div class="signature empty-sig">by Seydam Group</div><h2>${greeting()}, que veux-tu savoir ?</h2>
      <p class="empty-sub">${S.status?.model ? `<span class="dot ready"></span>${esc(shortName(S.status.model.name))} tourne en local sur ta machine` : '<span class="spin"></span> Chargement du modèle…'}</p>
      <div class="suggestions">${SUGGESTIONS.map(([ic, t, s, p]) => `<button type="button" data-p="${esc(p)}"><span class="sug-ic">${icon(ic)}</span><span><b>${esc(t)}</b><small>${esc(s)}</small></span></button>`).join('')}</div></div>`;
    updateToBottom();
    return;
  }
  if (box.scrollHeight - box.scrollTop - box.clientHeight < 80) scroll = true;  // déjà en bas : on y reste
  box.innerHTML = `<div class="thread">${S.conv.messages.map((m, i) => `<div class="msg ${m.role}${i === S.conv.messages.length - 1 ? ' last' : ''}" data-i="${i}">${m.role === 'user' ? userHTML(m) : assistantHTML(m, i)}</div>`).join('')}</div>`;
  if (scroll) box.scrollTop = box.scrollHeight;
  updateToBottom();
}
// Bouton « aller en bas » quand on remonte dans la conversation
function updateToBottom() { const b = $('#messages'); $('#toBottom').hidden = b.scrollHeight - b.scrollTop - b.clientHeight < 160; }
$('#messages').addEventListener('scroll', updateToBottom, { passive: true });
$('#toBottom').onclick = () => $('#messages').scrollTo({ top: $('#messages').scrollHeight, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
$('#messages').addEventListener('click', async (e) => {
  const apb = e.target.closest('.approval [data-ok]');
  if (apb) {
    const box = apb.closest('.approval'); box.querySelectorAll('button').forEach((b) => (b.disabled = true));
    try { await api('/api/approve', { method: 'POST', body: JSON.stringify({ id: box.dataset.ap, ok: apb.dataset.ok === '1', always: !!apb.dataset.always }) }); }
    catch (err) { toast('Demande expirée : relance ta question.', { error: true }); }
    return;
  }
  const und = e.target.closest('[data-undo]');
  if (und) {
    e.preventDefault(); und.disabled = true;
    try {
      const r = await api('/api/workspace/undo', { method: 'POST', body: JSON.stringify({ conversationId: S.conv.id, changeId: und.dataset.undo }) });
      toast(r.message); S.conv = await api('/api/conversations/' + S.conv.id); renderMessages(false);
    } catch (err) { und.disabled = false; toast(err.message, { error: true }); }
    return;
  }
  const home = e.target.closest('[data-home="pick"]');
  if (home) { pickFolder(home); return; }
  const rec = e.target.closest('[data-folder]');
  if (rec) { useFolder(rec.dataset.folder); return; }
  const sug = e.target.closest('.suggestions button');
  if (sug) { $('#input').value = sug.dataset.p; autosize(); $('#input').focus(); return; }
  const cp = e.target.closest('.codeblock .copy');
  if (cp) {
    navigator.clipboard.writeText(cp.closest('.codeblock').querySelector('code').textContent);
    cp.classList.add('done'); cp.innerHTML = `${icon('check')}<span>Copié</span>`;
    setTimeout(() => { cp.classList.remove('done'); cp.innerHTML = `${icon('copy')}<span>Copier</span>`; }, 1600);
    return;
  }
  const cite = e.target.closest('.cite');
  if (cite) { const src = cite.closest('.card').querySelector(`[data-src="${cite.dataset.n}"]`); if (src) { src.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); src.classList.add('flash'); setTimeout(() => src.classList.remove('flash'), 1200); } return; }
  const doc = e.target.closest('[data-doc]');
  if (doc) { const msg = S.conv.messages[+doc.closest('.msg').dataset.i]; const s = msg.sources.find((x) => x.n === +doc.dataset.doc); if (s) alert(`${s.title}\n${s.file}\n\n${s.text || ''}`); return; }
  const btn = e.target.closest('.actions [data-a]'); if (!btn) return;
  const i = +btn.closest('.actions').dataset.i, m = S.conv.messages[i];
  const a = btn.dataset.a;
  if (a === 'copy') { navigator.clipboard.writeText(splitThink(m.feedback?.correction || m.content).answer); toast('Copié'); }
  else if (a === 'speak') speak(m.feedback?.correction || m.content, btn);
  else if (a === 'regen') send({ regenerate: true });
  else if (a === 'up' || a === 'down') {
    const rating = m.feedback?.rating === a ? null : a;
    m.feedback = { ...(m.feedback || {}), rating };
    renderStats(await api('/api/feedback', { json: { conversationId: S.conv.id, index: i, rating, correction: m.feedback.correction || null } }));
    renderMessages(false);
  } else if (a === 'edit') editAnswer(i);
});
function editAnswer(i) {
  const m = S.conv.messages[i];
  const card = $(`.msg[data-i="${i}"] .card`);
  card.classList.add('editing');
  card.innerHTML = `<textarea>${esc(m.feedback?.correction || splitThink(m.content).answer)}</textarea>
    <div class="edit-acts"><small style="margin-right:auto;color:var(--muted)">Ta version sera réutilisée pour les questions proches (capacité Apprentissage).</small>
    <button class="btn" data-x="cancel">Annuler</button><button class="btn primary" data-x="save">Enregistrer la correction</button></div>`;
  card.querySelector('textarea').focus();
  card.onclick = async (e) => {
    const x = e.target.dataset.x; if (!x) return;
    if (x === 'save') {
      const correction = card.querySelector('textarea').value.trim();
      m.feedback = { ...(m.feedback || {}), correction: correction && correction !== splitThink(m.content).answer ? correction : null };
      renderStats(await api('/api/feedback', { json: { conversationId: S.conv.id, index: i, rating: m.feedback.rating || null, correction: m.feedback.correction } }));
      toast(m.feedback.correction ? 'Correction enregistrée' : 'Aucune modification');
    }
    card.onclick = null; renderMessages(false);
  };
}

// ── Envoi et flux ─────────────────────────────────────────────────────────────
async function send({ regenerate = false } = {}) {
  if (S.streaming) { S.streaming.abort(); return; }
  const content = $('#input').value.trim();
  if (!regenerate && !content && !S.pending.length) return;
  if (S.pending.some((a) => a.loading)) return toast('Envoi des fichiers en cours…');
  if (S.status?.status === 'error') return toast('Le modèle n\'a pas pu démarrer : ' + (S.status.error || 'voir Réglages'), { error: true });
  if (S.mode === 'atelier' && !S.ws) return toast('Choisis d\'abord un dossier de travail.', { error: true });
  if (S.mode === 'studio' && !window.Studio?.cur) return toast('Ouvre ou crée d\'abord un projet.', { error: true });
  const attachments = S.pending.map(({ id, name, kind }) => ({ id, name, kind }));
  if (!S.conv) S.conv = { id: null, title: content.slice(0, 60), messages: [] };
  if (regenerate) S.conv.messages.pop();
  else S.conv.messages.push({ role: 'user', content, attachments });
  const m = { role: 'assistant', content: '', reasoning: '', kits: [], sources: [], charts: [], tools: [], outputs: [], changes: [], approvals: [] };
  S.conv.messages.push(m);
  $('#input').value = ''; S.pending = []; renderPending(); autosize();
  renderMessages();
  const el = $('#messages .thread').lastElementChild;
  const ctrl = new AbortController(); S.streaming = ctrl; setSendState();
  let raf = 0;
  const paint = () => { if (raf) return; raf = requestAnimationFrame(() => { raf = 0; const box = $('#messages'); const stick = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    el.innerHTML = assistantHTML(m, S.conv.messages.length - 1, true); if (stick) box.scrollTop = box.scrollHeight; }); };
  let t0 = performance.now(), n = 0, streamed = false;
  try {
    // modèle en cours de chargement ou serveur qui redémarre : on attend au lieu d'afficher une erreur
    if (!(await waitServer(m, paint, ctrl))) throw new Error('Seydam ne répond plus. Vérifie que le serveur tourne, puis renvoie ton message.');
    m.waiting = ''; paint(); t0 = performance.now();
    const res = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: ctrl.signal,
      body: JSON.stringify({ conversationId: S.conv.id, content, attachments, regenerate,
        settings: { temperature: S.gen.temperature, maxTokens: S.gen.maxTokens, thinking: S.gen.thinking, system: S.gen.system, voice: VM.on, deep: S.deep && !VM.on && S.mode === 'chat', studio: S.mode === 'studio',
          workspace: S.mode === 'studio' ? Studio.workspace() : S.mode === 'atelier' && S.ws ? { path: S.ws.path, policy: S.ws.policy } : { path: null } } }) });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      streamed = true;
      buf += dec.decode(value, { stream: true });
      const parts = buf.split('\n\n'); buf = parts.pop();
      for (const p of parts) {
        if (!p.startsWith('data: ')) continue;
        const ev = JSON.parse(p.slice(6));
        switch (ev.type) {
          case 'conversation': if (!S.conv.id) { S.conv.id = ev.id; S.conv.title = ev.title; rememberConv(); loadConvs(); } break;
          case 'title': S.conv.title = ev.title; loadConvs(); break;
          case 'delta': m.content += ev.text; n++; liveSpeed(n, t0); if (VM.on) vmFeed(m); break;
          case 'tool_start': if (VM.on) vmState('thinking', TOOL_LABEL[ev.name]?.[1] ? TOOL_LABEL[ev.name][1] + '…' : 'Je cherche…');
            m.tools.push({ name: ev.name, args: ev.args, running: true }); break;
          case 'reasoning': m.reasoning += ev.text; n++; liveSpeed(n, t0); break;
          case 'replace': m.content = ev.text; break;
          case 'round': if (m.content && !m.content.endsWith('\n\n')) m.content += '\n\n'; break;
          case 'kits': m.kits = ev.kits; break;
          case 'skill': m.skill = ev.skill; break;
          case 'model': refreshStatus(); break;
          case 'studio_tasks': if (S.mode === 'studio') Studio.onTasks(ev); break;
          case 'approval': m.approvals.push({ ...ev, state: 'pending' }); notifyApproval(); break;
          case 'approval_done': { const a = m.approvals.find((x) => x.id === ev.id); if (a) a.state = ev.ok ? 'ok' : 'no'; break; }
          case 'sources': m.sources = ev.sources; break;
          case 'tool_end': {
            const t = m.tools.find((x) => x.running && x.name === ev.name) || {};
            Object.assign(t, { running: false, summary: ev.summary, code: ev.code, stdout: ev.stdout, stderr: ev.stderr, command: ev.command });
            if (ev.change) m.changes.push(ev.change);
            if (S.mode === 'studio' && (ev.change || ev.studio)) Studio.onChange(ev.change);
            if (ev.charts) m.charts.push(...ev.charts);
            if (ev.outputs) m.outputs.push(...ev.outputs);
            if (ev.sources) m.sources = [...m.sources, ...ev.sources.filter((s) => !m.sources.some((x) => x.n === s.n))];
            break;
          }
          case 'done': {
            const tm = ev.timings || {};
            m.stats = { tps: +(tm.predicted_per_second || 0).toFixed(1), tokens: tm.predicted_n, pps: Math.round(tm.prompt_per_second || 0) };
            m.kits = ev.kits; if (ev.sources?.length) m.sources = ev.sources;
            if (m.stats.tps) $('#tps').textContent = m.stats.tps;
            if (tm.prompt_n != null && S.status?.plan) setCtxBar((tm.prompt_n || 0) + (tm.predicted_n || 0) + (tm.cache_n || 0));
            break;
          }
          case 'error': m.content += `\n\n**Erreur :** ${ev.error}`; break;
        }
        paint();
      }
    }
  } catch (e) {
    if (e.name !== 'AbortError') {
      const net = /network|failed to fetch|load failed|networkerror/i.test(e.message);
      m.content += net ? (streamed ? '\n\n*La connexion avec Seydam a été coupée (serveur redémarré ?). La réponse partielle est gardée : clique sur Régénérer pour reprendre.*'
                                   : '\n\n*Seydam est injoignable pour le moment. Ton message est gardé : renvoie-le dans un instant.*')
                       : `\n\n**Erreur :** ${e.message}`;
    }
    m.waiting = '';
  } finally {
    cancelAnimationFrame(raf);
    S.streaming = null; setSendState();
    m.tools.forEach((t) => (t.running = false));
    renderMessages(false);
    loadConvs(); refreshStatus();
    if (S.conv.id) api('/api/conversations/' + S.conv.id).then((c) => { if (!S.streaming && S.conv?.id === c.id) { S.conv = c; renderMessages(false); } }).catch(() => {});
    if (VM.on) vmFeed(m, true);
    else if (S.status?.voice?.autoRead && S.status?.kits?.voice && m.content) speak(m.content);
  }
}
// Attend que le serveur réponde et que le modèle soit prêt (chargement, changement de modèle, redémarrage). Max 4 min.
async function waitServer(m, paint, ctrl) {
  for (let i = 0; i < 480; i++) {
    if (ctrl.signal.aborted) return false;
    try {
      const st = await api('/api/status'); S.status = st;
      if (st.status === 'ready') return true;
      if (st.status === 'error') throw new Error(st.error || 'Le modèle n\'a pas pu démarrer.');
      m.waiting = `Chargement de ${st.model?.name || 'du modèle'}…`;
    } catch (e) {
      if (!/network|failed to fetch|load failed|networkerror/i.test(e.message)) throw e;
      m.waiting = 'Seydam redémarre…';
    }
    paint(); await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}
function liveSpeed(n, t0) { const s = (performance.now() - t0) / 1000; if (s > 0.6) $('#tps').textContent = (n / s).toFixed(1); }
function setSendState() {
  const b = $('#sendBtn'); b.classList.toggle('stop', !!S.streaming);
  b.innerHTML = icon(S.streaming ? 'stop' : 'arrow-up'); b.title = S.streaming ? 'Arrêter' : 'Envoyer';
}
$('#composer').addEventListener('submit', (e) => { e.preventDefault(); send(); });
$('#input').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
function autosize() { const t = $('#input'); t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 220) + 'px'; }
$('#input').addEventListener('input', autosize);

// ── Pièces jointes ────────────────────────────────────────────────────────────
async function addFiles(files) {
  for (const f of files) {
    const item = { name: f.name, kind: /^image\//.test(f.type) ? 'image' : /\.(csv|tsv|xlsx|xlsm|xls|ods)$/i.test(f.name) ? 'data' : 'doc', loading: true, preview: /^image\//.test(f.type) ? URL.createObjectURL(f) : null };
    if (item.kind === 'image' && S.status && !S.status.model?.vision) {
      if (!(S.status.models || []).some((x) => x.vision)) toast('Aucun modèle installé ne voit les images : installe un modèle Qwen3-VL (Réglages → Modèles).', { error: true, ms: 6000 });
      else if (S.status.autoModel !== false) api('/api/prewarm', { json: { image: true } }).catch(() => {}); // le modèle de vision charge pendant que tu écris
    }
    S.pending.push(item); renderPending();
    const fd = new FormData(); fd.append('file', f);
    try { Object.assign(item, await api('/api/upload', { method: 'POST', body: fd }), { loading: false }); }
    catch (e) { S.pending = S.pending.filter((x) => x !== item); toast(`${f.name} : ${e.message}`, { error: true }); }
    renderPending();
  }
}
function renderPending() {
  $('#attachments').innerHTML = S.pending.map((a, i) => `<div class="att ${a.loading ? 'loading' : ''}">${a.preview ? `<img src="${a.preview}">` : fileIcon(a)}
    <span>${esc(a.name)}</span><button type="button" data-rm="${i}">${icon('x')}</button></div>`).join('');
}
$('#attachments').addEventListener('click', (e) => { const b = e.target.closest('[data-rm]'); if (b) { S.pending.splice(+b.dataset.rm, 1); renderPending(); } });
$('#attachBtn').onclick = () => $('#fileInput').click();
$('#fileInput').onchange = (e) => { addFiles([...e.target.files]); e.target.value = ''; };
let dragDepth = 0;
$('#chat').addEventListener('dragenter', (e) => { if (e.dataTransfer.types.includes('Files')) { dragDepth++; $('#dropzone').classList.add('on'); } });
$('#chat').addEventListener('dragleave', () => { if (--dragDepth <= 0) { dragDepth = 0; $('#dropzone').classList.remove('on'); } });
$('#chat').addEventListener('dragover', (e) => e.preventDefault());
$('#chat').addEventListener('drop', (e) => { e.preventDefault(); dragDepth = 0; $('#dropzone').classList.remove('on'); addFiles([...e.dataTransfer.files]); });
$('#input').addEventListener('paste', (e) => { const f = [...e.clipboardData.files]; if (f.length) { e.preventDefault(); addFiles(f); } });

// ── Voix : dictée (whisper.cpp local) et lecture (voix locales du système) ─────
let rec = null;
$('#micBtn').onclick = async () => {
  if (!S.status?.voice?.installed) { toast('Installe d\'abord la dictée : Réglages → Voix.'); openSettings('voice'); return; }
  if (rec) return stopRec();
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    const ac = new AudioContext(), src = ac.createMediaStreamSource(stream), proc = ac.createScriptProcessor(4096, 1, 1), chunks = [];
    proc.onaudioprocess = (e) => chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    src.connect(proc); proc.connect(ac.destination);
    rec = { stream, ac, proc, src, chunks };
    $('#micBtn').classList.add('rec'); $('#micBtn').title = 'Arrêter la dictée';
  } catch (e) { toast('Micro inaccessible : ' + e.message, { error: true }); }
};
async function stopRec() {
  const { stream, ac, proc, src, chunks } = rec; rec = null;
  $('#micBtn').classList.remove('rec'); $('#micBtn').title = 'Dicter';
  src.disconnect(); proc.disconnect(); stream.getTracks().forEach((t) => t.stop());
  const rate = ac.sampleRate; await ac.close();
  const wav = encodeWav(chunks, rate); if (!wav) return;
  const t = $('#input'); const ph = t.placeholder; t.placeholder = 'Transcription…';
  try {
    const r = await api('/api/voice/transcribe', { method: 'POST', body: wav, headers: { 'Content-Type': 'audio/wav' } });
    t.value = (t.value ? t.value + ' ' : '') + r.text; autosize(); t.focus();
  } catch (e) { toast(e.message, { error: true }); }
  t.placeholder = ph;
}
function encodeWav(chunks, rate) {
  const len = chunks.reduce((s, c) => s + c.length, 0); if (len < rate * 0.3) return null;
  const pcm = new Float32Array(len); let o = 0; for (const c of chunks) { pcm.set(c, o); o += c.length; }
  const ratio = rate / 16000, out = new Int16Array(Math.floor(len / ratio));
  for (let i = 0; i < out.length; i++) { const v = Math.max(-1, Math.min(1, pcm[Math.floor(i * ratio)])); out[i] = v < 0 ? v * 0x8000 : v * 0x7fff; }
  const wav = new DataView(new ArrayBuffer(44 + out.length * 2));
  const w = (p, s) => [...s].forEach((ch, i) => wav.setUint8(p + i, ch.charCodeAt(0)));
  w(0, 'RIFF'); wav.setUint32(4, 36 + out.length * 2, true); w(8, 'WAVEfmt '); wav.setUint32(16, 16, true); wav.setUint16(20, 1, true); wav.setUint16(22, 1, true);
  wav.setUint32(24, 16000, true); wav.setUint32(28, 32000, true); wav.setUint16(32, 2, true); wav.setUint16(34, 16, true); w(36, 'data'); wav.setUint32(40, out.length * 2, true);
  out.forEach((v, i) => wav.setInt16(44 + i * 2, v, true));
  return wav.buffer;
}
// Langue d'un texte (mots courants + accents) : sert à choisir une voix qui a le bon accent.
const LANG_WORDS = {
  fr: 'le la les des est et une un que qui pour pas vous je tu du au avec ce cette dans sur mais très tout être fait comme ont sont nous il elle',
  en: 'the and is are you to of in that it for what with this have be your do did we can was how about would like my me there they will',
  es: 'el los las es y una que por para con como pero muy usted yo está qué hay tiene también del',
  de: 'der die das und ist nicht ich du ein eine mit zu auf für sie wir auch sehr haben',
  it: 'il gli è una che per non con sono questo della anche come più molto io',
};
const LANG_SETS = Object.fromEntries(Object.entries(LANG_WORDS).map(([k, v]) => [k, new Set(v.split(' '))]));
function detectLang(t) {
  const ar = (t.match(/[؀-ۿ]/g) || []).length;
  if (ar > 3 && ar > t.length * 0.25) return 'ar';
  const words = t.toLowerCase().match(/\p{L}+/gu) || [];
  if (words.length < 3) return null;
  const sc = Object.fromEntries(Object.keys(LANG_SETS).map((k) => [k, 0]));
  for (const w of words) for (const k in LANG_SETS) if (LANG_SETS[k].has(w)) sc[k]++;
  if (/[éèêàçùœ]/i.test(t)) sc.fr += 1.5;
  if (/[ñ¿¡]/i.test(t)) sc.es += 2;
  if (/[äöüß]/i.test(t)) sc.de += 2;
  const [a, b] = Object.entries(sc).sort((x, y) => y[1] - x[1]);
  return a[1] >= 2 && a[1] >= b[1] * 1.4 ? a[0] : null;
}
const LANG_NAME = { fr: 'française', en: 'anglaise', es: 'espagnole', de: 'allemande', it: 'italienne', ar: 'arabe' };
const missingVoice = new Set();
function pickVoice(lang) {
  const vs = localVoices(), mine = vs.find((v) => v.name === S.gen.ttsVoice);
  if (!lang) return mine || vs.find((v) => /^fr/i.test(v.lang)) || vs[0] || null;
  const of = (v) => v.lang.toLowerCase().startsWith(lang);
  if (mine && of(mine)) return mine;
  const v = vs.find((x) => of(x) && /natural|neural/i.test(x.name)) || vs.find(of);
  if (v) return v;
  if (!missingVoice.has(lang) && LANG_NAME[lang]) {
    missingVoice.add(lang);
    toast(`Aucune voix ${LANG_NAME[lang]} n'est installée sur Windows : je lis avec la voix par défaut. Ajoute-en une dans Paramètres → Heure et langue → Voix.`, { ms: 9000 });
  }
  return mine || vs[0] || null;
}
function utter(text, lang) {
  const u = new SpeechSynthesisUtterance(text);
  u.voice = pickVoice(lang);
  u.lang = u.voice?.lang || (lang ? lang : 'fr-FR');
  return u;
}
function localVoices() { return speechSynthesis.getVoices().filter((v) => v.localService); }
function speak(text, btn) {
  if (speechSynthesis.speaking) { speechSynthesis.cancel(); return; }
  const t = plain(text);
  const u = utter(t, detectLang(t));
  if (btn) { btn.classList.add('on'); u.onend = u.onerror = () => btn.classList.remove('on'); }
  speechSynthesis.speak(u);
}

// ── Mode agent : dossier de travail ─────────────────────────────────────────────
S.ws = null;
const WS_POLICY = [['ask', 'Demander avant chaque modification', 'Lecture libre ; écritures et commandes sur accord'],
  ['edits', 'Modifications libres', 'Les commandes demandent toujours ton accord'], ['all', 'Tout autoriser', 'Aucune question (sauvegardes et annulation conservées)']];
function setWorkspace(ws) {
  S.ws = ws;
  const b = $('#wsBtn'); b.classList.toggle('on', !!ws); b.setAttribute('aria-pressed', String(!!ws));
  $('#wsLabel').textContent = ws ? ws.name : 'Dossier';
  b.title = ws ? `Mode agent dans ${ws.path}` : 'Mode agent : Seydam travaille dans un dossier de ton choix';
  window.IDE?.onWorkspace(ws);
  $('#input').placeholder = ws ? `Que dois-je faire dans « ${ws.name} » ?` : S.mode === 'atelier' ? 'Choisis d\'abord un dossier de travail' : (S.deep ? 'Quel sujet veux-tu explorer en profondeur ?' : 'Pose ta question à Seydam AI');
}
function renderWsMenu() {
  const ws = S.ws;
  $('#wsMenu').innerHTML = `<div class="mm-title">Atelier · dossier de travail</div>
    ${ws ? `<div class="ws-current">${icon('folder')}<span><b>${esc(ws.name)}</b><small>${esc(ws.path)}</small></span></div>` : `<p class="ws-intro">Seydam lit, crée et modifie des fichiers et lance des commandes <b>uniquement dans ce dossier</b>. Chaque modification est sauvegardée et peut être annulée.</p>`}
    <button type="button" class="mm-link" data-ws="pick">${icon('folder')} ${ws ? 'Changer de dossier…' : 'Choisir un dossier…'}</button>
    <div class="ws-path"><input type="text" placeholder="ou colle un chemin, ex. C:\\Users\\toi\\Documents\\projet" value="" aria-label="Chemin du dossier"><button type="button" class="btn" data-ws="use">Utiliser</button></div>
    ${ws ? `<div class="mm-sep"></div><div class="mm-title">Autorisations</div>${WS_POLICY.map(([k, t, s]) => `<label class="mm-row"><input type="radio" name="wsPolicy" value="${k}" ${ws.policy === k ? 'checked' : ''}><span class="txt">${t}<small>${s}</small></span></label>`).join('')}
    <div class="mm-sep"></div><button type="button" class="mm-link danger" data-ws="leave">${icon('x')} Fermer ce dossier</button>` : ''}`;
}
function toggleWsMenu(open = $('#wsMenu').hidden) {
  $('#wsMenu').hidden = !open; $('#wsBtn').setAttribute('aria-expanded', String(open));
  if (open) { if (typeof toggleModelMenu === 'function') toggleModelMenu(false); renderWsMenu(); }
}
async function useFolder(path) {
  try {
    const r = await api('/api/workspace/check', { method: 'POST', body: JSON.stringify({ path }) });
    if (S.mode !== 'atelier') setMode('atelier');
    setWorkspace({ path: r.path, name: r.name, preview: r.preview, policy: S.ws?.policy || 'ask' }); rememberFolder(S.ws); toggleWsMenu(false);
    if (!S.conv?.messages?.length) renderMessages();
    toast(`Atelier ouvert dans « ${r.name} » : décris ce que je dois faire.`); $('#input').focus();
  } catch (err) { toast(err.message, { error: true }); }
}
$('#wsBtn').onclick = (e) => { e.stopPropagation(); toggleWsMenu(); };
$('#wsMenu').addEventListener('click', async (e) => {
  e.stopPropagation();
  const b = e.target.closest('[data-ws]'); if (!b) return;
  if (b.dataset.ws === 'use') { const v = $('#wsMenu .ws-path input').value.trim(); if (v) useFolder(v); return; }
  if (b.dataset.ws === 'leave') { setWorkspace(null); toggleWsMenu(false); toast('Dossier fermé.'); return; }
  if (b.dataset.ws === 'pick') pickFolder(b);
});
async function pickFolder(b) {
  b.disabled = true; toast('Choisis le dossier dans la fenêtre qui vient de s\'ouvrir…', { ms: 4000 });
  try { const r = await api('/api/workspace/pick', { method: 'POST', body: JSON.stringify({ initial: S.ws?.path || null }) }); if (r.path) await useFolder(r.path); }
  catch (err) { toast(err.message, { error: true }); } finally { b.disabled = false; }
}
$('#messages').addEventListener('change', (e) => {
  if (e.target.name === 'homePolicy' && S.ws) { S.ws.policy = e.target.value; renderMessages(); }
});
// ── Modes : Discussion / Atelier ───────────────────────────────────────────────
S.mode = ['atelier', 'studio'].includes(localStorage.getItem('seydam.mode')) ? localStorage.getItem('seydam.mode') : 'chat';
function setMode(mode, { keep = false } = {}) {
  if (S.streaming && !keep) return;
  S.mode = mode; localStorage.setItem('seydam.mode', mode);
  const was = $('#app').classList.contains('mode-studio');
  $('#app').classList.toggle('mode-atelier', mode === 'atelier');
  $('#app').classList.toggle('mode-studio', mode === 'studio');
  $('#app').dataset.mode = mode;
  for (const b of $$('.mode-switch [data-mode]')) b.setAttribute('aria-selected', String(b.dataset.mode === mode));
  $('#newChatLbl').textContent = mode === 'atelier' ? 'Nouvelle tâche' : mode === 'studio' ? 'Nouvelle conversation' : 'Nouvelle discussion';
  if (mode !== 'atelier') setWorkspace(null);
  if (mode === 'studio') window.Studio?.enter(); else if (was) window.Studio?.leave();
  window.IDE?.onMode(mode);
  if (!keep) { S.conv = null; rememberConv(); renderMessages(); }
  renderConvs();
  if (mode === 'atelier' && !S.ws) $('#input').placeholder = 'Choisis d\'abord un dossier de travail';
}
for (const b of $$('.mode-switch [data-mode]')) b.onclick = () => { if (S.mode !== b.dataset.mode) setMode(b.dataset.mode); };
setMode(S.mode, { keep: true });
// (le menu est dans le formulaire de saisie : pas de <form> imbriqué, Entrée est gérée ici)
$('#wsMenu').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && e.target.matches('.ws-path input')) { e.preventDefault(); e.stopPropagation(); const v = e.target.value.trim(); if (v) useFolder(v); }
  if (e.key === 'Escape') { e.stopPropagation(); toggleWsMenu(false); $('#wsBtn').focus(); }
});
$('#wsMenu').addEventListener('change', (e) => { if (e.target.name === 'wsPolicy' && S.ws) S.ws.policy = e.target.value; });
document.addEventListener('click', (e) => { if (!$('#wsMenu').hidden && !e.target.closest('.ws-pick')) toggleWsMenu(false); });
function notifyApproval() {
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') new Notification('Seydam AI attend ton accord');
  document.title = '● Accord demandé · Seydam AI';
  setTimeout(() => { if (!document.hidden) document.title = 'Seydam AI'; }, 4000);
}

// ── Recherche approfondie ───────────────────────────────────────────────────────
S.deep = false;
function renderDeep() {
  const b = $('#deepBtn'), web = !!S.status?.kits?.web;
  b.classList.toggle('on', S.deep && web); b.setAttribute('aria-pressed', String(S.deep && web)); b.disabled = !web;
  b.title = web ? 'Recherche approfondie : plusieurs recherches web, lecture des pages, rapport sourcé' : 'Active la capacité Recherche web pour utiliser la recherche approfondie';
  if (!S.ws && S.mode !== 'studio') $('#input').placeholder = S.mode === 'atelier' ? 'Choisis d\'abord un dossier de travail' : S.deep && web ? 'Quel sujet veux-tu explorer en profondeur ?' : 'Pose ta question à Seydam AI';
}
$('#deepBtn').onclick = () => { S.deep = !S.deep; renderDeep(); $('#input').focus(); };

// ── Sélecteur de modèle (barre de saisie) ─────────────────────────────────────
const shortName = (n) => String(n || '').replace(/\s*\((MoE|dense)\)/i, '');
function renderModelBtn() {
  const s = S.status, el = $('#modelBtnName');
  if (!s) return;
  if (S.switching) el.innerHTML = `<span class="spin"></span> ${esc(shortName(S.switching.name))}`;
  else if (s.status === 'loading') el.innerHTML = `<span class="spin"></span> ${esc(shortName(s.model?.name || '…'))}`;
  else el.textContent = s.model ? shortName(s.model.name) : 'Aucun modèle';
}
function renderModelMenu() {
  const s = S.status || {}, busy = !!(S.streaming || S.switching || s.status === 'loading');
  const items = (s.models || []).map((m) => {
    const on = m.id === s.model?.id;
    const tags = (m.tags || []).filter((t) => t !== 'vision').slice(0, 2);
    const desc = [m.tps ? `${m.measured ? '' : '~'}${m.tps} tok/s` : null, m.ctx ? `${Math.round(m.ctx / 1024)}k de contexte` : null, m.quant, ...tags].filter(Boolean).join(' · ');
    return `<button type="button" class="mm-item" role="menuitemradio" aria-checked="${on}" data-mid="${m.id}" ${busy && !on ? 'disabled' : ''}>
      <span class="check">${on ? icon('check') : ''}</span><span class="txt"><b>${esc(shortName(m.name))}${m.vision ? '<span class="tag-s acc">vision</span>' : ''}</b><small>${esc(desc)}</small></span></button>`;
  }).join('') || '<div class="mm-row"><span class="txt">Aucun modèle installé</span></div>';
  const think = s.models?.find((m) => m.id === s.model?.id)?.thinking
    ? `<label class="mm-row"><span class="txt">Réflexion approfondie<small>Raisonne avant de répondre : plus juste, plus lent</small></span><span class="switch"><input type="checkbox" id="mmThink" ${S.gen.thinking ? 'checked' : ''}><i></i></span></label>`
    : `<div class="mm-row" style="cursor:default"><span class="txt">Réflexion approfondie<small>Non disponible avec ce modèle</small></span></div>`;
  const auto = (s.models || []).length > 1
    ? `<label class="mm-row"><span class="txt">Choix automatique<small>Image → vision, code → modèle code, problème difficile → modèle qui réfléchit</small></span><span class="switch"><input type="checkbox" id="mmAuto" ${s.autoModel !== false ? 'checked' : ''}><i></i></span></label>` : '';
  $('#modelMenu').innerHTML = `<div class="mm-title">Modèle${busy ? ' · patiente…' : ''}</div>${items}<div class="mm-sep"></div>${think}${auto}<div class="mm-sep"></div>
    <button type="button" class="mm-link" data-manage>${icon('download')} Installer ou optimiser des modèles…</button>`;
}
function toggleModelMenu(open = $('#modelMenu').hidden) {
  $('#modelMenu').hidden = !open; $('#modelBtn').setAttribute('aria-expanded', open);
  if (open) { renderModelMenu(); ($('#modelMenu .mm-item[aria-checked="true"]') || $('#modelMenu .mm-item'))?.focus(); }
}
async function switchModel(id) {
  const s = S.status; const m = s.models.find((x) => x.id === id);
  toggleModelMenu(false);
  if (!m || id === s.model?.id) return;
  if (S.streaming) return toast('Attends la fin de la réponse en cours.');
  S.switching = m; renderModelBtn();
  toast(`Chargement de ${shortName(m.name)}… (le modèle précédent est libéré de la mémoire)`, { ms: 5000 });
  setTimeout(refreshStatus, 400);
  try {
    const r = await api('/api/model', { json: { id } });
    if (!r.ok) toast(`Échec du chargement : ${r.error}`, { error: true, ms: 8000 });
    else toast(`${shortName(m.name)} est prêt`);
  } catch (e) { toast(e.message, { error: true }); }
  S.switching = null;
  await refreshStatus();
  if (!S.conv) renderMessages();
}
$('#modelBtn').onclick = (e) => { e.stopPropagation(); toggleModelMenu(); };
$('#modelMenu').addEventListener('click', (e) => {
  e.stopPropagation();
  const it = e.target.closest('.mm-item'); if (it && !it.disabled) return switchModel(it.dataset.mid);
  if (e.target.closest('[data-manage]')) { toggleModelMenu(false); openSettings('models'); }
});
$('#modelMenu').addEventListener('change', (e) => {
  if (e.target.id === 'mmThink') { S.gen.thinking = e.target.checked; saveGen(); }
  if (e.target.id === 'mmAuto') { S.status.autoModel = e.target.checked; api('/api/settings', { method: 'PUT', body: JSON.stringify({ autoModel: e.target.checked }) }); }
});
$('#modelMenu').addEventListener('keydown', (e) => {
  const items = $$('#modelMenu .mm-item:not(:disabled)'), i = items.indexOf(document.activeElement);
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); items[(i + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus(); }
  if (e.key === 'Escape') { e.stopPropagation(); toggleModelMenu(false); $('#modelBtn').focus(); }
});
document.addEventListener('click', () => { if (!$('#modelMenu').hidden) toggleModelMenu(false); });

// ── Mode conversation vocale (mains libres) ─────────────────────────────────
// Écoute → fin de phrase détectée par silence → whisper.cpp local → modèle → lecture phrase par phrase → écoute.
const VM = { on: false, phase: 'off', muted: false, stream: null, ac: null, proc: null, src: null, frames: [], speech: 0, silence: 0, floor: 0.01, spoken: 0, queue: 0, idleResolve: null };
const VAD = { minSpeech: 0.35, endSilence: 0.85, maxUtter: 30 };
function vmState(phase, label) {
  VM.phase = phase;
  const el = $('#voiceMode'); el.classList.toggle('thinking', phase === 'thinking'); el.classList.toggle('speaking', phase === 'speaking');
  $('#vmState').textContent = label || { listening: VM.muted ? 'Micro coupé' : "À l'écoute…", hearing: 'Je t\'écoute…', transcribing: 'Transcription…', thinking: 'Je réfléchis…', speaking: 'Seydam parle…' }[phase] || '';
}
async function startVoiceMode() {
  if (VM.on) return;
  if (!S.status?.voice?.installed) { toast('Le mode conversation utilise la dictée locale : installe-la dans Réglages → Voix.'); openSettings('voice'); return; }
  if (S.status?.status !== 'ready') return toast('Le modèle n\'est pas encore prêt.', { error: true });
  if (S.streaming) return toast('Attends la fin de la réponse en cours.');
  try {
    VM.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch (e) { return toast('Micro inaccessible : ' + e.message, { error: true }); }
  VM.ac = new AudioContext(); VM.src = VM.ac.createMediaStreamSource(VM.stream); VM.proc = VM.ac.createScriptProcessor(2048, 1, 1);
  VM.proc.onaudioprocess = (e) => vmAudio(e.inputBuffer.getChannelData(0));
  VM.src.connect(VM.proc); VM.proc.connect(VM.ac.destination);
  Object.assign(VM, { on: true, muted: false, frames: [], speech: 0, silence: 0, floor: 0.01, lang: null });
  $('#vmModel').textContent = S.status?.model?.name || '';
  $('#vmSaid').textContent = ''; $('#vmReply').textContent = ''; $('#vmMute').classList.remove('off'); $('#voiceMode').classList.remove('muted');
  $('#voiceMode').hidden = false; vmState('listening');
}
function stopVoiceMode() {
  if (!VM.on) return;
  VM.on = false; speechSynthesis.cancel(); if (S.streaming) S.streaming.abort();
  try { VM.src.disconnect(); VM.proc.disconnect(); } catch {}
  VM.stream?.getTracks().forEach((t) => t.stop()); VM.ac?.close();
  $('#voiceMode').hidden = true; $('#orb').style.setProperty('--lvl', 0); vmState('off');
  VM.idleResolve?.();
}
function vmAudio(buf) {
  let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
  const rms = Math.sqrt(sum / buf.length), dt = buf.length / VM.ac.sampleRate;
  const listening = VM.phase === 'listening' || VM.phase === 'hearing';
  $('#orb').style.setProperty('--lvl', listening && !VM.muted ? Math.min(1, rms * 12) : 0);
  if (!listening || VM.muted) return;
  const thr = Math.max(0.012, VM.floor * 3);
  if (VM.phase === 'listening') {
    VM.floor = VM.floor * 0.97 + Math.min(rms, 0.05) * 0.03;            // bruit de fond
    VM.frames.push(new Float32Array(buf)); if (VM.frames.length > 8) VM.frames.shift();  // garde le début du mot
    if (rms > thr) { VM.speech += dt; if (VM.speech > 0.12) vmState('hearing'); } else VM.speech = 0;
    return;
  }
  VM.frames.push(new Float32Array(buf)); VM.speech += dt;
  VM.silence = rms > thr * 0.7 ? 0 : VM.silence + dt;
  if (VM.silence > VAD.endSilence || VM.speech > VAD.maxUtter) {
    const frames = VM.frames, speech = VM.speech;
    Object.assign(VM, { frames: [], speech: 0, silence: 0 });
    if (speech < VAD.minSpeech + VAD.endSilence) { vmState('listening'); return; }
    vmTurn(frames);
  }
}
async function vmTurn(frames) {
  vmState('transcribing');
  let text = '';
  try {
    const wav = encodeWav(frames, VM.ac.sampleRate);
    // si la conversation est passée dans une autre langue que celle réglée, whisper détecte la langue lui-même
    const base = S.status?.voice?.lang || 'fr';
    const q = VM.lang && base !== 'auto' && VM.lang !== base ? '?lang=auto' : '';
    if (wav) text = (await api('/api/voice/transcribe' + q, { method: 'POST', body: wav, headers: { 'Content-Type': 'audio/wav' } })).text.trim();
  } catch (e) { toast(e.message, { error: true }); }
  // whisper renvoie parfois des marqueurs de non-parole : on les ignore
  if (!VM.on) return;
  if (!text || /^[\[(].*[\])]$/.test(text) || text.replace(/[^\p{L}\p{N}]/gu, '').length < 2) { vmState('listening'); return; }
  $('#vmSaid').textContent = '« ' + text + ' »'; $('#vmReply').textContent = '';
  VM.spoken = 0; VM.queue = 0;
  vmState('thinking');
  $('#input').value = text;
  await send();
  await vmSpeechIdle();
  if (VM.on) { VM.frames = []; vmState('listening'); }
}
// Lit la réponse au fil de l'eau, phrase par phrase, sans attendre la fin de la génération.
function vmFeed(m, final = false) {
  if (!VM.on) return;
  const answer = splitThink(m.content).answer;
  $('#vmReply').textContent = plain(answer).slice(-600);
  let rest = answer.slice(VM.spoken);
  const fence = rest.indexOf('```');
  if (fence >= 0 && (rest.slice(fence + 3).indexOf('```') < 0) && !final) rest = rest.slice(0, fence); // bloc de code pas encore fermé
  let cut = final ? rest.length : -1;
  if (!final) { const re = /[.!?…:;](?=\s)|\n/g; let x; while ((x = re.exec(rest))) cut = x.index + 1; }
  if (cut <= 0) { if (final) vmCheckIdle(); return; }
  const chunk = rest.slice(0, cut); VM.spoken += cut;
  const say = plain(chunk);
  if (!say) { if (final) vmCheckIdle(); return; }
  // langue de la phrase ; à défaut, celle de toute la réponse (les phrases courtes sont ambiguës)
  const lang = detectLang(say) || detectLang(plain(answer)) || VM.lang;
  if (lang) VM.lang = lang;
  const u = utter(say, lang); u.rate = 1.05;
  VM.queue++;
  u.onstart = () => { if (VM.on) vmState('speaking'); };
  u.onend = u.onerror = () => { VM.queue--; vmCheckIdle(); };
  speechSynthesis.speak(u);
  if (final) vmCheckIdle();
}
function vmCheckIdle() { if (VM.queue <= 0 && !S.streaming && VM.idleResolve) { const r = VM.idleResolve; VM.idleResolve = null; r(); } }
function vmSpeechIdle() { return new Promise((res) => { VM.idleResolve = res; vmCheckIdle(); }); }
function vmInterrupt() {
  if (!VM.on) return;
  if (S.streaming) S.streaming.abort();
  VM.spoken = 1e9; // ignore la suite de la réponse interrompue
  speechSynthesis.cancel(); VM.queue = 0; vmCheckIdle();
  VM.frames = []; vmState('listening');
}
$('#talkBtn').onclick = startVoiceMode;
$('#vmEnd').onclick = stopVoiceMode;
$('#orb').onclick = () => { if (VM.phase === 'speaking' || VM.phase === 'thinking') vmInterrupt(); };
$('#vmMute').onclick = () => {
  VM.muted = !VM.muted; VM.frames = []; VM.speech = 0;
  $('#vmMute').classList.toggle('off', VM.muted); $('#vmMute').innerHTML = icon(VM.muted ? 'mic-off' : 'mic');
  $('#voiceMode').classList.toggle('muted', VM.muted); if (VM.phase === 'listening' || VM.phase === 'hearing') vmState('listening');
};
document.addEventListener('keydown', (e) => {
  if (!VM.on) return;
  if (e.key === 'Escape') { e.stopImmediatePropagation(); stopVoiceMode(); }
  else if (e.code === 'Space') { e.preventDefault(); vmInterrupt(); }
}, true);

// ── Kits ──────────────────────────────────────────────────────────────────────
const KITS = [
  ['web', 'globe', 'Recherche web', () => (S.status?.web?.searxng ? 'SearXNG, sources citées' : 'DuckDuckGo, sources citées')],
  ['memory', 'database', 'Mémoire', () => 'préférences long terme'],
  ['docs', 'book', 'Documents', () => { const d = S.status?.docs || {}; return d.indexing ? `indexation ${d.done}/${d.total}…` : S.status?.folders?.length || d.chunks ? `tes documents · ${d.files} fichiers` : '<a data-open="docs">choisir ton coffre Obsidian</a>'; }],
  ['code', 'code', 'Code', () => 'exécution en bac à sable'],
  ['data', 'chart', 'Données', () => 'CSV, graphiques'],
  ['vision', 'eye', 'Vision', () => (S.status?.model?.vision ? 'comprendre les images' : '<span class="warn">modèle sans vision</span> · <a data-open="models">changer</a>')],
  ['voice', 'mic', 'Voix', () => (S.status?.voice?.installed ? 'dictée et lecture' : 'lecture · <a data-open="voice">installer la dictée</a>')],
  ['knowledge', 'book', 'Encyclopédie', () => { const n = S.status?.knowledgePackages ?? 0; return n ? `hors ligne · ${n} paquet${n > 1 ? 's' : ''}` : '<a data-savoirs="connaissances">installer un paquet</a>'; }],
  ['learn', 'grad', 'Apprentissage', () => 'corrections collectées'],
];
function renderKits() {
  const k = S.status?.kits || {};
  $('#kitList').innerHTML = KITS.map(([id, ic, name, sub]) => `<div class="kit${k[id] ? ' on' : ''}"><span class="kit-ic">${icon(ic)}</span><div class="txt"><b>${name}</b><small>${sub()}</small></div>
    <label class="switch"><input type="checkbox" data-kit="${id}" ${k[id] ? 'checked' : ''}><i></i></label></div>`).join('');
  $('#preset').value = S.status?.kitPreset || 'personnalise';
  $('#micBtn').style.display = $('#talkBtn').style.display = k.voice ? '' : 'none';
  const n = KITS.filter(([id]) => k[id]).length;
  $('#kitCount').textContent = S.status ? `${n}/${KITS.length}` : '';
}
$('#kitList').addEventListener('change', async (e) => {
  const id = e.target.dataset.kit; if (!id) return;
  const kits = { ...S.status.kits, [id]: e.target.checked };
  Object.assign(S.status, await api('/api/kits', { method: 'PUT', json: { kits } }));
  renderKits();
});
$('#kitList').addEventListener('click', (e) => { const a = e.target.closest('[data-open]'); if (a) openSettings(a.dataset.open); });
$('#preset').onchange = async (e) => { Object.assign(S.status, await api('/api/kits', { method: 'PUT', json: { preset: e.target.value } })); renderKits(); };
$('#autoRead').onchange = (e) => api('/api/settings', { method: 'PUT', json: { autoRead: e.target.checked } }).then(refreshStatus);
function renderStats(l) { if (!l) return; $('#stUp').textContent = l.utiles; $('#stDown').textContent = l.aRevoir; $('#stCorr').textContent = l.corrections; $('#stConv').textContent = l.conversations; }
function setCtxBar(used) { const ctx = S.status.plan.ctx, pct = Math.min(100, (used / ctx) * 100); $('#ctxBar').style.width = pct + '%'; $('#ctxInfo').textContent = `${used.toLocaleString('fr')} / ${ctx.toLocaleString('fr')}`; }

// ── Statut et tâches ──────────────────────────────────────────────────────────
async function refreshStatus() {
  let s; try { s = await api('/api/status'); } catch { $('#dot').className = 'dot error'; $('#statusTxt').textContent = 'serveur injoignable'; return; }
  const hadModel = !!S.status?.model;
  S.status = s;
  $('#dot').className = 'dot ' + s.status;
  const name = s.model?.id || 'seydam-ai';
  $('#statusTxt').textContent = { ready: `${name} prêt`, loading: `chargement de ${name}…`, error: 'erreur moteur', stopped: 'arrêté' }[s.status] || s.status;
  if (s.error) $('#statusTxt').title = s.error;
  if (s.notice && s.notice !== S.lastNotice) toast(s.notice, { ms: 9000 }); // ex. débordement en mémoire partagée
  S.lastNotice = s.notice || null;
  if (s.unifiedMemory && s.status === 'ready') $('#statusTxt').textContent += ' · mémoire partagée';
  $('#modelPill').textContent = s.model ? `${s.model.name} · ${s.model.quant}` : '—';
  if (s.plan) {
    const p = s.plan;
    $('#split').textContent = p.mode === 'gpu' ? '100 % GPU' : p.mode === 'moe-hybrid' ? `GPU + ${p.nCpuMoe} couches d'experts en RAM` : p.mode === 'hybrid' ? `${p.ngl} couches GPU` : 'CPU';
    if ($('#ctxInfo').textContent === '—') $('#ctxInfo').textContent = p.ctx.toLocaleString('fr') + ' tokens';
    if ($('#tps').textContent === '—') $('#tps').textContent = p.measured ? p.measured.tg.toFixed(1) : '~' + (p.estimates?.tps ?? '—');
  }
  const g = s.hardware?.gpus?.find((x) => !x.integrated);
  $('#gpuInfo').textContent = g ? `${g.name.replace(/NVIDIA GeForce |AMD Radeon |Laptop GPU/g, '').trim()} · ${Math.round(g.vram / GB)} Go` : 'aucun';
  $('#autoRead').checked = !!s.voice?.autoRead;
  renderModelBtn(); renderDeep(); if (!$('#modelMenu').hidden) renderModelMenu();
  renderKits(); renderStats(s.learn);
  if (!hadModel && s.model && !S.conv) renderMessages();
  trackJobs(s.jobs || []);
  if (s.status === 'loading' || (s.jobs || []).some((j) => j.status === 'running') || s.docs?.indexing) setTimeout(refreshStatus, 1500);
  if (!$('#settings').hidden) refreshTabLive();
}
function trackJobs(jobs) {
  for (const j of jobs) {
    const prev = S.jobs.get(j.id);
    if (prev?.status === 'running' && j.status !== 'running') {
      toast(j.status === 'done' ? `✔ ${j.label}` : `✖ ${j.label} : ${j.error}`, { error: j.status === 'error', ms: 6000 });
      if (!$('#settings').hidden) renderTab();
    }
    S.jobs.set(j.id, j);
  }
}

// ── Réglages ──────────────────────────────────────────────────────────────────
let currentTab = 'models';
function openSettings(tab = 'models') { $('#settings').hidden = false; selectTab(tab); }
$('#settingsBtn').onclick = () => openSettings(currentTab);
$('#settings').addEventListener('click', (e) => { if (e.target.id === 'settings' || e.target.closest('[data-close]')) $('#settings').hidden = true; });
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (!$('#settings').hidden) { $('#settings').hidden = true; return; }
  closeOverlays();
});
$('#tabs').onclick = (e) => { const b = e.target.closest('[data-tab]'); if (b) selectTab(b.dataset.tab); };
function selectTab(t) { currentTab = t; $$('#tabs button').forEach((b) => b.classList.toggle('on', b.dataset.tab === t)); renderTab(); }
const jobFor = (kind) => [...S.jobs.values()].find((j) => j.kind === kind && j.status === 'running');
const jobBar = (j) => j ? `<small>${esc(j.file || j.label)} — ${j.total ? Math.round(j.done / j.total * 100) : 0} % ${j.speed ? '· ' + (j.speed / 1048576).toFixed(1) + ' Mo/s' : ''}</small><div class="progress"><i style="width:${j.total ? j.done / j.total * 100 : 3}%"></i></div>` : '';
function refreshTabLive() { if (['models', 'docs', 'voice'].includes(currentTab) && [...S.jobs.values()].some((j) => j.status === 'running') || (currentTab === 'docs' && S.status.docs?.indexing)) renderTab(); }

async function renderTab() {
  const B = $('#tabBody'), s = S.status || {};
  if (currentTab === 'about') {  // filiale de Seydam Group
    B.innerHTML = `<div class="about"><div class="about-head"><div class="logo about-logo">${$('.brand .logo').innerHTML}</div><div><h3>Seydam AI</h3>
      <p class="sub">Version ${esc(s.version || '—')} · une société de Seydam Group</p><div class="signature">by Seydam Group</div></div></div>
      <p>Assistant d'intelligence artificielle <b>100 % local</b> : les modèles tournent sur ta machine, tes conversations, documents et projets ne la quittent pas.</p>
      <p class="sub">Seydam AI est la filiale intelligence artificielle de Seydam Group, aux côtés de Seydam Pay et Seydam Telecom. Moteur : llama.cpp · modèles ouverts (licences affichées dans Modèles). Polices Caveat et Poppins (licence SIL OFL).</p>
      <div class="about-brands"><img src="/ui/brand/systeme-marques.svg" alt="La famille Seydam Group : Pay, AI, Telecom"></div></div>`;
    return;
  }
  if (currentTab === 'models') {
    const cat = await api('/api/catalog');
    const installed = s.models || [];
    B.innerHTML = `<h3>Modèles installés</h3><p class="sub">Le modèle actif est rechargé avec ses réglages optimisés pour ta machine.</p>
      ${installed.map((m) => `<div class="row"><div class="grow"><b>${esc(m.name)}</b> <span class="tag-s">${m.quant}</span>${m.vision ? '<span class="tag-s acc">vision</span>' : ''}${m.id === s.model?.id ? '<span class="tag-s acc">actif</span>' : ''}
        <small>${fmtGB(m.fileBytes)} · ${m.tuned ? 'optimisé par mesures' : 'réglages estimés'}</small></div>
        ${m.id !== s.model?.id ? `<button class="btn" data-use="${m.id}">Utiliser</button>` : ''}<button class="btn" data-tune="${m.id}">Optimiser</button></div>`).join('')}
      ${jobBar(jobFor('tune'))}
      <h3 style="margin-top:22px">Catalogue</h3><p class="sub">Quantification, contexte et vitesse calculés pour ton matériel. Objectif :
        <select id="goal"><option value="speed">vitesse</option><option value="balanced">équilibré</option><option value="quality">qualité</option></select></p>
      ${cat.map((m) => `<div class="row"><div class="grow"><b>${esc(m.name)}</b>${m.vision ? '<span class="tag-s acc">vision</span>' : ''}${m.tags.filter((t) => t !== 'vision').slice(0, 3).map((t) => `<span class="tag-s">${esc(t)}</span>`).join('')}
        <small>${m.fit ? `${m.fit.quant} · ${m.fit.fileGB} Go · contexte ${m.fit.ctx.toLocaleString('fr')} · ~${m.fit.tps} tok/s estimés · ${m.fit.mode}` : 'ne tient pas dans la mémoire'} · ${esc(m.license)}</small></div>
        ${m.installed ? '<span class="tag-s acc">installé</span>' : m.fit ? `<button class="btn" data-install="${m.id}">Installer</button>` : ''}</div>`).join('')}
      ${jobBar(jobFor('model'))}`;
    $('#goal').value = s.goal || 'balanced';
    $('#goal').onchange = (e) => api('/api/settings', { method: 'PUT', json: { goal: e.target.value } }).then(refreshStatus).then(renderTab);
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      try {
        if (t.dataset.use) { t.disabled = true; t.textContent = 'Chargement…'; setTimeout(refreshStatus, 300); await api('/api/model', { json: { id: t.dataset.use } }); }
        if (t.dataset.install) { const m = cat.find((x) => x.id === t.dataset.install); if (!confirm(`Télécharger ${m.name} (${m.fit.quant}, ~${m.fit.fileGB} Go) ?`)) return; await api('/api/models/install', { json: { id: m.id } }); }
        if (t.dataset.tune) { if (!confirm('L\'optimisation recharge le modèle plusieurs fois (quelques minutes). Continuer ?')) return; await api('/api/tune', { json: { id: t.dataset.tune } }); }
      } catch (err) { toast(err.message, { error: true }); }
      await refreshStatus(); renderTab();
    };
  } else if (currentTab === 'docs') {
    const d = await api('/api/docs');
    const folders = d.folders;
    B.innerHTML = `<h3>Documents</h3><p class="sub">Tes notes et fichiers sont indexés localement (mots-clés + sens) et cités dans les réponses. Formats : Markdown, texte, PDF, Word, HTML, code.</p>
      ${d.embedder ? '' : `<div class="row"><div class="grow"><b>Recherche par le sens</b><small>Modèle d'embeddings (330 Mo) — sans lui, seule la recherche par mots-clés fonctionne.</small>${jobBar(jobFor('embedder'))}</div><button class="btn primary" id="instEmb">Installer</button></div>`}
      <div class="row"><div class="grow"><b>${d.files} fichiers · ${d.chunks} passages</b><small>${d.indexing ? `Indexation… ${d.done}/${d.total}` : d.lastError ? 'Dernière erreur : ' + esc(d.lastError) : 'Index à jour'}</small>
        ${d.indexing ? `<div class="progress"><i style="width:${d.total ? d.done / d.total * 100 : 2}%"></i></div>` : ''}</div><button class="btn" id="reindex">Réindexer</button></div>
      <h3 style="margin-top:18px">Dossiers suivis</h3>
      ${folders.map((f, i) => `<div class="row"><div class="grow">${esc(f)}</div><button class="btn danger" data-rmf="${i}">Retirer</button></div>`).join('') || '<p class="sub">Aucun dossier.</p>'}
      ${d.vaults.filter((v) => !folders.includes(v)).map((v) => `<div class="row"><div class="grow">${icon('book')} Coffre Obsidian détecté : <b>${esc(v)}</b></div><button class="btn" data-addf="${esc(v)}">Ajouter</button></div>`).join('')}
      <div class="field"><input id="newFolder" placeholder="Chemin d'un dossier, ex. C:\\Users\\moi\\Documents\\Notes"><button class="btn" id="addFolder">Ajouter</button></div>
      <h3 style="margin-top:18px">Bibliothèque</h3><p class="sub">Ajoute des fichiers isolés (copiés dans la bibliothèque de Seydam AI).</p>
      <input type="file" id="libFiles" multiple><span id="libMsg" class="sub"></span>`;
    const setFolders = async (f) => { try { await api('/api/docs/folders', { method: 'PUT', json: { folders: f } }); toast('Indexation lancée'); } catch (e) { toast(e.message, { error: true }); } await refreshStatus(); renderTab(); };
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.id === 'instEmb') { await api('/api/embedder/install', { json: {} }); toast('Téléchargement du modèle d\'embeddings…'); refreshStatus(); }
      if (t.id === 'reindex') { await api('/api/docs/reindex', { json: {} }); refreshStatus(); setTimeout(renderTab, 400); }
      if (t.dataset.rmf) setFolders(folders.filter((_, i) => i !== +t.dataset.rmf));
      if (t.dataset.addf) setFolders([...folders, t.dataset.addf]);
      if (t.id === 'addFolder' && $('#newFolder').value.trim()) setFolders([...folders, $('#newFolder').value.trim()]);
    };
    $('#libFiles').onchange = async (e) => {
      for (const f of e.target.files) { const fd = new FormData(); fd.append('file', f); $('#libMsg').textContent = ' ' + f.name + '…';
        try { const r = await api('/api/docs/upload', { method: 'POST', body: fd }); toast(`${f.name} : ${r.chunks} passages indexés`); } catch (err) { toast(`${f.name} : ${err.message}`, { error: true }); } }
      $('#libMsg').textContent = ''; refreshStatus(); renderTab();
    };
  } else if (currentTab === 'memory') {
    const items = await api('/api/memory');
    B.innerHTML = `<h3>Mémoire</h3><p class="sub">Ce que Seydam AI retient de toi d'une conversation à l'autre. Il mémorise quand tu le lui demandes (« retiens que… ») ou quand tu exprimes une préférence durable.</p>
      <div class="field"><input id="memText" placeholder="Ex. : Je préfère des réponses courtes avec des exemples en Python"><button class="btn primary" id="memAdd">Ajouter</button></div>
      ${items.map((m) => `<div class="row"><div class="grow">${esc(m.text)}<small>${new Date(m.created * 1000).toLocaleString('fr')} · ${esc(m.source)}</small></div><button class="btn danger" data-del="${m.id}">Oublier</button></div>`).join('') || '<p class="sub">Rien en mémoire pour l\'instant.</p>'}`;
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.id === 'memAdd' && $('#memText').value.trim()) await api('/api/memory', { json: { text: $('#memText').value.trim() } });
      if (t.dataset.del) await api('/api/memory/' + t.dataset.del, { method: 'DELETE' });
      renderTab();
    };
  } else if (currentTab === 'voice') {
    const vs = localVoices();
    B.innerHTML = `<h3>Dictée</h3><p class="sub">Reconnaissance vocale locale avec whisper.cpp : ta voix ne quitte pas ta machine.</p>
      <div class="row"><div class="grow"><b>${s.voice?.installed ? 'Installée' : 'Non installée'}</b><small>${s.voice?.installed ? 'Micro : dicter un message. Bouton ondes : mode conversation mains libres.' : 'Télécharge whisper.cpp (~10 Mo) et un modèle de reconnaissance (~200 à 600 Mo selon ton processeur).'}</small>${jobBar(jobFor('voice'))}</div>
        ${s.voice?.installed ? '' : '<button class="btn primary" id="instVoice">Installer</button>'}</div>
      <div class="field"><label class="sub" style="align-self:center;margin:0">Langue parlée</label><select id="voiceLang" style="flex:1">
        ${[['fr', 'Français'], ['en', 'Anglais'], ['es', 'Espagnol'], ['de', 'Allemand'], ['it', 'Italien'], ['ar', 'Arabe'], ['auto', 'Détection automatique (2× plus lent)']].map(([v, l]) => `<option value="${v}" ${(s.voice?.lang || 'fr') === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <h3 style="margin-top:18px">Lecture à voix haute</h3><p class="sub">Utilise uniquement les voix installées sur ton système (aucun service en ligne).</p>
      <div class="field"><select id="ttsVoice" style="flex:1">${vs.map((v) => `<option ${v.name === S.gen.ttsVoice ? 'selected' : ''}>${esc(v.name)}</option>`).join('') || '<option>Aucune voix locale trouvée</option>'}</select><button class="btn" id="ttsTest">Tester</button></div>
      <label class="switch-row"><span class="switch"><input type="checkbox" id="autoRead2" ${s.voice?.autoRead ? 'checked' : ''}><i></i></span> Lire automatiquement chaque réponse</label>`;
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.id === 'instVoice') { await api('/api/voice/install', { json: {} }); toast('Installation de la dictée…'); refreshStatus(); setTimeout(renderTab, 500); }
      if (t.id === 'ttsTest') speak('Bonjour, je suis Seydam AI. Je fonctionne entièrement sur ton ordinateur.');
    };
    $('#ttsVoice').onchange = (e) => { S.gen.ttsVoice = e.target.value; saveGen(); };
    $('#voiceLang').onchange = (e) => api('/api/settings', { method: 'PUT', json: { voiceLang: e.target.value } }).then(refreshStatus).then(() => toast('Langue de dictée enregistrée'));
    $('#autoRead2').onchange = (e) => api('/api/settings', { method: 'PUT', json: { autoRead: e.target.checked } }).then(refreshStatus);
  } else if (currentTab === 'web') {
    B.innerHTML = `<h3>Recherche web</h3><p class="sub">Ordre utilisé : ton instance SearXNG (si renseignée) → DuckDuckGo → Wikipédia. Seule la requête est envoyée, jamais tes conversations ni tes documents. Les pages trouvées sont lues localement pour extraire les passages utiles.</p>
      <div class="field"><input id="searx" placeholder="URL d'une instance SearXNG (facultatif), ex. http://localhost:8888" value="${esc(s.web?.searxng || '')}"><button class="btn primary" id="saveSearx">Enregistrer</button></div>
      <p class="sub">DuckDuckGo peut refuser les requêtes automatiques par moments ; Seydam AI bascule alors sur Wikipédia et l'indique sous la recherche.</p>`;
    B.onclick = async (e) => { if (e.target.id === 'saveSearx') { await api('/api/settings', { method: 'PUT', json: { searxng: $('#searx').value } }); toast('Enregistré'); refreshStatus(); } };
  } else if (currentTab === 'gen') {
    B.innerHTML = `<h3>Génération</h3><p class="sub">Réglages appliqués à tes prochains messages.</p>
      <label class="sub">Température : <b id="tv">${S.gen.temperature}</b></label><input type="range" id="temp" min="0" max="1.5" step="0.05" value="${S.gen.temperature}" style="width:100%;accent-color:var(--accent)">
      <div class="field"><label class="sub" style="align-self:center">Longueur max (tokens)</label><input type="number" id="maxTok" min="256" step="256" value="${S.gen.maxTokens}"></div>
      <label class="switch-row"><span class="switch"><input type="checkbox" id="thinking" ${S.gen.thinking ? 'checked' : ''}><i></i></span> Raisonnement visible (modèles « thinking »)</label>
      <h3 style="margin-top:18px">Instructions personnelles</h3><div class="field"><textarea id="sys" rows="5" placeholder="Ex. : Réponds en français, de façon concise, avec des exemples concrets.">${esc(S.gen.system)}</textarea></div>`;
    $('#temp').oninput = (e) => { S.gen.temperature = +e.target.value; $('#tv').textContent = e.target.value; saveGen(); };
    $('#maxTok').onchange = (e) => { S.gen.maxTokens = Math.max(256, +e.target.value || 4096); saveGen(); };
    $('#thinking').onchange = (e) => { S.gen.thinking = e.target.checked; saveGen(); };
    $('#sys').oninput = (e) => { S.gen.system = e.target.value; saveGen(); };
  } else if (currentTab === 'learn') {
    const l = s.learn || {};
    B.innerHTML = `<h3>Apprentissage</h3><p class="sub">👍 marque une réponse utile, 👎 une réponse à revoir, ✏️ enregistre ta propre version. Les réponses validées ou corrigées sont réinjectées quand une question proche revient, et tu peux les exporter pour affiner un modèle.</p>
      <div class="tiles" style="max-width:420px"><div class="tile"><b>${l.utiles}</b><span>utiles</span></div><div class="tile"><b>${l.aRevoir}</b><span>à revoir</span></div><div class="tile"><b>${l.corrections}</b><span>corrections</span></div><div class="tile"><b>${l.conversations}</b><span>conversations</span></div></div>
      <div class="field" style="margin-top:16px"><a class="btn" href="/api/learn/export?kind=dpo" download>${icon('download')} Exporter DPO (corrections)</a><a class="btn" href="/api/learn/export?kind=sft" download>${icon('download')} Exporter SFT (réponses validées)</a></div>`;
  } else if (currentTab === 'tools') {
    window.MCPUI?.render(B);
  } else if (currentTab === 'machine') {
    B.innerHTML = window.Studio ? Studio.machineHTML(null) : '';
    api('/api/profile').then((p) => { if (currentTab === 'machine') B.innerHTML = Studio.machineHTML(p) + '<p class="fine">Après un changement de matériel, lance <code>seydam tune</code> pour mesurer à nouveau.</p>'; }).catch(() => {});
  } else if (currentTab === 'system') {
    const h = s.hardware || {}, p = s.plan || {};
    B.innerHTML = `<h3>Système</h3><p class="sub">Matériel détecté à l'installation et réglages appliqués au moteur.</p>
      <div class="kv"><span>Système</span><span>${esc(h.os)}</span></div><div class="kv"><span>CPU</span><span>${esc(h.cpu)} · ${h.cores} cœurs</span></div>
      <div class="kv"><span>RAM</span><span>${fmtGB(h.ram || 0)} · ~${h.ramBW} Go/s</span></div>
      ${(h.gpus || []).map((g) => `<div class="kv"><span>GPU</span><span>${esc(g.name)} · ${fmtGB(g.vram)}${g.integrated ? ' (intégré)' : ''} · ~${g.bw} Go/s</span></div>`).join('')}
      <div class="kv"><span>Moteur</span><span>llama.cpp ${esc(s.engine?.build)} · ${esc(s.engine?.backend)}${s.engine?.cuda ? ' CUDA ' + s.engine.cuda : ''}</span></div>
      <h3 style="margin-top:18px">Réglages du modèle actif</h3>
      <div class="kv"><span>Contexte</span><span>${p.ctx?.toLocaleString('fr')} tokens</span></div><div class="kv"><span>Couches GPU</span><span>${p.ngl === 999 ? 'toutes' : p.ngl}${p.nCpuMoe ? ` · ${p.nCpuMoe} couches d'experts en RAM` : ''}</span></div>
      <div class="kv"><span>Threads</span><span>${p.threads}</span></div><div class="kv"><span>Cache KV</span><span>${p.kvType} · ubatch ${p.ubatch} · flash attention</span></div>
      <div class="kv"><span>Vitesse</span><span>${p.measured ? p.measured.tg.toFixed(1) + ' tok/s mesurés' : '~' + p.estimates?.tps + ' tok/s estimés'}</span></div>
      <h3 style="margin-top:18px">API compatible OpenAI</h3><p class="sub">Utilisable par d'autres applications : <code>${location.origin}/v1</code> (modèle : <code>${esc(s.model?.id)}</code>).</p>`;
  }
  hydrateIcons(B);
}

// ── Mise en page : thème, barre latérale, panneau Kits ────────────────────────
const THEMES = ['system', 'light', 'dark'];
const THEME_UI = { system: ['monitor', 'Thème : système'], light: ['sun', 'Thème : clair'], dark: ['moon', 'Thème : sombre'] };
function applyTheme(t) {
  if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme;
  const [ic, label] = THEME_UI[t] || THEME_UI.system;
  $('#themeBtn').innerHTML = icon(ic); $('#themeBtn').title = label + ' (cliquer pour changer)'; $('#themeBtn').setAttribute('aria-label', label);
}
$('#themeBtn').onclick = () => {
  const cur = localStorage.getItem('seydam.theme') || 'system', next = THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length];
  if (next === 'system') localStorage.removeItem('seydam.theme'); else localStorage.setItem('seydam.theme', next);
  applyTheme(next); toast(THEME_UI[next][1], { ms: 1400 });
};
const narrow = () => matchMedia('(max-width: 760px)').matches;
const midWidth = () => matchMedia('(max-width: 1180px)').matches;
function setSidebar(open) {
  const app = $('#app');
  if (narrow()) app.classList.toggle('side-open', open);
  else { app.classList.toggle('side-collapsed', !open); localStorage.setItem('seydam.side', open ? '1' : '0'); }
  syncScrim();
}
function setKits(open) {
  const app = $('#app');
  if (midWidth()) app.classList.toggle('kits-float', open);
  else { app.classList.toggle('kits-open', open); localStorage.setItem('seydam.kits', open ? '1' : '0'); }
  $('#kitsBtn').setAttribute('aria-expanded', String(open)); $('#kitsBtn').classList.toggle('on', open);
  syncScrim();
}
const kitsShown = () => $('#app').classList.contains(midWidth() ? 'kits-float' : 'kits-open');
function syncScrim() { const a = $('#app'); a.classList.toggle('scrim-on', a.classList.contains('side-open') || a.classList.contains('kits-float')); }
function closeOverlays() { const a = $('#app'); a.classList.remove('side-open', 'kits-float'); if (midWidth()) { $('#kitsBtn').setAttribute('aria-expanded', 'false'); $('#kitsBtn').classList.remove('on'); } syncScrim(); }
$('#sideClose').onclick = () => setSidebar(false);
$('#sideOpen').onclick = () => setSidebar(true);
$('#kitsBtn').onclick = () => setKits(!kitsShown());
$('#kitsSideBtn').onclick = () => { if (narrow()) closeOverlays(); setKits(true); };
$('#kitsClose').onclick = () => setKits(false);
$('#scrim').onclick = closeOverlays;
$('#settingsBtn').addEventListener('click', () => { if (narrow()) closeOverlays(); });
matchMedia('(max-width: 1180px)').addEventListener('change', () => { closeOverlays(); setKits(!midWidth() && localStorage.getItem('seydam.kits') === '1'); });
// raccourcis clavier : voir shortcuts.js
applyTheme(localStorage.getItem('seydam.theme') || 'system');
if (localStorage.getItem('seydam.side') === '0') $('#app').classList.add('side-collapsed');
if (!midWidth() && localStorage.getItem('seydam.kits') === '1') setKits(true);
requestAnimationFrame(() => document.body.classList.add('ready'));
new ResizeObserver(([e]) => $('#chat').style.setProperty('--composer-h', e.contentRect.height + 'px')).observe($('#composer'));

// ── Démarrage ─────────────────────────────────────────────────────────────────
hydrateIcons();
speechSynthesis.onvoiceschanged = () => { if (currentTab === 'voice' && !$('#settings').hidden) renderTab(); };
renderMessages(); loadConvs(); refreshStatus(); restoreConv();
setInterval(() => { if (!S.streaming) refreshStatus(); }, 8000);
