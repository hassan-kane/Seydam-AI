/* Seydam AI — interface */
'use strict';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const GB = 1024 ** 3;

// ── Icônes (tracés type Lucide) ───────────────────────────────────────────────
const ICONS = {
  server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  palette: '<circle cx="12" cy="12" r="9"/><circle cx="8" cy="10" r="1.3"/><circle cx="12" cy="7.5" r="1.3"/><circle cx="16" cy="10" r="1.3"/><path d="M12 21a2 2 0 0 1 0-4h2a3 3 0 0 0 3-3"/>',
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
  play: '<path d="M7 4.5v15l12-7.5z"/>',
  pause: '<path d="M8 5v14M16 5v14"/>',
  scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/>',
  film: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M8 4v16M16 4v16M3 12h18M3 8h5M3 16h5M16 8h5M16 16h5"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  hammer: '<path d="m15 12-8.4 8.4a2.1 2.1 0 0 1-3-3L12 9"/><path d="M17.6 15 22 10.6 18.4 7l-1.1 1.1-2.2-2.2.8-.8A4 4 0 0 0 10.2 3L9 4.2l5.6 5.6L15 9.4l2.2 2.2-1.1 1.1z"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.8a3.5 3.5 0 0 1 0 6.4M18 14a6.5 6.5 0 0 1 3.5 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  terminal: '<path d="m4 17 6-5-6-5M12 19h8"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  radar: '<path d="M19.07 4.93A10 10 0 1 0 22 12"/><path d="M16.24 7.76A6 6 0 1 0 18 12"/><path d="M12 12l6.5-6.5"/><circle cx="12" cy="12" r="1.6"/>',
  molecule: '<circle cx="6" cy="16" r="3"/><circle cx="17" cy="18" r="2.4"/><circle cx="12" cy="6" r="3"/><path d="m7.4 13.3 3.1-4.7M9 16.4l5.6 1.2M13.3 8.7l2.8 7"/>',
  flask: '<path d="M9 3h6M10 3v6.5L4.7 18.4A1.8 1.8 0 0 0 6.3 21h11.4a1.8 1.8 0 0 0 1.6-2.6L14 9.5V3"/><path d="M7.5 15h9"/>',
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
  aide: '<circle cx="12" cy="12" r="9"/><path d="M9.2 9.2a2.9 2.9 0 0 1 5.6 1c0 1.9-2.8 2.5-2.8 4M12 17.2h.01"/>',
  phone: '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M11 18h2"/>',
  handoff: '<rect x="2" y="4" width="13" height="10" rx="2"/><path d="M5 18h6"/><rect x="16" y="9" width="6" height="12" rx="1.5"/>',
  bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
  monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
  'arrow-down': '<path d="M12 5v14M19 12l-7 7-7-7"/>',
  box: '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
  'chevron-right': '<path d="m9 18 6-6-6-6"/>',
  steps: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/>',
};
const MIROIR = new Set(['chevron-right', 'undo', 'sidebar', 'handoff']);   // retournées de droite à gauche
const icon = (n) => `<svg class="i${MIROIR.has(n) ? ' miroir' : ''}" viewBox="0 0 24 24">${ICONS[n] || ''}</svg>`;
const hydrateIcons = (root = document) => $$('[data-icon]', root).forEach((el) => { if (!el.querySelector('svg')) el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon)); });

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmtSize = (b) => I18N.size(b);   // unités et séparateurs selon la langue (ko / KB, 1,5 / 1.5)
const fmtGB = (b) => I18N.size(b);

async function api(path, opts = {}) {
  const init = { ...opts };
  if (opts.json !== undefined) { init.body = JSON.stringify(opts.json); init.headers = { 'Content-Type': 'application/json' }; init.method ??= 'POST'; }
  const r = await fetch(path, init);
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json() : await r.text();
  // le serveur joint un code stable aux erreurs courantes : traduit par code, sinon le message reçu (français)
  if (!r.ok) throw new Error((data && data.code && I18N.err(data.msgCode || data.code, data.vars, data.detail)) || (data && data.detail) || data || r.statusText);
  return data;
}

function toast(text, { error = false, ms = 3500 } = {}) {
  const el = document.createElement('div');
  el.className = 'toast' + (error ? ' err' : '');
  el.setAttribute('role', error ? 'alert' : 'status');
  el.textContent = text;
  // au-dessus de la zone de saisie, dont il cachait les boutons
  const b = $('#settings').hidden && $('.composer .box'), y = b && b.checkVisibility() ? b.getBoundingClientRect().top : 0;
  $('#toasts').style.setProperty('--pied', y > 140 && y < innerHeight ? `${innerHeight - y + 10}px` : '22px');
  $('#toasts').append(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 220); }, ms);
}

