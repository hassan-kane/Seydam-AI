// Explorateur Hugging Face et « Modèles à découvrir » (veille), dans Réglages → Modèles.
// Rien n'est téléchargé sans un clic sur Installer ; les verdicts sont calculés par le serveur pour CETTE machine.
(() => {
  const H = { view: 'list', q: '', sort: 'popular', trustedOnly: false, results: null, detail: null, loading: false, roles: null, lastInstalled: null };
  const ROLE_NAME = { general: nt('généraliste'), code: nt('code'), reasoning: nt('raisonnement'), vision: nt('vision') };
  const roleName = (r) => tr(ROLE_NAME[r] || r);
  const MODE = { gpu: nt('tient en VRAM'), 'moe-hybrid': nt('hybride : experts MoE en RAM'), hybrid: nt('hybride : couches GPU + CPU'), cpu: nt('CPU seulement') };

  function verdict(v) {
    if (!v || v.fits == null) return tr('verdict indisponible (matériel inconnu)');
    if (!v.fits) return tr('ne tient pas sur cette machine');
    let t = tr('{mode} · ~{tps} tok/s estimés · contexte {ctx}', { mode: tr(MODE[v.mode] || v.mode), tps: Math.round(v.tps), ctx: v.ctx });
    if (v.tooSlow) t += ' · ' + tr('trop lent pour être utilisable');
    if (v.noDisk) t += ' · ' + tr('espace disque insuffisant');
    return t;
  }
  const verdictClass = (v) => (!v?.fits || v.tooSlow || v.noDisk ? 'err' : v.mode === 'gpu' ? 'acc' : '');
  function reason(r) {
    if (!r) return '';
    if (r.code === 'newRole') return tr("Couvre un rôle qu'aucun modèle installé ne couvre : {role}", { role: roleName(r.role) });
    if (r.code === 'newer') return tr('Version plus récente de la famille de {name}', { name: r.than });
    if (r.code === 'faster') return tr('Aussi capable que {name} ({role}), ~{tps} tok/s au lieu de ~{than}', { name: r.than, role: roleName(r.role), tps: r.tps, than: r.thanTps });
    if (r.code === 'longerCtx') return tr('Contexte de {ctx} tokens au lieu de {than} ({name})', { ctx: r.ctx, than: r.thanCtx, name: r.than });
    return '';
  }
  function support(s) {
    if (!s) return '';
    if (s.status === 'ok') return `<span class="tag-s acc">${tr('pris en charge par llama.cpp {build}', { build: esc(s.build) })}</span>`;
    if (s.status === 'update') return `<span class="tag-s err">${tr('demande llama.cpp {latest} (installé : {build})', { latest: esc(s.latest), build: esc(s.build || '—') })}</span>`;
    if (s.status === 'unsupported') return `<span class="tag-s err">${tr('architecture inconnue de llama.cpp')}</span>`;
    return `<span class="tag-s">${tr('prise en charge non vérifiée')}</span>`;
  }
  const params = (d) => (d.moe && d.activeParams ? tr('{total} Md de paramètres, dont {active} Md actifs (MoE)', { total: I18N.number(d.params, { maximumFractionDigits: 1 }), active: I18N.number(d.activeParams, { maximumFractionDigits: 1 }) })
    : tr('{total} Md de paramètres', { total: I18N.number(d.params, { maximumFractionDigits: 1 }) }));
  const job = (kind) => [...S.jobs.values()].find((j) => j.kind === kind && j.status === 'running');

  // ── Liste des modèles : « Modèles à découvrir » ─────────────────────────────
  async function watchHTML() {
    let w;
    try { w = await api('/api/hub/watch'); } catch { return ''; }
    H.watch = w;
    const s = w.settings;
    const rows = (w.results || []).map((r) => `<div class="row"><div class="grow"><b>${esc(r.name)}</b>${r.trusted ? `<span class="tag-s acc">${esc(r.author)}</span>` : `<span class="tag-s">${esc(r.author)}</span>`}
        ${r.roles.map((x) => `<span class="tag-s">${esc(roleName(x))}</span>`).join('')}
        <small>${esc(reason(r.reason))}</small>
        <small>${esc(r.quant)} · ${fmtGB(r.bytes)} · ${esc(verdict({ fits: true, mode: r.mode, tps: r.tps, ctx: r.ctx }))}${r.license ? ' · ' + esc(r.license) : ''}${r.support === 'update' ? ' · ' + tr('mise à jour du moteur nécessaire') : ''}</small></div>
        <button class="btn" data-hub-open="${esc(r.repo)}">${tr('Détails')}</button>
        <button class="btn primary" data-hub-install="${esc(r.repo)}" data-quant="${esc(r.quant)}" data-size="${r.bytes}" ${r.support === 'update' ? 'disabled' : ''}>${tr('Installer')}</button>
        <button class="btn" data-hub-dismiss="${esc(r.repo)}" title="${tr('Ne plus proposer')}">${tr('Ignorer')}</button></div>`).join('');
    return `<h3 style="margin-top:22px">${icon('telescope')} ${tr('Modèles à découvrir')}</h3>
      <p class="sub">${tr("Veille des nouveaux modèles GGUF publiés sur Hugging Face (organisations fiables et tendances). Seuls ceux qui tiennent sur ta machine et apportent quelque chose par rapport à tes modèles sont proposés. Rien n'est téléchargé sans ton clic.")}</p>
      ${rows || `<p class="sub">${w.lastRun ? tr('Rien de nouveau pour ta machine lors de la dernière vérification.') : tr('Pas encore de vérification.')}</p>`}
      ${w.error ? `<p class="sub">${tr('Dernière erreur : {error}', { error: esc(w.error) })}</p>` : ''}
      <label class="switch-row"><span class="switch"><input type="checkbox" id="hubWatchOn" ${s.enabled ? 'checked' : ''}><i></i></span> ${tr('Veille automatique (une fois par jour)')}</label>
      <div class="field"><button class="btn" id="hubWatchRun" ${w.running ? 'disabled' : ''}>${icon('refresh')} ${w.running ? tr('Vérification…') : tr('Vérifier maintenant')}</button>
        <span class="sub" style="align-self:center">${w.lastRun ? tr('Dernière vérification : {date}', { date: I18N.date(w.lastRun) }) : ''}</span></div>
      <details class="hub-orgs"><summary>${tr('Organisations suivies')} (${s.orgs.length})</summary>
        <p class="fine">${tr("Nouveaux GGUF de ces organisations Hugging Face (éditeurs de modèles et quantificateurs reconnus), séparées par des virgules. Les modèles en tendance d'autres comptes ne sont retenus que si leur modèle de base vient d'une de ces organisations.")}</p>
        <div class="field"><textarea id="hubOrgs" rows="3">${esc(s.orgs.join(', '))}</textarea></div>
        <label class="switch-row"><span class="switch"><input type="checkbox" id="hubTrending" ${s.trending ? 'checked' : ''}><i></i></span> ${tr('Inclure les modèles en tendance')}</label>
        <div class="field"><button class="btn" id="hubOrgsSave">${tr('Enregistrer')}</button><button class="btn" id="hubOrgsReset">${tr('Liste par défaut')}</button></div></details>`;
  }

  // ── Explorateur ─────────────────────────────────────────────────────────────
  function resultsHTML() {
    if (H.loading) return `<p class="sub">${tr('Recherche…')}</p>`;
    if (!H.results) return '';
    const list = H.results.filter((r) => !H.trustedOnly || r.trusted);
    if (!list.length) return `<p class="sub">${tr('Aucun dépôt GGUF trouvé.')}</p>`;
    return list.map((r) => `<div class="row"><div class="grow"><b>${esc(r.name)}</b>${r.trusted ? `<span class="tag-s acc">${tr('source fiable')}</span>` : ''}${r.altered ? `<span class="tag-s err">${tr('version modifiée')}</span>` : ''}
      <small>${esc(r.repo)} · ${tr('{count} téléchargements', { count: I18N.number(r.downloads, { notation: 'compact' }) })} · ${tr('{count} j’aime', { count: r.likes })}${r.created ? ' · ' + I18N.date(r.created, { dateStyle: 'medium' }) : ''}${r.pipeline === 'image-text-to-text' ? ' · ' + tr('vision') : ''}</small></div>
      <button class="btn" data-hub-open="${esc(r.repo)}">${tr('Détails')}</button></div>`).join('');
  }

  function detailHTML() {
    const d = H.detail;
    if (d === 'loading') return `<p class="sub">${tr('Lecture du dépôt et calcul du verdict pour ta machine…')}</p>`;
    if (!d) return '';
    if (d.error) return `<p class="sub">${esc(d.error)}</p>`;
    const roles = H.roles || d.roles;
    const blocked = d.support?.status === 'update' || d.support?.status === 'unsupported';
    const j = job('model');
    return `<div class="hub-detail">
      <h3>${esc(d.name)} <a class="tag-s" href="https://huggingface.co/${esc(d.repo)}" target="_blank" rel="noopener noreferrer">${esc(d.repo)}</a></h3>
      <div class="kv"><span>${tr('Architecture')}</span><span>${esc(d.arch || '—')} ${support(d.support)}</span></div>
      <div class="kv"><span>${tr('Paramètres')}</span><span>${params(d)}${d.estimated ? ' · ' + tr('estimés') : ''}</span></div>
      <div class="kv"><span>${tr('Contexte')}</span><span>${tr('{n} tokens', { n: d.ctxMax })}</span></div>
      <div class="kv"><span>${tr('Licence')}</span><span>${esc(d.license || '—')}</span></div>
      <div class="kv"><span>${tr('Vision')}</span><span>${d.mmproj ? tr('oui, projecteur {size}', { size: fmtGB(d.mmproj.bytes) }) : tr('non')}</span></div>
      ${d.support?.status === 'update' ? `<p class="sub">${d.support.canUpdate ? tr('Cette architecture demande une version plus récente du moteur llama.cpp. La mise à jour installe la nouvelle version à côté de l’actuelle et revient en arrière si ton modèle actif ne se charge plus.') : tr('Cette architecture demande une version plus récente de llama.cpp. Ton moteur a été installé à la main : mets-le à jour toi-même (seydam setup --engine-dir).')}</p>
        ${d.support.canUpdate ? `<button class="btn primary" id="hubEngine" ${job('engine') ? 'disabled' : ''}>${icon('download')} ${tr('Mettre à jour le moteur')}</button>${jobBar(job('engine'))}` : ''}` : ''}
      ${d.support?.status === 'unsupported' ? `<p class="sub">${tr('Aucune version publiée de llama.cpp ne sait encore charger cette architecture : ce modèle ne fonctionnera pas pour l’instant.')}</p>` : ''}
      <h3 style="margin-top:16px">${tr('Rôles')}</h3><p class="sub">${tr('Déduits du nom et des étiquettes du dépôt ; tu pourras les changer après l’installation.')}</p>
      <div class="hub-roles">${['general', 'code', 'reasoning', 'vision'].map((r) => `<label><input type="checkbox" data-hub-role="${r}" ${roles.includes(r) ? 'checked' : ''} ${r === 'vision' && d.mmproj ? 'disabled' : ''}> ${esc(roleName(r))}</label>`).join('')}</div>
      <h3 style="margin-top:16px">${tr('Quantifications')}</h3><p class="sub">${tr('Verdict calculé pour ta machine par l’optimiseur de Seydam (même calcul que pour le catalogue).')}</p>
      ${d.quants.map((v) => `<div class="row"><div class="grow"><b>${esc(v.quant)}</b>${v.quant === d.recommended ? `<span class="tag-s acc">${tr('recommandé')}</span>` : ''}${v.files > 1 ? `<span class="tag-s">${tr('{count} parties', { count: v.files })}</span>` : ''}
        <small>${fmtGB(v.bytes + (d.mmproj?.bytes || 0))} · <span class="hub-v ${verdictClass(v)}">${esc(verdict(v))}</span></small></div>
        ${d.installed?.some((id) => id.endsWith('-' + v.quant.toLowerCase().replace(/[^a-z0-9.]+/g, '-'))) ? `<span class="tag-s acc">${tr('installé')}</span>`
          : `<button class="btn ${v.quant === d.recommended ? 'primary' : ''}" data-hub-install="${esc(d.repo)}" data-quant="${esc(v.quant)}" data-size="${v.bytes + (d.mmproj?.bytes || 0)}" ${!v.fits || v.noDisk || blocked || j ? 'disabled' : ''}>${tr('Installer')}</button>`}</div>`).join('')}
      <div id="hubJob">${jobBar(j)}</div>
      ${H.lastInstalled ? `<div class="row"><div class="grow"><b>${tr('Installé')}</b><small>${tr('Une courte mesure de vitesse réelle (quelques secondes, occupe la carte graphique) aide Seydam à choisir le bon modèle pour chaque usage.')}</small></div>
        <button class="btn primary" data-hub-measure="${esc(H.lastInstalled)}" ${job('measure') ? 'disabled' : ''}>${tr('Mesurer la vitesse')}</button></div>` : ''}
    </div>`;
  }

  function explorerHTML() {
    return `<div class="hub" data-hub-view="explore"><div class="field" style="margin-top:0"><button class="btn" id="hubBack">${icon('chevron')} ${tr('Modèles')}</button></div>
      <h3>${icon('search')} ${tr('Explorer Hugging Face')}</h3>
      <p class="sub">${tr('Recherche parmi les modèles GGUF publiés sur Hugging Face. Pour chaque dépôt, Seydam calcule ce qui tient sur ta machine et à quelle vitesse. Seules des requêtes publiques partent (rien sur toi), et rien n’est téléchargé sans ton clic.')}</p>
      <form class="field" id="hubForm"><input id="hubQ" placeholder="${tr('Nom d’un modèle ou d’un dépôt, ex. LFM2')}" value="${esc(H.q)}">
        <select id="hubSort" aria-label="${tr('Tri')}">${[['popular', nt('les plus téléchargés')], ['recent', nt('les plus récents')], ['trending', nt('en tendance')], ['updated', nt('mis à jour récemment')]].map(([k, l]) => `<option value="${k}" ${H.sort === k ? 'selected' : ''}>${tr(l)}</option>`).join('')}</select>
        <button class="btn primary" type="submit">${tr('Rechercher')}</button></form>
      <label class="switch-row" style="margin-top:0"><span class="switch"><input type="checkbox" id="hubTrustedOnly" ${H.trustedOnly ? 'checked' : ''}><i></i></span> ${tr('Organisations fiables seulement')}</label>
      <div class="hub-split"><div id="hubResults">${resultsHTML()}</div><div id="hubDetail">${detailHTML()}</div></div></div>`;
  }

  function paint(B) {
    B.innerHTML = explorerHTML();
    B.dataset.hub = '1';
  }

  async function search(B) {
    H.loading = true; paint(B);
    try { H.results = (await api(`/api/hub/search?q=${encodeURIComponent(H.q)}&sort=${H.sort}`)).results; } catch (e) { H.results = []; toast(e.message, { error: true }); }
    H.loading = false;
    if (H.view === 'explore') paint(B);
  }
  async function open(B, repo) {
    H.view = 'explore'; H.detail = 'loading'; H.roles = null; H.lastInstalled = null; paint(B);
    try { H.detail = await api('/api/hub/model?repo=' + encodeURIComponent(repo)); } catch (e) { H.detail = { error: e.message }; }
    if (H.view === 'explore') { paint(B); $('#hubDetail')?.scrollIntoView({ block: 'nearest' }); }
  }

  async function install(btn) {
    const repo = btn.dataset.hubInstall, quant = btn.dataset.quant;
    if (!confirm(tr('Télécharger {name} ({quant}, ~{size}) depuis Hugging Face ?', { name: repo, quant, size: fmtGB(+btn.dataset.size) }))) return;
    const roles = H.detail?.repo === repo ? [...document.querySelectorAll('[data-hub-role]:checked')].map((x) => x.dataset.hubRole) : undefined;
    const j = await api('/api/hub/install', { json: { repo, quant, roles } });
    S.jobs.set(j.id, j);
    H.pending = j.id;
    toast(tr('Téléchargement lancé : {name}', { name: repo }));
    refreshStatus();
  }

  // Événements (délégués sur le corps de l'onglet)
  async function onClick(e, B) {
    const t = e.target.closest('button'); if (!t) return false;
    try {
      if (t.id === 'hubOpen') { H.view = 'explore'; paint(B); if (!H.results) search(B); $('#hubQ')?.focus(); return true; }
      if (t.id === 'hubBack') { H.view = 'list'; delete B.dataset.hub; renderTab(); return true; }
      if (t.dataset.hubOpen) { await open(B, t.dataset.hubOpen); return true; }
      if (t.dataset.hubInstall) { await install(t); return true; }
      if (t.dataset.hubDismiss) { await api('/api/hub/watch/dismiss', { json: { repo: t.dataset.hubDismiss } }); renderTab(); return true; }
      if (t.dataset.hubMeasure) { const j = await api(`/api/models/${encodeURIComponent(t.dataset.hubMeasure)}/measure`, { json: {} }); S.jobs.set(j.id, j); refreshStatus(); t.disabled = true; return true; }
      if (t.id === 'hubWatchRun') { t.disabled = true; await api('/api/hub/watch/run', { json: {} }); setTimeout(() => renderTab(), 1500); pollWatch(); return true; }
      if (t.id === 'hubOrgsSave') { await api('/api/hub/watch', { method: 'PUT', json: { orgs: $('#hubOrgs').value, trending: $('#hubTrending').checked } }); toast(tr('Enregistré')); renderTab(); return true; }
      if (t.id === 'hubOrgsReset') { await api('/api/hub/watch', { method: 'PUT', json: { orgs: H.watch.trustedDefault } }); renderTab(); return true; }
      if (t.id === 'hubEngine') {
        if (!confirm(tr('Mettre à jour le moteur llama.cpp ? Le modèle actif sera rechargé.'))) return true;
        const j = await api('/api/engine/update', { json: {} }); S.jobs.set(j.id, j); refreshStatus(); paint(B); return true;
      }
    } catch (err) { toast(err.message, { error: true }); return true; }
    return false;
  }
  function onChange(e, B) {
    const t = e.target;
    if (t.id === 'hubWatchOn') { api('/api/hub/watch', { method: 'PUT', json: { enabled: t.checked } }).catch((err) => toast(err.message, { error: true })); return true; }
    if (t.id === 'hubTrustedOnly') { H.trustedOnly = t.checked; $('#hubResults').innerHTML = resultsHTML(); return true; }
    if (t.id === 'hubSort') { H.sort = t.value; H.q = $('#hubQ').value.trim(); search(B); return true; }
    if (t.dataset.hubRole) { H.roles = [...document.querySelectorAll('[data-hub-role]:checked')].map((x) => x.dataset.hubRole); return true; }
    return false;
  }
  let watchTimer = null;
  function pollWatch() {
    clearTimeout(watchTimer);
    watchTimer = setTimeout(async () => {
      try { const w = await api('/api/hub/watch'); if (w.running) return pollWatch(); } catch { return; }
      if (currentTab === 'models' && H.view === 'list' && !$('#settings').hidden) renderTab();
    }, 3000);
  }

  window.Hub = {
    exploring: () => H.view === 'explore',
    watchHTML,
    mount(B) {  // liste des modèles : bouton d'ouverture et évènements
      B.addEventListener('submit', (e) => { if (e.target.id === 'hubForm') { e.preventDefault(); H.q = $('#hubQ').value.trim(); search(B); } });
    },
    onClick, onChange,
    render(B) { paint(B); },
    // mise à jour légère pendant un téléchargement (pas de nouveau rendu : la saisie en cours est gardée)
    live() {
      const el = $('#hubJob'); if (el) el.innerHTML = jobBar(job('model'));
      const done = H.pending && S.jobs.get(H.pending);
      if (done && done.status !== 'running') {
        H.pending = null;
        if (done.status === 'done' && done.model) { H.lastInstalled = done.model; H.detail && H.detail !== 'loading' && (H.detail.installed = [...(H.detail.installed || []), done.model]); }
        const B = $('#tabBody'); if (B?.dataset.hub) paint(B);
      }
    },
  };
})();
