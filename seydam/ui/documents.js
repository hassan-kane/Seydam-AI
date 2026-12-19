// Seydam AI — documents ouverts à côté de la conversation (Word, Markdown). La personne retouche un bloc en cliquant dedans ;
// Seydam modifie les mêmes blocs quand on le lui demande. Le serveur (documents.py) garde le fichier et toutes ses versions.
(function () {
  'use strict';
  const OUVRABLE = /\.(docx|md|markdown)$/i;
  const D = { doc: null, conv: null, compare: false, n: null, file: Promise.resolve(), pages: false, reel: false, tour: 0 };
  let orig = new WeakMap();      // texte de chaque passage affiché, pour savoir s'il a été retouché
  const pan = () => $('#docPan');
  const url = (s = '') => `/api/documents/${encodeURIComponent(D.conv)}${s}`;
  const FIXE = { image: nt('image'), objet: nt('objet'), suivi: nt('suivi des modifications'), champ: nt('champ calculé'), note: nt('note de bas de page'),
    commentaire: nt('commentaire'), saut: nt('saut de page'), fusion: nt('cellules fusionnées'), entete: nt('en-tête du fichier') };
  const ALERTE = { suivi: nt('un suivi des modifications'), commentaires: nt('des commentaires'), objets: nt('des objets intégrés'), images: nt('des images') };
  const QUOI = { cree: nt('Création'), ouvert: nt('Original'), modifie: nt('Modification'), restaure: nt('Retour à une version') };
  const NOMS = [['paragraph', nt('Texte')], ['heading:1', nt('Titre 1')], ['heading:2', nt('Titre 2')], ['heading:3', nt('Titre 3')],
    ['bullet', nt('Liste à puces')], ['numbered', nt('Liste numérotée')], ['quote', nt('Citation')]];

  // ── Markdown léger ⇄ page ── (**gras**, *italique*, `code` : mêmes règles que documents.py)
  function html(t) {
    let out = '', ouvert = '', g = false, i = false, m;
    const pousse = (x) => {       // un passage par mise en forme : rien n'est imbriqué
      const st = (g ? 'font-weight:700;' : '') + (i ? 'font-style:italic' : '');
      if (st !== ouvert) { if (ouvert) out += '</span>'; if (st) out += `<span style="${st}">`; ouvert = st; }
      out += x;
    };
    const re = /\\([\\*`_])|(`+)([\s\S]+?)\2|(\*{1,3})|\n|[^\\*`\n]+|[\s\S]/g;
    while ((m = re.exec(t || ''))) {
      if (m[1]) pousse(esc(m[1]));
      else if (m[2]) pousse(`<code>${esc(m[3])}</code>`);
      else if (m[4]) {
        const n = m[4].length, ap = t[re.lastIndex] || '', av = t[m.index - 1] || '', v = n === 1 ? [i] : n === 2 ? [g] : [g, i];
        if ((v.every(Boolean) && av.trim()) || (!v.some(Boolean) && ap.trim() && t.indexOf(m[4], re.lastIndex) > 0)) { if (n > 1) g = !g; if (n !== 2) i = !i; } else pousse(m[4]);
      } else pousse(m[0] === '\n' ? '<br>' : esc(m[0]));
    }
    return out + (ouvert ? '</span>' : '');
  }
  const echap = (t) => t.replace(/([\\*`])/g, '\\$1');
  function texte(el) {
    const bouts = [], gr = [];
    const marche = (n, g, i, c) => {
      if (n.nodeType === 3) { bouts.push([n.data.replace(/\u00a0/g, ' ').replace(/[\r\n]+/g, ' '), g, i, c]); return; }
      if (n.nodeType !== 1 || n.matches('.db-im, svg')) return;
      if (n.tagName === 'SPAN' && n.textContent === '\u2003') { bouts.push(['\t', g, i, c]); return; }   // tabulation de Word
      if (n.tagName === 'BR') { bouts.push(['\n', false, false, false]); return; }
      const fw = n.style.fontWeight, fs = n.style.fontStyle, tg = n.tagName;
      const g2 = fw ? fw === 'bold' || +fw >= 600 : g || tg === 'B' || tg === 'STRONG', i2 = fs ? fs === 'italic' : i || tg === 'I' || tg === 'EM';
      if (/^(DIV|P|LI)$/.test(tg) && bouts.length) bouts.push(['\n', false, false, false]);
      n.childNodes.forEach((x) => marche(x, g2, i2, c || tg === 'CODE'));
    };
    el.childNodes.forEach((x) => marche(x, false, false, false));
    for (const [t, g, i, c] of bouts) { const p = gr.at(-1); if (p && p[1] === g && p[2] === i && p[3] === c) p[0] += t; else gr.push([t, g, i, c]); }
    return gr.map(([t, g, i, c]) => {
      if (!t.trim() || !(g || i || c)) return echap(t);
      const co = t.trim(), a = t.slice(0, t.length - t.trimStart().length), z = t.slice(t.trimEnd().length), e = '*'.repeat((g ? 2 : 0) + (i ? 1 : 0));
      return a + e + (c && !co.includes('`') ? '`' + co + '`' : echap(co)) + e + z;
    }).join('').replace(/\n+$/, '');
  }

  // ── Affichage ──
  const modifiable = () => D.n === D.doc.cur && !D.compare && !D.pages && S.conv?.access !== 'read';
  const tableau = (rows, ce) => `<div class="db-scroll"><table dir="auto">${rows.map((r, i) => `<tr>${r.map((c) => `<${i ? 'td' : 'th'} ${ce}>${html(c)}</${i ? 'td' : 'th'}>`).join('')}</tr>`).join('')}</table></div>`;
  function bloc(b) {
    const ed = modifiable() && !b.fixe, cls = ['db', 'db-' + b.type, b.etat && 'e-' + b.etat, b.fixe && 'fixe', b.vide && 'vide'].filter(Boolean).join(' ');
    const st = [b.align && `text-align:${b.align}`, b.niveau && `margin-inline-start:${b.niveau * 22}px`].filter(Boolean).join(';');
    const at = `data-b="${b.id ?? ''}"${st ? ` style="${st}"` : ''}${b.num ? ` data-num="${b.num}"` : ''}${b.fixe ? ` title="${esc(tr('Protégé : {quoi}. Ce passage se modifie dans Word.', { quoi: tr(FIXE[b.fixe] || 'objet') }))}"` : ''}`;
    const ce = ed ? `contenteditable="true" spellcheck="true" role="textbox" aria-label="${tr('Bloc de texte')}"` : '';
    if (b.type === 'table') {
      const bt = (k, v, n) => `<button type="button" data-${k}="${v}">${v > 0 ? '+' : '−'} ${n}</button>`;
      return `${b.avant ? `<div class="db-avant">${tableau(b.avant.rows || [], '')}</div>` : ''}<div class="${cls}" ${at}>${tableau(b.rows, ce)}${ed ? `<div class="db-tab">${bt('ligne', 1, tr('ligne')) + bt('ligne', -1, tr('ligne')) + bt('col', 1, tr('colonne')) + bt('col', -1, tr('colonne'))}</div>` : ''}</div>`;
    }
    if (b.type === 'page_break') return `<div class="${cls}" ${at}><span>${tr('Saut de page')}</span></div>`;
    const tg = b.type === 'heading' ? 'h' + Math.min(b.level, 6) : b.type === 'code' ? 'pre' : b.type === 'quote' ? 'blockquote' : 'p';
    const im = b.fixe === 'image' ? `<span class="db-im">${icon('eye')} ${tr('Image')}</span>` : '';
    return `${b.avant ? `<div class="db-avant" dir="auto">${html(b.avant.text)}</div>` : ''}<${tg} class="${cls}" dir="auto" ${at} ${ce}>${im}${b.type === 'code' ? esc(b.text) : html(b.text)}</${tg}>`;
  }

  // ── Word : le vrai rendu (styles, couleurs, images, marges), découpé en pages et relié aux blocs par les signets « sdm- » ──
  let lib;
  const script = (src) => new Promise((ok, ko) => document.head.append(Object.assign(document.createElement('script'), { src, onload: ok, onerror: () => ko(new Error(src)) })));
  const charge = () => (lib ||= script('/ui/docx/jszip.min.js').then(() => script('/ui/docx/docx-preview.min.js')).catch((e) => { lib = null; throw e; }));
  async function vrai(boite) {
    const tour = ++D.tour, d = D.doc, n = D.n;
    const [r] = await Promise.all([fetch(url(`/${d.id}/view?n=${n}`)), charge()]);
    if (!r.ok) throw new Error(r.statusText);
    const tmp = document.createElement('div'); tmp.className = 'dp-mesure';     // hors de la page tant que le contenu n'est pas assaini
    try {
      await window.docx.renderAsync(await r.blob(), tmp, tmp, { className: 'dw', renderAltChunks: false, useBase64URL: true, ignoreLastRenderedPageBreak: true });
      if (tour !== D.tour || D.doc !== d) return false;
      assainir(tmp); document.body.append(tmp);
      for (const a of tmp.querySelectorAll('a')) {        // un lien du document ne s'ouvre jamais dans Seydam, ni autrement qu'en http(s) ou mailto
        const h = a.getAttribute('href') || '';
        if (/^(https?|mailto):/i.test(h)) Object.assign(a, { target: '_blank', rel: 'noopener noreferrer' }); else a.removeAttribute('href');
      }
      const ed = modifiable(), ce = (el) => { el.contentEditable = 'true'; el.spellcheck = true; el.setAttribute('role', 'textbox'); el.setAttribute('aria-label', tr('Bloc de texte')); };
      orig = new WeakMap();
      for (const s of [...tmp.querySelectorAll('[id^="sdm-"]')]) {
        const [, i, l] = s.id.split('-'), b = d.blocs.find((x) => x.id === +i), cell = l != null, el = s.closest(cell ? 'td,th' : 'p');
        s.remove();
        if (!b || !el) continue;
        const h = cell ? el.closest('table') : el;
        h.dataset.b = i; h.dataset.t = b.type; h.classList.add('dv');
        if (b.etat) h.classList.add('e-' + b.etat);
        if (b.fixe) { h.classList.add('fixe'); h.title = tr('Protégé : {quoi}. Ce passage se modifie dans Word.', { quoi: tr(FIXE[b.fixe] || 'objet') }); } else if (ed) { ce(el); orig.set(el, texte(el)); }
      }
      if (D.compare) comparaison(tmp, d.blocs);
      interligne(tmp);
      for (const x of tmp.querySelectorAll('p[class*="dw-num-"]')) { const t = -parseFloat(getComputedStyle(x).textIndent); if (t > 0) x.style.setProperty('--retrait', t + 'px'); }
      tmp.querySelectorAll('section.dw').forEach(paginer);
      const feuilles = [...tmp.querySelectorAll('section.dw')];
      feuilles.forEach((f, i) => f.querySelectorAll('[id^="sdmp-"]').forEach((m) => { const c = m.nextElementSibling; if (c) c.textContent = m.id === 'sdmp-PAGE' ? i + 1 : feuilles.length; m.remove(); }));
      boite.replaceChildren(...tmp.childNodes);
      ajuster();
      return true;
    } finally { tmp.remove(); }
  }
  // Un document ne peut ni charger une adresse distante, ni changer l'aspect du reste de Seydam
  const ailleurs = (t) => /url\(\s*["']?(?!data:|blob:)/i.test(t);
  function assainir(racine) {
    for (const s of racine.querySelectorAll('style')) {
      const f = new CSSStyleSheet(); f.replaceSync(s.textContent);
      s.textContent = [...f.cssRules].filter((r) => !ailleurs(r.cssText) && (r instanceof CSSFontFaceRule || (r instanceof CSSStyleRule && r.selectorText.split(',').every((x) => /\.dw\b|\.dw[-_]/.test(x))))).map((r) => r.cssText).join('\n');
    }
    for (const x of racine.querySelectorAll('[style]')) if (ailleurs(x.getAttribute('style'))) x.removeAttribute('style');
    for (const x of racine.querySelectorAll('[src], image, script, iframe, object, embed')) {
      const a = x.getAttribute('src') || x.getAttribute('href') || x.getAttribute('xlink:href') || '';
      if (/^(script|iframe|object|embed)$/i.test(x.tagName) || (a && !/^(data:image\/|blob:)/i.test(a))) x.remove();
    }
  }
  // Word compte l'interligne « 1,15 » sur la hauteur naturelle de la police, le navigateur sur sa taille : on corrige le rapport
  const naturel = new Map();
  function interligne(racine) {
    for (const s of racine.querySelectorAll('style')) s.textContent = s.textContent.replace(/line-height:\s*([\d.]+)\s*;/g, 'line-height: calc($1 * var(--nat, 1.17));');
    for (const x of racine.querySelectorAll('[style*="line-height"]')) if (/^[\d.]+$/.test(x.style.lineHeight)) x.style.lineHeight = `calc(${x.style.lineHeight} * var(--nat, 1.17))`;
    const sonde = document.createElement('span'); sonde.textContent = 'Hg'; sonde.style.cssText = 'position:absolute;display:block;font-size:100px;line-height:normal;min-height:0'; racine.append(sonde);
    for (const p of racine.querySelectorAll('p')) {
      const f = getComputedStyle(p.querySelector('span:not(:empty)') || p).fontFamily;
      if (!naturel.has(f)) { sonde.style.setProperty('font-family', f, 'important'); naturel.set(f, sonde.offsetHeight / 100 || 1.17); }
      p.style.setProperty('--nat', naturel.get(f));
    }
    sonde.remove();
  }
  function comparaison(racine, blocs) {
    let attente = [];
    const pose = (el, av) => { for (const b of av) { const x = document.createElement('div'); x.className = 'db-avant'; x.innerHTML = b.type === 'table' ? tableau(b.rows || [], '') : html(b.text); el ? el.before(x) : racine.querySelector('section.dw:last-of-type > article')?.append(x); } };
    for (const b of blocs) {
      if (b.etat === 'retire') { attente.push(b); continue; }
      const el = racine.querySelector(`[data-b="${b.id}"]`); if (!el) continue;
      pose(el, attente); attente = [];
      if (!b.avant) continue;
      const av = b.avant.rows, ap = b.rows;                // même tableau : seules les cellules changées sont marquées
      if (b.type === 'table' && av && av.length === ap.length && av.every((r, i) => r.length === ap[i].length)) {
        const t = [...racine.querySelectorAll(`[data-b="${b.id}"]`)]; t.forEach((x) => x.classList.remove('e-modifie'));
        t.flatMap((x) => [...x.querySelectorAll('tr')]).forEach((tr, i) => [...tr.querySelectorAll('td,th')].forEach((c, j) => {
          if (av[i]?.[j] === undefined || av[i][j] === ap[i][j]) return;
          c.classList.add('e-modifie'); const x = document.createElement('div'); x.className = 'db-avant'; x.innerHTML = html(av[i][j]); c.prepend(x);
        }));
      } else pose(el, [b.avant]);
    }
    pose(null, attente);
  }
  // Ce qui dépasse la hauteur de la feuille passe sur une nouvelle feuille, avec le même en-tête et le même pied de page
  function paginer(sec) {
    for (let k = 0; k < 400; k++) {
      const art = sec.querySelector(':scope > article'), st = getComputedStyle(sec), haut = parseFloat(st.minHeight);
      if (!art || !haut || sec.getBoundingClientRect().height <= haut + 2 || getComputedStyle(art).columnCount !== 'auto') return;
      const pied = sec.querySelector(':scope > footer'), bas = sec.getBoundingClientRect().top + haut - parseFloat(st.paddingBottom);
      const el = [...art.children], j = el.findIndex((x) => x.getBoundingClientRect().bottom > bas + 1);
      if (j < 0) return;
      let suite = el.slice(j), tete = suite[0], reste = null;
      if (tete.tagName === 'TABLE') {                      // un tableau se coupe entre deux lignes
        const lg = [...tete.querySelectorAll(':scope > tr, :scope > tbody > tr')], c = lg.findIndex((x) => x.getBoundingClientRect().bottom > bas + 1);
        if (c > 0) {
          reste = tete.cloneNode(false); const cg = tete.querySelector(':scope > colgroup'); if (cg) reste.append(cg.cloneNode(true));
          const ou = lg[c].parentNode === tete ? reste : reste.appendChild(lg[c].parentNode.cloneNode(false)); ou.append(...lg.slice(c));
        }
      }
      let p = j;
      if (!reste) while (p > 1 && el[p - 1].dataset.t === 'heading') p--;   // un titre reste avec son texte
      suite = reste ? [reste, ...el.slice(j + 1)] : el.slice(p);
      if (!reste && !p) { if (el.length < 2) return; suite = el.slice(1); }     // bloc plus haut qu'une feuille : il reste seul
      if (!suite.length) return;
      const s2 = sec.cloneNode(false), a2 = art.cloneNode(false), h = sec.querySelector(':scope > header');
      a2.append(...suite); s2.append(...[h?.cloneNode(true), a2, pied?.cloneNode(true)].filter(Boolean));
      sec.after(s2); sec = s2;
    }
  }
  function ajuster() {        // la feuille entière tient dans la largeur du panneau
    const w = pan().querySelector('.dw-wrapper'), c = pan().querySelector('.dp-corps'); if (!w || !c) return;
    const l = Math.max(...[...w.querySelectorAll('section.dw')].map((s) => parseFloat(s.style.width) ? s.offsetWidth : 0), 1);
    w.style.zoom = D.reel ? 1 : Math.min(1.25, Math.max(0.3, (c.clientWidth - 24) / l));
  }

  async function rendre() {
    const d = D.doc, p = pan();
    if (!d) return;
    const avant = p.querySelector('.dp-corps'), haut = avant?.scrollTop || 0, garde = avant?.dataset.doc === d.id && avant.querySelector('.dw-wrapper') ? [...avant.childNodes] : null, word = d.ext === '.docx', ed = modifiable();
    let num = 0;
    const bl = d.blocs.map((b) => { num = b.type !== 'numbered' ? 0 : b.etat === 'retire' ? num : num + 1; return { ...b, num }; });
    const nomV = (v) => `${tr('Version {n}', { n: v.n })} · ${tr(QUOI[v.quoi] || 'Modification')}${v.quoi === 'modifie' ? ` · ${v.par === 'seydam' ? 'Seydam' : tr('toi')}` : ''} · ${I18N.date(v.ts, { timeStyle: 'short' })}`;
    const bt = (id, t, c, x = '') => `<button type="button" class="icon-btn" id="${id}" title="${t}" aria-label="${t}" ${x}>${c}</button>`;
    const al = d.alertes.filter((a) => a !== 'images');
    p.innerHTML = `<header class="dp-tete"><span class="ft ft-${word ? 'word' : 'file'}">${icon(word ? 'word' : 'file')}</span>
        <button type="button" class="dp-nom" id="dpNom" title="${tr('Renommer')}">${esc(d.name)}</button><span class="spacer"></span><select id="dpDl" aria-label="${tr('Télécharger')}"><option value="">${tr('Télécharger')}</option><option value=".docx">Word (.docx)</option><option value=".md">Markdown (.md)</option>${d.pdf ? '<option value="pdf">PDF</option>' : ''}</select>${word && !D.pages ? `<button type="button" class="icon-btn${D.reel ? ' on' : ''}" id="dpZoom" aria-pressed="${D.reel}" title="${tr('Taille réelle')}" aria-label="${tr('Taille réelle')}">${icon('search')}</button>` : ''}${d.pdf ? `<button type="button" class="toggle-chip${D.pages ? ' on' : ''}" id="dpPages" aria-pressed="${D.pages}" title="${tr('Pages exactes, produites par Word ou LibreOffice (lecture seule)')}">${icon('book')}<span>${tr('Pages exactes')}</span></button>` : ''}${bt('dpFermer', tr('Fermer le document'), icon('x'))}</header>
      <div class="dp-barre">${ed ? `<select id="dpType" aria-label="${tr('Type de texte')}" disabled>${NOMS.map(([v, n]) => `<option value="${v}">${tr(n)}</option>`).join('')}</select>
        ${bt('dpGras', tr('Gras'), '<b>B</b>')}${bt('dpItal', tr('Italique'), '<i>I</i>')}${bt('dpPlus', tr('Ajouter un paragraphe'), icon('plus'))}${bt('dpSuppr', tr('Supprimer ce bloc'), icon('trash'), 'disabled')}` : ''}
        <span class="spacer"></span>
        ${d.versions.length > 1 ? `<button type="button" class="toggle-chip${D.compare ? ' on' : ''}" id="dpDiff" aria-pressed="${D.compare}" title="${tr('Montrer ce qui a changé depuis la version précédente')}">${icon('eye')}<span>${tr('Changements')}</span></button>
        <select id="dpVers" aria-label="${tr('Versions')}">${[...d.versions].reverse().map((v) => `<option value="${v.n}" ${v.n === D.n ? 'selected' : ''}>${esc(nomV(v))}</option>`).join('')}</select>` : ''}</div>
      ${D.n !== d.cur ? `<div class="dp-info">${tr('Ancienne version, en lecture seule.')} <button type="button" class="btn" id="dpRest">${tr('Revenir à cette version')}</button> <button type="button" class="btn ghost" id="dpCur">${tr('Voir la version actuelle')}</button></div>` : ''}
      ${D.compare && D.n === d.cur ? `<div class="dp-info">${tr('Changements surlignés.')} <button type="button" class="btn" id="dpCur">${tr('Reprendre la modification')}</button></div>` : ''}
      ${al.length ? `<div class="dp-info">${tr('Ce fichier contient {quoi}. C\'est conservé, mais ces passages se modifient dans Word.', { quoi: I18N.list(al.map((a) => tr(ALERTE[a]))) })}</div>` : ''}
      <div class="dp-corps${word ? ' vrai' : ''}" data-doc="${d.id}"></div>`;
    const corps = p.querySelector('.dp-corps');
    const simple = () => { corps.classList.remove('vrai'); corps.innerHTML = `<article class="dp-page">${bl.map(bloc).join('') || `<p class="muted">${tr('Document vide.')}</p>`}</article>`; };
    if (D.pages && d.pdf) { await exact(corps); return; }
    if (word) {
      if (garde) corps.replaceChildren(...garde); else corps.innerHTML = `<p class="muted dp-attente">${tr('Mise en page…')}</p>`;
      corps.scrollTop = haut;
      try { if (!(await vrai(corps))) return; } catch (e) { console.warn('rendu Word', e); simple(); }
    } else simple();
    corps.scrollTop = haut;
  }
  async function exact(corps) {
    corps.innerHTML = `<p class="muted dp-attente">${tr('Rendu des pages exactes…')}</p>`;
    const d = D.doc, r = await fetch(url(`/${d.id}/pdf?n=${D.n}`));
    if (D.doc !== d || !corps.isConnected) return;
    if (!r.ok) { const e = await r.json().catch(() => ({})); D.pages = false; pas(new Error(e.detail || r.statusText)); await rendre(); return; }
    const u = URL.createObjectURL(await r.blob());
    corps.innerHTML = matchMedia('(max-width: 1000px)').matches ? `<p class="dp-attente"><a class="btn primary" href="${url(`/${d.id}/pdf?n=${D.n}`)}" target="_blank" rel="noopener">${tr('Ouvrir le PDF')}</a></p>`
      : `<iframe class="dp-pdf" title="${tr('Pages exactes')}" src="${u}#toolbar=0&navpanes=0&view=FitH"></iframe>`;
    setTimeout(() => URL.revokeObjectURL(u), 60000);
  }

  async function montrer(doc) {
    const autre = D.doc?.id !== doc.id;
    D.doc = doc; D.n = doc.n;
    pan().hidden = false; $('.main').classList.add('doc-open');
    await rendre();
    if (!D.doc) return;
    if (autre) pan().querySelector('.dp-corps').scrollTop = 0;
    if (D.compare) pan().querySelector('.e-ajoute, .e-modifie, .e-retire')?.scrollIntoView({ block: 'center' });
  }
  function fermer() {
    Object.assign(D, { doc: null, conv: null, compare: false, pages: false });
    pan().hidden = true; pan().innerHTML = ''; $('.main').classList.remove('doc-open');
  }
  const pas = (e) => toast(e.message, { error: true });
  async function charger(id, n, compare = D.compare) {
    const conv = D.conv, d = await api(url(`/${id}?${n ? `n=${n}&` : ''}compare=${compare}`));
    if (D.conv !== conv) return;
    D.compare = compare; await montrer(d);
  }
  async function ouvrirEnvoi(id) {
    if (!S.conv?.id) return;
    D.conv = S.conv.id; D.compare = false;
    try { await montrer(await api(url('/open'), { json: { file: id } })); } catch (e) { pas(e); }
  }

  // ── Retouches à la main : une file, dans l'ordre ; en cas d'écart avec le serveur, on recharge ──
  function ops(liste, { focus } = {}) {
    const id = D.doc.id;
    D.file = D.file.then(async () => {
      if (D.doc?.id !== id) return;
      try {
        const d = await api(url(`/${id}/ops`), { json: { ops: liste, rev: D.doc.rev } });
        if (D.doc?.id !== id) return;
        const actif = document.activeElement?.closest?.('#docPan [data-b]')?.dataset.b;
        const structure = liste.some((o) => o.op !== 'replace' || o.rows);
        D.doc = d; D.n = d.cur;
        if (structure || !actif) await rendre();                 // simple retouche : la page n'est pas redessinée sous le curseur
        if (focus != null) viser(focus); else if (structure && actif) viser(+actif);
      } catch (e) { pas(e); if (D.doc) await charger(D.doc.id, null, false).catch(() => {}); }
    });
    return D.file;
  }
  function viser(i) {
    const el = pan().querySelector(`[data-b="${i}"]`); if (!el) return;
    (el.matches('[contenteditable]') ? el : el.querySelector('[contenteditable]'))?.focus(); el.scrollIntoView({ block: 'nearest' });
  }
  const parId = (i) => D.doc?.blocs.find((b) => b.id === +i);
  const lireTable = (el) => [...pan().querySelectorAll(`[data-b="${el.dataset.b}"] tr`)].map((r) => [...r.children].map(texte));
  function valider(el) {       // ce qui a été tapé dans ce bloc, ou rien s'il n'a pas changé
    const b = parId(el?.dataset.b); if (!b || !modifiable()) return null;
    if (el.classList.contains('dv')) {                          // rendu Word : on compare à ce qui était affiché
      const bouge = (x) => orig.has(x) && orig.get(x) !== texte(x), cases = b.type === 'table' ? [...pan().querySelectorAll(`[data-b="${b.id}"] :is(td,th)`)] : [el];
      if (!cases.some(bouge)) return null;
      const o = b.type === 'table' ? { op: 'replace', id: b.id, rows: lireTable(el) } : { op: 'replace', id: b.id, text: texte(el) };
      cases.forEach((x) => orig.set(x, texte(x)));
      return o;
    }
    if (b.type === 'table') { const rows = lireTable(el); return JSON.stringify(rows) === JSON.stringify(b.rows.map((r) => r.map(net))) ? null : { op: 'replace', id: b.id, rows }; }
    const t = b.type === 'code' ? el.innerText.replace(/\n$/, '') : texte(el);
    return t === (b.type === 'code' ? b.text : net(b.text)) ? null : { op: 'replace', id: b.id, text: t };
  }
  const net = (t) => { const p = document.createElement('p'); p.innerHTML = html(t); return texte(p); };   // même texte, écrit comme texte() l'écrit

  let dernier = null;       // dernier bloc touché : cible de la barre d'outils
  function brancher() {
    const p = pan();
    p.addEventListener('focusin', (e) => {
      const b = parId(e.target.closest('[data-b]')?.dataset.b), s = $('#dpType'); if (!b) return;
      dernier = b.id;
      if (s) { s.disabled = b.type === 'table' || b.type === 'code'; s.value = b.type === 'heading' ? 'heading:' + Math.min(b.level, 3) : b.type; $('#dpSuppr').disabled = false; }
    });
    p.addEventListener('focusout', (e) => {
      const el = e.target.closest('[data-b]'); if (!el || !el.isConnected || el.contains(e.relatedTarget)) return;
      const o = valider(el); if (o) ops([o]);
    });
    p.addEventListener('paste', (e) => {      // on colle du texte : la mise en forme d'un autre site n'entre pas dans le document
      if (!e.target.closest?.('[contenteditable]')) return;
      e.preventDefault(); document.execCommand('insertText', false, (e.clipboardData.getData('text/plain') || '').replace(/\r\n?/g, '\n'));
    });
    p.addEventListener('keydown', (e) => {
      const el = e.target.closest('[data-b]'); if (!el || !e.target.isContentEditable) return;
      const b = parId(el.dataset.b);
      if (e.key === 'Escape') { e.target.blur(); return; }
      if (!b || b.type === 'table' || b.type === 'code') return;
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        const r = document.createRange(), s = getSelection(), f = document.createElement('p'); s.deleteFromDocument();
        r.setStart(s.anchorNode, s.anchorOffset); r.setEnd(el, el.childNodes.length); f.append(r.extractContents());
        const suite = texte(f), reste = texte(el), liste = b.type === 'bullet' || b.type === 'numbered';
        if (liste && !suite && !reste) { ops([{ op: 'style', id: b.id, type: 'paragraph' }], { focus: b.id }); return; }   // Entrée sur une puce vide : fin de liste
        const o = valider(el); b.text = reste; orig.set(el, reste);
        ops([...(o ? [o] : []), { op: 'insert', after: b.id, blocks: [{ type: liste ? b.type : 'paragraph', text: suite }] }], { focus: b.id + 1 });
      } else if (e.key === 'Backspace' && !texte(el) && D.doc.blocs.length > 1) {
        e.preventDefault(); b.text = ''; orig.set(el, ''); ops([{ op: 'delete', id: b.id }], { focus: Math.max(1, b.id - 1) });
      }
    });
    p.addEventListener('mousedown', (e) => { if (e.target.closest('#dpGras, #dpItal, #dpPlus, #dpSuppr, .db-tab button')) e.preventDefault(); });   // garder la sélection
    p.addEventListener('click', async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      try {
        if (t.id === 'dpFermer') { document.activeElement?.blur?.(); await D.file; fermer(); } else if (t.id === 'dpGras') document.execCommand('bold');
        else if (t.id === 'dpItal') document.execCommand('italic');
        else if (t.id === 'dpPlus') {
          const a = parId(dernier) ? dernier : D.doc.blocs.length, el = p.querySelector(`[data-b="${a}"]`), o = el && valider(el);
          if (o && o.text != null) parId(a).text = o.text;
          ops([...(o ? [o] : []), { op: 'insert', after: a, blocks: [{ type: 'paragraph', text: '' }] }], { focus: a + 1 });
        } else if (t.id === 'dpSuppr' && parId(dernier)) {
          const i = dernier, el = p.querySelector(`[data-b="${i}"]`), o = el && valider(el); dernier = null;
          if (o) Object.assign(parId(i), o.rows ? { rows: o.rows } : { text: o.text });
          ops([{ op: 'delete', id: i }], { focus: Math.max(1, i - 1) });
        } else if (t.id === 'dpZoom') { D.reel = !D.reel; t.classList.toggle('on', D.reel); t.setAttribute('aria-pressed', D.reel); ajuster(); } else if (t.id === 'dpPages') { document.activeElement?.blur?.(); await D.file; D.pages = !D.pages; D.compare = false; await charger(D.doc.id, D.n, false); } else if (t.id === 'dpDiff') await charger(D.doc.id, D.n, !D.compare);
        else if (t.id === 'dpCur') await charger(D.doc.id, null, false);
        else if (t.id === 'dpRest') { const d = await api(url(`/${D.doc.id}/restore`), { json: { n: D.n } }); D.compare = false; await montrer(d); toast(tr('Version restaurée.')); } else if (t.id === 'dpNom') {
          const n = prompt(tr('Nom du document'), D.doc.name); if (!n?.trim()) return;
          D.doc.name = (await api(url(`/${D.doc.id}/rename`), { json: { name: n } })).name; rendre();
        } else if (t.dataset.ligne || t.dataset.col) {
          const el = t.closest('[data-b]'), rows = lireTable(el), n = +(t.dataset.ligne || t.dataset.col);
          if (t.dataset.ligne) { if (n > 0) rows.push(rows[0].map(() => '')); else if (rows.length > 1) rows.pop(); } else if (n > 0) rows.forEach((r) => r.push('')); else if (rows[0].length > 1) rows.forEach((r) => r.pop());
          parId(el.dataset.b).rows = rows;
          ops([{ op: 'replace', id: +el.dataset.b, rows }]);
        }
      } catch (er) { pas(er); }
    });
    p.addEventListener('change', async (e) => {
      try {
        if (e.target.id === 'dpVers') await charger(D.doc.id, +e.target.value);
        else if (e.target.id === 'dpType' && dernier) { const [type, l] = e.target.value.split(':'); ops([{ op: 'style', id: dernier, type, ...(l ? { level: +l } : {}) }], { focus: dernier }); } else if (e.target.id === 'dpDl' && e.target.value) {
          const v = e.target.value; e.target.value = ''; await D.file;
          Object.assign(document.createElement('a'), { href: url(v === 'pdf' ? `/${D.doc.id}/pdf?dl=true&n=${D.n}` : `/${D.doc.id}/file?vers=${v}&n=${D.n}`), download: '' }).click();
        }
      } catch (er) { pas(er); }
    });
    $('#messages').addEventListener('click', (e) => { const b = e.target.closest('[data-ouvrir-doc]'); if (b) { e.preventDefault(); ouvrirEnvoi(b.dataset.ouvrirDoc); } });
  }

  window.Documents = {
    bouton: (a) => (OUVRABLE.test(a.name || '') && a.id ? `<button type="button" class="doc-ouvrir" data-ouvrir-doc="${esc(a.id)}">${icon('pencil')} ${tr('Ouvrir à côté')}</button>` : ''),
    courant: () => (D.doc && S.conv && D.conv === S.conv.id ? D.doc.id : null),
    // avant l'envoi d'un message : la retouche en cours est enregistrée, Seydam travaille sur ce que la personne voit
    async pret() { if (pan().contains(document.activeElement)) document.activeElement.blur(); await D.file; },
    // Seydam vient de créer ou de modifier un document : on montre le résultat et ce qui a changé
    async maj(conv, ev) {
      if (!conv?.id || S.conv !== conv) return;
      D.conv = conv.id;
      try { await charger(ev.id, null, ev.n > 1); } catch (e) { pas(e); }
    },
    quitter: (conv) => { if (D.conv && D.conv !== conv?.id) fermer(); },
    html, texte,
  };
  brancher();
  if (S.conv && !S.streaming) renderMessages();      // conversation rouverte avant ce script : ses boutons « Ouvrir à côté »
  window.addEventListener('seydam:lang', () => { if (D.doc) rendre(); });
  new ResizeObserver(ajuster).observe(pan());
})();
