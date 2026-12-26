/* Seydam Studio — espace Design : toile vectorielle, design par l'IA, design ↔ code, exports PNG / SVG / PDF.
   Le document est du JSON validé par le serveur (seydam/design.py) et enregistré dans le projet (design/*.design.json).
   Le rendu de la toile suit exactement celui du serveur (même table de largeurs de caractères pour couper le texte).
   Utilise les fonctions globales de app.js ($, $$, api, toast, icon, esc) et de i18n.js (tr, nt). */
(() => {
  Object.assign(ICONS, {
    pointer: '<path d="M5 3l14 8-6 2-2 6z"/>',
    square: '<rect x="4" y="4" width="16" height="16" rx="2"/>',
    circle: '<circle cx="12" cy="12" r="8"/>',
    slash: '<path d="M5 19L19 5"/>',
    type: '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>',
    frame: '<path d="M7 3v18M17 3v18M3 7h18M3 17h18"/>',
    hand: '<path d="M8 12V5a1.5 1.5 0 0 1 3 0v6M11 11V4a1.5 1.5 0 0 1 3 0v7M14 11V5.5a1.5 1.5 0 0 1 3 0V14a6 6 0 0 1-6 6h-.5a6 6 0 0 1-5-2.7L3 13.5a1.5 1.5 0 0 1 2.5-1.7L8 14"/>',
    star2: '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
    redo: '<path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
    grid: '<path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
    magnet: '<path d="M6 3v8a6 6 0 0 0 12 0V3h-4v8a2 2 0 0 1-4 0V3zM6 7h4M14 7h4"/>',
    layers: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    palette: '<circle cx="12" cy="12" r="9"/><circle cx="8" cy="10" r="1.3"/><circle cx="12" cy="7.5" r="1.3"/><circle cx="16" cy="10" r="1.3"/><path d="M12 21a2 2 0 0 1 0-4h2a3 3 0 0 0 3-3"/>',
    component: '<path d="M12 2l4 4-4 4-4-4zM12 14l4 4-4 4-4-4zM6 8l4 4-4 4-4-4zM18 8l4 4-4 4-4-4z"/>',
    eyeoff: '<path d="M3 3l18 18M10.6 6.1A10 10 0 0 1 12 6c6.5 0 10 6 10 6a17 17 0 0 1-3.2 3.8M6.6 6.6A17 17 0 0 0 2 12s3.5 6 10 6a10 10 0 0 0 4.4-1"/>',
    unlock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/>',
    group: '<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/><path d="M3 15v6h6M21 9V3h-6"/>',
    alL: '<path d="M4 3v18M8 7h12v4H8zM8 14h7v4H8z"/>', alC: '<path d="M12 3v18M6 7h12v4H6zM8.5 14h7v4h-7z"/>', alR: '<path d="M20 3v18M4 7h12v4H4zM9 14h7v4H9z"/>',
    alT: '<path d="M3 4h18M7 8v12h4V8zM14 8v7h4V8z"/>', alM: '<path d="M3 12h18M7 6v12h4V6zM14 8.5v7h4v-7z"/>', alB: '<path d="M3 20h18M7 4v12h4V4zM14 9v7h4V9z"/>',
    disH: '<path d="M3 3v18M21 3v18M9 7h6v10H9z"/>', disV: '<path d="M3 3h18M3 21h18M7 9h10v6H7z"/>',
    front: '<rect x="8" y="8" width="12" height="12" rx="1"/><path d="M4 16V4h12"/>', back: '<rect x="4" y="4" width="12" height="12" rx="1"/><path d="M20 8v12H8"/>',
    zoomin: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M8 11h6M11 8v6"/>', zoomout: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M8 11h6"/>',
    fit: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>', split: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>',
    send: '<path d="M4 12l16-8-6 16-2-7z"/>', back2: '<path d="M15 18l-6-6 6-6"/>', expand: '<path d="M4 9V4h5M20 15v5h-5M4 4l6 6M20 20l-6-6"/>',
  });

  // libellés envoyés par le serveur : marqués ici pour la traduction
  nt('Écran web'); nt('Page web complète'); nt('Mobile'); nt('Tablette'); nt('Diapositive 16:9'); nt('Affiche A4'); nt('Affiche A3');
  nt('Carte de visite'); nt('Publication carrée'); nt('Publication portrait 4:5'); nt('Story (vertical 9:16)'); nt('Bannière de lien partagé'); nt('Logo');
  nt('Écrans'); nt('Présentation'); nt('Impression'); nt('Réseaux sociaux'); nt('Identité');
  nt('Sobre et élégante'); nt('Audacieuse et colorée'); nt('Chaleureuse et artisanale');
  const TYPE_NAMES = { rect: nt('Rectangle'), ellipse: nt('Ellipse'), line: nt('Ligne'), text: nt('Texte'), image: nt('Image'), icon: nt('Icône'),
    path: nt('Forme libre'), group: nt('Groupe'), instance: nt('Instance'), frame: nt('Cadre') };
  const TOOLS = [['select', 'pointer', nt('Sélection'), 'V'], ['frame', 'frame', nt('Cadre'), 'F'], ['rect', 'square', nt('Rectangle'), 'R'], ['ellipse', 'circle', nt('Ellipse'), 'O'],
    ['line', 'slash', nt('Ligne'), 'L'], ['text', 'type', nt('Texte'), 'T'], ['hand', 'hand', nt('Main (défilement)'), 'H']];
  const STAGES = [['brief', nt('Brief')], ['pistes', nt('Pistes')], ['choix', nt('Choix')], ['iterations', nt('Itérations')]];

  const D = { host: null, opts: null, meta: null, list: null, file: null, doc: null, sel: [], scope: null, tool: 'select', zoom: .5, pan: { x: 60, y: 60 },
    hist: [], fut: [], grid: true, snap: true, left: 'layers', right: 'ai', busy: false, saveT: 0, saved: true, split: null, clip: null, drag: null,
    guides: [], idx: new Map(), pistes: null, aiScope: 'auto', mounted: false, editing: null, space: false, frameId: null, solo: null };
  // D.solo : design autonome ouvert (rangé dans les données de Seydam, lié ou non à un projet) ; il garde sa propre façon de travailler
  const isFree = () => (D.solo ? D.solo.mode : D.opts?.meta?.mode) === 'libre';
  const P = () => D.opts?.path;
  const J = (o = {}) => ({ path: P(), ...(D.solo ? { design: D.solo.id } : {}), ...o });
  const KEY = () => D.opts?.design ? 'solo:' + D.opts.design : P();
  const linked = () => !D.solo || !!D.solo.project && !D.solo.broken;  // un projet reçoit le code
  const uid = (p = 'n') => p + Math.random().toString(36).slice(2, 11);
  const clone = (o) => JSON.parse(JSON.stringify(o));
  const r2 = (v) => Math.round(v * 100) / 100;
  const q = (s) => D.host?.querySelector(s);

  // ── métriques du texte (identiques à design.py) ──
  function cw(c) {
    const W = D.meta.widths, o = c.codePointAt(0);
    if (o >= 32 && o <= 126) return W[o - 32];
    const b = c.normalize('NFD')[0];
    if (b !== c) { const ob = b.charCodeAt(0); if (ob >= 32 && ob <= 126) return W[ob - 32]; }
    return o >= 0x2E80 ? 1000 : 556;
  }
  function textWidth(s, size, fam = 'Inter', wt = 400, sp = 0) {
    const chars = [...s];
    let u;
    if (fam === 'Courier New') u = 600 * chars.length;
    else { u = 0; for (const c of chars) u += cw(c); u *= (D.meta.fonts[fam] || D.meta.fonts.Inter).factor; }
    if (wt >= 600) u *= 1.06;
    return u / 1000 * size + sp * chars.length;
  }
  function wrap(n) {
    let t = n.text || ''; if (n.transform === 'uppercase') t = t.toUpperCase();
    const size = n.fontSize ?? 16, fam = n.fontFamily || 'Inter', wt = n.fontWeight ?? 400, sp = n.letterSpacing || 0, out = [];
    for (const para of t.split('\n')) {
      let line = '';
      for (const word of para.split(' ')) {
        const cand = line === '' ? word : line + ' ' + word;
        if (line !== '' && textWidth(cand, size, fam, wt, sp) > (n.w || 0) + 0.5) { out.push(line); line = word; } else line = cand;
      }
      out.push(line);
    }
    return out;
  }
  const textHeight = (n) => r2(wrap(n).length * (n.fontSize ?? 16) * (n.lineHeight ?? 1.25));

  // ── document : parcours, styles, instances ──
  function* walk(nodes) { for (const n of nodes || []) { yield n; if (n.children) yield* walk(n.children); } }
  function index() {
    D.idx = new Map();
    for (const f of D.doc.frames) {
      D.idx.set(f.id, { node: f, list: D.doc.frames, frame: f, parents: [] });
      const rec = (list, parents) => list.forEach((n) => { D.idx.set(n.id, { node: n, list, frame: f, parents }); if (n.type === 'group') rec(n.children, [...parents, n]); });
      rec(f.children, []);
    }
  }
  const get = (id) => D.idx.get(id)?.node;
  function resolve(n) {
    const st = D.doc.styles || {};
    if (n.fillStyle) { const c = st.colors?.find((x) => x.id === n.fillStyle); if (c) n = { ...n, [n.type === 'icon' ? 'color' : 'fill']: c.value }; }
    if (n.textStyle) { const t = st.texts?.find((x) => x.id === n.textStyle); if (t) { const { id, name, ...rest } = t; n = { ...n, ...rest }; } }
    return n;
  }
  function expand(n) {
    const c = D.doc.components.find((x) => x.id === n.ref); if (!c) return null;
    const sx = c.w ? n.w / c.w : 1, sy = c.h ? n.h / c.h : 1, ov = n.overrides || {};
    const tr_ = (k) => { k = clone(k); const base = k.id; k.id = `${n.id}-${k.id}`; Object.assign(k, { x: r2(n.x + k.x * sx), y: r2(n.y + k.y * sy), w: r2(k.w * sx), h: r2(k.h * sy) });
      if (k.type === 'text') { k.fontSize = r2(k.fontSize * Math.min(sx, sy)); if (ov[base]) k.text = ov[base]; }
      if (k.children) k.children = k.children.map(tr_); return k; };
    return { id: n.id, type: 'group', name: n.name || c.name, x: n.x, y: n.y, w: n.w, h: n.h, children: c.children.map(tr_), ...(n.opacity !== undefined ? { opacity: n.opacity } : {}) };
  }
  function bbox(nodes) {
    if (!nodes.length) return { x: 0, y: 0, w: 0, h: 0 };
    const x0 = Math.min(...nodes.map((n) => n.x)), y0 = Math.min(...nodes.map((n) => n.y));
    return { x: r2(x0), y: r2(y0), w: r2(Math.max(...nodes.map((n) => n.x + n.w)) - x0), h: r2(Math.max(...nodes.map((n) => n.y + n.h)) - y0) };
  }
  function fixGroups(list) { for (const n of list) if (n.type === 'group') { fixGroups(n.children); Object.assign(n, bbox(n.children)); } }

  // ── rendu SVG (même sortie que design.py, à la mise en forme près) ──
  const fmt = (v) => (typeof v === 'number' ? String(r2(v)) : v);
  function defsCtx(prefix) { return { items: [], n: 0, p: prefix }; }
  function addDef(defs, body, kind) { const id = `${defs.p}${kind}${++defs.n}`; defs.items.push(body.replace('@ID', id)); return id; }
  function paintSvg(p, defs) {
    if (p == null) return 'none';
    if (typeof p === 'string') return p;
    const stops = p.stops.map((s) => `<stop offset="${s.offset}" stop-color="${esc(s.color)}"/>`).join('');
    if (p.type === 'radial') return `url(#${addDef(defs, `<radialGradient id="@ID">${stops}</radialGradient>`, 'g')})`;
    const a = (p.angle ?? 180) * Math.PI / 180, dx = Math.sin(a), dy = -Math.cos(a);
    return `url(#${addDef(defs, `<linearGradient id="@ID" x1="${(.5 - dx / 2).toFixed(3)}" y1="${(.5 - dy / 2).toFixed(3)}" x2="${(.5 + dx / 2).toFixed(3)}" y2="${(.5 + dy / 2).toFixed(3)}">${stops}</linearGradient>`, 'g')})`;
  }
  function common(n, defs) {
    let s = '';
    if ((n.opacity ?? 1) !== 1) s += ` opacity="${n.opacity}"`;
    if (n.rotation) s += ` transform="rotate(${n.rotation} ${fmt(n.x + n.w / 2)} ${fmt(n.y + n.h / 2)})"`;
    if (n.shadow) { const sh = n.shadow; s += ` filter="url(#${addDef(defs, `<filter id="@ID" x="-50%" y="-50%" width="200%" height="200%"><feDropShadow dx="${sh.x}" dy="${sh.y}" stdDeviation="${sh.blur / 2}" flood-color="${esc(sh.color)}"/></filter>`, 's')})"`; }
    return s;
  }
  function textSvg(n, fill) {
    const fs = n.fontSize, lh = n.lineHeight ?? 1.25, al = n.align || 'left';
    const x = n.x + (al === 'center' ? n.w / 2 : al === 'right' ? n.w : 0), anchor = { center: 'middle', right: 'end' }[al] || 'start';
    const first = n.y + (lh * fs - fs) / 2 + fs * 0.8;
    let a = `font-family="${esc((D.meta.fonts[n.fontFamily] || D.meta.fonts.Inter).stack)}" font-size="${fs}" font-weight="${n.fontWeight ?? 400}" fill="${fill}" text-anchor="${anchor}"`;
    if (n.fontStyle === 'italic') a += ' font-style="italic"';
    if (n.letterSpacing) a += ` letter-spacing="${n.letterSpacing}"`;
    if (n.decoration) a += ` text-decoration="${n.decoration}"`;
    return `<text ${a} xml:space="preserve">${wrap(n).map((l, i) => `<tspan x="${fmt(x)}" y="${fmt(first + i * lh * fs)}">${esc(l) || ' '}</tspan>`).join('')}</text>`;
  }
  function nodeSvg(n, defs) {
    if (n.hidden) return '';
    if (n.type === 'instance') { const g = expand(n); return g ? nodeSvg(g, defs) : ''; }
    n = resolve(n);
    const { type: t, x, y, w, h } = n, c = common(n, defs);
    const fill = paintSvg(t === 'text' ? (n.fill ?? '#1b1a2e') : n.fill, defs);
    let stroke = n.stroke ? ` stroke="${esc(n.stroke)}" stroke-width="${n.strokeWidth ?? 1}"` : '';
    if (n.dash && stroke) stroke += ` stroke-dasharray="${n.dash}"`;
    const id = ` data-id="${esc(n.id)}"`;
    if (t === 'rect') return `<rect${id} x="${fmt(x)}" y="${fmt(y)}" width="${fmt(w)}" height="${fmt(h)}"${n.radius ? ` rx="${fmt(Math.min(n.radius, w / 2, h / 2))}"` : ''} fill="${fill}"${stroke}${c}/>`;
    if (t === 'ellipse') return `<ellipse${id} cx="${fmt(x + w / 2)}" cy="${fmt(y + h / 2)}" rx="${fmt(w / 2)}" ry="${fmt(h / 2)}" fill="${fill}"${stroke}${c}/>`;
    if (t === 'line') { const [y1, y2] = n.flip ? [y + h, y] : [y, y + h]; return `<g${id}${c}><line x1="${fmt(x)}" y1="${fmt(y1)}" x2="${fmt(x + w)}" y2="${fmt(y2)}"${stroke} stroke-linecap="round"/><line x1="${fmt(x)}" y1="${fmt(y1)}" x2="${fmt(x + w)}" y2="${fmt(y2)}" stroke="transparent" stroke-width="12"/></g>`; }
    if (t === 'text') return `<g${id}${c}><rect x="${fmt(x)}" y="${fmt(y)}" width="${fmt(w)}" height="${fmt(h)}" fill="transparent"/>${textSvg(n, fill)}</g>`;
    if (t === 'icon') { const s = Math.min(w, h) / 24; return `<g${id}${c}><rect x="${fmt(x)}" y="${fmt(y)}" width="${fmt(w)}" height="${fmt(h)}" fill="transparent"/><g transform="translate(${fmt(x + (w - 24 * s) / 2)} ${fmt(y + (h - 24 * s) / 2)}) scale(${s.toFixed(4)})"><path d="${D.meta.icons[n.icon] || D.meta.icons.star}" fill="none" stroke="${esc(n.color || '#1b1a2e')}" stroke-width="${n.strokeWidth ?? 2}" stroke-linecap="round" stroke-linejoin="round"/></g></g>`; }
    if (t === 'path') return `<svg${id} x="${fmt(x)}" y="${fmt(y)}" width="${fmt(Math.max(w, .01))}" height="${fmt(Math.max(h, .01))}" viewBox="${n.vx} ${n.vy} ${n.vw} ${n.vh}" preserveAspectRatio="none" overflow="visible"${c}><path d="${esc(n.d)}" fill="${fill}"${stroke} vector-effect="non-scaling-stroke"/></svg>`;
    if (t === 'image') {
      const rad = Math.min(n.radius || 0, w / 2, h / 2);
      const clip = rad ? ` clip-path="url(#${addDef(defs, `<clipPath id="@ID"><rect x="${fmt(x)}" y="${fmt(y)}" width="${fmt(w)}" height="${fmt(h)}" rx="${fmt(rad)}"/></clipPath>`, 'c')})"` : '';
      let body;
      if ((n.src || '').startsWith('data:')) body = `<image href="${esc(n.src)}" x="${fmt(x)}" y="${fmt(y)}" width="${fmt(w)}" height="${fmt(h)}" preserveAspectRatio="${{ cover: 'xMidYMid slice', contain: 'xMidYMid meet', fill: 'none' }[n.fit || 'cover']}"/>`;
      else { const s = Math.min(w, h) * 0.25 / 24; body = `<rect x="${fmt(x)}" y="${fmt(y)}" width="${fmt(w)}" height="${fmt(h)}" fill="${n.fill ? fill : '#e4e2da'}"/><g transform="translate(${fmt(x + w / 2 - 12 * s)} ${fmt(y + h / 2 - 12 * s)}) scale(${s.toFixed(4)})"><path d="${D.meta.icons.image}" fill="none" stroke="#8e8da3" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></g>`; }
      return `<g${id}${clip}${c}>${body}</g>` + (stroke ? `<rect x="${fmt(x)}" y="${fmt(y)}" width="${fmt(w)}" height="${fmt(h)}" rx="${fmt(rad)}" fill="none"${stroke} pointer-events="none"/>` : '');
    }
    if (t === 'group') return `<g${id}${c}>${n.children.map((k) => nodeSvg(k, defs)).join('')}</g>`;
    return '';
  }
  function frameSvg(f, prefix = 't') {  // cadre autonome (vignettes des pistes et des versions)
    const defs = defsCtx(prefix), bg = paintSvg(f.fill, defs), body = f.children.map((n) => nodeSvg(n, defs)).join('');
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${f.w} ${f.h}" preserveAspectRatio="xMidYMid meet"><defs>${defs.items.join('')}</defs><rect width="100%" height="100%" fill="${bg}"/>${body}</svg>`;
  }

  // ── montage dans le Studio ──
  async function mount(host, opts) {
    D.host = host; D.opts = opts; D.mounted = true;
    host.innerHTML = `<div class="dz" id="dz"><div class="dz-load"><span class="spin"></span> ${tr('Chargement de l\'espace Design…')}</div></div>`;
    try { D.meta ||= await api('/api/design/meta'); } catch (e) { q('#dz').innerHTML = `<p class="muted">${esc(e.message)}</p>`; return; }
    if (D.file && D.doc && D.projectPath === KEY()) return renderEditor();
    D.projectPath = KEY(); D.file = null; D.doc = null; D.solo = null;
    if (opts.design) { D.solo = opts.solo; return openDesign(opts.file); }  // design autonome : directement sur la toile
    await showList();
  }
  function unmount() {
    if (!D.mounted) return;
    closeMenus(); flushSave(); D.mounted = false; D.host = null; D.opts?.onWide?.(false);
  }
  function update(opts) {  // le Studio a changé (mode Projet / Libre, étape, projet lié…) : la toile reste en place
    D.opts = { ...D.opts, ...opts };
    if (opts.solo && D.solo?.id === opts.solo.id) D.solo = opts.solo;
    if (D.doc && q('#dzRight')) renderRight(); else if (!D.doc && q('#dz')) renderList();
  }

  // ── liste des designs du projet ──
  async function showList() {
    D.doc = null; D.file = null; D.solo = null; D.opts?.onWide?.(false);
    try { D.list = await api('/api/design/list', { json: J() }); } catch (e) { toast(e.message, { error: true }); D.list = { designs: [], html: [] }; }
    renderList();
  }
  function presetOptions(sel = 'web') {
    const cats = [...new Set(D.meta.presets.map((p) => p.cat))];
    return cats.map((c) => `<optgroup label="${esc(tr(c))}">${D.meta.presets.filter((p) => p.cat === c).map((p) => `<option value="${p.id}" ${p.id === sel ? 'selected' : ''}>${esc(tr(p.label))} · ${p.w} × ${p.h}</option>`).join('')}</optgroup>`).join('');
  }
  function renderList() {
    const L = D.list || { designs: [], html: [] };
    const modeTxt = isFree() ? tr('Mode libre : tu décris, l\'IA modifie la toile au fil de la discussion.') : tr('Mode projet : brief, puis pistes, choix et itérations, avec l\'historique des versions.');
    q('#dz').innerHTML = `<div class="dz-home">
      <section class="dz-card"><h3>${icon('sparkles')} ${tr('Nouveau design')}</h3>
        <p class="fine">${esc(modeTxt)} ${tr('La façon de travailler se change dans la barre du projet.')}</p>
        <label class="fld"><span>${tr('Nom')}</span><input id="dzName" placeholder="${tr('ex. Page d\'accueil, Logo, Affiche du concert')}"></label>
        <label class="fld"><span>${tr('Format')}</span><select id="dzPreset"><option value="auto" selected>${tr('Laisser Seydam choisir')}</option>${presetOptions('')}</select></label>
        <label class="fld"><span>${tr('Consigne pour l\'IA')} <small>(${tr('facultatif')})</small></span><textarea id="dzPrompt" rows="3" placeholder="${tr('ex. une page d\'accueil pour une boulangerie artisanale, chaleureuse')}"></textarea></label>
        <div class="row2"><button type="button" class="btn primary" id="dzCreate">${icon('sparkles')} ${tr('Créer le design')}</button></div></section>
      <section class="dz-card"><h3>${icon('image')} ${tr('Designs du projet')}</h3>
        ${L.designs.map((d) => `<div class="dz-item"><button type="button" class="dz-open" data-dz-open="${esc(d.file)}">${icon('image')}<span><b>${esc(d.name)}</b><small>${esc(d.file)} · ${tr('{n} cadres', { n: d.frames })}</small></span></button>
          <button type="button" class="icon-btn" data-dz-del="${esc(d.file)}" title="${tr('Mettre à la corbeille')}">${icon('trash')}</button></div>`).join('') || (L.linked?.length ? '' : `<p class="muted fine">${tr('Aucun design pour l\'instant.')}</p>`)}
        ${L.linked?.length ? `<h4>${tr('Designs autonomes liés (front-end)')}</h4>${L.linked.map((d) => `<div class="dz-item"><button type="button" class="dz-open" data-dz-solo="${esc(d.id)}">${icon('link')}<span><b>${esc(d.name)}</b><small>${tr('Design autonome')} · ${tr('{n} cadres', { n: d.frames })}</small></span></button>
          <button type="button" class="icon-btn" data-dz-unlink="${esc(d.id)}" title="${tr('Délier du projet')}">${icon('x')}</button></div>`).join('')}` : ''}
        ${L.available?.length ? `<h4>${tr('Lier un design autonome')}</h4><div class="row2"><select id="dzLinkSel">${L.available.map((d) => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join('')}</select>
          <button type="button" class="btn" id="dzLinkGo">${icon('link')} ${tr('Lier')}</button></div><p class="fine">${tr('Le design reste à un seul endroit ; il devient le front-end du projet : « Transformer en code » écrit ici.')}</p>` : ''}
        ${L.html.length ? `<h4>${tr('Importer depuis le code')}</h4><div class="row2"><select id="dzImportFile">${L.html.map((h) => `<option>${esc(h)}</option>`).join('')}</select>
          <button type="button" class="btn" id="dzImportNew">${icon('upload')} ${tr('Importer')}</button></div><p class="fine">${tr('Une page HTML du projet devient une toile modifiable, au mieux.')}</p>` : ''}</section></div>`;
  }
  async function createDesign() {
    const name = q('#dzName').value.trim() || tr('Design'), preset = q('#dzPreset').value, prompt = q('#dzPrompt').value.trim();
    q('#dzCreate').disabled = true;
    try {
      const r = await api('/api/design/create', { json: J({ name, preset, mode: isFree() ? 'libre' : 'projet', brief: prompt && !isFree() ? { objectif: prompt } : undefined }) });
      await openDesign(r.file, r.doc);
      if (prompt) { if (isFree()) aiSend(prompt); else { D.right = 'ai'; renderRight(); } }
    } catch (e) { toast(e.message, { error: true }); q('#dzCreate') && (q('#dzCreate').disabled = false); }
  }
  async function openDesign(file, doc = null) {
    try {
      if (!doc) { const r = await api('/api/design/load', { json: J({ file }) }); doc = r.doc; if (r.solo) D.solo = r.solo; }
      D.file = file; D.doc = doc; D.sel = []; D.scope = null; D.hist = []; D.fut = []; D.split = null; D.pistes = null; Ecrans.oublier();
      D.opts?.onWide?.(true); renderEditor(); fit();
    } catch (e) { toast(e.message, { error: true }); }
  }

  // ── éditeur ──
  function renderEditor() {
    index(); Ecrans.brancher({ D, J, frameSvg, expand, resolve, snapshot, changed, index, fit, save, curFrame, renderRight, busy });
    q('#dz').innerHTML = `<div class="dz-ed">
      <div class="dz-bar">
        <button type="button" class="icon-btn" id="dzBack" title="${tr('Tous les designs')}">${icon('back2')}</button>
        <b class="dz-title" title="${esc(D.file)}">${esc(D.doc.name)}</b>
        ${D.solo ? `<div class="st-mode dz-mode" role="radiogroup" aria-label="${tr('Façon de travailler')}">${[['projet', nt('Projet'), nt('Brief, pistes, choix et itérations, avec l\'historique des versions')], ['libre', nt('Libre'), nt('Tu décris, l\'IA modifie la toile au fil de la discussion')]]
          .map(([k, l, d]) => `<button type="button" role="radio" aria-checked="${D.solo.mode === k}" class="${D.solo.mode === k ? 'on' : ''}" data-dz-mode="${k}" title="${esc(tr(d))}">${tr(l)}</button>`).join('')}</div>` : ''}
        <div class="dz-tools">${TOOLS.map(([k, ic, l, key]) => `<button type="button" class="icon-btn ${D.tool === k ? 'on' : ''}" data-dz-tool="${k}" title="${esc(tr(l))} (${key})">${icon(ic)}</button>`).join('')}
          <button type="button" class="icon-btn" id="dzImg" title="${tr('Importer une image')}">${icon('image')}</button>
          <button type="button" class="icon-btn" id="dzIcon" title="${tr('Icônes')}">${icon('star2')}</button></div>
        <span class="sep"></span>
        <button type="button" class="icon-btn" id="dzUndo" title="${tr('Annuler')} (Ctrl+Z)">${icon('undo')}</button>
        <button type="button" class="icon-btn" id="dzRedo" title="${tr('Rétablir')} (Ctrl+Maj+Z)">${icon('redo')}</button>
        <span class="sep"></span>
        <button type="button" class="icon-btn" id="dzZoomOut" title="${tr('Dézoomer')} (Ctrl −)">${icon('zoomout')}</button>
        <button type="button" class="dz-zoom" id="dzZoomVal" title="${tr('Zoom à 100 %')} (Ctrl+1)">${Math.round(D.zoom * 100)} %</button>
        <button type="button" class="icon-btn" id="dzZoomIn" title="${tr('Zoomer')} (Ctrl +)">${icon('zoomin')}</button>
        <button type="button" class="icon-btn" id="dzFit" title="${tr('Tout afficher')} (Ctrl+0)">${icon('fit')}</button>
        <button type="button" class="icon-btn ${D.grid ? 'on' : ''}" id="dzGrid" title="${tr('Grille de 8 px')}">${icon('grid')}</button>
        <button type="button" class="icon-btn ${D.snap ? 'on' : ''}" id="dzSnap" title="${tr('Repères magnétiques')}">${icon('magnet')}</button>
        <span class="spacer"></span>
        <span class="dz-saved muted" id="dzSaved">${D.saved ? tr('Enregistré') : tr('Modifications en cours…')}</span>
        <button type="button" class="btn sm primary" id="dzLancer" title="${tr('Essayer les écrans comme une vraie application')}">${icon('play')} ${tr('Lancer')}</button>
        <button type="button" class="btn sm" id="dzToCode" title="${tr('HTML/CSS responsive dans le projet, avec aperçu')}" aria-label="${tr('Transformer en code')}">${icon('code')} <span>${tr('Transformer en code')}</span></button>
        <button type="button" class="btn sm" id="dzFromCode" title="${tr('Une page HTML du projet devient une toile modifiable')}" aria-label="${tr('Importer depuis le code')}">${icon('upload')} <span>${tr('Importer depuis le code')}</span></button>
        <button type="button" class="btn sm" id="dzExport" title="${tr('Exporter')}" aria-label="${tr('Exporter')}">${icon('download')} <span>${tr('Exporter')}</span></button>
        ${D.opts?.design ? '' : `<button type="button" class="icon-btn" id="dzWide" title="${tr('Afficher ou masquer la discussion du Studio')}">${icon('expand')}</button>`}
      </div>
      <div class="dz-main ${D.split ? 'has-split' : ''}">
        <aside class="dz-left"><nav class="dz-tabs">${[['layers', 'layers', nt('Calques')], ['styles', 'palette', nt('Styles')], ['comps', 'component', nt('Composants')]].map(([k, ic, l]) => `<button type="button" data-dz-left="${k}" class="${D.left === k ? 'on' : ''}" title="${esc(tr(l))}">${icon(ic)}<span>${esc(tr(l))}</span></button>`).join('')}</nav><div class="dz-lbody" id="dzLeft"></div></aside>
        <div class="dz-stage" id="dzStage" tabindex="0"><svg class="dz-svg" id="dzSvg"><defs id="dzDefs"></defs><g id="dzWorld"></g><g id="dzOver"></g></svg>
          <textarea class="dz-textedit" id="dzTextEdit" hidden spellcheck="false"></textarea>
          <div class="dz-hint" id="dzHint"></div></div>
        ${D.split ? `<div class="dz-split"><div class="dz-split-bar"><b>${icon('eye')} ${esc(D.split.file)}</b><span class="spacer"></span>
          <button type="button" class="icon-btn" id="dzSplitReload" title="${tr('Recharger')}">${icon('refresh')}</button>
          <button type="button" class="icon-btn" id="dzSplitOpen" title="${tr('Ouvrir dans un onglet')}">${icon('external')}</button>
          <button type="button" class="icon-btn" id="dzSplitClose" title="${tr('Fermer l\'aperçu')}">${icon('x')}</button></div>
          <iframe id="dzSplitFrame" title="${tr('Aperçu du code')}" sandbox="allow-scripts allow-same-origin" src="${esc(D.split.url)}"></iframe></div>` : ''}
        <aside class="dz-right"><nav class="dz-tabs">${[['ai', 'sparkles', nt('IA')], ['props', 'sliders', nt('Propriétés')], ['versions', 'clock', nt('Versions')]].map(([k, ic, l]) => `<button type="button" data-dz-right="${k}" class="${D.right === k ? 'on' : ''}">${icon(ic)}<span>${esc(tr(l))}</span></button>`).join('')}</nav><div class="dz-rbody" id="dzRight"></div></aside>
      </div><input type="file" id="dzFile" accept="image/png,image/jpeg,image/gif,image/webp,image/svg+xml" hidden></div>`;
    draw(); renderLeft(); renderRight();
  }

  // ── dessin de la toile ──
  function draw() {
    const world = q('#dzWorld'); if (!world) return;
    index();
    const defs = defsCtx('w');
    let html = '';
    if (D.grid && D.zoom >= .35) {
      const g = 8 * D.zoom;
      html += `<defs><pattern id="dzGridPat" width="${g}" height="${g}" patternUnits="userSpaceOnUse" x="${D.pan.x}" y="${D.pan.y}"><path d="M ${g} 0 L 0 0 0 ${g}" class="dz-gridline"/></pattern></defs>`;
    }
    for (const f of D.doc.frames) {
      const bg = paintSvg(f.fill, defs);
      const clip = f.clip === false ? '' : ` clip-path="url(#${addDef(defs, `<clipPath id="@ID"><rect width="${f.w}" height="${f.h}"/></clipPath>`, 'f')})"`;
      html += `<g data-frame="${esc(f.id)}" transform="translate(${f.x} ${f.y})"><rect class="dz-frame-bg" data-frame-bg="${esc(f.id)}" width="${f.w}" height="${f.h}" fill="${bg}"/><g${clip}>${f.children.map((n) => nodeSvg(n, defs)).join('')}</g></g>`;
    }
    q('#dzDefs').innerHTML = defs.items.join('');
    world.setAttribute('transform', `translate(${D.pan.x} ${D.pan.y}) scale(${D.zoom})`);
    world.innerHTML = html.replace(/<defs>.*?<\/defs>/, '');
    const svg = q('#dzSvg');
    svg.style.backgroundImage = '';
    const gp = html.match(/<defs>(.*?)<\/defs>/);
    q('#dzDefs').insertAdjacentHTML('beforeend', gp ? gp[1] : '');
    svg.classList.toggle('grid-on', !!gp);
    overlay();
  }
  const toScreen = (x, y) => ({ x: D.pan.x + x * D.zoom, y: D.pan.y + y * D.zoom });
  function worldBox(id) {  // boîte d'un élément ou d'un cadre en coordonnées de la toile
    const e = D.idx.get(id); if (!e) return null;
    const n = e.node;
    if (n.type === 'frame') return { x: n.x, y: n.y, w: n.w, h: n.h };
    return { x: e.frame.x + n.x, y: e.frame.y + n.y, w: n.w, h: n.h };
  }
  function titreCadre(f) {   // jamais plus large que son cadre : les titres voisins ne se chevauchent pas
    const place = Math.max(f.w * D.zoom + 12, 14), tout = `${f.name} · ${f.w} × ${f.h}`, large = (s) => textWidth(s, 13);
    if (large(tout) <= place) return tout;
    let s = f.name; if (large(s) <= place) return s;
    while (s && large(s + '…') > place) s = s.slice(0, -1);
    return s ? s + '…' : '';
  }
  function overlay() {
    const o = q('#dzOver'); if (!o) return;
    let s = '';
    if (D.grid && q('#dzSvg').classList.contains('grid-on')) s += `<rect width="100%" height="100%" fill="url(#dzGridPat)" pointer-events="none"/>`;
    for (const f of D.doc.frames) {  // noms des cadres (cliquables)
      const p = toScreen(f.x, f.y);
      s += `<text class="dz-flabel ${D.sel.includes(f.id) ? 'on' : ''}" data-flabel="${esc(f.id)}" x="${p.x}" y="${p.y - 7}">${esc(titreCadre(f))}</text>`;
    }
    for (const id of D.sel) {
      const b = worldBox(id); if (!b) continue;
      const p = toScreen(b.x, b.y);
      s += `<rect class="dz-selbox" x="${p.x}" y="${p.y}" width="${b.w * D.zoom}" height="${b.h * D.zoom}"/>`;
    }
    const sb = selBox();
    if (sb && !D.editing) {
      const p = toScreen(sb.x, sb.y), w = sb.w * D.zoom, h = sb.h * D.zoom;
      if (D.sel.length > 1) s += `<rect class="dz-selbox multi" x="${p.x}" y="${p.y}" width="${w}" height="${h}"/>`;
      const hs = [['nw', 0, 0], ['n', .5, 0], ['ne', 1, 0], ['e', 1, .5], ['se', 1, 1], ['s', .5, 1], ['sw', 0, 1], ['w', 0, .5]];
      if (!(D.sel.length === 1 && get(D.sel[0])?.locked)) s += hs.map(([k, fx, fy]) => `<rect class="dz-handle" data-handle="${k}" x="${p.x + fx * w - 4}" y="${p.y + fy * h - 4}" width="8" height="8"/>`).join('');
      s += `<text class="dz-size" x="${p.x + w / 2}" y="${p.y + h + 16}">${Math.round(sb.w)} × ${Math.round(sb.h)}</text>`;
    }
    for (const g of D.guides) {
      const a = toScreen(g.x1, g.y1), b = toScreen(g.x2, g.y2);
      s += `<line class="dz-guide" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/>`;
    }
    if (D.marquee) { const m = D.marquee; s += `<rect class="dz-marquee" x="${Math.min(m.x0, m.x1)}" y="${Math.min(m.y0, m.y1)}" width="${Math.abs(m.x1 - m.x0)}" height="${Math.abs(m.y1 - m.y0)}"/>`; }
    o.innerHTML = s;
    const zv = q('#dzZoomVal'); if (zv) zv.textContent = Math.round(D.zoom * 100) + ' %';
  }
  function selBox() {
    const bs = D.sel.map(worldBox).filter(Boolean);
    return bs.length ? bbox(bs) : null;
  }
  function fit() {
    const st = q('#dzStage'); if (!st || !D.doc.frames.length) return;
    const b = bbox(D.doc.frames), W = st.clientWidth || 800, H = st.clientHeight || 600;
    D.zoom = Math.max(.05, Math.min(2, Math.min((W - 80) / (b.w || 1), (H - 80) / (b.h || 1))));
    D.pan = { x: (W - b.w * D.zoom) / 2 - b.x * D.zoom, y: (H - b.h * D.zoom) / 2 - b.y * D.zoom + 8 };
    draw();
  }
  function zoomAt(z, cx, cy) {
    const st = q('#dzStage'); if (!st) return;
    cx ??= st.clientWidth / 2; cy ??= st.clientHeight / 2;
    z = Math.max(.05, Math.min(8, z));
    D.pan = { x: cx - (cx - D.pan.x) * z / D.zoom, y: cy - (cy - D.pan.y) * z / D.zoom }; D.zoom = z; draw();
  }

  // ── historique, enregistrement ──
  function snapshot() { D.hist.push(JSON.stringify(D.doc)); if (D.hist.length > 120) D.hist.shift(); D.fut = []; }
  function changed({ redraw = true, panels = true } = {}) {
    fixGroupsAll(); if (redraw) draw(); if (panels) { renderLeft(); if (D.right === 'props') renderRight(); }
    D.saved = false; const s = q('#dzSaved'); if (s) s.textContent = tr('Modifications en cours…');
    clearTimeout(D.saveT); D.saveT = setTimeout(() => save(), 900);
  }
  function fixGroupsAll() { for (const f of D.doc.frames) fixGroups(f.children); }
  async function save(version = null) {
    clearTimeout(D.saveT); D.saveT = 0;
    if (!D.doc || !D.file) return;
    try {
      const r = await api('/api/design/save', { json: J({ file: D.file, doc: D.doc, version }) });
      D.saved = true; const s = q('#dzSaved'); if (s) s.textContent = tr('Enregistré');
      if (r.issues?.length) console.warn('Design :', r.issues);
      if (version && D.right === 'versions') renderRight();
    } catch (e) { toast(e.message, { error: true }); }
  }
  function flushSave() { if (D.saveT) save(); }
  function undo() { if (!D.hist.length) return; D.fut.push(JSON.stringify(D.doc)); D.doc = JSON.parse(D.hist.pop()); D.sel = D.sel.filter((id) => findIn(id)); changed(); }
  function redo() { if (!D.fut.length) return; D.hist.push(JSON.stringify(D.doc)); D.doc = JSON.parse(D.fut.pop()); changed(); }
  function findIn(id) { index(); return D.idx.has(id); }

  // ── sélection ──
  function select(ids, add = false) {
    ids = ids.filter(Boolean);
    D.sel = add ? [...new Set([...D.sel.filter((x) => !ids.includes(x) || ids.length > 1), ...ids.filter((x) => !(D.sel.includes(x) && ids.length === 1))])] : ids;
    if (D.sel.length) D.frameId = D.idx.get(D.sel[0])?.frame.id || D.frameId;
    overlay(); renderLeft(); if (D.right === 'props' || (D.sel.length && D.right !== 'ai' && D.right !== 'versions')) renderRight();
    else if (D.right === 'ai') { const sc = q('#dzAiScope'); if (sc) sc.outerHTML = scopeHTML(); }
  }
  function pickTarget(el) {  // élément cliqué → id à sélectionner (le groupe de premier niveau, sauf si on est entré dans le groupe)
    let e = el.closest('[data-id]');
    while (e && !D.idx.has(e.dataset.id)) e = e.parentElement?.closest('[data-id]');
    if (!e) return null;
    const ent = D.idx.get(e.dataset.id);
    const chain = [...ent.parents, ent.node];
    const si = D.scope ? chain.findIndex((n) => n.id === D.scope) : -1;
    const n = chain[si + 1] || ent.node;
    return n.locked ? null : n.id;
  }
  const curFrame = () => D.doc.frames.find((f) => f.id === D.frameId) || D.idx.get(D.sel[0])?.frame || D.doc.frames[0];
  function frameAt(wx, wy) { return [...D.doc.frames].reverse().find((f) => wx >= f.x && wy >= f.y && wx <= f.x + f.w && wy <= f.y + f.h); }
  function worldPt(ev) { const r = q('#dzSvg').getBoundingClientRect(); return { sx: ev.clientX - r.left, sy: ev.clientY - r.top, x: (ev.clientX - r.left - D.pan.x) / D.zoom, y: (ev.clientY - r.top - D.pan.y) / D.zoom }; }

  // ── repères magnétiques ──
  function snapMove(dx, dy, ids) {
    D.guides = [];
    const moving = bbox(ids.map((id) => worldBox(id)).filter(Boolean));
    if (!moving) return { dx, dy };
    const m = { ...moving, x: moving.x + dx, y: moving.y + dy };
    if (!D.snap) return D.grid ? { dx: Math.round(m.x / 8) * 8 - moving.x, dy: Math.round(m.y / 8) * 8 - moving.y } : { dx, dy };
    const f = D.idx.get(ids[0])?.frame;
    const others = [];
    if (f && D.idx.get(ids[0]).node.type !== 'frame') {
      others.push({ x: f.x, y: f.y, w: f.w, h: f.h });
      for (const n of f.children) if (!ids.includes(n.id) && !n.hidden) others.push({ x: f.x + n.x, y: f.y + n.y, w: n.w, h: n.h });
    } else for (const fr of D.doc.frames) if (!ids.includes(fr.id)) others.push(fr);
    const th = 6 / D.zoom;
    const xs = [m.x, m.x + m.w / 2, m.x + m.w], ys = [m.y, m.y + m.h / 2, m.y + m.h];
    let bx = null, by = null;
    for (const o of others) {
      for (const ox of [o.x, o.x + o.w / 2, o.x + o.w]) for (const mx of xs) { const d = ox - mx; if (Math.abs(d) < th && (!bx || Math.abs(d) < Math.abs(bx.d))) bx = { d, x: ox, o }; }
      for (const oy of [o.y, o.y + o.h / 2, o.y + o.h]) for (const my of ys) { const d = oy - my; if (Math.abs(d) < th && (!by || Math.abs(d) < Math.abs(by.d))) by = { d, y: oy, o }; }
    }
    if (bx) { dx += bx.d; D.guides.push({ x1: bx.x, y1: Math.min(m.y, bx.o.y), x2: bx.x, y2: Math.max(m.y + m.h, bx.o.y + bx.o.h) }); }
    else if (D.grid) dx = Math.round(m.x / 8) * 8 - moving.x;
    if (by) { dy += by.d; D.guides.push({ x1: Math.min(m.x, by.o.x), y1: by.y, x2: Math.max(m.x + m.w, by.o.x + by.o.w), y2: by.y }); }
    else if (D.grid) dy = Math.round(m.y / 8) * 8 - moving.y;
    return { dx, dy };
  }

  // ── transformations ──
  function moveNode(n, dx, dy) { n.x = r2(n.x + dx); n.y = r2(n.y + dy); if (n.children) n.children.forEach((k) => moveNode(k, dx, dy)); }
  function scaleNode(n, ox, oy, sx, sy, fontToo) {
    n.x = r2(ox + (n.x - ox) * sx); n.y = r2(oy + (n.y - oy) * sy); n.w = r2(Math.max(1, n.w * sx)); n.h = r2(Math.max(n.type === 'line' ? 0 : 1, n.h * sy));
    if (n.type === 'text') { if (fontToo) n.fontSize = r2(n.fontSize * Math.min(sx, sy)); n.h = textHeight(resolve(n)); }
    if (n.children) n.children.forEach((k) => scaleNode(k, ox, oy, sx, sy, fontToo));
  }
  function frameLocal(f, n) { return { ...n, x: n.x - f.x, y: n.y - f.y }; }

  // ── souris ──
  function onDown(ev) {
    if (ev.button === 1 || D.tool === 'hand' || D.space) { D.drag = { kind: 'pan', sx: ev.clientX, sy: ev.clientY, pan: { ...D.pan } }; ev.preventDefault(); return; }
    if (ev.button !== 0) return;
    commitText();
    const pt = worldPt(ev);
    q('#dzStage').focus({ preventScroll: true });
    const handle = ev.target.dataset?.handle;
    if (handle) { const sb = selBox(); snapshot(); D.drag = { kind: 'resize', handle, start: pt, box: sb, orig: clone(D.sel.map((id) => get(id))), frames: D.sel.map((id) => D.idx.get(id).frame) }; return; }
    if (D.tool !== 'select') {
      const f = D.tool === 'frame' ? null : frameAt(pt.x, pt.y) || curFrame();
      if (D.tool !== 'frame' && !f) return toast(tr('Crée d\'abord un cadre.'));
      D.drag = { kind: 'create', tool: D.tool, start: pt, frame: f, cur: pt }; return;
    }
    const fl = ev.target.dataset?.flabel;
    const id = fl || pickTarget(ev.target);
    if (id) {
      if (!D.sel.includes(id) || ev.shiftKey) select([id], ev.shiftKey);
      if (!D.sel.length) return;
      snapshot();
      D.drag = { kind: 'move', start: pt, ids: [...D.sel], moved: false, orig: new Map(D.sel.map((i) => [i, clone(get(i))])) };
      return;
    }
    if (!ev.shiftKey) select([]);
    D.drag = { kind: 'marquee', start: pt }; D.marquee = { x0: pt.sx, y0: pt.sy, x1: pt.sx, y1: pt.sy };
  }
  function onMove(ev) {
    const d = D.drag; if (!d) return;
    if (d.kind === 'pan') { D.pan = { x: d.pan.x + ev.clientX - d.sx, y: d.pan.y + ev.clientY - d.sy }; draw(); return; }
    const pt = worldPt(ev);
    if (d.kind === 'move') {
      let dx = pt.x - d.start.x, dy = pt.y - d.start.y;
      if (!d.moved && Math.hypot(dx, dy) * D.zoom < 3) return;
      d.moved = true;
      if (ev.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
      ({ dx, dy } = snapMove(dx, dy, d.ids));
      for (const id of d.ids) { const n = get(id), o = d.orig.get(id); moveNode(n, dx - (n.x - o.x), dy - (n.y - o.y)); }
      draw(); return;
    }
    if (d.kind === 'resize') {
      const b = d.box, h = d.handle;
      let x0 = b.x, y0 = b.y, x1 = b.x + b.w, y1 = b.y + b.h;
      const gx = (v) => (D.grid && !ev.altKey ? Math.round(v / 8) * 8 : v);
      if (h.includes('w')) x0 = Math.min(gx(pt.x), x1 - 1); if (h.includes('e')) x1 = Math.max(gx(pt.x), x0 + 1);
      if (h.includes('n')) y0 = Math.min(gx(pt.y), y1 - 1); if (h.includes('s')) y1 = Math.max(gx(pt.y), y0 + 1);
      let sx = (x1 - x0) / (b.w || 1), sy = (y1 - y0) / (b.h || 1);
      if (ev.shiftKey && h.length === 2) { const s = Math.max(sx, sy); sx = sy = s; if (h.includes('w')) x0 = x1 - b.w * s; if (h.includes('n')) y0 = y1 - b.h * s; }
      d.orig.forEach((o, i) => {
        const id = D.sel[i], n = get(id), f = d.frames[i];
        Object.assign(n, clone(o));
        if (n.type === 'frame') { n.x = r2(x0 + (o.x - b.x) * sx); n.y = r2(y0 + (o.y - b.y) * sy); n.w = r2(o.w * sx); n.h = r2(o.h * sy); n.preset = undefined; delete n.preset; return; }
        const ox = b.x - f.x, oy = b.y - f.y;
        scaleNode(n, ox, oy, sx, sy, ev.shiftKey && n.type !== 'text');
        moveNode(n, x0 - b.x, y0 - b.y);
        if (n.type === 'text' && h !== 'e' && h !== 'w' && D.sel.length === 1) { n.h = r2(Math.max(n.h, (y1 - y0))); }
      });
      draw(); return;
    }
    if (d.kind === 'create') { d.cur = pt; const b = rectOf(d.start, pt, ev.shiftKey); D.guides = []; D.marquee = null; const p = toScreen(b.x, b.y);
      q('#dzOver').insertAdjacentHTML('beforeend', ''); overlay(); q('#dzOver').insertAdjacentHTML('beforeend', `<rect class="dz-creating" x="${p.x}" y="${p.y}" width="${b.w * D.zoom}" height="${b.h * D.zoom}"/>`); return; }
    if (d.kind === 'marquee') { D.marquee.x1 = pt.sx; D.marquee.y1 = pt.sy; overlay(); }
  }
  function rectOf(a, b, square) {
    let w = b.x - a.x, h = b.y - a.y;
    if (square) { const s = Math.max(Math.abs(w), Math.abs(h)); w = Math.sign(w || 1) * s; h = Math.sign(h || 1) * s; }
    const g = (v) => (D.grid ? Math.round(v / 8) * 8 : r2(v));
    return { x: g(Math.min(a.x, a.x + w)), y: g(Math.min(a.y, a.y + h)), w: g(Math.abs(w)), h: g(Math.abs(h)), flip: w * h < 0 };
  }
  function onUp(ev) {
    const d = D.drag; D.drag = null; if (!d) return;
    D.guides = [];
    if (d.kind === 'pan') return;
    if (d.kind === 'move') { if (d.moved) changed(); else { D.hist.pop(); overlay(); } return; }
    if (d.kind === 'resize') { changed(); return; }
    if (d.kind === 'marquee') {
      const m = D.marquee; D.marquee = null;
      const a = { x: (Math.min(m.x0, m.x1) - D.pan.x) / D.zoom, y: (Math.min(m.y0, m.y1) - D.pan.y) / D.zoom, w: Math.abs(m.x1 - m.x0) / D.zoom, h: Math.abs(m.y1 - m.y0) / D.zoom };
      if (a.w * D.zoom < 4 && a.h * D.zoom < 4) { overlay(); return; }
      const hit = [];
      for (const f of D.doc.frames) for (const n of f.children) { const b = { x: f.x + n.x, y: f.y + n.y, w: n.w, h: n.h };
        if (!n.locked && !n.hidden && b.x >= a.x && b.y >= a.y && b.x + b.w <= a.x + a.w && b.y + b.h <= a.y + a.h) hit.push(n.id); }
      select(hit, ev.shiftKey); return;
    }
    if (d.kind === 'create') {
      const b = rectOf(d.start, d.cur, ev.shiftKey), small = b.w * D.zoom < 4 && b.h * D.zoom < 4;
      snapshot();
      if (d.tool === 'frame') {
        const f = { id: uid('f'), type: 'frame', name: tr('Cadre'), x: b.x, y: b.y, w: small ? 1440 : b.w, h: small ? 1024 : b.h, fill: '#ffffff', children: [] };
        D.doc.frames.push(f); D.tool = 'select'; changed(); renderEditorBar(); select([f.id]); return;
      }
      const f = d.frame, loc = frameLocal(f, b);
      let n;
      if (d.tool === 'text') {
        n = { id: uid(), type: 'text', name: tr('Texte'), x: loc.x, y: loc.y, w: small ? 240 : loc.w, text: tr('Texte'), fontSize: 24, fontWeight: 400, fontFamily: 'Inter', fill: '#1b1a2e', align: 'left', lineHeight: 1.25 };
        n.h = textHeight(n);
      } else if (d.tool === 'line') {
        n = { id: uid(), type: 'line', name: tr('Ligne'), x: loc.x, y: loc.y, w: small ? 200 : loc.w, h: small ? 0 : loc.h, stroke: '#1b1a2e', strokeWidth: 2, ...(b.flip ? { flip: true } : {}) };
      } else {
        n = { id: uid(), type: d.tool, name: tr(TYPE_NAMES[d.tool]), x: loc.x, y: loc.y, w: small ? 160 : loc.w, h: small ? 160 : loc.h, fill: '#d9d8cc' };
      }
      f.children.push(n); D.frameId = f.id; D.tool = 'select'; changed(); renderEditorBar(); select([n.id]);
      if (n.type === 'text') editText(n.id, true);
    }
  }
  function onWheel(ev) {
    ev.preventDefault();
    const r = q('#dzSvg').getBoundingClientRect();
    if (ev.ctrlKey || ev.metaKey) zoomAt(D.zoom * Math.exp(-ev.deltaY * 0.0015), ev.clientX - r.left, ev.clientY - r.top);
    else { D.pan = { x: D.pan.x - (ev.shiftKey ? ev.deltaY : ev.deltaX), y: D.pan.y - (ev.shiftKey ? 0 : ev.deltaY) }; draw(); }
  }
  function onDbl(ev) {
    const id = pickTarget(ev.target); if (!id) return;
    const n = get(id);
    if (n.type === 'group') { D.scope = id; const inner = ev.target.closest('[data-id]'); const sub = pickTarget(inner); select([sub || id]); return; }
    if (n.type === 'text') editText(id);
    if (n.type === 'instance') toast(tr('Instance de composant : détache-la pour la modifier, ou modifie le composant.'));
  }

  // ── édition du texte sur la toile ──
  function editText(id, selectAll = false) {
    const n = get(id); if (!n || n.type !== 'text') return;
    const ta = q('#dzTextEdit'), b = worldBox(id), p = toScreen(b.x, b.y), rn = resolve(n);
    D.editing = id;
    Object.assign(ta.style, { left: p.x + 'px', top: p.y + 'px', width: Math.max(40, b.w * D.zoom + 4) + 'px', minHeight: b.h * D.zoom + 'px',
      fontSize: rn.fontSize * D.zoom + 'px', fontFamily: (D.meta.fonts[rn.fontFamily] || D.meta.fonts.Inter).stack, fontWeight: rn.fontWeight, lineHeight: rn.lineHeight,
      textAlign: rn.align, color: typeof rn.fill === 'string' ? rn.fill : '#1b1a2e', letterSpacing: (rn.letterSpacing || 0) * D.zoom + 'px', textTransform: rn.transform || 'none' });
    ta.value = n.text; ta.hidden = false; ta.focus(); if (selectAll) ta.select();
    overlay();
  }
  function commitText() {
    const ta = q('#dzTextEdit'); if (!D.editing || !ta) return;
    const n = get(D.editing); D.editing = null; ta.hidden = true;
    if (n && ta.value !== n.text) { snapshot(); n.text = ta.value || ' '; n.h = textHeight(resolve(n)); changed(); } else overlay();
  }

  // ── opérations ──
  function selNodes() { return D.sel.map((id) => get(id)).filter((n) => n && n.type !== 'frame'); }
  function removeSel() {
    if (!D.sel.length) return; snapshot();
    for (const id of D.sel) { const e = D.idx.get(id); if (!e) continue; const i = e.list.indexOf(e.node); if (i >= 0) e.list.splice(i, 1); }
    D.sel = []; changed();
  }
  function reid(n) { n.id = uid(n.type === 'frame' ? 'f' : 'n'); (n.children || []).forEach(reid); return n; }
  function copy(cut = false) {
    if (!D.sel.length) return;
    D.clip = { nodes: clone(D.sel.map((id) => get(id))), frames: D.sel.map((id) => get(id)?.type === 'frame') };
    try { navigator.clipboard?.writeText('seydam-design:' + JSON.stringify(D.clip.nodes)); } catch {}
    if (cut) removeSel();
  }
  function paste(nodes = D.clip?.nodes) {
    if (!nodes?.length) return; snapshot();
    const f = curFrame(), ids = [];
    for (const raw of clone(nodes)) {
      const n = reid(raw);
      if (n.type === 'frame') { n.x += n.w + 120; D.doc.frames.push(n); }
      else if (f) { moveNode(n, 16, 16); f.children.push(n); }
      ids.push(n.id);
    }
    if (D.clip) D.clip.nodes = clone(D.sel.length ? nodes.map((n) => { const c = clone(n); if (c.type !== 'frame') moveNode(c, 16, 16); return c; }) : nodes);
    changed(); select(ids);
  }
  function duplicate() { if (!D.sel.length) return; const nodes = clone(D.sel.map((id) => get(id))); snapshot();
    const ids = [];
    for (const id of D.sel) { const e = D.idx.get(id), n = reid(clone(e.node)); if (n.type === 'frame') n.x += n.w + 120; else moveNode(n, 16, 16); e.list.splice(e.list.indexOf(e.node) + 1, 0, n); ids.push(n.id); }
    changed(); select(ids); void nodes; }
  function group() {
    const ns = selNodes(); if (ns.length < 2) return;
    const list = D.idx.get(ns[0].id).list; if (!ns.every((n) => D.idx.get(n.id).list === list)) return toast(tr('Groupe impossible : les éléments ne sont pas au même niveau.'));
    snapshot();
    const idxs = ns.map((n) => list.indexOf(n)).sort((a, b) => a - b), kids = idxs.map((i) => list[i]);
    for (const i of idxs.reverse()) list.splice(i, 1);
    const g = { id: uid('g'), type: 'group', name: tr('Groupe'), ...bbox(kids), children: kids };
    list.splice(Math.min(...idxs), 0, g); changed(); select([g.id]);
  }
  function ungroup() {
    const gs = selNodes().filter((n) => n.type === 'group' || n.type === 'instance'); if (!gs.length) return; snapshot();
    const ids = [];
    for (let g of gs) { const e = D.idx.get(g.id), i = e.list.indexOf(g);
      if (g.type === 'instance') { const x = expand(g); x.children.forEach(reid); g = x; }
      e.list.splice(i, 1, ...g.children); ids.push(...g.children.map((k) => k.id)); }
    D.scope = null; changed(); select(ids);
  }
  function order(dir) {  // 1 : vers l'avant, -1 : vers l'arrière, 2 / -2 : premier / dernier plan
    if (!D.sel.length) return; snapshot();
    for (const id of (dir > 0 ? [...D.sel].reverse() : D.sel)) {
      const e = D.idx.get(id), l = e.list, i = l.indexOf(e.node); l.splice(i, 1);
      const j = dir === 2 ? l.length : dir === -2 ? 0 : Math.max(0, Math.min(l.length, i + dir)); l.splice(j, 0, e.node);
    }
    changed();
  }
  function align(kind) {
    const ns = selNodes(); if (!ns.length) return; snapshot();
    const f = D.idx.get(ns[0].id).frame;
    const ref = ns.length > 1 ? bbox(ns) : { x: 0, y: 0, w: f.w, h: f.h };
    for (const n of ns) {
      const dx = { l: ref.x - n.x, c: ref.x + ref.w / 2 - n.x - n.w / 2, r: ref.x + ref.w - n.x - n.w }[kind] ?? 0;
      const dy = { t: ref.y - n.y, m: ref.y + ref.h / 2 - n.y - n.h / 2, b: ref.y + ref.h - n.y - n.h }[kind] ?? 0;
      moveNode(n, dx, dy);
    }
    changed();
  }
  function distribute(axis) {
    const ns = selNodes(); if (ns.length < 3) return toast(tr('Sélectionne au moins trois éléments pour les répartir.'));
    snapshot();
    const k = axis === 'h' ? 'x' : 'y', s = axis === 'h' ? 'w' : 'h';
    const sorted = [...ns].sort((a, b) => a[k] - b[k]), first = sorted[0], last = sorted.at(-1);
    const total = sorted.reduce((a, n) => a + n[s], 0), gap = (last[k] + last[s] - first[k] - total) / (sorted.length - 1);
    let cur = first[k] + first[s] + gap;
    for (const n of sorted.slice(1, -1)) { moveNode(n, k === 'x' ? cur - n.x : 0, k === 'y' ? cur - n.y : 0); cur += n[s] + gap; }
    changed();
  }
  function nudge(dx, dy) { const ns = D.sel.map((id) => get(id)).filter(Boolean); if (!ns.length) return; snapshot(); ns.forEach((n) => moveNode(n, dx, dy)); changed({ panels: false }); if (D.right === 'props') renderRight(); }
  function makeComponent() {
    const ns = selNodes(); if (!ns.length) return; snapshot();
    const b = bbox(ns), list = D.idx.get(ns[0].id).list, i = Math.min(...ns.map((n) => list.indexOf(n)));
    const kids = clone(ns).map((n) => { moveNode(n, -b.x, -b.y); return n; });
    const c = { id: uid('k'), name: ns.length === 1 && ns[0].name ? ns[0].name : tr('Composant'), w: b.w || 1, h: b.h || 1, children: kids };
    D.doc.components.push(c);
    for (const n of ns) { const e = D.idx.get(n.id); e.list.splice(e.list.indexOf(n), 1); }
    const inst = { id: uid(), type: 'instance', ref: c.id, name: c.name, ...b };
    list.splice(Math.min(i, list.length), 0, inst);
    D.left = 'comps'; changed(); renderEditorBar(); select([inst.id]); toast(tr('Composant créé : ses instances suivent ses modifications.'));
  }
  function insertNode(n, f = curFrame()) {
    if (!f) return toast(tr('Crée d\'abord un cadre.'));
    snapshot(); n.x ??= r2((f.w - n.w) / 2); n.y ??= r2((f.h - n.h) / 2); f.children.push(n); changed(); select([n.id]);
  }
  async function readImage(file) {
    if (!/^image\/(png|jpeg|gif|webp|svg\+xml)$/.test(file.type)) return toast(tr('Image non prise en charge (PNG, JPEG, GIF, WebP ou SVG).'), { error: true });
    let src = await new Promise((res) => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(file); });
    const img = await new Promise((res) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => res(null); i.src = src; });
    let w = img?.naturalWidth || 400, h = img?.naturalHeight || 300;
    if (img && file.type !== 'image/svg+xml' && Math.max(w, h) > 2000) {  // les très grandes photos sont réduites (poids du document)
      const k = 2000 / Math.max(w, h), c = document.createElement('canvas'); c.width = Math.round(w * k); c.height = Math.round(h * k);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); src = c.toDataURL('image/jpeg', .88); w = c.width; h = c.height;
    }
    const f = curFrame(), sel = get(D.sel[0]);
    if (sel?.type === 'image') { snapshot(); sel.src = src; changed(); return; }  // remplit la zone d'image sélectionnée
    const k = f ? Math.min(1, (f.w * .6) / w, (f.h * .6) / h) : 1;
    insertNode({ id: uid(), type: 'image', name: file.name.replace(/\.\w+$/, '').slice(0, 60) || tr('Image'), w: r2(w * k), h: r2(h * k), src, fit: 'cover' }, f);
  }

  // ── panneau de gauche : calques, styles, composants ──
  function renderLeft() {
    const L = q('#dzLeft'); if (!L) return;
    $$('[data-dz-left]', D.host).forEach((b) => b.classList.toggle('on', b.dataset.dzLeft === D.left));
    if (D.left === 'layers') {
      const row = (n, depth) => `<div class="dz-layer ${D.sel.includes(n.id) ? 'on' : ''} ${n.hidden ? 'off' : ''}" data-dz-layer="${esc(n.id)}" style="padding-left:${8 + depth * 14}px">
          <span class="dz-ltype">${icon({ frame: 'frame', rect: 'square', ellipse: 'circle', line: 'slash', text: 'type', image: 'image', icon: 'star2', path: 'pencil', group: 'group', instance: 'component' }[n.type] || 'square')}</span>
          <span class="dz-lname" title="${tr('Double-clic pour renommer')}">${esc(n.name || (n.type === 'text' ? n.text.slice(0, 30) : tr(TYPE_NAMES[n.type])))}</span>
          ${n.type !== 'frame' ? `<button type="button" class="dz-lbtn" data-dz-lock="${esc(n.id)}" title="${n.locked ? tr('Déverrouiller') : tr('Verrouiller')}">${icon(n.locked ? 'lock' : 'unlock')}</button>
          <button type="button" class="dz-lbtn" data-dz-hide="${esc(n.id)}" title="${n.hidden ? tr('Afficher') : tr('Masquer')}">${icon(n.hidden ? 'eyeoff' : 'eye')}</button>` : ''}</div>`
        + (n.children && (n.type === 'frame' || D.sel.some((s) => D.idx.get(s)?.parents.some((p) => p.id === n.id)) || D.scope === n.id || D.sel.includes(n.id)) ? [...n.children].reverse().map((k) => row(k, depth + 1)).join('') : '');
      L.innerHTML = D.doc.frames.map((f) => row(f, 0)).join('') + `<button type="button" class="btn ghost sm dz-addframe" id="dzAddFrame">${icon('plus')} ${tr('Ajouter un cadre')}</button>`;
    } else if (D.left === 'styles') {
      const st = D.doc.styles;
      L.innerHTML = `<h4>${tr('Couleurs')} <button type="button" class="dz-lbtn" id="dzAddColor" title="${tr('Nouvelle couleur (depuis la sélection)')}">${icon('plus')}</button></h4>
        ${st.colors.map((c) => `<div class="dz-style"><button type="button" class="dz-swatch" style="background:${esc(c.value)}" data-dz-apply-color="${esc(c.id)}" title="${tr('Appliquer à la sélection')}"></button>
          <input value="${esc(c.name)}" data-dz-cname="${esc(c.id)}" aria-label="${tr('Nom')}"><input type="color" value="${hex6(c.value)}" data-dz-cval="${esc(c.id)}" aria-label="${tr('Couleur')}">
          <button type="button" class="dz-lbtn" data-dz-cdel="${esc(c.id)}" title="${tr('Supprimer')}">${icon('x')}</button></div>`).join('') || `<p class="fine muted">${tr('Les couleurs partagées se mettent à jour partout où elles sont utilisées.')}</p>`}
        <h4>${tr('Typographies')} <button type="button" class="dz-lbtn" id="dzAddText" title="${tr('Nouveau style de texte (depuis le texte sélectionné)')}">${icon('plus')}</button></h4>
        ${st.texts.map((t) => `<div class="dz-style"><button type="button" class="dz-tsample" style="font-family:${esc((D.meta.fonts[t.fontFamily] || D.meta.fonts.Inter).stack)};font-weight:${t.fontWeight}" data-dz-apply-text="${esc(t.id)}" title="${tr('Appliquer aux textes sélectionnés')}">Aa</button>
          <input value="${esc(t.name)}" data-dz-tname="${esc(t.id)}" aria-label="${tr('Nom')}"><small>${esc(t.fontFamily)} ${t.fontSize}</small>
          <button type="button" class="dz-lbtn" data-dz-tdel="${esc(t.id)}" title="${tr('Supprimer')}">${icon('x')}</button></div>`).join('') || `<p class="fine muted">${tr('Sélectionne un texte puis + pour en faire un style réutilisable.')}</p>`}`;
    } else {
      L.innerHTML = `<p class="fine muted">${tr('Un composant se réutilise : ses instances suivent ses modifications.')}</p>
        <button type="button" class="btn sm" id="dzMakeComp" ${selNodes().length ? '' : 'disabled'}>${icon('component')} ${tr('Créer depuis la sélection')}</button>
        ${D.doc.components.map((c) => `<div class="dz-comp"><div class="dz-thumb">${frameSvg({ ...c, fill: 'transparent' }, 'k' + c.id)}</div><input value="${esc(c.name)}" data-dz-kname="${esc(c.id)}" aria-label="${tr('Nom')}">
          <button type="button" class="btn ghost sm" data-dz-kins="${esc(c.id)}">${icon('plus')} ${tr('Insérer')}</button>
          <button type="button" class="btn ghost sm" data-dz-kupd="${esc(c.id)}" title="${tr('Remplace le contenu du composant par la sélection')}">${tr('Mettre à jour')}</button></div>`).join('')}`;
    }
  }
  const hex6 = (c) => { if (typeof c !== 'string') return '#000000'; if (/^#[0-9a-f]{6}/i.test(c)) return c.slice(0, 7); if (/^#[0-9a-f]{3}$/i.test(c)) return '#' + [...c.slice(1)].map((x) => x + x).join('');
    const m = c.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/); return m ? '#' + m.slice(1, 4).map((v) => (+v).toString(16).padStart(2, '0')).join('') : '#000000'; };

  // ── panneau de droite : IA, propriétés, versions ──
  function renderRight() {
    const R = q('#dzRight'); if (!R) return;
    $$('[data-dz-right]', D.host).forEach((b) => b.classList.toggle('on', b.dataset.dzRight === D.right));
    if (D.right === 'props') R.innerHTML = propsHTML();
    else if (D.right === 'versions') { R.innerHTML = `<p class="muted"><span class="spin"></span></p>`; loadVersions(); }
    else R.innerHTML = isFree() ? freeHTML() : projectHTML();
    if (D.right === 'ai') { const log = q('#dzChat'); if (log) log.scrollTop = log.scrollHeight; }
  }
  const num = (k, v, l, step = 1) => `<label class="dz-num"><span>${l}</span><input type="number" step="${step}" value="${v ?? ''}" data-dz-prop="${k}"></label>`;
  function colorField(k, v, label) {
    if (v && typeof v === 'object') return `<div class="dz-field"><span>${label}</span><div class="dz-grad"><input type="color" value="${hex6(v.stops[0].color)}" data-dz-gstop="0" data-dz-gkey="${k}"><input type="color" value="${hex6(v.stops.at(-1).color)}" data-dz-gstop="1" data-dz-gkey="${k}">
      <input type="number" value="${v.angle ?? 180}" data-dz-gangle="${k}" title="${tr('Angle')}"><button type="button" class="dz-lbtn" data-dz-solid="${k}" title="${tr('Couleur unie')}">${icon('square')}</button></div></div>`;
    return `<div class="dz-field"><span>${label}</span><div class="dz-color"><input type="color" value="${hex6(v)}" data-dz-color="${k}" ${v ? '' : 'class="none"'}><input value="${esc(v || '')}" placeholder="${tr('aucun')}" data-dz-ctext="${k}">
      ${k === 'fill' ? `<button type="button" class="dz-lbtn" data-dz-gradient="${k}" title="${tr('Dégradé')}">${icon('palette')}</button>` : ''}</div></div>`;
  }
  function propsHTML() {
    const ns = D.sel.map((id) => get(id)).filter(Boolean);
    const alignBar = `<div class="dz-align">${[['l', 'alL'], ['c', 'alC'], ['r', 'alR'], ['t', 'alT'], ['m', 'alM'], ['b', 'alB']].map(([k, ic]) => `<button type="button" class="icon-btn" data-dz-align="${k}" title="${esc(tr({ l: nt('Aligner à gauche'), c: nt('Centrer horizontalement'), r: nt('Aligner à droite'), t: nt('Aligner en haut'), m: nt('Centrer verticalement'), b: nt('Aligner en bas') }[k]))}">${icon(ic)}</button>`).join('')}
      <button type="button" class="icon-btn" data-dz-dist="h" title="${tr('Répartir horizontalement')}">${icon('disH')}</button><button type="button" class="icon-btn" data-dz-dist="v" title="${tr('Répartir verticalement')}">${icon('disV')}</button></div>`;
    if (!ns.length) return `<p class="muted fine">${tr('Sélectionne un élément pour voir ses propriétés. Double-clic sur un texte pour l\'écrire, sur un groupe pour y entrer.')}</p>
      <h4>${tr('Raccourcis')}</h4><p class="fine dz-keys">V R O L T F H · Ctrl+Z / Ctrl+Maj+Z · Ctrl+C / X / V / D · Ctrl+G / Ctrl+Maj+G · Ctrl+] / [ · ${tr('flèches (Maj : 10 px)')} · Ctrl+0 · ${tr('Espace + glisser')} · Ctrl+S</p>`;
    if (ns.length > 1) return `<h4>${tr('{n} éléments', { n: ns.length })}</h4>${alignBar}
      <div class="dz-acts"><button type="button" class="btn sm" id="dzGroup">${icon('group')} ${tr('Grouper')}</button><button type="button" class="btn sm" id="dzMakeComp">${icon('component')} ${tr('Composant')}</button>
      <button type="button" class="btn sm danger" id="dzDelete">${icon('trash')} ${tr('Supprimer')}</button></div>`;
    const n = ns[0], rn = resolve(n), t = n.type;
    if (t === 'frame') return `<h4>${icon('frame')} ${tr('Cadre')}</h4><label class="dz-field"><span>${tr('Nom')}</span><input value="${esc(n.name)}" data-dz-prop="name" data-text></label>
      <label class="dz-field"><span>${tr('Format')}</span><select data-dz-preset><option value="">${tr('Personnalisé')}</option>${presetOptions(n.preset || '')}</select></label>
      <div class="dz-grid2">${num('x', n.x, 'X')}${num('y', n.y, 'Y')}${num('w', n.w, 'L')}${num('h', n.h, 'H')}</div>${colorField('fill', n.fill, tr('Fond'))}
      <div class="dz-acts"><button type="button" class="btn sm" id="dzDup">${icon('copy')} ${tr('Dupliquer')}</button><button type="button" class="btn sm danger" id="dzDelete">${icon('trash')} ${tr('Supprimer')}</button></div>`;
    const styleSel = (kind) => kind === 'color' ? `<label class="dz-field"><span>${tr('Style de couleur')}</span><select data-dz-fillstyle><option value="">—</option>${D.doc.styles.colors.map((c) => `<option value="${esc(c.id)}" ${n.fillStyle === c.id ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></label>`
      : `<label class="dz-field"><span>${tr('Style de texte')}</span><select data-dz-textstyle><option value="">—</option>${D.doc.styles.texts.map((c) => `<option value="${esc(c.id)}" ${n.textStyle === c.id ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></label>`;
    let s = `<h4>${esc(tr(TYPE_NAMES[t]))}</h4><label class="dz-field"><span>${tr('Nom')}</span><input value="${esc(n.name || '')}" data-dz-prop="name" data-text></label>${alignBar}
      <div class="dz-grid2">${num('x', n.x, 'X')}${num('y', n.y, 'Y')}${num('w', n.w, 'L')}${num('h', n.h, 'H')}${num('rotation', n.rotation || 0, tr('Rotation'))}${num('opacity', n.opacity ?? 1, tr('Opacité'), .05)}</div>`;
    if (t === 'text') s += `<label class="dz-field"><span>${tr('Texte')}</span><textarea rows="3" data-dz-prop="text" data-text>${esc(n.text)}</textarea></label>${styleSel('text')}
      <div class="dz-grid2"><label class="dz-field"><span>${tr('Police')}</span><select data-dz-prop="fontFamily" data-text>${Object.keys(D.meta.fonts).map((f) => `<option ${rn.fontFamily === f ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select></label>
      <label class="dz-field"><span>${tr('Graisse')}</span><select data-dz-prop="fontWeight">${[300, 400, 500, 600, 700, 800, 900].map((w) => `<option ${rn.fontWeight === w ? 'selected' : ''}>${w}</option>`).join('')}</select></label>
      ${num('fontSize', rn.fontSize, tr('Taille'))}${num('lineHeight', rn.lineHeight ?? 1.25, tr('Interligne'), .05)}${num('letterSpacing', rn.letterSpacing || 0, tr('Espacement'), .5)}</div>
      <div class="dz-align">${['left', 'center', 'right'].map((a) => `<button type="button" class="icon-btn ${rn.align === a ? 'on' : ''}" data-dz-talign="${a}" title="${esc(tr({ left: nt('Texte à gauche'), center: nt('Texte centré'), right: nt('Texte à droite') }[a]))}">${icon({ left: 'alL', center: 'alC', right: 'alR' }[a])}</button>`).join('')}
      <button type="button" class="icon-btn ${n.fontStyle === 'italic' ? 'on' : ''}" data-dz-toggle="fontStyle:italic" title="${tr('Italique')}"><i>I</i></button>
      <button type="button" class="icon-btn ${n.transform === 'uppercase' ? 'on' : ''}" data-dz-toggle="transform:uppercase" title="${tr('Majuscules')}">AA</button>
      <button type="button" class="icon-btn ${n.decoration === 'underline' ? 'on' : ''}" data-dz-toggle="decoration:underline" title="${tr('Souligné')}"><u>S</u></button></div>
      ${colorField('fill', n.fill, tr('Couleur'))}${styleSel('color')}`;
    if (['rect', 'ellipse', 'path', 'image'].includes(t)) s += `${colorField('fill', n.fill, tr('Remplissage'))}${styleSel('color')}${colorField('stroke', n.stroke, tr('Contour'))}<div class="dz-grid2">${num('strokeWidth', n.strokeWidth ?? 1, tr('Épaisseur'))}${t !== 'ellipse' && t !== 'path' ? num('radius', n.radius || 0, tr('Arrondi')) : ''}</div>`;
    if (t === 'line') s += `${colorField('stroke', n.stroke, tr('Couleur'))}<div class="dz-grid2">${num('strokeWidth', n.strokeWidth ?? 2, tr('Épaisseur'))}${num('dash', n.dash || 0, tr('Pointillés'))}</div>`;
    if (t === 'image') s += `<div class="dz-acts"><button type="button" class="btn sm" id="dzImgReplace">${icon('upload')} ${n.src ? tr('Remplacer l\'image') : tr('Choisir une image')}</button>
      <select data-dz-prop="fit" data-text>${[['cover', nt('Remplir')], ['contain', nt('Contenir')], ['fill', nt('Étirer')]].map(([k, l]) => `<option value="${k}" ${n.fit === k ? 'selected' : ''}>${esc(tr(l))}</option>`).join('')}</select></div>
      <label class="dz-field"><span>${tr('Texte alternatif')}</span><input value="${esc(n.alt || '')}" data-dz-prop="alt" data-text></label>`;
    if (t === 'icon') s += `<label class="dz-field"><span>${tr('Icône')}</span><select data-dz-prop="icon" data-text>${Object.keys(D.meta.icons).map((k) => `<option ${n.icon === k ? 'selected' : ''}>${k}</option>`).join('')}</select></label>
      ${colorField('color', n.color, tr('Couleur'))}${styleSel('color')}${num('strokeWidth', n.strokeWidth ?? 2, tr('Épaisseur'), .25)}`;
    if (['rect', 'ellipse', 'text', 'image', 'icon', 'group'].includes(t)) s += Ecrans.lienHTML(n);
    s += `<div class="dz-acts">${t === 'group' || t === 'instance' ? `<button type="button" class="btn sm" id="dzUngroup">${icon('group')} ${t === 'group' ? tr('Dégrouper') : tr('Détacher')}</button>` : ''}
      ${t !== 'instance' ? `<button type="button" class="btn sm" id="dzMakeComp">${icon('component')} ${tr('Composant')}</button>` : ''}
      <button type="button" class="icon-btn" data-dz-order="1" title="${tr('Avancer')} (Ctrl+])">${icon('front')}</button><button type="button" class="icon-btn" data-dz-order="-1" title="${tr('Reculer')} (Ctrl+[)">${icon('back')}</button>
      <button type="button" class="btn sm" id="dzDup">${icon('copy')} ${tr('Dupliquer')}</button><button type="button" class="btn sm danger" id="dzDelete">${icon('trash')} ${tr('Supprimer')}</button></div>`;
    return s;
  }
  function setProp(k, v, { text = false } = {}) {
    const ns = D.sel.map((id) => get(id)).filter(Boolean); if (!ns.length) return;
    snapshot();
    for (const n of ns) {
      if (!text) { v = parseFloat(v); if (!Number.isFinite(v)) return; }
      if (['x', 'y'].includes(k) && n.type !== 'frame') moveNode(n, (k === 'x' ? v - n.x : 0), (k === 'y' ? v - n.y : 0));
      else if (['w', 'h'].includes(k) && n.children) { const s = v / (n[k] || 1); scaleNode(n, n.x, n.y, k === 'w' ? s : 1, k === 'h' ? s : 1, false); }
      else if (k === 'opacity') n.opacity = Math.max(0, Math.min(1, v));
      else if (v === '' && text && k !== 'name') delete n[k];
      else n[k] = v;
      if (['fontFamily', 'fontWeight', 'fontSize', 'lineHeight', 'letterSpacing'].includes(k)) delete n.textStyle;
      if (n.type === 'text' && ['text', 'w', 'fontSize', 'fontFamily', 'fontWeight', 'lineHeight', 'letterSpacing'].includes(k)) n.h = textHeight(resolve(n));
      if (k === 'fontWeight') n.fontWeight = parseInt(v, 10);
    }
    changed({ panels: false }); renderLeft();
  }

  // mode Libre : discussion, l'IA modifie la toile au fil de l'eau
  const scopeHTML = () => `<div class="dz-scope" id="dzAiScope">${D.sel.length && !D.sel.every((id) => get(id)?.type === 'frame')
    ? `<label><input type="radio" name="dzScope" value="auto" ${D.aiScope !== 'doc' ? 'checked' : ''}> ${tr('La sélection ({n})', { n: D.sel.length })}</label><label><input type="radio" name="dzScope" value="doc" ${D.aiScope === 'doc' ? 'checked' : ''}> ${tr('Toute la toile')}</label>`
    : `<span class="muted fine">${D.doc.frames.some((f) => f.children.length) ? tr('Portée : toute la toile (sélectionne des éléments pour ne retoucher qu\'eux)') : tr('La toile est vide : décris le design à créer.')}</span>`}</div>`;
  function freeHTML() {
    return `<div class="dz-ai"><div class="dz-chat" id="dzChat">${(D.doc.chat || []).map((m) => `<div class="dz-msg ${m.role}">${esc(m.text)}</div>`).join('')
      || `<div class="dz-empty">${icon('sparkles')}<p>${tr('Décris ce que tu veux : « une page d\'accueil pour une boulangerie », « un logo », « une affiche pour un concert ». Puis demande des retouches : « plus aéré », « passe le titre en gras ».')}</p></div>`}
      ${D.busy ? `<div class="dz-msg assistant busy"><span class="spin"></span> ${esc(D.busyText || tr('L\'IA dessine…'))} <span id="dzBusyT"></span> ${Ecrans.arretHTML()}</div>` : ''}${Ecrans.planHTML()}</div>
      ${scopeHTML()}${Ecrans.choixHTML()}<div class="dz-ask"><textarea id="dzAsk" rows="2" placeholder="${tr('Décris le design ou la retouche…')}" ${D.busy ? 'disabled' : ''}></textarea>
      <button type="button" class="btn primary" id="dzAskGo" ${D.busy ? 'disabled' : ''} title="${tr('Envoyer')} (Entrée)">${icon('send')}</button></div></div>`;
  }
  // mode Projet : brief → pistes → choix → itérations
  function projectHTML() {
    const pr = D.doc.project, stage = pr.stage === 'pistes' && pr.pistes?.length ? 'choix' : pr.stage, b = pr.brief || {};
    const steps = `<ol class="dz-steps">${STAGES.map(([k, l], i) => `<li class="${k === stage ? 'cur' : STAGES.findIndex((s) => s[0] === stage) > i ? 'done' : ''}"><button type="button" data-dz-stage="${k}"><i>${i + 1}</i>${esc(tr(l))}</button></li>`).join('')}</ol>`;
    let body = '';
    if (stage === 'brief') body = `<p class="fine">${tr('Décris le besoin : l\'IA proposera plusieurs pistes visuelles, tu choisiras, puis vous itérerez.')}</p>
      ${[['objectif', nt('Objectif'), nt('ex. page d\'accueil d\'une boulangerie artisanale')], ['public', nt('Public'), nt('ex. habitants du quartier, familles')], ['ton', nt('Ton et style'), nt('ex. chaleureux, authentique, simple')],
         ['couleurs', nt('Couleurs ou marque'), nt('ex. tons blé et crème, logo existant')], ['contenu', nt('Contenu à montrer'), nt('ex. horaires, produits phares, commande en ligne')]]
        .map(([k, l, ph]) => `<label class="dz-field"><span>${esc(tr(l))}</span><textarea rows="${k === 'objectif' ? 3 : 2}" data-dz-brief="${k}" placeholder="${esc(tr(ph))}">${esc(b[k] || '')}</textarea></label>`).join('')}
      <label class="dz-field"><span>${tr('Nombre de pistes')}</span><select id="dzNbPistes">${[1, 2, 3].map((v) => `<option ${v === 3 ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
      <button type="button" class="btn primary" id="dzPistesGo" ${D.busy ? 'disabled' : ''}>${icon('sparkles')} ${tr('Proposer des pistes')}</button>`;
    else if (stage === 'choix' || stage === 'pistes') body = `${D.busy ? `<p class="dz-progress"><span class="spin"></span> ${esc(D.busyText || tr('L\'IA dessine…'))} <span id="dzBusyT"></span></p>` : ''}
      <div class="dz-pistes">${(pr.pistes || []).map((p) => `<div class="dz-piste ${pr.chosen === p.id ? 'on' : ''}"><div class="dz-thumb">${frameSvg(p.frames[0], 'p' + p.id)}</div>
        <b>${esc(tr(p.name))}</b><small>${esc(p.message || '')}</small><button type="button" class="btn sm primary" data-dz-choose="${esc(p.id)}" ${D.busy ? 'disabled' : ''}>${icon('check')} ${tr('Choisir cette piste')}</button></div>`).join('')}</div>
      ${D.busy ? '' : `<button type="button" class="btn ghost sm" data-dz-stage="brief">${icon('back2')} ${tr('Modifier le brief')}</button>`}`;
    else body = `<p class="fine">${tr('Demande des retouches en langage naturel. Chaque retouche crée une version (onglet Versions).')}</p>
      <div class="dz-chat" id="dzChat">${(D.doc.chat || []).slice(-12).map((m) => `<div class="dz-msg ${m.role}">${esc(m.text)}</div>`).join('')}
      ${D.busy ? `<div class="dz-msg assistant busy"><span class="spin"></span> ${esc(D.busyText || tr('L\'IA retouche…'))} <span id="dzBusyT"></span> ${Ecrans.arretHTML()}</div>` : ''}${Ecrans.planHTML()}</div>
      ${scopeHTML()}${Ecrans.choixHTML()}<div class="dz-ask"><textarea id="dzAsk" rows="2" placeholder="${tr('ex. plus aéré, passe le titre en gras, ajoute une section témoignages')}" ${D.busy ? 'disabled' : ''}></textarea>
      <button type="button" class="btn primary" id="dzAskGo" ${D.busy ? 'disabled' : ''}>${icon('send')}</button></div>
      <button type="button" class="btn ghost sm" data-dz-stage="pistes">${icon('back2')} ${tr('Revoir les pistes')}</button>`;
    return `<div class="dz-ai">${steps}${body}</div>`;
  }
  async function loadVersions() {
    try {
      const r = await api('/api/design/versions', { json: J({ file: D.file }) });
      const R = q('#dzRight'); if (!R || D.right !== 'versions') return;
      R.innerHTML = `<div class="dz-acts"><button type="button" class="btn sm" id="dzSaveVersion">${icon('save')} ${tr('Enregistrer une version')}</button></div>
        <div class="dz-versions">${r.versions.map((v, i) => `<div class="dz-version"><span><b>${esc(v.label)}</b><small>${new Date(v.ts * 1000).toLocaleString()} · ${tr('{n} éléments', { n: v.nodes })}</small></span>
        ${i ? `<button type="button" class="btn ghost sm" data-dz-restore="${esc(v.id)}">${tr('Revenir')}</button>` : `<small class="muted">${tr('actuelle')}</small>`}</div>`).join('') || `<p class="muted fine">${tr('Aucune version.')}</p>`}</div>`;
    } catch (e) { toast(e.message, { error: true }); }
  }

  // ── IA ──
  function busy(on, text = '') {
    D.busy = on; D.busyText = text; clearInterval(D.busyTimer);
    if (on) { const t0 = Date.now(); D.busyTimer = setInterval(() => { const el = q('#dzBusyT'); if (el) el.textContent = `${Math.round((Date.now() - t0) / 1000)} s`; }, 1000); }
    if (D.right === 'ai') renderRight();
  }
  // format laissé à Seydam : choisi d'après la première demande, tant que le cadre est vide
  async function formatAuto(text) {
    const f = curFrame(), doc = D.doc; if (f?.preset !== 'auto' || f.children.length) return;
    D.right = 'ai'; busy(true, tr('Choix du format…'));
    try {
      const p = await api('/api/design/format', { json: J({ prompt: text }) });
      if (D.doc !== doc) return;
      Object.assign(f, { preset: p.id, name: tr(p.label), w: p.w, h: p.h }); changed(); fit();
      toast(tr('Format choisi : {format}', { format: tr(p.label) }));
    } finally { busy(false); }
  }
  async function aiSend(text) {
    text = (text || '').trim(); if (!text || D.busy) return;
    const la = D.doc;
    try { await formatAuto(text); } catch (e) { return toast(e.message, { error: true }); }
    if (D.doc !== la) return;
    if (Ecrans.veut(text)) return Ecrans.proposer(text);
    const hasContent = D.doc.frames.some((f) => f.children.length);
    const sel = D.aiScope === 'doc' ? [] : D.sel.filter((id) => get(id)?.type !== 'frame');
    D.doc.chat.push({ role: 'user', text, ts: Date.now() / 1000 });
    D.right = 'ai'; busy(true);
    const before = JSON.stringify(D.doc);
    try {
      const r = await api('/api/design/ai', { json: J({ file: D.file, doc: D.doc, prompt: text, action: hasContent ? 'edit' : 'generate', selection: sel, frame: curFrame()?.id }) });
      D.hist.push(before); D.fut = [];
      D.doc = r.doc; D.doc.chat.push({ role: 'assistant', text: r.message || tr('C\'est fait.'), ts: Date.now() / 1000 });
      if (r.tries > 1) toast(tr('La première réponse du modèle était illisible : elle a été redemandée.'));
      index(); D.sel = (r.changed || []).filter((id) => D.idx.has(id) && D.idx.get(id).node.type !== 'frame').slice(0, 50);
      busy(false); changed(); if (!hasContent) fit();
      save(tr('IA : {text}', { text: text.slice(0, 80) }));
    } catch (e) {
      D.doc.chat.push({ role: 'assistant', text: '⚠ ' + e.message, ts: Date.now() / 1000 }); busy(false); save();
    }
  }
  async function makePistes() {
    const brief = {}; $$('[data-dz-brief]', D.host).forEach((el) => { if (el.value.trim()) brief[el.dataset.dzBrief] = el.value.trim(); });
    if (!brief.objectif) return toast(tr('Indique au moins l\'objectif du design.'), { error: true });
    const n = parseInt(q('#dzNbPistes')?.value || '3', 10), la = D.doc;
    try { await formatAuto(Object.values(brief).join('\n')); } catch (e) { return toast(e.message, { error: true }); }
    if (D.doc !== la) return;
    D.doc.project.brief = brief; D.doc.project.stage = 'pistes'; D.doc.project.pistes = []; delete D.doc.project.chosen;
    const f = curFrame(), dirs = D.meta.directions.slice(0, n);
    for (let i = 0; i < dirs.length; i++) {
      busy(true, tr('Piste {i} sur {n} : {name}…', { i: i + 1, n: dirs.length, name: tr(dirs[i].name) }));
      try {
        const r = await api('/api/design/ai', { json: J({ file: D.file, doc: D.doc, prompt: brief.objectif, action: 'piste', direction: dirs[i].text, name: dirs[i].name, frame: f?.id }) });
        D.doc.project.pistes.push({ id: uid('p'), ...r.piste });
      } catch (e) { toast(e.message, { error: true }); }
    }
    busy(false); save(tr('Pistes proposées'));
  }
  function choosePiste(id) {
    const p = D.doc.project.pistes.find((x) => x.id === id); if (!p) return;
    snapshot();
    let x = 0;
    D.doc.frames = clone(p.frames).map((f) => { reid(f); f.x = x; f.y = 0; x += f.w + 120; return f; });
    D.doc.project.chosen = id; D.doc.project.stage = 'iterations';
    D.sel = []; changed(); fit(); renderRight(); save(tr('Piste choisie : {name}', { name: tr(p.name) }));
  }

  // ── design ↔ code ──
  function codeMenu(btn) {
    closeMenus();
    const m = document.createElement('div'); m.className = 'dz-menu'; m.id = 'dzMenu';
    const f = curFrame();
    if (!linked()) return needProject(btn, tr('Transformer en code'));
    m.innerHTML = `<b>${tr('Transformer en code')}</b><p class="fine muted">${tr('HTML/CSS propre et responsive, écrit dans le projet, avec aperçu à côté de la toile.')}</p>
      <label class="dz-field"><span>${tr('Dossier du projet (vide = racine)')}</span><input id="dzCodeDir" value="${esc(D.doc.code?.dir ?? D.list?.codeDir ?? 'maquettes')}"></label>
      <label class="dz-chk"><input type="radio" name="dzCodeScope" value="cur" checked> ${tr('Cadre « {name} »', { name: esc(f?.name || '') })}</label>
      <label class="dz-chk"><input type="radio" name="dzCodeScope" value="all"> ${tr('Tous les cadres ({n})', { n: D.doc.frames.length })}</label>
      <div class="dz-acts"><button type="button" class="btn sm primary" id="dzCodeGo">${icon('code')} ${tr('Générer le code')}</button></div>`;
    const r = btn.getBoundingClientRect(); Object.assign(m.style, { top: r.bottom + 6 + 'px', right: Math.max(8, innerWidth - r.right) + 'px' });
    document.body.append(m);
  }
  function needProject(btn, title) {  // design autonome non lié : le code a besoin d'un projet
    const m = document.createElement('div'); m.className = 'dz-menu'; m.id = 'dzMenu';
    m.innerHTML = `<b>${esc(title)}</b><p class="fine muted">${D.solo?.broken ? tr('Le projet lié est introuvable : lie ce design à un autre projet.') : tr('Ce design n\'est lié à aucun projet. Lie-le à un projet du Studio (ou crées-en un) : il en deviendra le front-end et le code sera écrit dans ce projet.')}</p>
      <div class="dz-acts"><button type="button" class="btn sm primary" id="dzNeedLink">${icon('link')} ${tr('Lier à un projet…')}</button></div>`;
    const r = btn.getBoundingClientRect(); Object.assign(m.style, { top: r.bottom + 6 + 'px', right: Math.max(8, innerWidth - r.right) + 'px' });
    document.body.append(m);
  }
  async function importMenu(btn) {
    closeMenus();
    if (!linked()) return needProject(btn, tr('Importer depuis le code'));
    const L = D.list = await api('/api/design/list', { json: J() }).catch(() => D.list || { html: [] });
    const m = document.createElement('div'); m.className = 'dz-menu'; m.id = 'dzMenu';
    m.innerHTML = `<b>${tr('Importer depuis le code')}</b>${L.html.length ? `<p class="fine muted">${tr('La page devient un nouveau cadre modifiable, à droite des autres.')}</p>
      <select id="dzImpFile">${L.html.map((h) => `<option ${h === D.doc.code?.file ? 'selected' : ''}>${esc(h)}</option>`).join('')}</select>
      <div class="dz-acts"><button type="button" class="btn sm primary" id="dzImpGo">${icon('upload')} ${tr('Importer')}</button></div>` : `<p class="muted fine">${tr('Aucune page HTML dans le projet.')}</p>`}`;
    const r = btn.getBoundingClientRect(); Object.assign(m.style, { top: r.bottom + 6 + 'px', right: Math.max(8, innerWidth - r.right) + 'px' });
    document.body.append(m);
  }
  async function toCode() {
    const f = curFrame(), dir = (document.getElementById('dzCodeDir')?.value || '').trim(), all = document.querySelector('input[name=dzCodeScope]:checked')?.value === 'all';
    closeMenus(); flushSave();
    try {
      const r = await api('/api/design/code', { json: J({ file: D.file, doc: D.doc, dir, frames: all ? [] : [f.id], base: D.doc.name }) });
      D.split = { url: r.pages[0].url, file: r.pages[0].file };
      D.doc.code = { dir, file: r.pages[0].file };
      toast(tr('Code écrit : {files}', { files: r.files.filter((x) => /\.(html|css)$/.test(x)).join(', ') }), { ms: 6000 });
      renderEditor(); window.Studio?.onChange?.({ path: r.pages[0].file });
    } catch (e) { toast(e.message, { error: true }); }
  }
  async function importCode(file, { newDesign = false } = {}) {
    if (!file) return;
    toast(tr('Import de {file}…', { file }));
    try {
      const r = await api('/api/design/import-code', { json: J({ file: file.trim(), width: curFrame()?.w || 1440 }) });
      let frame = null;
      try { frame = await measure(r.html, r.base, curFrame()?.w || 1440, r.file); } catch (e) { console.warn('Import mesuré impossible, conversion approchée :', e); }
      frame ||= r.frame;
      frame.name = frame.name || file;
      if (newDesign) {
        const c = await api('/api/design/create', { json: J({ name: file.replace(/\.html?$/i, '').split('/').pop(), preset: 'web', mode: isFree() ? 'libre' : 'projet' }) });
        c.doc.frames = [{ ...frame, id: c.doc.frames[0].id, x: 0, y: 0 }]; c.doc.project.stage = 'iterations';
        await openDesign(c.file, c.doc); D.saved = false; await save(tr('Importé depuis {file}', { file }));
      } else {
        snapshot(); const right = Math.max(...D.doc.frames.map((f) => f.x + f.w), -120);
        reid(frame); frame.x = right + 120; frame.y = 0; frame.type = 'frame'; frame.children.forEach(reid); D.doc.frames.push(frame); changed(); fit(); save(tr('Importé depuis {file}', { file }));
      }
      toast(tr('Page importée : {n} éléments modifiables.', { n: [...walk(frame.children)].length }));
    } catch (e) { toast(e.message, { error: true }); }
  }
  // Mesure fidèle : la page est rendue (sans scripts) dans un cadre invisible de même origine, puis chaque boîte et chaque texte est relevé.
  async function measure(html, base, width, file) {
    const ifr = document.createElement('iframe');
    ifr.setAttribute('sandbox', 'allow-same-origin');
    Object.assign(ifr.style, { position: 'fixed', left: '-10000px', top: '0', width: width + 'px', height: '900px', border: '0', visibility: 'hidden' });
    const clean = html.replace(/<script\b[\s\S]*?<\/script>/gi, '');
    ifr.srcdoc = clean.replace(/<head([^>]*)>/i, `<head$1><base href="${esc(base)}">`) + (/<head/i.test(clean) ? '' : `<base href="${esc(base)}">`);
    document.body.append(ifr);
    try {
      await new Promise((res, rej) => { ifr.onload = res; setTimeout(() => rej(new Error('délai')), 8000); });
      await new Promise((res) => setTimeout(res, 400));
      const doc = ifr.contentDocument, win = ifr.contentWindow; if (!doc?.body) throw new Error('page vide');
      const H = Math.min(20000, Math.max(doc.documentElement.scrollHeight, doc.body.scrollHeight, 400));
      ifr.style.height = H + 'px'; await new Promise((res) => setTimeout(res, 100));
      const nodes = [], col = (v) => { if (!v || v === 'transparent' || /rgba\([^)]*,\s*0\)$/.test(v)) return null; return v.replace(/\s+/g, ''); };
      const fam = (v) => { const f = (v || '').split(',')[0].replace(/["']/g, '').trim(); return Object.keys(D.meta.fonts).find((k) => k.toLowerCase() === f.toLowerCase()) || 'Inter'; };
      const prefix = new URL(base).pathname;
      const assets = [];
      const inlineish = (el) => [...el.childNodes].every((c) => c.nodeType === 3 || (c.nodeType === 1 && /^(inline|contents)$/.test(win.getComputedStyle(c).display) && inlineish(c)));
      const rec = (el) => {
        const cs = win.getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden' || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|HEAD|META|LINK)$/.test(el.tagName)) return;
        const r = el.getBoundingClientRect(), x = r2(r.left + win.scrollX), y = r2(r.top + win.scrollY), w = r2(r.width), h = r2(r.height);
        if (w < 1 || h < 1) return;
        const radius = parseFloat(cs.borderTopLeftRadius) || 0, bw = parseFloat(cs.borderTopWidth) || 0;
        if (el.tagName === 'IMG') {
          const n = { type: 'image', name: el.alt || tr('Image'), x, y, w, h, alt: el.alt || '', fit: cs.objectFit === 'contain' ? 'contain' : 'cover', ...(radius ? { radius } : {}) };
          const u = new URL(el.currentSrc || el.src, base); if (u.pathname.startsWith(prefix)) assets.push([n, decodeURIComponent(u.pathname.slice(prefix.length - (prefix.endsWith('/') ? 0 : 0)))]);
          nodes.push(n); return;
        }
        if (el.tagName.toLowerCase() === 'svg') { nodes.push({ type: 'image', name: tr('Illustration'), x, y, w, h, src: 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(el.hasAttribute('xmlns') ? el.outerHTML : el.outerHTML.replace(/^<svg/i, '<svg xmlns="http://www.w3.org/2000/svg"')))), fit: 'contain' }); return; }
        const bg = col(cs.backgroundColor), bimg = cs.backgroundImage;
        if (el !== doc.body && el !== doc.documentElement && (bg || (bw && col(cs.borderTopColor)) || /url\(/.test(bimg) || /gradient/.test(bimg))) {
          const n = { type: 'rect', name: (el.className && typeof el.className === 'string' ? el.className.split(' ')[0] : el.tagName.toLowerCase()).slice(0, 40), x, y, w, h, ...(bg ? { fill: bg } : {}), ...(radius ? { radius: Math.min(radius, w / 2, h / 2) } : {}) };
          if (bw && col(cs.borderTopColor)) { n.stroke = col(cs.borderTopColor); n.strokeWidth = bw; }
          const gm = bimg.match(/linear-gradient\((\d+)deg,\s*(rgba?\([^)]*\)|#\w+)[^,]*,\s*(rgba?\([^)]*\)|#\w+)/);
          if (gm) n.fill = { type: 'linear', angle: +gm[1], stops: [{ offset: 0, color: gm[2].replace(/\s+/g, '') }, { offset: 1, color: gm[3].replace(/\s+/g, '') }] };
          if (/^(50%|9999px)/.test(cs.borderTopLeftRadius) && Math.abs(w - h) < 2) { n.type = 'ellipse'; delete n.radius; }
          nodes.push(n);
        }
        const txt = el.innerText?.trim();
        if (txt && inlineish(el)) {
          const fs = parseFloat(cs.fontSize) || 16, lh = cs.lineHeight === 'normal' ? 1.25 : (parseFloat(cs.lineHeight) || fs * 1.25) / fs;
          const range = doc.createRange(); range.selectNodeContents(el); const tr_ = range.getBoundingClientRect();
          const pl = parseFloat(cs.paddingLeft) || 0, pt = parseFloat(cs.paddingTop) || 0;
          const tx = { type: 'text', x: r2((tr_.width ? tr_.left : r.left + pl) + win.scrollX), y: r2((tr_.height ? tr_.top : r.top + pt) + win.scrollY), w: r2(Math.max(tr_.width, 4) + 2), text: txt, fontSize: r2(fs),
            fontWeight: parseInt(cs.fontWeight, 10) || 400, fontFamily: fam(cs.fontFamily), fill: col(cs.color) || '#1b1a2e', lineHeight: r2(Math.min(4, Math.max(.6, lh))),
            align: ['center', 'right'].includes(cs.textAlign) ? cs.textAlign : 'left', ...(cs.textTransform === 'uppercase' ? { transform: 'uppercase' } : {}),
            ...(parseFloat(cs.letterSpacing) ? { letterSpacing: parseFloat(cs.letterSpacing) } : {}), ...(cs.fontStyle === 'italic' ? { fontStyle: 'italic' } : {}) };
          if (tx.align !== 'left' && r.width > tr_.width) { tx.x = r2(r.left + pl + win.scrollX); tx.w = r2(r.width - pl - (parseFloat(cs.paddingRight) || 0)); }
          if (el.tagName === 'A' && el.getAttribute('href')) tx.link = el.getAttribute('href');
          tx.h = textHeight(tx); if (/^H\d$/.test(el.tagName)) tx.name = el.tagName;
          nodes.push(tx); return;
        }
        for (const c of el.children) rec(c);
      };
      rec(doc.body);
      for (const [n, rel] of assets.slice(0, 40)) { try { n.src = (await api('/api/design/asset', { json: J({ file: rel }) })).src; } catch {} }
      const bodyBg = col(win.getComputedStyle(doc.body).backgroundColor) || col(win.getComputedStyle(doc.documentElement).backgroundColor) || '#ffffff';
      if (!nodes.length) throw new Error('aucun élément');
      return { name: doc.title || file, w: width, h: r2(H), fill: bodyBg, children: nodes, x: 0, y: 0 };
    } finally { ifr.remove(); }
  }

  // ── exports ──
  async function svgOf(f) { return (await api('/api/design/svg', { json: { doc: D.doc, frame: f.id } })).svg; }
  async function raster(f, scale, type = 'image/png') {
    const svg = await svgOf(f);
    const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error(tr('Rendu impossible'))); i.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(svg))); });
    const c = document.createElement('canvas'); c.width = Math.round(f.w * scale); c.height = Math.round(f.h * scale);
    const g = c.getContext('2d'); if (type === 'image/jpeg') { g.fillStyle = '#ffffff'; g.fillRect(0, 0, c.width, c.height); }
    g.drawImage(img, 0, 0, c.width, c.height);
    return new Promise((res) => c.toBlob((b) => res(b), type, .92));
  }
  async function pdfOf(frames) {  // PDF minimal, une page par cadre (image JPEG haute définition)
    const enc = new TextEncoder(), parts = [], offs = [];
    let len = 0; const push = (x) => { const b = typeof x === 'string' ? enc.encode(x) : x; parts.push(b); len += b.length; };
    const objs = [];
    push('%PDF-1.4\n%\xE2\xE3\xCF\xD3\n');
    const pages = [];
    for (const f of frames) pages.push({ f, jpg: new Uint8Array(await (await raster(f, Math.min(2, 4000 / Math.max(f.w, f.h)), 'image/jpeg')).arrayBuffer()) });
    const kids = pages.map((_, i) => `${3 + i * 3} 0 R`).join(' ');
    objs.push(['1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n']);
    objs.push([`2 0 obj\n<< /Type /Pages /Kids [${kids}] /Count ${pages.length} >>\nendobj\n`]);
    pages.forEach(({ f, jpg }, i) => {
      const n = 3 + i * 3, W = r2(f.w * .75), H = r2(f.h * .75), cs = `q ${W} 0 0 ${H} 0 0 cm /Im0 Do Q`;
      const im = new Image(); void im;
      objs.push([`${n} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /XObject << /Im0 ${n + 2} 0 R >> >> /Contents ${n + 1} 0 R >>\nendobj\n`]);
      objs.push([`${n + 1} 0 obj\n<< /Length ${cs.length} >>\nstream\n${cs}\nendstream\nendobj\n`]);
      const dims = jpegSize(jpg);
      objs.push([`${n + 2} 0 obj\n<< /Type /XObject /Subtype /Image /Width ${dims.w} /Height ${dims.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpg.length} >>\nstream\n`, jpg, '\nendstream\nendobj\n']);
    });
    for (const o of objs) { offs.push(len); o.forEach(push); }
    const xref = len;
    push(`xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${offs.map((o) => String(o).padStart(10, '0') + ' 00000 n \n').join('')}trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`);
    return new Blob(parts, { type: 'application/pdf' });
  }
  function jpegSize(b) { let i = 2; while (i < b.length) { if (b[i] !== 0xFF) { i++; continue; } const m = b[i + 1], l = (b[i + 2] << 8) + b[i + 3]; if (m >= 0xC0 && m <= 0xC2) return { h: (b[i + 5] << 8) + b[i + 6], w: (b[i + 7] << 8) + b[i + 8] }; i += 2 + l; } return { w: 1, h: 1 }; }
  function exportMenu(btn) {
    closeMenus();
    const m = document.createElement('div'); m.className = 'dz-menu'; m.id = 'dzMenu';
    const f = curFrame();
    m.innerHTML = `<b>${tr('Exporter')}</b><label class="dz-chk"><input type="radio" name="dzExpScope" value="cur" checked> ${tr('Cadre « {name} »', { name: esc(f?.name || '') })}</label>
      <label class="dz-chk"><input type="radio" name="dzExpScope" value="all"> ${tr('Tous les cadres ({n})', { n: D.doc.frames.length })}</label>
      <label class="dz-chk"><input type="checkbox" id="dzExpSave" checked> ${linked() ? tr('Enregistrer aussi dans exports/ du projet') : tr('Enregistrer aussi dans le dossier du design')}</label>
      <div class="dz-acts"><button type="button" class="btn sm" data-dz-exp="png">PNG</button><button type="button" class="btn sm" data-dz-exp="svg">SVG</button><button type="button" class="btn sm" data-dz-exp="pdf">PDF</button></div>
      <p class="fine muted">${tr('PDF : une page par cadre.')}</p>`;
    const r = btn.getBoundingClientRect(); Object.assign(m.style, { top: r.bottom + 6 + 'px', right: Math.max(8, innerWidth - r.right) + 'px' });
    document.body.append(m);
  }
  function iconMenu(btn) {
    closeMenus();
    const m = document.createElement('div'); m.className = 'dz-menu dz-icons'; m.id = 'dzMenu';
    m.innerHTML = `<b>${tr('Icônes')}</b><div class="dz-icongrid">${Object.entries(D.meta.icons).map(([k, d]) => `<button type="button" data-dz-icon="${k}" title="${k}"><svg viewBox="0 0 24 24"><path d="${d}"/></svg></button>`).join('')}</div>`;
    const r = btn.getBoundingClientRect(); Object.assign(m.style, { top: r.bottom + 6 + 'px', left: r.left + 'px' });
    document.body.append(m);
  }
  const closeMenus = () => document.getElementById('dzMenu')?.remove();
  async function doExport(kind) {
    const all = document.querySelector('input[name=dzExpScope]:checked')?.value === 'all', keep = document.getElementById('dzExpSave')?.checked;
    closeMenus(); flushSave();
    const frames = all ? D.doc.frames : [curFrame()].filter(Boolean);
    if (!frames.length) return;
    toast(tr('Export en cours…'));
    try {
      const out = [];
      if (kind === 'pdf') out.push([`${D.doc.name}${all ? '' : '-' + frames[0].name}`, await pdfOf(frames)]);
      else for (const f of frames) out.push([`${D.doc.name}-${f.name}`, kind === 'svg' ? new Blob([await svgOf(f)], { type: 'image/svg+xml' }) : await raster(f, 2)]);
      const saved = [];
      for (const [name, blob] of out) {
        const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `${name}.${kind}`; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
        if (keep) {
          const b64 = await new Promise((res) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1]); r.readAsDataURL(blob); });
          saved.push((await api('/api/design/export-save', { json: J({ name, ext: kind, data: b64 }) })).file);
        }
      }
      toast(saved.length ? tr('Exporté : {files}', { files: saved.join(', ') }) : tr('Export terminé.'), { ms: 6000 });
    } catch (e) { toast(e.message, { error: true }); }
  }
  function renderEditorBar() { $$('[data-dz-tool]', D.host).forEach((b) => b.classList.toggle('on', b.dataset.dzTool === D.tool)); renderLeft(); const st = q('#dzStage'); if (st) st.dataset.tool = D.tool; }

  // ── événements ──
  const alive = () => D.mounted && !!D.host?.isConnected;
  document.addEventListener('pointerdown', (e) => { if (!alive() || !D.doc) return; if (!e.target.closest('#dzMenu') && !e.target.closest('#dzExport,#dzIcon,#dzToCode,#dzFromCode')) closeMenus(); if (e.target.closest('#dzSvg')) onDown(e); });
  document.addEventListener('pointermove', (e) => { if (D.drag) onMove(e); });
  document.addEventListener('pointerup', (e) => { if (D.drag) onUp(e); });
  document.addEventListener('wheel', (e) => { if (alive() && D.doc && e.target.closest('#dzSvg')) onWheel(e); }, { passive: false });
  document.addEventListener('dblclick', (e) => { if (alive() && D.doc && e.target.closest('#dzSvg')) onDbl(e); if (e.target.closest('[data-dz-layer] .dz-lname')) renameLayer(e.target.closest('[data-dz-layer]').dataset.dzLayer); });
  function renameLayer(id) { const n = get(id); if (!n) return; const v = prompt(tr('Nom du calque :'), n.name || ''); if (v === null) return; snapshot(); n.name = v.slice(0, 80); changed(); }

  document.addEventListener('click', async (e) => {
    if (!alive()) return;
    const t = e.target.closest('button, [data-dz-layer]'); if (!t || !(t.closest('#dz') || t.closest('#dzMenu'))) return;
    const ds = t.dataset;
    if (t.id === 'dzCreate') return createDesign();
    if (ds.dzOpen) return openDesign(ds.dzOpen);
    if (ds.dzSolo) { const d = D.list?.linked?.find((x) => x.id === ds.dzSolo); D.solo = d || { id: ds.dzSolo }; return openDesign(d?.file); }
    if (ds.dzUnlink || t.id === 'dzLinkGo') {
      const id = ds.dzUnlink || q('#dzLinkSel')?.value; if (!id) return;
      if (ds.dzUnlink && !confirm(tr('Délier ce design du projet ? Il reste dans les designs autonomes du Studio.'))) return;
      try { await api('/api/design/solo/link', { json: { design: id, project: ds.dzUnlink ? '' : P() } }); showList(); } catch (err) { toast(err.message, { error: true }); }
      return;
    }
    if (ds.dzDel) { if (!confirm(tr('Mettre ce design à la corbeille de Seydam ?'))) return; try { await api('/api/design/delete', { json: J({ file: ds.dzDel }) }); showList(); } catch (err) { toast(err.message, { error: true }); } return; }
    if (t.id === 'dzImportNew') return importCode(q('#dzImportFile').value, { newDesign: true });
    if (!D.doc) return;
    if (t.id === 'dzBack') { commitText(); await save(); D.opts?.onWide?.(false); if (D.opts?.design) return D.opts.onBack?.(); return showList(); }
    if (t.id === 'dzNeedLink') { closeMenus(); return D.opts?.onLink ? D.opts.onLink() : toast(tr('Ouvre ce design depuis l\'accueil du Studio pour le lier à un projet.')); }
    if (ds.dzMode && D.solo) {
      if (ds.dzMode === D.solo.mode) return;
      try { D.solo = (await api('/api/design/solo/meta', { json: { design: D.solo.id, mode: ds.dzMode } })).solo; D.opts?.onSolo?.(D.solo); renderEditor(); fit(); } catch (err) { toast(err.message, { error: true }); }
      return;
    }
    if (ds.dzTool) { D.tool = ds.dzTool; renderEditorBar(); return; }
    if (t.id === 'dzUndo') return undo();
    if (t.id === 'dzRedo') return redo();
    if (t.id === 'dzZoomIn') return zoomAt(D.zoom * 1.25);
    if (t.id === 'dzZoomOut') return zoomAt(D.zoom / 1.25);
    if (t.id === 'dzZoomVal') return zoomAt(1);
    if (t.id === 'dzFit') return fit();
    if (t.id === 'dzGrid') { D.grid = !D.grid; t.classList.toggle('on', D.grid); return draw(); }
    if (t.id === 'dzSnap') { D.snap = !D.snap; t.classList.toggle('on', D.snap); return; }
    if (t.id === 'dzWide') { D.wide = !(D.wide ?? true); D.opts?.onWide?.(D.wide); return; }
    if (t.id === 'dzImg' || t.id === 'dzImgReplace') return q('#dzFile').click();
    if (t.id === 'dzIcon') return iconMenu(t);
    if (ds.dzIcon) { closeMenus(); return insertNode({ id: uid(), type: 'icon', name: ds.dzIcon, icon: ds.dzIcon, w: 48, h: 48, color: '#1b1a2e', strokeWidth: 2 }); }
    if (t.id === 'dzExport') return exportMenu(t);
    if (ds.dzExp) return doExport(ds.dzExp);
    if (t.id === 'dzToCode') return codeMenu(t);
    if (t.id === 'dzCodeGo') return toCode();
    if (t.id === 'dzFromCode') return importMenu(t);
    if (t.id === 'dzImpGo') { const v = document.getElementById('dzImpFile').value; closeMenus(); return importCode(v); }
    if (t.id === 'dzSplitClose') { D.split = null; return renderEditor(); }
    if (t.id === 'dzSplitReload') { const f = q('#dzSplitFrame'); if (f) f.src = f.src; return; }
    if (t.id === 'dzSplitOpen') return window.open(D.split.url, '_blank', 'noopener');
    if (ds.dzLeft) { D.left = ds.dzLeft; return renderLeft(); }
    if (ds.dzRight) { D.right = ds.dzRight; return renderRight(); }
    if (ds.dzLock || ds.dzHide) { const n = get(ds.dzLock || ds.dzHide); snapshot(); const k = ds.dzLock ? 'locked' : 'hidden'; if (n[k]) delete n[k]; else n[k] = true; if (n[k]) D.sel = D.sel.filter((x) => x !== n.id); return changed(); }
    if (ds.dzLayer) { D.scope = D.idx.get(ds.dzLayer)?.parents.at(-1)?.id || null; return select([ds.dzLayer], e.shiftKey); }
    if (t.id === 'dzAddFrame') { snapshot(); const f = curFrame(); const nf = { id: uid('f'), type: 'frame', name: tr('Cadre'), preset: f?.preset, x: f ? Math.max(...D.doc.frames.map((x) => x.x + x.w)) + 120 : 0, y: 0, w: f?.w || 1440, h: f?.h || 1024, fill: '#ffffff', children: [] }; D.doc.frames.push(nf); changed(); select([nf.id]); return fit(); }
    if (t.id === 'dzDelete') return removeSel();
    if (t.id === 'dzDup') return duplicate();
    if (t.id === 'dzGroup') return group();
    if (t.id === 'dzUngroup') return ungroup();
    if (t.id === 'dzMakeComp') return makeComponent();
    if (ds.dzOrder) return order(+ds.dzOrder);
    if (ds.dzAlign) return align(ds.dzAlign);
    if (ds.dzDist) return distribute(ds.dzDist);
    if (ds.dzTalign) return setProp('align', ds.dzTalign, { text: true });
    if (ds.dzToggle) { const [k, v] = ds.dzToggle.split(':'); const n = get(D.sel[0]); return setProp(k, n?.[k] === v ? '' : v, { text: true }); }
    if (ds.dzGradient) { const n = get(D.sel[0]); const c = typeof n?.fill === 'string' ? n.fill : '#f5a623'; return setProp('fill', { type: 'linear', angle: 135, stops: [{ offset: 0, color: c }, { offset: 1, color: '#1b1a2e' }] }, { text: true }); }
    if (ds.dzSolid) { const n = get(D.sel[0]); return setProp(ds.dzSolid, n?.[ds.dzSolid]?.stops?.[0]?.color || '#000000', { text: true }); }
    if (t.id === 'dzAddColor') { snapshot(); const n = get(D.sel[0]); const v = typeof n?.fill === 'string' ? n.fill : typeof n?.color === 'string' ? n.color : '#f5a623'; D.doc.styles.colors.push({ id: uid('c'), name: tr('Couleur {n}', { n: D.doc.styles.colors.length + 1 }), value: v }); if (n && n.type !== 'frame') n.fillStyle = D.doc.styles.colors.at(-1).id; return changed(); }
    if (t.id === 'dzAddText') { const n = get(D.sel[0]); if (n?.type !== 'text') return toast(tr('Sélectionne d\'abord un texte.')); snapshot(); const rn = resolve(n); const s = { id: uid('t'), name: n.name || tr('Texte {n}', { n: D.doc.styles.texts.length + 1 }), fontFamily: rn.fontFamily, fontSize: rn.fontSize, fontWeight: rn.fontWeight, lineHeight: rn.lineHeight ?? 1.25, ...(rn.letterSpacing ? { letterSpacing: rn.letterSpacing } : {}) }; D.doc.styles.texts.push(s); n.textStyle = s.id; return changed(); }
    if (ds.dzApplyColor) { const ns = selNodes(); if (!ns.length) return toast(tr('Sélectionne d\'abord des éléments.')); snapshot(); ns.forEach((n) => { n.fillStyle = ds.dzApplyColor; }); return changed(); }
    if (ds.dzApplyText) { const ns = selNodes().filter((n) => n.type === 'text'); if (!ns.length) return toast(tr('Sélectionne d\'abord un texte.')); snapshot(); ns.forEach((n) => { n.textStyle = ds.dzApplyText; n.h = textHeight(resolve(n)); }); return changed(); }
    if (ds.dzCdel) { snapshot(); D.doc.styles.colors = D.doc.styles.colors.filter((c) => c.id !== ds.dzCdel); return changed(); }
    if (ds.dzTdel) { snapshot(); D.doc.styles.texts = D.doc.styles.texts.filter((c) => c.id !== ds.dzTdel); return changed(); }
    if (ds.dzKins) { const c = D.doc.components.find((x) => x.id === ds.dzKins); return insertNode({ id: uid(), type: 'instance', ref: c.id, name: c.name, w: c.w, h: c.h }); }
    if (ds.dzKupd) { const ns = selNodes().filter((n) => n.type !== 'instance' || n.ref !== ds.dzKupd); if (!ns.length) return toast(tr('Sélectionne les éléments qui remplacent le contenu du composant.')); snapshot();
      const c = D.doc.components.find((x) => x.id === ds.dzKupd), b = bbox(ns); c.children = clone(ns).map((n) => { moveNode(n, -b.x, -b.y); return n; }); c.w = b.w || 1; c.h = b.h || 1; toast(tr('Composant mis à jour : toutes ses instances suivent.')); return changed(); }
    if (Ecrans.clic(t)) return;
    if (t.id === 'dzAskGo') { const v = q('#dzAsk').value; q('#dzAsk').value = ''; return aiSend(v); }
    if (t.id === 'dzPistesGo') return makePistes();
    if (ds.dzChoose) return choosePiste(ds.dzChoose);
    if (ds.dzStage) { if (D.busy) return; const pr = D.doc.project; pr.stage = ds.dzStage === 'choix' ? 'pistes' : ds.dzStage; if (pr.stage === 'pistes' && !pr.pistes.length) pr.stage = 'brief'; if (pr.stage === 'iterations' && !D.doc.frames.some((f) => f.children.length)) pr.stage = 'brief'; renderRight(); return save(); }
    if (ds.dzRestore) { if (!confirm(tr('Revenir à cette version ? L\'état actuel est d\'abord enregistré comme version.'))) return; flushSave();
      try { const r = await api('/api/design/restore', { json: J({ file: D.file, id: ds.dzRestore }) }); snapshot(); D.doc = r.doc; D.sel = []; changed(); fit(); renderRight(); toast(tr('Version restaurée.')); } catch (err) { toast(err.message, { error: true }); } return; }
    if (t.id === 'dzSaveVersion') { const v = prompt(tr('Nom de la version :'), tr('Version du {date}', { date: new Date().toLocaleString() })); if (v) { await save(v); loadVersions(); } }
  });
  document.addEventListener('change', (e) => {
    if (!alive() || !D.doc || !e.target.closest('#dz')) return;
    const el = e.target, ds = el.dataset;
    if (el.id === 'dzFile') { const f = el.files[0]; el.value = ''; if (f) readImage(f); return; }
    if (Ecrans.change(el)) return;
    if (ds.dzProp) return setProp(ds.dzProp, el.value, { text: 'text' in ds });
    if (ds.dzColor) return setProp(ds.dzColor, el.value, { text: true });
    if (ds.dzCtext !== undefined && ds.dzCtext) return setProp(ds.dzCtext, el.value.trim(), { text: true });
    if (ds.dzGkey) { const n = get(D.sel[0]); const g = clone(n[ds.dzGkey]); g.stops[ds.dzGstop === '0' ? 0 : g.stops.length - 1].color = el.value; return setProp(ds.dzGkey, g, { text: true }); }
    if (ds.dzGangle) { const n = get(D.sel[0]); return setProp(ds.dzGangle, { ...clone(n[ds.dzGangle]), angle: +el.value || 0 }, { text: true }); }
    if ('dzFillstyle' in ds) return setProp('fillStyle', el.value, { text: true });
    if ('dzTextstyle' in ds) { setProp('textStyle', el.value, { text: true }); const n = get(D.sel[0]); if (n) { n.h = textHeight(resolve(n)); draw(); } return; }
    if ('dzPreset' in ds) { const p = D.meta.presets.find((x) => x.id === el.value); const n = get(D.sel[0]); if (!p || !n) return; snapshot(); Object.assign(n, { preset: p.id, w: p.w, h: p.h }); return changed(); }
    if (ds.dzCname || ds.dzCval) { snapshot(); const c = D.doc.styles.colors.find((x) => x.id === (ds.dzCname || ds.dzCval)); if (ds.dzCname) c.name = el.value.slice(0, 60); else c.value = el.value; return changed(); }
    if (ds.dzTname) { snapshot(); D.doc.styles.texts.find((x) => x.id === ds.dzTname).name = el.value.slice(0, 60); return changed({ redraw: false }); }
    if (ds.dzKname) { snapshot(); D.doc.components.find((x) => x.id === ds.dzKname).name = el.value.slice(0, 80); return changed(); }
    if (ds.dzBrief) { D.doc.project.brief[ds.dzBrief] = el.value.slice(0, 2000); clearTimeout(D.saveT); D.saveT = setTimeout(() => save(), 900); return; }
    if (el.name === 'dzScope') { D.aiScope = el.value; }
  });
  document.addEventListener('keydown', (e) => {
    if (!alive() || !D.doc || !q('#dzStage')) return;
    if (e.target.id === 'dzTextEdit') { if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) { e.preventDefault(); commitText(); } return; }
    if (e.target.id === 'dzAsk' && e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); const v = e.target.value; e.target.value = ''; aiSend(v); return; }
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
    if (typing || !D.host?.contains(document.activeElement) && document.activeElement !== document.body) return;
    const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
    if (k === ' ') { D.space = true; e.preventDefault(); return; }
    if (mod && k === 'z') { e.preventDefault(); return e.shiftKey ? redo() : undo(); }
    if (mod && k === 'y') { e.preventDefault(); return redo(); }
    if (mod && k === 'c') { copy(); return; }
    if (mod && k === 'x') { copy(true); return; }
    if (mod && k === 'd') { e.preventDefault(); return duplicate(); }
    if (mod && k === 'a') { e.preventDefault(); const f = curFrame(); return select(D.scope ? get(D.scope).children.map((n) => n.id) : (f?.children || []).filter((n) => !n.locked).map((n) => n.id)); }
    if (mod && k === 'g') { e.preventDefault(); return e.shiftKey ? ungroup() : group(); }
    if (mod && k === 's') { e.preventDefault(); return save(tr('Enregistrement manuel')).then(() => toast(tr('Version enregistrée.'))); }
    if (mod && (k === ']' || k === '[')) { e.preventDefault(); return order((k === ']' ? 1 : -1) * (e.shiftKey ? 2 : 1)); }
    if (mod && (k === '0')) { e.preventDefault(); return fit(); }
    if (mod && k === '1') { e.preventDefault(); return zoomAt(1); }
    if (mod && (k === '=' || k === '+')) { e.preventDefault(); return zoomAt(D.zoom * 1.25); }
    if (mod && k === '-') { e.preventDefault(); return zoomAt(D.zoom / 1.25); }
    if (mod) return;
    if (k === 'delete' || k === 'backspace') { e.preventDefault(); return removeSel(); }
    if (k === 'escape') { if (D.scope) { const s = D.scope; D.scope = D.idx.get(s)?.parents.at(-1)?.id || null; return select([s]); } D.tool = 'select'; renderEditorBar(); return select([]); }
    if (k === 'enter' && D.sel.length === 1) { const n = get(D.sel[0]); if (n?.type === 'text') { e.preventDefault(); return editText(n.id); } if (n?.type === 'group') { D.scope = n.id; return select([n.children.at(-1).id]); } }
    const arrows = { arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1] }[k];
    if (arrows) { e.preventDefault(); const s = e.shiftKey ? 10 : 1; return nudge(arrows[0] * s, arrows[1] * s); }
    const tool = TOOLS.find((x) => x[3].toLowerCase() === k); if (tool) { D.tool = tool[0]; renderEditorBar(); }
  });
  document.addEventListener('keyup', (e) => { if (e.key === ' ') D.space = false; });
  document.addEventListener('paste', async (e) => {
    if (!alive() || !D.doc || /^(INPUT|TEXTAREA)$/.test(e.target.tagName) || !q('#dzStage')) return;
    const file = [...(e.clipboardData?.files || [])].find((f) => f.type.startsWith('image/'));
    if (file) { e.preventDefault(); return readImage(file); }
    const txt = e.clipboardData?.getData('text/plain') || '';
    if (txt.startsWith('seydam-design:')) { e.preventDefault(); try { return paste(JSON.parse(txt.slice(14))); } catch { return; } }
    if (/^\s*<svg[\s\S]*<\/svg>\s*$/i.test(txt)) { e.preventDefault(); const blob = new Blob([txt], { type: 'image/svg+xml' }); return readImage(new File([blob], 'image.svg', { type: 'image/svg+xml' })); }
    if (D.clip) { e.preventDefault(); paste(); }
  });
  document.addEventListener('dragover', (e) => { if (alive() && e.target.closest?.('#dzStage')) e.preventDefault(); });
  document.addEventListener('drop', (e) => { if (!alive() || !e.target.closest?.('#dzStage')) return; e.preventDefault(); [...e.dataTransfer.files].filter((f) => f.type.startsWith('image/')).forEach(readImage); });
  window.addEventListener('resize', () => { if (alive() && D.doc) overlay(); });
  window.addEventListener('seydam:lang', () => { if (!alive()) return; if (D.doc) renderEditor(); else if (q('#dz')) renderList(); });

  window.Design = { mount, unmount, update, flush: flushSave, get mounted() { return D.mounted; }, get root() { return D.projectPath; }, get meta() { return D.meta; }, frameSvg, _state: D };
})();
