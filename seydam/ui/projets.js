// Seydam AI — Projets (Studio) : la liste de ses projets sur tous ses appareils, l'avancement, l'entretien et la documentation.
(() => {
  let L = null, cur = null, D = null, E = null, doc = null, archives = false, occupe = false, zone = null;
  const err = (e) => toast(e.message || String(e), { error: true });
  const ICONE = { web: 'globe', jeu: 'gamepad', mobile: 'phone', bureau: 'monitor', cli: 'terminal', api: 'database', donnees: 'chart', autre: 'sparkles' };
  const POINTS = {   // constat, puis demande proposée à Seydam
    failles: [nt('Dépendances avec une faille connue : {n}'), nt('Mets à jour les dépendances qui ont une faille connue, puis lance les tests. Dépendances concernées : {liste}')],
    readme: [nt("Aucun README utile : une autre personne ne saurait pas lancer le projet."), nt("Écris un README.md clair : à quoi sert le projet, comment l'installer, le lancer et le tester.")],
    docs_agees: [nt('Le code a changé, pas la documentation depuis {n} jours.'), nt('Compare la documentation au code actuel et mets à jour ce qui est devenu faux.')],
    tests: [nt('Aucun test automatique trouvé.'), nt('Ajoute des tests automatiques pour les fonctions les plus importantes, puis lance-les.')],
    notes: [nt('Notes TODO ou FIXME laissées dans le code : {n}'), nt('Fais la liste des notes TODO et FIXME du code, dis-moi lesquelles comptent, puis propose un ordre pour les régler.')],
    modifies: [nt('Fichiers modifiés non enregistrés dans Git : {n}'), nt('Résume les modifications non enregistrées dans Git et propose un message pour les enregistrer.')],
    retard: [nt('Modifications à récupérer depuis le dépôt distant : {n}'), nt('Regarde ce qui a changé dans le dépôt distant et dis-moi comment le récupérer sans perdre mon travail.')],
    sans_git: [nt("Pas d'historique Git : impossible de revenir en arrière."), nt("Prépare un historique Git pour ce projet, avec un fichier .gitignore adapté.")],
  };
  const NIVEAU = { haut: 'err', moyen: 'warn', faible: '' };
  const post = (g, json) => api('/api/projets/' + g, { json: { path: cur, ...json } });
  const proj = () => L?.find((p) => p.path === cur);

  /** La liste de la personne, tous appareils confondus ; la première fois, y verse les projets que seul ce navigateur connaissait. */
  async function charger() {
      L = (await api('/api/projets')).projets;
      let vus = []; try { vus = JSON.parse(localStorage.getItem('seydam.projects') || '[]').map((p) => p.path); } catch { /* liste abîmée : ignorée */ }
      if (vus.some((p) => !L.some((x) => x.path.toLowerCase() === p.toLowerCase())) && !localStorage.getItem('seydam.projetsRepris')) L = (await api('/api/projets/importer', { json: { paths: vus } })).projets;
      localStorage.setItem('seydam.projetsRepris', '1');
      return L;
  }
  async function monter(el) {
    zone = el; dessiner();
    try { await charger(); } catch (e) { if (zone?.isConnected) zone.innerHTML = `<p class="fine">${esc(e.message)}</p>`; return; }
    dessiner();
  }
  function dessiner() {
    if (!zone?.isConnected) return;
    zone.onclick = clic;
    if (!L) { zone.innerHTML = `<p class="sub"><span class="spin"></span> ${tr('Chargement…')}</p>`; return; }
    const p = proj(); if (cur && p && !p.absent) return void detail(p);
    cur = null;
    const vus = L.filter((x) => archives || !x.archive), na = L.filter((x) => x.archive).length;
    zone.innerHTML = `${vus.length ? `<div class="pj-grille">${vus.map(carte).join('')}</div>` : `<div class="sv-empty">${icon('folder')}<h4>${tr("Aucun projet pour l'instant")}</h4><p>${tr('Les projets créés ou ouverts dans le Studio apparaissent ici, sur tous tes appareils.')}</p></div>`}
      ${na ? `<button type="button" class="btn ghost" data-pj="archives">${archives ? tr('Masquer les projets archivés') : tr('Projets archivés : {n}', { n: na })}</button>` : ''}`;
  }
  const barre = ([a, n]) => (n ? `<div class="pj-av"><span class="progress"><i style="width:${Math.round(100 * a / n)}%"></i></span><small>${tr('Tâches : {a} sur {n}', { a, n })}</small></div>` : '');
  function etiquettes(p) {
    return `${p.enMarche ? `<span class="tag-s acc">${tr('en marche')}</span>` : ''}${p.git?.modifies ? `<span class="tag-s">${tr('{n} modifiés', { n: p.git.modifies })}</span>` : ''}${p.droit !== 'owner' ? `<span class="tag-s">${tr('partagé')}</span>` : ''}${p.archive ? `<span class="tag-s">${tr('archivé')}</span>` : ''}`;
  }
  function carte(p) {
    if (p.absent) return `<article class="pj-carte absent" data-path="${esc(p.path)}"><header>${icon('folder')}<b>${esc(p.nom)}</b></header><p class="fine">${tr('Dossier introuvable : déplacé, supprimé ou sur un disque débranché.')}</p><div><button type="button" class="btn ghost" data-pj="oublier">${tr('Retirer de la liste')}</button></div></article>`;
    return `<article class="pj-carte" data-path="${esc(p.path)}"><header>${icon(ICONE[p.type] || 'folder')}<button type="button" class="pj-nom" data-pj="voir">${esc(p.nom)}</button>
        <button type="button" class="pj-ep" data-pj="epingler" aria-pressed="${p.epingle}" title="${p.epingle ? tr('Ne plus épingler') : tr('Épingler')}" aria-label="${p.epingle ? tr('Ne plus épingler') : tr('Épingler')}">${icon('flag')}</button></header>
      ${barre(p.taches)}${p.suivante ? `<p class="fine">${tr('Ensuite :')} ${esc(p.suivante)}</p>` : ''}<footer>${etiquettes(p)}<small>${p.modifie ? I18N.ago(p.modifie) : ''}</small></footer></article>`;
  }
  function detail(p) {
    zone.innerHTML = `<div class="pj-detail"><header class="pj-tete"><button type="button" class="btn ghost" data-pj="retour">${icon('chevron')}<span>${tr('Tous les projets')}</span></button><h2>${esc(p.nom)}</h2>${etiquettes(p)}
        <span class="spacer"></span><button type="button" class="btn primary" data-pj="ouvrir">${icon('code')} ${tr('Ouvrir dans le Studio')}</button></header>
      <p class="fine pj-chemin">${esc(p.path)}${p.git ? ` · ${icon('steps')} ${esc(p.git.branche)}${p.git.message ? ` · ${esc(p.git.message)}` : ''}` : ''}</p>${barre(p.taches)}
      <section class="st-card"><div class="st-card-h">${icon('wrench')}<div><h3>${tr('Entretien')}</h3><small>${tr('Un contrôle du dossier, sur demande. Rien n\'est modifié : tu choisis ensuite ce que Seydam doit corriger.')}</small></div></div>
        ${E ? entretien() : ''}<div class="pj-act"><button type="button" class="btn${E ? '' : ' primary'}" data-pj="controler" ${occupe ? 'disabled' : ''}>${occupe ? `<span class="spin"></span> ${tr('Contrôle…')}` : tr('Contrôler')}</button>
          <label class="pj-coche"><input type="checkbox" id="pjFailles" ${localStorage.getItem('seydam.pjFailles') === '1' ? 'checked' : ''}> ${tr('Chercher aussi les failles connues (envoie les noms et versions des dépendances à la base publique OSV)')}</label></div></section>
      <section class="st-card"><div class="st-card-h">${icon('book')}<div><h3>${tr('Documentation')}</h3><small>${tr('Les fichiers Markdown du projet, avec leurs diagrammes.')}</small></div>
          <button type="button" class="btn" data-pj="rediger">${icon('sparkles')} ${D?.length ? tr('Mettre à jour') : tr('Rédiger')}</button></div>
        ${!D ? `<p class="fine"><span class="spin"></span> ${tr('Chargement…')}</p>` : D.length ? `<div class="pj-docs"><nav aria-label="${tr('Documentation')}">${D.map((d) => `<button type="button" data-pj="doc" data-f="${esc(d.fichier)}" aria-current="${doc === d.fichier}"><b>${esc(d.titre)}</b><small>${esc(d.fichier)}</small></button>`).join('')}</nav><article class="md" id="pjDoc" dir="auto"></article></div>` : `<p class="fine">${tr("Ce projet n'a pas encore de documentation.")}</p>`}</section>
      <div class="pj-act"><button type="button" class="btn ghost" data-pj="archiver">${p.archive ? tr('Désarchiver') : tr('Archiver')}</button><button type="button" class="btn ghost" data-pj="oublier">${tr('Retirer de la liste')}</button><small>${tr("Le dossier n'est jamais supprimé.")}</small></div></div>`;
    if (doc) lireDoc();
  }
  const parPaquet = () => { const m = new Map(); for (const f of E.failles) { const k = `${f.paquet} ${f.version}`; m.set(k, [...(m.get(k) || []), f]); } return [...m]; };
  function entretien() {
    if (!E.points.length) return `<p class="pj-ok">${icon('check')} ${tr('Rien à signaler.')}</p>${E.injoignable ? `<p class="fine">${tr("La base des failles n'a pas répondu.")}</p>` : ''}`;
    return `<ul class="pj-points">${E.points.map((x) => `<li><span class="tag-s ${NIVEAU[x.niveau]}">${x.niveau === 'haut' ? tr('important') : x.niveau === 'moyen' ? tr('à prévoir') : tr('à noter')}</span><div>${tr(POINTS[x.id][0], { n: x.n })}
        ${x.id === 'failles' ? `${parPaquet().map(([nom, l]) => `<details><summary>${esc(nom)} <small>(${l.length})</small></summary><ul>${l.map((f) => `<li>${esc(f.resume || f.id)} <a href="${esc(f.lien)}" target="_blank" rel="noopener noreferrer">${esc(f.id)}</a>${f.corrige ? ` <small>→ ${esc(f.corrige)}</small>` : ''}</li>`).join('')}</ul></details>`).join('')}${E.omises ? `<small>${tr('Autres signalements non détaillés : {n}', { n: E.omises })}</small>` : ''}` : ''}</div>
        <button type="button" class="btn" data-pj="demander" data-id="${x.id}">${tr('Demander à Seydam')}</button></li>`).join('')}</ul>${E.injoignable ? `<p class="fine">${tr("La base des failles n'a pas répondu.")}</p>` : ''}`;
  }
  async function lireDoc() {
    const f = doc, el = $('#pjDoc', zone); if (!el) return;
    try { const r = await api('/api/studio/file', { json: { path: cur, file: f } }); if (doc === f && el.isConnected) el.innerHTML = md(r.content); } catch (e) { el.innerHTML = `<p class="fine">${esc(e.message)}</p>`; }
  }
  async function voir(path) {
    cur = path; D = E = doc = null; dessiner(); zone.scrollIntoView({ block: 'nearest' });
    try { const r = await post('docs'); if (cur !== path) return; D = r.docs; doc = D[0]?.fichier || null; } catch (e) { err(e); D = []; }
    dessiner();
  }
  /** ouvre le projet et prépare la demande : la personne la relit et l'envoie elle-même */
  async function demander(texte) {
    const chemin = cur; await Studio.openPath(chemin);
    if (Studio.cur?.path !== chemin) return;
    const i = $('#input'); i.value = texte; i.dispatchEvent(new Event('input', { bubbles: true })); i.focus();
  }
  async function clic(e) {
    const b = e.target.closest('[data-pj]'); if (!b || b.disabled) return;
    const g = b.dataset.pj, path = b.closest('.pj-carte')?.dataset.path || cur, p = L.find((x) => x.path === path);
    try {
      if (g === 'voir') return voir(path);
      if (g === 'retour') { cur = null; return dessiner(); }
      if (g === 'ouvrir') return Studio.openPath(cur);
      if (g === 'archives') { archives = !archives; return dessiner(); }
      if (g === 'doc') { doc = b.dataset.f; $$('[data-pj="doc"]', zone).forEach((x) => x.setAttribute('aria-current', x === b)); return lireDoc(); }
      if (g === 'rediger') return demander(D?.length ? tr('Relis la documentation du projet et mets-la à jour d\'après le code actuel, diagrammes compris. Dis-moi ce que tu as changé.')
        : tr("Rédige la documentation du projet : un README.md (à quoi il sert, installation, lancement, tests) et docs/architecture.md avec un diagramme mermaid des parties principales. Appuie-toi seulement sur ce que tu lis dans le code."));
      if (g === 'demander') return demander(tr(POINTS[b.dataset.id][1], { liste: [...new Set(E.failles.map((f) => `${f.paquet} ${f.version}`))].join(', ') }));
      if (g === 'controler') {
        const failles = $('#pjFailles', zone).checked, ici = cur; localStorage.setItem('seydam.pjFailles', failles ? '1' : '0');
        occupe = true; dessiner();
        try { const r = await post('entretien', { failles }); if (cur === ici) E = r; } finally { occupe = false; }
        return dessiner();
      }
      if (g === 'epingler') L = (await api('/api/projets/regler', { json: { path, epingle: !p.epingle } })).projets;
      if (g === 'archiver') { L = (await api('/api/projets/regler', { json: { path, archive: !p.archive } })).projets; cur = null; }
      if (g === 'oublier') { if (!confirm(tr("Retirer « {name} » de la liste ? Le dossier reste intact.", { name: p.nom }))) return; L = (await api('/api/projets/regler', { json: { path, oublier: true } })).projets; cur = null; }
      dessiner();
    } catch (x) { err(x); dessiner(); }
  }
  window.Projets = { monter, charger };
})();
