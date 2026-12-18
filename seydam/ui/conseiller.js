// Conseiller de modèles : Modèles → Conseiller, et carte discrète sur l'accueil.
// Propose un ensemble complet adapté à CETTE machine (discussion, code, raisonnement, vision, voix, documents), calculé
// par le serveur à partir des mesures réelles (vitesses mesurées, plans optimisés) et de la veille des modèles.
// Rien n'est installé sans un clic de l'administrateur, rien n'est jamais supprimé.
(function () {
  const can = (p) => window.can?.(p);
  const SLOT = { general: nt('Discussion'), code: nt('Code'), reasoning: nt('Raisonnement'), vision: nt('Vision'), voix: nt('Voix'), documents: nt('Documents') };
  const RAISON = { premier: nt('Premier lancement : voici un ensemble de modèles adapté à ta machine.'),
    materiel: nt('Ton matériel a changé : voici un ensemble mieux adapté.'), veille: nt('La veille a trouvé des modèles qui feraient mieux sur ta machine.') };
  const MODE = { gpu: nt('carte graphique'), 'moe-hybrid': nt('hybride (experts en RAM)'), hybrid: nt('hybride GPU + CPU'), cpu: nt('processeur') };
  nt('aucun modèle adapté ne tient sur cette machine');  // note renvoyée par le serveur
  const C = { data: null, at: 0, open: false };

  async function load(force) {
    if (!can('modeles.admin')) return null;
    if (!force && C.data && Date.now() - C.at < 60000) return C.data;
    try { C.data = await api('/api/conseiller'); C.at = Date.now(); } catch { C.data = null; }
    return C.data;
  }
  // notes renvoyées par conseiller.commercial()
  nt('licence inconnue : à vérifier'); nt('usage non commercial seulement'); nt('usage commercial permis'); nt("usage commercial permis, mention de l'auteur requise");
  nt('usage commercial permis sous conditions de la licence'); nt('licence à vérifier');
  const lic = (e) => {
    const c = e.commercial || {}, note = esc(tr(c.note || 'licence à vérifier'));
    return `${e.license ? esc(e.license) + ' · ' : ''}${c.ok === false ? `<span class="cs-warn">${note}</span>` : note}`;
  };
  const nom = (e) => (e.id === 'whisper' ? tr('Dictée locale ({model})', { model: e.model || '' }) : e.id === 'tts' ? tr('Voix de synthèse ({voices})', { voices: e.voices || '' })
    : e.slot === 'documents' ? tr('{name} (recherche dans les documents)', { name: 'EmbeddingGemma 300M' }) : e.name);
  function gain(e) {
    if (e.installed) return `<span class="tag-s acc">${tr('déjà installé')}</span>`;
    const g = e.gain || {};
    if (g.nouveau) return `<span class="tag-s acc">${tr('nouveau rôle couvert')}</span>`;
    const parts = [];
    if (g.vitesse && Math.abs(g.vitesse - 1) >= 0.1) parts.push(tr('×{x} en vitesse', { x: I18N.number(g.vitesse, { maximumFractionDigits: 1 }) }));
    if (g.qualite) parts.push(g.qualite > 0 ? tr('+{q} en qualité', { q: I18N.number(g.qualite, { maximumFractionDigits: 1 }) }) : tr('{q} en qualité', { q: I18N.number(g.qualite, { maximumFractionDigits: 1 }) }));
    return parts.length ? `<span class="tag-s acc">${esc(parts.join(' · '))}</span>${g.remplace ? ` <small>${tr('par rapport à {name}', { name: esc(g.remplace) })}</small>` : ''}` : '';
  }
  function row(e, i) {
    if (!e.id) return `<div class="row"><div class="grow"><b>${tr(SLOT[e.slot] || e.slot)}</b><small>${esc(tr(e.note || ''))}</small></div></div>`;
    const meta = [e.quant, e.tps ? tr('~{tps} tok/s', { tps: Math.round(e.tps) }) : '', e.ctx ? tr('contexte {ctx}', { ctx: e.ctx }) : '', e.mode ? tr(MODE[e.mode] || e.mode) : '',
      e.bytes ? tr('{size} à télécharger', { size: fmtGB(e.bytes) }) : ''].filter(Boolean).map(esc).join(' · ');
    return `<div class="row cs-row"><div class="grow"><span class="tag-s cs-slot">${tr(SLOT[e.slot] || e.slot)}</span> <b>${esc(nom(e))}</b> ${gain(e)}
      <small>${meta}${meta ? ' · ' : ''}${lic(e)}</small></div>
      ${e.action ? `<button class="btn" data-cs-install="${i}">${tr('Installer')}</button>` : ''}</div>`;
  }
  async function html() {
    const d = await load();
    if (!d) return '';
    if (d.error) return `<h3 style="margin-top:22px">${tr('Conseiller')}</h3><p class="fine">${esc(d.error)}</p>`;
    const m = d.machine || {};
    const mach = [m.gpu ? `${m.gpu.name}${m.gpu.vram ? ' · ' + fmtGB(m.gpu.vram) + (m.gpu.unified ? ' ' + tr('(mémoire unifiée)') : ' VRAM') : ''}` : tr('sans carte graphique dédiée'),
      m.ram ? tr('{size} de RAM', { size: fmtGB(m.ram) }) : '', m.cores ? tr('{n} cœurs', { n: m.cores }) : ''].filter(Boolean).map(esc).join(' · ');
    const todo = d.elements.filter((e) => e.action);
    return `<h3 style="margin-top:22px" id="conseiller">${tr('Conseiller')}</h3>
      <p class="sub">${d.raison ? tr(RAISON[d.raison]) + ' ' : ''}${tr("Ensemble complet calculé pour cette machine à partir de ses mesures réelles ; rien n'est installé sans ton accord, rien n'est supprimé.")}</p>
      <p class="fine">${mach}${d.etalonnage?.mesures ? ' · ' + tr('vitesses recalées sur {n} mesure(s) réelle(s)', { n: d.etalonnage.mesures }) : ''}</p>
      ${d.elements.map(row).join('')}
      <div class="field cs-total"><span class="grow">${todo.length ? tr('À télécharger : {size} · espace libre : {free}', { size: fmtGB(d.telechargement), free: d.disqueLibre == null ? '—' : fmtGB(d.disqueLibre) }) : tr('Tout est déjà installé.')}
        ${d.assezDePlace ? '' : ` <span class="cs-warn">${tr('espace disque insuffisant')}</span>`}</span>
        ${todo.length ? `<button class="btn primary" id="csAll" ${d.assezDePlace ? '' : 'disabled'}>${tr('Tout installer')}</button>` : ''}
        ${d.raison ? `<button class="btn" id="csSeen">${tr('Plus tard')}</button>` : ''}</div>`;
  }
  async function start(e) {
    const j = await api(e.action.url, { json: e.action.body || {} });
    if (j?.id) S.jobs.set(j.id, j);
    return j;
  }
  async function onClick(ev, B) {
    const t = ev.target.closest('button'); if (!t || !C.data) return false;
    const els = C.data.elements;
    try {
      if (t.dataset.csInstall != null) {
        const e = els[+t.dataset.csInstall];
        if (!confirm(tr('Installer {name} ({size}, licence {license}) ?', { name: nom(e), size: fmtGB(e.bytes), license: e.license || '?' }))) return true;
        await start(e); toast(tr('Téléchargement lancé : {name}', { name: nom(e) })); refreshStatus(); return true;
      }
      if (t.id === 'csAll') {
        const seen = new Set(), todo = els.filter((e) => e.action && !seen.has(e.id) && seen.add(e.id));
        if (!confirm(tr('Installer {n} élément(s), {size} au total ? Rien ne sera supprimé.', { n: todo.length, size: fmtGB(C.data.telechargement) }))) return true;
        for (const e of todo) { try { await start(e); } catch (err) { toast(`${nom(e)} : ${err.message}`, { error: true }); } }
        await api('/api/conseiller/vu', { json: {} }); C.data = null;
        toast(tr('Téléchargements lancés.')); refreshStatus(); renderTab(); return true;
      }
      if (t.id === 'csSeen') { await api('/api/conseiller/vu', { json: {} }); C.data = null; renderTab(); return true; }
    } catch (err) { toast(err.message, { error: true }); return true; }
    return false;
  }
  // carte discrète de l'accueil : seulement s'il y a une raison (premier lancement, matériel changé, veille) et quelque chose à installer
  function cardHTML() {
    const d = C.data;
    if (!d || !d.carte || !can('modeles.admin')) return '';
    return `<div class="cs-card" role="note">${icon('sparkles')}<span>${tr(RAISON[d.raison] || RAISON.premier)}</span>
      <button type="button" class="btn" data-cs-open>${tr('Voir')}</button><button type="button" class="icon-btn" data-cs-close aria-label="${tr('Plus tard')}" title="${tr('Plus tard')}">${icon('x')}</button></div>`;
  }
  document.addEventListener('click', async (e) => {
    if (e.target.closest('[data-cs-open]')) { openSettings?.('models'); setTimeout(() => $('#conseiller')?.scrollIntoView({ block: 'start' }), 400); }
    if (e.target.closest('[data-cs-close]')) { try { await api('/api/conseiller/vu', { json: {} }); } catch { /* hors ligne */ } C.data = null; e.target.closest('.cs-card')?.remove(); }
  });
  window.Conseiller = { html, onClick, cardHTML };
  // première visite : chargé en arrière-plan pour que la carte de l'accueil puisse s'afficher
  const _refresh = refreshStatus;
  refreshStatus = async function () {
    try { await _refresh(); } finally {
      if (!C.data && !C.loading && can('modeles.admin')) { C.loading = true; load().then((d) => { C.loading = false; if (d?.carte && !S.conv) renderMessages(); }); }
    }
  };
  refreshStatus();
})();
