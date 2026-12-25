/* Seydam AI — mises à jour (page Veille, administrateurs) : chercher, installer, redémarrer, revenir à la version précédente. */
(() => {
  let D = null, attente = 0, occupe = false, voile = null;
  const boite = () => $('#veMaj'), jour = (s) => I18N.date(new Date(s * 1000), { day: 'numeric', month: 'short', year: 'numeric' });
  const PHASES = { telecharge: nt('Téléchargement…'), verifie: nt('Vérification et essai à part…'), attend: nt('J’attends la fin des réponses en cours…'), installe: nt('Seydam redémarre…') };
  const EMPECHE = {
    git: nt("Cette copie de Seydam est suivie par Git : mets-la à jour avec Git."),
    relais: nt('Relance Seydam avec « seydam serve » pour pouvoir le mettre à jour ici.'),
    droits: nt("Seydam n'a pas le droit d'écrire dans son propre dossier : déplace-le dans ton dossier personnel, ou relance l'installation."),
  };
  function dessiner() {
    const B = boite(); if (!B || !D) return;
    clearTimeout(attente);
    const n = D.disponible, t = D.travail, r = D.resultat, p = D.precedente;
    B.innerHTML = `<div class="sv-head"><div><h3>${tr('Mise à jour de Seydam')}</h3><p class="sub">${tr('Version {v}', { v: esc(D.version) })}${D.vu ? ` · ${tr('Dernière vérification : {date}', { date: jour(D.vu) })}` : ''}</p></div>
        <button type="button" class="btn" data-ve="maj-chercher" ${occupe || t.phase ? 'disabled' : ''}>${occupe ? '<span class="spin"></span> ' : ''}${tr('Chercher une mise à jour')}</button></div>
      ${r && !r.ok ? `<p class="pg-note bad" role="alert">${tr("La version {v} n'a pas démarré correctement. Seydam a remis la version {avant} avec tes données.", { v: esc(r.version), avant: esc(r.avant) })} <small>${jour(r.date)}</small></p>` : ''}
      ${t.erreur ? `<p class="pg-note bad" role="alert">${esc(I18N.err(t.code, null, t.erreur))}</p>` : ''}
      ${t.phase ? `<div class="pg-essai" role="status"><span class="spin"></span> ${tr(PHASES[t.phase] || PHASES.verifie)}${t.phase === 'telecharge' && t.total ? `<div class="progress"><i style="width:${100 * t.fait / t.total}%"></i></div>` : ''}</div>`
        : n ? `<div class="cp-fin"><b>${tr('Seydam {v} est disponible', { v: esc(n.version) })}</b>${n.notes ? `<div class="md maj-notes">${md(n.notes)}</div>` : ''}
          <p class="sub">${tr("Tes conversations, tes modèles et tes réglages restent. Seydam sauvegarde tes données, s'arrête un court moment, puis revient. Si la nouvelle version ne démarre pas, l'ancienne revient seule.")}</p>
          ${n.signee ? '' : `<p class="pg-note">${tr("Cette version n'est pas signée par l'éditeur : son origine repose sur la page GitHub de Seydam.")}</p>`}
          ${D.empeche ? `<p class="pg-note">${tr(EMPECHE[D.empeche])}</p>` : `<div class="pg-barre"><button type="button" class="btn primary" data-ve="maj-installer">${tr('Mettre à jour')}</button><small>${fmtGB(n.octets)}</small></div>`}</div>`
          : D.vu ? `<p class="pg-note">${tr('Seydam est à jour.')}</p>` : ''}
      ${p && !t.phase ? (p.possible ? `<button type="button" class="btn ghost" data-ve="maj-revenir">${tr('Revenir à la version {v}', { v: esc(p.version) })}</button>` : `<small>${tr("Le retour à la version {v} n'est plus possible : elle ne sait pas lire tes données actuelles.", { v: esc(p.version) })}</small>`) : ''}`;
    if (t.phase === 'installe') redemarrage(); else if (t.phase) attente = setTimeout(charger, 1000);
  }
  /** Seydam s'arrête : l'écran attend son retour, puis se recharge avec les nouveaux fichiers. */
  function redemarrage() {
    if (voile) return;
    const avant = D.resultat?.date || 0, debut = Date.now();
    voile = document.createElement('div'); voile.className = 'maj-voile'; voile.setAttribute('role', 'alertdialog'); voile.setAttribute('aria-label', tr('Seydam redémarre…'));
    voile.innerHTML = `<div><span class="spin"></span><b>${tr('Seydam redémarre…')}</b><p>${tr('Cela prend souvent moins de deux minutes. Garde cette page ouverte.')}</p></div>`;
    document.body.append(voile);
    const voir = async () => {
      try {
        const r = await fetch('/api/maj', { cache: 'no-store' });
        if (r.status === 401) return location.reload();
        const d = await r.json();
        if ((d.resultat?.date || 0) > avant) { sessionStorage.setItem('maj-vue', '1'); return location.reload(); }
      } catch { /* encore arrêté */ }
      if (Date.now() - debut > 600000) voile.querySelector('p').textContent = tr("Seydam ne répond toujours pas. Relance-le sur l'ordinateur où il est installé.");
      setTimeout(voir, 2000);
    };
    setTimeout(voir, 4000);
  }
  async function charger() {
    if (!boite()) return;
    try { D = await api('/api/maj'); dessiner(); } catch { boite().innerHTML = ''; }
  }
  async function clic(b) {
    const g = b.dataset.ve, v = g === 'maj-revenir' ? D.precedente.version : D.disponible?.version;
    if (g === 'maj-revenir' && !confirm(tr('Revenir à la version {v} ? Tes données restent, et Seydam redémarre.', { v }))) return;
    if (g === 'maj-installer' && !confirm(tr("Installer Seydam {v} ? Il s'arrête un court moment pour tout le monde.", { v }))) return;
    if (g === 'maj-chercher') { occupe = true; dessiner(); } else b.disabled = true;
    try {
      D = await api('/api/maj/' + g.slice(4), { method: 'POST', json: { version: v } });
    } catch (e) { toast(e.message, { error: true }); }
    occupe = false; dessiner(); window.Avis?.charger();
  }
  /** après un redémarrage : dire ce qui s'est passé, une seule fois */
  async function retour() {
    if (!sessionStorage.getItem('maj-vue')) return;
    sessionStorage.removeItem('maj-vue');
    try {
      const { resultat: r } = await api('/api/maj');
      if (r?.ok) toast(tr('Seydam {v} est installé.', { v: r.version })); else Veille.ouvrir();
    } catch { /* sans gravité : la page Veille le dit aussi */ }
  }
  window.Maj = { charger, dessiner, clic };
  setTimeout(retour, 1500);
})();
