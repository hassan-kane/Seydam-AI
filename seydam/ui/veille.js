/* Seydam AI — Veille : nouveaux modèles pour cette machine (hub.js), sécurité des composants de Seydam et nouveautés de l'IA. */
(() => {
  const peut = (d) => window.can?.(d) ?? true, admin = () => peut('reglages.admin'), modeles = () => peut('modeles.admin');
  const methodes = () => peut('savoirs.read') && (window.Fonctions?.active('progres') ?? true), comparer = () => peut('modeles.choose');
  let D = null, IA = null, occupe = false, lecture = null, colle = '';
  const ETATS = { proposee: nt('à essayer'), appliquee: nt('appliquée'), refusee: nt('refusée'), annulee: nt('annulée') };
  const lien = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`;
  const date = (s) => I18N.date(new Date(s * 1000), { day: 'numeric', month: 'short', year: 'numeric' });

  const bouton = document.createElement('button');
  bouton.className = 'side-item'; bouton.id = 'veilleBtn'; bouton.onclick = () => { if (narrow()) closeOverlays(); ouvrir(); };
  $('#schedBtn').before(bouton);
  const modal = document.createElement('div');
  modal.className = 'modal'; modal.id = 'veilleModal'; modal.hidden = true;
  modal.innerHTML = `<div class="sheet sv-sheet" role="dialog" aria-modal="true" aria-labelledby="veTitre"><div class="sheet-head"><h2 id="veTitre"></h2>
    <button class="icon-btn" id="veFermer"></button></div><div class="tab-body ve-corps" id="veCorps"></div></div>`;
  document.body.append(modal);
  const nommer = () => {
    bouton.innerHTML = `${icon('telescope')}<span>${tr('Veille')}</span>`; $('#veTitre').textContent = tr('Veille');
    $('#veFermer').innerHTML = icon('x'); $('#veFermer').setAttribute('aria-label', tr('Fermer'));
  };

  function securite(v) {
    return `<section><div class="sv-head"><div><h3>${tr('Sécurité de Seydam')}</h3><p class="sub">${tr("Failles connues de ses composants. Les corrections arrivent avec les mises à jour de Seydam. Seuls les noms et versions des composants sont envoyés à la base publique OSV.")}</p></div>
        <button type="button" class="btn" data-ve="lancer" ${occupe ? 'disabled' : ''}>${occupe ? '<span class="spin"></span> ' : ''}${tr('Vérifier maintenant')}</button></div>
      <label class="switch-row"><span class="switch"><input type="checkbox" id="veAuto" ${v.active ? 'checked' : ''}><i></i></span> ${tr('Vérifier chaque jour')}</label>
      ${v.date ? `<p class="${v.failles.length ? 'pg-note bad' : 'pg-note'}">${v.erreurs.includes('OSV') ? tr("La base des failles n'a pas répondu : résultat précédent conservé.") : v.failles.length ? tr('Failles connues dans les composants de Seydam : {n}', { n: v.failles.length }) : tr('Aucune faille connue parmi les composants vérifiés ({n}).', { n: v.composants })} <small>${date(v.date)}</small></p>` : `<p class="sub">${tr('Pas encore de vérification.')}</p>`}
      ${v.failles.length ? `<ul class="pg-failles">${v.failles.map((f) => `<li><b>${esc(f.paquet)} ${esc(f.version)}</b> ${lien(f.lien, f.id)} ${esc(f.resume)} <small>${f.corrige ? tr('Corrigée dans la version {v}', { v: esc(f.corrige) }) : tr('Pas encore de correction')}</small>${f.corrige && window.Editeur?.actif() ? ` <button type="button" class="btn sm" data-ve="ed-faille" data-paquet="${esc(f.paquet)}" data-faille="${esc(f.id)}">${tr('Préparer la correction')}</button>` : ''}</li>`).join('')}</ul>` : ''}</section>`;
  }
  function actualite(v) {
    const col = (g, t) => { const l = v.articles.filter((a) => a.genre === g); return l.length ? `<div><h5>${t}</h5><ul>${l.map((a) => `<li>${lien(a.lien, a.titre)} <small>${esc(a.source)} · ${date(a.date)}</small></li>`).join('')}</ul></div>` : ''; };
    const c = (IA ? '' : col('ia', tr('Nouveautés IA'))) + col('securite', tr('Alertes de sécurité'));
    return c ? `<section><h3>${tr('Actualité')}</h3><div class="pg-cols">${c}</div>${v.erreurs.length ? `<small>${tr('Sources injoignables : {noms}', { noms: esc(v.erreurs.join(', ')) })}</small>` : ''}</section>` : '';
  }
  // Une méthode décrite dans un article devient une compétence à essayer (Progrès) : rien ne s'applique sans accord.
  function idees() {
    if (!IA) return '';
    return `<section><h3>${tr('Nouveautés IA')}</h3><p class="sub">${tr("Un article décrit une bonne méthode ? Seydam peut en faire une compétence, l'essayer avant et après, puis te laisser décider.")}</p>
      <form class="field" id="veArticle"><input type="url" id="veLien" required maxlength="2000" placeholder="${tr("Lien d'un article que tu as trouvé")}" aria-label="${tr("Lien d'un article que tu as trouvé")}" value="${esc(colle)}"><button class="btn" type="submit" ${lecture ? 'disabled' : ''}>${lecture && lecture === colle ? `<span class="spin"></span> ${tr('Je lis…')}` : tr('En tirer une méthode')}</button></form>
      <ul class="ve-ia">${IA.map((a) => `<li><div>${lien(a.lien, a.titre)} <small>${esc(a.source)} · ${date(a.date)}${a.etat ? ` · ${tr(ETATS[a.etat])}` : ''}</small></div>
        ${a.etat === 'proposee' ? `<button type="button" class="btn" data-ve="voir">${tr('Voir la proposition')}</button>` : `<button type="button" class="btn" data-ve="methode" data-lien="${esc(a.lien)}" ${lecture ? 'disabled' : ''}>${lecture === a.lien ? `<span class="spin"></span> ${tr('Je lis…')}` : tr('En tirer une méthode')}</button>`}${window.Editeur?.actif() ? `<button type="button" class="btn" data-ve="ed-article" data-lien="${esc(a.lien)}" data-titre="${esc(a.titre)}">${tr('Faire évoluer Seydam')}</button>` : ''}</li>`).join('')}</ul></section>`;
  }
  const voir = () => { fermer(); Savoirs.open('progres'); };
  async function methode(l) {
    lecture = l; rendre();
    try {
      const r = await api('/api/progres/article', { json: { lien: l, langue: I18N.lang } });
      lecture = null;
      if (l === colle) colle = '';
      if (r.trouvee && !modal.hidden) { toast(tr("Une compétence est prête à essayer. Lis-la avant : elle vient d'un article extérieur.")); return voir(); }
      if (!r.trouvee) toast(tr('Pas de méthode à tirer de cet article.'));
    } catch (x) { toast(x.message, { error: true }); }
    lecture = null; rendre();
  }
  async function rendre() {
    if (modal.hidden) return;
    const B = $('#veCorps');
    if (!B.innerHTML) B.innerHTML = `<p class="sub">${tr('Chargement…')}</p>`;
    const [hub, v, ia] = await Promise.all([modeles() && window.Hub ? Hub.watchHTML() : '', admin() ? api('/api/veille').catch(() => D) : null,
      methodes() ? api('/api/progres/articles').then((r) => r.articles).catch(() => null) : null]);
    D = v; IA = ia;
    if (modal.hidden) return;
    const ouvert = B.querySelector('.hub-orgs')?.open;
    B.innerHTML = `<p class="sub">${tr("Ce qui sort dans le monde de l'IA et ce qui peut améliorer ton Seydam. Rien n'est installé sans ton accord.")}</p>
      ${admin() ? '<section id="veMaj"></section>' : ''}${hub ? `<section>${hub}</section>` : ''}${comparer() ? '<section id="veComp"></section>' : ''}${idees()}${v ? securite(v) + actualite(v) : ''}${window.Editeur?.actif() ? '<section id="veEd"></section>' : ''}`;
    if (comparer()) Comparer.charger();
    if (admin()) Maj.charger();
    window.Editeur?.charger();
    if (ouvert) B.querySelector('.hub-orgs').open = true;
  }
  function ouvrir() { modal.hidden = false; $('#veCorps').innerHTML = ''; rendre(); $('#veFermer').focus(); }
  function fermer() { if (modal.hidden) return; modal.hidden = true; if (bouton.offsetParent) bouton.focus(); }

  modal.addEventListener('click', async (e) => {
    if (e.target === modal || e.target.closest('#veFermer')) return fermer();
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.ve === 'lancer') {
      occupe = true; rendre();
      try { D = await api('/api/veille/lancer', { method: 'POST' }); } catch (x) { toast(x.message, { error: true }); }
      occupe = false; window.Avis?.charger(); return rendre();
    }
    if (b.dataset.ve === 'methode') return methode(b.dataset.lien);
    if (b.dataset.ve === 'voir') return voir();
    if (b.dataset.ve?.startsWith('maj-')) return Maj.clic(b);
    if (b.dataset.ve === 'ed-article') return Editeur.depuis(b.dataset.lien, b.dataset.titre);
    if (b.dataset.ve?.startsWith('ed-')) return Editeur.clic(b);
    if (b.closest('#veEd')) return;
    if (b.closest('#veComp')) return Comparer.clic(b);
    if (b.dataset.hubOpen) { fermer(); openSettings('models'); return Hub.onClick(e, $('#tabBody')); }
    if (window.Hub) Hub.onClick(e, $('#veCorps'));
  });
  modal.addEventListener('submit', (e) => { if (e.target.closest('#veEd')) { e.preventDefault(); return void Editeur.envoi(e.target); } if (e.target.id === 'veArticle') { e.preventDefault(); if (!lecture) methode(colle.trim()); } });
  modal.addEventListener('input', (e) => { if (e.target.id === 'veLien') colle = e.target.value; if (e.target.closest('#veComp')) Comparer.saisie(e); if (e.target.closest('#veEd')) Editeur.saisie(e); });
  modal.addEventListener('toggle', (e) => { if ('edDiff' in e.target.dataset) Editeur.deplie(e.target); }, true);
  modal.addEventListener('change', (e) => {
    if (e.target.closest('#veEd')) return;
    if (e.target.closest('#veComp')) return Comparer.saisie(e);
    if (e.target.id === 'veAuto') api('/api/veille', { json: { active: e.target.checked } }).catch((x) => toast(x.message, { error: true }));
    else window.Hub?.onChange(e, $('#veCorps'));
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !modal.hidden && !$('.g-modal')) { e.stopPropagation(); fermer(); } }, true);
  window.addEventListener('seydam:lang', () => { nommer(); rendre(); });
  nommer();
  window.Veille = { ouvrir, fermer, rendre, sync: () => { bouton.hidden = !(admin() || modeles() || comparer() || methodes()); } };
  Veille.sync();
})();
