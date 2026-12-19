// Seydam AI — documents ouverts à côté de la conversation (Word, Markdown). La personne retouche un bloc en cliquant dedans ;
// Seydam modifie les mêmes blocs quand on le lui demande. Le serveur (documents.py) garde le fichier et toutes ses versions.
(function () {
  'use strict';
  const OUVRABLE = /\.(docx|md|markdown)$/i;
  const D = { doc: null, conv: null, compare: false, n: null, file: Promise.resolve() };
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
  const modifiable = () => D.n === D.doc.cur && !D.compare && S.conv?.access !== 'read';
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

  function rendre() {
    const d = D.doc, p = pan();
    if (!d) return;
    const haut = p.querySelector('.dp-corps')?.scrollTop || 0, word = d.ext === '.docx', ed = modifiable();
    let num = 0;
    const bl = d.blocs.map((b) => { num = b.type !== 'numbered' ? 0 : b.etat === 'retire' ? num : num + 1; return { ...b, num }; });
    const nomV = (v) => `${tr('Version {n}', { n: v.n })} · ${tr(QUOI[v.quoi] || 'Modification')}${v.quoi === 'modifie' ? ` · ${v.par === 'seydam' ? 'Seydam' : tr('toi')}` : ''} · ${I18N.date(v.ts, { timeStyle: 'short' })}`;
    const bt = (id, t, c, x = '') => `<button type="button" class="icon-btn" id="${id}" title="${t}" aria-label="${t}" ${x}>${c}</button>`;
    const al = d.alertes.filter((a) => a !== 'images');
    p.innerHTML = `<header class="dp-tete"><span class="ft ft-${word ? 'word' : 'file'}">${icon(word ? 'word' : 'file')}</span>
        <button type="button" class="dp-nom" id="dpNom" title="${tr('Renommer')}">${esc(d.name)}</button><span class="spacer"></span><select id="dpDl" aria-label="${tr('Télécharger')}"><option value="">${tr('Télécharger')}</option><option value=".docx">Word (.docx)</option><option value=".md">Markdown (.md)</option></select>${bt('dpFermer', tr('Fermer le document'), icon('x'))}</header>
      <div class="dp-barre">${ed ? `<select id="dpType" aria-label="${tr('Type de texte')}" disabled>${NOMS.map(([v, n]) => `<option value="${v}">${tr(n)}</option>`).join('')}</select>
        ${bt('dpGras', tr('Gras'), '<b>B</b>')}${bt('dpItal', tr('Italique'), '<i>I</i>')}${bt('dpPlus', tr('Ajouter un paragraphe'), icon('plus'))}${bt('dpSuppr', tr('Supprimer ce bloc'), icon('trash'), 'disabled')}` : ''}
        <span class="spacer"></span>
        ${d.versions.length > 1 ? `<button type="button" class="toggle-chip${D.compare ? ' on' : ''}" id="dpDiff" aria-pressed="${D.compare}" title="${tr('Montrer ce qui a changé depuis la version précédente')}">${icon('eye')}<span>${tr('Changements')}</span></button>
        <select id="dpVers" aria-label="${tr('Versions')}">${[...d.versions].reverse().map((v) => `<option value="${v.n}" ${v.n === D.n ? 'selected' : ''}>${esc(nomV(v))}</option>`).join('')}</select>` : ''}</div>
      ${D.n !== d.cur ? `<div class="dp-info">${tr('Ancienne version, en lecture seule.')} <button type="button" class="btn" id="dpRest">${tr('Revenir à cette version')}</button> <button type="button" class="btn ghost" id="dpCur">${tr('Voir la version actuelle')}</button></div>` : ''}
      ${D.compare && D.n === d.cur ? `<div class="dp-info">${tr('Changements surlignés.')} <button type="button" class="btn" id="dpCur">${tr('Reprendre la modification')}</button></div>` : ''}
      ${al.length ? `<div class="dp-info">${tr('Ce fichier contient {quoi}. C\'est conservé, mais ces passages se modifient dans Word.', { quoi: I18N.list(al.map((a) => tr(ALERTE[a]))) })}</div>` : ''}
      <div class="dp-corps"><article class="dp-page">${bl.map(bloc).join('') || `<p class="muted">${tr('Document vide.')}</p>`}</article></div>`;
    p.querySelector('.dp-corps').scrollTop = haut;
  }

  function montrer(doc) {
    const autre = D.doc?.id !== doc.id;
    D.doc = doc; D.n = doc.n;
    pan().hidden = false; $('.main').classList.add('doc-open');
    rendre();
    if (autre) pan().querySelector('.dp-corps').scrollTop = 0;
    if (D.compare) pan().querySelector('.e-ajoute, .e-modifie, .e-retire')?.scrollIntoView({ block: 'center' });
  }
  function fermer() {
    Object.assign(D, { doc: null, conv: null, compare: false });
    pan().hidden = true; pan().innerHTML = ''; $('.main').classList.remove('doc-open');
  }
  const pas = (e) => toast(e.message, { error: true });
  async function charger(id, n, compare = D.compare) {
    const conv = D.conv, d = await api(url(`/${id}?${n ? `n=${n}&` : ''}compare=${compare}`));
    if (D.conv !== conv) return;
    D.compare = compare; montrer(d);
  }
  async function ouvrirEnvoi(id) {
    if (!S.conv?.id) return;
    D.conv = S.conv.id; D.compare = false;
    try { montrer(await api(url('/open'), { json: { file: id } })); } catch (e) { pas(e); }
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
        if (structure || !actif) rendre();                       // simple retouche : la page n'est pas redessinée sous le curseur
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
  const lireTable = (el) => [...el.querySelectorAll('tr')].map((r) => [...r.children].map(texte));
  function valider(el) {       // ce qui a été tapé dans ce bloc, ou rien s'il n'a pas changé
    const b = parId(el?.dataset.b); if (!b || !modifiable()) return null;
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
        const o = valider(el); b.text = reste;
        ops([...(o ? [o] : []), { op: 'insert', after: b.id, blocks: [{ type: liste ? b.type : 'paragraph', text: suite }] }], { focus: b.id + 1 });
      } else if (e.key === 'Backspace' && !texte(el) && D.doc.blocs.length > 1) {
        e.preventDefault(); b.text = ''; ops([{ op: 'delete', id: b.id }], { focus: Math.max(1, b.id - 1) });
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
        } else if (t.id === 'dpDiff') await charger(D.doc.id, D.n, !D.compare);
        else if (t.id === 'dpCur') await charger(D.doc.id, null, false);
        else if (t.id === 'dpRest') { const d = await api(url(`/${D.doc.id}/restore`), { json: { n: D.n } }); D.compare = false; montrer(d); toast(tr('Version restaurée.')); } else if (t.id === 'dpNom') {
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
          Object.assign(document.createElement('a'), { href: url(`/${D.doc.id}/file?vers=${v}&n=${D.n}`), download: '' }).click();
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
})();
