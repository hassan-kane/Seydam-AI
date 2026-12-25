/* Seydam AI — Veille : nouveaux modèles pour cette machine (hub.js), sécurité des composants de Seydam et nouveautés de l'IA. */
(() => {
  const admin = () => window.can?.('reglages.admin') ?? true, modeles = () => window.can?.('modeles.admin') ?? true;
  let D = null, occupe = false;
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
      ${v.failles.length ? `<ul class="pg-failles">${v.failles.map((f) => `<li><b>${esc(f.paquet)} ${esc(f.version)}</b> ${lien(f.lien, f.id)} ${esc(f.resume)} <small>${f.corrige ? tr('Corrigée dans la version {v}', { v: esc(f.corrige) }) : tr('Pas encore de correction')}</small></li>`).join('')}</ul>` : ''}</section>`;
  }
  function actualite(v) {
    const col = (g, t) => { const l = v.articles.filter((a) => a.genre === g); return l.length ? `<div><h5>${t}</h5><ul>${l.map((a) => `<li>${lien(a.lien, a.titre)} <small>${esc(a.source)} · ${date(a.date)}</small></li>`).join('')}</ul></div>` : ''; };
    const c = col('ia', tr('Nouveautés IA')) + col('securite', tr('Alertes de sécurité'));
    return c ? `<section><h3>${tr('Actualité')}</h3><div class="pg-cols">${c}</div>${v.erreurs.length ? `<small>${tr('Sources injoignables : {noms}', { noms: esc(v.erreurs.join(', ')) })}</small>` : ''}</section>` : '';
  }
  async function rendre() {
    if (modal.hidden) return;
    const B = $('#veCorps');
    if (!B.innerHTML) B.innerHTML = `<p class="sub">${tr('Chargement…')}</p>`;
    const [hub, v] = await Promise.all([modeles() && window.Hub ? Hub.watchHTML() : '', admin() ? api('/api/veille').catch(() => D) : null]);
    D = v;
    if (modal.hidden) return;
    const ouvert = B.querySelector('.hub-orgs')?.open;
    B.innerHTML = `<p class="sub">${tr("Ce qui sort dans le monde de l'IA et ce qui peut améliorer ton Seydam. Rien n'est installé sans ton accord.")}</p>
      ${hub ? `<section>${hub}</section>` : ''}${v ? securite(v) + actualite(v) : ''}${hub || v ? '' : `<p class="sub">${tr("La veille est gérée par l'administrateur de Seydam.")}</p>`}`;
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
    if (b.dataset.hubOpen) { fermer(); openSettings('models'); return Hub.onClick(e, $('#tabBody')); }
    if (window.Hub) Hub.onClick(e, $('#veCorps'));
  });
  modal.addEventListener('change', (e) => {
    if (e.target.id === 'veAuto') api('/api/veille', { json: { active: e.target.checked } }).catch((x) => toast(x.message, { error: true }));
    else window.Hub?.onChange(e, $('#veCorps'));
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !modal.hidden) { e.stopPropagation(); fermer(); } }, true);
  window.addEventListener('seydam:lang', () => { nommer(); rendre(); });
  nommer();
  window.Veille = { ouvrir, fermer, rendre, sync: () => { bouton.hidden = !(admin() || modeles()); } };
  Veille.sync();
})();
