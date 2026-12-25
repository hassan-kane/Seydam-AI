/* Seydam AI — Nouveautés : ce qui a été ajouté, et un bouton pour l'essayer. Un point le signale tant que la dernière n'a pas été vue. */
(function () {
  'use strict';
  const VU = 'seydam.nouveautes';
  const studio = (esp) => () => { localStorage.setItem('seydam.studioEspace', esp); setMode('studio'); ($('#stHome') || $('#sdHome'))?.click(); window.Studio?.enter(); };
  const reglage = (t) => () => openSettings(t);
  // la plus récente d'abord ; f : fonction qu'un administrateur peut arrêter
  const LISTE = [
    { id: 'dehors', ico: 'phone', t: nt('Seydam hors de chez toi'), d: nt("Par le VPN de ta Freebox : un code à scanner, et ton téléphone retrouve Seydam partout."), go: reglage('dehors') },
    { id: 'android', ico: 'phone', t: nt('Un téléphone Android dans le Studio'), d: nt('En option : active-le ici, puis essaie tes applications Android dans un téléphone virtuel.'), go: reglage('fonctions') },
    { id: 'prononciation', ico: 'mic', t: nt('Aide à la prononciation'), d: nt('Lis une phrase : Seydam te montre les sons à revoir et comment les former. Ta voix reste sur ta machine.'), go: () => window.Prononciation?.ouvrir({}) },
    { id: 'pratique', ico: 'chat', t: nt('Parler pour apprendre une langue'), d: nt('Après une leçon de langue, pratique-la en conversation. Tes fautes reviennent dans les exercices et à l\'examen.'), go: () => window.Cours?.dialogue() },
    { id: 'examen', ico: 'grad', t: nt('Un examen à la fin de chaque cours'), d: nt('Toutes les notions sont vérifiées avec des questions nouvelles. Une fois validé, le cours rejoint tes notions acquises.'), go: () => window.Cours?.dialogue() },
    { id: 'conseil', ico: 'sparkles', t: nt('Le bon modèle, sans envoi surprise'), d: nt("Seydam conseille un modèle de ta machine pour chaque usage. Une API externe ne sert que si tu la choisis."), go: reglage('models') },
    { id: 'machines', ico: 'server', t: nt('Partager la puissance de deux machines'), d: nt("Relie un autre ordinateur avec un code : quand l'un est occupé, l'autre répond."), go: reglage('machines') },
    { id: 'odf', ico: 'word', t: nt('Fichiers OpenDocument'), d: nt('Les fichiers .odt, .ods et .odp s\'ouvrent à côté de la conversation, se modifient et se créent.'), go: () => setMode('chat') },
    { id: 'git', ico: 'code', f: 'atelier', t: nt("Git jusqu'à la demande de fusion"), d: nt("Dans l'éditeur de code : branches, envoi, et une demande de fusion que Seydam peut rédiger. Rien ne part sans ton clic."), go: () => setMode('atelier') },
    { id: 'projet', ico: 'sliders', f: 'atelier', t: nt('Consignes et actions du projet'), d: nt('Un fichier AGENTS.md dit à Seydam comment travailler dans un dossier. Tests et mise en forme peuvent se lancer tout seuls.'), go: () => setMode('atelier') },
    { id: 'langages', ico: 'cpu', f: 'studio', t: nt('Six langages de plus au laboratoire'), d: nt("Octave, Java, Go, Rust, PHP et Perl, isolés, sans rien installer d'autre."), go: studio('labo') },
    { id: 'recherche', ico: 'globe', t: nt('Une nouvelle recherche sur le Web'), d: nt('Seydam lit les pages, garde les passages utiles et montre ses preuves.'), go: reglage('web') },
    { id: 'cours', ico: 'grad', t: nt('Des cours complets'), d: nt('Demande un cours sur une matière : un plan, des leçons, puis des exercices corrigés dans la discussion.'), go: () => setMode('chat') },
    { id: 'ecrans', ico: 'pencil', f: 'studio', t: nt('Plusieurs écrans en une demande'), d: nt("Le Design crée tous les écrans d'un projet, puis les enchaîne pour l'essayer."), go: studio('design') },
    { id: 'video', ico: 'play', f: 'studio', t: nt('Images et vidéos'), d: nt('Crée des images et de courtes vidéos sur ta machine, puis monte-les.'), go: studio('images') },
    { id: 'fonctions', ico: 'sliders', t: nt('Garder seulement ce qui te sert'), d: nt('Chaque grande fonction peut être arrêtée ou cachée.'), go: reglage('fonctions') },
  ];
  const visibles = () => LISTE.filter((n) => !n.f || S.status?.fonctions?.[n.f] !== false);
  const neuf = () => localStorage.getItem(VU) !== LISTE[0].id;
  function html() {
    return `<h3 style="margin-top:18px">${tr('Nouveautés')}</h3><div class="nouv">${visibles().map((n) => `<div class="row"><span class="nouv-i">${icon(n.ico)}</span><div class="grow"><b>${tr(n.t)}</b><small>${tr(n.d)}</small></div>
      <button type="button" class="btn sm" data-nouv="${n.id}" aria-label="${tr('Essayer : {nom}', { nom: tr(n.t) })}">${tr('Essayer')}</button></div>`).join('')}</div>`;
  }
  function monter(B) {
    B.insertAdjacentHTML('beforeend', html());
    B.onclick = (e) => { const b = e.target.closest('[data-nouv]'); if (!b) return; $('#settings').hidden = true; LISTE.find((n) => n.id === b.dataset.nouv).go(); };
    localStorage.setItem(VU, LISTE[0].id); point();
  }
  function point() { for (const b of [$('#settingsBtn'), $('#tabs [data-tab="about"]')]) b?.classList.toggle('neuf', neuf()); }
  point();
  window.Nouveautes = { monter };
})();
