// Seydam AI — téléphone et autres appareils : QR code « Connecter un téléphone » (Réglages → Compte), choix d'un dossier dans
// le navigateur quand on n'est pas devant l'ordinateur de Seydam, et application installable.
(function () {
  'use strict';
  const distant = () => S.status?.clientLocal === false;   // téléphone ou autre poste
  let minuteur = null;

  // ── QR code ──
  async function creer(box) {
    clearInterval(minuteur);
    let r;
    try { r = await api('/api/auth/telephone/lien', { json: {} }); } catch (e) { toast(e.message, { error: true }); return; }
    if (!r.reseau) {
      box.innerHTML = `<p class="auth-warn">${tr("Seydam n'est ouvert que sur cet ordinateur. Active l'accès depuis le réseau (Réglages → Organisation), puis redémarre Seydam.")}</p>`;
      return;
    }
    const debut = Date.now(), fin = debut + r.duree * 1000;
    let i = 0, vu = false;
    const voir = async () => {   // dit où ça bloque : le téléphone n'arrive pas jusqu'ici, ou il est arrivé et il reste à confirmer
      try { vu ||= (await api('/api/auth/telephone/arrive?depuis=' + Math.ceil((Date.now() - debut) / 1000))).arrive; } catch { return; }
      const el = box.querySelector('.tel-vu'); if (!el) return;
      el.textContent = vu ? tr('Ton appareil est arrivé jusqu\'à Seydam : termine sur son écran.')
        : Date.now() - debut > 20000 ? tr("Aucun appareil n'est encore arrivé jusqu'ici. Vérifie que le téléphone est sur le même Wi-Fi (pas en 4G ni sur un réseau invité), sans VPN, puis accepte l'avertissement du navigateur.") : tr("En attente de l'appareil…");
    };
    const dessiner = () => {
      const l = r.liens[i];
      box.innerHTML = `<div class="totp tel">${l.svg}<div>
        <ol class="tel-etapes"><li>${l.loin ? tr("Active d'abord le tunnel de Seydam dans l'application WireGuard du téléphone.") : tr('Mets le téléphone sur le même Wi-Fi que cet ordinateur.')}</li>
          <li>${tr("Scanne ce code avec l'appareil photo et ouvre le lien.")}</li>
          ${r.certLocal ? `<li>${tr("Le navigateur affiche un avertissement : le certificat est créé par Seydam lui-même. Vérifie que l'adresse est bien {adresse}, puis continue.", { adresse: `<code>${esc(l.adresse)}</code>` })}</li>` : ''}
          <li>${tr('Confirme le compte sur le téléphone.')}</li></ol>
        <p class="sub">${tr('Ce code donne accès à ton compte : ne le montre à personne.')} <span class="tel-reste"></span></p>
        <p class="tel-vu" role="status"></p>
        ${r.liens.length > 1 ? `<label class="sub">${tr("Le téléphone n'y arrive pas ? Essaie une autre adresse :")} <select class="tel-adr">${r.liens.map((x, k) => `<option value="${k}" ${k === i ? 'selected' : ''}>${esc(x.adresse)}</option>`).join('')}</select></label>` : ''}
      </div></div>`;
      const s = box.querySelector('.tel-adr'); if (s) s.onchange = () => { i = +s.value; dessiner(); tic(); };
    };
    const tic = () => {
      const el = box.querySelector('.tel-reste');
      if (!el || !document.contains(el)) return clearInterval(minuteur);
      const n = Math.max(0, Math.round((fin - Date.now()) / 1000));
      if (!n) { clearInterval(minuteur); bouton(box, tr('Ce code a expiré.')); return; }
      if (n % 3 === 0) voir();
      el.textContent = tr('Valable encore {t}.', { t: `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}` });
    };
    dessiner(); tic(); minuteur = setInterval(tic, 1000);
  }
  function bouton(box, note = '') {
    box.innerHTML = `${note ? `<p class="sub">${esc(note)}</p>` : ''}<button class="btn primary" data-tel-code>${tr('Afficher un QR code')}</button>`;
    box.querySelector('[data-tel-code]').onclick = () => creer(box);
  }

  // ── Clés d'accès sur téléphone : un nom (ordinateur.local) et un certificat que l'appareil reconnaît (nomlocal.py) ──
  async function parNom(p) {
    let r;
    try { r = await api('/api/auth/telephone/nom'); } catch { return; }
    if (!r.possible || !document.contains(p)) return;      // le message habituel reste
    const box = document.createElement('div'), ua = navigator.userAgent;
    p.replaceWith(box);
    const mode = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)
      ? tr("Sur iPhone ou iPad : Réglages → « Profil téléchargé » → Installer. Puis Général → Informations → Réglages de confiance des certificats, et active Seydam.")
      : /Android/.test(ua) ? tr("Sur Android : ouvre les réglages du téléphone, cherche « Certificat CA », choisis « Installer quand même », puis le fichier seydam.crt.")
        : tr("Ouvre le fichier seydam.crt et ajoute-le aux autorités de certification de confiance de cet appareil.");
    const act = async (fn) => { try { await fn(); } catch (e) { toast(e.message, { error: true }); } };
    const etapes = () => {
      box.innerHTML = `<ol class="tel-etapes"><li><a class="btn sm" href="/api/auth/telephone/seydam.crt" download="seydam.crt">${tr('Télécharger le certificat')}</a></li>
        <li>${mode}</li>
        <li><button type="button" class="btn sm" data-nom-ouvrir>${tr('Ouvrir {adresse}', { adresse: esc(r.adresse) })}</button></li>
        <li>${tr('Reviens dans cette page de réglages et choisis « {bouton} ».', { bouton: tr('Enrôler cet appareil') })}</li></ol>
        <p class="sub">${tr("Ce certificat ne vaut que pour cet ordinateur, et la clé qui l'a signé a été détruite : il ne peut imiter aucun autre site. Le téléphone affiche quand même un avertissement général.")}</p>
        <p class="sub">${tr("La page ne s'ouvre pas ? Certains réseaux ne savent pas trouver ce nom. Garde alors l'adresse habituelle. Ce nom ne marche pas hors de chez toi.")}</p>`;
      box.querySelector('[data-nom-ouvrir]').onclick = () => act(async () => { location.href = (await api('/api/auth/telephone/passer', { json: {} })).lien; });
    };
    if (r.actif) return etapes();
    box.innerHTML = `<p class="sub">${tr("Pour te connecter avec ton empreinte ou ton visage, cet appareil doit d'abord reconnaître Seydam. C'est à faire une seule fois, sur le même réseau que l'ordinateur.")}</p>
      <button type="button" class="btn primary" data-nom-creer>${tr('Préparer cet appareil')}</button>`;
    box.querySelector('[data-nom-creer]').onclick = () => act(async () => { r = await api('/api/auth/telephone/nom', { json: {} }); etapes(); });
  }

  // ── Dossier de travail ──
  // Devant l'ordinateur : la fenêtre du système. Depuis un autre appareil : la liste des dossiers, dans la page.
  async function choisirDossier(initial) {
    if (distant()) return explorer(initial);
    toast(tr("Choisis le dossier dans la fenêtre qui vient de s'ouvrir…"), { ms: 4000 });
    return (await api('/api/workspace/pick', { json: { initial: initial || null } })).path || null;
  }
  function explorer(initial) {
    return new Promise((fini) => {
      const avant = document.activeElement, m = document.createElement('div');
      m.className = 'modal dos-modal';
      m.innerHTML = `<div class="sheet dos-sheet" role="dialog" aria-modal="true" aria-labelledby="dosTitre">
        <div class="sheet-head"><h2 id="dosTitre">${tr("Dossiers de l'ordinateur")}</h2><button type="button" class="icon-btn" data-dos="fermer" aria-label="${tr('Fermer')}">${icon('x')}</button></div>
        <div class="dos-corps"><div class="dos-raccourcis"></div><p class="dos-chemin"></p><div class="dos-liste" aria-live="polite"></div></div>
        <div class="dos-pied"><button type="button" class="btn" data-dos="fermer">${tr('Annuler')}</button><button type="button" class="btn primary" data-dos="ok" disabled>${tr('Choisir ce dossier')}</button></div></div>`;
      document.body.append(m);
      const q = (s) => m.querySelector(s);
      let cur = null, tour = 0;
      const sortir = (v) => { document.removeEventListener('keydown', clavier, true); m.remove(); avant?.focus?.(); fini(v); };
      const clavier = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); sortir(null); } };
      document.addEventListener('keydown', clavier, true);
      async function aller(path, secours = false) {
        const t = ++tour;
        try {
          const r = await api('/api/workspace/dossiers', { json: { path } });
          if (t !== tour) return;   // un autre dossier a été demandé entre-temps
          cur = r;
        } catch (e) { if (t !== tour) return; if (secours) return aller(null); toast(e.message, { error: true }); return; }
        q('.dos-chemin').textContent = cur.path;
        q('.dos-raccourcis').innerHTML = [[cur.personnel, tr('Dossier personnel')], ...cur.disques.map((d) => [d, d])]
          .map(([p, n]) => `<button type="button" class="btn sm" data-aller="${esc(p)}">${esc(n)}</button>`).join('');
        q('.dos-liste').innerHTML = `${cur.parent ? `<button type="button" data-aller="${esc(cur.parent)}">${icon('up')}<span>${tr('Dossier parent')}</span></button>` : ''}
          ${cur.dossiers.map((d) => `<button type="button" data-aller="${esc(d.path)}">${icon('folder')}<span>${esc(d.nom)}</span></button>`).join('') || `<p class="sub">${tr('Aucun sous-dossier.')}</p>`}
          ${cur.tronque ? `<p class="sub">${tr('Liste limitée aux {n} premiers dossiers.', { n: cur.dossiers.length })}</p>` : ''}`;
        q('.dos-liste').scrollTop = 0;
        q('[data-dos="ok"]').disabled = !cur.choisissable;
      }
      m.addEventListener('click', (e) => {
        if (e.target === m) return sortir(null);
        const b = e.target.closest('button'); if (!b) return;
        if (b.dataset.aller) return aller(b.dataset.aller);
        if (b.dataset.dos === 'fermer') sortir(null);
        if (b.dataset.dos === 'ok' && cur?.choisissable) sortir(cur.path);
      });
      q('[data-dos="fermer"]').focus();
      aller(initial || null, !!initial);
    });
  }

  // Application installable : le service worker ne garde rien en cache. Il est refusé par le navigateur tant que le certificat
  // de Seydam n'est pas reconnu par l'appareil ; l'ajout à l'écran d'accueil reste possible.
  // Page « Seydam ne répond pas » : seulement là où le certificat est reconnu. Avec une adresse en chiffres, le navigateur oublie
  // l'avertissement accepté au bout de quelques jours ; cette page le cachait alors, et le téléphone ne pouvait plus entrer.
  if ('serviceWorker' in navigator && window.isSecureContext) {
    const chiffres = location.protocol === 'https:' && /^[\d.]+$|:/.test(location.hostname);
    if (chiffres) navigator.serviceWorker.getRegistrations().then((l) => l.forEach((r) => r.unregister())).catch(() => {});
    else navigator.serviceWorker.register('/sw.js').catch(() => {});
  }

  window.Telephone = { distant, bouton, parNom, choisirDossier };
})();
