/* Seydam — Tâches programmées : liste, création, historique et notifications.
   Utilise les fonctions globales de app.js : $, $$, api, toast, icon, esc, S, openConv, hydrateIcons, ICONS, TOOL_LABEL, APPROVE_TXT. */
(() => {
  Object.assign(ICONS, {
    clock: ICONS.clock || '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    play: ICONS.play || '<path d="M7 4v16l13-8z"/>',
    pencil: ICONS.pencil || '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    trash: ICONS.trash || '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
    history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l4 2"/>',
    bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
  });
  TOOL_LABEL.programmer_tache = ['clock', 'Programmation d\'une tâche'];
  APPROVE_TXT.programmer_tache = ['clock', 'Programmer la tâche'];
  // la confirmation d'une tâche n'a pas de « toujours autoriser » ; on montre la consigne qui sera exécutée
  const baseApproval = approvalHTML;
  approvalHTML = (a) => {
    if (a.name !== 'programmer_tache') return baseApproval(a);
    const p = a.preview || {};
    return `<div class="approval" data-ap="${a.id}"><div class="ap-head"><span class="ap-ic">${icon('clock')}</span><b>Programmer la tâche</b> <code class="ap-target">${esc(p.target || '')}</code></div>
      <div class="sc-ap-prompt">${esc(p.prompt || '')}</div>
      <div class="ap-actions"><button type="button" class="btn primary" data-ok="1">Programmer</button><button type="button" class="btn ghost" data-ok="0">Annuler</button></div></div>`;
  };

  const SC = { tasks: [], state: {}, view: 'list', edit: null, seq: null, unread: 0, previewT: 0, models: [] };
  const DAYS = ['L', 'M', 'M', 'J', 'V', 'S', 'D'];
  const DAY_NAMES = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];
  const STATUS = { 'réussie': 'ok', 'échouée': 'err', 'ignorée': 'skip' };

  // ── Entrée dans la barre latérale et fenêtre ───────────────────────────────
  const btn = document.createElement('button');
  btn.className = 'side-item'; btn.id = 'schedBtn'; btn.title = 'Tâches programmées';
  btn.innerHTML = `${icon('clock')}<span>Tâches programmées</span><span class="sc-badge" id="scBadge" hidden></span>`;
  ($('#kitsSideBtn') || $('.side-foot').firstChild).before(btn);
  btn.onclick = () => open();

  const modal = document.createElement('div');
  modal.className = 'modal'; modal.id = 'schedModal'; modal.hidden = true;
  modal.innerHTML = `<div class="sheet sc-sheet" role="dialog" aria-modal="true" aria-labelledby="scTitle">
    <div class="sheet-head"><h2 id="scTitle">Tâches programmées</h2>
      <div class="sc-head-acts"><button class="btn" id="scNotif" hidden>${icon('bell')}<span>Notifications</span></button>
      <button class="btn primary" id="scNew">${icon('plus')}<span>Nouvelle tâche</span></button>
      <button class="icon-btn" data-sc-close aria-label="Fermer">${icon('x')}</button></div></div>
    <div class="sc-body" id="scBody"></div></div>`;
  document.body.append(modal);
  modal.addEventListener('click', (e) => { if (e.target === modal || e.target.closest('[data-sc-close]')) close(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !modal.hidden) close(); });
  $('#scNew').onclick = () => { SC.edit = null; SC.view = 'form'; render(); };
  const notifBtn = $('#scNotif');
  if ('Notification' in window && Notification.permission === 'default') notifBtn.hidden = false;
  notifBtn.onclick = async () => { const p = await Notification.requestPermission(); notifBtn.hidden = p !== 'default'; if (p === 'granted') toast('Notifications du navigateur activées.'); };

  async function open() {
    modal.hidden = false; SC.view = 'list'; SC.unread = 0; badge();
    await load(); render();
  }
  function close() { modal.hidden = true; }
  async function load() {
    const r = await api('/api/schedule'); SC.tasks = r.tasks; SC.state = r.state;
    SC.models = (S.status?.models || []).map((m) => ({ id: m.id, name: m.name }));
  }

  // ── Format ─────────────────────────────────────────────────────────────────
  const pad = (n) => String(n).padStart(2, '0');
  function when(ts) {
    if (!ts) return '';
    const d = new Date(ts * 1000), now = new Date(), t = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
    const diff = Math.round((day(d) - day(now)) / 86400000);
    if (diff === 0) return `aujourd'hui ${t}`;
    if (diff === 1) return `demain ${t}`;
    if (diff === -1) return `hier ${t}`;
    if (diff > 1 && diff < 7) return `${DAY_NAMES[(d.getDay() + 6) % 7]} ${t}`;
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}${d.getFullYear() !== now.getFullYear() ? '/' + d.getFullYear() : ''} ${t}`;
  }
  const dur = (s) => (s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${pad(Math.round(s % 60))}`);
  const pill = (st) => st ? `<span class="sc-pill ${STATUS[st] || ''}">${esc(st)}</span>` : '';

  // ── Vues ───────────────────────────────────────────────────────────────────
  function render() {
    const body = $('#scBody');
    $('#scNew').hidden = SC.view !== 'list';
    if (SC.view === 'form') return renderForm(body);
    if (SC.view === 'history') return renderHistory(body);
    if (!SC.tasks.length) {
      body.innerHTML = `<div class="sc-empty">${icon('clock')}<h3>Aucune tâche programmée</h3>
        <p>Demande à Seydam de travailler pour toi à heure fixe : un résumé chaque matin, une veille sur un sujet, un rapport chaque lundi…
        Tu peux aussi le demander directement dans la discussion : « tous les jours à 8 h, fais-moi un point sur… ».</p>
        <button class="btn primary" id="scNew2">${icon('plus')}<span>Créer une tâche</span></button>
        <p class="sc-note">Les tâches s'exécutent quand Seydam est lancé.</p></div>`;
      $('#scNew2').onclick = () => { SC.edit = null; SC.view = 'form'; render(); };
      return;
    }
    body.innerHTML = `<div class="sc-list">${SC.tasks.map(rowHTML).join('')}</div><p class="sc-note">Les tâches s'exécutent quand Seydam est lancé ; une tâche attend que tu aies fini d'utiliser le modèle.</p>`;
    $$('.sc-row', body).forEach((row) => {
      const t = SC.tasks.find((x) => x.id === row.dataset.id);
      row.querySelector('[data-act="toggle"]').onchange = async (e) => { await save(t.id, { enabled: e.target.checked }); };
      row.querySelector('[data-act="run"]').onclick = async () => {
        const r = await api(`/api/schedule/${t.id}/run`, { method: 'POST' }).catch((e) => toast(e.message, { error: true }));
        if (r) toast(r.queued ? `« ${t.name} » lancée : le résultat arrive dans une conversation dédiée.` : `« ${t.name} » est déjà en cours ou en attente.`);
        await load(); render();
      };
      row.querySelector('[data-act="edit"]').onclick = () => { SC.edit = t; SC.view = 'form'; render(); };
      row.querySelector('[data-act="hist"]').onclick = () => { SC.edit = t; SC.view = 'history'; render(); };
      row.querySelector('[data-act="del"]').onclick = async () => {
        if (!confirm(`Supprimer la tâche « ${t.name} » ? Les conversations déjà produites sont gardées.`)) return;
        await api(`/api/schedule/${t.id}`, { method: 'DELETE' }); await load(); render();
      };
    });
  }
  function rowHTML(t) {
    const running = SC.state.running === t.id, queued = (SC.state.queued || []).includes(t.id);
    const next = !t.enabled ? 'En pause' : running ? 'En cours…' : queued ? 'En attente du moteur…' : t.nextRun ? `Prochaine : ${when(t.nextRun)}`
      : t.schedule.type === 'startup' ? 'Au prochain démarrage' : 'Terminée';
    const last = t.lastRun ? `${pill(t.lastRun.status)} <small>${when(t.lastRun.ts)}</small>` : '<small>jamais exécutée</small>';
    const where = t.mode === 'atelier' ? `<span class="tag-s">Atelier · ${esc((t.workspace || '').split(/[\\/]/).pop())}</span>` : '';
    return `<div class="sc-row${t.enabled ? '' : ' off'}" data-id="${t.id}">
      <label class="switch" title="${t.enabled ? 'Mettre en pause' : 'Activer'}"><input type="checkbox" data-act="toggle" ${t.enabled ? 'checked' : ''}><i></i></label>
      <div class="grow"><b>${esc(t.name)}</b>${where}<small>${esc(t.description)} · <span class="${running ? 'sc-live' : ''}">${next}</span></small></div>
      <div class="sc-last">${last}</div>
      <div class="sc-acts">
        <button class="icon-btn" data-act="run" title="Exécuter maintenant" aria-label="Exécuter maintenant">${icon('play')}</button>
        <button class="icon-btn" data-act="hist" title="Historique" aria-label="Historique">${icon('history')}</button>
        <button class="icon-btn" data-act="edit" title="Modifier" aria-label="Modifier">${icon('pencil')}</button>
        <button class="icon-btn" data-act="del" title="Supprimer" aria-label="Supprimer">${icon('trash')}</button></div></div>`;
  }

  function renderHistory(body) {
    const t = SC.edit;
    body.innerHTML = `<div class="sc-back"><button class="btn ghost" id="scBack">← Retour</button><b>${esc(t.name)}</b><span class="sub">${esc(t.description)}</span></div><div class="sc-hist" id="scHist"><p class="sub">Chargement…</p></div>`;
    $('#scBack').onclick = () => { SC.view = 'list'; render(); };
    api(`/api/schedule/${t.id}/history`).then(({ history }) => {
      $('#scHist').innerHTML = history.length ? history.map((h) => `<div class="sc-h">
        <div class="sc-h-top">${pill(h.status)}<b>${when(h.ts)}</b><small>${h.durationS ? dur(h.durationS) : ''}${h.reason ? ' · ' + esc(h.reason) : ''}${h.model ? ' · ' + esc(h.model) : ''}</small>
        ${h.convId ? `<button class="btn" data-conv="${h.convId}">Ouvrir le résultat</button>` : ''}</div>
        ${h.excerpt ? `<div class="sc-h-txt">${esc(h.excerpt)}</div>` : ''}</div>`).join('') : '<p class="sub">Aucune exécution pour l\'instant.</p>';
      $$('[data-conv]', $('#scHist')).forEach((b) => (b.onclick = async () => {
        try { close(); await openConv(b.dataset.conv); } catch (e) { toast('Conversation introuvable (supprimée ?)', { error: true }); }
      }));
    });
  }

  function renderForm(body) {
    const t = SC.edit || { name: '', prompt: '', schedule: { type: 'daily', time: '08:00' }, mode: 'chat', policy: 'readonly', model: 'auto', web: false, catchup: 'once', timeoutMin: 30, enabled: true };
    const s = t.schedule;
    const now = new Date(Date.now() + 3600e3);
    const localAt = s.at || `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:00`;
    body.innerHTML = `<form class="sc-form" id="scForm" novalidate>
      <div class="sc-back"><button type="button" class="btn ghost" id="scBack">← Retour</button><b>${SC.edit ? 'Modifier la tâche' : 'Nouvelle tâche'}</b></div>
      <label class="sc-lbl">Nom<input id="scName" maxlength="80" required value="${esc(t.name)}" placeholder="Ex. Point du matin"></label>
      <label class="sc-lbl">Consigne<textarea id="scPrompt" rows="4" maxlength="8000" required placeholder="Ce que Seydam doit faire, comme si tu lui écrivais : « Résume les nouveautés sur… en 5 points, avec les sources. »">${esc(t.prompt)}</textarea></label>
      <div class="sc-lbl">Quand
        <div class="sc-when">
          <select id="scType">
            <option value="once">Une fois</option><option value="interval">Toutes les…</option><option value="daily">Chaque jour</option>
            <option value="weekly">Certains jours de la semaine</option><option value="cron">Avancé (expression cron)</option><option value="startup">Au démarrage de Seydam</option></select>
          <span data-for="once"><input type="datetime-local" id="scAt" value="${esc(localAt)}"></span>
          <span data-for="interval"><input type="number" id="scEvery" min="1" value="${s.every || 1}" style="width:80px"><select id="scUnit"><option value="hours">heure(s)</option><option value="minutes">minute(s)</option></select></span>
          <span data-for="daily weekly"><input type="time" id="scTime" value="${esc(s.time || '08:00')}"></span>
          <span data-for="cron"><input id="scCron" value="${esc(s.expr || '0 8 * * 1-5')}" placeholder="min heure jour mois jour-semaine" spellcheck="false"></span>
        </div>
        <div class="sc-days" data-for="weekly">${DAYS.map((d, i) => `<button type="button" class="sc-day${(s.days || [0, 1, 2, 3, 4]).includes(i) ? ' on' : ''}" data-day="${i}" title="${DAY_NAMES[i]}">${d}</button>`).join('')}</div>
        <div class="sc-cron-help" data-for="cron">5 champs : minute (0-59), heure (0-23), jour du mois (1-31), mois (1-12), jour de la semaine (0-7, 0 et 7 = dimanche). Ex. « 30 7 * * 1-5 » = du lundi au vendredi à 07:30 ; « 0 */2 * * * » = toutes les 2 heures.</div>
        <div class="sc-preview" id="scPreview"></div>
      </div>
      <div class="sc-grid">
        <label class="sc-lbl">Où<select id="scMode"><option value="chat">Discussion</option><option value="atelier">Atelier (dans un dossier)</option></select></label>
        <label class="sc-lbl">Modèle<select id="scModel"><option value="auto">Automatique</option>${SC.models.map((m) => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join('')}</select></label>
      </div>
      <div class="sc-atelier" data-mode="atelier">
        <label class="sc-lbl">Dossier de travail<span class="sc-path"><input id="scWs" value="${esc(t.workspace || '')}" placeholder="Chemin du dossier"><button type="button" class="btn" id="scPick">Choisir…</button></span></label>
        <label class="sc-lbl">Ce que la tâche peut faire seule<select id="scPolicy">
          <option value="readonly">Lire uniquement (recommandé)</option><option value="edits">Lire et modifier les fichiers</option><option value="all">Tout, y compris exécuter des commandes</option></select></label>
        <p class="sc-warn" id="scPolWarn" hidden>Personne ne sera là pour approuver : la tâche agira seule dans ce dossier. N'autorise que ce qui est nécessaire.</p>
      </div>
      <div class="sc-grid">
        <label class="sc-lbl">Si Seydam était arrêté à l'heure prévue<select id="scCatch"><option value="once">Exécuter une fois au redémarrage</option><option value="skip">Ignorer cette exécution</option></select></label>
        <label class="sc-lbl">Durée maximale (minutes)<input type="number" id="scTimeout" min="1" max="240" value="${t.timeoutMin || 30}"></label>
      </div>
      <label class="switch-row"><span class="switch"><input type="checkbox" id="scWeb" ${t.web ? 'checked' : ''}><i></i></span>Autoriser la recherche web</label>
      <p class="sc-err" id="scErr" hidden></p>
      <div class="sc-foot"><button type="button" class="btn ghost" id="scCancel">Annuler</button><button type="submit" class="btn primary">${SC.edit ? 'Enregistrer' : 'Programmer'}</button></div>
    </form>`;
    const f = $('#scForm');
    $('#scType').value = s.type; $('#scUnit').value = s.unit || 'hours'; $('#scMode').value = t.mode || 'chat';
    $('#scModel').value = SC.models.some((m) => m.id === t.model) ? t.model : 'auto';
    $('#scPolicy').value = t.policy || 'readonly'; $('#scCatch').value = t.catchup || 'once';
    const sync = () => {
      const ty = $('#scType').value;
      $$('[data-for]', f).forEach((el) => (el.hidden = !el.dataset.for.split(' ').includes(ty)));
      $$('[data-mode]', f).forEach((el) => (el.hidden = $('#scMode').value !== el.dataset.mode));
      $('#scPolWarn').hidden = $('#scPolicy').value === 'readonly';
      clearTimeout(SC.previewT); SC.previewT = setTimeout(preview, 250);
    };
    f.addEventListener('input', sync); f.addEventListener('change', sync);
    $$('.sc-day', f).forEach((b) => (b.onclick = () => { b.classList.toggle('on'); sync(); }));
    $('#scBack').onclick = $('#scCancel').onclick = () => { SC.view = 'list'; render(); };
    $('#scPick').onclick = async () => {
      try { const r = await api('/api/workspace/pick', { json: { initial: $('#scWs').value || null } }); if (r.path) { $('#scWs').value = r.path; sync(); } }
      catch (e) { toast(e.message, { error: true }); }
    };
    f.onsubmit = async (e) => {
      e.preventDefault();
      const data = { name: $('#scName').value, prompt: $('#scPrompt').value, schedule: readSchedule(), mode: $('#scMode').value,
        workspace: $('#scMode').value === 'atelier' ? $('#scWs').value : null, policy: $('#scPolicy').value, model: $('#scModel').value,
        web: $('#scWeb').checked, catchup: $('#scCatch').value, timeoutMin: +$('#scTimeout').value || 30 };
      try {
        SC.edit ? await api(`/api/schedule/${SC.edit.id}`, { method: 'PUT', json: data }) : await api('/api/schedule', { json: data });
        toast(SC.edit ? 'Tâche mise à jour.' : 'Tâche programmée.');
        SC.view = 'list'; await load(); render();
      } catch (err) { showErr(err.message); }
    };
    sync(); $('#scName').focus();
  }
  function readSchedule() {
    const ty = $('#scType').value;
    if (ty === 'once') return { type: 'once', at: $('#scAt').value };
    if (ty === 'interval') return { type: 'interval', every: +$('#scEvery').value, unit: $('#scUnit').value };
    if (ty === 'daily') return { type: 'daily', time: $('#scTime').value };
    if (ty === 'weekly') return { type: 'weekly', days: $$('.sc-day.on').map((b) => +b.dataset.day), time: $('#scTime').value };
    if (ty === 'cron') return { type: 'cron', expr: $('#scCron').value };
    return { type: 'startup' };
  }
  function showErr(msg) { const el = $('#scErr'); if (!el) return; el.textContent = msg ? msg.charAt(0).toUpperCase() + msg.slice(1) + '.' : ''; el.hidden = !msg; }
  async function preview() {
    const box = $('#scPreview'); if (!box) return;
    try {
      const r = await api('/api/schedule/preview', { json: { schedule: readSchedule() } });
      showErr('');
      box.innerHTML = `<b>${esc(r.description)}</b>` + (r.next.length ? `<span>Prochaines exécutions : ${r.next.map(when).map(esc).join(' · ')}</span>`
        : r.schedule.type === 'startup' ? '<span>À chaque lancement de Seydam.</span>' : '<span>Aucune exécution à venir.</span>');
      box.classList.remove('bad');
    } catch (e) { box.innerHTML = `<span>${esc(e.message)}</span>`; box.classList.add('bad'); }
  }
  async function save(id, patch) {
    try { await api(`/api/schedule/${id}`, { method: 'PUT', json: patch }); } catch (e) { toast(e.message, { error: true }); }
    await load(); render();
  }

  // ── Notifications ──────────────────────────────────────────────────────────
  function badge() { const b = $('#scBadge'); b.hidden = !SC.unread; b.textContent = SC.unread > 9 ? '9+' : SC.unread; }
  async function poll() {
    try {
      const r = await api('/api/schedule/feed?after=' + (SC.seq ?? 0));
      if (SC.seq === null) { SC.seq = r.seq; return; } // premier passage : pas de notification pour le passé
      SC.seq = r.seq;
      for (const it of r.items) {
        const txt = `Tâche « ${it.name} » : ${it.status}`;
        toast(txt, { error: it.status === 'échouée', ms: 6000 });
        if (modal.hidden) SC.unread++;
        if ('Notification' in window && Notification.permission === 'granted' && document.hidden) {
          const n = new Notification('Seydam AI — ' + txt, { body: it.text || '', icon: '/ui/brand/favicon-32.png', tag: 'seydam-' + it.taskId });
          n.onclick = () => { window.focus(); if (it.convId) openConv(it.convId).catch(() => {}); n.close(); };
        }
        if (it.convId && S.convs) loadConvs?.();
      }
      badge();
      if (!modal.hidden && r.items.length && SC.view === 'list') { await load(); render(); }
      else if (!modal.hidden && SC.view === 'list' && JSON.stringify(r.state) !== JSON.stringify(SC.state)) { SC.state = r.state; render(); }
    } catch { /* serveur en redémarrage : on réessaie plus tard */ }
  }
  poll(); setInterval(poll, 10000);

  window.Schedule = { open, refresh: async () => { await load(); if (!modal.hidden) render(); } };
})();
