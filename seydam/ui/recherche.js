/* Recherche web : ce que la personne voit des recherches (avis, preuves, chiffres contrôlés) et l'onglet de réglages.
   Utilise les fonctions globales de app.js : $, $$, api, toast, icon, esc, tr, nt, refreshStatus. */
const Recherche = (() => {
  // phrases composées par le serveur, traduites ici
  nt("Ton moteur SearXNG n'a rien trouvé."); nt("Ton moteur SearXNG ne répond pas : vérifie qu'il est démarré."); nt("{nom} n'a rien trouvé."); nt('{nom} refuse ta clé.');
  nt('Le crédit de ta clé {nom} est épuisé.'); nt('{nom} demande de ralentir, ou le quota de ta clé est atteint.');
  nt("Le moteur de recherche public (DuckDuckGo) refuse pour l'instant les demandes automatiques : Seydam a consulté les flux d'actualité et Wikipédia.");
  nt("Le moteur de recherche public (DuckDuckGo) est injoignable : Seydam a consulté les flux d'actualité et Wikipédia.");
  nt('Wikipédia demande de ralentir : réessaie dans une minute.'); nt('Wikipédia est injoignable.'); nt('Recherche vide.'); nt('Aucun résultat.');
  nt("{nom} n'a pas cette information."); nt('{nom} ne répond pas.'); nt('Plusieurs pays portent ce nom : {noms}'); nt('Recherche déjà faite il y a {n} min, relue de mémoire.');
  nt('Pages trouvées mais illisibles : {n} sur {total}. Seul le résumé du moteur est utilisé pour elles.');
  nt("Cette adresse n'est pas une page publique d'Internet : Seydam ne l'ouvre pas ici."); nt('Cette page ne se laisse pas lire (accès refusé, page vide ou site injoignable).'); nt('Ce site demande une vérification anti-robot : Seydam ne la passe pas. Ouvre la page toi-même.');
  const SUJETS = { meteo: nt("Temps qu'il fait et prévisions"), logiciel: nt("Versions et fin de support d'un logiciel"), paquet: nt('Bibliothèques Python et JavaScript'), faille: nt('Failles de sécurité connues'), change: nt('Taux de change'),
    pays: nt('Population et économie des pays'), entreprise: nt('Entreprises françaises'), science: nt('Articles scientifiques'), livre: nt('Livres et auteurs'), code: nt('Questions de programmation'), modele: nt("Modèles d'IA publiés"), feries: nt('Jours fériés') };
  const dire = (n) => tr(n.t, n.v || {});

  /** Dans le détail d'une étape : la page vue par le navigateur intégré et tout ce qu'il faut savoir de la recherche. */
  const etapeHTML = (t) => `${t.vue && /^data:image\/jpeg;base64,[\w+/=]+$/.test(t.vue) ? `<figure class="rw-vue"><img src="${t.vue}" alt="${tr('Page lue dans le navigateur intégré')}"><figcaption>${tr('Page lue dans le navigateur intégré')}</figcaption></figure>` : ''}${
    (t.notes || []).map((n) => `<p class="rw-note">${esc(dire(n))}</p>`).join('')}`;

  /** Sous la réponse : les recherches gênées, puis le contrôle des chiffres. */
  function messageHTML(m, live) {
    const avis = [...new Set((m.tools || []).flatMap((t) => t.notes || []).filter((n) => n.avis).map(dire))];
    const v = !live && !m.feedback?.correction && m.verif;
    const bon = v && v.retrouves ? `<p class="rw-bon">${icon('check')}<span>${tr('Chiffres retrouvés dans les sources : {n}', { n: v.retrouves })}${v.recoupes ? ` · ${tr('confirmés par un autre site : {n}', { n: v.recoupes })}` : ''}</span></p>` : '';
    const mal = v && v.introuvables.length ? `<div class="rw-mal"><b>${tr('À vérifier : ces chiffres ne sont pas dans la source citée')}</b><ul>${v.introuvables.map((x) => `<li>${esc(x.phrase)} <small>${esc(x.chiffres.join(', '))} · [${x.sources.join('] [')}]</small></li>`).join('')}</ul></div>` : '';
    return avis.length || bon || mal ? `<div class="rw-bilan">${avis.map((a) => `<p class="rw-avis">${icon('globe')}<span>${esc(a)}</span></p>`).join('')}${avis.some((a) => a.includes('DuckDuckGo')) && !live && (window.can?.('reglages.admin') ?? true) ? `<p><button type="button" class="btn" data-rw-regler>${tr('Rendre la recherche plus fiable')}</button></p>` : ''}${mal}${bon}</div>` : '';
  }
  const jour = (d) => { const x = /^\d{4}-\d{2}-\d{2}/.test(d || '') ? new Date(d.slice(0, 10) + 'T12:00') : null; return x && !isNaN(x) ? x.toLocaleDateString(I18N.lang, { day: 'numeric', month: 'short', year: 'numeric' }) : d || ''; };
  const sourceHTML = (s) => s.preuve ? `<q class="src-q">${esc(s.preuve)}</q>` : '';

  // ── Réglages → Recherche web ──
  async function rendre(B) {
    const r = await api('/api/recherche/reglages');
    const choix = (id, nom, texte) => `<label class="rw-choix"><input type="radio" name="rwMoteur" value="${id}" ${r.moteur === id ? 'checked' : ''}><span><b>${nom}</b><small>${texte}</small></span></label>`;
    const champCle = (id, nom, lien) => { const la = r.cles.includes(id), dit = tr('Clé {nom}', { nom });
      return `<div class="field rw-sous" data-pour="${id}"><input data-cle="${id}" type="password" autocomplete="off" data-voix="non" aria-label="${dit}" placeholder="${la ? tr('Clé enregistrée. Colle-en une autre pour la remplacer.') : dit}">${
        la ? `<button type="button" class="btn" data-rw="retirer" data-id="${id}">${tr('Retirer la clé')}</button>` : `<a class="btn" href="${lien}" target="_blank" rel="noopener noreferrer">${tr('Obtenir une clé')}</a>`}</div>`; };
    B.innerHTML = `<h3>${tr('Recherche web')}</h3>
      <p class="sub">${tr("Seydam demande d'abord la donnée à qui la publie, puis à un moteur de recherche. Seuls les mots cherchés sont envoyés, jamais tes conversations ni tes documents. Les pages sont lues ici.")}</p>
      <h4>${tr('Moteur de recherche')}</h4>
      ${choix('public', tr('Moteur public, sans clé'), r.repos ? tr("DuckDuckGo refuse les demandes automatiques en ce moment. Seydam le laisse tranquille quelques minutes et consulte les flux d'actualité et Wikipédia.") : tr("DuckDuckGo, les flux d'actualité de grands médias et Wikipédia. DuckDuckGo refuse souvent les demandes automatiques : Seydam te le dit quand cela arrive."))}
      ${choix('tavily', 'Tavily', tr("Le plus sûr pour chercher sur tout le web : un service fait pour les programmes. Clé gratuite pour 1 000 recherches par mois, sans carte bancaire, d'après leur site. Leurs conditions les autorisent à garder les mots cherchés et à s'en servir."))}
      ${champCle('tavily', 'Tavily', 'https://app.tavily.com')}
      ${choix('brave', 'Brave Search', tr('Service en ligne, avec ta propre clé. Son usage peut être payant selon ton abonnement chez eux.'))}
      ${champCle('brave', 'Brave Search', 'https://api-dashboard.search.brave.com')}
      ${choix('searxng', 'SearXNG', tr('Ton propre moteur, sur cette machine ou dans ton entreprise.'))}
      <div class="field rw-sous" data-pour="searxng"><input id="rwSearx" aria-label="${tr('Adresse de SearXNG')}" placeholder="http://localhost:8888" value="${esc(r.searxng)}"></div>
      <div class="field"><button type="button" class="btn primary" data-rw="garder">${tr('Enregistrer')}</button></div>
      <h4>${tr('Essayer')}</h4>
      <form class="field" id="rwEssai"><input id="rwQ" aria-label="${tr('Ce que tu veux chercher')}" placeholder="${tr('Ce que tu veux chercher')}"><button class="btn">${tr('Chercher')}</button></form>
      <div id="rwRes" aria-live="polite"></div>
      <h4>${tr('Pages qui ne se lisent pas simplement')}</h4>
      <label class="rw-choix"><input type="checkbox" id="rwNav" ${r.navigateur ? 'checked' : ''} ${r.navigateurPossible ? '' : 'disabled'}><span><b>${tr('Les ouvrir dans le navigateur intégré')}</b><small>${r.navigateurPossible ? tr("En dernier recours, sans tes comptes ni tes mots de passe, sans cliquer ni écrire. Une image de la page s'affiche dans l'étape.") : tr("Le navigateur intégré n'est pas disponible sur cette machine.")}</small></span></label>
      <h4>${tr('Sources directes')}</h4>
      <p class="sub">${tr('Interrogées sans passer par un moteur : la réponse est plus rapide et vient de qui publie la donnée.')}</p>
      <ul class="rw-liste">${r.directes.map((s) => `<li><b>${esc(s.nom)}</b><small>${esc(SUJETS[s.id] ? tr(SUJETS[s.id]) : s.sujet)}</small></li>`).join('')}
        ${r.ajoutees.map((s, i) => `<li><b>${esc(s.nom)}</b><small>${esc(s.sujet || s.adresse)}</small><button type="button" class="icon-btn" data-rw="oter" data-i="${i}" title="${tr('Retirer')}" aria-label="${tr('Retirer')}">${icon('trash')}</button></li>`).join('')}</ul>
      <details class="rw-ajout"><summary>${tr('Ajouter une source')}</summary>
        <p class="sub">${tr("Par exemple le wiki de ton entreprise ou un site de référence de ton métier. Dans l'adresse, mets {q} là où vont les mots cherchés.", { q: '{q}' })}</p>
        <form id="rwAjout"><input id="rwNom" maxlength="40" required placeholder="${tr('Nom')}" aria-label="${tr('Nom')}"><input id="rwSujet" maxlength="120" placeholder="${tr("Ce qu'on y trouve")}" aria-label="${tr("Ce qu'on y trouve")}">
        <input id="rwAdr" required placeholder="https://exemple.org/recherche?q={q}" aria-label="${tr('Adresse')}"><button class="btn">${tr('Ajouter')}</button></form></details>
      <h4>${tr('Mémoire des lectures')}</h4>
      <p class="sub">${tr("Une page déjà lue est gardée une heure pour ne pas la redemander, et effacée du disque au bout de 60 jours. Les mots que tu cherches n'y sont pas écrits.")}</p>
      <div class="field"><button type="button" class="btn" data-rw="vider">${tr('Vider la mémoire')}</button></div>`;
    const sous = () => $$('.rw-sous', B).forEach((x) => { x.hidden = x.dataset.pour !== $('[name=rwMoteur]:checked', B)?.value; });
    sous();
    const mettre = async (json, dit) => { try { await api('/api/recherche/reglages', { method: 'PUT', json }); if (dit) toast(dit); refreshStatus(); return true; } catch (e) { toast(e.message, { error: true }); return false; } };
    B.onchange = (e) => { if (e.target.name === 'rwMoteur') sous(); if (e.target.id === 'rwNav') mettre({ navigateur: e.target.checked }, tr('Enregistré')); };
    B.onclick = async (e) => {
      const b = e.target.closest('[data-rw]'); if (!b) return;
      const a = b.dataset.rw;
      if (a === 'garder') { const m = $('[name=rwMoteur]:checked', B).value, c = $(`[data-cle="${m}"]`, B)?.value.trim();
        if (await mettre({ moteur: m, ...(m === 'searxng' ? { searxng: $('#rwSearx').value } : {}), ...(c ? { cle: c } : {}) }, tr('Enregistré'))) rendre(B); }
      if (a === 'retirer' && await mettre({ cle: '', pour: b.dataset.id }, tr('Clé retirée'))) rendre(B);
      if (a === 'oter' && await mettre({ ajoutees: r.ajoutees.filter((_, i) => i !== +b.dataset.i) }, tr('Source retirée'))) rendre(B);
      if (a === 'vider') { try { await api('/api/recherche/memoire', { method: 'DELETE' }); toast(tr('Mémoire vidée')); } catch (x) { toast(x.message, { error: true }); } }
    };
    $('#rwAjout').onsubmit = async (e) => { e.preventDefault(); if (await mettre({ ajoutees: [...r.ajoutees, { nom: $('#rwNom').value, sujet: $('#rwSujet').value, adresse: $('#rwAdr').value.trim() }] }, tr('Source ajoutée'))) rendre(B); };
    $('#rwEssai').onsubmit = async (e) => {
      e.preventDefault(); const q = $('#rwQ').value.trim(), z = $('#rwRes'); if (!q) return;
      z.innerHTML = `<p class="sub"><span class="spin"></span> ${tr('Recherche en cours…')}</p>`;
      try { const x = await api('/api/recherche/essai', { method: 'POST', json: { q } });
        z.innerHTML = x.notes.map((n) => `<p class="rw-note">${esc(dire(n))}</p>`).join('') + x.resultats.map((s) => `<div class="rw-res"><b>${esc(s.title)}</b><small>${esc([s.engine, jour(s.date)].filter(Boolean).join(' · '))}</small><p>${esc(s.extrait)}</p></div>`).join('');
      } catch (x) { z.innerHTML = `<p class="rw-note">${esc(x.message)}</p>`; }
    };
  }
  document.addEventListener('click', (e) => { if (e.target.closest('[data-rw-regler]')) openSettings('web'); });
  return { etapeHTML, messageHTML, sourceHTML, jour, rendre };
})();
window.Recherche = Recherche;
