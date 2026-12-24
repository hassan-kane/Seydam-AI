/* Outils connectés : réglages des sources MCP et OpenAPI, accord avant appel, libellés dans la conversation. */
(() => {
  const APPROVAL = { ask: nt('Toujours demander'), read: nt('Lecture seule sans demander'), all: nt('Tout autoriser') };
  const STATE_TXT = [nt('connecté'), nt('prêt'), nt('erreur'), nt('désactivé')];  // états envoyés par le serveur
  const STATE_CLS = { 'connecté': 'acc', 'prêt': 'acc', erreur: 'err' };
  const isConnected = (n) => /^(mcp|api)__/.test(n || '');
  const split = (n) => { const m = /^(mcp|api)__([A-Za-z0-9_-]+?)__(.+)$/.exec(n || ''); return m ? { kind: m[1], source: m[2], tool: m[3] } : null; };

  // Libellé d'un appel d'outil connecté dans la liste des étapes : « source · outil »
  function label(n) { const p = split(n); return p ? ['plug', `${p.source.replace(/^compte-/, '')} · ${p.tool}`] : null; }

  // Carte d'accord avant d'utiliser un outil connecté
  function approvalHTML(a) {
    const p = a.preview || {};
    const risk = p.destructive ? `<span class="tag-s err">${tr('peut supprimer ou modifier')}</span>` : p.readOnly ? `<span class="tag-s">${tr('lecture seule')}</span>` : `<span class="tag-s warn">${tr('action')}</span>`;
    return `<div class="approval" data-ap="${a.id}"><div class="ap-head"><span class="ap-ic">${icon('plug')}</span><b>${tr('Utiliser un outil connecté')}</b>
        <code class="ap-target">${esc(p.target || a.name)}</code>${risk}</div>
      ${p.description ? `<div class="mcp-desc">${esc(p.description)}</div>` : ''}
      ${p.args && p.args !== '{}' ? `<pre class="ap-cmd"><code>${esc(p.args)}</code></pre>` : ''}
      <div class="ap-actions"><button type="button" class="btn primary" data-ok="1">${tr('Autoriser')}</button>
      <button type="button" class="btn" data-ok="1" data-always="1" title="${tr('Pour la suite de cette réponse')}">${tr('Toujours autoriser cet outil')}</button>
      <button type="button" class="btn ghost" data-ok="0">${tr('Refuser')}</button></div></div>`;
  }

  let view = null, adding = null;
  // Modifier les outils connectés est réservé aux administrateurs (le serveur refuse aussi) : les autres ne font que lire.
  const isAdmin = () => (S.status?.user?.perms || []).includes('outils.admin');   // ajouter et configurer

  function sourceHTML(s) {
    const where = s.kind === 'openapi' ? `API · ${esc(s.baseUrl || '')}` : s.url ? `${s.type === 'sse' ? 'SSE' : 'HTTP'} · ${esc(s.url)}` : `<code>${esc([s.command, ...(s.args || [])].join(' '))}</code>`;
    const secrets = Object.keys(s.env || s.headers || {}), admin = isAdmin();
    const tools = s.tools.length ? s.tools.map((t) => `<label class="mcp-tool"><span class="switch"><input type="checkbox" data-tool="${esc(t.name)}" ${t.enabled ? 'checked' : ''} ${admin ? '' : 'disabled'}><i></i></span>
        <span><b>${esc(t.name)}</b>${t.readOnly ? `<span class="tag-s">${tr('lecture')}</span>` : ''}<small>${esc(t.description)}</small></span></label>`).join('')
      : `<p class="fine">${tr('Outils pas encore lus : clique sur « Tester ».')}</p>`;
    return `<div class="mcp-src" data-kind="${s.kind}" data-name="${esc(s.name)}">
      <div class="row"><div class="grow"><b>${esc(s.title || s.name)}</b><span class="tag-s">${s.kind === 'openapi' ? 'OpenAPI' : 'MCP'}</span>
        <span class="tag-s ${STATE_CLS[s.state] || ''}">${esc(s.disabled ? tr('désactivé') : tr(s.state))}</span>
        <small>${where}${secrets.length ? ' · ' + tr('secrets : {names} (masqués)', { names: secrets.map(esc).join(', ') }) : ''}</small>
        ${s.error ? `<small class="mcp-err">${esc(s.error)}</small>` : ''}</div>
        ${admin ? `<select data-approval title="${tr('Accord avant chaque appel')}">${Object.entries(APPROVAL).map(([k, v]) => `<option value="${k}" ${s.approval === k ? 'selected' : ''}>${tr(v)}</option>`).join('')}</select>
        <label class="switch" title="${tr('Activer')}"><input type="checkbox" data-enable ${s.disabled ? '' : 'checked'}><i></i></label>
        <button class="btn" data-test>${tr('Tester')}</button><button class="btn danger" data-remove title="${tr('Supprimer')}">${icon('trash')}</button>`
        : `<span class="tag-s" title="${tr('Accord avant chaque appel')}">${tr(APPROVAL[s.approval] || APPROVAL.ask)}</span>`}</div>
      <details class="mcp-tools"><summary>${tr('{n} outils', { n: s.tools.length })}</summary>${tools}</details></div>`;
  }

  function formHTML() {
    if (adding === 'mcp') return `<div class="mcp-form"><h4>${tr('Ajouter un serveur MCP')}</h4>
      <div class="field"><input id="mcpName" placeholder="${tr('Nom (ex. fichiers, github)')}"></div>
      <div class="field"><input id="mcpCmd" placeholder="${esc(tr('Commande locale (ex. {example})', { example: 'npx -y @modelcontextprotocol/server-filesystem C:\\Docs' }))}"></div>
      <p class="fine">${tr('… ou une adresse distante :')}</p>
      <div class="field"><input id="mcpUrl" placeholder="https://exemple.com/mcp"></div>
      <div class="field"><textarea id="mcpEnv" rows="2" placeholder="${tr("Secrets, un par ligne : NOM=valeur (variables d'environnement, ou en-têtes HTTP pour une adresse : Authorization=Bearer …)")}"></textarea></div>
      <div class="ap-actions"><button class="btn primary" data-save="mcp">${tr('Ajouter')}</button><button class="btn ghost" data-cancel>${tr('Annuler')}</button></div></div>`;
    if (adding === 'import') return `<div class="mcp-form"><h4>${tr('Importer une configuration')}</h4>
      <p class="fine">${tr("Colle un JSON « mcpServers », le format standard des applications d'IA et des éditeurs de code. Les secrets seront rangés à part et masqués.")}</p>
      <div class="field"><textarea id="mcpJson" rows="8" placeholder='{"mcpServers": {"fichiers": {"command": "npx", "args": ["-y", "…"]}}}'></textarea></div>
      <div class="ap-actions"><button class="btn primary" data-save="import">${tr('Importer')}</button><button class="btn ghost" data-cancel>${tr('Annuler')}</button></div></div>`;
    if (adding === 'openapi') return `<div class="mcp-form"><h4>${tr('Connecter une API (OpenAPI)')}</h4>
      <p class="fine">${tr("Chaque opération de l'API devient un outil. Les lectures (GET) passent sans demander, le reste attend ton accord (modifiable).")}</p>
      <div class="field"><input id="apiName" placeholder="${tr('Nom (ex. meteo)')}"><input id="apiBase" placeholder="${tr('Adresse de base (si absente de la spécification)')}"></div>
      <div class="field"><textarea id="apiSpec" rows="8" placeholder="${tr('Spécification OpenAPI (JSON ou YAML)')}"></textarea></div>
      <div class="field"><textarea id="apiHdr" rows="2" placeholder="${tr('En-têtes secrets, un par ligne : Authorization=Bearer …')}"></textarea></div>
      <div class="ap-actions"><button class="btn primary" data-save="openapi">${tr('Connecter')}</button><button class="btn ghost" data-cancel>${tr('Annuler')}</button></div></div>`;
    return '';
  }

  function pairs(txt) {
    const o = {};
    for (const line of (txt || '').split('\n')) { const i = line.indexOf('='); if (i > 0) o[line.slice(0, i).trim()] = line.slice(i + 1).trim(); }
    return o;
  }
  function splitCmd(s) { return (s.match(/"[^"]*"|\S+/g) || []).map((x) => x.replace(/^"|"$/g, '')); }

  function paint(B) {
    const v = view || { sources: [] }, admin = isAdmin();
    if (!admin) adding = null;
    B.innerHTML = `<h3>${tr('Outils connectés')}</h3><section class="cx" id="cxZone"></section>${window.Connecteurs ? `<h4>${tr('Outils communs')}</h4>` : ''}
      <p class="sub">${tr('Seydam peut agir dans tes applications via le protocole MCP (Model Context Protocol) ou une API décrite par OpenAPI. Les outils actifs sont proposés au modèle (les {n} plus pertinents à chaque message). Avant chaque action, ton accord est demandé selon le niveau choisi.', { n: v.maxTools || 12 })}</p>
      ${admin ? `<div class="ap-actions"><button class="btn primary" data-add="mcp">${icon('plus')} ${tr('Serveur MCP')}</button>
        <button class="btn" data-add="import">${icon('upload')} ${tr('Importer une config')}</button>
        <button class="btn" data-add="openapi">${icon('globe')} ${tr('API OpenAPI')}</button></div>`
        : `<p class="fine" data-mcp-readonly>${tr('Lecture seule : seuls les administrateurs peuvent ajouter, régler ou retirer des outils connectés.')}</p>`}
      ${formHTML()}
      ${v.sources.length ? v.sources.map(sourceHTML).join('') : `<p class="fine" style="margin-top:16px">${tr("Aucun outil connecté pour l'instant.")}</p>`}
      <p class="fine" style="margin-top:16px">${tr("Un serveur MCP local est un programme qui s'exécute sur ta machine avec tes droits : n'ajoute que des serveurs de confiance. Les secrets sont stockés à part dans ton dossier Seydam et n'apparaissent jamais dans les journaux.")}</p>`;
    window.Connecteurs?.monter($('#cxZone', B));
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
      if (!isAdmin()) return;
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
        return act(B, async () => { const r = await api('/api/mcp/import', { json: { text } }); toast(tr('{n} serveurs importés', { n: r.added.length })); return r; });
      }
      if (t.dataset.save === 'openapi') {
        const entry = { spec: $('#apiSpec').value, baseUrl: $('#apiBase').value.trim() || undefined, headers: pairs($('#apiHdr').value) };
        const name = $('#apiName').value || 'api'; adding = null;
        return act(B, async () => { const r = await api('/api/mcp/source', { json: { kind: 'openapi', name, entry } }); await api('/api/mcp/test', { json: { kind: 'openapi', name: r.name } }).catch(() => {}); return api('/api/mcp'); });
      }
      if (t.dataset.test !== undefined) {
        t.disabled = true; t.textContent = tr('Connexion…');
        return act(B, async () => { try { const r = await api('/api/mcp/test', { json: id }); toast(`${id.name} : ${tr('{n} outils', { n: r.count })}`); return r; } catch (err) { toast(err.message, { error: true }); return api('/api/mcp'); } });
      }
      if (t.dataset.remove !== undefined) {
        if (!confirm(tr('Supprimer « {name} » et ses secrets ?', { name: id.name }))) return;
        return act(B, () => api('/api/mcp/remove', { json: id }));
      }
    };
    B.onchange = (e) => {
      const el = e.target, src = el.closest('.mcp-src'); if (!src || !isAdmin()) return;
      const id = { kind: src.dataset.kind, name: src.dataset.name };
      if (el.dataset.approval !== undefined) act(B, () => api('/api/mcp/update', { json: { ...id, approval: el.value } }));
      else if (el.dataset.enable !== undefined) act(B, () => api('/api/mcp/update', { json: { ...id, disabled: !el.checked } }));
      else if (el.dataset.tool) act(B, () => api('/api/mcp/update', { json: { ...id, tool: el.dataset.tool, enabled: el.checked } }));
    };
  }

  window.MCPUI = { isConnected, label, approvalHTML, render };
})();
