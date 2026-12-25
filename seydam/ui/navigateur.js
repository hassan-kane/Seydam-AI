// Seydam AI — navigateur intégré : la page affichée ici est la même que celle que Seydam ouvre et vérifie (voir navigateur.py).
(() => {
  const N = { el: null, ws: null, etat: null, journal: [], erreur: '', fin: false, voir: false, attente: null, close: null, essais: 0 };
  const q = (s, r = document) => r.querySelector(s);
  const APP = [['desktop', 'monitor', nt('Ordinateur')], ['tablet', 'tablet', nt('Tablette')], ['phone', 'phone', nt('Téléphone')]];
  // messages du serveur (navigateur.py), traduits ici
  const DIT = [nt("Écris une adresse, par exemple localhost:5173 ou https://exemple.fr."), nt("Seules les adresses http et https s'ouvrent ici."), nt("Port invalide dans l'adresse."), nt("Seydam ne s'ouvre pas dans son propre navigateur."),
    nt('Aucun navigateur compatible trouvé (Edge, Chrome ou Chromium).'), nt("Le navigateur n'a pas pu démarrer."), nt("Le navigateur s'est arrêté."), nt('La page ne répond pas.'), nt('Trop de navigateurs ouverts sur cette machine.')];
  const dit = (m) => { const x = /^Page injoignable : (\S+)/.exec(m); return x ? tr('Page injoignable : {url}', { url: x[1] }) : DIT.includes(m) ? tr(m) : m; };
  const touches = (e) => (e.getModifierState?.('AltGraph') ? 0 : (e.altKey ? 1 : 0) | (e.ctrlKey ? 2 : 0) | (e.metaKey ? 4 : 0)) | (e.shiftKey ? 8 : 0);  // AltGr écrit un caractère (@, #…)
  const dire = (m) => { if (N.ws?.readyState === 1) N.ws.send(JSON.stringify(m)); };
  const actif = () => window.Fonctions?.active('navigateur') ?? true;

  function relier() {
    if (N.ws) return;
    N.erreur = ''; N.fin = false;
    const ws = N.ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/navigateur/ws`);
    ws.binaryType = 'blob';
    ws.onmessage = async (e) => {
      if (typeof e.data !== 'string') return peindre(e.data);
      const m = JSON.parse(e.data);
      if (m.t === 'etat') {
        if (N.etat && m.url !== N.etat.url) { N.journal = []; N.erreur = ''; }
        if (!N.etat) panneau();
        N.etat = m; N.essais = 0;
        if (N.attente) { const u = N.attente; N.attente = null; dire({ t: 'ouvrir', url: u }); }
      } else if (m.t === 'journal') N.journal = m.lignes;
      else if (m.t === 'erreur') { N.erreur = m.message; N.fin = !!m.fin; }
      maj();
    };
    ws.onclose = () => {
      if (N.ws !== ws) return;
      N.ws = null;
      if (!N.el?.isConnected || N.fin) return maj();
      if (N.essais++ < 3) setTimeout(() => N.el?.isConnected && relier(), 800 * N.essais);
      else { N.erreur ||= tr('Le navigateur est fermé.'); N.fin = true; maj(); }
    };
  }
  async function peindre(blob) {
    const c = q('.nv-page', N.el); if (!c) return;
    try {
      const im = await createImageBitmap(blob);
      if (c.width !== im.width || c.height !== im.height) { c.width = im.width; c.height = im.height; }
      c.getContext('2d').drawImage(im, 0, 0); im.close();
    } catch { /* image incomplète : la suivante la remplace */ }
  }

  function mount(hote, { onClose = null } = {}) {
    if (N.el?.parentNode === hote) return;
    unmount();
    N.close = onClose;
    const el = N.el = document.createElement('div');
    el.className = 'nv';
    el.innerHTML = `<form class="nv-bar"><button type="button" class="icon-btn nv-prev" data-nv="reculer" title="${tr('Page précédente')}" aria-label="${tr('Page précédente')}">${icon('chevron-right')}</button>
        <button type="button" class="icon-btn" data-nv="avancer" title="${tr('Page suivante')}" aria-label="${tr('Page suivante')}">${icon('chevron-right')}</button>
        <button type="button" class="icon-btn" data-nv="recharger" title="${tr('Recharger')}" aria-label="${tr('Recharger')}">${icon('refresh')}</button>
        <input class="nv-url" dir="ltr" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${tr('Adresse de la page')}" placeholder="${tr('Adresse, par exemple localhost:5173')}">
        <div class="seg">${APP.map(([k, ic, l]) => `<button type="button" data-app="${k}" title="${tr(l)}" aria-label="${tr(l)}">${icon(ic)}</button>`).join('')}</div>
        <button type="button" class="btn sm nv-err" data-nv="erreurs" hidden></button>
        <button type="button" class="icon-btn nv-clavier" data-nv="clavier" title="${tr('Clavier')}" aria-label="${tr('Clavier')}">${icon('pencil')}</button>
        ${onClose ? `<button type="button" class="icon-btn" data-nv="fermer" title="${tr('Fermer')}" aria-label="${tr('Fermer')}">${icon('x')}</button>` : ''}</form>
      <div class="nv-scene"><i class="nv-charge" hidden></i><div class="nv-cadre"><canvas class="nv-page" width="1280" height="800" role="img"></canvas>
        <textarea class="nv-saisie" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${tr('Page web : écris ici, F6 pour en sortir')}"></textarea></div>
        <div class="nv-vide" hidden></div></div>
      <div class="nv-journal" hidden></div>`;
    hote.append(el);
    q('.nv-bar', el).onsubmit = (e) => { e.preventDefault(); const u = q('.nv-url', el).value.trim(); if (u) { ouvrir(u); q('.nv-saisie', el).focus(); } };
    el.addEventListener('click', clic);
    brancherPage(q('.nv-page', el), q('.nv-saisie', el));
    N.obs = new ResizeObserver(() => { clearTimeout(N.obsT); N.obsT = setTimeout(panneau, 150); }); N.obs.observe(q('.nv-scene', el));
    relier(); maj();
  }
  function panneau() { const s = q('.nv-scene', N.el || document); if (s && N.el) dire({ t: 'panneau', w: s.clientWidth - 20, h: s.clientHeight - 20 }); }
  function clic(e) {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.app) return dire({ t: 'appareil', v: b.dataset.app });
    const a = b.dataset.nv;
    if (a === 'erreurs') { N.voir = !N.voir; maj(); }
    else if (a === 'fermer') N.close?.();
    else if (a === 'clavier') q('.nv-saisie', N.el).focus();
    else if (a === 'relancer') { N.essais = 0; relier(); maj(); }
    else if (a === 'corriger') corriger();
    else if (a) dire({ t: a });
  }
  function corriger() {
    const l = N.journal.filter((x) => x.niveau === 'erreur').slice(-8).map((x) => '- ' + x.texte).join('\n');
    const i = $('#input'); if (!i || S.streaming) return;
    i.value = tr('Corrige ces erreurs de la page {url}, puis vérifie dans le navigateur :', { url: N.etat?.url || '' }) + '\n' + l;
    send();
  }

  // ── souris, doigt et clavier → page ──
  function brancherPage(c, z) {
    const pos = (e) => { const r = c.getBoundingClientRect(), [w, h] = N.etat?.taille || [1280, 800]; return { x: Math.round((e.clientX - r.left) * w / r.width), y: Math.round((e.clientY - r.top) * h / r.height) }; };
    const B = ['left', 'middle', 'right'];
    let bas = null, der = 0, nb = 0, prevu = null;
    const envoyer = (m) => { prevu = m; if (!envoyer.r) envoyer.r = requestAnimationFrame(() => { envoyer.r = 0; if (prevu) dire(prevu); prevu = null; }); };
    c.addEventListener('contextmenu', (e) => e.preventDefault());
    c.addEventListener('pointerdown', (e) => {
      e.preventDefault(); c.setPointerCapture(e.pointerId);
      const p = pos(e); nb = Date.now() - der < 400 ? Math.min(nb + 1, 3) : 1; der = Date.now();
      bas = { ...p, x0: e.clientX, y0: e.clientY, py: e.clientY, px: e.clientX, doigt: e.pointerType === 'touch', glisse: false };
      if (!bas.doigt) { z.focus({ preventScroll: true }); dire({ t: 'souris', g: 'bas', ...p, b: B[e.button], n: nb, m: touches(e) }); }
    });
    c.addEventListener('pointermove', (e) => {
      const p = pos(e);
      if (bas?.doigt) {  // glisser le doigt : faire défiler la page
        if (!bas.glisse && Math.hypot(e.clientX - bas.x0, e.clientY - bas.y0) < 8) return;
        bas.glisse = true;
        const k = (N.etat?.taille?.[0] || 1280) / c.getBoundingClientRect().width;
        dire({ t: 'souris', g: 'roue', x: bas.x, y: bas.y, dy: (bas.py - e.clientY) * k, dx: (bas.px - e.clientX) * k });
        bas.py = e.clientY; bas.px = e.clientX;
      } else envoyer({ t: 'souris', g: 'bouge', ...p, b: bas ? 'left+' : 'none', m: touches(e) });
    });
    const lever = (e) => {
      if (!bas) return;
      const p = pos(e), d = bas; bas = null; prevu = null;
      if (d.doigt) { if (!d.glisse && e.type === 'pointerup') { dire({ t: 'souris', g: 'bas', ...p, n: nb }); dire({ t: 'souris', g: 'haut', ...p, n: nb }); } } else dire({ t: 'souris', g: 'haut', ...p, b: B[e.button] || 'left', n: nb, m: touches(e) });
    };
    c.addEventListener('pointerup', lever); c.addEventListener('pointercancel', lever);
    c.addEventListener('wheel', (e) => { e.preventDefault(); const k = e.deltaMode ? 32 : 1; dire({ t: 'souris', g: 'roue', ...pos(e), dy: e.deltaY * k, dx: e.deltaX * k, m: touches(e) }); }, { passive: false });
    z.addEventListener('keydown', (e) => {
      if (e.isComposing || e.key === 'Unidentified' || e.key === 'Process' || e.key === 'Dead') return;  // clavier du téléphone, accents : par « input »
      e.stopPropagation();
      if (e.key === 'F6') { e.preventDefault(); return q('.nv-url', N.el).focus(); }
      if ((e.ctrlKey || e.metaKey) && !e.getModifierState('AltGraph') && e.key.toLowerCase() === 'v') return;                     // coller : par « input »
      e.preventDefault(); dire({ t: 'touche', k: e.key, c: e.code, bas: true, m: touches(e) });
    });
    z.addEventListener('keyup', (e) => { if (e.isComposing || e.key.length > 20 || e.key === 'Unidentified') return; e.stopPropagation(); dire({ t: 'touche', k: e.key, c: e.code, bas: false, m: touches(e) }); });
    const texte = () => { if (z.value) { dire({ t: 'texte', v: z.value }); z.value = ''; } };
    z.addEventListener('input', (e) => { if (!e.isComposing) texte(); else if (e.inputType === 'deleteContentBackward') z.value = ''; });
    z.addEventListener('compositionend', texte);
  }

  function maj() {
    const el = N.el; if (!el) return;
    const s = N.etat, url = q('.nv-url', el), err = N.journal.filter((x) => x.niveau === 'erreur');
    if (s && document.activeElement !== url) url.value = s.url;
    el.querySelectorAll('[data-app]').forEach((b) => { b.classList.toggle('on', b.dataset.app === s?.appareil); b.setAttribute('aria-pressed', String(b.dataset.app === s?.appareil)); });
    q('.nv-charge', el).hidden = !(s?.charge || (N.ws && !s));
    const [w, h] = s?.taille || [1280, 800], cadre = q('.nv-cadre', el), page = q('.nv-page', el);
    cadre.style.setProperty('--nv-w', w); cadre.style.setProperty('--nv-h', h);
    page.setAttribute('aria-label', s?.titre || tr('Page web'));
    const vide = q('.nv-vide', el), montre = N.erreur || (s && !s.url);
    vide.hidden = !montre; cadre.hidden = !!montre || !s;
    if (montre) vide.innerHTML = `${icon(N.erreur ? 'bug' : 'globe')}<p>${N.erreur ? esc(dit(N.erreur)) : tr('Lance ton projet ou écris une adresse. Seydam voit la même page que toi et peut y vérifier son travail.')}</p>
      ${N.fin ? `<button type="button" class="btn sm" data-nv="relancer">${icon('refresh')} ${tr('Réessayer')}</button>` : ''}`;
    const be = q('.nv-err', el), j = q('.nv-journal', el);
    be.hidden = !N.journal.length; be.classList.toggle('danger', !!err.length); be.setAttribute('aria-expanded', String(N.voir));
    be.innerHTML = `${icon('bug')} ${N.journal.length}`; be.title = tr('Erreurs et avis de la page');
    j.hidden = !N.voir || !N.journal.length;
    if (!j.hidden) j.innerHTML = `${N.journal.map((x) => `<div class="${x.niveau === 'erreur' ? 'bad' : ''}">${esc(x.texte)}</div>`).join('')}${err.length ? `<button type="button" class="btn sm" data-nv="corriger">${icon('bug')} ${tr('Corriger')}</button>` : ''}`;
  }
  function unmount() {
    const ws = N.ws; N.ws = null; ws?.close(); N.obs?.disconnect(); clearTimeout(N.obsT);
    N.el?.remove(); N.el = null; N.etat = null; N.journal = []; N.erreur = ''; N.fin = false; N.voir = false; N.essais = 0;
  }
  /** ouvre une adresse dès que la page est reliée */
  function ouvrir(url) { N.erreur = ''; if (N.ws?.readyState === 1 && N.etat) dire({ t: 'ouvrir', url }); else { N.attente = url; if (N.el) relier(); } maj(); }

  // ── Atelier : à côté de la conversation, à la place de l'éditeur ──
  const dock = () => q('#navDock');
  function ouvrirDock(url) {
    if (S.mode !== 'atelier' || !actif()) return;
    window.IDE?.fermerDock?.(); window.Documents?.fermer();
    let d = dock(); const main = q('.main');
    if (!d) { d = document.createElement('section'); d.id = 'navDock'; d.className = 'ide-dock'; d.setAttribute('aria-label', tr('Navigateur')); main.append(d); }
    main.classList.add('ide-split');
    mount(d, { onClose: fermerDock });
    if (url) ouvrir(url);
    window.IDE?.refreshTop();
  }
  function fermerDock() {
    if (!dock()) return;
    unmount(); dock().remove(); q('.main').classList.remove('ide-split', 'ide-wide'); window.IDE?.refreshTop();
  }
  window.Navigateur = {
    mount, unmount, ouvrir, ouvrirDock, fermerDock, actif,
    get monte() { return !!N.el?.isConnected; }, get dock() { return !!dock(); },
    /** Seydam vient d'utiliser le navigateur : on le montre, sauf sur un petit écran où il cacherait la conversation */
    agent() {
      if (!actif() || N.el?.isConnected || innerWidth < 1000) return;
      if (S.mode === 'studio') window.Studio?.montrerNavigateur(); else if (S.mode === 'atelier') ouvrirDock();
    },
  };
})();
