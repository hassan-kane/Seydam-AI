// Seydam AI — Réglages → Ce que Seydam sait : la personne et son entourage (mémoire, effaçable), lui-même (capacités constatées), autour de lui.
(() => {
  const NOMS = {   // capacité → nom, où l'activer (onglet de réglages ou espace)
    web: [nt('Recherche web'), 'fonction'], documents: [nt('Recherche dans tes documents'), 'docs'], python: [nt('Exécution de code'), 'fonction'], memoire: [nt('Mémoire'), 'fonction'],
    fichiers: [nt('Documents Word, Excel, PowerPoint et PDF')], encyclopedie: [nt('Encyclopédie hors ligne'), 'savoirs'], cours: [nt('Cours'), 'fonctions'], labo: [nt('Laboratoire'), 'labo'], paillasses: [nt('Expériences sans code'), 'fonctions'], virtuelles: [nt('Machines virtuelles'), 'fonctions'],
    voix: [nt('Voix'), 'voice'], assistant: [nt('Assistant vocal'), 'voice'], images: [nt('Images'), 'images'], film: [nt("Création de vidéos"), 'images'], video: [nt('Montage vidéo'), 'images'],
    atelier: [nt('Atelier'), 'fonctions'], studio: [nt('Studio'), 'fonctions'], design: [nt('Design'), 'fonctions'], navigateur: [nt('Navigateur'), 'fonctions'], android: [nt('Téléphone Android'), 'fonctions'],
    dehors: [nt('Accès hors de chez moi'), 'dehors'], connecteurs: [nt('Connecteurs'), 'tools'], taches: [nt('Tâches programmées'), 'fonctions'], sentinelle: [nt('Sentinelle'), 'fonctions'],
  };
  const ETATS = { pret: ['check', nt('Prêt')], installer: ['download', nt('À installer')], desactive: ['x', nt('Désactivé')], droit: ['lock', nt('Non autorisé pour ton compte')] };
  const GROUPES = [['moi', nt('Toi')], ['proche', nt('Ton entourage')], ['lieu', nt('Lieux')], ['projet', nt('Projets')]];

  const souvenir = (m) => `<div class="row"><div class="grow">${esc(m.text)}<small>${I18N.date(m.created)} · ${esc(tr(m.source))}</small></div><button class="btn danger" data-del="${m.id}">${tr('Oublier')}</button></div>`;
  function capacite(c) {
    const [nom, ou] = NOMS[c.id] || [c.id], [ic, dit] = ETATS[c.etat];
    const agir = ou && (c.etat === 'installer' || c.etat === 'desactive');
    return `<li class="cs-${c.etat}">${icon(ic)}<span>${tr(nom)}</span>${agir ? `<button type="button" class="btn sm" data-aller="${ou}" data-etat="${c.etat}">${c.etat === 'installer' ? tr('Installer') : tr('Activer')}</button>` : `<small>${tr(dit)}</small>`}</li>`;
  }
  function autour(a) {
    const l = [[tr('Système'), a.os], [tr('Processeur'), a.cpu], [tr('Mémoire vive'), a.ram && I18N.size(a.ram)], [tr('Carte graphique'), a.gpus.map((g) => g.nom + (g.memoire ? ` · ${I18N.size(g.memoire)}` : '')).join(', ')],
      [tr('Espace libre'), a.disque && I18N.size(a.disque)], [tr('Réseau local'), a.reseau ? tr('ouvert à tes autres appareils') : tr('cette machine seulement')], [tr('Recherche sur Internet'), a.internet ? tr('permise') : tr('coupée')]];
    return l.filter((x) => x[1]).map(([k, v]) => `<div class="kv"><span>${k}</span><span>${esc(v)}</span></div>`).join('');
  }
  async function rendre(B) {
    const [items, c] = await Promise.all([api('/api/memory'), api('/api/conscience')]);
    const g = (m) => (GROUPES.some(([k]) => k === m.sujet) ? m.sujet : 'moi');
    B.innerHTML = `<h3>${tr('Ce que Seydam sait')}</h3>
      <p class="sub">${tr("Tout ce que Seydam garde sur toi d'une conversation à l'autre est ici. Il retient quand tu le demandes (« retiens que… ») ou quand tu exprimes une préférence durable.")}</p>
      <div class="field"><input id="memText" placeholder="${tr('Ex. : Je préfère des réponses courtes avec des exemples en Python')}"><button class="btn primary" id="memAdd">${tr('Ajouter')}</button></div>
      <label class="fn-row"><span class="fn-ic">${icon('users')}</span><span class="fn-txt"><b>${tr('Retenir aussi mon entourage')}</b><small>${tr("Seydam peut noter de lui-même un proche ou un collègue dont tu parles. Sans cela, il ne le fait que si tu le demandes.")}</small></span>
        <span class="switch"><input type="checkbox" id="csProches" ${c.entourage ? 'checked' : ''}><i></i></span></label>
      ${items.length ? GROUPES.map(([k, nom]) => { const l = items.filter((m) => g(m) === k); return l.length ? `<h4>${tr(nom)}</h4>${l.map(souvenir).join('')}` : ''; }).join('') : `<p class="sub">${tr("Rien en mémoire pour l'instant.")}</p>`}
      ${items.length > 1 ? `<p><button class="btn danger" id="csTout">${tr('Tout oublier')}</button></p>` : ''}
      <h4>${tr('Ce que Seydam sait faire ici')}</h4>
      <p class="sub">${tr('Vérifié à l\'instant sur cette installation. Seydam s\'appuie sur cette liste pour dire ce qu\'il peut faire ou non.')}</p>
      <ul class="cs-liste">${c.capacites.map(capacite).join('')}</ul>
      ${c.autour ? `<h4>${tr('Autour de lui')}</h4>${autour(c.autour)}` : ''}`;
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      try {
        if (t.id === 'memAdd') { const v = $('#memText').value.trim(); if (!v) return; await api('/api/memory', { json: { text: v } }); }
        else if (t.dataset.del) await api('/api/memory/' + t.dataset.del, { method: 'DELETE' });
        else if (t.id === 'csTout') { if (!confirm(tr('Effacer tous les souvenirs ? Ce choix est définitif.'))) return; await api('/api/memory', { method: 'DELETE' }); }
        else if (t.dataset.aller) return aller(t.dataset.aller, t.dataset.etat);
        else return;
      } catch (err) { toast(err.message, { error: true }); }
      rendre(B);
    };
    B.onchange = async (e) => {
      if (e.target.id !== 'csProches') return;
      try { await api('/api/auth/prefs', { method: 'PUT', json: { entourage: e.target.checked } }); } catch (err) { e.target.checked = !e.target.checked; toast(err.message, { error: true }); }
    };
  }
  function aller(ou, etat) {
    if (etat === 'desactive' && ou !== 'fonction') return openSettings('fonctions');
    if (['docs', 'voice', 'tools', 'fonctions'].includes(ou)) return openSettings(ou);
    $('#settings').hidden = true;
    if (ou === 'savoirs') return $('#knowBtn')?.click();
    if (ou === 'fonction') return setKits(true);
    localStorage.setItem('seydam.studioEspace', ou); setMode('studio');
  }
  window.Conscience = { rendre };
})();
