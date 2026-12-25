// Seydam AI — documents ouverts à côté de la conversation (Word, PowerPoint avec diapos.js, Markdown). La personne retouche un bloc en cliquant dedans ;
// Seydam modifie les mêmes blocs quand on le lui demande. Le serveur (documents.py) garde le fichier et toutes ses versions.
(function () {
  'use strict';
  const OUVRABLE = /\.(docx|xlsx|pptx|odt|ods|odp|pdf|md|markdown)$/i;
  const D = { doc: null, conv: null, compare: false, n: null, file: Promise.resolve(), pages: false, reel: false, tour: 0 };
  let orig = new WeakMap();      // texte de chaque passage affiché, pour savoir s'il a été retouché
  const pan = () => $('#docPan');
  const url = (s = '') => `/api/documents/${encodeURIComponent(D.conv)}${s}`;
  const FIXE = { image: nt('image'), objet: nt('objet'), suivi: nt('suivi des modifications'), champ: nt('champ calculé'), note: nt('note de bas de page'),
    commentaire: nt('commentaire'), saut: nt('saut de page'), fusion: nt('cellules fusionnées'), entete: nt('en-tête du fichier') };
  const ALERTE = { notes: nt('des notes de bas de page'), coupe: nt('les dernières lignes, trop nombreuses'), suivi: nt('un suivi des modifications'), commentaires: nt('des commentaires'), objets: nt('des objets intégrés'), images: nt('des images'), animations: nt('des animations'), macros: nt('des macros'), controles: nt('des contrôles ou des segments'), formes: nt('des formes dessinées'), graphiques: nt('des graphiques récents') };
  let diapos = null;             // présentation ouverte : diapos.js
  const estDiapos = () => D.doc?.ext === '.pptx';
  let classeur = null;           // classeur ouvert : tableur.js
  const estClasseur = () => D.doc?.ext === '.xlsx';
  let lecteur = null;            // PDF ouvert : lecteur.js
  const estPdf = () => D.doc?.ext === '.pdf';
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
    return `${b.avant ? `<div class="db-avant" dir="auto">${html(b.avant.text)}</div>` : ''}<${tg} class="${cls}" dir="auto" ${at} ${ce}>${im}${b.type === 'code' ? esc(b.text) : html(b.text)}</${tg}>${b.type === 'code' && window.Diagrammes?.est(b.lang) ? Diagrammes.bloc(b.text) : ''}`;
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
        const [, i, l, co] = s.id.split('-'), b = d.blocs.find((x) => x.id === +i), cell = l != null, el = s.closest(cell ? 'td,th' : 'p');
        s.remove();
        if (!b || !el) continue;
        const h = cell ? el.closest('table') : el;
        h.dataset.b = i; h.dataset.t = b.type; h.classList.add('dv'); if (cell) { el.dataset.l = l; el.dataset.c = co; }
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
    const avant = p.querySelector('.dp-corps'), haut = avant?.scrollTop || 0, garde = avant?.dataset.doc === d.id && avant.querySelector('.dw-wrapper, .ds-liste') ? [...avant.childNodes] : null, word = d.ext === '.docx', pp = d.ext === '.pptx', xl = d.ext === '.xlsx', pf = d.ext === '.pdf', ed = modifiable();
    let num = 0;
    const bl = d.blocs.map((b) => { num = b.type !== 'numbered' ? 0 : b.etat === 'retire' ? num : num + 1; return { ...b, num }; });
    const nomV = (v) => `${tr('Version {n}', { n: v.n })} · ${tr(QUOI[v.quoi] || 'Modification')}${v.quoi === 'modifie' ? ` · ${v.par === 'seydam' ? 'Seydam' : tr('toi')}` : ''} · ${I18N.date(v.ts, { timeStyle: 'short' })}`;
    const bt = (id, t, c, x = '') => `<button type="button" class="icon-btn" id="${id}" title="${t}" aria-label="${t}" ${x}>${c}</button>`;
    const al = d.alertes.filter((a) => a !== 'images');
    p.innerHTML = `<header class="dp-tete"><span class="ft ft-${word ? 'word' : pp ? 'slides' : xl ? 'sheet' : 'file'}">${icon(word ? 'word' : pp ? 'slides' : xl ? 'sheet' : 'file')}</span>
        <button type="button" class="dp-nom" id="dpNom" title="${tr('Renommer')}">${esc(d.name)}</button><span class="spacer"></span><select id="dpDl" aria-label="${tr('Télécharger')}"><option value="">${tr('Télécharger')}</option>${pp ? '<option value=".pptx">PowerPoint (.pptx)</option>' : xl ? `<option value=".xlsx">Excel (.xlsx)</option><option value=".csv">${tr('Feuille affichée (.csv)')}</option>` : ''}<option value=".docx">Word (.docx)</option>${pf ? '' : `<option value="${pp ? '.odp' : xl ? '.ods' : '.odt'}">OpenDocument (${pp ? '.odp' : xl ? '.ods' : '.odt'})</option>`}<option value=".md">Markdown (.md)</option>${d.pdf ? '<option value="pdf">PDF</option>' : ''}</select>${word && !D.pages ? `<button type="button" class="icon-btn${D.reel ? ' on' : ''}" id="dpZoom" aria-pressed="${D.reel}" title="${tr('Taille réelle')}" aria-label="${tr('Taille réelle')}">${icon('search')}</button>` : ''}${d.pdf && !pf ? `<button type="button" class="toggle-chip${D.pages ? ' on' : ''}" id="dpPages" aria-pressed="${D.pages}" title="${tr('Pages exactes, produites par Word, PowerPoint ou LibreOffice (lecture seule)')}">${icon('book')}<span>${tr('Pages exactes')}</span></button>` : ''}${bt('dpFermer', tr('Fermer le document'), icon('x'))}</header>
      <div class="dp-barre">${ed && pp ? `<span class="muted">${d.page.diapos.length > 1 ? tr('{n} diapositives', { n: d.page.diapos.length }) : tr('{n} diapositive', { n: 1 })}</span>${bt('dpSuppr', tr('Supprimer ce bloc'), icon('trash'), 'disabled')}` : xl || pf ? '' : ed ? `<select id="dpType" aria-label="${tr('Type de texte')}" disabled>${NOMS.map(([v, n]) => `<option value="${v}">${tr(n)}</option>`).join('')}</select>
        ${word ? '' : bt('dpGras', tr('Gras'), '<b>B</b>') + bt('dpItal', tr('Italique'), '<i>I</i>')}${bt('dpPlus', tr('Ajouter un paragraphe'), icon('plus'))}${bt('dpSuppr', tr('Supprimer ce bloc'), icon('trash'), 'disabled')}` : ''}
        ${ed && (word || pp || xl) && window.Charte?.existe() ? `<button type="button" class="toggle-chip" id="dpCharte" title="${tr('Mettre ce document aux couleurs, polices et logo de la charte')}">${icon('palette')}<span>${tr('Charte')}</span></button>` : ''}
        <span class="spacer"></span>
        ${d.versions.length > 1 ? `<button type="button" class="toggle-chip${D.compare ? ' on' : ''}" id="dpDiff" aria-pressed="${D.compare}" title="${tr('Montrer ce qui a changé depuis la version précédente')}">${icon('eye')}<span>${tr('Changements')}</span></button>
        <select id="dpVers" aria-label="${tr('Versions')}">${[...d.versions].reverse().map((v) => `<option value="${v.n}" ${v.n === D.n ? 'selected' : ''}>${esc(nomV(v))}</option>`).join('')}</select>` : ''}</div>
      ${pf ? lecteur.barre() : ed && (word || pp || xl) ? Forme.barre(d) : ''}
      ${D.n !== d.cur ? `<div class="dp-info">${tr('Ancienne version, en lecture seule.')} <button type="button" class="btn" id="dpRest">${tr('Revenir à cette version')}</button> <button type="button" class="btn ghost" id="dpCur">${tr('Voir la version actuelle')}</button></div>` : ''}
      ${D.compare && D.n === d.cur ? `<div class="dp-info">${tr('Changements surlignés.')} <button type="button" class="btn" id="dpCur">${tr('Reprendre la modification')}</button></div>` : ''}
      ${d.origine ? `<div class="dp-info">${tr('Copie de travail d\'un fichier OpenDocument, qui reste intact. Pour enregistrer dans ce format : Télécharger, puis OpenDocument.')}${d.origine.perdu.length ? ` ${tr('Dans cette copie, sont absents ou simplifiés : {quoi}.', { quoi: I18N.list(d.origine.perdu.map((a) => tr(ALERTE[a]))) })}` : ''}</div>` : ''}
      ${al.length ? `<div class="dp-info">${pf ? (al.includes('signe') ? tr('Ce PDF est signé électroniquement : le modifier casserait la signature. Il s\'affiche en lecture seule.') : tr('L\'auteur de ce PDF a interdit les modifications : il s\'affiche en lecture seule.')) : xl ? tr('Ce classeur contient {quoi}, que Seydam ne saurait pas garder : il s\'affiche ici, mais se modifie dans Excel.', { quoi: I18N.list(al.map((a) => tr(ALERTE[a]))) }) : pp ? tr('Ce fichier contient {quoi}. C\'est conservé, mais cela se modifie dans PowerPoint.', { quoi: I18N.list(al.map((a) => tr(ALERTE[a]))) }) : tr('Ce fichier contient {quoi}. C\'est conservé, mais ces passages se modifient dans Word.', { quoi: I18N.list(al.map((a) => tr(ALERTE[a]))) })}</div>` : ''}
      <div class="dp-corps${word ? ' vrai' : pp ? ' diapos' : xl && !(D.pages && d.pdf) ? ' classeur' : pf ? ' lecteur' : ''}" data-doc="${d.id}"></div>`;
    Forme.remettre();
    const corps = p.querySelector('.dp-corps');
    const simple = () => { corps.classList.remove('vrai'); corps.innerHTML = `<article class="dp-page">${bl.map(bloc).join('') || `<p class="muted">${tr('Document vide.')}</p>`}</article>`; };
    if (D.pages && d.pdf) { await exact(corps); return; }
    if (xl) { classeur.montrer(corps); return; }
    if (pf) { await lecteur.montrer(corps, haut); return; }
    if (word || pp) {
      if (garde) corps.replaceChildren(...garde); else corps.innerHTML = `<p class="muted dp-attente">${tr('Mise en page…')}</p>`;
      corps.scrollTop = haut;
      try { if (!(await (pp ? diapos.montrer(corps) : vrai(corps)))) return; } catch (e) { console.warn('rendu', e); if (pp) corps.innerHTML = `<p class="muted dp-attente">${tr('Cette présentation ne peut pas être affichée ici.')}</p>`; else simple(); }
    } else simple();
    corps.scrollTop = haut;
  }
  async function exact(corps) {
    corps.innerHTML = `<p class="muted dp-attente">${tr('Rendu des pages exactes…')}</p>`;
    const d = D.doc, r = await fetch(url(`/${d.id}/pdf?n=${D.n}`));
    if (D.doc !== d || !corps.isConnected) return;
    if (!r.ok) { const e = await r.json().catch(() => ({})); D.pages = false; pas(new Error(e.detail || r.statusText)); await rendre(); return; }
    const u = URL.createObjectURL(await r.blob());
    corps.innerHTML = $('.main').classList.contains('doc-etroit') ? `<p class="dp-attente"><a class="btn primary" href="${url(`/${d.id}/pdf?n=${D.n}`)}" target="_blank" rel="noopener">${tr('Ouvrir le PDF')}</a></p>`
      : `<iframe class="dp-pdf" title="${tr('Pages exactes')}" src="${u}#toolbar=0&navpanes=0&view=FitH"></iframe>`;
    setTimeout(() => URL.revokeObjectURL(u), 60000);
  }

  async function montrer(doc) {
    const autre = D.doc?.id !== doc.id;
    D.doc = doc; D.n = doc.n;
    if (doc.ext !== '.md') await window.Charte?.charger();
    window.IDE?.fermerDock?.(); window.Navigateur?.fermerDock?.();   // un seul panneau à côté de la conversation
    pan().hidden = false; $('.main').classList.add('doc-open');
    await rendre();
    if (!D.doc) return;
    if (autre) pan().querySelector('.dp-corps').scrollTop = 0;
    if (D.compare) pan().querySelector('.e-ajoute, .e-modifie, .e-retire')?.scrollIntoView({ block: 'center' });
  }
  function fermer() {
    diapos?.quitter(); classeur?.quitter(); lecteur?.quitter();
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
        const structure = liste.some((o) => o.op !== 'replace' || o.rows), forme = liste.some((o) => o.op === 'format');
        D.doc = d; D.n = d.cur;
        if (structure || !actif || estDiapos()) { const g = estClasseur() && pan().querySelector('.tb-vue')?.contains(document.activeElement); await rendre(); if (g) pan().querySelector('.tb-vue')?.focus({ preventScroll: true }); }                 // simple retouche : la page n'est pas redessinée sous le curseur
        if (estClasseur()) return; if (forme) Forme.replacer(); else if (focus != null) viser(focus); else if (structure && actif) viser(+actif);
      } catch (e) { pas(e); if (D.doc) await charger(D.doc.id, null, false).catch(() => {}); }
    });
    return D.file;
  }
  function viser(i) {
    if (estDiapos()) { pan().contains(document.activeElement) && document.activeElement.matches('input, select, textarea') || diapos.ecrire(i); return; }
    const el = pan().querySelector(`[data-b="${i}"]`); if (!el) return;
    (el.matches('[contenteditable]') ? el : el.querySelector('[contenteditable]'))?.focus(); el.scrollIntoView({ block: 'nearest' });
  }
  const parId = (i) => D.doc?.blocs.find((b) => b.id === +i);
  const lireTable = (el) => [...pan().querySelectorAll(`[data-b="${el.dataset.b}"] tr`)].map((r) => [...r.children].map(texte));
  function valider(el) {       // ce qui a été tapé dans ce bloc, ou rien s'il n'a pas changé
    const b = parId(el?.dataset.b); if (!b || !modifiable()) return null;
    if (el.classList.contains('dv')) {                          // rendu Word ou PowerPoint : on compare à ce qui était affiché
      const bouge = (x) => orig.has(x) && orig.get(x) !== texte(x), cases = b.type === 'table' ? [...pan().querySelectorAll(`[data-b="${b.id}"] :is(td,th)`)] : [el];
      if (!cases.some(bouge)) return null;
      const net2 = (t) => (estDiapos() ? t.replace(/⏎/g, '\v') : t), o = b.type === 'table' ? { op: 'replace', id: b.id, rows: lireTable(el).map((r) => r.map(net2)) } : { op: 'replace', id: b.id, text: net2(texte(el)) };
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
      if (estDiapos()) return;            // clavier d'une diapositive : diapos.js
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
        } else if (t.id === 'dpSuppr' && estDiapos()) { const i = diapos.choisie(); if (i) { diapos.fermer(); ops([{ op: 'delete', id: i }]); } } else if (t.id === 'dpSuppr' && parId(dernier)) {
          const i = dernier, el = p.querySelector(`[data-b="${i}"]`), o = el && valider(el); dernier = null;
          if (o) Object.assign(parId(i), o.rows ? { rows: o.rows } : { text: o.text });
          ops([{ op: 'delete', id: i }], { focus: Math.max(1, i - 1) });
        } else if (t.id === 'dpZoom') { D.reel = !D.reel; t.classList.toggle('on', D.reel); t.setAttribute('aria-pressed', D.reel); ajuster(); } else if (t.id === 'dpCharte') { if (estDiapos()) diapos.fermer(); ops([{ op: 'charte' }]); } else if (t.id === 'dpPages') { document.activeElement?.blur?.(); await D.file; D.pages = !D.pages; D.compare = false; await charger(D.doc.id, D.n, false); } else if (t.id === 'dpDiff') await charger(D.doc.id, D.n, !D.compare);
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
          Object.assign(document.createElement('a'), { href: url(v === 'pdf' ? `/${D.doc.id}/pdf?dl=true&n=${D.n}` : `/${D.doc.id}/file?vers=${v}&n=${D.n}${v === '.csv' ? '&feuille=' + encodeURIComponent(classeur.feuille()) : ''}`), download: '' }).click();
        }
      } catch (er) { pas(er); }
    });
    $('#messages').addEventListener('click', (e) => { const b = e.target.closest('[data-ouvrir-doc]'); if (b) { e.preventDefault(); ouvrirEnvoi(b.dataset.ouvrirDoc); } });
  }

  // ── Mise en forme (Word, PowerPoint) : police, taille, couleurs, alignement, page ──
  const Forme = (() => {
    let s = null;                       // dernière sélection dans la feuille : { id, l, c, de, a }
    const POLICES = ['Aptos', 'Arial', 'Calibri', 'Cambria', 'Candara', 'Century Gothic', 'Consolas', 'Courier New', 'Franklin Gothic', 'Garamond', 'Georgia', 'Helvetica', 'Segoe UI', 'Tahoma', 'Times New Roman', 'Trebuchet MS', 'Verdana'];
    const SUR = [['none', nt('Aucun surlignage')], ['yellow', nt('Jaune')], ['green', nt('Vert')], ['cyan', nt('Bleu clair')], ['pink', nt('Rose')], ['gray', nt('Gris')]];
    const ALI = [['left', nt('Aligner à gauche'), 'M3 6h18M3 12h10M3 18h14'], ['center', nt('Centrer'), 'M3 6h18M7 12h10M5 18h14'], ['right', nt('Aligner à droite'), 'M3 6h18M11 12h10M7 18h14'], ['justify', nt('Justifier'), 'M3 6h18M3 12h18M3 18h18']];
    const etat = { cible: 'ici', ouvert: false };
    const svg = (d) => `<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="${d}"/></svg>`;
    const b = (id, t, c, x = '') => `<button type="button" class="icon-btn" id="${id}" title="${t}" aria-label="${t}" ${x}>${c}</button>`;
    const nb = (id, t, v, min, max, pas2) => `<label>${t}<input type="number" id="${id}" value="${v ?? ''}" min="${min}" max="${max}" step="${pas2}"></label>`;
    const num = (v) => Math.round(v * 100) / 100;

    function barre(d) {
      const pg = d.page || {}, pp = d.ext === '.pptx', ali = (l) => l.map(([v, n, t]) => `<button type="button" class="icon-btn" data-al="${v}" title="${tr(n)}" aria-label="${tr(n)}">${svg(t)}</button>`).join('');
      if (d.ext === '.xlsx') return classeur.barre(POLICES, ali(ALI.slice(0, 3)));
      return `<div class="dp-forme" role="toolbar" aria-label="${tr('Mise en forme')}">
        <select id="fmPol" aria-label="${tr('Police')}" title="${tr('Police')}"><option value="" hidden>${tr('Police')}</option>${POLICES.map((p) => `<option style="font-family:'${p}'">${p}</option>`).join('')}</select>
        <input type="number" id="fmTaille" min="4" max="200" step="0.5" aria-label="${tr('Taille')}" title="${tr('Taille')}">
        ${b('fmB', tr('Gras'), '<b>B</b>')}${b('fmI', tr('Italique'), '<i>I</i>')}${b('fmU', tr('Souligné'), '<u>U</u>')}${b('fmS', tr('Barré'), '<s>S</s>')}
        <label class="fm-coul" title="${tr('Couleur du texte')}"><span>A</span><input type="color" id="fmCoul" aria-label="${tr('Couleur du texte')}"></label>
        ${pp ? '' : `<select id="fmSur" aria-label="${tr('Surlignage')}" title="${tr('Surlignage')}"><option value="" hidden>${tr('Surlignage')}</option>${SUR.map(([v, n]) => `<option value="${v}">${tr(n)}</option>`).join('')}</select>`}
        ${ali(ALI)}
        <select id="fmLigne" aria-label="${tr('Interligne')}" title="${tr('Interligne')}"><option value="" hidden>${tr('Interligne')}</option>${[1, 1.15, 1.5, 2, 2.5].map((v) => `<option value="${v}">${I18N.number ? I18N.number(v) : v}</option>`).join('')}</select>
        <button type="button" class="toggle-chip${etat.ouvert ? ' on' : ''}" id="fmPlus" aria-expanded="${etat.ouvert}" title="${tr('Paramètres')}" aria-label="${tr('Paramètres')}">${icon('sliders')}<span>${tr('Paramètres')}</span></button>
      </div>
      <div class="dp-regl" id="fmRegl" ${etat.ouvert ? '' : 'hidden'}>
        <fieldset><legend>${tr('Appliquer la mise en forme à')}</legend><select id="fmCible" aria-label="${tr('Appliquer la mise en forme à')}">
          <option value="ici">${pp ? tr('La sélection ou le bloc') : tr('La sélection ou le paragraphe')}</option><option value="type">${tr('Tous les blocs du même type')}</option><option value="tout">${pp ? tr('Toute la présentation') : tr('Tout le document')}</option></select>
          <button type="button" class="btn ghost" id="fmVide">${tr('Effacer la mise en forme')}</button></fieldset>
        <fieldset><legend>${tr('Paragraphe')}</legend>${nb('fmAvant', tr('Espace avant (pt)'), '', 0, 200, 1)}${nb('fmApres', tr('Espace après (pt)'), '', 0, 200, 1)}${pp ? '' : nb('fmRetrait', tr('Retrait (cm)'), '', 0, 15, 0.25)}
          <label id="fmFondL" hidden>${pp ? tr('Fond du bloc ou de la cellule') : tr('Fond de la cellule')}<input type="color" id="fmFond" value="#ffffff"></label></fieldset>
        ${pp ? '' : `<fieldset><legend>${tr('Page')}</legend><label>${tr('Format')}<select id="pgSize">${pg.size ? '' : `<option value="">${tr('Personnalisé')}</option>`}${['A4', 'A3', 'A5', 'Letter', 'Legal'].map((v) => `<option ${v === pg.size ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
          <label>${tr('Orientation')}<select id="pgOrient"><option value="portrait">${tr('Portrait')}</option><option value="landscape" ${pg.orientation === 'landscape' ? 'selected' : ''}>${tr('Paysage')}</option></select></label>
          ${nb('pgTop', tr('Marge haut (cm)'), pg.top, 0, 10, 0.1)}${nb('pgBottom', tr('Marge bas (cm)'), pg.bottom, 0, 10, 0.1)}${nb('pgLeft', tr('Marge gauche (cm)'), pg.left, 0, 10, 0.1)}${nb('pgRight', tr('Marge droite (cm)'), pg.right, 0, 10, 0.1)}</fieldset>`}
      </div>`;
    }

    const zone = (n) => (n?.nodeType === 1 ? n : n?.parentElement)?.closest?.('#docPan .dv[contenteditable], #docPan .dv [contenteditable]');
    function place(el, n, o) {          // position dans le texte du bloc, comme documents.py la compte
      const r = document.createRange(); r.setStart(el, 0); r.setEnd(n, o);
      let k = 0; const va = (x) => { if (x.nodeType === 3) k += x.data.length; else if (x.tagName === 'BR') k++; else x.childNodes.forEach(va); }; va(r.cloneContents()); return k;
    }
    function point(el, k) {
      const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT); let n, fin = [el, el.childNodes.length];
      while ((n = w.nextNode())) {
        if (n.nodeType === 3) { if (k <= n.data.length) return [n, k]; k -= n.data.length; fin = [n, n.data.length]; } else if (n.tagName === 'BR') { if (!k) return [n.parentNode, [...n.parentNode.childNodes].indexOf(n)]; k--; }
      }
      return fin;
    }
    function lire(e) {                   // la barre montre la mise en forme de l'endroit où l'on est
      if (e?.target?.nodeType === 1) return;       // curseur d'un champ de la barre, pas de la feuille
      const g = getSelection(); if (!g.rangeCount || !D.doc || D.doc.ext === '.md') return;
      const r = g.getRangeAt(0), el = zone(r.startContainer);
      if (!el || zone(r.endContainer) !== el) return;
      pan().querySelectorAll('.choisi').forEach((x) => x.classList.remove('choisi'));
      s = { id: +el.closest('[data-b]').dataset.b, l: el.dataset.l, c: el.dataset.c, de: place(el, r.startContainer, r.startOffset), a: place(el, r.endContainer, r.endOffset), ecrit: true };
      const n = r.startContainer.nodeType === 3 ? r.startContainer : point(el, s.de)[0]; montre(n.nodeType === 3 ? n.parentElement : n, el);
    }
    function montre(x, el) {
      if (!$('#fmPol')) return;
      const c = getComputedStyle(x), p = getComputedStyle(x.closest('p') || el), pol = c.fontFamily.split(',')[0].replace(/["']/g, '').trim(), sel = $('#fmPol');
      if (pol && ![...sel.options].some((o) => o.value === pol)) sel.add(new Option(pol, pol));
      sel.value = pol; $('#fmTaille').value = Math.round(parseFloat(c.fontSize) * 1.5) / 2;
      const rgb = (c.color.match(/\d+/g) || [0, 0, 0]).slice(0, 3).map((v) => (+v).toString(16).padStart(2, '0')).join('');
      $('#fmCoul').value = '#' + rgb; $('#fmCoul').previousElementSibling.style.borderColor = '#' + rgb;
      const on = (id, v) => { $(id).classList.toggle('on', v); $(id).setAttribute('aria-pressed', v); };
      on('#fmB', +c.fontWeight >= 600); on('#fmI', c.fontStyle === 'italic'); on('#fmU', /underline/.test(c.textDecorationLine)); on('#fmS', /line-through/.test(c.textDecorationLine));
      const al = { start: 'left', end: 'right' }[p.textAlign] || p.textAlign;
      pan().querySelectorAll('[data-al]').forEach((y) => { y.classList.toggle('on', y.dataset.al === al); y.setAttribute('aria-pressed', y.dataset.al === al); });
      const pt = (v) => num(parseFloat(v) * 0.75) || 0;
      $('#fmAvant').value = pt(p.marginTop); $('#fmApres').value = pt(p.marginBottom); if ($('#fmRetrait')) $('#fmRetrait').value = num((parseFloat(p.marginInlineStart) || 0) / 96 * 2.54);
      $('#fmFondL').hidden = !estDiapos() && !el.matches('td,th'); if ($('#fmSur')) $('#fmSur').value = ''; $('#fmLigne').value = '';
    }
    const PASSAGE = ['font', 'size', 'color', 'highlight', 'bold', 'italic', 'underline', 'strike'];
    function mettre(pr) {
      if (estClasseur()) { classeur.mettre(pr); return; }
      const c = etat.cible, bl = s && parId(s.id); let o;
      if (c === 'tout') o = { op: 'format', all: true, ...pr };
      else if (!bl) { toast(tr('Clique d\'abord dans le texte à mettre en forme.')); return; } else if (c === 'type' && bl.type !== 'table') o = { op: 'format', type: bl.type, ...(bl.level ? { level: bl.level } : {}), ...pr };
      else o = { op: 'format', id: bl.id, ...(bl.type === 'table' && c === 'ici' && s.l != null ? { row: +s.l, col: +s.c } : {}), ...(c === 'ici' && s.a > s.de && Object.keys(pr).every((k) => PASSAGE.includes(k)) ? { from: s.de, to: s.a } : {}), ...pr };
      const el = bl && pan().querySelector(`[data-b="${bl.id}"]`), t = el && el.matches('.dv') && !bl.fixe ? valider(el) : null;
      ops([...(t ? [t] : []), o]);
    }
    function replacer() {               // la feuille vient d'être refaite : on retrouve la sélection
      if (!s) return;
      if (estDiapos()) { if (!s.ecrit) { diapos.choisir(s.id); return; } const g0 = { ...s }; diapos.ecrire(s.id); s = g0; }
      const h = [...pan().querySelectorAll(`[data-b="${s.id}"]`)], el = s.l != null ? h.map((x) => x.querySelector(`[data-l="${s.l}"][data-c="${s.c}"]`)).find(Boolean) : h[0];
      if (!el) return;
      if (!el.isContentEditable) { choisir(el); return; }
      el.focus({ preventScroll: true }); const g = getSelection(), r = document.createRange(); r.setStart(...point(el, s.de)); r.setEnd(...point(el, s.a)); g.removeAllRanges(); g.addRange(r);
    }
    function choisir(el) {              // image ou passage protégé : on ne l'écrit pas, mais on peut l'aligner
      pan().querySelectorAll('.choisi').forEach((x) => x.classList.remove('choisi')); el.classList.add('choisi');
      s = { id: +el.dataset.b, de: 0, a: 0 }; dernier = s.id; montre(el.querySelector('span') || el, el);
    }
    function brancherForme() {
      document.addEventListener('selectionchange', lire);
      const p = pan(), on = (x) => x.classList.contains('on');
      p.addEventListener('mousedown', (e) => { if (e.target.closest('.dp-forme button')) e.preventDefault(); });
      p.addEventListener('click', (e) => {
        const f = e.target.closest('.dv.fixe'); if (f && modifiable() && f.tagName === 'P') choisir(f);
        const t = e.target.closest('button'); if (!t) return;
        const k = { fmB: 'bold', fmI: 'italic', fmU: 'underline', fmS: 'strike' }[t.id];
        if (k) mettre({ [k]: !on(t) }); else if (t.dataset.al) mettre({ align: t.dataset.al }); else if (t.id === 'fmVide') mettre({ clear: true });
        else if (t.id === 'fmPlus') { etat.ouvert = !etat.ouvert; $('#fmRegl').hidden = !etat.ouvert; t.classList.toggle('on', etat.ouvert); t.setAttribute('aria-expanded', etat.ouvert); }
      });
      p.addEventListener('keydown', (e) => {
        if (estClasseur()) return;          // clavier d'un classeur : tableur.js
        const k = { b: 'bold', i: 'italic', u: 'underline' }[e.key.toLowerCase()];
        if ((e.ctrlKey || e.metaKey) && !e.altKey && k && zone(e.target)) { e.preventDefault(); lire(); mettre({ [k]: !on($({ bold: '#fmB', italic: '#fmI', underline: '#fmU' }[k])) }); }
        if (e.key === 'Enter' && e.target.matches('.dp-forme input, .dp-regl input')) e.target.blur();
      });
      p.addEventListener('change', (e) => {
        const t = e.target, v = t.value; if (!t.matches('.dp-forme *, .dp-regl *')) return;
        const pg = { pgSize: 'size', pgOrient: 'orientation', pgTop: 'top', pgBottom: 'bottom', pgLeft: 'left', pgRight: 'right' }[t.id];
        const k = { fmPol: 'font', fmCoul: 'color', fmSur: 'highlight', fmFond: 'fill' }[t.id], n = { fmTaille: 'size', fmLigne: 'line', fmAvant: 'before', fmApres: 'after', fmRetrait: 'indent' }[t.id];
        if (t.id === 'fmCible') etat.cible = v; else if (v === '') return; else if (pg) ops([{ op: 'page', [pg]: t.type === 'number' ? +v : v }]); else if (k) mettre({ [k]: v }); else if (n) mettre({ [n]: +v });
      });
    }
    function cible(id, el, x) {          // bloc de diapositive choisi sans être en écriture
      s = { id, de: 0, a: 0 }; dernier = id; const sup = $('#dpSuppr'); if (sup) sup.disabled = false;
      if (x) montre(x, el); else if ($('#fmFondL')) $('#fmFondL').hidden = false;
    }
    return { barre, replacer, cible, brancher: brancherForme, remettre: () => { const c = $('#fmCible'); if (c) c.value = etat.cible; } };
  })();

  window.Documents = {
    bouton: (a) => (OUVRABLE.test(a.name || '') && a.id ? `<button type="button" class="doc-ouvrir" data-ouvrir-doc="${esc(a.id)}">${icon('pencil')} ${tr('Ouvrir à côté')}</button>` : ''),
    courant: () => (D.doc && S.conv && D.conv === S.conv.id ? D.doc.id : null),
    // avant l'envoi d'un message : la retouche en cours est enregistrée, Seydam travaille sur ce que la personne voit
    async pret() { if (estClasseur()) classeur.pret(); if (estPdf()) lecteur.pret(); if (pan().contains(document.activeElement)) document.activeElement.blur(); await D.file; },
    // Seydam vient de créer ou de modifier un document : on montre le résultat et ce qui a changé
    async maj(conv, ev) {
      if (!conv?.id || S.conv !== conv) return;
      if ($('.main').classList.contains('ide-split')) return;   // éditeur ou navigateur ouvert : on ne lui prend pas la place, « Ouvrir à côté » reste dans la réponse
      D.conv = conv.id;
      try { await charger(ev.id, null, ev.n > 1); } catch (e) { pas(e); }
    },
    fermer: () => { if (D.doc) { if (pan().contains(document.activeElement)) document.activeElement.blur(); fermer(); } },
    quitter: (conv) => { if (D.conv && D.conv !== conv?.id) fermer(); },
    html, texte,
  };
  diapos = window.Diapos({ D, pan, url, ops, parId, html, tableau, modifiable, texte, orig: () => orig, cible: Forme.cible });
  classeur = window.Tableur({ D, pan, ops, modifiable });
  lecteur = window.LecteurPdf({ D, pan, url, ops, modifiable });
  brancher(); Forme.brancher(); diapos.brancher(); classeur.brancher(); lecteur.brancher();
  if (S.conv && !S.streaming) renderMessages();      // conversation rouverte avant ce script : ses boutons « Ouvrir à côté »
  window.addEventListener('seydam:lang', () => { if (D.doc) rendre(); });
  new ResizeObserver(([e]) => $('.main').classList.toggle('doc-etroit', e.contentRect.width < 860)).observe($('.main'));
  new ResizeObserver(() => { ajuster(); diapos.ajuster(); classeur.ajuster(); lecteur.ajuster(); }).observe(pan());
})();
