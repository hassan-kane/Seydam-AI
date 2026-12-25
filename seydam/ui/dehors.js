/* Seydam AI — Réglages → Accès hors de chez moi. On part de la situation de la personne : ce que son réseau permet (vérifié quand elle
   le demande), une façon conseillée, puis un code à scanner. `e` : tunnel de Seydam ; `v` : raccourci Freebox, lu seulement s'il sert. */
(function () {
  'use strict';
  let e = null, v = null, reseau = null, code = null, lieu = 'maison', choix = false, ouverte = '', minuteur = 0;
  const FB = '/api/dehors/freebox';
  const actif = () => currentTab === 'dehors' && !$('#settings').hidden;
  const bouton = (id, texte, plus = '') => `<button type="button" class="btn ${plus}" data-dh="${id}">${texte}</button>`;
  const adr = (a) => `<code>${esc(a || '')}</code>`;
  const puce = (ok, texte) => `<li class="${ok ? 'oui' : 'non'}"><span data-icon="${ok ? 'check' : 'info'}"></span><span>${texte}</span></li>`;
  const fermeReseau = () => `<p class="auth-warn">${tr("Seydam n'est ouvert que sur cet ordinateur. Active l'accès depuis le réseau (Réglages → Organisation), puis redémarre Seydam.")}</p>`;

  // ── Code à scanner ──
  function carteCode() {
    return `<div class="dh-code" role="status"><div class="dh-qr">${code.svg}</div><div><b>${tr("Sur le téléphone, pendant qu'il est encore chez toi")}</b>
      <ol class="dh-etapes"><li>${tr("Installe l'application WireGuard, gratuite.")}</li><li>${tr('Ajoute un tunnel en scannant ce code, puis active-le.')}</li>
        <li>${tr('Coupe le Wi-Fi et ouvre {adresse}.', { adresse: adr(code.adresse || v?.adresse || e.ici) })}</li></ol>
      <p class="sub">${tr("Ce code est une clé de ta maison : ne le montre à personne et n'en garde pas de photo.")}</p>
      ${code.svgAdresse ? `<details><summary>${tr("Scanner l'adresse au lieu de la taper")}</summary><div class="dh-qr petit">${code.svgAdresse}</div></details>` : ''}
      <div class="ap-actions">${bouton('telecharger', tr('Télécharger le réglage'), 'sm')}${bouton('cacher', tr('Cacher le code'), 'sm')}</div></div></div>`;
  }
  const ajout = (id) => `<form id="${id}"><div class="field"><input name="nom" maxlength="${id === 'fbAjout' ? 20 : 40}" autocomplete="off" required aria-label="${tr("Nom de l'appareil")}" placeholder="${tr('Exemple : mon téléphone')}"><button class="btn primary">${tr('Ajouter un appareil')}</button></div></form>`;

  // ── Tunnel de Seydam, une fois une façon choisie ──
  function appareil(a) {
    const vu = a.vu ? tr('Vu le {date}', { date: I18N.date(a.vu, { dateStyle: 'medium', timeStyle: 'short' }) }) : tr('Jamais connecté');
    return `<div class="row" data-appareil="${esc(a.id)}"><span data-icon="phone"></span><div class="grow"><b>${esc(a.nom)}</b>${a.connecte ? `<span class="tag-s acc">${tr('Connecté')}</span>` : ''}
      <small>${a.perime ? tr("L'adresse a changé : donne-lui un nouveau code.") : vu}</small></div>
      ${e.actif ? bouton('refaire', tr('Nouveau code'), 'sm') : ''}${bouton('retirer', tr('Retirer'), 'sm')}</div>`;
  }
  function gestion() {
    const r = e.relais;
    const dit = !e.actif ? tr("Le tunnel est fermé : personne n'entre depuis Internet.")
      : r ? tr('Seydam passe par ton serveur, {serveur}. Ouvre {adresse} sur les appareils qui y sont reliés.', { serveur: adr(r.serveur), adresse: adr(e.lien) })
        : e.appareils.length ? tr('Le tunnel est ouvert. Seuls les appareils de cette liste, avec leur clé, peuvent entrer.') : tr("Tout est prêt. Le tunnel s'ouvrira avec le premier appareil.");
    return `<label class="switch-row"><span class="switch"><input type="checkbox" id="dhActif" ${e.actif ? 'checked' : ''}><i></i></span> ${tr('Autoriser les connexions depuis Internet')}</label>
      <p class="sub">${dit}</p>
      ${e.actif && r && !r.connecte ? `<p class="auth-warn">${tr("Le serveur n'a pas encore répondu. Vérifie qu'il est allumé et qu'il connaît la clé de Seydam.")}</p>` : ''}
      ${e.actif && !e.tourne && (r || e.appareils.length) ? `<p class="auth-warn">${tr("Le tunnel s'est arrêté. Seydam va le relancer.")}</p>` : ''}
      ${r ? '' : e.appareils.map(appareil).join('')}${code ? carteCode() : ''}${e.actif && !r ? ajout('dhAjout') : ''}
      ${e.actif && !r && e.appareils.length ? `<details class="dh-aide"><summary>${tr("Le téléphone n'y arrive pas ?")}</summary><ul class="dh-etapes">
        <li>${tr('Essaie en 4G ou 5G : beaucoup de box ne répondent pas à leur propre Wi-Fi.')}</li>
        <li>${tr("Regarde si le pare-feu de l'ordinateur laisse entrer « wireproxy ».")}</li>
        ${e.voie === 'auto' ? '' : `<li>${tr('Vérifie dans la box que le port UDP {port} mène à cet ordinateur.', { port: e.externe })}</li>`}</ul></details>` : ''}
      <div class="ap-actions">${bouton('changer', tr('Changer de façon'), 'sm')}${bouton('oublier', tr('Tout effacer'), 'sm')}</div>`;
  }

  // ── Ce que le réseau permet ──
  function constat() {
    const r = reseau;
    return `<ul class="dh-constat" role="status">
      ${r.box ? puce(r.ouvre, r.ouvre ? tr("Ta box peut ouvrir l'accès elle-même.") : tr("Ta box n'ouvre pas l'accès elle-même : tu le feras dans ses réglages.")) : puce(r.libre, r.libre ? tr('Cet ordinateur est directement sur Internet.') : tr("Seydam n'a pas trouvé de box."))}
      ${r.libre === null ? (r.box ? puce(false, tr('Seydam ne connaît pas ton adresse Internet : ta box te la montre.')) : '') : puce(r.libre, r.libre ? tr('Ton adresse Internet est à toi : {ip}.', { ip: adr(r.externe) }) : tr('Ton adresse Internet est partagée avec d\'autres foyers : rien ne peut entrer par là.'))}
      ${r.ipv6 ? puce(true, tr('Cet ordinateur a une adresse IPv6.')) : ''}</ul>`;
  }
  const verifier = () => `<p class="sub">${tr("Seydam pose la question à ta box, et à elle seule. Rien n'est changé.")}</p>${bouton('verifier', tr('Vérifier mon réseau'), 'primary')}`;
  const avant = (entre = true) => `<p class="fine">${e.installe ? '' : `${tr("Seydam télécharge d'abord un composant libre de 4 Mo et vérifie son empreinte.")} `}${e.windows && entre ? tr("Windows peut demander d'autoriser « wireproxy » : accepte, sinon rien n'entrera.") : ''}</p>`;
  function parSeydam() {
    const r = reseau;
    if (!e.possible) return `<p class="auth-warn">${tr("Le tunnel de Seydam n'existe pas encore pour ce type d'ordinateur.")}</p>`;
    if (!r) return verifier();
    if (r.voie === 'auto') return `<p class="sub">${tr("La box ouvrira un seul port, pour ce tunnel, et le refermera quand tu l'arrêteras.")}</p>${avant()}${bouton('auto', tr("Préparer l'accès"), 'primary')}`;
    if (r.voie === 'relais') return `<p class="sub">${tr("Rien ne peut entrer sur ce réseau. Passe plutôt par un serveur à toi, ou par le VPN de ta box si elle en a un.")}</p>`;
    const six = r.voie === 'ipv6';
    return `<form id="dhMain" data-voie="${six ? 'ipv6' : 'main'}"><ol class="dh-etapes">
        ${r.box || six ? `<li>${six ? tr("Dans les réglages de ta box, autorise en IPv6 ce port UDP vers {ip}.", { ip: adr(r.ipv6) }) : tr('Dans les réglages de ta box, redirige ce port UDP vers {ip}, avec le même numéro des deux côtés.', { ip: adr(r.ici) })}</li>` : ''}
        ${six ? `<li>${tr("Vérifie que ton téléphone a aussi une adresse IPv6 en 4G ou 5G.")}</li>` : `<li>${tr("Recopie l'adresse Internet de ta box. Si elle commence par 10., 100. ou 192.168., elle est sans doute partagée : choisis une autre façon.")}</li>`}
        ${r.box && !six ? `<li>${tr('Demande à ta box de toujours donner la même adresse à cet ordinateur.')}</li>` : ''}</ol>
      <div class="field"><label>${tr('Port UDP')}<input name="port" inputmode="numeric" pattern="[0-9]{4,5}" required value="51820"></label>
        ${six ? '' : `<label class="large">${tr('Adresse Internet ou nom')}<input name="adresse" required autocomplete="off" spellcheck="false" placeholder="maison.exemple.fr" value="${esc(r.externe || '')}"></label>`}</div>
      ${avant()}<button class="btn primary">${tr("Préparer l'accès")}</button></form>`;
  }

  // ── VPN de la box : Freebox (automatique) ou une autre (réglage à coller) ──
  const coller = (id, action) => `<form id="${id}"><textarea name="texte" rows="5" required spellcheck="false" autocomplete="off" aria-label="${tr('Réglage WireGuard')}" placeholder="[Interface]&#10;PrivateKey = …&#10;&#10;[Peer]&#10;PublicKey = …"></textarea>
    <div class="ap-actions"><button class="btn primary">${action}</button>${bouton('fichier', tr('Choisir un fichier'))}<input type="file" accept=".conf,.txt,text/plain" hidden></div></form>`;
  function parBox() {
    return `<details class="dh-box" data-voie="freebox" ${ouverte === 'freebox' ? 'open' : ''}><summary><b>Freebox</b><small>${tr('Seydam fait les réglages avec toi.')}</small></summary><div>${freebox()}</div></details>
      <details class="dh-box" data-voie="autre" ${ouverte === 'autre' ? 'open' : ''}><summary><b>${tr('Une autre box')}</b><small>${tr('Tu crées un accès dans la box, Seydam le prépare pour le téléphone.')}</small></summary><div>
        ${e.reseau ? `<ol class="dh-etapes"><li>${tr('Dans les réglages de ta box, cherche « VPN », puis « WireGuard ».')}</li><li>${tr('Ajoute un appareil et télécharge son réglage.')}</li><li>${tr("Donne-le ici : Seydam le limite à cet ordinateur et ne le garde pas.")}</li></ol>
        ${coller('dhImport', tr('Créer le code'))}${code && !code.login ? carteCode() : ''}<p class="fine">${tr("Ta box propose un autre type de VPN ? Connecte le téléphone à ce VPN, puis ouvre {adresse}.", { adresse: adr(e.ici) })}</p>` : fermeReseau()}</div></details>`;
  }
  function relierFb() {
    if (v.demande === 'attente') return `<div class="dh-attente" role="status"><span class="spin"></span><div><b>${tr("Accepte Seydam sur l'écran de la Freebox")}</b><p class="sub">${tr("Le nom « Seydam AI » s'affiche sur le boîtier : choisis Oui. Tu as environ une minute.")}</p></div></div>`;
    const note = v.demande === 'refus' ? tr('La demande a été refusée sur la Freebox.') : v.demande === 'delai' ? tr("Personne n'a répondu sur la Freebox à temps.") : '';
    return `${note ? `<p class="auth-warn">${note}</p>` : ''}<ol class="dh-etapes"><li>${tr("Tu acceptes Seydam sur l'écran de la Freebox.")}</li><li>${tr('Tu lui donnes le droit de régler le VPN.')}</li><li>${tr('Tu scannes un code avec le téléphone.')}</li></ol>
      ${v.box.recente ? bouton('fb-relier', tr('Relier ma Freebox'), 'primary') : `<p class="auth-warn">${tr("Cette Freebox n'est pas à jour. Redémarre-la, puis réessaie.")}</p>`}`;
  }
  function droitFb() {
    return `<p class="sub">${tr("La Freebox est reliée. Il reste à donner à Seydam le droit de modifier ses réglages : la Freebox ne le permet qu'à toi.")}</p>
      <ol class="dh-etapes"><li>${tr('Ouvre {lien} et connecte-toi.', { lien: '<a href="http://mafreebox.freebox.fr" target="_blank" rel="noopener noreferrer">mafreebox.freebox.fr</a>' })}</li>
        <li>${tr('Va dans Paramètres de la Freebox → Gestion des accès → Applications.')}</li>
        <li>${tr('Ouvre Seydam AI et coche « Modification des réglages de la Freebox ».')}</li></ol>
      <p class="fine">${tr("Ce droit couvre tous les réglages de la Freebox. Seydam ne se sert que du VPN et, si tu le demandes, de l'adresse fixe de cet ordinateur. Tu peux le retirer au même endroit une fois tes appareils ajoutés.")}</p>
      ${bouton('fb-lire', tr("C'est fait"), 'primary')}`;
  }
  function gestionFb() {
    return `<label class="switch-row"><span class="switch"><input type="checkbox" id="fbActif" ${v.actif ? 'checked' : ''} ${v.droit ? '' : 'disabled'}><i></i></span> ${tr('Autoriser les connexions depuis Internet')}</label>
      <p class="fine">${v.actif ? (v.autres ? tr('Le VPN de la Freebox est allumé.') : tr('Le VPN de la Freebox est allumé. Seuls les appareils de cette liste, avec leur clé, peuvent entrer.')) : tr("Le VPN de la Freebox est éteint : personne n'entre depuis Internet.")}${v.actif && v.autres ? ` ${tr("D'autres appareils, ajoutés sans Seydam, y ont aussi accès : ils se gèrent dans Freebox OS.")}` : ''}</p>
      ${v.droit ? '' : `<p class="auth-warn">${tr("Seydam peut lire l'état du VPN, mais plus le modifier. Pour changer quelque chose, rends-lui le droit dans Freebox OS.")}</p>`}
      ${v.fixe === false ? `<div class="row"><span data-icon="monitor"></span><div class="grow"><b>${tr("L'adresse de cet ordinateur peut changer")}</b><small>${tr("Le téléphone ne le trouverait plus. La Freebox peut lui garder toujours la même.")}</small></div>${v.droit ? bouton('fb-fixer', tr('Garder cette adresse'), 'sm') : ''}</div>` : ''}
      ${v.acces.map((a) => `<div class="row" data-acces="${esc(a.login)}"><span data-icon="phone"></span><div class="grow"><b>${esc(a.nom)}</b>${a.connecte ? `<span class="tag-s acc">${tr('Connecté')}</span>` : ''}
        ${a.connecte && a.depuis ? `<small>${tr('Depuis le {date}', { date: I18N.date(a.depuis, { dateStyle: 'medium', timeStyle: 'short' }) })}</small>` : ''}</div>
        ${v.droit ? bouton('fb-montrer', tr('Afficher le code'), 'sm') + bouton('fb-retirer', tr('Retirer'), 'sm') : ''}</div>`).join('')}
      ${code?.login ? carteCode() : ''}${v.droit ? ajout('fbAjout') : ''}`;
  }
  function freebox() {
    if (!v) return bouton('fb-lire', tr('Chercher ma Freebox'), 'primary');
    const corps = !v.reseau ? fermeReseau()
      : !v.box ? `<p class="auth-warn">${tr('Seydam ne trouve pas de Freebox sur ce réseau.')}</p>${bouton('fb-lire', tr('Chercher de nouveau'))}`
        : v.erreur ? `<p class="auth-warn">${esc((v.erreur.msgCode && I18N.err(v.erreur.msgCode, null, v.erreur.message)) || v.erreur.message)}</p>${['invalid_token', 'autre_box', 'non_liee'].includes(v.erreur.code) ? relierFb() : bouton('fb-lire', tr('Réessayer'))}`
          : !v.liee || v.demande === 'attente' ? relierFb() : !v.droit && !v.acces.length ? droitFb() : gestionFb();
    return `${v.box ? `<p class="fine">${tr('Box trouvée : {nom}', { nom: esc(v.box.nom) })}</p>` : ''}${corps}
      ${v.box && v.liee && v.demande !== 'attente' ? `<p class="fine">${bouton('fb-oublier', tr('Oublier la Freebox'), 'sm')}</p>` : ''}`;
  }

  // ── Serveur à soi, organisation ──
  const parServeur = () => (e.possible ? `<p class="sub">${tr("Seydam se connecte lui-même à un serveur WireGuard que tu héberges. Rien n'est ouvert ici : cela marche aussi derrière une adresse partagée.")}</p>
    <ol class="dh-etapes"><li>${tr('Sur le serveur, crée un accès pour Seydam et un pour le téléphone.')}</li><li>${tr("Donne ici celui de Seydam. Sa clé reste sur cet ordinateur.")}</li></ol>${avant(false)}${coller('dhRelais', tr('Relier Seydam'))}` : `<p class="auth-warn">${tr("Le tunnel de Seydam n'existe pas encore pour ce type d'ordinateur.")}</p>`);
  const parOrga = () => (e.reseau ? `<ol class="dh-etapes"><li>${tr("Connecte le téléphone au VPN de l'organisation.")}</li><li>${tr('Ouvre {adresse}.', { adresse: adr(e.ici) })}</li></ol>
    <p class="fine">${tr("L'organisation peut aussi publier Seydam derrière son propre proxy HTTPS : voir docs/fournisseurs-et-serveur.md.")}</p>` : fermeReseau());

  function voies() {
    const V = {
      seydam: ['lock', tr('Par Seydam'), tr("Un tunnel chiffré, sans rien installer sur l'ordinateur."), parSeydam],
      box: ['server', tr('Par le VPN de ta box'), tr('Freebox, ou toute box qui propose WireGuard.'), parBox],
      serveur: ['globe', tr('Par un serveur à toi'), tr('Quand rien ne peut entrer sur ton réseau.'), parServeur],
      orga: ['users', tr('Par le VPN de ton organisation'), tr("Le plus simple : il est déjà réglé."), parOrga],
    };
    const mieux = lieu === 'travail' ? 'orga' : !reseau ? '' : reseau.voie === 'relais' ? 'serveur' : 'seydam';
    const ordre = lieu === 'travail' ? ['orga', 'serveur'] : ['seydam', 'box', 'serveur'].sort((a, b) => (b === mieux) - (a === mieux));
    const montre = ['freebox', 'autre'].includes(ouverte) ? 'box' : ouverte;
    return `<p class="dh-q" id="dhOu">${tr('Où est cet ordinateur ?')}</p><div class="dh-lieu" role="group" aria-labelledby="dhOu">
        ${[['maison', tr('Chez moi')], ['travail', tr("Au travail ou à l'école")]].map(([k, t]) => `<button type="button" class="btn" data-dh="lieu" data-lieu="${k}" aria-pressed="${lieu === k}">${t}</button>`).join('')}</div>
      ${lieu === 'maison' ? (reseau ? constat() : verifier()) : `<p class="sub">${tr("Demande d'abord l'accord de la personne qui gère ce réseau.")}</p>`}
      <div class="dh-voies">${ordre.map((k) => { const [ico, t, s, corps] = V[k]; return `<details class="dh-voie" data-voie="${k}" ${montre === k ? 'open' : ''}><summary><span data-icon="${ico}"></span><span class="grow"><b>${t}</b>${k === mieux ? `<span class="tag-s acc">${tr('Conseillé')}</span>` : ''}<small>${s}</small></span></summary><div class="dh-corps">${corps()}</div></details>`; }).join('')}</div>
      <p class="fine">${tr("N'ouvre pas le port de Seydam sur Internet : tout le monde pourrait essayer d'y entrer.")}</p>
      ${choix ? bouton('garder', tr('Revenir'), 'sm') : ''}`;
  }

  function paint(B) {
    const titre = `<h3>${tr('Accès hors de chez moi')}</h3>`;
    if (!e) { B.innerHTML = `${titre}<p class="fine">${tr('Réservé aux administrateurs.')}</p>`; return; }
    B.innerHTML = `<div class="dh">${titre}
      <p class="sub">${tr("Utilise Seydam partout sur ton téléphone. Seydam n'est pas ouvert sur Internet : pour entrer, il faut la clé que tu donnes au téléphone, puis ton mot de passe.")}</p>
      ${!e.compte ? `<p class="auth-warn">${I18N.err('auth.create_admin_first', null, "Crée d'abord ton compte administrateur (Réglages → Compte).")}</p>` : e.voie && !choix ? gestion() : voies()}</div>`;
    B.querySelectorAll('[data-icon]').forEach((x) => { x.innerHTML = icon(x.dataset.icon); });
    B.querySelectorAll('details[data-voie]').forEach((d) => { d.ontoggle = () => { const k = d.dataset.voie; if (d.open) ouverte = k; else if (ouverte === k) ouverte = ['freebox', 'autre'].includes(k) ? 'box' : ''; }; });
  }

  async function lire(B) { try { e = await api('/api/dehors'); } catch { e = null; } if (actif()) { paint(B); suivre(B); } }
  async function lireFb(B) {
    ouverte = 'freebox';
    try { v = await api(FB); } catch (x) { toast(x.message, { error: true }); }
    if (actif()) { paint(B); suivre(B); }
  }
  function suivre(B) {   // la Freebox n'accorde rien si l'on cesse de lui demander où en est la réponse ; le tunnel dit qui est connecté
    clearTimeout(minuteur);
    if (!actif()) return;
    if (v?.demande === 'attente') minuteur = setTimeout(() => lireFb(B), 2000);
    else if (e?.tourne && !choix && !(e.relais ? e.relais.connecte : e.appareils.every((a) => a.connecte))) minuteur = setTimeout(() => attendre(B), 5000);
  }
  async function attendre(B) {   // un appareil n'est pas encore arrivé : la page le montrera sans qu'on la recharge
    let n = null;
    try { n = await api('/api/dehors'); } catch { return; }
    if (!actif() || !e) return;
    const change = JSON.stringify(n) !== JSON.stringify(e);
    if (change && !choix && ![...B.querySelectorAll('input[name], textarea')].some((x) => x.value && !x.closest('#dhMain'))) { e = n; paint(B); }
    suivre(B);
  }
  async function faire(B, url, o, msg) {
    B.querySelectorAll('button, input, textarea').forEach((b) => { b.disabled = true; });
    let r = null;
    try {
      r = await api(url, o);
      let d = r;
      if (r.svg) { code = r; d = r.etat; }
      if (url.startsWith(FB)) v = d || v; else if (d) e = d;
      if (msg) toast(msg);
    } catch (x) { toast(x.message, { error: true }); }
    if (actif()) { paint(B); suivre(B); }
    return r;
  }
  const versCode = () => $('.dh-code')?.scrollIntoView({ block: 'nearest' });

  async function render(B) {
    code = null; reseau = null; v = null; choix = false; ouverte = ''; clearTimeout(minuteur);
    B.innerHTML = `<h3>${tr('Accès hors de chez moi')}</h3><p class="sub">${tr('Chargement…')}</p>`;
    B.onclick = async (ev) => {
      const t = ev.target.closest('[data-dh]'); if (!t) return;
      const id = t.closest('[data-appareil]')?.dataset.appareil, login = t.closest('[data-acces]')?.dataset.acces, acces = `${FB}/acces/${encodeURIComponent(login || '')}`;
      switch (t.dataset.dh) {
        case 'lieu': lieu = t.dataset.lieu; ouverte = lieu === 'travail' ? 'orga' : ''; paint(B); return B.querySelector(`[data-lieu="${lieu}"]`)?.focus();
        case 'verifier': {
          t.disabled = true; t.textContent = tr('Vérification…');
          try { reseau = await api('/api/dehors/verifier', { json: {} }); ouverte = reseau.voie === 'relais' ? 'serveur' : 'seydam'; } catch (x) { toast(x.message, { error: true }); }
          return actif() && paint(B);
        }
        case 'auto': if (await faire(B, '/api/dehors/tunnel', { json: { voie: 'auto' } })) { choix = false; if (actif()) paint(B); } return;
        case 'changer': choix = true; code = null; return paint(B);
        case 'garder': choix = false; return paint(B);
        case 'cacher': code = null; return paint(B);
        case 'fichier': { const f = t.nextElementSibling; f.onchange = async () => { if (f.files[0]) t.closest('form').texte.value = (await f.files[0].text()).slice(0, 8192); }; return f.click(); }
        case 'refaire':
          if (confirm(tr("Donner un nouveau code à cet appareil ? L'ancien ne marchera plus."))) faire(B, `/api/dehors/appareils/${encodeURIComponent(id)}/code`, { json: {} }).then(versCode);
          return;
        case 'retirer':
          if (!confirm(tr('Retirer cet appareil ? Il ne pourra plus entrer depuis Internet.'))) return;
          code = null; return faire(B, `/api/dehors/appareils/${encodeURIComponent(id)}`, { method: 'DELETE' }, tr('Appareil retiré'));
        case 'oublier':
          if (confirm(tr('Tout effacer ? Le tunnel se ferme et aucun appareil ne pourra plus entrer.'))) { code = null; faire(B, '/api/dehors/tunnel', { method: 'DELETE' }); }
          return;
        case 'telecharger': {
          const a = document.createElement('a'), u = URL.createObjectURL(new Blob([code.texte], { type: 'application/octet-stream' }));
          a.href = u; a.download = `${(code.login || 'seydam').slice(0, 15).replace(/-+$/, '')}.conf`; a.click(); setTimeout(() => URL.revokeObjectURL(u), 5000); return;
        }
        case 'fb-lire': t.disabled = true; return lireFb(B);
        case 'fb-relier': return faire(B, `${FB}/relier`, { json: {} });
        case 'fb-fixer': return faire(B, `${FB}/adresse`, { json: {} }, tr('Adresse gardée'));
        case 'fb-montrer': return faire(B, `${acces}/code`, { json: {} }).then(versCode);
        case 'fb-retirer':
          if (!confirm(tr('Retirer cet appareil ? Il ne pourra plus entrer depuis Internet.'))) return;
          if (code?.login === login) code = null;
          return faire(B, acces, { method: 'DELETE' }, tr('Appareil retiré'));
        case 'fb-oublier':
          if (confirm(tr("Oublier la Freebox ? Les appareils déjà ajoutés gardent leur accès : retire-les d'abord si tu veux le couper."))) { code = null; faire(B, `${FB}/relier`, { method: 'DELETE' }); }
      }
    };
    B.onchange = (ev) => {
      const on = ev.target.checked;
      if (ev.target.id === 'dhActif') { code = null; faire(B, '/api/dehors/tunnel', { method: 'PUT', json: { actif: on } }); }
      if (ev.target.id !== 'fbActif') return;
      if (!on && v.autres && !confirm(tr("D'autres appareils, ajoutés sans Seydam, utilisent aussi ce VPN. Les couper aussi ?"))) { ev.target.checked = true; return; }
      faire(B, FB, { method: 'PUT', json: { actif: on } });
    };
    B.onsubmit = async (ev) => {
      const f = ev.target, id = f.id;
      if (!['dhAjout', 'fbAjout', 'dhMain', 'dhImport', 'dhRelais'].includes(id)) return;
      ev.preventDefault(); code = null;
      if (id === 'dhAjout') faire(B, '/api/dehors/appareils', { json: { nom: f.nom.value } }).then(versCode);
      else if (id === 'fbAjout') faire(B, `${FB}/acces`, { json: { nom: f.nom.value } }).then(versCode);
      else if (id === 'dhImport') faire(B, '/api/dehors/importer', { json: { texte: f.texte.value } }).then(versCode);
      else {
        const garde = [...f.elements].filter((x) => x.name).map((x) => [x.name, x.value]);
        const r = await (id === 'dhMain' ? faire(B, '/api/dehors/tunnel', { json: { voie: f.dataset.voie, ...Object.fromEntries(garde) } }) : faire(B, '/api/dehors/relais', { json: { texte: f.texte.value } }));
        if (!actif()) return;
        if (r) { choix = false; paint(B); } else garde.forEach(([n, x]) => { const c = $(`#${id}`)?.elements[n]; if (c) c.value = x; });   // refusé : la saisie reste
      }
    };
    await lire(B);
    if (e?.freebox && !e.voie && actif()) lireFb(B);   // Freebox déjà reliée par la personne
  }
  window.Dehors = { render };
})();
