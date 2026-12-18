// Seydam AI — Sentinelle : centre de sécurité de la machine qui fait tourner Seydam.
// Centre (état, domaines, points à corriger, journal), écran d'analyse (ce qui sera lu, choix des catégories, accord), rapport (note, constats, programmes qui communiquent,
// comparaison avec l'analyse précédente), historique, et conversation d'analyse par l'IA (modèle local, étiquette « secret »).
// L'analyse est en lecture seule. « Corriger » envoie l'identifiant du point, jamais une commande : le serveur la prend dans sa liste
// fermée, et le système demande lui-même l'autorisation.
(function () {
  'use strict';
  const SN = { plan: null, centre: null, rapports: [], cur: null, busy: false, sel: null, dns: false, accord: false, view: 'home' };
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
      const [p, r, c] = await Promise.all([api('/api/sentinelle/plan'), api('/api/sentinelle/rapports'), api('/api/sentinelle/centre')]);
      SN.plan = p; SN.rapports = r.rapports || []; SN.centre = c;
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
  const ETATS = {
    inconnu: [nt('Pas encore vérifié'), 'info'], danger: [nt('En danger'), 'shield'], corriger: [nt('À corriger'), 'shield'],
    incomplet: [nt('Rien à corriger'), 'shield'], protege: [nt('Protégé'), 'shield'],
  };
  const ETAT_DOM = { inconnu: nt('Non vérifié'), danger: nt('En danger'), corriger: nt('À corriger'), protege: nt('Protégé') };
  const JOURNAL = { corrige: nt('Corrigé'), annule: nt('Correction annulée'), accepte: nt('Risque accepté'), echec: nt('Correction non faite'), alerte: nt('Alerte') };
  const RYTHME = { 6: nt('Toutes les 6 heures'), 24: nt('Une fois par jour'), 168: nt('Une fois par semaine') };
  const titre = (c) => tr((SN.plan?.textes?.[c.code] || [c.code])[0], trv(c.vars));
  function etatTexte(c) {
    const crit = c.actions.filter((a) => a.niveau === 'critique').length, n = c.actions.length;
    if (c.etat === 'inconnu') return tr('Lance une première vérification. Tu verras d\'abord exactement ce qui sera lu.');
    if (c.etat === 'danger') return tr('{n} points critiques à traiter en premier.', { n: crit });
    if (c.etat === 'corriger') return tr('{n} points à corriger, aucun critique.', { n });
    if (c.perime) return tr('La dernière vérification complète a plus de 7 jours : relance-la pour en être sûr.');
    if (c.etat === 'incomplet') return tr('Mais tout n\'a pas pu être vérifié : {noms}.', { noms: c.domaines.filter((d) => d.etat === 'inconnu').map((d) => tr(d.titre)).join(', ') });
    return tr('Tous les domaines ont été vérifiés et aucun point n\'est à corriger.');
  }
  function actionHTML(a, c) {
    const T = SN.plan?.textes?.[a.code] || [a.code, '', ''], v = trv(a.vars), m = a.remede, droit = c.peutCorriger && c.local;
    const cmds = (!m || m.type === 'attente') && a.commandes?.length ? `<details class="sn-preuves"><summary>${tr('Commande à copier et à vérifier avant de la lancer')}</summary>${a.commandes.map((x) => `<div class="sn-cmd"><code>${esc(x)}</code><button class="icon-btn" data-copy="${esc(x)}" title="${esc(tr('Copier'))}" aria-label="${esc(tr('Copier'))}">${icon('copy')}</button></div>`).join('')}</details>` : '';
    const btn = m?.type === 'auto' ? `<button class="btn primary sm" data-corriger="${esc(a.cle)}" ${droit ? '' : 'disabled'}>${icon('wrench')} ${tr('Corriger')}</button>`
      : m?.type === 'attente' ? `<span class="muted small sn-attend">${icon('info')} ${esc(tr(m.texte))}</span>` : m?.type === 'guide' ? `<button class="btn sm" data-ouvrir="${esc(a.cle)}" ${droit ? '' : 'disabled'}>${icon('settings')} ${esc(tr(m.libelle))}</button>` : '';
    return `<article class="sn-constat n-${a.niveau}"><div class="sn-c-h"><span class="sn-badge n-${a.niveau}">${esc(tr(NIV_COURT[a.niveau]))}</span><b>${esc(tr(T[0], v))}</b></div>
      ${T[1] ? `<p>${esc(tr(T[1], v))}</p>` : ''}${T[2] ? `<p class="sn-action">${icon('chevron-right')} ${esc(tr(T[2], v))}</p>` : ''}${cmds}
      <div class="sn-btns">${btn}${c.peutCorriger ? `<button class="btn ghost sm" data-accepter="${esc(a.cle)}">${tr('Accepter ce risque')}</button>` : ''}</div></article>`;
  }
  function journalHTML(c) {
    return c.journal.map((e) => `<li><span class="sn-j-t">${esc(when(e.t))}</span><span><b class="j-${esc(e.type)}">${esc(tr(JOURNAL[e.type] || e.type))}</b> · ${esc(titre(e))}
        ${e.type === 'corrige' && e.confirme === false ? `<small class="warn">${tr('Le point est toujours détecté.')}</small>` : e.type === 'corrige' && e.confirme ? `<small>${tr('Vérifié après coup.')}</small>` : ''}${e.raison ? `<small>${esc(tr(e.raison))}</small>` : ''}${e.annulee ? `<small>${tr('Annulée depuis.')}</small>` : ''}</span>
        ${e.annulation && c.peutCorriger ? `<button class="btn ghost sm" data-annuler="${esc(e.id)}" ${c.local ? '' : 'disabled'}>${icon('undo')} ${tr('Annuler')}</button>` : ''}</li>`).join('');
  }
  function renderHome() {
    if (SN.view === 'setup') return renderSetup();
    const p = SN.plan, c = SN.centre, [nom, ic] = ETATS[c.etat], r = c.rapport;
    const hist = SN.rapports.map((r) => `<div class="sn-hist" data-id="${esc(r.id)}" tabindex="0" role="button">
        <span class="sn-score-s n-${esc(r.niveau)}">${r.note}</span>
        <span class="sn-hist-t"><b>${esc(I18N.date(r.t, { dateStyle: 'short', timeStyle: 'short' }))}</b><small>${esc(r.machine?.nom || '')} · ${esc(SYSTEMES[r.machine?.systeme] || '')}${r.demo ? ' · ' + tr('démonstration') : ''}</small>
          <span class="sn-counts">${r.constats.critique ? `<i class="c">${esc(tr('{n} critiques', { n: r.constats.critique }))}</i>` : ''}${r.constats.attention ? `<i class="a">${esc(tr('{n} à surveiller', { n: r.constats.attention }))}</i>` : ''}</span></span>
        ${r.conversation ? `<span class="sn-ia" title="${esc(tr('Analyse par l\'IA'))}">${icon('chat')}</span>` : ''}
        <button class="icon-btn" data-del="${esc(r.id)}" title="${esc(tr('Supprimer'))}" aria-label="${esc(tr('Supprimer'))}">${icon('trash')}</button></div>`).join('');
    paint(`<div class="sn-wrap">
      ${bannersHTML(p)}
      ${c.alertes.length ? `<section class="sn-alertes" role="status"><div class="sn-h"><h2>${icon('info')} ${tr('Nouveau depuis ta dernière visite')}</h2><button class="btn sm" id="snVues">${tr('J\'ai vu')}</button></div>
        <ul>${c.alertes.map((e) => { const T = SN.plan?.textes?.[e.code] || ['', '', ''], v = trv(e.vars); return `<li><span class="sn-badge n-${e.niveau}">${esc(tr(NIV_COURT[e.niveau]))}</span><span><b>${esc(tr(T[0], v))}</b> ${esc(tr(T[1], v))}<small>${esc(when(e.t))}${T[2] ? ' · ' + esc(tr(T[2], v)) : ''}</small></span></li>`; }).join('')}</ul></section>` : ''}
      <section class="sn-etat e-${c.etat}"><div class="sn-etat-i">${icon(ic)}</div>
        <div class="sn-etat-t"><h1>${esc(tr(nom))}</h1><p>${esc(etatTexte(c))}</p>
          <small>${esc(c.machine.nom || '')} · ${r ? esc(tr('Dernière vérification : {date}', { date: when(r.verifie || r.t) })) : tr('Aucune vérification')}</small></div>
        <div class="sn-etat-b"><button class="btn primary" id="snVerif" ${SN.busy ? 'disabled' : ''}>${SN.busy ? `<span class="spin"></span> ${tr('Vérification…')}` : `${icon('radar')} ${r ? tr('Vérifier maintenant') : tr('Commencer')}`}</button>
          ${r ? `<button class="btn ghost sm" data-rapport="${esc(r.id)}">${tr('Voir le rapport complet')}</button><button class="btn ghost sm" id="snSetup">${tr('Choisir ce qui est lu')}</button>` : ''}</div></section>
      <div class="sn-doms">${c.domaines.map((d) => `<div class="sn-dom e-${d.etat}">${icon(d.icone)}<b>${esc(tr(d.titre))}</b><span>${esc(tr(ETAT_DOM[d.etat]))}${d.n ? ` · ${d.n}` : ''}</span></div>`).join('')}</div>
      ${c.actions.length ? `<section class="sn-sec"><h3>${tr('À traiter, du plus urgent au moins urgent')} <small>${c.actions.length}</small></h3>
        ${c.local ? '' : `<div class="sn-banner">${icon('info')}<span>${tr('Pour corriger, ouvre Seydam sur l\'ordinateur concerné : c\'est lui qui affiche la demande d\'autorisation.')}</span></div>`}
        ${c.actions.map((a) => actionHTML(a, c)).join('')}</section>` : ''}
      ${c.acceptes.length ? `<details class="sn-sec sn-acc"><summary>${tr('Risques acceptés ({n})', { n: c.acceptes.length })}</summary>${c.acceptes.map((a) => `<div class="sn-acc-l"><span class="sn-badge n-${a.niveau}">${esc(tr(NIV_COURT[a.niveau]))}</span><span>${esc(titre(a))}</span>${c.peutCorriger ? `<button class="btn ghost sm" data-reprendre="${esc(a.cle)}">${tr('Remettre à traiter')}</button>` : ''}</div>`).join('')}</details>` : ''}
      ${r && c.peutCorriger ? `<section class="sn-card sn-surv"><div><h2>${tr('Surveillance')}</h2><p class="muted small">${c.surveillance.actif
          ? esc(tr('Active. Sentinelle relit la machine tant que Seydam est ouvert et te prévient s\'il y a du nouveau. Elle ne corrige rien seule.'))
          : esc(tr('Désactivée. Active-la pour que Sentinelle relise la machine régulièrement et te prévienne s\'il y a du nouveau.'))}</p>
          ${c.surveillance.erreur ? `<p class="small sn-err">${tr('La dernière relecture a échoué. Nouvel essai dans une heure.')}</p>` : ''}</div>
        <div class="sn-surv-b"><select id="snRythme" aria-label="${esc(tr('Fréquence'))}">${Object.entries(RYTHME).map(([h, l]) => `<option value="${h}" ${+h === c.surveillance.heures ? 'selected' : ''}>${esc(tr(l))}</option>`).join('')}</select>
          <button class="btn ${c.surveillance.actif ? '' : 'primary'} sm" id="snSurv">${c.surveillance.actif ? tr('Désactiver') : tr('Activer')}</button></div></section>` : ''}
      <div class="sn-grid">
        <section class="sn-card"><h2>${tr('Journal des actions')}</h2>${c.journal.length ? `<ul class="sn-journal">${journalHTML(c)}</ul>` : `<p class="muted">${tr('Aucune action pour l\'instant.')}</p>`}</section>
        <section class="sn-card">
          <div class="sn-h"><h2>${tr('Historique des analyses')}</h2>${SN.rapports.length ? `<button class="btn ghost sm" id="snDelAll">${icon('trash')} ${tr('Tout supprimer')}</button>` : ''}</div>
          ${hist || `<p class="muted">${tr('Aucune analyse pour l\'instant.')}</p>`}
        </section>
      </div>
      <p class="muted small">${tr('Sentinelle complète ton antivirus, elle ne le remplace pas. Elle ne change rien sans ton accord, donné pour chaque correction.')}</p></div>`);
  }

  // ── corriger, annuler, accepter ──
  function confirmer({ titre: t, effet, risque, commande, bouton, annulable }, agir) {
    const avant = document.activeElement, m = document.createElement('div');
    m.className = 'modal sn-modal';
    m.innerHTML = `<div class="sheet sn-sheet" role="dialog" aria-modal="true" aria-labelledby="snTitre">
      <div class="sheet-head"><h2 id="snTitre">${esc(t)}</h2></div>
      <div class="sn-corps"><dl>${effet ? `<dt>${tr('Ce qui change')}</dt><dd>${esc(effet)}</dd>` : ''}${risque ? `<dt>${tr('Ce que tu peux remarquer')}</dt><dd>${esc(risque)}</dd>` : ''}
        <dt>${tr('Commande exacte')}</dt><dd><code class="sn-cmdlist">${esc(commande)}</code></dd></dl>
        <p class="muted small">${tr('Ton système va te demander l\'autorisation. Seydam ne voit jamais ton mot de passe.')} ${annulable == null ? '' : annulable ? tr('Tu pourras annuler cette correction depuis le journal.') : tr('Cette correction ne s\'annule pas depuis Seydam.')}</p>
        <p class="sn-attente" aria-live="polite" hidden><span class="spin"></span> ${tr('Réponds à la demande d\'autorisation. Si tu ne la vois pas, regarde dans la barre des tâches.')}</p></div>
      <div class="dos-pied"><button type="button" class="btn" data-x="non">${tr('Fermer')}</button><button type="button" class="btn primary" data-x="oui">${esc(bouton)}</button></div></div>`;
    document.body.append(m);
    let encours = false;
    const fermer = () => { if (encours) return; document.removeEventListener('keydown', clavier, true); m.remove(); avant?.isConnected && avant.focus(); };
    const clavier = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fermer(); }
      else if (e.key === 'Tab') { const b = [...m.querySelectorAll('button:not(:disabled)')]; if (!b.length) return e.preventDefault();
        e.preventDefault(); b[(b.indexOf(document.activeElement) + (e.shiftKey ? b.length - 1 : 1)) % b.length].focus(); }
    };
    document.addEventListener('keydown', clavier, true);
    m.addEventListener('click', async (e) => {
      if (e.target === m || e.target.closest('[data-x="non"]')) return fermer();
      if (!e.target.closest('[data-x="oui"]') || encours) return;
      encours = true; m.querySelectorAll('button').forEach((b) => { b.disabled = true; }); m.querySelector('.sn-attente').hidden = false;
      try { await agir(); } catch (x) { toast(x.message, { error: true }); }
      encours = false; fermer();
      if (S.mode === 'sentinelle') home();
    });
    m.querySelector('[data-x="non"]').focus();
  }
  function corriger(cle) {
    const a = SN.centre.actions.find((x) => x.cle === cle), m = a?.remede; if (m?.type !== 'auto') return;
    confirmer({ titre: titre(a), effet: tr(m.effet), risque: tr(m.risque), commande: m.commande, bouton: tr('Corriger'), annulable: m.annulable }, async () => {
      const r = await api('/api/sentinelle/corriger', { json: { rapport: SN.centre.rapport.id, cle, empreinte: m.empreinte, consentement: true } });
      if (r.confirme === true) toast(tr('Corrigé et vérifié.'));
      else toast(r.confirme === false ? tr('La commande a abouti, mais le point est toujours détecté.') : tr('Correction faite, mais elle n\'a pas pu être vérifiée.'), { error: true });
    });
  }
  function annuler(id) {
    const e = SN.centre.journal.find((x) => x.id === id); if (!e?.annulation) return;
    confirmer({ titre: tr('Annuler cette correction ?'), effet: tr('Le réglage précédent revient : « {point} » sera de nouveau à traiter.', { point: titre(e) }), commande: e.annulation.commande, bouton: tr('Annuler la correction') }, async () => {
      await api('/api/sentinelle/annuler', { json: { entree: id, empreinte: e.annulation.empreinte, consentement: true } });
      toast(tr('Correction annulée.'));
    });
  }
  async function surveiller(actif) {
    const heures = +$('#snRythme').value, noms = SN.centre.rapport.categories.map((x) => tr(SN.plan.categories.find((c) => c.id === x)?.titre || x)).join(', ');
    if (actif && !SN.centre.surveillance.actif && !confirm(tr('Sentinelle relira sans te redemander, tant que Seydam est ouvert : {noms}. Tu peux l\'arrêter à tout moment. Activer ?', { noms }))) return;
    await simple('/api/sentinelle/surveillance', { method: 'PUT', json: { actif, heures, consentement: true } });
  }
  function pastille(n) {
    const b = $('#modeSentinelle'); if (!b) return;
    let p = b.querySelector('.sn-pastille');
    if (!n) return p?.remove();
    if (!p) { p = document.createElement('i'); p.className = 'sn-pastille'; b.append(p); }
    p.textContent = n > 9 ? '9+' : n; p.setAttribute('aria-label', tr('{n} alertes', { n }));
  }
  async function simple(url, opts) { try { await api(url, opts); home(); } catch (e) { toast(e.message, { error: true }); } }

  // ── choix de ce qui est lu, et accord ──
  function renderSetup() {
    const p = SN.plan, m = p.machine || {};
    const cats = p.categories.map((c) => `<li class="sn-cat ${c.disponible ? '' : 'off'}">
        <label><input type="checkbox" name="snCat" value="${esc(c.id)}" ${SN.sel.has(c.id) && c.disponible ? 'checked' : ''} ${c.disponible ? '' : 'disabled'}>
          <span><b>${esc(tr(c.titre))}</b><small>${esc(tr(c.description))}</small></span></label>
        <details><summary>${tr('Ce qui sera lu')}</summary><ul>${c.lit.map((x) => `<li>${esc(tr(x))}</li>`).join('') || `<li>${tr('Non pris en charge sur ce système')}</li>`}</ul>
          ${c.commandes.length ? `<div class="sn-cmds-lbl">${tr('Commandes en lecture seule lancées')}</div><code class="sn-cmdlist">${c.commandes.map(esc).join('<br>')}</code>` : ''}</details></li>`).join('');
    paint(`<div class="sn-wrap">
      <div class="sn-top"><button class="btn ghost sm" id="snBack">${icon('chevron-right')} ${tr('Retour')}</button></div>
      ${bannersHTML(p)}
      <section class="sn-card sn-setup"><h2>${tr('Nouvelle analyse')}</h2>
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
      </section></div>`);
  }

  async function lancer(cats) {
    if (SN.busy) return;
    SN.busy = true; renderHome();
    try {
      await api('/api/sentinelle/analyses', { json: { categories: cats || [...SN.sel], options: { dnsInverse: SN.dns }, consentement: true } });
      SN.accord = false;
      if (SN.view === 'setup') SN.view = 'home';
    } catch (e) { toast(e.message, { error: true }); }
    SN.busy = false;
    if (S.mode === 'sentinelle' && SN.view === 'home') home(); else if (S.mode === 'sentinelle' && SN.view === 'setup') renderHome();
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
      ${cmds ? `<div class="sn-cmds"><div class="sn-cmds-lbl">${tr('Commande à copier et à vérifier avant de la lancer')}</div>${cmds}</div>` : ''}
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
      <div class="sn-top"><button class="btn ghost sm" id="snBack">${icon('chevron-right')} ${tr('Retour')}</button><span class="spacer"></span>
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
    if (t.id === 'snVerif') return SN.centre.rapport ? lancer(SN.centre.rapport.categories) : (SN.view = 'setup', renderHome());
    if (t.id === 'snSurv') return surveiller(!SN.centre.surveillance.actif);
    if (t.id === 'snVues') return simple('/api/sentinelle/alertes/vues', { method: 'POST' }).then(() => pastille(0));
    if (t.id === 'snSetup') { SN.view = 'setup'; return renderHome(); }
    if (t.dataset.rapport) return openReport(t.dataset.rapport);
    if (t.dataset.corriger) return corriger(t.dataset.corriger);
    if (t.dataset.annuler) return annuler(t.dataset.annuler);
    if (t.dataset.ouvrir) return api('/api/sentinelle/ouvrir', { json: { rapport: SN.centre.rapport.id, cle: t.dataset.ouvrir } }).then(() => toast(tr('Réglage ouvert. Reviens ensuite vérifier ici.'))).catch((x) => toast(x.message, { error: true }));
    if (t.dataset.accepter) {
      if (!confirm(tr('Accepter ce risque ? Il ne comptera plus dans l\'état, mais restera visible dans « Risques acceptés ».'))) return;
      return simple('/api/sentinelle/risques', { json: { rapport: SN.centre.rapport.id, cle: t.dataset.accepter } });
    }
    if (t.dataset.reprendre) return simple('/api/sentinelle/risques/' + t.dataset.reprendre, { method: 'DELETE' });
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
    else if (e.target.id === 'snRythme') { if (SN.centre.surveillance.actif) surveiller(true); }
    else if (e.target.id === 'snDns') SN.dns = e.target.checked;
    else if (e.target.id === 'snAccord') { SN.accord = e.target.checked; renderHome(); }
  });

  // ── API pour app.js ──
  window.Sentinelle = {
    enter, leave, home, pastille,
    get cur() { return SN.cur; },
    emptyHTML() {
      return `<div class="empty sn-empty"><div class="logo">${icon('radar')}</div><h2>${tr('Analyse par l\'IA')}</h2><p class="empty-sub">${tr('Le rapport est joint à la conversation ; le modèle local l\'explique et répond à tes questions, sans rien inventer.')}</p></div>`;
    },
  };
  window.addEventListener('seydam:lang', () => { if (S.mode !== 'sentinelle') return; if (SN.view === 'report' && SN.cur) renderReport(); else if (SN.plan) renderHome(); });
  if (S.mode === 'sentinelle') enter();
})();
