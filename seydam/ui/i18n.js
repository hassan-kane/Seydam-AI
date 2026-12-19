/* Seydam AI — langue de l'interface. Chargé en premier, avant tout autre script.

   Principe : le texte source est le français écrit dans le code ; il sert de clé.
   - JS     : tr('Nouvelle discussion'), tr('{n} fichiers', { n }) (pluriels via Intl.PluralRules), I18N.err(code) pour les erreurs du serveur ;
              (« tr » et non « t » : beaucoup de fonctions du code ont déjà une variable locale t)
              nt('…') marque une phrase sans la traduire (constantes évaluées au chargement), traduite plus tard par tr(x) ;
   - HTML   : les textes et attributs (title, placeholder, aria-label, alt) des pages statiques dont le texte exact figure au catalogue
              sont traduits une fois au chargement, puis à chaque changement de langue (originaux mémorisés). Les zones remplies par
              le JS portent data-i18n-skip : elles sont rendues avec tr() et redessinées sur l'évènement « seydam:lang ».
   - Catalogue : ui/locales/<langue>.json, indexé par la phrase française ; fr.json est la liste de référence (un test vérifie que
              chaque langue livrée a toutes les clés et les mêmes {variables}). Une phrase absente d'une langue reste en français.
   Ajouter une langue : créer locales/xx.json (copie de en.json) et ajouter xx à LANGS ci-dessous. */
