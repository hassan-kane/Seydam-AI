// Comptes dans l'interface : onglet « Compte » des Réglages (l'administration est dans org.js), carte utilisateur dans la barre latérale,
// moteur occupé par un autre membre, partage, et redirection vers /login si la session expire.
// Se branche sur app.js sans le modifier : renderTab et refreshStatus sont enveloppées.
(function () {
  // ── session expirée ou double authentification imposée ──
  const _fetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const r = await _fetch(input, init);
    const url = typeof input === 'string' ? input : input.url;
    if (url.startsWith('/api/') && !url.startsWith('/api/auth/') && (r.status === 401 || r.status === 403)) {
      const d = await r.clone().json().catch(() => ({}));
      if (d.code === 'login') location.href = '/login?next=' + encodeURIComponent(location.pathname);
      if (d.code === '2fa_required' && $('#settings').hidden) { toast(I18N.err('auth.2fa_required', null, d.detail), { error: true, ms: 7000 }); openSettings('account'); }
    }
    return r;
  };

  // rôles intégrés (les rôles personnalisés portent leur propre nom, roleLabel)
  const ROLES = { proprietaire: nt('Propriétaire'), administrateur: nt('Administrateur'), membre: nt('Membre'), lecteur: nt('Lecteur') };
  const ROLE = new Proxy(ROLES, { get: (o, k) => (o[k] ? tr(o[k]) : '') });   // libellé du rôle dans la langue courante
  const roleOf = (u) => ROLE[u.role] || u.roleLabel || '';
  const when = (t) => t ? I18N.date(t, { dateStyle: 'short', timeStyle: 'short' }) : tr('jamais');
  // moyen de connexion d'une session (enregistré en français par le serveur)
  const METHOD = [nt('mot de passe'), nt('mot de passe + code'), nt("clé d'accès"), nt('inscription'), nt('téléphone (QR code)')];
  // évènements du journal de sécurité
  const AUDIT = { connexion: nt("connexion"), connexion_echec: nt("échec de connexion"), connexion_bloquee_ip: nt("adresse bloquée (trop d'échecs)"), deconnexion: nt("déconnexion"), compte_cree: nt("compte créé"), compte_desactive: nt("compte désactivé"), compte_reactive: nt("compte réactivé"), role_change: nt("rôle changé"), mot_de_passe_change: nt("mot de passe changé"), reinitialisation_creee: nt("lien de réinitialisation créé"), sessions_fermees: nt("sessions fermées"), double_auth_activee: nt("double authentification activée"), double_auth_desactivee: nt("double authentification désactivée"), double_auth_echec: nt("code de double authentification refusé"), double_auth_reinitialisee: nt("double authentification retirée"), code_secours_utilise: nt("code de secours utilisé"), codes_secours_generes: nt("codes de secours générés"), cle_acces_ajoutee: nt("clé d'accès ajoutée"), cle_acces_supprimee: nt("clé d'accès supprimée"), cle_acces_echec: nt("échec d'enrôlement d'une clé d'accès"), cle_acces_inconnue: nt("clé d'accès inconnue"), cle_acces_refusee: nt("clé d'accès refusée"), cle_api_creee: nt("clé d'API créée"), cle_api_revoquee: nt("clé d'API révoquée"), partage: nt("partage"), politique_modifiee: nt("politique modifiée"), reseau_modifie: nt("accès réseau modifié"), recuperation_demandee: nt("code de récupération affiché"), recuperation_refusee: nt("code de récupération refusé"), mot_de_passe_recupere: nt("mot de passe récupéré avec un code"), telephone_lien: nt("QR code de connexion créé"), telephone_refuse: nt("QR code de connexion refusé"), dehors_demande: nt("liaison avec la Freebox demandée"), dehors_oublie: nt("Freebox oubliée"), dehors_acces_ajoute: nt("accès depuis Internet ajouté"), dehors_acces_retire: nt("accès depuis Internet retiré"), dehors_code_montre: nt("code d'accès depuis Internet affiché"), dehors_serveur: nt("VPN de la Freebox réglé"), dehors_adresse_fixe: nt("adresse de l'ordinateur gardée"), csrf_refuse: nt("requête d'une autre origine refusée") };
  window.SeydamAuditLabel = (e) => (AUDIT[e] ? tr(AUDIT[e]) : null);   // pour le journal d'audit (org.js)
  const me = () => S.status?.user || {};

  // ── onglets ──
  function addTabs() {
    const tabs = $('#tabs');
    if (!tabs.querySelector('[data-tab="account"]')) {
      const general = tabs.querySelector('[data-tab="general"]');   // « Général » reste en tête
      (general || tabs).insertAdjacentHTML(general ? 'afterend' : 'afterbegin', `<button data-tab="account"><span>${icon('lock')}</span><span>${tr('Compte')}</span></button>`);
    }
  }

  // ── carte utilisateur et moteur partagé ──
  function sideCard() {
    const u = me(); let el = $('#userCard');
    if (!el) { $('#settingsBtn').insertAdjacentHTML('afterend', '<div class="user-card" id="userCard"></div>'); el = $('#userCard'); }
    if (u.implicit) {
      el.innerHTML = `<span class="avatar">${icon('lock')}</span><span class="grow"><b>${tr('Cet ordinateur')}</b><small>${tr('Sans compte')} · <button type="button" class="uc-link" id="ucCreate" title="${tr('Créer le compte administrateur')}">${tr('Créer un compte')}</button></small></span>`;
      $('#ucCreate').onclick = () => { location.href = '/login'; };
    } else {
      el.innerHTML = `<span class="avatar">${esc((u.display || u.name || '?').slice(0, 1).toUpperCase())}</span>
        <span class="grow"><b>${esc(u.display || u.name)}</b><small>${esc(roleOf(u))}</small></span>
        <button class="icon-btn" id="ucOut" title="${tr('Se déconnecter')}" aria-label="${tr('Se déconnecter')}">${icon('x')}</button>`;
      $('#ucOut').onclick = async () => { await fetch('/api/auth/logout', { method: 'POST' }); location.href = '/login'; };
    }
    // moteur utilisé par quelqu'un d'autre : file d'attente partagée
    let b = $('#busyBadge');
    const others = S.status?.busyBy || [];
    if (others.length) {
      if (!b) { $('#statusTxt').insertAdjacentHTML('afterend', '<span class="busy-badge" id="busyBadge"></span>'); b = $('#busyBadge'); }
      b.textContent = '· ' + tr('moteur utilisé par {names}', { names: I18N.list(others) });
      b.title = tr('Le modèle local est partagé : ta demande passera dès que la réponse en cours sera terminée.');
    } else if (b) b.remove();
  }

  const _refresh = refreshStatus;
  refreshStatus = async function () {
    try { await _refresh(); } finally { try { addTabs(); sideCard(); } catch { /* interface pas encore prête */ } }
  };

  // ── Réglages → Compte ──
  async function renderAccount(B) {
    const d = await api('/api/auth/me');
    if (d.needsSetup) {
      B.innerHTML = `<h3>${tr('Compte')}</h3><p class="sub">${tr("Seydam fonctionne pour l'instant sans compte, uniquement sur cet ordinateur. Crée le compte administrateur pour protéger l'accès, ajouter des personnes et utiliser les clés d'accès.")}</p>
        <a class="btn primary" href="/login">${tr('Créer le compte administrateur')}</a>`;
      return;
    }
    const u = d.user, pk = window.SeydamPasskey?.supported(), ipHost = /^[\d.]+$|^\[/.test(location.hostname);
    B.innerHTML = `<h3>${tr('Compte')}</h3>
      ${d.twofaRequired ? `<p class="auth-warn">${tr("La politique impose la double authentification : active une application d'authentification ou une clé d'accès pour continuer.")}</p>` : ''}
      <div class="row"><div class="grow"><b>${esc(u.display)}</b> <span class="tag-s">${esc(u.name)}</span><span class="tag-s acc">${esc(roleOf(u))}</span>
        <small>${tr('Compte créé le {date} · accès à la machine hôte : {access}', { date: when(u.created), access: u.hostAccess ? tr('oui') : tr('non') })}</small></div></div>

      <h3 style="margin-top:18px">${tr('Mot de passe')}</h3>
      ${u.ldap && !u.localLogin ? `<p class="sub">${tr("Ton mot de passe se change dans l'annuaire de l'entreprise.")}</p>` : `<div class="field"><input type="password" id="pwOld" placeholder="${tr('Mot de passe actuel')}" autocomplete="current-password">
        <input type="password" id="pwNew" placeholder="${tr('Nouveau (12 caractères minimum)')}" autocomplete="new-password">
        <button class="btn" id="pwSave">${tr('Changer')}</button></div>
      <p class="sub"><a href="/login#oubli">${tr('Mot de passe oublié ?')}</a></p>`}

      <div ${u.ldap && !u.owner && !u.passkeys.length ? 'hidden' : ''}><h3 style="margin-top:18px">${tr("Clés d'accès")}</h3>
      <p class="sub">${tr('Connecte-toi sans mot de passe avec Windows Hello, une clé de sécurité ou ton téléphone. Enrôle chaque appareil que tu utilises.')}</p>
      ${u.passkeys.map((k) => `<div class="row"><div class="grow"><b>${esc(k.name)}</b><small>${tr('Ajoutée le {date} · dernière utilisation : {last}', { date: when(k.created), last: when(k.lastUsed) })}</small></div>
        <button class="btn" data-pkren="${k.id}">${tr('Renommer')}</button><button class="btn danger" data-pkdel="${k.id}">${tr('Supprimer')}</button></div>`).join('') || `<p class="sub">${tr("Aucune clé d'accès.")}</p>`}
      ${pk && !ipHost ? `<div class="field"><input id="pkName" placeholder="${tr("Nom de l'appareil (ex. PC portable, téléphone)")}"><button class="btn primary" id="pkAdd">${tr('Enrôler cet appareil')}</button></div>`
        : `<p class="sub">${ipHost ? tr("Ouvre Seydam avec un nom d'hôte ({link}) pour enrôler une clé d'accès.", { link: `<a href="http://localhost:${location.port}">localhost</a>` }) : tr("Ce navigateur ou cette connexion (HTTP hors de localhost) ne permet pas les clés d'accès.")}</p>`}</div>

      <h3 style="margin-top:18px">${tr('Connecter un téléphone')}</h3>
      <p class="sub">${tr("Ouvre ton compte sur un téléphone ou une tablette sans retaper ton mot de passe. L'appareil apparaît ensuite dans les sessions ouvertes, où tu peux le déconnecter.")}</p>
      <div id="telBox"></div>
      ${(u.perms || S.status?.user?.perms || []).includes('reglages.admin') ? `<p class="sub">${tr("Pour t'en servir aussi hors de chez toi :")} <button type="button" class="btn sm" id="telDehors">${tr('Accès hors de chez moi')}</button></p>` : ''}

      <h3 style="margin-top:18px">${tr("Application d'authentification")}</h3>
      ${u.twofa ? `<div class="row"><div class="grow"><b>${tr('Activée')}</b><small>${tr('{n} codes de secours restants', { n: u.recoveryLeft })}</small></div>
          <button class="btn" id="recNew">${tr('Nouveaux codes de secours')}</button><button class="btn danger" id="totpOff">${tr('Désactiver')}</button></div>`
        : `<p class="sub">${tr('Un code à 6 chiffres (Google Authenticator, Microsoft Authenticator, Aegis, 2FAS…) demandé après le mot de passe.')}</p>
          <button class="btn" id="totpOn">${tr('Activer')}</button><div id="totpBox"></div>`}

      <h3 style="margin-top:18px">${tr('Sessions ouvertes')}</h3>
      ${d.sessions.map((s) => `<div class="row"><div class="grow"><b>${esc(s.ua.split(') ')[0].replace(/^Mozilla\/5\.0 \(/, '') || tr('Navigateur'))}</b>${s.current ? `<span class="tag-s acc">${tr('cette session')}</span>` : ''}
        <small>${esc(tr(s.method))} · ${esc(s.ip || '')} · ${tr('dernière activité {date}', { date: when(s.last) })}</small></div>${s.current ? '' : `<button class="btn" data-sess="${s.id}">${tr('Fermer')}</button>`}</div>`).join('')}
      <button class="btn" id="sessOthers" style="margin-top:10px">${tr('Fermer toutes les autres sessions')}</button>

      <h3 style="margin-top:18px">${tr("Clés d'API")}</h3>
      <p class="sub">${tr("Pour utiliser l'API compatible OpenAI ({url}) depuis d'autres applications : {header}", { url: `<code>${location.origin}/v1</code>`, header: '<code>Authorization: Bearer sk-seydam-…</code>' })}</p>
      ${d.apikeys.map((k) => `<div class="row"><div class="grow"><b>${esc(k.name)}</b> <code>${esc(k.prefix)}…</code><small>${tr('Créée le {date} · utilisée : {last}', { date: when(k.created), last: when(k.lastUsed) })}</small></div>
        <button class="btn danger" data-key="${k.id}">${tr('Révoquer')}</button></div>`).join('')}
      <div class="field"><input id="keyName" placeholder="${tr('Nom de la clé (ex. VS Code)')}"><button class="btn" id="keyAdd">${tr('Créer une clé')}</button></div><div id="keyBox"></div>

      <h3 style="margin-top:18px">${tr('Travail de groupe')}</h3><div id="shareBox"><p class="sub">${tr('Chargement…')}</p></div>`;

    const act = async (fn, okMsg) => { try { await fn(); if (okMsg) toast(okMsg); renderTab(); } catch (e) { toast(e.message, { error: true }); } };
    window.Telephone?.bouton($('#telBox'));
    if ($('#telDehors')) $('#telDehors').onclick = () => openSettings('dehors');
    if ($('#pwSave')) $('#pwSave').onclick = () => act(() => api('/api/auth/password', { json: { old: $('#pwOld').value, new: $('#pwNew').value } }), tr('Mot de passe changé (les autres sessions sont fermées).'));
    if ($('#pkAdd')) $('#pkAdd').onclick = () => act(() => window.SeydamPasskey.register($('#pkName').value || tr("Clé d'accès")), tr('Appareil enrôlé.'));
    if ($('#totpOn')) $('#totpOn').onclick = async () => {
      const t = await api('/api/auth/totp/begin', { json: {} });
      $('#totpBox').innerHTML = `<div class="totp">${t.svg || ''}<div><p class="sub">${tr('Scanne ce QR code avec ton application, ou saisis la clé :')}</p><code class="secret">${esc(t.secret.replace(/(.{4})/g, '$1 ').trim())}</code>
        <div class="field"><input id="totpCode" inputmode="numeric" maxlength="6" placeholder="${tr('Code à 6 chiffres')}"><button class="btn primary" id="totpOk">${tr('Valider')}</button></div></div></div>`;
      $('#totpOk').onclick = async () => {
        try { const r = await api('/api/auth/totp/enable', { json: { code: $('#totpCode').value.trim() } }); showCodes(r.recovery); }
        catch (e) { toast(e.message, { error: true }); }
      };
    };
    if ($('#totpOff')) $('#totpOff').onclick = () => { const pw = prompt(tr('Mot de passe pour désactiver la double authentification :')); if (pw) act(() => api('/api/auth/totp/disable', { json: { password: pw } }), tr('Double authentification désactivée.')); };
    if ($('#recNew')) $('#recNew').onclick = async () => { const pw = prompt(tr('Mot de passe :')); if (!pw) return; try { showCodes((await api('/api/auth/recovery/new', { json: { password: pw } })).recovery); } catch (e) { toast(e.message, { error: true }); } };
    $('#sessOthers').onclick = () => act(() => api('/api/auth/sessions/revoke-others', { json: {} }), tr('Autres sessions fermées.'));
    $('#keyAdd').onclick = async () => {
      try { const r = await api('/api/auth/apikeys', { json: { name: $('#keyName').value || tr('Clé') } });
        $('#keyBox').innerHTML = `<p class="auth-warn">${tr('Copie cette clé maintenant, elle ne sera plus affichée :')} <code class="secret">${esc(r.key)}</code></p>`; }
      catch (e) { toast(e.message, { error: true }); }
    };
    B.onclick = (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.dataset.pkdel && confirm(tr("Supprimer cette clé d'accès ?"))) act(() => api('/api/auth/passkey/' + t.dataset.pkdel, { method: 'DELETE' }), tr('Clé supprimée.'));
      if (t.dataset.pkren) { const n = prompt(tr('Nouveau nom :')); if (n) act(() => api('/api/auth/passkey/' + t.dataset.pkren, { method: 'PATCH', json: { name: n } })); }
      if (t.dataset.sess) act(() => api('/api/auth/sessions/' + t.dataset.sess, { method: 'DELETE' }), tr('Session fermée.'));
      if (t.dataset.key && confirm(tr("Révoquer cette clé d'API ?"))) act(() => api('/api/auth/apikeys/' + t.dataset.key, { method: 'DELETE' }), tr('Clé révoquée.'));
    };
    renderShare();
  }

  function showCodes(codes) {
    $('#tabBody').insertAdjacentHTML('afterbegin', `<div class="auth-codes"><b>${tr('Codes de secours')}</b><p class="sub">${tr("Chacun ne sert qu'une fois, si tu perds ton téléphone. Garde-les en lieu sûr (gestionnaire de mots de passe, papier).")}</p>
      <pre>${codes.map(esc).join('\n')}</pre><button class="btn" id="codesOk">${tr("C'est noté")}</button></div>`);
    $('#codesOk').onclick = () => renderTab();
  }

  // ── partage ──
  async function renderShare() {
    const box = $('#shareBox'); if (!box) return;
    const [people, shared, convs] = await Promise.all([api('/api/auth/people'), api('/api/auth/shared'), api('/api/conversations')]);
    const mine = convs.filter((c) => !c.shared);
    const proj = window.Studio?.cur?.path || '';
    box.innerHTML = `
      <p class="sub">${tr('Partagés avec toi :')}</p>
      ${shared.conversations.map((c) => `<div class="row"><div class="grow"><b>${esc(c.title)}</b><small>${tr('Conversation')} · ${c.level === 'edit' ? tr('modification') : tr('lecture')}</small></div><button class="btn" data-openc="${c.id}">${tr('Ouvrir')}</button></div>`).join('')}
      ${shared.projects.map((p) => `<div class="row"><div class="grow"><b>${esc(p.path.split(/[\\/]/).pop())}</b><small>${tr('Projet du Studio de {owner}', { owner: esc(p.owner || '?') })} · ${p.level === 'edit' ? tr('modification') : tr('lecture')}</small></div><button class="btn" data-openp="${esc(p.path)}">${tr('Ouvrir')}</button></div>`).join('')}
      ${!shared.conversations.length && !shared.projects.length ? `<p class="sub">${tr("Rien pour l'instant.")}</p>` : ''}
      ${people.length ? `<p class="sub" style="margin-top:12px">${tr('Partager :')}</p>
      <div class="field"><select id="shKind"><option value="conversation">${tr('Conversation')}</option><option value="project">${tr('Projet du Studio')}</option></select>
        <select id="shConv" style="flex:1">${mine.map((c) => `<option value="${c.id}" ${c.id === S.conv?.id ? 'selected' : ''}>${esc(c.title)}</option>`).join('')}</select>
        <input id="shPath" placeholder="${tr('Dossier du projet')}" value="${esc(proj)}" hidden></div>
      <div class="field"><select id="shUser" style="flex:1">${people.map((p) => `<option value="${p.id}">${esc(p.display)} (${esc(roleOf(p))})</option>`).join('')}</select>
        <select id="shLevel"><option value="read">${tr('Lecture')}</option><option value="edit">${tr('Modification')}</option><option value="none">${tr('Retirer le partage')}</option></select>
        <button class="btn primary" id="shGo">${tr('Partager')}</button></div>
      <p class="sub">${tr("Modifier ou exécuter un projet du Studio demande en plus l'accès à la machine hôte (réglé par l'administrateur).")}</p>` : `<p class="sub">${tr("Personne d'autre n'a de compte pour l'instant.")}</p>`}`;
    if ($('#shKind')) $('#shKind').onchange = (e) => { const p = e.target.value === 'project'; $('#shConv').hidden = p; $('#shPath').hidden = !p; };
    if ($('#shGo')) $('#shGo').onclick = async () => {
      const kind = $('#shKind').value;
      try {
        await api('/api/auth/share', { json: { kind, id: $('#shConv').value, path: $('#shPath').value, user: $('#shUser').value, level: $('#shLevel').value } });
        toast($('#shLevel').value === 'none' ? tr('Partage retiré.') : tr('Partagé.')); renderShare();
      } catch (e) { toast(e.message, { error: true }); }
    };
    box.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.dataset.openc) { $('#settings').hidden = true; openConv(t.dataset.openc); }
      if (t.dataset.openp) { $('#settings').hidden = true; setMode('studio'); setTimeout(() => window.Studio?.openPath?.(t.dataset.openp), 100); }
    };
  }

  const _render = renderTab;
  renderTab = async function () {
    if (currentTab === 'account') { const r = await renderAccount($('#tabBody')); window.Examen?.profil($('#tabBody')); return r; }
    return _render();
  };
  // changement de langue : onglets et carte redessinés
  window.addEventListener('seydam:lang', () => {
    const a = $('#tabs [data-tab="account"] span:last-child');
    if (a) a.textContent = tr('Compte');
    try { sideCard(); } catch { /* statut pas encore connu */ }
  });
  // premier affichage : onglets et carte dès que le statut est connu
  refreshStatus();
})();
