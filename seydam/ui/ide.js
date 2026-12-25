/* Seydam AI — éditeur de code intégré (Monaco, embarqué dans ui/vendor/monaco) et « Ouvrir dans… » un éditeur installé.
   Utilisé par le Studio (onglet Code) et l'Atelier (vue Code à côté de la conversation).
   Toutes les lectures et écritures passent par /api/ide/* : confinées au dossier de travail, avec sauvegardes et corbeille.
   Dépend des aides globales de app.js : $, api, toast, icon, esc, S, send. */
(function () {
  'use strict';
  const VS = '/ui/vendor/monaco/vs';
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform);
  const mod = () => (MAC ? '⌘' : tr('Ctrl'));
  /** raccourci écrit dans la langue de l'interface : rac('Maj', 'E') → « Ctrl+Maj+E » */
  const rac = (...k) => [mod(), ...k.map((x) => (x === 'Maj' ? tr('Maj') : x))].join('+');
  const PREF = 'seydam.ide.editor';
  const q = (s, r = document) => r.querySelector(s);
  const qa = (s, r = document) => [...r.querySelectorAll(s)];
  const SVG = {
    files: '<path d="M15 2H8a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7z"/><path d="M15 2v5h5"/><path d="M4 7v13a2 2 0 0 0 2 2h10"/>',
    git: '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="8" r="2.5"/><path d="M6 8.5v7M18 10.5c0 4-6 3-11 5.5"/>',
    play: '<path d="M7 4v16l13-8z"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    expand: '<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>',
    shrink: '<path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7"/>',
    newfile: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M12 12v6M9 15h6"/>',
    newdir: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 10v6M9 13h6"/>',
    collapse: '<path d="m7 15 5-5 5 5"/><rect x="3" y="3" width="18" height="18" rx="2"/>',
    panel: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 15h18"/>',
    branch: '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10M18 9c0 4-6 4-11 8"/>',
    warn: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
    regex: '<path d="M17 3v10M12.7 5.5l8.6 5M12.7 10.5l8.6-5"/><rect x="3" y="15" width="6" height="6" rx="1"/>',
    word: '<path d="M3 17v2h18v-2M7 13l2-8 2 8M7.6 10.5h2.8M14 5v8h2.5a2 2 0 0 0 0-4H14"/>',
    case: '<path d="M3 17 7 7l4 10M4.5 14h5M15 12.5a2.5 2.5 0 1 1 0 4.5 2.5 2.5 0 0 1 0-4.5zM20 10v7"/>',
    replace: '<path d="M4 7h11l-3-3M20 17H9l3 3"/>',
  };
  const ic = (n) => SVG[n] ? `<svg class="i" viewBox="0 0 24 24">${SVG[n]}</svg>` : icon(n);

  // ── chargement de Monaco (local, pas de CDN) ──
  let loading = null;
  function loadMonaco() {
    if (window.monaco?.editor) return Promise.resolve(window.monaco);
    const script = (src) => new Promise((res, rej) => { const s = document.createElement('script'); s.src = src; s.onload = res; s.onerror = () => rej(new Error(tr('Éditeur introuvable (ui/vendor/monaco).'))); document.head.append(s); });
    return loading ||= (async () => {
      // textes de l'éditeur dans la langue de l'interface (anglais : textes d'origine de Monaco) : ce fichier définit
      // _VSCODE_NLS_MESSAGES (script simple, pas un module AMD), à charger avant l'éditeur ; langue figée jusqu'au rechargement
      const nls = { fr: 'fr', de: 'de', es: 'es', it: 'it', pt: 'pt-br', tr: 'tr', pl: 'pl', ru: 'ru', zh: 'zh-cn', ja: 'ja' }[window.I18N?.lang || 'fr'];
      if (nls) await script(`${VS}/nls/lang/${nls}.js`).catch(() => {});
      await script(`${VS}/loader.js`);
      window.require.config({ paths: { vs: VS } });
      await new Promise((res, rej) => window.require(['vs/editor/editor.main'], res, rej));
      // son chargeur ne doit pas capter les bibliothèques ouvertes ensuite : sans cela, un document Word ne s'affiche plus
      if (window.define) window.define.amd = undefined;
      try { applyTheme(); watchTheme(); } catch (e) { console.error('Thème de l\'éditeur', e); }
      return window.monaco;
    })().catch((e) => { loading = null; throw e; });
  }

  // ── thème : construit à partir des variables CSS de l'application ──
  let probe = null, cvs = null;
  function cssColor(name, fallback = '#888888') {
    probe ||= Object.assign(document.createElement('span'), { hidden: true });
    if (!probe.isConnected) document.body.append(probe);
    probe.style.color = ''; probe.style.color = `var(${name}, ${fallback})`;
    let c = getComputedStyle(probe).color;
    cvs ||= document.createElement('canvas').getContext('2d');
    cvs.fillStyle = '#000'; cvs.fillStyle = c; c = cvs.fillStyle; // normalise en #rrggbb ou rgba()
    if (c.startsWith('#')) return c.length === 7 ? c : fallback;
    const m = c.match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/);
    if (!m) return fallback;
    const hx = (v) => Math.round(+v).toString(16).padStart(2, '0');
    return `#${hx(m[1])}${hx(m[2])}${hx(m[3])}${m[4] !== undefined && +m[4] < 1 ? hx(+m[4] * 255) : ''}`;
  }
  const alpha = (hex, a) => hex.slice(0, 7) + Math.round(a * 255).toString(16).padStart(2, '0');
  const lum = (hex) => { const n = (i) => parseInt(hex.slice(i, i + 2), 16) / 255; return 0.2126 * n(1) + 0.7152 * n(3) + 0.0722 * n(5); };
  let themeKey = '';
  function applyTheme() {
    const monaco = window.monaco; if (!monaco?.editor) return;
    const v = (n, f) => cssColor(n, f);
    const bg = v('--bg', '#ffffff').slice(0, 7), ink = v('--ink', '#1c1917').slice(0, 7), accent = v('--accent', '#0f766e').slice(0, 7);
    const panel = v('--panel', bg).slice(0, 7), side = v('--side', bg).slice(0, 7), elev = v('--elev', panel).slice(0, 7), line = v('--line', '#e5e5e5').slice(0, 7);
    const muted = v('--muted', '#777777').slice(0, 7), faint = v('--faint', '#aaaaaa').slice(0, 7);
    const ok = v('--ok', '#16a34a').slice(0, 7), danger = v('--danger', '#dc2626').slice(0, 7), warn = v('--warn', '#b45309').slice(0, 7);
    const dark = lum(bg) < 0.45;
    const t = (n, f) => v(n, f).slice(1, 7);
    const rules = [
      ['comment', t('--t-com', '#8a857f'), 'italic'], ['keyword', t('--t-kw', '#a626a4')], ['string', t('--t-str', '#2f7d32')], ['string.escape', t('--t-num', '#b45309')],
      ['number', t('--t-num', '#b45309')], ['regexp', t('--t-str', '#2f7d32')], ['type', t('--t-type', '#0f766e')], ['type.identifier', t('--t-type', '#0f766e')],
      ['tag', t('--t-tag', '#be123c')], ['metatag', t('--t-tag', '#be123c')], ['attribute.name', t('--t-attr', '#9a3412')], ['attribute.value', t('--t-str', '#2f7d32')],
      ['variable', t('--t-var', '#9a3412')], ['variable.predefined', t('--t-bi', '#0e7490')], ['constant', t('--t-lit', '#b45309')], ['annotation', t('--t-deco', '#7c3aed')],
      ['predefined', t('--t-bi', '#0e7490')], ['string.key.json', t('--t-attr', '#9a3412')], ['string.value.json', t('--t-str', '#2f7d32')], ['keyword.json', t('--t-lit', '#b45309')],
      ['delimiter', ink.slice(1)], ['identifier', ink.slice(1)],
    ].map(([token, foreground, fontStyle]) => ({ token, foreground, ...(fontStyle ? { fontStyle } : {}) }));
    const colors = {
      'editor.background': bg, 'editor.foreground': ink, 'editorCursor.foreground': accent,
      'editor.lineHighlightBackground': alpha(ink, dark ? 0.05 : 0.04), 'editor.lineHighlightBorder': '#00000000',
      'editor.selectionBackground': alpha(accent, dark ? 0.32 : 0.22), 'editor.inactiveSelectionBackground': alpha(accent, 0.12),
      'editor.selectionHighlightBackground': alpha(accent, 0.14), 'editor.wordHighlightBackground': alpha(accent, 0.12),
      'editor.findMatchBackground': alpha(warn, 0.45), 'editor.findMatchHighlightBackground': alpha(warn, 0.22),
      'editorLineNumber.foreground': faint, 'editorLineNumber.activeForeground': muted,
      'editorIndentGuide.background1': alpha(line, 0.9), 'editorIndentGuide.activeBackground1': alpha(muted, 0.6),
      'editorWhitespace.foreground': alpha(faint, 0.5), 'editorRuler.foreground': line, 'editorBracketMatch.border': alpha(accent, 0.6), 'editorBracketMatch.background': alpha(accent, 0.1),
      'editorGutter.background': bg, 'editorWidget.background': elev, 'editorWidget.border': line, 'editorWidget.foreground': ink,
      'editorSuggestWidget.background': elev, 'editorSuggestWidget.border': line, 'editorSuggestWidget.selectedBackground': alpha(accent, 0.18), 'editorSuggestWidget.highlightForeground': accent,
      'editorHoverWidget.background': elev, 'editorHoverWidget.border': line, 'input.background': panel, 'input.foreground': ink, 'input.border': line, 'inputOption.activeBorder': accent,
      'focusBorder': alpha(accent, 0.7), 'list.hoverBackground': alpha(ink, 0.06), 'list.activeSelectionBackground': alpha(accent, 0.2), 'list.activeSelectionForeground': ink,
      'list.focusBackground': alpha(accent, 0.16), 'list.highlightForeground': accent, 'menu.background': elev, 'menu.foreground': ink, 'menu.selectionBackground': alpha(accent, 0.2), 'menu.selectionForeground': ink, 'menu.separatorBackground': line, 'menu.border': line,
      'minimap.background': bg, 'minimapSlider.background': alpha(ink, 0.08), 'minimapSlider.hoverBackground': alpha(ink, 0.12),
      'scrollbarSlider.background': alpha(ink, 0.12), 'scrollbarSlider.hoverBackground': alpha(ink, 0.2), 'scrollbarSlider.activeBackground': alpha(ink, 0.28), 'scrollbar.shadow': '#00000000',
      'editorError.foreground': danger, 'editorWarning.foreground': warn, 'editorInfo.foreground': accent,
      'editorOverviewRuler.border': '#00000000', 'editorStickyScroll.background': bg, 'editorStickyScrollHover.background': alpha(ink, 0.05),
      'diffEditor.insertedTextBackground': alpha(ok, dark ? 0.22 : 0.16), 'diffEditor.removedTextBackground': alpha(danger, dark ? 0.22 : 0.14),
      'diffEditor.insertedLineBackground': alpha(ok, dark ? 0.12 : 0.08), 'diffEditor.removedLineBackground': alpha(danger, dark ? 0.12 : 0.07),
      'diffEditor.diagonalFill': alpha(line, 0.8), 'editorGroupHeader.tabsBackground': side, 'peekViewEditor.background': panel, 'peekViewResult.background': side,
    };
    const key = JSON.stringify([dark, rules, colors]);
    if (key === themeKey) return;
    themeKey = key;
    monaco.editor.defineTheme('seydam', { base: dark ? 'vs-dark' : 'vs', inherit: true, rules, colors });
    monaco.editor.setTheme('seydam');
  }
  let watching = false;
  function watchTheme() {
    if (watching) return; watching = true;
    let t = 0; const later = () => { clearTimeout(t); t = setTimeout(applyTheme, 30); };
    new MutationObserver(later).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class', 'style'] });
    new MutationObserver(later).observe(document.head, { childList: true, subtree: true, attributes: true }); // feuille de style rechargée (nouvelle palette)
    matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', later);
  }

  // ── appels au serveur (toujours avec le dossier de travail : confinement côté serveur) ──
  const call = (route, body = {}) => api(`/api/ide/${route}`, { json: { path: I.root, ...body } });

  // ── état ──
  const I = {
    root: null, ctx: null, opts: {}, host: null, el: null, editor: null, diff: null, propDiff: null,
    files: [], view: 'files', tabs: [], active: null, expanded: new Set(), git: null, sel: null,
    search: { query: '', replace: '', regex: false, case: false, word: false, include: '', exclude: '', res: null, showRep: false },
    panel: { open: false, tab: 'output', lines: [] }, wide: false, poll: 0, sessions: {},
  };
  const uriFor = (root, rel) => window.monaco.Uri.from({ scheme: 'file', path: `/seydam-ide/${hash(root)}/${rel}` });
  function hash(s) { let h = 5381; for (const c of String(s)) h = ((h << 5) + h + c.charCodeAt(0)) >>> 0; return h.toString(36); }
  const tabOf = (p) => I.tabs.find((t) => t.path === p);
  const activeTab = () => tabOf(I.active);
  const isDirty = (t) => !!t?.model && !t.diff && t.model.getAlternativeVersionId() !== t.saved;
  const base = (p) => p.split('/').pop();
  const extCls = (p) => { const e = (p.split('.').pop() || '').toLowerCase(); return /^(js|mjs|cjs|jsx)$/.test(e) ? 'js' : /^(ts|tsx)$/.test(e) ? 'ts' : /^(py|pyw)$/.test(e) ? 'py' : /^(html?|vue|svelte)$/.test(e) ? 'html' : /^(css|scss|less)$/.test(e) ? 'css' : /^(json|ya?ml|toml|ini)$/.test(e) ? 'json' : /^(md|txt|rst)$/.test(e) ? 'md' : /^(sh|ps1|bat|cmd)$/.test(e) ? 'sh' : ''; };

  // ── montage ──
  const vuesHTML = () => `
          <button type="button" data-view="files" title="${tr('Explorateur')} (${rac('Maj', 'E')})">${ic('files')}</button>
          <button type="button" data-view="search" title="${tr('Rechercher dans les fichiers')} (${rac('Maj', 'F')})">${ic('search')}</button>
          <button type="button" data-view="git" title="${tr('Contrôle de code source, Git')} (${rac('Maj', 'G')})">${ic('git')}<em class="ide-badge" hidden></em></button>
          <button type="button" data-view="run" title="${tr('Exécuter')}">${ic('play')}</button>
          <button type="button" data-view="projet" title="${tr('Projet : consignes et actions automatiques')}">${icon('sliders')}</button>
          <span class="spacer"></span>
          <button type="button" data-act="panel" title="${tr('Panneau du bas : sortie, problèmes')}">${ic('panel')}</button>`;
  const sansSelection = () => { const s = I.editor?.getSelection(); return !s || s.isEmpty(); };
  const titreLarge = () => (I.wide ? tr("Réduire l'éditeur") : tr("Agrandir l'éditeur"));
  const outilsHTML = () => `
              <button type="button" class="ide-tbtn" data-act="ask" title="${tr('Demander à Seydam à propos de la sélection')}" ${sansSelection() ? 'disabled' : ''}>${icon('sparkles')}<span>${tr('Demander à Seydam')}</span></button>
              <button type="button" class="ide-tbtn" data-act="openin" title="${tr('Ouvrir dans un éditeur installé')}" aria-haspopup="menu">${ic('external')}<span>${tr('Ouvrir dans…')}</span></button>
              ${I.opts.onWide ? `<button type="button" class="ide-tbtn icon" data-act="wide" title="${titreLarge()}">${ic(I.wide ? 'shrink' : 'expand')}</button>` : ''}
              ${I.ctx === 'atelier' ? `<button type="button" class="ide-tbtn icon" data-act="close" title="${tr('Fermer la vue Code')}">${icon('x')}</button>` : ''}`;
  async function mount(host, { root, ctx = 'atelier', onWide = null, title = '' } = {}) {
    if (!host || !root) return;
    if (I.el && I.host !== host) unmount();
    if (I.root && I.root !== root) saveSession();
    const fresh = I.root !== root || !I.el;
    I.host = host; I.ctx = ctx; I.opts = { onWide, title };
    if (I.root !== root) { I.root = root; restoreSession(); }
    if (!I.el || !I.el.isConnected) {
      // data-i18n-skip : tout est écrit avec tr(), et le code ou les noms de fichiers ne doivent jamais être traduits
      host.innerHTML = `<div class="ide" id="ide" tabindex="-1" data-i18n-skip>
        <nav class="ide-act" aria-label="${tr("Vues de l'éditeur")}">${vuesHTML()}</nav>
        <aside class="ide-side" id="ideSide"></aside>
        <section class="ide-main">
          <div class="ide-head"><div class="ide-tabs" id="ideTabs" role="tablist"></div>
            <div class="ide-tools">${outilsHTML()}</div></div>
          <div class="ide-crumbs" id="ideCrumbs"></div>
          <div class="ide-stage">
            <div class="ide-editor" id="ideEditor"></div><div class="ide-diff" id="ideDiff" hidden></div>
            <div class="ide-empty" id="ideEmpty"></div>
            <div class="ide-loading" id="ideLoading">${tr("Chargement de l'éditeur…")}</div>
          </div>
          <div class="ide-panel" id="idePanel" hidden></div>
        </section>
        <footer class="ide-status" id="ideStatus"></footer>
        <div class="ide-pop" id="idePop" hidden role="menu"></div>
      </div>`;
      I.el = q('#ide', host);
      bindDom();
    }
    renderAll();
    try { await loadMonaco(); } catch (e) { const c = I.el && q('#ideLoading', I.el); if (c) { c.textContent = e.message; c.dataset.erreur = '1'; } return; }
    q('#ideLoading', I.el)?.remove();
    createEditors();
    if (fresh) { await loadTree(); refreshGit(); } else { renderSide(); }
    const t = activeTab(); if (t) showTab(t.path); else renderEmpty();
  }
  function unmount() {
    saveSession();
    stopPoll();
    try { I.editor?.dispose(); I.diff?.dispose(); I.propDiff?.dispose(); } catch {}
    I.editor = I.diff = I.propDiff = I.actions = I.propTextes = null;
    I.el?.remove(); I.el = null; I.host = null;
  }
  function saveSession() {
    if (!I.root) return;
    const t = activeTab(); if (t && I.editor && !t.diff) t.view = I.editor.saveViewState();
    I.sessions[I.root] = { tabs: I.tabs, active: I.active, expanded: I.expanded, view: I.view, files: I.files, git: I.git };
  }
  function restoreSession() {
    const s = I.sessions[I.root];
    Object.assign(I, s ? { tabs: s.tabs, active: s.active, expanded: s.expanded, view: s.view, files: s.files, git: s.git } : { tabs: [], active: null, expanded: new Set(), view: 'files', files: [], git: null });
    I.search.res = null;
  }

  function createEditors() {
    const monaco = window.monaco;
    if (I.editor) return;
    const common = { automaticLayout: true, fontFamily: getComputedStyle(document.documentElement).getPropertyValue('--mono').trim() || 'Consolas, monospace', fontSize: 13.5, lineHeight: 21,
      fontLigatures: true, smoothScrolling: true, scrollBeyondLastLine: false, renderLineHighlight: 'all', padding: { top: 8 } };
    I.editor = monaco.editor.create(q('#ideEditor', I.el), { ...common, model: null, minimap: { enabled: true, renderCharacters: false, maxColumn: 100 },
      cursorBlinking: 'smooth', cursorSmoothCaretAnimation: 'on', bracketPairColorization: { enabled: true }, guides: { bracketPairs: 'active', indentation: true },
      stickyScroll: { enabled: true }, mouseWheelZoom: true, tabSize: 4, detectIndentation: true, wordWrap: 'off', 'semanticHighlighting.enabled': true });
    I.diff = monaco.editor.createDiffEditor(q('#ideDiff', I.el), { ...common, readOnly: true, originalEditable: false, renderSideBySide: true, useInlineViewWhenSpaceIsLimited: true, minimap: { enabled: false } });
    const E = I.editor;
    E.onDidChangeCursorPosition(() => renderStatus());
    E.onDidChangeCursorSelection(() => { const s = E.getSelection(); const b = q('[data-act="ask"]', I.el); if (b) b.disabled = !s || s.isEmpty(); renderCrumbs(); });
    E.onDidChangeModelContent(() => { const t = activeTab(); if (t) { renderTabs(); renderStatus(); } });
    E.onDidChangeModel(() => renderStatus());
    menuEditeur();
    monaco.editor.onDidChangeMarkers(() => { renderStatus(); if (I.panel.open && I.panel.tab === 'problems') renderPanel(); });
  }

  // actions « Demander à Seydam » dans le menu contextuel de l'éditeur (déclarées à nouveau quand la langue change)
  function menuEditeur() {
    const E = I.editor;
    (I.actions || []).forEach((a) => a.dispose());
    const A = [['explain', tr('Seydam : expliquer la sélection')], ['fix', tr('Seydam : corriger la sélection')], ['refactor', tr('Seydam : refactoriser la sélection')]];
    I.actions = A.map(([k, label], i) => E.addAction({ id: `seydam.${k}`, label, contextMenuGroupId: '0_seydam', contextMenuOrder: i + 1,
      precondition: 'editorHasSelection', run: () => ask(k) }));
    I.actions.push(E.addAction({ id: 'seydam.openin', label: tr('Ouvrir ce fichier dans un éditeur installé…'), contextMenuGroupId: '9_cutcopypaste', contextMenuOrder: 99, run: () => openInMenu(q('[data-act="openin"]', I.el)) }));
  }

  // ── explorateur ──
  async function loadTree() {
    try { I.files = (await call('tree')).files; } catch (e) { I.files = []; toast(e.message, { error: true }); }
    if (I.view === 'files') renderSide();
  }
  function treeNodes() {
    const kids = new Map([['', []]]);
    for (const f of I.files) {
      const parent = f.path.includes('/') ? f.path.slice(0, f.path.lastIndexOf('/')) : '';
      if (!kids.has(parent)) kids.set(parent, []);
      kids.get(parent).push(f);
      if (f.dir && !kids.has(f.path)) kids.set(f.path, []);
    }
    for (const arr of kids.values()) arr.sort((a, b) => (b.dir - a.dir) || a.path.localeCompare(b.path, 'fr', { sensitivity: 'base' }));
    return kids;
  }
  function gitCode(p) { const f = I.git?.files?.find((x) => x.path === p); return f ? f.code : ''; }
  function treeHTML() {
    const kids = treeNodes(), out = [];
    const dirty = new Set(I.tabs.filter(isDirty).map((t) => t.path));
    const changedDirs = new Set(); for (const f of I.git?.files || []) { const parts = f.path.split('/'); for (let i = 1; i < parts.length; i++) changedDirs.add(parts.slice(0, i).join('/')); }
    const walk = (dir, depth) => {
      for (const f of kids.get(dir) || []) {
        const open = I.expanded.has(f.path), g = f.dir ? (changedDirs.has(f.path) ? '•' : '') : gitCode(f.path);
        out.push(`<div class="ide-row ${f.dir ? 'dir' : 'file ext-' + extCls(f.path)} ${I.active === f.path ? 'on' : ''} ${g ? 'g-' + (g === '•' ? 'dot' : g === '?' ? 'u' : g) : ''}" role="treeitem" tabindex="-1"
          data-path="${esc(f.path)}" data-dir="${f.dir ? 1 : ''}" style="--d:${depth}" ${f.dir ? `aria-expanded="${open}"` : ''} title="${esc(f.path)}">
          ${f.dir ? `<span class="tw ${open ? 'open' : ''}">${icon('chevron')}</span>${icon('folder')}` : `<span class="tw"></span><span class="fi"></span>`}
          <span class="nm">${esc(base(f.path))}</span>${dirty.has(f.path) ? `<i class="dot" title="${tr('Modifié, non enregistré')}"></i>` : ''}${g ? `<b class="gs">${g === '?' ? 'U' : esc(g)}</b>` : ''}</div>`);
        if (f.dir && open) walk(f.path, depth + 1);
      }
    };
    walk('', 0);
    return out.join('') || `<p class="ide-note">${tr('Dossier vide. Crée un premier fichier avec le bouton ＋ ci-dessus.')}</p>`;
  }
  function renderFiles(S) {
    const name = I.root.split(/[\\/]/).filter(Boolean).pop();
    S.innerHTML = `<div class="ide-sh"><span>${tr('Explorateur')}</span><span class="spacer"></span>
        <button type="button" class="ide-ib" data-act="newfile" title="${tr('Nouveau fichier')}">${ic('newfile')}</button>
        <button type="button" class="ide-ib" data-act="newdir" title="${tr('Nouveau dossier')}">${ic('newdir')}</button>
        <button type="button" class="ide-ib" data-act="refresh" title="${tr('Actualiser')}">${icon('refresh')}</button>
        <button type="button" class="ide-ib" data-act="collapse" title="${tr('Tout replier')}">${ic('collapse')}</button></div>
      <div class="ide-proj" title="${esc(I.root)}">${icon('folder')}<b>${esc(name)}</b></div>
      <div class="ide-ask" id="ideAsk" hidden></div>
      <div class="ide-tree" role="tree">${treeHTML()}</div>`;
  }
  // petite saisie en ligne (nouveau fichier, renommer)
  function askName(label, value = '') {
    return new Promise((res) => {
      const box = q('#ideAsk', I.el);
      if (!box) { res(prompt(label, value)); return; }
      box.hidden = false;
      box.innerHTML = `<label>${esc(label)}</label><input type="text" spellcheck="false" value="${esc(value)}"><small>${tr('Entrée pour valider · Échap pour annuler')}</small>`;
      const inp = q('input', box); inp.focus();
      const dot = value.lastIndexOf('.'); inp.setSelectionRange(value.lastIndexOf('/') + 1, dot > value.lastIndexOf('/') + 1 ? dot : value.length);
      const done = (v) => { box.hidden = true; box.innerHTML = ''; res(v); };
      inp.onkeydown = (e) => { e.stopPropagation(); if (e.key === 'Enter') done(inp.value.trim() || null); if (e.key === 'Escape') done(null); };
      inp.onblur = () => setTimeout(() => box.isConnected && !box.hidden && done(null), 150);
    });
  }
  const parentOf = (p) => (p && p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '');
  function targetDir() { // dossier où créer : celui sélectionné, ou le dossier du fichier actif
    const s = I.sel; if (s) { const f = I.files.find((x) => x.path === s); if (f?.dir) return s; return parentOf(s); }
    return '';
  }
  async function newEntry(dir) {
    const d = targetDir();
    const name = await askName(dir ? tr('Nom du nouveau dossier') : tr('Nom du nouveau fichier'), d ? d + '/' : '');
    if (!name) return;
    try {
      const r = await call('create', { file: name, dir });
      for (let p = parentOf(r.file); p; p = parentOf(p)) I.expanded.add(p);
      await loadTree(); refreshGit();
      if (!dir) openFile(r.file);
    } catch (e) { toast(e.message, { error: true }); }
  }
  async function renameEntry(p) {
    const to = await askName(tr('Renommer « {nom} »', { nom: base(p) }), p);
    if (!to || to === p) return;
    if (I.tabs.some((t) => (t.path === p || t.path.startsWith(p + '/')) && isDirty(t))) return toast(tr("Enregistre d'abord les fichiers modifiés de cet élément."), { error: true });
    try {
      const r = await call('rename', { from: p, to });
      for (const t of I.tabs.filter((x) => x.path === p || x.path.startsWith(p + '/'))) closeTab(t.path, true);
      await loadTree(); refreshGit(); toast(tr('Renommé en {nom}', { nom: r.to }));
      if (I.files.find((x) => x.path === r.to && !x.dir)) openFile(r.to);
    } catch (e) { toast(e.message, { error: true }); }
  }
  async function deleteEntry(p) {
    const f = I.files.find((x) => x.path === p);
    const question = f?.dir ? tr('Mettre « {nom} » et tout son contenu à la corbeille de Seydam ?', { nom: p }) : tr('Mettre « {nom} » à la corbeille de Seydam ?', { nom: p });
    if (!confirm(`${question}\n${tr('Tu pourras le récupérer (annulation des modifications).')}`)) return;
    try {
      await call('delete', { file: p });
      for (const t of I.tabs.filter((x) => x.path === p || x.path.startsWith(p + '/'))) closeTab(t.path, true);
      await loadTree(); refreshGit(); toast(tr('« {nom} » placé dans la corbeille de Seydam.', { nom: base(p) }));
    } catch (e) { toast(e.message, { error: true }); }
  }

  // ── onglets et fichiers ──
  async function openFile(path, { line = 0, col = 0, len = 0, preview = false } = {}) {
    if (!window.monaco) await loadMonaco();
    let t = tabOf(path);
    if (!t) {
      let r;
      try { r = await call('read', { file: path }); } catch (e) { toast(e.message, { error: true }); return; }
      t = { path: r.file, saved: 0, enc: r.encoding || 'UTF-8', eol: r.eol || 'LF', binary: !!r.binary, size: r.size };
      if (!r.binary) {
        const uri = uriFor(I.root, r.file);
        let m = window.monaco.editor.getModel(uri);
        if (m) m.setValue(r.content); else m = window.monaco.editor.createModel(r.content, undefined, uri);
        t.model = m; t.saved = m.getAlternativeVersionId();
      }
      const i = I.tabs.findIndex((x) => x.path === I.active);
      I.tabs.splice(i < 0 ? I.tabs.length : i + 1, 0, t);
    }
    for (let p = parentOf(t.path); p; p = parentOf(p)) I.expanded.add(p);
    I.sel = t.path;
    showTab(t.path); degager();
    if (line && I.editor && t.model) {
      const range = new window.monaco.Range(line, col || 1, line, (col || 1) + (len || 0));
      I.editor.setSelection(range); I.editor.revealRangeInCenter(range); if (!preview) I.editor.focus();
    }
  }
  async function openDiff(path) {
    let r;
    try { r = await call('git/diff', { file: path }); } catch (e) { toast(e.message, { error: true }); return; }
    const key = `diff:${path}`;
    let t = tabOf(key);
    const monaco = window.monaco;
    const lang = monaco.editor.createModel('', undefined, monaco.Uri.from({ scheme: 'inmemory', path: `/x/${hash(Math.random())}/${base(path)}` }));
    const languageId = lang.getLanguageId(); lang.dispose();
    if (t) { t.orig.setValue(r.original); t.mod.setValue(r.modified); }
    else {
      t = { path: key, file: path, diff: true, orig: monaco.editor.createModel(r.original, languageId), mod: monaco.editor.createModel(r.modified, languageId) };
      I.tabs.push(t);
    }
    showTab(key); degager();
  }
  /** éditeur étroit : le panneau latéral couvre le code, on le referme pour montrer le fichier ouvert */
  function degager() { if (I.el && I.el.clientWidth <= 560) { I.el.classList.add('side-off'); renderAct(); } }
  function showTab(path) {
    const prev = activeTab();
    if (prev && I.editor && !prev.diff && prev.path !== path && I.editor.getModel() === prev.model) prev.view = I.editor.saveViewState();
    I.active = path;
    const t = activeTab();
    renderTabs(); renderCrumbs(); if (I.view === 'files') renderSide();
    if (!I.el || !I.editor) return;
    const ed = q('#ideEditor', I.el), df = q('#ideDiff', I.el), em = q('#ideEmpty', I.el);
    if (!t) { ed.hidden = true; df.hidden = true; I.editor.setModel(null); renderEmpty(); renderStatus(); return; }
    em.hidden = true;
    if (t.diff) {
      ed.hidden = true; df.hidden = false;
      I.diff.setModel({ original: t.orig, modified: t.mod });
    } else if (t.binary) {
      ed.hidden = true; df.hidden = true; em.hidden = false;
      renderBinaire(t);
    } else {
      df.hidden = true; ed.hidden = false;
      I.editor.setModel(t.model);
      if (t.view) I.editor.restoreViewState(t.view);
      I.editor.focus();
    }
    renderStatus();
  }
  function renderBinaire(t) {
    q('#ideEmpty', I.el).innerHTML = `<div class="ide-hero">${icon('file')}<h3>${esc(base(t.path))}</h3><p>${tr("Fichier binaire ({taille}) : il ne s'affiche pas dans l'éditeur de texte.", { taille: fmtSize(t.size || 0) })}</p>
      <button type="button" class="btn sm" data-act="openin">${ic('external')} ${tr('Ouvrir dans…')}</button></div>`;
  }
  function closeTab(path, force = false) {
    const t = tabOf(path); if (!t) return;
    if (!force && isDirty(t) && !confirm(tr('« {nom} » a des modifications non enregistrées. Fermer sans enregistrer ?', { nom: base(t.path) }))) return;
    const i = I.tabs.indexOf(t);
    I.tabs.splice(i, 1);
    if (t.diff) { t.orig.dispose(); t.mod.dispose(); }
    else if (t.model) { if (I.editor?.getModel() === t.model) I.editor.setModel(null); t.model.dispose(); }
    if (I.active === path) showTab(I.tabs[Math.min(i, I.tabs.length - 1)]?.path || null);
    else renderTabs();
    if (I.view === 'files') renderSide();
  }
  async function save(t = activeTab()) {
    if (!t || t.diff || t.binary || !t.model) return;
    const v = t.model.getAlternativeVersionId();
    try {
      await call('write', { file: t.path, content: t.model.getValue() });
      t.saved = v; t.enc = 'UTF-8';
      renderTabs(); renderStatus(); if (I.view === 'files') renderSide();
      refreshGit();
      toast(tr('Enregistré : {nom}', { nom: base(t.path) }), { ms: 1600 });
    } catch (e) { toast(e.message, { error: true }); }
  }
  async function saveAll() { for (const t of I.tabs.filter(isDirty)) await save(t); }
  // fichier modifié ailleurs (Seydam, remplacement global…) : recharge s'il n'a pas de modification locale
  async function reloadClean(paths = null) {
    for (const t of I.tabs) {
      if (t.diff) { if (!paths || paths.includes(t.file)) { try { const r = await call('git/diff', { file: t.file }); t.orig.setValue(r.original); t.mod.setValue(r.modified); } catch {} } continue; }
      if (!t.model || (paths && !paths.includes(t.path))) continue;
      if (isDirty(t)) continue;
      try {
        const r = await call('read', { file: t.path });
        if (r.binary || r.content === t.model.getValue()) continue;
        const view = I.editor?.getModel() === t.model ? I.editor.saveViewState() : null;
        t.model.pushEditOperations([], [{ range: t.model.getFullModelRange(), text: r.content }], () => null);
        t.saved = t.model.getAlternativeVersionId(); t.enc = r.encoding; t.eol = r.eol;
        if (view) I.editor.restoreViewState(view);
      } catch { /* supprimé ou déplacé : l'onglet reste ouvert avec son contenu */ }
    }
    renderTabs(); renderStatus();
  }

  // ── rendu ──
  function renderAll() { renderAct(); renderSide(); renderTabs(); renderCrumbs(); renderStatus(); renderPanel(); }
  function renderAct() {
    if (!I.el) return;
    for (const b of qa('.ide-act [data-view]', I.el)) b.classList.toggle('on', b.dataset.view === I.view && !I.el.classList.contains('side-off'));
    const n = I.git?.files?.length || 0, bd = q('.ide-badge', I.el); if (bd) { bd.hidden = !n; bd.textContent = n > 99 ? '99+' : n; }
    q('[data-act="panel"]', I.el)?.classList.toggle('on', I.panel.open);
  }
  function renderSide() {
    const S = I.el && q('#ideSide', I.el); if (!S) return;
    S.onclick = S.onchange = null;
    if (I.view === 'files') renderFiles(S);
    else if (I.view === 'search') renderSearch(S);
    else if (I.view === 'git') renderGit(S);
    else if (I.view === 'run') renderRun(S);
    else if (I.view === 'projet') renderProjet(S);
    renderAct();
  }
  function renderTabs() {
    const T = I.el && q('#ideTabs', I.el); if (!T) return;
    T.innerHTML = I.tabs.map((t) => {
      const d = isDirty(t), name = t.diff ? tr('{nom} (comparaison)', { nom: base(t.file) }) : base(t.path);
      return `<div class="ide-tab ${t.path === I.active ? 'on' : ''} ${d ? 'dirty' : ''} ${t.diff ? 'is-diff' : 'ext-' + extCls(t.path)}" role="tab" aria-selected="${t.path === I.active}" data-tab="${esc(t.path)}" title="${esc(t.diff ? t.file : t.path)}${d ? ` · ${tr('modifié')}` : ''}">
        ${t.diff ? ic('git') : '<span class="fi"></span>'}<span class="nm">${esc(name)}</span>
        <button type="button" class="x" data-close="${esc(t.path)}" title="${d ? tr('Modifié, non enregistré · Fermer') : tr('Fermer')}" aria-label="${tr('Fermer {nom}', { nom: esc(name) })}">${d ? '<i class="dot"></i>' : ''}${icon('x')}</button></div>`;
    }).join('');
    q('.ide-tab.on', T)?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  function renderCrumbs() {
    const C = I.el && q('#ideCrumbs', I.el); if (!C) return;
    const t = activeTab();
    if (!t) { C.innerHTML = ''; C.hidden = true; return; }
    C.hidden = false;
    const parts = (t.diff ? t.file : t.path).split('/');
    let sym = '';
    if (t.model && I.editor && !t.diff) {
      // portée simple : dernière ligne de déclaration au-dessus du curseur (fonction, classe, méthode)
      const pos = I.editor.getPosition();
      if (pos) for (let l = pos.lineNumber; l >= Math.max(1, pos.lineNumber - 400); l--) {
        const m = t.model.getLineContent(l).match(/^\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|fn|func|interface|struct|impl)\s+([A-Za-z_$][\w$]*)/);
        if (m) { sym = m[1]; break; }
      }
    }
    C.innerHTML = parts.map((p, i) => `<button type="button" data-crumb="${esc(parts.slice(0, i + 1).join('/'))}" class="${i === parts.length - 1 ? 'last' : ''}">${esc(p)}</button>`).join(`<span class="sep">${icon('chevron')}</span>`)
      + (sym ? `<span class="sep">${icon('chevron')}</span><span class="sym">${esc(sym)}</span>` : '') + (t.diff ? `<span class="tag">${tr('HEAD ↔ copie de travail')}</span>` : '');
  }
  const kbd = (...k) => k.map((x) => `<kbd>${x}</kbd>`).join('');
  function renderEmpty() {
    const em = I.el && q('#ideEmpty', I.el); if (!em) return;
    em.hidden = false;
    em.innerHTML = `<div class="ide-hero"><div class="logo">${icon('code')}</div><h3>${esc(I.opts.title || I.root.split(/[\\/]/).filter(Boolean).pop())}</h3>
      <dl class="ide-keys"><dt>${tr('Ouvrir un fichier')}</dt><dd>${kbd(mod(), 'P')}</dd><dt>${tr('Rechercher dans les fichiers')}</dt><dd>${kbd(mod(), tr('Maj'), 'F')}</dd>
      <dt>${tr('Enregistrer')}</dt><dd>${kbd(mod(), 'S')}</dd><dt>${tr('Palette de commandes')}</dt><dd>${kbd('F1')}</dd><dt>${tr('Terminal')}</dt><dd>${kbd(mod(), '`')}</dd></dl>
      <p>${tr('Sélectionne du code puis clic droit : {actions}.', { actions: `<b>${tr('Seydam : expliquer, corriger, refactoriser')}</b>` })}</p></div>`;
  }
  function renderStatus() {
    const B = I.el && q('#ideStatus', I.el); if (!B) return;
    const t = activeTab(), g = I.git;
    const markers = window.monaco ? window.monaco.editor.getModelMarkers({}).filter((m) => I.tabs.some((x) => x.model?.uri.toString() === m.resource.toString())) : [];
    const errs = markers.filter((m) => m.severity === 8).length, warns = markers.filter((m) => m.severity === 4).length;
    let right = '';
    if (t && t.model && !t.diff && I.editor?.getModel() === t.model) {
      const p = I.editor.getPosition() || { lineNumber: 1, column: 1 }, s = I.editor.getSelection();
      const selN = s && !s.isEmpty() ? t.model.getValueInRange(s).length : 0;
      const o = t.model.getOptions(), langId = t.model.getLanguageId();
      const lang = window.monaco.languages.getLanguages().find((l) => l.id === langId)?.aliases?.[0] || langId;
      right = `<button type="button" data-act="goto" title="${tr('Aller à la ligne')} (${rac('G')})">${tr('Ln {l}, Col {c}', { l: String(p.lineNumber), c: String(p.column) })}${selN ? ` ${tr('(sélection : {n})', { n: selN })}` : ''}</button>
        <button type="button" data-act="indent" title="${tr('Indentation')}">${o.insertSpaces ? tr('Espaces : {n}', { n: o.tabSize }) : tr('Tabulations : {n}', { n: o.tabSize })}</button>
        <span data-enc title="${tr('Encodage du fichier (enregistré en UTF-8)')}">${esc(t.enc || 'UTF-8')}</span>
        <button type="button" data-act="eol" title="${tr('Fin de ligne : cliquer pour basculer')}">${t.model.getEOL() === '\r\n' ? 'CRLF' : 'LF'}</button>
        <span class="lang" title="${tr('Langage')}">${esc(lang)}</span>`;
    } else if (t?.diff) right = `<span>${tr('Comparaison en lecture seule')}</span>`;
    B.innerHTML = `<div class="l">${g?.repo ? `<button type="button" data-view="git" title="${tr('Branche Git')}">${ic('branch')} ${esc(g.branch)}${g.files.length ? ` · ${tr('{n} modif.', { n: g.files.length })}` : ''}</button>` : g && g.available === false ? `<span title="${tr("Git n'est pas installé.")}">${tr('Git absent')}</span>` : ''}
      <button type="button" data-act="problems" title="${tr('Problèmes détectés dans les fichiers ouverts')}">${icon('x')} ${errs} ${ic('warn')} ${warns}</button>
      ${I.run?.running ? `<button type="button" data-act="output" class="live" title="${tr('Programme en cours')}">${ic('play')} ${tr('En cours')}</button>` : ''}</div><div class="r">${right}</div>`;
  }

  // ── recherche dans les fichiers ──
  function renderSearch(S) {
    const s = I.search;
    S.innerHTML = `<div class="ide-sh"><span>${tr('Rechercher')}</span><span class="spacer"></span>
        <button type="button" class="ide-ib" data-act="search-refresh" title="${tr('Relancer la recherche')}">${icon('refresh')}</button></div>
      <div class="ide-sform">
        <div class="row"><button type="button" class="ide-ib tog ${s.showRep ? 'on' : ''}" data-act="toggle-rep" title="${tr('Afficher le remplacement')}">${icon('chevron')}</button>
          <div class="fld"><input id="ideQ" type="text" spellcheck="false" placeholder="${tr('Rechercher')}" value="${esc(s.query)}">
            <button type="button" class="opt ${s.case ? 'on' : ''}" data-opt="case" title="${tr('Respecter la casse')}">${ic('case')}</button>
            <button type="button" class="opt ${s.word ? 'on' : ''}" data-opt="word" title="${tr('Mot entier')}">${ic('word')}</button>
            <button type="button" class="opt ${s.regex ? 'on' : ''}" data-opt="regex" title="${tr('Expression régulière')}">${ic('regex')}</button></div></div>
        ${s.showRep ? `<div class="row"><span class="ide-ib ghost"></span><div class="fld"><input id="ideR" type="text" spellcheck="false" placeholder="${tr('Remplacer')}" value="${esc(s.replace)}">
          <button type="button" class="opt" data-act="replace-all" title="${tr('Tout remplacer (sauvegardes conservées)')}" ${s.res?.total ? '' : 'disabled'}>${ic('replace')}</button></div></div>` : ''}
        <div class="row sub"><input id="ideInc" type="text" spellcheck="false" placeholder="${tr('Fichiers à inclure (ex. *.py, src/)')}" value="${esc(s.include)}"></div>
        <div class="row sub"><input id="ideExc" type="text" spellcheck="false" placeholder="${tr('Fichiers à exclure (ex. tests/, *.min.js)')}" value="${esc(s.exclude)}"></div>
      </div>
      <div class="ide-sres" id="ideSres">${searchResHTML()}</div>`;
  }
  function searchResHTML() {
    const r = I.search.res;
    if (!r) return `<p class="ide-note">${I.search.query ? tr('Recherche…') : tr('Tape un texte : la recherche porte sur tout le dossier (hors .git, node_modules, fichiers binaires).')}</p>`;
    if (r.error) return `<p class="ide-note bad">${esc(r.error)}</p>`;
    if (!r.total) return `<p class="ide-note">${tr('Aucun résultat.')}</p>`;
    const s = I.search;
    return `<p class="ide-note">${tr('Résultats : {n} · Fichiers : {f}', { n: I18N.number(r.total) + (r.truncated ? '+' : ''), f: r.files.length })}</p>` + r.files.map((f) => `
      <div class="ide-sfile"><div class="hd" data-path="${esc(f.file)}" data-line="${f.matches[0].line}"><span class="fi ext-${extCls(f.file)}"></span><b>${esc(base(f.file))}</b><small>${esc(parentOf(f.file))}</small><em>${f.matches.length}</em>
        ${s.showRep ? `<button type="button" class="ide-ib" data-replace-file="${esc(f.file)}" title="${tr('Remplacer dans ce fichier')}">${ic('replace')}</button>` : ''}</div>
        ${f.matches.slice(0, 200).map((m) => {
          const a = Math.max(0, m.col - 1 - 30), pre = m.text.slice(a, m.col - 1), hit = m.text.slice(m.col - 1, m.col - 1 + m.len), post = m.text.slice(m.col - 1 + m.len, m.col - 1 + m.len + 80);
          return `<div class="hit" data-path="${esc(f.file)}" data-line="${m.line}" data-col="${m.col}" data-len="${m.len}" title="${tr('Ligne {n}', { n: String(m.line) })}">${a ? '…' : ''}${esc(pre.trimStart())}<mark class="${s.showRep && s.replace !== undefined ? 'rep' : ''}">${esc(hit)}</mark>${s.showRep && s.replace ? `<ins>${esc(s.replace)}</ins>` : ''}${esc(post)}</div>`;
        }).join('')}</div>`).join('');
  }
  let searchT = 0, searchSeq = 0;
  function runSearch(now = false) {
    clearTimeout(searchT);
    const go = async () => {
      const s = I.search, seq = ++searchSeq;
      if (!s.query) { s.res = null; paintRes(); return; }
      try { const r = await call('search', { query: s.query, regex: s.regex, case: s.case, word: s.word, include: s.include, exclude: s.exclude }); if (seq === searchSeq) s.res = r; }
      catch (e) { if (seq === searchSeq) s.res = { error: e.message }; }
      paintRes();
    };
    if (now) go(); else searchT = setTimeout(go, 280);
  }
  function paintRes() {
    const box = I.el && q('#ideSres', I.el); if (box) box.innerHTML = searchResHTML();
    const b = I.el && q('[data-act="replace-all"]', I.el); if (b) b.disabled = !I.search.res?.total;
  }
  async function replaceIn(files = null) {
    const s = I.search, r = s.res; if (!r?.total) return;
    const n = files ? r.files.filter((f) => files.includes(f.file)).reduce((a, f) => a + f.matches.length, 0) : r.total;
    const nf = files ? files.length : r.files.length;
    if (!confirm(`${tr('Remplacer « {a} » par « {b} » ?', { a: s.query, b: s.replace })}\n${tr('Occurrences : {n} · Fichiers : {f}', { n, f: nf })}\n${tr('Chaque fichier est sauvegardé avant modification.')}`)) return;
    const dirty = I.tabs.filter((t) => isDirty(t) && (files || r.files.map((f) => f.file)).includes(t.path));
    if (dirty.length && !confirm(tr("{noms} : modifications non enregistrées. Les enregistrer d'abord ?", { noms: dirty.map((t) => base(t.path)).join(', ') }))) return;
    for (const t of dirty) await save(t);
    try {
      const out = await call('replace', { query: s.query, replace: s.replace, regex: s.regex, case: s.case, word: s.word, include: s.include, exclude: s.exclude, files });
      toast(tr('Remplacements : {n} · Fichiers : {f}', { n: out.count, f: out.files.length }));
      await reloadClean(out.files); refreshGit(); runSearch(true);
    } catch (e) { toast(e.message, { error: true }); }
  }

  // ── Git ──
  async function refreshGit() {
    if (!I.root) return;
    try { I.git = await call('depot'); } catch { I.git = null; }
    renderAct(); renderStatus();
    if (I.view === 'git' || I.view === 'files') renderSide();
  }
  const outilsVue = { I, call, ic, base, parentOf, extCls, isDirty, saveAll, openFile, loadTree, renderSide, renderStatus, refreshGit, reloadClean };
  const renderGit = (S) => window.GitVue.rendre(S, outilsVue);
  const renderProjet = (S) => window.GitVue.rendreProjet(S, outilsVue);

  // ── exécution ──
  function renderRun(S) {
    const studio = I.ctx === 'studio' && window.Studio?.cur;
    const cmd = I.runCmd ?? (studio ? window.Studio.cur.meta?.stack?.run || '' : '');
    const sugg = I.scripts || [];
    S.innerHTML = `<div class="ide-sh"><span>${tr('Exécuter')}</span></div>
      <div class="ide-pad"><label class="ide-lbl" for="ideCmd">${tr('Commande')}</label>
        <input id="ideCmd" type="text" spellcheck="false" value="${esc(cmd)}" placeholder="${tr('ex. python main.py, npm run dev')}">
        <div class="ide-runbtns">${studio ? (I.run?.running ? `<button type="button" class="btn sm" data-act="run-stop">${icon('stop')} ${tr('Arrêter')}</button>` : `<button type="button" class="btn primary sm" data-act="run">${ic('play')} ${tr('Lancer')}</button>`)
          : `<button type="button" class="btn primary sm" data-act="run-ask" title="${tr('Seydam lance la commande dans le dossier (avec ton accord selon les autorisations)')}">${icon('sparkles')} ${tr('Faire lancer par Seydam')}</button>`}
          <button type="button" class="btn sm" data-act="run-term" title="${tr('Copie la commande et ouvre le terminal')}">${icon('terminal')} ${tr('Terminal')}</button></div>
        <p class="ide-note">${studio ? tr("La sortie s'affiche dans le panneau du bas. En cas d'erreur, Seydam peut la corriger.") : tr("Dans l'Atelier, les commandes passent par Seydam (avec ton accord) ou par le terminal.")}</p>
        ${sugg.length ? `<div class="ide-lbl">${tr('Scripts du projet')}</div><div class="ide-chips">${sugg.map((s) => `<button type="button" class="chip" data-cmd="${esc(s)}">${esc(s)}</button>`).join('')}</div>` : ''}</div>`;
    q('#ideCmd', S).oninput = (e) => { I.runCmd = e.target.value; };
    q('#ideCmd', S).onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); (q('[data-act="run"]', S) || q('[data-act="run-ask"]', S))?.click(); } };
    if (!I.scripts) detectScripts();
  }
  async function detectScripts() {
    I.scripts = [];
    const has = (p) => I.files.some((f) => f.path === p);
    try { if (has('package.json')) { const r = await call('read', { file: 'package.json' }); const j = JSON.parse(r.content); I.scripts.push(...Object.keys(j.scripts || {}).map((k) => `npm run ${k}`)); } } catch {}
    for (const p of ['main.py', 'app.py', 'manage.py']) if (has(p)) I.scripts.push(p === 'manage.py' ? 'python manage.py runserver' : `python ${p}`);
    if (has('pyproject.toml') || I.files.some((f) => /^tests?\//.test(f.path))) I.scripts.push('python -m pytest -q');
    if (has('Cargo.toml')) I.scripts.push('cargo run');
    if (has('go.mod')) I.scripts.push('go run .');
    if (I.view === 'run' && I.scripts.length) renderSide();
  }
  const studioCall = (route, body = {}) => api(`/api/studio/${route}`, { json: { path: I.root, ...body } });
  async function runStudio() {
    const cmd = (q('#ideCmd', I.el)?.value || '').trim();
    try { await studioCall('run', { command: cmd }); I.run = { running: true, lines: [], command: cmd }; openPanel('output'); renderSide(); pollRun(); }
    catch (e) { toast(e.message, { error: true }); }
  }
  function stopPoll() { clearInterval(I.poll); I.poll = 0; }
  function pollRun() {
    stopPoll();
    const tick = async () => {
      if (!I.el || I.ctx !== 'studio') return stopPoll();
      try { I.run = await studioCall('output'); } catch { return; }
      if (I.panel.open && I.panel.tab === 'output') renderPanel();
      renderStatus();
      if (!I.run.running) { stopPoll(); if (I.view === 'run') renderSide(); }
    };
    tick(); I.poll = setInterval(tick, 700);
  }
  function runInTerminal() {
    const cmd = (q('#ideCmd', I.el)?.value || '').trim();
    if (cmd) navigator.clipboard?.writeText(cmd).then(() => toast(tr('Commande copiée : colle-la dans le terminal ({touches}).', { touches: rac('V') })), () => {});
    window.Term?.toggle?.(true);
  }
  async function runAsk() {
    const cmd = (q('#ideCmd', I.el)?.value || '').trim(); if (!cmd) return;
    await toChat(tr("Lance la commande {commande} dans le dossier de travail et montre-moi le résultat. En cas d'erreur, explique-la.", { commande: `\`${cmd}\`` }));
  }

  // ── panneau du bas : sortie, problèmes, terminal ──
  function openPanel(tab) { I.panel.open = true; if (tab) I.panel.tab = tab; renderPanel(); renderAct(); }
  function renderPanel() {
    const P = I.el && q('#idePanel', I.el); if (!P) return;
    P.hidden = !I.panel.open; if (!I.panel.open) return;
    const tab = I.panel.tab;
    const markers = window.monaco ? window.monaco.editor.getModelMarkers({}).filter((m) => I.tabs.some((x) => x.model?.uri.toString() === m.resource.toString())) : [];
    const pathOf = (uri) => I.tabs.find((x) => x.model?.uri.toString() === uri.toString())?.path || '';
    const o = I.run || {};
    P.innerHTML = `<div class="ide-ph"><button type="button" data-ptab="output" class="${tab === 'output' ? 'on' : ''}">${tr('Sortie')}</button>
        <button type="button" data-ptab="problems" class="${tab === 'problems' ? 'on' : ''}">${tr('Problèmes')}${markers.length ? ` <em>${markers.length}</em>` : ''}</button>
        <button type="button" data-act="term" title="${tr('Terminal du système')} (${rac('`')})">${icon('terminal')} ${tr('Terminal')}</button>
        <span class="spacer"></span>${tab === 'output' && o.code ? `<button type="button" class="btn danger sm" data-act="run-fix">${icon('bug')} ${tr('Corriger avec Seydam')}</button>` : ''}
        <button type="button" class="ide-ib" data-act="panel" title="${tr('Fermer le panneau')}">${icon('x')}</button></div>
      <div class="ide-pb">${tab === 'output'
        ? `<pre class="ide-out">${(o.lines || []).length ? esc(o.lines.join('\n')) : `<span class="muted" dir="auto">${I.ctx === 'studio' ? tr("Lance le programme depuis la vue Exécuter : sa sortie s'affiche ici.") : tr("Les commandes de l'Atelier s'exécutent dans la conversation ou dans le terminal.")}</span>`}${o.running === false && o.code != null ? `\n<span class="${o.code ? 'bad' : 'good'}" dir="auto">— ${tr('terminé, code {code}', { code: String(o.code) })}</span>` : ''}</pre>`
        : markers.length ? `<div class="ide-probs">${markers.map((m) => `<div class="pr ${m.severity === 8 ? 'err' : 'warn'}" data-path="${esc(pathOf(m.resource))}" data-line="${m.startLineNumber}" data-col="${m.startColumn}">
            ${m.severity === 8 ? icon('x') : ic('warn')}<span>${esc(m.message)}</span><small>${esc(base(pathOf(m.resource)))} : ${m.startLineNumber}</small></div>`).join('')}</div>`
          : `<p class="ide-note">${tr('Aucun problème détecté dans les fichiers ouverts.')}</p>`}</div>`;
    const pre = q('.ide-out', P); if (pre) pre.scrollTop = pre.scrollHeight;
  }

  // ── « Demander à Seydam » sur une sélection ──
  const ASK = {
    explain: nt("Explique ce code : ce qu'il fait, comment, et les points à surveiller."),
    fix: nt('Trouve et corrige les problèmes de ce code.'),
    refactor: nt('Refactorise ce code pour le rendre plus clair et plus simple, sans changer son comportement.'),
  };
  async function toChat(text) {
    if (typeof S === 'undefined' || typeof send !== 'function') return toast(tr("La conversation n'est pas disponible."), { error: true });
    if (S.streaming) { toast(tr('Seydam est déjà en train de répondre.'), { error: true }); return null; }
    if (I.wide) setWide(false);
    const input = q('#input'); input.value = text; input.dispatchEvent(new Event('input'));
    await send();
    return S.conv?.messages?.at(-1) || null;
  }
  async function ask(kind) {
    const t = activeTab(), E = I.editor;
    if (!t?.model || t.diff || !E) return;
    let sel = E.getSelection();
    if (!sel || sel.isEmpty()) return toast(tr("Sélectionne d'abord le code concerné."), { error: true });
    const model = t.model;
    sel = new window.monaco.Range(sel.startLineNumber, 1, sel.endLineNumber, model.getLineMaxColumn(sel.endLineNumber)); // lignes entières
    const text = model.getValueInRange(sel), lang = model.getLanguageId();
    const a = sel.startLineNumber, b = sel.endLineNumber;
    const ou = { fichier: `\`${t.path}\``, a: String(a), b: String(b) };
    const fence = text.includes('```') ? '~~~~' : '```';
    let prompt = `${tr(ASK[kind])} ${a === b ? tr('Fichier {fichier}, ligne {a} :', ou) : tr('Fichier {fichier}, lignes {a} à {b} :', ou)}\n\n${fence}${lang}\n${text}\n${fence}`;
    if (kind !== 'explain') prompt += `\n\n${tr("Ne modifie pas le fichier toi-même. Explique brièvement, puis donne le code qui remplace exactement ces lignes, en entier, dans un seul bloc de code. Je verrai la différence avant de l'appliquer.")}`;
    // repère qui suit la zone même si le fichier change pendant la réponse
    const deco = model.deltaDecorations([], [{ range: sel, options: { stickiness: 1, className: 'ide-asking', isWholeLine: true } }]);
    const m = await toChat(prompt);
    const range = model.isDisposed() ? null : model.getDecorationRange(deco[0]);
    if (!model.isDisposed()) model.deltaDecorations(deco, []);
    if (kind === 'explain' || !m || !range) return;
    const code = lastCode(m.feedback?.correction || m.content || '');
    if (code == null) { toast(tr('La réponse ne contient pas de bloc de code à appliquer.')); return; }
    propose({ tab: t, range, original: model.getValueInRange(range), proposed: code, lang, lieu: () => `${t.path} · ${a === b ? tr('ligne {a}', ou) : tr('lignes {a} à {b}', ou)}` });
  }
  function lastCode(s) {
    s = s.replace(/<think>[\s\S]*?<\/think>/g, '');
    const all = [...s.matchAll(/(```+|~~~+)[^\n]*\n([\s\S]*?)\n?\1/g)];
    return all.length ? all[all.length - 1][2].replace(/\n$/, '') : null;
  }
  // la modification proposée s'affiche en comparaison avant d'être appliquée
  function propose(p) {
    const monaco = window.monaco;
    I.el.querySelector('.ide-modal')?.remove();
    const box = document.createElement('div');
    box.className = 'ide-modal'; box.setAttribute('role', 'dialog');
    box.innerHTML = '<div class="card"><div class="hd"></div><div class="bd" id="idePropDiff"></div><div class="ft"></div></div>';
    I.propTextes = () => {
      box.setAttribute('aria-label', tr('Modification proposée par Seydam'));
      q('.hd', box).innerHTML = `${icon('sparkles')}<div><b>${tr('Modification proposée par Seydam')}</b><small>${esc(p.lieu())}</small></div><span class="spacer"></span>
        <button type="button" class="btn sm" data-p="no">${tr('Rejeter')}</button><button type="button" class="btn primary sm" data-p="yes">${icon('check')} ${tr('Appliquer')}</button>`;
      q('.ft', box).textContent = tr("À gauche : le code actuel. À droite : la proposition. Une fois appliquée, {annuler} l'annule ; {enregistrer} l'enregistre.", { annuler: rac('Z'), enregistrer: rac('S') });
    };
    I.propTextes();
    I.el.append(box);
    const o = monaco.editor.createModel(p.original, p.lang), n = monaco.editor.createModel(p.proposed, p.lang);
    I.propDiff = monaco.editor.createDiffEditor(q('#idePropDiff', box), { automaticLayout: true, readOnly: false, originalEditable: false, renderSideBySide: true, minimap: { enabled: false }, scrollBeyondLastLine: false, fontSize: 13 });
    I.propDiff.setModel({ original: o, modified: n });
    const close = () => { try { I.propDiff?.dispose(); } catch {} I.propDiff = I.propTextes = null; o.dispose(); n.dispose(); box.remove(); I.editor?.focus(); };
    box.addEventListener('click', (e) => {
      const b = e.target.closest('[data-p]'); if (!b) return;
      if (b.dataset.p === 'yes') {
        if (p.tab.model.isDisposed()) { toast(tr('Le fichier a été fermé.'), { error: true }); return close(); }
        const text = n.getValue(); // la proposition peut être retouchée avant d'appliquer
        if (I.active !== p.tab.path) showTab(p.tab.path);
        I.editor.pushUndoStop();
        I.editor.executeEdits('seydam', [{ range: p.range, text, forceMoveMarkers: true }]);
        I.editor.pushUndoStop();
        I.editor.setSelection(new monaco.Range(p.range.startLineNumber, 1, p.range.startLineNumber + text.split('\n').length - 1, 1));
        I.editor.revealRangeInCenter(I.editor.getSelection());
        toast(tr('Modification appliquée (non enregistrée).'));
      }
      close();
    });
    box.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } });
    q('[data-p="yes"]', box).focus();
  }

  // ── ouvrir rapide (Ctrl+P) ──
  function fuzzy(qs, s) {
    const t = s.toLowerCase(); let i = 0, score = 0, last = -2;
    for (let j = 0; j < t.length && i < qs.length; j++) {
      if (t[j] === qs[i]) { score += (j === last + 1 ? 3 : 1) + (j === 0 || '/._- '.includes(t[j - 1]) ? 2 : 0); last = j; i++; }
    }
    if (i < qs.length) return -1;
    if (last > t.lastIndexOf('/')) score += 4;
    return score - t.length * 0.01;
  }
  function quickOpen() {
    if (!I.el) return;
    I.el.querySelector('.ide-qo')?.remove();
    const box = document.createElement('div'); box.className = 'ide-qo';
    box.innerHTML = `<div class="card"><input type="text" spellcheck="false" placeholder="${tr('Rechercher un fichier par son nom (ajoute :12 pour aller à la ligne 12)')}" aria-label="${tr('Ouvrir un fichier')}"><div class="list" role="listbox"></div></div>`;
    I.el.append(box);
    const inp = q('input', box), list = q('.list', box);
    let items = [], idx = 0;
    const recent = I.tabs.filter((t) => !t.diff).map((t) => t.path).reverse();
    const paint = () => {
      const [raw, ln] = inp.value.split(':'); const qs = raw.trim().toLowerCase().replace(/\\/g, '/');
      const files = I.files.filter((f) => !f.dir).map((f) => f.path);
      items = qs ? files.map((p) => [p, fuzzy(qs, p)]).filter((x) => x[1] >= 0).sort((a, b) => b[1] - a[1]).slice(0, 60).map((x) => x[0]) : [...new Set([...recent, ...files])].slice(0, 60);
      idx = Math.min(idx, Math.max(0, items.length - 1));
      list.innerHTML = items.map((p, i) => `<div class="it ${i === idx ? 'on' : ''}" data-i="${i}" role="option"><span class="fi ext-${extCls(p)}"></span><b>${esc(base(p))}</b><small>${esc(parentOf(p))}</small>${recent.includes(p) && !qs ? `<em>${tr('ouvert')}</em>` : ''}</div>`).join('') || `<p class="ide-note">${tr('Aucun fichier.')}</p>`;
      box.dataset.line = ln || '';
      q('.it.on', list)?.scrollIntoView({ block: 'nearest' });
    };
    const pick = (i) => { const p = items[i]; const ln = parseInt(box.dataset.line, 10); box.remove(); if (p) openFile(p, ln ? { line: ln } : {}); else I.editor?.focus(); };
    inp.oninput = () => { idx = 0; paint(); };
    inp.onkeydown = (e) => {
      e.stopPropagation();
      if (e.key === 'ArrowDown') { e.preventDefault(); idx = Math.min(items.length - 1, idx + 1); paint(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); idx = Math.max(0, idx - 1); paint(); }
      else if (e.key === 'Enter') { e.preventDefault(); pick(idx); }
      else if (e.key === 'Escape') { e.preventDefault(); box.remove(); I.editor?.focus(); }
    };
    list.onmousedown = (e) => { const it = e.target.closest('.it'); if (it) { e.preventDefault(); pick(+it.dataset.i); } };
    box.onmousedown = (e) => { if (e.target === box) { e.preventDefault(); box.remove(); } };
    inp.onblur = () => setTimeout(() => box.remove(), 120);
    paint(); inp.focus();
  }

  // ── « Ouvrir dans… » un éditeur installé ──
  let edCache = null;
  async function editors(refresh = false) {
    if (edCache && !refresh) return edCache;
    try { edCache = (await api(`/api/ide/editors${refresh ? '?refresh=1' : ''}`)).editors; } catch { edCache = []; }
    return edCache;
  }
  async function openIn(editor, { file = null, line = null, root = I.root } = {}) {
    try {
      const r = await api('/api/ide/open', { json: { path: root, editor, file, line } });
      localStorage.setItem(PREF, editor);
      toast(tr('Ouverture dans {nom}…', { nom: r.editor }));
    } catch (e) { toast(e.message, { error: true }); }
  }
  async function openInMenu(anchor, { root = null } = {}) {
    if (window.Telephone?.distant()) return toast(tr("Les éditeurs s'ouvrent sur l'ordinateur de Seydam : utilise cette action depuis l'ordinateur."));
    const pop = anchorPop(anchor);
    const R = root || I.root; if (!R) return;
    pop.innerHTML = `<div class="mm-title">${tr('Recherche des éditeurs installés…')}</div>`;
    const list = await editors();
    const t = !root ? activeTab() : null, file = t && !t.diff ? t.path : t?.file || null;
    const line = t?.model && I.editor?.getModel() === t.model ? I.editor.getPosition()?.lineNumber : null;
    const pref = localStorage.getItem(PREF);
    const sorted = [...list].sort((a, b) => (b.id === pref) - (a.id === pref));
    const row = (e, withFile) => `<button type="button" class="mm-link" data-ed="${esc(e.id)}" ${withFile ? 'data-withfile="1"' : ''}>${ic('external')}<span>${esc(e.name)}${e.id === pref ? ` <small>· ${tr('préféré')}</small>` : ''}</span></button>`;
    pop.innerHTML = list.length ? `<div class="mm-title">${tr('Ouvrir le dossier dans')}</div>${sorted.map((e) => row(e, false)).join('')}
        ${file ? `<div class="mm-sep"></div><div class="mm-title">${line ? tr('Ouvrir {fichier} à la ligne {ligne} dans', { fichier: esc(base(file)), ligne: String(line) }) : tr('Ouvrir {fichier} dans', { fichier: esc(base(file)) })}</div>${sorted.map((e) => row(e, true)).join('')}` : ''}
        <div class="mm-sep"></div><button type="button" class="mm-link" data-ed-refresh="1">${icon('refresh')}<span>${tr('Détecter à nouveau')}</span></button>`
      : `<div class="ide-note">${tr('Aucun éditeur détecté. Seydam reconnaît VS Code, Cursor, Windsurf, les IDE JetBrains, Sublime Text, Zed, Visual Studio et Neovim, installés aux emplacements habituels ou présents dans le PATH.')}</div>
        <button type="button" class="mm-link" data-ed-refresh="1">${icon('refresh')}<span>${tr('Détecter à nouveau')}</span></button>`;
    pop.onclick = async (e) => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.edRefresh) { edCache = null; await editors(true); return openInMenu(anchor, { root }); }
      closePop();
      if (b.dataset.ed) openIn(b.dataset.ed, b.dataset.withfile ? { file, line, root: R } : { root: R });
    };
  }
  function anchorPop(anchor) {
    closePop();
    const pop = document.createElement('div'); pop.className = 'model-menu ide-menu'; pop.setAttribute('role', 'menu');
    document.body.append(pop);
    const r = anchor.getBoundingClientRect();
    // aligné sur la fin du bouton : bord droit, ou bord gauche quand la page se lit de droite à gauche
    const fin = document.documentElement.dir === 'rtl' ? r.left : innerWidth - r.right;
    pop.style.top = `${Math.round(r.bottom + 6)}px`; pop.style.insetInlineEnd = `${Math.max(8, Math.round(fin))}px`;
    setTimeout(() => document.addEventListener('mousedown', outside, true));
    return pop;
  }
  function outside(e) { if (!e.target.closest('.ide-menu')) closePop(); }
  function closePop() { document.querySelectorAll('.ide-menu').forEach((x) => x.remove()); document.removeEventListener('mousedown', outside, true); }
  function askMenu(anchor) {
    const pop = anchorPop(anchor);
    pop.innerHTML = `<div class="mm-title">${tr('Demander à Seydam (sélection)')}</div>
      <button type="button" class="mm-link" data-ask="explain">${icon('book')}<span>${tr('Expliquer')}</span></button>
      <button type="button" class="mm-link" data-ask="fix">${icon('wrench')}<span>${tr('Corriger')} <small>· ${tr('comparaison avant application')}</small></span></button>
      <button type="button" class="mm-link" data-ask="refactor">${icon('sparkles')}<span>${tr('Refactoriser')} <small>· ${tr('comparaison avant application')}</small></span></button>`;
    pop.onclick = (e) => { const b = e.target.closest('[data-ask]'); if (b) { closePop(); ask(b.dataset.ask); } };
  }

  // ── menu contextuel de l'explorateur ──
  function treeMenu(e, path, isDir) {
    e.preventDefault();
    closePop();
    const pop = document.createElement('div'); pop.className = 'model-menu ide-menu'; document.body.append(pop);
    pop.style.left = `${Math.min(e.clientX, innerWidth - 240)}px`; pop.style.top = `${Math.min(e.clientY, innerHeight - 260)}px`;
    I.sel = path;
    pop.innerHTML = `${!isDir ? `<button type="button" class="mm-link" data-m="open">${icon('file')}<span>${tr('Ouvrir')}</span></button>` : ''}
      <button type="button" class="mm-link" data-m="newfile">${ic('newfile')}<span>${tr('Nouveau fichier ici')}</span></button>
      <button type="button" class="mm-link" data-m="newdir">${ic('newdir')}<span>${tr('Nouveau dossier ici')}</span></button>
      <div class="mm-sep"></div>
      <button type="button" class="mm-link" data-m="rename">${icon('pencil')}<span>${tr('Renommer…')}</span></button>
      <button type="button" class="mm-link danger" data-m="delete">${icon('trash')}<span>${tr('Mettre à la corbeille')}</span></button>
      <div class="mm-sep"></div>
      <button type="button" class="mm-link" data-m="copy">${icon('copy')}<span>${tr('Copier le chemin relatif')}</span></button>
      ${!isDir && I.git?.repo ? `<button type="button" class="mm-link" data-m="diff">${ic('git')}<span>${tr('Comparer avec le dernier commit')}</span></button>` : ''}`;
    pop.onclick = (ev) => {
      const b = ev.target.closest('[data-m]'); if (!b) return; closePop();
      ({ open: () => openFile(path), newfile: () => newEntry(false), newdir: () => newEntry(true), rename: () => renameEntry(path), delete: () => deleteEntry(path),
        copy: () => navigator.clipboard?.writeText(path).then(() => toast(tr('Chemin copié.'))), diff: () => openDiff(path) })[b.dataset.m]?.();
    };
    setTimeout(() => document.addEventListener('mousedown', outside, true));
  }

  // ── événements ──
  function setView(v) {
    if (I.view === v && !I.el.classList.contains('side-off')) { I.el.classList.add('side-off'); renderAct(); return; } // re-clic : masque la barre latérale
    I.el.classList.remove('side-off'); I.view = v; renderSide();
    if (v === 'search') { const i = q('#ideQ', I.el); i?.focus(); i?.select(); }
    if (v === 'git') refreshGit();
  }
  function setWide(on) {
    I.wide = on; I.opts.onWide?.(on);
    const b = I.el && q('[data-act="wide"]', I.el); if (b) { b.innerHTML = ic(on ? 'shrink' : 'expand'); b.title = titreLarge(); }
  }
  function bindDom() {
    const el = I.el;
    el.addEventListener('click', async (e) => {
      const b = e.target.closest('button, .ide-row, .hit, .hd, .ide-grow, .pr'); if (!b) return;
      if (b.dataset.view) return setView(b.dataset.view);
      if (b.dataset.close) { e.stopPropagation(); return closeTab(b.dataset.close); }
      if (b.dataset.ptab) { I.panel.tab = b.dataset.ptab; return renderPanel(); }
      if (b.dataset.opt) { I.search[b.dataset.opt] = !I.search[b.dataset.opt]; b.classList.toggle('on'); return runSearch(true); }
      if (b.dataset.replaceFile) { e.stopPropagation(); return replaceIn([b.dataset.replaceFile]); }
      if (b.dataset.gopen) { e.stopPropagation(); return openFile(b.dataset.gopen); }
      if (b.dataset.gfile) return openDiff(b.dataset.gfile);
      if (b.dataset.cmd) { I.runCmd = b.dataset.cmd; const i = q('#ideCmd', el); if (i) i.value = b.dataset.cmd; return; }
      if (b.dataset.crumb) { I.view = 'files'; I.el.classList.remove('side-off'); for (let p = b.dataset.crumb; p; p = parentOf(p)) I.expanded.add(p); I.sel = b.dataset.crumb; renderSide(); q(`.ide-row[data-path="${CSS.escape(b.dataset.crumb)}"]`, el)?.scrollIntoView({ block: 'nearest' }); return; }
      if (b.classList.contains('ide-row')) {
        const p = b.dataset.path; I.sel = p;
        if (b.dataset.dir) { I.expanded.has(p) ? I.expanded.delete(p) : I.expanded.add(p); renderSide(); }
        else openFile(p);
        return;
      }
      if (b.dataset.path && b.dataset.line) return openFile(b.dataset.path, { line: +b.dataset.line, col: +b.dataset.col || 1, len: +b.dataset.len || 0 });
      const a = b.dataset.act;
      if (!a) return;
      ({
        panel: () => { I.panel.open = !I.panel.open; renderPanel(); renderAct(); },
        problems: () => openPanel('problems'), output: () => openPanel('output'), term: () => window.Term?.toggle?.(true),
        newfile: () => newEntry(false), newdir: () => newEntry(true), refresh: () => { loadTree(); refreshGit(); },
        collapse: () => { I.expanded.clear(); renderSide(); },
        'toggle-rep': () => { I.search.showRep = !I.search.showRep; renderSide(); q(I.search.showRep ? '#ideR' : '#ideQ', el)?.focus(); },
        'replace-all': () => replaceIn(null), 'search-refresh': () => runSearch(true),
        run: () => runStudio(), 'run-stop': async () => { try { await studioCall('stop'); } catch {} }, 'run-term': () => runInTerminal(), 'run-ask': () => runAsk(),
        'run-fix': () => toChat(`${tr("Le programme (commande : {commande}) s'est terminé avec le code {code}. Voici la fin de sa sortie, corrige le problème :", { commande: I.run.command, code: String(I.run.code) })}\n\n\`\`\`\n${(I.run.lines || []).slice(-40).join('\n')}\n\`\`\``),
        ask: () => askMenu(b), openin: () => openInMenu(b), wide: () => setWide(!I.wide), close: () => closeAtelier(),
        goto: () => { I.editor?.focus(); I.editor?.trigger('status', 'editor.action.gotoLine'); },
        indent: () => { I.editor?.focus(); I.editor?.trigger('status', 'editor.action.indentationToSpaces'); },
        eol: () => { const t = activeTab(); if (t?.model) { t.model.pushEOL(t.model.getEOL() === '\r\n' ? 0 : 1); renderStatus(); renderTabs(); } },
      })[a]?.();
    });
    el.addEventListener('auxclick', (e) => { const t = e.target.closest('.ide-tab'); if (t && e.button === 1) { e.preventDefault(); closeTab(t.dataset.tab); } });
    el.addEventListener('mousedown', (e) => { const t = e.target.closest('.ide-tab'); if (t && e.button === 0 && !e.target.closest('.x')) showTab(t.dataset.tab); });
    el.addEventListener('contextmenu', (e) => { const r = e.target.closest('.ide-row'); if (r) treeMenu(e, r.dataset.path, !!r.dataset.dir); });
    el.addEventListener('input', (e) => {
      const id = e.target.id;
      if (id === 'ideQ') { I.search.query = e.target.value; runSearch(); }
      else if (id === 'ideR') { I.search.replace = e.target.value; paintRes(); }
      else if (id === 'ideInc') { I.search.include = e.target.value; runSearch(); }
      else if (id === 'ideExc') { I.search.exclude = e.target.value; runSearch(); }
    });
    el.addEventListener('keydown', (e) => {
      if (e.target.id === 'ideQ' && e.key === 'Enter') { e.preventDefault(); runSearch(true); }
      if (e.target.id === 'ideR' && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); replaceIn(null); }
      const row = e.target.closest?.('.ide-row');
      if (row && e.key === 'F2') { e.preventDefault(); renameEntry(row.dataset.path); }
      if (row && e.key === 'Delete') { e.preventDefault(); deleteEntry(row.dataset.path); }
    });
  }
  const visible = () => !!(I.el && I.el.isConnected && I.el.offsetParent !== null);
  // Raccourcis de l'éditeur : capturés avant les raccourcis globaux (shortcuts.js) et avant le navigateur
  window.addEventListener('keydown', (e) => {
    if (!visible() || e.isComposing) return;
    const mod = MAC ? e.metaKey : e.ctrlKey, k = e.key.toLowerCase(), inside = I.el.contains(document.activeElement) || document.activeElement === document.body;
    const stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (mod && !e.altKey && k === 's' && inside) { stop(); return e.shiftKey ? saveAll() : save(); }
    if (mod && !e.altKey && !e.shiftKey && k === 'p') { stop(); return quickOpen(); }
    if (mod && e.shiftKey && !e.altKey && k === 'f' && inside) {
      stop();
      const s = I.editor?.hasTextFocus() ? I.editor.getModel()?.getValueInRange(I.editor.getSelection()) : '';
      if (s && !s.includes('\n')) I.search.query = s;
      I.view = 'files'; setView('search'); if (I.search.query) runSearch(true); return;
    }
    if (mod && e.shiftKey && !e.altKey && k === 'e' && inside) { stop(); I.view = ''; return setView('files'); }
    if (mod && e.shiftKey && !e.altKey && k === 'g' && inside) { stop(); I.view = ''; return setView('git'); }
    if (mod && !e.shiftKey && !e.altKey && k === 'j' && inside) { stop(); I.panel.open = !I.panel.open; renderPanel(); renderAct(); }
  }, true);
  window.addEventListener('beforeunload', (e) => {
    const all = [...I.tabs, ...Object.values(I.sessions).flatMap((s) => s.tabs)];
    if (all.some(isDirty)) { e.preventDefault(); e.returnValue = ''; }
  });

  // ── Atelier : vue Code à côté de la conversation ──
  function atelierRoot() { return typeof S !== 'undefined' && S.mode === 'atelier' ? window.dossierVu() : null; }
  function openAtelier() {
    window.Navigateur?.fermerDock();
    const root = atelierRoot();
    if (!root) return toast(tr("Choisis d'abord un dossier de travail (bouton « Dossier » sous la zone de saisie)."), { error: true });
    window.Documents?.fermer();
    const main = q('.main');
    let dock = q('#ideDock');
    if (!dock) { dock = document.createElement('section'); dock.id = 'ideDock'; dock.className = 'ide-dock'; dock.setAttribute('aria-label', tr('Éditeur de code')); main.append(dock); }
    main.classList.add('ide-split');
    mount(dock, { root, ctx: 'atelier', title: window.dossiersOuverts().find((f) => f.path === root)?.name || S.ws.name, onWide: (on) => main.classList.toggle('ide-wide', on) });
    renderTop();
  }
  function closeAtelier() {
    if (I.host?.id === 'ideDock') unmount();
    q('#ideDock')?.remove();
    q('.main')?.classList.remove('ide-split', 'ide-wide');
    renderTop();
  }
  // boutons de la barre du haut : « Code » (Atelier) et « Ouvrir dans… » (Atelier et Studio)
  function renderTop() {
    const right = q('.tb-right'); if (!right || typeof S === 'undefined') return;
    let g = q('#ideTop');
    if (!g) {
      g = document.createElement('div'); g.id = 'ideTop'; g.className = 'ide-top'; g.dataset.i18nSkip = '';
      g.innerHTML = `<button type="button" class="tb-btn" id="ideCodeBtn" title="${tr('Éditeur de code intégré')}" aria-pressed="false">${icon('code')}<span class="lbl">${tr('Code')}</span></button>
        <button type="button" class="tb-btn" id="ideNavBtn" title="${tr('Navigateur intégré')}" aria-pressed="false">${icon('globe')}<span class="lbl">${tr('Navigateur')}</span></button>
        <button type="button" class="tb-btn" id="ideOpenBtn" title="${tr('Ouvrir le dossier dans un éditeur installé (VS Code, Cursor, JetBrains…)')}" aria-haspopup="menu">${ic('external')}<span class="lbl">${tr('Ouvrir dans…')}</span></button>`;
      right.prepend(g);
      q('#ideCodeBtn', g).onclick = () => (q('#ideDock') ? closeAtelier() : openAtelier());
      q('#ideNavBtn', g).onclick = () => (window.Navigateur.dock ? window.Navigateur.fermerDock() : window.Navigateur.ouvrirDock());
      q('#ideOpenBtn', g).onclick = (e) => { const root = S.mode === 'studio' ? window.Studio?.cur?.path : window.dossierVu(); if (root) openInMenu(e.currentTarget, { root }); };
    }
    const atelier = S.mode === 'atelier' && !!S.ws, studio = S.mode === 'studio' && !!window.Studio?.cur;
    q('#ideCodeBtn', g).hidden = !atelier;
    q('#ideCodeBtn', g).setAttribute('aria-pressed', String(!!q('#ideDock')));
    q('#ideNavBtn', g).hidden = !(atelier && window.Navigateur?.actif());
    q('#ideNavBtn', g).setAttribute('aria-pressed', String(!!window.Navigateur?.dock));
    q('#ideOpenBtn', g).hidden = !(atelier || studio);
    g.hidden = !(atelier || studio);
  }

  // ── changement de langue : libellés redessinés sur place ; éditeurs, onglets, sélection et textes non enregistrés restent ──
  window.addEventListener('seydam:lang', () => {
    q('#ideTop')?.remove(); renderTop();
    closePop();
    q('#ideDock')?.setAttribute('aria-label', tr('Éditeur de code'));
    if (!I.el) return;
    I.el.querySelector('.ide-qo')?.remove();
    const vues = q('.ide-act', I.el), charge = q('#ideLoading', I.el);
    vues.innerHTML = vuesHTML(); vues.setAttribute('aria-label', tr("Vues de l'éditeur"));
    q('.ide-tools', I.el).innerHTML = outilsHTML();
    if (charge && !charge.dataset.erreur) charge.textContent = tr("Chargement de l'éditeur…");
    renderAll();
    I.propTextes?.();
    if (!I.editor) return;
    menuEditeur();
    const t = activeTab();
    if (!t) renderEmpty(); else if (t.binary) renderBinaire(t);
  });

  // ── API publique ──
  window.IDE = {
    mount, unmount, loadMonaco, openFile, save,
    get root() { return I.root; },
    get mounted() { return !!(I.el && I.el.isConnected); },
    get dirty() { return I.tabs.some(isDirty); },
    /** fichiers modifiés par Seydam ou ailleurs : actualise l'arbre, Git et les onglets sans modification locale */
    onExternalChange(path) {
      if (!I.el) return;
      clearTimeout(I.extT);
      I.extT = setTimeout(() => { loadTree(); refreshGit(); reloadClean(path ? [path] : null); }, 300);
    },
    onMode(mode) {
      if (mode !== 'atelier') { if (q('#ideDock')) closeAtelier(); window.Navigateur?.fermerDock(); }
      renderTop();
    },
    onWorkspace(ws) {
      if (q('#ideDock')) { if (ws?.path) openAtelier(); else closeAtelier(); }
      renderTop();
    },
    onStudio() { renderTop(); },
    openIn, openInMenu, editors, ask, refreshTop: renderTop, fermerDock: () => { if (q('#ideDock')) closeAtelier(); },
  };
  // l'Atelier : la conversation peut avoir modifié des fichiers → rafraîchir après chaque réponse
  let wasStreaming = false, topKey = '';
  setInterval(() => {
    if (typeof S === 'undefined') return;
    const now = !!S.streaming;
    if (wasStreaming && !now && I.el && I.ctx === 'atelier') window.IDE.onExternalChange();
    wasStreaming = now;
    const key = `${S.mode}|${window.dossierVu() || ''}|${window.Studio?.cur?.path || ''}|${!!q('#ideDock')}|${window.Navigateur?.actif()}`;
    if (key !== topKey) { topKey = key; renderTop(); }
  }, 600);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', renderTop); else renderTop();
})();
