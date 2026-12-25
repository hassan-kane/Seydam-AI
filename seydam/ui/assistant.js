// Seydam AI — assistant vocal : une bulle (Ctrl+Maj+Espace) qui écoute une phrase, répond à voix haute et agit dans Seydam.
// Les actions possibles sont une liste fermée (seydam/assistant.py) ; celles marquées « confirmer » attendent un oui, dit ou cliqué.
(() => {
  const A = { etat: 'off', avant: [], attente: null, tour: 0, champ: null };   // champ : zone de texte que la conversation remplit (champs-voix.js)
  const permise = () => window.Fonctions?.active('assistant') ?? true;
  const peutEcouter = () => !!S.status?.voice?.installed && (window.Fonctions?.active('voix') ?? true) && !!navigator.mediaDevices?.getUserMedia;
  const ETATS = { ecoute: nt("À l'écoute…"), pense: nt('Je réfléchis…'), parle: nt('Je te réponds…'), confirme: nt('Dis oui ou non.'), pret: nt('Clique sur le micro pour parler.'), ecrire: nt('Écris ta demande.') };

  function boite() {
    let b = $('#assistant'); if (b) return b;
    b = document.createElement('section'); b.id = 'assistant'; b.className = 'as'; b.hidden = true; b.setAttribute('role', 'dialog');
    b.addEventListener('click', clic); b.addEventListener('submit', (e) => { e.preventDefault(); const t = $('#asTexte'), v = t.value.trim(); if (v) { taire(); t.value = ''; entendre(v); } });
    document.body.append(b); return b;
  }
  function dessiner() {
    const b = boite(); b.setAttribute('aria-label', tr('Assistant vocal')); b.dataset.etat = A.etat;
    b.innerHTML = `<header><span class="as-orbe" aria-hidden="true"></span><b>Seydam</b><small id="asEtat" role="status"></small><button type="button" class="icon-btn" data-as="fermer" title="${esc(tr('Fermer (Échap)'))}" aria-label="${esc(tr('Fermer (Échap)'))}">${icon('x')}</button></header>
      ${A.champ ? `<p class="as-champ">${icon('pencil')} ${esc(tr('Pour le champ « {name} »', { name: A.champ.nom || tr('Texte') }))}</p>` : ''}<p class="as-dit" id="asDit"></p><p class="as-rep" id="asRep" aria-live="polite"></p><div id="asChoix" class="as-choix"></div>
      <form><input id="asTexte" maxlength="2000" autocomplete="off" placeholder="${esc(tr('Dis ou écris ce que tu veux…'))}" aria-label="${esc(tr('Dis ou écris ce que tu veux…'))}">${peutEcouter() ? `<button type="button" class="icon-btn as-mic" data-as="micro" title="${esc(tr('Parler'))}" aria-label="${esc(tr('Parler'))}">${icon('mic')}</button>` : ''}</form>
      <small class="as-note" id="asNote"></small>`;
    etat(A.etat);
  }
  function etat(e) { A.etat = e; const b = boite(); b.dataset.etat = e; const s = $('#asEtat'); if (s) s.textContent = tr(ETATS[e] || ''); }

  // au-dessus de la zone de saisie quand elle est visible, pour ne rien recouvrir
  function placer() {
    const b = $('#assistant'); if (!b || b.hidden) return;
    if (A.champ) {   // à l'opposé du champ, pour voir le texte s'écrire
      const c = A.champ.rect(); b.style.insetBlockEnd = c && (c.top + c.bottom) / 2 > innerHeight / 2 ? `${Math.max(12, innerHeight - b.offsetHeight - 24)}px` : ''; return;
    }
    const r = $('#input')?.closest('.box')?.getBoundingClientRect();
    b.style.insetBlockEnd = r?.height && r.top > innerHeight / 2 ? `${Math.round(innerHeight - r.top + 12)}px` : '';
  }
  window.addEventListener('resize', placer);
  /** Conversation à propos d'un champ : ce qui est dit devient son texte, tour après tour. */
  function pourChamp(champ) {
    if (!permise() || Voice.VM.on || Voice.DICT.on) return;
    if (!boite().hidden) fermer();
    A.champ = champ; (champ.hote || document.body).append(boite()); ouvrir();
  }
  function ouvrir() {
    if (!permise()) return;
    if (!boite().hidden) { if (A.etat === 'ecoute') Voice.dicterFin(); else if (peutEcouter()) { taire(); ecouter(); } return; }
    if (Voice.VM.on || Voice.DICT.on) return;   // le micro sert déjà (mode conversation ou dictée)
    A.avant = []; A.attente = null; boite().hidden = false; A.etat = peutEcouter() ? 'pret' : 'ecrire'; dessiner(); placer();
    if (peutEcouter()) ecouter(); else $('#asTexte').focus();
  }
  function fermer() { taire(); A.tour++; A.champ = null; if (boite().parentElement !== document.body) document.body.append(boite()); A.attente = null; A.etat = 'off'; const b = boite(); const dedans = b.contains(document.activeElement); b.hidden = true; if (dedans) $('#input')?.focus({ preventScroll: true }); }
  function taire() { if (Voice.DICT.cible === 'assistant') Voice.dicterArret(); Voice.Player.stop(); }

  async function ecouter(src = null) {
    placer();
    const tour = ++A.tour; etat(A.attente ? 'confirme' : 'ecoute'); if (!A.attente) $('#asDit').textContent = '';
    const texte = await Voice.dicter({ cible: 'assistant', src, contexte: A.attente ? tr('Oui') + '. ' + tr('Non') + '. ' : A.champ ? `${A.champ.nom}. ${A.champ.lire().slice(-300)}` : [nt('Atelier'), nt('Studio'), nt('Sentinelle'), nt('Tâches programmées'), nt('Réglages'), nt('Voix')].map((x) => tr(x)).join(', ') + '.', pause: A.attente ? 1 : A.champ ? 2.4 : 1.6, attente: 7, voir: (t) => { const d = $('#asDit'); if (d && tour === A.tour) d.textContent = t; } });
    if (tour !== A.tour || boite().hidden) return;
    if (texte) entendre(texte); else etat(A.attente ? 'confirme' : 'pret');
  }
  async function dire(texte, puis) {
    const tour = A.tour;
    $('#asRep').textContent = texte;
    if (texte && peutEcouter()) { etat('parle'); Voice.speak(texte); while (Voice.Player.busy && tour === A.tour) await new Promise((r) => setTimeout(r, 80)); }
    if (tour === A.tour && !boite().hidden) puis?.();
  }

  async function entendre(phrase) {
    const tour = ++A.tour; $('#asDit').textContent = phrase;
    if (A.attente) {
      const a = A.attente;
      const ouiNon = VoiceLogic.ouiNon(phrase);
      if (ouiNon != null) return confirmer(ouiNon);
      A.attente = null; $('#asChoix').innerHTML = ''; if (!a) return;   // autre chose : c'est une nouvelle demande
    }
    etat('pense'); $('#asRep').textContent = ''; $('#asChoix').innerHTML = '';
    let r;
    const d = new Date(), heure = new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
    try { r = await api('/api/assistant', { json: { phrase, avant: A.avant, heure, ecran: S.mode === 'chat' ? 'discussion' : S.mode, ...(A.champ ? { champ: { nom: A.champ.nom, valeur: A.champ.lire() } } : {}) } }); }
    catch (e) { if (tour === A.tour) { $('#asRep').textContent = e.message; etat(peutEcouter() ? 'pret' : 'ecrire'); } return; }
    if (tour !== A.tour || boite().hidden) return;
    if (r.modele.distant) $('#asNote').textContent = tr('Le texte de tes demandes est envoyé à {name}, un modèle distant. Jamais ta voix.', { name: r.modele.nom });
    A.avant = [...A.avant, { role: 'user', content: phrase }, { role: 'assistant', content: r.dire || '…' }].slice(-6);
    const a = r.action;
    if (r.refusee) return dire(tr("Je ne peux pas faire ça d'ici."), repos);
    if (!a) return dire(r.dire, () => { if (/\?\s*$/.test(r.dire) && peutEcouter()) ecouter(); else repos(); });
    if (a.confirmer) {
      A.attente = a; const q = QUESTION[a.nom](a);
      $('#asChoix').innerHTML = `<button type="button" class="btn primary" data-as="oui">${tr('Oui')}</button><button type="button" class="btn ghost" data-as="non">${tr('Non')}</button>`;
      return dire(q, () => { if (peutEcouter()) ecouter(); else etat('confirme'); });
    }
    if (a.nom === 'remplir') {   // on reste à l'écoute : la personne corrige ou complète
      if (!A.champ?.ecrire(a.texte)) return dire(tr("Ce champ n'est plus à l'écran."), repos);
      return dire(r.dire, () => { if (peutEcouter()) ecouter(); else repos(); });
    }
    dire(r.dire); agir(a);
  }
  const repos = () => etat(peutEcouter() ? 'pret' : 'ecrire');
  async function confirmer(oui) { const a = A.attente; A.attente = null; taire(); A.tour++; $('#asChoix').innerHTML = ''; if (!a) return; if (oui) await agir(a); else dire(tr("D'accord, je ne fais rien."), repos); }

  const quand = (iso) => new Intl.DateTimeFormat(I18N.lang, { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }).format(new Date(iso));
  const QUESTION = {
    rappel: (a) => tr('Je crée ce rappel : {quoi}, {quand} ?', { quoi: a.quoi, quand: quand(a.quand) }),
    analyser_ordinateur: () => tr("J'ouvre Sentinelle et je lance l'analyse de cet ordinateur ?"),
  };
  const clicSur = (s) => { const b = $(s); if (!b || b.disabled) return false; b.click(); return true; };
  function studio(espace, media) {
    localStorage.setItem('seydam.studioEspace', espace); if (media) localStorage.setItem('seydam-studio-media', media);
    setMode('studio'); clicSur(`[data-espace="${espace}"]`); if (media) clicSur(`[data-media="${media}"]`);
  }
  const ECRANS = {
    discussion: () => setMode('chat'), atelier: () => setMode('atelier'), studio: () => setMode('studio'), sentinelle: () => setMode('sentinelle'),
    design: () => studio('design'), images: () => studio('images', 'images'), video: () => studio('images', 'video'),
    connaissances: () => clicSur('#knowBtn'), competences: () => clicSur('#skillsBtn'), taches: () => clicSur('#schedBtn'), capacites: () => setKits(true), veille: () => Veille.ouvrir(), notifications: () => Avis.ouvrir(),
    reglages: () => openSettings('general'), reglages_voix: () => openSettings('voice'), reglages_modeles: () => openSettings('models'), guide: () => clicSur('[data-ouvrir-guide]'),
  };
  const ACTIONS = {
    ouvrir: (a) => { closeOverlays(); $('#settings').hidden = true; ECRANS[a.ecran](); },
    nouvelle_discussion: () => { setMode('chat'); newChat(); },
    async demander(a) { if (S.streaming) { toast(tr("Attends la fin de la réponse en cours, puis redemande.")); return; } setMode('chat'); newChat(); $('#input').value = a.message; send(); const t = A.tour; while (Voice.Player.busy && t === A.tour) await new Promise((r) => setTimeout(r, 80)); if (t === A.tour) fermer(); },
    async chercher(a) {
      if (!a.trouvees.length) return dire(tr("Je n'ai trouvé aucune conversation à ce sujet."), repos);
      if (a.trouvees.length === 1) { openConv(a.trouvees[0].id); return fermer(); }
      $('#asChoix').innerHTML = a.trouvees.map((c) => `<button type="button" class="btn" data-as="conv" data-id="${esc(c.id)}">${esc(c.titre)}</button>`).join('');
    },
    async rappel(a) {
      await api('/api/schedule', { json: { name: a.quoi.slice(0, 60), prompt: tr("Rappelle-moi ceci en une phrase, sans rien ajouter : {quoi}", { quoi: a.quoi }), schedule: { type: 'once', at: a.quand } } });
      dire(tr("C'est noté. Tu retrouves ce rappel dans les tâches programmées."), repos);
    },
    creer_image(a) { ECRANS.images(); window.Images?.preparer?.(a.description); },
    theme(a) { const v = { clair: 'light', sombre: 'dark', systeme: 'system' }[a.valeur]; if (v === 'system') localStorage.removeItem('seydam.theme'); else localStorage.setItem('seydam.theme', v); applyTheme(v); },
    langue: (a) => setLanguage(a.code),
    async analyser_ordinateur() {
      const t = A.tour, go = () => clicSur('#snGo') || clicSur('#snVerif'); setMode('sentinelle');
      let ok = false; for (let i = 0; i < 30 && !(ok = go()); i++) await new Promise((r) => setTimeout(r, 100));
      if (t !== A.tour) return;
      if (!ok) dire(tr("Sentinelle est ouverte : lance l'analyse avec le bouton."), repos); else repos();
    },
  };
  async function agir(a) {
    try { await ACTIONS[a.nom](a); requestAnimationFrame(placer); if (['ouvrir', 'nouvelle_discussion', 'theme', 'langue', 'creer_image'].includes(a.nom)) { const t = A.tour; setTimeout(() => { if (t === A.tour && !boite().hidden && !Voice.Player.busy) repos(); }, 400); } }
    catch (e) { $('#asRep').textContent = e.message; repos(); }
  }
  function clic(e) {
    const k = e.target.closest('[data-as]')?.dataset.as; if (!k) return;
    if (k === 'fermer') fermer();
    else if (k === 'micro') { if (Voice.DICT.on) Voice.dicterFin(); else { taire(); ecouter(); } }
    else if (k === 'oui' || k === 'non') confirmer(k === 'oui');
    else if (k === 'conv') { openConv(e.target.closest('[data-id]').dataset.id); fermer(); }
  }

  document.addEventListener('keydown', (e) => {
    if (e.code === 'Space' && e.shiftKey && (e.ctrlKey || e.metaKey) && !e.altKey) { e.preventDefault(); ouvrir(); }
    else if (e.key === 'Escape' && $('#assistant') && !$('#assistant').hidden) { e.preventDefault(); e.stopImmediatePropagation(); fermer(); }
  }, true);
  const bouton = document.createElement('button');
  bouton.className = 'side-item'; bouton.id = 'asBtn';
  const nommer = () => { bouton.innerHTML = `${icon('mic')}<span>${tr('Assistant vocal')}</span>`; bouton.title = tr('Assistant vocal (Ctrl+Maj+Espace)'); bouton.hidden = !permise(); };
  bouton.onclick = () => { closeOverlays(); ouvrir(); };
  $('#settingsBtn').before(bouton); nommer();
  window.addEventListener('seydam:lang', () => { nommer(); if ($('#assistant') && !$('#assistant').hidden) dessiner(); });
  /** « Dis Seydam, … » : la demande déjà dite est traitée tout de suite, sinon l'assistant écoute. */
  function appele(reste) {
    if (!permise() || !boite().hidden) return;
    ouvrir(); if (reste) { taire(); entendre(reste); }
  }
  window.Assistant = { appele, ouvrir, pourChamp, fermer, entendre, ecouter, nommer, A };
})();
