/* Seydam AI — Nouveautés : ce qui a été ajouté, et comment l'essayer. Affichées dans la cloche (avis.js). */
(function () {
  'use strict';
  const studio = (esp) => () => { localStorage.setItem('seydam.studioEspace', esp); setMode('studio'); ($('#stHome') || $('#sdHome'))?.click(); window.Studio?.enter(); };
  const reglage = (t) => () => openSettings(t);
  // la plus récente d'abord ; f : fonction qu'un administrateur peut arrêter
  const LISTE = [
    { id: 'tri', j: '2026-12-26', ico: 'trash', t: nt('Supprimer plusieurs conversations'), d: nt("« Sélectionner », au-dessus de la liste : celles d'aujourd'hui, de la semaine, du mois, toutes, ou une par une."), go: () => { setMode('chat'); $('#convList [data-tri="ouvrir"]')?.click(); } },
    { id: 'essais1', j: '2026-12-26', ico: 'globe', t: nt('Une recherche web plus fiable'), d: nt("Quand le moteur public refuse, Seydam lit les flux d'actualité de grands médias. Avec une clé gratuite, il cherche sur tout le web. Réglages → Web."), go: reglage('web') },
    { id: 'locaux', j: '2026-12-26', ico: 'folder', t: nt('Tes modèles déjà téléchargés'), d: nt("Un modèle GGUF est déjà sur ton ordinateur ? Choisis son dossier, ou envoie-le depuis ton téléphone : Seydam l'utilise sans le télécharger à nouveau."), go: reglage('models') },
    { id: 'empreinte', j: '2026-12-26', ico: 'lock', t: nt('Empreinte ou visage sur téléphone'), d: nt("Depuis ton téléphone, ouvre Réglages → Mon compte → Clés d'accès et suis les étapes. Ensuite, plus de mot de passe ni d'avertissement."), go: reglage('account') },
    { id: 'plugins', j: '2026-12-25', ico: 'package', f: 'plugins', t: nt('Des plugins validés'), d: nt("La communauté pourra proposer des ajouts. Seuls ceux relus et signés par l'équipe s'installent, et leurs applications restent isolées."), go: () => Savoirs.open('kits') },
    { id: 'appel', j: '2026-12-25', ico: 'mic', f: 'assistant', t: nt("Appelle l'assistant par son nom"), d: nt("Dis « Dis Seydam » et parle, sans toucher à rien. À activer dans Réglages → Voix : le micro reste alors ouvert tant que la page est ouverte."), go: reglage('voice') },
    { id: 'oral', j: '2026-12-25', ico: 'mic', t: nt('Épreuve orale'), d: nt("Lis trois phrases, puis réponds à trois questions. Il en faut deux sur trois dans chaque partie. On vérifie que tu te fais comprendre, pas ton accent."), go: () => window.Cours?.dialogue() },
    { id: 'editeur', j: '2026-12-25', ico: 'code', f: 'editeur', t: nt('Seydam prépare ses propres évolutions'), d: nt('Une faille ou une idée devient un changement testé dans une copie, puis une demande de fusion si tu es d\'accord. À activer dans Réglages → Fonctions.'), go: reglage('fonctions') },
    { id: 'virtuelles', j: '2026-12-25', ico: 'server', f: 'studio', t: nt('Des ordinateurs à prendre en main'), d: nt("Linux, réseau, test d'intrusion, enquête, domaine Active Directory : de vraies machines virtuelles, isolées, dans le laboratoire."), go: studio('labo') },
    { id: 'paillasses', j: '2026-12-25', ico: 'flask', f: 'studio', t: nt('Un vrai laboratoire, sans écrire de code'), d: nt("Dosages, molécules, circuits, génétique, statistiques, réseaux de neurones : 38 expériences à manipuler, un cahier, et des leçons qui s'en servent."), go: studio('labo') },
    { id: 'maj', j: '2026-12-25', ico: 'download', t: nt('Seydam se met à jour'), d: nt("Un bouton pour installer la nouvelle version. Si elle ne démarre pas, l'ancienne revient seule."), go: () => Veille.ouvrir() },
    { id: 'veille2', j: '2026-12-25', ico: 'telescope', t: nt('Compare avant de changer de modèle'), d: nt("Mêmes questions, réponses anonymes : tu choisis ton modèle préféré. Et un article peut devenir une compétence à essayer."), go: () => Veille.ouvrir() },
    { id: 'veille', j: '2026-12-25', ico: 'telescope', t: nt('La veille a sa page'), d: nt("Nouveaux modèles, sécurité et actualité de l'IA au même endroit. Les notifications sont dans la cloche."), go: () => Veille.ouvrir() },
    { id: 'dehors', j: '2026-12-25', ico: 'phone', t: nt('Seydam hors de chez toi'), d: nt("Quelle que soit ta box : un code à scanner, et ton téléphone retrouve Seydam partout."), go: reglage('dehors') },
    { id: 'android', j: '2026-12-25', ico: 'phone', t: nt('Un téléphone Android dans le Studio'), d: nt('En option : active-le ici, puis essaie tes applications Android dans un téléphone virtuel.'), go: reglage('fonctions') },
    { id: 'prononciation', j: '2026-12-25', ico: 'mic', t: nt('Aide à la prononciation'), d: nt('Lis une phrase : Seydam te montre les sons à revoir et comment les former. Ta voix reste sur ta machine.'), go: () => window.Prononciation?.ouvrir({}) },
    { id: 'pratique', j: '2026-12-25', ico: 'chat', t: nt('Parler pour apprendre une langue'), d: nt('Après une leçon de langue, pratique-la en conversation. Tes fautes reviennent dans les exercices et à l\'examen.'), go: () => window.Cours?.dialogue() },
    { id: 'examen', j: '2026-12-25', ico: 'grad', t: nt('Un examen à la fin de chaque cours'), d: nt('Toutes les notions sont vérifiées avec des questions nouvelles. Une fois validé, le cours rejoint tes notions acquises.'), go: () => window.Cours?.dialogue() },
    { id: 'conseil', j: '2026-12-25', ico: 'sparkles', t: nt('Le bon modèle, sans envoi surprise'), d: nt("Seydam conseille un modèle de ta machine pour chaque usage. Une API externe ne sert que si tu la choisis."), go: reglage('models') },
    { id: 'machines', j: '2026-12-25', ico: 'server', t: nt('Partager la puissance de deux machines'), d: nt("Relie un autre ordinateur avec un code : quand l'un est occupé, l'autre répond."), go: reglage('machines') },
    { id: 'odf', j: '2026-12-25', ico: 'word', t: nt('Fichiers OpenDocument'), d: nt('Les fichiers .odt, .ods et .odp s\'ouvrent à côté de la conversation, se modifient et se créent.'), go: () => setMode('chat') },
    { id: 'git', j: '2026-12-24', ico: 'code', f: 'atelier', t: nt("Git jusqu'à la demande de fusion"), d: nt("Dans l'éditeur de code : branches, envoi, et une demande de fusion que Seydam peut rédiger. Rien ne part sans ton clic."), go: () => setMode('atelier') },
    { id: 'projet', j: '2026-12-24', ico: 'sliders', f: 'atelier', t: nt('Consignes et actions du projet'), d: nt('Un fichier AGENTS.md dit à Seydam comment travailler dans un dossier. Tests et mise en forme peuvent se lancer tout seuls.'), go: () => setMode('atelier') },
    { id: 'langages', j: '2026-12-24', ico: 'cpu', f: 'studio', t: nt('Six langages de plus au laboratoire'), d: nt("Octave, Java, Go, Rust, PHP et Perl, isolés, sans rien installer d'autre."), go: studio('labo') },
    { id: 'recherche', j: '2026-12-24', ico: 'globe', t: nt('Une nouvelle recherche sur le Web'), d: nt('Seydam lit les pages, garde les passages utiles et montre ses preuves.'), go: reglage('web') },
    { id: 'cours', j: '2026-12-24', ico: 'grad', t: nt('Des cours complets'), d: nt('Demande un cours sur une matière : un plan, des leçons, puis des exercices corrigés dans la discussion.'), go: () => setMode('chat') },
    { id: 'ecrans', j: '2026-12-24', ico: 'pencil', f: 'studio', t: nt('Plusieurs écrans en une demande'), d: nt("Le Design crée tous les écrans d'un projet, puis les enchaîne pour l'essayer."), go: studio('design') },
    { id: 'video', j: '2026-12-24', ico: 'play', f: 'studio', t: nt('Images et vidéos'), d: nt('Crée des images et de courtes vidéos sur ta machine, puis monte-les.'), go: studio('images') },
    { id: 'fonctions', j: '2026-12-24', ico: 'sliders', t: nt('Garder seulement ce qui te sert'), d: nt('Chaque grande fonction peut être arrêtée ou cachée.'), go: reglage('fonctions') },
  ];
  const visibles = () => LISTE.filter((n) => (n.f !== 'editeur' || 'editeur' in (S.status?.fonctions || {})) && (n.f === 'editeur' || !n.f || S.status?.fonctions?.[n.f] !== false));
  window.Nouveautes = { liste: visibles };
})();