// ── Barre de saisie : les libellés s'effacent dès que la place manque, quelle que soit leur longueur dans la langue choisie ──
{
  const barre = $('.box .toolbar'), nom = $('#modelBtnName');
  const ajuster = () => {
    if (!barre.clientWidth) return;
    barre.classList.remove('serre', 'deux');
    barre.classList.toggle('serre', barre.scrollWidth > barre.clientWidth || nom.scrollWidth > nom.clientWidth + 1);
    barre.classList.toggle('deux', barre.scrollWidth > barre.clientWidth);   // même sans libellés : deux lignes, plutôt qu'un bouton d'envoi hors du cadre
  };
  new ResizeObserver(ajuster).observe(barre);
  new MutationObserver(ajuster).observe(barre, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden'] });
}

// ── Menus au-dessus de la barre de saisie : jamais plus hauts que la place qui reste sous la barre du haut ──
{
  const menus = $$('.model-menu'), haut = $('.topbar');
  const borner = () => menus.forEach((m) => {
    if (m.hidden || !m.offsetParent) return;
    const bas = m.offsetParent.getBoundingClientRect().bottom - parseFloat(getComputedStyle(m).bottom || 0);
    m.style.setProperty('--place', `${Math.max(140, Math.floor(bas - haut.getBoundingClientRect().bottom - 8))}px`);
  });
  const vue = new MutationObserver(borner);
  menus.forEach((m) => vue.observe(m, { attributes: true, attributeFilter: ['hidden'] }));
  addEventListener('resize', borner);
  new ResizeObserver(borner).observe($('.box'));
}

// ── État ──────────────────────────────────────────────────────────────────────
const S = {
  status: null, convs: [], conv: null, pending: [], streaming: null, jobs: new Map(),
  gen: Object.assign({ temperature: 0.7, maxTokens: 4096, thinking: true, system: '', ttsVoice: '' }, JSON.parse(localStorage.getItem('seydam.gen') || '{}')),
};
// API externe : sans réflexion d'office (elle se fait en silence et retarde la réponse) ; l'interrupteur du menu la rallume
const modeleExterne = () => S.status?.models?.find((m) => m.id === S.status.model?.id)?.kind === 'external';
const reflexion = () => (modeleExterne() ? !!S.gen.thinkingExt : S.gen.thinking);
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
    .replace(/\u0003/g, '<br>')
    .replace(/\u0001(\d+)\u0001/g, (_, k) => keep[+k]);
}
function codeBlock(code, lang) {
  return `<div class="codeblock"><div class="code-head"><span class="lang">${esc(R.langLabel(lang))}</span>${window.Labo?.bouton(lang) || ''}<button type="button" class="copy" title="${tr('Copier le code')}">${icon('copy')}<span>${tr('Copier')}</span></button></div>`
    + `<pre><code>${R.highlight(code, lang)}</code></pre></div>`;
}
const PUCE = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/, MIS_DE_COTE = /^[\u0000\u0002]\d+[\u0000\u0002]$/;
function md(src, cites = new Set()) {
  const codes = [], maths = [];
  src = String(src || '').replace(/```([\w+#.-]*)[^\n]*\n?([\s\S]*?)(?:```|$)/g, (t, l, c) => { codes.push({ lang: l, code: c.replace(/\n$/, ''), fini: t.length > 5 && t.endsWith('```') }); return `\n\u0000${codes.length - 1}\u0000\n`; });
  src = src.replace(/\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/g, (_, a, b) => { maths.push(a ?? b); return `\n\u0002${maths.length - 1}\u0002\n`; });
  src = R.sansHtml(src);
  const blocs = (L) => {
  let h = '', i = 0, seul = 0;
  const isBlock = (l) => /^\s*([-*+]\s|\d+[.)]\s|>|#{1,6}\s|\|)/.test(l) || /^[\u0000\u0002]\d+[\u0000\u0002]$/.test(l.trim());
  while (i < L.length) {
    const l = L[i];
    if (/^\u0000\d+\u0000$/.test(l.trim())) { const c = codes[+l.trim().slice(1, -1)]; h += c.fini && window.Diagrammes?.est(c.lang) ? Diagrammes.bloc(c.code) : c.fini && window.Paillasses?.est(c.lang, c.code) ? Paillasses.bloc(c.code) : codeBlock(c.code, c.lang); i++; continue; }
    if (/^\u0002\d+\u0002$/.test(l.trim())) { h += `<div class="math-wrap">${R.math(maths[+l.trim().slice(1, -1)], true)}</div>`; i++; continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { h += '<hr>'; i++; continue; }
    if (/^#{1,6}\s/.test(l)) { seul = 0; const t = l.match(/^#+/)[0].length <= 2 ? 'h3' : 'h4'; h += `<${t}>${inline(l.replace(/^#+\s*/, ''), cites)}</${t}>`; i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(l) && /^\s*\|?\s*:?-{2,}/.test(L[i + 1] || '')) {
      const row = (r) => r.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
      h += '<table dir="auto"><thead><tr>' + row(l).map((c) => `<th>${inline(c, cites)}</th>`).join('') + '</tr></thead><tbody>';
      i += 2;
      while (i < L.length && /^\s*\|.*\|\s*$/.test(L[i])) { h += '<tr>' + row(L[i]).map((c) => `<td>${inline(c, cites)}</td>`).join('') + '</tr>'; i++; }
      h += '</tbody></table>'; continue;
    }
    if (/^\s*>/.test(l)) { const b = []; while (i < L.length && /^\s*>/.test(L[i])) b.push(L[i++].replace(/^\s*>\s?/, '')); h += `<blockquote dir="auto">${inline(b.join(' '), cites)}</blockquote>`; continue; }
    const puce = l.match(PUCE);
    if (puce) {
      // un point garde ce qui le suit en retrait (paragraphe, sous-points, code) : la liste continue après une ligne vide, et la numérotation aussi
      const marge = puce[1].length, ordre = /\d/.test(puce[2]), items = [];
      const frere = (x) => { const m = x.match(PUCE); return m && m[1].length < marge + 2 && /\d/.test(m[2]) === ordre ? m : null; };
      const dedans = (x) => x.match(/^\s*/)[0].length >= marge + 2;
      while (i < L.length) {
        let k = i; while (k < L.length && (!L[k].trim() || MIS_DE_COTE.test(L[k].trim()))) k++;
        if (k > i && !(items.length && k < L.length && (frere(L[k]) || dedans(L[k])))) break;
        for (; i < k; i++) items.at(-1).push(L[i]);
        if (i >= L.length) break;
        const m = frere(L[i]);
        if (m) items.push([m[3]]);
        else if (items.length && dedans(L[i])) items.at(-1).push(L[i].slice(Math.min(L[i].match(/^\s*/)[0].length, marge + puce[2].length + 1)));
        else break;
        i++;
      }
      let n = ordre ? parseInt(puce[2], 10) : 0;
      if (ordre && n === 1 && items.length === 1 && seul) n = seul + 1;      // « 1. » écrit devant chaque point : on compte à sa place
      if (ordre) seul = items.length === 1 ? n : 0;
      h += `<${ordre ? 'ol' : 'ul'} dir="auto"${ordre && n !== 1 ? ` start="${n}"` : ''}>` + items.map((t) => `<li>${blocs(t).replace(/^<p>([\s\S]*?)<\/p>/, '$1')}</li>`).join('') + `</${ordre ? 'ol' : 'ul'}>`; continue;
    }
    if (!l.trim()) { i++; continue; }
    const p = [];
    while (i < L.length && L[i].trim() && !(p.length && isBlock(L[i]))) p.push(L[i++]);
    h += `<p>${p.map((x) => inline(x, cites)).join('<br>')}</p>`;
  }
  return h;
  };
  return blocs(src.split('\n'));
}
function splitThink(text, reasoning = '') {
  let think = reasoning || '', answer = text || '';
  const m = answer.match(/<(?:think|thought)>([\s\S]*?)(<\/(?:think|thought)>|$)/);
  if (m) { think += m[1]; answer = answer.replace(m[0], ''); }
  answer = answer.replace(/<tool_call>[\s\S]*?(<\/tool_call>|$)/g, '');
  answer = answer.replace(/<note>[\s\S]*?(<\/note>|$)/gi, ''); // notes du mode « Apprendre une langue » (affichées à part, jamais lues)
  return { think: think.trim(), answer: answer.trim() };
}
const plain = (s) => R.sansHtml(splitThink(s).answer.replace(/```[\s\S]*?(```|$)/g, ` (${tr('bloc de code')}) `)).replace(/\u0003/g, ' ')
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
  const groupOf = (t) => { const d = t * 1000; return d >= now ? tr("Aujourd'hui") : d >= now - day ? tr('Hier') : d >= now - 7 * day ? tr('7 derniers jours') : tr('Plus ancien'); };
  let html = '', last = '';
  const inMode = (x) => S.mode === 'sentinelle' ? !!x.sentinelle : x.sentinelle ? false   // analyses Sentinelle : dans leur espace seulement
    : S.mode === 'studio' ? !!x.studio && (!window.Studio?.cur || x.studio === Studio.cur.meta.id) : !x.studio && (S.mode === 'atelier') === !!x.workspace;
  const vues = S.convs.filter(inMode), tri = S.tri;
  if (tri) html = triHTML(vues);
  for (const c of vues) {
    const g = groupOf(c.updated);
    if (g !== last) { html += `<div class="group"><span>${g}</span>${!last && !tri && vues.filter((x) => !x.shared).length > 1 ? `<button type="button" data-tri="ouvrir">${tr('Sélectionner')}</button>` : ''}</div>`; last = g; }
    if (tri) {
      html += `<label class="conv tri-l${c.shared ? ' non' : ''}" title="${esc(c.shared ? tr('Partagée avec toi : seule la personne qui l\'a créée peut la supprimer.') : c.title)}"><input type="checkbox" data-tri-id="${c.id}" ${tri.has(c.id) ? 'checked' : ''} ${c.shared ? 'disabled' : ''}><span class="t" dir="auto">${esc(c.title)}</span></label>`;
      continue;
    }
    html += `<div class="conv ${S.conv?.id === c.id ? 'on' : ''}" data-id="${c.id}" tabindex="0" title="${esc(c.title)}">${taskBadge(c.id)}<span class="t" dir="auto">${esc(c.title)}${c.workspace ? `<small class="conv-ws">${icon('folder')}${esc(c.workspace.split(/[\\/]/).pop())}</small>` : ''}</span>
      <span class="acts"><button data-act="rename" title="${tr('Renommer')}" aria-label="${tr('Renommer')}">${icon('pencil')}</button><button data-act="del" title="${tr('Supprimer')}" aria-label="${tr('Supprimer')}">${icon('trash')}</button></span></div>`;
  }
  $('#convList').innerHTML = html || `<div class="conv-empty">${$('#search').value ? tr('Aucun résultat') : S.mode === 'atelier' ? tr("Tes tâches d'atelier apparaîtront ici") : S.mode === 'studio' ? tr('Les conversations du projet ouvert apparaîtront ici') : S.mode === 'sentinelle' ? tr('Tes analyses par l\'IA apparaîtront ici') : tr('Tes discussions apparaîtront ici')}</div>`;
}
// ── Sélection de plusieurs conversations : celles de la liste affichée (espace en cours, recherche comprise) ──
function triPeriodes(vues) {
  const j = new Date(); j.setHours(0, 0, 0, 0);
  const lundi = new Date(j); lundi.setDate(j.getDate() - (j.getDay() + 6) % 7);
  const depuis = (d) => vues.filter((c) => !c.shared && c.updated * 1000 >= d).map((c) => c.id);
  return [['jour', tr("Aujourd'hui"), depuis(j)], ['semaine', tr('Cette semaine'), depuis(lundi)], ['mois', tr('Ce mois-ci'), depuis(new Date(j.getFullYear(), j.getMonth(), 1))], ['tout', tr('Tout'), depuis(0)]];
}
function triHTML(vues) {
  const la = new Set(vues.filter((c) => !c.shared).map((c) => c.id));
  for (const id of S.tri) if (!la.has(id)) S.tri.delete(id);   // jamais une conversation qu'on ne voit pas
  const n = S.tri.size;
  return `<div class="tri" role="group" aria-label="${tr('Sélectionner des conversations')}"><div class="tri-p">${triPeriodes(vues).map(([k, nom, ids]) => `<button type="button" data-tri="${k}" aria-pressed="${ids.length > 0 && ids.length === n && ids.every((i) => S.tri.has(i))}" ${ids.length ? '' : 'disabled'}>${nom} <small>${ids.length}</small></button>`).join('')}</div>
    <div class="tri-a"><button type="button" class="btn sm danger" data-tri="supprimer" ${n ? '' : 'disabled'}>${icon('trash')} ${tr('Supprimer ({n})', { n })}</button><button type="button" class="btn sm" data-tri="fermer">${tr('Annuler')}</button></div></div>`;
}
function triRendre(foyer) { renderConvs(); $('#convList').querySelector(foyer)?.focus({ preventScroll: true }); }
async function triAction(a) {
  if (a === 'ouvrir') { S.tri = new Set(); return triRendre('[data-tri="jour"]:not(:disabled), [data-tri="tout"]'); }
  if (a === 'fermer') { S.tri = null; return triRendre('[data-tri="ouvrir"]'); }
  if (a !== 'supprimer') {   // une période remplace la sélection ; la choisir de nouveau la retire
    const b = $(`#convList [data-tri="${a}"]`), deja = b.getAttribute('aria-pressed') === 'true';
    await loadConvs();
    const vues = [...$$('#convList [data-tri-id]')].map((x) => S.convs.find((c) => c.id === x.dataset.triId));
    S.tri = new Set(deja ? [] : triPeriodes(vues).find((p) => p[0] === a)[2]);
    return triRendre(`[data-tri="${a}"]`);
  }
  const ids = [...S.tri];
  if (!ids.length || !confirm(ids.length === 1 ? tr('Supprimer cette conversation ?') : tr('Supprimer définitivement {n} conversations ? Tu ne pourras pas les récupérer.', { n: ids.length }))) return;
  try {
    const r = await api('/api/conversations/supprimer', { json: { ids } });
    S.tri = null;
    if (S.conv && r.supprimees.includes(S.conv.id)) newChat();
    toast(tr('Conversations supprimées : {n}', { n: r.supprimees.length }));
  } catch (e) { toast(e.message, { error: true }); }
  loadConvs();
}
$('#convList').addEventListener('change', (e) => {
  const id = e.target.dataset.triId; if (!id || !S.tri) return;
  S.tri[e.target.checked ? 'add' : 'delete'](id);
  triRendre(`[data-tri-id="${id}"]`);
});
$('#convList').addEventListener('keydown', (e) => { if (e.key === 'Escape' && S.tri) { e.stopPropagation(); triAction('fermer'); } });
$('#convList').addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && e.target.classList.contains('conv')) { e.preventDefault(); e.target.click(); } });
$('#convList').addEventListener('click', async (e) => {
  const a = e.target.closest('[data-tri]'); if (a) return triAction(a.dataset.tri);
  const row = e.target.closest('.conv'); if (!row || S.tri) return;
  const act = e.target.closest('[data-act]')?.dataset.act, id = row.dataset.id;
  if (act === 'del') {
    if (!confirm(tr('Supprimer cette conversation ?'))) return;
    await api('/api/conversations/' + id, { method: 'DELETE' });
    if (S.conv?.id === id) { S.conv = null; rememberConv(); renderMessages(); }
    return loadConvs();
  }
  if (act === 'rename') {
    const t = prompt(tr('Nouveau titre'), row.querySelector('.t').textContent); if (!t) return;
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
window.addEventListener('hashchange', () => { const id = convFromUrl(); if (id && id !== S.conv?.id) openConv(id).catch(() => {}); });
// Changer de conversation pendant une réponse : la réponse continue dans le serveur, on cesse seulement de l'afficher.
async function openConv(id) {
  const c = await api('/api/conversations/' + id);
  detachLive();
  S.conv = c; rememberConv();
  setMode(S.conv.sentinelle ? 'sentinelle' : S.conv.studio ? 'studio' : S.conv.workspace?.path ? 'atelier' : 'chat', { keep: true });
  if (!S.conv.studio && S.conv.workspace?.path) {
    const nom = (p) => p.split(/[\\/]/).pop(), ws = { ...S.conv.workspace, name: nom(S.conv.workspace.path), autres: (S.conv.workspace.autres || []).map((path) => ({ path, name: nom(path) })) };
    setWorkspace(ws);
    // noms exacts des autres dossiers, et ceux qui ont disparu depuis sont retirés
    if (ws.autres.length) verifierDossiers(ws).then((r) => { if (S.ws === ws) { ws.autres = r.autres; window.Atelier?.sync(); } }).catch(() => {});
  }
  window.Documents?.quitter(c);
  renderConvs(); renderMessages(true); closeOverlays();
  if (taskActive(S.conv.liveTask)) attachTask(S.conv.liveTask);  // réponse encore en cours : elle se réaffiche et continue
}
function newChat() {
  if (S.mode === 'sentinelle') { closeOverlays(); return window.Sentinelle?.home(); }   // Sentinelle : « nouvelle analyse »
  window.Documents?.quitter(null); detachLive(); S.conv = null; rememberConv(); renderConvs(); renderMessages(); closeOverlays(); $('#input').focus();
}
$('#newChat').onclick = newChat;
$('#newChatTop').onclick = newChat;
let searchT; $('#search').oninput = () => { clearTimeout(searchT); searchT = setTimeout(loadConvs, 200); };

// ── Messages ──────────────────────────────────────────────────────────────────
// noms des capacités utilisées par une réponse (envoyés par le serveur), traduits à l'affichage
const KIT_BADGES = [nt('web'), nt('bibliothèque'), nt('code'), nt('données'), nt('mémoire'), nt('vision'), nt('apprentissage'), nt('encyclopédie')];
const KIT_ICON = { web: 'globe', 'bibliothèque': 'book', code: 'code', 'données': 'chart', 'mémoire': 'database', vision: 'eye', apprentissage: 'grad', 'encyclopédie': 'book' };
const TOOL_LABEL = { research_plan: ['sparkles', nt('Plan de recherche')], research_gaps: ['sparkles', nt('Ce qui manque')], research_rank: ['book', nt('Tri des passages')], switch_model: ['refresh', nt('Changement de modèle')],
  web_search: ['globe', nt('Recherche web')], search_documents: ['book', nt('Recherche dans tes documents')], run_python: ['code', nt('Exécution de code')], run_code: ['flask', nt('Laboratoire')], create_course: ['grad', nt('Plan du cours')], create_exercise: ['grad', nt('Préparation d\'un exercice')],
  make_chart: ['chart', nt('Graphique')], remember: ['database', nt('Mémorisation')], about_seydam: ['info', nt('Ce que Seydam sait')], connected_tools: ['link', nt('Applications reliées')],
  list_files: ['folder', nt('Exploration du dossier')], read_file: ['file', nt('Lecture')], search_files: ['book', nt('Recherche dans le dossier')],
  write_file: ['pencil', nt('Écriture')], edit_file: ['pencil', nt('Modification')], move_path: ['folder', nt('Déplacement')],
  delete_path: ['trash', nt('Mise à la corbeille')], run_command: ['terminal', nt('Commande')], actions_auto: ['check', nt('Actions automatiques du projet')], create_document: ['word', nt('Création de document')], edit_document: ['pencil', nt('Modification du document')], read_document: ['file', nt('Lecture du document')],
  navigateur: ['globe', nt('Navigateur')], equipe: ['users', nt('Plusieurs agents')], creer_image: ['image', nt("Création d'image")], plan_taches: ['steps', nt('Liste de tâches')], resume_contexte: ['book', nt('Mémoire de la conversation')] };
// Icône d'un fichier joint selon son extension (tableur, Word, PowerPoint, PDF)
const FILE_TYPES = [[/\.(xlsx|xlsm|xls|ods|csv|tsv)$/i, 'sheet'], [/\.(docx|docm|doc|odt|rtf)$/i, 'word'], [/\.(pptx|ppt|odp)$/i, 'slides'], [/\.pdf$/i, 'pdf']];
const fileIcon = (a) => { const t = (FILE_TYPES.find(([re]) => re.test(a.name || '')) || [, a.kind === 'data' ? 'sheet' : 'file'])[1]; return `<span class="ft ft-${t}">${icon(t)}</span>`; };

function userHTML(m) {
  const files = (m.attachments || []).map((a) => a.kind === 'image'
    ? `<img src="/api/uploads/${a.id}/${encodeURIComponent(a.name)}" alt="${esc(a.name)}">`
    : `<span class="chip">${fileIcon(a)}${esc(a.name)}</span>${window.Documents?.bouton(a) || ''}`).join('');
  return `${files ? `<div class="user-files">${files}</div>` : ''}${m.content ? `<div class="bubble">${esc(m.content)}</div>` : ''}`;
}
const CHEV = () => `<span class="chev">${icon('chevron')}</span>`;
const toolLabel = (n) => { const l = TOOL_LABEL[n]; return l ? [l[0], tr(l[1])] : window.MCPUI?.label(n) || ['wrench', n]; };
function toolHTML(t) {
  const [ic, label] = toolLabel(t.name);
  const a0 = t.args?.query || t.args?.path || t.args?.command || t.args?.source;
  const arg = a0 ? `<span class="t-arg">${t.args?.query ? `« ${esc(a0)} »` : `<code>${esc(String(a0).slice(0, 80))}</code>`}</span>` : '';
  const mark = t.running ? '<span class="spin"></span>' : icon(ic);
  const sec = (title, html, cls = '') => `<div class="tool-sec ${cls}"><div class="tool-sec-h">${title}</div><pre><code>${html}</code></pre></div>`;
  let body = '';
  if (t.code) body += sec(tr('Code'), R.highlight(t.code, t.name === 'run_python' ? 'python' : t.language || ''));
  if (t.command) body += sec(tr('Commande'), R.highlight(t.command, 'shell'));
  if (t.stdout) body += sec(tr('Sortie'), esc(t.stdout));
  if (t.stderr) body += sec(tr('Erreurs'), esc(t.stderr), 'err');
  body += window.Recherche?.etapeHTML(t) || '';
  if (t.change?.diff) body += sec(tr('Diff'), diffHTML(t.change.diff), 'diff');
  return `<details class="tool${t.running ? ' running' : ''}${t.stderr ? ' has-err' : ''}"><summary><span class="t-ic">${mark}</span>`
    + `<span class="t-label"><b>${label}</b>${arg}${t.summary ? `<span class="t-sum">${esc(t.summary)}</span>` : ''}</span>${CHEV()}</summary>`
    + `<div class="tool-body">${body || `<small class="muted">${tr('Aucun détail.')}</small>`}</div></details>`;
}
function stepsHTML(tools, live) {
  if (window.Atelier?.compact()) return Atelier.stepsHTML(tools, live, toolHTML);  // mode libre : actions à plat, compactes
  if (!tools.length) return '';
  if (tools.length === 1) return `<div class="steps">${toolHTML(tools[0])}</div>`;
  const run = tools.find((t) => t.running);
  const lbl = run ? `${toolLabel(run.name)[1]}…` : tr('{n} étapes', { n: tools.length });
  const names = [...new Set(tools.map((t) => toolLabel(t.name)[1]))].slice(0, 3).join(' · ');
  return `<details class="steps-group${run ? ' running' : ''}" ${live ? 'open' : ''}><summary><span class="t-ic">${run ? '<span class="spin"></span>' : icon('steps')}</span>`
    + `<span class="t-label"><b>${esc(lbl)}</b><span class="t-sum">${esc(names)}</span></span>${CHEV()}</summary><div class="steps">${tools.map(toolHTML).join('')}</div></details>`;
}
function assistantHTML(m, idx, live = false) {
  const corrected = m.feedback?.correction;
  const { think, answer } = splitThink(corrected || m.content, corrected ? '' : m.reasoning);
  const cites = new Set((m.sources || []).map((s) => s.n));
  const skillBadge = m.skill ? `<span class="badge skill" title="${m.skill.auto ? tr('Compétence choisie automatiquement') : tr('Compétence appelée')}">${icon('sparkles')}@${esc(m.skill.slug)}${m.skill.auto ? ' · auto' : ''}</span>` : '';
  const badges = skillBadge + (m.kits || []).map((k) => `<span class="badge">${icon(KIT_ICON[k] || 'sparkles')}${esc(tr(k))}</span>`).join('');
  const thinking = live && !answer && !(m.tools || []).length;
  if (live && m.waiting) return `<div class="msg-wait">${icon('sparkles')}<span>${esc(m.waiting)}</span></div>`;
  const thinkHTML = think ? `<details class="think${thinking ? ' running' : ''}" ${thinking ? 'open' : ''}><summary><span class="t-ic">${icon('sparkles')}</span><span class="t-label"><b>${thinking ? tr('Réflexion en cours…') : tr('Raisonnement')}</b></span>${CHEV()}</summary><div class="md think-body">${md(think)}</div></details>` : '';
  const tools = stepsHTML(m.tools || [], live);
  const charts = (m.charts || []).map((c) => `<div class="chart">${chartSVG(c)}</div>`).join('');
  const outs = m.outputs || [], url = (o) => `/api/uploads/${o.id}/${encodeURIComponent(o.name)}`;
  const images = outs.filter((o) => o.kind === 'image').map((o) => `<a class="figure" href="${url(o)}" target="_blank" title="${tr('Ouvrir en grand')}"><img src="${url(o)}" alt="${esc(o.name)}" loading="lazy"></a>`).join('');
  const files = outs.filter((o) => o.kind !== 'image').map((o) => `<a class="file-out" href="${url(o)}" download="${esc(o.name)}">${icon('download')}<span><b>${esc(o.name)}</b><small>${fmtSize(o.size)}</small></span></a>${live ? '' : window.Documents?.bouton(o) || ''}`).join('');
  const produced = images + (files ? `<div class="files-out">${files}</div>` : '');
  const sources = (m.sources || []).length ? `<div class="sources">${m.sources.map((s) => {
    const where = s.url ? new URL(s.url).hostname.replace(/^www\./, '') : s.kind === 'zim' ? s.packageTitle : (s.file || '').split(/[\\/]/).pop();
    const attrs = s.url ? `href="${esc(s.url)}" target="_blank" rel="noopener noreferrer"` : s.kind === 'zim' && s.link ? `href="${esc(s.link)}" target="_blank" rel="noopener"` : `data-doc="${s.n}"`;
    return `<a class="src" ${attrs} data-src="${s.n}" title="${esc((s.text || s.excerpt || s.snippet || '').slice(0, 400))}"><span class="src-n">${s.n}</span><span class="src-t"><b>${esc(s.title)}</b><small>${icon(s.url ? 'globe' : s.kind === 'zim' ? 'book' : 'file')}${esc(where)}${s.date ? ` · ${esc(window.Recherche?.jour(s.date) || s.date)}` : ''}</small>${window.Recherche?.sourceHTML(s) || ''}</span></a>`;
  }).join('')}</div>` : '';
  const body = answer ? `<div class="md ${live ? 'cursor' : ''}">${md(answer, cites)}</div>${window.Voice?.notesHTML(m.content) || ''}` : (live && !think && !tools ? '<div class="typing"><i></i><i></i><i></i></div>' : '');
  const fb = m.feedback || {};
  const actions = live ? '' : `<div class="actions" data-i="${idx}">
    <button class="icon-btn ${fb.rating === 'up' ? 'on' : ''}" data-a="up" title="${tr('Utile')}">${icon('up')}</button>
    <button class="icon-btn ${fb.rating === 'down' ? 'on' : ''}" data-a="down" title="${tr('À revoir')}">${icon('down')}</button>
    <button class="icon-btn ${corrected ? 'on' : ''}" data-a="edit" title="${tr('Corriger la réponse')}">${icon('pencil')}</button>
    <button class="icon-btn" data-a="copy" title="${tr('Copier')}">${icon('copy')}</button>
    ${S.status?.kits?.voice ? `<button class="icon-btn" data-a="speak" title="${tr('Lire à voix haute')}">${icon('volume')}</button>` : ''}
    ${idx === S.conv?.messages.length - 1 ? `<button class="icon-btn" data-a="regen" title="${tr('Régénérer')}">${icon('refresh')}</button>` : ''}
    ${m.stats?.tps ? `<span class="stats">${I18N.number(m.stats.tps)} tok/s</span>` : ''}${corrected ? `<span class="tag">${tr('corrigée par toi')}</span>` : ''}${m.interrupted ? `<span class="tag" title="${tr("Seydam s'est arrêté pendant cette réponse : la partie déjà écrite est gardée.")}">${tr('interrompue')}</span>` : ''}${m.coupee && !m.interrupted ? `<span class="tag">${tr('incomplète')}</span>` : ''}${(m.coupee || m.interrupted) && !live && idx === S.conv?.messages.length - 1 ? `<button type="button" class="btn sm" data-a="suite">${tr('Continuer')}</button>` : ''}</div>`;
  const approvals = (m.approvals || []).filter((a) => a.state === 'pending').map(approvalHTML).join('');
  const plan = window.Atelier?.planHTML(m, live) || '';
  return `${badges ? `<div class="badges">${badges}</div>` : ''}<div class="card">${thinkHTML}${plan}${tools}${(m.tools || []).filter((t) => t.equipe).map(equipeHTML).join('')}${approvals}${body}${changesHTML(m, live)}${charts}${produced}${window.Cours?.messageHTML(m, live) || ''}${sources}${window.Recherche?.messageHTML(m, live) || ''}</div>${actions}`;
}
// ── Mode agent : accords et modifications ─────────────────────────────────────
function diffHTML(d) {
  return (d || '').split('\n').map((l) => {
    const c = l.startsWith('+++') || l.startsWith('---') ? 'd-file' : l.startsWith('@@') ? 'd-hunk' : l.startsWith('+') ? 'd-add' : l.startsWith('-') ? 'd-del' : '';
    return `<span class="${c}">${esc(l) || ' '}</span>`;
  }).join('');
}
const APPROVE_TXT = { write_file: ['pencil', nt('Écrire le fichier')], edit_file: ['pencil', nt('Modifier le fichier')], move_path: ['folder', nt('Déplacer')],
  delete_path: ['trash', nt('Mettre à la corbeille')], run_command: ['terminal', nt('Exécuter la commande')], navigateur: ['globe', nt('Agir dans le navigateur')], equipe: ['users', nt("Reprendre les fichiers de l'équipe")],
  creer_image: ['image', nt("Enregistrer l'image")] };
function approvalHTML(a) {
  if (window.MCPUI?.isConnected(a.name)) return MCPUI.approvalHTML(a);
  const [ic, label0] = APPROVE_TXT[a.name] || ['shield', a.name], label = tr(label0);
  const p = a.preview || {};
  const cmd = a.name === 'run_command' || !!(a.name === 'navigateur' && a.args?.commande);
  const target = cmd ? `<pre class="ap-cmd"><code>${R.highlight(p.target || '', 'shell')}</code></pre>` : `<code class="ap-target">${esc(p.target || '')}</code>${p.new ? `<span class="tag">${tr('nouveau')}</span>` : ''}`;
  const diff = p.diff ? `<pre class="diff"><code>${diffHTML(p.diff)}</code></pre>` : '';
  const always = a.name === 'navigateur' && !cmd ? tr('Autoriser le navigateur') : cmd ? tr('Autoriser toutes les commandes') : tr('Autoriser toutes les modifications');
  return `<div class="approval" data-ap="${a.id}"><div class="ap-head"><span class="ap-ic">${icon(ic)}</span><b>${label}</b>${a.agent ? `<span class="tag">${esc(a.agent)}</span>` : ''} ${target}</div>
    ${p.error ? `<div class="ap-err">${esc(p.error)}</div>` : ''}${diff}
    <div class="ap-actions"><button type="button" class="btn primary" data-ok="1">${tr('Autoriser')}</button>
    ${a.name === 'equipe' || a.name === 'creer_image' ? '' : `<button type="button" class="btn" data-ok="1" data-always="1" title="${tr('Pour la suite de cette réponse')}">${always}</button>`}
    <button type="button" class="btn ghost" data-ok="0">${tr('Refuser')}</button></div></div>`;
}
// ── Plusieurs agents en parallèle : une carte par agent, en direct puis gardée avec la réponse ──
const EQUIPE_ETAT = { attente: nt('attend son tour'), travail: nt('travaille'), accord: nt('attend ton accord'), pause: nt('limite du fournisseur atteinte, reprise bientôt'), fini: nt('terminé'), erreur: nt('échec') };
function equipeHTML(t) {
  const l = t.equipe; if (!l?.length) return '';
  const carte = (a) => {
    const enCours = t.running && (a.etat === 'travail' || a.etat === 'accord');
    const fait = a.etat === 'fini' || a.etat === 'erreur';
    const sous = enCours && a.action ? `${esc(toolLabel(a.action)[1])}${a.cible ? ` <code>${esc(a.cible)}</code>` : ''}` : a.fichiers?.length ? tr('{n} fichiers repris', { n: a.fichiers.length }) : tr('{n} étapes', { n: a.etapes || 0 });
    const detail = fait && (a.resume || a.fichiers?.length) ? `<details><summary>${tr('Détails')}${CHEV()}</summary><p>${esc(a.resume || '')}</p>${(a.fichiers || []).map((f) => `<code>${esc(f)}</code>`).join('')}</details>` : '';
    return `<li class="eq-carte e-${a.etat}"><div class="eq-tete">${enCours && a.etat === 'travail' ? '<span class="spin"></span>' : icon(a.etat === 'fini' ? 'check' : a.etat === 'erreur' ? 'x' : a.etat === 'accord' ? 'shield' : 'clock')}<b>${esc(a.titre)}</b></div>
      <small>${tr(EQUIPE_ETAT[a.etat] || 'travaille')} · ${sous}</small>${a.conflits?.length ? `<span class="tag">${tr('{n} à trancher', { n: a.conflits.length })}</span>` : ''}${detail}</li>`;
  };
  const note = t.running ? (t.places && t.places < l.length ? tr('{n} à la fois sur ce moteur : les autres attendent leur tour.', { n: t.places }) : tr('Chacun travaille dans sa copie. Ton dossier ne change qu\'à la fin.')) : l.some((a) => a.fichiers?.length) ? tr('{n} fichiers repris', { n: new Set(l.flatMap((a) => a.fichiers || [])).size }) : '';
  return `<section class="equipe"><div class="eq-h">${icon('users')}<b>${tr('Plusieurs agents')}</b><small>${esc(note)}</small></div><ul>${l.map(carte).join('')}</ul></section>`;
}
const CHANGE_TXT = { create: nt('créé'), modify: nt('modifié'), delete: nt('à la corbeille'), move: nt('déplacé') };
function changesHTML(m, live) {
  const ch = m.changes || [];
  if (!ch.length) return '';
  const rows = ch.map((c) => `<details class="change${c.undone ? ' undone' : ''}"><summary><span class="ch-kind k-${c.kind}">${CHANGE_TXT[c.kind] ? tr(CHANGE_TXT[c.kind]) : c.kind}</span>
      <code>${esc(c.from ? `${c.from} → ${c.path}` : c.path)}</code>${c.undone ? `<span class="tag">${tr('annulé')}</span>` : ''}
      ${!live && !c.undone && S.conv?.id ? `<button type="button" class="icon-btn ch-undo" data-undo="${c.id}" title="${tr('Annuler cette modification')}">${icon('undo')}</button>` : ''}${CHEV()}</summary>
      ${c.diff ? `<pre class="diff"><code>${diffHTML(c.diff)}</code></pre>` : `<small class="muted">${tr('Pas de détail.')}</small>`}</details>`).join('');
  return `<div class="changes"><div class="changes-h">${icon('folder')}<b>${tr('{n} fichiers touchés', { n: ch.length })}</b>
    ${S.ws ? `<span class="muted">${tr('dans {name}', { name: esc(S.ws.name) })}</span>` : ''}</div>${rows}</div>`;
}

const ATELIER_SUG = () => [
  ['book', tr('Explique-moi ce dossier'), tr('structure, rôle de chaque fichier'), tr("Explore ce dossier et explique-moi ce qu'il contient et comment il est organisé.")],
  ['folder', tr('Range et renomme'), tr('propose un classement, puis applique'), tr('Propose un rangement plus clair de ce dossier (sous-dossiers, noms de fichiers), puis applique-le après mon accord.')],
  ['code', tr('Écris ou corrige du code'), tr('lit, modifie, lance les tests'), tr('Trouve et corrige le problème suivant : ')],
  ['file', tr('Rédige un document'), tr('à partir des fichiers du dossier'), tr('À partir des fichiers de ce dossier, rédige un document de synthèse en Markdown : ')],
];
function recentFolders() { try { return JSON.parse(localStorage.getItem('seydam.folders') || '[]'); } catch { return []; } }
function rememberFolder(ws) {
  const list = [{ path: ws.path, name: ws.name, ...(ws.autres?.length ? { autres: ws.autres } : {}) }, ...recentFolders().filter((f) => f.path !== ws.path)].slice(0, 5);
  localStorage.setItem('seydam.folders', JSON.stringify(list));
}
function atelierHome() {
  if (S.ws?.mode === 'libre' && window.Atelier) return Atelier.homeHTML(S.ws);
  const ws = S.ws, recent = recentFolders().filter((f) => f.path !== ws?.path);
  const head = `<div class="logo atelier-logo">${icon('hammer')}</div>`;
  if (!ws) return `<div class="empty atelier">${head}<h2>${tr('Atelier')}</h2>
    <p class="empty-sub">${tr('Seydam lit, crée et modifie des fichiers et lance des commandes, <b>uniquement dans le dossier que tu choisis</b>.')}</p>
    <div class="ws-hero"><button type="button" class="btn primary big" data-home="pick">${icon('folder')} ${tr('Choisir un dossier de travail')}</button>
      <small>${tr('Chaque modification est sauvegardée et peut être annulée · rien ne quitte ta machine')}</small></div>
    ${recent.length ? `<div class="recent"><div class="recent-h">${icon('clock')} ${tr('Dossiers récents')}</div>${recent.map((f) => `<button type="button" class="recent-row" data-folder="${esc(f.path)}">${icon('folder')}<span><b>${esc([f.name, ...(f.autres || []).map((x) => x.name)].join(' + '))}</b><small>${esc(f.path)}</small></span></button>`).join('')}</div>` : ''}</div>`;
  const files = (ws.preview || []).slice(0, 8);
  return `<div class="empty atelier"><h2>${tr('Que fait-on dans « {name} » ?', { name: esc(ws.name) })}</h2>
    <div class="ws-card"><div class="ws-card-h">${icon('folder')}<span><b>${esc(ws.name)}</b><small>${esc(ws.path)}</small></span>
      <button type="button" class="btn ghost" data-home="pick">${tr('Changer')}</button></div>
      ${files.length ? `<div class="ws-files">${files.map((f) => `<span>${icon(/\/$/.test(f) ? 'folder' : 'file')}${esc(f)}</span>`).join('')}${(ws.preview || []).length > 8 ? `<span class="muted">+ ${ws.preview.length - 8}</span>` : ''}</div>` : `<div class="ws-files"><span class="muted">${tr('Dossier vide')}</span></div>`}
      <div class="ws-policy">${WS_POLICY.map(([k, t]) => `<label class="${ws.policy === k ? 'on' : ''}"><input type="radio" name="homePolicy" value="${k}" ${ws.policy === k ? 'checked' : ''}>${tr(t)}</label>`).join('')}</div></div>
    <div class="suggestions">${ATELIER_SUG().map(([ic, t, s, p]) => `<button type="button" data-p="${esc(p)}"><span class="sug-ic">${icon(ic)}</span><span><b>${esc(t)}</b><small>${esc(s)}</small></span></button>`).join('')}</div></div>`;
}

const SUGGESTIONS = () => [
  ['book', tr('Résume mes notes sur un sujet'), tr('utilise tes documents'), tr('Résume mes notes sur ')],
  ['chart', tr('Analyse un fichier CSV'), tr("joins un fichier, j'en tire des graphiques"), tr('Analyse ce fichier et fais un graphique des principales tendances.')],
  ['globe', tr('Quoi de neuf sur…'), tr('recherche web avec sources'), tr('Quelles sont les dernières nouveautés sur ')],
  ['code', tr('Écris et teste un script'), tr('exécution en bac à sable'), tr('Écris une fonction Python qui ')],
];
function greeting() { const h = new Date().getHours(); return h < 5 || h >= 18 ? tr('Bonsoir, que veux-tu savoir ?') : tr('Bonjour, que veux-tu savoir ?'); }
function renderMessages(scroll = true) {
  const box = $('#messages');
  const empty = !S.conv || !S.conv.messages.length;
  window.Atelier?.sync(); renderAttente(); if (empty) window.Cours?.sync();
  $('#chat').classList.toggle('is-empty', empty);
  if (empty && S.mode === 'atelier') { box.innerHTML = atelierHome(); updateToBottom(); return; }
  if (empty && S.mode === 'studio' && window.Studio?.cur) { box.innerHTML = Studio.emptyHTML(); updateToBottom(); return; }
  if (empty && S.mode === 'sentinelle' && window.Sentinelle) { box.innerHTML = Sentinelle.emptyHTML(); updateToBottom(); return; }
  if (empty) {
    box.innerHTML = `<div class="empty"><div class="logo">${$('.logo').innerHTML}</div><h2>${greeting()}</h2>
      ${S.status?.model ? '' : `<p class="empty-sub"><span class="spin"></span> ${tr('Chargement du modèle…')}</p>`}
      <div class="suggestions">${SUGGESTIONS().map(([ic, t, s, p]) => `<button type="button" data-p="${esc(p)}"><span class="sug-ic">${icon(ic)}</span><span><b>${esc(t)}</b><small>${esc(s)}</small></span></button>`).join('')}</div>
      ${window.Conseiller?.cardHTML() || ''}</div>`;
    updateToBottom();
    return;
  }
  if (box.scrollHeight - box.scrollTop - box.clientHeight < 80) scroll = true;  // déjà en bas : on y reste
  const memeConv = box.dataset.conv === String(S.conv.id || ''), ouverts = memeConv ? [...box.querySelectorAll('.msg')].map((x) => [...x.querySelectorAll('details[data-main]')].map((d) => [d.className.split(' ')[0], [...x.querySelectorAll('details.' + d.className.split(' ')[0])].indexOf(d), d.open])) : [];
  box.dataset.conv = S.conv.id || '';
  box.innerHTML = `<div class="thread">${S.conv.messages.map((m, i) => `<div class="msg ${m.role}${i === S.conv.messages.length - 1 ? ' last' : ''}" data-i="${i}">${m.role === 'user' ? userHTML(m) : assistantHTML(m, i)}</div>`).join('')}</div>`;
  ouverts.forEach((l, i) => l.forEach(([c, n, o]) => { const d = box.querySelectorAll('.msg')[i]?.querySelectorAll('details.' + c)[n]; if (d) { d.open = o; d.dataset.main = '1'; } }));
  box.classList.toggle('longue', S.conv?.messages?.length > 40);  // vieux messages en veille (style.css)
  if (scroll) box.scrollTop = box.scrollHeight;
  updateToBottom(); window.Cours?.sync();
}
// Bouton « aller en bas » quand on remonte dans la conversation
function updateToBottom() { const b = $('#messages'); $('#toBottom').hidden = b.scrollHeight - b.scrollTop - b.clientHeight < 160; }
$('#messages').addEventListener('scroll', updateToBottom, { passive: true });
// panneau (raisonnement, étapes…) ouvert ou fermé à la main : la suite de la réponse n'y touche plus
$('#messages').addEventListener('click', (e) => { const d = e.target.closest('summary')?.parentElement; if (d?.className) d.dataset.main = '1'; }, true);
$('#toBottom').onclick = () => $('#messages').scrollTo({ top: $('#messages').scrollHeight, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
$('#messages').addEventListener('click', async (e) => {
  const apb = e.target.closest('.approval [data-ok]');
  if (apb) {
    const box = apb.closest('.approval'); box.querySelectorAll('button').forEach((b) => (b.disabled = true));
    try { await api('/api/approve', { method: 'POST', body: JSON.stringify({ id: box.dataset.ap, ok: apb.dataset.ok === '1', always: !!apb.dataset.always }) }); }
    catch (err) { toast(tr('Demande expirée : relance ta question.'), { error: true }); }
    return;
  }
  const und = e.target.closest('[data-undo]');
  if (und) {
    e.preventDefault(); und.disabled = true;
    try {
      const r = await api('/api/workspace/undo', { method: 'POST', body: JSON.stringify({ conversationId: S.conv.id, changeId: und.dataset.undo }) });
      toast(r.code ? I18N.err(r.code, r.vars, r.message) : r.message); S.conv = await api('/api/conversations/' + S.conv.id); renderMessages(false);
    } catch (err) { und.disabled = false; toast(err.message, { error: true }); }
    return;
  }
  const home = e.target.closest('[data-home="pick"]');
  if (home) { pickFolder(home); return; }
  const rec = e.target.closest('[data-folder]');
  if (rec) { useFolder(rec.dataset.folder, (recentFolders().find((f) => f.path === rec.dataset.folder)?.autres || []).map((f) => f.path)); return; }
  const sug = e.target.closest('.suggestions button');
  if (sug) { $('#input').value = sug.dataset.p; autosize(); $('#input').focus(); return; }
  const cp = e.target.closest('.codeblock .copy');
  if (cp) {
    navigator.clipboard.writeText(cp.closest('.codeblock').querySelector('code').textContent);
    cp.classList.add('done'); cp.innerHTML = `${icon('check')}<span>${tr('Copié')}</span>`;
    setTimeout(() => { cp.classList.remove('done'); cp.innerHTML = `${icon('copy')}<span>${tr('Copier')}</span>`; }, 1600);
    return;
  }
  const cite = e.target.closest('.cite');
  if (cite) { const src = cite.closest('.card').querySelector(`[data-src="${cite.dataset.n}"]`); if (src) { src.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); src.classList.add('flash'); setTimeout(() => src.classList.remove('flash'), 1200); } return; }
  const doc = e.target.closest('[data-doc]');
  if (doc) { const msg = S.conv.messages[+doc.closest('.msg').dataset.i]; const s = msg.sources.find((x) => x.n === +doc.dataset.doc); if (s) alert(`${s.title}\n${s.file}\n\n${s.text || ''}`); return; }
  const btn = e.target.closest('.actions [data-a]'); if (!btn) return;
  const i = +btn.closest('.actions').dataset.i, m = S.conv.messages[i];
  const a = btn.dataset.a;
  if (a === 'copy') { navigator.clipboard.writeText(splitThink(m.feedback?.correction || m.content).answer); toast(tr('Copié')); }
  else if (a === 'speak') speak(m.feedback?.correction || m.content, btn);
  else if (a === 'regen') send({ regenerate: true });
  else if (a === 'suite' && !(m.content || '').trim() && !m.tools?.length) send({ regenerate: true });   // rien d'écrit : la question est reprise
  else if (a === 'suite') send({ message: { content: tr('Continue ta réponse exactement là où elle s\'est arrêtée.'), attachments: [] } });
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
  // dernière réponse : « Enregistrer et relancer » régénère la réponse, guidée par la correction (capacité Apprentissage)
  const last = i === S.conv.messages.length - 1;
  card.classList.add('editing');
  card.innerHTML = `<textarea>${esc(m.feedback?.correction || splitThink(m.content).answer)}</textarea>
    <div class="edit-acts"><small style="margin-inline-end:auto;color:var(--muted)">${tr('Ta version sera réutilisée pour les questions proches (capacité Apprentissage).')}</small>
    <button class="btn" data-x="cancel">${tr('Annuler')}</button>${last ? `<button class="btn" data-x="rerun" title="${tr('Enregistre ta version puis fait répondre Seydam de nouveau, en s\'en inspirant')}">${icon('refresh')}${tr('Enregistrer et relancer')}</button>` : ''}
    <button class="btn primary" data-x="save">${tr('Enregistrer la correction')}</button></div>`;
  card.querySelector('textarea').focus();
  card.onclick = async (e) => {
    const x = e.target.closest('[data-x]')?.dataset.x; if (!x) return;
    if (x === 'save' || x === 'rerun') {
      const correction = card.querySelector('textarea').value.trim();
      m.feedback = { ...(m.feedback || {}), correction: correction && correction !== splitThink(m.content).answer ? correction : null };
      renderStats(await api('/api/feedback', { json: { conversationId: S.conv.id, index: i, rating: m.feedback.rating || null, correction: m.feedback.correction } }));
      toast(m.feedback.correction ? tr('Correction enregistrée') : tr('Aucune modification'));
    }
    card.onclick = null; renderMessages(false);
    if (x === 'rerun' && !S.streaming) send({ regenerate: true });
  };
}

// ── Envoi et flux ─────────────────────────────────────────────────────────────
// Une réponse est une tâche du serveur : elle continue quand on change de conversation, qu'on en ouvre une autre ou
// qu'on ferme l'onglet. S.streaming est le flux affiché dans la conversation ouverte : abort() l'arrête vraiment
// (bouton Stop, Échap ; coupure en mode vocal), detach() cesse seulement de l'afficher.
const newAnswer = () => ({ role: 'assistant', content: '', reasoning: '', kits: [], sources: [], charts: [], tools: [], outputs: [], changes: [], approvals: [] });
const queuedText = (n) => tr("En attente : le moteur répond déjà ailleurs (rang {n} dans la file)…", { n });
function makeLive(conv, voice) {
  const ctrl = new AbortController();
  const live = { ctrl, conv, voice, tid: null, n: 0, replay: 0, detached: false, stopWanted: false, fetching: false, t0: performance.now(),
    abort() {
      if (live.voice) return ctrl.abort();
      live.stopWanted = true;
      if (live.tid) api(`/api/tasks/${live.tid}/stop`, { method: 'POST' }).catch(() => ctrl.abort());
      else if (!live.fetching) ctrl.abort();  // pas encore envoyée : rien ne tourne côté serveur
    },
    detach() { live.detached = true; ctrl.abort(); } };
  return live;
}
// Échap ferme aussi des menus : un seul appui n'arrête jamais une réponse, il en faut deux de suite
let echapA = 0;
function arretDoux() {
  if (!S.streaming) return;
  if (performance.now() - echapA < 2500) { echapA = 0; S.streaming.abort(); return; }
  echapA = performance.now(); toast(tr('Appuie encore une fois sur Échap pour arrêter la réponse'));
}
window.arretDoux = arretDoux;
function detachLive() { const l = S.streaming; if (!l) return; S.streaming = null; l.detach(); setSendState(); }
window.detachLive = detachLive;

// `message` : texte et fichiers déjà pris (message resté en attente) ; `clavier` : touche Entrée, qui n'arrête jamais une réponse
async function send({ regenerate = false, message = null, clavier = false } = {}) {
  if (S.streaming) {
    if (regenerate) return;
    if (!S.streaming.voice && (message || ecrit())) return ecrirePendant(message);
    if (!clavier && performance.now() - S.streaming.t0 > 1200) S.streaming.abort();  // double-clic sur Envoyer : pas un arrêt
    return;
  }
  await window.Documents?.pret();
  const content = message ? message.content : $('#input').value.trim();
  if (!regenerate && !message && S.mode === 'atelier' && window.Atelier && await Atelier.intercept(content)) return;  // /diff, /annuler, /effacer, /aide
  if (!regenerate && !message && !content && !S.pending.length) return;
  if (!message && S.pending.some((a) => a.loading)) return toast(tr('Envoi des fichiers en cours…'));
  if (S.status?.status === 'error') return toast(tr("Le modèle n'a pas pu démarrer : {error}", { error: S.status.error || tr('voir Réglages') }), { error: true });
  if (S.mode === 'atelier' && !S.ws) return toast(tr("Choisis d'abord un dossier de travail."), { error: true });
  if (S.mode === 'studio' && !window.Studio?.cur) return toast(tr("Ouvre ou crée d'abord un projet."), { error: true });
  if (S.mode === 'sentinelle' && !S.conv?.id) return toast(tr("Ouvre d'abord un rapport, puis « Analyser avec l'IA »."), { error: true });
  const attachments = message ? message.attachments || [] : S.pending.map(({ id, name, kind }) => ({ id, name, kind }));
  if (!S.conv) S.conv = { id: null, title: content.slice(0, 60), messages: [] };
  const conv = S.conv;
  if (regenerate) conv.messages.pop();
  else conv.messages.push({ role: 'user', content, attachments });
  const m = newAnswer();
  conv.messages.push(m);
  if (!message) { $('#input').value = ''; S.pending = []; renderPending(); autosize(); }
  renderMessages();
  const live = makeLive(conv, !!VM.on); S.streaming = live; setSendState();
  const body = JSON.stringify({ conversationId: conv.id, content, attachments, regenerate,
    settings: { uiLang: I18N.lang, temperature: S.gen.temperature, maxTokens: S.gen.maxTokens, thinking: reflexion(), system: S.gen.system, voice: VM.on, ...(VM.on ? Voice.chatSettings() : {}), document: window.Documents?.courant() || undefined, equipe: equipeActive(), deep: S.deep && !VM.on && S.mode === 'chat', ...(window.Cours?.envoi() || {}), studio: S.mode === 'studio', label: window.Gouv?.labelFor(conv),
      workspace: S.mode === 'studio' ? Studio.workspace() : S.mode === 'atelier' && S.ws ? { path: S.ws.path, policy: S.ws.policy, mode: S.ws.mode || 'guide', ...(S.ws.autres?.length ? { autres: S.ws.autres.map((f) => f.path) } : {}) } : { path: null } } });
  await streamInto(live, m, async (paint) => {
    // modèle en cours de chargement ou serveur qui redémarre : on attend au lieu d'afficher une erreur
    if (!(await waitServer(m, paint, live.ctrl))) throw new Error(tr('Seydam ne répond plus. Vérifie que le serveur tourne, puis renvoie ton message.'));
    m.waiting = ''; paint();
    live.fetching = true;
    return fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: live.ctrl.signal, body });
  });
}

// ── Écrire pendant que Seydam travaille ──
// Le message attend au-dessus de la zone de saisie : Seydam le lit à sa prochaine étape, ou juste après sa réponse.
// Après un arrêt, il n'est jamais envoyé tout seul : on l'envoie, on le modifie ou on le retire.
const ecrit = () => !!($('#input').value.trim() || S.pending.length);
function poserAttente(conv, liste) {  // liste du serveur, puis ce qui part à l'instant
  conv.attente = [...liste, ...(conv.attente || []).filter((x) => !x.id)];
  if (S.conv === conv) renderAttente();
}
async function ecrirePendant(message) {
  const live = S.streaming, conv = live.conv;
  let m = message;
  if (!m) {
    const content = $('#input').value.trim();
    if (S.pending.some((a) => a.loading)) return toast(tr('Envoi des fichiers en cours…'));
    if (S.mode === 'atelier' && /^\/(annuler|effacer)\b/i.test(content)) return toast(tr('Cette commande attend la fin de la réponse.'));
    if (S.mode === 'atelier' && window.Atelier && await Atelier.intercept(content)) return;
    m = { content, attachments: S.pending.map(({ id, name, kind }) => ({ id, name, kind })) };
    $('#input').value = ''; S.pending = []; renderPending(); autosize();
  }
  const item = { content: m.content, attachments: m.attachments };
  conv.attente = [...(conv.attente || []), item]; renderAttente(); setSendState();
  const oter = () => { conv.attente = (conv.attente || []).filter((x) => x !== item); };
  while (!conv.id && S.streaming === live) await new Promise((r) => setTimeout(r, 150));  // tout premier message : conversation pas encore créée
  let err = null;
  if (conv.id) {
    try {
      const r = await fetch(`/api/conversations/${conv.id}/attente`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(item) });
      const d = await r.json().catch(() => ({}));
      if (r.ok) { oter(); poserAttente(conv, d.attente); return; }
      if (r.status !== 409) err = (d.code && I18N.err(d.msgCode || d.code, d.vars, d.detail)) || d.detail || r.statusText;
    } catch { err = tr('Seydam est injoignable pour le moment.'); }
  } else err = tr("Ton message n'est pas parti.");
  oter();
  if (S.conv === conv) renderAttente();
  if (err) { toast(err, { error: true }); if (S.conv === conv) reprendre(m); return; }
  for (let i = 0; i < 100 && S.streaming === live; i++) await new Promise((r) => setTimeout(r, 50));  // la réponse vient de finir : envoi ordinaire
  if (S.conv === conv) await send({ message: m }); else toast(tr("Ton message n'est pas parti."), { error: true });
}
// un message en attente revient dans la zone de saisie (avant ce qui y est déjà écrit)
function reprendre(m) {
  const i = $('#input');
  i.value = [m.content, i.value.trim()].filter(Boolean).join('\n\n');
  S.pending = [...(m.attachments || []), ...S.pending]; renderPending(); autosize(); setSendState(); i.focus();
}
async function retirerAttente(id, quoi) {
  const conv = S.conv; if (!conv?.id) return;
  let r;
  try { r = await api(`/api/conversations/${conv.id}/attente/${id}`, { method: 'DELETE' }); } catch (e) { return toast(e.message); }
  poserAttente(conv, r.attente);
  if (S.conv !== conv) return;
  if (quoi === 'modifier') reprendre(r.message); else if (quoi === 'envoyer') send({ message: r.message });
}
function renderAttente() {
  const box = $('#attente'), l = S.conv?.attente || [], lu = (x) => !!S.streaming && !x.garde;  // garde : reste d'une réponse arrêtée, on décide
  box.hidden = !l.length;
  const bouton = (x, quoi, ic, nom) => `<button type="button" class="icon-btn" data-att="${quoi}" data-id="${esc(x.id)}" title="${nom}" aria-label="${nom}">${icon(ic)}</button>`;
  box.innerHTML = !l.length ? '' : `<small>${icon('clock')}<span>${l.some(lu) ? tr('Seydam lira ton message à sa prochaine étape, ou juste après sa réponse.') : tr("Pas envoyé : la réponse s'est arrêtée avant.")}</span></small>`
    + l.map((x) => `<div class="attente-msg"><span class="t">${esc([x.content, ...(x.attachments || []).map((a) => a.name)].filter(Boolean).join(' · '))}</span>${!x.id ? '<span class="spin"></span>'
      : (!lu(x) ? `<button type="button" class="btn sm" data-att="envoyer" data-id="${esc(x.id)}">${tr('Envoyer')}</button>` : '') + bouton(x, 'modifier', 'pencil', tr('Modifier')) + bouton(x, 'retirer', 'x', tr('Retirer'))}</div>`).join('');
}
$('#attente').addEventListener('click', (e) => { const b = e.target.closest('[data-att]'); if (b) { b.disabled = true; retirerAttente(b.dataset.id, b.dataset.att).finally(() => { b.disabled = false; }); } });
$('#stopBtn').onclick = () => S.streaming?.abort();

// Revenir sur une conversation dont la réponse tourne encore : on rejoue son flux depuis le début (le serveur garde tout),
// puis la suite s'affiche en direct. Les demandes d'accord encore ouvertes réapparaissent.
async function attachTask(task) {
  const conv = S.conv;
  if (!conv || S.streaming || conv.id !== task.conversationId) return;
  const last = conv.messages.at(-1);
  if (task.events) renderMessages(true);   // le texte déjà écrit reste à l'écran pendant le rejeu, puis la suite s'y ajoute
  if (task.depart != null) conv.messages.length = Math.min(conv.messages.length, task.depart);  // messages écrits pendant la tâche : rejoués aussi
  else if (last?.role === 'assistant' && last.partial === task.id) conv.messages.pop();  // version enregistrée : remplacée par le rejeu
  const m = newAnswer();
  if (task.status === 'waiting') m.waiting = queuedText(task.position || 1);
  conv.messages.push(m);
  if (!task.events) renderMessages(true);
  const live = makeLive(conv, false); live.tid = task.id; live.replay = task.events || 0; live.suivie = true;
  S.streaming = live; setSendState();
  await streamInto(live, m, () => fetch(`/api/tasks/${task.id}/events?from=0`, { signal: live.ctrl.signal }));
}

async function streamInto(live, m, open) {
  const conv = live.conv;
  let el = $('#messages .thread').lastElementChild;
  let raf = 0, fini = false, essais = 0, rejeu = live.replay > 0;
  // Affichage au fil de l'eau : une réponse longue coûte plus cher à mettre en forme, on la redessine donc moins souvent
  // (au plus un cinquième du temps) et la page répond toujours aux clics. Remonter dans la réponse arrête le suivi du bas.
  let suivre = null, haut = 0, prochain = 0;
  const dessiner = () => {
    raf = 0; if (live.detached || fini && !el.isConnected) return;
    const t = performance.now(), box = $('#messages'), reste = box.scrollHeight - box.scrollTop - box.clientHeight;
    if (suivre === null) suivre = reste < 80; else if (box.scrollTop < haut - 2) suivre = false; else if (reste < 40) suivre = true;
    const neuf = document.createElement('template'); neuf.innerHTML = assistantHTML(m, conv.messages.length - 1, true);
    R.fusionner(el, neuf.content);
    if (suivre) box.scrollTop = box.scrollHeight;
    haut = box.scrollTop; prochain = performance.now() + Math.min(1500, 4 * (performance.now() - t));
  };
  const paint = () => {
    if (raf || live.detached || rejeu) return;
    const attente = prochain - performance.now();
    raf = attente > 16 ? -setTimeout(() => { raf = requestAnimationFrame(dessiner); }, attente) : requestAnimationFrame(dessiner);
  };
  const sp = { t0: performance.now(), n: 0 };
  let streamed = false;
  const lire = async () => {
    const res = await open(paint);
    sp.t0 = performance.now();
    if (!res.ok && essais) throw new Error('network');   // serveur redémarré : cette réponse n'existe plus là-bas
    if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error((d.code && I18N.err(d.msgCode || d.code, d.vars, d.detail)) || d.detail || res.statusText); }
    const tid = res.headers.get('X-Task-Id');
    if (tid && !live.tid) { live.tid = tid; if (live.stopWanted) live.abort(); }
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
        if (ev.type === 'message') {  // message écrit pendant le travail : la suite de la réponse s'affiche en dessous
          m.waiting = ''; m.tools.forEach((t) => (t.running = false));
          if (!m.content && !m.tools.length) conv.messages.pop();
          conv.messages.push({ role: 'user', content: ev.content, attachments: ev.attachments });
          m = newAnswer(); conv.messages.push(m);
          sp.t0 = performance.now(); sp.n = 0;
          if (S.conv === conv && !rejeu) { renderMessages(false); el = $('#messages .thread').lastElementChild; setSendState(); }
        } else applyEvent(ev, m, live, sp);
        live.n++; essais = 0;
        if (ev.type === 'end') fini = true;
        if (rejeu && live.n >= live.replay) { rejeu = false; if (S.conv === conv) { renderMessages(true); el = $('#messages .thread').lastElementChild; } }
        paint();
      }
    }
    if (!fini && live.tid) throw new Error('network');
  };
  // Lien coupé un instant (veille, Wi-Fi) : la réponse continue côté serveur, on se rebranche là où l'on en était, sans rien effacer.
  const relier = async () => {
    for (;;) {
      try { return await lire(); } catch (e) {
        if (!live.tid || live.detached || e.name === 'AbortError' || essais >= 6 || !/network|failed to fetch|load failed/i.test(e.message)) throw e;
        await new Promise((r) => setTimeout(r, Math.min(400 * 2 ** essais++, 5000)));
        open = () => fetch(`/api/tasks/${live.tid}/events?from=${live.n}`, { signal: live.ctrl.signal });
      }
    }
  };
  try {
    await relier();
  } catch (e) {
    if (e.name !== 'AbortError' && !live.detached) {
      const net = /network|failed to fetch|load failed|networkerror/i.test(e.message);
      m.content += net ? (streamed ? `\n\n*${live.voice ? tr('La connexion avec Seydam a été coupée (serveur redémarré ?). La réponse partielle est gardée : clique sur Régénérer pour reprendre.') : tr('La connexion avec Seydam a été coupée. Si le serveur tourne encore, la réponse continue : rouvre la conversation pour la retrouver.')}*`
                                   : `\n\n*${tr('Seydam est injoignable pour le moment. Ton message est gardé : renvoie-le dans un instant.')}*`)
                       : `\n\n**${tr('Erreur :')}** ${e.message}`;
    }
    m.waiting = '';
  } finally {
    if (raf < 0) clearTimeout(-raf); else cancelAnimationFrame(raf);
    m.tools.forEach((t) => (t.running = false));
    if (!live.detached) {
      if (S.streaming === live) { S.streaming = null; setSendState(); }
      if (S.conv === conv) renderMessages(false);
      loadConvs(); refreshStatus(); pollTasks();
      if (conv.id) api('/api/conversations/' + conv.id).then((c) => { if (!S.streaming && S.conv?.id === c.id) { S.conv = c; renderMessages(false); } }).catch(() => {});
      if (VM.on && live.voice) vmFeed(m, true);
      // réponse suivie (lancée sur un autre appareil, ou conversation rouverte) : pas lue à voix haute une deuxième fois
      else if (!live.voice && !live.suivie && S.status?.voice?.autoRead && S.status?.kits?.voice && m.content) speak(m.content);
    }
  }
}

