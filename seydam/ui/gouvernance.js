// Gouvernance de la donnée et pilotage.
//  · Réglages → Gouvernance (gouvernance.admin ; journal des envois avec audit.read) : étiquettes, règles de sortie,
//    masquage, rétention, journal des envois vers les modèles distants (jamais de contenu).
//  · Réglages → Pilotage (pilotage.read / pilotage.admin) : consommation, coûts, latences, énergie, quotas.
//  · Étiquette de la conversation dans la barre de saisie (pastille), envoyée avec le message.
// Graphiques en SVG fait main, sans dépendance. Se branche sur app.js comme org.js (renderTab enveloppée).
(function () {
  const can = (p) => window.can?.(p);
  const LABEL = { public: nt('public'), interne: nt('interne'), confidentiel: nt('confidentiel'), secret: nt('secret') };
  const LABEL_HELP = { public: nt('peut être publié'), interne: nt("réservé à l'entreprise"), confidentiel: nt('accès restreint'), secret: nt('ne quitte jamais cette machine') };
  const DEST = { local: nt('cette machine seulement'), serveur: nt("jusqu'aux serveurs de l'entreprise"), externe: nt("jusqu'aux API externes") };
  const MASK = { non: nt('jamais'), externe: nt('vers les API externes'), distant: nt('vers tout modèle distant') };
  const TYPE = { CLE: nt('clés et jetons'), EMAIL: nt('adresses e-mail'), IBAN: nt('IBAN'), CARTE: nt('numéros de carte'), NIR: nt('n° de sécurité sociale'),
    TEL: nt('téléphones'), IP: nt('adresses IP') };
  const SORTE = { local: nt('local'), serveur: nt("serveur de l'entreprise"), externe: nt('API externe') };
  const SOURCE = { discussion: nt('discussion'), atelier: nt('Atelier'), studio: nt('Studio'), recherche: nt('recherche'), tache: nt('tâche programmée'),
    relais: nt('API /v1'), titre: nt('titre'), design: nt('Design'), competence: nt('compétence'), vocal: nt('vocal'), mesure: nt('mesure'), autre: nt('autre') };
  const PERIODE = { jour: nt("aujourd'hui"), semaine: nt('7 jours'), mois: nt('ce mois-ci'), trimestre: nt('90 jours'), annee: nt('cette année') };
  const GROUPE = { utilisateur: nt('Par utilisateur'), equipe: nt('Par équipe'), modele: nt('Par modèle'), fournisseur: nt('Par fournisseur'), source: nt('Par origine') };
  const ORIGINE = { 'réglée': nt('réglée'), 'mesurée': nt('mesurée (nvidia-smi)'), 'estimée': nt('estimée') };
  // libellés des valeurs renvoyées dans « Valeur invalide : {name}. » (traduits par I18N.err)
  nt("prix d'entrée"); nt('prix de sortie'); nt('prix du kWh'); nt('puissance'); nt('jetons par jour'); nt('budget par mois');
  nt('Cet ordinateur'); nt('sans équipe');
  const PURGE_SIM = nt('Seraient supprimés : {c} conversation(s), {e} envoi(s) journalisé(s), {k} ligne(s) de consommation.');
  const PURGE_DONE = nt('Supprimés : {c} conversation(s), {e} envoi(s) journalisé(s), {k} ligne(s) de consommation.');
  const labName = (l) => (LABEL[l] ? tr(LABEL[l]) : l || '—');
  const opts = (map, sel, empty) => (empty !== undefined ? `<option value="">${esc(empty)}</option>` : '')
    + Object.entries(map).map(([k, v]) => `<option value="${k}" ${k === sel ? 'selected' : ''}>${esc(tr(v))}</option>`).join('');
  const num = (n, d = 0) => I18N.number(+n || 0, { maximumFractionDigits: d });
  const money = (n, cur) => `${I18N.number(+n || 0, { minimumFractionDigits: 2, maximumFractionDigits: +n > 0 && +n < 1 ? 4 : 2 })} ${esc(cur || '€')}`;
  const ms = (v) => (v == null ? '—' : v >= 1000 ? `${num(v / 1000, 1)} s` : `${num(v)} ms`);

  // ── Pastille d'étiquette dans la barre de saisie ────────────────────────────
  const G = { moi: null, pending: null };
  async function loadMoi() { try { G.moi = await api('/api/gouvernance/moi'); } catch { G.moi = null; } paintChip(); }
  const effective = () => S.conv?.label || G.pending || G.moi?.defaut || 'interne';
  function paintChip() {
    let b = $('#labelBtn');
    if (!b) {
      const deep = $('#deepBtn'); if (!deep) return;
      deep.insertAdjacentHTML('afterend', `<div class="label-pick"><button type="button" class="toggle-chip label-chip" id="labelBtn" aria-haspopup="menu" aria-expanded="false">${icon('lock')}<span class="lbl" id="labelName"></span></button>
        <div class="model-menu label-menu" id="labelMenu" role="menu" hidden data-i18n-skip></div></div>`);
      b = $('#labelBtn');
      b.onclick = (e) => { e.stopPropagation(); toggleMenu(); };
      $('#labelMenu').onclick = (e) => { const it = e.target.closest('[data-label]'); if (it) choose(it.dataset.label); };
      document.addEventListener('click', (e) => { if (!e.target.closest('.label-pick')) toggleMenu(false); });
    }
    if (S.conv?.id && S.conv.label) G.pending = null;  // l'étiquette choisie avant l'envoi est maintenant celle de la conversation
    const l = effective();
    b.dataset.level = l;
    b.title = tr('Sensibilité de la conversation : {label} ({help})', { label: labName(l), help: tr(LABEL_HELP[l] || '') });
    $('#labelName').textContent = labName(l);
  }
  function toggleMenu(open = $('#labelMenu')?.hidden) {
    const m = $('#labelMenu'); if (!m) return;
    m.hidden = !open; $('#labelBtn').setAttribute('aria-expanded', !!open);
    if (!open) return;
    const cur = effective(), floor = G.moi?.defaut || 'public', admin = G.moi?.admin, rank = (x) => Object.keys(LABEL).indexOf(x);
    const regle = G.moi?.regles || {};
    m.innerHTML = `<div class="mm-title">${tr('Sensibilité de la conversation')}</div>` + Object.keys(LABEL).map((k) => {
      const off = !admin && rank(k) < rank(floor);
      return `<button type="button" class="mm-item" role="menuitemradio" aria-checked="${k === cur}" data-label="${k}" ${off ? 'disabled' : ''}>
        <span class="lab-dot" data-level="${k}"></span><span class="txt"><b>${esc(labName(k))}</b><small>${esc(tr(LABEL_HELP[k]))} · ${esc(tr(DEST[regle[k]] || ''))}</small></span></button>`;
    }).join('') + `<p class="fine label-fine">${tr("L'étiquette décide jusqu'où partent les messages : un modèle non permis est remplacé par un modèle permis.")}</p>`;
  }
  async function choose(l) {
    toggleMenu(false);
    if (S.conv?.id) {
      try { const r = await api(`/api/conversations/${encodeURIComponent(S.conv.id)}/label`, { method: 'PUT', json: { label: l } }); S.conv.label = r.label; }
      catch (e) { toast(e.message, { error: true }); }
    } else G.pending = l;
    paintChip();
  }
  window.Gouv = {
    // étiquette envoyée avec un message : nouvelle conversation, ou conversation pas encore étiquetée
    labelFor: (conv) => (conv?.id && conv.label ? undefined : (G.pending || undefined)),
    sent: () => { G.pending = null; },
  };
  const _rm = renderMessages;
  renderMessages = function (...a) { const r = _rm.apply(this, a); try { paintChip(); } catch { /* barre absente */ } return r; };

  // ── Onglets des Réglages ────────────────────────────────────────────────────
  const tabsOk = { gouv: () => can('gouvernance.admin') || can('audit.read'), pilot: () => can('pilotage.read') || can('pilotage.admin') };
  function syncTabs() {
    const tabs = $('#tabs'); if (!tabs) return;
    const after = tabs.querySelector('[data-tab="providers"]') || tabs.lastElementChild;
    [['pilot', 'chart', nt('Pilotage')], ['gouv', 'shield', nt('Gouvernance')]].forEach(([id, ic, name]) => {
      let b = tabs.querySelector(`[data-tab="${id}"]`);
      if (!b) { after.insertAdjacentHTML('afterend', `<button data-tab="${id}"><span>${icon(ic)}</span><span>${tr(name)}</span></button>`); b = tabs.querySelector(`[data-tab="${id}"]`); }
      b.hidden = !tabsOk[id]();
    });
  }
  const _refresh = refreshStatus;
  refreshStatus = async function () { try { await _refresh(); } finally { try { syncTabs(); if (!G.moi && S.status?.user) loadMoi(); } catch { /* interface pas prête */ } } };
  const _sel = selectTab;
  selectTab = function (t) { return _sel(tabsOk[t] && !tabsOk[t]() ? 'general' : t); };
  const _render = renderTab;
  renderTab = async function () {
    if (currentTab === 'gouv') return renderGouv($('#tabBody'));
    if (currentTab === 'pilot') return renderPilot($('#tabBody'));
    return _render();
  };
  window.addEventListener('seydam:lang', () => {
    [['gouv', nt('Gouvernance')], ['pilot', nt('Pilotage')]].forEach(([id, n]) => { const o = $(`#tabs [data-tab="${id}"] span:last-child`); if (o) o.textContent = tr(n); });
    paintChip();
  });

  // ── Réglages → Gouvernance ──────────────────────────────────────────────────
  let gsec = 'politique', GD = null, J = { etiquette: '', serveur: '' };
  async function renderGouv(B) {
    if (!can('gouvernance.admin')) gsec = 'journal';
    B.innerHTML = `<p class="sub">${tr('Chargement…')}</p>`;
    try { GD = can('gouvernance.admin') ? await api('/api/gouvernance') : null; } catch (e) { B.innerHTML = `<p class="auth-warn">${esc(e.message)}</p>`; return; }
    drawGouv(B);
  }
  function drawGouv(B) {
    const secs = [['politique', nt('Étiquettes et règles'), 'gouvernance.admin'], ['masquage', nt('Masquage'), 'gouvernance.admin'],
      ['retention', nt('Rétention'), 'gouvernance.admin'], ['journal', nt('Journal des envois'), 'audit.read']].filter(([, , p]) => can(p));
    B.innerHTML = `<h3>${tr('Gouvernance de la donnée')}</h3>
      <p class="sub">${tr("Chaque conversation, collection et projet porte une étiquette de sensibilité. Les règles de sortie sont appliquées avant tout envoi vers un modèle distant, partout : discussion, Atelier, Studio, recherche, tâches programmées et API /v1.")}</p>
      <nav class="org-nav" role="tablist">${secs.map(([id, n]) => `<button type="button" data-gsec="${id}" class="${id === gsec ? 'on' : ''}">${tr(n)}</button>`).join('')}</nav><div id="gouvBody"></div>`;
    B.querySelector('.org-nav').onclick = (e) => { const b = e.target.closest('[data-gsec]'); if (b) { gsec = b.dataset.gsec; drawGouv(B); } };
    const body = $('#gouvBody');
    ({ politique: drawPolitique, masquage: drawMasquage, retention: drawRetention, journal: drawJournal })[gsec](body);
  }
  async function save(changes, msg = tr('Enregistré.')) {
    try { GD = await api('/api/gouvernance', { method: 'PUT', json: changes }); toast(msg); G.moi = null; loadMoi(); }
    catch (e) { toast(e.message, { error: true }); }
    drawGouv($('#tabBody'));
  }
  function drawPolitique(B) {
    const teams = GD.equipesListe || [], cols = GD.collectionsListe || [];
    B.innerHTML = `<h4>${tr('Règles de sortie')}</h4>
      <p class="sub">${tr("Jusqu'où les données de chaque étiquette peuvent aller. Un modèle non permis est remplacé par un modèle permis (local ou serveur de l'entreprise), sinon la demande est refusée avec un message clair.")}</p>
      <table class="gv-table"><thead><tr><th>${tr('Étiquette')}</th><th>${tr('Sortie permise')}</th></tr></thead><tbody>
      ${Object.keys(LABEL).map((l) => `<tr><td><span class="lab-dot" data-level="${l}"></span> <b>${esc(labName(l))}</b> <small>${esc(tr(LABEL_HELP[l]))}</small></td>
        <td><select data-sortie="${l}" aria-label="${tr('Sortie permise')}">${opts(DEST, GD.regles[l]?.sortie)}</select></td></tr>`).join('')}</tbody></table>
      <h4>${tr('Étiquette par défaut')}</h4>
      <div class="field"><label class="grow">${tr("Pour toute l'instance")}</label><select id="gvDefaut">${opts(LABEL, GD.defaut)}</select></div>
      ${teams.length ? `<p class="sub">${tr("Par équipe : un membre ne peut pas descendre sous l'étiquette de son équipe (la plus stricte de ses équipes).")}</p>
        ${teams.map((t) => `<div class="field"><label class="grow">${esc(t.name)}</label><select data-team="${esc(t.id)}">${opts(LABEL, GD.equipes[t.id], tr("celle de l'instance"))}</select></div>`).join('')}` : ''}
      <h4>${tr('Documents')}</h4>
      <div class="field"><label class="grow">${tr('Bibliothèque (dossiers suivis, documents hors collection)')}</label><select id="gvBiblio">${opts(LABEL, GD.bibliotheque, tr('aucune'))}</select></div>
      ${cols.map((c) => `<div class="field"><label class="grow">${tr('Collection « {name} »', { name: esc(c.name) })}</label><select data-coll="${esc(c.id)}">${opts(LABEL, GD.collections[c.id], tr('aucune'))}</select></div>`).join('')}
      <p class="fine">${tr("Un document cité dans une réponse élève l'étiquette de l'envoi (un extrait « confidentiel » ne part jamais vers une API externe).")}</p>
      <h4>${tr('Projets et dossiers de travail')}</h4>
      ${Object.entries(GD.espaces || {}).map(([p, l]) => `<div class="row"><div class="grow"><code>${esc(p)}</code></div><span class="tag-s">${esc(labName(l))}</span><button class="btn" data-esp-del="${esc(p)}">${tr('Retirer')}</button></div>`).join('') || `<p class="fine">${tr('Aucun projet étiqueté.')}</p>`}
      <div class="field"><input id="gvEspPath" class="grow" placeholder="${tr('Chemin du dossier')}" aria-label="${tr('Chemin du dossier')}"><select id="gvEspLab">${opts(LABEL, 'confidentiel')}</select><button class="btn" id="gvEspAdd">${tr('Étiqueter')}</button></div>`;
    B.onchange = async (e) => {
      const t = e.target;
      if (t.dataset.sortie) return save({ regles: { [t.dataset.sortie]: { sortie: t.value } } });
      if (t.id === 'gvDefaut') return save({ defaut: t.value });
      if (t.id === 'gvBiblio') return save({ bibliotheque: t.value || null });
      if (t.dataset.team) return save({ equipes: { [t.dataset.team]: t.value || null } });
      if (t.dataset.coll) {
        try { await api(`/api/gouvernance/collections/${encodeURIComponent(t.dataset.coll)}`, { method: 'PUT', json: { label: t.value || null } }); toast(tr('Enregistré.')); }
        catch (err) { toast(err.message, { error: true }); }
        return renderGouv($('#tabBody'));
      }
    };
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      const put = async (path, label) => {
        try { await api('/api/gouvernance/espaces', { method: 'PUT', json: { path, label } }); toast(tr('Enregistré.')); } catch (err) { toast(err.message, { error: true }); }
        renderGouv($('#tabBody'));
      };
      if (t.dataset.espDel) return put(t.dataset.espDel, null);
      if (t.id === 'gvEspAdd' && $('#gvEspPath').value.trim()) return put($('#gvEspPath').value.trim(), $('#gvEspLab').value);
    };
  }
  function drawMasquage(B) {
    B.innerHTML = `<p class="sub">${tr("Avant un envoi vers un modèle distant, les données sensibles sont remplacées par des jetons (« [EMAIL_1] ») ; la réponse affichée contient les vraies valeurs. Tout se fait sur cette machine, et aucune valeur n'est écrite dans les journaux.")}</p>
      <table class="gv-table"><thead><tr><th>${tr('Étiquette')}</th><th>${tr('Masquer')}</th></tr></thead><tbody>
      ${Object.keys(LABEL).map((l) => `<tr><td><span class="lab-dot" data-level="${l}"></span> <b>${esc(labName(l))}</b></td><td><select data-mask="${l}">${opts(MASK, GD.regles[l]?.masquage)}</select></td></tr>`).join('')}</tbody></table>
      <h4>${tr('Données reconnues')}</h4>
      <div class="gv-checks">${(GD.types || []).map((k) => `<label class="org-chk"><input type="checkbox" data-type="${k}" ${GD.typesMasques.includes(k) ? 'checked' : ''}> ${esc(tr(TYPE[k] || k))}</label>`).join('')}</div>
      <p class="fine">${tr("Cartes vérifiées par l'algorithme de Luhn, IBAN et n° de sécurité sociale par leur clé de contrôle, clés et jetons par leur format ou leur entropie.")}</p>`;
    B.onchange = (e) => {
      const t = e.target;
      if (t.dataset.mask) return save({ regles: { [t.dataset.mask]: { masquage: t.value } } });
      if (t.dataset.type) return save({ typesMasques: [...B.querySelectorAll('[data-type]:checked')].map((x) => x.dataset.type) });
    };
  }
  function drawRetention(B) {
    const r = GD.retention || {}, teams = GD.equipesListe || [];
    const days = (v, attrs) => `<input type="number" min="1" max="36500" step="1" class="gv-days" value="${v || ''}" placeholder="${tr('illimitée')}" ${attrs}>`;
    B.innerHTML = `<p class="sub">${tr("Durée de conservation en jours. Vide : conservé indéfiniment. Rien n'est jamais purgé tant qu'un administrateur n'a pas fixé de durée ; la purge tourne une fois par jour et ne touche jamais une conversation dont une réponse est en cours.")}</p>
      <h4>${tr('Conversations')}</h4>
      <table class="gv-table"><thead><tr><th></th>${Object.keys(LABEL).map((l) => `<th>${esc(labName(l))}</th>`).join('')}</tr></thead><tbody>
      <tr><td>${tr('Toute l\'instance')}</td>${Object.keys(LABEL).map((l) => `<td>${days(r.conversations?.[l], `data-conv="${l}"`)}</td>`).join('')}</tr>
      ${teams.map((t) => `<tr><td>${esc(t.name)}</td>${Object.keys(LABEL).map((l) => `<td>${days(r.equipes?.[t.id]?.[l], `data-tconv="${esc(t.id)}" data-l="${l}"`)}</td>`).join('')}</tr>`).join('')}
      </tbody></table>
      ${teams.length ? `<p class="fine">${tr("Une durée d'équipe remplace celle de l'instance pour les conversations de ses membres (la plus courte de leurs équipes).")}</p>` : ''}
      <h4>${tr('Journaux')}</h4>
      <div class="field"><label class="grow">${tr('Journal des envois vers les modèles distants')}</label>${days(r.envois, 'id="gvRetEnv"')}</div>
      <div class="field"><label class="grow">${tr('Journal de consommation (pilotage)')}</label>${days(r.consommation, 'id="gvRetCons"')}</div>
      <div class="field"><button class="btn primary" id="gvRetSave">${tr('Enregistrer')}</button><button class="btn" id="gvRetSim">${tr('Aperçu de la purge')}</button>
        <button class="btn danger" id="gvRetRun" ${GD.retentionActive ? '' : 'disabled'}>${tr('Purger maintenant')}</button></div>
      <p class="fine" id="gvRetMsg">${GD.derniereRetention ? tr('Dernière purge : {date}', { date: I18N.date(GD.derniereRetention) }) : ''}</p>`;
    const val = (el) => (el.value.trim() ? +el.value : null);
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.id === 'gvRetSave') {
        const conversations = {}, equipes = {};
        B.querySelectorAll('[data-conv]').forEach((x) => { if (val(x)) conversations[x.dataset.conv] = val(x); });
        B.querySelectorAll('[data-tconv]').forEach((x) => { if (val(x)) (equipes[x.dataset.tconv] ||= {})[x.dataset.l] = val(x); });
        return save({ retention: { conversations, equipes, envois: val($('#gvRetEnv')), consommation: val($('#gvRetCons')) } });
      }
      if (t.id === 'gvRetSim' || t.id === 'gvRetRun') {
        if (t.id === 'gvRetRun' && !confirm(tr('Supprimer définitivement les conversations et lignes de journal plus anciennes que les durées réglées ? Cette action est irréversible.'))) return;
        try {
          const x = await api('/api/gouvernance/retention/purger', { json: { simuler: t.id === 'gvRetSim' } });
          $('#gvRetMsg').textContent = tr(x.simulation ? PURGE_SIM : PURGE_DONE, { c: x.conversations, e: x.envois, k: x.consommation });
        } catch (err) { toast(err.message, { error: true }); }
      }
    };
  }
  async function drawJournal(B) {
    const q = new URLSearchParams({ limit: '300', ...(J.etiquette ? { etiquette: J.etiquette } : {}), ...(J.serveur ? { serveur: J.serveur } : {}) });
    B.innerHTML = `<p class="sub">${tr('Chaque envoi vers un modèle distant : qui, quand, vers quel serveur, avec quelle étiquette, combien de jetons, masquage oui ou non. Jamais le contenu.')}</p>
      <div class="field"><select id="gvJLab">${opts(LABEL, J.etiquette, tr('toutes les étiquettes'))}</select>
        <input id="gvJSrv" value="${esc(J.serveur)}" placeholder="${tr('serveur (identifiant)')}" aria-label="${tr('serveur (identifiant)')}">
        <a class="btn" href="/api/gouvernance/journal?format=csv&${q}" download>${icon('download')} CSV</a>
        <a class="btn" href="/api/gouvernance/journal?format=jsonl&${q}" download>${icon('download')} JSONL</a></div><div id="gvJRows"><p class="sub">${tr('Chargement…')}</p></div>`;
    B.onchange = (e) => { if (e.target.id === 'gvJLab') { J.etiquette = e.target.value; drawJournal(B); } if (e.target.id === 'gvJSrv') { J.serveur = e.target.value.trim(); drawJournal(B); } };
    B.onclick = null;
    let rows;
    try { rows = (await api('/api/gouvernance/journal?' + q)).rows; } catch (e) { $('#gvJRows').innerHTML = `<p class="auth-warn">${esc(e.message)}</p>`; return; }
    const masks = (m) => Object.entries(m || {}).map(([k, n]) => `${esc(tr(TYPE[k] || k))} × ${n}`).join(', ');
    $('#gvJRows').innerHTML = rows.length ? `<table class="gv-table gv-journal"><thead><tr><th>${tr('Date')}</th><th>${tr('Compte')}</th><th>${tr('Origine')}</th><th>${tr('Serveur')}</th>
      <th>${tr('Étiquette')}</th><th>${tr('Jetons')}</th><th>${tr('Masquage')}</th></tr></thead><tbody>${rows.map((r) => `<tr>
      <td>${esc(I18N.date(r.t, { dateStyle: 'short', timeStyle: 'medium' }))}</td><td>${esc(r.nom ? tr(r.nom) : r.uid || '')}</td><td>${esc(tr(SOURCE[r.source] || r.source || ''))}</td>
      <td>${esc(r.serveurNom || r.serveur || '')} <small>${esc(tr(SORTE[r.sorte] || r.sorte || ''))}</small></td><td><span class="lab-dot" data-level="${esc(r.etiquette)}"></span> ${esc(labName(r.etiquette))}</td>
      <td>${num(r.jetonsEntree)}${r.estime ? '~' : ''} → ${r.jetonsSortie == null ? '—' : num(r.jetonsSortie)}</td>
      <td>${r.masque ? `${tr('oui')}${masks(r.masques) ? ` <small>${masks(r.masques)}</small>` : ''}` : tr('non')}</td></tr>`).join('')}</tbody></table>
      <p class="fine">${tr('~ : estimation à l\'envoi (le serveur distant n\'a pas renvoyé le nombre réel).')}</p>` : `<p class="fine">${tr('Aucun envoi vers un modèle distant.')}</p>`;
  }

  // ── Réglages → Pilotage ─────────────────────────────────────────────────────
  let per = 'mois', psec = 'tableau', PD = null, PR = null;
  async function renderPilot(B) {
    if (!can('pilotage.read') && !can('pilotage.admin')) return;
    B.innerHTML = `<p class="sub">${tr('Chargement…')}</p>`;
    try {
      [PD, PR] = await Promise.all([api('/api/pilotage?periode=' + per), can('pilotage.admin') ? api('/api/pilotage/reglages') : null]);
    } catch (e) { B.innerHTML = `<p class="auth-warn">${esc(e.message)}</p>`; return; }
    drawPilot(B);
  }
  function drawPilot(B) {
    const secs = [['tableau', nt('Tableau de bord')], ...(PR ? [['prix', nt('Prix et énergie')], ['quotas', nt('Quotas')]] : [])];
    if (!secs.some(([id]) => id === psec)) psec = 'tableau';
    B.innerHTML = `<h3>${tr('Pilotage')}</h3><nav class="org-nav" role="tablist">${secs.map(([id, n]) => `<button type="button" data-psec="${id}" class="${id === psec ? 'on' : ''}">${tr(n)}</button>`).join('')}</nav><div id="pilotBody"></div>`;
    B.querySelector('.org-nav').onclick = (e) => { const b = e.target.closest('[data-psec]'); if (b) { psec = b.dataset.psec; drawPilot(B); } };
    ({ tableau: drawTableau, prix: drawPrix, quotas: drawQuotas })[psec]($('#pilotBody'));
  }
  function chartDays(days, cur) {
    // barres empilées : jetons d'entrée (clair) et de sortie (accent), une par jour ; ligne de coût en pointillés
    const W = 640, H = 170, pad = 28, n = Math.max(days.length, 1), bw = Math.max(2, (W - pad * 2) / n - 2);
    const max = Math.max(1, ...days.map((d) => d.entree + d.sortie)), cmax = Math.max(0, ...days.map((d) => d.cout));
    const y = (v) => H - pad - (v / max) * (H - pad * 2);
    const bars = days.map((d, i) => {
      const x = pad + i * ((W - pad * 2) / n), tip = `${d.cle} · ${tr('{a} jetons en entrée, {b} en sortie', { a: num(d.entree), b: num(d.sortie) })} · ${money(d.cout, cur)}`;
      return `<g><title>${esc(tip)}</title><rect x="${x}" y="${y(d.entree)}" width="${bw}" height="${H - pad - y(d.entree)}" class="b-in"/>
        <rect x="${x}" y="${y(d.entree + d.sortie)}" width="${bw}" height="${y(d.entree) - y(d.entree + d.sortie)}" class="b-out"/></g>`;
    }).join('');
    const line = cmax > 0 ? `<polyline class="c-line" points="${days.map((d, i) => `${pad + i * ((W - pad * 2) / n) + bw / 2},${H - pad - (d.cout / cmax) * (H - pad * 2)}`).join(' ')}"/>` : '';
    const first = days[0]?.cle || '', last = days[days.length - 1]?.cle || '';
    return `<svg class="pl-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${tr('Jetons par jour')}">
      <line x1="${pad}" y1="${H - pad}" x2="${W - pad}" y2="${H - pad}" class="axis"/>${bars}${line}
      <text x="${pad}" y="${H - 8}" class="lbl">${esc(first)}</text><text x="${W - pad}" y="${H - 8}" class="lbl" text-anchor="end">${esc(last)}</text>
      <text x="${pad}" y="14" class="lbl">${num(max)} ${tr('jetons')}</text></svg>
      <div class="pl-legend"><span><i class="k-in"></i>${tr('entrée')}</span><span><i class="k-out"></i>${tr('sortie')}</span>${cmax > 0 ? `<span><i class="k-cost"></i>${tr('coût')}</span>` : ''}</div>`;
  }
  function groupTable(rows, by, cur) {
    if (!rows?.length) return `<p class="fine">${tr('Aucune donnée.')}</p>`;
    const max = Math.max(1, ...rows.map((r) => r.jetons));
    const name = (r) => (by === 'source' ? tr(SOURCE[r.cle] || r.cle) : by === 'fournisseur' && r.cle === 'local' ? tr('cette machine') : r.nom ? tr(r.nom) : r.cle);
    return `<table class="gv-table pl-table"><thead><tr><th></th><th>${tr('Requêtes')}</th><th>${tr('Jetons')}</th><th>${tr('Latence moy.')}</th><th>${tr('1er jeton')}</th><th>${tr('Coût')}</th></tr></thead><tbody>
      ${rows.slice(0, 20).map((r) => `<tr><td><div class="pl-name">${esc(name(r))}</div><div class="pl-bar"><span style="width:${(r.jetons / max * 100).toFixed(1)}%"></span></div></td>
        <td>${num(r.requetes)}</td><td>${num(r.entree)} / ${num(r.sortie)}</td><td>${ms(r.latence)}</td><td>${ms(r.ttft)}</td>
        <td>${money(r.cout, cur)}${r.wh ? ` <small>${num(r.wh, 1)} Wh</small>` : ''}</td></tr>`).join('')}</tbody></table>`;
  }
  function drawTableau(B) {
    const t = PD.total, cur = PD.devise, pw = PD.puissance || {};
    B.innerHTML = `<div class="field"><select id="plPer">${opts(PERIODE, per)}</select><span class="grow"></span>
        <a class="btn" href="/api/pilotage/export?periode=${per}" download>${icon('download')} CSV</a></div>
      <div class="pl-cards">
        <div><small>${tr('Requêtes')}</small><b>${num(t.requetes)}</b></div>
        <div><small>${tr('Jetons entrée / sortie')}</small><b>${num(t.entree)} / ${num(t.sortie)}</b></div>
        <div><small>${tr('Latence moyenne')}</small><b>${ms(t.latence)}</b><small>${tr('1er jeton : {v}', { v: ms(t.ttft) })}</small></div>
        <div><small>${tr('Coût des API')}</small><b>${money(t.coutApi, cur)}</b></div>
        <div><small>${tr('Énergie locale')}</small><b>${num(t.wh, 1)} Wh</b><small>${money(t.coutEnergie, cur)}</small></div>
      </div>
      <p class="fine">${pw.watts ? tr('Puissance du moteur local : {w} W ({how}). Coût de l\'énergie : {kwh} {cur}/kWh.', { w: num(pw.watts), how: tr(ORIGINE[pw.origine] || pw.origine), kwh: I18N.number(PD.kwh), cur: esc(cur) }) : ''}
        ${tr("Coûts des API estimés à partir des prix saisis par un administrateur (par million de jetons).")}</p>
      ${chartDays(PD.jour || [], cur)}
      ${Object.entries(GROUPE).map(([k, n]) => `<h4>${tr(n)}</h4>${groupTable(PD[k], k, cur)}`).join('')}`;
    $('#plPer').onchange = (e) => { per = e.target.value; renderPilot($('#tabBody')); };
  }
  async function savePilot(changes) {
    try { await api('/api/pilotage/reglages', { method: 'PUT', json: changes }); toast(tr('Enregistré.')); } catch (e) { toast(e.message, { error: true }); }
    renderPilot($('#tabBody'));
  }
  function drawPrix(B) {
    const prix = PR.prix || {};
    const line = (key, name, sub) => `<tr><td><b>${esc(name)}</b>${sub ? ` <small>${esc(sub)}</small>` : ''}</td>
      <td><input type="number" min="0" step="0.01" data-pk="${esc(key)}" data-f="entree" value="${prix[key]?.entree ?? ''}" aria-label="${tr('entrée')}"></td>
      <td><input type="number" min="0" step="0.01" data-pk="${esc(key)}" data-f="sortie" value="${prix[key]?.sortie ?? ''}" aria-label="${tr('sortie')}"></td></tr>`;
    const srvs = PR.serveurs || [];
    B.innerHTML = `<h4>${tr('Prix des API ({cur} par million de jetons)', { cur: esc(PR.devise) })}</h4>
      <p class="sub">${tr("Un prix par serveur, ou par modèle (prioritaire). Les serveurs de l'entreprise peuvent rester à zéro.")}</p>
      ${srvs.length ? `<table class="gv-table"><thead><tr><th></th><th>${tr('entrée')}</th><th>${tr('sortie')}</th></tr></thead><tbody>
        ${srvs.map((s) => line(s.id, s.name, tr(SORTE[s.kind === 'external' ? 'externe' : 'serveur'])) + s.models.map((m) => line(`@${s.id}/${m}`, '· ' + m, '')).join('')).join('')}</tbody></table>`
        : `<p class="fine">${tr('Aucun serveur de modèles distant configuré.')}</p>`}
      <h4>${tr('Énergie du moteur local')}</h4>
      <div class="field"><label class="grow">${tr('Prix du kWh ({cur})', { cur: esc(PR.devise) })}</label><input type="number" min="0" step="0.01" id="plKwh" value="${PR.kwh ?? ''}"></div>
      <div class="field"><label class="grow">${tr('Puissance moyenne imposée (W) — vide : mesurée ou estimée')}</label><input type="number" min="0" step="1" id="plW" value="${PR.puissance ?? ''}"></div>
      <div class="field"><label class="grow">${tr('Devise')}</label><input id="plCur" maxlength="4" value="${esc(PR.devise)}" style="width:80px"></div>
      <p class="fine">${tr('Actuellement : {w} W ({how}).', { w: num(PR.puissanceActuelle?.watts), how: tr(ORIGINE[PR.puissanceActuelle?.origine] || PR.puissanceActuelle?.origine || '') })}</p>
      <div class="field"><button class="btn primary" id="plSave">${tr('Enregistrer')}</button></div>`;
    $('#plSave').onclick = () => {
      const p = {};
      B.querySelectorAll('[data-pk]').forEach((x) => { if (x.value.trim() !== '') (p[x.dataset.pk] ||= {})[x.dataset.f] = +x.value; });
      savePilot({ prix: p, kwh: $('#plKwh').value === '' ? null : +$('#plKwh').value, puissance: $('#plW').value === '' ? null : +$('#plW').value, devise: $('#plCur').value });
    };
  }
  function drawQuotas(B) {
    const q = PR.quotas || {}, cur = PR.devise;
    const row = (scope, id, name, v) => `<tr data-scope="${scope}" data-id="${esc(id)}"><td>${esc(name)}</td>
      <td><input type="number" min="0" step="1000" data-q="jetonsJour" value="${v?.jetonsJour ?? ''}" placeholder="—" aria-label="${tr('Jetons par jour')}"></td>
      <td><input type="number" min="0" step="1" data-q="budgetMois" value="${v?.budgetMois ?? ''}" placeholder="—" aria-label="${tr('Budget par mois')}"></td>
      <td><select data-q="action"><option value="bloquer" ${v?.action !== 'alerter' ? 'selected' : ''}>${tr('bloquer')}</option><option value="alerter" ${v?.action === 'alerter' ? 'selected' : ''}>${tr('alerter seulement')}</option></select></td></tr>`;
    B.innerHTML = `<p class="sub">${tr("Jetons par jour (tous modèles) ou budget du mois (coût des API et de l'énergie). Un compte est soumis à son quota et à ceux de ses équipes ; sans aucun des deux, au quota par défaut. Vide : sans limite.")}</p>
      <table class="gv-table"><thead><tr><th></th><th>${tr('Jetons par jour')}</th><th>${tr('Budget par mois ({cur})', { cur: esc(cur) })}</th><th>${tr('Au dépassement')}</th></tr></thead><tbody>
      ${row('defaut', '', tr('Par défaut'), q.defaut)}
      ${(PR.equipesListe || []).map((t) => row('equipes', t.id, tr('Équipe « {name} »', { name: t.name }), q.equipes?.[t.id])).join('')}
      ${(PR.comptes || []).map((u) => row('utilisateurs', u.id, u.name, q.utilisateurs?.[u.id])).join('')}
      </tbody></table><div class="field"><button class="btn primary" id="plQSave">${tr('Enregistrer')}</button></div>`;
    $('#plQSave').onclick = () => {
      const out = { defaut: null, equipes: {}, utilisateurs: {} };
      B.querySelectorAll('tr[data-scope]').forEach((tr_) => {
        const v = Object.fromEntries([...tr_.querySelectorAll('[data-q]')].map((x) => [x.dataset.q, x.value === '' ? null : x.dataset.q === 'action' ? x.value : +x.value]));
        if (!v.jetonsJour && !v.budgetMois) return;
        if (tr_.dataset.scope === 'defaut') out.defaut = v; else out[tr_.dataset.scope][tr_.dataset.id] = v;
      });
      savePilot({ quotas: out });
    };
  }

  refreshStatus();
})();
