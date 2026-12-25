// Seydam AI — guides intégrés : une fiche courte par espace (à quoi ça sert, pour commencer, ce qui marche sur cette machine,
// limites). Bouton « ? » en haut, ou « Guide » dans la barre latérale sur téléphone. À la première visite d'un espace, une
// petite proposition s'affiche une fois ; le choix est gardé avec le compte, donc valable sur tous les appareils.
// Règle : ne rien promettre. Chaque ligne « sur cette machine » est calculée d'après l'état réel renvoyé par /api/status.
(function () {
  'use strict';
  const peut = (p) => (window.can ? window.can(p) : true);
  const st = () => S.status || {};
  const kit = (k) => !!st().kits?.[k];
  const onglet = (t) => window.Reglages?.visible(t);
  const reglage = (t) => (onglet(t) ? { r: t } : null);          // lien seulement si la personne a accès à cet onglet
  const actif = (f) => window.Fonctions?.active(f) ?? true;
  const distant = () => st().clientLocal === false;

  // Une ligne « sur cette machine » : [marche ?, texte si oui, texte si non, lien pour l'activer]
  const GUIDES = {
    chat: {
      icone: 'chat', nom: nt('Discussion'),
      but: nt('Pose une question, joins un fichier ou parle. Seydam choisit lui-même les outils utiles parmi ceux qui sont activés.'),
      debut: () => [
        ['paperclip', tr('Résumer un document'), tr('Joins un fichier avec le trombone, puis envoie.'), { p: tr('Résume ce document en cinq points.') }],
        ['word', tr('Écrire un document'), tr('Word, Excel, PowerPoint, PDF ou Markdown : il s\'ouvre à côté, tu le retouches en cliquant dans le texte ou en le demandant.'), { p: tr('Rédige un document Word sur ') }],
        actif('cours') && ['grad', tr('Apprendre une matière'), tr('Le bouton « Apprendre » ouvre un cours suivi : leçons, exercices, puis examen.')],
        ['telescope', tr('Comparer des sources'), tr('Active « Recherche approfondie » pour un rapport avec ses sources.'), { p: tr('Compare les avantages et les limites de ') }],
        ['code', tr('Calculer ou vérifier'), tr('Seydam écrit un petit programme Python et l\'exécute.'), { p: tr('Calcule, en montrant les étapes : ') }],
      ].filter(Boolean),
      machine: () => [
        [true, tr('Fichiers lus : PDF, Word, Excel, PowerPoint, OpenDocument, CSV, texte et code.')],
        [kit('vision') && (st().models || []).some((m) => m.vision), tr('Images : Seydam peut les regarder et les décrire.'), tr('Images : aucun modèle installé ne sait les lire.'), reglage('models')],
        [kit('web'), tr('Recherche web : ta question part alors vers un moteur de recherche.'), tr('Recherche web : désactivée.'), { k: true }],
        [kit('docs') && !!(st().folders?.length || st().docs?.chunks), tr('Tes documents : Seydam les consulte et cite les passages.'), tr('Tes documents : aucun dossier choisi.'), reglage('docs')],
        [kit('voice') && !!st().voice?.installed, tr('Voix : dictée et conversation.'), tr('Voix : la dictée n\'est pas installée.'), reglage('voice')],
        [kit('knowledge') && (st().knowledgePackages || 0) > 0, tr('Encyclopédie hors ligne : disponible.'), tr('Encyclopédie hors ligne : aucun paquet installé.'), { s: 'connaissances' }],
      ],
      limites: [nt('Seydam peut se tromper : vérifie les chiffres, les dates et les citations importantes.'),
        nt('Sans recherche web, il ne connaît pas l\'actualité.'),
        nt('Les images et les vidéos se créent dans Studio, pas ici.'),
        nt('Un fichier joint ne peut pas dépasser 50 Mo.')],
    },
    atelier: {
      icone: 'hammer', nom: nt('Atelier'), perm: 'atelier.use',
      but: nt('Seydam travaille sur les fichiers d\'un dossier que tu choisis : il lit, crée, modifie, range et lance des commandes.'),
      debut: () => [
        ['folder', tr('1. Choisis un dossier'), distant() ? tr('Depuis cet appareil, tu vois les dossiers de l\'ordinateur de Seydam.') : tr('Commence par une copie ou un petit dossier pour essayer.'), { f: 'dossier' }],
        ['book', tr('2. Demande une visite'), tr('Seydam explique ce que contient le dossier, sans rien changer.'), { p: tr("Explore ce dossier et explique-moi ce qu'il contient et comment il est organisé.") }],
        ['pencil', tr('3. Confie une tâche'), tr('Ranger, corriger du code, rédiger un document Word…'), { p: tr('Propose un rangement plus clair de ce dossier (sous-dossiers, noms de fichiers), puis applique-le après mon accord.') }],
      ],
      astuces: [nt('Guidé : chaque modification attend ton accord. Libre : Seydam enchaîne et montre sa liste de tâches.'),
        nt('Écris /diff pour voir les changements, /annuler pour revenir en arrière, /aide pour les autres commandes.'),
        nt('Écris @ suivi d\'un nom pour joindre un fichier du dossier.')],
      limites: [nt('Les outils de fichiers restent dans le dossier choisi. Une commande, elle, a les mêmes droits que toi : lis-la avant d\'accepter.'),
        nt('La racine d\'un disque, les dossiers du système et ton dossier personnel entier sont refusés.'),
        nt('Avec un modèle local, Python, JavaScript, TypeScript, HTML, SQL et Shell donnent de bons résultats ; Rust, C++, Swift et Kotlin sont plus fragiles.')],
    },
    studio: {
      icone: 'code', nom: nt('Studio'), perm: 'studio.use',
      but: nt('De l\'idée au logiciel : Seydam pose les questions, écrit le cahier des charges, puis construit avec toi.'),
      debut: () => [
        ['steps', tr('Projet guidé'), tr('Huit étapes, que tu valides une à une. Aucun code avant la validation du plan.')],
        ['sparkles', tr('Projet libre'), tr('Seydam construit tout de suite, et vous ajustez en discutant.')],
        ['pencil', tr('Design'), tr('Dessine des écrans sur une toile, puis transforme-les en code.')],
        ['flask', tr('Laboratoire'), tr('Des expériences de sciences à manipuler sans code, des machines virtuelles, un cahier, et 18 langages pour programmer.')],
        ['globe', tr('Navigateur'), tr('Ton projet s\'ouvre dans Seydam, qui l\'essaie et corrige les erreurs.')],
      ],
      astuces: [nt('Commence petit : une première version avec une seule fonction, puis ajoute le reste.'),
        nt('Décris qui va l\'utiliser et pour quoi faire : c\'est plus utile que la technique.'),
        nt('Si Git est installé, chaque étape validée crée un point de restauration.')],
      limites: [nt('Seydam ne met pas ton projet en ligne et ne le publie pas dans un magasin d\'applications.'),
        nt('Un gros logiciel demande plusieurs séances et des essais de ta part à chaque étape.'),
        nt('Avec un modèle local, Python, JavaScript, TypeScript, HTML, SQL et Shell donnent de bons résultats ; Rust, C++, Swift et Kotlin sont plus fragiles.')],
    },
    sentinelle: {
      icone: 'radar', nom: nt('Sentinelle'), perm: 'sentinelle.use',
      but: nt('Vérifie la sécurité de l\'ordinateur qui fait tourner Seydam, explique ce qui ne va pas et propose des corrections.'),
      debut: () => [
        ['radar', tr('1. Vérifie'), tr('Tu choisis ce qui est lu. Les rapports restent sur l\'ordinateur.')],
        ['shield', tr('2. Corrige'), tr('Commence par les points critiques. Seydam montre la commande exacte et attend ton accord.')],
        ['clock', tr('3. Surveille'), tr('Facultatif : Sentinelle relit la machine régulièrement et signale ce qui est nouveau.')],
      ],
      machine: () => [
        [!distant(), tr('Corrections possibles : tu es devant l\'ordinateur de Seydam.'), tr('Corrections impossibles d\'ici : elles se font devant l\'ordinateur de Seydam.')],
        [st().systeme === 'win32', tr('Fermer un port : possible avec le pare-feu de Windows.'), tr('Fermer un port : seulement sous Windows pour l\'instant.')],
      ],
      limites: [nt('Sentinelle complète ton antivirus, elle ne le remplace pas.'),
        nt('La surveillance s\'arrête quand Seydam est fermé.'),
        nt('« Protégé » veut dire que les points vérifiés vont bien, pas qu\'aucune attaque n\'est possible.')],
    },
    veille: {
      icone: 'telescope', nom: nt('Veille'), permis: () => ['reglages.admin', 'modeles.admin', 'modeles.choose', 'savoirs.read'].some(peut),
      but: nt('Ce qui sort dans le monde de l\'IA, et ce qui peut améliorer ton Seydam. Tu regardes, tu essaies, tu décides.'),
      debut: () => [
        peut('modeles.choose') && ['box', tr('Comparer deux modèles'), tr('Pose les mêmes questions aux deux, puis garde celui qui répond le mieux.'), { v: 1 }],
        peut('savoirs.read') && actif('progres') && ['sparkles', tr('Tirer une méthode d\'un article'), tr('Seydam en fait une compétence à essayer, que tu lis avant de l\'appliquer.'), { v: 1 }],
        peut('reglages.admin') && ['shield', tr('Vérifier la sécurité de Seydam'), tr('Les failles connues de ses composants, à la demande ou chaque jour.'), { v: 1 }],
        peut('reglages.admin') && ['download', tr('Mettre Seydam à jour'), tr('Tu choisis le moment, et tu peux revenir à la version précédente.'), { v: 1 }],
      ].filter(Boolean),
      astuces: [nt('La cloche en haut de l\'écran signale les nouveautés sans que tu aies à ouvrir cette page.')],
      limites: [nt('Rien ne s\'installe sans ton accord.'), nt('Cette page a besoin d\'Internet : sans connexion, les derniers résultats restent affichés.'),
        nt('Un article peut se tromper : lis la méthode proposée avant de l\'appliquer.')],
    },
    competences: {
      icone: 'sparkles', nom: nt('Compétences'), permis: () => peut('savoirs.read'),
      but: nt('Une compétence, c\'est un savoir-faire : la façon de faire un travail précis, écrite une fois et réutilisée.'),
      debut: () => [
        ['pencil', tr('1. Écris la consigne'), tr('Dis ce que Seydam doit faire, avec un ou deux exemples de bonnes réponses.'), { s: 'competences' }],
        ['chat', tr('2. Appelle-la'), tr('Dans une discussion, écris @ puis son nom. Seydam peut aussi la choisir seul, si tu l\'autorises.')],
        ['target', tr('3. Vérifie-la'), tr('Ajoute quelques questions d\'essai : Seydam montre si les réponses sont bonnes.'), { s: 'competences' }],
      ],
      astuces: [nt('Une compétence courte et précise marche mieux qu\'une longue liste de règles.'), nt('Un kit regroupe des compétences et des connaissances, pour les partager ou les installer ailleurs.')],
      limites: [nt('Une compétence guide le modèle, elle ne lui apprend pas de faits nouveaux : pour cela, utilise les Connaissances.'),
        nt('N\'installe un kit que si tu fais confiance à la personne qui l\'a créé.')],
    },
    connaissances: {
      icone: 'book', nom: nt('Connaissances'), permis: () => peut('savoirs.read'),
      but: nt('Ce que Seydam peut consulter pour te répondre : une encyclopédie hors ligne et tes propres documents.'),
      debut: () => [
        ['flask', tr('Installer les sciences'), tr('Mathématiques, physique, chimie, biologie… consultables sans Internet.'), { s: 'connaissances' }],
        ['book', tr('Ajouter une encyclopédie'), tr('Choisis un paquet dans le catalogue. Regarde sa taille avant de le télécharger.'), { s: 'connaissances' }],
        ['folder', tr('Créer une collection'), tr('Regroupe des documents sur un sujet, puis relie-les à une compétence.'), { s: 'connaissances' }],
      ],
      machine: () => [
        [(st().knowledgePackages || 0) > 0, tr('Encyclopédie hors ligne : disponible.'), tr('Encyclopédie hors ligne : aucun paquet installé.'), { s: 'connaissances' }],
        [kit('docs') && !!(st().folders?.length || st().docs?.chunks), tr('Tes documents : Seydam les consulte et cite les passages.'), tr('Tes documents : aucun dossier choisi.'), reglage('docs')],
      ],
      limites: [nt('Un paquet date du jour de sa publication : il ne contient pas l\'actualité.'), nt('Seydam cite ce qu\'il a trouvé. Ouvre la source quand la réponse compte.')],
    },
    progres: {
      icone: 'grad', nom: nt('Progrès'), permis: () => peut('savoirs.read') && actif('progres'),
      but: nt('Seydam relit tes corrections et propose de meilleures habitudes. Tu gardes celles qui aident vraiment.'),
      debut: () => [
        ['pencil', tr('1. Corrige une réponse'), tr('Dans une discussion, clique sur le crayon et écris ce que tu attendais.')],
        ['grad', tr('2. Cherche un progrès'), tr('Seydam cherche ce que tes corrections ont en commun.'), { s: 'progres' }],
        ['target', tr('3. Essaie, puis décide'), tr('Compare les réponses avant et après. Tu appliques, ou tu refuses.'), { s: 'progres' }],
      ],
      astuces: [nt('Quelques corrections sur le même sujet donnent de meilleurs résultats qu\'une seule.'), nt('Une habitude appliquée peut être retirée à tout moment dans l\'historique.')],
      limites: [nt('Le modèle lui-même ne change pas : Seydam améliore les consignes qu\'il lui donne.'), nt('Seydam ne modifie jamais seul sa sécurité, ses droits ni son code.')],
    },
    reglages: {
      icone: 'settings', nom: nt('Réglages'),
      but: nt('L\'essentiel se règle tout seul selon la machine. Voici ce qui vaut la peine d\'être ajusté.'),
      debut: () => [
        ['box', tr('Modèles'), tr('Le conseiller propose un ensemble adapté à ta machine.'), reglage('models')],
        ['book', tr('Documents'), tr('Choisis les dossiers que Seydam peut consulter pour te répondre.'), reglage('docs')],
        ['mic', tr('Voix'), tr('Installe la dictée et choisis la voix de lecture.'), reglage('voice')],
        ['phone', tr('Compte et téléphone'), tr('Mot de passe, sessions ouvertes et connexion d\'un téléphone par QR code.'), reglage('account')],
      ].filter((x) => x[3]),
      astuces: [nt('Le panneau « Capacités » active ou coupe le web, la mémoire, le code et les autres outils.'), nt('Ctrl + / affiche les raccourcis clavier.')],
      limites: [nt('Un modèle trop gros pour la machine devient lent : suis les conseils affichés.'), nt('Certains réglages sont réservés aux administrateurs.')],
    },
  };
  const ORDRE = Object.keys(GUIDES).filter((g) => g !== 'reglages').concat('reglages');
  const permis = (g) => (GUIDES[g].permis ? GUIDES[g].permis() : !GUIDES[g].perm || peut(GUIDES[g].perm));
  const MODES = ['chat', 'atelier', 'studio', 'sentinelle'];
  // les kits réunissent compétences et connaissances : leur aide est dans le guide des compétences
  const courant = () => (!$('#settings').hidden ? 'reglages' : $('#veilleModal')?.hidden === false ? 'veille' : window.Savoirs?.isOpen() ? (GUIDES[Savoirs.onglet()] ? Savoirs.onglet() : 'competences') : GUIDES[S.mode] ? S.mode : 'chat');

  // ── Panneau ──
  let panneau = null;
  function lien(a, texte) { return a ? ` <button type="button" class="lien" data-g='${esc(JSON.stringify(a))}'>${esc(texte)}</button>` : ''; }
  function corps(id) {
    const g = GUIDES[id];
    const debut = g.debut().map(([ic, t, d, a]) => (a
      ? `<button type="button" class="g-pas" data-g='${esc(JSON.stringify(a))}'><span class="g-ic">${icon(ic)}</span><span><b>${esc(t)}</b><small>${esc(d)}</small></span>${icon('chevron-right')}</button>`
      : `<div class="g-pas"><span class="g-ic">${icon(ic)}</span><span><b>${esc(t)}</b><small>${esc(d)}</small></span></div>`)).join('');
    const machine = g.machine ? `<h3>${tr('Sur cette machine')}</h3><ul class="g-etat">${g.machine().map(([ok, oui, non, a]) => `<li class="${ok ? 'ok' : 'non'}">${icon(ok ? 'check' : 'info')}<span>${esc(ok ? oui : non)}${ok ? '' : lien(a, tr('Régler'))}</span></li>`).join('')}</ul>` : '';
    const puces = (titre, l) => (l ? `<h3>${titre}</h3><ul class="g-puces">${l.map((x) => `<li>${esc(tr(x))}</li>`).join('')}</ul>` : '');
    return `<p class="g-but">${esc(tr(g.but))}</p><h3>${tr('Pour commencer')}</h3><div class="g-debut">${debut}</div>${machine}${puces(tr('Bon à savoir'), g.astuces)}${puces(tr('Limites'), g.limites)}`;
  }
  function ouvrir(id = courant()) {
    cacherInvite(); vu(id);
    if (panneau) fermer();
    const avant = document.activeElement, m = document.createElement('div');
    m.className = 'modal dos-modal g-modal';
    m.innerHTML = `<div class="sheet dos-sheet g-sheet" role="dialog" aria-modal="true" aria-labelledby="gTitre">
      <div class="sheet-head"><h2 id="gTitre">${tr('Guide')}</h2><button type="button" class="icon-btn" data-fermer aria-label="${tr('Fermer')}">${icon('x')}</button></div>
      <div class="g-onglets" role="tablist">${ORDRE.filter(permis).map((g) => `<button type="button" role="tab" data-guide="${g}">${icon(GUIDES[g].icone)}<span>${esc(tr(GUIDES[g].nom))}</span></button>`).join('')}</div>
      <div class="g-corps" tabindex="-1"></div></div>`;
    document.body.append(m);
    const montrer = (g) => {
      m.querySelectorAll('[data-guide]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.guide === g)));
      m.querySelector('.g-corps').innerHTML = corps(g); m.querySelector('.g-corps').scrollTop = 0;
      m.querySelector(`[data-guide="${g}"]`)?.scrollIntoView({ block: 'nearest', inline: 'center' });
      vu(g);
    };
    const clavier = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fermer(); } };
    document.addEventListener('keydown', clavier, true);
    panneau = { fin: () => { document.removeEventListener('keydown', clavier, true); m.remove(); avant?.focus?.(); } };
    let actuel = id;
    m.addEventListener('click', (e) => {
      if (e.target === m || e.target.closest('[data-fermer]')) return fermer();
      const o = e.target.closest('[data-guide]'); if (o) { actuel = o.dataset.guide; return montrer(actuel); }
      const a = e.target.closest('[data-g]'); if (a) { fermer(); agir(JSON.parse(a.dataset.g), actuel); }
    });
    montrer(id);
    m.querySelector(`[data-guide="${id}"]`)?.focus();
  }
  function fermer() { const p = panneau; panneau = null; p?.fin(); }

  function agir(a, espace) {
    if (!a.v) window.Veille?.fermer();
    if (!a.s && window.Savoirs?.isOpen()) Savoirs.close();
    if (a.r) return openSettings(a.r);
    $('#settings').hidden = true;
    if (a.v) return $('#veilleModal').hidden ? Veille.ouvrir() : undefined;
    if (a.k) return setKits(true);
    if (a.s) return window.Savoirs?.open(a.s);
    if (MODES.includes(espace) && S.mode !== espace) setMode(espace);
    if (a.f === 'dossier') { const b = document.querySelector('[data-home="pick"]'); return b ? b.click() : $('#wsBtn').click(); }
    if (a.p) {
      const i = $('#input');
      if (i.value.trim() && !confirm(tr('Remplacer le texte que tu es en train d\'écrire ?'))) return;
      i.value = a.p; autosize(); i.focus(); i.setSelectionRange(i.value.length, i.value.length);
    }
  }

  // ── Première visite : proposition discrète, une seule fois par espace et par compte ──
  const vus = () => st().user?.prefs?.guides || [];
  const ici = new Set();   // vus pendant cette visite, même si l'enregistrement échoue
  async function vu(id) {
    if (ici.has(id) || vus().includes(id)) return;
    ici.add(id);
    try { const r = await api('/api/auth/prefs', { method: 'PUT', json: { guides: [id] } }); if (S.status?.user) S.status.user.prefs = r.prefs; } catch { /* hors ligne : reproposé une autre fois */ }
  }
  let invite = null;
  function cacherInvite() { invite?.remove(); invite = null; }
  function proposer() {
    const id = courant();
    if (invite && (invite.dataset.id !== id || S.conv)) cacherInvite();
    if (invite || !st().user || !MODES.includes(id) || !permis(id) || S.conv || S.streaming || ici.has(id) || vus().includes(id) || document.querySelector('.modal:not([hidden])')) return;
    invite = document.createElement('div');
    invite.className = 'g-invite'; invite.dataset.id = id; invite.setAttribute('role', 'note');
    invite.innerHTML = `<b>${esc(tr('Première visite ici ?'))}</b><p>${esc(tr('Le guide « {nom} » se lit en une minute.', { nom: tr(GUIDES[id].nom) }))}</p>
      <div><button type="button" class="btn primary sm" data-voir>${tr('Voir le guide')}</button><button type="button" class="btn ghost sm" data-non>${tr('Non merci')}</button></div>`;
    invite.onclick = (e) => { if (e.target.closest('[data-voir]')) ouvrir(id); if (e.target.closest('[data-non]')) { vu(id); cacherInvite(); } };
    document.querySelector('.main').append(invite);
  }
  const _setMode = setMode, _refresh = refreshStatus;
  setMode = function (...a) { const r = _setMode(...a); proposer(); return r; };
  refreshStatus = async function () { try { await _refresh(); } finally { proposer(); } };
  window.addEventListener('seydam:lang', () => { cacherInvite(); if (panneau) ouvrir(); else proposer(); });

  // Veille, Compétences, Connaissances et Progrès s'ouvrent dans une fenêtre : le bouton « ? » est dans son en-tête
  for (const id of ['veilleModal', 'svModal']) {
    const x = $(`#${id} .sheet-head > button:last-child`); if (!x) continue;
    const b = document.createElement('button'); b.type = 'button'; b.className = 'icon-btn g-fen'; b.innerHTML = icon('aide'); b.dataset.ouvrirGuide = '';
    const nommer = () => { b.title = tr('Guide de cette page'); b.setAttribute('aria-label', b.title); };
    nommer(); window.addEventListener('seydam:lang', nommer); x.before(b);
  }
  for (const b of document.querySelectorAll('[data-ouvrir-guide]')) b.onclick = () => { if (b.closest('.sidebar')) closeOverlays(); ouvrir(); };
  window.Guides = { ouvrir, GUIDES };
})();
