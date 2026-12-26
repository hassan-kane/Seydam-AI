// Seydam AI — raccourcis clavier : registre unique, aide (Ctrl+/), et raccourcis modifiables (enregistrés dans le navigateur).
// « Mod » = Ctrl sous Windows et Linux, ⌘ sous macOS.
(function () {
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform);
  const $ = (s) => document.querySelector(s);
  const typing = () => { const a = document.activeElement; return a && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)); };
  const overlayOpen = () => !$('#settings')?.hidden || !$('#kbHelp')?.hidden || !$('#svModal')?.hidden;
  const click = (sel) => () => { const el = $(sel); if (el && !el.disabled && el.offsetParent !== null) el.click(); };

  // id, combinaison par défaut, groupe, libellé, action, utilisable pendant la saisie
  const DEFS = [
    ['new', 'Mod+Shift+O', nt('Général'), nt('Nouvelle conversation'), () => newChat(), true],
    ['search', 'Mod+K', nt('Général'), nt('Rechercher dans l\'historique'), () => { if (narrow?.()) setSidebar(true); else if ($('#app').classList.contains('side-collapsed')) setSidebar(true); $('#search').focus(); $('#search').select(); }, true],
    ['sidebar', 'Mod+B', nt('Général'), nt('Afficher ou masquer la barre latérale'), () => setSidebar(narrow() ? !$('#app').classList.contains('side-open') : $('#app').classList.contains('side-collapsed')), false],
    ['settings', 'Mod+,', nt('Général'), nt('Ouvrir les réglages'), () => openSettings(), true],
    ['kits', 'Mod+Shift+K', nt('Général'), nt('Panneau des capacités'), () => setKits(!$('#app').classList.contains(midWidth() ? 'kits-float' : 'kits-open')), true],
    ['skills', 'Alt+C', nt('Général'), nt('Ouvrir les compétences'), () => (window.Savoirs?.isOpen() ? window.Savoirs.close() : window.Savoirs?.open('competences')), true],
    ['help', 'Mod+/', nt('Général'), nt('Afficher les raccourcis'), () => toggleHelp(), true],
    ['chat', 'Alt+1', nt('Modes'), nt('Discussion'), () => setMode('chat'), true],
    ['atelier', 'Alt+2', nt('Modes'), nt('Atelier'), () => { if (!$('#modeAtelier')?.hidden) setMode('atelier'); }, true],
    ['studio', 'Alt+3', nt('Modes'), nt('Studio'), () => { if (!$('#modeStudio')?.hidden) setMode('studio'); }, true],
    ['sentinelle', 'Alt+4', nt('Modes'), nt('Sentinelle'), () => { if (!$('#modeSentinelle')?.hidden) setMode('sentinelle'); }, true],
    ['terminal', 'Mod+`', nt('Modes'), nt('Terminal (Atelier et Studio)'), () => { if (S.mode !== 'chat') window.Term?.toggle?.(); }, true],
    ['focus', 'Shift+Escape', nt('Conversation'), nt('Aller au champ de saisie'), () => $('#input').focus(), true],
    ['attach', 'Mod+U', nt('Conversation'), nt('Joindre un fichier'), click('#attachBtn'), true],
    ['stop', 'Escape', nt('Conversation'), nt('Arrêter la réponse en cours'), () => arretDoux(), true],
    ['regen', 'Alt+R', nt('Conversation'), nt('Régénérer la dernière réponse'), () => { if (!S.streaming && S.conv?.messages?.at(-1)?.role === 'assistant') send({ regenerate: true }); }, true],
    ['copy', 'Mod+Shift+C', nt('Conversation'), nt('Copier la dernière réponse'), () => {
      const m = [...(S.conv?.messages || [])].reverse().find((x) => x.role === 'assistant' && x.content);
      if (m) { navigator.clipboard.writeText(splitThink(m.feedback?.correction || m.content).answer); toast(tr('Dernière réponse copiée')); }
    }, true],
    ['dictate', 'Alt+M', nt('Conversation'), nt('Dicter'), click('#micBtn'), true],
    ['voice', 'Alt+V', nt('Conversation'), nt('Mode conversation vocale'), () => startVoiceMode(), true],
    ['prev', 'Alt+ArrowUp', nt('Conversation'), nt('Conversation précédente'), () => stepConv(-1), true],
    ['next', 'Alt+ArrowDown', nt('Conversation'), nt('Conversation suivante'), () => stepConv(1), true],
  ];
  // Raccourcis réservés par le navigateur ou le système : on refuse de les réattribuer.
  const RESERVED = new Set(['Mod+W', 'Mod+T', 'Mod+N', 'Mod+Shift+N', 'Mod+Shift+T', 'Mod+Q', 'Mod+L', 'Mod+R', 'Mod+Shift+R', 'Mod+F', 'Mod+P', 'Mod+S', 'Mod+C', 'Mod+V', 'Mod+X', 'Mod+Z', 'Mod+Y', 'Mod+A', 'Alt+F4', 'F5', 'F11', 'F12']);
  const KEY = 'seydam.shortcuts';
  let custom = {}; try { custom = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { custom = {}; }
  const comboOf = (id) => custom[id] || DEFS.find((d) => d[0] === id)[1];

  function fromEvent(e) {
    const k = e.key === ' ' ? 'Space' : e.key.length === 1 ? e.key.toUpperCase() : e.key;
    if (['Control', 'Shift', 'Alt', 'Meta'].includes(k)) return '';
    const parts = [];
    if (MAC ? e.metaKey : e.ctrlKey) parts.push('Mod');
    if (e.altKey) parts.push('Alt');
    // Maj fait partie de la combinaison sauf quand elle produit elle-même le caractère (« / » sur clavier AZERTY = Maj+:)
    if (e.shiftKey && (k.length > 1 || /[A-Z0-9]/.test(k))) parts.push('Shift');
    let key = e.code === 'Backquote' ? '`' : e.code === 'Slash' || k === '/' ? '/' : e.code === 'Comma' || k === ',' ? ',' : k;
    if (/^Digit\d$/.test(e.code)) key = e.code.slice(5);
    parts.push(key);
    return parts.join('+');
  }
  // noms des touches tels qu'imprimés sur les claviers de la langue (Maj, Shift, Umschalt… ; Ctrl, Strg)
  const pretty = (c) => c.split('+').map((p) => ({ Mod: MAC ? '⌘' : tr('Ctrl'), Shift: MAC ? '⇧' : tr('Maj'), Alt: MAC ? '⌥' : 'Alt', Escape: tr('Échap'), ArrowUp: '↑', ArrowDown: '↓', Space: tr('Espace'), Enter: tr('Entrée') }[p] || p))
    .map((p) => `<kbd>${p}</kbd>`).join('<span class="kb-plus">+</span>');

  // ── Rappel des raccourcis sur les boutons : écrits en petit là où il y a la place, sinon dans l'infobulle ──
  const texte = (c) => { const d = document.createElement('i'); d.innerHTML = pretty(c); return d.textContent; };
  const BOUTONS = { new: '#newChat, #newChatTop', settings: '#settingsBtn', sidebar: '#sideOpen, #sideClose', chat: '#modeChat', atelier: '#modeAtelier', studio: '#modeStudio', sentinelle: '#modeSentinelle',
    terminal: '#termBtn', voice: '#talkBtn', stop: '#stopBtn' };
  const BULLES = { sidebar: nt('Afficher ou masquer la barre latérale'), terminal: nt('Terminal du système'), voice: nt('Discuter à voix haute'), stop: nt('Arrêter') };
  function rappeler() {
    document.querySelectorAll('[data-rac]').forEach((k) => { k.textContent = texte(comboOf(k.dataset.rac)); });
    for (const [id, sel] of Object.entries(BOUTONS)) document.querySelectorAll(sel).forEach((b) => { b.title = `${tr(BULLES[id] || DEFS.find((d) => d[0] === id)[3])} (${texte(comboOf(id))})`; });
    const m = $('#micBtn'); if (m && !m.classList.contains('rec')) m.title = `${tr("Dicter (le texte s'écrit pendant que tu parles)")} · ${texte(comboOf('dictate'))}`;
    const o = $('#ordreBtn'); if (o) o.title = `${tr('Donner un ordre')} : ${tr('« Ouvre le Studio », « rappelle-moi… »')} (${texte('Mod+Shift+Space')})`;
  }
  const garder = () => { if (Object.keys(custom).length) localStorage.setItem(KEY, JSON.stringify(custom)); else localStorage.removeItem(KEY); rappeler(); };

  function stepConv(d) {
    const items = [...document.querySelectorAll('#convList .conv')]; if (!items.length) return;
    const i = items.findIndex((x) => x.classList.contains('active'));
    const n = items[Math.max(0, Math.min(items.length - 1, (i < 0 ? (d > 0 ? -1 : items.length) : i) + d))];
    n?.click(); n?.scrollIntoView({ block: 'nearest' });
  }

  let capturing = null;
  document.addEventListener('keydown', (e) => {
    if (e.isComposing) return;
    if (capturing) { // nouvelle combinaison en cours d'enregistrement
      e.preventDefault(); e.stopPropagation();
      if (e.key === 'Escape') { capturing = null; renderHelp(); return; }
      const c = fromEvent(e); if (!c) return;
      if (RESERVED.has(c)) { toast(tr('{keys} est réservé par le navigateur.', { keys: c.replace('Mod', MAC ? '⌘' : tr('Ctrl')) }), { error: true }); return; }
      const clash = DEFS.find((d) => d[0] !== capturing && comboOf(d[0]) === c);
      if (clash) { toast(tr('Déjà utilisé par « {name} ».', { name: tr(clash[3]) }), { error: true }); return; }
      custom[capturing] = c; garder(); capturing = null; renderHelp(); return;
    }
    if (typeof VM !== 'undefined' && VM.on) return; // le mode vocal gère ses propres touches
    const c = fromEvent(e); if (!c) return;
    const d = DEFS.find((x) => comboOf(x[0]) === c); if (!d) return;
    const [id, , , , run, inInput] = d;
    // dans l'éditeur de code (Monaco), ses propres raccourcis passent avant (Ctrl+K, Ctrl+/, Alt+↑…) ; seuls les modes et le terminal restent globaux
    if (e.target.closest?.('.monaco-editor, .ide-qo, .ide-modal') && !['chat', 'atelier', 'studio', 'terminal'].includes(id)) return;
    if (id === 'stop') { if (!S.streaming || overlayOpen()) return; } // Échap ferme d'abord les fenêtres
    else if (overlayOpen() && id !== 'help' && id !== 'skills') return;
    if (typing() && !inInput) return;
    if (['Mod+B', 'Mod+I', 'Mod+U'].includes(c) && e.target.closest?.('#docPan')) return;   // gras, italique et souligné d'un document
    e.preventDefault(); e.stopPropagation();
    try { run(); } catch (err) { console.error(err); }
  }, true);

  // ── Fenêtre d'aide ──
  const box = document.createElement('div');
  box.id = 'kbHelp'; box.className = 'kb-help'; box.hidden = true; box.setAttribute('role', 'dialog'); box.setAttribute('aria-label', tr('Raccourcis clavier'));
  document.body.append(box);
  box.addEventListener('click', (e) => {
    if (e.target === box || e.target.closest('[data-kb-close]')) return toggleHelp(false);
    const r = e.target.closest('[data-kb-edit]'); if (r) { capturing = r.dataset.kbEdit; renderHelp(); return; }
    const x = e.target.closest('[data-kb-reset]'); if (x) { delete custom[x.dataset.kbReset]; garder(); renderHelp(); return; }
    if (e.target.closest('[data-kb-reset-all]')) { custom = {}; garder(); renderHelp(); }
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !box.hidden && !capturing) { e.stopPropagation(); toggleHelp(false); } }, true);
  function renderHelp() {
    const groups = [...new Set(DEFS.map((d) => d[2]))];
    box.setAttribute('aria-label', tr('Raccourcis clavier'));
    box.innerHTML = `<div class="kb-card"><div class="kb-head"><h2>${tr('Raccourcis clavier')}</h2><button class="icon-btn" data-kb-close title="${tr('Fermer (Échap)')}">${icon('x')}</button></div>
      <p class="sub">${tr('Clique sur un raccourci pour le changer, puis appuie sur la nouvelle combinaison (Échap pour annuler).')}</p>
      ${groups.map((g) => `<h3>${tr(g)}</h3><div class="kb-list">${DEFS.filter((d) => d[2] === g).map((d) => `<div class="kb-row"><span>${tr(d[3])}</span>
        <span class="kb-keys"><button class="kb-combo${capturing === d[0] ? ' rec' : ''}" data-kb-edit="${d[0]}" title="${tr('Changer')}">${capturing === d[0] ? tr('Appuie sur les touches…') : pretty(comboOf(d[0]))}</button>${custom[d[0]] ? `<button class="kb-reset" data-kb-reset="${d[0]}" title="${tr('Revenir au raccourci par défaut')}">${icon('refresh')}</button>` : ''}</span></div>`).join('')}</div>`).join('')}
      <div class="kb-foot"><span class="fine">${tr('Entrée envoie · Maj+Entrée va à la ligne')}</span>${Object.keys(custom).length ? `<button class="btn" data-kb-reset-all>${tr('Tout réinitialiser')}</button>` : ''}</div></div>`;
  }
  function toggleHelp(open = box.hidden) { capturing = null; box.hidden = !open; if (open) { renderHelp(); box.querySelector('[data-kb-close]')?.focus(); } }
  window.addEventListener('seydam:lang', () => { rappeler(); if (!box.hidden) renderHelp(); });
  rappeler();
  window.Shortcuts = { open: () => toggleHelp(true), combo: (id) => comboOf(id), pretty, texte, rappeler };
})();
