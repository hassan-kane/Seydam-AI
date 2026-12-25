// Seydam AI — Réglages → Fonctions : activer ou désactiver les grandes fonctions, pour tous (administrateur) ou pour soi (affichage).
(() => {
  const F = [
    ['atelier', 'hammer', nt('Atelier'), nt('Seydam travaille dans un dossier de ton ordinateur.')],
    ['studio', 'code', nt('Studio'), nt("Projets guidés ou libres, de l'idée au résultat.")],
    ['design', 'pencil', nt('Design'), nt('Affiches, logos et maquettes, dans le Studio.')],
    ['terminal', 'terminal', nt('Terminal'), nt('Les terminaux du système dans Seydam.')],
    ['navigateur', 'globe', nt('Navigateur'), nt('Une page web dans Seydam, pour ouvrir et vérifier les projets.')],
    ['android', 'phone', nt('Téléphone Android'), nt('Un téléphone virtuel dans le Studio, pour essayer des applications. En option : 1,2 Go à télécharger.')],
    ['images', 'image', nt('Images'), nt('Créer et retoucher des images, dans le Studio et les conversations.')],
    ['video', 'film', nt('Vidéo'), nt('Monter des vidéos, avec titres, musique et sous-titres.')],
    ['cours', 'grad', nt('Cours'), nt('Apprendre une matière dans une discussion : plan, leçons et exercices corrigés.')],
    ['labo', 'flask', nt('Laboratoire'), nt('Des expériences de sciences sans écrire de code, et un bac à sable pour 18 langages.')],
    ['assistant', 'mic', nt('Assistant vocal'), nt('Une bulle qui écoute, répond et agit dans Seydam (Ctrl+Maj+Espace).')],
    ['progres', 'grad', nt('Progrès'), nt('Seydam apprend de tes corrections, avec ton accord.')],
    ['connecteurs', 'plug', nt('Connecteurs'), nt('Relier ses comptes : Atlassian, GitHub, Notion, Figma…')],
    ['plugins', 'package', nt('Plugins'), nt("Des ajouts de la communauté, validés par l'équipe de Seydam. Dans Kits.")],
    ['editeur', 'code', nt('Mode éditeur'), nt('Pour qui publie Seydam : préparer, tester et proposer une évolution de son code, depuis la Veille. En option.')],
    ['equipe', 'users', nt('Plusieurs agents'), nt('Partager un travail entre 2 à 4 agents, dans l\'Atelier et le Studio.')],
    ['voix', 'mic', nt('Voix'), nt('Dictée, conversation à voix haute et apprentissage des langues.')],
    ['taches', 'clock', nt('Tâches programmées'), nt("Demandes lancées seules, à l'heure choisie.")],
    ['sentinelle', 'radar', nt('Sentinelle'), nt('Diagnostic et surveillance de la machine.')],
  ];
  const admin = () => can('reglages.admin');
  const seul = () => !S.status?.user || !!S.status.user.implicit;
  const pourTous = (id) => (S.status?.fonctions?.[id] ?? !['android', 'editeur'].includes(id)) !== false;
  const existe = ([id]) => id !== 'editeur' || 'editeur' in (S.status?.fonctions || {});     // seulement là où Seydam tourne depuis ses sources
  const masquees = () => S.status?.user?.prefs?.masquees || [];
  /** fonction visible pour cette personne : active dans l'instance, et pas masquée par elle */
  const active = (id) => pourTous(id) && !masquees().includes(id);

  function rendre(B) {
    const a = admin();
    B.innerHTML = `<h3>${tr('Fonctions')}</h3>
      <p class="sub">${a ? tr("Désactive ce dont tu ne te sers pas : l'onglet disparaît et plus rien ne tourne pour cette fonction. Rien n'est effacé, tout revient quand tu la réactives.")
        : tr('Masque ce dont tu ne te sers pas. Ce choix ne concerne que ton compte.')}</p>
      <div class="fn-list">${F.filter(existe).map(([id, ic, nom, desc]) => {
        const bloque = !a && !pourTous(id);
        return `<label class="fn-row${bloque ? ' off' : ''}"><span class="fn-ic">${icon(ic)}</span>
          <span class="fn-txt"><b>${tr(nom)}</b><small>${bloque ? tr('Désactivée par un administrateur') : tr(desc)}</small></span>
          <span class="switch"><input type="checkbox" data-fn="${id}" aria-label="${esc(tr(nom))}" ${(a ? pourTous(id) : active(id)) ? 'checked' : ''} ${bloque ? 'disabled' : ''}><i></i></span></label>`;
      }).join('')}</div>
      ${a && !seul() ? `<p class="fine">${tr("Ces réglages s'appliquent à tous les comptes. Les membres peuvent aussi masquer une fonction pour eux.")}</p>` : ''}`;
    B.querySelector('.fn-list').onchange = async (e) => {
      const id = e.target.dataset.fn, on = e.target.checked; if (!id) return;
      e.target.disabled = true;
      try {
        if (a) {
          S.status.fonctions = (await api('/api/fonctions', { method: 'PUT', json: { [id]: on } })).fonctions;
          if (on && masquees().includes(id)) await masquer(id, false);
        } else await masquer(id, !on);
        await refreshStatus();
      } catch (err) { toast(err.message, { error: true }); }
      rendre(B); B.querySelector(`[data-fn="${id}"]`)?.focus();
    };
  }
  async function masquer(id, oui) {
    const l = oui ? [...new Set([...masquees(), id])] : masquees().filter((x) => x !== id);
    const r = await api('/api/auth/prefs', { method: 'PUT', json: { masquees: l } });
    if (S.status?.user) S.status.user.prefs = r.prefs;
  }
  window.Fonctions = { active, rendre, liste: () => F.filter(existe).map(([, ic, nom, desc]) => [ic, tr(nom), tr(desc)]) };
})();
