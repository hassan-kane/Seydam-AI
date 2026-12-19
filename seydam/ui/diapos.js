// Seydam AI — présentations PowerPoint dans le panneau de document : chaque diapositive est dessinée telle quelle, et une zone
// transparente posée sur chaque bloc permet de le choisir, de l'écrire, de le déplacer ou de l'agrandir (blocs : presentations.py).
window.Diapos = (cx) => {
  'use strict';
  const { D, pan, url, ops, parId, html, tableau, modifiable, orig, texte } = cx;
  const PX = 96 / 2.54;                 // la feuille est dessinée à 96 points par pouce
  let lib, vue = null, ed = null, choix = null;      // vue : présentation affichée ; ed : zone en cours d'écriture ; choix : zone choisie
  const charge = () => (lib ||= import('/ui/pptx/pptx-renderer.js').catch((e) => { lib = null; throw e; }));
  const fin = (v) => { v?.guet?.disconnect(); v?.poignees.forEach((h) => h?.dispose?.()); v?.medias.forEach((u) => URL.revokeObjectURL(u)); };
  const bt = (a, t, c, x = '') => `<button type="button" class="icon-btn" data-d="${a}" title="${t}" aria-label="${t}" ${x}>${c}</button>`;

  // ── Affichage ──
  async function montrer(corps) {
    const tour = ++D.tour, d = D.doc, n = D.n, vieux = vue, haut = corps.scrollTop;
    if (d.vuePptx?.n !== n || d.vuePptx?.rev !== d.rev) {
      const [r, L] = await Promise.all([fetch(url(`/${d.id}/view?n=${n}`)), charge()]);
      if (!r.ok) throw new Error(r.statusText);
      d.vuePptx = { n, rev: d.rev, pres: L.buildPresentation(await L.parseZip(await r.arrayBuffer(), L.RECOMMENDED_ZIP_LIMITS)) };
    }
    if (tour !== D.tour || D.doc !== d) return false;
    const pres = d.vuePptx.pres, nouv = { pres, poignees: [], medias: new Map(), corps, doc: d.id, W: pres.width, H: pres.height };
    const boite = document.createElement('div'); boite.className = 'ds-liste';
    const perdus = new Map();
    if (D.compare) d.blocs.forEach((b) => { if (b.etat === 'retire' || b.avant) { const k = Math.min(b.slide, pres.slides.length) - 1; perdus.set(k, [...(perdus.get(k) || []), b]); } });
    pres.slides.forEach((s, i) => boite.append(feuille(i, perdus.get(i))));
    nouv.boite = boite;
    const largeur = () => Math.max(160, Math.min(corps.clientWidth - 24, 1100));
    nouv.k = largeur() / nouv.W; boite.style.setProperty('--k', nouv.k); boite.style.setProperty('--w', nouv.W + 'px'); boite.style.setProperty('--h', nouv.H + 'px');
    const L = await charge(), dessiner = (i) => {
      if (nouv.poignees[i]) return nouv.poignees[i].ready;
      const h = L.renderSlide(pres, pres.slides[i], { externalMedia: 'block', mediaUrlCache: nouv.medias, onNavigate: () => {} });
      nouv.poignees[i] = h; boite.querySelector(`[data-s="${i + 1}"] .ds-dessin`).replaceChildren(h.element); return h.ready;
    };
    // les diapositives visibles d'abord : l'ancienne image reste affichée jusque-là, sans saut
    const pas = nouv.H * nouv.k + 90, de = vieux?.doc === d.id ? Math.max(0, Math.floor(haut / pas) - 1) : 0;
    await Promise.race([Promise.all([0, 1, 2, 3].map((j) => de + j).filter((i) => i < pres.slides.length).map(dessiner)), new Promise((ok) => setTimeout(ok, 2500))]);
    if (tour !== D.tour || D.doc !== d) { fin(nouv); return false; }
    fin(vieux); vue = nouv; ed = null;
    corps.replaceChildren(boite); corps.scrollTop = haut;
    nouv.guet = new IntersectionObserver((l) => l.forEach((x) => { if (x.isIntersecting) dessiner(+x.target.dataset.s - 1); }), { root: corps, rootMargin: '800px' });
    boite.querySelectorAll('.ds').forEach((x) => nouv.guet.observe(x));
    if (choix && parId(choix)) choisir(choix, false); else choix = null;
    return true;
  }
  function feuille(i, perdus) {
    const x = document.createElement('section'), m = modifiable(), n = i + 1, info = D.doc.page.diapos[i] || {}, nb = D.doc.page.diapos.length;
    x.className = 'ds'; x.dataset.s = n; x.setAttribute('aria-label', tr('Diapositive {n}', { n }));
    x.innerHTML = `<header class="ds-tete"><span class="ds-n">${n}</span>${info.cachee ? `<span class="muted">${tr('masquée')}</span>` : ''}<span class="spacer"></span>${m ? `
        ${bt('texte', tr('Ajouter un texte'), '<b>T</b>')}<label class="icon-btn ds-fond" title="${tr('Couleur du fond')}">${icon('palette') || '◐'}<input type="color" data-d="fond" aria-label="${tr('Couleur du fond')}" value="#ffffff"></label>
        ${bt('haut', tr('Monter la diapositive'), icon('arrow-up'), i ? '' : 'disabled')}${bt('bas', tr('Descendre la diapositive'), icon('arrow-down'), n < nb ? '' : 'disabled')}
        ${bt('copie', tr('Dupliquer la diapositive'), icon('copy'))}${bt('suppr', tr('Supprimer la diapositive'), icon('trash'), nb > 1 ? '' : 'disabled')}${bt('plus', tr('Ajouter une diapositive après'), icon('plus'))}` : ''}</header>
      <div class="ds-scene"><div class="ds-feuille"><div class="ds-dessin" aria-hidden="true"></div><div class="ds-zones"></div></div></div>
      ${perdus ? `<div class="ds-perdus">${perdus.map((b) => { const a = b.avant || b; return `<div class="db-avant" dir="auto">${a.rows ? tableau(a.rows, '') : html(propre(a.text)) || `<i>${esc(b.nom || '')}</i>`}</div>`; }).join('')}</div>` : ''}
      ${m || info.notes ? `<textarea class="ds-notes" rows="1" dir="auto" placeholder="${tr('Notes de l\'orateur')}" aria-label="${tr('Notes de l\'orateur')}" ${m ? '' : 'readonly'}>${esc(info.notes || '')}</textarea>` : ''}`;
    const z = x.querySelector('.ds-zones');
    D.doc.blocs.filter((b) => b.slide === n && b.id != null && b.type !== 'footer').forEach((b) => z.append(zone(b)));
    return x;
  }
  const NOM = { title: nt('Titre'), text: nt('Texte'), table: nt('Tableau'), image: nt('Image'), chart: nt('Graphique'), shape: nt('Forme') };
  function zone(b) {
    const e = document.createElement('div'), [x, y, w, h, r] = b.box;
    e.className = 'ds-zone' + (b.etat ? ' e-' + b.etat : ''); e.dataset.zone = b.id;
    e.style.cssText = `left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%;${r ? `transform:rotate(${r}deg);` : ''}`;
    const t = (b.text || b.nom || '').replace(/[*\t]/g, '').slice(0, 80);
    e.title = modifiable() && b.fixe ? tr('Ce contenu se modifie dans PowerPoint ; tu peux le déplacer, l\'agrandir ou le supprimer.') : '';
    e.setAttribute('role', 'button'); e.tabIndex = 0; e.setAttribute('aria-label', `${tr(NOM[b.type] || 'Forme')}${t ? ' : ' + t : ''}`);
    return e;
  }
  const elZone = (i) => pan().querySelector(`.ds-zone[data-zone="${i}"]`);
  function ajuster() {
    if (!vue?.boite.isConnected) return;
    vue.k = Math.max(160, Math.min(vue.corps.clientWidth - 24, 1100)) / vue.W; vue.boite.style.setProperty('--k', vue.k);
  }

  // ── Choisir, écrire ──
  const propre = (t) => (t || '').replace(/\v/g, '⏎');        // retour à la ligne dans un même paragraphe, rendu visible pendant l'écriture
  function choisir(i, montre = true) {
    pan().querySelectorAll('.ds-zone.choisi').forEach((x) => { x.classList.remove('choisi'); x.querySelector('.ds-coin')?.remove(); });
    const e = elZone(i), b = parId(i); choix = e ? +i : null; if (!e) return;
    e.classList.add('choisi');
    if (modifiable() && !b.groupe) e.insertAdjacentHTML('beforeend', '<span class="ds-coin" aria-hidden="true"></span>');
    if (montre) cx.cible(b.id, e, style(b, e));
  }
  // Aspect du texte tel qu'il est dessiné dans cette zone : l'écriture reprend sa police, sa taille et sa couleur
  function style(b, e) {
    const f = e.closest('.ds-feuille'), R = e.getBoundingClientRect(); let s = null, n = 0;        // le plus long passage : jamais la puce
    for (const x of f.querySelectorAll('.ds-dessin span, .ds-dessin p, .ds-dessin div')) {
      const l = [...x.childNodes].reduce((k, y) => k + (y.nodeType === 3 ? y.data.trim().length : 0), 0); if (l <= n) continue;
      const r = x.getBoundingClientRect(), X = r.left + r.width / 2, Y = r.top + r.height / 2;
      if (X >= R.left - 2 && X <= R.right + 2 && Y >= R.top - 2 && Y <= R.bottom + 2) { s = x; n = l; }
    }
    return s;
  }
  function ecrire(i, point) {
    const b = parId(i), e = elZone(i);
    if (!b || !e || !modifiable() || b.fixe || ed?.i === +i || (b.type !== 'table' && b.text == null)) return;
    fermer(); choisir(i, false);
    const s = style(b, e), c = s && getComputedStyle(s), x = document.createElement('div'), tab = b.type === 'table';
    x.className = 'dv ds-ecrit'; x.dataset.b = b.id; x.dataset.t = b.type;
    const rgb = ((c?.color || 'rgb(31,36,48)').match(/[\d.]+/g) || [0, 0, 0]).map(Number), clair = 0.3 * rgb[0] + 0.59 * rgb[1] + 0.11 * rgb[2] > 150;
    x.style.cssText = `color:${clair ? '#fff' : `rgb(${rgb.slice(0, 3)})`};background:${clair ? '#2b313c' : '#fff'};font-family:${c?.fontFamily || 'Calibri, sans-serif'};font-size:${c?.fontSize || '24px'};font-weight:${b.type === 'title' ? c?.fontWeight || 400 : 400};text-align:${c?.textAlign || 'start'}`;
    const ce = `contenteditable="true" spellcheck="true" role="textbox" aria-label="${tr('Bloc de texte')}"`;
    if (tab) {
      x.innerHTML = tableau(b.rows.map((r) => r.map(propre)), ce) + `<div class="db-tab">${[['ligne', 1, tr('ligne')], ['ligne', -1, tr('ligne')], ['col', 1, tr('colonne')], ['col', -1, tr('colonne')]].map(([k, v, n]) => `<button type="button" data-${k}="${v}">${v > 0 ? '+' : '−'} ${n}</button>`).join('')}</div>`;
      x.querySelectorAll('tr').forEach((l, r) => [...l.children].forEach((y, k) => { y.dataset.l = r; y.dataset.c = k; orig().set(y, texte(y)); }));
    } else { x.contentEditable = 'true'; x.spellcheck = true; x.setAttribute('role', 'textbox'); x.setAttribute('aria-label', tr('Bloc de texte')); x.innerHTML = html(propre(b.text)); orig().set(x, texte(x)); }
    e.classList.add('ecrit'); e.append(x); ed = { i: +i, el: x };
    const cible = tab ? (point && document.elementsFromPoint(point.x, point.y).find((y) => y.matches?.('.ds-ecrit td, .ds-ecrit th'))) || x.querySelector('[contenteditable]') : x;
    cible.focus({ preventScroll: true });
    const g = getSelection(), p = point && document.caretRangeFromPoint?.(point.x, point.y);
    if (p && cible.contains(p.startContainer)) { g.removeAllRanges(); g.addRange(p); } else { g.selectAllChildren(cible); g.collapseToEnd(); }
  }
  function fermer() {                    // la zone se referme ; le texte tapé est enregistré par documents.js (sortie du champ)
    if (!ed) return;
    const { el } = ed; ed = null;
    if (el.contains(document.activeElement)) document.activeElement.blur();
    el.closest('.ds-zone')?.classList.remove('ecrit'); el.remove();
  }

  // ── Gestes ──
  const cm = (b) => ({ x: b.box[0] * D.doc.page.w, y: b.box[1] * D.doc.page.h, w: b.box[2] * D.doc.page.w, h: b.box[3] * D.doc.page.h });
  const arr = (v) => Math.round(v * 100) / 100;
  function placer(b, c) {
    b.box = [c.x / D.doc.page.w, c.y / D.doc.page.h, c.w / D.doc.page.w, c.h / D.doc.page.h, b.box[4]];
    const e = elZone(b.id); if (e) ['left', 'top', 'width', 'height'].forEach((k, j) => { e.style[k] = b.box[j] * 100 + '%'; });
  }
  let geste = null;
  function brancher() {
    const p = pan();
    p.addEventListener('pointerdown', (e) => {
      const z = e.target.closest('.ds-zone'); if (!z || e.button || e.target.closest('.ds-ecrit')) return;
      const b = parId(z.dataset.zone); if (!b) return;
      const deja = choix === b.id;
      geste = { b, z, x: e.clientX, y: e.clientY, d: cm(b), coin: !!e.target.closest('.ds-coin'), bouge: false, peut: modifiable() && !b.groupe && (e.pointerType === 'mouse' || deja) };
      if (geste.peut) { e.preventDefault(); z.setPointerCapture(e.pointerId); }
    });
    p.addEventListener('pointermove', (e) => {
      if (!geste?.peut) return;
      const u = 1 / (PX * vue.k), dx = (e.clientX - geste.x) * u, dy = (e.clientY - geste.y) * u, o = geste.d;
      if (!geste.bouge && Math.hypot(e.clientX - geste.x, e.clientY - geste.y) < 5) return;
      if (!geste.bouge) { geste.bouge = true; fermer(); geste.z.classList.add('bouge'); }
      geste.n = geste.coin ? { ...o, w: Math.max(0.5, o.w + dx), h: Math.max(0.3, o.h + dy) } : { ...o, x: o.x + dx, y: o.y + dy };
      placer(geste.b, geste.n);
    });
    const lache = (e) => {
      const g = geste; geste = null; if (!g) return;
      g.z.classList.remove('bouge');
      if (g.bouge) { choix = g.b.id; const n = g.n; ops([{ op: 'move', id: g.b.id, ...(g.coin ? { w: arr(n.w), h: arr(n.h) } : { x: arr(n.x), y: arr(n.y) }) }]); return; }
      if (e.type === 'pointercancel' || g.coin) return;
      if (ed && ed.i !== g.b.id) fermer();
      choisir(g.b.id); ecrire(g.b.id, { x: e.clientX, y: e.clientY });
      if (!ed) elZone(g.b.id)?.focus({ preventScroll: true });
    };
    p.addEventListener('pointerup', lache); p.addEventListener('pointercancel', lache);
    p.addEventListener('pointerdown', (e) => { if (ed && e.target.closest('.dp-corps') && !e.target.closest('.ds-zone')) { fermer(); choix = null; p.querySelectorAll('.ds-zone.choisi').forEach((x) => x.classList.remove('choisi')); } });
    p.addEventListener('keydown', (e) => {
      const z = e.target.closest('.ds-zone');
      if (e.target.closest('.ds-ecrit')) {
        if (e.key === 'Escape') { e.preventDefault(); const i = ed?.i; fermer(); setTimeout(() => elZone(i)?.focus({ preventScroll: true })); } else if (e.key === 'Tab' && e.target.dataset.b) {    // Tab : sous-puce
          e.preventDefault(); niveau(e.target, e.shiftKey ? -1 : 1);
        }
        return;
      }
      if (!z || e.target !== z) return;
      const b = parId(z.dataset.zone), f = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choisir(b.id); ecrire(b.id); } else if (!modifiable() || choix !== b.id) return;
      else if (f && !b.groupe) { e.preventDefault(); const c = cm(b), q = e.shiftKey ? 1 : 0.2; c.x += f[0] * q; c.y += f[1] * q; placer(b, c); clearTimeout(fleche); fleche = setTimeout(() => ops([{ op: 'move', id: b.id, x: arr(c.x), y: arr(c.y) }], { focus: b.id }), 500); } else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); choix = null; ops([{ op: 'delete', id: b.id }]); }
    });
    p.addEventListener('click', (e) => {
      const t = e.target.closest('button[data-d]'); if (!t) return;
      const n = +t.closest('.ds').dataset.s; fermer();
      const o = { texte: { op: 'add', slide: n, kind: 'text', text: tr('Texte') }, haut: { op: 'move_slide', slide: n, after: n - 2 }, bas: { op: 'move_slide', slide: n, after: n + 1 }, copie: { op: 'duplicate_slide', slide: n },
        suppr: { op: 'delete_slide', slide: n }, plus: { op: 'insert_slide', after: n, slides: [{ layout: 'content', title: tr('Titre'), bullets: [tr('Texte')] }] } }[t.dataset.d];
      const va = { haut: n - 1, bas: n + 1, copie: n + 1, plus: n + 1 }[t.dataset.d]; choix = null;
      ops([o]).then(() => va && p.querySelector(`.ds[data-s="${va}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }));
    });
    p.addEventListener('change', (e) => {
      const n = +e.target.closest('.ds')?.dataset.s; if (!n) return;
      if (e.target.dataset.d === 'fond') ops([{ op: 'background', slide: n, color: e.target.value }]);
      else if (e.target.matches('.ds-notes')) ops([{ op: 'notes', slide: n, text: e.target.value }]);
    });
  }
  let fleche;
  function niveau(el, sens) {            // ajoute ou retire une tabulation au début de la ligne du curseur
    const g = getSelection(), r = document.createRange(); r.setStart(el, 0); r.setEnd(g.anchorNode, g.anchorOffset);
    const q = document.createElement('div'); q.append(r.cloneContents()); const l = q.innerHTML.split(/<br>/i).length - 1;
    const bouts = texte(el).split('\n'); if (bouts[l] == null) return;
    bouts[l] = sens > 0 ? '\t' + bouts[l] : bouts[l].replace(/^\t/, '');
    el.innerHTML = html(bouts.join('\n')); let k = 0, n = null;
    for (const x of el.childNodes) { if (x.tagName === 'BR') { k++; continue; } if (k === l) n = x; }
    g.removeAllRanges(); const c = document.createRange(); c.selectNodeContents(n || el); c.collapse(false); g.addRange(c);
  }
  return { montrer, ajuster, choisir, ecrire, fermer, brancher, choisie: () => choix, quitter: () => { fin(vue); vue = null; ed = null; choix = null; } };
};
