/* Seydam AI — comparer deux modèles (page Veille) : mêmes questions, réponses anonymes, la personne choisit puis découvre lequel a répondu. */
(() => {
  let D = null, F = null, votes = {}, attente = 0;
  const DEFAUT = [nt('Explique simplement comment marche un vaccin.'), nt("Écris un message court et poli pour reporter un rendez-vous d'une semaine."), nt('Un train roule à 80 km/h pendant 45 minutes. Quelle distance parcourt-il ? Explique le calcul.')];
  const boite = () => $('#veComp');
  const inverse = (i) => parseInt(D.dernier.id.slice(i, i + 1), 16) % 2 === 1;      // ordre tiré au sort, le même à chaque affichage
  const secondes = (n) => tr('{n} s', { n: I18N.number(n, { maximumFractionDigits: 0 }) });

  function formulaire() {
    if (!F) {
      const ici = D.actuel && D.modeles.some((m) => m.id === D.actuel) ? D.actuel : D.modeles[0].id;
      const neuf = [Hub?.dernier?.(), ...D.modeles.filter((m) => !m.distant).map((m) => m.id).reverse(), ...D.modeles.map((m) => m.id)].find((id) => id && id !== ici && D.modeles.some((m) => m.id === id));
      F = { a: ici, b: neuf, q: [...D.exemples, ...DEFAUT.map((q) => tr(q))].slice(0, 3) };
    }
    const choix = (k, nom) => `<label class="cp-m"><span>${nom}</span><select data-cp="${k}">${D.modeles.map((m) => `<option value="${esc(m.id)}" ${m.id === F[k] ? 'selected' : ''}>${esc(m.nom)}${m.distant ? ` · ${esc(m.service || tr('distant'))}` : ''}</option>`).join('')}</select></label>`;
    const loin = [...new Set(D.modeles.filter((m) => m.distant && (m.id === F.a || m.id === F.b)).map((m) => m.service || m.nom))];
    return `<div class="cp-choix fld">${choix('a', F.a === D.actuel ? tr('Modèle actuel') : tr('Modèle'))}${choix('b', tr('Comparé à'))}</div>
      <div class="cp-qs fld">${F.q.map((q, i) => `<div><textarea rows="2" maxlength="600" data-cq="${i}" aria-label="${tr('Question {n}', { n: i + 1 })}">${esc(q)}</textarea>${F.q.length > 1 ? `<button type="button" class="icon-btn" data-ve="cp-moins" data-i="${i}" aria-label="${tr('Retirer cette question')}">${icon('x')}</button>` : ''}</div>`).join('')}</div>
      ${loin.length ? `<p class="pg-note">${tr('Tes questions seront envoyées à {name}, un service distant.', { name: esc(loin.join(', ')) })}</p>` : ''}
      <div class="pg-barre"><button type="button" class="btn primary" data-ve="comparer" ${D.occupe ? 'disabled' : ''}>${tr('Comparer')}</button>
        ${F.q.length < 4 ? `<button type="button" class="btn" data-ve="cp-plus">${tr('Ajouter une question')}</button>` : ''}
        <small>${tr('Compte quelques minutes. Pendant ce temps, Seydam met les autres réponses en attente, puis il remet ton modèle en place.')}</small></div>`;
  }
  function resultat() {
    const r = D.dernier, n = r.lignes.length, faits = Object.keys(votes).length, fini = faits === n;
    const qui = (i, k) => (inverse(i) ? { 1: 'b', 2: 'a' } : { 1: 'a', 2: 'b' })[k];
    const pts = { a: 0, b: 0 }, temps = { a: 0, b: 0 };
    r.lignes.forEach((l, i) => { if (votes[i]) pts[qui(i, votes[i])] += 1; temps.a += l.a.s; temps.b += l.b.s; });
    const gagne = pts.a === pts.b ? null : pts.a > pts.b ? 'a' : 'b';
    return `<p class="sub">${tr('Choisis la meilleure réponse à chaque question. Les noms des modèles apparaissent à la fin.')}</p>
      ${r.lignes.map((l, i) => `<div class="cp-q"><b>${esc(l.question)}</b><div class="cp-deux">${[1, 2].map((k) => { const c = qui(i, k); return `<div class="cp-r${votes[i] === k ? ' on' : ''}"><small>${fini ? `${esc(r[c].name)} · ${secondes(l[c].s)}` : tr('Réponse {n}', { n: k })}</small><div class="cp-t md">${md(l[c].texte)}</div>
        <button type="button" class="btn" data-ve="cp-vote" data-i="${i}" data-k="${k}" aria-pressed="${votes[i] === k}">${tr('Je préfère celle-ci')}</button></div>`; }).join('')}</div>
        <button type="button" class="btn ghost" data-ve="cp-vote" data-i="${i}" data-k="0" aria-pressed="${votes[i] === 0}">${tr('Aussi bonnes')}</button></div>`).join('')}
      ${fini ? `<div class="cp-fin" role="status"><b>${gagne ? tr('Tu préfères {name}', { name: esc(r[gagne].name) }) : tr('Égalité')}</b>
        <span>${['a', 'b'].map((c) => tr('{name} : préféré {n} fois, {s} en tout', { name: esc(r[c].name), n: pts[c], s: secondes(temps[c]) })).join(' · ')}</span>
        <div class="pg-barre">${['a', 'b'].filter((c) => D.modeles.some((m) => m.id === r[c].id)).map((c) => (r[c].id === D.actuel ? `<span class="sv-tag">${tr('{name} : ton modèle actuel', { name: esc(r[c].name) })}</span>` : `<button type="button" class="btn${gagne === c ? ' primary' : ''}" data-ve="cp-garder" data-id="${esc(r[c].id)}">${tr('Utiliser {name}', { name: esc(r[c].name) })}</button>`)).join('')}</div></div>` : ''}
      <button type="button" class="btn" data-ve="cp-effacer">${tr('Nouvelle comparaison')}</button>`;
  }
  function dessiner() {
    const B = boite(); if (!B) return;
    clearTimeout(attente);
    if (!D || D.modeles.length < 2) { B.innerHTML = D ? `<h3>${tr('Comparer deux modèles')}</h3><p class="sub">${tr('Installe un deuxième modèle : tu pourras le comparer au tien avant de choisir.')}</p>` : ''; return; }
    const c = D.enCours, marche = c && !c.erreur;
    B.innerHTML = `<h3>${tr('Comparer deux modèles')}</h3>${!D.dernier || marche ? `<p class="sub">${tr("Pose les mêmes questions aux deux, puis choisis sans savoir qui a répondu. Rien ne change tant que tu n'as pas choisi.")}</p>` : ''}
      ${c?.erreur ? `<p class="pg-note bad" role="alert">${esc(I18N.err(c.code, null, c.erreur))}</p>` : ''}
      ${marche ? `<div class="pg-essai" role="status"><span class="spin"></span> ${c.etape && !c.arret ? tr('{name} répond : {a} sur {n}', { name: esc(c.etape), a: Math.min(c.fait + 1, c.total), n: c.total }) : tr('Je remets ton modèle en place…')}<div class="progress"><i style="width:${100 * c.fait / c.total}%"></i></div></div>
        ${c.arret ? '' : `<button type="button" class="btn" data-ve="cp-effacer">${tr('Arrêter')}</button>`}` : D.dernier && !c ? resultat() : formulaire()}`;
    if (marche || D.occupe) attente = setTimeout(charger, 1500);
  }
  async function charger() {
    if (!boite()) return;
    try { D = await api('/api/comparer'); } catch { D = null; }
    dessiner();
  }
  async function clic(b) {
    const g = b.dataset.ve, i = +b.dataset.i;
    if (g === 'cp-plus') { F.q.push(''); dessiner(); return void $(`[data-cq="${F.q.length - 1}"]`).focus(); }
    if (g === 'cp-moins') { F.q.splice(i, 1); return dessiner(); }
    if (g === 'cp-vote') {
      votes[i] = +b.dataset.k; dessiner();
      return void $(`[data-ve="cp-vote"][data-i="${i}"][data-k="${votes[i]}"]`)?.focus({ preventScroll: true });
    }
    b.disabled = true;
    try {
      if (g === 'comparer') { votes = {}; await api('/api/comparer', { json: { a: F.a, b: F.b, questions: F.q } }); }
      if (g === 'cp-effacer') { votes = {}; await api('/api/comparer', { method: 'DELETE' }); }
      if (g === 'cp-garder') {
        const r = await api('/api/model', { json: { id: b.dataset.id } });
        if (!r.ok) throw new Error(r.error);
        toast(tr('Ton modèle a changé. Tu peux revenir en arrière depuis le menu des modèles.')); F = null; refreshStatus();
      }
    } catch (e) { toast(e.message, { error: true }); }
    charger();
  }
  function saisie(e) {
    const t = e.target;
    if (t.dataset.cq) F.q[+t.dataset.cq] = t.value;
    if (t.dataset.cp && e.type === 'change') { F[t.dataset.cp] = t.value; dessiner(); $(`[data-cp="${t.dataset.cp}"]`)?.focus(); }
  }
  window.Comparer = { charger, dessiner, clic, saisie, neuf: () => { F = null; charger(); } };
})();
