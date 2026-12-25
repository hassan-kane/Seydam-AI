/* Fournisseurs de modèles : serveurs de l'entreprise compatibles OpenAI et API externes (Réglages → Fournisseurs de modèles).
   Les clés d'API ne reviennent jamais du serveur : seul « •••• » indique qu'une clé est enregistrée. */
(() => {
  const ROLES = { general: nt('généraliste'), code: nt('code'), reasoning: nt('raisonnement'), vision: nt('vision') };
  const STATE = { ok: nt('connecté'), error: nt('erreur'), untested: nt('non testé') };
  let view = null, adding = null, openModels = new Set();

  function modelHTML(s, m) {
    const speed = m.tps ? tr('{tps} tok/s · premier mot en {s} s', { tps: I18N.number(m.tps), s: I18N.number(m.ttft) }) : tr('vitesse non mesurée');
    return `<div class="pv-model" data-model="${esc(m.id)}"><label class="switch" title="${tr('Proposer ce modèle')}"><input type="checkbox" data-menable ${m.enabled ? 'checked' : ''}><i></i></label>
      <div class="grow"><b>${esc(m.id)}</b><small>${m.ctx ? tr('{k}k de contexte', { k: Math.round(m.ctx / 1024) }) + ' · ' : ''}${esc(speed)}</small>
        <div class="hub-roles">${Object.entries(ROLES).map(([r, l]) => `<label><input type="checkbox" data-role="${r}" ${(m.roles || []).includes(r) ? 'checked' : ''}> ${esc(tr(l))}</label>`).join('')}</div></div>
      <button class="btn" data-measure title="${tr('Courte requête : délai avant le premier mot et vitesse')}">${tr('Mesurer')}</button></div>`;
  }

  function serverHTML(s) {
    const st = s.status || {};
    const cls = s.down ? 'err' : st.state === 'ok' ? 'acc' : st.state === 'error' ? 'err' : '';
    const n = (s.models || []).filter((m) => m.enabled).length;
    return `<div class="mcp-src" data-pid="${esc(s.id)}">
      <div class="row"><div class="grow"><b>${esc(s.name)}</b><span class="tag-s${s.kind === 'external' ? ' warn' : ''}">${s.kind === 'external' ? tr('API externe') : tr("serveur de l'entreprise")}</span>
        <span class="tag-s ${cls}">${esc(tr(s.down ? 'injoignable' : STATE[st.state] || STATE.untested))}</span>${s.usable ? '' : `<span class="tag-s">${tr('inutilisé')}</span>`}
        <small>${esc(s.url)} · ${s.hasKey ? tr('clé enregistrée (masquée)') : tr('sans clé')}${st.ms ? ' · ' + tr('{ms} ms', { ms: st.ms }) : ''}</small>
        ${st.error ? `<small class="mcp-err">${esc(st.error)}</small>` : ''}</div>
        <label class="switch" title="${tr('Activer')}"><input type="checkbox" data-enable ${s.enabled ? 'checked' : ''}><i></i></label>
        <button class="btn" data-test>${tr('Tester')}</button><button class="btn" data-key>${tr('Clé')}</button>
        <button class="btn danger" data-remove title="${tr('Retirer')}" aria-label="${tr('Retirer')}">${icon('trash')}</button></div>
      <label class="switch-row" title="${s.kind === 'external' ? tr("Activé : ses modèles ne servent d'eux-mêmes que si aucun modèle n'est installé sur cette machine. Sinon, il faut les choisir à la main.") : tr('Désactivé : ses modèles ne servent que si on les choisit à la main (menu des modèles, rôles).')}"><span class="switch"><input type="checkbox" data-autopick ${s.autoPick ? 'checked' : ''}><i></i></span>
        ${s.kind === 'external' ? tr("Secours : seulement si aucun modèle n'est installé ici") : tr('Choix automatique : peut retenir ses modèles')}</label>
      <details class="mcp-tools" ${openModels.has(s.id) ? 'open' : ''} data-models><summary>${tr('{n} modèles proposés', { n })} · ${tr('{n} annoncés', { n: (s.models || []).length })}</summary>
        ${(s.models || []).map((m) => modelHTML(s, m)).join('') || `<p class="fine">${tr('Aucun modèle lu : clique sur « Tester ».')}</p>`}</details></div>`;
  }

  function formHTML(v) {
    if (!adding) return '';
    const ext = adding === 'external';
    return `<div class="mcp-form"><h4>${ext ? tr('Ajouter une API externe') : tr("Ajouter un serveur de l'entreprise")}</h4>
      <p class="fine">${ext ? tr("Fournisseur commercial compatible OpenAI, joint en HTTPS. Les conversations envoyées à ses modèles quittent l'entreprise.")
        : tr('Tout serveur qui expose l’API compatible OpenAI : llama.cpp server, vLLM, SGLang, TGI, LM Studio, Ollama (/v1)…')}</p>
      <div class="field"><input id="pvName" placeholder="${tr('Nom (ex. GPU du service)')}"></div>
      <div class="field"><input id="pvUrl" placeholder="${ext ? 'https://api.exemple.com/v1' : 'http://serveur-gpu:8000/v1'}"></div>
      <div class="field"><input id="pvKey" type="password" autocomplete="new-password" placeholder="${tr("Clé d'API (facultative)")}"></div>
      <div class="ap-actions"><button class="btn primary" data-save>${tr('Ajouter et tester')}</button><button class="btn ghost" data-cancel>${tr('Annuler')}</button></div></div>`;
  }

  function paint(B) {
    const v = view || { servers: [], allowExternal: false, localModels: 0 };
    const admin = (S.status?.user?.perms || []).includes('fournisseurs.admin');
    B.innerHTML = `<h3>${tr('Fournisseurs de modèles')}</h3>
      <p class="sub">${tr("Seydam utilise les modèles de cette machine et ceux de serveurs distants, avec la même API compatible OpenAI. Les modèles distants rejoignent le menu des modèles ; le choix automatique ne les retient que si un administrateur l'active pour leur serveur. Ils ne chargent rien sur cette machine.")}</p>
      <div class="row"><div class="grow"><b>${tr('Moteur local (llama.cpp)')}</b><span class="tag-s acc">${tr('cette machine')}</span>
        <small>${tr('{n} modèles installés · Réglages → Modèles', { n: v.localModels })}</small></div></div>
      ${admin ? '' : `<p class="fine">${tr('Réservé aux administrateurs.')}</p>`}
      <label class="switch-row" style="margin-top:12px"><span class="switch"><input type="checkbox" id="pvExt" ${v.allowExternal ? 'checked' : ''} ${admin ? '' : 'disabled'}><i></i></span>
        ${tr('Autoriser les API externes')}</label>
      <p class="fine">${tr("Désactivé par défaut. Une API externe reçoit le contenu des conversations qui utilisent ses modèles : à n'autoriser que si la politique de l'entreprise le permet.")}</p>
      <div class="ap-actions"><button class="btn primary" data-add="server" ${admin ? '' : 'disabled'}>${icon('plus')} ${tr("Serveur de l'entreprise")}</button>
        <button class="btn" data-add="external" ${admin && v.allowExternal ? '' : 'disabled'} title="${v.allowExternal ? '' : tr('Autorise d’abord les API externes')}">${icon('globe')} ${tr('API externe')}</button></div>
      ${formHTML(v)}
      ${v.servers.length ? v.servers.map(serverHTML).join('') : `<p class="fine" style="margin-top:16px">${tr('Aucun serveur distant pour l’instant.')}</p>`}
      <p class="fine" style="margin-top:16px">${tr('Les clés sont rangées à part dans le dossier de Seydam, jamais affichées ni écrites dans les journaux. Si un serveur ne répond plus, Seydam bascule sur un autre modèle disponible.')}</p>`;
  }

  async function act(B, fn, msg) {
    try { const r = await fn(); view = r; if (msg) toast(typeof msg === 'function' ? msg(r) : msg); } catch (e) { toast(e.message, { error: true }); }
    paint(B);
    refreshStatus();  // menu des modèles : les modèles distants y apparaissent ou en disparaissent
  }

  const testMsg = (r) => (r.test?.ok ? tr('{n} modèles trouvés', { n: r.test.models.length }) : r.test?.error || '');

  async function render(B) {
    paint(B);
    try { view = await api('/api/providers'); } catch (e) { if (!/403/.test(e.message)) toast(e.message, { error: true }); }
    paint(B);
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      const box = t.closest('[data-pid]'), pid = box?.dataset.pid, model = t.closest('[data-model]')?.dataset.model;
      if (t.dataset.add) { adding = t.dataset.add; paint(B); $('#pvUrl')?.focus(); return; }
      if (t.dataset.cancel !== undefined) { adding = null; paint(B); return; }
      if (t.dataset.save !== undefined) {
        const json = { kind: adding, name: $('#pvName').value.trim(), url: $('#pvUrl').value.trim(), apiKey: $('#pvKey').value };
        t.disabled = true; t.textContent = tr('Connexion…');
        try { const r = await api('/api/providers', { json }); adding = null; openModels.add(r.id); view = r; toast(testMsg(r), { error: !r.test?.ok, ms: 6000 }); }
        catch (err) { toast(err.message, { error: true }); t.disabled = false; t.textContent = tr('Ajouter et tester'); return; }
        paint(B); refreshStatus(); return;
      }
      if (t.dataset.test !== undefined) {
        t.disabled = true; t.textContent = tr('Connexion…');
        return act(B, async () => { const r = await api(`/api/providers/${encodeURIComponent(pid)}/test`, { json: {} }); toast(testMsg(r), { error: !r.test.ok, ms: 6000 }); return r; });
      }
      if (t.dataset.measure !== undefined) {
        t.disabled = true; t.textContent = tr('Mesure…');
        return act(B, () => api(`/api/providers/${encodeURIComponent(pid)}/measure`, { json: { model } }),
          (r) => tr('{tps} tok/s · premier mot en {s} s', { tps: I18N.number(r.measure.tps || 0), s: I18N.number(r.measure.ttft) }));
      }
      if (t.dataset.key !== undefined) {
        const k = prompt(tr("Nouvelle clé d'API (laisser vide pour retirer la clé) :"), '');
        if (k === null) return;
        return act(B, () => api(`/api/providers/${encodeURIComponent(pid)}`, { method: 'PUT', json: { apiKey: k } }), tr('Enregistré'));
      }
      if (t.dataset.remove !== undefined) {
        const s = view.servers.find((x) => x.id === pid);
        if (!confirm(tr('Retirer « {name} » et sa clé ? Ses modèles ne seront plus proposés.', { name: s?.name || pid }))) return;
        return act(B, () => api(`/api/providers/${encodeURIComponent(pid)}`, { method: 'DELETE' }));
      }
    };
    if (!B.dataset.pvToggle) {  // liste des modèles dépliée : gardée d'un rendu à l'autre (un seul écouteur)
      B.dataset.pvToggle = '1';
      B.addEventListener('toggle', (e) => { const d = e.target.closest?.('[data-models]'); const pid = d?.closest('[data-pid]')?.dataset.pid; if (pid) { if (d.open) openModels.add(pid); else openModels.delete(pid); } }, true);
    }
    B.onchange = (e) => {
      const el = e.target, pid = el.closest('[data-pid]')?.dataset.pid, model = el.closest('[data-model]')?.dataset.model;
      if (el.id === 'pvExt') {
        if (el.checked && !confirm(tr("Autoriser les API externes ? Les conversations qui utiliseront leurs modèles quitteront l'entreprise."))) { el.checked = false; return; }
        return act(B, () => api('/api/providers/policy', { method: 'PUT', json: { allowExternal: el.checked } }));
      }
      if (el.dataset.enable !== undefined) return act(B, () => api(`/api/providers/${encodeURIComponent(pid)}`, { method: 'PUT', json: { enabled: el.checked } }));
      if (el.dataset.autopick !== undefined) return act(B, () => api(`/api/providers/${encodeURIComponent(pid)}`, { method: 'PUT', json: { autoPick: el.checked } }), tr('Enregistré'));
      if (el.dataset.menable !== undefined) return act(B, () => api(`/api/providers/${encodeURIComponent(pid)}/models`, { method: 'PUT', json: { model, enabled: el.checked } }));
      if (el.dataset.role) {
        const roles = [...el.closest('[data-model]').querySelectorAll('[data-role]:checked')].map((x) => x.dataset.role);
        if (!roles.length) { el.checked = true; return toast(tr('Garde au moins un rôle.'), { error: true }); }
        return act(B, () => api(`/api/providers/${encodeURIComponent(pid)}/models`, { method: 'PUT', json: { model, roles } }), tr('Rôles enregistrés'));
      }
    };
  }

  window.ProvidersUI = { render };
})();