// Un événement du flux appliqué à la réponse affichée (rejeu compris : `live.n < live.replay`)
function applyEvent(ev, m, live, sp) {
  const conv = live.conv, replaying = live.n < live.replay;
  switch (ev.type) {
    case 'conversation': if (!conv.id) { conv.id = ev.id; conv.title = ev.title; if (S.conv === conv) rememberConv(); loadConvs(); } break;
    case 'task': if (!live.tid) live.tid = ev.id; if (live.stopWanted) live.abort(); else pollTasks(); break;
    case 'queued': m.waiting = queuedText(ev.position); break;
    case 'started': m.waiting = ''; break;
    case 'lecture': if (!replaying) m.waiting = ev.s < 90 ? tr('Lecture de ta demande : environ {n} secondes', { n: ev.s }) : tr('Lecture de ta demande : environ {n} minutes', { n: Math.round(ev.s / 60) }); break;
    case 'title': conv.title = ev.title; loadConvs(); break;
    case 'delta': m.waiting = ''; m.content += ev.text; sp.n++; if (!replaying) liveSpeed(sp.n, sp.t0); if (VM.on && live.voice) vmFeed(m); break;
    case 'tool_start': m.waiting = ''; if (VM.on && live.voice) vmState('thinking', TOOL_LABEL[ev.name]?.[1] ? tr(TOOL_LABEL[ev.name][1]) + '…' : tr('Je cherche…'));
      m.tools.push({ name: ev.name, args: ev.args, running: true }); break;
    case 'reasoning': m.waiting = ''; m.reasoning += ev.text; sp.n++; if (!replaying) liveSpeed(sp.n, sp.t0); break;
    case 'replace': m.content = ev.text; break;
    case 'equipe': { const t = m.tools.findLast((x) => x.running && x.name === 'equipe'); if (t) { t.equipe = ev.agents; t.places = ev.places; } break; }
    case 'attente': if (!replaying) poserAttente(conv, ev.liste); break;
    case 'round': if (m.content && !m.content.endsWith('\n\n')) m.content += '\n\n'; break;
    case 'kits': m.kits = ev.kits; break;
    case 'skill': m.skill = ev.skill; break;
    case 'model': refreshStatus(); break;
    case 'studio_tasks': if (S.mode === 'studio' && !replaying) Studio.onTasks(ev); break;
    case 'approval': m.approvals.push({ ...ev, state: 'pending' }); if (!replaying) notifyApproval(); break;
    case 'approval_done': { const a = m.approvals.find((x) => x.id === ev.id); if (a) a.state = ev.ok ? 'ok' : 'no'; break; }
    case 'sources': m.sources = ev.sources; break;
    case 'tool_end': {
      const t = m.tools.find((x) => x.running && x.name === ev.name) || {};
      Object.assign(t, { running: false, summary: ev.summary, code: ev.code, stdout: ev.stdout, stderr: ev.stderr, command: ev.command, change: ev.change, cours: ev.cours, exercice: ev.exercice, language: ev.language, notes: ev.notes, vue: ev.vue });
      if ((ev.cours || ev.exercice) && !replaying) window.Cours?.maj(live.conv);
      if (ev.plan) { m.plan = ev.plan; window.Atelier?.onPlan(ev.plan); }
      if (ev.equipe) t.equipe = ev.equipe;
      if (ev.change) m.changes.push(ev.change);
      if (ev.changes) m.changes.push(...ev.changes);
      if (S.mode === 'studio' && !replaying && (ev.change || ev.studio || ev.changes?.length)) Studio.onChange(ev.change || ev.changes?.[0]);
      if (ev.name === 'navigateur' && ev.url && !replaying) window.Navigateur?.agent();
      if (ev.charts) m.charts.push(...ev.charts);
      if (ev.outputs) m.outputs.push(...ev.outputs);
      if (ev.document && !replaying) window.Documents?.maj(live.conv, ev.document);
      if (ev.sources) m.sources = [...m.sources, ...ev.sources.filter((s) => !m.sources.some((x) => x.n === s.n))];
      break;
    }
    case 'done': {
      if (ev.coupee) m.coupee = true;
      const tm = ev.timings || {};
      m.stats = { tps: +(tm.predicted_per_second || 0).toFixed(1), tokens: tm.predicted_n, pps: Math.round(tm.prompt_per_second || 0) };
      m.kits = ev.kits; if (ev.sources?.length) m.sources = ev.sources; if (ev.verif) m.verif = ev.verif;
      if (m.stats.tps) $('#tps').textContent = m.stats.tps;
      if (tm.prompt_n != null && S.status?.plan) setCtxBar((tm.prompt_n || 0) + (tm.predicted_n || 0) + (tm.cache_n || 0));
      break;
    }
    case 'error': m.waiting = ''; if (m.content) m.coupee = true; m.content += `\n\n**${tr('Erreur :')}** ${ev.code ? I18N.err(ev.code, ev.vars, ev.error) : ev.error}`; break;
    case 'notice': toast(ev.code ? I18N.err(ev.code, ev.vars, ev.text) : ev.text, { ms: 6000 }); break;  // masquage, seuil de quota
    case 'end': m.waiting = ''; if (ev.status === 'stopped' && m.content) m.coupee = true; break;
  }
}

