/* Seydam AI — Réglages : six groupes, une liste de pages par groupe, et une recherche.
   Le contenu de chaque page reste dessiné par renderTab (app.js et les modules) ; ici : où elle est rangée, qui la voit, comment la trouver.
   Une page s'ouvre toujours par son nom : openSettings('voice'). « g:modeles » désigne la liste d'un groupe. */
(() => {
  // page : [icône, nom, description, intitulés que l'on trouve dedans (déjà traduits ailleurs), action à la place d'une page]
  const PAGES = {
    general: ['globe', nt('Langue et thème'), nt("Langue de l'interface, clair ou sombre"), [nt('Langue'), nt('Thème')]],
    fonctions: ['sliders', nt('Fonctions'), nt('Garder seulement ce qui te sert'), []],
    raccourcis: ['hammer', nt('Raccourcis clavier'), nt('Toutes les combinaisons de touches'), [], () => Shortcuts.open()],
    system: ['cpu', nt('Système'), nt('Matériel, moteur et API locale'), [nt('Moteur'), nt('API compatible OpenAI')]],
    maj: ['download', nt('Mises à jour'), nt('Nouvelle version de Seydam, et retour à la précédente'), [], () => Veille.ouvrir()],
    about: ['info', nt('À propos'), nt('Version et licences'), []],
    account: ['lock', nt('Compte'), nt("Mot de passe, clés d'accès, sessions, téléphone par QR code"), [nt('Mot de passe'), nt("Clés d'accès"), nt("Application d'authentification"), nt('Codes de secours'), nt('Sessions ouvertes'), nt('Connecter un téléphone'), nt("Clés d'API")]],
    models: ['box', nt('Modèles'), nt('Installer, choisir et retirer un modèle'), [nt('Catalogue'), nt('Conseiller')]],
    providers: ['server', nt('Fournisseurs de modèles'), nt("Serveur de l'entreprise et API externes"), [nt("Serveur de l'entreprise"), nt('API externe')]],
    gen: ['sliders', nt('Génération'), nt('Style, longueur et consignes des réponses'), [nt('Instructions personnelles'), nt('Longueur max (tokens)'), nt('Température :'), nt('Raisonnement visible (modèles « thinking »)')]],
    machine: ['sparkles', nt('Ta machine'), nt('Ce que tu peux faire avec, et à quelle vitesse'), []],
    voice: ['mic', nt('Voix'), nt('Dictée, lecture, conversation et langues'), [nt('Dictée'), nt('Lecture'), nt('Mode conversation'), nt('Voix neuronales'), nt('Apprendre une langue'), nt('Dictée en bambara')]],
    capacites: ['steps', nt('Capacités'), nt('Couper ou activer le web, la mémoire, le code…'), [], () => setKits(true)],
    docs: ['book', nt('Documents'), nt('Dossiers et fichiers que Seydam consulte'), [nt('Dossiers suivis'), nt('Bibliothèque'), nt('Recherche par le sens')]],
    memory: ['database', nt('Ce que Seydam sait'), nt('Tes souvenirs, et ce que Seydam sait faire'), [nt('Retenir aussi mon entourage'), nt('Tout oublier')]],
    web: ['search', nt('Web'), nt('Moteur de recherche et sources'), [nt('Moteur de recherche'), nt('Sources directes'), nt('Mémoire des lectures')]],
    tools: ['plug', nt('Outils connectés'), nt('Tes comptes reliés, serveurs MCP et API'), [nt('Mes comptes'), nt('Serveur MCP'), nt('API OpenAPI')]],
    charte: ['palette', nt('Charte graphique'), nt('Couleurs, polices et logo de tes documents'), [nt('Couleurs'), nt('Polices'), nt('Logo')]],
    learn: ['grad', nt('Apprentissage'), nt('Tes avis sur les réponses, à exporter'), []],
    machines: ['monitor', nt('Machines reliées'), nt('Partager la puissance de plusieurs ordinateurs'), [nt('Prêter cette machine'), nt('Utiliser une autre machine')]],
    dehors: ['phone', nt('Accès hors de chez moi'), nt('Seydam sur ton téléphone, par le VPN de ta Freebox'), []],
    org: ['users', nt('Organisation'), nt('Personnes, équipes, rôles et connexion'), [nt('Utilisateurs'), nt('Équipes'), nt('Rôles'), nt('Invitations'), nt('Connexion unique'), nt('Connexion SAML'), nt('Annuaire (LDAP)'), nt("Journal d'audit"), nt('Sécurité et réseau')]],
    gouv: ['shield', nt('Gouvernance'), nt('Ce qui peut sortir, et combien de temps on garde'), [nt('Règles de sortie'), nt('Données reconnues'), nt('Étiquette par défaut')]],
    pilot: ['chart', nt('Pilotage'), nt('Usage, coûts et énergie'), [nt('Énergie du moteur local')]],
  };
  const GROUPES = [
    ['general', 'settings', nt('Général'), ['general', 'fonctions', 'raccourcis', 'system', 'maj', 'about']],
    ['compte', 'lock', nt('Mon compte'), ['account']],
    ['modeles', 'box', nt('Modèles'), ['models', 'providers', 'gen', 'machine']],
    ['voix', 'mic', nt('Voix et langues'), ['voice']],
    ['outils', 'plug', nt('Données et outils'), ['capacites', 'docs', 'memory', 'web', 'tools', 'charte', 'learn']],
    ['appareils', 'users', nt('Appareils et organisation'), ['machines', 'dehors', 'org', 'gouv', 'pilot']],
  ];
  // permissions : une seule suffit ; une page absente d'ici est ouverte à tous
  const DROITS = { providers: ['fournisseurs.admin'], tools: ['outils.use', 'outils.admin'], learn: ['reglages.admin'], web: ['reglages.admin'], system: ['reglages.admin'], maj: ['reglages.admin'],
    charte: ['reglages.admin'], docs: ['savoirs.read'], models: ['modeles.choose', 'modeles.admin'], org: ['iam.admin', 'audit.read'], gouv: ['gouvernance.admin', 'audit.read'], pilot: ['pilotage.read', 'pilotage.admin'] };
  const peut = (p) => (window.can ? window.can(p) : true);
  const visible = (id) => !!PAGES[id] && (id !== 'voice' || !window.Fonctions || Fonctions.active('voix')) && (!DROITS[id] || DROITS[id].some(peut));
  const pagesDe = (g) => g[3].filter(visible);
  const groupeDe = (t) => GROUPES.find((g) => (t.startsWith('g:') ? g[0] === t.slice(2) : g[3].includes(t))) || GROUPES[0];

  const nav = $('#tabs'), champ = $('#regChercher'), liste = $('#regListe'), corps = $('#tabBody'), fil = $('#regFil');
  let trouves = [], tour = 0, droits = '';

  /** page demandée → ce qui s'ouvre vraiment : la seule page d'un groupe directement, une page interdite jamais */
  function resoudre(t) {
    if (PAGES[t]?.[4] || (!t.startsWith('g:') && !visible(t))) t = 'g:' + groupeDe(t)[0];
    if (t.startsWith('g:')) {
      let g = groupeDe(t); if (!pagesDe(g).length) g = GROUPES[0];
      const p = pagesDe(g); return p.length === 1 ? p[0] : 'g:' + g[0];
    }
    return t;
  }
  const ligne = (ic, t, d, attr) => `<button type="button" class="reg-ligne" ${attr}>${icon(ic)}<span><b>${t}</b><small>${d}</small></span>${icon('chevron')}</button>`;

  /** colonne des groupes, fil de retour et liste : redessinés à chaque changement de page, de langue ou de droits */
  function dessiner() {
    const g = groupeDe(currentTab), q = champ.value.trim(), enListe = !!q || currentTab.startsWith('g:');
    nav.innerHTML = GROUPES.filter((x) => pagesDe(x).length).map((x) => `<button type="button" data-groupe="${x[0]}" class="${!q && x === g ? 'on' : ''}" ${!q && x === g ? 'aria-current="true"' : ''}><span>${icon(x[1])}</span><span>${tr(x[2])}</span></button>`).join('');
    champ.placeholder = tr('Chercher un réglage'); champ.setAttribute('aria-label', tr('Chercher un réglage'));
    fil.hidden = enListe || pagesDe(g).length < 2;
    fil.innerHTML = fil.hidden ? '' : `<button type="button" data-groupe="${g[0]}" aria-label="${tr('Retour à {name}', { name: tr(g[2]) })}">${icon('chevron')}<span>${tr(g[2])}</span></button>`;
    corps.hidden = enListe; liste.hidden = !enListe;
    if (q) resultats(q);
    else if (enListe) liste.innerHTML = `<h3>${tr(g[2])}</h3>${pagesDe(g).map((p) => ligne(PAGES[p][0], tr(PAGES[p][1]), tr(PAGES[p][2]), `data-page="${p}"`)).join('')}`;
    nav.querySelector('.on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  // ── recherche : dans la langue de l'interface, sans tenir compte des accents ni des majuscules ──
  const plat = (s) => String(s).normalize('NFD').replace(/\p{M}/gu, '').replace(/[’']/g, ' ').toLowerCase();
  function chercher(q) {
    const mots = plat(q).split(/\s+/).filter(Boolean), out = [];
    for (const g of GROUPES) {
      for (const p of pagesDe(g)) {
        const [ic, nom, desc, dedans] = PAGES[p], ou = pagesDe(g).length > 1 ? `${tr(g[2])} › ${tr(nom)}` : tr(nom);
        const E = [{ p, ic, t: tr(nom), d: tr(desc), plus: tr(g[2]) }, ...dedans.map((x) => tr(x).replace(/\s*[:：]$/, '')).map((t) => ({ p, ic, t, d: ou, vers: t }))];
        if (p === 'fonctions' && window.Fonctions) E.push(...Fonctions.liste().map(([fi, nf, df]) => ({ p, ic: fi, t: nf, d: `${ou} · ${df}`, vers: nf })));
        for (const e of E) {
          const t = plat(e.t), tout = t + ' ' + plat(e.d) + ' ' + plat(e.plus || '');
          if (!mots.every((m) => tout.includes(m))) continue;
          out.push({ ...e, note: (t.trim() === mots.join(' ') ? 8 : 0) + (t.startsWith(mots[0]) ? 4 : 0) + (mots.every((m) => t.includes(m)) ? 2 : 0) + (e.vers ? 0 : 1) });
        }
      }
    }
    return out.sort((a, b) => b.note - a.note).slice(0, 12);
  }
  function resultats(q) {
    trouves = chercher(q);
    liste.innerHTML = `<h3 role="status">${trouves.length ? tr('Résultats : {n}', { n: trouves.length }) : tr('Aucun réglage trouvé')}</h3>${trouves.map((e, i) => ligne(e.ic, esc(e.t), esc(e.d), `data-res="${i}"`)).join('')
      || `<p class="sub">${tr('Essaie un mot plus court, ou parcours les groupes.')}</p>`}`;
  }

  /** montre l'intitulé cherché dans la page ouverte (certaines pages se dessinent après une réponse du serveur) */
  async function viser(texte) {
    const n = ++tour, egal = plat(texte).trim();
    for (let i = 0; i < 25 && n === tour; i++) {
      const el = [...corps.querySelectorAll('h3, h4, h5, summary, b, label, button[data-sec], .kv > span')].find((x) => x.offsetParent && plat(x.textContent).trim().startsWith(egal));
      if (el) {
        if (el.dataset.sec) return el.click();
        const pli = el.closest('details'); if (pli) pli.open = true;
        el.scrollIntoView({ block: 'center' }); el.classList.add('reg-vise'); setTimeout(() => el.classList.remove('reg-vise'), 2200);
        return;
      }
      await new Promise((r) => setTimeout(r, 80));
    }
  }
  function ouvrirPage(p, vers) {
    if (PAGES[p][4]) { $('#settings').hidden = true; champ.value = ''; return PAGES[p][4](); }
    selectTab(p);
    if (vers) viser(vers);
    (fil.querySelector('button') || nav.querySelector('.on'))?.focus({ preventScroll: true });
  }

  nav.onclick = fil.onclick = (e) => {
    const b = e.target.closest('[data-groupe]'); if (!b) return;
    const avant = b.parentElement === fil ? currentTab : null;
    selectTab('g:' + b.dataset.groupe);
    if (avant) liste.querySelector(`[data-page="${avant}"]`)?.focus();
    else nav.querySelector('.on')?.focus({ preventScroll: true });
  };
  liste.onclick = (e) => {
    const b = e.target.closest('.reg-ligne'); if (!b) return;
    if (b.dataset.page) return ouvrirPage(b.dataset.page);
    const r = trouves[+b.dataset.res]; ouvrirPage(r.p, r.vers);
  };
  champ.oninput = dessiner;
  champ.onkeydown = (e) => {
    if (e.key === 'Escape' && champ.value) { e.stopPropagation(); champ.value = ''; dessiner(); }
    if (e.key === 'Enter' && champ.value.trim()) { e.preventDefault(); liste.querySelector('.reg-ligne')?.click(); }
    if (e.key === 'ArrowDown') { e.preventDefault(); liste.querySelector('.reg-ligne')?.focus(); }
  };
  liste.onkeydown = (e) => {
    const L = [...liste.querySelectorAll('.reg-ligne')], i = L.indexOf(document.activeElement), n = { ArrowDown: i + 1, ArrowUp: i - 1 }[e.key];
    if (n === undefined || i < 0) return;
    e.preventDefault(); if (n < 0) champ.focus(); else L[Math.min(n, L.length - 1)].focus();
  };
  window.addEventListener('seydam:lang', dessiner);

  window.Reglages = {
    visible, resoudre, dessiner,
    /** appelé quand les droits ou les fonctions changent : quitte une page devenue interdite */
    sync() {
      const d = GROUPES.map((g) => pagesDe(g).join()).join('|'); if (d === droits) return;   // appelé à chaque état du serveur : ne redessine que si quelque chose a changé
      droits = d; if (resoudre(currentTab) !== currentTab) selectTab(currentTab); else dessiner();
    },
    vider() { champ.value = ''; tour++; },
  };
  currentTab = resoudre(currentTab); dessiner();
})();
