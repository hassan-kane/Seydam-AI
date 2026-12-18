// Seydam AI — synchronisation en direct : une conversation modifiée sur un appareil se met à jour sur les autres, une réponse
// lancée ailleurs s'affiche au fil de l'eau, et « Continuer sur un autre appareil » envoie la conversation et le brouillon.
(function () {
  'use strict';
  const REPOS = 30000;   // page cachée : le flux se ferme après 30 s (batterie, connexions du navigateur) et reprend au retour
  let flux = null, coupe = true, minuteRepos = 0, minuteReprise = 0, minuteListe = 0, relecture = false, aRelire = false;

  function ouvrir() {
    if (flux || document.hidden) return;
    flux = new EventSource('/api/direct');
    flux.onmessage = (e) => recevoir(JSON.parse(e.data));
    flux.onerror = () => {
      coupe = true;
      if (flux?.readyState === EventSource.CLOSED) { fermer(); minuteReprise = setTimeout(ouvrir, 10000); }  // refus : le navigateur ne réessaie pas seul
    };
  }
  function fermer() { clearTimeout(minuteReprise); flux?.close(); flux = null; coupe = true; }
  document.addEventListener('visibilitychange', () => {
    clearTimeout(minuteRepos);
    if (document.hidden) minuteRepos = setTimeout(fermer, REPOS); else ouvrir();
  });
  window.addEventListener('pagehide', fermer);
  window.addEventListener('pageshow', (e) => { if (e.persisted) ouvrir(); });

  const liste = () => { clearTimeout(minuteListe); minuteListe = setTimeout(() => loadConvs().catch(() => {}), 300); };

  function recevoir(ev) {
    if (ev.type === 'pret') { if (coupe) { coupe = false; liste(); pollTasks(); relire(); } return; }   // rattrape ce qui a été manqué
    if (ev.type === 'conv') { liste(); if (ev.id === S.conv?.id) relire(); return; }
    if (ev.type === 'tache') { pollTasks(); if (ev.id === S.conv?.id) relire(); return; }
    if (ev.type === 'suppr') {
      liste();
      if (ev.id === S.conv?.id) { detachLive(); S.conv = null; rememberConv(); renderMessages(); toast(tr('Cette conversation a été supprimée sur un autre appareil.')); }
      return;
    }
    if (ev.type === 'ouvrir') suite(ev);
  }

  // Conversation affichée : relue si elle a changé ailleurs. Jamais pendant une réponse suivie ici, ni pendant une saisie dans le fil.
  const occupe = () => S.streaming || $('#messages').contains(document.activeElement) && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
  async function relire() {
    if (relecture) { aRelire = true; return; }
    const id = S.conv?.id; if (!id) return;
    if (occupe()) { if (!S.streaming) setTimeout(relire, 3000); return; }
    relecture = true;
    try {
      const c = await api('/api/conversations/' + id);
      if (S.conv?.id !== id || occupe()) return;
      const enCours = taskActive(c.liveTask);
      if (c.updated === S.conv.updated && !enCours) return;
      const box = $('#messages'), bas = box.scrollHeight - box.scrollTop - box.clientHeight < 80, haut = box.scrollTop;
      S.conv = c;
      if (enCours) attachTask(c.liveTask);
      else { renderMessages(bas); if (!bas) box.scrollTop = haut; }
    } catch { /* supprimée, ou serveur injoignable : le flux ou l'état le dira */ } finally {
      relecture = false;
      if (aRelire) { aRelire = false; relire(); }
    }
  }

  // ── Continuer sur un autre appareil ──
  async function choisir() {
    const conv = S.conv?.id || null, brouillon = $('#input').value;
    if (!conv && !brouillon.trim()) return toast(tr('Ouvre une conversation ou écris un message avant de continuer ailleurs.'));
    let r; try { r = await api('/api/appareils'); } catch (e) { return toast(e.message, { error: true }); }
    const avant = document.activeElement, m = document.createElement('div');
    m.className = 'modal dos-modal';
    m.innerHTML = `<div class="sheet dos-sheet suite-sheet" role="dialog" aria-modal="true" aria-labelledby="suiteTitre">
      <div class="sheet-head"><h2 id="suiteTitre">${tr('Continuer sur un autre appareil')}</h2><button type="button" class="icon-btn" data-fermer aria-label="${tr('Fermer')}">${icon('x')}</button></div>
      <div class="dos-corps"><p class="sub">${esc(brouillon.trim() ? tr('La conversation ouverte et ton brouillon y seront affichés.') : tr('La conversation ouverte y sera affichée.'))}${S.pending.length ? ' ' + esc(tr('Les fichiers joints au brouillon restent ici.')) : ''}</p>
        <div class="dos-liste">${r.appareils.map((a) => `<button type="button" data-id="${esc(a.id)}">${icon(a.genre === 'tel' ? 'phone' : 'monitor')}<span><b>${esc(a.nom || tr('Navigateur'))}</b><small>${esc(a.ouvert ? tr('Seydam y est ouvert') : tr("S'ouvrira à ton prochain passage, pendant une heure"))}</small></span></button>`).join('')
          || `<p class="sub">${esc(tr('Aucun autre appareil. Connecte un téléphone depuis Réglages → Compte.'))}</p>`}</div></div></div>`;
    document.body.append(m);
    const sortir = () => { document.removeEventListener('keydown', clavier, true); m.remove(); avant?.focus?.(); };
    const clavier = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); sortir(); } };
    document.addEventListener('keydown', clavier, true);
    m.addEventListener('click', async (e) => {
      if (e.target === m || e.target.closest('[data-fermer]')) return sortir();
      const b = e.target.closest('[data-id]'); if (!b) return;
      b.disabled = true;
      try {
        const x = await api(`/api/appareils/${b.dataset.id}/ouvrir`, { json: { conversationId: conv, brouillon } });
        sortir(); toast(x.ouvert ? tr("Envoyé à l'autre appareil.") : tr("Ouvre Seydam sur l'autre appareil : la conversation t'y attend."));
      } catch (err) { b.disabled = false; toast(err.message, { error: true }); }
    });
    m.querySelector('[data-id], [data-fermer]').focus();
  }

  // Reçu d'un autre appareil : ouvert tout de suite si rien n'est en cours ici, sinon proposé, pour ne rien interrompre.
  async function afficher(ev) {
    try {
      if (ev.id) { if (ev.id !== S.conv?.id) await openConv(ev.id); }
      else { if (S.mode === 'sentinelle') setMode('chat'); newChat(); }
    } catch (e) { return toast(e.message, { error: true }); }
    if (ev.brouillon) { $('#input').value = ev.brouillon; autosize(); $('#input').focus(); }
  }
  function suite(ev) {
    const de = ev.de || tr('un autre appareil');
    const libre = !S.streaming && !VM.on && !$('#input').value.trim() && !S.pending.length && !document.querySelector('.modal:not([hidden])');
    if (libre) return afficher(ev).then(() => toast(tr('Suite de : {appareil}', { appareil: de })));
    document.querySelector('.suite-recue')?.remove();
    const el = document.createElement('div');
    el.className = 'toast suite-recue'; el.setAttribute('role', 'status');
    el.innerHTML = `<span>${esc(ev.titre ? tr('Continuer « {titre} », envoyé par {appareil} ?', { titre: ev.titre, appareil: de }) : tr('Reprendre le brouillon envoyé par {appareil} ?', { appareil: de }))}</span>
      <button type="button" class="btn sm" data-oui>${tr('Ouvrir')}</button><button type="button" class="btn sm" data-non>${tr('Ignorer')}</button>`;
    el.onclick = (e) => {
      if (e.target.closest('[data-non]')) el.remove();
      if (e.target.closest('[data-oui]')) {
        const ici = $('#input').value.trim();
        if (ici && ev.brouillon && !confirm(tr('Remplacer le texte que tu es en train d\'écrire ici ?'))) return;
        el.remove(); afficher(ev);
      }
    };
    $('#toasts').append(el);
  }

  $('#suiteBtn').onclick = choisir;
  window.Direct = { bouton: (n) => { $('#suiteBtn').hidden = !n; }, choisir };
  Promise.resolve(S.restauree).finally(ouvrir);   // après la dernière conversation : un envoi reçu ne doit pas être recouvert
})();