// ── Réponses en arrière-plan : indicateurs de la liste et notification de fin ──
S.tasks = new Map();  // conversation → dernière tâche connue
const taskActive = (t) => t && (t.status === 'running' || t.status === 'waiting');
let taskTimer = 0, taskPolling = false;
async function pollTasks() {
  clearTimeout(taskTimer);
  if (taskPolling) { taskTimer = setTimeout(pollTasks, 400); return; }
  taskPolling = true;
  let list = null;
  try { list = await api('/api/tasks'); } catch { /* serveur injoignable : on réessaie plus tard */ }
  taskPolling = false;
  if (!list) { taskTimer = setTimeout(pollTasks, 10000); return; }
  const prev = S.tasks, next = new Map();
  for (const t of list) { const o = next.get(t.conversationId); if (!o || t.created > o.created) next.set(t.conversationId, t); }
  for (const [cid, t] of next) {  // une réponse vient de finir dans une conversation qui n'est pas affichée
    const was = prev.get(cid);
    if (taskActive(was) && !taskActive(t) && S.conv?.id !== cid && t.status !== 'stopped') {
      const txt = t.status === 'done' ? tr('Réponse prête dans « {title} »', { title: t.title }) : tr('Réponse interrompue dans « {title} »', { title: t.title });
      toast(txt, { error: t.status !== 'done', ms: 6000 });
      if (document.hidden && 'Notification' in window && Notification.permission === 'granted') new Notification(txt);
    }
  }
  const sig = (m) => [...m.values()].map((t) => `${t.id}:${t.status}:${t.position}:${t.approval}`).join('|');
  const changed = sig(prev) !== sig(next);
  S.tasks = next;
  if (changed) renderConvs();
  taskTimer = setTimeout(pollTasks, list.some(taskActive) ? 2500 : 10000);
}
function taskBadge(cid) {
  const t = S.tasks.get(cid);
  if (!taskActive(t)) return '';
  const [cls, label] = t.approval ? ['ask', tr('En attente de ton accord')] : t.status === 'waiting' ? ['wait', tr('En attente du moteur')] : ['run', tr('Réponse en cours')];
  return `<span class="conv-task ${cls}" title="${esc(label)}" aria-label="${esc(label)}"></span>`;
}
// Attend que le serveur réponde et que le modèle soit prêt (chargement, changement de modèle, redémarrage). Max 4 min.
async function waitServer(m, paint, ctrl) {
  for (let i = 0; i < 480; i++) {
    if (ctrl.signal.aborted) return false;
    try {
      const st = await api('/api/status'); S.status = st;
      if (st.status === 'ready') return true;
      if (st.status === 'error') throw new Error(st.error || tr("Le modèle n'a pas pu démarrer."));
      m.waiting = st.model?.name ? tr('Chargement de {name}…', { name: st.model.name }) : tr('Chargement du modèle…');
    } catch (e) {
      if (!/network|failed to fetch|load failed|networkerror/i.test(e.message)) throw e;
      m.waiting = tr('Seydam redémarre…');
    }
    paint(); await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}
function liveSpeed(n, t0) { const s = (performance.now() - t0) / 1000; if (s > 0.6) $('#tps').textContent = (n / s).toFixed(1); }
function setSendState() {
  const b = $('#sendBtn'), i = $('#input'), en = !!S.streaming, plus = en && !S.streaming.voice && ecrit(), stop = en && !plus;
  b.classList.toggle('stop', stop); $('#stopBtn').hidden = !plus;  // du texte est prêt : envoyer et arrêter, côte à côte
  b.innerHTML = icon(stop ? 'stop' : 'arrow-up'); b.title = stop ? tr('Arrêter') : plus ? tr('Envoyer sans interrompre Seydam') : tr('Envoyer'); b.setAttribute('aria-label', b.title);
  const ph = tr('Écris pendant que Seydam travaille…');
  if (en && !S.streaming.voice) { if (i.placeholder !== ph) { i.dataset.ph = i.placeholder; i.placeholder = ph; } } else if (i.placeholder === ph) i.placeholder = i.dataset.ph || '';
  renderAttente();
}
$('#composer').addEventListener('submit', (e) => { e.preventDefault(); send(); });
$('#input').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send({ clavier: true }); } });
function autosize() { const t = $('#input'); t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 220) + 'px'; }
$('#input').addEventListener('input', () => { autosize(); if (S.streaming) setSendState(); });

