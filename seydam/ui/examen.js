// Seydam AI — Examen de fin de cours (seydam/examen.py) et notions acquises. Le serveur tient le temps, l'ordre des questions et le verdict.
(() => {
  const X = { cid: null, e: null, minuteur: 0, suivi: 0, fin: 0, dehors: false, occupe: false, dit: '', quitter: false, plus: false, flux: null, mic: null, morceaux: [], calcul: false };
  const NIV = { debutant: nt('Débutant'), intermediaire: nt('Intermédiaire'), avance: nt('Avancé') };
  const boite = () => $('#exDialog');
  const enCours = () => boite()?.open && X.e?.etat === 'encours';
  const duree = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  const dateDe = (s) => new Date(s * 1000).toLocaleDateString(I18N.lang, { day: 'numeric', month: 'long', year: 'numeric' });

  // ── entrées : fin du sommaire, fin du fil ──
  function sommaireHTML(c) {
    const x = c.examen || {}, reste = c.total - c.faites;
    return `<section class="ex-som"><h4>${tr('Examen final')}</h4><button type="button" class="btn sm${x.ouvert && !x.reussi ? ' primary' : ''}" data-ex-ouvrir ${reste && !x.reussi ? 'disabled' : ''}>${icon(x.reussi ? 'check' : 'grad')} ${x.reussi ? tr('Examen réussi') : x.etat === 'prepare' ? tr('En préparation…') : tr("Passer l'examen")}</button>
      ${reste && !x.reussi ? `<p class="fine">${tr("S'ouvre quand toutes les leçons sont acquises. Leçons restantes : {n}", { n: reste })}</p>` : ''}</section>`;
  }
  const oralAPasser = (c) => !!(c.examen?.reussi && c.langue && !c.examen.oral);
  const boutonHTML = (c) => (c.faites >= c.total ? `<button type="button" class="btn${c.examen?.reussi && !oralAPasser(c) ? '' : ' primary'}" data-ex-ouvrir>${icon('grad')} ${oralAPasser(c) ? tr("Passer l'épreuve orale") : c.examen?.reussi ? tr("Voir le résultat de l'examen") : tr("Passer l'examen final")}</button>` : '');

  // ── fenêtre ──
  async function ouvrir(cid = S.conv?.id) {
    if (!cid) return;
    let d = boite();
    if (!d) {
      d = document.createElement('dialog'); d.id = 'exDialog'; d.className = 'ex-dialog'; document.body.append(d);
      d.addEventListener('click', clic); d.addEventListener('cancel', (e) => { e.preventDefault(); if (X.e?.etat === 'encours') { X.quitter = true; dessiner(); } else fermer(); });
      for (const t of ['copy', 'cut', 'paste', 'drop', 'dragstart', 'contextmenu']) d.addEventListener(t, (e) => { if (X.e?.etat !== 'encours') return; e.preventDefault(); if (t === 'paste' || t === 'drop') { X.dit = tr("Coller est désactivé pendant l'examen."); message(); } });
      d.addEventListener('keydown', touche);
    }
    Object.assign(X, { cid, e: null, dit: '', quitter: false });
    d.innerHTML = `<p class="sub"><span class="spin"></span> ${tr('Chargement…')}</p>`; if (!d.open) d.showModal();
    try { recevoir(await api(`/api/cours/${cid}/examen`)); } catch (x) { d.innerHTML = `<p>${esc(x.message)}</p><footer><button type="button" class="btn" data-x="fermer">${tr('Fermer')}</button></footer>`; }
  }
  function fermer() { lacher(); clearTimeout(X.suivi); clearInterval(X.minuteur); boite()?.close(); if (S.conv?.id === X.cid) window.Cours?.maj(S.conv); }
  async function agir(action, plus = {}) {
    if (X.occupe) return; X.occupe = true;
    try { recevoir(await api(`/api/cours/${X.cid}/examen`, { json: { action, ...plus } })); } catch (x) { X.dit = x.message; message(); } finally { X.occupe = false; }
  }
  function recevoir(e) {
    const change = e.etat !== 'encours' || X.e?.question?.id !== e.question?.id;
    X.e = e; clearTimeout(X.suivi);
    if (e.dit === 'illisible') X.dit = tr("Je n'arrive pas à lire cette réponse. Écris un nombre ou une expression, par exemple 3*x^2.");
    else if (e.dit === 'retard') X.dit = tr("Le temps de la question précédente était écoulé : elle n'a pas compté.");
    else if (e.dit === 'silence') X.dit = tr("Je n'ai rien entendu. Rapproche-toi du micro et recommence.");
    else if (e.dit === 'langue') X.dit = tr("J'ai entendu une autre langue. Recommence dans la langue du cours.");
    else if (change) X.dit = '';
    if (e.etat !== 'encours') lacher();
    if (e.etat === 'encours') X.fin = performance.now() + e.reste * 1000;
    if (change) dessiner(); else message();
    clearInterval(X.minuteur);
    if (e.etat === 'encours') { X.minuteur = setInterval(temps, 500); temps(); }
    if (e.etat === 'prepare' || e.etat === 'correction') X.suivi = setTimeout(async () => { if (boite()?.open) try { recevoir(await api(`/api/cours/${X.cid}/examen`)); } catch { X.suivi = setTimeout(() => ouvrir(X.cid), 5000); } }, 1500);
  }
  const message = () => { const p = $('#exDit'); if (p) { p.textContent = X.dit; p.hidden = !X.dit; } };
  function temps() {
    const s = Math.max(0, Math.round((X.fin - performance.now()) / 1000)), t = $('#exTemps'); if (!t) return;
    t.textContent = duree(s); t.classList.toggle('peu', s <= 15);
    if (!s && !X.calcul) { clearInterval(X.minuteur); envoyer(); }
  }
  function reponse() { const q = X.e.question; if (q.genre === 'choix') { const c = $('#exDialog input:checked'); return c ? +c.value : null; } return $('#exRep')?.value ?? null; }
  const envoyer = () => (X.mic ? finir() : agir('repondre', { id: X.e.question.id, reponse: reponse() }));

  // ── épreuve orale : la page envoie le son, le serveur l'écoute et passe à la suite ──
  const parle = (q) => q?.genre === 'lire' || q?.genre === 'parler';
  const ouvrirMicro = async () => { if (!X.flux?.active) X.flux = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, autoGainControl: true } }); };
  const couper = () => { const m = X.mic; X.mic = null; if (m) { m.proc.onaudioprocess = null; m.proc.disconnect(); m.taux = m.ac.sampleRate; m.ac.close(); } return m; };
  const lacher = () => { couper(); X.flux?.getTracks().forEach((t) => t.stop()); X.flux = null; if (X.e?.oral?.actif) Player.stop(); };
  const poser = () => { const q = X.e.question; if (q.genre === 'parler') { Player.stop(); Player.audio(); Player.enqueue(q.enonce, X.e.oral.langue); } };
  async function enregistrer() {
    if (DICT.on) dictClose(); Player.stop(); await ouvrirMicro();
    const ac = new AudioContext(); X.morceaux = [];
    X.mic = { ac, proc: micGraph(ac, ac.createMediaStreamSource(X.flux), (brut) => X.morceaux.push(new Float32Array(brut))) }; boutons();
  }
  async function finir() {
    const m = couper(), q = X.e.question, wav = m && encodeWav(X.morceaux, m.taux); X.morceaux = [];
    if (!wav) { X.dit = tr("Je n'ai rien entendu. Rapproche-toi du micro et recommence."); message(); boutons(); if (X.fin <= performance.now()) agir('repondre', { id: q.id, reponse: null }); return; }
    X.calcul = true; X.dit = ''; message(); boutons();
    try {
      const r = await fetch(`/api/cours/${X.cid}/examen/oral?id=${encodeURIComponent(q.id)}`, { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: wav }), j = await r.json();
      if (!r.ok) throw new Error(I18N.err(j.code, j.vars, j.detail) || j.detail);
      X.calcul = false; recevoir(j);
    } catch (x) { X.calcul = false; X.dit = x.message; message(); }
    boutons();
  }
  const microHTML = () => `<button type="button" class="btn primary big${X.mic ? ' rec' : ''}" data-x="parler" ${X.calcul ? 'disabled' : ''}>${X.calcul ? '<span class="spin"></span>' : icon('mic')} ${X.calcul ? tr('Seydam écoute…') : X.mic ? tr('J\'ai fini') : tr('Parler')}</button><button type="button" class="btn" data-x="passer" ${X.calcul || X.mic ? 'disabled' : ''}>${tr('Passer')}</button>`;
  const boutons = () => { const z = $('#exMicro'); if (z) z.innerHTML = microHTML(); };
  const oralQuestion = (q, o) => (q.genre === 'lire' ? `<p>${tr('Lis cette phrase à voix haute.')}</p><p class="ex-phrase" dir="auto" lang="${o.langue}">${esc(q.enonce)}</p>`
    : o.voix ? `<p>${tr('Écoute la question, puis réponds par une phrase.')}</p><button type="button" class="btn" data-x="ecouter">${icon('volume')} ${tr('Écouter la question')}</button><details><summary>${tr('Lire la question')}</summary><p class="ex-phrase" dir="auto" lang="${o.langue}">${esc(q.enonce)}</p></details>`
      : `<p>${tr('Réponds à cette question par une phrase, à voix haute.')}</p><p class="ex-phrase" dir="auto" lang="${o.langue}">${esc(q.enonce)}</p>`);
  function oralHTML(e) {
    const o = e.oral; if (!o || !e.reussi) return '';
    const d = o.dernier, arret = !d?.arret ? '' : d.arret === 'juge' ? tr("Le modèle n'a pas pu juger tes réponses. Cet essai ne compte pas : recommence quand tu veux.") : d.arret === 'sorties' ? tr("L'essai s'est arrêté à la troisième sortie de la page.") : tr("Tu as arrêté l'essai avant la fin.");
    return `<section class="ex-oral"><h3>${icon(o.reussi ? 'check' : 'mic')} ${o.reussi ? tr('Épreuve orale réussie') : tr('Épreuve orale')}</h3>
      ${o.reussi ? '' : `<p>${tr("Lis trois phrases, puis réponds à trois questions. Il en faut deux sur trois dans chaque partie. On vérifie que tu te fais comprendre, pas ton accent.")}</p>`}
      ${arret ? `<p class="ex-alerte">${arret}</p>` : d ? `<p>${tr('Lecture : {a} sur {n} · Réponses : {b} sur {m}', { a: d.lu, n: o.lire, b: d.dit, m: o.parler })}</p>` : ''}
      ${d?.lignes?.length ? `<details><summary>${tr('Voir la correction')}</summary>${d.lignes.map((l) => `<div class="ex-ligne ${l.juste ? 'ok' : 'non'}"><b dir="auto">${icon(l.juste ? 'check' : 'x')} ${esc(l.enonce)}</b><p><small>${tr("Ce que j'ai entendu")}</small> <span dir="auto">${l.donnee ? esc(l.donnee) : tr('Sans réponse')}</span></p>${l.correction ? `<p><small>${tr('Mieux dit')}</small> <span dir="auto">${esc(l.correction)}</span></p>` : ''}</div>`).join('')}</details>` : ''}
      ${o.reussi ? '' : o.manque ? `<p class="ex-alerte">${o.manque === 'voix' ? tr('La voix est désactivée dans Réglages → Fonctions.') : tr("La dictée n'est pas installée (Réglages → Voix).")}</p>`
        : `<button type="button" class="btn primary" data-x="oral" ${o.prochain ? 'disabled' : ''}>${icon('mic')} ${d ? tr("Refaire l'épreuve orale") : tr("Préparer l'épreuve orale")}</button>${o.prochain ? ` <span class="fine">${tr('Possible dans {n} min', { n: Math.ceil(o.prochain / 60) })}</span>` : ''}`}</section>`;
  }
  const oralRegles = () => `<p>${tr("Lis trois phrases, puis réponds à trois questions. Il en faut deux sur trois dans chaque partie. On vérifie que tu te fais comprendre, pas ton accent.")}</p>
      <ul class="ex-regles"><li>${icon('mic')}<span>${tr("Mets-toi au calme. Seydam demande le micro au début, puis tu appuies sur « Parler » pour chaque réponse.")}</span></li>
        <li>${icon('shield')}<span>${tr("Ta voix est transcrite sur l'ordinateur de Seydam et n'est pas gardée. Le texte de tes réponses est jugé par le modèle choisi dans la discussion.")}</span></li>
        <li>${icon('clock')}<span>${tr('Une question à la fois, avec un temps limité, sans retour en arrière.')}</span></li>
        <li>${icon('eye')}<span>${tr("Reste sur cette page : à la troisième sortie, l'essai s'arrête.")}</span></li></ul>`;

  function dessiner() {
    const d = boite(), e = X.e; if (!d) return;
    const tete = (t, sous = '') => `<header><span class="ex-ic">${icon('grad')}</span><div><h2>${t}</h2>${sous ? `<p class="fine">${sous}</p>` : ''}</div>${e.etat === 'encours' ? '' : `<button type="button" class="icon-btn" data-x="fermer" aria-label="${tr('Fermer')}">${icon('x')}</button>`}</header>`;
    const dit = `<p id="exDit" class="ex-dit" role="status" ${X.dit ? '' : 'hidden'}>${esc(X.dit)}</p>`;
    d.classList.toggle('passe', e.etat === 'encours');
    if (e.etat === 'encours') {
      const q = e.question;
      if (X.quitter) { d.innerHTML = `${tete(tr("Arrêter l'examen ?"))}<p>${tr("Cet essai ne validera rien et il faudra attendre dix minutes avant le suivant. Le temps continue de passer.")}</p><footer><button type="button" class="btn primary" data-x="rester">${tr("Continuer l'examen")}</button><button type="button" class="btn danger" data-x="abandonner">${tr('Arrêter')}</button></footer>`; return; }
      d.innerHTML = `<div class="ex-barre"><b>${tr('Question {n} sur {total}', { n: e.i + 1, total: e.total })}</b><progress max="${e.total}" value="${e.i}"></progress><time id="exTemps" role="timer"></time></div>
        ${parle(q) ? oralQuestion(q, e.oral) : `<div class="md ex-q">${md(q.enonce)}</div>`}
        ${parle(q) ? '' : q.genre === 'choix' ? `<div class="cr-choix" role="radiogroup">${q.choix.map((t, i) => `<label><input type="radio" name="exChoix" value="${i}"><span>${md(t)}</span></label>`).join('')}</div>`
          : q.genre === 'calcul' ? `<input id="exRep" class="cr-rep" type="text" autocomplete="off" spellcheck="false" data-sans-voix aria-label="${tr('Ta réponse')}" placeholder="${tr('Ta réponse')}">`
            : `<textarea id="exRep" class="cr-code" rows="12" spellcheck="false" autocapitalize="off" autocomplete="off" data-sans-voix aria-label="${tr('Ton code')}">${esc(q.depart || '')}</textarea><div id="exSortie"></div>`}
        ${dit}<footer>${parle(q) ? `<span id="exMicro" class="ex-micro">${microHTML()}</span>` : `<button type="button" class="btn primary" data-x="repondre">${e.i + 1 === e.total ? tr('Terminer') : tr('Valider et continuer')}</button>`}${q.genre === 'code' ? `<button type="button" class="btn" data-x="executer">${icon('play')} ${tr('Exécuter')}</button>` : ''}<span class="spacer"></span><button type="button" class="btn ghost" data-x="quitter">${tr('Arrêter')}</button></footer>
        ${e.sorties ? `<p class="ex-alerte">${tr("Sorties de l'examen : {n}. À la troisième, l'essai s'arrête.", { n: e.sorties })}</p>` : ''}`;
      ($('#exRep') || $('#exDialog input') || $('#exMicro button'))?.focus({ preventScroll: true });
      if (parle(q) && e.oral.voix && X.pose !== q.id) { X.pose = q.id; poser(); }
      return;
    }
    if (e.etat === 'correction') { d.innerHTML = `${tete(tr('Seydam corrige ton épreuve'))}<p class="sub"><span class="spin"></span> ${tr('Encore quelques secondes…')}</p>`; return; }
    if (e.etat === 'prepare' && e.oral?.actif) { d.innerHTML = `${tete(tr("Seydam prépare ton épreuve orale"))}<p class="sub"><span class="spin"></span> ${tr('Encore quelques secondes…')}</p>${dit}<footer><button type="button" class="btn" data-x="abandonner">${tr('Annuler')}</button></footer>`; return; }
    if (e.etat === 'prepare') { d.innerHTML = `${tete(tr("Seydam prépare ton examen"))}<p>${tr("Chaque question est nouvelle et vérifiée deux fois. Tu peux fermer cette fenêtre, la préparation continue.")}</p><progress class="ex-long" max="${e.total}" value="${e.faites}"></progress><p class="fine">${e.faites}/${e.total}</p>${dit}<footer><button type="button" class="btn" data-x="abandonner">${tr('Annuler')}</button></footer>`; return; }
    if (!e.oral?.actif && (e.reussi || (e.dernier && !e.etat))) { d.innerHTML = tete(e.reussi ? tr('Cours acquis. Bravo !') : tr('Résultat de ton examen')) + bilanHTML(e) + oralHTML(e) + dit; return; }
    const pret = e.etat === 'pret';
    const aOral = !!e.oral?.actif;
    d.innerHTML = `${tete(aOral ? tr('Épreuve orale') : e.rattrapage ? tr('Rattrapage') : tr('Examen final'), pret ? tr('{n} questions, {m} minutes au plus', { n: e.total, m: Math.max(1, e.minutes) }) : aOral ? '' : tr('Notions vérifiées : {n}', { n: e.notions }))}
      ${e.etat === 'echec' ? `<p class="ex-alerte">${e.manquent?.length ? tr("Seydam n'a pas trouvé de question fiable pour : {liste}. Réessaie, ou choisis un modèle plus capable.", { liste: esc(I18N.list(e.manquent)) }) : tr("La préparation s'est arrêtée. Réessaie.")}</p>` : ''}
      ${aOral ? oralRegles() : `<p>${tr("Toutes les notions du cours sont vérifiées. Quand elles sont toutes validées, le cours rejoint tes notions acquises.")}</p>
      <ul class="ex-regles"><li>${icon('clock')}<span>${tr('Une question à la fois, avec un temps limité, sans retour en arrière.')}</span></li>
        <li>${icon('shield')}<span>${tr("Seydam ne répond à aucune question pendant l'examen, sur aucun de tes appareils.")}</span></li>
        <li>${icon('eye')}<span>${tr("Reste sur cette page : à la troisième sortie, l'essai s'arrête. Copier et coller sont désactivés.")}</span></li>
        <li>${icon('info')}<span>${tr("Ni caméra ni micro : seules les sorties sont comptées. Un autre appareil ne se voit pas : l'examen vaut ce que vaut ton honnêteté.")}</span></li></ul>`}
      ${pret ? `<label class="im-coche"><input type="checkbox" id="exPlus" ${X.plus ? 'checked' : ''}> <span>${tr("J'ai besoin de plus de temps")}<small>${tr("Le temps est doublé et c'est indiqué dans le résultat.")}</small></span></label>` : ''}${dit}
      <footer>${pret ? `<button type="button" class="btn primary big" data-x="commencer">${icon('play')} ${tr('Commencer')}</button><button type="button" class="btn" data-x="abandonner">${tr('Annuler')}</button>` : `<button type="button" class="btn primary big" data-x="${aOral ? 'oral' : 'preparer'}">${aOral ? tr("Préparer l'épreuve orale") : tr('Préparer mon examen')}</button>`}</footer>`;
  }
  function bilanHTML(e) {
    const b = e.dernier; if (!b) return '';
    const arret = b.arret === 'sorties' ? tr("L'essai s'est arrêté à la troisième sortie de la page.") : b.arret ? tr("Tu as arrêté l'essai avant la fin.") : '';
    return `<div class="ex-note"><b>${b.score} %</b><div><span>${tr('des notions du cours sont validées')}</span><small>${tr('Bonnes réponses : {n} sur {total}', { n: b.justes, total: b.total })} · ${tr("Sorties : {n}", { n: b.sorties })}${b.plus ? ` · ${tr('temps doublé')}` : ''}</small></div></div>
      ${arret ? `<p class="ex-alerte">${arret}</p>` : ''}
      ${b.aRevoir.length ? `<h3>${tr('À revoir')}</h3><ul class="ex-revoir">${b.aRevoir.map((x) => `<li><span>${esc(x.titre)}</span><button type="button" class="btn sm" data-x="revoir" data-n="${x.n}">${tr('Relire')}</button></li>`).join('')}</ul>` : `<p>${tr('Ce cours est ajouté à tes notions acquises. Tu les retrouves dans Réglages, onglet Compte.')}</p>`}
      ${b.lignes.length ? `<details><summary>${tr('Voir la correction')}</summary>${b.lignes.map((l) => `<div class="ex-ligne ${l.juste ? 'ok' : 'non'}"><b>${icon(l.juste ? 'check' : 'x')} ${esc(l.titre)}</b><div class="md">${md(l.enonce)}</div><p><small>${tr('Ta réponse')}</small> ${l.donnee ? (l.genre === 'code' ? `<pre>${esc(l.donnee)}</pre>` : esc(l.donnee)) : tr('aucune')}</p>${l.juste ? '' : `<div class="md"><small>${tr('Solution')}</small> ${l.reponse ? `<b>${esc(l.reponse)}</b> ` : ''}${md(l.genre === 'code' ? '```' + (l.langue || '') + '\n' + l.solution + '\n```' : l.solution)}</div>`}</div>`).join('')}</details>` : ''}
      ${e.reussi ? '' : `<footer><button type="button" class="btn primary" data-x="preparer" ${e.prochain ? 'disabled' : ''}>${e.rattrapage ? tr('Préparer le rattrapage') : tr("Repasser l'examen")}</button>${e.prochain ? `<span class="fine">${tr('Possible dans {n} min', { n: Math.ceil(e.prochain / 60) })}</span>` : ''}</footer>`}`;
  }
  async function clic(ev) {
    const b = ev.target.closest('[data-x]'); if (!b) return; const a = b.dataset.x;
    if (a === 'fermer') return fermer();
    if (a === 'quitter' || a === 'rester') { X.quitter = a === 'quitter'; const v = X.quitter ? (X.garde = reponse()) : X.garde; dessiner(); if (!X.quitter) { const r = $('#exRep'); if (r) r.value = v ?? ''; else if (v != null) { const c = $(`#exDialog input[value="${v}"]`); if (c) c.checked = true; } } return temps(); }
    if (a === 'repondre') { const r = reponse(); if (r === null || r === '') { X.dit = tr("Écris d'abord ta réponse."); return message(); } b.disabled = true; await envoyer(); if (b.isConnected) b.disabled = false; return; }
    if (a === 'executer') { b.disabled = true; try { const r = await Labo.lancer(X.e.question.langue, reponse()); const z = $('#exSortie'); if (z) z.innerHTML = `<div class="lb-bloc">${Labo.resultatHTML(r)}</div>`; } catch (x) { X.dit = x.message; message(); } b.disabled = false; return; }
    if (a === 'revoir') { fermer(); return window.Cours?.aller(b.dataset.n); }
    if (a === 'oral') return agir('preparer', { oral: true });
    if (a === 'ecouter') return poser();
    if (a === 'passer') return agir('repondre', { id: X.e.question.id, reponse: null });
    if (a === 'parler') { if (X.mic) return finir(); try { await enregistrer(); } catch (x) { X.dit = tr('Micro inaccessible : {error}', { error: x.message }); message(); } return; }
    if (a === 'commencer') { X.plus = !!$('#exPlus')?.checked; X.pose = null;
      if (X.e.oral?.actif) try { await ouvrirMicro(); } catch (x) { X.dit = tr('Micro inaccessible : {error}', { error: x.message }); return message(); }   // avant le départ : la question du navigateur ne compte pas comme une sortie
      return agir('commencer', { plus: X.plus }); }
    if (a === 'abandonner') { const passait = X.e.etat === 'encours'; X.quitter = false; await agir('abandonner'); if (!passait) fermer(); return; }
    agir(a);
  }
  function touche(e) {
    if (X.e?.etat !== 'encours' || X.quitter) return;
    if (e.key === 'Enter' && (e.target.matches('.cr-rep') || e.ctrlKey)) { e.preventDefault(); $('#exDialog [data-x=repondre]')?.click(); }
    if (e.key === 'Tab' && !e.shiftKey && e.target.matches('.cr-code') && !e.target.dataset.sortir) { e.preventDefault(); e.target.setRangeText('    ', e.target.selectionStart, e.target.selectionEnd, 'end'); }
    e.target.dataset && (e.target.dataset.sortir = e.key === 'Escape' ? '1' : '');
  }

  // ── sorties de la page : une seule par absence ──
  function partir() {
    if (!enCours() || X.dehors) return; X.dehors = true;
    fetch(`/api/cours/${X.cid}/examen`, { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'sortie' }) }).catch(() => {});
  }
  async function revenir() {
    if (!X.dehors) return; X.dehors = false;
    try {
      const garde = enCours() && !X.quitter ? reponse() : null, q = X.e?.question?.id; X.quitter = false;
      X.e = null; recevoir(await api(`/api/cours/${X.cid}/examen`));
      if (garde != null && X.e?.question?.id === q) { const r = $('#exRep'); if (r) r.value = garde; else { const c = $(`#exDialog input[value="${garde}"]`); if (c) c.checked = true; } }
    } catch { /* hors ligne : le compte à rebours continue */ }
  }
  document.addEventListener('visibilitychange', () => (document.hidden ? partir() : revenir()));
  let flou = 0;
  window.addEventListener('blur', () => { clearTimeout(flou); flou = setTimeout(() => { if (!document.hasFocus()) partir(); }, 1500); });
  window.addEventListener('focus', () => { clearTimeout(flou); revenir(); });
  document.addEventListener('click', (e) => { if (e.target.closest('[data-ex-ouvrir]')) ouvrir(); });

  // ── notions acquises ──
  const acquisHTML = (l, retirer = false) => `<ul class="ex-acquis">${l.map((a) => `<li><span class="ex-ic">${icon('check')}</span><div><b>${esc(a.matiere)}</b><small>${tr(NIV[a.niveau] || a.niveau)} · ${dateDe(a.date)} · ${tr('Notions : {n}', { n: a.notions.length })} · ${tr('Essais : {n}', { n: a.essais })}${a.oral ? ` · ${tr('oral réussi')}` : ''}${a.sorties ? ` · ${tr('Sorties : {n}', { n: a.sorties })}` : ''}${a.plus ? ` · ${tr('temps doublé')}` : ''}</small></div>${retirer ? `<button type="button" class="icon-btn" data-ex-oublier="${esc(a.id)}" title="${tr('Retirer')}" aria-label="${tr('Retirer')}">${icon('trash')}</button>` : ''}</li>`).join('')}</ul>`;
  async function profil(z) {
    if (!z || !(window.Fonctions?.active('cours') ?? true)) return;
    let l; try { l = (await api('/api/cours')).acquis || []; } catch { return; }
    const s = document.createElement('section'); s.className = 'ex-profil';
    const dessine = () => { s.innerHTML = `<h3>${tr('Notions acquises')}</h3><p class="sub">${tr("Les cours dont tu as réussi l'examen. Seydam s'appuie dessus dans ses réponses et ses nouveaux cours.")}</p>${l.length ? acquisHTML(l, true) : `<p class="fine">${tr('Aucune pour le moment.')}</p>`}`; };
    s.onclick = async (e) => { const b = e.target.closest('[data-ex-oublier]'); if (!b || !confirm(tr('Retirer ce cours de tes notions acquises ?'))) return; try { l = (await api('/api/cours/acquis/' + b.dataset.exOublier, { method: 'DELETE' })).acquis; dessine(); } catch (x) { toast(x.message, { error: true }); } };
    dessine(); $('.ex-profil', z)?.remove(); z.append(s);
  }
  window.Examen = { ouvrir, sommaireHTML, boutonHTML, acquisHTML, profil, enCours, X };
})();
