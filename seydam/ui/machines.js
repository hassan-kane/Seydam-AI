/* Seydam AI — Réglages → Machines reliées : prêter le moteur de cette machine, ou emprunter celui d'une autre, avec un code. */
(function () {
  'use strict';
  let v = null, code = null, minuteur = 0;
  const vu = (t) => (t ? I18N.date(t, { dateStyle: 'medium', timeStyle: 'short' }) : '');

  function etat(l) {
    if (l.refus) return ['ko', tr('Ne prête plus : relie-la de nouveau avec un code')];
    if (!l.joignable) return ['ko', tr('Éteinte ou hors du réseau')];
    if (!l.modele) return ['ko', tr('Aucun modèle chargé là-bas')];
    return l.libre ? ['ok', tr('Prête')] : ['', tr('Occupée')];
  }

  function paint(B) {
    const admin = (S.status?.user?.perms || []).includes('fournisseurs.admin');
    if (!v) { B.innerHTML = `<h3>${tr('Machines reliées')}</h3><p class="fine">${tr('Réservé aux administrateurs.')}</p>`; return; }
    B.innerHTML = `<h3>${tr('Machines reliées')}</h3>
      <p class="sub">${tr("Deux ordinateurs avec Seydam peuvent partager leur puissance sur ton réseau. Quand l'un est occupé, la demande part vers l'autre. L'échange est chiffré et ne passe pas par Internet.")}</p>
      <h3 class="mc-t">${tr('Utiliser une autre machine')}</h3>
      ${v.liens.map((l) => { const [c, t] = etat(l); return `<div class="row mc" data-lien="${esc(l.id)}"><span data-icon="server"></span><div class="grow"><b>${esc(l.nom)}</b><span class="tag-s ${c === 'ok' ? 'acc' : ''}">${t}</span>
        <small>${esc([l.modele, l.adresse].filter(Boolean).join(' · '))}</small>
        <label class="switch-row"><span class="switch"><input type="checkbox" data-auto ${l.auto ? 'checked' : ''} ${admin ? '' : 'disabled'}><i></i></span> ${tr('Répartir les demandes automatiquement')}</label></div>
        <button type="button" class="btn sm" data-delier>${tr('Délier')}</button></div>`; }).join('')}
      <form id="mcLier" class="mc-form"><p class="fine">${tr("Sur l'autre machine : Réglages → Machines reliées, active le prêt, puis demande un code.")}</p>
        <div class="field"><input id="mcAdr" autocomplete="off" data-voix="non" aria-label="${tr("Adresse de l'autre machine")}" placeholder="192.168.1.20:8090">
          <input id="mcCode" autocomplete="off" data-voix="non" maxlength="9" aria-label="${tr('Code de liaison')}" placeholder="ABCD-2345"><button class="btn primary">${tr('Relier')}</button></div></form>
      <h3 class="mc-t">${tr('Prêter cette machine')}</h3>
      <label class="switch-row"><span class="switch"><input type="checkbox" id="mcPret" ${v.preter ? 'checked' : ''} ${admin ? '' : 'disabled'}><i></i></span> ${tr("Laisser les machines reliées utiliser mon moteur quand il est libre")}</label>
      <p class="fine">${tr("Elles n'ont accès qu'au modèle local chargé : ni à tes conversations, ni à tes fichiers, ni à tes comptes. Leurs textes passent en mémoire et ne sont pas gardés. Tes demandes restent prioritaires, mais une réponse déjà commencée va jusqu'au bout.")}</p>
      ${v.preter ? `<div class="field"><input id="mcNom" maxlength="40" aria-label="${tr('Nom de cette machine')}" value="${esc(v.nom)}"><button type="button" class="btn" id="mcGarder">${tr('Renommer')}</button></div>
        ${v.reseau ? '' : `<p class="fine mc-avis">${tr("Seydam n'est ouvert qu'à cet ordinateur. Pour le prêter : Réglages → Comptes → Réseau, puis redémarre-le.")}</p>`}
        ${code ? `<div class="mc-code" role="status"><b>${code.code}</b><small>${tr('Adresse à saisir : {liste}', { liste: I18N.list(code.adresses.map(esc)) })}</small><small>${tr('Valable cinq minutes, une seule fois.')}</small></div>` : ''}
        <div class="ap-actions"><button type="button" class="btn primary" id="mcCodeB" ${v.reseau ? '' : 'disabled'}>${code ? tr('Nouveau code') : tr('Demander un code')}</button></div>
        ${v.clients.map((c) => `<div class="row mc" data-client="${esc(c.id)}"><span data-icon="monitor"></span><div class="grow"><b>${esc(c.nom)}</b><small>${tr('Demandes : {n}', { n: c.demandes })} · ${tr('Vue le {date}', { date: vu(c.vu) })}</small></div>
          <button type="button" class="btn sm" data-retirer>${tr('Retirer')}</button></div>`).join('')}` : ''}`;
    B.querySelectorAll('[data-icon]').forEach((x) => { x.innerHTML = icon(x.dataset.icon); });
  }

  async function faire(B, url, o, msg) {
    try { v = await api(url, o); if (msg) toast(msg); } catch (e) { toast(e.message, { error: true }); }
    if (B.querySelector('.mc-t')) paint(B);
    refreshStatus();
  }

  async function render(B) {
    try { v = await api('/api/machines'); } catch { v = null; }
    if (v?.reseau === false || !v?.preter) code = null;
    paint(B);
    if (!v) return;
    B.onclick = async (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.id === 'mcGarder') return faire(B, '/api/machines', { method: 'PUT', json: { nom: $('#mcNom').value } }, tr('Enregistré'));
      if (t.id === 'mcCodeB') {
        try { code = await api('/api/machines/code', { json: {} }); clearTimeout(minuteur); minuteur = setTimeout(() => { code = null; if ($('#mcCodeB')) paint(B); }, code.duree * 1000); } catch (er) { toast(er.message, { error: true }); }
        return paint(B);
      }
      const l = t.closest('[data-lien]')?.dataset.lien, c = t.closest('[data-client]')?.dataset.client;
      if (l && confirm(tr('Délier cette machine ? Ses modèles quitteront ton menu.'))) return faire(B, `/api/machines/liens/${encodeURIComponent(l)}`, { method: 'DELETE' });
      if (c && confirm(tr("Retirer cette machine ? Elle ne pourra plus utiliser ton moteur."))) return faire(B, `/api/machines/clients/${encodeURIComponent(c)}`, { method: 'DELETE' });
    };
    B.onchange = (e) => {
      if (e.target.id === 'mcPret') { code = null; faire(B, '/api/machines', { method: 'PUT', json: { preter: e.target.checked } }); }
      else if (e.target.dataset.auto !== undefined) faire(B, `/api/machines/liens/${encodeURIComponent(e.target.closest('[data-lien]').dataset.lien)}`, { method: 'PUT', json: { auto: e.target.checked } });
    };
    B.onsubmit = async (e) => {
      if (e.target.id !== 'mcLier') return;
      e.preventDefault();
      const b = e.target.querySelector('button'), adresse = $('#mcAdr').value, c = $('#mcCode').value;
      b.disabled = true;
      try { v = await api('/api/machines/lier', { json: { adresse, code: c } }); toast(tr('Machine reliée')); paint(B); refreshStatus(); } catch (er) { toast(er.message, { error: true }); b.disabled = false; }
    };
    if (v.liens.length) faire(B, '/api/machines/verifier', { json: {} });
  }
  window.Machines = { render };
})();