// ── Pièces jointes ────────────────────────────────────────────────────────────
async function addFiles(files) {
  for (const f of files) {
    const item = { name: f.name, kind: /^image\//.test(f.type) ? 'image' : /\.(csv|tsv|xlsx|xlsm|xls|ods)$/i.test(f.name) ? 'data' : 'doc', loading: true, preview: /^image\//.test(f.type) ? URL.createObjectURL(f) : null };
    if (item.kind === 'image' && S.status && !S.status.model?.vision) {
      if (!(S.status.models || []).some((x) => x.vision)) toast(tr('Aucun modèle installé ne voit les images : installe un modèle Qwen3-VL (Réglages → Modèles).'), { error: true, ms: 6000 });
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
  if (S.streaming) setSendState();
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

// ── Voix : dictée, lecture et mode conversation → voice.js ─────────────────────

// ── Mode agent : dossier de travail ─────────────────────────────────────────────
S.ws = null;
const WS_POLICY = [['ask', nt('Demander avant chaque modification'), nt('Lecture libre ; écritures et commandes sur accord')],
  ['edits', nt('Modifications libres'), nt('Les commandes demandent toujours ton accord')], ['all', nt('Tout autoriser'), nt('Aucune question (sauvegardes et annulation conservées)')]];
function setWorkspace(ws) {
  S.ws = ws;
  const b = $('#wsBtn'); b.classList.toggle('on', !!ws); b.setAttribute('aria-pressed', String(!!ws));
  $('#wsLabel').textContent = ws ? ws.name : tr('Dossier');
  b.title = ws ? tr('Mode agent dans {path}', { path: ws.path }) : tr('Mode agent : Seydam travaille dans un dossier de ton choix');
  window.IDE?.onWorkspace(ws);
  if (S.mode !== 'sentinelle') $('#input').placeholder = ws ? tr('Que dois-je faire dans « {name} » ?', { name: ws.name }) : S.mode === 'atelier' ? tr("Choisis d'abord un dossier de travail") : (S.deep ? tr('Quel sujet veux-tu explorer en profondeur ?') : tr('Pose ta question à Seydam AI'));
  window.Atelier?.onWorkspace(ws);
}
function renderWsMenu() {
  const ws = S.ws;
  $('#wsMenu').innerHTML = `<div class="mm-title">${tr('Atelier · dossier de travail')}</div>
    ${ws ? `<div class="ws-current">${icon('folder')}<span><b>${esc(ws.name)}</b><small>${esc(ws.path)}</small></span></div>` : `<p class="ws-intro">${tr('Seydam lit, crée et modifie des fichiers et lance des commandes <b>uniquement dans ce dossier</b>. Chaque modification est sauvegardée et peut être annulée.')}</p>`}
    ${(ws?.autres || []).map((f) => `<div class="ws-current ws-autre">${icon('folder')}<span><b>${esc(f.name)}</b><small>${esc(f.path)}</small></span><button type="button" class="icon-btn" data-ws="fermer" data-path="${esc(f.path)}" title="${tr('Fermer ce dossier')}" aria-label="${tr('Fermer ce dossier')}">${icon('x')}</button></div>`).join('')}
    ${ws ? `<button type="button" class="mm-link" data-ws="ajouter">${icon('plus')} ${tr('Ouvrir un dossier de plus…')}</button>` : ''}
    <button type="button" class="mm-link" data-ws="pick">${icon('folder')} ${ws ? tr('Changer de dossier…') : tr('Choisir un dossier…')}</button>
    <div class="ws-path"><input type="text" placeholder="${esc(tr('ou colle un chemin, ex. {path}', { path: 'C:\\Users\\toi\\Documents\\projet' }))}" value="" aria-label="${tr('Chemin du dossier')}"><button type="button" class="btn" data-ws="use">${tr('Utiliser')}</button></div>
    ${ws ? `<div class="mm-sep"></div><div class="mm-title">${tr('Autorisations')}</div>${WS_POLICY.map(([k, t, s]) => `<label class="mm-row"><input type="radio" name="wsPolicy" value="${k}" ${ws.policy === k ? 'checked' : ''}><span class="txt">${tr(t)}<small>${tr(s)}</small></span></label>`).join('')}
    <div class="mm-sep"></div><button type="button" class="mm-link danger" data-ws="leave">${icon('x')} ${ws.autres?.length ? tr('Fermer tous les dossiers') : tr('Fermer ce dossier')}</button>` : ''}`;
}
// Plusieurs dossiers ouverts : un principal, et d'autres que Seydam lit et modifie aussi (« @nom/… »)
async function verifierDossiers(ws, ajouter = null) {
  return api('/api/workspace/check', { json: { path: ws.path, autres: (ws.autres || []).map((f) => f.path), ajouter } });
}
async function ajouterDossier(path) {
  const ws = S.ws; if (!ws) return useFolder(path);
  try {
    const r = await verifierDossiers(ws, path);
    const neuf = r.autres.at(-1);
    setWorkspace({ ...ws, autres: r.autres, vue: neuf?.path }); rememberFolder(S.ws); toggleWsMenu(false);
    if (!S.conv?.messages?.length) renderMessages();
    toast(tr('« {name} » est ouvert aussi : Seydam peut y travailler. Cite ses fichiers avec @{name}/…', { name: neuf?.name || '' }), { ms: 6000 });
  } catch (err) { toast(err.message, { error: true }); }
}
function fermerDossier(path) {
  const ws = S.ws; if (!ws) return;
  setWorkspace({ ...ws, autres: (ws.autres || []).filter((f) => f.path !== path), vue: ws.vue === path ? null : ws.vue });
  rememberFolder(S.ws); if (!S.conv?.messages?.length) renderMessages();
}
/** dossier montré dans l'éditeur et le terminal */
function voirDossier(path) { if (S.ws) { S.ws.vue = path === S.ws.path ? null : path; window.IDE?.onWorkspace(S.ws); window.Atelier?.sync(); } }
const dossiersOuverts = () => (S.ws ? [{ path: S.ws.path, name: S.ws.name }, ...(S.ws.autres || [])] : []);
const dossierVu = () => (S.ws ? S.ws.vue || S.ws.path : null);
Object.assign(window, { ajouterDossier, fermerDossier, voirDossier, dossiersOuverts, dossierVu });
function toggleWsMenu(open = $('#wsMenu').hidden) {
  $('#wsMenu').hidden = !open; $('#wsBtn').setAttribute('aria-expanded', String(open));
  if (open) { if (typeof toggleModelMenu === 'function') toggleModelMenu(false); renderWsMenu(); }
}
async function useFolder(path, autres = []) {
  try {
    const r = await api('/api/workspace/check', { json: { path, autres } });
    if (S.mode !== 'atelier') setMode('atelier');
    setWorkspace({ path: r.path, name: r.name, autres: r.autres, preview: r.preview, policy: S.ws?.policy || 'ask' }); rememberFolder(S.ws); toggleWsMenu(false);
    if (!S.conv?.messages?.length) renderMessages();
    toast(tr('Atelier ouvert dans « {name} » : décris ce que je dois faire.', { name: r.name })); $('#input').focus();
  } catch (err) { toast(err.message, { error: true }); }
}
$('#wsBtn').onclick = (e) => { e.stopPropagation(); toggleWsMenu(); };
$('#wsMenu').addEventListener('click', async (e) => {
  e.stopPropagation();
  const b = e.target.closest('[data-ws]'); if (!b) return;
  if (b.dataset.ws === 'use') { const v = $('#wsMenu .ws-path input').value.trim(); if (v) useFolder(v); return; }
  if (b.dataset.ws === 'leave') { setWorkspace(null); toggleWsMenu(false); toast(tr('Dossier fermé.')); return; }
  if (b.dataset.ws === 'fermer') { fermerDossier(b.dataset.path); renderWsMenu(); return; }
  if (b.dataset.ws === 'pick' || b.dataset.ws === 'ajouter') pickFolder(b, b.dataset.ws === 'ajouter');
});
async function pickFolder(b, enPlus = false) {
  b.disabled = true;
  try { const p = await Telephone.choisirDossier(S.ws?.path); if (p) await (enPlus ? ajouterDossier(p) : useFolder(p)); }
  catch (err) { toast(err.message, { error: true }); } finally { b.disabled = false; }
}
$('#messages').addEventListener('change', (e) => {
  if (e.target.name === 'homePolicy' && S.ws) { S.ws.policy = e.target.value; renderMessages(); }
});
// ── Modes : Discussion / Atelier ───────────────────────────────────────────────
S.mode = ['atelier', 'studio', 'sentinelle'].includes(localStorage.getItem('seydam.mode')) ? localStorage.getItem('seydam.mode') : 'chat';
// Curseur du sélecteur de mode : placé sur le bouton choisi (les boutons sans permission sont masqués)
function placeModeThumb() {
  const b = $(`.mode-switch [data-mode="${S.mode}"]`), th = $('.mode-thumb');
  if (!b || !th || b.hidden || !b.offsetWidth) return;
  th.style.width = b.offsetWidth + 'px';
  // la pastille part du début de la barre : à gauche, ou à droite pour l'arabe
  const dx = document.documentElement.dir === 'rtl' ? b.offsetLeft + b.offsetWidth + 3 - b.parentElement.clientWidth : b.offsetLeft - 3;
  th.style.transform = `translateX(${dx}px)`;
}
window.placeModeThumb = placeModeThumb;
window.addEventListener('resize', placeModeThumb);
function setMode(mode, { keep = false } = {}) {
  if (!keep) detachLive();  // la réponse en cours continue en arrière-plan
  S.mode = mode; localStorage.setItem('seydam.mode', mode);
  if (S.status) { modeleDuMode(); renderModelBtn(); renderLocalNote(S.status.egress); refreshStatus(); }
  const was = $('#app').classList.contains('mode-studio'), wasSn = $('#app').classList.contains('mode-sentinelle');
  $('#app').classList.toggle('mode-atelier', mode === 'atelier');
  $('#app').classList.toggle('mode-studio', mode === 'studio');
  $('#app').classList.toggle('mode-sentinelle', mode === 'sentinelle');
  $('#app').dataset.mode = mode;
  for (const b of $$('.mode-switch [data-mode]')) b.setAttribute('aria-selected', String(b.dataset.mode === mode));
  $('#newChatLbl').textContent = mode === 'atelier' ? tr('Nouvelle tâche') : mode === 'studio' ? tr('Nouvelle conversation') : mode === 'sentinelle' ? tr('Nouvelle analyse') : tr('Nouvelle discussion');
  if (mode !== 'atelier') setWorkspace(null);
  if (mode === 'studio') window.Studio?.enter(); else if (was) window.Studio?.leave();
  if (mode === 'sentinelle') window.Sentinelle?.enter(); else if (wasSn) window.Sentinelle?.leave();
  placeModeThumb();
  window.IDE?.onMode(mode);
  if (!keep) { window.Documents?.quitter(null); S.conv = null; rememberConv(); renderMessages(); }
  renderConvs();
  if (mode === 'atelier' && !S.ws) $('#input').placeholder = tr("Choisis d'abord un dossier de travail");
  if (S.equipe !== undefined) renderEquipe();  // (pas encore défini au tout premier affichage)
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
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') new Notification(tr('Seydam AI attend ton accord'));
  document.title = '● ' + tr('Accord demandé') + ' · Seydam AI';
  setTimeout(() => { if (!document.hidden) document.title = 'Seydam AI'; }, 4000);
}

// ── Recherche approfondie ───────────────────────────────────────────────────────
S.deep = false;
function renderDeep() {
  renderEquipe(); window.Cours?.bouton();
  const b = $('#deepBtn'), web = !!S.status?.kits?.web;
  b.classList.toggle('on', S.deep && web); b.setAttribute('aria-pressed', String(S.deep && web)); b.disabled = !web;
  b.title = web ? tr('Recherche approfondie : plusieurs recherches web, lecture des pages, rapport sourcé') : tr('Active la capacité Recherche web pour utiliser la recherche approfondie');
  if (!S.ws && S.mode !== 'studio' && S.mode !== 'sentinelle') $('#input').placeholder = S.mode === 'atelier' ? tr("Choisis d'abord un dossier de travail") : S.deep && web ? tr('Quel sujet veux-tu explorer en profondeur ?') : tr('Pose ta question à Seydam AI');
}
// plusieurs agents : seulement quand Seydam travaille dans un dossier (Atelier, Studio)
S.equipe = false;
const equipePossible = () => {
  if (!(window.Fonctions?.active('equipe') ?? true)) return false;
  if (S.mode === 'atelier') return S.ws?.policy !== 'readonly';
  const m = S.mode === 'studio' && window.Studio?.cur?.meta;  // projet guidé : seulement à l'étape où l'on code
  return !!m && (m.mode === 'libre' || m.step === 'construction');
};
const equipeActive = () => S.equipe && !VM.on && equipePossible();
function renderEquipe() {
  const b = $('#equipeBtn'), on = equipeActive();
  const possible = equipePossible(), pourquoi = tr("Plusieurs agents : disponible quand Seydam écrit du code (mode libre, ou étape de construction d'un projet)");
  b.hidden = !(window.Fonctions?.active('equipe') ?? true) || S.mode === 'studio' && !window.Studio?.cur;
  b.disabled = !possible; b.title = possible ? tr('Plusieurs agents : le travail est partagé entre 2 à 4 agents, chacun dans sa copie du dossier') : pourquoi;
  b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on));
}
$('#equipeBtn').onclick = () => { S.equipe = !S.equipe; renderEquipe(); if (S.equipe) toast(tr('Seydam partagera le travail entre plusieurs agents quand il peut se découper.')); $('#input').focus(); };
$('#deepBtn').onclick = () => { S.deep = !S.deep; renderDeep(); $('#input').focus(); };

// ── Sélecteur de modèle (barre de saisie) ─────────────────────────────────────
const shortName = (n) => String(n || '').replace(/\s*\((MoE|dense)\)/i, '');
function renderModelBtn() {
  const s = S.status, el = $('#modelBtnName');
  if (!s) return;
  if (S.switching) el.innerHTML = `<span class="spin"></span> ${esc(shortName(S.switching.name))}`;
  else if (s.status === 'loading') el.innerHTML = `<span class="spin"></span> ${esc(shortName(s.model?.name || '…'))}`;
  else el.textContent = s.model ? shortName(s.model.name) : tr('Aucun modèle');
}
function renderModelMenu() {
  const s = S.status || {}, busy = !!(S.streaming || S.switching || s.status === 'loading');
  const perms = s.user?.perms || [], choose = perms.includes('modeles.choose');   // choix personnel (n'affecte pas les autres comptes)
  const avis = s.choice?.roles?.[enCode() ? 'code' : 'general'], bon = avis && !avis.manual ? avis.id : null;
  const items = (s.models || []).map((m) => {
    const on = m.id === s.model?.id;
    const tags = (m.tags || []).filter((t) => t !== 'vision').slice(0, 2);
    const desc = [m.tps ? `${m.measured ? '' : '~'}${I18N.number(m.tps)} tok/s` : null, m.ctx ? tr('{k}k de contexte', { k: Math.round(m.ctx / 1024) }) : null, m.quant, ...tags.map((x) => tr(x))].filter(Boolean).join(' · ');
    return `<button type="button" class="mm-item" role="menuitemradio" aria-checked="${on}" data-mid="${m.id}" ${(busy || !choose) && !on ? 'disabled' : ''}>
      <span class="check">${on ? icon('check') : ''}</span><span class="txt"><b>${esc(shortName(m.remote && m.quant ? m.name.replace(` · ${m.quant}`, '') : m.name))}${m.id === bon ? `<span class="tag-s acc">${tr('Conseillé')}</span>` : ''}${m.vision ? `<span class="tag-s acc">${tr('vision')}</span>` : ''}${m.remote ? `<span class="tag-s${m.kind === 'external' ? ' warn' : ''}">${m.kind === 'external' ? tr('API externe') : tr('distant')}</span>` : ''}</b><small>${esc(desc)}</small></span></button>`;
  }).join('') || `<div class="mm-row"><span class="txt">${tr('Aucun modèle installé')}</span></div>`;
  const think = s.models?.find((m) => m.id === s.model?.id)?.thinking
    ? `<label class="mm-row"><span class="txt">${tr('Réflexion approfondie')}<small>${tr('Raisonne avant de répondre : plus juste, plus lent')}</small></span><span class="switch"><input type="checkbox" id="mmThink" ${reflexion() ? 'checked' : ''}><i></i></span></label>`
    : `<div class="mm-row" style="cursor:default"><span class="txt">${tr('Réflexion approfondie')}<small>${tr('Non disponible avec ce modèle')}</small></span></div>`;
  const auto = (s.models || []).length > 1
    ? `<label class="mm-row"><span class="txt">${tr('Choix automatique')}<small>${tr('Image → vision, code → modèle code, problème difficile → modèle qui réfléchit')}</small></span><span class="switch"><input type="checkbox" id="mmAuto" ${s.autoModel !== false ? 'checked' : ''}><i></i></span></label>` : '';
  $('#modelMenu').innerHTML = `<div class="mm-title">${tr('Modèle')}${busy ? ' · ' + tr('patiente…') : ''}</div>${items}<div class="mm-sep"></div>${think}${auto}<div class="mm-sep"></div>
    ${perms.includes('modeles.admin') ? `<button type="button" class="mm-link" data-manage>${icon('download')} ${tr('Installer ou optimiser des modèles…')}</button>` : ''}
    ${perms.includes('fournisseurs.admin') ? `<button type="button" class="mm-link" data-providers>${icon('server')} ${tr('Serveurs de modèles distants…')}</button>` : ''}`;
}
function toggleModelMenu(open = $('#modelMenu').hidden) {
  $('#modelMenu').hidden = !open; $('#modelBtn').setAttribute('aria-expanded', open);
  if (open) { renderModelMenu(); ($('#modelMenu .mm-item[aria-checked="true"]') || $('#modelMenu .mm-item'))?.focus(); }
}
async function switchModel(id) {
  const s = S.status; const m = s.models.find((x) => x.id === id);
  toggleModelMenu(false);
  if (!m || id === s.model?.id) return;
  if (S.streaming) return toast(tr('Attends la fin de la réponse en cours.'));
  if (enCode()) {   // retenu pour ce travail seulement ; chargé au prochain message
    try { await api('/api/me/models', { method: 'PUT', json: { code: id } }); toast(tr("{name} servira dans l'Atelier et le Studio. La Discussion garde son modèle.", { name: shortName(m.name) }), { ms: 6000 }); } catch (e) { toast(e.message, { error: true }); }
    return refreshStatus();
  }
  S.switching = m; renderModelBtn();
  toast(m.remote ? tr('Connexion à {name}…', { name: shortName(m.name) }) : tr('Chargement de {name}… (le modèle précédent est libéré de la mémoire)', { name: shortName(m.name) }), { ms: 5000 });
  setTimeout(refreshStatus, 400);
  try {
    const r = await api('/api/model', { json: { id } });
    if (!r.ok) toast(tr('Échec du chargement : {error}', { error: r.error }), { error: true, ms: 8000 });
    // moteur local occupé par un autre compte : ton choix est gardé, le modèle sera chargé à ton prochain message
    else if (r.queued) toast(tr('{name} est ton modèle : il sera chargé à ton prochain message (le moteur local sert une autre personne).', { name: shortName(m.name) }), { ms: 7000 });
    else toast(tr('{name} est prêt', { name: shortName(m.name) }));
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
  if (e.target.closest('[data-providers]')) { toggleModelMenu(false); openSettings('providers'); }
});
$('#modelMenu').addEventListener('change', (e) => {
  if (e.target.id === 'mmThink') { S.gen[modeleExterne() ? 'thinkingExt' : 'thinking'] = e.target.checked; saveGen(); }
  if (e.target.id === 'mmAuto') { S.status.autoModel = e.target.checked; api('/api/settings', { method: 'PUT', body: JSON.stringify({ autoModel: e.target.checked }) }); }
});
$('#modelMenu').addEventListener('keydown', (e) => {
  const items = $$('#modelMenu .mm-item:not(:disabled)'), i = items.indexOf(document.activeElement);
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); items[(i + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus(); }
  if (e.key === 'Escape') { e.stopPropagation(); toggleModelMenu(false); $('#modelBtn').focus(); }
});
document.addEventListener('click', () => { if (!$('#modelMenu').hidden) toggleModelMenu(false); });

// ── Kits ──────────────────────────────────────────────────────────────────────
const KITS = [
  ['web', 'globe', nt('Recherche web'), () => tr('sources citées et vérifiées')],
  ['memory', 'database', nt('Mémoire'), () => tr('préférences long terme')],
  ['docs', 'book', nt('Documents'), () => { const d = S.status?.docs || {}; return d.indexing ? tr('indexation {done}/{total}…', { done: d.done, total: d.total }) : S.status?.folders?.length || d.chunks ? tr('tes documents · {n} fichiers', { n: d.files }) : `<a data-open="docs">${tr('choisir ton coffre Obsidian')}</a>`; }],
  ['code', 'code', nt('Code'), () => tr('exécution en bac à sable')],
  ['data', 'chart', nt('Données'), () => tr('CSV, graphiques')],
  ['vision', 'eye', nt('Vision'), () => (S.status?.model?.vision ? tr('comprendre les images') : `<span class="warn">${tr('modèle sans vision')}</span> · <a data-open="models">${tr('changer')}</a>`)],
  ['voice', 'mic', nt('Voix'), () => (S.status?.voice?.installed ? tr('dictée et lecture') : `${tr('lecture')} · <a data-open="voice">${tr('installer la dictée')}</a>`)],
  ['knowledge', 'book', nt('Encyclopédie'), () => { const n = S.status?.knowledgePackages ?? 0; return n ? tr('hors ligne · {n} paquets', { n }) : `<a data-savoirs="connaissances">${tr('installer un paquet')}</a>`; }],
  ['learn', 'grad', nt('Apprentissage'), () => tr('corrections collectées')],
];
function renderKits() {
  const k = S.status?.kits || {};
  $('#kitList').innerHTML = KITS.map(([id, ic, name, sub]) => `<div class="kit${k[id] ? ' on' : ''}"><span class="kit-ic">${icon(ic)}</span><div class="txt"><b>${tr(name)}</b><small>${sub()}</small></div>
    <label class="switch"><input type="checkbox" data-kit="${id}" ${k[id] ? 'checked' : ''}><i></i></label></div>`).join('');
  $('#preset').value = S.status?.kitPreset || 'personnalise';
  $('#micBtn').style.display = $('#talkBtn').style.display = k.voice ? '' : 'none';
  const n = KITS.filter(([id]) => k[id]).length;
  S.outils = S.status ? `${n}/${KITS.length}` : '';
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
function setCtxBar(used) { const ctx = S.status.plan.ctx, pct = Math.min(100, (used / ctx) * 100); $('#ctxBar').style.width = pct + '%'; $('#ctxInfo').textContent = `${I18N.number(used)} / ${I18N.number(ctx)}`; }

// ── Statut et tâches ──────────────────────────────────────────────────────────
// La mention suit le modèle actif : local → rien ne part ; distant → à qui. Si le choix automatique peut passer par un modèle distant, c'est dit.
// « 100 % local » : seulement si rien ne sort réellement (aucune API externe autorisée, aucun modèle
// distant hors de cette machine utilisable). Sinon : à qui partent les conversations (voir providers.egress côté serveur).
function egressTargets(eg) {
  const t = eg?.targets || [], ext = t.filter((x) => x.kind === 'external').map((x) => x.name), srv = t.filter((x) => x.kind !== 'external' && !x.machine).map((x) => x.name), mach = t.filter((x) => x.machine).map((x) => x.name);
  const parts = [];
  if (mach.length) parts.push(tr('machine reliée ({names})', { names: mach.join(', ') }));
  if (srv.length) parts.push(tr("serveurs de l'entreprise ({names})", { names: srv.join(', ') }));
  parts.push(...ext);
  if (!parts.length && eg?.allowExternal) parts.push(tr("API externes autorisées par l'administrateur"));
  return parts.join(' · ');
}
function renderLocalNote(eg, id = S.status?.model?.id) {
  const el = $('#localNote'); if (!el) return;
  const local = !eg || eg.local;
  const T = eg?.targets || [], cible = String(id || '').startsWith('@') ? T.filter((t) => t.id === id.slice(1).split('/')[0]) : [];
  const auto = S.status?.autoModel !== false ? T.filter((t) => t.auto && t.kind !== 'external') : [];   // une API externe n'est jamais prise d'office depuis un modèle local
  const texte = local ? tr('100 % local · rien ne quitte ta machine') : cible.length ? tr('Données envoyées à : {targets}', { targets: egressTargets({ targets: cible }) })
    : auto.length ? tr('Modèle local · le choix automatique peut utiliser : {targets}', { targets: egressTargets({ targets: auto }) }) : tr('Modèle local · cette conversation reste sur ta machine');
  el.innerHTML = `${icon(cible.length ? 'globe' : 'lock')}<span>${esc(texte)}</span>`;
  el.classList.toggle('remote', cible.length > 0);
  el.title = local || !(cible.length || auto.length) ? '' : tr('Les conversations qui utilisent un modèle distant (messages, pièces jointes, extraits de documents) quittent cette machine.');
}

// Atelier et Studio gardent leur propre modèle s'il a été choisi là ; ailleurs, celui de la Discussion
const enCode = () => S.mode === 'atelier' || S.mode === 'studio';
function modeleDuMode() {
  const s = S.status; if (!s) return;
  if (!('modelBase' in s)) s.modelBase = s.model;
  s.model = (enCode() && s.modelCode) || s.modelBase;
}
async function refreshStatus() {
  let s; try { s = await api('/api/status'); } catch { $('#dot').className = 'dot error'; $('#statusTxt').textContent = tr('serveur injoignable'); return; }
  const hadModel = !!S.status?.model;
  S.status = s; modeleDuMode();
  window.Sentinelle?.pastille(s.sentinelleAlertes || 0);
  window.Direct?.bouton(s.autresAppareils || 0);
  $('#dot').className = 'dot ' + s.status;
  const name = s.model?.id || 'seydam-ai';
  $('#statusTxt').textContent = { ready: tr('{name} prêt', { name }), loading: tr('chargement de {name}…', { name }), error: tr('erreur moteur'), stopped: tr('arrêté') }[s.status] || s.status;
  if (s.error) $('#statusTxt').title = s.error;
  if (s.notice && s.notice !== S.lastNotice) toast(s.noticeCode ? I18N.err(s.noticeCode, null, s.notice) : s.notice, { ms: 9000 }); // ex. débordement en mémoire partagée
  S.lastNotice = s.notice || null;
  if (s.unifiedMemory && s.status === 'ready') $('#statusTxt').textContent += ' · ' + tr('mémoire partagée');
  if (s.user?.prefs?.lang && s.user.prefs.lang !== I18N.pref && !S.langSynced) I18N.set(s.user.prefs.lang); // langue choisie sur un autre appareil
  S.langSynced = true;
  if (s.plan) {
    const p = s.plan;
    $('#split').textContent = p.mode === 'gpu' ? tr('100 % GPU') : p.mode === 'moe-hybrid' ? tr("GPU + {n} couches d'experts en RAM", { n: p.nCpuMoe }) : p.mode === 'hybrid' ? tr('{n} couches GPU', { n: p.ngl }) : 'CPU';
    if ($('#ctxInfo').textContent === '—') $('#ctxInfo').textContent = tr('{n} tokens', { n: p.ctx });
    if ($('#tps').textContent === '—') $('#tps').textContent = p.measured ? p.measured.tg.toFixed(1) : '~' + (p.estimates?.tps ?? '—');
  }
  const g = s.hardware?.gpus?.find((x) => !x.integrated);
  $('#gpuInfo').textContent = g ? `${g.name.replace(/NVIDIA GeForce |AMD Radeon |Laptop GPU/g, '').trim()} · ${I18N.size(Math.round(g.vram / GB) * GB)}` : tr('aucun');
  $('#autoRead').checked = !!s.voice?.autoRead;
  renderLocalNote(s.egress);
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
      toast(j.status === 'done' ? `✔ ${jobLabel(j)}` : `✖ ${jobLabel(j)} : ${j.error}`, { error: j.status === 'error', ms: 6000 });
      if (!$('#settings').hidden) renderTab();
    }
    S.jobs.set(j.id, j);
  }
}

// ── Réglages ──────────────────────────────────────────────────────────────────
let currentTab = 'g:general';   // page affichée, ou « g:… » pour la liste d'un groupe (reglages.js)
function openSettings(tab = currentTab) { $('#settings').hidden = false; selectTab(tab); }
$('#settingsBtn').onclick = () => openSettings(currentTab);
$('#settings').addEventListener('click', (e) => { if (e.target.id === 'settings' || e.target.closest('[data-close]')) $('#settings').hidden = true; });
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (!$('#settings').hidden) { $('#settings').hidden = true; return; }
  closeOverlays();
});
function selectTab(t) {
  currentTab = Reglages.resoudre(t); Reglages.vider(); Reglages.dessiner();
  const B = $('#tabBody'); B.onclick = B.onchange = B.onsubmit = B.oninput = null; B.scrollTop = 0;
  if (!currentTab.startsWith('g:')) renderTab();
}
// libellé d'une tâche longue : traduit par code quand le serveur en fournit un
const jobLabel = (j) => (j.labelCode ? I18N.err(j.labelCode, j.labelVars, j.label) : j.label);
const jobFor = (kind) => [...S.jobs.values()].find((j) => j.kind === kind && j.status === 'running');
const jobBar = (j) => j ? `<small>${esc(j.file || jobLabel(j))} — ${I18N.number(j.total ? j.done / j.total : 0, { style: 'percent' })} ${j.speed ? '· ' + I18N.size(j.speed) + '/s' : ''}</small><div class="progress"><i style="width:${j.total ? j.done / j.total * 100 : 3}%"></i></div>` : '';
function refreshTabLive() {
  if (currentTab === 'models' && window.Hub?.exploring()) { Hub.live(); return; }  // explorateur : pas de nouveau rendu (saisie gardée)
  if (['models', 'docs', 'voice'].includes(currentTab) && [...S.jobs.values()].some((j) => j.status === 'running') || (currentTab === 'docs' && S.status.docs?.indexing)) renderTab(); }

