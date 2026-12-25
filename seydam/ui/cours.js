// Seydam AI — Apprendre dans une discussion : ouvrir un cours, suivre son sommaire, faire ses exercices (seydam/cours.py).
(() => {
  const C = { cours: {}, brouillons: {}, retours: {}, lecon: null, apprendre: false, ouvert: null, choisir: null };
  const NIV = { debutant: nt('Débutant'), intermediaire: nt('Intermédiaire'), avance: nt('Avancé') };
  const MATIERES = [nt('Python'), nt('Mathématiques'), nt('Physique'), nt('Chimie'), nt('Statistiques'), nt('Cryptographie'), nt('Intelligence artificielle'), nt('SQL')];
  const actif = () => window.Fonctions?.active('cours') ?? true;
  const aCours = (c) => !!c?.id && (c.messages || []).some((m) => (m.tools || []).some((t) => t.cours));
  const courant = () => (S.mode === 'chat' && aCours(S.conv) ? C.cours[S.conv.id] : null);
  const lecons = (c) => c.chapitres.flatMap((h) => h.lecons);
  const suivante = (c) => { const l = lecons(c), i = l.findIndex((x) => x.n === c.courante); return l.slice(i + 1).find((x) => !x.acquise) || l.find((x) => !x.acquise && x.n !== c.courante) || null; };

  // ── données ──
  async function maj(conv) {
    if (!conv?.id) return;
    try { C.cours[conv.id] = await api('/api/cours/' + conv.id); } catch { C.cours[conv.id] = null; }
    if (S.conv === conv) { sync(); $$('.cr-ex').forEach(redessiner); if (C.cours[conv.id]?.examen?.etat === 'encours' && !$('#exDialog')?.open) window.Examen?.ouvrir(conv.id); }
  }
  /** Joint au prochain message envoyé : la leçon commencée, ou l'ouverture d'un cours. */
  function envoi() { const e = { ...(C.lecon ? { lecon: C.lecon } : {}), ...(C.apprendre ? { apprendre: true } : {}), ...(C.encore ? { exercice: true } : {}) }; C.lecon = null; C.encore = false; C.apprendre = false; return e; }
  const dire = (content) => { if (S.streaming) return toast(tr('Attends la fin de la réponse.')); send({ message: { content, attachments: [] } }); };

  // ── barre et sommaire ──
  function sync() {
    bouton();
    const chat = $('#chat'), c = courant(); let b = $('#crBarre'), p = $('#crPan');
    if (S.mode === 'chat' && aCours(S.conv) && !(S.conv.id in C.cours)) { C.cours[S.conv.id] = null; maj(S.conv); }
    chat.classList.toggle('a-cours', !!c);
    if (!c) { b?.remove(); p?.remove(); $('#crSuite')?.remove(); return; }
    if (!b) { b = document.createElement('div'); b.id = 'crBarre'; b.className = 'cr-barre'; $('#messages').before(b); b.onclick = clic; }
    if (!p) { p = document.createElement('aside'); p.id = 'crPan'; p.className = 'cr-pan'; p.setAttribute('aria-label', tr('Sommaire du cours')); chat.append(p); p.onclick = clic; }
    const large = chat.clientWidth >= 900, vu = C.ouvert ?? large;
    chat.classList.toggle('cr-large', large); chat.classList.toggle('cr-vu', vu);
    const l = lecons(c).find((x) => x.n === c.courante);
    b.innerHTML = `${icon('grad')}<b>${esc(c.matiere)}</b><span class="cr-l">${l ? `${l.n} · ${esc(l.titre)}` : tr(NIV[c.niveau])}</span><span class="spacer"></span><progress max="${c.total}" value="${c.faites}" aria-label="${tr('Progression')}"></progress><small>${c.faites}/${c.total}</small><button type="button" class="btn sm" data-cr="sommaire" aria-expanded="${vu}">${icon('book')} <span>${tr('Sommaire')}</span></button>`;
    const haut = p.scrollTop;
    p.innerHTML = avant(c) + c.chapitres.map((h, i) => `<section><h4>${i + 1}. ${esc(h.titre)}</h4>${h.lecons.map((x) => `<div class="cr-item${x.n === c.courante ? ' ici' : ''}"><button type="button" data-cr="lecon" data-n="${x.n}"><span class="cr-etat ${x.acquise ? 'ok' : x.vue ? 'vu' : ''}">${x.acquise ? icon('check') : ''}</span><span>${esc(x.titre)}</span>${x.exercices ? `<small>${x.reussis}/${x.exercices}</small>` : ''}</button>${x.vue ? `<button type="button" class="icon-btn" data-cr="faite" data-n="${x.n}" data-v="${x.acquise ? '' : 1}" title="${x.acquise ? tr('Remettre à faire') : tr('Marquer comme acquise')}">${icon(x.acquise ? 'undo' : 'check')}</button>` : ''}</div>`).join('')}</section>`).join('') + (window.Examen?.sommaireHTML(c) || '');
    p.scrollTop = haut; suite(c);
  }
  // ce qu'il vaut mieux connaître avant : chaque notion se coche, ou se revoit en quelques lignes
  function avant(c) {
    if (!c.prerequis) return `<section class="cr-avant"><button type="button" class="btn sm" data-cr="avant">${icon('info')} ${tr('Que faut-il savoir avant ?')}</button></section>`;
    if (!c.prerequis.length) return '';
    const reste = c.prerequis.filter((x) => !x.etat);
    return `<section class="cr-avant"><h4>${tr('À connaître avant')}</h4>${c.prerequis.map((x, i) => `<div class="cr-pre"><button type="button" class="cr-coche" data-cr="connu" data-i="${i}" aria-pressed="${!!x.etat}" aria-label="${tr('Je connais : {title}', { title: esc(x.titre) })}"><span class="cr-etat ${x.etat ? 'ok' : ''}">${x.etat ? icon('check') : ''}</span></button>
      <div><b>${esc(x.titre)}</b>${x.pourquoi ? `<small>${esc(x.pourquoi)}</small>` : ''}</div><button type="button" class="btn sm" data-cr="rappel" data-i="${i}">${tr('Rappel')}</button></div>`).join('')}
      ${reste.length > 1 ? `<button type="button" class="btn sm" data-cr="rappels">${icon('play')} ${tr('Tout revoir rapidement')}</button>` : ''}</section>`;
  }
  async function noter(c, l, etat) {
    try { for (const i of l) C.cours[S.conv.id] = await api(`/api/cours/${S.conv.id}/prerequis`, { json: { i, etat } }); sync(); } catch (e) { toast(e.message, { error: true }); }
  }
  function suite(c) {
    $('#crSuite')?.remove();
    const fil = $('#messages .thread'); if (!fil || S.streaming) return;
    const s = suivante(c), d = document.createElement('div'); d.id = 'crSuite'; d.className = 'cr-suite'; d.onclick = clic;
    const l = lecons(c).find((x) => x.n === c.courante);
    d.innerHTML = `${s ? `<button type="button" class="btn${!l || l.acquise ? ' primary' : ''}" data-cr="lecon" data-n="${s.n}">${icon('play')} ${l ? tr('Leçon suivante : {title}', { title: esc(s.titre) }) : tr('Commencer : {title}', { title: esc(s.titre) })}</button>` : `<p class="fine">${tr('Toutes les leçons sont acquises. Bravo !')}</p>`}${window.Examen?.boutonHTML(c) || ''}${l ? `<button type="button" class="btn" data-cr="encore">${tr('Un autre exercice')}</button>` : ''}${l?.vue && c.langue && (window.Fonctions?.active('voix') ?? true) ? `<button type="button" class="btn" data-cr="parler">${icon('chat')} ${l.pratique ? tr('Pratiquer encore en conversation') : tr('Pratiquer en conversation')}</button>${c.langue !== 'ar' ? `<button type="button" class="btn" data-cr="prononcer">${icon('mic')} ${tr('Prononciation')}</button>` : ''}` : ''}`;
    fil.append(d);
  }
  async function clic(e) {
    const b = e.target.closest('[data-cr]'); if (!b) return; const g = b.dataset.cr, c = courant();
    if (g === 'sommaire') { C.ouvert = !$('#chat').classList.contains('cr-vu'); return sync(); }
    if (g === 'encore') { if (!S.streaming) C.encore = true; return dire(tr('Donne-moi un autre exercice sur cette leçon.')); }
    if (g === 'prononcer') return Prononciation.ouvrir({ lang: c.langue, cours: S.conv.id, n: c.courante });
    if (g === 'parler') {
      if (S.streaming) return toast(tr('Attends la fin de la réponse.'));
      const l = lecons(c).find((x) => x.n === c.courante); return Voice.pratiquer({ id: S.conv.id, n: l.n, titre: l.titre, lang: c.langue, level: { debutant: 'A1', intermediaire: 'B1', avance: 'C1' }[c.niveau] || 'A2' });
    }
    if (g === 'faite') { try { C.cours[S.conv.id] = await api(`/api/cours/${S.conv.id}/lecon`, { json: { n: b.dataset.n, faite: !!b.dataset.v } }); sync(); } catch (x) { toast(x.message, { error: true }); } return; }
    if (g === 'avant') return dire(tr('Que faut-il savoir avant de suivre ce cours ? Propose-moi un rappel rapide de ce qui me manque.'));
    if (g === 'connu') { const i = +b.dataset.i; return noter(c, [i], c.prerequis[i].etat ? null : 'connu'); }
    if (g === 'rappel' || g === 'rappels') {
      if (S.streaming) return toast(tr('Attends la fin de la réponse.'));
      const l = g === 'rappel' ? [+b.dataset.i] : c.prerequis.flatMap((x, i) => (x.etat ? [] : [i]));
      const q = tr('Fais-moi un rappel rapide avant le cours : {liste}', { liste: I18N.list(l.map((i) => c.prerequis[i].titre)) });
      if (!$('#chat').classList.contains('cr-large')) C.ouvert = false;
      await noter(c, l, 'revu'); return dire(q);
    }
    if (g === 'lecon') {
      const n = b.dataset.n, i = S.conv.messages.findLastIndex((m) => m.lecon === n);
      if (!$('#chat').classList.contains('cr-large')) { C.ouvert = false; sync(); }
      if (i >= 0) { $(`#messages .msg[data-i="${i}"]`)?.scrollIntoView({ block: 'start', behavior: 'smooth' }); return; }
      if (S.streaming) return toast(tr('Attends la fin de la réponse.'));
      const l = lecons(c).find((x) => x.n === n); C.lecon = n; c.courante = n; l.vue = true;
      dire(tr('Leçon {n} : {title}', { n, title: l.titre })); const u = S.conv.messages.at(-2); if (u?.role === 'user') u.lecon = n;
    }
  }

  // ── exercices ──
  function messageHTML(m, live) {
    const ids = (m.tools || []).filter((t) => t.exercice).map((t) => t.exercice); if (!ids.length) return '';
    return ids.map((id) => (live ? `<p class="fine cr-prep">${icon('grad')} ${tr('Exercice prêt : il s\'ouvre à la fin de la réponse.')}</p>` : `<section class="cr-ex" data-ex="${id}">${exHTML(id)}</section>`)).join('');
  }
  const lire = (id) => C.cours[S.conv?.id]?.exercices[id];
  function exHTML(id) {
    const e = lire(id); if (!e) return '';
    const v = C.brouillons[id] ?? (typeof e.dernier === 'string' ? e.dernier : e.depart ?? ''), fini = e.etat === 'reussi', r = C.retours[id];
    const saisie = e.genre === 'choix' ? `<div class="cr-choix" role="radiogroup" aria-label="${esc(e.titre)}">${e.choix.map((t, i) => `<label><input type="radio" name="cr-${id}" value="${i}" ${(C.choisir?.[id] ?? e.dernier) === i ? 'checked' : ''} ${fini ? 'disabled' : ''}><span>${md(t)}</span></label>`).join('')}</div>`
      : e.genre === 'calcul' ? `<input class="cr-rep" type="text" autocomplete="off" spellcheck="false" data-sans-voix aria-label="${tr('Ta réponse')}" placeholder="${tr('Ta réponse')}" value="${esc(v)}">`
        : `<textarea class="cr-code" rows="${Math.min(18, Math.max(5, v.split('\n').length + 1))}" spellcheck="false" autocapitalize="off" data-sans-voix aria-label="${tr('Ton code')}">${esc(v)}</textarea>`;
    const dit = r?.attente ? `<p class="sub"><span class="spin"></span> ${tr('Correction…')}</p>` : r?.illisible ? `<p class="cr-dit non">${tr('Je n\'arrive pas à lire cette réponse. Écris un nombre ou une expression, par exemple 3*x^2.')}</p>`
      : fini ? `<p class="cr-dit ok">${icon('check')} ${tr('Réussi')}${e.essais > 1 ? ` · ${tr('{n} essais', { n: e.essais })}` : ''}</p>` : r && !r.reussi ? `<p class="cr-dit non">${r.resultat ? tr('Pas encore. Regarde le résultat et réessaie.') : tr('Pas encore. Réessaie.')}</p>` : '';
    return `<header>${icon(fini ? 'check' : 'pencil')}<div><b>${esc(e.titre || tr('Exercice'))}</b><small>${e.genre === 'code' ? esc(Labo?.nom(e.langue) || e.langue) : e.genre === 'calcul' ? tr('Calcul') : tr('Choix')}</small></div></header>
      <div class="md">${md(e.enonce)}</div>${saisie}${dit}${r?.resultat ? `<div class="lb-bloc">${Labo.resultatHTML(r.resultat)}</div>` : ''}
      ${C.brouillons['i' + id] && e.indice ? `<div class="cr-indice md">${md(e.indice)}</div>` : ''}${e.solution && (e.etat === 'vu' || C.brouillons['s' + id]) ? `<div class="cr-sol"><b>${tr('Solution')}</b><div class="md">${md(e.genre === 'code' ? '```' + e.langue + '\n' + e.solution + '\n```' : e.solution)}</div></div>` : ''}
      <footer>${fini && e.genre !== 'code' ? '' : `<button type="button" class="btn primary" data-ex-a="verifier" ${r?.attente ? 'disabled' : ''}>${tr('Vérifier')}</button>`}${e.indice && !fini ? `<button type="button" class="btn" data-ex-a="indice">${tr('Indice')}</button>` : ''}${fini ? (e.solution && e.genre === 'code' && !C.brouillons['s' + id] ? `<button type="button" class="btn" data-ex-a="comparer">${tr('Voir une solution')}</button>` : '') : `${e.essais ? `<button type="button" class="btn" data-ex-a="aide">${icon('chat')} ${tr('Me faire aider')}</button>` : ''}${e.essais >= 2 && e.etat !== 'vu' ? `<button type="button" class="btn ghost" data-ex-a="solution">${tr('Voir la solution')}</button>` : ''}`}</footer>`;
  }
  const redessiner = (z) => { z.innerHTML = exHTML(z.dataset.ex); };
  function reponse(z) { const e = lire(z.dataset.ex); if (e.genre === 'choix') { const c = $('input:checked', z); return c ? +c.value : null; } return $('.cr-rep,.cr-code', z).value; }
  async function agir(z, a) {
    const id = z.dataset.ex, e = lire(id), conv = S.conv; if (!e) return;
    if (a === 'indice') { C.brouillons['i' + id] = !C.brouillons['i' + id]; return redessiner(z); }
    if (a === 'comparer') { C.brouillons['s' + id] = true; return redessiner(z); }
    const rep = reponse(z);
    if (a === 'aide') {
      const r = C.retours[id]?.resultat, t = r ? r.elements.filter((x) => x.t === 'out' || x.t === 'err').map((x) => x.x).join('\n').slice(0, 1500) : '', dit = e.genre === 'choix' ? e.choix[rep] || '' : rep;
      return dire(`${tr("Je bloque sur l'exercice « {title} ». Donne-moi une piste sans la solution.", { title: e.titre })}\n\n${tr('Ma réponse')} :\n\`\`\`${e.langue || ''}\n${dit}\n\`\`\`${t ? `\n\n${tr('Résultat')} :\n\`\`\`\n${t}\n\`\`\`` : ''}`);
    }
    if (a === 'verifier' && (rep === null || rep === '')) return toast(tr("Écris d'abord ta réponse."));
    C.retours[id] = { attente: true }; redessiner(z);
    try {
      const r = await api(`/api/cours/${conv.id}/exercices/${id}`, { json: a === 'solution' ? { solution: true } : { reponse: rep } });
      C.cours[conv.id] = r.cours; C.retours[id] = a === 'solution' ? null : r;
    } catch (x) { C.retours[id] = null; toast(x.message, { error: true }); }
    if (S.conv === conv) { const n = $(`.cr-ex[data-ex="${id}"]`); if (n) redessiner(n); sync(); }
  }
  document.addEventListener('click', (e) => { const b = e.target.closest('[data-ex-a]'); if (b) agir(b.closest('.cr-ex'), b.dataset.exA); });
  document.addEventListener('input', (e) => { const z = e.target.closest?.('.cr-ex'); if (!z) return; if (e.target.type === 'radio') (C.choisir ||= {})[z.dataset.ex] = +e.target.value; else C.brouillons[z.dataset.ex] = e.target.value; });
  document.addEventListener('keydown', (e) => {
    const t = e.target; if (!t.matches?.('.cr-code,.cr-rep')) return;
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey || t.matches('.cr-rep'))) { e.preventDefault(); agir(t.closest('.cr-ex'), 'verifier'); }
    if (e.key === 'Tab' && !e.shiftKey && t.matches('.cr-code') && !t.dataset.sortir) { e.preventDefault(); t.setRangeText('    ', t.selectionStart, t.selectionEnd, 'end'); t.dispatchEvent(new Event('input', { bubbles: true })); }
    t.dataset.sortir = e.key === 'Escape' ? '1' : '';   // Échap puis Tab : quitter le champ au clavier
  });

  // ── ouvrir un cours ──
  async function dialogue() {
    let d = $('#crDialog'); if (!d) { d = document.createElement('dialog'); d.id = 'crDialog'; d.className = 'cr-dialog'; document.body.append(d); }
    let info = { cours: [], labo: [] }; try { info = await api('/api/cours'); } catch { /* hors ligne : formulaire seul */ }
    d.innerHTML = `<form method="dialog"><header><h2>${tr('Apprendre')}</h2><button type="submit" class="icon-btn" value="fermer" formnovalidate aria-label="${tr('Fermer')}">${icon('x')}</button></header>
      ${info.cours.length ? `<h3>${tr('Mes cours')}</h3><ul class="cr-mes">${info.cours.slice(0, 8).map((c) => `<li><button type="button" data-id="${c.id}"><span><b>${esc(c.matiere)}</b><small>${tr(NIV[c.niveau])}</small></span><progress max="${c.total}" value="${c.faites}"></progress><small>${c.faites}/${c.total}</small></button></li>`).join('')}</ul><h3>${tr('Nouveau cours')}</h3>` : `<p class="fine">${tr('Seydam prépare un plan complet, puis tu avances leçon par leçon, avec des exercices corrigés.')}</p>`}
      ${info.acquis?.length ? `<details class="cr-acquis"><summary>${tr('Notions acquises')} (${info.acquis.length})</summary>${window.Examen?.acquisHTML(info.acquis) || ''}</details>` : ''}<label class="fld"><span>${tr('Que veux-tu apprendre ?')}</span><input type="text" id="crMat" maxlength="80" placeholder="${tr('ex. Python, les probabilités, la chimie organique')}"></label>
      <div class="cr-puces">${MATIERES.map((m) => `<button type="button" class="chip" data-mat="${esc(tr(m))}">${esc(tr(m))}</button>`).join('')}</div>
      <fieldset class="cr-niv"><legend>${tr('Ton niveau')}</legend>${Object.entries(NIV).map(([k, l], i) => `<label><input type="radio" name="crNiv" value="${k}" ${i ? '' : 'checked'}><span>${tr(l)}</span></label>`).join('')}</fieldset>
      <label class="fld"><span>${tr('Ton but (facultatif)')}</span><input type="text" id="crBut" maxlength="200" placeholder="${tr('ex. préparer un examen, analyser des données')}"></label>
      ${info.labo.length ? '' : `<p class="fine">${tr('Sans le laboratoire (Studio → Laboratoire), les exercices de programmation ne sont pas disponibles.')}</p>`}
      <footer><button type="button" class="btn primary big" data-go>${icon('grad')} ${tr('Préparer mon cours')}</button></footer></form>`;
    d.onclick = (e) => {
      if (e.target === d) return d.close();
      const c = e.target.closest('[data-id]'); if (c) { d.close(); return openConv(c.dataset.id); }
      const m = e.target.closest('[data-mat]'); if (m) { $('#crMat').value = m.dataset.mat; return; }
      if (e.target.closest('[data-go]')) commencer(d);
    };
    d.onkeydown = (e) => { if (e.key === 'Enter' && e.target.matches('input[type=text]')) { e.preventDefault(); commencer(d); } };
    if (!d.open) d.showModal(); if (!matchMedia('(pointer: coarse)').matches) $('#crMat').focus();
  }
  function commencer(d) {
    const m = $('#crMat').value.trim(); if (!m) return $('#crMat').focus();
    const niv = $('input[name=crNiv]:checked', d).value, but = $('#crBut').value.trim(); d.close();
    if (S.mode !== 'chat') setMode('chat'); if (S.conv?.messages.length) newChat();
    C.apprendre = true; S.deep = false; renderDeep();
    dire(`${tr('Je veux apprendre : {subject}.', { subject: m })} ${tr('Mon niveau : {level}.', { level: tr(NIV[niv]) })}${but ? ` ${tr('Mon but : {goal}.', { goal: but })}` : ''}`);
  }
  function bouton() { const b = $('#coursBtn'); b.hidden = !(S.mode === 'chat' && actif() && !S.conv?.messages.length); b.onclick = dialogue; }
  new ResizeObserver(() => { if (courant()) { const c = $('#chat'); if ((c.clientWidth >= 900) !== c.classList.contains('cr-large')) sync(); } }).observe($('#chat'));
  const aller = (n) => $(`#messages .msg[data-i="${S.conv?.messages.findLastIndex((m) => m.lecon === n)}"]`)?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  window.Cours = { maj, aller, envoi, sync, messageHTML, bouton, dialogue, C };
  bouton();
})();
