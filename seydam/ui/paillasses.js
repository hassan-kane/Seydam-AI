// Seydam AI — Paillasses : expériences à manipuler sans écrire de code (Studio → Laboratoire, leçons et réponses). Les calculs sont
// dans sciences.js ; ce qui demande le calcul formel, une molécule ou un apprentissage passe par le bac à sable (labo.js).
// Le modèle en place une avec un bloc ```paillasse {"id": "titrage", "ca": 0.1} ; seydam/paillasses.py lui dit lesquelles existent.
(() => {
  const B = {}, PAR_ID = new Map(), vives = new Map();      // vives : réglages d'une paillasse posée dans une réponse, gardés quand la réponse est redessinée
  const DISCIPLINES = { chimie: nt('Chimie'), physique: nt('Physique'), maths: nt('Mathématiques'), stats: nt('Statistiques'), bio: nt('Biologie'), ia: nt('Intelligence artificielle'), info: nt('Informatique'), systemes: nt('Systèmes et réseaux') };
  const ERREURS = { formule: nt('Je ne lis pas cette formule : {x}'), element: nt("« {x} » n'est pas un élément."), casse: nt('« {x} » : la deuxième lettre d\'un élément est minuscule, une nouvelle majuscule commence un autre élément.'), fleche: nt('Écris les réactifs, une flèche ->, puis les produits.'), manque: nt("L'élément {x} n'est que d'un côté."), impossible: nt("Cette réaction ne peut pas être équilibrée."), plusieurs: nt('Plusieurs équilibrages sont possibles : deux réactions se mélangent ici.'), long: nt("C'est trop long pour cette paillasse."),
    expression: nt('Écris une expression.'), nom: nt('Je ne connais pas « {x} ».'), signe: nt('Le signe « {x} » n\'est pas à sa place.'), fin: nt("Il manque quelque chose à la fin."), parenthese: nt('Les parenthèses ne vont pas par deux.'), vide: nt('Colle d\'abord des données.'), peu: nt('Il faut plus de valeurs.'), constante: nt('Toutes les valeurs sont égales : rien à comparer.'), base: nt("« {x} » n'est pas une base : A, T, G, C ou U."), genotype: nt('Écris un génotype comme Aa ou AaBb.'), genes: nt('Les deux parents doivent avoir les mêmes gènes, dans le même ordre.'), variables: nt('Six variables au plus.'), cle: nt('Écris une clé en lettres.'), nombre: nt('Ce nombre ne va pas dans cette base.'), matrice: nt('Écris une ligne par rangée, avec autant de nombres dans chacune.') };
  const dire = (e) => (ERREURS[e.message] ? tr(ERREURS[e.message], { x: e.x || '' }) : e.message);
  const EXP = '⁰¹²³⁴⁵⁶⁷⁸⁹', puiss = (n) => String(n).replace('-', '⁻').replace(/\d/g, (c) => EXP[c]);
  const num = (x, c = 4) => { if (!Number.isFinite(x)) return '—'; const a = Math.abs(x); if (a && (a >= 1e6 || a < 1e-3)) { const n = Math.floor(Math.log10(a)); return `${I18N.number(x / 10 ** n, { maximumSignificantDigits: c })} × 10${puiss(n)}`; } return I18N.number(x, { maximumSignificantDigits: c }); };
  const f1 = (x) => (Math.round(x * 10) / 10).toString();
  const chim = (s) => esc(s).replace(/\^\{?(\d*[+-])\}?$/, '<sup>$1</sup>').replace(/([+-])$/, '<sup>$1</sup>').replace(/([A-Za-z)\]])(\d+)/g, '$1<sub>$2</sub>').replace(/·|\./g, '·');

  // ── Champs et inscription ──
  const N = (k, l, def, min, max, pas, u = '', plus = {}) => ({ g: 'n', k, l, def, min, max, pas, u, ...plus }), T = (k, l, def, plus = {}) => ({ g: 't', k, l, def, ...plus }), Z = (k, l, def, plus = {}) => ({ g: 'z', k, l, def, ...plus }), C = (k, l, def, opts, plus = {}) => ({ g: 'c', k, l, def, opts, ...plus });
  function paillasse(id, dis, ico, titre, sous, champs, faire, plus = {}) { const p = { id, dis, ico, titre, sous, champs, faire, ...plus }; PAR_ID.set(id, p); return p; }
  function valeurs(p, donnees = {}) {
    const v = {};
    for (const c of p.champs) {
      const def = typeof c.def === 'function' ? c.def() : c.def;      // un texte d'exemple suit la langue, connue seulement après le chargement
      let x = donnees?.[c.k]; if (x === undefined || x === null) x = def;
      if (c.g === 'n') { x = typeof x === 'number' ? x : parseFloat(String(x).replace(',', '.')); if (!Number.isFinite(x)) x = def; x = Math.min(c.max, Math.max(c.min, x)); }
      else if (c.g === 'c') { const o = options(c, v); if (!o.some(([a]) => a === String(x))) x = o.some(([a]) => a === def) ? def : o[0]?.[0] ?? ''; x = String(x); }
      else x = String(x).slice(0, c.g === 'z' ? 200000 : 300);
      v[c.k] = x;
    }
    return v;
  }
  const options = (c, v) => (typeof c.opts === 'function' ? c.opts(v) : c.opts);

  // ── Courbes ──
  function graduer(a, b, n = 6) { const d = b - a || 1, e = 10 ** Math.floor(Math.log10(d / n)), p = [1, 2, 5, 10].map((k) => k * e).find((k) => d / k <= n) || e, L = []; for (let x = Math.ceil(a / p) * p; x <= b + p * 1e-6; x += p) L.push(Math.abs(x) < p * 1e-6 ? 0 : x); return L; }
  const COULEURS = ['var(--c1)', 'var(--c2)', 'var(--c5)', 'var(--c4)', 'var(--c6)'];
  /** series : [{pts: [[x, y]], nom, c, tirets, points, barres, aire}] ; o : x, y (titres), bx, by (bornes), reperes : [[x, y, texte]], vert : [x] */
  function graphe(series, o = {}) {
    const W = graphe.l || 620, H = Math.round((o.h || 330) * Math.max(.72, W / 620)), g = 58, b = 42, h = 14, d = 14, P = series.flatMap((s) => s.pts).filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));
    if (!P.length) return '';
    let [xa, xb] = o.bx || [Math.min(...P.map((p) => p[0])), Math.max(...P.map((p) => p[0]))], [ya, yb] = o.by || [Math.min(...P.map((p) => p[1])), Math.max(...P.map((p) => p[1]))];
    if (xa === xb) { xa -= 1; xb += 1; } if (ya === yb) { ya -= 1; yb += 1; } if (!o.by) { const m = (yb - ya) * .06; ya = ya >= 0 && ya - m < 0 ? 0 : ya - m; yb += m; }
    const X = (x) => g + (x - xa) / (xb - xa) * (W - g - d), Y = (y) => H - b - (y - ya) / (yb - ya) * (H - b - h), id = 'g' + (graphe.n = (graphe.n || 0) + 1), petit = (x) => (Math.abs(x) >= 1e5 || x && Math.abs(x) < 1e-3 ? num(x, 3) : I18N.number(+x.toPrecision(6), { maximumFractionDigits: 6 }));
    const axes = graduer(xa, xb, W < 450 ? 4 : 7).map((x) => `<path class="gr" d="M${f1(X(x))} ${h}V${H - b}"/><text x="${f1(X(x))}" y="${H - b + 17}" text-anchor="middle">${petit(x)}</text>`).join('') + graduer(ya, yb).map((y) => `<path class="gr" d="M${g} ${f1(Y(y))}H${W - d}"/><text x="${g - 7}" y="${f1(Y(y) + 4)}" text-anchor="end">${petit(y)}</text>`).join('');
    const corps = series.map((s, i) => {
      const c = s.c || COULEURS[i % 5];
      if (s.barres) { const l = s.barres * (X(1) - X(0)); return s.pts.map(([x, y]) => `<rect x="${f1(X(x) - l / 2)}" y="${f1(Math.min(Y(y), Y(0)))}" width="${f1(Math.max(1, l))}" height="${f1(Math.abs(Y(0) - Y(y)))}" rx="2" fill="${s.clair?.(x) ? 'var(--line-2)' : c}"/>`).join(''); }
      if (s.points) return s.pts.map(([x, y]) => `<circle cx="${f1(X(x))}" cy="${f1(Y(y))}" r="4" fill="${c}" fill-opacity=".8"/>`).join('');
      let t = '', leve = true, py = null; for (const [x, y] of s.pts) { if (!Number.isFinite(y) || Math.abs(y - (ya + yb) / 2) > (yb - ya) * 20) { leve = true; continue; } if (py !== null && !leve && Math.abs(y - py) > (yb - ya) * 1.5) leve = true; t += `${leve ? 'M' : 'L'}${f1(X(x))} ${f1(Y(y))}`; leve = false; py = y; }
      return `<path d="${t}" fill="none" stroke="${c}" stroke-width="${s.fin ? 1.5 : 2.5}" stroke-linejoin="round" ${s.tirets ? 'stroke-dasharray="6 5"' : ''}/>`;
    }).join('');
    const reperes = (o.vert || []).filter((x) => x >= xa && x <= xb).map((x) => `<path d="M${f1(X(x))} ${h}V${H - b}" stroke="var(--muted)" stroke-dasharray="3 4"/>`).join('') + (o.reperes || []).filter(([x, y]) => x >= xa && x <= xb && y >= ya && y <= yb).map(([x, y, t]) => `<circle cx="${f1(X(x))}" cy="${f1(Y(y))}" r="6" fill="var(--c4)" stroke="var(--panel)" stroke-width="2"/>${t ? `<text class="rp" x="${f1(X(x) + (X(x) > W * .7 ? -10 : 10))}" y="${f1(Math.max(h + 12, Y(y) - 10))}" text-anchor="${X(x) > W * .7 ? 'end' : 'start'}">${esc(t)}</text>` : ''}`).join('');
    const zero = (ya < 0 && yb > 0 ? `<path class="ax" d="M${g} ${f1(Y(0))}H${W - d}"/>` : '') + (xa < 0 && xb > 0 ? `<path class="ax" d="M${f1(X(0))} ${h}V${H - b}"/>` : ''), noms = series.filter((s) => s.nom);
    return `<svg class="pl-graphe" dir="ltr" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc([o.y, o.x].filter(Boolean).join(' / ') || tr('Courbe'))}"><defs><clipPath id="${id}"><rect x="${g}" y="${h}" width="${W - g - d}" height="${H - b - h}"/></clipPath></defs>${axes}${zero}<g clip-path="url(#${id})">${corps}${reperes}</g><path class="ax" d="M${g} ${h}V${H - b}H${W - d}"/>${o.x ? `<text class="ti" x="${(W + g) / 2}" y="${H - 5}" text-anchor="middle">${esc(o.x)}</text>` : ''}${o.y ? `<text class="ti" transform="translate(12 ${(H - b) / 2 + 6}) rotate(-90)" text-anchor="middle">${esc(o.y)}</text>` : ''}</svg>${noms.length ? `<p class="pl-legende">${noms.map((s) => `<span><i style="background:${s.c || COULEURS[series.indexOf(s) % 5]}"></i>${esc(s.nom)}</span>`).join('')}</p>` : ''}`;
  }
  const suite = (a, b, n, f) => Array.from({ length: n + 1 }, (_, i) => { const x = a + (b - a) * i / n; return [x, f(x)]; });
  const dessin = (l, h, corps, titre) => `<svg class="pl-dessin" dir="ltr" viewBox="0 0 ${l} ${h}" role="img" aria-label="${esc(titre)}">${corps}</svg>`;
  const table = (tetes, lignes, cls = '') => `<div class="lb-table ${cls}"><table><thead><tr>${tetes.map((t) => `<th>${t}</th>`).join('')}</tr></thead><tbody>${lignes.map((l) => `<tr>${l.map((c) => `<td${typeof c === 'number' ? ' class="n"' : ''}>${typeof c === 'number' ? num(c) : c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;

  // ── Une paillasse posée quelque part ──
  function poser(el, id, donnees = {}, o = {}) {
    const p = PAR_ID.get(id); if (!p) return null;
    const I = { p, el, v: valeurs(p, donnees), t: 0, joue: false, resultat: null, o };
    el.classList.add('pl'); el.dataset.pl = id; el.pl = I;
    el.innerHTML = `<header class="pl-tete">${icon(p.ico)}<div><h3>${esc(tr(p.titre))}</h3><small>${esc(tr(p.sous))}</small></div></header>
      <div class="pl-corps${p.champs.length ? '' : ' seul'}">${p.champs.length ? `<form class="pl-reglages" autocomplete="off">${champsHTML(I)}</form>` : ''}<div class="pl-droite"><div class="pl-vue"></div>
      ${p.duree ? `<div class="pl-temps"><button type="button" class="btn sm" data-pl-a="jouer"></button><input type="range" data-pl-t min="0" max="1000" value="0" aria-label="${tr('Temps')}"><output></output></div>` : ''}<div class="pl-vals" aria-live="polite"></div></div></div>
      ${p.exact ? `<div class="pl-exact"></div>` : ''}<details class="pl-pas" hidden><summary>${tr('Voir le calcul')}</summary><div class="md"></div></details>
      <footer class="pl-pied"><button type="button" class="btn sm" data-pl-a="noter">${icon('book')} ${tr('Noter dans le cahier')}</button><button type="button" class="btn sm" data-pl-a="expliquer">${icon('chat')} ${tr("Me l'expliquer")}</button><button type="button" class="btn sm" data-pl-a="remettre">${icon('undo')} ${tr('Remettre à zéro')}</button></footer>`;
    const form = $('.pl-reglages', el);
    if (form) { form.onsubmit = (e) => e.preventDefault(); form.oninput = (e) => saisie(I, e.target); }
    $('[data-pl-t]', el)?.addEventListener('input', (e) => { I.joue = false; I.t = e.target.value / 1000 * p.duree(I.v); refaire(I); });
    el.addEventListener('click', (e) => { const b = e.target.closest('[data-pl-a]'); if (b && el.contains(b)) agir(I, b.dataset.plA, b); });
    if (p.monter) p.monter($('.pl-vue', el), I);
    exact(I); refaire(I);
    new ResizeObserver(() => { const l = $('.pl-vue', el)?.clientWidth; if (l && Math.abs(Math.min(620, Math.max(290, l)) - I.largeur) > 24 && !I.joue) refaire(I); }).observe(el);
    return I;
  }
  function champsHTML(I) {
    return I.p.champs.filter((c) => !c.si || c.si(I.v)).map((c) => {
      const v = I.v[c.k], n = esc(tr(c.l));
      if (c.g === 'n') return `<div class="pl-n"><label><span>${n}</span><span class="pl-u"><input type="number" data-k="${c.k}" min="${c.min}" max="${c.max}" step="any" value="${v}" inputmode="decimal" aria-label="${n}" data-sans-voix>${c.u ? `<i>${esc(tr(c.u))}</i>` : ''}</span></label><input type="range" data-k="${c.k}" min="${c.min}" max="${c.max}" step="${c.pas}" value="${v}" aria-label="${n}"></div>`;
      if (c.g === 'c') return `<label class="fld"><span>${n}</span><select data-k="${c.k}">${options(c, I.v).map(([a, l]) => `<option value="${esc(a)}" ${a === v ? 'selected' : ''}>${esc(c.brut ? l : tr(l))}</option>`).join('')}</select></label>`;
      return `<label class="fld"><span>${n}</span>${c.g === 'z' ? `<textarea data-k="${c.k}" rows="${c.lignes || 6}" spellcheck="false">${esc(v)}</textarea>` : `<input type="text" data-k="${c.k}" value="${esc(v)}" spellcheck="false" autocapitalize="off">`}</label>${c.exemples ? `<div class="pl-ex">${c.exemples.map((x, i) => `<button type="button" class="chip" data-pl-a="exemple" data-k="${c.k}" data-i="${i}">${esc(Array.isArray(x) ? tr(x[0]) : x)}</button>`).join('')}</div>` : ''}`;
    }).join('');
  }
  function saisie(I, x) {
    const c = I.p.champs.find((a) => a.k === x.dataset.k); if (!c) return;
    if (c.g === 'n') { const n = parseFloat(String(x.value).replace(',', '.')); if (!Number.isFinite(n)) return; I.v[c.k] = Math.min(c.max, Math.max(c.min, n)); for (const y of $$(`[data-k="${c.k}"]`, I.el)) if (y !== x) y.value = I.v[c.k]; }
    else I.v[c.k] = x.value;
    const v = valeurs(I.p, I.v), change = I.p.champs.some((a) => a.g === 'c' && (typeof a.opts === 'function' || v[a.k] !== I.v[a.k])) && c.g !== 'n'; I.v = v; I.resultat = null;
    if (c.g === 'c' || change) redessinerChamps(I, x);
    if (!I.joue) I.t = 0; exact(I); refaire(I);
  }
  function redessinerChamps(I, garde) {      // un choix montre ou cache d'autres champs ; celui qu'on tient garde le curseur
    const f = $('.pl-reglages', I.el); if (!f) return; const k = garde?.dataset?.k, s = garde?.selectionStart;
    f.innerHTML = champsHTML(I); const y = k && $(`[data-k="${k}"]`, f); if (y && garde.matches(':not([type=range])')) { y.focus({ preventScroll: true }); if (s !== undefined && s !== null && y.setSelectionRange) try { y.setSelectionRange(s, s); } catch { /* champ sans curseur */ } }
  }
  function refaire(I) {
    const { p, el } = I; let r = {}; graphe.l = Math.min(620, Math.max(290, $('.pl-vue', el).clientWidth || 620)); I.largeur = graphe.l;
    try { r = p.faire ? p.faire(I.v, I.t, I) || {} : {}; el.classList.remove('faux'); } catch (e) { r = { html: `<p class="pl-faux">${icon('info')} ${esc(dire(e))}</p>` }; if (!ERREURS[e.message]) console.error(e); }
    I.dernier = r;
    if (r.html !== undefined) $('.pl-vue', el).innerHTML = r.html;
    $('.pl-vals', el).innerHTML = (r.vals || []).map(([l, x]) => `<div><small>${esc(tr(l))}</small><b>${x}</b></div>`).join('') + (r.note ? `<p class="fine">${esc(r.note)}</p>` : '');
    const d = $('.pl-pas', el); d.hidden = !r.pas?.length; if (r.pas?.length) $('.md', d).innerHTML = md(r.pas.join('\n\n'));
    if (p.duree) { const D = p.duree(I.v); $('.pl-temps output', el).textContent = `${I18N.number(Math.round(I.t * 100) / 100)} ${p.pasTemps ? '' : 's'}`; $('[data-pl-t]', el).value = D ? I.t / D * 1000 : 0; $('[data-pl-a="jouer"]', el).innerHTML = I.joue ? `${icon('pause')} ${tr('Pause')}` : `${icon('play')} ${tr('Lancer')}`; }
    I.o.change?.(I.v);
  }
  function jouer(I) {
    const D = I.p.duree(I.v), vitesse = D / Math.min(12, Math.max(4, I.p.reel ? D : 6)); if (I.t >= D) I.t = 0; I.joue = true; let avant = null;
    const pas = (t) => { if (!I.joue || !I.el.isConnected) { I.joue = false; return; } if (avant !== null) I.t += (t - avant) / 1000 * vitesse; avant = t; const F = I.p.duree(I.v); if (I.t >= F) { I.t = F; I.joue = false; } refaire(I); if (I.joue) requestAnimationFrame(pas); };
    requestAnimationFrame(pas); refaire(I);
  }
  function exact(I) {
    const z = $('.pl-exact', I.el); if (!z) return; const x = I.p.exact, pret = Labo.prete(x.langue || 'python');
    z.innerHTML = I.calcule ? `<p class="sub"><span class="spin"></span> ${tr('Calcul…')}</p>` : I.resultat ? Labo.resultatHTML(I.resultat) : `<button type="button" class="btn ${I.p.faire ? '' : 'primary'}" data-pl-a="exact" ${pret ? '' : 'disabled'}>${icon('sparkles')} ${esc(tr(x.nom))}</button>${pret ? '' : `<p class="fine">${tr("Ce calcul demande un module du laboratoire : installe l'essentiel dans l'onglet Code.")}</p>`}`;
  }
  async function agir(I, a, b) {
    if (a === 'jouer') { if (I.joue) { I.joue = false; refaire(I); } else jouer(I); return; }
    if (a === 'remettre') { I.joue = false; const { el, p, o } = I; const neuf = el.cloneNode(false); el.replaceWith(neuf); poser(neuf, p.id, o.depart || {}, o); return; }
    if (a === 'exemple') { const c = I.p.champs.find((x) => x.k === b.dataset.k), x = c.exemples[+b.dataset.i]; I.v = valeurs(I.p, { ...I.v, [c.k]: Array.isArray(x) ? x[1] : x }); I.resultat = null; redessinerChamps(I); exact(I); refaire(I); return; }
    if (a === 'exact') {
      let r; try { r = I.p.exact.code(I.v, I); } catch (e) { toast(dire(e), { error: true }); return; }
      I.calcule = true; exact(I);
      try { I.resultat = await Labo.lancer(I.p.exact.langue || 'python', r); } catch (e) { toast(e.message, { error: true }); }
      I.calcule = false; exact(I); return;
    }
    if (a === 'noter') return noter(I);
    if (a === 'expliquer') return expliquer(I);
    I.p.agir?.(I, a, b);
  }
  const brut = (h) => { const d = document.createElement('div'); d.innerHTML = String(h); return d.textContent; };
  function decrire(I) {
    const R = I.p.champs.filter((c) => !c.si || c.si(I.v)).map((c) => `- ${tr(c.l)} : ${c.g === 'c' ? (() => { const o = options(c, I.v).find(([a]) => a === I.v[c.k]); return o ? (c.brut ? o[1] : tr(o[1])) : ''; })() : String(I.v[c.k]).slice(0, 1500)}${c.u ? ' ' + tr(c.u) : ''}`);
    return { reglages: R, resultats: (I.dernier?.vals || []).map(([l, x]) => [tr(l), brut(x)]) };
  }
  function expliquer(I) {
    const d = decrire(I), i = $('#input'), long = I.resultat ? Labo.texteDe(I.resultat) : '';
    if (!I.o.bloc) { setMode('chat'); newChat(); }
    i.value = `${tr("Explique-moi simplement cette expérience et ce que montrent ses résultats.")}\n\n**${tr(I.p.titre)}**\n${d.reglages.join('\n')}${d.resultats.length ? `\n\n${tr('Résultat')} :\n${d.resultats.map(([l, x]) => `- ${l} : ${x}`).join('\n')}` : ''}${long ? `\n\n${long}` : ''}`;
    i.dispatchEvent(new Event('input', { bubbles: true })); i.focus();
  }

  // ── Cahier de laboratoire ──
  async function noter(I) {
    const note = await new Promise((ok) => {
      const d = document.createElement('dialog'); d.className = 'pl-note';
      d.innerHTML = `<form method="dialog"><h3>${tr('Noter dans le cahier')}</h3><p class="fine">${esc(tr(I.p.titre))}</p><label class="fld"><span>${tr("Ce que tu observes")}</span><textarea rows="4" autofocus></textarea></label><div class="row"><button value="non" class="btn">${tr('Annuler')}</button><button value="oui" class="btn primary">${tr('Noter')}</button></div></form>`;
      d.addEventListener('close', () => { ok(d.returnValue === 'oui' ? $('textarea', d).value : null); d.remove(); }); document.body.append(d); d.showModal();
    });
    if (note === null) return;
    try { await api('/api/labo/cahier', { json: { paillasse: I.p.id, valeurs: I.v, note, resultats: decrire(I).resultats } }); toast(tr('Noté dans ton cahier de laboratoire.')); } catch (e) { toast(e.message, { error: true }); }
  }
  async function cahier(z) {
    z.innerHTML = `<p class="sub"><span class="spin"></span> ${tr('Chargement…')}</p>`; let L;
    try { L = (await api('/api/labo/cahier')).notes; } catch (e) { z.innerHTML = `<p class="fine">${esc(e.message)}</p>`; return; }
    const nom = (n) => (PAR_ID.has(n.paillasse) ? tr(PAR_ID.get(n.paillasse).titre) : n.paillasse);
    z.innerHTML = L.length ? `<div class="pl-cahier"><div class="row"><button type="button" class="btn sm" data-c="exporter">${icon('download')} ${tr('Exporter')}</button></div>${L.map((n) => `<article class="st-card"><header><b>${esc(nom(n))}</b><small>${esc(I18N.date(n.date * 1000, { dateStyle: 'medium', timeStyle: 'short' }))}</small></header>${n.note ? `<p>${esc(n.note)}</p>` : ''}${n.resultats.length ? `<div class="pl-vals">${n.resultats.map(([l, x]) => `<div><small>${esc(l)}</small><b>${esc(x)}</b></div>`).join('')}</div>` : ''}<div class="row"><button type="button" class="btn sm" data-c="rouvrir" data-i="${esc(n.id)}">${icon('flask')} ${tr("Refaire l'expérience")}</button><button type="button" class="btn sm" data-c="effacer" data-i="${esc(n.id)}">${icon('trash')} ${tr('Effacer')}</button></div></article>`).join('')}</div>`
      : `<p class="fine pl-rien">${tr('Ton cahier est vide. Sous chaque expérience, « Noter dans le cahier » garde les réglages, les résultats et tes observations.')}</p>`;
    z.onclick = async (e) => {
      const b = e.target.closest('[data-c]'); if (!b) return; const n = L.find((x) => x.id === b.dataset.i);
      if (b.dataset.c === 'rouvrir') return ouvrir(n.paillasse, n.valeurs);
      if (b.dataset.c === 'effacer') { if (!b.dataset.sur) { b.dataset.sur = 1; b.textContent = tr("Confirmer l'effacement"); return; } try { await api('/api/labo/cahier/' + encodeURIComponent(n.id), { method: 'DELETE' }); } catch (x) { toast(x.message, { error: true }); } return cahier(z); }
      const t = `# ${tr('Cahier de laboratoire')}\n\n${L.map((x) => `## ${nom(x)}\n\n${I18N.date(x.date * 1000, { dateStyle: 'medium', timeStyle: 'short' })}\n\n${x.note ? x.note + '\n\n' : ''}${x.resultats.map(([l, y]) => `- ${l} : ${y}`).join('\n')}`).join('\n\n')}\n`;
      const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([t], { type: 'text/markdown' })); a.download = 'cahier-laboratoire.md'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    };
  }

  // ── Écran du Studio ──
  const E = { onglet: 'paillasses', dis: '', id: null, valeurs: null, zone: null };
  function monter(el) { E.zone = el; dessiner(); if (!Labo.L.etat) api('/api/labo').then((x) => { Labo.L.etat = x; if (S.status) S.status.labo = x.langues.filter((l) => l.prete).map((l) => l.id); $$('.pl', el).forEach((x2) => x2.pl && exact(x2.pl)); }).catch(() => {}); }
  function dessiner() {
    const z = E.zone; if (!z?.isConnected) return;
    z.innerHTML = `<div class="pl-ecran"><nav class="pl-onglets" role="tablist">${[['paillasses', 'flask', nt('Expériences')], ['code', 'code', nt('Code')], ['cahier', 'book', nt('Cahier')]].map(([k, i, l]) => `<button type="button" role="tab" data-o="${k}" aria-selected="${E.onglet === k}">${icon(i)} ${tr(l)}</button>`).join('')}</nav><div class="pl-zone"></div></div>`;
    $('.pl-onglets', z).onclick = (e) => { const b = e.target.closest('[data-o]'); if (b) { E.onglet = b.dataset.o; E.id = null; dessiner(); } };
    const c = $('.pl-zone', z);
    if (E.onglet === 'code') return Labo.monter(c);
    if (E.onglet === 'cahier') return cahier(c);
    if (E.id) {
      c.innerHTML = `<button type="button" class="btn sm pl-retour">${icon('chevron-right')} ${tr('Toutes les expériences')}</button><section class="st-card"></section>`;
      $('.pl-retour', c).onclick = () => { E.id = null; dessiner(); }; poser($('section', c), E.id, E.valeurs || lues()[E.id] || {}, { change: (v) => garder(E.id, v) }); return;
    }
    c.innerHTML = `<form class="pl-demande"><input type="search" placeholder="${tr('Que veux-tu étudier ? Exemple : doser un acide, tracer une fonction…')}" aria-label="${tr('Chercher une expérience')}"><button class="btn primary">${tr('Demander à Seydam')}</button></form>
      <div class="pl-filtres" role="group" aria-label="${tr('Discipline')}"><button type="button" class="chip" data-d="" aria-pressed="${!E.dis}">${tr('Toutes')}</button>${Object.entries(DISCIPLINES).map(([k, l]) => `<button type="button" class="chip" data-d="${k}" aria-pressed="${E.dis === k}">${tr(l)}</button>`).join('')}</div><div class="pl-grille"></div>`;
    const q = $('.pl-demande input', c), liste = () => {
      const plat = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase(), mots = plat(q.value).split(/[^\p{L}\p{N}]+/u).filter((m) => m.length > 2), L = [...PAR_ID.values()].map((p) => { const t = plat(`${tr(p.titre)} ${tr(p.sous)} ${tr(DISCIPLINES[p.dis])}`); return [p, mots.filter((m) => t.includes(m)).length]; }).filter(([p, n]) => (!E.dis || p.dis === E.dis) && (!mots.length || n)).sort((a, b) => b[1] - a[1]);
      $('.pl-grille', c).innerHTML = L.length ? L.map(([p]) => `<button type="button" class="pl-carte" data-id="${p.id}">${icon(p.ico)}<span><b>${esc(tr(p.titre))}</b><small>${esc(tr(p.sous))}</small></span></button>`).join('') : `<p class="fine">${tr("Aucune expérience prête pour cela. « Demander à Seydam » en prépare une avec toi.")}</p>`;
    };
    q.oninput = liste; liste();
    $('.pl-demande', c).onsubmit = (e) => { e.preventDefault(); const t = q.value.trim(); if (!t) return q.focus(); setMode('chat'); newChat(); const i = $('#input'); i.value = tr('Je veux faire cette expérience au laboratoire : {t}. Prépare-la pour que je la manipule, sans me demander d\'écrire du code.', { t }); i.dispatchEvent(new Event('input', { bubbles: true })); i.focus(); };
    c.onclick = (e) => { const d = e.target.closest('[data-d]'), k = e.target.closest('[data-id]'); if (d) { E.dis = d.dataset.d; $$('[data-d]', c).forEach((x) => x.setAttribute('aria-pressed', x === d)); liste(); } else if (k) { E.id = k.dataset.id; E.valeurs = null; dessiner(); z.scrollIntoView?.({ block: 'nearest' }); } };
  }
  function ouvrir(id, v) { Object.assign(E, { onglet: 'paillasses', id, valeurs: v || null }); dessiner(); }
  const CLE = 'seydam.paillasses', lues = () => { try { return JSON.parse(localStorage.getItem(CLE) || '{}'); } catch { return {}; } };
  let minuteur; function garder(id, v) { clearTimeout(minuteur); minuteur = setTimeout(() => { try { const d = lues(); if (JSON.stringify(v).length < 20000) { d[id] = v; localStorage.setItem(CLE, JSON.stringify(d)); } } catch { /* mémoire pleine : rien de grave */ } }, 500); }

  // ── Dans une réponse ou une leçon ──
  function lireBloc(src) { try { const d = JSON.parse(src.trim()); return PAR_ID.has(d?.id) ? d : null; } catch { return PAR_ID.has(src.trim()) ? { id: src.trim() } : null; } }
  const bloc = (src) => `<div class="pl-bloc" contenteditable="false" data-src="${esc(src)}"></div>`;
  function installer(el) {
    if (el.pl || el.dataset.fait) return; el.dataset.fait = 1;
    const d = lireBloc(el.dataset.src); if (!d) return; const k = el.dataset.src, { id, ...v } = d;
    poser(el, id, vives.get(k) || v, { bloc: true, depart: v, change: (x) => vives.set(k, x) });
  }
  new MutationObserver((l) => { for (const m of l) for (const n of m.addedNodes) if (n.nodeType === 1) { if (n.matches('.pl-bloc')) installer(n); else n.querySelectorAll?.('.pl-bloc').forEach(installer); } }).observe(document.documentElement, { childList: true, subtree: true });

  Object.assign(B, { N, T, Z, C, paillasse, graphe, suite, dessin, table, num, chim, puiss, f1, refaire, exact, dire, esc: (s) => esc(s) });
  window.Paillasses = { ...B, monter, ouvrir, poser, bloc, lireBloc, est: (lang, code) => /^paillasse$/i.test(lang || '') && !!lireBloc(code), LISTE: PAR_ID, valeurs };
})();
