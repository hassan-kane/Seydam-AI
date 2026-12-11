// Comptes dans l'interface : onglets « Compte » et « Utilisateurs » des Réglages, carte utilisateur dans la barre latérale,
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
      if (d.code === '2fa_required' && $('#settings').hidden) { toast(d.detail, { error: true, ms: 7000 }); openSettings('account'); }
    }
    return r;
  };

  const ROLE = { admin: 'Administrateur', membre: 'Membre', invite: 'Invité' };
  const when = (t) => t ? new Date(t * 1000).toLocaleString('fr', { dateStyle: 'short', timeStyle: 'short' }) : 'jamais';
  const me = () => S.status?.user || {};

  // ── onglets ──
  function addTabs() {
    const tabs = $('#tabs');
    if (!tabs.querySelector('[data-tab="account"]')) {
      tabs.insertAdjacentHTML('afterbegin', `<button data-tab="account"><span>${icon('lock')}</span><span>Compte</span></button>`);
    }
    const admin = me().role === 'admin' && !me().implicit;
    const ub = tabs.querySelector('[data-tab="users"]');
    if (admin && !ub) tabs.querySelector('[data-tab="account"]').insertAdjacentHTML('afterend', `<button data-tab="users"><span>${icon('shield')}</span><span>Utilisateurs</span></button>`);
    if (!admin && ub) ub.remove();
  }

  // ── carte utilisateur et moteur partagé ──
  function sideCard() {
    const u = me(); let el = $('#userCard');
    if (!el) { $('#settingsBtn').insertAdjacentHTML('afterend', '<div class="user-card" id="userCard"></div>'); el = $('#userCard'); }
    if (u.implicit) {
      el.innerHTML = `<span class="avatar">${icon('lock')}</span><span class="grow"><b>Cet ordinateur</b><small>Sans compte</small></span>
        <button class="btn sm" id="ucCreate" title="Créer le compte administrateur">Créer un compte</button>`;
      $('#ucCreate').onclick = () => { location.href = '/login'; };
    } else {
      el.innerHTML = `<span class="avatar">${esc((u.display || u.name || '?').slice(0, 1).toUpperCase())}</span>
        <span class="grow"><b>${esc(u.display || u.name)}</b><small>${ROLE[u.role] || ''}</small></span>
        <button class="icon-btn" id="ucOut" title="Se déconnecter" aria-label="Se déconnecter">${icon('x')}</button>`;
      $('#ucOut').onclick = async () => { await fetch('/api/auth/logout', { method: 'POST' }); location.href = '/login'; };
    }
    // moteur utilisé par quelqu'un d'autre : file d'attente partagée
    let b = $('#busyBadge');
    const others = S.status?.busyBy || [];
    if (others.length) {
      if (!b) { $('#statusTxt').insertAdjacentHTML('afterend', '<span class="busy-badge" id="busyBadge"></span>'); b = $('#busyBadge'); }
      b.textContent = `· moteur utilisé par ${others.join(', ')}`;
      b.title = 'Le modèle local est partagé : ta demande passera dès que la réponse en cours sera terminée.';
    } else if (b) b.remove();
    // sans accès à la machine hôte : ni terminal ni Atelier (le serveur refuse de toute façon)
    const host = u.hostAccess !== false;
    for (const id of ['#termBtn', '#modeAtelier']) { const x = $(id); if (x) x.hidden = !host; }
  }

  const _refresh = refreshStatus;
  refreshStatus = async function () {
    try { await _refresh(); } finally { try { addTabs(); sideCard(); } catch { /* interface pas encore prête */ } }
  };

  // ── Réglages → Compte ──
  async function renderAccount(B) {
    const d = await api('/api/auth/me');
    if (d.needsSetup) {
      B.innerHTML = `<h3>Compte</h3><p class="sub">Seydam fonctionne pour l'instant sans compte, uniquement sur cet ordinateur.
        Crée le compte administrateur pour protéger l'accès, ajouter des personnes et utiliser les clés d'accès.</p>
        <a class="btn primary" href="/login">Créer le compte administrateur</a>`;
      return;
    }
    const u = d.user, pk = window.SeydamPasskey?.supported(), ipHost = /^[\d.]+$|^\[/.test(location.hostname);
    B.innerHTML = `<h3>Compte</h3>
      ${d.twofaRequired ? '<p class="auth-warn">La politique impose la double authentification : active une application d\'authentification ou une clé d\'accès pour continuer.</p>' : ''}
      <div class="row"><div class="grow"><b>${esc(u.display)}</b> <span class="tag-s">${esc(u.name)}</span><span class="tag-s acc">${ROLE[u.role]}</span>
        <small>Compte créé le ${when(u.created)} · accès à la machine hôte : ${u.hostAccess ? 'oui' : 'non'}</small></div></div>

      <h3 style="margin-top:18px">Mot de passe</h3>
      <div class="field"><input type="password" id="pwOld" placeholder="Mot de passe actuel" autocomplete="current-password">
        <input type="password" id="pwNew" placeholder="Nouveau (12 caractères minimum)" autocomplete="new-password">
        <button class="btn" id="pwSave">Changer</button></div>

      <h3 style="margin-top:18px">Clés d'accès</h3>
      <p class="sub">Connecte-toi sans mot de passe avec Windows Hello, une clé de sécurité ou ton téléphone. Enrôle chaque appareil que tu utilises.</p>
      ${u.passkeys.map((k) => `<div class="row"><div class="grow"><b>${esc(k.name)}</b><small>Ajoutée le ${when(k.created)} · dernière utilisation : ${when(k.lastUsed)}</small></div>
        <button class="btn" data-pkren="${k.id}">Renommer</button><button class="btn danger" data-pkdel="${k.id}">Supprimer</button></div>`).join('') || '<p class="sub">Aucune clé d\'accès.</p>'}
      ${pk && !ipHost ? '<div class="field"><input id="pkName" placeholder="Nom de l\'appareil (ex. PC portable, téléphone)"><button class="btn primary" id="pkAdd">Enrôler cet appareil</button></div>'
        : `<p class="sub">${ipHost ? `Ouvre Seydam avec un nom d'hôte (<a href="http://localhost:${location.port}">localhost</a>) pour enrôler une clé d'accès.` : 'Ce navigateur ou cette connexion (HTTP hors de localhost) ne permet pas les clés d\'accès.'}</p>`}

      <h3 style="margin-top:18px">Application d'authentification</h3>
      ${u.twofa ? `<div class="row"><div class="grow"><b>Activée</b><small>${u.recoveryLeft} code(s) de secours restant(s)</small></div>
          <button class="btn" id="recNew">Nouveaux codes de secours</button><button class="btn danger" id="totpOff">Désactiver</button></div>`
        : `<p class="sub">Un code à 6 chiffres (Google Authenticator, Microsoft Authenticator, Aegis, 2FAS…) demandé après le mot de passe.</p>
          <button class="btn" id="totpOn">Activer</button><div id="totpBox"></div>`}

      <h3 style="margin-top:18px">Sessions ouvertes</h3>
      ${d.sessions.map((s) => `<div class="row"><div class="grow"><b>${esc(s.ua.split(') ')[0].replace(/^Mozilla\/5\.0 \(/, '') || 'Navigateur')}</b>${s.current ? '<span class="tag-s acc">cette session</span>' : ''}
        <small>${esc(s.method)} · ${esc(s.ip || '')} · dernière activité ${when(s.last)}</small></div>${s.current ? '' : `<button class="btn" data-sess="${s.id}">Fermer</button>`}</div>`).join('')}
      <button class="btn" id="sessOthers" style="margin-top:10px">Fermer toutes les autres sessions</button>

      <h3 style="margin-top:18px">Clés d'API</h3>
      <p class="sub">Pour utiliser l'API compatible OpenAI (<code>${location.origin}/v1</code>) depuis d'autres applications : <code>Authorization: Bearer sk-seydam-…</code></p>
      ${d.apikeys.map((k) => `<div class="row"><div class="grow"><b>${esc(k.name)}</b> <code>${esc(k.prefix)}…</code><small>Créée le ${when(k.created)} · utilisée : ${when(k.lastUsed)}</small></div>
        <button class="btn danger" data-key="${k.id}">Révoquer</button></div>`).join('')}
      <div class="field"><input id="keyName" placeholder="Nom de la clé (ex. VS Code)"><button class="btn" id="keyAdd">Créer une clé</button></div><div id="keyBox"></div>

      <h3 style="margin-top:18px">Travail de groupe</h3><div id="shareBox"><p class="sub">Chargement…</p></div>`;

    const act = async (fn, okMsg) => { try { await fn(); if (okMsg) toast(okMsg); renderTab(); } catch (e) { toast(e.message, { error: true }); } };
    $('#pwSave').onclick = () => act(() => api('/api/auth/password', { json: { old: $('#pwOld').value, new: $('#pwNew').value } }), 'Mot de passe changé (les autres sessions sont fermées).');
    if ($('#pkAdd')) $('#pkAdd').onclick = () => act(() => window.SeydamPasskey.register($('#pkName').value || 'Clé d\'accès'), 'Appareil enrôlé.');
    if ($('#totpOn')) $('#totpOn').onclick = async () => {
      const t = await api('/api/auth/totp/begin', { json: {} });
      $('#totpBox').innerHTML = `<div class="totp">${t.svg || ''}<div><p class="sub">Scanne ce QR code avec ton application, ou saisis la clé :</p><code class="secret">${esc(t.secret.replace(/(.{4})/g, '$1 ').trim())}</code>
        <div class="field"><input id="totpCode" inputmode="numeric" maxlength="6" placeholder="Code à 6 chiffres"><button class="btn primary" id="totpOk">Valider</button></div></div></div>`;
      $('#totpOk').onclick = async () => {
        try { const r = await api('/api/auth/totp/enable', { json: { code: $('#totpCode').value.trim() } }); showCodes(r.recovery); }
        catch (e) { toast(e.message, { error: true }); }
      };
    };
    if ($('#totpOff')) $('#totpOff').onclick = () => { const pw = prompt('Mot de passe pour désactiver la double authentification :'); if (pw) act(() => api('/api/auth/totp/disable', { json: { password: pw } }), 'Double authentification désactivée.'); };
    if ($('#recNew')) $('#recNew').onclick = async () => { const pw = prompt('Mot de passe :'); if (!pw) return; try { showCodes((await api('/api/auth/recovery/new', { json: { password: pw } })).recovery); } catch (e) { toast(e.message, { error: true }); } };
    $('#sessOthers').onclick = () => act(() => api('/api/auth/sessions/revoke-others', { json: {} }), 'Autres sessions fermées.');
    $('#keyAdd').onclick = async () => {
      try { const r = await api('/api/auth/apikeys', { json: { name: $('#keyName').value || 'Clé' } });
        $('#keyBox').innerHTML = `<p class="auth-warn">Copie cette clé maintenant, elle ne sera plus affichée : <code class="secret">${esc(r.key)}</code></p>`; }
      catch (e) { toast(e.message, { error: true }); }
    };
    B.onclick = (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.dataset.pkdel && confirm('Supprimer cette clé d\'accès ?')) act(() => api('/api/auth/passkey/' + t.dataset.pkdel, { method: 'DELETE' }), 'Clé supprimée.');
      if (t.dataset.pkren) { const n = prompt('Nouveau nom :'); if (n) act(() => api('/api/auth/passkey/' + t.dataset.pkren, { method: 'PATCH', json: { name: n } })); }
      if (t.dataset.sess) act(() => api('/api/auth/sessions/' + t.dataset.sess, { method: 'DELETE' }), 'Session fermée.');
      if (t.dataset.key && confirm('Révoquer cette clé d\'API ?')) act(() => api('/api/auth/apikeys/' + t.dataset.key, { method: 'DELETE' }), 'Clé révoquée.');
    };
    renderShare();
  }

  function showCodes(codes) {
    $('#tabBody').insertAdjacentHTML('afterbegin', `<div class="auth-codes"><b>Codes de secours</b><p class="sub">Chacun ne sert qu'une fois, si tu perds ton téléphone. Garde-les en lieu sûr (gestionnaire de mots de passe, papier).</p>
      <pre>${codes.map(esc).join('\n')}</pre><button class="btn" id="codesOk">C'est noté</button></div>`);
    $('#codesOk').onclick = () => renderTab();
  }

  // ── partage ──
  async function renderShare() {
    const box = $('#shareBox'); if (!box) return;
    const [people, shared, convs] = await Promise.all([api('/api/auth/people'), api('/api/auth/shared'), api('/api/conversations')]);
    const mine = convs.filter((c) => !c.shared);
    const proj = window.Studio?.cur?.path || '';
    box.innerHTML = `
      <p class="sub">Partagés avec toi :</p>
      ${shared.conversations.map((c) => `<div class="row"><div class="grow"><b>${esc(c.title)}</b><small>Conversation · ${c.level === 'edit' ? 'modification' : 'lecture'}</small></div><button class="btn" data-openc="${c.id}">Ouvrir</button></div>`).join('')}
      ${shared.projects.map((p) => `<div class="row"><div class="grow"><b>${esc(p.path.split(/[\\/]/).pop())}</b><small>Projet du Studio de ${esc(p.owner || '?')} · ${p.level === 'edit' ? 'modification' : 'lecture'}</small></div><button class="btn" data-openp="${esc(p.path)}">Ouvrir</button></div>`).join('')}
      ${!shared.conversations.length && !shared.projects.length ? '<p class="sub">Rien pour l\'instant.</p>' : ''}
      ${people.length ? `<p class="sub" style="margin-top:12px">Partager :</p>
      <div class="field"><select id="shKind"><option value="conversation">Conversation</option><option value="project">Projet du Studio</option></select>
        <select id="shConv" style="flex:1">${mine.map((c) => `<option value="${c.id}" ${c.id === S.conv?.id ? 'selected' : ''}>${esc(c.title)}</option>`).join('')}</select>
        <input id="shPath" placeholder="Dossier du projet" value="${esc(proj)}" hidden></div>
      <div class="field"><select id="shUser" style="flex:1">${people.map((p) => `<option value="${p.id}">${esc(p.display)} (${ROLE[p.role]})</option>`).join('')}</select>
        <select id="shLevel"><option value="read">Lecture</option><option value="edit">Modification</option><option value="none">Retirer le partage</option></select>
        <button class="btn primary" id="shGo">Partager</button></div>
      <p class="sub">Modifier ou exécuter un projet du Studio demande en plus l'accès à la machine hôte (réglé par l'administrateur).</p>` : '<p class="sub">Personne d\'autre n\'a de compte pour l\'instant.</p>'}`;
    if ($('#shKind')) $('#shKind').onchange = (e) => { const p = e.target.value === 'project'; $('#shConv').hidden = p; $('#shPath').hidden = !p; };
    if ($('#shGo')) $('#shGo').onclick = async () => {
      const kind = $('#shKind').value;
      try {
        await api('/api/auth/share', { json: { kind, id: $('#shConv').value, path: $('#shPath').value, user: $('#shUser').value, level: $('#shLevel').value } });
        toast($('#shLevel').value === 'none' ? 'Partage retiré.' : 'Partagé.'); renderShare();
      } catch (e) { toast(e.message, { error: true }); }
    };
    box.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.dataset.openc) { $('#settings').hidden = true; openConv(t.dataset.openc); }
      if (t.dataset.openp) { $('#settings').hidden = true; setMode('studio'); setTimeout(() => window.Studio?.openPath?.(t.dataset.openp), 100); }
    };
  }

  // ── Réglages → Utilisateurs (administrateurs) ──
  async function renderUsers(B) {
    const [d, net, audit] = await Promise.all([api('/api/auth/admin/users'), api('/api/auth/admin/network'), api('/api/auth/admin/audit?n=40')]);
    const p = d.policy, meId = me().id;
    B.innerHTML = `<h3>Utilisateurs</h3><p class="sub">Chacun a ses conversations, sa mémoire et ses projets. Le modèle local est partagé : une réponse à la fois.</p>
      ${d.users.map((u) => `<div class="row"><div class="grow"><b>${esc(u.display)}</b> <span class="tag-s">${esc(u.name)}</span>${u.disabled ? '<span class="tag-s">désactivé</span>' : ''}${u.twofa || u.passkeys.length ? '<span class="tag-s acc">2FA</span>' : ''}
          <small>Dernière connexion : ${when(u.lastLogin)} · ${u.passkeys.length} clé(s) d'accès</small></div>
        <select data-role="${u.id}" ${u.id === meId ? 'disabled' : ''}>${Object.entries(ROLE).map(([k, v]) => `<option value="${k}" ${k === u.role ? 'selected' : ''}>${v}</option>`).join('')}</select>
        ${u.id === meId ? '' : `<button class="btn" data-reset="${u.id}">Lien de réinitialisation</button>${u.twofa ? `<button class="btn" data-2fa="${u.id}">Retirer la 2FA</button>` : ''}
          <button class="btn" data-sessions="${u.id}">Déconnecter</button><button class="btn ${u.disabled ? '' : 'danger'}" data-dis="${u.id}" data-v="${u.disabled ? 0 : 1}">${u.disabled ? 'Réactiver' : 'Désactiver'}</button>`}</div>`).join('')}
      <h3 style="margin-top:18px">Inviter</h3>
      <div class="field"><select id="invRole"><option value="membre">Membre</option><option value="invite">Invité</option><option value="admin">Administrateur</option></select>
        <select id="invHours"><option value="24">valable 24 h</option><option value="48" selected>valable 48 h</option><option value="168">valable 7 jours</option></select>
        <button class="btn primary" id="invGo">Créer un lien d'invitation</button></div><div id="invBox"></div>
      ${d.invites.map((i) => `<div class="row"><div class="grow"><b>${i.reset ? 'Réinitialisation' : 'Invitation'} · ${ROLE[i.role]}</b><small>Expire le ${when(i.expires)}</small></div><button class="btn danger" data-inv="${i.id}">Annuler</button></div>`).join('')}

      <h3 style="margin-top:18px">Politique</h3>
      <div class="pol">
        <label>Double authentification obligatoire <select data-pol="require2fa"><option value="none">non</option><option value="admins">administrateurs</option><option value="all">tout le monde</option></select></label>
        <label>Inscription <select data-pol="signup"><option value="invite">sur invitation</option><option value="open">ouverte (rôle invité)</option><option value="closed">fermée</option></select></label>
        <label>Déconnexion après inactivité (heures) <input type="number" min="1" max="720" data-pol="sessionIdleHours"></label>
        <label>Durée maximale d'une session (jours) <input type="number" min="1" max="90" data-pol="sessionMaxDays"></label>
        <label>Validité d'une invitation (heures) <input type="number" min="1" max="720" data-pol="inviteHours"></label>
        <label class="chk"><input type="checkbox" data-pol="memberHostAccess"> Les membres peuvent utiliser le terminal, l'Atelier et le Studio sur cette machine</label>
        <label class="chk"><input type="checkbox" data-pol="autoLogin"> Connexion automatique sur cet ordinateur quand il n'y a qu'un compte (mode solo)</label>
      </div>

      <h3 style="margin-top:18px">Accès réseau</h3>
      <div class="row"><div class="grow"><b>${net.lan ? 'Ouvert au réseau local (HTTPS)' : 'Cet ordinateur uniquement'}</b>
        <small>${net.lan ? `Adresses : ${net.addresses.map((a) => `https://${a}:${net.port}`).join(', ') || '—'} · nom : ${esc(net.hostname)}` : 'Recommandé si tu es seul. Pour travailler à plusieurs, ouvre l\'accès au réseau local : HTTPS et connexion deviennent obligatoires.'}
        ${net.running !== net.host ? ' · <b>redémarre Seydam pour appliquer</b>' : ''}</small></div>
        <button class="btn" id="netToggle">${net.lan ? 'Limiter à cet ordinateur' : 'Ouvrir au réseau local'}</button></div>
      <p class="sub">Les clés d'accès ont besoin d'un nom (ex. https://${esc(net.hostname)}.local:${net.port}) : elles ne fonctionnent pas avec une adresse IP.</p>

      <h3 style="margin-top:18px">Journal de sécurité</h3>
      <div class="audit">${audit.map((e) => `<div><span>${when(e.t)}</span><b>${esc(e.event.replace(/_/g, ' '))}</b><span>${esc(e.userName || '')}</span><span>${esc(e.ip || '')}</span></div>`).join('') || '<p class="sub">Vide.</p>'}</div>`;
    B.querySelectorAll('[data-pol]').forEach((el) => {
      const k = el.dataset.pol;
      if (el.type === 'checkbox') el.checked = !!p[k]; else el.value = p[k];
      el.onchange = async () => { try { await api('/api/auth/admin/policy', { method: 'PUT', json: { [k]: el.type === 'checkbox' ? el.checked : el.value } }); toast('Politique enregistrée.'); } catch (e) { toast(e.message, { error: true }); renderTab(); } };
    });
    const act = async (fn, msg) => { try { const r = await fn(); if (msg) toast(msg); renderTab(); return r; } catch (e) { toast(e.message, { error: true }); } };
    const link = (r, box) => { $(box || '#invBox').innerHTML = `<p class="auth-warn">Lien à transmettre (usage unique, expire le ${when(r.expires)}) : <code class="secret">${esc(r.link)}</code></p>`; };
    $('#invGo').onclick = async () => { try { link(await api('/api/auth/admin/invites', { json: { role: $('#invRole').value, hours: +$('#invHours').value } })); } catch (e) { toast(e.message, { error: true }); } };
    $('#netToggle').onclick = () => {
      if (!net.lan && !confirm('Ouvrir Seydam au réseau local ? Les autres appareils pourront s\'y connecter avec un compte (HTTPS, certificat auto-signé). Il faudra redémarrer Seydam.')) return;
      act(() => api('/api/auth/admin/network', { method: 'PUT', json: { lan: !net.lan } }), 'Enregistré : redémarre Seydam pour appliquer.');
    };
    B.onchange = (e) => { const s = e.target.closest('[data-role]'); if (s) act(() => api('/api/auth/admin/users/' + s.dataset.role, { method: 'PATCH', json: { role: s.value } }), 'Rôle modifié.'); };
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.dataset.reset) { try { link(await api(`/api/auth/admin/users/${t.dataset.reset}/reset`, { json: {} })); } catch (x) { toast(x.message, { error: true }); } }
      if (t.dataset['2fa'] && confirm('Retirer la double authentification de ce compte ?')) act(() => api(`/api/auth/admin/users/${t.dataset['2fa']}/2fa-reset`, { json: {} }), 'Double authentification retirée.');
      if (t.dataset.sessions) act(() => api(`/api/auth/admin/users/${t.dataset.sessions}/sessions`, { method: 'DELETE' }), 'Sessions fermées.');
      if (t.dataset.dis) act(() => api('/api/auth/admin/users/' + t.dataset.dis, { method: 'PATCH', json: { disabled: t.dataset.v === '1' } }));
      if (t.dataset.inv) act(() => api('/api/auth/admin/invites/' + t.dataset.inv, { method: 'DELETE' }));
    };
  }

  const _render = renderTab;
  renderTab = async function () {
    if (currentTab === 'account') return renderAccount($('#tabBody'));
    if (currentTab === 'users') return renderUsers($('#tabBody'));
    return _render();
  };
  // premier affichage : onglets et carte dès que le statut est connu
  refreshStatus();
})();
