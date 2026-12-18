// Seydam AI — Sentinelle : diagnostic et analyse de la machine qui fait tourner Seydam.
// Écran d'analyse (ce qui sera lu, choix des catégories, accord), rapport (note, constats, programmes qui communiquent,
// comparaison avec l'analyse précédente), historique, et conversation d'analyse par l'IA (modèle local, étiquette « secret »).
// Lecture seule : Sentinelle propose, l'utilisateur agit. Les commandes affichées se copient ; Seydam ne les exécute jamais.
(function () {
  'use strict';
  const SN = { plan: null, rapports: [], cur: null, busy: false, sel: null, dns: false, accord: false, view: 'home' };
  const NIVEAUX = [['critique', nt('Points critiques')], ['attention', nt('À surveiller')], ['info', nt('Informations')], ['ok', nt('Ce qui va bien')]];
  const NIV_COURT = { critique: nt('critique'), attention: nt('à surveiller'), info: nt('information'), ok: nt('OK') };
  const NOTE = { bon: nt('Bon état'), moyen: nt('À améliorer'), faible: nt('Fragile') };
  const PORTEE = { publique: nt('Internet'), locale: nt('réseau local'), multidiffusion: nt('multidiffusion'), machine: nt('cette machine'), inconnue: nt('inconnue') };
  const LECTURE = { ok: nt('lu'), partiel: nt('lu en partie (droits administrateur)'), indisponible: nt('non disponible') };
  const SYSTEMES = { windows: 'Windows', macos: 'macOS', linux: 'Linux' };
  const PREMIER = nt("Analyse ce rapport Sentinelle : note globale, points critiques, points à surveiller, ce qui va bien, explication de chaque programme qui communique, et recommandations priorisées.");
  const box = () => $('#sentinelle');
  const can = () => (window.can ? window.can('sentinelle.use') : true);
  // variables des constats : les mots connus du catalogue (raisons, noms d'outils) sont traduits aussi
  // variables d'un constat : seuls les libellés de Seydam (catégorie, raison, outil, service) sont traduits, jamais les données lues
  // (un profil « Public » reste « Public ») ; les numéros (ports…) restent bruts, sans séparateur de milliers
  const TRADUITS = new Set(['categorie', 'raison', 'outil', 'service']);
  const trv = (v) => Object.fromEntries(Object.entries(v || {}).map(([k, x]) => [k,
    TRADUITS.has(k) && typeof x === 'string' && I18N.has(x) ? tr(x) : (typeof x === 'number' && k !== 'n' ? String(x) : x)]));
  const when = (t) => I18N.date(t, { dateStyle: 'medium', timeStyle: 'short' });
  const prog = (n) => (n && n !== '?' ? n : tr('programme non visible'));

  // ── entrée / sortie du mode ──
  async function enter() {
    box().hidden = false;
    if (!can()) { paint(`<div class="sn-wrap"><div class="sn-card"><p>${tr('Réservé aux administrateurs.')}</p></div></div>`); return; }
    if (S.conv?.sentinelle) return openReport(S.conv.sentinelle, { keepConv: true });
    if (SN.view === 'report' && SN.cur) return renderReport();
    await home();
  }
  function leave() {
    box().hidden = true;
    unmountChat();
    SN.view = 'home';
  }
  function mountChat() {
    const slot = $('#snChat');
    if (slot && $('#chat').parentElement !== slot) slot.append($('#chat'));
    $('#input').placeholder = tr('Pose une question sur ce rapport…');
  }
  // le panneau est redessiné en entier : la zone de discussion (déplacée dedans) est d'abord remise à sa place
  function paint(html) { unmountChat(); box().innerHTML = html; }
  function unmountChat() { const main = $('.main'); if ($('#chat').parentElement !== main) main.insertBefore($('#chat'), $('#termDock')); }

  // ── accueil : nouvelle analyse + historique ──
  async function home() {
    SN.view = 'home'; SN.cur = null; unmountChat();
    if (S.conv?.sentinelle) { detachLive(); S.conv = null; rememberConv(); renderConvs(); }
    if (!SN.plan) paint(`<div class="sn-wrap"><p class="muted"><span class="spin"></span> ${tr('Chargement…')}</p></div>`);
    try {
      const [p, r] = await Promise.all([api('/api/sentinelle/plan'), api('/api/sentinelle/rapports')]);
      SN.plan = p; SN.rapports = r.rapports || [];
      if (!SN.sel) SN.sel = new Set(p.categories.filter((c) => c.defaut && c.disponible).map((c) => c.id));
    } catch (e) { paint(`<div class="sn-wrap"><div class="sn-card err">${esc(e.message)}</div></div>`); return; }
    if (S.mode === 'sentinelle' && SN.view === 'home') renderHome();
  }
  function bannersHTML(p, machine) {
    const m = machine || p?.machine || {};
    let h = '';
    if (m.serveur) h += `<div class="sn-banner warn">${icon('server')}<span>${tr('Mode serveur : Sentinelle analyse le serveur « {nom} », la machine qui fait tourner Seydam, et non ton ordinateur.', { nom: esc(m.nom) })}</span></div>`;
    if (p?.demo) h += `<div class="sn-banner">${icon('info')}<span>${tr('Mode démonstration : données synthétiques, rien n\'est lu sur cette machine.')}</span></div>`;
    return h;
  }
  function renderHome() {
    const p = SN.plan, m = p.machine || {};
    const cats = p.categories.map((c) => `<li class="sn-cat ${c.disponible ? '' : 'off'}">
        <label><input type="checkbox" name="snCat" value="${esc(c.id)}" ${SN.sel.has(c.id) && c.disponible ? 'checked' : ''} ${c.disponible ? '' : 'disabled'}>
          <span><b>${esc(tr(c.titre))}</b><small>${esc(tr(c.description))}</small></span></label>
        <details><summary>${tr('Ce qui sera lu')}</summary><ul>${c.lit.map((x) => `<li>${esc(tr(x))}</li>`).join('') || `<li>${tr('Non pris en charge sur ce système')}</li>`}</ul>
          ${c.commandes.length ? `<div class="sn-cmds-lbl">${tr('Commandes en lecture seule lancées')}</div><code class="sn-cmdlist">${c.commandes.map(esc).join('<br>')}</code>` : ''}</details></li>`).join('');
    const hist = SN.rapports.map((r) => `<div class="sn-hist" data-id="${esc(r.id)}" tabindex="0" role="button">
        <span class="sn-score-s n-${esc(r.niveau)}">${r.note}</span>
        <span class="sn-hist-t"><b>${esc(I18N.date(r.t, { dateStyle: 'short', timeStyle: 'short' }))}</b><small>${esc(r.machine?.nom || '')} · ${esc(SYSTEMES[r.machine?.systeme] || '')}${r.demo ? ' · ' + tr('démonstration') : ''}</small>
          <span class="sn-counts">${r.constats.critique ? `<i class="c">${esc(tr('{n} critiques', { n: r.constats.critique }))}</i>` : ''}${r.constats.attention ? `<i class="a">${esc(tr('{n} à surveiller', { n: r.constats.attention }))}</i>` : ''}</span></span>
        ${r.conversation ? `<span class="sn-ia" title="${esc(tr('Analyse par l\'IA'))}">${icon('chat')}</span>` : ''}
        <button class="icon-btn" data-del="${esc(r.id)}" title="${esc(tr('Supprimer'))}" aria-label="${esc(tr('Supprimer'))}">${icon('trash')}</button></div>`).join('');
    paint(`<div class="sn-wrap">
      <div class="sn-hero"><div class="logo">${icon('radar')}</div><div><h1>Sentinelle</h1>
        <p>${tr('Diagnostic de la machine qui fait tourner Seydam : ce qui sort de ton réseau et ce qui y entre, ce qui est utile ou non, et l\'état de sa sécurité. Lecture seule : Sentinelle propose, tu agis.')}</p></div></div>
      ${bannersHTML(p)}
      <div class="sn-grid">
        <section class="sn-card">
          <h2>${tr('Nouvelle analyse')}</h2>
          <p class="muted">${tr('Machine analysée : {nom} ({systeme}).', { nom: esc(m.nom || '?'), systeme: SYSTEMES[p.systeme] || p.systeme })}
            ${p.admin ? '' : ' ' + tr('Sans droits administrateur, certaines informations seront incomplètes.')}</p>
          <p class="sn-consent-intro">${tr('Rien n\'est lu avant que tu lances l\'analyse. Choisis les catégories ; voici ce qui sera lu pour chacune :')}</p>
          <ul class="sn-cats">${cats}</ul>
          <label class="sn-opt"><input type="checkbox" id="snDns" ${SN.dns ? 'checked' : ''}>
            <span><b>${tr('Résolution inverse des adresses (nom d\'hôte)')}</b><small>${tr('Désactivée par défaut : interroge ton serveur DNS, donc une requête réseau vers l\'extérieur.')}</small></span></label>
          <p class="muted small">${p.baseLocale ? tr('Pays et organisation : base locale présente.') : tr('Pays et organisation : aucune base locale (facultative, voir la documentation). Aucun service en ligne n\'est interrogé.')}</p>
          <p class="muted small">${tr('Le rapport reste sur cette machine, étiqueté « secret » : l\'analyse par l\'IA se fait avec le modèle local. Tu peux le supprimer à tout moment.')}</p>
          <label class="sn-opt sn-accord"><input type="checkbox" id="snAccord" ${SN.accord ? 'checked' : ''}>
            <span><b>${tr('J\'ai lu ce qui sera lu et je lance l\'analyse.')}</b></span></label>
          <button class="btn big" id="snGo" ${SN.busy || !SN.accord || !SN.sel.size ? 'disabled' : ''}>${SN.busy ? `<span class="spin"></span> ${tr('Analyse en cours…')}` : icon('radar') + ' ' + tr('Lancer l\'analyse')}</button>
        </section>
        <section class="sn-card">
          <div class="sn-h"><h2>${tr('Historique des analyses')}</h2>${SN.rapports.length ? `<button class="btn ghost sm" id="snDelAll">${icon('trash')} ${tr('Tout supprimer')}</button>` : ''}</div>
          ${hist || `<p class="muted">${tr('Aucune analyse pour l\'instant.')}</p>`}
        </section>
      </div></div>`);
  }

  async function lancer() {
    if (SN.busy) return;
    SN.busy = true; renderHome();
    try {
      const r = await api('/api/sentinelle/analyses', { json: { categories: [...SN.sel], options: { dnsInverse: SN.dns }, consentement: true } });
      SN.accord = false;
      SN.cur = { ...r, analyseIA: null }; SN.view = 'report';
      renderReport();
    } catch (e) { toast(e.message, { error: true }); }
    finally { SN.busy = false; if (SN.view === 'home' && S.mode === 'sentinelle') renderHome(); }
  }

  // ── rapport ──
  async function openReport(id, { keepConv = false } = {}) {
    try {
      if (!SN.plan) SN.plan = await api('/api/sentinelle/plan');   // textes des constats, titres des catégories
      SN.cur = await api('/api/sentinelle/rapports/' + encodeURIComponent(id)); }
    catch (e) { toast(e.message, { error: true }); return home(); }
    SN.view = 'report';
    if (!keepConv && SN.cur.analyseIA?.conversation) return openConv(SN.cur.analyseIA.conversation);   // repasse par enter()
    if (!keepConv && S.conv) { detachLive(); S.conv = null; rememberConv(); renderConvs(); }
    renderReport();
  }
  function constatHTML(c) {
    const T = SN.plan?.textes?.[c.code] || [c.code, '', ''];
    const v = trv(c.vars);
    const cmds = (c.commandes || []).map((x) => `<div class="sn-cmd"><code>${esc(x)}</code><button class="icon-btn" data-copy="${esc(x)}" title="${esc(tr('Copier'))}" aria-label="${esc(tr('Copier'))}">${icon('copy')}</button></div>`).join('');
    return `<article class="sn-constat n-${c.niveau}"><div class="sn-c-h"><span class="sn-badge n-${c.niveau}">${esc(tr(NIV_COURT[c.niveau]))}</span><b>${esc(tr(T[0], v))}</b></div>
      ${T[1] ? `<p>${esc(tr(T[1], v))}</p>` : ''}${T[2] ? `<p class="sn-action">${icon('chevron-right')} ${esc(tr(T[2], v))}</p>` : ''}
      ${cmds ? `<div class="sn-cmds"><div class="sn-cmds-lbl">${tr('Commande à copier et lancer toi-même si tu es d\'accord (Seydam ne l\'exécute pas) :')}</div>${cmds}</div>` : ''}
      ${c.preuves?.length ? `<details class="sn-preuves"><summary>${tr('Données lues')}</summary><ul>${c.preuves.map((x) => `<li><code>${esc(x)}</code></li>`).join('')}</ul></details>` : ''}</article>`;
  }
  function progHTML(p, nouveaux) {
    const dst = p.destinations.map((d) => `<li><code>${esc(d.ip)}:${esc(d.port)}</code>${d.nom ? ` <span class="muted">${esc(d.nom)}</span>` : ''}
        ${d.pays || d.org ? ` <span class="sn-org">${esc([d.pays, d.org].filter(Boolean).join(' · '))}</span>` : ''} <span class="sn-portee p-${esc(d.portee)}">${esc(tr(PORTEE[d.portee] || d.portee))}</span>${d.n > 1 ? ` <small class="muted">×${d.n}</small>` : ''}</li>`).join('');
    const pr = p.profil;
    return `<article class="sn-prog ${nouveaux.has(p.nom) ? 'new' : ''}"><div class="sn-p-h"><b>${esc(prog(p.nom))}</b>${nouveaux.has(p.nom) ? `<span class="sn-badge n-attention">${tr('nouveau')}</span>` : ''}
        <span class="muted small">${tr('{n} vers Internet', { n: p.publiques })} · ${tr('{n} réseau local', { n: p.locales })}${p.ecoute.length ? ' · ' + tr('écoute : {ports}', { ports: p.ecoute.map((e) => e.port).join(', ') }) : ''}</span></div>
      ${p.chemin ? `<div class="sn-path"><code>${esc(p.chemin)}</code></div>` : ''}
      ${pr ? `<dl class="sn-prof"><dt>${tr('Rôle')}</dt><dd>${esc(tr(pr.role))}</dd><dt>${tr('Utile pour')}</dt><dd>${esc(tr(pr.utile))}</dd><dt>${tr('Peut être bloqué')}</dt><dd>${esc(tr(pr.bloquer))}</dd></dl>`
        : `<p class="muted small">${p.nom === '?' ? tr('Programme non visible sans droits administrateur.') : tr('Programme non reconnu par les règles : l\'analyse par l\'IA peut t\'aider à l\'identifier.')}</p>`}
      ${dst ? `<details ${p.destinations.length <= 3 ? 'open' : ''}><summary>${tr('Destinations ({n})', { n: p.destinationsTotal })}</summary><ul class="sn-dst">${dst}</ul></details>` : ''}</article>`;
  }
  function compHTML(c) {
    if (!c) return `<p class="muted small">${tr('Première analyse de cette machine : la prochaine sera comparée à celle-ci.')}</p>`;
    const lignes = [['nouveauxProgrammes', nt('Nouveaux programmes qui communiquent')], ['programmesDisparus', nt('Ne communiquent plus')], ['nouveauxPorts', nt('Nouveaux ports ouverts')],
      ['nouveauxDemarrage', nt('Nouveaux programmes au démarrage')], ['nouveauxServices', nt('Nouveaux services')], ['nouveauxAdmins', nt('Nouveaux comptes administrateurs')],
      ['nouveauxPartages', nt('Nouveaux partages')]].filter(([k]) => c[k]?.length)
      .map(([k, l]) => `<li><b>${tr(l)}</b> : ${c[k].map((x) => `<code>${esc(x)}</code>`).join(' ')}</li>`).join('');
    const d = c.ecartNote;
    return `<p>${tr('Comparé à l\'analyse du {date} (note {note}).', { date: esc(when(c.t)), note: c.note })} ${d == null ? `<span class="muted">${tr('Catégories différentes : notes non comparables.')}</span>` : `<b class="${d > 0 ? 'up' : d < 0 ? 'down' : ''}">${d > 0 ? '+' : ''}${d}</b>`}
      · ${tr('{n} nouveaux points', { n: c.constatsNouveaux })} · ${tr('{n} points résolus', { n: c.constatsResolus })}</p>${lignes ? `<ul class="sn-comp">${lignes}</ul>` : `<p class="muted small">${tr('Aucun changement notable.')}</p>`}`;
  }
  function renderReport() {
    const r = SN.cur; if (!r) return home();
    const nb = (n) => r.constats.filter((c) => c.niveau === n).length;
    const nouveaux = new Set(r.comparaison?.nouveauxProgrammes || []);
    const sections = NIVEAUX.map(([n, lbl]) => { const xs = r.constats.filter((c) => c.niveau === n); return xs.length ? `<section class="sn-sec"><h3 class="n-${n}">${tr(lbl)} <small>${xs.length}</small></h3>${xs.map(constatHTML).join('')}</section>` : ''; }).join('');
    const lect = Object.entries(r.lectures || {}).map(([c, l]) => { const cat = SN.plan?.categories.find((x) => x.id === c);
      return `<li><span>${esc(tr(cat?.titre || c))}</span><span class="l-${esc(l.etat)}">${esc(tr(LECTURE[l.etat] || l.etat))}${l.raison ? ' · ' + esc(tr(SN.plan?.raisons?.[l.raison] || l.raison)) : ''}</span><small class="muted">${l.duree != null ? I18N.number(l.duree) + ' s' : ''}</small></li>`; }).join('');
    const conv = S.conv?.sentinelle === r.id;
    paint(`<div class="sn-report ${conv ? 'with-chat' : ''}"><div class="sn-scroll"><div class="sn-wrap">
      <div class="sn-top"><button class="btn ghost sm" id="snBack">${icon('chevron-right')} ${tr('Toutes les analyses')}</button><span class="spacer"></span>
        <button class="btn ghost sm" id="snDel">${icon('trash')} ${tr('Supprimer')}</button>
        ${conv ? '' : `<button class="btn primary sm" id="snIA">${icon('sparkles')} ${r.conversation ? tr('Ouvrir l\'analyse par l\'IA') : tr('Analyser avec l\'IA')}</button>`}</div>
      ${bannersHTML(r.demo ? { demo: true } : null, r.machine)}
      <div class="sn-head"><div class="sn-score n-${esc(r.niveau)}"><b>${r.note}</b><small>/100</small></div>
        <div><h1>${esc(tr(NOTE[r.niveau] || r.niveau))}</h1><p class="muted">${esc(r.machine?.nom || '')} · ${esc(SYSTEMES[r.machine?.systeme] || '')} · ${esc(when(r.t))}${r.admin ? '' : ' · ' + tr('sans droits administrateur')}</p>
        <p class="sn-counts big">${nb('critique') ? `<i class="c">${tr('{n} critiques', { n: nb('critique') })}</i>` : ''}${nb('attention') ? `<i class="a">${tr('{n} à surveiller', { n: nb('attention') })}</i>` : ''}<i class="o">${tr('{n} OK', { n: nb('ok') })}</i></p>
        <p class="muted small">${tr('Note calculée par des règles fixes à partir des données lues ; l\'IA explique et priorise sans inventer.')}</p></div></div>
      <section class="sn-sec"><h3>${tr('Comparaison avec l\'analyse précédente')}</h3>${compHTML(r.comparaison)}</section>
      ${sections}
      <section class="sn-sec"><h3>${tr('Programmes qui communiquent')} <small>${r.programmes.length}</small></h3>
        ${r.programmes.length ? r.programmes.map((p) => progHTML(p, nouveaux)).join('') : `<p class="muted">${tr('Aucune connexion hors de cette machine au moment de l\'analyse (ou catégorie non analysée).')}</p>`}</section>
      <section class="sn-sec"><h3>${tr('Ce qui a été lu')}</h3><ul class="sn-lect">${lect}</ul>
        <p class="muted small">${tr('Options : résolution inverse {dns}.', { dns: r.options?.dnsInverse ? tr('activée') : tr('désactivée') })}</p></section>
    </div></div>${conv ? `<aside class="sn-chat"><div class="sn-chat-h">${icon('sparkles')} <b>${tr('Analyse par l\'IA')}</b><span class="sn-lock">${icon('lock')} ${tr('secret · modèle local')}</span></div><div class="sn-chat-slot" id="snChat"></div></aside>` : ''}</div>`);
    if (conv) mountChat(); else unmountChat();
  }

  async function analyserIA() {
    const r = SN.cur; if (!r) return;
    try {
      const { conversationId } = await api(`/api/sentinelle/rapports/${r.id}/conversation`, { method: 'POST' });
      r.conversation = conversationId;
      await openConv(conversationId);   // setMode('sentinelle') → enter() → rapport + conversation
      if (S.conv?.id === conversationId && !S.conv.messages.length && !S.streaming) { $('#input').value = tr(PREMIER); send(); }
    } catch (e) { toast(e.message, { error: true }); }
  }
  async function supprimer(id) {
    if (!confirm(tr('Supprimer ce rapport et sa conversation d\'analyse ? Cette action est définitive.'))) return;
    try {
      await api('/api/sentinelle/rapports/' + encodeURIComponent(id), { method: 'DELETE' });
      if (S.conv?.sentinelle === id) { detachLive(); S.conv = null; rememberConv(); }
      toast(tr('Rapport supprimé.')); loadConvs(); home();
    } catch (e) { toast(e.message, { error: true }); }
  }

  // ── évènements ──
  document.addEventListener('click', (e) => {
    if (!box() || box().hidden || !box().contains(e.target)) return;
    const t = e.target.closest('button, .sn-hist'); if (!t) return;
    if (t.dataset.copy != null) { navigator.clipboard?.writeText(t.dataset.copy).then(() => toast(tr('Commande copiée : vérifie-la avant de la lancer.'))).catch(() => {}); return; }
    if (t.dataset.del) { e.stopPropagation(); return supprimer(t.dataset.del); }
    if (t.id === 'snGo') return lancer();
    if (t.id === 'snBack') return home();
    if (t.id === 'snDel') return supprimer(SN.cur.id);
    if (t.id === 'snIA') return analyserIA();
    if (t.id === 'snDelAll') {
      if (!confirm(tr('Supprimer tout l\'historique des analyses et leurs conversations ? Cette action est définitive.'))) return;
      return api('/api/sentinelle/rapports', { method: 'DELETE' }).then(() => { toast(tr('Historique supprimé.')); loadConvs(); home(); }).catch((x) => toast(x.message, { error: true }));
    }
    if (t.classList.contains('sn-hist')) return openReport(t.dataset.id);
  });
  document.addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && e.target.classList?.contains('sn-hist')) { e.preventDefault(); openReport(e.target.dataset.id); } });
  document.addEventListener('change', (e) => {
    if (!box()?.contains(e.target)) return;
    if (e.target.name === 'snCat') { e.target.checked ? SN.sel.add(e.target.value) : SN.sel.delete(e.target.value); renderHome(); }
    else if (e.target.id === 'snDns') SN.dns = e.target.checked;
    else if (e.target.id === 'snAccord') { SN.accord = e.target.checked; renderHome(); }
  });

  // ── API pour app.js ──
  window.Sentinelle = {
    enter, leave, home,
    get cur() { return SN.cur; },
    emptyHTML() {
      return `<div class="empty sn-empty"><div class="logo">${icon('radar')}</div><h2>${tr('Analyse par l\'IA')}</h2><p class="empty-sub">${tr('Le rapport est joint à la conversation ; le modèle local l\'explique et répond à tes questions, sans rien inventer.')}</p></div>`;
    },
  };
  window.addEventListener('seydam:lang', () => { if (S.mode !== 'sentinelle') return; if (SN.view === 'report' && SN.cur) renderReport(); else if (SN.plan) renderHome(); });
  if (S.mode === 'sentinelle') enter();
})();
