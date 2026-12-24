// Seydam AI — la voix dans tous les champs : le champ où l'on écrit montre deux boutons, « Dicter » (le texte s'écrit pendant qu'on
// parle) et « En parler » (l'assistant vocal discute, puis écrit ou corrige le champ). La zone de discussion a déjà les siens.
(() => {
  const X = { champ: null, dicte: null, boite: null };
  const TYPES = new Set(['text', 'search', '']);
  const permise = () => (window.Fonctions?.active('voix') ?? true) && !!navigator.mediaDevices?.getUserMedia;
  /** Un champ où l'on écrit des phrases : jamais un mot de passe, un code, une adresse, un chemin ni l'éditeur de code. */
  function convient(c) {
    if (!c || c.id === 'input' || c.readOnly || c.disabled || !c.matches('textarea,input') || c.closest('.xterm,.monaco-editor,.CodeMirror,.cm-editor,#assistant,[data-sans-voix]')) return false;
    if (c.tagName === 'INPUT' && !TYPES.has(c.getAttribute('type') || '')) return false;
    if (/^(false)$/.test(c.getAttribute('spellcheck') || '') || /numeric|decimal|url|email|tel/.test(c.inputMode || '') || /password|username|one-time|email|url/.test(c.autocomplete || '')) return false;
    if (/(path|dir|url|orgs|slug|token|key)$/i.test(c.id || c.name) || c.pattern || c.getAttribute('list') || /https?:|localhost|:\\|\.exe|npx /i.test(c.placeholder)) return false;
    return c.maxLength < 0 || c.maxLength >= 30;
  }
  const nomDu = (c) => (c.getAttribute('aria-label') || c.labels?.[0]?.querySelector('span')?.textContent || c.labels?.[0]?.textContent || c.placeholder || '').trim().replace(/\s+/g, ' ').slice(0, 120);

  function boite() {
    if (X.boite) return X.boite;
    const b = X.boite = document.createElement('div');
    b.className = 'cv'; b.hidden = true; b.setAttribute('role', 'group');
    b.addEventListener('pointerdown', (e) => e.preventDefault());   // le champ garde la main
    b.addEventListener('click', (e) => { const k = e.target.closest('[data-cv]')?.dataset.cv; e.stopPropagation(); if (k === 'dicter') dicter(); else if (k === 'parler') parler(); });
    return b;
  }
  function dessiner() {
    const b = boite(), on = !!X.dicte, l = on ? tr('Terminer la dictée') : tr('Dicter'), p = tr('En parler avec Seydam');
    b.setAttribute('aria-label', tr('Voix'));
    b.innerHTML = `<button type="button" data-cv="dicter" class="${on ? 'rec' : ''}" title="${esc(l)}" aria-label="${esc(l)}">${icon('mic')}</button>${on || !(window.Fonctions?.active('assistant') ?? true) ? '' : `<button type="button" data-cv="parler" title="${esc(p)}" aria-label="${esc(p)}">${icon('chat')}</button>`}`;
  }
  function montrer(c) {
    X.champ = c; const b = boite();
    (c.closest('dialog') || document.body).append(b);   // une fenêtre modale rend inerte tout ce qui n'est pas dedans
    c.classList.add('a-voix'); b.hidden = false; dessiner(); placer(); suivre();
  }
  function cacher() { if (X.dicte) return; X.champ = null; if (X.boite) X.boite.hidden = true; }
  // dans le champ, au bout de sa première ligne : la marge ajoutée au champ évite que le texte passe dessous
  function placer() {
    const c = X.champ, b = X.boite; if (!c || b.hidden) return;
    const r = c.getBoundingClientRect(), h = 28, rtl = getComputedStyle(c).direction === 'rtl', visible = document.elementsFromPoint(rtl ? r.left + 12 : r.right - 12, r.top + Math.min(r.height / 2, 20)).some((x) => x === c);
    b.style.visibility = r.width >= 150 && (visible || X.dicte) ? '' : 'hidden';
    b.style.top = `${Math.round(r.top + (r.height <= 60 ? (r.height - h) / 2 : 7))}px`;
    b.style.left = `${Math.round(rtl ? r.left + 7 : r.right - b.offsetWidth - 7 - (c.offsetWidth - c.clientWidth > 10 ? 12 : 0))}px`;
  }
  let veille = 0;
  function suivre() { clearInterval(veille); veille = setInterval(() => { if (X.champ && !X.champ.isConnected) retrouver(); if (X.champ) placer(); else clearInterval(veille); }, 150); }
  document.addEventListener('scroll', () => X.champ && placer(), { capture: true, passive: true }); window.addEventListener('resize', () => X.champ && placer());
  /** La page a été redessinée pendant qu'on parlait : le même champ, s'il existe toujours. */
  function retrouver() {
    const id = X.champ.id, n = id ? document.getElementById(id) : null;
    if (n && convient(n)) { X.champ = n; n.classList.add('a-voix'); (n.closest('dialog') || document.body).append(X.boite); } else { if (X.dicte) Voice.dicterArret(); X.dicte = null; cacher(); }
  }
  /** Comme si la personne avait tapé : la page est prévenue, la longueur permise est respectée. */
  function ecrire(c, texte, fini) {
    c.value = c.maxLength > 0 ? texte.slice(0, c.maxLength) : texte;
    c.scrollTop = c.scrollHeight;
    if (fini) { c.dispatchEvent(new Event('input', { bubbles: true })); if (c.isConnected) c.dispatchEvent(new Event('change', { bubbles: true })); }
  }
  async function dicter() {
    if (X.dicte) { Voice.dicterFin(); return; }
    if (!S.status?.voice?.installed) { toast(tr("Installe d'abord la dictée : Réglages → Voix.")); return; }
    if (Voice.VM.on || Voice.DICT.on) { toast(tr('Le micro sert déjà ailleurs.')); return; }
    const c = X.champ, base = c.value, ligne = c.tagName === 'INPUT'; if (!c) return;
    X.dicte = c; dessiner();
    const net = (t) => VoiceLogic.joinDictation(base, ligne ? t.replace(/\s+/g, ' ') : t, '');
    const texte = await Voice.dicter({ cible: 'champ', contexte: nomDu(c) + '. ' + base.slice(-300), pause: VPREF.dictPause, attente: 15, voir: (t) => { if (X.champ) ecrire(X.champ, net(t), false); } });
    const f = X.champ; X.dicte = null;
    if (f?.isConnected) { ecrire(f, texte ? net(texte) : base, !!texte); if (document.activeElement !== f && f.isConnected) f.focus({ preventScroll: true }); }
    if (X.champ) dessiner(); else cacher();
  }
  function parler() {
    const c = X.champ; if (!c) return;
    Assistant.pourChamp({ nom: nomDu(c), id: c.id, hote: c.closest('dialog'), rect: () => (c.isConnected ? c : document.getElementById(c.id))?.getBoundingClientRect(),
      lire: () => (c.isConnected ? c : document.getElementById(c.id))?.value ?? '',
      ecrire: (t) => { const f = c.isConnected ? c : c.id && document.getElementById(c.id); if (!f) return false; ecrire(f, f.tagName === 'INPUT' ? t.replace(/\s+/g, ' ') : t, true); return true; } });
  }
  document.addEventListener('focusin', (e) => { if (X.dicte || e.target.closest?.('.cv')) return; if (permise() && convient(e.target)) montrer(e.target); else cacher(); });
  document.addEventListener('focusout', () => setTimeout(() => { if (X.champ && document.activeElement !== X.champ && !X.boite.contains(document.activeElement)) cacher(); }, 120));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && X.dicte) { e.preventDefault(); e.stopImmediatePropagation(); Voice.dicterFin(); } }, true);
  window.addEventListener('seydam:lang', () => { if (X.champ) dessiner(); });
  window.ChampsVoix = { X, convient };
})();
