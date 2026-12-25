// Réglages → Organisation : utilisateurs, équipes, rôles, invitations, connexion unique (OIDC et SAML), annuaire (LDAP), provisionnement (SCIM),
// journal d'audit filtrable et exportable, politique et accès réseau. Visible avec iam.admin (tout) ou audit.read (journal).
// Toute l'interface suit les permissions reçues dans /api/status (user.perms) : ce qui n'est pas permis n'est pas montré
// (le serveur refuse de toute façon). Se branche sur app.js comme auth.js : renderTab et selectTab sont enveloppées.
(function () {
  const me = () => S.status?.user || {};
  const can = (p) => (me().perms || []).includes(p);
  window.can = can;
  const when = (t) => (t ? I18N.date(t, { dateStyle: 'short', timeStyle: 'short' }) : tr('jamais'));
  // libellés des permissions (mêmes phrases que seydam/iam.py PERMISSIONS)
  const PERMS = {
    'chat.use': nt('Discussions avec les modèles'), 'atelier.use': nt('Atelier et terminal sur la machine hôte'),
    'studio.use': nt('Studio : projets sur la machine hôte'), 'savoirs.read': nt('Savoirs : consulter les collections et compétences'),
    'savoirs.write': nt('Savoirs : ajouter des documents, collections et compétences'), 'savoirs.admin': nt('Savoirs : dossiers indexés, paquets, administration'),
    'outils.use': nt('Outils connectés : utiliser'), 'outils.admin': nt('Outils connectés : ajouter et configurer'),
    'modeles.choose': nt('Choisir son propre modèle'), 'modeles.admin': nt("Modèles : installer, optimiser, modèle par défaut de l'instance"),
    'fournisseurs.admin': nt('Serveurs de modèles distants et API externes : configurer'), 'api_externes.use': nt('Utiliser les modèles des API externes'),
    'reglages.admin': nt("Réglages de l'instance (capacités, voix, réseau)"), 'iam.admin': nt('Utilisateurs, équipes, rôles, connexion unique et provisionnement'),
    'audit.read': nt("Journal d'audit : consulter et exporter"),
    'gouvernance.admin': nt('Gouvernance de la donnée : étiquettes, règles de sortie, masquage, rétention'),
    'pilotage.read': nt('Pilotage : consommation, coûts et latences'),
    'pilotage.admin': nt('Pilotage : prix, énergie et quotas'),
    'sentinelle.use': nt('Sentinelle : analyser la machine qui fait tourner Seydam (lit des informations du système)'),
    'sentinelle.corriger': nt('Sentinelle : corriger la machine (pare-feu, partages…), avec confirmation à chaque fois'),
  };
  const BUILTIN = { proprietaire: nt('Propriétaire'), administrateur: nt('Administrateur'), membre: nt('Membre'), lecteur: nt('Lecteur') };
  const roleName = (r) => (BUILTIN[r?.id || r] ? tr(BUILTIN[r?.id || r]) : (r?.name || r || ''));
  const SLOTS = { default: nt('Par défaut'), general: nt('Général'), code: nt('Code'), reasoning: nt('Raisonnement'), vision: nt('Vision') };
  // évènements du journal ajoutés par l'IAM (les autres sont dans auth.js)
  const EVENTS = {
    migration_iam: nt('migration vers les rôles et permissions'), permissions_modifiees: nt('permissions modifiées'), organisation_modifiee: nt('organisation modifiée'),
    equipe_creee: nt('équipe créée'), equipe_modifiee: nt('équipe modifiée'), equipe_supprimee: nt('équipe supprimée'), equipe_membres: nt("membres d'une équipe modifiés"),
    equipes_du_compte: nt("équipes d'un compte modifiées"), modeles_du_compte: nt("modèles d'un compte modifiés"), modele_choisi: nt('modèle choisi'),
    role_cree: nt('rôle créé'), role_modifie: nt('rôle modifié'), role_supprime: nt('rôle supprimé'),
    sso_configuree: nt('connexion unique configurée'), sso_connexion: nt("connexion par l'annuaire"), sso_echec: nt("échec de connexion par l'annuaire"),
    ldap_configure: nt('annuaire (LDAP) réglé'), ldap_test: nt("essai de l'annuaire (LDAP)"),
    sso_refuse: nt("connexion par l'annuaire refusée"), scim_jeton_cree: nt('jeton de provisionnement créé'), scim_jeton_revoque: nt('jeton de provisionnement révoqué'),
    scim_refuse: nt('provisionnement refusé (jeton)'), scim_compte_cree: nt('compte provisionné'), scim_compte_modifie: nt('compte mis à jour par provisionnement'),
    scim_compte_desactive: nt('compte désactivé par provisionnement'), scim_compte_active: nt('compte réactivé par provisionnement'),
    scim_compte_supprime: nt('compte supprimé par provisionnement'), scim_groupe_cree: nt('groupe provisionné'), scim_groupe_modifie: nt('groupe mis à jour par provisionnement'),
    scim_groupe_supprime: nt('groupe supprimé par provisionnement'),
    gouvernance_modifiee: nt('politique de gouvernance modifiée'), etiquette_posee: nt('étiquette de sensibilité posée'),
    envoi_refuse: nt('envoi refusé par une règle de gouvernance'), retention_purge: nt('purge de rétention'),
    sentinelle_analyse: nt('analyse Sentinelle lancée'), sentinelle_suppression: nt('rapport Sentinelle supprimé'),
    sentinelle_correction: nt('correction Sentinelle'), sentinelle_annulation: nt('correction Sentinelle annulée'), sentinelle_risque: nt('risque Sentinelle accepté ou repris'), sentinelle_surveillance: nt('surveillance Sentinelle réglée'),
    journal_envois_exporte: nt('journal des envois exporté'), pilotage_modifie: nt('prix ou quotas modifiés'),
    consommation_exportee: nt('consommation exportée'), quota_bloque: nt('quota atteint (bloqué)'), quota_alerte: nt("quota : seuil d'alerte"),
  };
  const SECTIONS = [['users', nt('Utilisateurs'), 'iam.admin'], ['teams', nt('Équipes'), 'iam.admin'], ['roles', nt('Rôles'), 'iam.admin'],
    ['invites', nt('Invitations'), 'iam.admin'], ['sso', nt('Connexion unique'), 'iam.admin'], ['saml', nt('Connexion SAML'), 'iam.admin'], ['ldap', nt('Annuaire (LDAP)'), 'iam.admin'], ['scim', nt('Provisionnement'), 'iam.admin'],
    ['audit', nt("Journal d'audit"), 'audit.read'], ['security', nt('Sécurité et réseau'), 'iam.admin']];
  let section = 'users', O = null, open = null;   // section affichée, données /api/iam, élément déplié

  // ── onglets des Réglages selon les permissions ──
  const TAB_PERMS = { providers: ['fournisseurs.admin'], tools: ['outils.use', 'outils.admin'], learn: ['reglages.admin'], web: ['reglages.admin'],
    system: ['reglages.admin'], charte: ['reglages.admin'], docs: ['savoirs.read'], models: ['modeles.choose', 'modeles.admin'],
    gouv: ['gouvernance.admin', 'audit.read'], pilot: ['pilotage.read', 'pilotage.admin'] };
  const actif = (f) => (window.Fonctions ? Fonctions.active(f) : true);
  const tabHidden = (t) => (t === 'voice' ? !actif('voix') : t === 'org' ? !(can('iam.admin') || can('audit.read')) : (TAB_PERMS[t] ? !TAB_PERMS[t].some(can) : false));
  function syncTabs() {
    const tabs = $('#tabs'); if (!tabs) return;
    let b = tabs.querySelector('[data-tab="org"]');
    if (!tabHidden('org') && !b) {
      const after = tabs.querySelector('[data-tab="account"]') || tabs.firstElementChild;
      after.insertAdjacentHTML('afterend', `<button data-tab="org"><span>${icon('shield')}</span><span>${tr('Organisation')}</span></button>`);
    } else if (tabHidden('org') && b) b.remove();
    tabs.querySelectorAll('button[data-tab]').forEach((x) => { if (x.dataset.tab !== 'org') x.hidden = tabHidden(x.dataset.tab); });
    // éléments de l'interface principale réservés à une permission
    const show = { '#modeAtelier': can('atelier.use') && actif('atelier'), '#termBtn': can('atelier.use') && actif('terminal'), '#modeStudio': can('studio.use') && actif('studio'),
      '#modeSentinelle': can('sentinelle.use') && actif('sentinelle'), '#micBtn': actif('voix'), '#talkBtn': actif('voix'), '#schedBtn': actif('taches'), '#asBtn': actif('assistant') };
    for (const [sel, ok] of Object.entries(show)) { const x = $(sel); if (x) x.hidden = !ok; }
    if (S.status?.user && S.mode !== 'chat' && $(`.mode-switch [data-mode="${S.mode}"]`)?.hidden) setMode('chat');   // fonction retirée pendant qu'on l'utilise
    window.placeModeThumb?.(); window.Veille?.sync();
  }
  const _sel = selectTab;
  selectTab = function (t) { return _sel(tabHidden(t) ? (t === 'models' ? 'account' : 'general') : t); };
  const _refresh = refreshStatus;
  refreshStatus = async function () { try { await _refresh(); } finally { try { syncTabs(); } catch { /* interface pas encore prête */ } } };

  const act = async (fn, msg) => { try { const r = await fn(); if (msg) toast(msg); await load(); draw(); return r; } catch (e) { toast(e.message, { error: true }); } };
  const checks = (name, items, on) => items.map(([v, label]) => `<label class="org-chk"><input type="checkbox" name="${name}" value="${esc(v)}" ${on.includes(v) ? 'checked' : ''}> ${esc(label)}</label>`).join('');
  const picked = (box, name) => [...box.querySelectorAll(`input[name="${name}"]:checked`)].map((x) => x.value);
  const roleOpts = (sel, { owner = false, none = false } = {}) => (none ? `<option value="">${tr('aucun')}</option>` : '')
    + (O?.roles || []).filter((r) => owner || r.id !== 'proprietaire').map((r) => `<option value="${esc(r.id)}" ${r.id === sel ? 'selected' : ''}>${esc(roleName(r))}</option>`).join('');
  const modelOpts = (sel, empty) => `<option value="">${esc(empty)}</option>` + (O?.models || []).map((m) => `<option value="${esc(m.id)}" ${m.id === sel ? 'selected' : ''}>${esc(m.name)}${m.kind === 'external' ? ' · ' + tr('API externe') : ''}</option>`).join('');
  const permItems = () => (O?.permissions || []).map((p) => [p.id, `${PERMS[p.id] ? tr(PERMS[p.id]) : p.label} (${p.id})`]);
  const modelItems = () => (O?.models || []).map((m) => [m.id, m.name]);

  async function load() {
    O = can('iam.admin') ? await api('/api/iam') : { roles: [], users: [] };
  }

  // ── écran ──
  async function renderOrg(B) {
    if (!SECTIONS.some(([id, , p]) => id === section && can(p))) section = can('iam.admin') ? 'users' : 'audit';
    B.innerHTML = `<p class="sub">${tr('Chargement…')}</p>`;
    try { await load(); } catch (e) { B.innerHTML = `<p class="auth-warn">${esc(e.message)}</p>`; return; }
    draw();
  }
  function draw() {
    const B = $('#tabBody'); if (!B || currentTab !== 'org') return;
    const nav = SECTIONS.filter(([, , p]) => can(p)).map(([id, label]) => `<button type="button" data-sec="${id}" class="${id === section ? 'on' : ''}">${tr(label)}</button>`).join('');
    B.innerHTML = `<h3>${tr('Organisation')}${O?.org ? ` · <span id="orgName">${esc(O.org.name)}</span>` : ''}</h3>
      ${O?.org && can('iam.admin') ? `<div class="field"><input id="orgNameIn" value="${esc(O.org.name)}" aria-label="${tr("Nom de l'organisation")}"><button class="btn" id="orgNameSave">${tr('Renommer')}</button></div>` : ''}
      <nav class="org-nav" role="tablist">${nav}</nav><div id="orgBody"></div>`;
    B.querySelector('.org-nav').onclick = (e) => { const b = e.target.closest('[data-sec]'); if (b) { section = b.dataset.sec; open = null; draw(); } };
    if ($('#orgNameSave')) $('#orgNameSave').onclick = () => act(() => api('/api/iam/org', { method: 'PUT', json: { name: $('#orgNameIn').value } }), tr('Enregistré.'));
    const body = $('#orgBody');
    ({ users: drawUsers, teams: drawTeams, roles: drawRoles, invites: drawInvites, sso: drawSso, saml: drawSaml, ldap: drawLdap, scim: drawScim, audit: drawAudit, security: drawSecurity })[section](body);
  }

  // ── Utilisateurs ──
  function drawUsers(B) {
    const meId = me().id, owner = !!O.me?.owner, teamName = (id) => O.teams.find((t) => t.id === id)?.name || id;
    B.innerHTML = `<p class="sub">${tr("Chaque compte a ses conversations, sa mémoire et ses projets. Les permissions viennent du rôle, des équipes et des permissions ajoutées au compte.")}</p>
      ${O.users.map((u) => {
        const locked = u.owner && !owner;
        return `<div class="row org-user" data-uid="${u.id}"><div class="grow"><b>${esc(u.display)}</b> <span class="tag-s">${esc(u.name)}</span>
          ${u.owner ? `<span class="tag-s acc">${tr('propriétaire')}</span>` : ''}${u.disabled ? `<span class="tag-s err">${tr('désactivé')}</span>` : ''}
          ${u.twofa || u.passkeys.length ? '<span class="tag-s acc">2FA</span>' : ''}${u.sso ? `<span class="tag-s">${tr('annuaire')}</span>` : ''}${u.source === 'scim' ? `<span class="tag-s">SCIM</span>` : ''}
          <small>${tr('Dernière connexion : {date}', { date: when(u.lastLogin) })}${u.teams.length ? ' · ' + tr('Équipes : {list}', { list: esc(u.teams.map(teamName).join(', ')) }) : ''}${u.extraPerms.length ? ' · ' + tr('{n} permissions ajoutées', { n: u.extraPerms.length }) : ''}</small></div>
          <select data-role="${u.id}" ${u.id === meId || locked ? 'disabled' : ''} aria-label="${tr('Rôle')}">${roleOpts(u.role, { owner: owner || u.owner })}</select>
          <button class="btn" data-open="${u.id}" aria-expanded="${open === u.id}">${tr('Détails')}</button>
          ${u.id === meId || locked ? '' : `<button class="btn ${u.disabled ? '' : 'danger'}" data-dis="${u.id}" data-v="${u.disabled ? 0 : 1}">${u.disabled ? tr('Réactiver') : tr('Désactiver')}</button>`}</div>
          ${open === u.id ? userPanel(u, locked) : ''}`;
      }).join('')}`;
    B.onchange = (e) => {
      const s = e.target.closest('[data-role]');
      if (s) act(() => api('/api/auth/admin/users/' + s.dataset.role, { method: 'PATCH', json: { role: s.value } }), tr('Rôle modifié.'));
    };
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.dataset.open) { open = open === t.dataset.open ? null : t.dataset.open; draw(); }
      if (t.dataset.dis) {
        if (t.dataset.v === '1' && !confirm(tr('Désactiver ce compte ? Ses sessions, ses clés d\'API et ses réponses en cours sont coupées immédiatement.'))) return;
        act(() => api('/api/auth/admin/users/' + t.dataset.dis, { method: 'PATCH', json: { disabled: t.dataset.v === '1' } }));
      }
      const uid = t.closest('[data-panel]')?.dataset.panel;
      if (!uid) return;
      const P = t.closest('[data-panel]');
      if (t.dataset.save === 'teams') act(() => api(`/api/iam/users/${uid}/teams`, { method: 'PUT', json: { teams: picked(P, 'uteams') } }), tr('Enregistré.'));
      if (t.dataset.save === 'perms') act(() => api('/api/auth/admin/users/' + uid, { method: 'PATCH', json: { perms: picked(P, 'uperms') } }), tr('Enregistré.'));
      if (t.dataset.save === 'models') act(() => api(`/api/iam/users/${uid}/models`, { method: 'PUT', json: Object.fromEntries([...P.querySelectorAll('[data-slot]')].map((s) => [s.dataset.slot, s.value || null])) }), tr('Enregistré.'));
      if (t.dataset.reset) { try { const r = await api(`/api/auth/admin/users/${uid}/reset`, { json: {} }); P.querySelector('.org-out').innerHTML = linkBox(r); } catch (x) { toast(x.message, { error: true }); } }
      if (t.dataset.twofa && confirm(tr('Retirer la double authentification de ce compte ?'))) act(() => api(`/api/auth/admin/users/${uid}/2fa-reset`, { json: {} }), tr('Double authentification retirée.'));
      if (t.dataset.sessions) act(() => api(`/api/auth/admin/users/${uid}/sessions`, { method: 'DELETE' }), tr('Sessions fermées.'));
    };
  }
  const linkBox = (r) => `<p class="auth-warn">${tr('Lien à transmettre (usage unique, expire le {date}) :', { date: when(r.expires) })} <code class="secret">${esc(r.link)}</code></p>`;
  function userPanel(u, locked) {
    const ch = u.models || {};
    return `<div class="org-panel" data-panel="${u.id}">
      <h4>${tr('Permissions effectives')}</h4><p class="sub">${u.perms.map((p) => `<span class="tag-s">${esc(p)}</span>`).join(' ') || tr('aucune')}</p>
      <h4>${tr('Équipes')}</h4><div class="org-grid">${checks('uteams', O.teams.map((t) => [t.id, t.name]), u.teams) || `<span class="sub">${tr('Aucune équipe.')}</span>`}</div>
      ${O.teams.length ? `<button class="btn" data-save="teams">${tr('Enregistrer les équipes')}</button>` : ''}
      ${locked ? '' : `<h4>${tr('Permissions ajoutées au compte')}</h4><div class="org-grid">${checks('uperms', permItems(), u.extraPerms)}</div>
      <button class="btn" data-save="perms">${tr('Enregistrer les permissions')}</button>`}
      <h4>${tr('Modèle de ce compte')}</h4><p class="sub">${tr("Vide : le choix de son équipe, sinon le modèle de l'instance. La personne peut aussi choisir elle-même (permission « modeles.choose »).")}</p>
      <div class="org-grid">${Object.entries(SLOTS).map(([k, l]) => `<label>${tr(l)} <select data-slot="${k}">${modelOpts(k === 'default' ? ch.default?.id : ch.roles?.[k]?.id, tr('hérité'))}</select></label>`).join('')}</div>
      <button class="btn" data-save="models">${tr('Enregistrer les modèles')}</button>
      <h4>${tr('Accès')}</h4>
      ${u.id === me().id || locked ? '' : `<button class="btn" data-reset="1">${tr('Lien de réinitialisation')}</button>${u.twofa ? `<button class="btn" data-twofa="1">${tr('Retirer la 2FA')}</button>` : ''}<button class="btn" data-sessions="1">${tr('Déconnecter')}</button>`}
      <div class="org-out"></div></div>`;
  }

  // ── Équipes ──
  function drawTeams(B) {
    const name = (id) => O.teams.find((t) => t.id === id)?.name;
    B.innerHTML = `<p class="sub">${tr("Une équipe donne à ses membres des rôles, des permissions, des modèles autorisés et un modèle par défaut. Une sous-équipe hérite de ce que donnent les équipes qui la contiennent.")}</p>
      <div class="field"><input id="tName" placeholder="${tr("Nom de l'équipe")}"><select id="tParent"><option value="">${tr('Aucune équipe parente')}</option>${O.teams.map((t) => `<option value="${t.id}">${esc(t.name)}</option>`).join('')}</select>
        <button class="btn primary" id="tAdd">${tr('Créer une équipe')}</button></div>
      ${O.teams.map((t) => `<div class="row"><div class="grow"><b>${esc(t.name)}</b>${t.source !== 'local' ? `<span class="tag-s">${t.source === 'scim' ? 'SCIM' : esc(t.source)}</span>` : ''}
          <small>${t.parent ? tr('Dans : {name}', { name: esc(name(t.parent) || '?') }) + ' · ' : ''}${tr('{n} membres', { n: t.members.length })}${t.roles.length ? ' · ' + tr('Rôles : {list}', { list: esc(t.roles.map((r) => roleName(O.roles.find((x) => x.id === r) || r)).join(', ')) }) : ''}${t.allowedModels.length ? ' · ' + tr('{n} modèles autorisés', { n: t.allowedModels.length }) : ''}</small></div>
          <button class="btn" data-topen="${t.id}">${tr('Modifier')}</button><button class="btn danger" data-tdel="${t.id}">${tr('Supprimer')}</button></div>
          ${open === t.id ? teamPanel(t) : ''}`).join('') || `<p class="sub">${tr('Aucune équipe.')}</p>`}`;
    $('#tAdd').onclick = () => act(() => api('/api/iam/teams', { json: { name: $('#tName').value, parent: $('#tParent').value || null } }), tr('Équipe créée.'));
    B.onclick = (e) => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.topen) { open = open === b.dataset.topen ? null : b.dataset.topen; draw(); }
      if (b.dataset.tdel && confirm(tr('Supprimer cette équipe ? Ses membres perdent ce qu\'elle leur donnait.'))) act(() => api('/api/iam/teams/' + b.dataset.tdel, { method: 'DELETE' }), tr('Équipe supprimée.'));
      if (b.dataset.tsave) {
        const P = b.closest('[data-tpanel]'), tid = P.dataset.tpanel;
        act(async () => {
          await api('/api/iam/teams/' + tid, { method: 'PUT', json: { name: P.querySelector('[name=tname]').value, parent: P.querySelector('[name=tparent]').value || null,
            roles: picked(P, 'troles'), perms: picked(P, 'tperms'), allowedModels: picked(P, 'tmodels'),
            models: Object.fromEntries([...P.querySelectorAll('[data-slot]')].map((s) => [s.dataset.slot, s.value || null])) } });
          const want = picked(P, 'tmembers'), cur = O.teams.find((t) => t.id === tid).members;
          await api(`/api/iam/teams/${tid}/members`, { json: { add: want.filter((x) => !cur.includes(x)), remove: cur.filter((x) => !want.includes(x)) } });
        }, tr('Équipe enregistrée.'));
      }
    };
  }
  function teamPanel(t) {
    const ch = t.models || {};
    return `<div class="org-panel" data-tpanel="${t.id}">
      <div class="field"><input name="tname" value="${esc(t.name)}" aria-label="${tr('Nom')}"><select name="tparent"><option value="">${tr('Aucune équipe parente')}</option>${O.teams.filter((x) => x.id !== t.id).map((x) => `<option value="${x.id}" ${x.id === t.parent ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></div>
      <h4>${tr('Membres')}</h4><div class="org-grid">${checks('tmembers', O.users.map((u) => [u.id, u.display]), t.members)}</div>
      <h4>${tr('Rôles donnés aux membres')}</h4><div class="org-grid">${checks('troles', O.roles.filter((r) => r.id !== 'proprietaire').map((r) => [r.id, roleName(r)]), t.roles)}</div>
      <h4>${tr('Permissions données aux membres')}</h4><div class="org-grid">${checks('tperms', permItems(), t.perms)}</div>
      <h4>${tr('Modèles autorisés')}</h4><p class="sub">${tr('Rien de coché : pas de restriction. Les API externes demandent en plus la permission « api_externes.use ».')}</p>
      <div class="org-grid">${checks('tmodels', modelItems(), t.allowedModels)}</div>
      <h4>${tr("Modèle de l'équipe")}</h4><div class="org-grid">${Object.entries(SLOTS).map(([k, l]) => `<label>${tr(l)} <select data-slot="${k}">${modelOpts(k === 'default' ? ch.default?.id : ch.roles?.[k]?.id, tr('hérité'))}</select></label>`).join('')}</div>
      <button class="btn primary" data-tsave="1">${tr('Enregistrer')}</button></div>`;
  }

  // ── Rôles ──
  function drawRoles(B) {
    B.innerHTML = `<p class="sub">${tr('Les rôles intégrés ne se modifient pas. Un rôle personnalisé réunit des permissions choisies, et peut limiter les modèles utilisables.')}</p>
      ${O.roles.map((r) => `<div class="row"><div class="grow"><b>${esc(roleName(r))}</b>${r.builtin ? `<span class="tag-s">${tr('rôle intégré')}</span>` : ''}
        <small>${r.builtin ? esc(tr(r.description)) : esc(r.description || '')} · ${tr('{n} permissions', { n: r.perms.length })}</small></div>
        ${r.builtin ? '' : `<button class="btn" data-ropen="${r.id}">${tr('Modifier')}</button><button class="btn danger" data-rdel="${r.id}">${tr('Supprimer')}</button>`}</div>
        ${open === r.id ? rolePanel(r) : ''}`).join('')}
      <h4>${tr('Nouveau rôle')}</h4>${rolePanel(null)}`;
    B.onclick = (e) => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.ropen) { open = open === b.dataset.ropen ? null : b.dataset.ropen; draw(); }
      if (b.dataset.rdel && confirm(tr('Supprimer ce rôle ?'))) act(() => api('/api/iam/roles/' + b.dataset.rdel, { method: 'DELETE' }), tr('Rôle supprimé.'));
      if (b.dataset.rsave !== undefined) {
        const P = b.closest('[data-rpanel]'), rid = P.dataset.rpanel;
        const json = { name: P.querySelector('[name=rname]').value, description: P.querySelector('[name=rdesc]').value, perms: picked(P, 'rperms'), allowedModels: picked(P, 'rmodels') };
        act(() => api(rid ? '/api/iam/roles/' + rid : '/api/iam/roles', { method: rid ? 'PUT' : 'POST', json }), rid ? tr('Rôle enregistré.') : tr('Rôle créé.'));
      }
    };
  }
  // descriptions des rôles intégrés (seydam/iam.py BUILTIN)
  nt('Tous les droits, dont la gestion des propriétaires. Au moins un compte l\'a toujours.'); nt('Tous les droits sauf la gestion des propriétaires.');
  nt('Discussions, savoirs, outils connectés, choix de son modèle.'); nt('Discussions et consultation, sans rien ajouter ni agir sur la machine hôte.');
  function rolePanel(r) {
    return `<div class="org-panel" data-rpanel="${r ? r.id : ''}">
      <div class="field"><input name="rname" value="${esc(r?.name || '')}" placeholder="${tr('Nom du rôle (ex. Analyste)')}"><input name="rdesc" value="${esc(r?.description || '')}" placeholder="${tr('Description')}" style="flex:2"></div>
      <div class="org-grid">${checks('rperms', permItems(), r?.perms || ['chat.use'])}</div>
      <h4>${tr('Modèles autorisés')}</h4><div class="org-grid">${checks('rmodels', modelItems(), r?.allowedModels || [])}</div>
      <button class="btn primary" data-rsave="1">${r ? tr('Enregistrer') : tr('Créer le rôle')}</button></div>`;
  }

  // ── Invitations ──
  function drawInvites(B) {
    B.innerHTML = `<p class="sub">${tr("Un lien à usage unique pour créer un compte avec le rôle et les équipes choisis.")}</p>
      <div class="field"><select id="invRole">${roleOpts('membre', { owner: !!O.me?.owner })}</select>
        <select id="invHours"><option value="24">${tr('valable {n} h', { n: 24 })}</option><option value="48" selected>${tr('valable {n} h', { n: 48 })}</option><option value="168">${tr('valable {n} jours', { n: 7 })}</option></select>
        <button class="btn primary" id="invGo">${tr("Créer un lien d'invitation")}</button></div>
      ${O.teams.length ? `<div class="org-grid">${checks('iteams', O.teams.map((t) => [t.id, t.name]), [])}</div>` : ''}<div id="invBox"></div>
      ${O.invites.map((i) => `<div class="row"><div class="grow"><b>${i.reset ? tr('Réinitialisation') : tr('Invitation')} · ${esc(roleName(O.roles.find((r) => r.id === i.role) || i.role))}</b><small>${tr('Expire le {date}', { date: when(i.expires) })}</small></div><button class="btn danger" data-inv="${i.id}">${tr('Annuler')}</button></div>`).join('') || `<p class="sub">${tr('Aucune invitation en cours.')}</p>`}`;
    $('#invGo').onclick = async () => {
      try { const r = await api('/api/auth/admin/invites', { json: { role: $('#invRole').value, hours: +$('#invHours').value, teams: picked(B, 'iteams') } }); $('#invBox').innerHTML = linkBox(r); }
      catch (e) { toast(e.message, { error: true }); }
    };
    B.onclick = (e) => { const b = e.target.closest('[data-inv]'); if (b) act(() => api('/api/auth/admin/invites/' + b.dataset.inv, { method: 'DELETE' })); };
  }

  // ── Connexion unique (OIDC) ──
  async function drawSso(B) {
    const c = await api('/api/iam/oidc');
    const rules = c.groupMap || [];
    B.innerHTML = `<p class="sub">${tr("« Se connecter avec l'annuaire de l'entreprise » par OpenID Connect : Microsoft Entra ID, Okta, Keycloak, Google Workspace, Authentik… Inscris Seydam comme application web chez l'annuaire avec l'adresse de retour ci-dessous. Pas à pas : docs/iam.md.")}</p>
      <div class="pol org-form">
        <label class="chk"><input type="checkbox" name="enabled" ${c.enabled ? 'checked' : ''}> ${tr('Activer la connexion unique')}</label>
        <label>${tr('Émetteur (issuer)')} <input name="issuer" value="${esc(c.issuer)}" placeholder="https://login.microsoftonline.com/<tenant>/v2.0"></label>
        <label>${tr('Identifiant client')} <input name="clientId" value="${esc(c.clientId)}"></label>
        <label>${tr('Secret client')} <input name="clientSecret" type="password" autocomplete="new-password" placeholder="${c.hasSecret ? tr('enregistré (laisser vide pour le garder)') : tr('facultatif avec PKCE')}"></label>
        <label>${tr('Adresse de retour à déclarer')} <code class="secret">${esc(c.redirectUri || c.redirectUriDefault)}</code></label>
        <label>${tr('Adresse de retour imposée (derrière un proxy)')} <input name="redirectUri" value="${esc(c.redirectUri)}" placeholder="${esc(c.redirectUriDefault)}"></label>
        <label>${tr('Portées (scopes)')} <input name="scopes" value="${esc(c.scopes)}"></label>
        <label>${tr('Texte du bouton')} <input name="buttonLabel" value="${esc(c.buttonLabel)}" placeholder="${tr("Se connecter avec l'annuaire de l'entreprise")}"></label>
        <label>${tr("Claim de l'identifiant")} <input name="usernameClaim" value="${esc(c.usernameClaim)}"></label>
        <label>${tr('Claim des groupes')} <input name="groupsClaim" value="${esc(c.groupsClaim)}"></label>
        <label>${tr('Domaines autorisés (séparés par des virgules, vide : tous)')} <input name="allowedDomains" value="${esc((c.allowedDomains || []).join(', '))}"></label>
        <label>${tr("Tolérance d'horloge (secondes)")} <input name="clockSkew" type="number" min="0" max="600" value="${c.clockSkew}"></label>
        <label class="chk"><input type="checkbox" name="jit" ${c.jit ? 'checked' : ''}> ${tr('Créer le compte à la première connexion')}</label>
        <label>${tr('Rôle des comptes créés')} <select name="defaultRole">${roleOpts(c.defaultRole)}</select></label>
        <label class="chk"><input type="checkbox" name="linkLocalByEmail" ${c.linkLocalByEmail ? 'checked' : ''}> ${tr("Lier un compte local existant par son adresse (adresse vérifiée par l'annuaire)")}</label>
        <label class="chk"><input type="checkbox" name="enforce" ${c.enforce ? 'checked' : ''}> ${tr("Connexion unique obligatoire (les propriétaires gardent leur mot de passe local de secours)")}</label>
      </div>
      <h4>${tr("Groupes de l'annuaire → équipes et rôle")}</h4>
      <div id="ssoRules">${rules.map((r, i) => ruleRow(r, i)).join('')}</div>
      <button class="btn" id="ssoRuleAdd">${tr('Ajouter une règle')}</button>
      <div class="field"><button class="btn primary" id="ssoSave">${tr('Enregistrer')}</button><button class="btn" id="ssoTest">${tr("Tester l'annuaire")}</button></div><div id="ssoOut"></div>`;
    const read = () => {
      const f = (n) => B.querySelector(`[name="${n}"]`);
      const out = { enabled: f('enabled').checked, issuer: f('issuer').value.trim(), clientId: f('clientId').value.trim(), scopes: f('scopes').value.trim(),
        buttonLabel: f('buttonLabel').value.trim(), usernameClaim: f('usernameClaim').value.trim(), groupsClaim: f('groupsClaim').value.trim(),
        allowedDomains: f('allowedDomains').value.split(',').map((x) => x.trim()).filter(Boolean), clockSkew: +f('clockSkew').value || 0,
        jit: f('jit').checked, defaultRole: f('defaultRole').value, linkLocalByEmail: f('linkLocalByEmail').checked, enforce: f('enforce').checked,
        redirectUri: f('redirectUri').value.trim(),
        groupMap: [...B.querySelectorAll('.sso-rule')].map((r) => ({ group: r.querySelector('[name=rg]').value.trim(), role: r.querySelector('[name=rr]').value || null, teams: picked(r, 'rt') })).filter((r) => r.group) };
      if (f('clientSecret').value) out.clientSecret = f('clientSecret').value;
      return out;
    };
    $('#ssoRuleAdd').onclick = () => $('#ssoRules').insertAdjacentHTML('beforeend', ruleRow({ group: '', role: null, teams: [] }, Date.now()));
    $('#ssoRules').onclick = (e) => { const b = e.target.closest('[data-rmrule]'); if (b) b.closest('.sso-rule').remove(); };
    $('#ssoSave').onclick = async () => {
      if (read().enforce && !confirm(tr("Rendre la connexion unique obligatoire ? Seuls les propriétaires pourront encore se connecter avec leur mot de passe local."))) return;
      try { await api('/api/iam/oidc', { method: 'PUT', json: read() }); toast(tr('Enregistré.')); drawSso(B); } catch (e) { toast(e.message, { error: true }); }
    };
    $('#ssoTest').onclick = async () => {
      try { const r = await api('/api/iam/oidc/test', { json: {} });
        $('#ssoOut').innerHTML = r.ok ? `<p class="sub">${tr('Annuaire joignable : {n} clés de signature, PKCE {pkce}.', { n: r.keys, pkce: r.pkce ? tr('pris en charge') : tr('non annoncé') })}</p>` : `<p class="auth-warn">${esc(r.error)}</p>`; }
      catch (e) { toast(e.message, { error: true }); }
    };
  }
  const ruleRow = (r, i) => `<div class="sso-rule org-panel"><div class="field"><input name="rg" value="${esc(r.group)}" placeholder="${tr('Groupe (nom ou identifiant, ex. seydam-ingenieurs)')}" style="flex:2">
      <select name="rr" aria-label="${tr('Rôle')}">${roleOpts(r.role, { none: true })}</select><button class="btn danger" data-rmrule="${i}">${tr('Retirer')}</button></div>
      ${O.teams.length ? `<div class="org-grid">${checks('rt', O.teams.map((t) => [t.id, t.name]), r.teams || [])}</div>` : ''}</div>`;

  // ── Connexion unique (SAML) ──
  async function drawSaml(B) {
    const c = await api('/api/iam/saml'), quand = Date.now() / 1000;
    const champ = (n, l, ph = '', attr = '') => `<label>${l} <input name="${n}" value="${esc(c[n])}" placeholder="${esc(ph)}" ${attr}></label>`;
    const coche = (n, l) => `<label class="chk"><input type="checkbox" name="${n}" ${c[n] ? 'checked' : ''}> ${l}</label>`;
    B.innerHTML = `<p class="sub">${tr("Pour les annuaires qui ne proposent pas OpenID Connect, comme AD FS ou Shibboleth. Si le tien le propose, préfère l'onglet « Connexion unique », plus simple. Pas à pas : docs/iam.md.")}</p>
      <h4>${tr("1. Donne ces adresses à l'annuaire")}</h4>
      <div class="pol org-form">
        <label>${tr('Identifiant de Seydam (entity ID)')} <code class="secret">${esc(c.spEntityId)}</code></label>
        <label>${tr('Adresse de réponse (ACS)')} <code class="secret">${esc(c.acs)}</code></label>
        ${champ('baseUrl', tr('Adresse de Seydam imposée (derrière un proxy)'), location.origin)}
      </div>
      <div class="field"><a class="btn" href="/api/auth/saml/metadata" download="seydam-saml.xml">${tr('Télécharger les métadonnées de Seydam')}</a></div>
      <h4>${tr("2. Donne à Seydam les métadonnées de l'annuaire")}</h4>
      <div class="field"><button class="btn" id="samlFichier">${tr('Choisir le fichier XML')}</button><input type="file" id="samlXml" accept=".xml,text/xml,application/xml" hidden></div>
      <div class="field"><input name="metadataUrl" value="${esc(c.metadataUrl)}" placeholder="${esc(tr('ou son adresse (https://…)'))}" aria-label="${esc(tr('Adresse des métadonnées'))}"><button class="btn" id="samlRelire">${tr('Lire à cette adresse')}</button></div>
      ${c.entityId ? `<div class="org-panel"><b>${esc(c.entityId)}</b><p class="sub">${esc(c.ssoUrl)}</p>
        ${c.certs.map((x) => `<p class="${x.fin < quand + 30 * 86400 ? 'auth-warn' : 'sub'}">${x.fin < quand ? tr("Certificat expiré le {date} : demande les nouvelles métadonnées à l'annuaire.", { date: I18N.date(x.fin * 1000) }) : tr("Certificat valable jusqu'au {date}", { date: I18N.date(x.fin * 1000) })}<br><small title="SHA-256">${esc(x.empreinte.slice(0, 47))}…</small></p>`).join('')}</div>` : ''}
      <h4>${tr('3. Règle les comptes')}</h4>
      <div class="pol org-form">
        ${coche('enabled', tr('Activer la connexion SAML'))}
        ${champ('buttonLabel', tr('Texte du bouton'), tr("Se connecter avec l'annuaire de l'entreprise"))}
        ${coche('jit', tr('Créer le compte à la première connexion'))}
        <label>${tr('Rôle des comptes créés')} <select name="defaultRole">${roleOpts(c.defaultRole)}</select></label>
        <label>${tr('Domaines autorisés (séparés par des virgules, vide : tous)')} <input name="allowedDomains" value="${esc((c.allowedDomains || []).join(', '))}"></label>
        ${coche('enforce', tr('Connexion unique obligatoire (les propriétaires gardent leur mot de passe local de secours)'))}
      </div>
      <details class="org-panel"><summary>${tr('Attributs et horloge')}</summary><div class="pol org-form">
        ${champ('idAttribute', tr("Attribut de l'identifiant fixe"), 'NameID')}
        ${champ('usernameAttribute', tr("Attribut du nom d'utilisateur"), tr('trouvé tout seul'))}
        ${champ('emailAttribute', tr("Attribut de l'adresse e-mail"), tr('trouvé tout seul'))}
        ${champ('nameAttribute', tr('Attribut du nom affiché'), tr('trouvé tout seul'))}
        ${champ('groupsAttribute', tr('Attribut des groupes'), tr('trouvé tout seul'))}
        ${champ('clockSkew', tr("Tolérance d'horloge (secondes)"), '', 'type="number" min="0" max="600"')}
      </div></details>
      <h4>${tr("Groupes de l'annuaire → équipes et rôle")}</h4>
      <div id="samlRules">${(c.groupMap || []).map((r, i) => ruleRow(r, i)).join('')}</div>
      <button class="btn" id="samlRuleAdd">${tr('Ajouter une règle')}</button>
      <div class="field"><button class="btn primary" id="samlSave">${tr('Enregistrer')}</button></div>`;
    const f = (n) => B.querySelector(`[name="${n}"]`);
    const lire = () => ({
      ...Object.fromEntries(['baseUrl', 'metadataUrl', 'buttonLabel', 'idAttribute', 'usernameAttribute', 'emailAttribute', 'nameAttribute', 'groupsAttribute'].map((n) => [n, f(n).value.trim()])),
      ...Object.fromEntries(['enabled', 'jit', 'enforce'].map((n) => [n, f(n).checked])), defaultRole: f('defaultRole').value, clockSkew: +f('clockSkew').value || 0,
      allowedDomains: f('allowedDomains').value.split(',').map((x) => x.trim()).filter(Boolean),
      groupMap: [...B.querySelectorAll('.sso-rule')].map((r) => ({ group: r.querySelector('[name=rg]').value.trim(), role: r.querySelector('[name=rr]').value || null, teams: picked(r, 'rt') })).filter((r) => r.group) });
    const envoyer = async (json) => {
      if (json.enforce && !c.enforce && !confirm(tr('Rendre la connexion unique obligatoire ? Seuls les propriétaires pourront encore se connecter avec leur mot de passe local.'))) return;
      try { await api('/api/iam/saml', { method: 'PUT', json }); toast(tr('Enregistré.')); drawSaml(B); } catch (e) { toast(e.message, { error: true }); }
    };
    $('#samlFichier').onclick = () => $('#samlXml').click();
    $('#samlXml').onchange = async (e) => { const x = e.target.files[0]; if (x) envoyer({ ...lire(), metadataXml: await x.text() }); };
    $('#samlRelire').onclick = () => envoyer({ ...lire(), relire: true });
    $('#samlSave').onclick = () => envoyer(lire());
    $('#samlRuleAdd').onclick = () => $('#samlRules').insertAdjacentHTML('beforeend', ruleRow({ group: '', role: null, teams: [] }, Date.now()));
    $('#samlRules').onclick = (e) => { const b = e.target.closest('[data-rmrule]'); if (b) b.closest('.sso-rule').remove(); };
  }

  // ── Annuaire (LDAP) ──
  const LDAP_MODELES = {
    'Active Directory': { userFilter: '(&(objectCategory=person)(objectClass=user)(sAMAccountName={login}))', idAttribute: 'objectGUID', nameAttribute: 'displayName', mailAttribute: 'mail', groupsAttribute: 'memberOf', groupFilter: '' },
    OpenLDAP: { userFilter: '(&(objectClass=inetOrgPerson)(uid={login}))', idAttribute: 'entryUUID', nameAttribute: 'cn', mailAttribute: 'mail', groupsAttribute: 'memberOf', groupFilter: '(&(objectClass=groupOfNames)(member={dn}))' },
  };
  async function drawLdap(B) {
    const c = await api('/api/iam/ldap');
    const champ = (n, label, ph = '', attrs = '') => `<label>${label} <input name="${n}" value="${esc(c[n])}" placeholder="${esc(ph)}" dir="ltr" autocomplete="off" spellcheck="false" ${attrs}></label>`;
    B.innerHTML = `<p class="sub">${tr("Chacun se connecte avec son compte d'entreprise (Active Directory, OpenLDAP…). L'annuaire vérifie le mot de passe ; Seydam ne l'enregistre jamais. Pas à pas : docs/iam.md.")}</p>
      ${c.available ? '' : `<p class="auth-warn">${tr("La bibliothèque « ldap3 » manque : relance l'installation de Seydam.")}</p>`}
      <div class="field">${Object.keys(LDAP_MODELES).map((m) => `<button class="btn" data-modele="${m}">${tr('Remplir pour {name}', { name: m })}</button>`).join('')}</div>
      <div class="pol org-form">
        <label class="chk"><input type="checkbox" name="enabled" ${c.enabled ? 'checked' : ''}> ${tr("Activer la connexion par l'annuaire")}</label>
        ${champ('url', tr("Adresse de l'annuaire"), 'ldaps://ad.example.com')}
        <label class="chk"><input type="checkbox" name="startTls" ${c.startTls ? 'checked' : ''}> ${tr('Chiffrer avec StartTLS (adresses ldap://)')}</label>
        <label>${tr("Certificat de l'autorité de l'entreprise (PEM, facultatif)")} <textarea name="caPem" rows="3" dir="ltr" spellcheck="false" placeholder="-----BEGIN CERTIFICATE-----">${esc(c.caPem)}</textarea></label>
        ${champ('baseDn', tr('Base de recherche'), 'DC=example,DC=com')}
        ${champ('userFilter', tr('Filtre pour trouver la personne'), '(uid={login})')}
        ${champ('bindDn', tr('Compte de lecture (facultatif)'), 'CN=seydam,OU=Services,DC=example,DC=com')}
        <label>${tr('Mot de passe du compte de lecture')} <input name="bindPassword" type="password" autocomplete="new-password" placeholder="${c.hasSecret ? tr('enregistré (laisser vide pour le garder)') : ''}"></label>
        ${champ('userTemplate', tr('Sans compte de lecture : forme du nom de connexion'), '{login}@example.com')}
        ${champ('idAttribute', tr('Identifiant stable'), 'objectGUID')}
        ${champ('nameAttribute', tr('Attribut du nom'), 'displayName')}
        ${champ('mailAttribute', tr("Attribut de l'adresse e-mail"), 'mail')}
        ${champ('groupsAttribute', tr('Attribut des groupes'), 'memberOf')}
        ${champ('groupFilter', tr('Filtre pour chercher les groupes (facultatif)'), '(member={dn})')}
        ${champ('groupBase', tr('Base de recherche des groupes (facultatif)'), 'OU=Groups,DC=example,DC=com')}
        <label class="chk"><input type="checkbox" name="jit" ${c.jit ? 'checked' : ''}> ${tr('Créer le compte à la première connexion')}</label>
        <label>${tr('Rôle des comptes créés')} <select name="defaultRole">${roleOpts(c.defaultRole)}</select></label>
      </div>
      <h4>${tr("Groupes de l'annuaire → équipes et rôle")}</h4>
      <p class="sub">${tr("Le nom complet d'un groupe (CN=…,OU=…) est plus sûr que son nom court.")}</p>
      <div id="ldapRules">${(c.groupMap || []).map(ruleRow).join('')}</div>
      <button class="btn" id="ldapRuleAdd">${tr('Ajouter une règle')}</button>
      <div class="pol org-form" style="margin-top:14px"><label>${tr("Personne à chercher pendant l'essai (facultatif)")} <input id="ldapWho" autocomplete="off" placeholder="${tr('Identifiant')}"></label></div>
      <div class="field"><button class="btn primary" id="ldapSave">${tr('Enregistrer')}</button><button class="btn" id="ldapTest">${tr('Tester')}</button></div><div id="ldapOut" role="status"></div>`;
    const f = (n) => B.querySelector(`[name="${n}"]`);
    const read = () => {
      const out = { groupMap: [...B.querySelectorAll('.sso-rule')].map((r) => ({ group: r.querySelector('[name=rg]').value.trim(), role: r.querySelector('[name=rr]').value || null, teams: picked(r, 'rt') })).filter((r) => r.group) };
      for (const n of ['enabled', 'startTls', 'jit']) out[n] = f(n).checked;
      for (const n of ['url', 'caPem', 'baseDn', 'userFilter', 'bindDn', 'userTemplate', 'idAttribute', 'nameAttribute', 'mailAttribute', 'groupsAttribute', 'groupFilter', 'groupBase', 'defaultRole']) out[n] = f(n).value.trim();
      if (f('bindPassword').value) out.bindPassword = f('bindPassword').value;
      return out;
    };
    B.onclick = (e) => {
      const m = e.target.closest('[data-modele]'); if (m) for (const [n, v] of Object.entries(LDAP_MODELES[m.dataset.modele])) f(n).value = v;
      const b = e.target.closest('[data-rmrule]'); if (b) b.closest('.sso-rule').remove();
    };
    $('#ldapRuleAdd').onclick = () => $('#ldapRules').insertAdjacentHTML('beforeend', ruleRow({ group: '', role: null, teams: [] }, Date.now()));
    $('#ldapSave').onclick = async () => {
      try { await api('/api/iam/ldap', { method: 'PUT', json: read() }); toast(tr('Enregistré.')); drawLdap(B); } catch (e) { toast(e.message, { error: true }); }
    };
    $('#ldapTest').onclick = async () => {
      const out = $('#ldapOut'); $('#ldapTest').disabled = true; out.innerHTML = `<p class="sub">${tr('Essai en cours…')}</p>`;
      try {
        const r = await api('/api/iam/ldap/test', { json: { config: read(), login: $('#ldapWho').value.trim() } }), p = r.person;
        const lignes = !r.ok ? [] : r.limited ? [tr("Annuaire joignable. Sans compte de lecture, l'essai s'arrête ici : connecte-toi pour vérifier la suite.")]
          : [tr('Annuaire joignable, recherche autorisée.'), ...(p ? [tr('Personne trouvée : {name}', { name: p.name + (p.email ? ` (${p.email})` : '') }), ...(p.disabled ? [tr("Ce compte est désactivé dans l'annuaire.")] : []),
            tr('Groupes : {list}', { list: p.groups.join(' ; ') || tr('aucun') }), tr('Règles qui s\'appliquent : {list}', { list: p.rules.join(' ; ') || tr('aucune') })] : [])];
        out.innerHTML = r.ok ? lignes.map((l) => `<p class="sub">${esc(l)}</p>`).join('') : `<p class="auth-warn">${esc(I18N.err(r.code, r.vars, r.detail))}</p>`;
      } catch (e) { out.innerHTML = `<p class="auth-warn">${esc(e.message)}</p>`; }
      $('#ldapTest').disabled = false;
    };
  }

  // ── Provisionnement (SCIM) ──
  function drawScim(B) {
    B.innerHTML = `<p class="sub">${tr("L'annuaire de l'entreprise crée, met à jour et désactive les comptes et les équipes de Seydam (SCIM 2.0). Désactiver un compte dans l'annuaire coupe aussitôt ses sessions, ses clés d'API et ses réponses en cours.")}</p>
      <div class="row"><div class="grow"><b>${tr('Adresse SCIM')}</b><small><code>${esc(location.origin)}/scim/v2</code></small></div></div>
      <div class="field"><label>${tr('Rôle des comptes provisionnés')} <select id="scimRole">${roleOpts((O.scimDefaultRole) || 'membre')}</select></label><button class="btn" id="scimRoleSave">${tr('Enregistrer')}</button></div>
      <h4>${tr('Jetons')}</h4>
      ${O.scim.map((t) => `<div class="row"><div class="grow"><b>${esc(t.name)}</b><small>${tr('Créé le {date} · utilisé : {last}', { date: when(t.created), last: when(t.lastUsed) })}</small></div><button class="btn danger" data-tok="${t.id}">${tr('Révoquer')}</button></div>`).join('') || `<p class="sub">${tr('Aucun jeton.')}</p>`}
      <div class="field"><input id="tokName" placeholder="${tr("Nom (ex. Entra ID)")}"><button class="btn primary" id="tokAdd">${tr('Créer un jeton')}</button></div><div id="tokBox"></div>`;
    $('#tokAdd').onclick = async () => {
      try { const r = await api('/api/iam/scim/tokens', { json: { name: $('#tokName').value || 'Annuaire' } });
        O.scim = r.tokens; drawScim(B);
        $('#tokBox').innerHTML = `<p class="auth-warn">${tr('Copie ce jeton maintenant, il ne sera plus affiché :')} <code class="secret">${esc(r.token)}</code></p>`; }
      catch (e) { toast(e.message, { error: true }); }
    };
    $('#scimRoleSave').onclick = () => act(() => api('/api/iam/scim', { method: 'PUT', json: { defaultRole: $('#scimRole').value } }), tr('Enregistré.'));
    B.onclick = (e) => { const b = e.target.closest('[data-tok]'); if (b && confirm(tr("Révoquer ce jeton ? L'annuaire ne pourra plus provisionner."))) act(() => api('/api/iam/scim/tokens/' + b.dataset.tok, { method: 'DELETE' }), tr('Jeton révoqué.')); };
  }

  // ── Journal d'audit ──
  const AF = { event: '', user: '', since: '', until: '', q: '' };
  function auditQuery(extra = {}) {
    const p = new URLSearchParams();
    if (AF.event) p.set('event', AF.event); if (AF.user) p.set('user', AF.user); if (AF.q) p.set('q', AF.q);
    if (AF.since) p.set('since', String(new Date(AF.since + 'T00:00').getTime() / 1000));
    if (AF.until) p.set('until', String(new Date(AF.until + 'T23:59:59').getTime() / 1000));
    for (const [k, v] of Object.entries(extra)) p.set(k, v);
    return '/api/auth/admin/audit/search?' + p.toString();
  }
  const evLabel = (e) => (EVENTS[e] ? tr(EVENTS[e]) : (window.SeydamAuditLabel?.(e) || e.replace(/_/g, ' ')));
  async function drawAudit(B) {
    const rows = await api(auditQuery({ limit: 300 }));
    const users = O.users || [];
    B.innerHTML = `<div class="field org-filters">
        <input id="afEvent" list="afEvents" placeholder="${tr("Type d'évènement")}" value="${esc(AF.event)}"><datalist id="afEvents">${[...new Set(rows.map((r) => r.event))].map((e) => `<option value="${esc(e)}">${esc(evLabel(e))}</option>`).join('')}</datalist>
        ${users.length ? `<select id="afUser"><option value="">${tr('Tous les comptes')}</option>${users.map((u) => `<option value="${u.id}" ${u.id === AF.user ? 'selected' : ''}>${esc(u.display)}</option>`).join('')}</select>` : ''}
        <input type="date" id="afSince" value="${esc(AF.since)}" aria-label="${tr('Depuis')}"><input type="date" id="afUntil" value="${esc(AF.until)}" aria-label="${tr("Jusqu'au")}">
        <input id="afQ" placeholder="${tr('Texte (adresse, nom…)')}" value="${esc(AF.q)}"><button class="btn" id="afGo">${tr('Filtrer')}</button></div>
      <div class="field"><a class="btn" href="${esc(auditQuery({ format: 'csv', limit: 100000 }))}" download>${tr('Exporter en CSV')}</a><a class="btn" href="${esc(auditQuery({ format: 'download', limit: 100000 }))}" download>${tr('Exporter en JSON')}</a>
        <span class="sub">${tr('{n} évènements affichés', { n: rows.length })}</span></div>
      <div class="audit">${rows.map((e) => `<div><span>${when(e.t)}</span><b>${esc(evLabel(e.event))}</b><span>${esc(e.userName || '')}${e.targetName ? ' → ' + esc(e.targetName) : ''}</span><span>${esc(e.ip || '')}</span></div>`).join('') || `<p class="sub">${tr('Vide.')}</p>`}</div>`;
    $('#afGo').onclick = () => {
      Object.assign(AF, { event: $('#afEvent').value.trim(), user: $('#afUser')?.value || '', since: $('#afSince').value, until: $('#afUntil').value, q: $('#afQ').value.trim() });
      drawAudit(B);
    };
  }

  // ── Sécurité et réseau (politique, accès réseau) ──
  async function drawSecurity(B) {
    const net = await api('/api/auth/admin/network'), p = O.policy;
    B.innerHTML = `<div class="pol">
        <label>${tr('Double authentification obligatoire')} <select data-pol="require2fa"><option value="none">${tr('non')}</option><option value="admins">${tr('administrateurs')}</option><option value="all">${tr('tout le monde')}</option></select></label>
        <label>${tr('Inscription')} <select data-pol="signup"><option value="invite">${tr('sur invitation')}</option><option value="open">${tr('ouverte (rôle lecteur)')}</option><option value="closed">${tr('fermée')}</option></select></label>
        <label>${tr('Déconnexion après inactivité (heures)')} <input type="number" min="1" max="720" data-pol="sessionIdleHours"></label>
        <label>${tr("Durée maximale d'une session (jours)")} <input type="number" min="1" max="90" data-pol="sessionMaxDays"></label>
        <label>${tr("Validité d'une invitation (heures)")} <input type="number" min="1" max="720" data-pol="inviteHours"></label>
        <label class="chk"><input type="checkbox" data-pol="memberHostAccess"> ${tr("Les membres peuvent utiliser le terminal, l'Atelier et le Studio sur cette machine")}</label>
        <label class="chk"><input type="checkbox" data-pol="autoLogin"> ${tr("Connexion automatique sur cet ordinateur quand il n'y a qu'un compte (mode solo)")}</label>
      </div>
      <h3 style="margin-top:18px">${tr('Accès réseau')}</h3>
      <div class="row"><div class="grow"><b>${net.lan ? tr('Ouvert au réseau local (HTTPS)') : tr('Cet ordinateur uniquement')}</b>
        <small>${net.lan ? tr('Adresses : {list} · nom : {host}', { list: net.addresses.map((a) => `https://${a}:${net.port}`).join(', ') || '—', host: esc(net.hostname) }) : tr("Recommandé si tu es seul. Pour travailler à plusieurs, ouvre l'accès au réseau local : HTTPS et connexion deviennent obligatoires.")}
        ${net.running !== net.host ? ` · <b>${tr('redémarre Seydam pour appliquer')}</b>` : ''}</small></div>
        ${can('reglages.admin') ? `<button class="btn" id="netToggle">${net.lan ? tr('Limiter à cet ordinateur') : tr('Ouvrir au réseau local')}</button>` : ''}</div>`;
    B.querySelectorAll('[data-pol]').forEach((el) => {
      const k = el.dataset.pol;
      if (el.type === 'checkbox') el.checked = !!p[k]; else el.value = p[k];
      el.onchange = async () => { try { await api('/api/auth/admin/policy', { method: 'PUT', json: { [k]: el.type === 'checkbox' ? el.checked : el.value } }); toast(tr('Politique enregistrée.')); } catch (e) { toast(e.message, { error: true }); } };
    });
    if ($('#netToggle')) $('#netToggle').onclick = () => {
      if (!net.lan && !confirm(tr("Ouvrir Seydam au réseau local ? Les autres appareils pourront s'y connecter avec un compte (HTTPS, certificat auto-signé). Il faudra redémarrer Seydam."))) return;
      act(() => api('/api/auth/admin/network', { method: 'PUT', json: { lan: !net.lan } }), tr('Enregistré : redémarre Seydam pour appliquer.'));
    };
  }

  const _render = renderTab;
  renderTab = async function () {
    if (currentTab === 'org') return renderOrg($('#tabBody'));
    return _render();
  };
  window.addEventListener('seydam:lang', () => {
    const o = $('#tabs [data-tab="org"] span:last-child'); if (o) o.textContent = tr('Organisation');
  });
  refreshStatus();
})();
