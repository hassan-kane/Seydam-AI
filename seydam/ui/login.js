// Page de connexion : mot de passe, clé d'accès (WebAuthn), compte d'annuaire (LDAP), connexion unique (OIDC),
// code de double authentification, premier compte, invitation.
// Langue : celle choisie dans ce navigateur, sinon celle du navigateur (i18n.js) ; erreurs du serveur traduites par leur code.
(function () {
  const $ = (s) => document.querySelector(s);
  const forms = ['#fLogin', '#fOubli', '#fOubliCode', '#f2fa', '#fSetup', '#fTel'];
  let ticket = null, jeton = null, pending = null, invite = null, state = null;
  const show = (id) => { forms.forEach((f) => ($(f).hidden = f !== id)); err(''); const a = $(id).querySelector('input:not([hidden])'); if (a) setTimeout(() => a.focus(), 30); };
  const err = (m) => { $('#err').textContent = m || ''; $('#err').hidden = !m; };
  const next = () => { const n = new URLSearchParams(location.search).get('next'); location.replace(n && n.startsWith('/') && !n.startsWith('//') ? n : '/'); };
  async function post(url, body) {
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) {
      const e = new Error((d.code && I18N.err(d.msgCode || d.code, d.vars, d.detail)) || d.detail || tr('Erreur {status}', { status: r.status }));
      e.restart = d.code === 'auth.pending_expired' || d.code === 'auth.pending_too_many';  // connexion à reprendre depuis le début
      throw e;
    }
    return d;
  }
  // erreurs de la connexion unique (code renvoyé par /api/auth/oidc/callback dans l'ancre #sso_error=…)
  const SSO_ERR = {
    state: nt('Connexion expirée ou commencée dans un autre navigateur : recommence.'), denied: nt("L'annuaire a refusé la connexion."),
    no_account: nt("Aucun compte Seydam n'est associé à cette identité : demande à un administrateur de t'inviter."),
    disabled_account: nt('Ce compte est désactivé.'), domain: nt("Ce domaine n'est pas autorisé à se connecter."),
    expired: nt("Jeton de l'annuaire expiré : vérifie l'horloge de cet ordinateur."), clock: nt("Jeton de l'annuaire émis dans le futur : vérifie l'horloge de cet ordinateur."),
    sans_admin: nt("Le compte administrateur de Seydam n'existe pas encore : il doit être créé d'abord, sur l'ordinateur qui fait tourner Seydam."),
    chiffre: nt("L'annuaire chiffre ses réponses : un administrateur doit désactiver le chiffrement des assertions pour Seydam."),
    identifiant: nt("L'annuaire n'envoie pas d'identifiant fixe : un administrateur doit choisir un attribut dans les réglages."),
    disabled: nt("La connexion unique n'est pas activée."), busy: nt('Trop de connexions en cours : réessaie dans quelques minutes.'),
  };
  const ssoError = (c) => (SSO_ERR[c] ? tr(SSO_ERR[c]) : tr("Connexion par l'annuaire impossible ({code}). Un administrateur trouvera le détail dans le journal d'audit.", { code: c }));
  const busy = (form, on) => form.querySelectorAll('button').forEach((b) => (b.disabled = on));

  // force du mot de passe : longueur et variété, sans règles arbitraires
  $('#sPw').addEventListener('input', (e) => {
    const v = e.target.value, kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^\w]/, /\s/].filter((r) => r.test(v)).length;
    const score = Math.min(100, v.length * 4 + kinds * 8 + new Set(v).size * 2);
    $('#pwBar').style.width = (v.length < 12 ? Math.min(score, 35) : score) + '%';
    $('#pwBar').className = v.length < 12 ? 'weak' : score < 70 ? 'mid' : 'good';
  });

  $('#fLogin').addEventListener('submit', async (e) => {
    e.preventDefault(); busy(e.target, true);
    try {
      const annuaire = !$('#lViaL').hidden && $('#lVia').value === 'annuaire';   // le mot de passe ne va que là où la personne l'a choisi
      const d = await post(annuaire ? '/api/auth/ldap/login' : '/api/auth/login', { name: $('#lName').value.trim(), password: $('#lPw').value });
      if (d.pending) { pending = d.pending; $('#code').value = ''; show('#f2fa'); } else next();
    } catch (x) { err(x.message); $('#lPw').select(); } finally { busy(e.target, false); }
  });
  $('#f2fa').addEventListener('submit', async (e) => {
    e.preventDefault(); busy(e.target, true);
    try { await post('/api/auth/login/2fa', { pending, code: $('#code').value }); next(); }
    catch (x) { err(x.message); if (x.restart || /recommence|expir/i.test(x.message)) setTimeout(() => show('#fLogin'), 1500); $('#code').select(); }
    finally { busy(e.target, false); }
  });
  $('#back2fa').onclick = (e) => { e.preventDefault(); pending = null; show('#fLogin'); };

  $('#bPasskey').onclick = async () => {
    err(''); $('#bPasskey').disabled = true;
    try { await window.SeydamPasskey.login(); next(); } catch (x) { err(x.message); } finally { $('#bPasskey').disabled = false; }
  };

  // mot de passe oublié : code affiché sur l'ordinateur, recopié ici, puis nouveau mot de passe (voir recuperation.py)
  const retour = () => { ticket = null; history.replaceState(null, '', '/login'); location.reload(); };
  document.querySelectorAll('[data-retour]').forEach((a) => (a.onclick = (e) => { e.preventDefault(); retour(); }));
  async function demander(form) {
    err(''); busy(form, true);
    try { ticket = (await post('/api/auth/oubli', { lang: I18N.lang })).ticket; $('#oCode').value = ''; show('#fOubliCode'); }
    catch (x) { err(x.message); } finally { busy(form, false); }
  }
  $('#fOubli').addEventListener('submit', (e) => { e.preventDefault(); if (state.oubliIci) demander(e.target); });
  $('#oEncore').onclick = (e) => { e.preventDefault(); demander($('#fOubliCode')); };
  $('#fOubliCode').addEventListener('submit', async (e) => {
    e.preventDefault(); busy(e.target, true);
    try {
      const { comptes } = await post('/api/auth/oubli/code', { ticket, code: $('#oCode').value });
      $('#sTitle').textContent = tr('Nouveau mot de passe');
      $('#sSub').textContent = comptes.length === 1 ? tr('Ton identifiant est « {name} ». Choisis un nouveau mot de passe.', { name: comptes[0].name }) : tr('Choisis ton compte, puis un nouveau mot de passe.');
      $('#sCompte').innerHTML = '';
      for (const c of comptes) $('#sCompte').add(new Option(c.display === c.name ? c.name : `${c.display} (${c.name})`, c.id));
      $('#sCompteL').hidden = comptes.length === 1;
      $('#sNameL').hidden = $('#sDispL').hidden = true; $('#sName').required = false; $('#sName').value = comptes[0].name;
      $('#sCompte').onchange = () => { $('#sName').value = comptes[$('#sCompte').selectedIndex].name; };   // pour le gestionnaire de mots de passe
      $('#sBtn').textContent = tr('Enregistrer et me connecter'); $('#sBack').hidden = true;
      show('#fSetup'); if (comptes.length === 1) setTimeout(() => $('#sPw').focus(), 60);
    } catch (x) { err(x.message); $('#oCode').select(); } finally { busy(e.target, false); }
  });

  $('#fSetup').addEventListener('submit', async (e) => {
    e.preventDefault();
    if ($('#sPw').value !== $('#sPw2').value) return err(tr('Les deux mots de passe ne sont pas identiques.'));
    busy(e.target, true);
    try {
      if (ticket) {
        const d = await post('/api/auth/oubli/mot-de-passe', { ticket, compte: $('#sCompte').value, password: $('#sPw').value });
        ticket = null; history.replaceState(null, '', '/login');
        if (d.pending) { pending = d.pending; $('#code').value = ''; show('#f2fa'); } else next();
        return;
      }
      const body = { name: $('#sName').value.trim().toLowerCase(), display: $('#sDisp').value.trim(), password: $('#sPw').value };
      if (state.needsSetup) await post('/api/auth/setup', body);
      else await post('/api/auth/register', { ...body, invite });
      history.replaceState(null, '', '/login'); next();
    } catch (x) { err(x.message); } finally { busy(e.target, false); }
  });
  $('#sBack').querySelector('a').onclick = (e) => { e.preventDefault(); history.replaceState(null, '', '/login'); show('#fLogin'); };

  $('#fTel').addEventListener('submit', async (e) => {
    e.preventDefault(); busy(e.target, true);
    try { await post('/api/auth/telephone/connexion', { jeton }); next(); }
    catch (x) { show('#fLogin'); err(x.message); } finally { busy(e.target, false); }
  });
  $('#telNon').onclick = (e) => { e.preventDefault(); jeton = null; show('#fLogin'); };

  async function init() {
    state = await fetch('/api/auth/state').then((r) => r.json());
    // des conversations peuvent partir vers des serveurs de modèles distants : mention générique (aucun nom ni adresse ici)
    // mention honnête : avec l'annuaire, le mot de passe est saisi chez lui ; avec des modèles distants, les conversations sortent
    const sso = state.sso?.enabled || state.sso?.saml?.enabled || state.sso?.ldap, out = state.dataLocal === false;
    if (sso && out) $('#loginNote').textContent = tr("Connexion par l'annuaire de l'entreprise · les conversations peuvent être envoyées à des serveurs de modèles distants");
    else if (sso) $('#loginNote').textContent = tr("Connexion par l'annuaire de l'entreprise · tes conversations restent sur ce serveur");
    else if (out) $('#loginNote').textContent = tr('Tes identifiants restent sur cette machine · les conversations peuvent être envoyées à des serveurs de modèles distants');
    if (state.user && !state.user.implicit && !state.needsSetup && !location.hash) return next();
    const pk = window.SeydamPasskey.supported();
    if (!pk || state.ipHost) {
      $('#bPasskey').disabled = true;
      $('#pkHint').hidden = false;
      $('#pkHint').innerHTML = state.ipHost ? tr("Les clés d'accès ont besoin d'un nom d'hôte : {link}.", { link: `<a href="${state.nomUrl || state.localUrl}/login">${tr('ouvre {url}', { url: state.nomUrl || state.localUrl })}</a>` })
        : tr("Les clés d'accès demandent une connexion sécurisée (localhost ou HTTPS).");
    }
    // compte d'annuaire (LDAP) : même formulaire, la personne dit de quel compte il s'agit (dernier choix retenu)
    $('#lViaL').hidden = !state.sso?.ldap;
    try { if (localStorage.getItem('seydam.compte') === 'seydam') $('#lVia').value = 'seydam'; } catch { /* stockage refusé */ }
    $('#lVia').onchange = () => { try { localStorage.setItem('seydam.compte', $('#lVia').value); } catch { /* stockage refusé */ } err(''); };
    // connexion unique par l'annuaire de l'entreprise (texte du bouton réglé par l'administrateur, sinon traduit)
    for (const [id, s, voie] of [['#bSso', state.sso, 'oidc'], ['#bSaml', state.sso?.saml, 'saml']]) {
      if (!s?.enabled) continue;
      const n = new URLSearchParams(location.search).get('next');
      $(id).hidden = false;
      $(id).href = `/api/auth/${voie}/start` + (n && n.startsWith('/') && !n.startsWith('//') ? '?next=' + encodeURIComponent(n) : '');
      $(id).textContent = s.label || tr("Se connecter avec l'annuaire de l'entreprise");
      // obligatoire : le formulaire local ne reste qu'en secours (propriétaires)
      if (s.enforce) $(id).parentElement.insertBefore($(id), $('#fLogin h1').nextElementSibling.nextElementSibling);
    }
    const tel = location.hash.match(/tel=([\w-]+)/);
    const se = location.hash.match(/sso_error=([\w-]+)/);
    const m = location.hash.match(/invite=([\w-]+)/);
    if (state.needsSetup) {
      show('#fSetup');
    } else if (tel) {
      jeton = tel[1]; history.replaceState(null, '', '/login');   // le jeton ne reste pas dans l'historique
      try { const i = await post('/api/auth/telephone/info', { jeton }); $('#telSub').textContent = tr('Cet appareil aura accès au compte « {name} ».', { name: i.nom }); show('#fTel'); }
      catch (x) { show('#fLogin'); err(x.message); }
    } else if (m) {
      invite = m[1];
      const r = await fetch('/api/auth/invite/' + invite);
      if (!r.ok) { show('#fLogin'); return err(I18N.err('auth.invite_invalid', null, "Lien d'invitation invalide ou expiré.")); }
      const i = await r.json();
      const ROLE = { proprietaire: nt('propriétaire'), administrateur: nt('administrateur'), membre: nt('membre'), lecteur: nt('lecteur') };
      $('#sTitle').textContent = i.reset ? tr('Nouveau mot de passe') : tr('Rejoindre Seydam AI');
      $('#sSub').textContent = i.reset ? tr('Choisis un nouveau mot de passe pour « {name} ».', { name: i.name }) : tr('Tu es invité en tant que {role}.', { role: ROLE[i.role] ? tr(ROLE[i.role]) : i.roleLabel.toLowerCase() });
      if (i.reset) { $('#sNameL').hidden = true; $('#sDispL').hidden = true; $('#sName').required = false; $('#sName').value = i.name; }
      $('#sBtn').textContent = i.reset ? tr('Enregistrer') : tr('Créer mon compte');
      $('#sBack').hidden = false;
      show('#fSetup');
    } else if (location.hash === '#oubli') {
      $('#oIci').hidden = !state.oubliIci; $('#oLoin').hidden = !!state.oubliIci; show('#fOubli');
    } else if (location.hash === '#signup' && state.signup === 'open') {
      $('#sTitle').textContent = tr('Créer un compte'); $('#sSub').textContent = tr("Ton compte démarre en lecteur ; un administrateur pourra l'élargir.");
      $('#sBtn').textContent = tr('Créer mon compte'); $('#sBack').hidden = false; show('#fSetup');
    } else {
      $('#signupLink').hidden = state.signup !== 'open';
      show('#fLogin');
      if (se) { err(ssoError(se[1])); history.replaceState(null, '', location.pathname + location.search); }
      // proposition automatique des clés d'accès enregistrées (remplissage conditionnel du navigateur)
    }
  }
  window.addEventListener('hashchange', init);
  I18N.ready.then(init).catch((x) => { show('#fLogin'); err(tr('Serveur injoignable : {error}', { error: x.message })); });
})();
