/* Terminal intégré (Atelier et Studio) : les shells du système hôte, en onglets, dans un panneau du bas.
   Dépend de xterm.js (window.Terminal, window.FitAddon) et des aides globales de app.js. */
(() => {
  const T = { shells: null, tabs: [], active: null, open: false, seq: 0 };
  const dock = $('#termDock');
  const H_KEY = 'seydam.termH', SH_KEY = 'seydam.shell';

  const cwd = () => (S.mode === 'studio' ? window.Studio?.cur?.path : window.dossierVu()) || '';
  const short = (p) => p ? p.split(/[\\/]/).filter(Boolean).slice(-2).join('/') : tr('dossier personnel');
  const KIND_ICON = { powershell: 'terminal', cmd: 'terminal', bash: 'terminal', wsl: 'cpu' };

  function theme() {
    const cs = getComputedStyle(document.documentElement), v = (n) => cs.getPropertyValue(n).trim();
    const dark = document.documentElement.dataset.theme === 'dark' || (document.documentElement.dataset.theme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches);
    return {
      background: v('--code-bg'), foreground: v('--code-ink'), cursor: v('--accent'), cursorAccent: v('--code-bg'),
      selectionBackground: dark ? 'rgba(245,166,35,.3)' : 'rgba(30,136,229,.22)',
      ...(dark ? {} : { black: '#1B1A2E', brightBlack: '#4A4966', white: '#a8a29e', brightWhite: '#3A3952', yellow: '#a16207', brightYellow: '#854d0e', green: '#15803d', brightGreen: '#166534', cyan: '#00838F', brightCyan: '#1565C0' }),
    };
  }

  async function loadShells(refresh = false) {
    if (T.shells && !refresh) return T.shells;
    const r = await api('/api/terminal/shells' + (refresh ? '?refresh=1' : ''));
    T.shells = r.shells;
    return T.shells;
  }

  function newTab(shellId) {
    const sh = T.shells.find((s) => s.id === shellId) || T.shells[0];
    if (!sh) { toast(tr('Aucun terminal trouvé sur ce système.'), { error: true }); return; }
    localStorage.setItem(SH_KEY, sh.id);
    const host = document.createElement('div'); host.className = 'td-term';
    $('#tdBody').appendChild(host);
    const term = new Terminal({ fontFamily: getComputedStyle(document.documentElement).getPropertyValue('--mono'), fontSize: 13, lineHeight: 1.2,
      cursorBlink: true, scrollback: 5000, allowProposedApi: false, theme: theme() });
    const fit = new FitAddon.FitAddon(); term.loadAddon(fit); term.open(host);
    const tab = { id: ++T.seq, shell: sh, path: cwd(), term, fit, host, ws: null, alive: false };
    // copier / coller comme dans un IDE : Ctrl+C copie s'il y a une sélection, Ctrl+V colle
    term.attachCustomKeyEventHandler((e) => {
      if (e.type !== 'keydown') return true;
      const k = e.key.toLowerCase();
      if (e.ctrlKey && k === 'c' && (e.shiftKey || term.hasSelection())) { navigator.clipboard.writeText(term.getSelection()); term.clearSelection(); return false; }
      if (e.ctrlKey && k === 'v') { navigator.clipboard.readText().then((t) => t && term.paste(t)); e.preventDefault(); return false; }
      if (e.ctrlKey && e.key === '`') return false;
      if (!tab.alive && e.key === 'Enter') { connect(tab); return false; }
      return true;
    });
    term.onData((d) => tab.alive && tab.ws?.readyState === 1 && tab.ws.send(JSON.stringify({ t: 'i', d })));
    term.onResize(({ cols, rows }) => tab.ws?.readyState === 1 && tab.ws.send(JSON.stringify({ t: 'r', cols, rows })));
    T.tabs.push(tab); select(tab.id);
    connect(tab);
  }

  function connect(tab) {
    try { tab.fit.fit(); } catch {}
    const q = new URLSearchParams({ shell: tab.shell.id, path: tab.path, cols: tab.term.cols, rows: tab.term.rows });
    const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/terminal/ws?${q}`);
    tab.ws = ws; tab.alive = true; renderTabs();
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if (m.t === 'o') tab.term.write(m.d);
      else if (m.t === 'err') tab.term.write(`\r\n\x1b[31m${m.d}\x1b[0m\r\n`);
      else if (m.t === 'exit') ended(tab);
    };
    ws.onclose = () => ended(tab);
  }
  function ended(tab) {
    if (!tab.alive) return;
    tab.alive = false; renderTabs();
    tab.term.write(`\r\n\x1b[90m— ${tr('terminal fermé · Entrée pour le relancer')} —\x1b[0m\r\n`);
  }

  function closeTab(id) {
    const i = T.tabs.findIndex((t) => t.id === id); if (i < 0) return;
    const [t] = T.tabs.splice(i, 1);
    t.alive = false; try { t.ws?.close(); } catch {}
    t.term.dispose(); t.host.remove();
    if (T.active === id) T.active = T.tabs[Math.min(i, T.tabs.length - 1)]?.id ?? null;
    if (!T.tabs.length) { toggle(false); return; }
    select(T.active);
  }

  function select(id) {
    T.active = id;
    for (const t of T.tabs) t.host.hidden = t.id !== id;
    renderTabs();
    const t = T.tabs.find((x) => x.id === id);
    if (t) requestAnimationFrame(() => { try { t.fit.fit(); } catch {} t.term.focus(); });
  }

  function renderTabs() {
    $('#tdTabs').innerHTML = T.tabs.map((t) => `<div class="td-tab ${t.id === T.active ? 'on' : ''} ${t.alive ? '' : 'dead'}" data-tab="${t.id}" title="${esc(t.shell.name)} — ${esc(t.path || tr('dossier personnel'))}">
      ${icon(KIND_ICON[t.shell.kind] || 'terminal')}<span>${esc(t.shell.name)}</span><small>${esc(short(t.path))}</small>
      <button type="button" class="td-x" data-close="${t.id}" aria-label="${tr('Fermer ce terminal')}">${icon('x')}</button></div>`).join('');
  }

  function renderMenu() {
    const def = localStorage.getItem(SH_KEY);
    $('#tdMenu').innerHTML = `<div class="mm-title">${tr('Ouvrir un terminal')} · ${esc(short(cwd()))}</div>` +
      T.shells.map((s) => `<button type="button" class="mm-link" data-shell="${esc(s.id)}">${icon(KIND_ICON[s.kind] || 'terminal')} ${esc(s.name)}${s.id === def ? ` <small>${tr('par défaut')}</small>` : ''}</button>`).join('') +
      `<div class="mm-sep"></div><button type="button" class="mm-link" data-shell="__refresh">${icon('refresh')} ${tr('Rechercher à nouveau')}</button>`;
  }

  async function toggle(open = !T.open) {
    T.open = open; dock.hidden = !open;
    $('#termBtn').classList.toggle('on', open); $('#termBtn').setAttribute('aria-pressed', String(open));
    if (!open) { $('#tdMenu').hidden = true; return; }
    try { await loadShells(); } catch (e) { toast(e.message, { error: true }); return; }
    if (!T.tabs.length) newTab(localStorage.getItem(SH_KEY));
    else select(T.active);
  }

  // hauteur réglable à la souris, mémorisée
  const setH = (h) => { h = Math.max(120, Math.min(h, innerHeight - 200)); dock.style.height = h + 'px'; localStorage.setItem(H_KEY, h); };
  setH(+localStorage.getItem(H_KEY) || 280);
  $('#tdGrip').addEventListener('pointerdown', (e) => {
    e.preventDefault(); const y0 = e.clientY, h0 = dock.offsetHeight; $('#tdGrip').setPointerCapture(e.pointerId);
    const mv = (ev) => setH(h0 + (y0 - ev.clientY));
    const up = () => { $('#tdGrip').removeEventListener('pointermove', mv); $('#tdGrip').removeEventListener('pointerup', up); };
    $('#tdGrip').addEventListener('pointermove', mv); $('#tdGrip').addEventListener('pointerup', up);
  });
  new ResizeObserver(() => { const t = T.tabs.find((x) => x.id === T.active); if (t && T.open) try { t.fit.fit(); } catch {} }).observe(dock);

  $('#tdTabs').addEventListener('click', (e) => {
    const c = e.target.closest('[data-close]'); if (c) { e.stopPropagation(); closeTab(+c.dataset.close); return; }
    const t = e.target.closest('[data-tab]'); if (t) select(+t.dataset.tab);
  });
  $('#tdTabs').addEventListener('auxclick', (e) => { const t = e.target.closest('[data-tab]'); if (t && e.button === 1) closeTab(+t.dataset.tab); });
  $('#tdAdd').onclick = (e) => { e.stopPropagation(); const m = $('#tdMenu'); m.hidden = !m.hidden; if (!m.hidden) renderMenu(); };
  $('#tdMenu').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-shell]'); if (!b) return; e.stopPropagation();
    if (b.dataset.shell === '__refresh') { await loadShells(true); renderMenu(); toast(tr('{n} terminaux trouvés.', { n: T.shells.length })); return; }
    $('#tdMenu').hidden = true; newTab(b.dataset.shell);
  });
  document.addEventListener('click', (e) => { if (!e.target.closest('.td-add')) $('#tdMenu').hidden = true; });
  $('#tdHide').onclick = () => toggle(false);
  $('#termBtn').onclick = () => toggle();
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.key === '`' && S.mode !== 'chat') { e.preventDefault(); toggle(); }
  });
  // thème clair / sombre : les terminaux suivent
  new MutationObserver(() => { for (const t of T.tabs) t.term.options.theme = theme(); }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { for (const t of T.tabs) t.term.options.theme = theme(); });

  window.addEventListener('seydam:lang', () => { if (T.tabs.length) renderTabs(); });
  window.Term = { toggle, get open() { return T.open; } };
})();
