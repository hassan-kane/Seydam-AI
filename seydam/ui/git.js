/* Seydam AI — éditeur de code : Git jusqu'à la demande de fusion, et réglages du projet (consignes AGENTS.md, actions automatiques).
   ide.js fournit ses outils (x) ; rien ne part vers le dépôt distant sans un clic. Voir seydam/depot.py. */
(function () {
  'use strict';
  let x = null;               // outils de l'éditeur
  let occupe = '', pr = null;  // opération en cours ; demande de fusion en préparation {titre, texte}
  let projet = null, projetDe = null;
  const I = () => x.I;
  const erreur = (e) => toast(e.message, { error: true, ms: 8000 });
  const peindre = () => { x.renderSide(); x.renderStatus(); };
  async function faire(nom, fn) {
    if (occupe) return;
    occupe = nom; peindre();
    try { await fn(); } catch (e) { erreur(e); } finally { occupe = ''; peindre(); }
  }
  const bouton = (act, ico, libelle, { type = '', off = false, titre = '' } = {}) =>
    `<button type="button" class="btn sm ${type}" data-git="${act}" ${off || occupe ? 'disabled' : ''}${titre ? ` title="${esc(titre)}"` : ''}>${occupe === act ? '<span class="ide-tourne"></span>' : ico} <span>${libelle}</span></button>`;
  const entete = (t, act) => `<div class="ide-sh"><span>${t}</span><span class="spacer"></span><button type="button" class="ide-ib" data-git="${act}" title="${tr('Actualiser')}" aria-label="${tr('Actualiser')}">${icon('refresh')}</button></div>`;

  // ── Git ──
  function rendre(S, outils) {
    x = outils;
    const g = I().git, tete = entete(tr('Versions (Git)'), 'relire');
    S.onclick = clic; S.onchange = change;
    if (!g) { S.innerHTML = tete + `<p class="ide-note">${tr("Lecture de l'état du dépôt…")}</p>`; return; }
    if (!g.available) { S.innerHTML = tete + `<p class="ide-note">${tr("Git n'est pas installé sur cette machine : installe-le pour suivre les versions de ton code.")}</p>`; return; }
    if (!g.repo) { S.innerHTML = tete + `<p class="ide-note">${tr("Ce dossier n'est pas encore suivi par Git.")}</p><div class="ide-pad">${bouton('init', x.ic('git'), tr('Suivre ce dossier'), { type: 'primary' })}</div>`; return; }
    if (pr) { demande(S, g); return; }
    const surPrincipale = g.branch === g.principale, n = g.files.length;
    S.innerHTML = tete + `<div class="ide-glist">
      <div class="ide-branche"><select id="gitBranche" aria-label="${tr('Branche')}" ${occupe ? 'disabled' : ''}>${g.detachee || !g.branches.includes(g.branch) ? `<option selected value="">${esc(g.branch)}</option>` : ''}${g.branches.map((b) => `<option ${b === g.branch ? 'selected' : ''}>${esc(b)}</option>`).join('')}</select>
        <button type="button" class="ide-ib" data-git="nouvelle" title="${tr('Nouvelle branche')}" aria-label="${tr('Nouvelle branche')}">${icon('plus')}</button></div>
      ${g.conflits.length ? `<p class="ide-note ide-alerte">${tr('Fichiers en conflit : {n}. Règle-les, ou demande à Seydam de le faire, avant le commit.', { n: g.conflits.length })}</p>` : ''}
      <div class="ide-commit"><textarea id="ideMsg" rows="3" aria-label="${tr('Message du commit')}" placeholder="${tr('Message du commit')}">${esc(I().gitMsg || '')}</textarea>
        <div class="ide-deux">${bouton('commit', icon('check'), n ? `${tr('Valider')} (${n})` : tr('Valider'), { type: 'primary', off: !n || g.conflits.length })}${bouton('rediger', icon('sparkles'), tr('Rédiger'), { off: !n, titre: tr('Le modèle choisi lit les différences et propose un message. Les fichiers qui ont l\'air de contenir un secret ne lui sont pas montrés.') })}</div></div>
      ${g.distant ? `<div class="ide-deux ide-envoi">${bouton('recuperer', icon('download'), g.retard ? `${tr('Récupérer')} (${g.retard})` : tr('Récupérer'))}${bouton('envoyer', icon('upload'), g.avance ? `${tr('Envoyer')} (${g.avance})` : tr('Envoyer'), { off: g.suivi && !g.avance || g.detachee })}</div>
        ${g.web && !surPrincipale && !g.detachee ? `<div class="ide-pad">${bouton('pr', x.ic('branch'), tr('Proposer la fusion…'))}</div>` : ''}`
        : `<p class="ide-note">${tr("Ce dépôt n'a pas d'adresse distante : tes versions restent sur cette machine.")}</p>`}
      <div class="ide-gh">${tr('Modifications')} <em>${n}</em></div>
      ${n ? g.files.map((f) => `<div class="ide-grow g-${f.code === '?' ? 'u' : esc(f.code)}" data-gfile="${esc(f.path)}" title="${esc(f.path)}">
          <span class="fi ext-${x.extCls(f.path)}"></span><span class="nm">${esc(x.base(f.path))}</span><small>${esc(x.parentOf(f.path))}</small>
          <button type="button" class="ide-ib" data-gopen="${esc(f.path)}" title="${tr('Ouvrir le fichier')}" aria-label="${tr('Ouvrir le fichier')}">${icon('file')}</button><b class="gs">${f.code === '?' ? 'U' : esc(f.code)}</b></div>`).join('')
        : `<p class="ide-note">${tr('Aucune modification depuis le dernier commit.')}</p>`}
      ${g.commits.length ? `<div class="ide-gh">${tr('Derniers commits')}</div>${g.commits.map((c, i) => `<div class="ide-cm" title="${esc(c.auteur)} · ${esc(c.id)}"><i class="${i < g.avance ? 'local' : ''}"></i><span>${esc(c.titre)}</span><small>${I18N.date(c.date * 1000, { day: 'numeric', month: 'short' })}</small></div>`).join('')}` : ''}</div>`;
    const ta = $('#ideMsg');
    ta.oninput = () => { I().gitMsg = ta.value; };
    ta.onkeydown = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); commit(); } };
  }
  function demande(S, g) {
    S.onclick = clic; S.onchange = null;
    S.innerHTML = entete(tr('Demande de fusion'), 'relire') + `<div class="ide-glist"><div class="ide-pad ide-pr">
      <p class="ide-note">${tr('De « {a} » vers « {b} ». Ta branche sera envoyée sur {site}, puis la demande créée ou préparée dans le navigateur.', { a: esc(g.branch), b: esc(g.principale || '?'), site: esc(new URL(g.web).host) })}</p>
      ${g.files.length ? `<p class="ide-note ide-alerte">${tr('Des modifications ne sont pas validées : elles ne feront pas partie de la demande.')}</p>` : ''}
      <label class="ide-lbl" for="prTitre">${tr('Titre')}</label><input id="prTitre" type="text" maxlength="200" value="${esc(pr.titre)}">
      <label class="ide-lbl" for="prTexte">${tr('Description')}</label><textarea id="prTexte" rows="9">${esc(pr.texte)}</textarea>
      <div class="ide-deux">${bouton('proposer', icon('upload'), tr('Envoyer et proposer'), { type: 'primary' })}${bouton('rediger-pr', icon('sparkles'), tr('Rédiger'))}</div>
      <button type="button" class="btn sm" data-git="fermer-pr">${tr('Annuler')}</button></div></div>`;
    $('#prTitre').oninput = (e) => { pr.titre = e.target.value; };
    $('#prTexte').oninput = (e) => { pr.texte = e.target.value; };
  }
  async function commit(malgre = false) {
    const message = (I().gitMsg || '').trim();
    if (!message) { toast(tr('Écris un message de commit.'), { error: true }); $('#ideMsg')?.focus(); return; }
    if (I().tabs.some(x.isDirty) && confirm(tr('Des fichiers ouverts ne sont pas enregistrés. Les enregistrer avant le commit ?'))) await x.saveAll();
    let secrets = null;
    await faire('commit', async () => {
      const r = await x.call('depot/commit', { message, malgre });
      if (r.secrets) { secrets = r.secrets; return; }
      I().git = r; I().gitMsg = ''; toast(tr('Commit {id} créé.', { id: r.commit })); x.reloadClean();
    });
    if (secrets && confirm(tr("Ces fichiers ont l'air de contenir un mot de passe ou une clé : {fichiers}. Une fois envoyés, il faut les considérer comme connus de tous. Les valider quand même ?", { fichiers: secrets.join(', ') }))) await commit(true);
  }
  const ACTIONS = {
    relire: () => x.refreshGit(),
    init: () => faire('init', async () => { await x.call('git/init'); await x.refreshGit(); }),
    commit: () => commit(),
    nouvelle: () => {
      const nom = prompt(tr('Nom de la nouvelle branche'));
      if (nom?.trim()) faire('nouvelle', async () => { I().git = await x.call('depot/branche', { nom: nom.trim().replace(/\s+/g, '-'), creer: true }); });
    },
    rediger: () => faire('rediger', async () => { const r = await x.call('depot/rediger', { quoi: 'commit', langue: I18N.lang }); I().gitMsg = r.titre + (r.texte ? `\n\n${r.texte}` : ''); }),
    recuperer: () => faire('recuperer', async () => { const r = await x.call('depot/recuperer'); I().git = r; toast(r.recus ? tr('Commits récupérés : {n}', { n: r.recus }) : tr('Tu as déjà tout.')); if (r.recus) { x.loadTree(); x.reloadClean(); } }),
    envoyer: () => faire('envoyer', async () => { I().git = await x.call('depot/envoyer'); toast(tr('Branche envoyée.')); }),
    pr: () => { pr = { titre: I().git.commits[0]?.titre || '', texte: '' }; peindre(); },
    'fermer-pr': () => { pr = null; peindre(); },
    'rediger-pr': () => faire('rediger-pr', async () => { pr = await x.call('depot/rediger', { quoi: 'pr', langue: I18N.lang }); }),
    proposer: () => faire('proposer', async () => {
      const r = await x.call('depot/proposer', pr); pr = null;
      await x.refreshGit();
      if (r.creee) toast(tr('Demande de fusion créée.'));
      else toast(r.existe ? tr('Une demande existe déjà pour cette branche.') : tr("Branche envoyée. Termine la demande dans la page qui s'ouvre."), { ms: 7000 });
      window.open(r.url, '_blank', 'noopener');
    }),
  };
  function clic(e) { const b = e.target.closest('[data-git]'); if (b && !b.disabled) { e.stopPropagation(); (ACTIONS[b.dataset.git] || PROJET[b.dataset.git])?.(b); } }
  async function change(e) {
    if (e.target.id !== 'gitBranche' || !e.target.value) return;
    await x.saveAll();
    faire('branche', async () => { I().git = await x.call('depot/branche', { nom: e.target.value }); x.loadTree(); x.reloadClean(); });
  }

  // ── Projet : consignes et actions automatiques ──
  const NOMS = { fichier: nt('après chaque fichier modifié'), fin: nt("à la fin d'une tâche") };
  async function charger(corps = {}) { projetDe = I().root; projet = await x.call('projet', corps); if (I().view === 'projet') x.renderSide(); }
  function rendreProjet(S, outils) {
    x = outils;
    S.onclick = clic;
    S.onchange = (e) => {
      const i = e.target.dataset.active;
      if (i !== undefined) { projet.actions[+i].active = e.target.checked; charger({ actions: projet.actions }).catch(erreur); }
      if (e.target.id === 'actQuand') $('#actMotifBloc').hidden = e.target.value !== 'fichier';
    };
    const tete = entete(tr('Projet'), 'projet-relire');
    if (projetDe !== I().root) { projet = null; charger().catch(erreur); }
    if (!projet) { S.innerHTML = tete + `<p class="ide-note">${tr('Lecture du projet…')}</p>`; return; }
    const deja = new Set(projet.actions.map((a) => a.commande)), idees = projet.suggestions.filter((s) => !deja.has(s.commande));
    S.innerHTML = tete + `<div class="ide-glist">
      <div class="ide-gh">${tr('Consignes')}</div>
      <div class="ide-pad"><p class="ide-note">${tr('Le fichier {f} dit à Seydam comment travailler dans ce projet : style, commandes, ce à quoi ne pas toucher. Seydam le lit à chaque demande.', { f: '<code>AGENTS.md</code>' })}</p>
        ${projet.consignes ? `<pre class="ide-consignes">${esc(projet.consignes)}</pre>` : ''}
        ${bouton('consignes', icon(projet.consignes ? 'pencil' : 'plus'), projet.consignes ? tr('Modifier les consignes') : tr('Écrire des consignes'))}</div>
      <div class="ide-gh">${tr('Actions automatiques')}</div>
      <div class="ide-pad"><p class="ide-note">${tr("Des commandes que Seydam lance lui-même quand il travaille dans ce dossier. Si l'une échoue, il lit l'erreur et corrige. Elles s'exécutent sans demander d'accord : n'ajoute que celles que tu connais.")}</p>
        ${projet.actions.map((a, i) => `<div class="ide-action"><label><input type="checkbox" data-active="${i}" ${a.active ? 'checked' : ''} aria-label="${tr('Active')}"><code>${esc(a.commande)}</code></label>
          <small>${tr(NOMS[a.quand])}${a.quand === 'fichier' ? ` · ${esc(a.motif)}` : ''}</small><button type="button" class="ide-ib" data-git="act-retirer" data-i="${i}" title="${tr('Retirer')}" aria-label="${tr('Retirer')}">${icon('trash')}</button></div>`).join('')}
        ${idees.length ? `<div class="ide-lbl">${tr('Pour ce projet')}</div>${idees.map((s) => `<button type="button" class="chip ide-idee" data-git="act-idee" data-c="${esc(JSON.stringify(s))}">${icon('plus')} <code>${esc(s.commande)}</code> <small>${tr(NOMS[s.quand])}</small></button>`).join('')}` : ''}
        <label class="ide-lbl" for="actCmd">${tr('Autre commande')}</label><input id="actCmd" type="text" spellcheck="false" maxlength="500" placeholder="ruff format {fichier}">
        <select id="actQuand" aria-label="${tr('Quand')}"><option value="fin">${tr(NOMS.fin)}</option><option value="fichier">${tr(NOMS.fichier)}</option></select>
        <div id="actMotifBloc" hidden><label class="ide-lbl" for="actMotif">${tr('Fichiers concernés')}</label><input id="actMotif" type="text" spellcheck="false" value="*" placeholder="*.py, *.js"><p class="ide-note">${tr('{f} est remplacé par le nom du fichier modifié.', { f: '<code>{fichier}</code>' })}</p></div>
        ${bouton('act-ajouter', icon('plus'), tr('Ajouter'))}</div></div>`;
  }
  const PROJET = {
    'projet-relire': () => charger().catch(erreur),
    consignes: () => faire('consignes', async () => { await charger({ creer: true }); await x.loadTree(); x.openFile(projet.fichier); }),
    'act-retirer': (b) => { projet.actions.splice(+b.dataset.i, 1); charger({ actions: projet.actions }).catch(erreur); },
    'act-idee': (b) => charger({ actions: [...projet.actions, { ...JSON.parse(b.dataset.c), active: true }] }).catch(erreur),
    'act-ajouter': () => {
      const commande = $('#actCmd').value.trim(); if (!commande) { $('#actCmd').focus(); return; }
      charger({ actions: [...projet.actions, { commande, quand: $('#actQuand').value, motif: $('#actMotif').value, active: true }] }).catch(erreur);
    },
  };
  window.GitVue = { rendre, rendreProjet, commit: () => commit(), dossier: () => { pr = null; } };
})();
