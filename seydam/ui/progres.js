// Seydam AI — Progrès (Savoirs) : propositions tirées des corrections, essai à part, accord, retour arrière ; et veille.
(() => {
  let D = null, corps = null, occupe = false, minuteur = 0;
  const err = (e) => toast(e.message || String(e), { error: true });
  const date = (s) => new Date(s * 1000).toLocaleDateString(I18N.lang, { day: 'numeric', month: 'short', year: 'numeric' });
  const ETATS = { appliquee: nt('Appliquée'), refusee: nt('Refusée'), annulee: nt('Annulée') };
  const VERDICT = { mieux: ['ok', nt('mieux')], pareil: ['mid', nt('pareil')], 'moins bien': ['bad', nt('moins bien')] };
  const visible = () => corps?.isConnected && !$('#svModal').hidden && $('#svTabs [data-tab="progres"]')?.classList.contains('on');

  async function rendre(b) {
    if (corps !== b) { corps = b; b.addEventListener('click', clic); b.addEventListener('change', regler); }
    if (!D) b.innerHTML = `<p class="sub">${tr('Chargement…')}</p>`;
    try { D = await api('/api/progres'); } catch (e) { if (visible()) b.innerHTML = `<p class="sub">${esc(e.message)}</p>`; return; }
    dessiner();
  }
  function dessiner() {
    clearTimeout(minuteur);
    if (!visible() || !D) return;
    const att = D.propositions.filter((p) => p.etat === 'proposee'), faites = D.propositions.filter((p) => p.etat !== 'proposee');
    const ouverts = new Set($$('details[open]', corps).map((d) => d.dataset.k));
    corps.innerHTML = `<div class="sv-head"><div><p class="sub">${tr("Seydam relit tes corrections et propose de meilleures habitudes. Il les essaie à part, puis tu décides. Il ne change jamais seul sa sécurité, ses droits, ses tests ni son code.")}</p></div></div>
      <div class="pg-barre"><button type="button" class="btn primary" data-pg="chercher" ${occupe || !D.aEtudier || !D.modele ? 'disabled' : ''}>${occupe ? '<span class="spin"></span> ' + tr('Je relis tes corrections…') : icon('grad') + ' ' + tr('Chercher un progrès')}</button>
        <small>${tr('Corrections à étudier : {n}', { n: D.aEtudier })}${D.aExpliquer ? ' · ' + tr('Réponses mal notées sans correction : {n}', { n: D.aExpliquer }) : ''}</small></div>
      ${!D.modele ? `<p class="pg-note">${tr("Aucun modèle n'est prêt : choisis-en un, puis réessaie.")}</p>` : D.modele.distant ? `<p class="pg-note">${tr('Tes corrections seront envoyées à {name}, un modèle distant.', { name: esc(D.modele.nom) })}</p>` : ''}
      ${att.map(carte).join('') || (D.aEtudier ? '' : `<div class="sv-empty">${icon('grad')}<h4>${tr('Rien à étudier pour le moment')}</h4><p>${tr('Quand une réponse ne te convient pas, corrige-la avec le crayon : Seydam pourra en tirer une habitude.')}</p></div>`)}
      ${faites.length ? `<h5>${tr('Historique')}</h5><div class="sv-list">${faites.map((p) => `<div class="pg-ligne"><div><b>${esc(p.titre)}</b><small>${tr(ETATS[p.etat])} · ${date(p.applique || p.cree)}</small></div>${p.etat === 'appliquee' && D.peutAppliquer ? `<button type="button" class="btn sm" data-pg="annuler" data-id="${p.id}">${tr('Revenir en arrière')}</button>` : ''}</div>`).join('')}</div>` : ''}
      ${D.veille ? veille(D.veille) : ''}`;
    $$('details', corps).forEach((d) => { d.open = ouverts.has(d.dataset.k); });
    if (att.some((p) => p.enCours && !p.enCours.erreur)) minuteur = setTimeout(() => visible() && rendre(corps), 1500);
  }
  function carte(p) {
    const e = p.essai, c = p.enCours, marche = c && !c.erreur;
    const verdict = !e ? '' : e.pire ? ['bad', nt("L'essai a dégradé une réponse : à refuser.")] : e.mieux ? ['ok', nt('Les réponses sont meilleures avec cette habitude.')] : ['mid', nt("Aucune amélioration mesurée : l'intérêt n'est pas prouvé.")];
    return `<article class="pg-carte"><header><b>${esc(p.titre)}</b><span class="sv-tag">${p.competence ? tr('Améliore « {name} »', { name: esc(p.competenceNom) }) : tr('Nouvelle compétence')}</span></header>
      <p>${esc(p.pourquoi)}</p>
      <details data-k="c${p.id}"><summary>${tr('Ce qui changerait')}</summary>${p.avant ? `<small>${tr('Avant')}</small><pre>${esc(p.avant)}</pre><small>${tr('Après')}</small>` : ''}<pre>${esc(p.consignes)}</pre>${!p.competence && p.description ? `<small>${tr('Utilisée pour : {quoi}', { quoi: esc(p.description) })}</small>` : ''}</details>
      <details data-k="p${p.id}"><summary>${tr("D'où vient cette idée")}</summary>${p.preuves.map((x) => `<blockquote><small>${esc(x.question)}</small>${esc(x.correction)}</blockquote>`).join('')}</details>
      ${e ? `<div class="pg-essai"><span class="sv-pill ${verdict[0]}">${tr('Mieux : {a} · pareil : {b} · moins bien : {c}', { a: e.mieux, b: e.pareil, c: e.pire })}</span> ${tr(verdict[1])}
        <details data-k="e${p.id}"><summary>${tr('Voir les réponses')}</summary>${e.lignes.map((l) => `<div class="pg-comp"><b>${esc(l.question)} <span class="sv-pill ${VERDICT[l.verdict][0]}">${tr(VERDICT[l.verdict][1])}</span></b><div><small>${tr('Avant')}</small><pre>${esc(l.avant)}</pre></div><div><small>${tr('Après')}</small><pre>${esc(l.apres)}</pre></div></div>`).join('')}</details></div>` : ''}
      ${marche ? `<div class="pg-essai" role="status"><span class="spin"></span> ${tr('Essai en cours : question {a} sur {n}', { a: Math.min(c.fait + 1, c.total), n: c.total })}<div class="progress"><i style="width:${c.total ? 100 * c.fait / c.total : 0}%"></i></div></div>` : c?.erreur ? `<p class="pg-note bad">${esc(I18N.err(c.code, null, c.erreur))}</p>` : ''}
      <footer>${e && !e.pire && D.peutAppliquer ? `<button type="button" class="btn primary" data-pg="appliquer" data-id="${p.id}" ${marche ? 'disabled' : ''}>${tr('Appliquer')}</button>` : ''}
        <button type="button" class="btn${e ? '' : ' primary'}" data-pg="essayer" data-id="${p.id}" ${marche || !D.modele ? 'disabled' : ''}>${e ? tr('Refaire un essai') : tr('Essayer')}</button>
        <button type="button" class="btn ghost" data-pg="refuser" data-id="${p.id}" ${marche ? 'disabled' : ''}>${tr('Refuser')}</button>
        ${e ? '' : `<small>${tr('Environ {n} appels au modèle', { n: p.nbQuestions * 4 })}</small>`}</footer></article>`;
  }
  function veille(v) {
    const lien = (u, t) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`, art = (g) => v.articles.filter((a) => a.genre === g);
    const col = (t, l) => (l.length ? `<div><h5>${t}</h5><ul>${l.map((a) => `<li>${lien(a.lien, a.titre)} <small>${esc(a.source)} · ${date(a.date)}</small></li>`).join('')}</ul></div>` : '');
    return `<section class="pg-veille"><div class="sv-head"><div><h3>${tr('Veille')}</h3><p class="sub">${tr("Failles connues des composants de Seydam, alertes de sécurité et nouveautés de l'IA. Elle informe, elle n'installe rien. Seuls les noms et versions des composants sont envoyés à la base publique OSV.")}</p></div>
        <button type="button" class="btn" data-pg="veille" ${occupe ? 'disabled' : ''}>${tr('Vérifier maintenant')}</button></div>
      <label class="pg-coche"><input type="checkbox" data-pg-veille ${v.active ? 'checked' : ''}> ${tr('Vérifier chaque jour')}</label>
      ${v.date ? `<p class="${v.failles.length ? 'pg-note bad' : 'pg-note'}">${v.erreurs.includes('OSV') ? tr("La base des failles n'a pas répondu : résultat précédent conservé.") : v.failles.length ? tr('Failles connues dans les composants de Seydam : {n}', { n: v.failles.length }) : tr('Aucune faille connue parmi les composants vérifiés ({n}).', { n: v.composants })} <small>${date(v.date)}</small></p>
        ${v.failles.length ? `<ul class="pg-failles">${v.failles.map((f) => `<li><b>${esc(f.paquet)} ${esc(f.version)}</b> ${lien(f.lien, f.id)} ${esc(f.resume)} <small>${f.corrige ? tr('Corrigée dans la version {v}', { v: esc(f.corrige) }) : tr('Pas encore de correction')}</small></li>`).join('')}</ul>` : ''}
        <div class="pg-cols">${col(tr('Sécurité'), art('securite'))}${col(tr('Nouveautés IA'), art('ia'))}</div>${v.erreurs.length ? `<small>${tr('Sources injoignables : {noms}', { noms: esc(v.erreurs.join(', ')) })}</small>` : ''}` : ''}</section>`;
  }
  async function clic(e) {
    const b = e.target.closest('[data-pg]'); if (!b || b.disabled || !visible()) return;
    const g = b.dataset.pg, id = b.dataset.id;
    try {
      if (g === 'chercher' || g === 'veille') {
        occupe = true; dessiner();
        const r = await api(g === 'veille' ? '/api/progres/veille/lancer' : '/api/progres/chercher', { method: 'POST' });
        if (g === 'chercher' && !r.trouvees) toast(tr("Pas d'habitude à tirer de ces corrections pour l'instant."));
      } else await api(`/api/progres/${id}/${g}`, { method: 'POST' });
      if (g === 'appliquer') toast(tr('Appliquée. Tu peux revenir en arrière à tout moment.'));
    } catch (x) { err(x); }
    occupe = false; if (visible()) rendre(corps);
  }
  async function regler(e) { if (!e.target.matches('[data-pg-veille]')) return; try { D.veille = await api('/api/progres/veille', { json: { active: e.target.checked } }); } catch (x) { err(x); } dessiner(); }
  window.Progres = { rendre };
})();
