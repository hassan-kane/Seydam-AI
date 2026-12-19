// Seydam AI — classeurs Excel dans le panneau de document : grille dessinée telle quelle (couleurs, bordures, fusions, formats, graphiques),
// écriture dans les cellules, formules, sélection, copier-coller, lignes et colonnes. Le calcul et le fichier sont côté serveur (tableur.py).
window.Tableur = (cx) => {
  'use strict';
  const { D, pan, ops, modifiable } = cx;
  const TETE_H = 24, TAMPON = 240;
  let v = null;                         // feuille affichée : données préparées et éléments de la page
  const memoire = { doc: null, nom: null, sel: {}, pos: {} };      // feuille, sélection et défilement gardés d'un rendu à l'autre
  let ed = null, copie = null, graphe = null;                      // ed : cellule en cours d'écriture ; graphe : graphique choisi

  // ── Textes ──
  const lettre = (c) => { let s = ''; while (c > 0) { s = String.fromCharCode(65 + ((c - 1) % 26)) + s; c = Math.floor((c - 1) / 26); } return s; };
  const numero = (s) => [...s.toUpperCase()].reduce((n, x) => n * 26 + x.charCodeAt(0) - 64, 0);
  const ref = (r, c) => lettre(c) + r;
  const plage = (s) => (s.r1 === s.r2 && s.c1 === s.c2 ? ref(s.r1, s.c1) : `${ref(s.r1, s.c1)}:${ref(s.r2, s.c2)}`);
  let sep = {};
  function separateurs() {
    const p = new Intl.NumberFormat(I18N.lang === 'ar' ? 'ar-u-nu-latn' : I18N.lang).formatToParts(1234567.5), nom = (o, d) => new Intl.DateTimeFormat(I18N.lang, o).format(d);
    sep = { d: p.find((x) => x.type === 'decimal')?.value || ',', g: p.find((x) => x.type === 'group')?.value || ' ', b: { fr: ['VRAI', 'FAUX'], de: ['WAHR', 'FALSCH'], es: ['VERDADERO', 'FALSO'], it: ['VERO', 'FALSO'], pt: ['VERDADEIRO', 'FALSO'], nl: ['WAAR', 'ONWAAR'] }[I18N.lang] || ['TRUE', 'FALSE'],
      m: (k, l) => nom({ month: l }, new Date(2024, k - 1, 15)), j: (k, l) => nom({ weekday: l }, new Date(2024, 0, 1 + k)) };
  }
  const local = (t) => (/[\ue000-\ue005]/.test(t) ? t.replace(/[\ue002-\ue005]./g, (x) => { const k = x.charCodeAt(1) - 0xe100; return { '\ue002': () => sep.m(k, 'long'), '\ue003': () => sep.m(k, 'short'), '\ue004': () => sep.j(k, 'long'), '\ue005': () => sep.j(k, 'short') }[x[0]](); }).replace(/\ue000/g, sep.d).replace(/\ue001/g, sep.g) : t);
  const aff = (x) => (x[4] === 'b' ? sep.b[x[3] === 'TRUE' ? 0 : 1] : local(x[3]));
  const brutDe = (x) => { if (!x) return ''; const p = x[5] || {}; return p.f || (p.s != null ? local(p.s) : x[4] === 'b' ? aff(x) : x[3]); };
  const envoyer = (t) => (sep.g === ',' && /^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(t.trim()) ? t.replace(/,/g, '') : t);      // 1,234 tapé en anglais

  // ── Données ──
  const feuilles = () => D.doc?.page?.feuilles || [];
  const feuille = () => feuilles().find((f) => f.nom === memoire.nom) || feuilles()[0];
  const cumul = (n, taille) => { const o = new Float64Array(n + 2); for (let i = 1; i <= n; i++) o[i + 1] = o[i] + taille(i); return o; };      // o[i] : début de la ligne i
  function ou(o, n, x) { let a = 1, b = n; while (a < b) { const m = (a + b + 1) >> 1; if (o[m] <= x) a = m; else b = m - 1; } return a; }
  function preparer(f) {
    const cases = new Map(); f.cases.forEach((x) => { let l = cases.get(x[0]); if (!l) cases.set(x[0], l = new Map()); l.set(x[1], x); });
    const nl = Math.max(f.max[0] + 40, 60), nc = Math.max(f.max[1] + 8, 26), fus = new Map();
    f.unies.forEach((u) => { for (let r = u[0]; r <= Math.min(u[2], u[0] + 3000); r++) for (let c = u[1]; c <= Math.min(u[3], u[1] + 500); c++) fus.set(r * 20000 + c, u); });
    const o = { f, cases, nl, nc, fus, chg: D.compare && typeof D.doc.changes?.[f.nom] === 'object' ? D.doc.changes[f.nom] : null, tout: D.compare && D.doc.changes?.[f.nom] === true };
    mesurer(o); return o;
  }
  function mesurer(o) {
    const f = o.f; o.X = cumul(o.nc, (c) => f.l[c] ?? f.ld); o.Y = cumul(o.nl, (r) => f.h[r] ?? f.hd);
    o.TX = 18 + String(o.nl).length * 8; o.gl = f.fige ? Math.min(f.fige[0], 50) : 0; o.gc = f.fige ? Math.min(f.fige[1], 20) : 0;
  }
  const caseDe = (r, c) => v.cases.get(r)?.get(c);
  const unie = (r, c) => v.fus.get(r * 20000 + c);
  const sel = () => (memoire.sel[memoire.nom] ||= normal({ r1: 1, c1: 1, r2: 1, c2: 1, r: 1, c: 1 }));

  // ── Dessin d'une zone de cellules ──
  const ctx = document.createElement('canvas').getContext('2d'), larg = new Map();
  function large(t, s) { const k = `${s.i ? 'italic ' : ''}${s.g ? 'bold ' : ''}${s.t * 4 / 3}px "${s.pol}", Calibri, Carlito, Arial`, q = k + t; let w = larg.get(q); if (w == null) { ctx.font = k; w = ctx.measureText(t).width; if (larg.size > 20000) larg.clear(); larg.set(q, w); } return w; }
  const TRAIT = { thin: '1px solid', medium: '2px solid', thick: '3px solid', dashed: '1px dashed', mediumDashed: '2px dashed', dotted: '1px dotted', hair: '1px dotted', double: '3px double' };
  function style(s, x) {
    const a = [`font:${s.i ? 'italic ' : ''}${s.g ? '700 ' : ''}${s.t * 4 / 3}px/1.22 '${esc(s.pol).replace(/'/g, '')}',Calibri,Carlito,Arial,sans-serif`];
    if (s.c) a.push(`color:#${s.c}`); if (s.f) a.push(`background-color:#${s.f}`);
    if (s.s || s.b) a.push(`text-decoration:${s.s ? 'underline ' : ''}${s.b ? 'line-through' : ''}`);
    const h = s.h && s.h !== 'fill' ? s.h : x[4] === 'n' ? 'right' : x[4] === 'e' || x[4] === 'b' ? 'center' : 'left';
    a.push(`text-align:${h.startsWith('center') ? 'center' : h}`, `align-items:${{ top: 'flex-start', center: 'center' }[s.v] || 'flex-end'}`);
    if (s.n) a.push(`padding-${h === 'right' ? 'right' : 'left'}:${3 + s.n * 9}px`);
    for (const [k, n] of [['h', 'top'], ['d', 'right'], ['b', 'bottom'], ['g', 'left']]) if (s.bd?.[k]) a.push(`border-${n}:${TRAIT[s.bd[k][0]] || '1px solid'} #${s.bd[k][1]}`);
    return { css: a.join(';'), h };
  }
  function dessinerCase(x, r1, c1, r2, c2) {
    const { X, Y, f } = v, s = f.styles[x[2]], p = x[5] || {}, st = style(s, x), bd = s.bd ? 1 : 0, k = ref(x[0], x[1]);
    let g = X[c1], w = X[c2 + 1] - g; const h = Y[r2 + 1] - Y[r1]; if (!w || !h) return '';
    let t = aff(x), deborde = '', fond = '';
    const seule = !s.r && !t.includes('\n') && c1 === c2 && s.h !== 'justify' && !s.a;
    if (t && seule) {
      const lt = large(t, s) + 6 + (s.n || 0) * 9;
      if (lt > w && x[4] === 'n') t = '#'.repeat(Math.max(1, Math.floor((w - 6) / large('#', s))));
      else if (lt > w && x[4] === 't') {            // un texte long continue sur les cellules vides voisines
        const l = v.cases.get(x[0]); let a = c1, b = c1; const vide = (c) => c > 0 && c <= v.nc && !(l.get(c)?.[3]) && !unie(x[0], c);
        if (st.h !== 'right') while (X[b + 1] - X[c1] < lt && vide(b + 1)) b++;
        if (st.h !== 'left') while (X[c1 + 1] - X[a] < lt && vide(a - 1)) a--;
        if (a < c1 || b > c1) deborde = `position:absolute;left:${X[a] - g}px;width:${X[b + 1] - X[a]}px;`;
      }
    }
    const chg = v.chg && k in v.chg, barre = p.d ? `<i class="tb-barre" style="width:${p.d[0] * 100}%;background:#${p.d[1]}"></i>` : '';
    if (chg) fond = ' tb-chg';
    const titre = [chg ? (v.chg[k] == null ? tr('Mise en forme changée') : v.chg[k] ? tr('Avant : {t}', { t: v.chg[k] }) : tr('Nouveau')) : '', p.n, p.x ? tr('Résultat à recalculer dans Excel') : ''].filter(Boolean).join('\n');
    return `<div class="tb-c${s.r || t.includes('\n') ? ' r' : ''}${fond}${p.n ? ' note' : ''}${p.x ? ' inconnu' : ''}" ${titre ? `title="${esc(titre)}"` : ''} style="left:${g - bd}px;top:${Y[r1] - bd}px;width:${w + bd}px;height:${h + bd}px;${st.css}">${barre}<span${deborde || s.a ? ` style="${deborde}${s.a ? `transform:rotate(${s.a <= 90 ? -s.a : s.a - 90}deg);white-space:nowrap` : ''}"` : ''}${p.l ? ' class="lien"' : ''}>${esc(t)}</span></div>`;
  }
  function zone(r1, r2, c1, c2) {
    const { X, Y, f } = v, out = [], lignes = [], vus = new Set();
    if (f.grille) {
      for (let r = r1; r <= r2; r++) if (Y[r + 1] > Y[r]) lignes.push(`M${X[c1]} ${Y[r + 1] - 0.5}H${X[c2 + 1]}`);
      for (let c = c1; c <= c2; c++) if (X[c + 1] > X[c]) lignes.push(`M${X[c + 1] - 0.5} ${Y[r1]}V${Y[r2 + 1]}`);
    }
    for (let r = r1; r <= r2; r++) {
      const l = v.cases.get(r); if (!l) continue;
      for (const [c, x] of l) {
        if (unie(r, c) || c > c2 + 12 || c < c1 - 12) continue;
        if ((c < c1 || c > c2) && x[4] !== 't') continue;
        out.push(dessinerCase(x, r, c, r, c));
      }
    }
    for (const u of f.unies) {
      if (u[2] < r1 || u[0] > r2 || u[3] < c1 || u[1] > c2 || vus.has(u)) continue; vus.add(u);
      const x = caseDe(u[0], u[1]) || [u[0], u[1], 0, '', '']; if (!f.styles.length) continue;
      const cadre = `<div class="tb-c vide" style="left:${X[u[1]]}px;top:${Y[u[0]]}px;width:${X[u[3] + 1] - X[u[1]] - 1}px;height:${Y[u[2] + 1] - Y[u[0]] - 1}px"></div>`;
      out.push(cadre, dessinerCase(x, u[0], u[1], u[2], u[3]));
    }
    return `<svg class="tb-grille" style="left:0;top:0;width:${X[c2 + 1]}px;height:${Y[r2 + 1]}px"><path d="${lignes.join('')}"/></svg>${out.join('')}`;
  }

  // ── Vue : quatre volets (figé, haut, gauche, corps) dans une scène qui ne défile pas ; le défilement déplace leur contenu ──
  function montrer(corps) {
    separateurs();
    const fs = feuilles(); if (!fs.length) return false;
    if (memoire.doc !== D.doc.id) Object.assign(memoire, { doc: D.doc.id, nom: fs[0].nom, sel: {}, pos: {} });
    if (D.compare && D.doc.changes && !(memoire.nom in D.doc.changes)) memoire.nom = fs.find((f) => f.nom in D.doc.changes)?.nom || memoire.nom;
    if (!fs.some((f) => f.nom === memoire.nom)) memoire.nom = (memoire.apres && fs.find((f) => f.nom === memoire.apres)?.nom) || fs[Math.min(fs.length - 1, memoire.rang || 0)].nom;
    memoire.rang = fs.findIndex((f) => f.nom === memoire.nom); graphe = null; ed = null;
    v = preparer(feuille()); const m = modifiable(), chg = D.compare ? D.doc.changes || {} : {};
    corps.innerHTML = `<div class="tb" dir="ltr">
      <div class="tb-fx"><input id="tbNom" autocomplete="off" spellcheck="false" aria-label="${tr('Cellule choisie')}"><span aria-hidden="true">fx</span><input id="tbFx" autocomplete="off" spellcheck="false" aria-label="${tr('Contenu de la cellule')}" ${m ? '' : 'readonly'}></div>
      ${v.f.coupe ? `<div class="dp-info">${tr('Feuille très longue : seul le début est montré.')}</div>` : ''}
      <div class="tb-vue" tabindex="0" role="grid" aria-label="${esc(v.f.nom)}" aria-rowcount="${v.f.max[0]}" aria-colcount="${v.f.max[1]}"><div class="tb-fond"></div>
        <div class="tb-scene"><div class="tb-p" data-p="corps"><div></div></div><div class="tb-p" data-p="haut"><div></div></div><div class="tb-p" data-p="gauche"><div></div></div><div class="tb-p" data-p="coin"><div></div></div>
          <div class="tb-tc"><div></div></div><div class="tb-tc fige"><div></div></div><div class="tb-tl"><div></div></div><div class="tb-tl fige"><div></div></div><button type="button" class="tb-tout" tabindex="-1" aria-label="${tr('Tout sélectionner')}"></button></div></div>
      <div class="tb-bas"><div class="tb-onglets" role="tablist" aria-label="${tr('Feuilles')}" dir="auto">${fs.map((f) => `<button type="button" role="tab" aria-selected="${f.nom === memoire.nom}" data-feuille="${esc(f.nom)}" class="${f.nom === memoire.nom ? 'on' : ''}${f.nom in chg ? ' chg' : ''}" style="${f.onglet ? `--onglet:#${f.onglet}` : ''}">${esc(f.nom)}</button>`).join('')}${m ? `<button type="button" class="icon-btn" id="tbPlusF" title="${tr('Ajouter une feuille')}" aria-label="${tr('Ajouter une feuille')}">${icon('plus')}</button>` : ''}</div><output class="tb-etat" aria-live="polite"></output></div></div>`;
    const q = (s) => corps.querySelector(s);
    Object.assign(v, { corps, vue: q('.tb-vue'), fond: q('.tb-fond'), scene: q('.tb-scene'), p: Object.fromEntries([...corps.querySelectorAll('.tb-p')].map((x) => [x.dataset.p, x])),
      tc: corps.querySelectorAll('.tb-tc'), tl: corps.querySelectorAll('.tb-tl'), fen: {} });
    v.vue.addEventListener('scroll', () => { memoire.pos[memoire.nom] = [v.vue.scrollLeft, v.vue.scrollTop]; agrandir(); peindre(); }, { passive: true });
    ajuster(); const pos = memoire.pos[memoire.nom]; if (pos) { v.vue.scrollLeft = pos[0]; v.vue.scrollTop = pos[1]; } peindre(); choisir();
    if (v.chg && !pos) { const k = Object.keys(v.chg)[0], n = k && k.match(/([A-Z]+)(\d+)/); if (n) voir(+n[2], numero(n[1])); }
    return true;
  }
  function agrandir() {                  // la feuille n'a pas de fin : on l'allonge quand on approche du bord
    const b = v.vue.scrollTop + v.vue.clientHeight > v.fond.offsetHeight - 80, d = v.vue.scrollLeft + v.vue.clientWidth > v.fond.offsetWidth - 80;
    if (b && v.nl < 1048000) v.nl += 100; if (d && v.nc < 16000) v.nc += 13; if (b || d) { mesurer(v); ajuster(); }
  }
  function ajuster() {
    if (!v?.vue?.isConnected) return;
    v.fond.style.cssText = `width:${v.TX + v.X[v.nc + 1]}px;height:${TETE_H + v.Y[v.nl + 1]}px`;
    v.scene.style.width = v.vue.clientWidth + 'px'; v.scene.style.height = v.vue.clientHeight + 'px';
    const gx = v.TX + v.X[v.gc + 1], gy = TETE_H + v.Y[v.gl + 1], L = v.vue.clientWidth, H = v.vue.clientHeight, pose = (e, x, y, w, h) => { e.style.cssText = `left:${x}px;top:${y}px;width:${Math.max(0, w)}px;height:${Math.max(0, h)}px`; };
    pose(v.p.corps, gx, gy, L - gx, H - gy); pose(v.p.haut, gx, TETE_H, L - gx, gy - TETE_H); pose(v.p.gauche, v.TX, gy, gx - v.TX, H - gy); pose(v.p.coin, v.TX, TETE_H, gx - v.TX, gy - TETE_H);
    v.p.haut.classList.toggle('bord-b', !!v.gl); v.p.gauche.classList.toggle('bord-d', !!v.gc); v.p.coin.classList.toggle('bord-b', !!v.gl); v.p.coin.classList.toggle('bord-d', !!v.gc);
    pose(v.tc[0], gx, 0, L - gx, TETE_H); pose(v.tc[1], v.TX, 0, gx - v.TX, TETE_H); pose(v.tl[0], 0, gy, v.TX, H - gy); pose(v.tl[1], 0, TETE_H, v.TX, gy - TETE_H);
    v.scene.querySelector('.tb-tout').style.cssText = `width:${v.TX}px;height:${TETE_H}px`; v.fen = {}; peindre();
  }
  function peindre() {
    const { X, Y, vue, gl, gc } = v, sx = vue.scrollLeft, sy = vue.scrollTop, gx = X[gc + 1], gy = Y[gl + 1], L = vue.clientWidth - v.TX, H = vue.clientHeight - TETE_H;
    const r1 = ou(Y, v.nl, sy + gy), r2 = ou(Y, v.nl, sy + H), c1 = ou(X, v.nc, sx + gx), c2 = ou(X, v.nc, sx + L);
    const w = v.fen; let neuf = false;
    if (w.r1 == null || r1 < w.r1 || r2 > w.r2 || c1 < w.c1 || c2 > w.c2) {
      neuf = true;
      w.r1 = Math.max(gl + 1, ou(Y, v.nl, Math.max(0, sy + gy - TAMPON))); w.r2 = Math.min(v.nl, ou(Y, v.nl, sy + H + TAMPON)); w.c1 = Math.max(gc + 1, ou(X, v.nc, Math.max(0, sx + gx - TAMPON))); w.c2 = Math.min(v.nc, ou(X, v.nc, sx + L + TAMPON));
      const des = dessins();
      v.p.corps.firstElementChild.innerHTML = zone(w.r1, w.r2, w.c1, w.c2) + des + '<div class="tb-sel"></div>';
      v.p.haut.firstElementChild.innerHTML = gl ? zone(1, gl, w.c1, w.c2) + des + '<div class="tb-sel"></div>' : '';
      v.p.gauche.firstElementChild.innerHTML = gc ? zone(w.r1, w.r2, 1, gc) + des + '<div class="tb-sel"></div>' : '';
      v.p.coin.firstElementChild.innerHTML = gl && gc ? zone(1, gl, 1, gc) + '<div class="tb-sel"></div>' : '';
      const tc = (a, b) => { let h = ''; for (let c = a; c <= b; c++) if (X[c + 1] > X[c]) h += `<div data-tc="${c}" style="left:${X[c]}px;width:${X[c + 1] - X[c]}px">${lettre(c)}<i></i></div>`; return h; };
      const tl = (a, b) => { let h = ''; for (let r = a; r <= b; r++) if (Y[r + 1] > Y[r]) h += `<div data-tl="${r}" style="top:${Y[r]}px;height:${Y[r + 1] - Y[r]}px">${r}<i></i></div>`; return h; };
      v.tc[0].firstElementChild.innerHTML = tc(w.c1, w.c2); v.tc[1].firstElementChild.innerHTML = gc ? tc(1, gc) : ''; v.tl[0].firstElementChild.innerHTML = tl(w.r1, w.r2); v.tl[1].firstElementChild.innerHTML = gl ? tl(1, gl) : '';
    }
    const va = (e, x, y) => { e.firstElementChild.style.transform = `translate(${x}px,${y}px)`; };
    va(v.p.corps, -gx - sx, -gy - sy); va(v.p.haut, -gx - sx, 0); va(v.p.gauche, 0, -gy - sy); va(v.tc[0], -gx - sx, 0); va(v.tl[0], 0, -gy - sy);
    if (neuf) surligner();
    if (ed) poserEcriture();
  }
  function surligner() {
    const s = sel(), { X, Y } = v, b = [Math.min(s.r1, v.nl), Math.min(s.c1, v.nc), Math.min(s.r2, v.nl), Math.min(s.c2, v.nc)], u = unie(s.r, s.c) || [s.r, s.c, s.r, s.c];
    const css = `left:${X[b[1]] - 1}px;top:${Y[b[0]] - 1}px;width:${X[b[3] + 1] - X[b[1]] + 1}px;height:${Y[b[2] + 1] - Y[b[0]] + 1}px`;
    v.corps.querySelectorAll('.tb-sel').forEach((e) => { e.style.cssText = css; e.innerHTML = `<b style="left:${X[u[1]] - X[b[1]]}px;top:${Y[u[0]] - Y[b[0]]}px;width:${X[u[3] + 1] - X[u[1]] - 1}px;height:${Y[u[2] + 1] - Y[u[0]] - 1}px"></b>${modifiable() ? '<i class="tb-poignee"></i>' : ''}`; e.classList.toggle('une', b[0] === u[0] && b[1] === u[1] && b[2] === u[2] && b[3] === u[3]); e.hidden = graphe != null; });
    v.scene.querySelectorAll('[data-tc]').forEach((e) => e.classList.toggle('on', +e.dataset.tc >= s.c1 && +e.dataset.tc <= s.c2));
    v.scene.querySelectorAll('[data-tl]').forEach((e) => e.classList.toggle('on', +e.dataset.tl >= s.r1 && +e.dataset.tl <= s.r2));
  }
  // La barre, la case de nom et la barre d'état suivent la sélection
  function choisir(s = sel()) {
    memoire.sel[memoire.nom] = s; surligner();
    const x = caseDe(s.r, s.c), st = v.f.styles[x?.[2]] || { pol: 'Calibri', t: 11 };
    $('#tbNom').value = plage(s); if (document.activeElement !== $('#tbFx')) $('#tbFx').value = brutDe(x);
    let n = 0, t = 0, k = 0; const somme = (y) => { if (!y || y[3] === '') return; k++; const q = y[5]?.v; if (q != null) { n++; t += q; } };
    if (s.r2 - s.r1 > 500) v.cases.forEach((l, r) => { if (r >= s.r1 && r <= s.r2) l.forEach((y, c) => { if (c >= s.c1 && c <= s.c2) somme(y); }); }); else for (let r = s.r1; r <= s.r2; r++) v.cases.get(r)?.forEach((y, c) => { if (c >= s.c1 && c <= s.c2) somme(y); });
    const f = (q) => I18N.number ? I18N.number(+q.toPrecision(12), { maximumFractionDigits: 6 }) : String(q);
    v.corps.querySelector('.tb-etat').textContent = k < 2 ? '' : [n ? `${tr('Somme')} : ${f(t)}` : '', n ? `${tr('Moyenne')} : ${f(t / n)}` : '', `${tr('Cellules remplies')} : ${k}`].filter(Boolean).join('   ');
    const pol = $('#fmPol'); if (!pol) return;
    if (![...pol.options].some((o) => o.value === st.pol)) pol.add(new Option(st.pol, st.pol)); pol.value = st.pol; $('#fmTaille').value = st.t;
    const on = (id, y) => { const e = $(id); e?.classList.toggle('on', !!y); e?.setAttribute('aria-pressed', !!y); };
    on('#fmB', st.g); on('#fmI', st.i); on('#fmU', st.s); on('#fmS', st.b); on('#tbLigne', st.r); on('#tbFusion', unie(s.r, s.c));
    $('#fmCoul').value = '#' + (st.c || '000000').toLowerCase(); $('#fmCoul').previousElementSibling.style.borderColor = '#' + (st.c || '000000'); $('#fmFond').value = '#' + (st.f || 'ffffff').toLowerCase();
    pan().querySelectorAll('.dp-forme [data-al]').forEach((e) => { const y = e.dataset.al === st.h; e.classList.toggle('on', y); e.setAttribute('aria-pressed', y); });
  }
  function voir(r, c) {                  // amène une cellule à l'écran
    const { X, Y, vue } = v, gx = X[v.gc + 1], gy = Y[v.gl + 1], L = vue.clientWidth - v.TX, H = vue.clientHeight - TETE_H;
    if (r > v.nl - 5 || c > v.nc - 2) { v.nl = Math.max(v.nl, r + 60); v.nc = Math.max(v.nc, c + 10); mesurer(v); ajuster(); }
    if (c > v.gc) { if (v.X[c] < vue.scrollLeft + gx) vue.scrollLeft = v.X[c] - gx; else if (v.X[c + 1] > vue.scrollLeft + L) vue.scrollLeft = Math.min(v.X[c] - gx, v.X[c + 1] - L); }
    if (r > v.gl) { if (v.Y[r] < vue.scrollTop + gy) vue.scrollTop = v.Y[r] - gy; else if (v.Y[r + 1] > vue.scrollTop + H) vue.scrollTop = v.Y[r + 1] - H; }
    peindre();
  }
  function aller(r, c, etend) {
    r = Math.max(1, Math.min(1048576, r)); c = Math.max(1, Math.min(16384, c)); const s = sel(); graphe = null;
    if (etend) choisir(normal({ r: s.r, c: s.c, r1: Math.min(s.r, r), c1: Math.min(s.c, c), r2: Math.max(s.r, r), c2: Math.max(s.c, c) }));
    else { const u = unie(r, c); choisir(u ? { r: u[0], c: u[1], r1: u[0], c1: u[1], r2: u[2], c2: u[3] } : { r, c, r1: r, c1: c, r2: r, c2: c }); }
    voir(r, c);
  }
  function normal(s) {                   // une cellule fusionnée n'est jamais coupée
    for (let encore = true; encore;) { encore = false; for (const u of v.f.unies) if (!(u[2] < s.r1 || u[0] > s.r2 || u[3] < s.c1 || u[1] > s.c2) && (u[0] < s.r1 || u[1] < s.c1 || u[2] > s.r2 || u[3] > s.c2)) { s = { ...s, r1: Math.min(s.r1, u[0]), c1: Math.min(s.c1, u[1]), r2: Math.max(s.r2, u[2]), c2: Math.max(s.c2, u[3]) }; encore = true; } } return s;
  }

  // ── Écrire ──
  const faire = (...l) => ops(l.map((o) => ({ sheet: memoire.nom, ...o })));
  function ecrire(depart) {
    if (!modifiable() || v.vue.contains(ed?.el)) return;
    const s = sel(), x = caseDe(s.r, s.c), st = v.f.styles[x?.[2]] || { pol: 'Calibri', t: 11 }, e = document.createElement('textarea');
    e.className = 'tb-ecrit'; e.rows = 1; e.spellcheck = false; e.setAttribute('aria-label', ref(s.r, s.c)); e.value = depart ?? brutDe(x);
    e.style.font = `${st.i ? 'italic ' : ''}${st.g ? '700 ' : ''}${st.t * 4 / 3}px/1.22 '${st.pol}',Calibri,Arial`;
    ed = { r: s.r, c: s.c, el: e, avant: brutDe(x), tape: depart != null }; v.scene.append(e); poserEcriture(); e.focus({ preventScroll: true }); e.setSelectionRange(e.value.length, e.value.length);
    e.addEventListener('input', () => { $('#tbFx').value = e.value; poserEcriture(); });
    e.addEventListener('blur', () => { if (ed?.el === e) valider(); });
  }
  function poserEcriture() {
    const { X, Y } = v, u = unie(ed.r, ed.c) || [ed.r, ed.c, ed.r, ed.c], fc = ed.c <= v.gc, fl = ed.r <= v.gl, x = v.TX + X[u[1]] - (fc ? 0 : v.vue.scrollLeft), y = TETE_H + Y[u[0]] - (fl ? 0 : v.vue.scrollTop), e = ed.el;
    e.style.left = x - 1 + 'px'; e.style.top = y - 1 + 'px'; e.style.minWidth = X[u[3] + 1] - X[u[1]] + 1 + 'px'; e.style.minHeight = Y[u[2] + 1] - Y[u[0]] + 1 + 'px';
    e.style.width = '0'; e.style.height = '0'; e.style.width = Math.min(e.scrollWidth + 14, v.vue.clientWidth - x - 4) + 'px'; e.style.height = e.scrollHeight + 2 + 'px';
  }
  function valider(t = ed?.el.value, garde) {
    if (!ed) return; const { r, c, avant, el } = ed; ed = null; el.remove(); if (!garde) $('#tbFx').value = brutDe(caseDe(r, c));
    if (garde || t === avant) return;
    poserTexte(r, c, t); faire({ op: 'set', cell: ref(r, c), value: envoyer(t) });
  }
  function poserTexte(r, c, t) {          // montré tout de suite ; le serveur renvoie la feuille recalculée
    let l = v.cases.get(r); if (!l) v.cases.set(r, l = new Map()); const x = l.get(c); if (!v.f.styles.length) v.f.styles.push({ pol: 'Calibri', t: 11 });
    l.set(c, [r, c, x?.[2] ?? 0, t.startsWith('=') ? '…' : t, /^-?[\d\s.,]+$/.test(t) ? 'n' : 't', { s: t }]); v.fen = {}; peindre();
  }

  // ── Graphiques et images ──
  const boite = (o) => { const { X, Y } = v, p = (a) => [X[Math.min(a[1], v.nc)] + a[3], Y[Math.min(a[0], v.nl)] + a[2]], [x, y] = p(o.de), [x2, y2] = o.a ? p(o.a) : [x + o.taille[0], y + o.taille[1]]; return { x, y, w: Math.max(30, x2 - x), h: Math.max(30, y2 - y) }; };
  function dessins() {
    return v.f.images.map((i) => { const b = boite(i); return i.src ? `<img class="tb-image" alt="" src="${i.src}" style="left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px">` : ''; }).join('')
      + v.f.graphes.map((g) => { const b = boite(g); return `<figure class="tb-graphe${graphe === g.n ? ' choisi' : ''}" data-g="${g.n}" style="left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px" aria-label="${tr('Graphique')}${g.titre ? ' : ' + esc(g.titre) : ''}">${svg(g, b.w, b.h)}<i class="tb-coin"></i></figure>`; }).join('');
  }
  const loin = (a, b, n = 5) => { const e = (b - a || 1) / n, p = 10 ** Math.floor(Math.log10(e)), q = e / p; return (q > 5 ? 10 : q > 2 ? 5 : q > 1 ? 2 : 1) * p; };
  const court = (n) => { const a = Math.abs(n); return I18N.number ? I18N.number(+n.toPrecision(6), a >= 1e6 ? { notation: 'compact' } : { maximumFractionDigits: 4 }) : String(+n.toPrecision(6)); };
  function svg(g, W, H) {
    const ss = g.series.filter((s) => s.y.some((y) => y != null)), T = (x, y, t, a = 'middle', k = '') => `<text x="${x}" y="${y}" text-anchor="${a}" ${k}>${esc(t)}</text>`, coul = (s, i) => '#' + (s.c || g.theme?.[i % 6] || '4472C4');
    let out = '', haut = 10; if (g.titre) { out += T(W / 2, 24, g.titre, 'middle', 'class="t"'); haut = 38; }
    if (!ss.length) return `<svg viewBox="0 0 ${W} ${H}">${out}${T(W / 2, H / 2, tr('Ce graphique se voit dans « Pages exactes ».'))}</svg>`;
    const rond = ss[0].t === 'pie' || ss[0].t === 'doughnut', cats = ss.reduce((a, s) => (s.x.length > a.length ? s.x : a), []), n = Math.max(...ss.map((s) => s.y.length));
    const noms = rond ? ss[0].y.map((_, i) => [cats[i] != null ? local(String(cats[i])) : i + 1, '#' + (ss[0].cp?.[i] || g.theme[i % 6])]) : ss.map((s, i) => [local(s.nom || tr('Série {n}', { n: i + 1 })), coul(s, i)]);
    let bas = 10, droite = 12; const coupe = (t, k) => (String(t).length > k ? String(t).slice(0, k - 1) + '…' : String(t));
    if (g.legende) {
      if (g.legende === 'r' || g.legende === 'l' || g.legende === 'tr') { droite = Math.min(W * 0.35, 26 + Math.max(...noms.map((x) => coupe(x[0], 18).length)) * 6.4); noms.slice(0, Math.floor((H - haut) / 18)).forEach(([t, c], i, l) => { const y = (H + haut) / 2 - l.length * 9 + i * 18 + 9; out += `<rect x="${W - droite + 2}" y="${y - 8}" width="9" height="9" fill="${c}"/>${T(W - droite + 15, y, coupe(t, 18), 'start')}`; }); } else {
        const w = noms.map((x) => coupe(x[0], 20).length * 6.4 + 24); let x = Math.max(6, (W - w.reduce((a, b) => a + b, 0)) / 2); const y = g.legende === 't' ? haut + 8 : H - 10; noms.forEach(([t, c], i) => { if (x + w[i] > W) return; out += `<rect x="${x}" y="${y - 8}" width="9" height="9" fill="${c}"/>${T(x + 13, y, coupe(t, 20), 'start')}`; x += w[i]; }); if (g.legende === 't') haut += 20; else bas = 28;
      }
    }
    if (rond) {
      const R = Math.min((W - droite - 12) / 2, (H - haut - bas) / 2) - 4, X0 = (W - droite + 12) / 2, Y0 = haut + (H - haut - bas) / 2, y = ss[0].y.map((q) => Math.max(0, q || 0)), t = y.reduce((a, b) => a + b, 0) || 1, r = ss[0].t === 'doughnut' ? R * 0.55 : 0; let a = -Math.PI / 2;
      y.forEach((q, i) => { const b = a + Math.min(q / t, 0.99999) * 2 * Math.PI, p = (k, z) => `${X0 + k * Math.cos(z)} ${Y0 + k * Math.sin(z)}`, gr = b - a > Math.PI ? 1 : 0; out += `<path d="M${p(R, a)}A${R} ${R} 0 ${gr} 1 ${p(R, b)}L${p(r, b)}${r ? `A${r} ${r} 0 ${gr} 0 ${p(r, a)}` : ''}Z" fill="${noms[i][1]}" stroke="#fff" stroke-width="1.5"><title>${esc(`${noms[i][0]} : ${local(ss[0].e[i])} (${I18N.number ? I18N.number(q / t, { style: 'percent', maximumFractionDigits: 1 }) : ''})`)}</title></path>`; a = b; });
      return `<svg viewBox="0 0 ${W} ${H}">${out}</svg>`;
    }
    const bar = ss.some((s) => s.t === 'bar'), nuage = ss[0].t === 'scatter', pile = ss[0].pile, tot = Array.from({ length: n }, (_, i) => ss.reduce((a, s) => a + Math.abs(s.y[i] || 0), 0) || 1), val = (s, i) => (s.y[i] == null ? null : pile === 'percentStacked' ? s.y[i] / tot[i] : s.y[i]);
    let mi = 0, ma = 0; if (pile) for (let i = 0; i < n; i++) { let p = 0, q = 0; ss.forEach((s) => { const y = val(s, i) || 0; if (y > 0) p += y; else q += y; }); ma = Math.max(ma, p); mi = Math.min(mi, q); } else { const l = ss.flatMap((s) => s.y.filter((y) => y != null)); ma = Math.max(...l); mi = Math.min(...l); if (mi > 0 && (ss[0].t === 'column' || bar || ss[0].t === 'area' || mi < ma * 0.83)) mi = 0; if (ma < 0) ma = 0; }
    if (mi === ma) ma = mi + 1; const pas = pile === 'percentStacked' ? 0.2 : loin(mi, ma), m0 = Math.floor(mi / pas + 1e-9) * pas, m1 = Math.ceil(ma / pas - 1e-9) * pas + (pile === 'percentStacked' || ma / pas % 1 ? 0 : pas * (ma > 0)), gr = []; for (let y = m0; y <= m1 + pas / 2; y += pas) gr.push(+y.toPrecision(12));
    const et = (y) => (pile === 'percentStacked' || /%/.test(g.nf) ? (I18N.number ? I18N.number(y, { style: 'percent' }) : y) : court(y)), lc = Math.max(...cats.map((c) => String(local(String(c ?? ''))).length), 1);
    const G = 14 + (bar ? Math.min(lc, 16) * 6.2 : Math.max(...gr.map((y) => et(y).length)) * 6.4), B = H - bas - 18, D0 = W - droite, pv = (y) => (y - m0) / (m1 - m0);
    const qx = nuage ? ss.flatMap((s) => s.x.filter((x) => x != null)) : [], x0 = nuage ? Math.min(0, ...qx) : 0, px = nuage ? loin(x0, Math.max(...qx)) : 1, x1 = nuage ? Math.ceil(Math.max(...qx) / px) * px : 1;
    gr.forEach((y) => { const q = bar ? G + pv(y) * (D0 - G) : B - pv(y) * (B - haut); out += bar ? `<path class="l" d="M${q} ${haut}V${B}"/>${T(q, B + 14, et(y))}` : `<path class="l" d="M${G} ${q}H${D0}"/>${T(G - 6, q + 4, et(y), 'end')}`; });
    const u = (bar ? B - haut : D0 - G) / Math.max(1, n), place = (i) => (bar ? haut + (i + 0.5) * u : G + (i + 0.5) * u), col = ss.filter((s) => s.t === 'column' || s.t === 'bar'), lw = u * 0.62 / (pile ? 1 : col.length || 1), p0 = Array(n).fill(0), q0 = Array(n).fill(0);
    if (nuage) for (let x = x0; x <= x1 + px / 2; x += px) out += T(G + (x - x0) / (x1 - x0 || 1) * (D0 - G), B + 14, court(x)); else { const saut = bar ? Math.ceil(13 / u) : Math.ceil(Math.min(lc, 12) * 6.3 / u); for (let i = 0; i < n; i += saut) { const t = coupe(local(String(cats[i] ?? i + 1)), bar ? 16 : Math.max(3, Math.floor(u * saut / 6))); out += bar ? T(G - 6, place(i) + 4, t, 'end') : T(place(i), B + 14, t); } }
    ss.forEach((s, k) => {
      const c = coul(s, k), bulle = (i) => `<title>${esc(`${s.nom ? local(s.nom) + ' · ' : ''}${local(String(cats[i] ?? ''))} : ${local(s.e[i])}`)}</title>`;
      if (s.t === 'column' || s.t === 'bar') s.y.forEach((_, i) => { let y = val(s, i); if (y == null) return; let a = 0; if (pile) { const z = y >= 0 ? p0 : q0; a = z[i]; z[i] += y; y = z[i]; } const e = place(i) - u * 0.31 + (pile ? 0 : col.indexOf(s) * lw), v1 = pv(Math.max(a, y)), v2 = pv(Math.min(a, y)), f = s.cp?.[i] ? '#' + s.cp[i] : c; out += bar ? `<rect x="${G + v2 * (D0 - G)}" y="${e}" width="${(v1 - v2) * (D0 - G)}" height="${lw}" fill="${f}">${bulle(i)}</rect>` : `<rect x="${e}" y="${B - v1 * (B - haut)}" width="${lw}" height="${(v1 - v2) * (B - haut)}" fill="${f}">${bulle(i)}</rect>`; });
      else {
        const pts = s.y.map((_, i) => { let y = val(s, i); if (y == null) return null; if (pile) { p0[i] += y; y = p0[i]; } return [nuage ? G + ((s.x[i] ?? i + 1) - x0) / (x1 - x0 || 1) * (D0 - G) : place(i), B - pv(y) * (B - haut), i]; }).filter(Boolean), ch = pts.map((q, i) => `${i ? 'L' : 'M'}${q[0]} ${q[1]}`).join('');
        if (s.t === 'area' && pts.length) { const z = pile ? pts.map((q) => [q[0], B - pv(p0[q[2]] - val(s, q[2])) * (B - haut)]).reverse().map((q) => `L${q[0]} ${q[1]}`).join('') : `L${pts.at(-1)[0]} ${B - pv(0) * (B - haut)}L${pts[0][0]} ${B - pv(0) * (B - haut)}`; out += `<path d="${ch}${z}Z" fill="${c}" fill-opacity="${pile ? 1 : 0.75}"/>`; } else if (!nuage) out += `<path d="${ch}" fill="none" stroke="${c}" stroke-width="2.5" stroke-linejoin="round"/>`;
        pts.forEach((q) => { out += `<circle cx="${q[0]}" cy="${q[1]}" r="${nuage ? 4 : 6}" fill="${nuage ? c : 'transparent'}">${bulle(q[2])}</circle>`; });
      }
    });
    out += bar ? `<path class="a" d="M${G + pv(0) * (D0 - G)} ${haut}V${B}"/>` : `<path class="a" d="M${G} ${B - pv(Math.max(m0, 0)) * (B - haut)}H${D0}"/>`;
    return `<svg viewBox="0 0 ${W} ${H}">${out}</svg>`;
  }
  function choisirGraphe(n) { graphe = n; v.fen = {}; peindre(); surligner(); }
  function placerGraphe(b) {              // position en pixels → cellule d'ancrage et décalage
    const c = ou(v.X, v.nc, b.x), r = ou(v.Y, v.nl, b.y); return { op: 'move_chart', n: graphe, at: [r, c, Math.round(b.y - v.Y[r]), Math.round(b.x - v.X[c])], size: [Math.round(b.w), Math.round(b.h)] };
  }

  // ── Barre d'outils ──
  const FORMATS = [['general', nt('Standard')], ['number', nt('Nombre')], ['integer', nt('Entier')], ['currency', nt('Monnaie (€)')], ['dollar', nt('Monnaie ($)')], ['percent', nt('Pourcentage')], ['date', nt('Date')], ['time', nt('Heure')], ['text', nt('Texte')]];
  const BORDS = [['all', nt('Toutes les bordures')], ['outline', nt('Contour')], ['bottom', nt('Trait en bas')], ['none', nt('Aucune bordure')]];
  const GRAPHES = [['column', nt('Colonnes')], ['bar', nt('Barres')], ['line', nt('Courbe')], ['area', nt('Aires')], ['pie', nt('Secteurs')], ['doughnut', nt('Anneau')], ['scatter', nt('Nuage de points')]];
  const trait = (d) => `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
  const bt = (id, t, c) => `<button type="button" class="icon-btn" id="${id}" title="${t}" aria-label="${t}">${c}</button>`;
  const choix = (id, t, l) => `<select id="${id}" aria-label="${t}" title="${t}"><option value="" hidden>${t}</option>${l.map(([k, n]) => `<option value="${k}">${tr(n)}</option>`).join('')}</select>`;
  const LC = [['insert_rows', nt('Insérer une ligne au-dessus')], ['insert_rows_ap', nt('Insérer une ligne en dessous')], ['insert_cols', nt('Insérer une colonne avant')], ['insert_cols_ap', nt('Insérer une colonne après')], ['delete_rows', nt('Supprimer les lignes')], ['delete_cols', nt('Supprimer les colonnes')], ['auto', nt('Largeur automatique')], ['freeze', nt('Figer au-dessus et à gauche')], ['unfreeze', nt('Ne plus figer')]];
  const FE = [['rename_sheet', nt('Renommer la feuille')], ['duplicate_sheet', nt('Dupliquer la feuille')], ['gauche', nt('Déplacer vers la gauche')], ['droite', nt('Déplacer vers la droite')], ['delete_sheet', nt('Supprimer la feuille')]];
  const barre = (polices, ali) => `<div class="dp-forme" role="toolbar" aria-label="${tr('Mise en forme')}">
      ${choix('tbLC', tr('Lignes et colonnes'), LC)}${choix('tbFe', tr('Feuille'), FE)}${bt('tbSomme', tr('Somme'), '<b>Σ</b>')}${bt('tbAZ', tr('Trier de A à Z'), '<small>A↓Z</small>')}${bt('tbZA', tr('Trier de Z à A'), '<small>Z↓A</small>')}${choix('tbGr', tr('Graphique'), GRAPHES)}
      <select id="fmPol" aria-label="${tr('Police')}" title="${tr('Police')}">${polices.map((p) => `<option style="font-family:'${p}'">${p}</option>`).join('')}</select>
      <input type="number" id="fmTaille" min="4" max="200" step="1" aria-label="${tr('Taille')}" title="${tr('Taille')}">${bt('fmB', tr('Gras'), '<b>B</b>')}${bt('fmI', tr('Italique'), '<i>I</i>')}${bt('fmU', tr('Souligné'), '<u>U</u>')}${bt('fmS', tr('Barré'), '<s>S</s>')}
      <label class="fm-coul" title="${tr('Couleur du texte')}"><span>A</span><input type="color" id="fmCoul" aria-label="${tr('Couleur du texte')}"></label><label class="fm-coul tb-seau" title="${tr('Couleur de remplissage')}">${icon('palette')}<input type="color" id="fmFond" aria-label="${tr('Couleur de remplissage')}"></label>
      ${ali}${choix('tbFmt', tr('Format'), FORMATS)}${choix('tbBord', tr('Bordures'), BORDS)}${bt('tbLigne', tr('Retour à la ligne'), trait('M3 6h18M3 12h14a3 3 0 0 1 0 6h-4M15 15l-3 3 3 3M3 18h4'))}${bt('tbFusion', tr('Fusionner'), trait('M3 5h18v14H3zM7 12h3M17 12h-3M10 10l2 2-2 2M14 10l-2 2 2 2'))}${bt('fmVide', tr('Effacer la mise en forme'), trait('M6 4h12M12 4l-3 12M4 20h9M16 15l5 5M21 15l-5 5'))}</div>`;
  const mettre = (pr) => faire({ op: 'format', range: plage(sel()), ...pr });
  function tableauAutour(s) {             // toute la zone remplie autour de la cellule, si une seule est choisie
    if (s.r1 !== s.r2 || s.c1 !== s.c2) return s;
    let { r1, c1, r2, c2 } = s; const plein = (r, c) => !!caseDe(r, c)?.[3], lig = (r) => { for (let c = c1; c <= c2; c++) if (plein(r, c)) return true; return false; }, col = (c) => { for (let r = r1; r <= r2; r++) if (plein(r, c)) return true; return false; };
    for (let k = true; k;) { k = false; if (r1 > 1 && lig(r1 - 1)) { r1--; k = true; } if (r2 < v.f.max[0] && lig(r2 + 1)) { r2++; k = true; } if (c1 > 1 && col(c1 - 1)) { c1--; k = true; } if (c2 < v.f.max[1] && col(c2 + 1)) { c2++; k = true; } }
    return { ...s, r1, c1, r2, c2 };
  }
  function menu(id, k) {
    const s = sel(), nl = s.r2 - s.r1 + 1, nc = s.c2 - s.c1 + 1;
    if (id === 'tbFmt') return mettre({ number: k });
    if (id === 'tbBord') return mettre({ border: k });
    if (id === 'tbGr') { const z = tableauAutour(s); return faire({ op: 'chart', range: plage(z), type: k }); }
    if (id === 'tbLC') return faire({ insert_rows: { op: 'insert_rows', row: s.r1, count: nl }, insert_rows_ap: { op: 'insert_rows', row: s.r2 + 1, count: nl }, insert_cols: { op: 'insert_cols', col: lettre(s.c1), count: nc }, insert_cols_ap: { op: 'insert_cols', col: lettre(s.c2 + 1), count: nc },
      delete_rows: { op: 'delete_rows', row: s.r1, count: nl }, delete_cols: { op: 'delete_cols', col: lettre(s.c1), count: nc }, auto: { op: 'width', cols: `${lettre(s.c1)}:${lettre(Math.min(s.c2, v.f.max[1] || 1, 200))}`, width: 'auto' }, freeze: { op: 'freeze', cell: ref(s.r1, s.c1) }, unfreeze: { op: 'freeze', cell: '' } }[k]);
    if (k === 'rename_sheet') { const n = prompt(tr('Nom de la feuille'), memoire.nom); if (n?.trim()) { memoire.apres = n.trim(); faire({ op: k, name: n }); } return undefined; }
    if (k === 'delete_sheet' && !confirm(tr('Supprimer la feuille « {n} » ? Tu pourras revenir à la version d\'avant.', { n: memoire.nom }))) return undefined;
    if (k === 'gauche' || k === 'droite') return faire({ op: 'move_sheet', to: memoire.rang + (k === 'gauche' ? 0 : 2) });
    return faire({ op: k });
  }
  function somme() {                      // sous une colonne de nombres ou à droite d'une ligne, comme dans Excel
    const s = sel(), nb = (r, c) => caseDe(r, c)?.[4] === 'n'; let z, ou2 = [s.r, s.c];
    if (s.r2 > s.r1) { z = `${ref(s.r1, s.c1)}:${ref(s.r2, s.c1)}`; const vide = !caseDe(s.r2, s.c1)?.[3]; faire({ op: 'set', range: `${ref(vide ? s.r2 : s.r2 + 1, s.c1)}:${ref(vide ? s.r2 : s.r2 + 1, s.c2)}`, value: `=SUM(${ref(s.r1, s.c1)}:${ref(vide ? s.r2 - 1 : s.r2, s.c1)})` }); return; }
    let a = s.r - 1; while (a >= 1 && nb(a, s.c)) a--; let b = s.c - 1; while (b >= 1 && nb(s.r, b)) b--;
    if (a < s.r - 1) z = `${ref(a + 1, s.c)}:${ref(s.r - 1, s.c)}`; else if (b < s.c - 1) z = `${ref(s.r, b + 1)}:${ref(s.r, s.c - 1)}`;
    if (!z) { toast(tr('Place-toi sous des nombres, ou choisis-les.')); return; }
    faire({ op: 'set', cell: ref(...ou2), value: `=SUM(${z})` });
  }

  // ── Gestes ──
  let geste = null;
  function point(e) {
    const R = v.scene.getBoundingClientRect(), x = e.clientX - R.left - v.TX, y = e.clientY - R.top - TETE_H, gx = v.X[v.gc + 1], gy = v.Y[v.gl + 1];
    const X = x < gx ? x : x + v.vue.scrollLeft, Y = y < gy ? y : y + v.vue.scrollTop; return { r: ou(v.Y, v.nl, Math.max(0, Y)), c: ou(v.X, v.nc, Math.max(0, X)), X, Y };
  }
  function brancher() {
    const p = pan(), ici = (e) => v?.vue?.isConnected && e.target.closest?.('.tb');
    p.addEventListener('pointerdown', (e) => {
      if (!ici(e) || e.button || e.target.closest('.tb-ecrit, .tb-fx, .tb-bas')) return;
      const souris = e.pointerType === 'mouse', m = modifiable(), q = point(e), s = sel(), tc = e.target.closest('[data-tc]'), tl = e.target.closest('[data-tl]'), g = e.target.closest('.tb-graphe');
      if (e.target === v.vue) return;                                       // barre de défilement
      if (ed) valider();
      if (g) { geste = { t: 'graphe', coin: e.target.closest('.tb-coin'), n: +g.dataset.g, b: boite(v.f.graphes.find((x) => x.n === +g.dataset.g)), x: e.clientX, y: e.clientY, peut: m && (souris || graphe === +g.dataset.g) }; if (geste.peut) { e.preventDefault(); v.vue.focus({ preventScroll: true }); v.vue.setPointerCapture(e.pointerId); } return; }
      if ((tc || tl) && e.target.tagName === 'I' && m) { e.preventDefault(); const k = +(tc?.dataset.tc || tl.dataset.tl); geste = { t: tc ? 'larg' : 'haut', k, x: e.clientX, y: e.clientY, d: tc ? v.X[k + 1] - v.X[k] : v.Y[k + 1] - v.Y[k] }; v.vue.setPointerCapture(e.pointerId); return; }
      if (tc) { const c = +tc.dataset.tc, a = e.shiftKey ? s.c : c; graphe = null; choisir({ r: 1, c: a, r1: 1, r2: Math.max(v.f.max[0], 1), c1: Math.min(a, c), c2: Math.max(a, c) }); v.vue.focus({ preventScroll: true }); e.preventDefault(); return; }
      if (tl) { const r = +tl.dataset.tl, a = e.shiftKey ? s.r : r; graphe = null; choisir({ c: 1, r: a, c1: 1, c2: Math.max(v.f.max[1], 1), r1: Math.min(a, r), r2: Math.max(a, r) }); v.vue.focus({ preventScroll: true }); e.preventDefault(); return; }
      if (e.target.closest('.tb-tout')) { choisir({ r: 1, c: 1, r1: 1, c1: 1, r2: Math.max(1, v.f.max[0]), c2: Math.max(1, v.f.max[1]) }); v.vue.focus({ preventScroll: true }); e.preventDefault(); return; }
      if (e.target.closest('.tb-poignee') && m) { e.preventDefault(); geste = { t: 'tirer', s: { ...s }, n: null }; v.vue.setPointerCapture(e.pointerId); return; }
      if (!souris) { geste = { t: 'doigt', x: e.clientX, y: e.clientY, q }; return; }         // le doigt fait d'abord défiler
      e.preventDefault(); v.vue.focus({ preventScroll: true }); if (graphe) { graphe = null; v.fen = {}; peindre(); }
      aller(q.r, q.c, e.shiftKey); geste = { t: 'sel' }; v.vue.setPointerCapture(e.pointerId);
    });
    p.addEventListener('pointermove', (e) => {
      if (!geste || !v?.vue?.isConnected) return; const g = geste;
      if (g.t === 'sel') { const q = point(e), s = sel(); if (q.r !== g.r || q.c !== g.c) { g.r = q.r; g.c = q.c; choisir(normal({ r: s.r, c: s.c, r1: Math.min(s.r, q.r), c1: Math.min(s.c, q.c), r2: Math.max(s.r, q.r), c2: Math.max(s.c, q.c) })); } bord(e); } else if (g.t === 'larg' || g.t === 'haut') {
        g.n = Math.max(0, Math.round(g.d + (g.t === 'larg' ? e.clientX - g.x : e.clientY - g.y))); v.f[g.t === 'larg' ? 'l' : 'h'][g.k] = g.n; mesurer(v); ajuster();
      } else if (g.t === 'tirer') { const q = point(e), s = g.s, dr = q.r - s.r2, dc = q.c - s.c2; g.n = dr <= 0 && dc <= 0 ? null : dr >= dc ? { ...s, r2: q.r } : { ...s, c2: q.c }; choisir(g.n || s); bord(e); } else if (g.t === 'graphe' && g.peut) {
        const dx = e.clientX - g.x, dy = e.clientY - g.y; if (!g.n2 && Math.hypot(dx, dy) < 4) return;
        g.n2 = g.coin ? { ...g.b, w: Math.max(120, g.b.w + dx), h: Math.max(80, g.b.h + dy) } : { ...g.b, x: Math.max(0, g.b.x + dx), y: Math.max(0, g.b.y + dy) };
        v.corps.querySelectorAll(`[data-g="${g.n}"]`).forEach((x) => { x.style.left = g.n2.x + 'px'; x.style.top = g.n2.y + 'px'; x.style.width = g.n2.w + 'px'; x.style.height = g.n2.h + 'px'; });
      } else if (g.t === 'doigt' && Math.hypot(e.clientX - g.x, e.clientY - g.y) > 8) geste = null;
    });
    const lache = (e) => {
      const g = geste; geste = null; if (!g || !v?.vue?.isConnected) return;
      if (g.t === 'larg' && g.n != null) faire({ op: 'width', cols: lettre(g.k), width: Math.round(g.n / 7 * 100) / 100 }); else if (g.t === 'haut' && g.n != null) faire({ op: 'height', row: g.k, height: Math.max(1, g.n * 0.75) });
      else if (g.t === 'tirer' && g.n) faire({ op: 'fill', range: plage(g.s), to: plage(g.n) }); else if (g.t === 'graphe') { graphe = g.n; if (g.n2) faire(placerGraphe(g.n2)); else choisirGraphe(g.n); } else if (g.t === 'doigt' && e.type === 'pointerup') {
        const s = sel(), deja = s.r === g.q.r && s.c === g.q.c && s.r1 === s.r2 && s.c1 === s.c2 && !graphe; if (graphe) { graphe = null; v.fen = {}; peindre(); } aller(g.q.r, g.q.c); if (deja) ecrire();
      }
    };
    p.addEventListener('pointerup', lache); p.addEventListener('pointercancel', lache);
    p.addEventListener('dblclick', (e) => {
      if (!ici(e) || e.target.closest('.tb-ecrit, .tb-fx, .tb-bas, .tb-graphe')) { const o = e.target.closest?.('[data-feuille]'); if (o && ici(e) && modifiable()) menu('tbFe', 'rename_sheet'); return; }
      const tc = e.target.closest('[data-tc]'); if (tc && e.target.tagName === 'I' && modifiable()) { faire({ op: 'width', cols: lettre(+tc.dataset.tc), width: 'auto' }); return; } if (e.target.closest('[data-tc], [data-tl], .tb-tout')) return;
      const x = caseDe(sel().r, sel().c); if (!modifiable() && x?.[5]?.l) window.open(x[5].l, '_blank', 'noopener'); else ecrire();
    });
    p.addEventListener('click', (e) => {
      const t = e.target.closest('button'); if (!t || !v?.vue?.isConnected) return;
      if (t.dataset.feuille != null) { if (t.dataset.feuille === memoire.nom) return; memoire.nom = t.dataset.feuille; D.compare && D.doc.changes && !(memoire.nom in D.doc.changes) ? (() => { const c = D.doc.changes; D.doc.changes = { ...c, [memoire.nom]: {} }; montrer(v.corps); D.doc.changes = c; })() : montrer(v.corps); v.vue.focus({ preventScroll: true }); return; }
      if (t.id === 'tbPlusF') { const n = feuilles().map((f) => f.nom); let k = n.length + 1; while (n.includes(tr('Feuille{n}', { n: k }))) k++; memoire.apres = memoire.nom = tr('Feuille{n}', { n: k }); ops([{ op: 'add_sheet', name: memoire.nom }]); } else if (t.id === 'tbSomme') somme();
      else if (t.id === 'tbAZ' || t.id === 'tbZA') { const s = sel(), z = tableauAutour(s); if (z.r1 === z.r2) return; faire({ op: 'sort', range: plage(z), by: lettre(s.c), desc: t.id === 'tbZA' }); } else if (t.id === 'tbLigne') mettre({ wrap: !t.classList.contains('on') });
      else if (t.id === 'tbFusion') faire({ op: t.classList.contains('on') ? 'unmerge' : 'merge', range: plage(sel()) });
    });
    p.addEventListener('mousedown', (e) => { if (v?.vue?.isConnected && e.target.closest('.dp-forme button')) e.preventDefault(); });
    p.addEventListener('change', (e) => { if (!v?.vue?.isConnected || !['tbLC', 'tbFe', 'tbGr', 'tbFmt', 'tbBord'].includes(e.target.id)) return; const k = e.target.value; e.target.value = ''; if (k) menu(e.target.id, k); });
    p.addEventListener('keydown', clavier);
    for (const n of ['copy', 'cut', 'paste']) document.addEventListener(n, (e) => { if (v?.vue && document.activeElement === v.vue) presse(e, n); });
  }
  function bord(e) { const R = v.vue.getBoundingClientRect(); if (e.clientX > R.right - 20) v.vue.scrollLeft += 24; else if (e.clientX < R.left + v.TX) v.vue.scrollLeft -= 24; if (e.clientY > R.bottom - 20) v.vue.scrollTop += 20; else if (e.clientY < R.top + TETE_H) v.vue.scrollTop -= 20; }
  function saut(r, c, dr, dc) {           // Ctrl + flèche : jusqu'au bord des données
    const plein = (a, b) => !!caseDe(a, b)?.[3], fr = dr > 0 ? Math.max(v.f.max[0], r) : 1, fc = dc > 0 ? Math.max(v.f.max[1], c) : 1, fin = (a, b) => (dr ? a === fr : b === fc);
    if (fin(r, c)) return [r, c]; const suit = plein(r, c) && plein(r + dr, c + dc); r += dr; c += dc;
    while (!fin(r, c) && (suit ? plein(r + dr, c + dc) : !plein(r, c))) { r += dr; c += dc; } return [r, c];
  }
  function clavier(e) {
    if (!v?.vue?.isConnected) return; const s = sel(), m = modifiable(), k = e.key, cm = e.ctrlKey || e.metaKey;
    if (e.target.id === 'tbNom') {
      if (k === 'Enter') { const z = e.target.value.toUpperCase().match(/^\s*([A-Z]{1,3})(\d{1,7})(?::([A-Z]{1,3})(\d{1,7}))?\s*$/); if (z) { const a = [+z[2], numero(z[1])], b = z[3] ? [+z[4], numero(z[3])] : a; choisir({ r: a[0], c: a[1], r1: Math.min(a[0], b[0]), c1: Math.min(a[1], b[1]), r2: Math.max(a[0], b[0]), c2: Math.max(a[1], b[1]) }); voir(a[0], a[1]); } v.vue.focus({ preventScroll: true }); } return;
    }
    if (e.target.id === 'tbFx') {
      if (k === 'Enter') { const t = e.target.value, av = brutDe(caseDe(s.r, s.c)); v.vue.focus({ preventScroll: true }); if (t !== av) { poserTexte(s.r, s.c, t); faire({ op: 'set', cell: ref(s.r, s.c), value: envoyer(t) }); } aller(s.r + 1, s.c); } else if (k === 'Escape') { v.vue.focus({ preventScroll: true }); choisir(); } return;
    }
    if (ed && e.target === ed.el) {
      const va = { Enter: [e.shiftKey ? -1 : 1, 0], Tab: [0, e.shiftKey ? -1 : 1], ...(ed.tape ? { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] } : {}) }[k];
      if (k === 'Enter' && e.altKey) { e.preventDefault(); ed.el.setRangeText('\n', ed.el.selectionStart, ed.el.selectionEnd, 'end'); poserEcriture(); } else if (k === 'Escape') { e.preventDefault(); e.stopPropagation(); valider(null, true); v.vue.focus({ preventScroll: true }); choisir(); } else if (va && !e.isComposing) { e.preventDefault(); const { r, c } = ed; valider(); v.vue.focus({ preventScroll: true }); aller(r + va[0], c + va[1]); } return;
    }
    if (document.activeElement !== v.vue) return;
    const f = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[k];
    if (graphe) { if ((k === 'Delete' || k === 'Backspace') && m) { e.preventDefault(); const n = graphe; graphe = null; faire({ op: 'delete_chart', n }); } else if (k === 'Escape') { graphe = null; v.fen = {}; peindre(); } return; }
    if (f) {
      e.preventDefault(); const bout = e.shiftKey ? { r: s.r1 < s.r ? s.r1 : s.r2, c: s.c1 < s.c ? s.c1 : s.c2 } : (() => { const u = unie(s.r, s.c); return u ? { r: f[0] > 0 ? u[2] : u[0], c: f[1] > 0 ? u[3] : u[1] } : s; })();
      const [r, c] = cm ? saut(bout.r, bout.c, ...f) : [bout.r + f[0], bout.c + f[1]]; aller(r, c, e.shiftKey);
    } else if (k === 'Tab') { e.preventDefault(); aller(s.r, s.c + (e.shiftKey ? -1 : 1)); } else if (k === 'Enter') { e.preventDefault(); if (m && e.target === v.vue && !e.shiftKey) ecrire(); else aller(s.r - 1, s.c); } else if (k === 'F2') { e.preventDefault(); ecrire(); } else if (k === 'Home') { e.preventDefault(); aller(cm ? 1 : s.r, 1, e.shiftKey); } else if (k === 'End') { e.preventDefault(); aller(cm ? v.f.max[0] : s.r, Math.max(1, v.f.max[1]), e.shiftKey); } else if (k === 'PageDown' || k === 'PageUp') { e.preventDefault(); aller(s.r + (k === 'PageDown' ? 1 : -1) * Math.max(1, Math.floor(v.vue.clientHeight / v.f.hd) - 2), s.c, e.shiftKey); } else if ((k === 'Delete' || k === 'Backspace') && m) { e.preventDefault(); faire({ op: 'clear', range: plage(s) }); } else if (cm && k.toLowerCase() === 'a') { e.preventDefault(); e.stopPropagation(); choisir({ ...s, r1: 1, c1: 1, r2: Math.max(1, v.f.max[0]), c2: Math.max(1, v.f.max[1]) }); } else if (cm && m && { b: 1, i: 1, u: 1 }[k.toLowerCase()]) {
      e.preventDefault(); e.stopPropagation(); const id = { b: ['#fmB', 'bold'], i: ['#fmI', 'italic'], u: ['#fmU', 'underline'] }[k.toLowerCase()]; mettre({ [id[1]]: !$(id[0]).classList.contains('on') });
    } else if (!cm && !e.altKey && k.length === 1 && m && !e.isComposing) { e.preventDefault(); ecrire(k); }
  }
  // texte arrivé sans touche (clavier d'un téléphone, saisie assistée) : il va dans la cellule
  function presse(e, quoi) {
    const s = sel(); if (graphe) return;
    if (quoi !== 'paste') {
      const l = []; for (let r = s.r1; r <= Math.min(s.r2, v.f.max[0] || 1); r++) { const x = []; for (let c = s.c1; c <= Math.min(s.c2, v.f.max[1] || 1); c++) { const y = caseDe(r, c); x.push(y ? aff(y).replace(/[\t\n]/g, ' ') : ''); } l.push(x.join('\t')); }
      const t = l.join('\n'); e.preventDefault(); e.clipboardData.setData('text/plain', t); copie = { t, sheet: memoire.nom, z: plage(s), doc: D.doc.id, coupe: quoi === 'cut' && modifiable() }; return;
    }
    if (!modifiable()) return; e.preventDefault(); const t = (e.clipboardData.getData('text/plain') || '').replace(/\r\n?/g, '\n').replace(/\n$/, ''); if (!t) return;
    if (copie?.doc === D.doc.id && copie.t === t) { const c = copie; if (c.coupe) copie = null; faire({ op: 'copy', from: `'${c.sheet.replace(/'/g, "''")}'!${c.z}`, to: plage(s), ...(c.coupe ? { cut: true } : {}) }); return; }
    faire({ op: 'set', cell: ref(s.r1, s.c1), values: t.split('\n').map((l) => l.split('\t').map(envoyer)) });
  }
  return { montrer, ajuster, brancher, barre, mettre, quitter: () => { v = null; ed = null; graphe = null; memoire.doc = null; }, feuille: () => memoire.nom, pret: () => { if (ed) valider(); } };
};
