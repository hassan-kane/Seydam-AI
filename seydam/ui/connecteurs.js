// Seydam AI — Connecteurs : chacun relie ses propres comptes (Réglages → Outils connectés). Jamais de mot de passe ici.
(() => {
  let L = null, zone = null, cle = null, attend = null, occupe = null, minuteur = 0;
  const QUOI = [nt('Jira et Confluence'), nt('Dépôts, tickets et demandes de fusion'), nt('Projets, tickets et demandes de fusion'), nt('Pages et bases de données'), nt('Tickets et projets'),
    nt('Maquettes et composants'), nt('Créations et modèles'), nt('Erreurs de tes applications')];   // textes envoyés par le serveur
  const ACCORD = { ask: nt('Toujours demander'), read: nt('Lecture seule sans demander'), all: nt('Tout autoriser') };
  const local = () => ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
  const err = (e) => toast(e.message || String(e), { error: true });

  function monter(el) {
    zone = el;
    if (!el || (window.Fonctions && !Fonctions.active('connecteurs'))) { if (el) el.innerHTML = ''; return; }
    el.onclick = clic; el.onchange = regler;
    if (L) dessiner(); else relire();
  }
  async function relire() {
    try { L = (await api('/api/connecteurs')).connecteurs; } catch (e) { if (zone?.isConnected) zone.innerHTML = `<p class="fine">${esc(e.message)}</p>`; return; }
    dessiner();
  }
  function dessiner() {
    if (!zone?.isConnected || !L) return;
    const ouverts = new Set($$('details[open]', zone).map((d) => d.dataset.k));
    zone.innerHTML = `<h4>${tr('Mes comptes')}</h4>
      <p class="sub">${tr('Relie tes comptes pour que Seydam y cherche et y agisse avec ton accord. Tu autorises Seydam sur le site du service : ton mot de passe ne passe jamais ici. Personne d\'autre ne se sert de tes comptes.')}</p>
      ${local() ? '' : `<p class="fine">${tr("Si un service refuse, relie-le depuis l'ordinateur où Seydam est installé : il restera relié ici aussi.")}</p>`}
      <div class="cx-liste">${[...L].sort((a, b) => b.relie - a.relie).map(carte).join('')}</div>`;
    $$('details', zone).forEach((d) => { d.open = ouverts.has(d.dataset.k); });
  }
  function carte(c) {
    const pris = occupe === c.id, etat = !c.relie ? '' : c.arefaire ? `<span class="tag-s err">${tr('à relier de nouveau')}</span>` : `<span class="tag-s acc">${tr('relié')}</span>`;
    const relier = `<button type="button" class="btn${c.relie && !c.arefaire ? '' : ' primary'}" data-cx="relier" ${pris ? 'disabled' : ''}>${attend === c.id ? `<span class="spin"></span> ${tr('En attente…')}` : tr('Relier')}</button>`;
    return `<article class="cx-carte" data-id="${c.id}"><header><span class="cx-ic" aria-hidden="true">${esc(c.nom[0])}</span><div><b>${esc(c.nom)}</b> ${etat}<small>${tr(c.quoi)}</small></div>
      ${c.relie && !c.arefaire ? `<label class="switch" title="${tr('Activer')}"><input type="checkbox" data-cx-actif aria-label="${tr('Activer')}" ${c.actif ? 'checked' : ''}><i></i></label>` : cle === c.id ? '' : relier}</header>
      ${attend === c.id ? `<p class="fine">${tr("Autorise Seydam dans l'onglet qui vient de s'ouvrir, puis reviens ici.")}</p>` : ''}
      ${cle === c.id ? `<form class="cx-cle"><p class="fine">${tr('Crée une clé personnelle limitée à ce que Seydam doit voir, puis colle-la ici.')} <a href="${esc(c.cle)}" target="_blank" rel="noopener noreferrer">${tr('Créer une clé')}</a></p>
        <input type="password" name="cle" autocomplete="off" spellcheck="false" aria-label="${tr('Clé personnelle')}" placeholder="${tr('Clé personnelle')}">
        <div class="ap-actions"><button type="button" class="btn primary" data-cx="cle">${tr('Relier')}</button><button type="button" class="btn ghost" data-cx="fermer">${tr('Annuler')}</button></div></form>` : ''}
      ${c.erreur ? `<small class="mcp-err">${esc(c.erreur)}</small>` : ''}
      ${c.relie && !c.arefaire ? `<div class="cx-reglages"><select data-cx-accord aria-label="${tr('Accord avant chaque appel')}">${Object.entries(ACCORD).map(([k, v]) => `<option value="${k}" ${c.accord === k ? 'selected' : ''}>${tr(v)}</option>`).join('')}</select>
          <button type="button" class="btn" data-cx="tester" ${pris ? 'disabled' : ''}>${pris ? tr('Connexion…') : tr('Tester')}</button></div>
        ${c.outils.length ? `<details class="mcp-tools" data-k="${c.id}"><summary>${tr('{n} outils', { n: c.outils.length })}</summary>${c.outils.map((t) => `<label class="mcp-tool"><span class="switch"><input type="checkbox" data-cx-outil="${esc(t.nom)}" ${t.actif ? 'checked' : ''}><i></i></span>
          <span><b>${esc(t.nom)}</b>${t.lecture ? `<span class="tag-s">${tr('lecture')}</span>` : ''}<small>${esc(t.description)}</small></span></label>`).join('')}</details>` : ''}` : ''}
      ${c.relie ? `<button type="button" class="btn ghost cx-retirer" data-cx="retirer">${tr('Retirer')}</button>` : ''}</article>`;
  }
  async function geste(id, g, json) {
    occupe = id; dessiner();
    try { const r = await api(`/api/connecteurs/${id}/${g}`, { json: json || {} }); if (r.connecteurs) L = r.connecteurs; return r; }
    catch (e) { err(e); await relire(); return null; } finally { occupe = null; dessiner(); }
  }
  const nom = (id) => L.find((c) => c.id === id).nom;
  async function verifier(id) {     // le compte vient d'être relié : on lit ses outils tout de suite
    const r = await geste(id, 'tester');
    if (r) toast(tr('{name} est relié : {n} outils', { name: nom(id), n: r.connecteurs.find((c) => c.id === id).outils.length }));
  }
  async function clic(e) {
    const b = e.target.closest('[data-cx]'); if (!b || b.disabled) return;
    const id = b.closest('.cx-carte').dataset.id, c = L.find((x) => x.id === id), g = b.dataset.cx;
    if (g === 'fermer') { cle = null; return dessiner(); }
    if (g === 'relier' && c.cle) { cle = id; dessiner(); return $('.cx-cle input', zone)?.focus(); }
    if (g === 'relier') {
      const w = open('about:blank', '_blank');     // ouvert pendant le clic, sinon le navigateur le bloque
      if (!w) return toast(tr("Ton navigateur a bloqué l'ouverture de l'onglet : autorise-la, puis réessaie."), { error: true });
      w.opener = null;
      const r = await geste(id, 'relier');
      if (!r) return w.close();
      w.location.href = r.url; attend = id; dessiner(); return suivre(id, c.depuis, Date.now() + 600000);
    }
    if (g === 'cle') {
      const r = await geste(id, 'cle', { cle: $('.cx-cle input', zone).value });
      if (r) { cle = null; await verifier(id); }
      return;
    }
    if (g === 'tester') return verifier(id);
    if (g === 'retirer' && confirm(tr('Retirer {name} de Seydam ?', { name: c.nom }))) {
      const r = await geste(id, 'retirer');
      if (r) toast(r.annule ? tr('{name} est retiré.', { name: c.nom }) : tr("{name} est retiré d'ici. Pour couper aussi l'accès de son côté, retire Seydam dans les réglages de ton compte.", { name: c.nom }), { ms: 7000 });
    }
  }
  function suivre(id, avant, fin) {
    clearTimeout(minuteur);
    minuteur = setTimeout(async () => {
      if (attend !== id) return;
      if (Date.now() > fin || !zone?.isConnected) { attend = null; return dessiner(); }
      const l = await api('/api/connecteurs').then((r) => r.connecteurs).catch(() => null), c = l?.find((x) => x.id === id);
      if (c?.relie && !c.arefaire && c.depuis !== avant) { L = l; attend = null; return verifier(id); }
      suivre(id, avant, fin);
    }, 2500);
  }
  function regler(e) {
    const t = e.target, id = t.closest('.cx-carte')?.dataset.id; if (!id) return;
    if (t.dataset.cxActif !== undefined) geste(id, 'regler', { actif: t.checked });
    else if (t.dataset.cxAccord !== undefined) geste(id, 'regler', { accord: t.value });
    else if (t.dataset.cxOutil) geste(id, 'regler', { outil: t.dataset.cxOutil, outilActif: t.checked });
  }
  document.addEventListener('submit', (e) => { if (e.target.matches('.cx-cle')) { e.preventDefault(); $('[data-cx="cle"]', e.target).click(); } });
  window.Connecteurs = { monter };
})();
