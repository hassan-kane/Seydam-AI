// Seydam AI — plugins de la communauté, dans Savoirs → Kits. Seuls ceux que l'équipe a validés et signés sont proposés (seydam/plugins.py).
// Une application s'affiche dans un cadre isolé : ni réseau, ni fichiers, ni accès au reste de Seydam.
(() => {
  const P = { etat: null, occupe: false };
  const actif = () => window.Fonctions?.active('plugins') ?? true;
  async function charger() { P.etat = actif() ? await api('/api/plugins').catch(() => null) : null; }

  const contenu = (c = {}) => [c.apps && tr('Applications : {n}', { n: c.apps }), c.skills && tr('Compétences : {n}', { n: c.skills }), c.collections && tr('Collections : {n}', { n: c.collections })].filter(Boolean).join(' · ');
  function html() {
    const e = P.etat; if (!e) return '';
    return `<section class="sv-sec" id="plSec"><div class="sv-head"><div><h3>${tr('Plugins de la communauté')}</h3>
      <p class="sub">${tr("Des ajouts faits par d'autres personnes, relus et signés par l'équipe de Seydam. Un plugin ne lance aucun programme sur ta machine, et ses applications restent dans un cadre isolé, sans Internet.")}</p></div>
      ${e.ouvert ? `<button type="button" class="btn" data-pl="chercher" ${P.occupe ? 'disabled' : ''}>${icon('refresh')}<span>${tr('Chercher les plugins')}</span></button>` : ''}</div>
      ${e.retires.map((r) => `<p class="sv-risk">${icon('info')}${esc(tr("L'équipe de Seydam a retiré « {nom} » : {raison} Ses applications ne s'ouvrent plus. Tu peux le désinstaller plus bas.", { nom: r.name, raison: r.raison }))}</p>`).join('')}
      ${e.plugins.length ? `<div class="sv-list">${e.plugins.map((p) => `<div class="sv-row"><span class="sv-ic">${icon('package')}</span><div class="grow"><b>${esc(p.name)} <small class="sv-ver">${esc(p.version)}</small></b>
        <small>${esc(p.description)}</small><small>${esc([p.author, p.license, contenu(p.contenu), I18N.size(p.octets)].filter(Boolean).join(' · '))}</small></div>
        ${p.installe && !p.neuf ? `<span class="sv-tag acc">${tr('Installé')}</span>` : e.peut ? `<button type="button" class="btn" data-pl="voir" data-id="${esc(p.id)}" ${P.occupe ? 'disabled' : ''}>${p.neuf ? tr('Mettre à jour') : tr('Voir et installer')}</button>` : ''}</div>`).join('')}</div>`
        : `<p class="sv-none">${tr("Aucun plugin publié pour l'instant.")}</p>`}</section>`;
  }
  const boutons = (kit) => (actif() && !P.etat?.retires.some((r) => r.id === kit.id) ? (kit.items.apps || []).map((a) => `<button type="button" class="btn" data-pl="ouvrir" data-id="${esc(kit.id)}" data-app="${esc(a.id)}" data-nom="${esc(a.name)}">${icon('play')}<span>${esc(a.name)}</span></button>`).join('') : '');

  function ouvrir(kit, app, nom) {
    let d = $('#plDialog'); if (d) d.remove();
    d = document.createElement('dialog'); d.id = 'plDialog'; d.className = 'pl-dialog'; d.setAttribute('aria-label', nom);
    const langue = encodeURIComponent(I18N.lang), theme = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
    d.innerHTML = `<header><b>${esc(nom)}</b><small>${tr('Application isolée, sans Internet')}</small><button type="button" class="icon-btn" title="${esc(tr('Fermer'))}" aria-label="${esc(tr('Fermer'))}">${icon('x')}</button></header>
      <iframe sandbox="allow-scripts" referrerpolicy="no-referrer" title="${esc(nom)}" src="/api/plugins/app/${encodeURIComponent(kit)}/${encodeURIComponent(app)}#lang=${langue}&theme=${theme}"></iframe>`;
    d.querySelector('button').onclick = () => d.close();
    d.addEventListener('close', () => d.remove());
    document.body.append(d); d.showModal();
  }
  /** Clic dans la page des kits ; `montrer(aperçu)` affiche l'aperçu habituel d'un kit, `redessiner` la page. */
  async function clic(e, montrer, redessiner) {
    const b = e.target.closest('[data-pl]'); if (!b) return false;
    const k = b.dataset.pl;
    if (k === 'ouvrir') { ouvrir(b.dataset.id, b.dataset.app, b.dataset.nom); return true; }
    if (P.occupe) return true;
    P.occupe = true; redessiner();
    try {
      if (k === 'chercher') P.etat = await api('/api/plugins/chercher', { json: {} });
      else montrer(await api('/api/plugins/apercu', { json: { id: b.dataset.id } }));
    } catch (ex) { toast(ex.message, { error: true }); }
    P.occupe = false; redessiner(); return true;
  }
  window.Plugins = { charger, html, boutons, clic, ouvrir, P };
})();