(function () {
  'use strict';
  // langues livrées, avec leur nom dans leur propre langue
  const LANGS = { fr: 'Français', en: 'English', de: 'Deutsch', es: 'Español', it: 'Italiano', nl: 'Nederlands', pl: 'Polski', pt: 'Português (Brasil)', tr: 'Türkçe', ru: 'Русский', ar: 'العربية', zh: '简体中文', ja: '日本語' };
  const RTL = new Set(['ar', 'fa', 'he', 'ur']);   // langues écrites de droite à gauche (voir la fin de style.css)
  const SOURCE = 'fr', FALLBACK = 'en', KEY = 'seydam.lang';
  const ATTRS = ['title', 'placeholder', 'aria-label', 'alt'];
  const cache = {};             // langue → catalogue (promesse puis objet)
  let pref = 'auto', lang = SOURCE, cat = {}, src = {}, plural = new Intl.PluralRules(SOURCE);

  try { pref = localStorage.getItem(KEY) || 'auto'; } catch (e) { /* stockage indisponible */ }

  // ── choix de la langue ──
  function resolve(p) {
    if (p && p !== 'auto' && LANGS[p]) return p;
    for (const l of navigator.languages || [navigator.language || '']) {
      const base = String(l).toLowerCase().split('-')[0];
      if (LANGS[base]) return base;
    }
    return FALLBACK;
  }
  function fetchCat(l) {
    if (!cache[l]) cache[l] = fetch(`/ui/locales/${l}.json`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
    return cache[l];
  }

  // ── traduction ──
  const norm = (s) => String(s).replace(/\s+/g, ' ').trim();
  function pick(v, vars) {
    if (v && typeof v === 'object') {
      const n = Number(vars && (vars.n ?? vars.count));
      return v[plural.select(Number.isFinite(n) ? n : 0)] ?? v.other ?? v.one ?? '';
    }
    return v;
  }
  function fill(s, vars) {
    if (!vars) return s;
    return s.replace(/\{(\w+)\}/g, (m, k) => {
      if (!(k in vars)) return m;
      const v = vars[k];
      return typeof v === 'number' ? number(v) : String(v ?? '');
    });
  }
  /** Traduit une phrase source (française) ou une clé « error.<code> ». Variables {nom} ; pluriels si la valeur est {one, other…} et vars.n donné. */
  function t(key, vars) {
    const k = String(key ?? '');
    let v = cat[k];
    if (v === undefined || v === '') v = src[k];           // phrase pas encore traduite : le français
    if (v === undefined || v === '') v = k;
    let out = pick(v, vars);
    if (typeof out !== 'string' || !out) out = pick(src[k], vars) || k;
    return fill(out, vars);
  }
  const has = (k) => Object.prototype.hasOwnProperty.call(src, k);
  /** Message d'erreur renvoyé par le serveur : traduit par son code stable s'il est connu, sinon le texte reçu. */
  function err(code, vars, fallback) {
    const k = 'error.' + code;
    // variables qui sont elles-mêmes des mots du catalogue (« confidentiel », « secret »…) : traduites aussi
    const vs = vars && Object.fromEntries(Object.entries(vars).map(([n, v]) => [n, typeof v === 'string' && has(v) ? t(v) : v]));
    return code && has(k) ? t(k, vs || undefined) : (fallback || (code ? k : ''));
  }

  // ── formats (Intl, selon la langue) ──
  const locale = () => ({ pt: 'pt-BR', zh: 'zh-CN', ar: 'ar-u-nu-latn' }[lang] || lang);   // arabe : chiffres 0-9, comme dans les textes traduits
  const number = (n, o) => { try { return new Intl.NumberFormat(locale(), o).format(n); } catch (e) { return String(n); } };
  function date(ts, o = { dateStyle: 'medium', timeStyle: 'short' }) {
    if (ts == null || ts === '') return '';
    const d = ts instanceof Date ? ts : new Date(typeof ts === 'number' && ts < 1e11 ? ts * 1000 : ts);  // secondes ou millisecondes
    try { return new Intl.DateTimeFormat(locale(), o).format(d); } catch (e) { return d.toLocaleString(); }
  }
  function size(b) {
    b = Math.max(0, +b || 0);
    const [v, u] = b >= 1024 ** 3 ? [b / 1024 ** 3, 'gigabyte'] : b >= 1048576 ? [b / 1048576, 'megabyte'] : [Math.max(1, Math.round(b / 1024)), 'kilobyte'];
    return number(v, { style: 'unit', unit: u, unitDisplay: 'short', maximumFractionDigits: u === 'kilobyte' ? 0 : 1 });
  }
  function ago(ts) {
    const s = (Date.now() / 1000) - (+ts || 0);
    try {
      const rtf = new Intl.RelativeTimeFormat(locale(), { numeric: 'auto', style: 'short' });
      if (s < 60) return rtf.format(0, 'second');
      if (s < 3600) return rtf.format(-Math.round(s / 60), 'minute');
      if (s < 86400) return rtf.format(-Math.round(s / 3600), 'hour');
    } catch (e) { /* navigateur ancien */ }
    return date(ts, { dateStyle: 'medium' });
  }
  const list = (items) => { try { return new Intl.ListFormat(locale(), { type: 'conjunction' }).format(items); } catch (e) { return items.join(', '); } };

  // ── HTML statique ──
  const memo = new WeakMap();   // nœud texte ou élément → { src, out } (texte) / { attr: { src, out } }
  function sourceOf(cur, rec) {
    if (rec && rec.out === cur) return rec.src;           // c'est nous qui l'avions écrit : on repart de l'original
    const n = norm(cur);
    return has(n) ? n : null;                             // texte posé par le code (ou original) : traduit seulement s'il est au catalogue
  }
  function textNode(node) {
    const cur = node.nodeValue; if (!cur || !cur.trim()) return;
    const s = sourceOf(cur, memo.get(node)); if (!s) { memo.delete(node); return; }
    const out = cur.match(/^\s*/)[0] + t(s) + cur.match(/\s*$/)[0];
    if (out !== cur) node.nodeValue = out;
    memo.set(node, { src: s, out });
  }
  function attrs(el) {
    let m = memo.get(el);
    for (const a of ATTRS) {
      const cur = el.getAttribute(a); if (!cur) continue;
      const s = sourceOf(cur, m && m[a]); if (!s) continue;
      const out = t(s);
      if (out !== cur) el.setAttribute(a, out);
      (m ||= {})[a] = { src: s, out };
    }
    if (m) memo.set(el, m);
  }
  /** Traduit les textes statiques sous « root » (hors zones data-i18n-skip, champs de saisie et code). */
  function apply(root = document.body) {
    if (!root) return;
    const walk = (el) => {
      if (el.nodeType !== 1 || el.hasAttribute('data-i18n-skip') || el.tagName === 'SCRIPT' || el.tagName === 'STYLE') return;
      attrs(el);
      if (/^(TEXTAREA|CODE|PRE)$/.test(el.tagName)) return;   // contenu saisi ou code : seuls les attributs sont traduits
      for (const c of el.childNodes) { if (c.nodeType === 3) textNode(c); else if (c.nodeType === 1) walk(c); }
    };
    walk(root);
  }

  // ── changement de langue ──
  async function use(l) {
    const [s, c] = await Promise.all([fetchCat(SOURCE), l === SOURCE ? fetchCat(SOURCE) : fetchCat(l)]);
    src = s || {}; cat = l === SOURCE ? {} : (c || {}); lang = l;
    try { plural = new Intl.PluralRules(locale()); } catch (e) { plural = new Intl.PluralRules('en'); }
    document.documentElement.lang = l;
    document.documentElement.dir = RTL.has(l) ? 'rtl' : 'ltr';
  }
  /** Change la préférence (« auto » ou un code de langue) ; traduit la page et prévient les modules (évènement « seydam:lang »). */
  async function set(p, { save = true, silent = false } = {}) {
    p = p && (p === 'auto' || LANGS[p]) ? p : 'auto';
    const before = lang;
    pref = p;
    if (save) { try { if (p === 'auto') localStorage.removeItem(KEY); else localStorage.setItem(KEY, p); } catch (e) { /* ignore */ } }
    const l = resolve(p);
    if (l !== before || !Object.keys(src).length) {
      await use(l);
      apply(document.body);
      if (document.title && has(norm(document.title))) document.title = t(norm(document.title));
      if (!silent) window.dispatchEvent(new CustomEvent('seydam:lang', { detail: { lang: l, pref: p } }));
    }
    return l;
  }

  const dom = new Promise((r) => (document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', r, { once: true }) : r()));
  const ready = Promise.all([use(resolve(pref)).catch(() => {}), dom]).then(() => {
    apply(document.body);
    if (document.title && has(norm(document.title))) document.title = t(norm(document.title));
  });
  /** Charge les scripts de la page dans l'ordre, une fois le catalogue prêt (les modules peuvent appeler tr() dès leur démarrage). */
  function boot(scripts) {
    ready.then(() => {
      for (const u of scripts) { const s = document.createElement('script'); s.src = u; s.async = false; document.body.append(s); }
    });
  }

  window.I18N = {
    t, err, has, apply, set, boot, ready, date, number, size, ago, list,
    get lang() { return lang; }, get pref() { return pref; }, languages: LANGS, resolve,
  };
  window.tr = t;
  window.nt = (s) => s;   // marque une phrase à traduire plus tard (tableaux de libellés) : tr(x) à l'affichage
})();