// Moteur : où il tourne (natif, WSL, système), pourquoi, et modèles encore rangés dans WSL (Réglages → Système)
const ENGINE_REASON = {
  app_control: nt('Windows (Smart App Control ou contrôle des applications) refuse de lancer le moteur natif, car les builds officiels de llama.cpp ne sont pas signés numériquement. Seydam ne modifie aucun réglage de sécurité : il utilise le moteur Linux de WSL, que cette protection ne concerne pas.'),
  policy: nt('Une stratégie de sécurité de Windows interdit de lancer le moteur natif : Seydam utilise le moteur Linux de WSL.'),
  antivirus: nt("L'antivirus a bloqué le moteur natif : Seydam utilise le moteur Linux de WSL."),
};
function engineHTML(e) {
  if (!e || !e.where) return '';
  const where = e.where === 'wsl' ? tr('WSL ({distro})', { distro: e.distro || '—' }) : e.where === 'system' ? tr('installé sur le système') : tr('natif');
  let h = `<div class="kv"><span>${tr('Exécution')}</span><span>${esc(where)}${e.verified ? ` · ${tr('somme de contrôle vérifiée')}` : ''}</span></div>`;
  if (e.fallback?.reason) {
    h += `<p class="sub">${tr(ENGINE_REASON[e.fallback.reason] || ENGINE_REASON.app_control)} ${tr('Quand Seydam sera distribué signé numériquement, le moteur natif sera utilisé.')}</p>`;
  } else if (e.where === 'wsl' && e.choice === 'wsl') {
    h += `<p class="sub">${tr('Moteur WSL choisi manuellement.')}</p>`;
  }
  if (e.platform?.os === 'windows') {
    h += `<div class="field">${e.where === 'wsl' ? `<button class="btn" data-engine-mode="auto">${tr('Essayer le moteur natif')}</button>` : `<button class="btn" data-engine-mode="wsl">${tr('Utiliser WSL à la place')}</button>`}${jobBar(jobFor('engine'))}</div>`;
  }
  const m = e.migration || {};
  if (m.propose) {
    const list = m.models.filter((x) => m.pending.includes(x.id));
    h += `<h3 style="margin-top:18px">${tr('Modèles rangés dans WSL')}</h3>
      <p class="sub">${tr('Le moteur natif lit ces modèles dans WSL, plus lentement et seulement quand WSL est démarré. Tu peux les copier sur le disque Windows ({size}, {free} libres) ou les laisser où ils sont. Rien n’est supprimé sans ton accord.', { size: fmtGB(m.bytes), free: m.free ? fmtGB(m.free) : '—' })}</p>
      ${list.map((x) => `<div class="kv"><span>${esc(x.name)}</span><span>${x.reachable ? fmtGB(x.bytes) : tr('inaccessible (WSL arrêté ?)')}</span></div>`).join('')}
      <div class="field"><button class="btn primary" data-migrate="copy">${tr('Copier sur Windows')}</button><button class="btn" data-migrate="move">${tr('Déplacer')}</button><button class="btn" data-migrate="keep">${tr('Garder dans WSL')}</button>${jobBar(jobFor('migrate'))}</div>`;
  }
  return h;
}

