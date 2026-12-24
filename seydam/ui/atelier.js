/* Atelier : deux façons de travailler, au choix et modifiables à tout moment (mode mémorisé par dossier côté serveur).
   - Guidé : le fonctionnement historique (dossier, suggestions, étapes, cartes d'accord).
   - Libre : une simple discussion sur le dossier, en autonomie : liste de tâches en direct, actions compactes,
     commandes « / » (/plan, /tests, /diff, /annuler, /effacer, /aide), « @fichier » et « !commande ».
   Utilise les fonctions globales de app.js : $, $$, api, toast, icon, esc, S, send, newChat, renderMessages, autosize, diffHTML, WS_POLICY. */
(() => {
  Object.assign(ICONS, {
    'list-check': '<path d="M11 6h10M11 12h10M11 18h10"/><path d="m3 6 1.5 1.5L7 5M3 12l1.5 1.5L7 11"/><circle cx="5" cy="18" r="1.5"/>',
    compass: '<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5z"/>',
    slash: '<path d="M16 4 8 20"/>',
    at: '<circle cx="12" cy="12" r="4"/><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8"/>',
  });
  const MODES = [['guide', 'compass', nt('Guidé'), nt("Choix du dossier, suggestions, étapes et cartes d'accord")],
    ['libre', 'chat', nt('Libre'), nt('Une simple discussion : Seydam explore, planifie, modifie, teste et itère seul')]];
  const CMDS_LOCAL = ['/diff', '/annuler', '/effacer', '/aide'];
  // mêmes commandes que modes.COMMANDS côté serveur (descriptions traduites ici)
  const CMDS = [
    { cmd: '/plan', args: nt('<demande>'), desc: nt('Établir la liste de tâches sans rien modifier, puis attendre ton feu vert') },
    { cmd: '/tests', args: '', desc: nt('Lancer les tests du projet et corriger ce qui échoue') },
    { cmd: '/diff', args: '', desc: nt('Voir toutes les modifications de cette conversation') },
    { cmd: '/annuler', args: '', desc: nt('Annuler la dernière modification de fichier') },
    { cmd: '/effacer', args: '', desc: nt("Repartir d'une conversation vide (le dossier reste ouvert)") },
    { cmd: '/aide', args: '', desc: nt('Rappeler les commandes') },
  ];
  const A = { files: null, filesFor: null, pop: null, sel: 0, plan: null };
  const libre = () => S.mode === 'atelier' && S.ws?.mode === 'libre';
  const studioLibre = () => S.mode === 'studio' && window.Studio?.cur?.meta?.mode === 'libre';

  // ── en-tête de l'Atelier : dossier, Guidé / Libre, accords ──
  const chat = $('#chat');
  chat.insertAdjacentHTML('afterbegin', '<div class="at-head" id="atHead" hidden></div>');
  $('#composer').insertAdjacentHTML('afterbegin', '<div class="at-plan" id="atPlan" hidden></div><div class="at-pop" id="atPop" role="listbox" hidden></div>');
  // l'en-tête passe sur deux lignes quand la place manque : la conversation commence toujours sous lui
  if (window.ResizeObserver) new ResizeObserver(([e]) => { if (e.contentRect.height) $('#app').style.setProperty('--at-head-h', Math.ceil(e.target.offsetHeight) + 'px'); }).observe($('#atHead'));
  function renderHead() {
    const ws = S.ws, h = $('#atHead');
    const on = S.mode === 'atelier' && !!ws;
    h.hidden = !on; $('#app').classList.toggle('at-has-head', on); $('#app').classList.toggle('at-libre', on && ws.mode === 'libre');
    if (!on) return;
    const pol = WS_POLICY.find(([k]) => k === ws.policy) || WS_POLICY[0];
    const tous = dossiersOuverts(), vu = dossierVu();
    h.innerHTML = `<div class="at-folders" role="group" aria-label="${esc(tr('Dossiers ouverts'))}">${tous.length > 1
      ? tous.map((f, i) => `<span class="at-folder${f.path === vu ? ' on' : ''}" title="${esc(f.path)}"><button type="button" data-at-vue="${esc(f.path)}" aria-pressed="${f.path === vu}">${icon('folder')}<b>${esc(f.name)}</b></button>${i ? `<button type="button" class="at-x" data-at-x="${esc(f.path)}" aria-label="${esc(tr('Fermer {name}', { name: f.name }))}">${icon('x')}</button>` : ''}</span>`).join('')
      : `<button type="button" class="at-folder" data-at="folder" title="${esc(ws.path)}">${icon('folder')}<b>${esc(ws.name)}</b></button>`}
      <button type="button" class="at-plus" data-at="plus" title="${esc(tr('Ouvrir un dossier de plus…'))}" aria-label="${esc(tr('Ouvrir un dossier de plus…'))}">${icon('plus')}</button></div>
      <div class="at-seg" role="radiogroup" aria-label="${esc(tr('Façon de travailler'))}">${MODES.map(([k, ic, l, d]) => `<button type="button" role="radio" aria-checked="${ws.mode === k}" class="${ws.mode === k ? 'on' : ''}" data-at-mode="${k}" title="${esc(tr(d))}">${icon(ic)}<span>${tr(l)}</span></button>`).join('')}</div>
      <label class="at-pol" title="${esc(tr(pol[2]))}">${icon('shield')}<select data-at="policy" aria-label="${esc(tr("Niveau d'accord"))}">${WS_POLICY.map(([k, t]) => `<option value="${k}" ${ws.policy === k ? 'selected' : ''}>${esc(tr(t))}</option>`).join('')}</select></label>
      ${ws.mode === 'libre' ? `<span class="at-tip">${icon('slash')} ${tr('commandes')} · <b>@</b> ${tr('fichier')} · <b>!</b> ${tr('commande')}</span>` : ''}`;
  }
  function placeholder() {
    if (S.mode !== 'atelier' || !S.ws) return;
    $('#input').placeholder = S.ws.mode === 'libre' ? tr('Discute avec Seydam de « {name} »… ( / commandes · @ fichier · ! commande )', { name: S.ws.name }) : tr('Que dois-je faire dans « {name} » ?', { name: S.ws.name });
  }
  async function setAtelierMode(mode) {
    const ws = S.ws; if (!ws || ws.mode === mode) return;
    try {
      const r = await api('/api/atelier/mode', { json: { path: ws.path, mode } });
      ws.mode = r.mode; ws.tests = r.tests;
      renderHead(); placeholder();
      if (!S.conv?.messages?.length) renderMessages();
      toast(mode === 'libre' ? tr('Mode libre : discute, Seydam planifie et itère seul. Tape / pour les commandes.') : tr("Mode guidé : suggestions, étapes et cartes d'accord."));
    } catch (e) { toast(e.message, { error: true }); }
  }
  $('#atHead').addEventListener('click', (e) => {
    const m = e.target.closest('[data-at-mode]'); if (m) { setAtelierMode(m.dataset.atMode); return; }
    const x = e.target.closest('[data-at-x]'); if (x) { fermerDossier(x.dataset.atX); return; }
    const v = e.target.closest('[data-at-vue]'); if (v) { voirDossier(v.dataset.atVue); return; }
    const plus = e.target.closest('[data-at="plus"]'); if (plus) { e.stopPropagation(); pickFolder(plus, true); return; }
    if (e.target.closest('[data-at="folder"]')) { e.stopPropagation(); toggleWsMenu(true); }
  });
  $('#atHead').addEventListener('change', (e) => {
    if (e.target.dataset.at === 'policy' && S.ws) { S.ws.policy = e.target.value; renderHead(); if (!S.conv?.messages?.length) renderMessages(); }
  });
  $('#atHead').addEventListener('keydown', (e) => {  // flèches dans le groupe Guidé / Libre
    const b = e.target.closest('[data-at-mode]'); if (!b || !['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    e.preventDefault(); setAtelierMode(b.dataset.atMode === 'guide' ? 'libre' : 'guide');
    setTimeout(() => $(`#atHead [data-at-mode="${S.ws?.mode}"]`)?.focus(), 50);
  });

  // ── accueil du mode libre ──
  function homeHTML(ws) {
    const cmds = CMDS.map((c) => `<button type="button" class="at-chip" data-insert="${esc(c.cmd + (c.args ? ' ' : ''))}" title="${esc(tr(c.desc))}"><code>${esc(c.cmd)}</code></button>`).join('');
    return `<div class="empty atelier at-home"><div class="logo atelier-logo">${icon('chat')}</div>
      <h2>${tr('On discute de « {name} » ?', { name: esc(ws.name) })}</h2>
      <p class="empty-sub">${tr("Décris ce que tu veux, comme à un collègue. Seydam explore le dossier, établit sa liste de tâches, modifie, lance les tests et itère jusqu'au résultat. Il ne te pose de question que si c'est nécessaire.")}</p>
      ${ws.tests ? `<small class="at-tests">${icon('check')} ${tr('Tests détectés :')} <code>${esc(ws.tests)}</code></small>` : ''}
      <div class="at-chips">${cmds}
        <button type="button" class="at-chip" data-insert="@" title="${esc(tr('Joindre le contenu d\'un fichier du dossier'))}"><code>@${esc(tr('fichier'))}</code></button>
        <button type="button" class="at-chip" data-insert="!" title="${esc(tr('Lancer toi-même une commande dans le dossier'))}"><code>!${esc(tr('commande'))}</code></button></div>
      <small class="at-hint">${esc(tr('Les niveaux d\'accord restent ceux de l\'en-tête · chaque modification est sauvegardée et annulable'))} (<code>/annuler</code>)</small></div>`;
  }
  $('#messages').addEventListener('click', (e) => {
    const b = e.target.closest('[data-insert]'); if (!b) return;
    const t = $('#input'); t.value = b.dataset.insert; autosize(); t.focus(); t.setSelectionRange(t.value.length, t.value.length); onInput();
  });

  // ── liste de tâches ──
  function planList(items) {
    return `<ol class="at-tasks">${items.map((t) => `<li class="s-${t.status}"><span class="at-box">${t.status === 'done' ? icon('check') : t.status === 'doing' ? '<span class="spin"></span>' : ''}</span><span>${esc(t.title)}</span></li>`).join('')}</ol>`;
  }
  function planHTML(m, live) {
    const items = m.plan; if (!items?.length) return '';
    const done = items.filter((t) => t.status === 'done').length;
    return `<details class="at-plan-card" ${live || done < items.length ? 'open' : ''}><summary>${icon('list-check')}<b>${tr('Liste de tâches')}</b><span class="t-sum">${done}/${items.length}</span>${CHEV()}</summary>${planList(items)}</details>`;
  }
  function onPlan(items) { A.plan = items; dock(); }
  function dock() {
    const d = $('#atPlan'), items = A.plan;
    const show = !!(S.streaming && items?.length && (libre() || studioLibre() || S.mode === 'atelier'));
    d.hidden = !show; if (!show) return;
    const done = items.filter((t) => t.status === 'done').length, cur = items.find((t) => t.status === 'doing');
    d.innerHTML = `<details ${d.querySelector('details')?.open === false ? '' : 'open'}><summary>${icon('list-check')}<b>${cur ? esc(cur.title) : done === items.length ? tr('Tout est fait') : tr('Liste de tâches')}</b><span class="t-sum">${done}/${items.length}</span>${CHEV()}</summary>${planList(items)}</details>`;
  }

  // ── actions compactes (mode libre) ──
  function stepsHTML(tools, live, toolHTML) {
    const list = tools.filter((t) => t.name !== 'plan_taches');
    if (!list.length) return '';
    return `<div class="steps at-compact">${list.map(toolHTML).join('')}</div>`;
  }

  // ── commandes « / », complétion « @ », « ! » ──
  function closePop() { $('#atPop').hidden = true; A.pop = null; }
  async function loadFiles(q) {
    if (!S.ws) return [];
    try { return (await api('/api/atelier/files', { json: { path: S.ws.path, autres: (S.ws.autres || []).map((f) => f.path), q, limit: 30 } })).files; } catch { return []; }
  }
  let fileT = 0;
  function onInput() {
    if (S.mode !== 'atelier' || !S.ws) return closePop();
    const t = $('#input'), v = t.value, pos = t.selectionStart;
    if (/^\/\S*$/.test(v) && pos === v.length) {
      const items = CMDS.filter((c) => c.cmd.startsWith(v.toLowerCase())).map((c) => ({ kind: 'cmd', value: c.cmd + (c.args ? ' ' : ''), label: c.cmd, hint: (c.args ? tr(c.args) + ' · ' : '') + tr(c.desc) }));
      return showPop(items, { start: 0, end: v.length });
    }
    if (v.startsWith('!')) return showPop([{ kind: 'info', label: '!' + tr('commande'), hint: tr("Entrée : exécutée tout de suite dans le dossier (c'est toi qui la lances, sans accord demandé)") }], null);
    const m = /(^|\s)@([^\s@]*)$/.exec(v.slice(0, pos));
    if (m) {
      const q = m[2], start = pos - q.length - 1;
      clearTimeout(fileT);
      fileT = setTimeout(async () => {
        const files = await loadFiles(q);
        if ($('#input').value.slice(0, $('#input').selectionStart) !== v.slice(0, pos)) return;  // texte changé entre-temps
        showPop(files.map((f) => ({ kind: 'file', value: '@' + f + (f.endsWith('/') ? '' : ' '), label: f, hint: f.endsWith('/') ? tr('dossier') : '' })), { start, end: pos }, q ? tr('Aucun fichier ne correspond') : tr('Dossier vide'));
      }, 120);
      return;
    }
    closePop();
  }
  function showPop(items, range, empty = '') {
    const p = $('#atPop');
    if (!items.length && !empty) return closePop();
    A.pop = { items, range }; A.sel = Math.min(A.sel, Math.max(0, items.length - 1));
    p.innerHTML = items.length ? items.map((it, i) => `<div class="at-opt ${it.kind} ${i === A.sel ? 'on' : ''}" role="option" aria-selected="${i === A.sel}" data-i="${i}">
      ${it.kind === 'file' ? icon(it.label.endsWith('/') ? 'folder' : 'file') : it.kind === 'cmd' ? icon('slash') : icon('terminal')}<b>${esc(it.label)}</b>${it.hint ? `<small>${esc(it.hint)}</small>` : ''}</div>`).join('')
      : `<div class="at-opt info"><small>${esc(empty)}</small></div>`;
    p.hidden = false;
  }
  function pick(i) {
    const it = A.pop?.items[i]; if (!it || it.kind === 'info' || !A.pop.range) return false;
    const t = $('#input'), { start, end } = A.pop.range;
    t.value = t.value.slice(0, start) + it.value + t.value.slice(end);
    const at = start + it.value.length; t.setSelectionRange(at, at); autosize(); t.focus();
    closePop(); if (it.value.endsWith('/')) onInput();
    return true;
  }
  $('#input').addEventListener('input', () => { A.sel = 0; onInput(); });
  $('#input').addEventListener('keydown', (e) => {  // capture : passe avant l'envoi sur Entrée de app.js
    if (!A.pop || $('#atPop').hidden) return;
    const n = A.pop.items.filter((x) => x.kind !== 'info').length;
    if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closePop(); return; }
    if (!n) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); e.stopImmediatePropagation(); A.sel = (A.sel + (e.key === 'ArrowDown' ? 1 : n - 1)) % n; showPop(A.pop.items, A.pop.range); return; }
    if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) {
      const it = A.pop.items[A.sel];
      // Entrée sur une commande déjà complète (ex. « /diff ») : on l'envoie directement
      if (e.key === 'Enter' && it?.kind === 'cmd' && $('#input').value.trim() === it.label && !it.value.endsWith(' ')) { closePop(); return; }
      e.preventDefault(); e.stopImmediatePropagation(); pick(A.sel);
    }
  }, true);
  $('#atPop').addEventListener('mousedown', (e) => { const o = e.target.closest('[data-i]'); if (o) { e.preventDefault(); pick(+o.dataset.i); } });
  $('#input').addEventListener('blur', () => setTimeout(closePop, 150));

  // commandes traitées dans l'interface ; /plan, /tests, @ et ! partent au serveur
  async function intercept(content) {
    const c = (content || '').trim(), low = c.toLowerCase();
    if (!c.startsWith('/') || !CMDS_LOCAL.includes(low.split(/\s/)[0])) return false;
    const clear = () => { $('#input').value = ''; autosize(); closePop(); };
    const cmd = low.split(/\s/)[0];
    if (cmd === '/effacer') { clear(); newChat(); toast(tr('Conversation vide · le dossier « {name} » reste ouvert.', { name: S.ws?.name || '' })); return true; }
    if (cmd === '/aide') { clear(); sheet(tr("Commandes de l'Atelier"), `<div class="at-cmds">${CMDS.map((x) => `<div class="at-cmd"><code>${esc(x.cmd)}${x.args ? ' ' + esc(tr(x.args)) : ''}</code><span>${esc(tr(x.desc))}</span></div>`).join('')}
      <div class="at-cmd"><code>@${esc(tr('fichier'))}</code><span>${tr("Joint le contenu d'un fichier (ou la liste d'un dossier) au message")}</span></div>
      <div class="at-cmd"><code>!${esc(tr('commande'))}</code><span>${tr('Lance la commande dans le dossier, sans passer par le modèle')}</span></div></div>`); return true; }
    if (!S.conv?.id) { toast(tr("Aucune modification pour l'instant dans cette conversation.")); clear(); return true; }
    if (cmd === '/diff') {
      clear();
      try {
        const r = await api('/api/atelier/diff', { json: { conversationId: S.conv.id } });
        sheet(tr('Modifications de la conversation · {n} en place', { n: r.active }), r.changes.length ? r.changes.map((ch) => `<details class="change${ch.undone ? ' undone' : ''}" open><summary><span class="ch-kind k-${ch.kind}">${esc(tr(ch.kind === 'create' ? 'créé' : ch.kind === 'modify' ? 'modifié' : ch.kind === 'delete' ? 'à la corbeille' : 'déplacé'))}</span><code>${esc(ch.from ? `${ch.from} → ${ch.path}` : ch.path)}</code>${ch.undone ? `<span class="tag">${tr('annulé')}</span>` : ''}</summary>
          ${ch.diff ? `<pre class="diff"><code>${diffHTML(ch.diff)}</code></pre>` : `<small class="muted">${tr('Pas de détail.')}</small>`}</details>`).join('') : `<p class="muted">${tr('Aucune modification dans cette conversation.')}</p>`);
      } catch (e) { toast(e.message, { error: true }); }
      return true;
    }
    if (cmd === '/annuler') {
      clear();
      try {
        const r = await api('/api/atelier/undo-last', { json: { conversationId: S.conv.id } });
        toast(r.message + (r.left ? ' · ' + tr('encore annulables : {n}', { n: r.left }) : ''));
        S.conv = await api('/api/conversations/' + S.conv.id); renderMessages(false);
      } catch (e) { toast(e.message, { error: true }); }
      return true;
    }
    return false;
  }
  function sheet(title, html) {
    $('#atSheet')?.remove();
    document.body.insertAdjacentHTML('beforeend', `<div class="modal at-sheet" id="atSheet"><div class="sheet" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="sheet-head"><h2>${esc(title)}</h2><button class="icon-btn" data-close aria-label="${esc(tr('Fermer'))}">${icon('x')}</button></div><div class="at-sheet-body">${html}</div></div></div>`);
    const m = $('#atSheet'); m.querySelector('[data-close]').focus();
    const close = () => { m.remove(); $('#input').focus(); };
    m.addEventListener('click', (e) => { if (e.target === m || e.target.closest('[data-close]')) close(); });
    m.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } });
  }

  // ── accroches pour app.js ──
  window.Atelier = {
    homeHTML, planHTML, intercept, onPlan,
    compact: () => libre() || studioLibre(),
    stepsHTML,
    async onWorkspace(ws) {
      if (!ws) { A.plan = null; renderHead(); dock(); return; }
      if (!ws.mode) ws.mode = 'guide';
      renderHead(); placeholder();
      try {
        const r = await api('/api/atelier/mode', { json: { path: ws.path } });
        if (S.ws !== ws) return;
        const changed = ws.mode !== r.mode; ws.mode = r.mode; ws.tests = r.tests;
        renderHead(); placeholder();
        if (changed && !S.conv?.messages?.length && S.mode === 'atelier') renderMessages();
      } catch { /* dossier refusé : déjà signalé ailleurs */ }
    },
    sync() { renderHead(); placeholder(); if (!S.streaming) { A.plan = null; dock(); } },
    mode: () => S.ws?.mode || 'guide',
  };
  window.addEventListener('seydam:lang', () => { renderHead(); placeholder(); dock(); });
  renderHead();
})();
