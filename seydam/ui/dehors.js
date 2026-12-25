/* Seydam AI — Réglages → Accès hors de chez moi : le VPN de la Freebox relie le téléphone à cet ordinateur. Une étape à la fois. */
(function () {
  'use strict';
  let v = null, code = null, minuteur = 0;
  const actif = () => currentTab === 'dehors' && !$('#settings').hidden;
  const bouton = (id, texte, plus = '') => `<button type="button" class="btn ${plus}" data-dh="${id}">${texte}</button>`;

  function sansBox() {
    return `<p class="auth-warn">${tr("Seydam ne trouve pas de Freebox sur ce réseau. L'aide pas à pas n'existe que pour elle.")}</p>
      <p class="sub">${tr("Avec une autre box ou un réseau d'entreprise, utilise leur propre VPN. Une fois le téléphone connecté au VPN, ouvre {adresse}.", { adresse: `<code>${esc(v.adresse || '')}</code>` })}</p>
      <p class="fine">${tr("N'ouvre pas le port de Seydam sur Internet : tout le monde pourrait essayer d'y entrer.")}</p>${bouton('relire', tr('Chercher de nouveau'))}`;
  }
  function relier() {
    if (v.demande === 'attente') return `<div class="dh-attente" role="status"><span class="spin"></span><div><b>${tr("Accepte Seydam sur l'écran de la Freebox")}</b><p class="sub">${tr("Le nom « Seydam AI » s'affiche sur le boîtier : choisis Oui. Tu as environ une minute.")}</p></div></div>`;
    const note = v.demande === 'refus' ? tr('La demande a été refusée sur la Freebox.') : v.demande === 'delai' ? tr("Personne n'a répondu sur la Freebox à temps.") : '';
    return `${note ? `<p class="auth-warn">${note}</p>` : ''}<ol class="dh-etapes"><li>${tr("Tu acceptes Seydam sur l'écran de la Freebox.")}</li><li>${tr('Tu lui donnes le droit de régler le VPN.')}</li><li>${tr('Tu scannes un code avec le téléphone.')}</li></ol>
      ${v.box.recente ? bouton('relier', tr('Relier ma Freebox'), 'primary') : `<p class="auth-warn">${tr("Cette Freebox n'est pas à jour. Redémarre-la, puis réessaie.")}</p>`}`;
  }
  function droit() {
    return `<p class="sub">${tr("La Freebox est reliée. Il reste à donner à Seydam le droit de modifier ses réglages : la Freebox ne le permet qu'à toi.")}</p>
      <ol class="dh-etapes"><li>${tr('Ouvre {lien} et connecte-toi.', { lien: '<a href="http://mafreebox.freebox.fr" target="_blank" rel="noopener noreferrer">mafreebox.freebox.fr</a>' })}</li>
        <li>${tr('Va dans Paramètres de la Freebox → Gestion des accès → Applications.')}</li>
        <li>${tr('Ouvre Seydam AI et coche « Modification des réglages de la Freebox ».')}</li></ol>
      <p class="fine">${tr("Ce droit couvre tous les réglages de la Freebox. Seydam ne se sert que du VPN et, si tu le demandes, de l'adresse fixe de cet ordinateur. Tu peux le retirer au même endroit une fois tes appareils ajoutés.")}</p>
      ${bouton('relire', tr("C'est fait"), 'primary')}`;
  }
  function carteCode() {
    return `<div class="dh-code" role="status">${code.svg}<div><b>${tr("Sur le téléphone, pendant qu'il est encore chez toi")}</b>
      <ol class="dh-etapes"><li>${tr("Installe l'application WireGuard, gratuite.")}</li><li>${tr('Ajoute un tunnel en scannant ce code, puis active-le.')}</li>
        <li>${tr('Coupe le Wi-Fi et ouvre {adresse}.', { adresse: `<code>${esc(v.adresse || '')}</code>` })}</li></ol>
      <p class="sub">${tr("Ce code est une clé de ta maison : ne le montre à personne et n'en garde pas de photo.")}</p>
      <div class="ap-actions">${bouton('telecharger', tr('Télécharger le réglage'), 'sm')}${bouton('cacher', tr('Cacher le code'), 'sm')}</div></div></div>`;
  }
  function gestion() {
    return `<label class="switch-row"><span class="switch"><input type="checkbox" id="dhActif" ${v.actif ? 'checked' : ''} ${v.droit ? '' : 'disabled'}><i></i></span> ${tr('Autoriser les connexions depuis Internet')}</label>
      <p class="fine">${v.actif ? (v.autres ? tr('Le VPN de la Freebox est allumé.') : tr('Le VPN de la Freebox est allumé. Seuls les appareils de cette liste, avec leur clé, peuvent entrer.')) : tr("Le VPN de la Freebox est éteint : personne n'entre depuis Internet.")}${v.actif && v.autres ? ` ${tr("D'autres appareils, ajoutés sans Seydam, y ont aussi accès : ils se gèrent dans Freebox OS.")}` : ''}</p>
      ${v.droit ? '' : `<p class="auth-warn">${tr("Seydam peut lire l'état du VPN, mais plus le modifier. Pour changer quelque chose, rends-lui le droit dans Freebox OS.")}</p>`}
      ${v.fixe === false ? `<div class="row"><span data-icon="monitor"></span><div class="grow"><b>${tr("L'adresse de cet ordinateur peut changer")}</b><small>${tr("Le téléphone ne le trouverait plus. La Freebox peut lui garder toujours la même.")}</small></div>${v.droit ? bouton('fixer', tr('Garder cette adresse'), 'sm') : ''}</div>` : ''}
      ${v.acces.map((a) => `<div class="row" data-acces="${esc(a.login)}"><span data-icon="phone"></span><div class="grow"><b>${esc(a.nom)}</b>${a.connecte ? `<span class="tag-s acc">${tr('Connecté')}</span>` : ''}
        ${a.connecte && a.depuis ? `<small>${tr('Depuis le {date}', { date: I18N.date(a.depuis, { dateStyle: 'medium', timeStyle: 'short' }) })}</small>` : ''}</div>
        ${v.droit ? bouton('montrer', tr('Afficher le code'), 'sm') + bouton('retirer', tr('Retirer'), 'sm') : ''}</div>`).join('')}
      ${code ? carteCode() : ''}
      ${v.droit ? `<form id="dhAjout"><div class="field"><input id="dhNom" maxlength="20" autocomplete="off" required aria-label="${tr("Nom de l'appareil")}" placeholder="${tr('Exemple : mon téléphone')}"><button class="btn primary">${tr('Ajouter un appareil')}</button></div></form>` : ''}`;
  }
  function paint(B) {
    const titre = `<h3>${tr('Accès hors de chez moi')}</h3>`;
    if (!v) { B.innerHTML = `${titre}<p class="fine">${tr('Réservé aux administrateurs.')}</p>`; return; }
    const pret = v.box && v.reseau && v.liee && !v.erreur && v.demande !== 'attente';
    const corps = !v.reseau ? `<p class="auth-warn">${tr("Seydam n'est ouvert que sur cet ordinateur. Active l'accès depuis le réseau (Réglages → Organisation), puis redémarre Seydam.")}</p>`
      : !v.box ? sansBox()
        : v.erreur ? `<p class="auth-warn">${esc((v.erreur.msgCode && I18N.err(v.erreur.msgCode, null, v.erreur.message)) || v.erreur.message)}</p>${['invalid_token', 'autre_box', 'non_liee'].includes(v.erreur.code) ? relier() : bouton('relire', tr('Réessayer'))}`
          : !v.liee || v.demande === 'attente' ? relier() : !v.droit && !v.acces.length ? droit() : gestion();
    B.innerHTML = `<div class="dh">${titre}
      <p class="sub">${tr("Utilise Seydam sur ton téléphone partout, par le VPN de ta box. Seydam lui-même n'est pas ouvert sur Internet : il faut d'abord la clé que tu donnes au téléphone.")}</p>
      ${v.box ? `<p class="fine">${tr('Box trouvée : {nom}', { nom: esc(v.box.nom) })}</p>` : ''}${corps}
      ${pret || v.erreur && v.liee ? `<p class="fine">${bouton('oublier', tr('Oublier la Freebox'), 'sm')}</p>` : ''}</div>`;
    B.querySelectorAll('[data-icon]').forEach((x) => { x.innerHTML = icon(x.dataset.icon); });
  }

  async function lire(B) { try { v = await api('/api/dehors'); } catch { v = null; } if (actif()) { paint(B); suivre(B); } }
  function suivre(B) {   // la Freebox n'accorde rien si l'on cesse de lui demander où en est la réponse
    clearTimeout(minuteur);
    if (v?.demande === 'attente' && actif()) minuteur = setTimeout(() => lire(B), 2000);
  }
  async function faire(B, url, o, msg) {
    const boutons = [...B.querySelectorAll('button, input')]; boutons.forEach((b) => { b.disabled = true; });
    let r = null;
    try { r = await api(url, o); if (r.svg) { code = r; r = r.etat || v; } v = r; if (msg) toast(msg); } catch (e) { toast(e.message, { error: true }); }
    if (actif()) { paint(B); suivre(B); }
    return !!r;
  }

  async function render(B) {
    code = null; clearTimeout(minuteur);
    B.innerHTML = `<h3>${tr('Accès hors de chez moi')}</h3><p class="sub">${tr('Chargement…')}</p>`;
    B.onclick = (e) => {
      const t = e.target.closest('[data-dh]'); if (!t) return;
      const login = t.closest('[data-acces]')?.dataset.acces, url = `/api/dehors/acces/${encodeURIComponent(login || '')}`;
      switch (t.dataset.dh) {
        case 'relire': return lire(B);
        case 'relier': return faire(B, '/api/dehors/relier', { json: {} });
        case 'fixer': return faire(B, '/api/dehors/adresse', { json: {} }, tr('Adresse gardée'));
        case 'montrer': return faire(B, `${url}/code`, { json: {} });
        case 'cacher': code = null; return paint(B);
        case 'telecharger': {
          const a = document.createElement('a'), u = URL.createObjectURL(new Blob([code.texte], { type: 'application/octet-stream' }));
          a.href = u; a.download = `${code.login.slice(0, 15).replace(/-+$/, '')}.conf`; a.click(); setTimeout(() => URL.revokeObjectURL(u), 5000); return;
        }
        case 'retirer':
          if (!confirm(tr('Retirer cet appareil ? Il ne pourra plus entrer depuis Internet.'))) return;
          if (code?.login === login) code = null;
          return faire(B, url, { method: 'DELETE' }, tr('Appareil retiré'));
        case 'oublier':
          if (confirm(tr("Oublier la Freebox ? Les appareils déjà ajoutés gardent leur accès : retire-les d'abord si tu veux le couper."))) { code = null; faire(B, '/api/dehors/relier', { method: 'DELETE' }); }
      }
    };
    B.onchange = (e) => {
      if (e.target.id !== 'dhActif') return;
      const on = e.target.checked;
      if (!on && v.autres && !confirm(tr("D'autres appareils, ajoutés sans Seydam, utilisent aussi ce VPN. Les couper aussi ?"))) { e.target.checked = true; return; }
      faire(B, '/api/dehors', { method: 'PUT', json: { actif: on } });
    };
    B.onsubmit = (e) => { if (e.target.id !== 'dhAjout') return; e.preventDefault(); code = null; faire(B, '/api/dehors/acces', { json: { nom: $('#dhNom').value } }).then(() => $('.dh-code')?.scrollIntoView({ block: 'nearest' })); };
    await lire(B);
  }
  window.Dehors = { render };
})();
