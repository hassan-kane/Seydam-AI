// Seydam AI — Sciences : les calculs des paillasses du Laboratoire. Aucun affichage ici, aucune bibliothèque : tout se vérifie seul
// (tests/test_paillasses.py). Une entrée fausse lève une Error dont le message est un code court, traduit par paillasses.js.
(() => {
  const non = (code, x = '') => { const e = new Error(code); e.x = String(x); throw e; };

  // ── Éléments : masses atomiques abrégées (IUPAC) ; entre crochets dans la nature, l'isotope le plus stable pour les radioactifs ──
  const MASSES = 'H1.008 He4.0026 Li6.94 Be9.0122 B10.81 C12.011 N14.007 O15.999 F18.998 Ne20.180 Na22.990 Mg24.305 Al26.982 Si28.085 P30.974 S32.06 Cl35.45 Ar39.95 K39.098 Ca40.078 Sc44.956 Ti47.867 V50.942 Cr51.996 Mn54.938 Fe55.845 Co58.933 Ni58.693 Cu63.546 Zn65.38 Ga69.723 Ge72.630 As74.922 Se78.971 Br79.904 Kr83.798 Rb85.468 Sr87.62 Y88.906 Zr91.224 Nb92.906 Mo95.95 Tc97 Ru101.07 Rh102.91 Pd106.42 Ag107.87 Cd112.41 In114.82 Sn118.71 Sb121.76 Te127.60 I126.90 Xe131.29 Cs132.91 Ba137.33 La138.91 Ce140.12 Pr140.91 Nd144.24 Pm145 Sm150.36 Eu151.96 Gd157.25 Tb158.93 Dy162.50 Ho164.93 Er167.26 Tm168.93 Yb173.05 Lu174.97 Hf178.49 Ta180.95 W183.84 Re186.21 Os190.23 Ir192.22 Pt195.08 Au196.97 Hg200.59 Tl204.38 Pb207.2 Bi208.98 Po209 At210 Rn222 Fr223 Ra226 Ac227 Th232.04 Pa231.04 U238.03 Np237 Pu244 Am243 Cm247 Bk247 Cf251 Es252 Fm257 Md258 No259 Lr262 Rf267 Db268 Sg269 Bh270 Hs269 Mt277 Ds281 Rg282 Cn285 Nh286 Fl290 Mc290 Lv293 Ts294 Og294';
  const EN = [2.20, 0, 0.98, 1.57, 2.04, 2.55, 3.04, 3.44, 3.98, 0, 0.93, 1.31, 1.61, 1.90, 2.19, 2.58, 3.16, 0, 0.82, 1.00, 1.36, 1.54, 1.63, 1.66, 1.55, 1.83, 1.88, 1.91, 1.90, 1.65, 1.81, 2.01, 2.18, 2.55, 2.96, 3.00, 0.82, 0.95, 1.22, 1.33, 1.6, 2.16, 1.9, 2.2, 2.28, 2.20, 1.93, 1.69, 1.78, 1.96, 2.05, 2.1, 2.66, 2.6, 0.79, 0.89];   // Pauling, jusqu'au baryum
  const ANORMAUX = { 24: '3d5 4s1', 29: '3d10 4s1', 41: '4d4 5s1', 42: '4d5 5s1', 44: '4d7 5s1', 45: '4d8 5s1', 46: '4d10', 47: '4d10 5s1', 57: '5d1 6s2', 58: '4f1 5d1 6s2', 64: '4f7 5d1 6s2', 78: '4f14 5d9 6s1', 79: '4f14 5d10 6s1', 89: '6d1 7s2', 90: '6d2 7s2', 91: '5f2 6d1 7s2', 92: '5f3 6d1 7s2', 93: '5f4 6d1 7s2', 96: '5f7 6d1 7s2', 103: '5f14 7s2 7p1' };
  const NOBLES = [2, 10, 18, 36, 54, 86, 118];
  const ELEMENTS = MASSES.split(' ').map((t, i) => {
    const [, s, m] = /^([A-Z][a-z]?)([\d.]+)$/.exec(t), z = i + 1, p = NOBLES.findIndex((n) => z <= n) + 1, avant = NOBLES[p - 2] || 0, r = z - avant;
    const radio = z === 43 || z === 61 || z > 83 && ![90, 91, 92].includes(z);
    let g = null;
    if (p === 1) g = z === 1 ? 1 : 18; else if (p < 4) g = r <= 2 ? r : r + 10; else if (p < 6) g = r; else g = r <= 2 ? r : r <= 16 ? null : r - 14;
    const f = p >= 6 && r >= 3 && r <= 17;      // lanthanides et actinides, sur leurs deux lignes
    if (f) g = null;
    const famille = f ? (p === 6 ? 'lanthanide' : 'actinide') : z > 108 ? 'inconnu' : z === 1 || [6, 7, 8, 15, 16, 34].includes(z) ? 'nonmetal' : g === 1 ? 'alcalin' : g === 2 ? 'terreux' : g === 17 && z < 117 ? 'halogene' : g === 18 ? 'noble' : [5, 14, 32, 33, 51, 52].includes(z) ? 'metalloide' : g >= 3 && g <= 12 ? 'transition' : 'pauvre';
    return { z, s, m: +m, p, g, famille, radio, en: EN[i] || null, ligne: f ? p + 3 : p, col: f ? r : g };
  });
  const ORDRE = ['1s', '2s', '2p', '3s', '3p', '4s', '3d', '4p', '5s', '4d', '5p', '6s', '4f', '5d', '6p', '7s', '5f', '6d', '7p'], PLACES = { s: 2, p: 6, d: 10, f: 14 };
  function configuration(z) {
    const avant = NOBLES.filter((n) => n < z).pop() || 0, tete = avant ? `[${ELEMENTS[avant - 1].s}] ` : '';
    if (ANORMAUX[z]) return tete + ANORMAUX[z];
    let reste = z, vu = 0; const L = [];
    for (const o of ORDRE) { if (!reste) break; const n = Math.min(reste, PLACES[o[1]]); reste -= n; vu += n; if (vu > avant) L.push([o, n]); }
    return tete + L.sort((a, b) => a[0][0] - b[0][0] || 'spdf'.indexOf(a[0][1]) - 'spdf'.indexOf(b[0][1])).map(([o, n]) => o + n).join(' ');
  }
  const PAR_SYMBOLE = new Map(ELEMENTS.map((e) => [e.s, e]));

  // ── Formules : Ca(OH)2, CuSO4·5H2O, [Fe(CN)6]4-, SO4^2- ──
  const BAS = { '₀': 0, '₁': 1, '₂': 2, '₃': 3, '₄': 4, '₅': 5, '₆': 6, '₇': 7, '₈': 8, '₉': 9 };
  function formule(texte) {
    let s = String(texte).trim().replace(/[₀-₉]/g, (c) => BAS[c]).replace(/\((?:s|l|g|aq)\)$/i, '').replace(/−|–/g, '-'), charge = 0;
    if (!s || s.length > 200) non('formule', texte);
    const c = /^(.*?)(?:\^\{?(\d*)([+-])\}?|(\])(\d*)([+-])|([+-]))$/.exec(s);
    if (c) { s = c[1] + (c[4] || ''); charge = (+(c[2] || c[5] || 1)) * ((c[3] || c[6] || c[7]) === '-' ? -1 : 1); }
    const atomes = {};
    for (const part of s.split(/[·•*.]/)) {
      const [, k, corps] = /^(\d*)(.+)$/.exec(part) || non('formule', texte), pile = [{}];
      let i = 0;
      while (i < corps.length) {
        const r = corps.slice(i); let m;
        if ('([{'.includes(corps[i])) { pile.push({}); i++; if (pile.length > 20) non('formule', texte); }
        else if ((m = /^[)\]}](\d*)/.exec(r))) { const d = pile.pop(); if (!pile.length) non('formule', texte); for (const [e, n] of Object.entries(d)) pile.at(-1)[e] = (pile.at(-1)[e] || 0) + n * (m[1] === '' ? 1 : +m[1]); i += m[0].length; }
        else if ((m = /^([A-Z][a-z]?)(\d*)/.exec(r))) {
          let e = m[1], l = m[0].length;
          if (!PAR_SYMBOLE.has(e)) { if (e === 'D' && !m[2]) non('element', e); if (e.length === 2 && PAR_SYMBOLE.has(e[0])) non('casse', e); non('element', e); }
          pile.at(-1)[e] = (pile.at(-1)[e] || 0) + (m[2] === '' ? 1 : +m[2]); i += l;
        } else non('formule', texte);
      }
      if (pile.length !== 1) non('formule', texte);
      for (const [e, n] of Object.entries(pile[0])) atomes[e] = (atomes[e] || 0) + n * (k === '' ? 1 : +k);
    }
    if (!Object.keys(atomes).length || Object.values(atomes).some((n) => !n || n > 1e6)) non('formule', texte);
    return { atomes, charge };
  }
  const masse = (f) => Object.entries((typeof f === 'string' ? formule(f) : f).atomes).reduce((s, [e, n]) => s + n * PAR_SYMBOLE.get(e).m, 0);

  // ── Équilibrer : noyau entier de la matrice des atomes (et des charges), en fractions exactes ──
  const pgcd = (a, b) => { a = a < 0n ? -a : a; b = b < 0n ? -b : b; while (b) [a, b] = [b, a % b]; return a; };
  function noyau(M, n) {      // M : lignes d'entiers → vecteurs entiers qui annulent M
    const L = M.map((l) => l.map(BigInt)); let r = 0; const pivots = [];
    for (let c = 0; c < n && r < L.length; c++) {
      const p = L.findIndex((l, i) => i >= r && l[c] !== 0n); if (p < 0) continue;
      [L[r], L[p]] = [L[p], L[r]];
      for (let i = 0; i < L.length; i++) if (i !== r && L[i][c] !== 0n) { const a = L[r][c], b = L[i][c]; L[i] = L[i].map((x, j) => x * a - L[r][j] * b); const g = L[i].reduce(pgcd, 0n); if (g > 1n) L[i] = L[i].map((x) => x / g); }
      pivots.push(c); r++;
    }
    return [...Array(n).keys()].filter((c) => !pivots.includes(c)).map((libre) => {
      let d = 1n; pivots.forEach((c, i) => { const a = L[i][c] < 0n ? -L[i][c] : L[i][c]; d = d * a / pgcd(d, a); });
      const v = Array(n).fill(0n); v[libre] = d; pivots.forEach((c, i) => { v[c] = -L[i][libre] * d / L[i][c]; });
      const g = v.reduce(pgcd, 0n); return v.map((x) => x / g);
    });
  }
  function equilibrer(texte) {
    const cotes = String(texte).replace(/→|⟶|⇌|<=>|<->|=>|->/g, '=').split('='); if (cotes.length !== 2) non('fleche');
    const lire = (c) => c.split(/\s\+\s|\s\+(?=[A-Z([\d])|(?<=[a-zA-Z\d)\]])\+(?=[A-Z([\d])/).map((x) => x.trim()).filter(Boolean).map((x) => { const s = x.replace(/^\d+\s*(?=[A-Z([])/, ''); return { s, ...formule(s) }; });
    const g = lire(cotes[0]), d = lire(cotes[1]), T = [...g, ...d]; if (!g.length || !d.length) non('fleche'); if (T.length > 12) non('long');
    const E = [...new Set(T.flatMap((x) => Object.keys(x.atomes)))];
    for (const e of E) if (!g.some((x) => x.atomes[e]) || !d.some((x) => x.atomes[e])) non('manque', e);
    const M = E.map((e) => T.map((x, i) => (x.atomes[e] || 0) * (i < g.length ? 1 : -1)));
    if (T.some((x) => x.charge)) M.push(T.map((x, i) => x.charge * (i < g.length ? 1 : -1)));
    const N = noyau(M, T.length);
    if (!N.length) non('impossible'); if (N.length > 1) non('plusieurs');
    let v = N[0]; if (v.some((x) => x < 0n)) v = v.map((x) => -x);
    if (v.some((x) => x <= 0n)) non('impossible');
    return { gauche: g.map((x, i) => ({ ...x, n: Number(v[i]) })), droite: d.map((x, i) => ({ ...x, n: Number(v[g.length + i]) })), elements: E };
  }

  // ── pH d'un dosage : bilan des charges résolu à la dichotomie, donc juste sur toute la courbe ──
  const KE = 1e-14;
  function ph(ca, va, cb, vb, pka = null) {      // acide (ca, va) + base forte (cb, vb) ; pka null = acide fort
    const V = va + vb, A = ca * va / V, B = cb * vb / V, f = (x) => { const h = 10 ** -x; return h + B - KE / h - (pka === null ? A : A * 10 ** -pka / (10 ** -pka + h)); };
    let a = -2, b = 16; for (let i = 0; i < 80; i++) { const m = (a + b) / 2; if (f(m) > 0) a = m; else b = m; } return (a + b) / 2;
  }

  // ── Expressions : lues, jamais évaluées comme du code ──
  const FONC = { sin: Math.sin, cos: Math.cos, tan: Math.tan, asin: Math.asin, acos: Math.acos, atan: Math.atan, sinh: Math.sinh, cosh: Math.cosh, tanh: Math.tanh, exp: Math.exp, ln: Math.log, log: Math.log10, sqrt: Math.sqrt, abs: Math.abs };
  const AUTRES = { arcsin: 'asin', arccos: 'acos', arctan: 'atan', racine: 'sqrt', '√': 'sqrt', sen: 'sin', tg: 'tan' };
  function expression(texte, variables = ['x']) {
    const s = String(texte).replace(/\s+/g, ' ').replace(/(\d),(\d)/g, '$1.$2').replace(/×|·/g, '*').replace(/÷/g, '/').replace(/−|–/g, '-').replace(/\*\*/g, '^').replace(/²/g, '^2').replace(/³/g, '^3').replace(/π/g, 'pi').replace(/^\s*(?:[a-z]\s*\(\s*[a-z]\s*\)|y)\s*=/i, '').trim();
    if (!s || s.length > 300) non('expression');
    const J = []; let i = 0, m;
    while (i < s.length) {
      const r = s.slice(i);
      if (r[0] === ' ') { i++; continue; }
      if ((m = /^\d*\.?\d+(?:e[+-]?\d+)?/i.exec(r)) || (m = /^\d+\./.exec(r))) { J.push({ n: +m[0] }); i += m[0].length; continue; }
      if ((m = /^(?:[a-z]+|√)/i.exec(r))) {
        let w = m[0]; i += w.length;
        while (w) {      // « 2xsin(x) » : le plus long nom connu d'abord
          const nom = [w, ...Array.from({ length: w.length - 1 }, (_, k) => w.slice(0, w.length - 1 - k))].find((x) => variables.includes(x) || FONC[x.toLowerCase()] || AUTRES[x.toLowerCase()] || /^(pi|e)$/i.test(x));
          if (!nom) non('nom', w);
          const b = nom.toLowerCase();
          J.push(variables.includes(nom) ? { v: nom } : /^(pi|e)$/.test(b) ? { k: b } : { f: AUTRES[b] || b }); w = w.slice(nom.length);
        }
        continue;
      }
      if ('+-*/^()|'.includes(r[0])) { J.push({ o: r[0] }); i++; continue; }
      non('signe', r[0]);
    }
    let p = 0; const o = (c) => J[p]?.o === c;
    const somme = () => { let a = produit(); while (o('+') || o('-')) { const c = J[p++].o; a = [c, a, produit()]; } return a; };
    const produit = () => { let a = signe(); for (;;) { if (o('*') || o('/')) { const c = J[p++].o; a = [c, a, signe()]; } else if (J[p] && (!J[p].o || J[p].o === '(')) a = ['*', a, puissance()]; else return a; } };
    const signe = () => { if (o('-')) { p++; return ['neg', signe()]; } if (o('+')) { p++; return signe(); } return puissance(); };
    const puissance = () => { const a = atome(); if (o('^')) { p++; return ['^', a, signe()]; } return a; };
    const atome = () => {
      const t = J[p++]; if (!t) non('fin');
      if ('n' in t || t.v || t.k) return t;
      if (t.f) { if (!o('(')) return ['f', t.f, puissance()]; p++; const a = somme(); if (!o(')')) non('parenthese'); p++; return ['f', t.f, a]; }
      if (t.o === '(') { const a = somme(); if (!o(')')) non('parenthese'); p++; return a; }
      if (t.o === '|') { const a = somme(); if (!o('|')) non('parenthese'); p++; return ['f', 'abs', a]; }
      non('signe', t.o);
    };
    const A = somme(); if (p < J.length) non(o(')') ? 'parenthese' : 'signe', J[p].o || '');
    const val = (a, v) => { if (!Array.isArray(a)) return 'n' in a ? a.n : a.v ? v[a.v] : a.k === 'pi' ? Math.PI : Math.E; const [c, x, y] = a; if (c === 'f') return FONC[x](val(y, v)); if (c === 'neg') return -val(x, v); const g = val(x, v), d = val(y, v); return c === '+' ? g + d : c === '-' ? g - d : c === '*' ? g * d : c === '/' ? g / d : g ** d; };
    const PY = { asin: 'asin', ln: 'log', abs: 'Abs' };
    const py = (a) => { if (!Array.isArray(a)) return 'n' in a ? `Rational("${a.n}")` : a.v || (a.k === 'pi' ? 'pi' : 'E'); const [c, x, y] = a; if (c === 'f') return x === 'log' ? `log(${py(y)}, 10)` : `${PY[x] || x}(${py(y)})`; if (c === 'neg') return `(-${py(x)})`; return `(${py(x)}${c === '^' ? '**' : c}${py(y)})`; };
    return { val: (v) => val(A, typeof v === 'number' ? { [variables[0]]: v } : v), py: py(A) };
  }

  // ── Tableaux collés et statistiques ──
  function tableau(texte) {
    const L = String(texte).replace(/\r/g, '').split('\n').filter((l) => l.trim()); if (!L.length) non('vide');
    const sep = ['\t', ';', '|', ','].find((s) => L.filter((l) => l.includes(s)).length >= L.length * 0.8) || (L.every((l) => /\S\s+\S/.test(l.trim())) ? / +/ : '\n');
    let R = L.slice(0, 20000).map((l) => (sep === '|' ? l.replace(/^\s*\|/, '').replace(/\|\s*$/, '') : l.trim()).split(sep).map((c) => c.trim().replace(/^"(.*)"$/, '$1'))).filter((l) => !l.every((c) => /^:?-+:?$/.test(c)));
    const nb = (c) => { const t = c.replace(/[\s\u00a0\u202f]/g, ''); return t !== '' && /^[+-]?(\d+[.,]?\d*|[.,]\d+)(e[+-]?\d+)?%?$/i.test(t) ? +t.replace(',', '.').replace('%', '') : null; };
    const n = Math.max(...R.map((l) => l.length)); R = R.map((l) => [...l, ...Array(n - l.length).fill('')]);
    const titres = R[0].some((c, j) => c && nb(c) === null && R.slice(1).some((l) => nb(l[j]) !== null)) || R.length > 2 && R[0].every((c, j) => nb(c) === null && R.slice(1).every((l) => l[j] !== c)) && new Set(R[0]).size === n;
    const noms = (titres ? R[0] : R[0].map((_, j) => String.fromCharCode(65 + j % 26) + (j > 25 ? Math.floor(j / 26) : ''))).map((c, j, a) => (!c ? `${j + 1}` : a.indexOf(c) < j ? `${c} ${j + 1}` : c)), C = titres ? R.slice(1) : R;
    return { noms, lignes: C, colonnes: noms.map((nom, j) => { const v = C.map((l) => nb(l[j])), pleins = C.filter((l) => l[j] !== '').length; return { nom, nombre: pleins > 0 && v.filter((x) => x !== null).length >= pleins * 0.9, v, t: C.map((l) => l[j]) }; }) };
  }
  const tri = (v) => [...v].sort((a, b) => a - b), moy = (v) => v.reduce((s, x) => s + x, 0) / v.length;
  const quantile = (v, q) => { const t = tri(v), i = (t.length - 1) * q, a = Math.floor(i); return t[a] + (t[Math.min(a + 1, t.length - 1)] - t[a]) * (i - a); };
  const variance = (v) => (v.length > 1 ? v.reduce((s, x) => s + (x - moy(v)) ** 2, 0) / (v.length - 1) : NaN);
  function resume(v) { const m = moy(v); let s = 0; for (const x of v) s += (x - m) ** 2; const e = v.length > 1 ? Math.sqrt(s / (v.length - 1)) : NaN, t = tri(v); return { n: v.length, moyenne: m, ecart: e, min: t[0], q1: quantile(v, .25), mediane: quantile(v, .5), q3: quantile(v, .75), max: t.at(-1) }; }
  function lgamma(x) { const c = [676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7]; if (x < .5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - lgamma(1 - x); x -= 1; let a = 0.99999999999980993; c.forEach((k, i) => { a += k / (x + i + 1); }); const t = x + 7.5; return .5 * Math.log(2 * Math.PI) + (x + .5) * Math.log(t) - t + Math.log(a); }
  function beta(x, a, b) {      // fonction bêta incomplète régularisée (fraction continue)
    if (x <= 0) return 0; if (x >= 1) return 1; if (x > (a + 1) / (a + b + 2)) return 1 - beta(1 - x, b, a);
    const t = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log(1 - x)), P = 1e-300; let c = 1, d = 1 - (a + b) * x / (a + 1); d = 1 / (Math.abs(d) < P ? P : d); let h = d;
    for (let m = 1; m < 500; m++) { let n = m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)); d = 1 + n * d; c = 1 + n / c; d = 1 / (Math.abs(d) < P ? P : d); c = Math.abs(c) < P ? P : c; h *= d * c; n = -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)); d = 1 + n * d; c = 1 + n / c; d = 1 / (Math.abs(d) < P ? P : d); c = Math.abs(c) < P ? P : c; h *= d * c; if (Math.abs(d * c - 1) < 1e-14) break; }
    return t * h / a;
  }
  const student = (t, k) => beta(k / (k + t * t), k / 2, .5);      // probabilité des deux côtés
  function regression(x, y) {
    const n = x.length; if (n < 3) non('peu'); const mx = moy(x), my = moy(y); let sxx = 0, syy = 0, sxy = 0;
    for (let i = 0; i < n; i++) { sxx += (x[i] - mx) ** 2; syy += (y[i] - my) ** 2; sxy += (x[i] - mx) * (y[i] - my); }
    if (!sxx) non('constante'); const a = sxy / sxx, r = syy ? sxy / Math.sqrt(sxx * syy) : 0, t = Math.abs(r) >= 1 ? Infinity : r * Math.sqrt((n - 2) / (1 - r * r));
    return { a, b: my - a * mx, r, r2: r * r, n, p: t === Infinity ? 0 : student(t, n - 2) };
  }
  function welch(u, v) { if (u.length < 2 || v.length < 2) non('peu'); const a = variance(u) / u.length, b = variance(v) / v.length; if (!(a + b)) non('constante'); const t = (moy(u) - moy(v)) / Math.sqrt(a + b), k = (a + b) ** 2 / (a * a / (u.length - 1) + b * b / (v.length - 1)); return { t, k, p: student(t, k), ecart: moy(u) - moy(v) }; }
  const binomiale = (n, p, k) => (p <= 0 ? +(k === 0) : p >= 1 ? +(k === n) : Math.exp(lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1) + k * Math.log(p) + (n - k) * Math.log(1 - p)));

  // ── Équations différentielles (Runge-Kutta 4) ──
  function rk4(f, y, t0, t1, n) {
    const h = (t1 - t0) / n, R = [[t0, ...y]], plus = (a, b, k) => a.map((x, i) => x + b[i] * k);
    for (let i = 0; i < n; i++) { const t = t0 + i * h, a = f(t, y), b = f(t + h / 2, plus(y, a, h / 2)), c = f(t + h / 2, plus(y, b, h / 2)), d = f(t + h, plus(y, c, h)); y = y.map((x, j) => x + h / 6 * (a[j] + 2 * b[j] + 2 * c[j] + d[j])); R.push([t + h, ...y]); }
    return R;
  }

  // ── Biologie ──
  const ACIDES = 'FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG';
  function adn(texte, cadre = 0) {
    const s = String(texte).replace(/^>.*$/gm, '').replace(/[\s\d]/g, '').toUpperCase().replace(/U/g, 'T'); if (!s) non('vide'); if (s.length > 100000) non('long'); const m = /[^ATGC]/.exec(s); if (m) non('base', m[0]);
    const codon = (c) => ACIDES['TCAG'.indexOf(c[0]) * 16 + 'TCAG'.indexOf(c[1]) * 4 + 'TCAG'.indexOf(c[2])];
    const traduire = (x) => (x.match(/.{3}/g) || []).map(codon).join('');
    const debut = s.indexOf('ATG'), p = debut < 0 ? '' : traduire(s.slice(debut)), stop = p.indexOf('*');
    return { s, n: s.length, compte: { A: s.split('A').length - 1, T: s.split('T').length - 1, G: s.split('G').length - 1, C: s.split('C').length - 1 }, complement: s.replace(/./g, (c) => ({ A: 'T', T: 'A', G: 'C', C: 'G' }[c])), arn: s.replace(/T/g, 'U'), lecture: traduire(s.slice(cadre)), debut, proteine: stop < 0 ? p : p.slice(0, stop), stop: stop >= 0 };
  }
  function croiser(a, b) {
    const lire = (g) => { const s = String(g).replace(/[\s/|]/g, ''); if (!/^([A-Za-z]{2}){1,3}$/.test(s)) non('genotype'); return s.match(/../g).map((p) => { if (p[0].toLowerCase() !== p[1].toLowerCase()) non('genotype'); return p; }); };
    const A = lire(a), B = lire(b); if (A.length !== B.length || A.some((p, i) => p[0].toLowerCase() !== B[i][0].toLowerCase())) non('genes');
    const gametes = (G) => G.reduce((L, p) => L.flatMap((x) => [x + p[0], x + p[1]]), ['']);
    const ga = gametes(A), gb = gametes(B), paire = (x, y) => (x < y ? x + y : y + x), cases = ga.map((x) => gb.map((y) => [...x].map((c, i) => paire(c, y[i])).join('')));
    const compte = {}, vus = {}; cases.flat().forEach((g) => { compte[g] = (compte[g] || 0) + 1; const v = g.match(/../g).map((p) => (/[A-Z]/.test(p) ? p[0].toUpperCase() : p[0])).join(''); vus[v] = (vus[v] || 0) + 1; });
    return { ga, gb, cases, genotypes: compte, phenotypes: vus, total: cases.flat().length };
  }

  // ── Informatique ──
  const MOTS = [[/^(?:non|not|nicht|no|nao|niet|[!¬~])/i, '!'], [/^(?:xor|oux|⊕)/i, '^'], [/^(?:et|and|und|y|e|en|&&?|∧|\.|\*)/i, '&'], [/^(?:ou|or|oder|of|o|\|\|?|∨|\+)/i, '|'], [/^(?:=>|->|→|⇒)/, '>'], [/^(?:<=>|<->|⇔|==?(?!>))/, '=']];
  function logique(texte) {
    const s = String(texte).trim(); if (!s || s.length > 200) non('expression'); const J = []; let i = 0;
    while (i < s.length) {
      const r = s.slice(i); if (/^\s/.test(r)) { i++; continue; } if (/^[()]/.test(r)) { J.push(r[0]); i++; continue; } if (/^[01](?![\w])/.test(r)) { J.push({ k: +r[0] }); i++; continue; }
      const mot = /^[A-Za-z]+/.exec(r)?.[0];
      if (mot && mot.length === 1 && mot === mot.toUpperCase()) { J.push({ v: mot }); i++; continue; }      // une majuscule seule est toujours une variable
      const m = (mot ? MOTS.map(([x, c]) => [x.exec(mot), c]).find(([x]) => x && x[0].length === mot.length) : [...MOTS.slice(5), ...MOTS].map(([x, c]) => [x.exec(r), c]).find(([x]) => x)) || null;
      if (m) { J.push(m[1]); i += mot ? mot.length : m[0][0].length; continue; }
      if (mot && mot.length === 1) { J.push({ v: mot }); i++; continue; } non('signe', mot || r[0]);
    }
    const V = [...new Set(J.filter((t) => t.v).map((t) => t.v))].sort(); if (V.length > 6) non('variables'); let p = 0;
    const niveau = (ops, dessous) => () => { let a = dessous(); while (ops.includes(J[p])) { const c = J[p++]; a = [c, a, dessous()]; } return a; };
    const atome = () => { const t = J[p++]; if (t === '!') return ['!', atome()]; if (t === '(') { const a = tout(); if (J[p++] !== ')') non('parenthese'); return a; } if (!t || typeof t === 'string') non('fin'); return t; };
    const tout = niveau(['=', '>'], niveau(['|'], niveau(['^'], niveau(['&'], atome)))), A = tout(); if (p < J.length) non(J[p] === ')' ? 'parenthese' : 'signe', typeof J[p] === 'string' ? J[p] : J[p].v);
    const val = (a, v) => { if (!Array.isArray(a)) return a.v ? v[a.v] : a.k; const [c, x, y] = a; const g = val(x, v); if (c === '!') return 1 - g; const d = val(y, v); return c === '&' ? g & d : c === '|' ? g | d : c === '^' ? g ^ d : c === '>' ? (1 - g) | d : +(g === d); };
    const lignes = Array.from({ length: 2 ** V.length }, (_, n) => { const v = Object.fromEntries(V.map((x, k) => [x, (n >> (V.length - 1 - k)) & 1])); return [...V.map((x) => v[x]), val(A, v)]; });
    return { variables: V, lignes, vrais: lignes.filter((l) => l.at(-1)).length };
  }
  function trier(liste, methode) {      // → étapes : [tableau, indices regardés, rangs déjà en place]
    const a = [...liste], E = [[[...a], [], 0]]; let comparaisons = 0, echanges = 0; const note = (i, j, k) => E.push([[...a], [i, j], k]), n = a.length;
    if (methode === 'bulles') { for (let f = n - 1; f > 0; f--) { let c = false; for (let i = 0; i < f; i++) { comparaisons++; if (a[i] > a[i + 1]) { [a[i], a[i + 1]] = [a[i + 1], a[i]]; echanges++; c = true; } note(i, i + 1, 0); } if (!c) break; } }
    else if (methode === 'insertion') { for (let i = 1; i < n; i++) for (let j = i; j > 0; j--) { comparaisons++; if (a[j - 1] <= a[j]) { note(j - 1, j, 0); break; } [a[j], a[j - 1]] = [a[j - 1], a[j]]; echanges++; note(j - 1, j, 0); } }
    else if (methode === 'selection') { for (let i = 0; i < n - 1; i++) { let m = i; for (let j = i + 1; j < n; j++) { comparaisons++; if (a[j] < a[m]) m = j; note(j, m, i); } if (m !== i) { [a[i], a[m]] = [a[m], a[i]]; echanges++; } note(i, m, i + 1); } }
    else { const q = (g, d) => { if (g >= d) return; const p = a[d]; let k = g; for (let i = g; i < d; i++) { comparaisons++; if (a[i] < p) { if (i !== k) { [a[i], a[k]] = [a[k], a[i]]; echanges++; } k++; } note(i, d, 0); } if (k !== d) { [a[k], a[d]] = [a[d], a[k]]; echanges++; } note(k, d, 0); q(g, k - 1); q(k + 1, d); }; q(0, n - 1); }
    E.push([[...a], [], n]); return { etapes: E, comparaisons, echanges };
  }
  const cesar = (t, k) => String(t).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[a-z]/gi, (c) => { const b = c < 'a' ? 65 : 97; return String.fromCharCode((c.charCodeAt(0) - b + k % 26 + 26) % 26 + b); });
  function vigenere(t, cle, sens = 1) { const k = String(cle).normalize('NFD').replace(/[^a-z]/gi, '').toUpperCase(); if (!k) non('cle'); let i = 0; return String(t).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[a-z]/gi, (c) => cesar(c, sens * (k.charCodeAt(i++ % k.length) - 65))); }

  // ── Petit réseau de neurones : deux entrées, une couche cachée (tanh), une sortie ──
  function reseau(caches = 6, graine = 1) {
    let g = graine * 48271 % 2147483647; const h = () => { g = g * 48271 % 2147483647; return g / 2147483647 * 2 - 1; };
    const W = Array.from({ length: caches }, () => [h() * 1.5, h() * 1.5, h()]), S = Array.from({ length: caches + 1 }, () => h()), vW = W.map((l) => l.map(() => 0)), vS = S.map(() => 0);
    const passe = (x, y) => { const c = W.map((w) => Math.tanh(w[0] * x + w[1] * y + w[2])); return [c, 1 / (1 + Math.exp(-c.reduce((s, v, i) => s + v * S[i], S[caches])))]; };
    return { predire: (x, y) => passe(x, y)[1],
      apprendre(P, tours = 1, pas = .3) {      // P : [x, y, 0|1] ; descente de gradient avec élan → erreur moyenne
        let e = 0; for (let t = 0; t < tours; t++) { e = 0; const dW = W.map((l) => l.map(() => 0)), dS = S.map(() => 0);
          for (const [x, y, c] of P) { const [H, o] = passe(x, y), d = o - c; e -= Math.log(Math.max(1e-9, c ? o : 1 - o)); H.forEach((v, i) => { dS[i] += d * v; const k = d * S[i] * (1 - v * v); dW[i][0] += k * x; dW[i][1] += k * y; dW[i][2] += k; }); dS[caches] += d; }
          W.forEach((l, i) => l.forEach((_, j) => { vW[i][j] = .9 * vW[i][j] - pas * dW[i][j] / P.length; l[j] += vW[i][j]; })); S.forEach((_, i) => { vS[i] = .9 * vS[i] - pas * dS[i] / P.length; S[i] += vS[i]; }); }
        return e / P.length; } };
  }
  window.Sciences = { ELEMENTS, PAR_SYMBOLE, configuration, formule, masse, equilibrer, ph, expression, tableau, resume, quantile, moy, variance, regression, welch, student, binomiale, rk4, adn, croiser, logique, trier, cesar, vigenere, reseau };
})();
