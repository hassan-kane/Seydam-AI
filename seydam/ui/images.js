// Seydam AI — Studio → Images : créer une image à partir d'une description, ou retoucher une image existante, sur cette machine.
(() => {
  const I = { etat: null, liste: null, sources: [], travail: null, format: '', n: 1, preciser: true, ouverte: null };
  const FORMATS = [['', nt('Auto')], ['carre', nt('Carré')], ['paysage', nt('Paysage')], ['portrait', nt('Portrait')], ['large', nt('Large')], ['haut', nt('Haut')]];
  const ETAPES = { attente: nt('En attente'), waiting: nt('En attente'), demarrage: nt('Démarrage du moteur'), loading: nt('Chargement du modèle'), preparing: nt('Préparation'),
    conditioning: nt('Lecture de la description'), sampling: nt('Création'), vae_encode: nt("Lecture de l'image"), vae_decode: nt('Finition'), encoding: nt('Finition') };
  const boite = () => $('#stImages');
  const url = (id, v = 'image.png') => `/api/images/${id}/${v}`;
  const go = (o) => I18N.number(Math.round(o / 1e8) / 10);
  const trouver = (id) => (I.liste || []).find((m) => m.id === id);

  function html() { return `<div class="im" id="stImages"><p class="muted fine"><span class="spin"></span> ${tr('Chargement…')}</p></div>`; }
  async function monter() {
    try { [I.etat, { images: I.liste }] = await Promise.all([api('/api/images/etat'), api('/api/images')]); }
    catch (e) { if (boite()) boite().innerHTML = `<p class="muted">${esc(e.message)}</p>`; return; }
    if (!I.travail && I.etat.travaux[0]) { I.travail = I.etat.travaux[0]; suivre(); }
    if (I.etat.installation?.status === 'running') attendreInstallation();
    dessiner();
  }

  // ── installation ──
  function installationHTML() {
    const e = I.etat;
    if (e.impossible) return `<section class="st-card im-install">${icon('image')}<h3>${tr("Créer des images")}</h3><p>${esc(I18N.err(e.impossibleCode, null, e.impossible))}</p></section>`;
    return `<section class="st-card im-install">${icon('image')}<h3>${tr('Créer et retoucher des images sur cet ordinateur')}</h3>
      <p>${tr('Décris une image et Seydam la crée. Donne-lui une photo et dis ce qui doit changer. Les images restent sur cette machine.')}</p>
      ${e.lente ? `<p class="im-avis">${icon('clock')} ${tr('Cet ordinateur n\'a pas de carte graphique adaptée : compte plusieurs minutes par image.')}</p>` : ''}
      ${e.installation?.status === 'running' ? `<div class="im-prog" id="imInst" role="status"></div>`
        : e.peutInstaller ? `<button type="button" class="btn primary big" data-im="installer">${icon('download')} ${tr('Télécharger ({n} Go)', { n: go(e.octets) })}</button><small class="muted">${esc(e.modele)} · Apache 2.0</small>`
          : `<p class="muted">${tr('Demande à un administrateur de l\'installer.')}</p>`}</section>`;
  }
  async function attendreInstallation() {
    clearTimeout(I.minuteur);
    let j; try { j = (await api('/api/images/etat')).installation; } catch { j = I.etat.installation; }
    if (j?.status !== 'running') {
      if (j?.error) toast(I18N.err(j.errorCode, null, j.error), { error: true });
      if (boite()) monter(); return;
    }
    const z = $('#imInst'), pc = j.total ? Math.round(j.done / j.total * 100) : 0;
    if (z) z.innerHTML = `<progress max="100" value="${pc}"></progress><small>${tr('Téléchargement')} · ${pc} %</small>`;
    if (boite()) I.minuteur = setTimeout(attendreInstallation, 1200);
  }

  // ── choix des modèles : celui qui dessine, et celui qui aide à écrire (partagé avec le montage) ──
  const lu = (k) => { try { return localStorage.getItem(k) || ''; } catch { return ''; } };
  const garder = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  function redacteur(etat) {
    const l = etat?.redacteurs || [], v = lu('seydam.redacteur');
    const m = l.find((x) => x.id === v) || l.find((x) => x.conseille) || l.find((x) => x.nom === etat?.redacteur?.nom) || l.find((x) => x.charge) || l[0];
    return m || null;
  }
  function redacteurHTML(etat) {
    const l = etat?.redacteurs || [], m = redacteur(etat); if (!m) return '';
    return `<label class="im-choix"><span>${tr('Modèle qui aide')}</span><select data-redacteur>${l.map((x) => `<option value="${esc(x.id)}" ${x.id === m.id ? 'selected' : ''}>${esc(x.nom)}${x.conseille ? ` · ${tr('conseillé')}` : ''}${x.distant ? ` · ${tr('distant')}` : x.charge ? '' : ` · ${tr('à charger')}`}</option>`).join('')}</select></label>`;
  }
  const choisi = () => (I.etat.modeles || []).find((m) => m.installe && (!I.sources.length || m.retouche) && m.id === lu('seydam.dessinateur'));   // rien : Seydam prend le mieux adapté à la demande
  const dessinateur = () => { const l = I.etat.modeles || []; const p = l.filter((m) => m.installe && (!I.sources.length || m.retouche)); return p.find((m) => m.id === lu('seydam.dessinateur')) || p[0] || l[0]; };
  function dessinateurHTML() {
    const l = I.etat.modeles || [], m = dessinateur(), ret = I.sources.length > 0; if (l.length < 2) return '';
    const autres = l.filter((x) => !x.installe), enCours = I.etat.installation?.status === 'running';
    return `<div class="im-choix"><label for="imModele">${tr("Modèle d'images")}</label><select id="imModele">${l.filter((x) => x.installe).length > 1 ? `<option value="" ${choisi() ? '' : 'selected'}>${tr('Conseillé, selon ta demande')}</option>` : ''}${l.filter((x) => x.installe).map((x) => `<option value="${x.id}" ${x.id === (choisi() || (l.filter((y) => y.installe).length > 1 ? {} : m)).id ? 'selected' : ''} ${ret && !x.retouche ? 'disabled' : ''}>${esc(x.nom)}${ret && !x.retouche ? ` · ${tr('sans retouche')}` : ''}</option>`).join('')}</select></div>
      ${enCours ? '<div class="im-prog" id="imInst" role="status"></div>' : I.etat.peutInstaller ? autres.map((x) => `<button type="button" class="btn ghost im-ajout" data-im="installer" data-m="${x.id}">${icon('download')} ${tr('Ajouter {name} ({n} Go)', { name: esc(x.nom), n: go(x.octets) })}</button>`).join('') : ''}`;
  }

  // ── formulaire et galerie ──
  function formulaireHTML() {
    const r = redacteur(I.etat), ret = I.sources.length > 0;
    return `<section class="st-card im-form"><div class="st-card-h">${icon('sparkles')}<div><h3>${ret ? tr('Retoucher') : tr('Nouvelle image')}</h3></div></div>
      ${ret ? `<div class="im-sources">${I.sources.map((id) => `<span><img src="${url(id, 'vignette.jpg')}" alt="${esc(trouver(id)?.demande || '')}"><button type="button" class="icon-btn" data-im="oter" data-id="${id}" title="${esc(tr('Retirer'))}">${icon('x')}</button></span>`).join('')}</div>` : ''}
      <label class="fld"><span>${ret ? tr('Que faut-il changer ?') : tr('Décris ton image')}</span><textarea id="imTexte" rows="4" maxlength="4000" placeholder="${esc(ret ? tr('ex. Mets la scène en hiver et garde le reste') : tr('ex. Une boulangerie au petit matin, vitrine chaude, photo réaliste'))}"></textarea></label>
      <div class="fld"><span>${tr('Format')}</span><div class="im-formats" role="radiogroup" aria-label="${esc(tr('Format'))}">${FORMATS.filter(([k]) => k || ret).map(([k, l]) => `<button type="button" role="radio" aria-checked="${actuel() === k}" data-im="format" data-v="${k}"><i class="f-${k || 'auto'}"></i>${tr(l)}</button>`).join('')}</div></div>
      <div class="im-options"><label><span>${tr('Nombre')}</span><select id="imN">${[1, 2, 3, 4].map((n) => `<option ${I.n === n ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
        ${r ? `<label class="im-coche"><input type="checkbox" id="imPreciser" ${I.preciser ? 'checked' : ''}> <span>${tr('Préciser ma description')}<small>${r.distant ? tr('Ta description est envoyée à {name}, un modèle distant.', { name: esc(r.nom) }) : tr('avec {name}, sur cette machine', { name: esc(r.nom) })}</small></span></label>` : ''}</div>
      <div class="im-modeles">${dessinateurHTML()}${r && I.preciser ? redacteurHTML(I.etat) : ''}</div>
      <div class="im-actions"><button type="button" class="btn primary big" data-im="creer" ${I.travail ? 'disabled' : ''}>${icon('sparkles')} ${ret ? tr('Retoucher') : tr("Créer l'image")}</button>
        <label class="btn">${icon('upload')} ${tr('Partir de ma photo')}<input type="file" id="imFichier" accept="image/*" hidden></label></div>
      <div id="imSuivi" role="status">${suiviHTML()}</div></section>`;
  }
  const actuel = () => I.format || (I.sources.length ? '' : 'carre');
  function suiviHTML() {
    const t = I.travail; if (!t) return '';
    const pc = t.total && t.etape === 'sampling' ? ` ${t.fait}/${t.total}` : '';
    return `<div class="im-prog"><span class="spin"></span><span>${tr(ETAPES[t.etape] || 'Création')}${pc}${t.n > 1 ? ` · ${tr('image {i} sur {n}', { i: Math.min(t.images.length + 1, t.n), n: t.n })}` : ''}</span><button type="button" class="btn ghost" data-im="arreter">${tr('Arrêter')}</button></div>`;
  }
  function galerieHTML() {
    if (!I.liste.length) return `<p class="muted im-vide">${tr('Tes images apparaîtront ici.')}</p>`;
    return `<div class="im-grille">${I.liste.map((m) => `<button type="button" data-im="voir" data-id="${m.id}" title="${esc(m.demande || '')}"><img src="${url(m.id, 'vignette.jpg')}" alt="${esc(m.demande || tr('Image'))}" loading="lazy" width="${m.w}" height="${m.h}"></button>`).join('')}</div>`;
  }
  function dessiner() {
    const b = boite(); if (!b || !I.etat) return;
    const texte = $('#imTexte')?.value || '', foc = document.activeElement?.id === 'imTexte';
    b.innerHTML = I.etat.installee ? `<div class="im-cols">${formulaireHTML()}<section class="im-galerie" aria-label="${esc(tr('Mes images'))}">${galerieHTML()}</section></div>` : installationHTML() + (I.liste.length ? `<section class="im-galerie">${galerieHTML()}</section>` : '');
    if ($('#imTexte')) { $('#imTexte').value = texte; if (foc) $('#imTexte').focus(); }
  }

  // ── créer ──
  async function creer() {
    const texte = $('#imTexte').value.trim();
    if (!texte) { $('#imTexte').focus(); return; }
    I.travail = { etape: 'attente', fait: 0, total: 0, n: I.n, images: [] }; dessiner();
    try {
      I.travail = await api('/api/images/creer', { json: { prompt: texte, format: actuel() || null, n: I.n, sources: I.sources, preciser: I.preciser, modele: choisi()?.id, redacteur: redacteur(I.etat)?.id } });
      suivre();
    } catch (e) { I.travail = null; dessiner(); toast(e.message, { error: true }); }
  }
  async function suivre() {
    clearTimeout(I.suivi);
    const avant = I.travail.images.length;
    let t; try { t = await api(`/api/images/travaux/${I.travail.id}`); } catch { t = { ...I.travail, etat: 'erreur' }; }
    I.travail = t;
    for (const m of t.images.slice(avant)) if (!trouver(m.id)) (I.liste ||= []).unshift(m);
    if (t.etat === 'encours') {
      if (t.images.length !== avant) dessiner(); else if ($('#imSuivi')) $('#imSuivi').innerHTML = suiviHTML();
      I.suivi = setTimeout(suivre, 500); return;
    }
    I.travail = null; dessiner();
    if (t.etat === 'erreur') toast(I18N.err(t.erreurCode, null, t.erreur) || tr('Création interrompue.'), { error: true });
    else if (t.etat === 'fini' && !boite()) toast(tr('Ton image est prête (Studio → Image et vidéo).'));
  }
  async function importer(f) {
    const fd = new FormData(); fd.append('file', f);
    try { const m = await api('/api/images/importer', { method: 'POST', body: fd }); I.liste.unshift(m); I.sources = [...I.sources, m.id].slice(-3); I.format = ''; dessiner(); $('#imTexte')?.focus(); }
    catch (e) { toast(e.message, { error: true }); }
  }

  // ── une image en grand ──
  function voir(id) {
    const m = trouver(id); if (!m) return;
    let d = $('#imVue'); if (!d) { d = document.createElement('dialog'); d.id = 'imVue'; d.className = 'im-vue'; document.body.append(d); d.addEventListener('click', clic); d.addEventListener('keydown', fleches); }
    I.ouverte = id;
    const nom = (m.demande || 'image').slice(0, 40).replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '') || 'image';
    d.setAttribute('aria-label', tr('Image'));
    d.innerHTML = `<div class="im-toile"><img src="${url(id)}" alt="${esc(m.demande || '')}"></div>
      <aside><button type="button" class="icon-btn im-x" data-im="fermer" title="${esc(tr('Fermer'))}">${icon('x')}</button>
        <p class="im-demande">${esc(m.demande || '')}</p><small class="muted">${m.w} × ${m.h}${m.modele ? ` · ${esc(m.modele)}` : ''}</small>
        ${m.prompt && m.prompt !== m.demande ? `<details><summary>${tr('Description envoyée au modèle')}</summary><p>${esc(m.prompt)}</p></details>` : ''}
        <div class="im-vue-act">${I.etat.installee ? `<button type="button" class="btn primary" data-im="retoucher">${icon('pencil')} ${tr('Retoucher')}</button>` : ''}
          ${m.modele && I.etat.installee ? `<button type="button" class="btn" data-im="variante">${icon('refresh')} ${tr('Une autre version')}</button>` : ''}
          ${window.Video && (window.Fonctions?.active('video') ?? true) ? `<button type="button" class="btn" data-im="monter">${icon('film')} ${tr('Ajouter à une vidéo')}</button><button type="button" class="btn" data-im="animer">${icon('play')} ${tr('Animer')}</button>` : ''}
          <a class="btn" href="${url(id)}" download="${esc(nom)}.png">${icon('download')} ${tr('Télécharger')}</a>
          <button type="button" class="btn ghost danger" data-im="supprimer">${icon('trash')} ${tr('Supprimer')}</button></div></aside>`;
    if (!d.open) d.showModal();
  }
  function fleches(e) {
    const sens = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (!sens || e.target.closest('details')) return;
    const m = I.liste[I.liste.findIndex((x) => x.id === I.ouverte) + (document.dir === 'rtl' ? -sens : sens)]; if (m) voir(m.id);
  }
  async function clic(e) {
    if (e.target.id === 'imVue') { e.target.close(); return; }
    const b = e.target.closest('[data-im]'); if (!b) return;
    const a = b.dataset.im, id = b.dataset.id || I.ouverte;
    if (a === 'installer') { b.disabled = true; try { I.etat.installation = await api(`/api/images/installer?modele=${b.dataset.m || 'flux2-klein-4b'}`, { method: 'POST' }); dessiner(); attendreInstallation(); } catch (x) { b.disabled = false; toast(x.message, { error: true }); } }
    else if (a === 'format') { I.format = b.dataset.v; dessiner(); boite().querySelector(`[data-im=format][data-v="${b.dataset.v}"]`)?.focus(); }
    else if (a === 'creer') creer();
    else if (a === 'arreter') { b.disabled = true; if (I.travail?.id) api(`/api/images/travaux/${I.travail.id}/arreter`, { method: 'POST' }).catch(() => {}); }
    else if (a === 'oter') { I.sources = I.sources.filter((x) => x !== id); dessiner(); }
    else if (a === 'voir') voir(id);
    else if (a === 'fermer') $('#imVue').close();
    else if (a === 'monter') { $('#imVue').close(); Video.depuisImage(id); }
    else if (a === 'animer') { $('#imVue').close(); Video.animer(id); }
    else if (a === 'retoucher') { $('#imVue').close(); I.sources = [id]; I.format = ''; dessiner(); $('#imTexte').value = ''; $('#imTexte').focus(); $('.im-form')?.scrollIntoView({ block: 'nearest' }); }
    else if (a === 'variante') { const m = trouver(id); $('#imVue').close(); I.sources = (m.sources || []).filter(trouver); I.format = m.format || ''; dessiner(); $('#imTexte').value = m.demande || ''; if (!I.travail) creer(); }
    else if (a === 'supprimer') {
      if (!confirm(tr('Supprimer cette image ? Elle ne pourra pas être récupérée.'))) return;
      try { await api(`/api/images/${id}`, { method: 'DELETE' }); I.liste = I.liste.filter((m) => m.id !== id); I.sources = I.sources.filter((x) => x !== id); $('#imVue').close(); dessiner(); } catch (x) { toast(x.message, { error: true }); }
    }
  }
  document.addEventListener('click', (e) => { if (e.target.closest('#stImages')) clic(e); });
  document.addEventListener('change', (e) => {
    if (e.target.id === 'imN') I.n = +e.target.value;
    else if (e.target.id === 'imModele') garder('seydam.dessinateur', e.target.value);
    else if (e.target.matches('[data-redacteur]')) { garder('seydam.redacteur', e.target.value); if (boite() && I.etat) dessiner(); window.Video?.redessiner?.(); }
    else if (e.target.id === 'imPreciser') { I.preciser = e.target.checked; dessiner(); }
    else if (e.target.id === 'imFichier' && e.target.files[0]) importer(e.target.files[0]);
  });
  document.addEventListener('keydown', (e) => { if (e.target.id === 'imTexte' && e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !I.travail) { e.preventDefault(); creer(); } });
  let voulue = '';   // demandée par l'assistant vocal : créée dès que la page est prête
  function preparer(texte) { voulue = texte; if ($('#imTexte')) partir(); }
  function partir() { const t = voulue; if (!t || !$('#imTexte')) return; voulue = ''; I.sources = []; dessiner(); $('#imTexte').value = t; if (!I.travail) creer(); }
  window.Images = { redacteur, redacteurHTML, html, monter: () => monter().then(partir), preparer };
})();