async function renderTab() {
  if (currentTab.startsWith('g:')) return;
  const B = $('#tabBody'), s = S.status || {};
  if (currentTab === 'fonctions') { window.Fonctions?.rendre(B); return; }
  if (currentTab === 'general') {
    const L = I18N.languages, th = localStorage.getItem('seydam.theme') || 'system';
    B.innerHTML = `<h3>${tr('Langue')}</h3><p class="sub">${tr("Langue de l'interface, enregistrée avec ton compte. Seydam répond dans la langue de ton message.")}</p>
      <div class="field"><select id="uiLang" style="flex:1" aria-label="${tr('Langue')}">
        <option value="auto" ${I18N.pref === 'auto' ? 'selected' : ''}>${tr('Automatique (langue du système)')} · ${esc(L[I18N.resolve('auto')])}</option>
        ${Object.entries(L).map(([k, v]) => `<option value="${k}" lang="${k}" ${I18N.pref === k ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></div>
      <p class="fine">${tr("Une langue du système non disponible est remplacée par l'anglais. Les noms de tes conversations, documents et compétences ne sont pas traduits.")}</p>
      <h3 style="margin-top:18px">${tr('Thème')}</h3>
      <div class="field"><select id="uiTheme" style="flex:1" aria-label="${tr('Thème')}">${THEMES.map((k) => `<option value="${k}" ${th === k ? 'selected' : ''}>${tr(THEME_NAME[k])}</option>`).join('')}</select></div>`;
    $('#uiLang').onchange = (e) => setLanguage(e.target.value);
    $('#uiTheme').onchange = (e) => { const v = e.target.value; if (v === 'system') localStorage.removeItem('seydam.theme'); else localStorage.setItem('seydam.theme', v); applyTheme(v); };
    return;
  }
  if (currentTab === 'about') {  // filiale de Seydam Group
    B.innerHTML = `<div class="about"><div class="about-head"><div class="logo about-logo">${$('.brand .logo').innerHTML}</div><div><h3>Seydam AI</h3>
      <p class="sub">${tr('Version {version} · une société de Seydam Group', { version: esc(s.version || '—') })}</p><div class="signature">by Seydam Group</div></div></div>
      <p>${!s.egress || s.egress.local ? tr("Assistant d'intelligence artificielle <b>100 % local</b> : les modèles tournent sur ta machine, tes conversations, documents et projets ne la quittent pas.")
        : tr("Assistant d'intelligence artificielle : les modèles installés tournent sur ta machine, mais les conversations qui utilisent un modèle distant (messages, pièces jointes, extraits de documents) sont envoyées à : {targets}.", { targets: esc(egressTargets(s.egress)) })}</p>
      <p class="sub">${tr('Seydam AI est la filiale intelligence artificielle de Seydam Group. Moteur : llama.cpp · modèles ouverts (licences affichées dans Modèles). Polices Caveat et Poppins (licence SIL OFL).')}</p>
      <p class="about-lic"><a href="/ui/licence.txt" target="_blank" rel="noopener">${tr('Licence de Seydam (Apache 2.0)')}</a><a href="/ui/licences-tiers.txt" target="_blank" rel="noopener">${tr('Composants tiers et leurs licences')}</a></p></div>`;
    return;
  }
  if (currentTab === 'models') {
    B.onchange = (e) => window.Hub?.onChange(e, B);
    B.onsubmit = (e) => { if (e.target.id === 'hubForm') { e.preventDefault(); Hub.onChange({ target: $('#hubSort') }, B); } };
    if (window.Hub?.exploring()) { B.onclick = (e) => Hub.onClick(e, B); Hub.render(B); return; }
    const [cat, advice] = await Promise.all([api('/api/catalog'), window.Conseiller ? Conseiller.html() : '']);
    const installed = (s.models || []).filter((m) => !m.remote);  // modèles distants : Réglages → Fournisseurs de modèles
    const ROLE_LABEL = { general: tr('généraliste'), code: tr('code'), reasoning: tr('raisonnement'), vision: tr('vision') };
    delete B.dataset.hub;
    B.innerHTML = `<h3>${tr('Modèles installés')}</h3><p class="sub">${tr('Le modèle actif est rechargé avec ses réglages optimisés pour ta machine.')}</p>
      ${installed.map((m) => `<div class="row"><div class="grow"><b>${esc(m.name)}</b> <span class="tag-s">${m.quant}</span>${m.id === s.model?.id ? `<span class="tag-s acc">${tr('actif')}</span>` : ''}
        ${(m.roles || []).map((r) => `<span class="tag-s${r === 'vision' ? ' acc' : ''}">${esc(ROLE_LABEL[r] || r)}</span>`).join('')}
        <small>${fmtGB(m.fileBytes)} · ${m.tuned ? tr('optimisé par mesures') : m.measured ? tr('vitesse mesurée') : tr('réglages estimés')}${m.tps ? ` · ~${Math.round(m.tps)} tok/s` : ''}${m.source === 'hf' ? ` · ${esc(m.repo)}` : ''}${m.license ? ` · ${esc(m.license)}` : ''}</small>
        <div class="hub-roles" data-roles-for="${esc(m.id)}" hidden>${['general', 'code', 'reasoning', 'vision'].map((r) => `<label><input type="checkbox" value="${r}" ${(m.roles || []).includes(r) ? 'checked' : ''}> ${esc(ROLE_LABEL[r])}</label>`).join('')}
          <button class="btn" data-roles-save="${esc(m.id)}">${tr('Enregistrer')}</button></div></div>
        ${m.id !== s.model?.id ? `<button class="btn" data-use="${m.id}">${tr('Utiliser')}</button>` : ''}
        ${m.measured ? '' : `<button class="btn" data-measure="${esc(m.id)}" title="${tr('Courte mesure de vitesse réelle (occupe la carte graphique quelques secondes)')}">${tr('Mesurer')}</button>`}
        <button class="btn" data-tune="${m.id}">${tr('Optimiser')}</button>
        <button class="btn" data-roles="${esc(m.id)}">${tr('Rôles')}</button>
        <button class="btn danger" data-uninstall="${esc(m.id)}" data-external="${m.external ? 1 : ''}" title="${tr('Désinstaller')}" aria-label="${tr('Désinstaller')}">${icon('trash')}</button></div>`).join('')}
      ${jobBar(jobFor('tune'))}${jobBar(jobFor('measure'))}
      <div class="field" style="margin-top:18px"><button class="btn primary" id="hubOpen">${icon('search')} ${tr('Explorer Hugging Face')}</button>
        <span class="sub" style="align-self:center">${tr('Tous les modèles GGUF publiés, avec le verdict pour ta machine.')}</span></div>
      <div class="field">${window.ModelesLocaux?.html() || ''}</div>
      ${window.ModelesLocaux?.panneau() || ''}
      ${jobBar(jobFor('model'))}
      ${advice}
      ${window.Veille ? `<h3 style="margin-top:22px">${icon('telescope')} ${tr('Modèles à découvrir')}</h3><p class="sub">${tr('Les nouveaux modèles qui conviennent à ta machine sont dans la Veille.')}</p><button type="button" class="btn" id="versVeille">${tr('Ouvrir la Veille')}</button>` : ''}
      <h3 style="margin-top:22px">${tr('Catalogue')}</h3><p class="sub">${tr('Quantification, contexte et vitesse calculés pour ton matériel. Objectif :')}
        <select id="goal"><option value="speed">${tr('vitesse')}</option><option value="balanced">${tr('équilibré')}</option><option value="quality">${tr('qualité')}</option></select></p>
      ${cat.map((m) => `<div class="row"><div class="grow"><b>${esc(m.name)}</b>${m.vision ? `<span class="tag-s acc">${tr('vision')}</span>` : ''}${m.tags.filter((t) => t !== 'vision').slice(0, 3).map((t) => `<span class="tag-s">${esc(tr(t))}</span>`).join('')}
        <small>${m.fit ? tr('{quant} · {size} · contexte {ctx} · ~{tps} tok/s estimés · {mode}', { quant: m.fit.quant, size: I18N.size(m.fit.fileGB * 1e9), ctx: m.fit.ctx, tps: m.fit.tps, mode: m.fit.mode }) : tr('ne tient pas dans la mémoire')} · ${esc(m.license)}</small></div>
        ${m.installed ? `<span class="tag-s acc">${tr('installé')}</span>` : m.fit ? `<button class="btn" data-install="${m.id}">${tr('Installer')}</button>` : ''}</div>`).join('')}
      ${jobBar(jobFor('model'))}`;
    $('#goal').value = s.goal || 'balanced';
    $('#goal').onchange = (e) => api('/api/settings', { method: 'PUT', json: { goal: e.target.value } }).then(refreshStatus).then(renderTab);
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (e.target.closest('#versVeille')) { $('#settings').hidden = true; return Veille.ouvrir(); }
      if (window.ModelesLocaux && await ModelesLocaux.onClick(e, renderTab)) return;
      if (window.Hub && await Hub.onClick(e, B)) return;
      if (window.Conseiller && await Conseiller.onClick(e, B)) return;
      try {
        if (t.dataset.roles) { const el = B.querySelector(`[data-roles-for="${CSS.escape(t.dataset.roles)}"]`); el.hidden = !el.hidden; return; }
        if (t.dataset.rolesSave) {
          const roles = [...B.querySelectorAll(`[data-roles-for="${CSS.escape(t.dataset.rolesSave)}"] input:checked`)].map((x) => x.value);
          await api(`/api/models/${encodeURIComponent(t.dataset.rolesSave)}/roles`, { method: 'PUT', json: { roles } }); toast(tr('Rôles enregistrés'));
        }
        if (t.dataset.measure) { const j = await api(`/api/models/${encodeURIComponent(t.dataset.measure)}/measure`, { json: {} }); S.jobs.set(j.id, j); }
        if (t.dataset.uninstall) {
          const m = installed.find((x) => x.id === t.dataset.uninstall);
          if (!confirm(t.dataset.external ? tr('Retirer {name} de Seydam ? Le fichier importé reste à sa place.', { name: m.name })
            : tr('Désinstaller {name} ? Ses fichiers (et leur copie dans WSL) seront supprimés ; il faudra le télécharger à nouveau pour le réutiliser.', { name: m.name }))) return;
          const r = await api('/api/models/' + encodeURIComponent(m.id), { method: 'DELETE' });
          toast(r.wslError ? tr('{name} désinstallé, mais la copie dans WSL n’a pas pu être supprimée : {error}', { name: m.name, error: r.wslError }) : tr('{name} désinstallé', { name: m.name }), { error: !!r.wslError, ms: 6000 });
        }
        if (t.dataset.use) { t.disabled = true; t.textContent = tr('Chargement…'); setTimeout(refreshStatus, 300); await api('/api/model', { json: { id: t.dataset.use } }); }
        if (t.dataset.install) { const m = cat.find((x) => x.id === t.dataset.install); if (!confirm(tr('Télécharger {name} ({quant}, ~{size}) ?', { name: m.name, quant: m.fit.quant, size: I18N.size(m.fit.fileGB * 1e9) }))) return; await api('/api/models/install', { json: { id: m.id } }); }
        if (t.dataset.tune) { if (!confirm(tr("L'optimisation recharge le modèle plusieurs fois (quelques minutes). Continuer ?"))) return; await api('/api/tune', { json: { id: t.dataset.tune } }); }
      } catch (err) { toast(err.message, { error: true }); }
      await refreshStatus(); renderTab();
    };
  } else if (currentTab === 'docs') {
    const d = await api('/api/docs');
    const folders = d.folders;
    B.innerHTML = `<h3>${tr('Documents')}</h3><p class="sub">${tr('Tes notes et fichiers sont indexés localement (mots-clés + sens) et cités dans les réponses. Formats : Markdown, texte, PDF, Word, HTML, code.')}</p>
      ${d.embedder ? '' : `<div class="row"><div class="grow"><b>${tr('Recherche par le sens')}</b><small>${tr("Modèle d'embeddings (330 Mo) — sans lui, seule la recherche par mots-clés fonctionne.")}</small>${jobBar(jobFor('embedder'))}</div><button class="btn primary" id="instEmb">${tr('Installer')}</button></div>`}
      <div class="row"><div class="grow"><b>${tr('{n} fichiers', { n: d.files })} · ${tr('{n} passages', { n: d.chunks })}</b><small>${d.indexing ? tr('Indexation… {done}/{total}', { done: d.done, total: d.total }) : d.lastError ? tr('Dernière erreur : {error}', { error: esc(d.lastError) }) : tr('Index à jour')}</small>
        ${d.indexing ? `<div class="progress"><i style="width:${d.total ? d.done / d.total * 100 : 2}%"></i></div>` : ''}</div><button class="btn" id="reindex">${tr('Réindexer')}</button></div>
      <h3 style="margin-top:18px">${tr('Dossiers suivis')}</h3>
      ${folders.map((f, i) => `<div class="row"><div class="grow">${esc(f)}</div><button class="btn danger" data-rmf="${i}">${tr('Retirer')}</button></div>`).join('') || `<p class="sub">${tr('Aucun dossier.')}</p>`}
      ${d.vaults.filter((v) => !folders.includes(v)).map((v) => `<div class="row"><div class="grow">${icon('book')} ${tr('Coffre Obsidian détecté : {path}', { path: `<b>${esc(v)}</b>` })}</div><button class="btn" data-addf="${esc(v)}">${tr('Ajouter')}</button></div>`).join('')}
      <div class="field"><input id="newFolder" placeholder="${esc(tr("Chemin d'un dossier, ex. {path}", { path: 'C:\\Users\\moi\\Documents\\Notes' }))}"><button class="btn" id="addFolder">${tr('Ajouter')}</button></div>
      <h3 style="margin-top:18px">${tr('Bibliothèque')}</h3><p class="sub">${tr('Ajoute des fichiers isolés (copiés dans la bibliothèque de Seydam AI).')}</p>
      <input type="file" id="libFiles" multiple><span id="libMsg" class="sub"></span>`;
    const setFolders = async (f) => { try { await api('/api/docs/folders', { method: 'PUT', json: { folders: f } }); toast(tr('Indexation lancée')); } catch (e) { toast(e.message, { error: true }); } await refreshStatus(); renderTab(); };
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.id === 'instEmb') { await api('/api/embedder/install', { json: {} }); toast(tr("Téléchargement du modèle d'embeddings…")); refreshStatus(); }
      if (t.id === 'reindex') { await api('/api/docs/reindex', { json: {} }); refreshStatus(); setTimeout(renderTab, 400); }
      if (t.dataset.rmf) setFolders(folders.filter((_, i) => i !== +t.dataset.rmf));
      if (t.dataset.addf) setFolders([...folders, t.dataset.addf]);
      if (t.id === 'addFolder' && $('#newFolder').value.trim()) setFolders([...folders, $('#newFolder').value.trim()]);
    };
    $('#libFiles').onchange = async (e) => {
      for (const f of e.target.files) { const fd = new FormData(); fd.append('file', f); $('#libMsg').textContent = ' ' + f.name + '…';
        try { const r = await api('/api/docs/upload', { method: 'POST', body: fd }); toast(tr('{file} : {n} passages indexés', { file: f.name, n: r.chunks })); } catch (err) { toast(`${f.name} : ${err.message}`, { error: true }); } }
      $('#libMsg').textContent = ''; refreshStatus(); renderTab();
    };
  } else if (currentTab === 'memory') {
    await Conscience.rendre(B);
  } else if (currentTab === 'voice') {
    Voice.renderSettings(B, s);
  } else if (currentTab === 'web') {
    await Recherche.rendre(B);
  } else if (currentTab === 'gen') {
    B.innerHTML = `<h3>${tr('Génération')}</h3><p class="sub">${tr('Réglages appliqués à tes prochains messages.')}</p>
      <label class="sub">${tr('Température :')} <b id="tv">${S.gen.temperature}</b></label><input type="range" id="temp" min="0" max="1.5" step="0.05" value="${S.gen.temperature}" style="width:100%;accent-color:var(--accent)">
      <div class="field"><label class="sub" style="align-self:center">${tr('Longueur max (tokens)')}</label><input type="number" id="maxTok" min="256" step="256" value="${S.gen.maxTokens}"></div>
      <label class="switch-row"><span class="switch"><input type="checkbox" id="thinking" ${S.gen.thinking ? 'checked' : ''}><i></i></span> ${tr('Raisonnement visible (modèles « thinking »)')}</label>
      <h3 style="margin-top:18px">${tr('Instructions personnelles')}</h3><div class="field"><textarea id="sys" rows="5" placeholder="${tr('Ex. : Réponds de façon concise, avec des exemples concrets.')}">${esc(S.gen.system)}</textarea></div>`;
    $('#temp').oninput = (e) => { S.gen.temperature = +e.target.value; $('#tv').textContent = e.target.value; saveGen(); };
    $('#maxTok').onchange = (e) => { S.gen.maxTokens = Math.max(256, +e.target.value || 4096); saveGen(); };
    $('#thinking').onchange = (e) => { S.gen.thinking = e.target.checked; saveGen(); };
    $('#sys').oninput = (e) => { S.gen.system = e.target.value; saveGen(); };
  } else if (currentTab === 'learn') {
    const l = s.learn || {};
    B.innerHTML = `<h3>${tr('Apprentissage')}</h3><p class="sub">${tr('👍 marque une réponse utile, 👎 une réponse à revoir, ✏️ enregistre ta propre version. Les réponses validées ou corrigées sont réinjectées quand une question proche revient, et tu peux les exporter pour affiner un modèle.')}</p>
      <div class="tiles" style="max-width:420px"><div class="tile"><b>${l.utiles}</b><span>${tr('utiles')}</span></div><div class="tile"><b>${l.aRevoir}</b><span>${tr('à revoir')}</span></div><div class="tile"><b>${l.corrections}</b><span>${tr('corrections')}</span></div><div class="tile"><b>${l.conversations}</b><span>${tr('conversations')}</span></div></div>
      <div class="field" style="margin-top:16px"><a class="btn" href="/api/learn/export?kind=dpo" download>${icon('download')} ${tr('Exporter DPO (corrections)')}</a><a class="btn" href="/api/learn/export?kind=sft" download>${icon('download')} ${tr('Exporter SFT (réponses validées)')}</a></div>`;
  } else if (currentTab === 'tools') {
    window.MCPUI?.render(B);
  } else if (currentTab === 'providers') {
    window.ProvidersUI?.render(B);
  } else if (currentTab === 'machines') {
    await Machines.render(B);
  } else if (currentTab === 'dehors') {
    await Dehors.render(B);
  } else if (currentTab === 'machine') {
    B.innerHTML = window.Studio ? Studio.machineHTML(null) : '';
    api('/api/profile').then((p) => { if (currentTab === 'machine') B.innerHTML = Studio.machineHTML(p) + `<p class="fine">${tr('Après un changement de matériel, lance <code>seydam tune</code> pour mesurer à nouveau.')}</p>`; }).catch(() => {});
  } else if (currentTab === 'system') {
    const h = s.hardware || {}, p = s.plan || {};
    const gbs = (v) => tr('{n} Go/s', { n: v });
    B.innerHTML = `<h3>${tr('Système')}</h3><p class="sub">${tr("Matériel détecté à l'installation et réglages appliqués au moteur.")}</p>
      <div class="kv"><span>${tr('Système')}</span><span>${esc(h.os)}</span></div><div class="kv"><span>CPU</span><span>${esc(h.cpu)} · ${tr('{n} cœurs', { n: h.cores })}</span></div>
      <div class="kv"><span>RAM</span><span>${fmtGB(h.ram || 0)} · ~${gbs(h.ramBW)}</span></div>
      ${(h.gpus || []).map((g) => `<div class="kv"><span>GPU</span><span>${esc(g.name)} · ${fmtGB(g.vram)}${g.integrated ? ` (${tr('intégré')})` : ''} · ~${gbs(g.bw)}</span></div>`).join('')}
      <div class="kv"><span>${tr('Moteur')}</span><span>llama.cpp ${esc(s.engine?.build)} · ${esc(s.engine?.backend)}${s.engine?.cuda ? ' CUDA ' + s.engine.cuda : ''}</span></div>
      <div id="engineBox"></div>
      <h3 style="margin-top:18px">${tr('Réglages du modèle actif')}</h3>
      <div class="kv"><span>${tr('Contexte')}</span><span>${tr('{n} tokens', { n: p.ctx ?? 0 })}</span></div><div class="kv"><span>${tr('Couches GPU')}</span><span>${p.ngl === 999 ? tr('toutes') : p.ngl}${p.nCpuMoe ? ` · ${tr("{n} couches d'experts en RAM", { n: p.nCpuMoe })}` : ''}</span></div>
      <div class="kv"><span>Threads</span><span>${p.threads}</span></div><div class="kv"><span>${tr('Cache KV')}</span><span>${p.kvType} · ubatch ${p.ubatch} · flash attention</span></div>
      <div class="kv"><span>${tr('Vitesse')}</span><span>${p.measured ? tr('{n} tok/s mesurés', { n: +p.measured.tg.toFixed(1) }) : tr('~{n} tok/s estimés', { n: p.estimates?.tps ?? '—' })}</span></div>
      ${s.allure ? `<div class="kv"><span>${tr('Dosage des demandes')}</span><span>${tr({ vive: nt('Machine rapide : rien n\'est réduit'), moyenne: nt('Machine moyenne : longs documents lus par passages'), lente: nt('Machine lente : petites étapes, longs documents lus par passages, délais allongés') }[s.allure])}</span></div>` : ''}
      <h3 style="margin-top:18px">${tr('API compatible OpenAI')}</h3><p class="sub">${tr("Utilisable par d'autres applications : {url} (modèle : {model}).", { url: `<code>${location.origin}/v1</code>`, model: `<code>${esc(s.model?.id)}</code>` })}</p>`;
    api('/api/engine').then((e) => { const el = $('#engineBox'); if (el && currentTab === 'system') { el.innerHTML = engineHTML(e); hydrateIcons(el); } }).catch(() => {});
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      try {
        if (t.dataset.engineMode) {
          if (!confirm(tr('Changer de moteur ? Le modèle actif sera rechargé, et un téléchargement peut être nécessaire.'))) return;
          const j = await api('/api/engine/mode', { json: { mode: t.dataset.engineMode } }); S.jobs.set(j.id, j); refreshStatus(); t.disabled = true;
        }
        if (t.dataset.migrate) {
          const a = t.dataset.migrate;
          if (a === 'move' && !confirm(tr('Déplacer les modèles vers le disque Windows ? Chaque fichier est copié et vérifié avant que l’original soit retiré de WSL.'))) return;
          const r = await api('/api/engine/migrate', { json: { action: a } });
          if (r.id) { S.jobs.set(r.id, r); refreshStatus(); toast(tr('Copie lancée')); } else { toast(tr('Les modèles restent dans WSL.')); renderTab(); }
        }
      } catch (err) { toast(err.message, { error: true }); }
    };
  }
  hydrateIcons(B);
}

// ── Mise en page : thème, barre latérale, panneau Kits ────────────────────────
const THEMES = ['system', 'light', 'dark'];
const THEME_NAME = { system: nt('Système (automatique)'), light: nt('Clair'), dark: nt('Sombre') };
function applyTheme(t) {
  if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme;
}
const narrow = () => matchMedia('(max-width: 760px)').matches;
const midWidth = () => matchMedia('(max-width: 1360px)').matches;   // même seuil dans style.css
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
  syncScrim();
}
const kitsShown = () => $('#app').classList.contains(midWidth() ? 'kits-float' : 'kits-open');
function syncScrim() { const a = $('#app'); a.classList.toggle('scrim-on', a.classList.contains('side-open') || a.classList.contains('kits-float')); }
function closeOverlays() { const a = $('#app'); a.classList.remove('side-open', 'kits-float'); syncScrim(); }
$('#sideClose').onclick = () => setSidebar(false);
$('#sideOpen').onclick = () => setSidebar(true);
$('#kitsClose').onclick = () => setKits(false);
$('#scrim').onclick = closeOverlays;
$('#settingsBtn').addEventListener('click', () => { if (narrow()) closeOverlays(); });
matchMedia('(max-width: 1360px)').addEventListener('change', () => { closeOverlays(); setKits(!midWidth() && localStorage.getItem('seydam.kits') === '1'); });
// raccourcis clavier : voir shortcuts.js
applyTheme(localStorage.getItem('seydam.theme') || 'system');
if (localStorage.getItem('seydam.side') === '0') $('#app').classList.add('side-collapsed');
if (!midWidth() && localStorage.getItem('seydam.kits') === '1') setKits(true);
requestAnimationFrame(() => document.body.classList.add('ready'));
new ResizeObserver(([e]) => $('#chat').style.setProperty('--composer-h', e.contentRect.height + 'px')).observe($('#composer'));
// Barre du haut : range ses éléments un cran après l'autre (style.css, .topbar.s1 à .s9) jusqu'à ce qu'elle tienne dans sa largeur.
const ajusterBarre = () => {
  const t = $('.topbar'), crans = [...t.classList].filter((c) => /^s\d$/.test(c));
  t.classList.remove(...crans);
  const bord = t.getBoundingClientRect();
  const deborde = () => [...t.children].some((c) => { const r = c.getBoundingClientRect(); return r.width && (r.left < bord.left + 3 || r.right > bord.right - 3); });
  for (let n = 1; n <= 9 && deborde(); n++) t.classList.add('s' + n);
  placeModeThumb();  // les boutons ont changé de largeur : la pastille suit
};
{
  let prevu = 0;
  const demander = () => { prevu ||= requestAnimationFrame(() => { prevu = 0; ajusterBarre(); }); };
  // la barre et chacune de ses zones : une largeur peut changer sans que son contenu bouge (feuille de style ou police arrivée après)
  const taille = new ResizeObserver(demander);
  for (const z of [$('.topbar'), ...$('.topbar').children]) taille.observe(z);
  for (const z of $('.topbar').children) new MutationObserver(demander).observe(z, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden'] });
  document.fonts?.ready.then(demander);
}

// ── Langue de l'interface ────────────────────────────────────────────────────
// Choix enregistré dans le navigateur (I18N) et avec le compte (préférences côté serveur, suivies d'un appareil à l'autre).
async function setLanguage(p) {
  await I18N.set(p);
  try { const r = await api('/api/auth/prefs', { method: 'PUT', json: { lang: p } }); if (S.status?.user) S.status.user.prefs = r.prefs; }
  catch (e) { /* hors ligne ou serveur ancien : le choix reste dans ce navigateur */ }
}
// Changement de langue sans recharger : chaque zone dessinée par le code est redessinée.
window.addEventListener('seydam:lang', () => {
  $('#newChatLbl').textContent = S.mode === 'atelier' ? tr('Nouvelle tâche') : S.mode === 'studio' ? tr('Nouvelle conversation') : S.mode === 'sentinelle' ? tr('Nouvelle analyse') : tr('Nouvelle discussion');
  placeModeThumb();
  if (S.ws) { $('#wsLabel').textContent = S.ws.name; $('#wsBtn').title = tr('Mode agent dans {path}', { path: S.ws.path }); $('#input').placeholder = tr('Que dois-je faire dans « {name} » ?', { name: S.ws.name }); }
  else $('#wsLabel').textContent = tr('Dossier');
  renderDeep(); setSendState(); renderModelBtn(); renderKits(); renderConvs(); renderMessages(false);
  applyTheme(localStorage.getItem('seydam.theme') || 'system');
  if (VM.on) vmState(VM.phase);
  if (!$('#modelMenu').hidden) renderModelMenu();
  if (!$('#wsMenu').hidden) renderWsMenu();
  refreshStatus();
  if (!$('#settings').hidden) renderTab();
});

// ── Démarrage ─────────────────────────────────────────────────────────────────
hydrateIcons();
renderMessages(); loadConvs(); refreshStatus(); S.restauree = restoreConv(); pollTasks();
setInterval(() => { if (!S.streaming) refreshStatus(); }, 8000);
