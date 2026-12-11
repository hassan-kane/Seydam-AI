/* Outils connectés : réglages des sources MCP et OpenAPI, accord avant appel, libellés dans la conversation. */
(() => {
  const APPROVAL = { ask: 'Toujours demander', read: 'Lecture seule sans demander', all: 'Tout autoriser' };
  const STATE_CLS = { 'connecté': 'acc', 'prêt': 'acc', erreur: 'err' };
  const isConnected = (n) => /^(mcp|api)__/.test(n || '');
  const split = (n) => { const m = /^(mcp|api)__([A-Za-z0-9_-]+?)__(.+)$/.exec(n || ''); return m ? { kind: m[1], source: m[2], tool: m[3] } : null; };

  // Libellé d'un appel d'outil connecté dans la liste des étapes : « source · outil »
  function label(n) { const p = split(n); return p ? ['plug', `${p.source} · ${p.tool}`] : null; }

  // Carte d'accord avant d'utiliser un outil connecté
  function approvalHTML(a) {
    const p = a.preview || {};
    const risk = p.destructive ? '<span class="tag-s err">peut supprimer ou modifier</span>' : p.readOnly ? '<span class="tag-s">lecture seule</span>' : '<span class="tag-s warn">action</span>';
    return `<div class="approval" data-ap="${a.id}"><div class="ap-head"><span class="ap-ic">${icon('plug')}</span><b>Utiliser un outil connecté</b>
        <code class="ap-target">${esc(p.target || a.name)}</code>${risk}</div>
      ${p.description ? `<div class="mcp-desc">${esc(p.description)}</div>` : ''}
      ${p.args && p.args !== '{}' ? `<pre class="ap-cmd"><code>${esc(p.args)}</code></pre>` : ''}
      <div class="ap-actions"><button type="button" class="btn primary" data-ok="1">Autoriser</button>
      <button type="button" class="btn" data-ok="1" data-always="1" title="Pour la suite de cette réponse">Toujours autoriser cet outil</button>
      <button type="button" class="btn ghost" data-ok="0">Refuser</button></div></div>`;
  }

  let view = null, adding = null;

  function sourceHTML(s) {
    const where = s.kind === 'openapi' ? `API · ${esc(s.baseUrl || '')}` : s.url ? `${s.type === 'sse' ? 'SSE' : 'HTTP'} · ${esc(s.url)}` : `<code>${esc([s.command, ...(s.args || [])].join(' '))}</code>`;
    const secrets = Object.keys(s.env || s.headers || {});
    const tools = s.tools.length ? s.tools.map((t) => `<label class="mcp-tool"><span class="switch"><input type="checkbox" data-tool="${esc(t.name)}" ${t.enabled ? 'checked' : ''}><i></i></span>
        <span><b>${esc(t.name)}</b>${t.readOnly ? '<span class="tag-s">lecture</span>' : ''}<small>${esc(t.description)}</small></span></label>`).join('')
      : '<p class="fine">Outils pas encore lus : clique sur « Tester ».</p>';
    return `<div class="mcp-src" data-kind="${s.kind}" data-name="${esc(s.name)}">
      <div class="row"><div class="grow"><b>${esc(s.title || s.name)}</b><span class="tag-s">${s.kind === 'openapi' ? 'OpenAPI' : 'MCP'}</span>
        <span class="tag-s ${STATE_CLS[s.state] || ''}">${esc(s.disabled ? 'désactivé' : s.state)}</span>
        <small>${where}${secrets.length ? ` · secrets : ${secrets.map(esc).join(', ')} (masqués)` : ''}</small>
        ${s.error ? `<small class="mcp-err">${esc(s.error)}</small>` : ''}</div>
        <select data-approval title="Accord avant chaque appel">${Object.entries(APPROVAL).map(([k, v]) => `<option value="${k}" ${s.approval === k ? 'selected' : ''}>${v}</option>`).join('')}</select>
        <label class="switch" title="Activer"><input type="checkbox" data-enable ${s.disabled ? '' : 'checked'}><i></i></label>
        <button class="btn" data-test>Tester</button><button class="btn danger" data-remove title="Supprimer">${icon('trash')}</button></div>
      <details class="mcp-tools"><summary>${s.tools.length} outil${s.tools.length > 1 ? 's' : ''}</summary>${tools}</details></div>`;
  }

  function formHTML() {
    if (adding === 'mcp') return `<div class="mcp-form"><h4>Ajouter un serveur MCP</h4>
      <div class="field"><input id="mcpName" placeholder="Nom (ex. fichiers, github)"></div>
      <div class="field"><input id="mcpCmd" placeholder="Commande locale (ex. npx -y @modelcontextprotocol/server-filesystem C:\\Docs)"></div>
      <p class="fine">… ou une adresse distante :</p>
      <div class="field"><input id="mcpUrl" placeholder="https://exemple.com/mcp"></div>
      <div class="field"><textarea id="mcpEnv" rows="2" placeholder="Secrets, un par ligne : NOM=valeur (variables d'environnement, ou en-têtes HTTP pour une adresse : Authorization=Bearer …)"></textarea></div>
      <div class="ap-actions"><button class="btn primary" data-save="mcp">Ajouter</button><button class="btn ghost" data-cancel>Annuler</button></div></div>`;
    if (adding === 'import') return `<div class="mcp-form"><h4>Importer une configuration</h4>
      <p class="fine">Colle le JSON « mcpServers » de Claude Desktop, Claude Code, Cursor ou VS Code. Les secrets seront rangés à part et masqués.</p>
      <div class="field"><textarea id="mcpJson" rows="8" placeholder='{"mcpServers": {"fichiers": {"command": "npx", "args": ["-y", "…"]}}}'></textarea></div>
      <div class="ap-actions"><button class="btn primary" data-save="import">Importer</button><button class="btn ghost" data-cancel>Annuler</button></div></div>`;
    if (adding === 'openapi') return `<div class="mcp-form"><h4>Connecter une API (OpenAPI)</h4>
      <p class="fine">Chaque opération de l'API devient un outil. Les lectures (GET) passent sans demander, le reste attend ton accord (modifiable).</p>
      <div class="field"><input id="apiName" placeholder="Nom (ex. meteo)"><input id="apiBase" placeholder="Adresse de base (si absente de la spécification)"></div>
      <div class="field"><textarea id="apiSpec" rows="8" placeholder="Spécification OpenAPI (JSON ou YAML)"></textarea></div>
      <div class="field"><textarea id="apiHdr" rows="2" placeholder="En-têtes secrets, un par ligne : Authorization=Bearer …"></textarea></div>
      <div class="ap-actions"><button class="btn primary" data-save="openapi">Connecter</button><button class="btn ghost" data-cancel>Annuler</button></div></div>`;
    return '';
  }

  function pairs(txt) {
    const o = {};
    for (const line of (txt || '').split('\n')) { const i = line.indexOf('='); if (i > 0) o[line.slice(0, i).trim()] = line.slice(i + 1).trim(); }
    return o;
  }
  function splitCmd(s) { return (s.match(/"[^"]*"|\S+/g) || []).map((x) => x.replace(/^"|"$/g, '')); }

  function paint(B) {
    const v = view || { sources: [] };
    B.innerHTML = `<h3>Outils connectés</h3>
      <p class="sub">Seydam peut agir dans tes applications via le protocole MCP (Model Context Protocol) ou une API décrite par OpenAPI.
        Les outils actifs sont proposés au modèle (les ${v.maxTools || 12} plus pertinents à chaque message). Avant chaque action, ton accord est demandé selon le niveau choisi.</p>
      <div class="ap-actions"><button class="btn primary" data-add="mcp">${icon('plus')} Serveur MCP</button>
        <button class="btn" data-add="import">${icon('upload')} Importer une config</button>
        <button class="btn" data-add="openapi">${icon('globe')} API OpenAPI</button></div>
      ${formHTML()}
      ${v.sources.length ? v.sources.map(sourceHTML).join('') : '<p class="fine" style="margin-top:16px">Aucun outil connecté pour l\'instant.</p>'}
      <p class="fine" style="margin-top:16px">Un serveur MCP local est un programme qui s'exécute sur ta machine avec tes droits : n'ajoute que des serveurs de confiance.
        Les secrets sont stockés à part dans ton dossier Seydam et n'apparaissent jamais dans les journaux.</p>`;
  }

  async function act(B, fn) {
    try { view = await fn(); } catch (e) { toast(e.message, { error: true }); }
    paint(B);
  }

  async function render(B) {
    paint(B);
    try { view = await api('/api/mcp'); } catch (e) { toast(e.message, { error: true }); }
    paint(B);
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      const src = t.closest('.mcp-src'), id = src && { kind: src.dataset.kind, name: src.dataset.name };
      if (t.dataset.add) { adding = t.dataset.add; paint(B); return; }
      if (t.dataset.cancel !== undefined) { adding = null; paint(B); return; }
      if (t.dataset.save === 'mcp') {
        const url = $('#mcpUrl').value.trim(), cmd = splitCmd($('#mcpCmd').value.trim()), sec = pairs($('#mcpEnv').value);
        const entry = url ? { url, headers: sec } : { command: cmd[0], args: cmd.slice(1), env: sec };
        t.disabled = true; adding = null;
        return act(B, async () => { const r = await api('/api/mcp/source', { json: { kind: 'mcp', name: $('#mcpName')?.value || 'mcp', entry } }); return r; });
      }
      if (t.dataset.save === 'import') {
        const text = $('#mcpJson').value; adding = null;
        return act(B, async () => { const r = await api('/api/mcp/import', { json: { text } }); toast(`${r.added.length} serveur(s) importé(s)`); return r; });
      }
      if (t.dataset.save === 'openapi') {
        const entry = { spec: $('#apiSpec').value, baseUrl: $('#apiBase').value.trim() || undefined, headers: pairs($('#apiHdr').value) };
        const name = $('#apiName').value || 'api'; adding = null;
        return act(B, async () => { const r = await api('/api/mcp/source', { json: { kind: 'openapi', name, entry } }); await api('/api/mcp/test', { json: { kind: 'openapi', name: r.name } }).catch(() => {}); return api('/api/mcp'); });
      }
      if (t.dataset.test !== undefined) {
        t.disabled = true; t.textContent = 'Connexion…';
        return act(B, async () => { try { const r = await api('/api/mcp/test', { json: id }); toast(`${id.name} : ${r.count} outil(s)`); return r; } catch (err) { toast(err.message, { error: true }); return api('/api/mcp'); } });
      }
      if (t.dataset.remove !== undefined) {
        if (!confirm(`Supprimer « ${id.name} » et ses secrets ?`)) return;
        return act(B, () => api('/api/mcp/remove', { json: id }));
      }
    };
    B.onchange = (e) => {
      const el = e.target, src = el.closest('.mcp-src'); if (!src) return;
      const id = { kind: src.dataset.kind, name: src.dataset.name };
      if (el.dataset.approval !== undefined) act(B, () => api('/api/mcp/update', { json: { ...id, approval: el.value } }));
      else if (el.dataset.enable !== undefined) act(B, () => api('/api/mcp/update', { json: { ...id, disabled: !el.checked } }));
      else if (el.dataset.tool) act(B, () => api('/api/mcp/update', { json: { ...id, tool: el.dataset.tool, enabled: el.checked } }));
    };
  }

  window.MCPUI = { isConnected, label, approvalHTML, render };
})();
