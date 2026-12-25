/* Seydam AI — Notifications : la cloche réunit les nouveautés de Seydam, la veille, les tâches terminées et la sécurité.
   Le serveur (avis_web.py) donne les faits et ce qui a déjà été vu ; les textes sont écrits ici, dans la langue de l'interface. */
(() => {
  const A = { avis: [], vues: new Set(), filtre: 'tout' };
  const FILTRES = [['tout', nt('Tout')], ['nouv', nt('Nouveautés')], ['veille', nt('Veille')], ['tache', nt('Tâches')], ['securite', nt('Sécurité')]];
  const FAMILLE = { plugin: 'securite', nouv: 'nouv', modele: 'veille', faille: 'securite', editeur: 'veille', maj: 'veille', sentinelle: 'securite', tache: 'tache' };
  const ICONE = { plugin: 'package', tache: 'clock', modele: 'telescope', faille: 'shield', editeur: 'code', maj: 'download', sentinelle: 'radar' };
  const RECENTES = 3;   // une première installation ne présente pas toute l'histoire de Seydam comme « à lire »
  const TEXTE = {
    tache: (a) => ({ t: tr('Tâche « {name} » : {status}', { name: a.nom, status: tr(a.etat || '') }), d: a.texte, b: a.conv ? tr('Lire') : tr('Voir les tâches'),
      go: () => (a.conv ? openConv(a.conv).catch(() => toast(tr('Conversation introuvable (supprimée ?)'), { error: true })) : Schedule.open()) }),
    modele: (a) => ({ t: tr('Un nouveau modèle tient sur ta machine'), d: a.nom, b: tr('Voir'), go: () => Veille.ouvrir() }),
    maj: (a) => (a.echec ? { t: tr('Mise à jour annulée'), d: tr("La version {v} n'a pas démarré correctement. Seydam a remis la version {avant} avec tes données.", { v: a.nom, avant: a.echec }), b: tr('Voir'), go: () => Veille.ouvrir() }
      : { t: tr('Seydam {v} est disponible', { v: a.nom }), d: tr('Installe-la depuis la page Veille.'), b: tr('Voir'), go: () => Veille.ouvrir() }),
    editeur: (a) => ({ t: a.echec ? tr('Une évolution de Seydam attend ton aide') : tr('Une évolution de Seydam attend ta relecture'), d: a.nom, b: tr('Voir'), go: () => Veille.ouvrir() }),
    plugin: (a) => ({ t: tr('Plugin retiré par sécurité : {nom}', { nom: a.nom }), d: a.raison, b: tr('Voir'), go: () => Savoirs.open('kits') }),
    faille: (a) => ({ t: tr('Faille connue dans un composant de Seydam'), d: `${a.nom} · ${a.corrige ? tr('Corrigée dans la version {v}', { v: a.corrige }) : tr('Pas encore de correction')}`, b: tr('Voir'), go: () => Veille.ouvrir() }),
    sentinelle: (a) => ({ t: tr('Sentinelle a vu du nouveau sur cet ordinateur'), d: tr('Alertes à regarder : {n}', { n: a.n }), b: tr('Voir'), go: () => setMode('sentinelle') }),
  };
  function tous() {
    const nouv = (window.Nouveautes?.liste() || []).map((n, i) => ({ id: 'nouv:' + n.id, genre: 'nouv', ico: n.ico, ts: new Date(n.j + 'T12:00').getTime() / 1000,
      vu: i >= RECENTES || A.vues.has(n.id), t: tr(n.t), d: tr(n.d), b: tr('Essayer'), go: n.go }));
    const autres = A.avis.map((a) => ({ ...a, ico: ICONE[a.genre], ...TEXTE[a.genre](a) }));
    return [...autres, ...nouv].sort((x, y) => (x.vu - y.vu) || (y.ts - x.ts));
  }
  const panneau = document.createElement('section');
  panneau.className = 'av'; panneau.id = 'avis'; panneau.hidden = true; panneau.setAttribute('role', 'dialog'); panneau.setAttribute('aria-labelledby', 'avTitre');
  document.body.append(panneau);
  const bouton = $('#avisBtn');

  function pastille() {
    const n = tous().filter((a) => !a.vu).length, nb = $('#avisNb');
    nb.hidden = !n; nb.textContent = n > 9 ? '9+' : n;
    bouton.title = tr('Notifications'); bouton.setAttribute('aria-label', n ? tr('Notifications, à lire : {n}', { n }) : tr('Notifications'));
  }
  function dessiner() {
    const L = tous(), vus = L.filter((a) => A.filtre === 'tout' || FAMILLE[a.genre] === A.filtre);
    const jour = (ts) => (ts ? I18N.date(new Date(ts * 1000), { day: 'numeric', month: 'short' }) : '');
    panneau.innerHTML = `<header><h2 id="avTitre">${tr('Notifications')}</h2><button type="button" class="btn sm" data-av="tout" ${L.some((a) => !a.vu) ? '' : 'disabled'}>${tr('Tout marquer comme lu')}</button>
        <button type="button" class="icon-btn" data-av="fermer" aria-label="${tr('Fermer')}">${icon('x')}</button></header>
      <div class="av-filtres" role="group" aria-label="${tr('Filtrer')}">${FILTRES.map(([k, t]) => `<button type="button" data-filtre="${k}" aria-pressed="${A.filtre === k}">${tr(t)}</button>`).join('')}</div>
      <ul>${vus.map((a) => `<li class="${a.vu ? '' : 'neuf'}">${icon(a.ico)}<div><b>${esc(a.t)}</b>${a.d ? `<p>${esc(a.d)}</p>` : ''}<small>${tr(FILTRES.find((f) => f[0] === FAMILLE[a.genre])[1])} · ${jour(a.ts)}</small></div>
        <button type="button" class="btn sm" data-avis="${esc(a.id)}" aria-label="${esc(a.b + ' : ' + a.t)}">${a.b}</button></li>`).join('') || `<li class="av-vide">${tr('Rien ici pour le moment.')}</li>`}</ul>`;
    pastille();
  }
  async function charger() {
    try { const r = await api('/api/notifications'); A.avis = r.avis; A.vues = new Set(r.nouveautes); } catch { return; }
    if (panneau.hidden) pastille(); else dessiner();
  }
  async function lire(ids) {
    for (const i of ids) { if (i.startsWith('nouv:')) A.vues.add(i.slice(5)); const a = A.avis.find((x) => x.id === i); if (a) a.vu = true; }
    pastille();
    if (ids.length) await api('/api/notifications/vues', { json: { ids: ids.slice(0, 100) } }).catch(() => {});
  }
  function ouvrir() { closeOverlays(); panneau.hidden = false; bouton.setAttribute('aria-expanded', 'true'); dessiner(); panneau.querySelector('[data-av="fermer"]').focus(); charger(); }
  function fermer(rendre = true) { if (panneau.hidden) return; panneau.hidden = true; bouton.setAttribute('aria-expanded', 'false'); if (rendre) bouton.focus(); }

  bouton.onclick = () => (panneau.hidden ? ouvrir() : fermer());
  panneau.addEventListener('click', async (e) => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.av === 'fermer') return fermer();
    if (b.dataset.av === 'tout') { lire(tous().filter((a) => !a.vu).map((a) => a.id)); dessiner(); return panneau.querySelector('[data-av="fermer"]').focus(); }
    if (b.dataset.filtre) { A.filtre = b.dataset.filtre; dessiner(); return panneau.querySelector(`[data-filtre="${A.filtre}"]`).focus(); }
    const a = tous().find((x) => x.id === b.dataset.avis); if (!a) return;
    lire([a.id]); fermer(false); $('#settings').hidden = true; a.go();
  });
  document.addEventListener('pointerdown', (e) => { if (!panneau.hidden && !panneau.contains(e.target) && !e.target.closest('.av-pick')) fermer(false); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !panneau.hidden) { e.stopPropagation(); fermer(); } }, true);
  window.addEventListener('seydam:lang', () => { if (panneau.hidden) pastille(); else dessiner(); });
  pastille(); charger(); setInterval(charger, 300000);
  window.Avis = { ouvrir, fermer, charger };
})();
