// Seydam AI — PDF dans le panneau de document : pages dessinées telles quelles (pdf.js), texte retouché en cliquant dedans, surlignage, notes,
// dessins, formes, images, signature dessinée, champs de formulaire, caviardage et pages. Le fichier est modifié côté serveur (pdf.py).
window.LecteurPdf = (cx) => {
  'use strict';
  const { D, pan, url, ops, modifiable } = cx;
  const BASE = '/ui/vendor/pdfjs/';
  let lib = null, v = null, tour = 0, ecrit = null, choix = null, outil = 'choisir', forme = 'rect', zoom = 'page', signature = null;
  const couleurs = { surligner: '#ffe066', texte: '#1c1c1c', dessin: '#1c3faa', forme: '#e03131', note: '#ffc078' };
  const svg = (d) => `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const OUTILS = [
    ['choisir', nt('Choisir et modifier le texte'), '<path d="M5 3l6 16 2.4-6.6L20 10z"/>'],
    ['surligner', nt('Surligner'), '<path d="M9 14l-4 4v2h4l3-3M9 14l8-9 4 4-9 8zM3 22h18"/>'],
    ['note', nt('Ajouter une note'), '<path d="M4 4h16v12H10l-6 5z"/>'],
    ['texte', nt('Ajouter du texte'), '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>'],
    ['dessin', nt('Dessiner'), '<path d="M4 20c3-9 5-9 6-5s3 3 5-3 4-5 5-4"/>'],
    ['forme', nt('Ajouter une forme'), '<rect x="3" y="3" width="11" height="11"/><circle cx="15" cy="15" r="6"/>'],
    ['cacher', nt('Caviarder : effacer pour de bon une zone'), '<rect x="3" y="8" width="18" height="8" fill="currentColor"/>']];
  const FORMES = [['rect', nt('Rectangle')], ['ellipse', nt('Ellipse')], ['line', nt('Ligne')], ['arrow', nt('Flèche')]];
  const LIBRES = ['FreeText', 'Ink', 'Stamp', 'Square', 'Circle', 'Line', 'Text'];
  const NOMS = { FreeText: nt('Texte ajouté'), Ink: nt('Dessin'), Stamp: nt('Image'), Square: nt('Rectangle'), Circle: nt('Ellipse'), Line: nt('Ligne'), Text: nt('Note'), Highlight: nt('Surlignage'), Underline: nt('Souligné'), StrikeOut: nt('Barré') };
  const vue = () => D.doc?.page || { pages: [], champs: [], notes: [] };
  const libre = () => modifiable() && !D.doc.alertes.length;
  const faire = (...l) => ops(l);

  // ── Barre d'outils ──
  function barre() {
    if (!libre()) return '';
    const b = (id, t, c, x = '') => `<button type="button" class="icon-btn" id="${id}" title="${t}" aria-label="${t}" ${x}>${svg(c)}</button>`;
    return `<div class="dp-forme lp-outils" role="toolbar" aria-label="${tr('Outils du PDF')}">
      ${OUTILS.map(([k, n, c]) => `<button type="button" class="icon-btn${outil === k ? ' on' : ''}" data-outil="${k}" aria-pressed="${outil === k}" title="${tr(n)}" aria-label="${tr(n)}">${svg(c)}</button>`).join('')}
      <select id="lpForme" aria-label="${tr('Forme')}" ${outil === 'forme' ? '' : 'hidden'}>${FORMES.map(([k, n]) => `<option value="${k}" ${k === forme ? 'selected' : ''}>${tr(n)}</option>`).join('')}</select>
      <label class="fm-coul" title="${tr('Couleur')}"><span style="border-color:${couleurs[outil] || couleurs.texte}">A</span><input type="color" id="lpCoul" aria-label="${tr('Couleur')}" value="${couleurs[outil] || couleurs.texte}"></label>
      <span id="lpEcrit" class="lp-ecrit" hidden><input type="number" id="lpTaille" min="3" max="300" step="0.5" aria-label="${tr('Taille')}" title="${tr('Taille')}"><button type="button" class="icon-btn" id="lpB" title="${tr('Gras')}" aria-label="${tr('Gras')}"><b>B</b></button><button type="button" class="icon-btn" id="lpI" title="${tr('Italique')}" aria-label="${tr('Italique')}"><i>I</i></button></span>
      ${b('lpImage', tr('Ajouter une image'), '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M4 18l6-5 4 3 3-3 4 4"/>')}
      <button type="button" class="toggle-chip" id="lpSigner" title="${tr('Poser une signature dessinée')}">${svg('<path d="M3 17c4-12 7-12 6-5s2 5 4 1 3-2 3 1 2 2 5 0M3 21h18"/>')}<span>${tr('Signer')}</span></button>
      ${b('lpOte', tr('Supprimer l\'élément choisi'), '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>', 'disabled')}
      <select id="lpPages" aria-label="${tr('Pages')}" title="${tr('Pages')}"><option value="">${tr('Pages')}</option><option value="droite">${tr('Tourner la page')}</option><option value="haut">${tr('Monter la page')}</option><option value="bas">${tr('Descendre la page')}</option><option value="blanche">${tr('Ajouter une page blanche après')}</option><option value="joindre">${tr('Ajouter un autre PDF après…')}</option><option value="extraire">${tr('Extraire des pages…')}</option><option value="oter">${tr('Supprimer la page')}</option><option value="figer">${tr('Rendre les ajouts définitifs')}</option></select>
      <input type="file" id="lpFichier" hidden>${zoomer()}</div>`;
  }
  const zoomer = () => `<select id="lpZoom" aria-label="${tr('Zoom')}" title="${tr('Zoom')}">${[['page', tr('Largeur')], ['0.75', '75 %'], ['1', '100 %'], ['1.5', '150 %'], ['2', '200 %']].map(([k, n]) => `<option value="${k}" ${k === zoom ? 'selected' : ''}>${n}</option>`).join('')}</select>`;
  const teinte = (c) => { const i = $('#lpCoul'); if (!i) return; if (c) i.value = c; i.previousElementSibling.style.borderColor = i.value; };
  function prendre(k) {
    finir(); outil = k; choisir(null);
    pan().querySelectorAll('[data-outil]').forEach((b) => { const o = b.dataset.outil === k; b.classList.toggle('on', o); b.setAttribute('aria-pressed', o); });
    if ($('#lpForme')) $('#lpForme').hidden = k !== 'forme';
    teinte(couleurs[k] || couleurs.texte);
    if (v) v.liste.dataset.outil = k;
  }

  // ── Pages ──
  async function pdfjs() {
    if (!lib) { lib = await import(BASE + 'pdf.min.mjs'); lib.GlobalWorkerOptions.workerSrc = BASE + 'pdf.worker.min.mjs'; }
    return lib;
  }
  async function montrer(corps, haut) {
    const t = ++tour, d = D.doc, vieux = v;
    finir(false); choix = null;
    const garde = vieux && vieux.id === d.id ? [...vieux.liste.querySelectorAll('.lp-page')].map((x) => x.querySelector('canvas')) : [];
    const liste = document.createElement('div');
    liste.className = 'lp-liste'; liste.dataset.outil = libre() ? outil : 'lire';
    v = { id: d.id, corps, liste, pages: [], echelle: 1, doc: null, obs: null };
    corps.replaceChildren(liste);
    poser(garde); corps.scrollTop = haut;
    try {
      const L = await pdfjs(), r = await fetch(url(`/${d.id}/file?n=${D.n}`));
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
      const data = new Uint8Array(await r.arrayBuffer());
      if (t !== tour) return;
      const doc = await L.getDocument({ data, cMapUrl: BASE + 'cmaps/', cMapPacked: true, standardFontDataUrl: BASE + 'standard_fonts/', wasmUrl: BASE + 'wasm/', useWasm: false, isEvalSupported: false, enableXfa: false }).promise;
      if (t !== tour) { doc.loadingTask?.destroy(); return; }
      v.doc = doc; vieux?.doc?.loadingTask?.destroy();
      observer();
    } catch (e) { if (t === tour) { console.warn('pdf', e); liste.innerHTML = `<p class="muted dp-attente">${tr('Ce PDF ne peut pas être affiché ici.')}</p>`; } }
  }
  function poser(garde = []) {
    const { liste, corps } = v, l = corps.clientWidth - 24;
    v.larg = corps.clientWidth;
    v.pages = vue().pages.map((p, i) => {
      const [x0, y0, x1, y1] = p.rect, tourne = p.rot % 180 !== 0, w = tourne ? y1 - y0 : x1 - x0, h = tourne ? x1 - x0 : y1 - y0;
      const e = zoom === 'page' ? Math.min(1.8, Math.max(0.2, l / w)) : +zoom * 96 / 72;
      const el = document.createElement('section'); el.className = 'lp-page'; el.dataset.i = i; el.setAttribute('aria-label', tr('Page {n}', { n: i + 1 }));
      el.style.width = w * e + 'px'; el.style.height = h * e + 'px';
      if (garde[i]) el.append(garde[i]);
      const dessus = document.createElement('div'); dessus.className = 'lp-dessus'; el.append(dessus);
      return { i, el, dessus, e, w, h, p, fait: false };
    });
    liste.replaceChildren(...v.pages.map((p) => p.el));
    v.pages.forEach(habiller);
  }
  function observer() {
    v.obs?.disconnect();
    const vu = v;
    v.obs = new IntersectionObserver((l) => l.forEach((x) => {
      const p = vu.pages[+x.target.dataset.i]; if (!p || vu !== v) return;
      p.proche = x.isIntersecting;
      if (x.isIntersecting) peindre(p); else if (p.fait && vu.pages.length > 12) { p.el.querySelector('canvas')?.remove(); p.fait = false; }
    }), { root: v.corps, rootMargin: '900px 0px' });
    v.pages.forEach((p) => v.obs.observe(p.el));
  }
  async function peindre(p) {
    if (p.fait || !v?.doc) return; p.fait = true;
    const vu = v;
    try {
      const pg = await vu.doc.getPage(p.i + 1), px = Math.min(devicePixelRatio || 1, 2.5, 4200 / Math.max(p.w * p.e, p.h * p.e)), vp = pg.getViewport({ scale: p.e * px });
      const c = document.createElement('canvas'); c.width = Math.round(vp.width); c.height = Math.round(vp.height);
      await pg.render({ canvas: c, viewport: vp, annotationMode: lib.AnnotationMode.ENABLE }).promise;
      if (vu !== v || !p.proche) { p.fait = false; return; }
      p.el.querySelector('canvas')?.remove(); p.el.prepend(c);
    } catch (e) { p.fait = false; console.warn('page', e); }
  }

  // ── Repères : points du PDF (origine en bas à gauche) ⇄ points affichés (origine en haut à gauche, page tournée) ──
  function versEcran(p, x, y) {
    const [x0, y0, x1, y1] = p.p.rect;
    return { 0: [x - x0, y1 - y], 90: [y - y0, x - x0], 180: [x1 - x, y - y0], 270: [y1 - y, x1 - x] }[p.p.rot].map((n) => n * p.e);
  }
  function versPdf(p, a, b) {
    const [x0, y0, x1, y1] = p.p.rect; a /= p.e; b /= p.e;
    return { 0: [x0 + a, y1 - b], 90: [x0 + b, y0 + a], 180: [x1 - a, y0 + b], 270: [x1 - b, y1 - a] }[p.p.rot];
  }
  function boite(p, r) { const a = versEcran(p, r[0], r[1]), b = versEcran(p, r[2], r[3]); return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])]; }
  const rectPdf = (p, l, t, w, h) => { const a = versPdf(p, l, t), b = versPdf(p, l + w, t + h); return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])]; };
  const placer = (el, b) => { el.style.cssText += `;inset-inline-start:${b[0]}px;top:${b[1]}px;width:${b[2]}px;height:${b[3]}px`; return el; };
  const elt = (cls, b, x = {}) => Object.assign(placer(document.createElement(x.balise || 'div'), b), { className: cls }, x.p || {});

  // ── Ce qui se touche au-dessus de la page : textes, annotations, champs ──
  function habiller(p) {
    const ed = libre(), out = [];
    if (D.compare) {
      for (const b of D.doc.blocs) if (b.page === p.i && b.etat && b.etat !== 'retire') out.push(elt(`lp-chg e-${b.etat}`, boite(p, b.rect), { p: { title: b.avant ? tr('Avant : {texte}', { texte: b.avant.text }) : tr('Ajouté') } }));
      p.dessus.replaceChildren(...out); return;
    }
    if (ed) for (const b of D.doc.blocs) if (b.page === p.i) {
      const x = elt('lp-bloc' + (b.fixe ? ' fixe' : ''), boite(p, b.rect), { balise: 'button' });
      x.type = 'button'; x.dataset.t = b.id; x.title = b.fixe ? tr('Ce texte ne peut pas être réécrit : couvre-le et ajoute un texte.') : tr('Modifier ce texte'); x.setAttribute('aria-label', b.text.slice(0, 200)); out.push(x);
    }
    for (const n of vue().notes) if (n.page === p.i) {
      const x = elt('lp-note' + (LIBRES.includes(n.type) ? ' bouge' : ''), boite(p, n.rect)); x.dataset.n = n.n; x.tabIndex = ed ? 0 : -1;
      x.title = n.type === 'FreeText' || !n.texte ? tr(NOMS[n.type] || 'Annotation') : n.texte; x.setAttribute('role', 'group'); x.setAttribute('aria-label', x.title);
      if (ed && LIBRES.includes(n.type) && n.type !== 'Text') x.innerHTML = '<i class="lp-coin"></i>';
      out.push(x);
    }
    for (const c of vue().champs) for (const w of c.cadres) if (w.page === p.i) out.push(champ(p, c, w, ed));
    p.dessus.replaceChildren(...out);
  }
  function champ(p, c, w, ed) {
    const nom = c.titre || c.nom; let x;
    if (c.type === 'signature') { x = elt('lp-champ sign', boite(p, w.rect), { balise: 'button' }); x.type = 'button'; x.dataset.signer = p.i; x.textContent = c.valeur ? '' : tr('Signer ici'); } else if (c.type === 'choix') {
      x = elt('lp-champ', boite(p, w.rect), { balise: 'select' }); x.innerHTML = ['', ...c.options].map((o) => `<option ${o === c.valeur ? 'selected' : ''}>${esc(o)}</option>`).join('');
    } else if (c.type === 'case' || c.type === 'radio') { x = elt('lp-champ coche', boite(p, w.rect), { balise: 'input' }); x.type = c.type === 'case' ? 'checkbox' : 'radio'; x.name = 'lp-' + c.nom; x.checked = c.valeur === w.etat; x.dataset.etat = w.etat; } else {
      x = elt('lp-champ', boite(p, w.rect), { balise: c.lignes ? 'textarea' : 'input' }); x.value = c.valeur; x.style.fontSize = Math.min(13, (w.rect[3] - w.rect[1]) * 0.66) * p.e + 'px';
    }
    x.dataset.champ = c.nom; x.title = nom; x.setAttribute('aria-label', nom); x.disabled = !ed || c.fixe;
    return x;
  }

  // ── Écrire dans la page ──
  function zoneEcrire(p, b, texte, st, valider) {
    finir();
    const z = document.createElement('textarea'); z.className = 'lp-zone'; z.value = texte; z.dir = 'auto'; z.spellcheck = true;
    placer(z, b); z.style.height = 'auto';
    const s = { size: st.size, color: st.color, bold: !!st.bold, italic: !!st.italic }, d0 = { ...s };
    const peint = () => { Object.assign(z.style, { fontSize: s.size * p.e + 'px', lineHeight: st.pas ? st.pas * p.e + 'px' : '1.25', color: s.color, fontWeight: s.bold ? 700 : 400, fontStyle: s.italic ? 'italic' : 'normal', fontFamily: `'${st.font || 'Arial'}', Arial, sans-serif` }); tenir(); };
    const tenir = () => { z.style.height = '0'; z.style.height = Math.max(b[3], z.scrollHeight) + 'px'; };
    ecrit = { z, s, peint, fini: (garder) => { const t = z.value, chg = Object.fromEntries(Object.entries(s).filter(([k, x]) => x !== d0[k])); z.remove(); if (garder && (t !== texte || Object.keys(chg).length)) valider(t, chg, s); } };
    z.addEventListener('input', tenir);
    z.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Escape') { e.preventDefault(); finir(false); } else if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); finir(); }
    });
    z.addEventListener('focusout', (e) => { if (!e.relatedTarget?.closest?.('.lp-outils') && document.hasFocus()) finir(); });
    p.dessus.append(z); peint(); $('#lpEcrit').hidden = false; $('#lpTaille').value = s.size; teinte(s.color); etatBI(); z.focus({ preventScroll: true });
  }
  function etatBI() { $('#lpB')?.classList.toggle('on', !!ecrit?.s.bold); $('#lpI')?.classList.toggle('on', !!ecrit?.s.italic); }
  function finir(garder = true) {
    const e = ecrit; if (!e) return; ecrit = null;
    if ($('#lpEcrit')) $('#lpEcrit').hidden = true; teinte(couleurs[outil] || couleurs.texte);
    e.fini(garder);
  }
  function ecrireBloc(p, id) {
    const b = D.doc.blocs.find((x) => x.id === id); if (!b) return;
    if (b.fixe) { toast(tr('Ce texte ne peut pas être réécrit : couvre-le et ajoute un texte.')); return; }
    const c = boite(p, b.rect); c[2] = Math.max(c[2] + 12, b.lignes.length > 1 ? 0 : Math.min(c[2] * 1.5 + 40, p.w * p.e - c[0] - 8));
    zoneEcrire(p, c, b.text, { size: b.taille, color: '#' + b.couleur.toLowerCase(), bold: b.gras, italic: b.italique, font: b.police, pas: b.lignes.length > 1 ? (b.rect[3] - b.rect[1]) / b.lignes.length : 0 },
      (t, chg) => faire(t.trim() ? { op: 'replace', id, text: t, ...chg } : { op: 'delete', id }));
  }
  function ecrireAjout(p, x, y, n) {
    const st = n?.style ? n.style.split('|') : null, s = st ? { font: st[0], size: +st[1], color: '#' + st[2].toLowerCase(), bold: st[3] === '1', italic: st[4] === '1' } : { font: 'Arial', size: 12, color: couleurs.texte };
    const b = n ? boite(p, n.rect) : [x, y, Math.min(240, Math.max(80, p.w * p.e - x - 6)), 20];
    zoneEcrire(p, b, n?.texte || '', s, (t, chg, f) => {
      const l = n ? [{ op: 'delete_note', page: p.i + 1, n: n.n }] : [];
      if (t.trim()) l.push({ op: 'text', page: p.i + 1, x: b[0] / p.e, y: b[1] / p.e, text: t, size: f.size, color: f.color, bold: f.bold, italic: f.italic, font: s.font, ...(n ? { width: b[2] / p.e } : {}) });
      if (l.length) faire(...l);
    });
  }

  // ── Choisir, déplacer, agrandir ──
  function choisir(el) {
    v?.liste.querySelector('.lp-note.choisi')?.classList.remove('choisi');
    choix = el ? { p: +el.closest('.lp-page').dataset.i, n: +el.dataset.n } : null; el?.classList.add('choisi');
    if ($('#lpOte')) $('#lpOte').disabled = !choix;
  }
  const oter = () => { if (choix) { const c = choix; choisir(null); faire({ op: 'delete_note', page: c.p + 1, n: c.n }); } };
  function glisser(e, p, el) {
    const b0 = [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight], coin = e.target.closest('.lp-coin'), x0 = e.clientX, y0 = e.clientY; let b = b0, bouge = false;
    const note = vue().notes.find((n) => n.page === p.i && n.n === +el.dataset.n);
    suivre(e, el, (m) => {
      const dx = m.clientX - x0, dy = m.clientY - y0; if (!bouge && Math.hypot(dx, dy) < 4) return; bouge = true;
      if (coin) { const w = Math.max(8, b0[2] + dx), h = note.type === 'Stamp' ? w * b0[3] / b0[2] : Math.max(6, b0[3] + dy); b = [b0[0], b0[1], w, h]; } else b = [Math.min(p.w * p.e - 8, Math.max(8 - b0[2], b0[0] + dx)), Math.min(p.h * p.e - 8, Math.max(8 - b0[3], b0[1] + dy)), b0[2], b0[3]];
      el.style.insetInlineStart = b[0] + 'px'; el.style.top = b[1] + 'px'; el.style.width = b[2] + 'px'; el.style.height = b[3] + 'px';
    }, () => { if (bouge) faire({ op: 'move_note', page: p.i + 1, n: note.n, rect: rectPdf(p, ...b) }); });
  }
  function suivre(e, el, bouge, fin) {
    e.preventDefault(); try { el.setPointerCapture(e.pointerId); } catch { /* pointeur déjà relâché */ }
    const stop = (ok) => () => { el.removeEventListener('pointermove', bouge); el.removeEventListener('pointerup', a); el.removeEventListener('pointercancel', z); if (ok) fin(); else if (v) v.pages.forEach(habiller); };
    const a = stop(true), z = stop(false);
    el.addEventListener('pointermove', bouge); el.addEventListener('pointerup', a); el.addEventListener('pointercancel', z);
  }

  // ── Outils : surligner, caviarder, dessiner, formes ──
  function lignesSous(p, a, b) {      // lignes de texte entre deux points, comme une sélection
    const l = []; for (const x of D.doc.blocs) if (x.page === p.i) for (const r of x.lignes) l.push({ r: boite(p, r), o: x, g: r });
    const [h, f] = a[1] <= b[1] ? [a, b] : [b, a], dans = (q) => l.find((x) => q[0] >= x.r[0] - 4 && q[0] <= x.r[0] + x.r[2] + 4 && q[1] >= x.r[1] - 2 && q[1] <= x.r[1] + x.r[3] + 2);
    const deb = dans(h), fin = dans(f); if (!deb && !fin) return l.filter((x) => x.r[1] + x.r[3] / 2 > h[1] && x.r[1] + x.r[3] / 2 < f[1] && x.r[0] < Math.max(a[0], b[0]) && x.r[0] + x.r[2] > Math.min(a[0], b[0])).map((x) => x.g);
    if (deb && fin && Math.abs(deb.r[1] - fin.r[1]) < 3) { const g = Math.min(a[0], b[0]), d = Math.max(a[0], b[0]); return l.filter((x) => Math.abs(x.r[1] - deb.r[1]) < 3 && x.r[0] < d && x.r[0] + x.r[2] > g).map((x) => { const u = Math.max(x.r[0], g), w = Math.min(x.r[0] + x.r[2], d) - u; return rectPdf(p, u, x.r[1], w, x.r[3]); }).filter((r) => r[2] - r[0] > 1 && r[3] - r[1] > 1); }
    const col = (deb || fin).r;
    return l.filter((x) => x.r[1] > h[1] - x.r[3] && x.r[1] < f[1] && x.r[0] < col[0] + col[2] && x.r[0] + x.r[2] > col[0]).map((x) => {
      const u = x === deb ? Math.max(x.r[0], h[0]) : x.r[0], z = x === fin ? Math.min(x.r[0] + x.r[2], f[0]) : x.r[0] + x.r[2]; return rectPdf(p, u, x.r[1], Math.max(1, z - u), x.r[3]);
    });
  }
  function tracer(e, p) {
    const r = p.dessus.getBoundingClientRect(), ou = (m) => [Math.min(r.width, Math.max(0, m.clientX - r.left)), Math.min(r.height, Math.max(0, m.clientY - r.top))];
    const a = ou(e); let b = a; const pts = [a], k = outil, c = couleurs[k];
    const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('class', 'lp-trace'); p.dessus.append(s);
    const dessine = () => {
      const x = Math.min(a[0], b[0]), y = Math.min(a[1], b[1]), w = Math.abs(a[0] - b[0]), h = Math.abs(a[1] - b[1]);
      s.innerHTML = k === 'dessin' ? `<polyline points="${pts.map((q) => q.join()).join(' ')}" fill="none" stroke="${c}" stroke-width="${2 * p.e}" stroke-linecap="round" stroke-linejoin="round"/>`
        : k === 'surligner' ? lignesSous(p, a, b).map((g) => { const q = boite(p, g); return `<rect x="${q[0]}" y="${q[1]}" width="${q[2]}" height="${q[3]}" fill="${c}" fill-opacity=".5"/>`; }).join('')
          : k === 'forme' && forme !== 'rect' ? (forme === 'ellipse' ? `<ellipse cx="${x + w / 2}" cy="${y + h / 2}" rx="${w / 2}" ry="${h / 2}" fill="none" stroke="${c}" stroke-width="2"/>` : `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="${c}" stroke-width="2"/>`)
            : `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${k === 'cacher' ? '#000' : 'none'}" fill-opacity=".6" stroke="${c || '#000'}" stroke-width="2"/>`;
    };
    suivre(e, p.dessus, (m) => { for (const x of (k === 'dessin' && m.getCoalescedEvents?.().length ? m.getCoalescedEvents() : [m])) { b = ou(x); if (k === 'dessin') pts.push(b); } dessine(); }, () => {
      s.remove(); const page = p.i + 1, petit = Math.hypot(a[0] - b[0], a[1] - b[1]) < 5;
      if (k === 'dessin') faire({ op: 'ink', page, color: c, paths: [pts.filter((q, i) => !i || i === pts.length - 1 || Math.hypot(q[0] - pts[i - 1][0], q[1] - pts[i - 1][1]) > 0.7).map((q) => versPdf(p, ...q))] });
      else if (petit) return;
      else if (k === 'surligner') { const l = lignesSous(p, a, b); if (l.length) faire({ op: 'highlight', page, color: c, rects: l }); else toast(tr('Aucun texte ici.')); } else if (k === 'forme') faire({ op: 'shape', page, shape: forme, color: c, rect: forme === 'line' || forme === 'arrow' ? [...versPdf(p, ...a), ...versPdf(p, ...b)] : rectPdf(p, Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])) });
      else if (confirm(tr('Effacer pour de bon ce qui est dans cette zone ? Les versions précédentes, gardées ici, contiennent encore le texte ; le fichier téléchargé ne le contient plus.'))) faire({ op: 'redact', page, rect: rectPdf(p, Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])) });
    });
  }

  // ── Images et signature ──
  const hautDe = (p) => p.el.getBoundingClientRect().top - v.corps.getBoundingClientRect().top + v.corps.scrollTop;
  function pageVue() { if (!v) return null; const m = v.corps.scrollTop + v.corps.clientHeight / 2; return v.pages.find((p) => hautDe(p) + p.el.offsetHeight >= m) || v.pages.at(-1); }
  function poserImage(data, large, sig, i) {
    const p = i == null ? pageVue() : v.pages[i], l = Math.min(large, p.w * 0.6), c = vue().champs.find((x) => x.type === 'signature' && !x.valeur && x.cadres[0].page === p.i);
    const y = Math.max(10, Math.min(p.h - 60, (v.corps.scrollTop + v.corps.clientHeight * 0.4 - hautDe(p)) / p.e));
    prendre('choisir');
    const place = sig && c ? (() => { const b = boite(p, c.cadres[0].rect); return { x: b[0] / p.e + 2, y: b[1] / p.e + 1, width: Math.min(b[2] / p.e - 4, 3 * b[3] / p.e) }; })() : { x: (p.w - l) / 2, y, width: l };
    faire({ op: 'image', page: p.i + 1, ...place, data, ...(sig ? { signature: true } : {}) });
  }
  function signer(i) {
    const d = document.createElement('dialog'); d.className = 'lp-signature';
    d.innerHTML = `<h3>${tr('Ta signature')}</h3><p class="muted">${tr('Dessine-la à la souris ou au doigt. C\'est une image de signature : elle n\'a pas la valeur d\'une signature électronique certifiée.')}</p><canvas width="900" height="300" aria-label="${tr('Zone de signature')}"></canvas>
      <label>${tr('Ou écris ton nom')}<input type="text" maxlength="60" autocomplete="name"></label><div class="lp-pied"><button type="button" class="btn ghost" data-q="vide">${tr('Effacer')}</button><span class="spacer"></span><button type="button" class="btn" data-q="non">${tr('Annuler')}</button><button type="button" class="btn primary" data-q="oui">${tr('Poser sur la page')}</button></div>`;
    document.body.append(d);
    const c = d.querySelector('canvas'), g = c.getContext('2d'), nom = d.querySelector('input'); let plein = false, av = null;
    const net2 = () => { g.clearRect(0, 0, 900, 300); Object.assign(g, { lineWidth: 5, lineCap: 'round', lineJoin: 'round', strokeStyle: '#14296b', fillStyle: '#14296b' }); plein = false; };
    net2(); if (signature) { const m = new Image(); m.onload = () => { const k = Math.min(860 / m.width, 260 / m.height, 1.5); g.drawImage(m, 20, 20, m.width * k, m.height * k); plein = true; }; m.src = signature; }
    const ou = (e) => { const r = c.getBoundingClientRect(); return [(e.clientX - r.left) * 900 / r.width, (e.clientY - r.top) * 300 / r.height]; };
    c.addEventListener('pointerdown', (e) => { e.preventDefault(); c.setPointerCapture(e.pointerId); av = ou(e); plein = true; g.beginPath(); g.arc(...av, 2.4, 0, 7); g.fill(); });
    c.addEventListener('pointermove', (e) => { if (!av) return; for (const x of e.getCoalescedEvents?.().length ? e.getCoalescedEvents() : [e]) { const q = ou(x); g.beginPath(); g.moveTo(...av); g.lineTo(...q); g.stroke(); av = q; } });
    for (const x of ['pointerup', 'pointercancel']) c.addEventListener(x, () => { av = null; });
    nom.addEventListener('input', () => { net2(); if (!nom.value.trim()) return; let t = 130; do { g.font = `italic ${t}px 'Caveat', 'Segoe Script', 'Snell Roundhand', cursive`; t -= 6; } while (g.measureText(nom.value).width > 840 && t > 20); g.fillText(nom.value, 30, 190); plein = true; });
    d.addEventListener('close', () => d.remove());
    d.addEventListener('click', (e) => {
      const q = e.target.closest('[data-q]')?.dataset.q; if (!q) return;
      if (q === 'vide') { net2(); nom.value = ''; return; } if (q === 'non') { d.close(); return; }
      if (!plein) { toast(tr('La zone de signature est vide.')); return; }
      const im = g.getImageData(0, 0, 900, 300).data; let a = 900, b = 300, x = 0, y = 0;
      for (let i2 = 3, k = 0; i2 < im.length; i2 += 4, k++) if (im[i2]) { const u = k % 900, w = (k / 900) | 0; if (u < a) a = u; if (u > x) x = u; if (w < b) b = w; if (w > y) y = w; }
      const o = document.createElement('canvas'); o.width = x - a + 9; o.height = y - b + 9; o.getContext('2d').drawImage(c, 4 - a, 4 - b);
      signature = o.toDataURL('image/png'); d.close(); poserImage(signature, 170, true, i);
    });
    d.showModal();
  }
  const base64 = (f) => new Promise((ok, ko) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => ko(r.error); r.readAsDataURL(f); });
  function demander(types, suite) { const f = $('#lpFichier'); f.value = ''; f.accept = types; f.onchange = async () => { if (f.files[0]) try { suite(await base64(f.files[0])); } catch (e) { toast(e.message, { error: true }); } }; f.click(); }
  async function surPages(q) {
    const p = pageVue(); if (!p) return; const n = p.i + 1;
    if (q === 'droite') faire({ op: 'rotate', pages: String(n), angle: 90 }); else if (q === 'haut' && n > 1) faire({ op: 'move_page', pages: String(n), to: n - 1 }); else if (q === 'bas' && n < v.pages.length) faire({ op: 'move_page', pages: String(n), to: n + 1 });
    else if (q === 'blanche') faire({ op: 'insert_page', after: n }); else if (q === 'joindre') demander('application/pdf,.pdf', (data) => faire({ op: 'append', after: n, data }));
    else if (q === 'oter') { if (v.pages.length > 1) faire({ op: 'delete_pages', pages: String(n) }); else toast(tr('Il faut garder au moins une page.')); } else if (q === 'figer') faire({ op: 'flatten' });
    else if (q === 'extraire') { const r = prompt(tr('Pages à extraire (par exemple 2-4,7)'), String(n)); if (r?.trim()) { const l = await fetch(url(`/${D.doc.id}/file?n=${D.n}&pages=${encodeURIComponent(r.trim())}`)); if (!l.ok) { toast((await l.json().catch(() => ({}))).detail || l.statusText, { error: true }); return; } const u = URL.createObjectURL(await l.blob()); Object.assign(document.createElement('a'), { href: u, download: D.doc.name.replace(/\.pdf$/i, '') + '-pages.pdf' }).click(); setTimeout(() => URL.revokeObjectURL(u), 30000); } }
  }

  // ── Événements ──
  function brancher() {
    const p0 = pan(), actif = () => v && D.doc?.ext === '.pdf', pageDe = (e) => v?.pages[+e.target.closest?.('.lp-page')?.dataset.i];
    p0.addEventListener('pointerdown', (e) => {
      if (!actif() || e.button) return; const p = pageDe(e); if (!p || !libre() || e.target.closest('.lp-zone, .lp-champ')) return;
      if (outil === 'choisir') { const n = e.target.closest('.lp-note'); choisir(n); if (n?.classList.contains('bouge')) { n.focus({ preventScroll: true }); glisser(e, p, n); } return; }
      if (['surligner', 'dessin', 'forme', 'cacher'].includes(outil)) tracer(e, p);
    });
    p0.addEventListener('click', (e) => {
      if (!actif()) return; const t = e.target.closest('button');
      if (t?.dataset.outil) { prendre(t.dataset.outil); return; } if (t?.id === 'lpImage') { demander('image/png,image/jpeg', (d) => poserImage(d, 220)); return; } if (t?.id === 'lpSigner') { signer(); return; } if (t?.id === 'lpOte') { oter(); return; }
      if ((t?.id === 'lpB' || t?.id === 'lpI') && ecrit) { const k = t.id === 'lpB' ? 'bold' : 'italic'; ecrit.s[k] = !ecrit.s[k]; ecrit.peint(); etatBI(); ecrit.z.focus(); return; }
      if (t?.dataset.signer) { if (libre()) signer(+t.dataset.signer); return; }
      const p = pageDe(e); if (!p || !libre() || e.target.closest('.lp-zone, .lp-champ, .lp-note')) return;
      const r = p.dessus.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      if (outil === 'choisir' && t?.dataset.t) ecrireBloc(p, +t.dataset.t);
      else if (outil === 'texte') { const c = [x, Math.max(0, y - 8)]; prendre('choisir'); ecrireAjout(p, ...c); } else if (outil === 'note') { const s = prompt(tr('Texte de la note')); prendre('choisir'); if (s?.trim()) faire({ op: 'note', page: p.i + 1, x: Math.min(p.w - 18, x / p.e), y: Math.min(p.h - 18, y / p.e), text: s, color: couleurs.note }); }
    });
    p0.addEventListener('dblclick', (e) => {
      if (!actif() || !libre()) return; const el = e.target.closest('.lp-note'), p = pageDe(e); if (!el || !p) return;
      const n = vue().notes.find((x) => x.page === p.i && x.n === +el.dataset.n); if (n?.type === 'FreeText') ecrireAjout(p, 0, 0, n);
      else if (n?.type === 'Text') { const s = prompt(tr('Texte de la note'), n.texte); if (s?.trim() && s !== n.texte) faire({ op: 'delete_note', page: p.i + 1, n: n.n }, { op: 'note', page: p.i + 1, rect: n.rect, text: s, ...(n.couleur ? { color: '#' + n.couleur } : {}) }); }
    });
    p0.addEventListener('keydown', (e) => {
      if (!actif() || !libre() || e.target.closest('input, textarea, select')) return;
      const n = e.target.closest('.lp-note');
      if ((e.key === 'Delete' || e.key === 'Backspace') && (choix || n)) { e.preventDefault(); if (n) choisir(n); oter(); } else if (e.key === 'Escape') prendre('choisir');
      else if (n && e.key === 'Enter') { e.preventDefault(); choisir(n); n.dispatchEvent(new MouseEvent('dblclick', { bubbles: true })); }
    });
    p0.addEventListener('input', (e) => { if (e.target.id === 'lpCoul') teinte(); if (!ecrit) { if (e.target.id === 'lpCoul') couleurs[outil in couleurs ? outil : 'texte'] = e.target.value; return; } if (e.target.id === 'lpTaille') { const t = +e.target.value; if (t >= 3 && t <= 300) { ecrit.s.size = t; ecrit.peint(); } } else if (e.target.id === 'lpCoul') { ecrit.s.color = e.target.value; ecrit.peint(); } });
    p0.addEventListener('change', (e) => {
      if (!actif()) return; const t = e.target;
      if (t.id === 'lpForme') forme = t.value; else if (t.id === 'lpZoom') { zoom = t.value; refaire(); } else if (t.id === 'lpPages') { const q = t.value; t.value = ''; surPages(q); } else if (t.dataset.champ) faire({ op: 'fill', field: t.dataset.champ, value: t.type === 'checkbox' ? t.checked : t.type === 'radio' ? t.dataset.etat : t.value });
    });
  }
  function refaire() { if (!v) return; const p = pageVue(), part = p ? (v.corps.scrollTop - hautDe(p)) / p.el.offsetHeight : 0; finir(); poser(v.pages.map((x) => x.el.querySelector('canvas'))); const q = p && v.pages[p.i]; if (q) v.corps.scrollTop = hautDe(q) + part * q.el.offsetHeight; if (v.doc) observer(); }
  return { montrer, barre, brancher, ajuster: () => { if (v && D.doc?.ext === '.pdf' && zoom === 'page' && !ecrit && v.corps.clientWidth && Math.abs(v.corps.clientWidth - v.larg) > 6) refaire(); }, pret: () => finir(),
    quitter: () => { tour++; finir(false); v?.obs?.disconnect(); v?.doc?.loadingTask?.destroy(); v = null; choix = null; outil = 'choisir'; } };
};
