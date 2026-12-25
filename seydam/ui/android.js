// Seydam AI — téléphone Android en option (Studio) : installation avec accord sur la licence, écran en direct, applications, pannes.
(() => {
  const T = { el: null, e: null, ws: null, vu: null, erreur: '', apps: null, tiroir: '', paysage: false, occupe: '', accord: false, aRetirer: '', aOublier: false, plein: false, suivi: 0, projet: null, corriger: null, pannes: [], essais: 0 };
  const q = (s, r = T.el || document) => r.querySelector(s);
  const mo = (o) => I18N.size(o);
  const dire = (m) => { if (T.ws?.readyState === 1) T.ws.send(JSON.stringify(m)); };
  const lien = '<a href="{url}" target="_blank" rel="noopener noreferrer">';

  function mount(hote, { projet, corriger }) {
    T.projet = projet; T.corriger = corriger;
    if (T.el?.parentNode === hote) return;
    unmount();
    T.el = document.createElement('div'); T.el.className = 'an';
    T.el.addEventListener('click', clic); T.el.addEventListener('change', change); T.el.addEventListener('submit', envoyer);
    hote.append(T.el);
    T.vue = new ResizeObserver(() => (T.el?.offsetParent || T.plein ? relier() : couper())); T.vue.observe(T.el);  // panneau caché : plus d'image, le téléphone peut s'endormir
    suivre();
  }
  function unmount() {
    clearTimeout(T.suivi); T.obs?.disconnect(); T.vue?.disconnect(); couper();
    T.el?.remove(); Object.assign(T, { el: null, e: null, vu: null, erreur: '', apps: null, tiroir: '', occupe: '', aRetirer: '', aOublier: false, plein: false, pannes: [], essais: 0 });
  }

  function couper() { const w = T.ws; T.ws = null; w?.close(); }

  // ── état : pas installé → éteint → démarre → prêt ──
  async function suivre() {
    clearTimeout(T.suivi);
    const el = T.el, avant = T.e;
    let e; try { e = await api('/api/android'); } catch (x) { if (T.el === el && el) el.innerHTML = `<div class="an-vide">${icon('phone')}<p>${esc(x.message)}</p></div>`; return; }
    if (!el || T.el !== el) return;
    T.e = e;
    const j = e.installation, enCours = j?.status === 'running';
    if (avant?.installation?.status === 'running' && j?.error) toast(I18N.err(j.errorCode, null, j.error), { error: true });
    if (e.etat === 'pret') { if (!q('.an-page')) ecran(); else relier(); return; }
    if (enCours && avant?.installation?.status === 'running' && q('.an-prog')) avancement(); else accueil();
    if (enCours) T.suivi = setTimeout(suivre, 900);
    if (e.etat === 'demarrage') relier();
  }
  function avancement() {
    const j = T.e.installation, p = j.total ? Math.floor(100 * j.done / j.total) : 0;
    q('.an-prog').value = p; q('.an-pct').textContent = p >= 100 ? tr('Préparation…') : `${p} % · ${mo(j.done)} / ${mo(j.total)}`;
  }
  function accueil() {
    T.plein = false; T.el.classList.remove('plein');
    const e = T.e, titre = `<h3>${tr('Un téléphone Android dans Seydam')}</h3>`, erreur = T.erreur ? `<p class="an-err" role="alert">${esc(T.erreur)}</p>` : '';
    let h;
    if (e.impossible) h = `${titre}<p>${esc(I18N.err(e.impossibleCode, null, e.impossible))}</p>`;
    else if (e.installation?.status === 'running') h = `${titre}<p>${tr('Installation en cours. Tu peux continuer à travailler.')}</p><progress class="an-prog" max="100" value="0"></progress><small class="an-pct"></small>`;
    else if (!e.installe) h = `${titre}<p>${tr('Pour essayer tes applications Android sans vrai téléphone.')}</p>${!e.peutInstaller ? `<p class="fine">${tr("Demande à un administrateur de l'installer.")}</p>` : `
        <p class="fine">${tr("Téléchargement : {n}, directement depuis le site de Google. Il faut {place} libres sur le disque.", { n: mo(e.octets), place: mo(e.place) })}</p>
        <label class="an-licence"><input type="checkbox" data-an="accord" ${T.accord ? 'checked' : ''}><span>${tr("J'ai lu et j'accepte la {a}licence du kit de développement Android{b}, qui le réserve à la création d'applications Android.", { a: lien.replace('{url}', esc(e.licence.url)), b: '</a>' })}</span></label>
        <button type="button" class="btn primary big" data-an="installer" ${T.accord ? '' : 'disabled'}>${icon('download')} ${tr('Installer')}</button>`}`;
    else if (e.etat === 'demarrage') h = `<h3>${tr('Le téléphone démarre…')}</h3><p><span class="spin"></span> ${tr('Environ une minute la première fois, moins ensuite.')}</p><button type="button" class="btn" data-an="eteindre">${tr('Annuler')}</button>`;
    else if (e.occupe) h = `${titre}<p>${tr("Quelqu'un d'autre l'utilise en ce moment. Il n'y en a qu'un par ordinateur.")}</p><button type="button" class="btn" data-an="revoir">${icon('refresh')} ${tr('Réessayer')}</button>`;
    else h = `${titre}<p>${tr('Android {v}. Les applications essayées restent enfermées dedans, sans accès à Seydam.', { v: e.version })}</p>
        <button type="button" class="btn primary big" data-an="demarrer">${icon('play')} ${tr('Démarrer le téléphone')}</button>
        ${e.peutInstaller ? `<button type="button" class="btn ghost sm" data-an="oublier">${icon('trash')} ${T.aOublier ? tr('Confirmer : supprimer le téléphone et son contenu') : tr("Supprimer de l'ordinateur")}</button>` : ''}`;
    T.el.innerHTML = `<div class="an-vide">${icon('phone')}${erreur}${h}</div>`;
    if (q('.an-prog')) avancement();
  }

  // ── écran en direct ──
  function ecran() {
    T.el.innerHTML = `<div class="an-bar"><button type="button" class="btn sm" data-an="apps" aria-expanded="false">${icon('box')} <span>${tr('Applications')}</span></button>
        <button type="button" class="btn sm an-pannes" data-an="pannes" aria-expanded="false" hidden></button><span class="spacer"></span>
        <button type="button" class="icon-btn an-clavier" data-an="clavier" title="${tr('Clavier')}" aria-label="${tr('Clavier')}">${icon('pencil')}</button>
        <button type="button" class="icon-btn" data-an="agrandir" aria-pressed="${T.plein}" title="${tr('Plein écran')}" aria-label="${tr('Plein écran')}">${icon('expand')}</button>
        <button type="button" class="icon-btn" data-an="tourner" title="${tr("Tourner l'écran")}" aria-label="${tr("Tourner l'écran")}">${icon('refresh')}</button>
        <button type="button" class="icon-btn" data-an="eteindre" title="${tr('Éteindre')}" aria-label="${tr('Éteindre')}">${icon('stop')}</button></div>
      <div class="an-corps"><div class="an-scene"><div class="an-cadre"><canvas class="an-page" width="415" height="900" role="img" aria-label="${tr('Écran du téléphone')}"></canvas>
        <textarea class="an-saisie" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${tr('Téléphone : écris ici, F6 pour en sortir')}"></textarea></div></div>
      <div class="an-tiroir" hidden></div></div>`;
    brancher(q('.an-page'), q('.an-saisie'));
    T.obs?.disconnect(); let h0 = 0, t;
    T.obs = new ResizeObserver(() => { clearTimeout(t); t = setTimeout(() => { const h = haut(); if (Math.abs(h - h0) > 60) { h0 = h; dire({ t: 'hauteur', h }); } }, 200); }); T.obs.observe(q('.an-scene'));
    relier(); tiroir();
  }
  const haut = () => { const s = q('.an-scene'); return s ? Math.round(Math.max(s.clientHeight, T.paysage ? s.clientWidth : 0) * Math.min(devicePixelRatio || 1, 2)) : 900; };
  function relier() {
    if (T.ws || !(T.el?.offsetParent || T.plein) || !['pret', 'demarrage'].includes(T.e?.etat)) return;
    const ws = T.ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/android/ws`);
    ws.binaryType = 'blob';
    ws.onopen = () => ws.send(JSON.stringify({ h: haut() }));
    ws.onmessage = async (ev) => {
      if (T.ws !== ws) return;
      if (typeof ev.data !== 'string') return peindre(ev.data);
      const m = JSON.parse(ev.data), dit = m.erreur ? I18N.err(m.code, m.vars, m.erreur) : '';
      if (m.t === 'erreur') return toast(dit, { error: true });
      T.essais = 0; T.pannes = m.pannes; T.paysage = !!m.paysage; T.erreur = dit;
      if (m.etat !== T.e?.etat || (m.etat === 'pret' && !q('.an-page'))) suivre(); else pannes();
    };
    ws.onclose = () => { if (T.ws !== ws) return; T.ws = null; if (T.el && T.essais++ < 3) setTimeout(() => T.el && suivre(), 700 * T.essais); };
  }
  async function peindre(blob) {
    const c = q('.an-page'); if (!c) return;
    try {
      const im = await createImageBitmap(blob);
      if (c.width !== im.width || c.height !== im.height) { c.width = im.width; c.height = im.height; const k = q('.an-cadre'); k.style.setProperty('--an-w', im.width); k.style.setProperty('--an-h', im.height); }
      c.getContext('2d').drawImage(im, 0, 0); im.close();
    } catch { /* image incomplète : la suivante la remplace */ }
  }
  const TOUCHES = ['Enter', 'Backspace', 'Tab', 'Delete', 'Home', 'End', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'];
  function brancher(c, z) {
    const pos = (e) => { const r = c.getBoundingClientRect(); return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height }; };
    let bas = false, prevu = null, r = 0;
    c.addEventListener('contextmenu', (e) => { e.preventDefault(); dire({ t: 'touche', k: 'GoBack' }); });     // clic droit : retour
    c.addEventListener('pointerdown', (e) => { if (bas || e.button > 0) return; e.preventDefault(); c.setPointerCapture(e.pointerId); bas = true; if (e.pointerType !== 'touch') z.focus({ preventScroll: true }); dire({ t: 'doigt', bas: true, ...pos(e) }); });
    c.addEventListener('pointermove', (e) => { if (!bas) return; prevu = pos(e); if (!r) r = requestAnimationFrame(() => { r = 0; if (bas && prevu) dire({ t: 'doigt', bas: true, ...prevu }); prevu = null; }); });
    const lever = (e) => { if (!bas) return; bas = false; prevu = null; dire({ t: 'doigt', bas: false, ...pos(e) }); };
    c.addEventListener('pointerup', lever); c.addEventListener('pointercancel', lever);
    // molette : un petit glissement du doigt, une impulsion à la fois
    let roule = 0;
    c.addEventListener('wheel', (e) => {
      e.preventDefault(); if (roule || bas) return;
      const p = pos(e), d = -Math.sign(e.deltaY) * 0.22; let i = 0;
      const y0 = Math.max(0.12, Math.min(0.88, p.y)), y = (k) => Math.max(0.03, Math.min(0.97, y0 + d * k / 6));
      roule = setInterval(() => { dire({ t: 'doigt', bas: i <= 6, x: p.x, y: y(Math.min(i, 6)) }); if (i++ > 6) { clearInterval(roule); roule = 0; } }, 14);
    }, { passive: false });
    z.addEventListener('keydown', (e) => {
      if (e.isComposing || ['Unidentified', 'Process', 'Dead'].includes(e.key)) return;
      e.stopPropagation();
      if (e.key === 'F6') { e.preventDefault(); return q('[data-an="apps"]').focus(); }
      if (e.key === 'Escape') { e.preventDefault(); return dire({ t: 'touche', k: 'GoBack' }); }
      if (TOUCHES.includes(e.key)) { e.preventDefault(); texte(); dire({ t: 'touche', k: e.key }); }
    });
    const texte = () => { if (z.value) { dire({ t: 'texte', v: z.value }); z.value = ''; } };
    z.addEventListener('input', (e) => { if (!e.isComposing) texte(); });
    z.addEventListener('compositionend', texte);
  }

  // ── applications et pannes ──
  const nom = (p) => p.split('.').slice(-2).join('.');
  function pannes() {
    const b = q('.an-pannes'); if (!b) return;
    b.hidden = !T.pannes.length; b.classList.add('danger'); b.innerHTML = `${icon('bug')} <span>${tr('Panne')}</span>`; b.setAttribute('aria-expanded', String(T.tiroir === 'pannes'));
    if (!T.pannes.length && T.tiroir === 'pannes') T.tiroir = '';
    if (T.tiroir === 'pannes') tiroir();
  }
  function tiroir() {
    const z = q('.an-tiroir'); if (!z) return;
    z.hidden = !T.tiroir; q('[data-an="apps"]').setAttribute('aria-expanded', String(T.tiroir === 'apps'));
    if (T.tiroir === 'pannes') {
      z.innerHTML = `<pre>${esc(T.pannes.join('\n'))}</pre><div class="an-act"><button type="button" class="btn sm" data-an="corriger">${icon('bug')} ${tr('Corriger')}</button><button type="button" class="btn ghost sm" data-an="vider">${tr('Effacer')}</button></div>`;
    } else if (T.tiroir === 'apps') {
      const a = T.apps, dis = T.occupe ? 'disabled' : '', url = T.projet?.().url || '';
      z.innerHTML = `${T.occupe ? `<p class="fine"><span class="spin"></span> ${esc(T.occupe)}</p>` : ''}
        <form class="an-url"><input name="url" dir="ltr" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false" value="${esc(url)}" aria-label="${tr('Adresse de la page')}" placeholder="${tr('Adresse, par exemple localhost:5173')}"><button class="btn sm">${icon('globe')} ${tr('Ouvrir')}</button></form>
        <h4>${tr('Construites par ce projet')}</h4>${!a ? '<span class="spin"></span>' : a.projet.length ? `<ul>${a.projet.map((x, i) => `<li><div><b>${esc(x.fichier.split('/').pop())}</b><small>${mo(x.octets)} · ${I18N.date(x.le)}</small></div><button type="button" class="btn sm" data-an="essayer" data-i="${i}" ${dis}>${icon('play')} ${tr('Essayer')}</button></li>`).join('')}</ul>`
          : `<p class="fine">${tr("Aucun fichier .apk dans le dossier du projet. Seydam peut écrire l'application, mais la construire demande les outils Android de ton ordinateur.")}</p>`}
        <h4>${tr('Dans le téléphone')}</h4>${a?.installees.length ? `<ul>${a.installees.map((p) => `<li><div><b>${esc(nom(p))}</b><small dir="ltr">${esc(p)}</small></div><button type="button" class="btn sm" data-an="ouvrir" data-p="${esc(p)}" ${dis}>${tr('Ouvrir')}</button><button type="button" class="${T.aRetirer === p ? 'btn danger sm' : 'icon-btn'}" data-an="enlever" data-p="${esc(p)}" title="${tr('Retirer')}" aria-label="${tr('Retirer')}" ${dis}>${T.aRetirer === p ? tr('Confirmer') : icon('trash')}</button></li>`).join('')}</ul>` : `<p class="fine">${tr('Aucune application ajoutée.')}</p>`}
        <label class="btn sm an-fichier ${dis}">${icon('upload')} ${tr('Ajouter un fichier .apk')}<input type="file" accept=".apk" ${dis}></label>`;
    } else z.innerHTML = '';
  }
  async function lister() { const el = T.el; try { const a = await api('/api/android/applications', { json: { path: T.projet?.().path } }); if (T.el !== el) return; T.apps = a; } catch (x) { T.apps = { projet: [], installees: [] }; toast(x.message, { error: true }); } if (T.tiroir === 'apps') tiroir(); }
  async function faire(dit, fn) {
    if (T.occupe) return; T.occupe = dit; tiroir();
    try { await fn(); } catch (x) { toast(x.message, { error: true }); }
    T.occupe = ''; if (T.el) lister();
  }
  const agir = (json) => api('/api/android/application', { json });
  const change = (e) => {
    if (e.target.dataset.an === 'accord') { T.accord = e.target.checked; q('[data-an="installer"]').disabled = !T.accord; }
    const f = e.target.type === 'file' && e.target.files[0];
    if (f) faire(tr("Installation de l'application…"), () => api('/api/android/apk', { method: 'POST', body: f, headers: { 'Content-Type': 'application/octet-stream' } }));
  };
  const envoyer = (e) => { e.preventDefault(); const u = e.target.url.value.trim(); if (u) agir({ geste: 'page', url: u }).catch((x) => toast(x.message, { error: true })); };
  async function clic(e) {
    const b = e.target.closest('button[data-an]'); if (!b) return; const g = b.dataset.an, p = b.dataset.p;
    try {
      if (g === 'installer') { await api('/api/android/installer', { json: { licence: T.e.licence.date } }); suivre(); }
      else if (g === 'demarrer') { T.erreur = ''; b.disabled = true; await api('/api/android/demarrer', { method: 'POST' }); suivre(); }
      else if (g === 'revoir') suivre();
      else if (g === 'eteindre') { b.disabled = true; couper(); await api('/api/android/arreter', { method: 'POST' }); T.tiroir = ''; suivre(); }
      else if (g === 'oublier') { if (!T.aOublier) { T.aOublier = true; return accueil(); } T.aOublier = false; b.disabled = true; await api('/api/android/installer', { method: 'DELETE' }); T.accord = false; suivre(); }
      else if (g === 'tourner') dire({ t: 'tourner', v: !T.paysage });
      else if (g === 'agrandir') { T.plein = T.el.classList.toggle('plein'); b.setAttribute('aria-pressed', String(T.plein)); }
      else if (g === 'clavier') q('.an-saisie').focus();
      else if (g === 'apps' || g === 'pannes') { T.tiroir = T.tiroir === g ? '' : g; tiroir(); pannes(); if (T.tiroir === 'apps') lister(); }
      else if (g === 'vider') { dire({ t: 'vider' }); T.pannes = []; T.tiroir = ''; tiroir(); pannes(); }
      else if (g === 'corriger') T.corriger?.(T.pannes.slice(0, 60).join('\n'));
      else if (g === 'essayer') faire(tr("Installation de l'application…"), () => agir({ geste: 'projet', path: T.projet().path, fichier: T.apps.projet[+b.dataset.i].fichier }));
      else if (g === 'ouvrir') await agir({ geste: 'ouvrir', paquet: p });
      else if (g === 'enlever') { if (T.aRetirer !== p) { T.aRetirer = p; return tiroir(); } T.aRetirer = ''; faire(tr('Retrait…'), () => agir({ geste: 'enlever', paquet: p })); }
    } catch (x) { toast(x.message, { error: true }); if (!q('.an-page')) suivre(); }
  }
  window.Android = { mount, unmount, actif: () => window.Fonctions?.active('android') ?? false, get monte() { return !!T.el?.isConnected; } };
})();
