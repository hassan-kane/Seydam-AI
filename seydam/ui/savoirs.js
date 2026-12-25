/* Seydam — Savoirs : Compétences (« @nom », évaluation), Connaissances (encyclopédie hors ligne .zim, collections de documents)
   et Kits installables (.seydamkit : import avec aperçu et accord, export, désinstallation).
   Utilise les fonctions globales de app.js : $, $$, api, toast, icon, esc, fmtSize, fmtGB, S, ICONS, TOOL_LABEL, openSettings, autosize. */
(() => {
  Object.assign(ICONS, {
    package: '<path d="m7.5 4.27 9 5.15"/><path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
    target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5M2 12l10 5 10-5"/>',
    pause: '<path d="M8 5v14M16 5v14"/>',
    'external': '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  });
  TOOL_LABEL.search_knowledge = ['book', nt("Recherche dans l'encyclopédie")];

  const V = { tab: 'competences', view: 'list', skills: [], tools: {}, criteria: {}, know: null, kits: null, mcp: [], draft: null, learned: [],
    evalRun: null, preview: null, pollT: 0, uninstall: null, openColl: null, zimSearch: null, remote: null };
  const TABS = [['competences', 'sparkles', nt('Compétences')], ['connaissances', 'book', nt('Connaissances')], ['kits', 'package', nt('Kits')], ['progres', 'grad', nt('Progrès')]];
  // « 3 fichiers » : formes plurielles de chaque langue (catalogues), le mot français sert de repère
  const PL = { fichier: nt('{n} fichiers'), exemple: nt('{n} exemples'), test: nt('{n} tests'), correction: nt('{n} corrections'), source: nt('{n} sources'),
    article: nt('{n} articles'), 'compétence': nt('{n} compétences'), collection: nt('{n} collections'), 'outil connecté': nt('{n} outils connectés'), paquet: nt('{n} paquets') };
  // libellés donnés par le serveur (skills.py, kitpkg.py, knowledge.py), traduits à l'affichage
  [nt('Dictionnaire'), nt('Voyage'), nt('Manuels'), nt('Médecine'), nt('Questions-réponses'), nt('Documentation'), nt('contient'), nt('ne contient pas'), nt('expression régulière'), nt('cite une source'), nt('jugé par le modèle'), nt('Recherche web'), nt('Documents'), nt('Encyclopédie'), nt('Code'), nt('Données'), nt('Mémoire'), nt('Outils connectés'),
    nt('Kit non signé : son origine ne peut pas être vérifiée.'), nt("Signé par un éditeur que tu n'as pas encore marqué comme de confiance."), nt('Ce kit propose de changer les capacités activées.'),
    nt('Ce kit ajoute des outils connectés qui lancent des programmes ou appellent des services : ils ne seront ajoutés que si tu les coches.'),
    nt("Ce kit contient des applications que l'équipe de Seydam n'a pas validées : il ne peut pas être installé.")];
  const plural = (n, w) => (PL[w] ? tr(PL[w], { n }) : `${n} ${w}${n > 1 ? 's' : ''}`);
  const size = (b) => (!b ? '' : b < 1048576 ? fmtSize(b) : fmtGB(b));
  const host = (u) => { try { return new URL(u).hostname; } catch (e) { return ''; } };
  // outils connectés, paquets et capacités : mêmes permissions que le serveur (savoirs_web._kit_admin)
  const isAdmin = () => !S.status?.user || ['outils.admin', 'reglages.admin', 'savoirs.admin'].every((p) => (S.status.user.perms || []).includes(p));
  const err = (e) => toast(e.message || String(e), { error: true });

  // ── Entrées de la barre latérale et fenêtre ────────────────────────────────
  const side = (id, ic, label, tab) => {
    const b = document.createElement('button');
    b.className = 'side-item'; b.id = id; b.innerHTML = `${icon(ic)}<span>${tr(label)}</span>`; b.dataset.label = label; b.onclick = () => open(tab);
    return b;
  };
  ($('#schedBtn') || $('#settingsBtn')).before(side('skillsBtn', 'sparkles', nt('Compétences'), 'competences'), side('knowBtn', 'book', nt('Connaissances'), 'connaissances'));

  const modal = document.createElement('div');
  modal.className = 'modal'; modal.id = 'svModal'; modal.hidden = true;
  modal.innerHTML = `<div class="sheet sv-sheet" role="dialog" aria-modal="true" aria-labelledby="svTitle">
    <div class="sheet-head"><h2 id="svTitle">${tr('Savoirs')}</h2><button class="icon-btn" data-sv-close aria-label="${tr('Fermer')}">${icon('x')}</button></div>
    <div class="sheet-body"><nav class="tabs" id="svTabs" aria-label="${tr('Savoirs')}">${TABS.map(([id, ic, l]) => `<button data-tab="${id}">${icon(ic)}<span>${tr(l)}</span></button>`).join('')}</nav>
    <div class="tab-body sv-body" id="svBody"></div></div></div>`;
  document.body.append(modal);
  modal.addEventListener('click', (e) => {
    if (e.target === modal || e.target.closest('[data-sv-close]')) return close();
    const t = e.target.closest('[data-tab]'); if (t) { V.view = 'list'; show(t.dataset.tab); }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || modal.hidden || $('.g-modal')) return;
    e.stopPropagation();
    if (V.view !== 'list' && !V.evalRun) { V.view = 'list'; render(); } else close();
  }, true);
  // lien « installer un paquet » du panneau des capacités
  $('#kitList')?.addEventListener('click', (e) => { const a = e.target.closest('[data-savoirs]'); if (a) { e.preventDefault(); open(a.dataset.savoirs); } });

  async function open(tab = 'competences', view = 'list') {
    modal.hidden = false; V.view = view;
    $('#svTabs [data-tab="progres"]').hidden = !(window.Fonctions?.active('progres') ?? true);
    await show(tab);
  }
  function close() { modal.hidden = true; clearTimeout(V.pollT); V.preview = null; refreshStatus?.(); }
  async function show(tab) {
    V.tab = tab;
    $$('#svTabs [data-tab]').forEach((b) => b.classList.toggle('on', b.dataset.tab === tab));
    $('#svTabs .on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    $('#svTitle').textContent = tr(TABS.find((t) => t[0] === tab)[2]);
    try { await load(tab); } catch (e) { err(e); }
    render();
  }
  async function load(tab) {
    if (tab === 'competences' || tab === 'kits') {
      const r = await api('/api/skills'); V.skills = r.skills; V.tools = r.tools; V.criteria = r.criteria; Mention.set(r.skills);
    }
    if (tab === 'connaissances' || tab === 'kits' || V.view === 'form') V.know = await api('/api/knowledge');
    if (tab === 'kits') [V.kits] = await Promise.all([api('/api/kit-packages'), window.Plugins?.charger()]);
    if ((tab === 'kits' || V.view === 'form') && isAdmin()) V.mcp = await api('/api/mcp').then((r) => r.sources).catch(() => []);
  }
  function render() {
    const body = $('#svBody');
    if (V.tab === 'competences') {
      if (V.view === 'form') return renderForm(body);
      if (V.view === 'eval') return renderEval(body);
      return renderSkills(body);
    }
    if (V.tab === 'connaissances') return renderKnowledge(body);
    if (V.tab === 'progres') return window.Progres.rendre(body);
    return renderKits(body);
  }

  // ── Compétences : liste ────────────────────────────────────────────────────
  function scorePill(s) {
    const e = s.lastEval; if (!e) return `<span class="sv-pill">${tr('non évaluée')}</span>`;
    const cls = e.score >= 80 ? 'ok' : e.score >= 50 ? 'mid' : 'bad';
    return `<span class="sv-pill ${cls}" title="${tr('{passed}/{total} tests réussis', { passed: e.passed, total: e.total })}">${e.score} %</span>`;
  }
  function renderSkills(body) {
    const list = V.skills;
    body.innerHTML = `<div class="sv-head"><div><h3>${tr('Compétences')}</h3>
      <p class="sub">${tr("Un savoir-faire décrit : consignes, exemples, sources et outils autorisés. Appelle-la dans la discussion avec {mention} ; Seydam peut aussi la choisir d'office quand elle est clairement pertinente. Elle progresse par ses exemples, tes corrections et ses tests, sans réentraîner le modèle.", { mention: '<code>@nom</code>' })}</p></div>
      <button class="btn primary" data-a="new">${icon('plus')}<span>${tr('Nouvelle compétence')}</span></button></div>
      ${list.length ? `<div class="sv-cards">${list.map(cardHTML).join('')}</div>` : `<div class="sv-empty">${icon('sparkles')}<h4>${tr("Aucune compétence pour l'instant")}</h4>
        <p>${tr('Par exemple : « Rédacteur juridique » qui suit ton modèle de courrier, « Analyste » qui répond toujours avec un tableau, ou « Support » nourri de ta documentation produit.')}</p></div>`}`;
    body.onclick = async (e) => {
      const b = e.target.closest('[data-a]'); if (!b) return;
      const s = V.skills.find((x) => x.id === b.closest('[data-id]')?.dataset.id);
      if (b.dataset.a === 'new') return edit(null);
      if (b.dataset.a === 'use') { close(); const i = $('#input'); i.value = `@${s.slug} ` + i.value.replace(/^@[\w-]+\s*/, ''); autosize(); i.focus(); return; }
      if (b.dataset.a === 'edit') return edit(s);
      if (b.dataset.a === 'dup') return edit({ ...s, id: null, name: tr('{name} (copie)', { name: s.name }), slug: '', mine: true });
      if (b.dataset.a === 'eval') return startEval(s);
      if (b.dataset.a === 'del') {
        if (!confirm(tr('Supprimer la compétence « {name} » ? Ses consignes, exemples et tests seront effacés.', { name: s.name }))) return;
        await api(`/api/skills/${s.id}`, { method: 'DELETE' }).catch(err); await show('competences');
      }
    };
  }
  function cardHTML(s) {
    const meta = [s.auto ? `<span class="sv-tag acc">${tr('choix automatique')}</span>` : '', s.kit ? `<span class="sv-tag">${icon('package')}${tr('kit')}</span>` : '',
      s.visibility === 'tous' ? `<span class="sv-tag">${tr('partagée')}</span>` : '', !s.mine ? `<span class="sv-tag">${tr('lecture seule')}</span>` : '',
      `<span>${plural(s.examples.length, 'exemple')}</span>`, `<span>${plural(s.tests.length, 'test')}</span>`,
      s.learned ? `<span>${plural(s.learned, 'correction')}</span>` : '', s.sources.length ? `<span>${plural(s.sources.length, 'source')}</span>` : ''].filter(Boolean).join('');
    return `<div class="sv-card" data-id="${s.id}"><div class="sv-card-top"><span class="sv-ic">${icon('sparkles')}</span>
      <div class="grow"><b>${esc(s.name)}</b><code>@${esc(s.slug)}</code></div>${scorePill(s)}</div>
      <p>${esc(s.description || tr('Pas de description.'))}</p><div class="sv-meta">${meta}</div>
      <div class="sv-acts"><button class="btn primary" data-a="use">${tr('Utiliser')}</button>
      <button class="btn" data-a="eval" ${s.tests.length ? '' : `disabled title="${tr("Ajoute d'abord des tests")}"`}>${icon('target')}<span>${tr('Évaluer')}</span></button>
      ${s.mine ? `<button class="icon-btn" data-a="edit" title="${tr('Modifier')}" aria-label="${tr('Modifier')}">${icon('pencil')}</button>` : ''}
      <button class="icon-btn" data-a="dup" title="${tr('Dupliquer')}" aria-label="${tr('Dupliquer')}">${icon('copy')}</button>
      ${s.mine ? `<button class="icon-btn sv-del" data-a="del" title="${esc(tr('Supprimer'))}" aria-label="${esc(tr('Supprimer'))}">${icon('trash')}</button>` : ''}</div></div>`;
  }

  // ── Compétences : création et édition ──────────────────────────────────────
  async function edit(s) {
    V.draft = s ? JSON.parse(JSON.stringify(s)) : { id: null, name: '', slug: '', description: '', instructions: '', examples: [], tools: [], sources: [], tests: [], auto: false, visibility: 'privé' };
    V.learned = [];
    V.view = 'form';
    try { await load('competences'); if (s?.id) V.learned = (await api(`/api/skills/${s.id}/learned`)).items; } catch (e) { err(e); }
    render();
  }
  function sourceOptions() {
    const k = V.know || { collections: [], packages: [] };
    const opts = [['docs', tr('Toute la bibliothèque de documents'), 'book'],
      ...k.collections.map((c) => [`collection:${c.id}`, tr('Collection « {name} »', { name: c.name }), 'layers']),
      ...k.packages.map((p) => [`zim:${p.id}`, p.enabled ? p.title : tr('{name} (désactivé)', { name: p.title }), 'globe'])];
    for (const r of V.draft.sources) if (!opts.some((o) => o[0] === r)) opts.push([r, (V.draft.sourceNames || {})[r] || r, 'info']);
    return opts;
  }
  function toolOptions() {
    const opts = Object.entries(V.tools).map(([id, l]) => [id, tr(l)]);
    for (const m of V.mcp) opts.push([`mcp:${m.name}`, `${m.kind === 'openapi' ? 'API' : 'MCP'} « ${m.name} »`]);
    for (const t of V.draft.tools) if (!opts.some((o) => o[0] === t)) opts.push([t, t]);
    return opts;
  }
  function renderForm(body) {
    const d = V.draft;
    const crit = (c, ti, ci) => `<div class="sv-crit" data-ci="${ci}"><select data-k="type" aria-label="${esc(tr('Type de critère'))}">${Object.entries(V.criteria).map(([k, l]) => `<option value="${k}" ${c.type === k ? 'selected' : ''}>${esc(tr(l))}</option>`).join('')}</select>
      <input data-k="value" value="${esc(c.value)}" placeholder="${esc(c.type === 'judge' ? tr('ex. : la réponse contient un tableau') : c.type === 'cites' ? tr('(aucune valeur)') : c.type === 'regex' ? '\\d+ ?€' : tr('texte attendu'))}" ${c.type === 'cites' ? 'disabled' : ''}>
      <button type="button" class="icon-btn" data-a="del-crit" data-ti="${ti}" data-ci="${ci}" title="${esc(tr('Retirer le critère'))}" aria-label="${esc(tr('Retirer le critère'))}">${icon('x')}</button></div>`;
    body.innerHTML = `<div class="sv-back"><button class="btn" data-a="back">← ${tr('Compétences')}</button><b>${d.id ? tr('Modifier la compétence') : tr('Nouvelle compétence')}</b></div>
    <form class="sv-form" id="svSkillForm" autocomplete="off">
      <div class="sv-grid"><label class="sv-lbl">${tr('Nom')}<input name="name" required maxlength="60" value="${esc(d.name)}" placeholder="${esc(tr('Analyste de ventes'))}"></label>
      <label class="sv-lbl">${tr("Nom d'appel")}<span class="sv-at"><span>@</span><input name="slug" maxlength="32" value="${esc(d.slug)}" placeholder="${esc(tr('déduit du nom'))}" pattern="[a-z0-9][a-z0-9\\-]{1,31}"></span></label></div>
      <label class="sv-lbl"><span>${tr('Description')} <small>${tr('sert aussi au choix automatique')}</small></span><input name="description" maxlength="400" value="${esc(d.description)}" placeholder="${esc(tr('Analyse des tableaux de ventes et résume les tendances'))}"></label>
      <label class="sv-lbl">${tr('Consignes')}<textarea name="instructions" rows="6" maxlength="8000" placeholder="${esc(tr('Réponds toujours par un tableau, puis trois points clés. Signale les chiffres manquants.'))}">${esc(d.instructions)}</textarea></label>

      <fieldset class="sv-fs"><legend>${tr('Exemples de référence')}</legend><p class="sv-hint">${tr('Des paires question → réponse modèle : Seydam imite leur forme et leur ton.')}</p>
        <div id="svEx">${d.examples.map((x, i) => `<div class="sv-ex" data-i="${i}"><textarea data-k="question" rows="2" placeholder="${esc(tr('Question'))}">${esc(x.question)}</textarea>
          <textarea data-k="answer" rows="3" placeholder="${esc(tr('Réponse attendue'))}">${esc(x.answer)}</textarea><button type="button" class="icon-btn" data-a="del-ex" data-i="${i}" title="${esc(tr("Retirer l'exemple"))}" aria-label="${esc(tr("Retirer l'exemple"))}">${icon('trash')}</button></div>`).join('')}</div>
        <button type="button" class="btn" data-a="add-ex">${icon('plus')}<span>${tr('Ajouter un exemple')}</span></button>
        ${V.learned.length ? `<div class="sv-learned"><b>${icon('grad')}${tr('Appris de tes corrections')}</b>${V.learned.map((x, i) => `<div class="sv-learn-row"><div class="grow"><small>${esc(x.question)}</small><span>${esc(x.answer.slice(0, 220))}</span></div>
          <button type="button" class="btn" data-a="adopt" data-i="${i}">${tr('Ajouter aux exemples')}</button></div>`).join('')}</div>` : ''}
      </fieldset>

      <fieldset class="sv-fs"><legend>${tr('Sources de connaissances')}</legend><p class="sv-hint">${tr("Consultées d'office quand la compétence répond, et citées.")}</p>
        <div class="sv-checks">${sourceOptions().map(([r, l, ic]) => `<label class="sv-check"><input type="checkbox" name="src" value="${esc(r)}" ${d.sources.includes(r) ? 'checked' : ''}>${icon(ic)}<span>${esc(l)}</span></label>`).join('')}</div>
      </fieldset>

      <fieldset class="sv-fs"><legend>${tr('Outils autorisés')}</legend><p class="sv-hint">${tr("La compétence n'utilise que ceux-ci, et seulement s'ils sont aussi activés dans les capacités.")}</p>
        <div class="sv-checks">${toolOptions().map(([t, l]) => `<label class="sv-check"><input type="checkbox" name="tool" value="${esc(t)}" ${d.tools.includes(t) ? 'checked' : ''}><span>${esc(l)}</span></label>`).join('')}</div>
      </fieldset>

      <fieldset class="sv-fs"><legend>${tr("Tests d'évaluation")}</legend><p class="sv-hint">${tr('Une question et ses critères de réussite. Le bouton « Évaluer » les lance et donne un score.')}</p>
        <div id="svTests">${d.tests.map((t, ti) => `<div class="sv-test" data-ti="${ti}"><div class="sv-test-q"><input data-k="question" value="${esc(t.question)}" placeholder="${esc(tr('Question posée à la compétence'))}">
          <button type="button" class="icon-btn" data-a="del-test" data-ti="${ti}" title="${esc(tr('Retirer le test'))}" aria-label="${esc(tr('Retirer le test'))}">${icon('trash')}</button></div>
          ${t.criteria.map((c, ci) => crit(c, ti, ci)).join('')}<button type="button" class="btn sv-small" data-a="add-crit" data-ti="${ti}">${icon('plus')}<span>${tr('Critère')}</span></button></div>`).join('')}</div>
        <button type="button" class="btn" data-a="add-test">${icon('plus')}<span>${tr('Ajouter un test')}</span></button>
      </fieldset>

      <label class="switch-row"><span class="switch"><input type="checkbox" name="auto" ${d.auto ? 'checked' : ''}><i></i></span><span>${tr("Choix automatique : Seydam la prend d'office quand une question lui correspond clairement")}</span></label>
      <label class="sv-lbl sv-narrow">${tr('Visibilité')}<select name="visibility"><option value="privé" ${d.visibility !== 'tous' ? 'selected' : ''}>${tr('Privée (moi seul)')}</option><option value="tous" ${d.visibility === 'tous' ? 'selected' : ''}>${tr('Tous les comptes (lecture)')}</option></select></label>
      <p class="sv-err" id="svFormErr" hidden></p>
      <div class="sv-foot"><button type="button" class="btn" data-a="back">${tr('Annuler')}</button><button type="submit" class="btn primary">${d.id ? tr('Enregistrer') : tr('Créer la compétence')}</button></div>
    </form>`;
    const form = $('#svSkillForm');
    form.onsubmit = async (e) => {
      e.preventDefault(); collect();
      const payload = { ...V.draft }; delete payload.sourceNames;
      try {
        const s = await api(payload.id ? `/api/skills/${payload.id}` : '/api/skills', { method: payload.id ? 'PUT' : 'POST', json: payload });
        toast(payload.id ? tr('Compétence @{nom} enregistrée.', { nom: s.slug }) : tr('Compétence créée : appelle-la avec @{nom}.', { nom: s.slug }));
        V.view = 'list'; await show('competences');
      } catch (ex) { const p = $('#svFormErr'); p.textContent = ex.message; p.hidden = false; }
    };
    form.onchange = (e) => { if (e.target.matches('.sv-crit select')) { collect(); render(); } };
    body.onclick = (e) => {
      const b = e.target.closest('[data-a]'); if (!b) return;
      const a = b.dataset.a;
      if (a === 'back') { V.view = 'list'; return render(); }
      collect();
      if (a === 'add-ex') d.examples.push({ question: '', answer: '' });
      else if (a === 'del-ex') d.examples.splice(+b.dataset.i, 1);
      else if (a === 'adopt') { const x = V.learned[+b.dataset.i]; d.examples.push({ question: x.question, answer: x.answer }); V.learned.splice(+b.dataset.i, 1); }
      else if (a === 'add-test') d.tests.push({ question: '', criteria: [{ type: 'contains', value: '' }] });
      else if (a === 'del-test') d.tests.splice(+b.dataset.ti, 1);
      else if (a === 'add-crit') d.tests[+b.dataset.ti].criteria.push({ type: 'judge', value: '' });
      else if (a === 'del-crit') d.tests[+b.dataset.ti].criteria.splice(+b.dataset.ci, 1);
      else return;
      render();
    };
  }
  function collect() {
    const f = $('#svSkillForm'); if (!f) return;
    const d = V.draft;
    Object.assign(d, { name: f.name.value.trim(), slug: f.slug.value.trim().toLowerCase(), description: f.description.value.trim(), instructions: f.instructions.value,
      auto: f.auto.checked, visibility: f.visibility.value,
      sources: $$('input[name="src"]:checked', f).map((x) => x.value), tools: $$('input[name="tool"]:checked', f).map((x) => x.value),
      examples: $$('.sv-ex', f).map((x) => ({ question: $('[data-k="question"]', x).value, answer: $('[data-k="answer"]', x).value })),
      tests: $$('.sv-test', f).map((t) => ({ question: $('.sv-test-q [data-k="question"]', t).value,
        criteria: $$('.sv-crit', t).map((c) => ({ type: $('[data-k="type"]', c).value, value: $('[data-k="value"]', c).value })) })) });
  }

  // ── Compétences : évaluation ───────────────────────────────────────────────
  async function startEval(s) {
    V.view = 'eval'; V.evalRun = { skill: s, done: [], result: null, error: null };
    render();
    try {
      const r = await fetch(`/api/skills/${s.id}/evaluate`, { method: 'POST' });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
      const rd = r.body.getReader(), dec = new TextDecoder(); let buf = '';
      for (;;) {
        const { value, done } = await rd.read(); if (done) break;
        buf += dec.decode(value, { stream: true });
        let k;
        while ((k = buf.indexOf('\n\n')) >= 0) {
          const line = buf.slice(0, k); buf = buf.slice(k + 2);
          if (!line.startsWith('data: ')) continue;
          const ev = JSON.parse(line.slice(6));
          if (ev.type === 'test') V.evalRun.done.push(ev);
          else if (ev.type === 'done') V.evalRun.result = ev.result;
          else if (ev.type === 'error') V.evalRun.error = ev.error;
          if (V.view === 'eval') render();
        }
      }
    } catch (e) { V.evalRun.error = e.message; }
    const run = V.evalRun; V.evalRun = null;
    if (V.view === 'eval') { V.evalLast = run; render(); }
    load('competences').catch(() => {});
  }
  function renderEval(body) {
    const run = V.evalRun || V.evalLast; if (!run) { V.view = 'list'; return render(); }
    const s = run.skill, total = s.tests.length, res = run.result;
    const hist = (V.skills.find((x) => x.id === s.id)?.evalHistory || []);
    body.innerHTML = `<div class="sv-back"><button class="btn" data-a="back" ${V.evalRun ? 'disabled' : ''}>← ${tr('Compétences')}</button><b>${tr('Évaluation de @{nom}', { nom: esc(s.slug) })}</b></div>
      ${res ? `<div class="sv-score"><span class="sv-big ${res.score >= 80 ? 'ok' : res.score >= 50 ? 'mid' : 'bad'}">${res.score} %</span><div><b>${tr('{passed}/{total} tests réussis', { passed: res.passed, total: res.total })}</b>
        <small>${tr('Un test est réussi quand tous ses critères le sont. Améliore les consignes ou ajoute des exemples, puis réévalue.')}</small>
        ${hist.length > 1 ? `<div class="sv-hist" title="${esc(tr('Derniers scores'))}">${hist.map((h) => `<i style="height:${Math.max(6, h.score)}%"></i>`).join('')}</div>` : ''}</div></div>`
        : run.error ? '' : `<div class="sv-progress"><div class="sv-bar"><i style="width:${Math.round(100 * run.done.length / total)}%"></i></div><small>${tr('Test {n} sur {total}… le modèle répond à chaque question.', { n: Math.min(run.done.length + 1, total), total })}</small></div>`}
      ${run.error ? `<p class="sv-err">${esc(run.error)}</p>` : ''}
      <div class="sv-results">${(res ? res.results : run.done).map((r, i) => `<details class="sv-res ${r.ok ? 'ok' : 'bad'}" ${res && !r.ok ? 'open' : ''}><summary><span class="sv-dot">${icon(r.ok ? 'check' : 'x')}</span><span class="grow">${esc(r.question)}</span></summary>
        ${res ? `<div class="sv-checklist">${r.checks.map((c) => `<span class="${c.ok ? 'ok' : 'bad'}">${icon(c.ok ? 'check' : 'x')}${esc(tr(V.criteria[c.type] || c.type))}${c.value ? ` : « ${esc(c.value)} »` : ''}</span>`).join('')}</div>
        ${r.error ? `<p class="sv-err">${esc(r.error)}</p>` : `<div class="sv-answer">${esc(r.answer)}</div>`}` : ''}</details>`).join('')}</div>
      ${res ? `<div class="sv-foot"><button class="btn" data-a="edit">${icon('pencil')}<span>${tr('Modifier la compétence')}</span></button><button class="btn primary" data-a="again">${icon('refresh')}<span>${tr('Réévaluer')}</span></button></div>` : ''}`;
    body.onclick = (e) => {
      const b = e.target.closest('[data-a]'); if (!b) return;
      if (b.dataset.a === 'back') { V.view = 'list'; render(); }
      if (b.dataset.a === 'again') startEval(V.skills.find((x) => x.id === s.id) || s);
      if (b.dataset.a === 'edit') edit(V.skills.find((x) => x.id === s.id) || s);
    };
  }

  // ── Connaissances ──────────────────────────────────────────────────────────
  function renderKnowledge(body) {
    const k = V.know; if (!k) { body.innerHTML = ''; return; }
    const running = k.jobs.filter((j) => j.status === 'running');
    const byCat = {}; k.catalog.forEach((c) => (byCat[c.category] ||= []).push(c));
    const docsN = S.status?.docs?.files || 0;
    body.innerHTML = `<section class="sv-sec"><div class="sv-head"><div><h3>${tr('Encyclopédie hors ligne')}</h3>
      <p class="sub">${tr("Paquets Kiwix (.zim) : Wikipédia, Wiktionnaire, médecine, Stack Exchange… Une fois téléchargés, ils se consultent sans Internet ; Seydam y cherche, lit les articles et les cite dans ses réponses (capacité « Encyclopédie »). Rien n'est téléchargé sans que tu le demandes.")}</p></div></div>
      <div class="sv-engine">${icon('info')}<span>${tr('Moteur de lecture :')} <b>${k.backend === 'libzim' ? tr('libzim (recherche plein texte)') : tr('lecteur intégré')}</b>${k.engineHelp ? ` — ${esc(k.engineHelp)}` : ''}</span></div>
      ${k.packages.length ? `<div class="sv-list">${k.packages.map((p) => pkgRow(p, k.admin)).join('')}</div>
        <div class="sv-search"><input id="svZimQ" type="search" placeholder="${tr("Chercher dans l'encyclopédie installée")}" value="${esc(V.zimSearch?.q || '')}"><button class="btn" data-a="zim-search">${icon('search')}<span>${tr('Chercher')}</span></button></div>
        <div id="svZimRes">${zimResults()}</div>`
        : `<p class="sv-none">${tr('Aucun paquet installé.')}</p>`}
      ${running.map((j) => `<div class="sv-job"><div class="grow"><b>${esc(j.label)}</b><small>${j.total ? tr('{fait} sur {total}', { fait: fmtGB(j.done), total: fmtGB(j.total) }) : tr('préparation…')}${j.speed ? ` · ${fmtGB(j.speed)}/s` : ''}${j.file === 'Vérification' ? ` · ${tr('vérification')}` : ''}</small>
        <div class="sv-bar"><i style="width:${j.total ? Math.round(100 * j.done / j.total) : 2}%"></i></div></div>${k.admin ? `<button class="btn" data-a="zim-cancel" data-job="${j.id}">${icon('pause')}<span>${tr('Pause')}</span></button>` : ''}</div>`).join('')}
      ${k.jobs.filter((j) => j.status === 'error').map((j) => `<p class="sv-err">${esc(j.label)} : ${esc(j.error)}</p>`).join('')}
      ${k.partials.filter((p) => !running.length).map((p) => `<p class="sv-note">${icon('download')}${tr("Téléchargement interrompu : {file} ({size} reçus). Relance-le depuis le catalogue : il reprendra là où il s'est arrêté.", { file: `<b>${esc(p.file)}</b>`, size: fmtGB(p.done) })}</p>`).join('')}
      ${sciencesHTML(k, running)}
      ${k.admin ? `<h4 class="sv-h4">${tr('Catalogue')}</h4>
        <div class="sv-cat-acts"><button class="btn" data-a="cat-refresh" title="${tr('Interroge library.kiwix.org')}">${icon('refresh')}<span>${tr('Actualiser tailles et dates')}</span></button>
        <span class="sv-search sv-inline"><input id="svRemoteQ" type="search" placeholder="${tr('Chercher dans toute la bibliothèque Kiwix')}" value="${esc(V.remote?.q || '')}"><button class="btn" data-a="remote">${icon('globe')}<span>${tr('Chercher')}</span></button></span></div>
        ${V.remote ? `<div class="sv-list sv-remote">${V.remote.results.length ? V.remote.results.map((r, i) => `<div class="sv-row"><div class="grow"><b>${esc(r.title)}</b><small>${esc([r.lang, r.flavour, r.date, r.size ? fmtGB(r.size) : '', r.articles ? plural(r.articles, 'article') : ''].filter(Boolean).join(' · '))}</small></div>
          <button class="btn" data-a="dl-remote" data-i="${i}">${icon('download')}<span>${tr('Télécharger')}</span></button></div>`).join('') : `<p class="sv-none">${tr('Aucun résultat.')}</p>`}</div>` : ''}
        ${Object.entries(byCat).map(([cat, items]) => `<div class="sv-cat"><small class="sv-cat-name">${esc(tr(cat))}</small>${items.map((c) => `<div class="sv-row"><div class="grow"><b>${esc(c.title)}</b>
          <small>${c.lang} · ${c.size ? fmtGB(c.size) : `≈ ${fmtGB(c.approx)}`}${c.date ? ` · ${c.date}` : ''}</small></div>
          ${c.installed ? `<span class="sv-tag acc">${icon('check')}${tr('installé')}</span>` : `<button class="btn" data-a="dl" data-name="${esc(c.name)}" data-flavour="${esc(c.flavour)}">${icon('download')}<span>${tr('Télécharger')}</span></button>`}</div>`).join('')}</div>`).join('')}
        ${k.host ? `<h4 class="sv-h4">${tr('Paquet déjà présent sur la machine')}</h4><div class="sv-search"><input id="svZimPath" placeholder="C:\\Kiwix\\wikipedia_fr_all_nopic.zim"><button class="btn" data-a="zim-add">${icon('plus')}<span>${tr('Ajouter')}</span></button></div>
          <p class="sv-hint">${tr("Le fichier est référencé, pas copié ; il n'est jamais effacé par Seydam. Tu peux aussi déposer un .zim dans le dossier des paquets de Seydam.")}</p>` : ''}`
        : `<p class="sv-hint">${tr("Les paquets sont communs à la machine : demande à un administrateur d'en installer.")}</p>`}
    </section>
    <section class="sv-sec"><div class="sv-head"><div><h3>${tr('Collections de documents')}</h3>
      <p class="sub">${tr("Regroupe des documents par thème (contrats, recettes, documentation d'un produit…) et relie-les à une compétence. Ils rejoignent ta bibliothèque ({files} · {link}) et restent privés sauf si tu les partages.", { files: plural(docsN, 'fichier'), link: `<a href="#" data-a="lib">${tr('réglages de la bibliothèque')}</a>` })}</p></div>
      <button class="btn primary" data-a="coll-new">${icon('plus')}<span>${tr('Nouvelle collection')}</span></button></div>
      <div id="svCollNew"></div>
      ${k.collections.length ? `<div class="sv-list">${k.collections.map(collRow).join('')}</div>` : `<p class="sv-none">${tr('Aucune collection.')}</p>`}
    </section>`;
    body.onclick = knowledgeClick;
    body.onkeydown = (e) => {
      if (e.key !== 'Enter') return;
      if (e.target.id === 'svZimQ') { e.preventDefault(); zimSearch(); }
      if (e.target.id === 'svRemoteQ') { e.preventDefault(); remoteSearch(); }
    };
    body.onchange = async (e) => {
      const t = e.target;
      if (t.matches('[data-a="sci-choix"]')) { V.sciChoix[t.checked ? 'add' : 'delete'](t.dataset.id); render(); return; }
      if (t.matches('[data-a="zim-toggle"]')) { await api(`/api/knowledge/zim/${t.dataset.id}`, { method: 'PATCH', json: { enabled: t.checked } }).catch(err); await refreshKnow(); }
      if (t.matches('[data-a="coll-file"]')) {
        for (const f of t.files) {
          const fd = new FormData(); fd.append('file', f);
          await api(`/api/collections/${t.dataset.id}/files`, { method: 'POST', body: fd }).then(() => toast(tr('« {name} » ajouté et indexé.', { name: f.name }))).catch(err);
        }
        await refreshKnow();
      }
    };
    if (running.length || k.packages.some((p) => p.index === 'encours')) { clearTimeout(V.pollT); V.pollT = setTimeout(() => { if (!modal.hidden && V.tab === 'connaissances') refreshKnow(); }, 1500); }
  }
  // ── Sciences : sources choisies par discipline, installées en une fois ──
  const SCI = {   // discipline → [titre, contenu] (sciences.py en donne les sources)
    maths: [nt('Mathématiques et statistiques'), nt('Algèbre, analyse, géométrie, probabilités, démonstrations')],
    physique: [nt('Physique et astronomie'), nt('Mécanique, électricité, ondes, quantique, relativité, astres')],
    chimie: [nt('Chimie'), nt('Chimie générale, organique, analytique, matériaux')],
    svt: [nt('Sciences de la vie et de la Terre'), nt('Cellule, génétique, évolution, écologie, géologie, climat')],
    informatique: [nt('Informatique'), nt('Algorithmes, architecture, réseaux, génie logiciel')],
    ia: [nt('Intelligence artificielle'), nt('Apprentissage automatique, réseaux de neurones, données')],
    ingenierie: [nt('Ingénierie et électronique'), nt('Mécanique, génie civil, électronique, réseaux')],
    sante: [nt('Médecine et santé'), nt('Anatomie, maladies, médicaments ; ne remplace pas un médecin')],
    cours: [nt('Cours et manuels en français'), nt('Wikilivres et Wikiversité, du collège à l\'université')],
  };
  const sciNiveau = () => V.sciNiveau || 'essentiel';
  function sciChoix(k) {
    const n = sciNiveau(), possibles = (k.sciences || []).filter((d) => d.niveaux[n].installes < d.niveaux[n].total);
    if (!V.sciChoix) V.sciChoix = new Set(possibles.filter((d) => d.id !== 'sante').map((d) => d.id));
    return possibles.filter((d) => V.sciChoix.has(d.id));
  }
  function sciencesHTML(k, running) {
    if (!k.sciences) return '';
    const n = sciNiveau(), choix = sciChoix(k), lot = running.some((j) => j.kind === 'zim-lot');
    const carte = (d) => {
      const x = d.niveaux[n], fait = x.installes === x.total;
      return `<label class="sv-sci${fait ? ' fait' : ''}"><input type="checkbox" data-a="sci-choix" data-id="${d.id}" ${fait || V.sciChoix.has(d.id) ? 'checked' : ''} ${fait || !k.admin || lot ? 'disabled' : ''}>
        <span class="grow"><b>${tr(SCI[d.id]?.[0] || d.titre)}</b><small>${tr(SCI[d.id]?.[1] || d.texte)}</small><small class="sv-sci-etat">${fait ? `${icon('check')}${tr('installé')}` : `${x.installes ? tr('{n} sur {total} sources', { n: x.installes, total: x.total }) + ' · ' : ''}≈ ${fmtGB(x.reste)}`}</small></span></label>`;
    };
    return `<h4 class="sv-h4">${tr('Sciences')}</h4>
      <p class="sub">${tr('Cours universitaires, encyclopédies et réponses de spécialistes, en français et en anglais. Seydam y vérifie ses réponses et cite ses sources, même sans Internet.')}</p>
      <div class="sv-seg" role="radiogroup" aria-label="${tr('Niveau')}">${[['essentiel', tr('Essentiel')], ['complet', tr('Complet, plus volumineux')]].map(([v, l]) => `<button type="button" role="radio" aria-checked="${n === v}" class="${n === v ? 'on' : ''}" data-a="sci-niveau" data-v="${v}">${l}</button>`).join('')}</div>
      <div class="sv-scis">${k.sciences.map(carte).join('')}</div>
      ${!k.admin ? '' : lot ? '' : choix.length ? `<button class="btn primary" data-a="sci-installer">${icon('download')}<span>${tr('Installer la sélection (≈ {size})', { size: fmtGB(choix.reduce((s, d) => s + d.niveaux[n].reste, 0)) })}</span></button>` : ''}`;
  }
  function pkgRow(p, admin) {
    const meta = [p.lang, p.articles ? plural(p.articles, 'article') : '', size(p.size), p.date, p.index === 'pret' || p.fulltext && V.know.backend === 'libzim' ? tr('recherche dans tout le texte') : p.index === 'encours' ? tr('préparation de la recherche… {n} %', { n: p.indexTotal ? Math.round(100 * p.indexFait / p.indexTotal) : 0 }) : tr('recherche sur les titres'), p.verified ? tr('vérifié') : '', p.missing ? tr('fichier introuvable') : ''].filter(Boolean).join(' · ');
    return `<div class="sv-row${p.enabled ? '' : ' off'}">${admin ? `<label class="switch" title="${p.enabled ? tr('Désactiver') : tr('Activer')}"><input type="checkbox" data-a="zim-toggle" data-id="${esc(p.id)}" ${p.enabled ? 'checked' : ''}><i></i></label>` : `<span class="sv-ic">${icon('book')}</span>`}
      <div class="grow"><b>${esc(p.title)}</b><small>${esc(meta)}</small></div>
      ${admin ? `<button class="icon-btn sv-del" data-a="zim-del" data-id="${esc(p.id)}" data-managed="${p.managed ? 1 : 0}" title="${esc(tr('Retirer'))}" aria-label="${esc(tr('Retirer'))}">${icon('trash')}</button>` : ''}</div>`;
  }
  function zimResults() {
    const z = V.zimSearch; if (!z) return '';
    if (z.loading) return `<p class="sv-none">${tr('Recherche…')}</p>`;
    if (!z.results.length) return `<p class="sv-none">${tr('Aucun article trouvé.')}</p>`;
    return `<div class="sv-articles">${z.results.map((r) => `<a class="sv-article" href="${esc(r.link)}" target="_blank" rel="noopener"><b>${esc(r.article)}</b><small>${esc(r.packageTitle)}</small>
      <span>${esc(r.text.slice(0, 260))}…</span></a>`).join('')}</div>`;
  }
  function collRow(c) {
    const openC = V.openColl === c.id;
    return `<div class="sv-coll${openC ? ' open' : ''}" data-id="${c.id}"><div class="sv-row"><span class="sv-ic">${icon('layers')}</span>
      <div class="grow"><b>${esc(c.name)}</b><small>${esc([c.description, plural(c.fileCount, 'fichier'), c.bytes ? fmtSize(c.bytes) : '', c.visibility === 'tous' ? tr('partagée') : tr('privée'), c.kit ? tr("venue d'un kit") : ''].filter(Boolean).join(' · '))}</small></div>
      <button class="btn" data-a="coll-open" data-id="${c.id}">${openC ? tr('Fermer') : tr('Ouvrir')}</button>
      ${c.mine ? `<button class="icon-btn sv-del" data-a="coll-del" data-id="${c.id}" title="${esc(tr('Supprimer'))}" aria-label="${esc(tr('Supprimer'))}">${icon('trash')}</button>` : ''}</div>
      ${openC ? `<div class="sv-coll-body">${(c.folders || []).map((f) => `<small class="sv-folder">${icon('folder')}${esc(f)}</small>`).join('')}
        ${c.files.length ? c.files.map((f) => `<div class="sv-file">${icon('file')}<span class="grow">${esc(f.name)}</span><small>${fmtSize(f.size)}</small>
          ${c.mine ? `<button class="icon-btn" data-a="coll-unfile" data-id="${c.id}" data-name="${esc(f.name)}" title="${tr('Retirer')}" aria-label="${tr('Retirer {name}', { name: esc(f.name) })}">${icon('x')}</button>` : ''}</div>`).join('') : `<p class="sv-none">${tr('Aucun fichier déposé.')}</p>`}
        ${c.mine ? `<label class="btn sv-upload">${icon('upload')}<span>${tr('Ajouter des fichiers')}</span><input type="file" multiple data-a="coll-file" data-id="${c.id}" hidden></label>` : ''}</div>` : ''}</div>`;
  }
  async function refreshKnow() { try { V.know = await api('/api/knowledge'); } catch (e) { err(e); } if (!modal.hidden && V.tab === 'connaissances') render(); }
  async function zimSearch() {
    const q = $('#svZimQ').value.trim(); if (!q) return;
    V.zimSearch = { q, loading: true, results: [] }; $('#svZimRes').innerHTML = zimResults();
    const all = [];
    for (const p of V.know.packages.filter((x) => x.enabled && !x.missing)) {
      try { all.push(...(await api(`/api/knowledge/zim/${encodeURIComponent(p.id)}/search?q=${encodeURIComponent(q)}`)).results); } catch (e) { err(e); }
    }
    V.zimSearch = { q, results: all }; $('#svZimRes').innerHTML = zimResults();
  }
  async function remoteSearch() {
    const q = $('#svRemoteQ').value.trim(); if (q.length < 2) return;
    try { V.remote = { q, results: (await api(`/api/knowledge/catalog/search?q=${encodeURIComponent(q)}`)).results }; } catch (e) { err(e); }
    render();
  }
  async function download(item, label, bytes) {
    const where = item.url ? host(item.url) : 'library.kiwix.org';
    if (!confirm(`${tr('Télécharger « {name} » depuis {site} ?', { name: label, site: where })}${bytes ? ` (${fmtGB(bytes)})` : ''}\n\n${tr("Le téléchargement reprend après une coupure ; le paquet est vérifié avant d'être utilisé.")}`)) return;
    try { await api('/api/knowledge/zim/download', { json: item }); toast(tr('Téléchargement lancé : {name}', { name: label })); } catch (e) { err(e); }
    await refreshKnow();
  }
  async function knowledgeClick(e) {
    const b = e.target.closest('[data-a]'); if (!b || b.matches('input')) return;
    const a = b.dataset.a, k = V.know;
    if (a === 'lib') { e.preventDefault(); close(); openSettings('docs'); return; }
    if (a === 'zim-search') return zimSearch();
    if (a === 'remote') return remoteSearch();
    if (a === 'cat-refresh') {
      b.disabled = true;
      try { const r = await api('/api/knowledge/catalog/refresh', { method: 'POST' }); if (r.errors.length) toast(r.errors[0], { error: true }); else toast(tr('Catalogue actualisé.')); } catch (ex) { err(ex); }
      return refreshKnow();
    }
    if (a === 'sci-niveau') { V.sciNiveau = b.dataset.v; V.sciChoix = null; return render(); }
    if (a === 'sci-installer') { try { await api('/api/knowledge/sciences', { json: { domaines: sciChoix(k).map((d) => d.id), niveau: sciNiveau() } }); toast(tr('Installation lancée : tu peux continuer à travailler.')); } catch (ex) { err(ex); } return refreshKnow(); }
    if (a === 'dl') { const c = k.catalog.find((x) => x.name === b.dataset.name && x.flavour === b.dataset.flavour); return download({ name: c.name, flavour: c.flavour, title: c.title }, c.title, c.size || c.approx); }
    if (a === 'dl-remote') { const r = V.remote.results[+b.dataset.i]; return download({ url: r.url, title: r.title, size: r.size, name: r.name, flavour: r.flavour, lang: r.lang }, r.title, r.size); }
    if (a === 'zim-cancel') { await api('/api/knowledge/zim/cancel', { json: { job: b.dataset.job } }).catch(err); toast(tr('Téléchargement mis en pause : relance-le pour le reprendre.')); return refreshKnow(); }
    if (a === 'zim-del') {
      const p = k.packages.find((x) => x.id === b.dataset.id);
      if (!confirm(b.dataset.managed === '1' ? tr('Retirer « {name} » et effacer son fichier ({size}) ?', { name: p.title, size: fmtGB(p.size) }) : tr("Retirer « {name} » de Seydam ? Le fichier, ajouté depuis ailleurs, n'est pas effacé.", { name: p.title }))) return;
      await api(`/api/knowledge/zim/${encodeURIComponent(p.id)}`, { method: 'DELETE' }).catch(err); return refreshKnow();
    }
    if (a === 'zim-add') {
      const path = $('#svZimPath').value.trim(); if (!path) return;
      try { const p = await api('/api/knowledge/zim/add', { json: { path } }); toast(tr('« {name} » ajouté.', { name: p.title })); } catch (ex) { err(ex); }
      return refreshKnow();
    }
    if (a === 'coll-new') {
      $('#svCollNew').innerHTML = `<form class="sv-form sv-inline-form" id="svCollForm"><div class="sv-grid"><label class="sv-lbl">${tr('Nom')}<input name="name" required maxlength="80" placeholder="${esc(tr('Contrats'))}"></label>
        <label class="sv-lbl">${tr('Visibilité')}<select name="visibility"><option value="privé">${tr('Privée')}</option><option value="tous">${tr('Tous les comptes (lecture)')}</option></select></label></div>
        <label class="sv-lbl">${tr('Description')}<input name="description" maxlength="400" placeholder="${esc(tr('Baux, devis et conditions générales'))}"></label>
        ${k.host ? `<label class="sv-lbl"><span>${tr('Dossiers de la machine à inclure')} <small>${tr('un par ligne, facultatif')}</small></span><textarea name="folders" rows="2" placeholder="D:\\Documents\\Contrats"></textarea></label>` : ''}
        <div class="sv-foot"><button type="button" class="btn" data-a="coll-cancel">${tr('Annuler')}</button><button class="btn primary">${tr('Créer')}</button></div></form>`;
      const f = $('#svCollForm'); f.name.focus();
      f.onsubmit = async (ev) => {
        ev.preventDefault();
        const data = { name: f.name.value, description: f.description.value, visibility: f.visibility.value, folders: (f.folders?.value || '').split('\n').map((x) => x.trim()).filter(Boolean) };
        try { const c = await api('/api/collections', { json: data }); V.openColl = c.id; toast(tr('Collection « {name} » créée : ajoute-lui des fichiers.', { name: c.name })); await refreshKnow(); } catch (ex) { err(ex); }
      };
      return;
    }
    if (a === 'coll-cancel') { $('#svCollNew').innerHTML = ''; return; }
    if (a === 'coll-open') { V.openColl = V.openColl === b.dataset.id ? null : b.dataset.id; return render(); }
    if (a === 'coll-del') {
      const c = k.collections.find((x) => x.id === b.dataset.id);
      if (!confirm(tr('Supprimer la collection « {name} » et les fichiers déposés dedans ({n}) ? Les dossiers reliés de la machine ne sont pas touchés.', { name: c.name, n: c.fileCount }))) return;
      await api(`/api/collections/${c.id}`, { method: 'DELETE' }).catch(err); return refreshKnow();
    }
    if (a === 'coll-unfile') {
      if (!confirm(tr('Retirer « {name} » de la collection ?', { name: b.dataset.name }))) return;
      await api(`/api/collections/${b.dataset.id}/files?name=${encodeURIComponent(b.dataset.name)}`, { method: 'DELETE' }).catch(err); return refreshKnow();
    }
  }

  // ── Kits installables ──────────────────────────────────────────────────────
  function renderKits(body) {
    const k = V.kits; if (!k) { body.innerHTML = ''; return; }
    const kn = V.know || { collections: [], packages: [] };
    const box = (name, items) => items.length ? `<div class="sv-checks">${items.map(([v, l]) => `<label class="sv-check"><input type="checkbox" name="${name}" value="${esc(v)}"><span>${esc(l)}</span></label>`).join('')}</div>` : `<p class="sv-none">${tr('Rien à proposer.')}</p>`;
    body.innerHTML = `${window.Plugins?.html() || ''}<section class="sv-sec"><div class="sv-head"><div><h3>${tr('Kits installables')}</h3>
      <p class="sub">${tr("Un kit (fichier {ext}) regroupe des compétences, des collections, des références de paquets d'encyclopédie, un réglage des capacités et des outils connectés. Tu vois tout son contenu avant de l'installer, et rien de ce qui exécute quelque chose n'est ajouté sans ton accord explicite.", { ext: `<code>${esc(k.ext)}</code>` })}</p></div>
      <label class="btn primary">${icon('upload')}<span>${tr('Importer un kit')}</span><input type="file" id="svKitFile" accept="${esc(k.ext)},.zip" hidden></label></div>
      <div id="svPreview">${V.preview ? previewHTML(V.preview) : ''}</div>
      <h4 class="sv-h4">${tr('Installés')}</h4>
      ${k.installed.length ? `<div class="sv-list">${k.installed.map(kitRow).join('')}</div>` : `<p class="sv-none">${tr('Aucun kit installé.')}</p>`}
    </section>
    <section class="sv-sec"><h3>${tr('Exporter un kit')}</h3><p class="sub">${tr("Partage tes compétences et collections avec d'autres utilisateurs de Seydam. Les secrets des outils connectés ne sont jamais exportés, ni ta bibliothèque personnelle ; les paquets .zim sont exportés comme références (téléchargées par celui qui installe).")}</p>
      <form class="sv-form" id="svExport" autocomplete="off">
        <div class="sv-grid"><label class="sv-lbl">${tr('Nom du kit')}<input name="name" required maxlength="80" placeholder="${esc(tr('Kit juridique'))}"></label>
        <label class="sv-lbl">${tr('Version')}<input name="version" value="1.0.0" pattern="\\d+\\.\\d+\\.\\d+.*"></label>
        <label class="sv-lbl"><span>${tr('Identifiant du kit')} <small>${tr('facultatif')}</small></span><input name="id" placeholder="editeur.kit-juridique"></label>
        <label class="sv-lbl">${tr('Auteur')}<input name="author" maxlength="120"></label>
        <label class="sv-lbl">${tr('Licence')}<input name="license" maxlength="60" placeholder="CC-BY-4.0"></label></div>
        <label class="sv-lbl">${tr('Description')}<input name="description" maxlength="1000"></label>
        <fieldset class="sv-fs"><legend>${tr('Compétences')}</legend>${box('skills', V.skills.map((s) => [s.id, `${s.name} (@${s.slug})`]))}</fieldset>
        <fieldset class="sv-fs"><legend>${tr('Collections')}</legend>${box('collections', kn.collections.map((c) => [c.id, `${c.name} · ${plural(c.fileCount, 'fichier')}`]))}</fieldset>
        <fieldset class="sv-fs"><legend>${tr("Paquets d'encyclopédie (références)")}</legend>${box('zim', kn.packages.map((p) => [p.id, p.title]))}</fieldset>
        ${isAdmin() ? `<fieldset class="sv-fs"><legend>${tr('Outils connectés')}</legend>${box('mcp', V.mcp.map((m) => [m.name, `${m.kind === 'openapi' ? 'API' : 'MCP'} « ${m.name} »`]))}</fieldset>` : ''}
        <label class="sv-lbl"><span>${tr('Application')} <small>${tr('facultatif : une page HTML qui contient tout, 2 Mo au plus')}</small></span><input type="file" name="apps" accept=".html,.htm" multiple></label>
        <label class="sv-check"><input type="checkbox" name="capabilities"><span>${tr('Inclure le réglage actuel des capacités')}</span></label>
        <label class="sv-check"><input type="checkbox" name="sign" checked><span>${tr("Signer le kit avec ma clé d'éditeur ({cle}…)", { cle: `<code>${esc(k.key)}</code>` })}</span></label>
        <div class="sv-foot"><button class="btn primary">${icon('download')}<span>${tr('Exporter')}</span></button></div>
      </form><p class="sv-hint">${tr('Chaque kit porte un identifiant, une version, une empreinte et la signature de son éditeur.')}</p></section>`;
    $('#svKitFile').onchange = async (e) => {
      const f = e.target.files[0]; if (!f) return;
      const fd = new FormData(); fd.append('file', f);
      try { V.preview = await api('/api/kit-packages/preview', { method: 'POST', body: fd }); } catch (ex) { err(ex); V.preview = null; }
      render(); $('#svPreview')?.scrollIntoView({ block: 'nearest' });
    };
    $('#svExport').onsubmit = async (e) => {
      e.preventDefault();
      const f = e.target, vals = (n) => $$(`input[name="${n}"]:checked`, f).map((x) => x.value);
      const b = { name: f.name.value, version: f.version.value, id: f.id.value, author: f.author.value, license: f.license.value, description: f.description.value,
        skills: vals('skills'), collections: vals('collections'), zim: vals('zim'), mcp: vals('mcp'), capabilities: f.capabilities.checked, sign: f.sign.checked };
      try {
        b.apps = await Promise.all([...f.apps.files].map(async (x) => ({ name: x.name.replace(/\.html?$/i, ''), html: await x.text() })));
        const r = await fetch('/api/kit-packages/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
        const name = (r.headers.get('content-disposition') || '').match(/filename="([^"]+)"/)?.[1] || `kit${k.ext}`;
        const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob()); a.download = name; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 4000);
        toast(tr('Kit exporté : {name}', { name }));
      } catch (ex) { err(ex); }
    };
    body.onclick = kitsClick;
    body.onchange = (e) => { if (e.target.closest('#svPreview')) { const ok = $('#svAccept'); const btn = $('#svInstall'); if (ok && btn) btn.disabled = !ok.checked; } };
  }
  function kitRow(i) {
    const it = i.items, n = [it.apps?.length && tr('Applications : {n}', { n: it.apps.length }), it.skills.length && plural(it.skills.length, 'compétence'), it.collections.length && plural(it.collections.length, 'collection'),
      it.mcp.length && plural(it.mcp.length, 'outil connecté'), it.zim.length && plural(it.zim.length, 'paquet'), it.zimPending?.length && tr('En attente : {n}', { n: it.zimPending.length }),
      it.capabilitiesBefore ? tr('capacités') : ''].filter(Boolean).join(' · ');
    const un = V.uninstall === i.id;
    return `<div class="sv-row sv-kit" data-id="${esc(i.id)}"><span class="sv-ic">${icon('package')}</span><div class="grow"><b>${esc(i.name)} <small class="sv-ver">${esc(i.version)}</small></b>
      <small>${esc([i.author, i.valide ? tr("Validé par l'équipe de Seydam") : i.signature === 'signé' ? tr('signé') : tr('non signé'), new Date(i.installed * 1000).toLocaleDateString(I18N.lang), n].filter(Boolean).join(' · '))}</small>
      ${un ? `<div class="sv-confirm">${it.zim.length ? `<label class="sv-check"><input type="checkbox" id="svDelZim"><span>${tr('Effacer aussi les paquets .zim téléchargés pour ce kit')}</span></label>` : ''}
        <span>${tr("Tout ce que ce kit a ajouté sera retiré.")}</span>
        <button class="btn" data-a="un-cancel">${tr('Annuler')}</button><button class="btn danger" data-a="un-ok" data-id="${esc(i.id)}">${tr('Désinstaller')}</button></div>` : ''}</div>
      ${un ? '' : `${window.Plugins?.boutons(i) || ''}<button class="btn" data-a="un" data-id="${esc(i.id)}">${tr('Désinstaller')}</button>`}</div>`;
  }
  function previewHTML(p) {
    const sig = p.signature;
    const sigTxt = p.valide ? esc(tr("Validé par l'équipe de Seydam")) : sig.status === 'signé' ? `${tr('Signé · clé {cle}', { cle: esc(sig.keyPretty) })} · ${sig.own ? tr('la tienne') : sig.trusted ? tr('éditeur de confiance') : tr('éditeur inconnu')}` : tr('non signé');
    const zim = p.zim.map((z) => `<label class="sv-check"><input type="checkbox" name="pv-zim" value="${esc(z.id || z.name)}" ${z.installed || !isAdmin() ? 'disabled' : ''}>
      <span>${esc(z.title || z.name)}${z.size ? ` · ${size(z.size)}` : ''}${z.installed ? ` · ${tr('déjà installé')}` : ` · ${tr('téléchargé depuis {site}', { site: esc(z.url ? host(z.url) : 'library.kiwix.org') })}`}</span></label>`).join('');
    const mcp = p.mcp.map((m) => `<label class="sv-check sv-exec"><input type="checkbox" name="pv-mcp" value="${esc(m.name)}" ${isAdmin() ? '' : 'disabled'}>
      <span><b>${esc(m.kind === 'openapi' ? 'API' : 'MCP')} « ${esc(m.name)} »</b> ${tr('lancera :')} <code>${esc(m.run)}</code>${m.secrets.length ? `<small>${tr('Secrets à renseigner ensuite : {liste}', { liste: esc(m.secrets.join(', ')) })}</small>` : ''}
      <small>${tr('Chaque action de cet outil demandera ton accord.')}</small></span></label>`).join('');
    return `<div class="sv-preview"><div class="sv-pv-head"><span class="sv-ic">${icon('package')}</span><div class="grow"><b>${esc(p.name)} <small class="sv-ver">${esc(p.version)}</small></b>
      <small>${esc([p.author, p.license, p.created?.slice(0, 10)].filter(Boolean).join(' · '))}</small></div><button class="icon-btn" data-a="pv-close" aria-label="${esc(tr('Fermer'))}">${icon('x')}</button></div>
      ${p.description ? `<p>${esc(p.description)}</p>` : ''}
      <p class="sv-fp"><span class="sv-tag ${p.valide || (sig.status === 'signé' && sig.trusted) ? 'acc' : ''}">${icon('shield')}${sigTxt}</span> <small>${tr('Empreinte du kit :')} <code>${esc(p.fingerprintPretty)}</code></small></p>
      ${p.previous ? `<p class="sv-note">${icon('refresh')}${tr('Mise à jour : la version {v} installée sera remplacée.', { v: esc(p.previous.version) })}</p>` : ''}
      ${p.risks.map((r) => `<p class="sv-risk">${icon('info')}${esc(tr(r))}</p>`).join('')}
      <div class="sv-pv-grid">
        ${p.apps.length ? `<div><h5>${tr('Applications')}</h5>${p.apps.map((a) => `<p><b>${esc(a.name)}</b><small>${esc(a.description)}</small></p>`).join('')}</div>` : ''}
        ${p.skills.length ? `<div><h5>${tr('Compétences')}</h5>${p.skills.map((s) => `<p><b>@${esc(s.slug)}</b> ${esc(s.name)}<small>${esc(s.description)}${s.tools.length ? ` · ${tr('outils : {liste}', { liste: esc(s.tools.join(', ')) })}` : ''} · ${plural(s.examples, 'exemple')} · ${plural(s.tests, 'test')}${s.conflict ? ` · ${tr("tu as déjà une compétence de ce nom : celle-ci recevra un nom d'appel différent")}` : ''}</small></p>`).join('')}</div>` : ''}
        ${p.collections.length ? `<div><h5>${tr('Collections')}</h5>${p.collections.map((c) => `<p><b>${esc(c.name)}</b><small>${plural(c.files, 'fichier')} · ${fmtSize(c.bytes || 1)}</small></p>`).join('')}</div>` : ''}
      </div>
      ${p.zim.length ? `<h5>${tr("Paquets d'encyclopédie")}</h5>${zim}` : ''}
      ${p.capabilities?.length ? `<h5>${tr('Capacités')}</h5><label class="sv-check"><input type="checkbox" name="pv-caps" ${isAdmin() ? '' : 'disabled'}><span>${esc(p.capabilities.map((c) => (c.to ? tr('Activer : {nom}', { nom: c.id }) : tr('Désactiver : {nom}', { nom: c.id }))).join(' · '))}</span></label>` : ''}
      ${p.mcp.length ? `<h5>${tr('Outils connectés (exécutent des programmes ou appellent des services)')}</h5>${mcp}` : ''}
      ${p.needsAdmin && !isAdmin() ? `<p class="sv-hint">${tr('Les outils connectés, paquets et capacités demandent un administrateur : seuls les compétences et collections seront installées.')}</p>` : ''}
      <div class="sv-consent">${sig.status === 'signé' && !sig.trusted && !p.valide && isAdmin() ? `<label class="sv-check"><input type="checkbox" id="svTrust"><span>${tr('Faire confiance à cet éditeur pour la suite')}</span></label>` : ''}
        <label class="sv-check"><input type="checkbox" id="svAccept" ${p.refuse ? 'disabled' : ''}><span><b>${tr("J'ai lu l'aperçu et j'accepte d'installer ce kit")}</b></span></label></div>
      <div class="sv-foot"><button class="btn" data-a="pv-close">${tr('Annuler')}</button><button class="btn primary" id="svInstall" data-a="install" disabled>${tr('Installer')}</button></div></div>`;
  }
  async function kitsClick(e) {
    if (await window.Plugins?.clic(e, (p) => { V.preview = p; }, () => { render(); if (V.preview) $('#svPreview')?.scrollIntoView({ block: 'nearest' }); })) return;
    const b = e.target.closest('[data-a]'); if (!b || b.matches('input')) return;
    const a = b.dataset.a;
    if (a === 'pv-close') { V.preview = null; return render(); }
    if (a === 'install') {
      const vals = (n) => $$(`#svPreview input[name="${n}"]:checked`).map((x) => x.value);
      const consent = { accept: $('#svAccept').checked, mcp: vals('pv-mcp'), zim: vals('pv-zim'), capabilities: !!$('#svPreview input[name="pv-caps"]:checked') };
      try {
        const r = await api('/api/kit-packages/install', { json: { token: V.preview.token, consent, trust: !!$('#svTrust')?.checked } });
        toast(tr('Kit « {name} » installé.', { name: r.name }) + (r.jobs.length ? ' ' + tr('Paquets en téléchargement : {n}', { n: r.jobs.length }) : ''));
        if (r.items.mcp.length) toast(tr('Renseigne les secrets des outils connectés dans Réglages → Outils connectés.'), { ms: 6000 });
        V.preview = null; await load('kits');
      } catch (ex) { err(ex); }
      return render();
    }
    if (a === 'un') { V.uninstall = b.dataset.id; return render(); }
    if (a === 'un-cancel') { V.uninstall = null; return render(); }
    if (a === 'un-ok') {
      const del = !!$('#svDelZim')?.checked;
      try { await api(`/api/kit-packages/${encodeURIComponent(b.dataset.id)}?deleteZim=${del}`, { method: 'DELETE' }); toast(tr('Kit désinstallé.')); } catch (ex) { err(ex); }
      V.uninstall = null; await load('kits'); return render();
    }
  }

  // ── « @nom » dans la discussion : autocomplétion ───────────────────────────
  const Mention = (() => {
    let list = [], loaded = false, items = [], sel = 0, start = -1;
    const pop = document.createElement('div');
    pop.className = 'sv-mention'; pop.id = 'svMention'; pop.hidden = true; pop.setAttribute('role', 'listbox'); pop.setAttribute('aria-label', tr('Compétences'));
    ($('#composer') || document.body).append(pop);
    const input = $('#input');
    const set = (l) => { list = l; loaded = true; };
    async function ensure() { if (!loaded) { loaded = true; try { list = (await api('/api/skills')).skills; } catch (e) { list = []; } } }
    function hide() { pop.hidden = true; start = -1; input.removeAttribute('aria-activedescendant'); }
    function draw() {
      pop.innerHTML = items.map((s, i) => `<div class="sv-m${i === sel ? ' on' : ''}" role="option" id="svM${i}" data-i="${i}" aria-selected="${i === sel}"><span class="sv-m-at">@${esc(s.slug)}</span>
        <span class="sv-m-n">${esc(s.name)}</span><small>${esc(s.description || '')}</small></div>`).join('')
        + `<div class="sv-m-foot"><span>${tr('↑↓ choisir · Entrée ou Tab valider · Échap fermer')}</span><a href="#" data-new>${tr('Gérer les compétences')}</a></div>`;
      input.setAttribute('aria-activedescendant', `svM${sel}`);
    }
    async function update() {
      const pos = input.selectionStart, before = input.value.slice(0, pos);
      const m = before.match(/(^|\s)@([a-z0-9-]{0,32})$/i);
      if (!m) return hide();
      await ensure();
      const q = m[2].toLowerCase();
      items = list.filter((s) => s.slug.startsWith(q) || s.name.toLowerCase().includes(q)).slice(0, 8);
      if (!items.length) return hide();
      start = pos - m[2].length - 1; sel = Math.min(sel, items.length - 1); pop.hidden = false; draw();
    }
    function pick(i) {
      const s = items[i]; if (!s) return;
      const pos = input.selectionStart, v = input.value;
      input.value = v.slice(0, start) + `@${s.slug} ` + v.slice(pos).replace(/^\S*/, '');
      const c = start + s.slug.length + 2; input.setSelectionRange(c, c); hide(); autosize(); input.focus();
    }
    input.addEventListener('input', () => { sel = 0; update(); });
    input.addEventListener('blur', () => setTimeout(hide, 150));
    // capture sur le document : passe avant l'envoi par Entrée (app.js)
    document.addEventListener('keydown', (e) => {
      if (pop.hidden || e.target !== input) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); e.stopImmediatePropagation(); sel = (sel + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length; draw(); }
      else if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Tab') { e.preventDefault(); e.stopImmediatePropagation(); pick(sel); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); hide(); }
    }, true);
    pop.addEventListener('mousedown', (e) => {
      e.preventDefault();
      if (e.target.closest('[data-new]')) { hide(); open('competences'); return; }
      const r = e.target.closest('[data-i]'); if (r) pick(+r.dataset.i);
    });
    return { set, hide, refresh: () => { loaded = false; } };
  })();

  window.addEventListener('seydam:lang', () => {   // libellés fixes et vue ouverte redessinés dans la nouvelle langue
    document.querySelectorAll('.side-item[data-label]').forEach((b) => { b.querySelector('span').textContent = tr(b.dataset.label); });
    document.querySelectorAll('#svTabs [data-tab]').forEach((b) => { const t = TABS.find((x) => x[0] === b.dataset.tab); if (t) b.querySelector('span').textContent = tr(t[2]); });
    if (!modal.hidden && V.tab) { $('#svTitle').textContent = tr(TABS.find((t) => t[0] === V.tab)[2]); render(); }
  });
  window.Savoirs = { open, close, isOpen: () => !modal.hidden, onglet: () => V.tab };
})();
