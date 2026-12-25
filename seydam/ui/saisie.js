/* Seydam AI — Barre de saisie : un « + » pour les options, un micro pour les trois façons de parler.
   Les menus actionnent les boutons d'origine (.en-menu), qui ne se montrent que lorsqu'ils sont en marche. */
(() => {
  const dispo = (b) => b && !b.hidden && b.style.display !== 'none';
  const LIGNES = {
    plus: () => [
      ['#attachBtn', 'paperclip', tr('Joindre un fichier'), tr('Images, PDF, Word, Excel, données…')],
      ['#deepBtn', 'telescope', tr('Recherche approfondie'), tr('Un rapport avec ses sources')],
      ['#coursBtn', 'grad', tr('Apprendre une matière'), tr('Des leçons, des exercices, un examen')],
      ['#equipeBtn', 'users', tr('Plusieurs agents'), tr('Partager un gros travail')],
      ['#labelBtn', 'lock', tr('Confidentialité : {label}', { label: $('#labelName')?.textContent || '' }), tr('Jusqu\'où peuvent partir tes messages')],
      [() => setKits(true), 'sliders', tr('Capacités : {n}', { n: S.outils || '' }), tr('Web, mémoire, documents, code…')],
    ],
    voix: () => [
      ['#micBtn', 'mic', tr('Dicter'), tr("Écrit pendant que tu parles")],
      ['#talkBtn', 'waves', tr('Discuter à voix haute'), tr('Une vraie conversation, mains libres')],
      ['#asBtn', 'sparkles', tr('Donner un ordre'), tr('« Ouvre le Studio », « rappelle-moi… »')],
    ],
  };
  const M = {};
  for (const k of ['plus', 'voix']) {
    const b = $(`#${k}Btn`), m = $(`#${k}Menu`);
    const lignes = () => LIGNES[k]().filter(([c]) => typeof c === 'function' || dispo($(c)));
    const montrer = (o) => {
      if (m.hidden === !o) return;
      m.hidden = !o; b.setAttribute('aria-expanded', String(o));
      if (!o) return;
      m.innerHTML = lignes().map(([c, ic, t, s]) => {
        const x = typeof c === 'string' ? $(c) : null, option = x?.hasAttribute('aria-pressed');
        return `<button type="button" class="mm-item" role="${option ? 'menuitemcheckbox' : 'menuitem'}" ${option ? `aria-checked="${x.classList.contains('on')}"` : ''} data-cible="${x ? c : ''}" ${x?.disabled ? 'disabled' : ''}>${icon(ic)}<span class="txt"><b>${esc(t)}</b><small>${esc(x?.disabled ? x.title : s)}</small></span></button>`;
      }).join('');
    };
    M[k] = { montrer, m, b };
    b.onclick = (e) => { e.stopPropagation(); const o = m.hidden; for (const x of Object.values(M)) x.montrer(false); toggleModelMenu(false); montrer(o); if (o && e.detail === 0) m.querySelector('button:not(:disabled)')?.focus(); };
    m.addEventListener('click', (e) => {
      const i = e.target.closest('.mm-item'); if (!i) return;
      e.stopPropagation(); montrer(false);
      if (!i.dataset.cible) setKits(true); else $(i.dataset.cible).click();
    });
    m.addEventListener('keydown', (e) => {
      const L = [...m.querySelectorAll('button:not(:disabled)')], i = L.indexOf(document.activeElement);
      const n = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: L.length - 1 }[e.key];
      if (n !== undefined) { e.preventDefault(); L[(n + L.length) % L.length].focus(); }
    });
  }
  const fermer = () => Object.values(M).forEach((x) => x.montrer(false));
  document.addEventListener('click', fermer);
  document.addEventListener('keydown', (e) => { const o = Object.values(M).find((x) => !x.m.hidden); if (e.key === 'Escape' && o) { e.stopPropagation(); fermer(); o.b.focus(); } }, true);
  // sans micro ni assistant (capacité coupée ou fonction retirée), le bouton de la voix disparaît
  const sync = () => { $('#voixPick').hidden = !LIGNES.voix().some(([c]) => dispo($(c))); };
  const nommer = () => { for (const [k, t] of [['plus', tr('Ajouter')], ['voix', tr('Voix')]]) { M[k].b.title = t; M[k].b.setAttribute('aria-label', t); } };
  for (const c of ['#micBtn', '#talkBtn', '#asBtn']) { const x = $(c); if (x) new MutationObserver(sync).observe(x, { attributes: true, attributeFilter: ['hidden', 'style'] }); }
  window.addEventListener('seydam:lang', nommer);
  nommer(); sync();
  window.Saisie = { fermer };
})();
