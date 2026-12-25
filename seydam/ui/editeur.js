/* Seydam AI — mode éditeur (page Veille) : préparer une évolution de Seydam dans une copie, lire les changements, lancer les tests, puis proposer.
   N'apparaît que si Seydam tourne depuis ses sources et si un administrateur l'a activé (Réglages → Fonctions). */
(() => {
  let D = null, attente = 0, F = { demande: '', lien: '' }, ouverts = new Set(), diffs = {}, brouillon = {}, travail = false;
  const boite = () => $('#veEd');
  const actif = () => can('reglages.admin') && S.status?.fonctions?.editeur === true;
  const jour = (s) => I18N.date(new Date(s * 1000), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const ETAPES = { copie: nt('Je prépare une copie de la version publiée…'), lecture: nt("Je lis l'article…"), agent: nt('Le modèle travaille dans la copie…'), composants: nt('Je prépare les composants à part…'),
    tests: nt('Tests en cours…'), rejoue: nt('Je rejoue les échecs, puis je compare à la version publiée…'), envoi: nt('Envoi à GitHub…') };
  const CODE = { A: nt('ajouté'), M: nt('modifié'), D: nt('supprimé') };

  function resultat(t) {
    const m = Math.max(1, Math.round(t.duree / 60));
    if (t.neufs.length) return `<div class="pg-note bad" role="status"><b>${tr('Tests en échec à cause de ce changement : {n}', { n: t.neufs.length })}</b></div>
      <details><summary>${tr('Voir les échecs')}</summary><ul>${t.neufs.map((x) => `<li><code>${esc(x)}</code></li>`).join('')}</ul><pre class="ed-journal" tabindex="0">${esc(t.journal)}</pre></details>`;
    return `<p class="pg-note" role="status">${icon('check')} <b>${tr('Tests réussis : {n}, en {m} min', { n: I18N.number(t.reussis), m })}</b>${t.deja.length ? ` · ${tr('Aussi en échec dans la version publiée : {n}', { n: t.deja.length })}` : ''}${t.composants.length ? `<br>${tr('Essayé avec : {noms}', { noms: esc(t.composants.join(', ')) })}` : ''}</p>`;
  }
  function carte(c) {
    const e = D.enCours, marche = e?.id === c.id, pris = !!e || travail, f = c.fichiers || [], ok = c.tests && !c.tests.neufs.length, b = brouillon[c.id] || c;
    const sens = f.filter((x) => x.sensible);
    return `<article class="pg-carte" data-ed="${c.id}"><header><b>${esc(c.titre)}</b><span class="sv-tag">${c.etat === 'propose' && c.creee ? tr('Proposée sur GitHub') : ok ? tr('Testée') : f.length ? tr('À relire') : tr('En préparation')}</span></header>
      <small>${c.genre === 'faille' ? tr('Faille d’un composant') : tr('Idée')} · ${jour(c.date)}${c.modele ? ` · ${esc(c.modele)}` : ''}${c.lien ? ` · <a href="${esc(c.lien)}" target="_blank" rel="noopener noreferrer">${tr('Source')}</a>` : ''}</small>
      ${c.genre === 'idee' && c.demande !== c.titre ? `<blockquote>${esc(c.demande)}</blockquote>` : ''}
      ${c.erreur ? `<p class="pg-note bad" role="alert">${esc(I18N.err(c.code, null, c.erreur))}</p>` : ''}
      ${marche ? `<div class="pg-essai" role="status"><span class="spin"></span> ${tr(ETAPES[e.etape] || ETAPES.copie)}${e.etape === 'tests' && e.total ? ` ${tr('{a} sur {n}', { a: e.fait, n: e.total })}` : ''}${e.etape === 'agent' && e.cible ? ` <code>${esc(e.cible)}</code>` : ''}
        ${e.etape === 'envoi' ? '' : `<button type="button" class="btn" data-ve="ed-stop">${tr('Arrêter')}</button>`}</div>` : ''}
      ${!marche && !f.length && !c.erreur ? `<p class="pg-note">${tr('Préparation interrompue : supprime cette évolution, puis recommence.')}</p>` : ''}
      ${f.length ? `<details data-ed-diff ${ouverts.has(c.id) ? 'open' : ''}><summary>${tr('Lire les changements (fichiers : {n})', { n: f.length })}</summary>
        <ul>${f.map((x) => `<li><code>${esc(x.path)}</code> <small>${tr(CODE[x.code] || CODE.M)}${x.sensible ? ` · <b>${tr('sensible')}</b>` : ''}</small></li>`).join('')}</ul>
        ${diffs[c.id] === undefined ? `<p class="sub">${tr('Chargement…')}</p>` : `<pre class="diff ed-diff" tabindex="0"><code>${diffHTML(diffs[c.id])}</code></pre>`}</details>
        ${sens.length ? `<p class="pg-note">${icon('shield')} ${tr('Ce changement touche des fichiers dont dépend la sécurité : relis-les avec soin.')}</p>` : ''}` : ''}
      ${c.tests ? resultat(c.tests) : ''}
      ${!marche && f.length && !c.tests ? `<p class="sub">${c.genre === 'idee' ? tr('Lis les changements avant de lancer les tests : ils exécutent ce code sur ton ordinateur.') : tr('Les tests tournent dans la copie, pas dans ton Seydam.')}</p>` : ''}
      ${!marche && ok && !(c.etat === 'propose' && c.creee) ? `<form class="ed-form fld" data-ed-envoi><label>${tr('Titre')}<input type="text" name="titre" maxlength="200" required value="${esc(b.titre)}"></label>
        <label>${tr('Description')}<textarea name="texte" rows="6" maxlength="12000">${esc(b.texte || '')}</textarea></label>
        <div class="pg-barre"><button type="submit" class="btn primary" ${pris ? 'disabled' : ''}>${tr('Proposer sur GitHub')}</button><small>${tr('Une demande de fusion sera ouverte sur {depot}. Rien n’est fusionné ni publié.', { depot: esc((D.depot || '').replace('https://', '')) })}</small></div></form>` : ''}
      ${c.url ? `<p class="pg-note"><a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">${c.creee ? tr('Voir la demande de fusion') : tr('Terminer la demande sur GitHub')}</a></p>` : ''}
      ${!marche && (c.genre === 'idee' || c.tests?.neufs.length) ? `<details ${c.tests?.neufs.length || c.erreur ? 'open' : ''}><summary>${tr('Demander une retouche')}</summary><form class="ed-form fld" data-ed-retouche>
        <textarea name="retouche" rows="2" maxlength="6000" required aria-label="${tr('Demander une retouche')}" placeholder="${c.tests?.neufs.length ? tr('Corrige les tests qui échouent.') : tr('Ce qu’il faut changer ou préciser')}">${esc(brouillon['r' + c.id] || '')}</textarea>
        <div class="pg-barre"><button type="submit" class="btn" ${pris ? 'disabled' : ''}>${tr('Retoucher')}</button></div></form></details>` : ''}
      ${marche ? '' : `<footer>${f.length && !ok ? `<button type="button" class="btn primary" data-ve="ed-tests" ${pris ? 'disabled' : ''}>${c.tests ? tr('Relancer les tests') : tr('Lancer les tests')}</button>` : ''}
        <button type="button" class="btn ghost" data-ve="ed-effacer" ${pris ? 'disabled' : ''}>${tr('Supprimer')}</button></footer>`}</article>`;
  }
  function dessiner() {
    const B = boite(); if (!B) return;
    clearTimeout(attente);
    if (!D) { B.innerHTML = ''; return; }
    const pris = !!D.enCours || travail, foyer = B.contains(document.activeElement) ? document.activeElement : null;
    const ou = foyer && [foyer.closest('[data-ed]')?.dataset.ed, foyer.name, foyer.selectionStart];
    B.innerHTML = `<h3>${tr('Faire évoluer Seydam')}</h3><p class="sub">${tr("Seydam prépare le changement dans une copie de ses sources, le teste, puis te le propose. Le Seydam que tu utilises n'est pas touché, et rien ne part sans ton accord.")}</p>
      ${D.depot ? `<form class="ed-form fld" id="edNeuf"><label>${tr('Ton idée')}<textarea name="demande" rows="3" maxlength="6000" required minlength="10" placeholder="${tr('Exemple : trier les conversations par date dans la recherche')}">${esc(F.demande)}</textarea></label>
        <label>${tr("Lien d'un article (facultatif)")}<input type="url" name="lien" maxlength="2000" value="${esc(F.lien)}"></label>
        <div class="pg-barre"><button type="submit" class="btn primary" ${pris ? 'disabled' : ''}>${tr('Préparer')}</button><small>${tr('Le modèle choisi écrit le code : plus il est fort, meilleur est le résultat. Commence par de petits changements.')}</small></div></form>`
        : `<p class="pg-note bad">${tr("Ce clone de Seydam n'a pas de dépôt distant « origin » reconnu.")}</p>`}
      ${D.chantiers.map(carte).join('')}`;
    if (ou?.[1]) { const x = [...B.querySelectorAll(`[name="${ou[1]}"]`)].find((y) => y.closest('[data-ed]')?.dataset.ed === ou[0]); x?.focus({ preventScroll: true }); try { x?.setSelectionRange(ou[2], ou[2]); } catch { /* champ sans curseur */ } }
    for (const id of ouverts) if (diffs[id] === undefined && !D.enCours) lireDiff(id);
    if (D.enCours) attente = setTimeout(charger, 2000);
  }
  async function lireDiff(id) {
    try { diffs[id] = (await api(`/api/editeur/${id}/diff`)).diff; } catch (e) { diffs[id] = e.message; }
    dessiner();
  }
  async function charger() {
    if (!boite()) return;
    if (!actif()) { D = null; return dessiner(); }
    const avant = D?.enCours;
    try { D = await api('/api/editeur'); } catch { D = null; }
    if (avant && !D?.enCours) { delete diffs[avant.id]; delete brouillon[avant.id]; window.Avis?.charger(); }
    // une saisie en cours n'est pas redessinée à chaque nouvelle : seulement quand quelque chose a changé
    const etat = JSON.stringify(D);
    if (etat !== charger.vu || !boite().innerHTML) { charger.vu = etat; dessiner(); } else if (D?.enCours) attente = setTimeout(charger, 2000);
  }
  async function agir(chemin, opt) {
    travail = true; dessiner();
    try { const r = await api(chemin, opt); D = r; return r; } catch (e) { toast(e.message, { error: true }); return null; } finally { travail = false; charger.vu = ''; dessiner(); }
  }
  async function clic(b) {
    const g = b.dataset.ve, id = b.closest('[data-ed]')?.dataset.ed;
    if (g === 'ed-stop') return agir('/api/editeur', { method: 'DELETE' });
    if (g === 'ed-faille') { await agir('/api/editeur', { json: { genre: 'faille', paquet: b.dataset.paquet, faille: b.dataset.faille } }); return boite()?.scrollIntoView({ block: 'start' }); }
    if (g === 'ed-tests') return agir(`/api/editeur/${id}/tests`, { method: 'POST' });
    if (g === 'ed-effacer' && confirm(tr('Supprimer cette évolution et sa copie de travail ? Ce qui est déjà sur GitHub y reste.'))) return agir(`/api/editeur/${id}`, { method: 'DELETE' });
  }
  async function envoi(f) {
    const id = f.closest('[data-ed]')?.dataset.ed;
    if (f.id === 'edNeuf') { if (await agir('/api/editeur', { json: { genre: 'idee', ...F } })) { F = { demande: '', lien: '' }; dessiner(); } return; }
    if ('edRetouche' in f.dataset) { if (await agir(`/api/editeur/${id}/retouche`, { json: { texte: f.retouche.value } })) { delete brouillon['r' + id]; dessiner(); } return; }
    if (!('edEnvoi' in f.dataset)) return;
    const titre = f.titre.value, texte = f.texte.value;
    if (!confirm(`${tr('Envoyer ce changement sur {depot} et ouvrir une demande de fusion ? Le code, le titre et la description seront visibles par toute personne qui voit ce dépôt.', { depot: D.depot.replace('https://', '') })}${D.adresse ? `\n\n${tr('Adresse inscrite dans l’historique : {adresse}', { adresse: D.adresse })}` : ''}`)) return;
    brouillon[id] = { titre, texte };
    const r = await agir(`/api/editeur/${id}/proposer`, { json: { titre, texte, accord: true } });
    if (r) toast(r.creee ? tr('La demande de fusion est ouverte.') : tr('La branche est envoyée. Termine la demande sur GitHub.'));
  }
  function saisie(e) {
    const t = e.target, id = t.closest('[data-ed]')?.dataset.ed;
    if (t.form?.id === 'edNeuf') F[t.name] = t.value;
    else if (t.name === 'retouche') brouillon['r' + id] = t.value;
    else if (id && t.form) brouillon[id] = { titre: t.form.titre.value, texte: t.form.texte.value };
  }
  function deplie(d) {
    const id = d.closest('[data-ed]').dataset.ed;
    if (d.open === ouverts.has(id)) return;
    if (d.open) { ouverts.add(id); if (diffs[id] === undefined && D.enCours?.id !== id) lireDiff(id); } else ouverts.delete(id);
  }
  const depuis = (lien, titre) => { F = { demande: tr("Reprends dans Seydam ce que cet article décrit d'utile : {titre}", { titre }), lien }; dessiner(); boite()?.scrollIntoView({ block: 'start' }); boite()?.querySelector('[name=demande]')?.focus({ preventScroll: true }); };
  window.Editeur = { actif, charger: () => { charger.vu = ''; return charger(); }, clic, envoi, saisie, deplie, depuis };
})();
