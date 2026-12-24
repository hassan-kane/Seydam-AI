// Seydam AI — Studio → Image et vidéo → Vidéo : monter des vidéos et des photos, avec titres, musique et sous-titres, sur cette machine.
// Le montage est une description (video.py, valider) : l'aperçu la joue dans le navigateur, l'export la confie à ffmpeg.
(() => {
  const V = { etat: null, liste: [], p: null, sel: null, t: 0, joue: false, passe: [], futur: [], onglet: 'plan', travaux: {}, envois: 0, reponse: '', occupe: false };
  const FONDU = 0.5, OUVERT = 'seydam-video';
  const boite = () => $('#stVideo');
  const M = () => V.p.montage;
  const lire = (mid) => `/api/video/${V.p.id}/medias/${mid}/lire`;
  const duree = (pl) => (pl.fin - pl.debut) / pl.vitesse;
  const r3 = (x) => Math.round(x * 1000) / 1000;
  const heure = (s) => { s = Math.max(0, s); const m = Math.floor(s / 60); return `${m}:${String(Math.floor(s % 60)).padStart(2, '0')}.${Math.floor(s * 10 % 10)}`; };
  const erreur = (e) => toast(e.message || String(e), { error: true });
  function departs(plans) { let t = 0; const d = plans.map((pl, i) => { if (i && pl.transition !== 'aucune') t -= FONDU; const x = t; t += duree(pl); return x; }); return [d, t]; }
  const plan = () => V.p && M().plans.find((x) => x.id === V.sel) || null;
  /** Plan affiché à l'instant t : [indice, départ]. */
  function a(t) { const [d] = departs(M().plans); let i = d.length - 1; while (i > 0 && d[i] > t + 1e-4) i--; return [i, d[i] || 0]; }
  function paroles() {   // même calcul que video.py (paroles_montees)
    const [ds] = departs(M().plans), out = [];
    M().plans.forEach((pl, i) => { if (pl.volume > 0) (V.p.medias[pl.media]?.paroles || []).forEach((s, k) => {
      const d = Math.max(s.d, pl.debut), f = Math.min(s.f, pl.fin);
      if (f - d > 0.15 && f - d >= 0.35 * (s.f - s.d) && s.t.trim()) out.push({ d: ds[i] + (d - pl.debut) / pl.vitesse, f: ds[i] + (f - pl.debut) / pl.vitesse, t: s.t, media: pl.media, k });
    }); });
    return out;
  }

  // ── chargement ──
  function html() { return `<div class="vd" id="stVideo"><p class="muted fine"><span class="spin"></span> ${tr('Chargement…')}</p></div>`; }
  async function monter() {
    try {
      V.etat = await api('/api/video/etat');
      const ouvert = V.p?.id || localStorage.getItem(OUVERT);
      if (ouvert) { try { recevoir(await api(`/api/video/${ouvert}`)); } catch { V.p = null; localStorage.removeItem(OUVERT); } }
      if (!V.p) V.liste = (await api('/api/video')).montages;
    } catch (e) { if (boite()) boite().innerHTML = `<p class="muted">${esc(e.message)}</p>`; return; }
    dessiner();
    if (V.etat.installation?.status === 'running') attendre();
  }
  function recevoir(p) {
    const change = V.p?.id !== p.id;
    V.p = p;
    if (change) { V.passe = []; V.futur = []; V.t = 0; V.sel = p.montage.plans[0]?.id || null; V.reponse = ''; localStorage.setItem(OUVERT, p.id); }
    if (!plan()) V.sel = p.montage.plans[0]?.id || null;
    V.t = Math.min(V.t, p.montage.duree);
    for (const t of p.travaux) if (!V.travaux[t.id]) { V.travaux[t.id] = t; suivre(t.id); }
  }
  async function attendre() {
    clearTimeout(V.minuteur);
    let j; try { j = (await api('/api/video/etat')).installation; } catch { j = V.etat.installation; }
    if (j?.status !== 'running') { if (j?.error) toast(I18N.err(j.errorCode, null, j.error), { error: true }); if (boite()) monter(); return; }
    const z = $('#vdInst'), pc = j.total ? Math.round(j.done / j.total * 100) : 0;
    if (z) z.innerHTML = `<progress max="100" value="${pc}"></progress><small>${tr('Téléchargement')} · ${pc} %</small>`;
    if (boite()) V.minuteur = setTimeout(attendre, 1000);
  }

  // ── travaux de fond ──
  const QUOI = { creation: nt('Création de la vidéo'), import: nt('Préparation du fichier'), paroles: nt('Écoute des paroles'), export: nt('Fabrication de la vidéo') };
  async function suivre(tid) {
    let t; try { t = await api(`/api/video/travaux/${tid}`); } catch { t = { ...V.travaux[tid], etat: 'erreur' }; }
    V.travaux[tid] = t;
    if (t.etat === 'encours') { suiviDessine(); setTimeout(suivre, 600, tid); return; }
    delete V.travaux[tid];
    if (V.p?.id === t.projet) {
      try { const p = await api(`/api/video/${t.projet}`); if (t.quoi !== 'export') memoire(); recevoir(p); } catch { /* supprimé entre-temps */ }
      if (boite()) dessiner();
    }
    if (t.etat === 'erreur') toast(I18N.err(t.erreurCode, null, t.erreur) || tr('Travail interrompu.'), { error: true });
    else if (t.etat === 'fini' && (t.quoi === 'export' || t.quoi === 'creation')) toast(tr('Ta vidéo est prête.'));
  }
  function suiviHTML() {
    return Object.values(V.travaux).filter((t) => t.projet === V.p?.id).map((t) => `<div class="im-prog"><span class="spin"></span><span>${t.etape === 'attente' ? tr('En attente') : tr(QUOI[t.quoi])}${t.fait ? ` · ${Math.round(t.fait)} %` : ''}</span><button type="button" class="btn ghost" data-vd="arreter" data-id="${t.id}">${tr('Arrêter')}</button></div>`).join('')
      + (V.envois ? `<div class="im-prog"><span class="spin"></span><span>${tr('Envoi des fichiers…')}</span></div>` : '');
  }
  function suiviDessine() { const z = $('#vdSuivi'); if (z) z.innerHTML = suiviHTML(); }

  // ── modifications, avec annulation ──
  const copie = (m) => JSON.parse(JSON.stringify(m));
  function memoire() { V.passe.push(copie(M())); if (V.passe.length > 80) V.passe.shift(); V.futur = []; }
  let attente = null, version = 0;
  function changer(fn, { garder = true, leger = false } = {}) {
    if (garder) memoire();
    fn(M());
    M().plans.forEach((pl, i) => { if (!i) pl.transition = 'aucune'; });
    M().duree = r3(departs(M().plans)[1]);
    V.t = Math.min(V.t, M().duree);
    if (leger) { frise(); image(); } else dessiner();
    enregistrer();
  }
  function enregistrer() {
    const v = ++version, id = V.p.id;
    clearTimeout(attente);
    attente = setTimeout(async () => {
      attente = null;
      try { const p = await api(`/api/video/${id}`, { method: 'PUT', json: { montage: M() } }); if (v === version && V.p?.id === id && JSON.stringify(p.montage) !== JSON.stringify(M())) { recevoir(p); if (boite() && !boite().contains(document.activeElement?.closest?.('input,textarea'))) dessiner(); } }
      catch (e) { erreur(e); }
    }, 350);
  }
  async function fixer() { if (attente) { clearTimeout(attente); attente = null; version++; recevoir(await api(`/api/video/${V.p.id}`, { method: 'PUT', json: { montage: M() } })); } }
  function voyager(de, vers) { if (!de.length) return; vers.push(copie(M())); V.p.montage = de.pop(); if (!plan()) V.sel = M().plans[0]?.id || null; V.t = Math.min(V.t, M().duree); dessiner(); enregistrer(); }

  function couper() {
    const [i, d] = a(V.t), pl = M().plans[i]; if (!pl) return;
    const c = pl.debut + (V.t - d) * pl.vitesse;
    if (c - pl.debut < 0.1 || pl.fin - c < 0.1) { toast(tr("Place le repère à l'intérieur d'un clip pour le couper.")); return; }
    const id = Math.random().toString(36).slice(2, 10), photo = V.p.medias[pl.media].type === 'image';
    changer((m) => { m.plans.splice(i + 1, 0, { ...pl, id, debut: photo ? 0 : r3(c), fin: photo ? r3(pl.fin - c) : pl.fin, transition: 'aucune' }); pl.fin = r3(c); V.sel = id; });
  }
  function deplacer(id, vers) { changer((m) => { const i = m.plans.findIndex((x) => x.id === id), [pl] = m.plans.splice(i, 1); m.plans.splice(Math.max(0, Math.min(m.plans.length, vers)), 0, pl); }); }

  // ── dessin ──
  function dessiner() {
    const b = boite(); if (!b || !V.etat) return;
    if (!V.etat.installe) b.innerHTML = installationHTML();
    else if (!V.p) b.innerHTML = listeHTML();
    else {
      const ouverte = document.activeElement?.id, demande = $('#vdDemande')?.value || '';
      if (!$('#vdScene')) { b.innerHTML = editeurHTML(); scene = {}; }
      $('#vdHaut').innerHTML = hautHTML(); $('#vdOutils').innerHTML = outilsHTML(); $('#vdPanneau').innerHTML = panneauHTML(); $('#vdDemander').innerHTML = demanderHTML();
      $('#vdDemande').value = demande;
      if (ouverte && document.getElementById(ouverte) !== document.activeElement) document.getElementById(ouverte)?.focus({ preventScroll: true });
      suiviDessine(); frise(); image();
    }
  }
  function installationHTML() {
    const e = V.etat;
    return `<section class="st-card im-install">${icon('film')}<h3>${tr('Monter des vidéos sur cet ordinateur')}</h3>
      <p>${tr('Coupe, assemble, ajoute des titres, de la musique et des sous-titres. Tes vidéos restent sur cette machine.')}</p>
      ${e.installation?.status === 'running' ? `<div class="im-prog" id="vdInst" role="status"></div>` : !e.octets ? `<p>${tr('Installe ffmpeg sur cet ordinateur, puis rouvre cette page.')}</p><code>brew install ffmpeg</code>`
        : e.peutInstaller ? `<button type="button" class="btn primary big" data-vd="installer">${icon('download')} ${tr('Télécharger ({n} Mo)', { n: Math.round(e.octets / 1e6) })}</button><small class="muted">ffmpeg · LGPL</small>` : `<p class="muted">${tr("Demande à un administrateur de l'installer.")}</p>`}</section>`;
  }
  function listeHTML() {
    return `<div class="vd-liste"><button type="button" class="vd-neuf" data-vd="neuf">${icon('plus')}<b>${tr('Nouveau montage')}</b></button>
      <button type="button" class="vd-neuf" data-vd="creer">${icon('sparkles')}<b>${tr('Créer une vidéo')}</b><small>${tr("à partir d'une description ou d'une image")}</small></button>
      ${V.liste.map((p) => `<div class="vd-carte"><button type="button" data-vd="ouvrir" data-id="${p.id}"><span class="vd-vig">${p.vignette ? `<img src="/api/video/${p.id}/medias/${p.vignette}/bande.jpg" alt="" loading="lazy">` : icon('film')}</span><b>${esc(p.nom)}</b><small>${heure(p.duree)} · ${tr('Clips : {n}', { n: p.plans })}</small></button>
        <button type="button" class="icon-btn" data-vd="effacer" data-id="${p.id}" title="${esc(tr('Supprimer'))}">${icon('trash')}</button></div>`).join('')}</div>`;
  }
  function editeurHTML() {
    return `<div class="vd-ed"><header id="vdHaut" class="vd-haut"></header>
      <div class="vd-corps"><div class="vd-gauche"><div class="vd-cadre"><div class="vd-scene" id="vdScene"></div></div><div class="vd-outils" id="vdOutils" role="toolbar" aria-label="${esc(tr('Montage'))}"></div></div>
        <aside class="vd-panneau" id="vdPanneau"></aside></div>
      <div class="vd-frise" id="vdFrise" dir="ltr" tabindex="0" role="slider" aria-label="${esc(tr('Position dans la vidéo'))}"></div>
      <div id="vdSuivi" role="status"></div><div id="vdDemander"></div></div>`;
  }
  function hautHTML() {
    const e = V.p.export, F = [['paysage', nt('Paysage')], ['portrait', nt('Portrait')], ['carre', nt('Carré')]];
    return `<button type="button" class="icon-btn" data-vd="fermer" title="${esc(tr('Tous les montages'))}">${icon('chevron')}</button><input id="vdNom" class="vd-nom" value="${esc(V.p.nom)}" maxlength="80" aria-label="${esc(tr('Nom du montage'))}">
      <select id="vdFormat" aria-label="${esc(tr('Format'))}">${F.map(([k, l]) => `<option value="${k}" ${M().format === k ? 'selected' : ''}>${tr(l)}</option>`).join('')}</select>
      <span class="vd-esp"></span>
      <button type="button" class="btn" data-vd="creer" title="${esc(tr('Créer une vidéo'))}">${icon('sparkles')} <span>${tr('Créer')}</span></button>
      <label class="btn">${icon('plus')} <span>${tr('Ajouter')}</span><input type="file" id="vdFichiers" accept="video/*,image/*,audio/*,.mkv,.avi" multiple hidden></label>
      ${e ? `<a class="btn" href="/api/video/${V.p.id}/export" title="${esc(tr('Dernier export'))}">${icon('download')} <span>${tr('{n} Mo', { n: I18N.number(Math.max(1, Math.round(e.octets / 1e6))) })}</span></a>` : ''}
      <button type="button" class="btn primary" data-vd="exporter" ${M().plans.length && !Object.values(V.travaux).some((t) => t.quoi === 'export') ? '' : 'disabled'}>${icon('film')} ${tr('Exporter')}</button>`;
  }
  function outilsHTML() {
    const pl = plan(), i = M().plans.indexOf(pl), b = (k, ic, l, ok = true, cl = '') => `<button type="button" class="icon-btn ${cl}" data-vd="${k}" title="${esc(l)}" aria-label="${esc(l)}" ${ok ? '' : 'disabled'}>${icon(ic)}</button>`;
    return `${b('jouer', V.joue ? 'pause' : 'play', V.joue ? tr('Pause') : tr('Lire'), M().plans.length, 'vd-lire')}<span class="vd-temps" id="vdTemps"></span><span class="vd-esp"></span>
      ${b('couper', 'scissors', tr('Couper ici (S)'), pl)}${b('avant', 'chevron', tr('Déplacer avant'), i > 0, 'vd-av')}${b('apres', 'chevron', tr('Déplacer après'), pl && i < M().plans.length - 1, 'vd-ap')}${b('oter', 'trash', tr('Retirer ce clip (Suppr)'), pl)}
      <span class="vd-sep"></span>${b('annuler', 'undo', tr('Annuler (Ctrl+Z)'), V.passe.length)}${b('refaire', 'undo', tr('Rétablir (Ctrl+Maj+Z)'), V.futur.length, 'vd-refaire')}`;
  }
  const champ = (id, l, v, min, max, pas, aff) => `<label class="vd-champ"><span>${l}<output>${aff}</output></span><input type="range" id="${id}" min="${min}" max="${max}" step="${pas}" value="${v}"></label>`;
  const choix = (cle, v, L, id = '') => `<div class="vd-choix" role="group">${L.map(([k, l]) => `<button type="button" data-vd="regler" data-cle="${cle}" data-v="${k}" data-id="${id}" aria-pressed="${String(v) === k}">${tr(l)}</button>`).join('')}</div>`;
  function panneauHTML() {
    const O = [['plan', nt('Clip')], ['titres', nt('Titres')], ['son', nt('Musique')], ['st', nt('Sous-titres')]];
    return `<div class="vd-onglets" role="tablist">${O.map(([k, l]) => `<button type="button" role="tab" data-vd="onglet" data-v="${k}" aria-selected="${V.onglet === k}">${tr(l)}</button>`).join('')}</div><div class="vd-reglages">${{ plan: planHTML, titres: titresHTML, son: sonHTML, st: stHTML }[V.onglet]()}</div>`;
  }
  function planHTML() {
    const pl = plan(); if (!pl) return `<p class="muted">${tr('Ajoute une vidéo ou une photo pour commencer.')}</p>`;
    const md = V.p.medias[pl.media], photo = md.type === 'image', i = M().plans.indexOf(pl);
    return `<b class="vd-media">${esc(md.nom)}</b>
      ${photo ? champ('vdDuree', tr('Durée'), pl.fin, 0.5, 20, 0.5, `${I18N.number(pl.fin)} s`) : `<div class="vd-bornes"><label>${tr('Début')}<input type="number" id="vdDebut" min="0" max="${md.duree}" step="0.1" value="${r3(pl.debut)}"></label><label>${tr('Fin')}<input type="number" id="vdFin" min="0" max="${md.duree}" step="0.1" value="${r3(pl.fin)}"></label></div>
        ${champ('vdVitesse', tr('Vitesse'), pl.vitesse, 0.25, 4, 0.25, `× ${I18N.number(pl.vitesse)}`)}${md.son ? champ('vdVolume', tr('Volume'), pl.volume, 0, 2, 0.05, `${Math.round(pl.volume * 100)} %`) : ''}`}
      <span class="vd-lab">${tr('Cadrage')}</span>${choix('cadrage', pl.cadrage, [['remplir', nt("Remplir l'image")], ['entier', nt('Tout montrer')]])}
      ${i ? `<span class="vd-lab">${tr('Enchaînement avec le clip précédent')}</span>${choix('transition', pl.transition, [['aucune', nt('Direct')], ['fondu', nt('Fondu')], ['noir', nt('Par le noir')]])}` : ''}
      ${!photo && md.son ? `<button type="button" class="btn" data-vd="silences" ${V.occupe ? 'disabled' : ''}>${icon('scissors')} ${tr('Retirer les silences')}</button>` : ''}`;
  }
  function titresHTML() {
    return `${V.etat.texte ? '' : `<p class="im-avis">${tr("Cette version de ffmpeg ne sait pas écrire de texte : l'export est impossible avec des titres.")}</p>`}
      ${M().titres.map((x) => `<div class="vd-titre"><textarea id="t-${x.id}" data-titre="${x.id}" rows="2" maxlength="200" aria-label="${esc(tr('Texte du titre'))}">${esc(x.texte)}</textarea>
        <div class="vd-bornes"><label>${tr('Début')}<input type="number" id="td-${x.id}" data-tdebut="${x.id}" min="0" step="0.5" value="${x.debut}"></label><label>${tr('Fin')}<input type="number" id="tf-${x.id}" data-tfin="${x.id}" min="0" step="0.5" value="${x.fin}"></label></div>
        ${choix('tpos', x.position, [['haut', nt('En haut')], ['centre', nt('Au centre')], ['bas', nt('En bas')]], x.id)}${choix('ttaille', x.taille, [['petit', nt('Petit')], ['moyen', nt('Moyen')], ['grand', nt('Grand')]], x.id)}
        <button type="button" class="btn ghost danger" data-vd="otertitre" data-id="${x.id}">${icon('trash')} ${tr('Retirer')}</button></div>`).join('')}
      <button type="button" class="btn" data-vd="titre" ${M().plans.length ? '' : 'disabled'}>${icon('plus')} ${tr('Ajouter un titre ici')}</button>`;
  }
  function sonHTML() {
    const mu = M().musique, sons = Object.entries(V.p.medias).filter(([, m]) => m.type === 'son');
    if (!sons.length) return `<p class="muted">${tr('Ajoute un fichier son : il devient la musique du montage.')}</p>`;
    return `<label class="vd-champ"><span>${tr('Musique')}</span><select id="vdMusique"><option value="">${tr('Aucune')}</option>${sons.map(([k, m]) => `<option value="${k}" ${mu?.media === k ? 'selected' : ''}>${esc(m.nom)}</option>`).join('')}</select></label>
      ${mu ? `${champ('vdMuVol', tr('Volume'), mu.volume, 0, 2, 0.05, `${Math.round(mu.volume * 100)} %`)}<label class="im-coche"><input type="checkbox" id="vdBaisser" ${mu.baisser ? 'checked' : ''}> <span>${tr('Baisser la musique quand on parle')}<small>${tr("Audible dans la vidéo exportée, pas dans l'aperçu.")}</small></span></label>` : ''}`;
  }
  function stHTML() {
    const st = M().soustitres, L = paroles(), parle = M().plans.some((p) => V.p.medias[p.media].son), encours = Object.values(V.travaux).some((t) => t.quoi === 'paroles');
    if (!V.etat.dictee) return `<p class="muted">${tr('Les sous-titres utilisent la dictée : installe-la dans Réglages → Voix.')}</p>`;
    return `${L.length ? `<label class="im-coche"><input type="checkbox" id="vdSt" ${st.actif ? 'checked' : ''}> <span>${tr('Afficher les sous-titres')}</span></label>${choix('stpos', st.position, [['haut', nt('En haut')], ['bas', nt('En bas')]])}
        <div class="vd-paroles">${L.map((s) => `<div><button type="button" data-vd="aller" data-v="${s.d}">${heure(s.d)}</button><input data-parole="${s.media}" data-k="${s.k}" value="${esc(s.t)}" maxlength="300" aria-label="${esc(tr('Sous-titre à {t}', { t: heure(s.d) }))}"></div>`).join('')}</div>
        <a class="btn" href="/api/video/${V.p.id}/soustitres.srt">${icon('download')} ${tr('Télécharger (.srt)')}</a>` : `<p>${tr('Seydam écoute la vidéo et écrit les sous-titres. Ils suivent tes coupes.')}</p>`}
      <label class="vd-champ"><span>${tr('Langue parlée')}</span><select id="vdLangue"><option value="auto">${tr('Détecter')}</option>${['fr', 'en', 'es', 'de', 'it', 'pt', 'nl', 'pl', 'ru', 'tr', 'ar', 'zh', 'ja'].map((l) => `<option value="${l}" ${V.langue === l ? 'selected' : ''}>${esc(new Intl.DisplayNames([I18N.lang], { type: 'language' }).of(l))}</option>`).join('')}</select></label>
      <button type="button" class="btn ${L.length ? '' : 'primary'}" data-vd="paroles" ${parle && !encours ? '' : 'disabled'}>${L.length ? tr('Refaire') : tr('Créer les sous-titres')}</button>`;
  }
  function demanderHTML() {
    const r = Images.redacteur(V.etat); if (!r) return '<input id="vdDemande" hidden>';
    return `<form class="vd-demande" id="vdForm"><input id="vdDemande" maxlength="2000" autocomplete="off" placeholder="${esc(tr('Dis ce que tu veux changer : « raccourcis à 30 secondes », « titre au début »…'))}" aria-label="${esc(tr('Demander une modification'))}" ${V.occupe ? 'disabled' : ''}><button class="btn primary" ${V.occupe || !M().plans.length ? 'disabled' : ''}>${V.occupe ? '<span class="spin"></span>' : icon('sparkles')} ${tr('Modifier')}</button></form>
      <small class="muted vd-note">${V.reponse ? `<b>${esc(V.reponse)}</b> ` : ''}${r.distant ? tr('Ta demande, les noms des fichiers et les paroles sont envoyés à {name}, un modèle distant. Jamais les images ni le son.', { name: esc(r.nom) }) : tr('avec {name}, sur cette machine', { name: esc(r.nom) })}</small>
      <div class="im-modeles" id="vdModele">${Images.redacteurHTML(V.etat)}</div>`;
  }

  // ── frise ──
  function frise() {
    const z = $('#vdFrise'); if (!z) return;
    const [ds, total] = departs(M().plans);
    z.setAttribute('aria-valuemin', 0); z.setAttribute('aria-valuemax', Math.round(total)); z.setAttribute('aria-valuenow', Math.round(V.t)); z.setAttribute('aria-valuetext', heure(V.t));
    if (!M().plans.length) { z.innerHTML = `<label class="vd-depot">${icon('film')}<span>${tr('Dépose tes vidéos, tes photos et ta musique ici')}</span><input type="file" id="vdFichiers2" accept="video/*,image/*,audio/*,.mkv,.avi" multiple hidden></label>`; return; }
    V.px = Math.max(8, Math.min(90, (z.clientWidth - 24) / total));
    const px = (s) => Math.round(s * V.px * 10) / 10;
    z.innerHTML = `<div class="vd-piste">${M().plans.map((pl, i) => { const md = V.p.medias[pl.media], w = px(duree(pl));
      return `<div class="vd-plan ${pl.id === V.sel ? 'on' : ''} ${pl.transition !== 'aucune' ? 'lie' : ''}" data-plan="${pl.id}" title="${esc(md.nom)}"><i class="vd-g" data-bord="debut"></i><span>${esc(md.nom)}</span><i class="vd-g" data-bord="fin"></i></div>`; }).join('')}
      ${M().titres.map((x) => `<div class="vd-tt" data-aller="${x.debut}">${esc(x.texte)}</div>`).join('')}<div class="vd-repere" id="vdRepere"></div></div>`;
    const piste = z.firstElementChild; piste.style.width = `${px(total)}px`;
    M().plans.forEach((pl, i) => { const e = piste.children[i], md = V.p.medias[pl.media], w = px(duree(pl)); e.style.insetInlineStart = `${px(ds[i])}px`; e.style.width = `${w}px`;
      e.style.backgroundImage = `url(/api/video/${V.p.id}/medias/${pl.media}/bande.jpg)`;
      if (md.type === 'video') { const plein = md.duree / pl.vitesse * V.px; e.style.backgroundSize = `${plein}px 100%`; e.style.backgroundPositionX = `${-pl.debut / pl.vitesse * V.px}px`; } });
    M().titres.forEach((x, i) => { const e = piste.children[M().plans.length + i]; e.style.insetInlineStart = `${px(x.debut)}px`; e.style.width = `${px(Math.min(x.fin, total) - x.debut)}px`; e.hidden = x.debut >= total; });
    reperer();
  }
  function reperer() {
    const r = $('#vdRepere'); if (r) r.style.insetInlineStart = `${V.t * V.px}px`;
    const t = $('#vdTemps'); if (t) t.textContent = `${heure(V.t)} / ${heure(M().duree)}`;
    const z = $('#vdFrise'); if (V.joue && r && z) { const x = V.t * V.px; if (x < z.scrollLeft || x > z.scrollLeft + z.clientWidth - 60) z.scrollLeft = x - 60; }
  }

  // ── aperçu ──
  let scene = {}, horloge = 0, musique = null;
  function element(mid) {
    if (scene[mid]?.isConnected) return scene[mid];
    const md = V.p.medias[mid], e = document.createElement(md.type === 'image' ? 'img' : 'video');
    e.src = lire(mid); if (md.type === 'video') { e.preload = 'auto'; e.playsInline = true; e.addEventListener('seeked', () => { if (!V.joue) image(); }); e.addEventListener('loadeddata', () => { if (!V.joue) image(); }); } else e.alt = '';
    $('#vdScene').prepend(e); return scene[mid] = e;
  }
  function image() {   // l'image exacte à l'instant V.t
    const s = $('#vdScene'); if (!s) return true;
    s.dataset.format = M().format;
    let textes = $('#vdTextes'); if (!textes) { textes = document.createElement('div'); textes.id = 'vdTextes'; s.append(textes); }
    const [i, d] = a(V.t), pl = M().plans[i]; let pret = true;
    for (const [mid, e] of Object.entries(scene)) if (mid !== pl?.media) { e.classList.remove('on'); if (e.pause) e.pause(); if (!V.p.medias[mid]) { e.remove(); delete scene[mid]; } }
    if (pl) {
      const e = element(pl.media), md = V.p.medias[pl.media], vers = pl.debut + (V.t - d) * pl.vitesse;
      e.classList.add('on'); e.classList.toggle('entier', pl.cadrage === 'entier');
      const dans = i && pl.transition !== 'aucune' ? Math.min(1, (V.t - d) / FONDU) : 1; e.style.opacity = V.joue ? Math.max(0.05, dans) : 1;
      if (md.type === 'video') {
        const but = Math.min(vers, pl.fin - 0.02);
        if (Math.abs(e.currentTime - but) > (V.joue ? 0.3 : 0.02) && !e.seeking) e.currentTime = but;
        e.playbackRate = pl.vitesse; e.volume = Math.min(1, pl.volume); e.muted = !pl.volume;
        if (V.joue && e.paused) e.play().catch(() => {});
        if (!V.joue && !e.paused) e.pause();
        pret = e.readyState >= 3 && !e.seeking;
      }
      const suivant = M().plans[i + 1]; if (V.joue && suivant && suivant.media !== pl.media) { const n = element(suivant.media); if (n.pause && n.paused && !n.seeking && Math.abs(n.currentTime - suivant.debut) > 0.05) n.currentTime = suivant.debut; }
    }
    const st = M().soustitres, T = M().titres.filter((x) => x.debut <= V.t && V.t < x.fin).map((x) => `<p class="p-${x.position} t-${x.taille}">${esc(x.texte)}</p>`);
    if (st.actif) { const q = paroles().find((x) => x.d <= V.t && V.t < x.f); if (q) T.push(`<p class="p-${st.position} t-st">${esc(q.t)}</p>`); }
    const h = T.join(''); if (textes.dataset.h !== h) { textes.innerHTML = h; textes.dataset.h = h; }
    const mu = M().musique;
    if (mu && V.joue) {
      if (musique?.dataset.m !== mu.media) { musique?.pause(); musique = new Audio(lire(mu.media)); musique.dataset.m = mu.media; musique.loop = true; }
      musique.volume = Math.min(1, mu.volume);
      const but = V.t % (V.p.medias[mu.media].duree || 1); if (Math.abs(musique.currentTime - but) > 0.5 && !musique.seeking) musique.currentTime = but;
      if (musique.paused) musique.play().catch(() => {});
    } else musique?.pause();
    return pret;
  }
  function battre(h) {
    if (!V.joue) return;
    if (!$('#vdScene')) { V.joue = false; musique?.pause(); return; }
    const dt = Math.min(0.5, (h - horloge) / 1000); horloge = h;
    if (image()) V.t += dt;
    if (V.t >= M().duree) { V.t = M().duree; jouer(false); return; }
    reperer(); requestAnimationFrame(battre);
  }
  function jouer(on = !V.joue) {
    if (on && !M().plans.length) return;
    V.joue = on; if (on && V.t >= M().duree - 0.05) V.t = 0;
    $('#vdOutils').innerHTML = outilsHTML(); reperer();
    if (on) { horloge = performance.now(); requestAnimationFrame(battre); } else image();
  }
  function aller(t) { V.t = Math.max(0, Math.min(M().duree, t)); image(); reperer(); }

  // ── actions ──
  async function envoyer(files) {
    for (const f of files) {
      V.envois++; suiviDessine();
      const fd = new FormData(); fd.append('file', f);
      try { await fixer(); const r = await api(`/api/video/${V.p.id}/medias`, { method: 'POST', body: fd }); if (r.projet) { memoire(); recevoir(r.projet); dessiner(); } else { V.travaux[r.travail.id] = r.travail; suivre(r.travail.id); } }
      catch (e) { erreur(e); }
      V.envois--; suiviDessine();
    }
  }
  async function demander() {
    const q = $('#vdDemande').value.trim(); if (!q || V.occupe) return;
    V.occupe = true; V.reponse = ''; jouer(false); dessiner();
    try { await fixer(); const r = await api(`/api/video/${V.p.id}/demander`, { json: { demande: q, redacteur: Images.redacteur(V.etat)?.id } }); memoire(); recevoir(r.projet); V.reponse = r.reponse || tr("C'est fait."); if ($('#vdDemande')) $('#vdDemande').value = ''; }
    catch (e) { erreur(e); }
    V.occupe = false; dessiner(); $('#vdDemande')?.focus();
  }
  async function depuisImage(iid) {   // appelé par la galerie d'images
    try { V.etat ||= await api('/api/video/etat'); const id = V.p?.id || localStorage.getItem(OUVERT) || (await api('/api/video', { json: { nom: tr('Montage') } })).id; const p = await api(`/api/video/${id}/image/${iid}`, { method: 'POST' }); if (V.p?.id === id) memoire(); recevoir(p); toast(tr('Image ajoutée au montage « {name} ».', { name: p.nom })); }
    catch (e) { erreur(e); }
  }

  // ── créer une vidéo : une description, une image de départ si on veut ──
  const C = { image: '', secondes: 3, format: '', preciser: true, images: [], texte: '' };
  const go = (o) => I18N.number(Math.round(o / 1e8) / 10);
  function creationHTML() {
    const c = V.etat.creation, tete = `<header class="vd-creer-h"><h3>${tr('Créer une vidéo')}</h3><button type="button" class="icon-btn" data-vc="fermer" title="${esc(tr('Fermer'))}">${icon('x')}</button></header>`;
    if (c.impossible) return `${tete}<p>${esc(I18N.err(c.impossibleCode, null, c.impossible))}</p>`;
    if (!V.etat.installe) return `${tete}<p>${tr("Installe d'abord l'outil de montage : ferme cette fenêtre et suis les indications de la page.")}</p>`;
    if (!c.installe) return `${tete}<p>${tr("Décris une scène, ou donne une image : Seydam en fait une courte vidéo sans son, sur cet ordinateur.")}</p>
      ${c.lente ? `<p class="im-avis">${icon('clock')} ${tr("Cet ordinateur n'a pas de carte graphique adaptée : la création peut être très longue.")}</p>` : ''}
      ${C.telecharge ? '<div class="im-prog" id="vcInst" role="status"></div>' : V.etat.peutInstaller ? `<button type="button" class="btn primary big" data-vc="installer">${icon('download')} ${tr('Télécharger ({n} Go)', { n: go(c.octets) })}</button> <small class="muted">${esc(c.nom)} · Apache 2.0</small>` : `<p class="muted">${tr("Demande à un administrateur de l'installer.")}</p>`}`;
    const r = Images.redacteur(V.etat), F = [['paysage', nt('Paysage')], ['portrait', nt('Portrait')], ['carre', nt('Carré')]], f = C.format || (V.p ? M().format : 'paysage');
    return `${tete}
      <label class="fld"><span>${C.image ? tr("Que se passe-t-il à partir de cette image ?") : tr('Décris la scène')}</span><textarea id="vcTexte" rows="3" maxlength="4000" placeholder="${esc(tr('ex. Un voilier avance au coucher du soleil, la caméra le suit lentement'))}">${esc(C.texte)}</textarea></label>
      <div class="fld"><span>${tr('Image de départ (facultatif)')}</span><div class="vc-images" role="group">
        ${C.images.map((m) => `<button type="button" data-vc="image" data-id="${m.id}" aria-pressed="${C.image === m.id}" title="${esc(m.demande || tr('Image'))}"><img src="/api/images/${m.id}/vignette.jpg" alt="${esc(m.demande || tr('Image'))}"></button>`).join('')}
        <label class="vc-photo" title="${esc(tr('Partir de ma photo'))}">${icon('upload')}<input type="file" id="vcPhoto" accept="image/*" aria-label="${esc(tr('Partir de ma photo'))}" hidden></label></div></div>
      <div class="vc-ligne"><label><span>${tr('Durée')}</span><select id="vcDuree">${c.durees.map((n) => `<option value="${n}" ${n === C.secondes ? 'selected' : ''}>${tr('{n} secondes', { n })}</option>`).join('')}</select></label>
        <label><span>${tr('Format')}</span><select id="vcFormat">${F.map(([k, l]) => `<option value="${k}" ${k === f ? 'selected' : ''}>${tr(l)}</option>`).join('')}</select></label></div>
      ${r ? `<label class="im-coche"><input type="checkbox" id="vcPreciser" ${C.preciser ? 'checked' : ''}> <span>${tr('Préciser ma description')}<small>${r.distant ? tr('Ta description est envoyée à {name}, un modèle distant.', { name: esc(r.nom) }) : tr('avec {name}, sur cette machine', { name: esc(r.nom) })}</small></span></label>${C.preciser ? `<div class="im-modeles">${Images.redacteurHTML(V.etat)}</div>` : ''}` : ''}
      ${c.lente ? `<p class="im-avis">${icon('clock')} ${tr("Cet ordinateur n'a pas de carte graphique adaptée : la création peut être très longue.")}</p>` : `<p class="muted fine">${tr("La vidéo n'a pas de son. Pendant la création, les réponses des modèles de cet ordinateur attendent leur tour.")}</p>`}
      ${C.image ? `<p class="muted fine">${tr("En animant une image, des détails peuvent changer : textes écrits, visages, couleurs.")}</p>` : ''}
      <div class="im-actions"><button type="button" class="btn primary big" data-vc="creer" ${C.occupe ? 'disabled' : ''}>${C.occupe ? '<span class="spin"></span>' : icon('sparkles')} ${tr('Créer la vidéo')}</button></div>`;
  }
  function creation() {
    const d = $('#vdCreer'); if (!d) return;
    const id = d.contains(document.activeElement) ? document.activeElement.id : '';
    d.innerHTML = creationHTML(); if (id) document.getElementById(id)?.focus();
  }
  async function ouvrirCreation(image = '') {
    try {
      V.etat = await api('/api/video/etat');
      const l = (await api('/api/images')).images, voulue = l.find((m) => m.id === image);
      C.images = [...(voulue ? [voulue] : []), ...l.filter((m) => m !== voulue)].slice(0, 7);
    } catch (e) { erreur(e); return; }
    C.image = image; C.occupe = false;
    let d = $('#vdCreer');
    if (!d) {
      d = document.createElement('dialog'); d.id = 'vdCreer'; d.className = 'vd-creer'; d.setAttribute('aria-label', tr('Créer une vidéo')); document.body.append(d);
      d.addEventListener('click', clicCreation);
      d.addEventListener('input', (e) => { if (e.target.id === 'vcTexte') C.texte = e.target.value; });
      d.addEventListener('change', saisieCreation);
    }
    creation(); if (!d.open) d.showModal();
    $('#vcTexte')?.focus(); attendreCreation();
  }
  async function attendreCreation() {
    if (V.etat.creation.installe) return;
    let e; try { e = await api('/api/images/etat'); } catch { return; }
    const j = e.installation, avant = C.telecharge; C.telecharge = j?.status === 'running';
    if (avant && !C.telecharge) { if (j?.error) toast(I18N.err(j.errorCode, null, j.error), { error: true }); V.etat = await api('/api/video/etat'); creation(); return; }
    if (!C.telecharge) return;
    if (!avant) creation();
    const z = $('#vcInst'), pc = j.total ? Math.round(j.done / j.total * 100) : 0;
    if (z) z.innerHTML = `<progress max="100" value="${pc}"></progress><small>${tr('Téléchargement')} · ${pc} %</small>`;
    if ($('#vdCreer')?.open) setTimeout(attendreCreation, 1200);
  }
  async function saisieCreation(e) {
    const x = e.target;
    if (x.id === 'vcDuree') C.secondes = +x.value;
    else if (x.id === 'vcFormat') C.format = x.value;
    else if (x.id === 'vcPreciser') { C.preciser = x.checked; creation(); }
    else if (x.matches('[data-redacteur]')) setTimeout(creation);
    else if (x.id === 'vcPhoto' && x.files[0]) {
      const fd = new FormData(); fd.append('file', x.files[0]);
      try { const m = await api('/api/images/importer', { method: 'POST', body: fd }); C.images = [m, ...C.images].slice(0, 7); C.image = m.id; creation(); } catch (er) { erreur(er); }
    }
  }
  async function clicCreation(e) {
    if (e.target.id === 'vdCreer') { e.target.close(); return; }
    const b = e.target.closest('[data-vc]'); if (!b) return;
    const a = b.dataset.vc;
    if (a === 'fermer') $('#vdCreer').close();
    else if (a === 'image') { C.image = C.image === b.dataset.id ? '' : b.dataset.id; creation(); }
    else if (a === 'installer') { b.disabled = true; try { await api('/api/images/installer?modele=wan22-rapide', { method: 'POST' }); attendreCreation(); } catch (x) { b.disabled = false; erreur(x); } }
    else if (a === 'creer') {
      const texte = C.texte.trim(); if (!texte) { $('#vcTexte').focus(); return; }
      C.occupe = true; creation();
      try {
        if (V.p) await fixer();
        else recevoir(await api('/api/video', { json: { nom: texte.slice(0, 40) } }));
        const t = await api(`/api/video/${V.p.id}/creer`, { json: { prompt: texte, image: C.image, secondes: C.secondes, format: $('#vcFormat').value, preciser: C.preciser, redacteur: Images.redacteur(V.etat)?.id } });
        V.travaux[t.id] = t; suivre(t.id); C.texte = ''; $('#vdCreer').close(); if (boite()) dessiner(); toast(tr('La vidéo rejoindra ton montage dès qu\'elle sera prête.'));
      } catch (x) { erreur(x); }
      C.occupe = false; creation();
    }
  }
  async function clic(e) {
    const al = e.target.closest('[data-aller]'); if (al) { aller(+al.dataset.aller); return; }
    const b = e.target.closest('[data-vd]'); if (!b) return;
    const k = b.dataset.vd, id = b.dataset.id, v = b.dataset.v, pl = plan();
    if (k === 'installer') { b.disabled = true; try { V.etat.installation = await api('/api/video/installer', { method: 'POST' }); dessiner(); attendre(); } catch (x) { b.disabled = false; erreur(x); } }
    else if (k === 'neuf') { try { recevoir(await api('/api/video', { json: { nom: tr('Montage') } })); dessiner(); } catch (x) { erreur(x); } }
    else if (k === 'creer') ouvrirCreation();
    else if (k === 'ouvrir') { try { recevoir(await api(`/api/video/${id}`)); dessiner(); } catch (x) { erreur(x); } }
    else if (k === 'effacer') { if (!confirm(tr('Supprimer ce montage et ses copies de fichiers ? Tes fichiers d\'origine ne sont pas touchés.'))) return; try { await api(`/api/video/${id}`, { method: 'DELETE' }); V.liste = V.liste.filter((p) => p.id !== id); dessiner(); } catch (x) { erreur(x); } }
    else if (k === 'fermer') { jouer(false); try { await fixer(); } catch (x) { erreur(x); } V.p = null; localStorage.removeItem(OUVERT); boite().innerHTML = ''; monter(); }
    else if (k === 'exporter') { try { jouer(false); await fixer(); const t = await api(`/api/video/${V.p.id}/exporter`, { json: { hauteur: 1080 } }); V.travaux[t.id] = t; suivre(t.id); dessiner(); } catch (x) { erreur(x); } }
    else if (k === 'arreter') { b.disabled = true; api(`/api/video/travaux/${id}/arreter`, { method: 'POST' }).catch(() => {}); }
    else if (k === 'jouer') jouer();
    else if (k === 'couper') couper();
    else if (k === 'avant' || k === 'apres') deplacer(V.sel, M().plans.indexOf(pl) + (k === 'avant' ? -1 : 1));
    else if (k === 'oter') oter();
    else if (k === 'annuler') voyager(V.passe, V.futur);
    else if (k === 'refaire') voyager(V.futur, V.passe);
    else if (k === 'onglet') { V.onglet = v; dessiner(); }
    else if (k === 'aller') aller(+v);
    else if (k === 'titre') { const n = Math.random().toString(36).slice(2, 10); changer((m) => m.titres.push({ id: n, texte: tr('Ton titre'), debut: Math.floor(Math.min(V.t, Math.max(0, m.duree - 1)) * 10) / 10, fin: r3(Math.min(Math.floor(V.t * 10) / 10 + 3, m.duree)), position: 'centre', taille: 'moyen' })); $(`#t-${n}`)?.select(); }
    else if (k === 'otertitre') changer((m) => { m.titres = m.titres.filter((x) => x.id !== id); });
    else if (k === 'regler') changer((m) => { const c = b.dataset.cle, t = m.titres.find((x) => x.id === id); if (c === 'stpos') m.soustitres.position = v; else if (c === 'tpos') t.position = v; else if (c === 'ttaille') t.taille = v; else pl[c] = v; });
    else if (k === 'silences') { V.occupe = true; dessiner(); try { await fixer(); const p = await api(`/api/video/${V.p.id}/silences/${V.sel}`, { method: 'POST' }); memoire(); const avant = M().plans.length, d0 = M().duree; recevoir(p); toast(d0 - M().duree > 0.05 ? tr('Silences retirés : {n} s.', { n: Math.round(d0 - M().duree) }) : tr('Aucun silence à retirer.')); } catch (x) { erreur(x); } V.occupe = false; dessiner(); }
    else if (k === 'paroles') { try { await fixer(); const t = await api(`/api/video/${V.p.id}/paroles`, { json: { langue: $('#vdLangue').value, refaire: paroles().length > 0 } }); V.travaux[t.id] = t; suivre(t.id); dessiner(); } catch (x) { erreur(x); } }
  }
  function oter() { const i = M().plans.findIndex((x) => x.id === V.sel); if (i < 0) return; changer((m) => { m.plans.splice(i, 1); V.sel = (m.plans[i] || m.plans[i - 1])?.id || null; }); }

  const CURSEURS = { vdVitesse: (m, v) => { plan().vitesse = v; }, vdVolume: (m, v) => { plan().volume = v; }, vdDuree: (m, v) => { plan().fin = v; }, vdMuVol: (m, v) => { m.musique.volume = v; } };
  let glisse = false;
  function saisie(e) {
    const x = e.target; if (!V.p || !x.closest('#stVideo')) return;
    if (e.type === 'input' && CURSEURS[x.id]) { changer((m) => CURSEURS[x.id](m, +x.value), { garder: !glisse, leger: true }); glisse = true; const o = x.parentElement.querySelector('output'); if (o) o.textContent = x.id === 'vdVitesse' ? `× ${I18N.number(+x.value)}` : x.id === 'vdDuree' ? `${I18N.number(+x.value)} s` : `${Math.round(x.value * 100)} %`; return; }
    if (e.type === 'input' && x.dataset.titre) { changer((m) => { m.titres.find((t) => t.id === x.dataset.titre).texte = x.value; }, { garder: !glisse, leger: true }); glisse = true; return; }
    if (e.type !== 'change') return;
    glisse = false;
    if (x.id === 'vdFichiers' || x.id === 'vdFichiers2') { envoyer([...x.files]); x.value = ''; }
    else if (x.id === 'vdNom') { if (x.value.trim()) { V.p.nom = x.value.trim(); api(`/api/video/${V.p.id}`, { method: 'PUT', json: { nom: V.p.nom } }).catch(erreur); } }
    else if (x.id === 'vdFormat') changer((m) => { m.format = x.value; });
    else if (x.id === 'vdDebut') changer(() => { const p = plan(); p.debut = r3(Math.max(0, Math.min(+x.value || 0, p.fin - 0.1))); });
    else if (x.id === 'vdFin') changer(() => { const p = plan(); p.fin = r3(Math.min(V.p.medias[p.media].duree, Math.max(+x.value || 0, p.debut + 0.1))); });
    else if (x.dataset.tdebut) changer((m) => { const t = m.titres.find((y) => y.id === x.dataset.tdebut), d = t.fin - t.debut; t.debut = Math.max(0, +x.value || 0); t.fin = r3(t.debut + d); });
    else if (x.dataset.tfin) changer((m) => { const t = m.titres.find((y) => y.id === x.dataset.tfin); t.fin = Math.max(t.debut + 0.3, +x.value || 0); });
    else if (x.id === 'vdMusique') changer((m) => { m.musique = x.value ? { volume: 0.4, baisser: true, ...m.musique, media: x.value } : null; });
    else if (x.id === 'vdBaisser') changer((m) => { m.musique.baisser = x.checked; });
    else if (x.id === 'vdSt') changer((m) => { m.soustitres.actif = x.checked; });
    else if (x.id === 'vdLangue') V.langue = x.value;
    else if (x.dataset.parole) { V.p.medias[x.dataset.parole].paroles[+x.dataset.k].t = x.value; api(`/api/video/${V.p.id}/paroles/${x.dataset.parole}`, { method: 'PUT', json: { [x.dataset.k]: x.value } }).catch(erreur); image(); }
  }

  // frise à la souris et au doigt : bords pour raccourcir, plan pour choisir ou déplacer, ailleurs pour se placer
  function prendre(e) {
    const z = e.target.closest?.('#vdFrise'); if (!z || !M().plans.length || e.button) return;
    const p = e.target.closest('.vd-plan'), bord = e.target.dataset.bord, piste = z.querySelector('.vd-piste'), temps = (x) => (x - piste.getBoundingClientRect().left) / V.px;
    if (e.target.closest('.vd-tt')) return;
    const x0 = e.clientX; let bouge = false;
    if (V.joue) jouer(false);
    if (p && p.dataset.plan !== V.sel) { V.sel = p.dataset.plan; $('#vdOutils').innerHTML = outilsHTML(); $('#vdPanneau').innerHTML = panneauHTML(); z.querySelectorAll('.vd-plan').forEach((x) => x.classList.toggle('on', x === p)); }
    const pl = plan(), md = pl && V.p.medias[pl.media], de = pl && { ...pl }, avant = copie(M()), px = V.px;
    const suivre = (ev) => {
      const dx = ev.clientX - x0; if (!bouge && Math.abs(dx) < 5) return; if (!bouge) { bouge = true; z.classList.add('tire'); }
      if (bord) {
        const s = dx / px * pl.vitesse, photo = md.type === 'image';
        if (bord === 'fin') pl.fin = r3(Math.max(pl.debut + 0.1, Math.min(photo ? 120 : md.duree, de.fin + s))); else if (photo) pl.fin = r3(Math.max(0.1, de.fin - s)); else pl.debut = r3(Math.max(0, Math.min(pl.fin - 0.1, de.debut + s)));
        M().duree = r3(departs(M().plans)[1]); const e2 = z.querySelector(`[data-plan="${pl.id}"]`); e2.style.width = `${duree(pl) * px}px`; if (bord === 'debut') e2.style.transform = `translateX(${(pl.debut - de.debut) / pl.vitesse * px}px)`;
        const [d] = departs(M().plans), i = M().plans.indexOf(pl); aller(bord === 'fin' ? d[i] + duree(pl) - 0.05 : d[i]);
      } else if (p) p.style.transform = `translateX(${dx}px)`;
      else aller(temps(ev.clientX));
    };
    const fin = (ev) => {
      removeEventListener('pointermove', suivre); removeEventListener('pointerup', fin); removeEventListener('pointercancel', fin); z.classList.remove('tire');
      if (!bouge || ev.type === 'pointercancel') { if (bouge) { V.p.montage = avant; dessiner(); } else aller(temps(ev.clientX)); return; }
      if (bord) { V.passe.push(avant); V.futur = []; changer(() => {}, { garder: false }); }
      else if (p) { const [d] = departs(M().plans), c = temps(ev.clientX), autres = M().plans.filter((x) => x !== pl); const vers = autres.filter((x) => { const i = M().plans.indexOf(x); return d[i] + duree(x) / 2 < c; }).length; if (vers !== M().plans.indexOf(pl)) deplacer(pl.id, vers); else frise(); }
    };
    addEventListener('pointermove', suivre); addEventListener('pointerup', fin); addEventListener('pointercancel', fin);
    if (e.pointerType === 'mouse') e.preventDefault();
    z.focus({ preventScroll: true });
  }
  document.addEventListener('pointerdown', prendre);
  document.addEventListener('click', (e) => { if (e.target.closest('#stVideo')) clic(e); });
  document.addEventListener('input', saisie); document.addEventListener('change', saisie);
  document.addEventListener('submit', (e) => { if (e.target.id === 'vdForm') { e.preventDefault(); demander(); } });
  document.addEventListener('dragover', (e) => { if (V.p && $('#vdFrise') && e.dataTransfer?.types.includes('Files')) e.preventDefault(); });
  document.addEventListener('drop', (e) => { if (V.p && e.target.closest?.('#stVideo') && e.dataTransfer.files.length) { e.preventDefault(); envoyer([...e.dataTransfer.files]); } });
  document.addEventListener('keydown', (e) => {
    if (!V.p || !$('#vdFrise')?.offsetParent || e.target.closest?.('input,textarea,select,dialog,[contenteditable]') || (e.target !== document.body && !e.target.closest('#stVideo'))) return;
    const k = e.key.toLowerCase(), ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && k === 'z') (e.shiftKey ? voyager(V.futur, V.passe) : voyager(V.passe, V.futur));
    else if (ctrl && k === 'y') voyager(V.futur, V.passe);
    else if (ctrl || e.altKey) return;
    else if (k === ' ' && !e.target.closest('button,a')) jouer();
    else if (k === 's') couper();
    else if (k === 'delete' || k === 'backspace') oter();
    else if (k === 'arrowleft' || k === 'arrowright') { if (e.target.closest('[role=tablist]')) return; aller(V.t + (k === 'arrowleft' ? -1 : 1) * (e.shiftKey ? 1 : 0.1)); }
    else return;
    e.preventDefault();
  });
  let taille; addEventListener('resize', () => { clearTimeout(taille); taille = setTimeout(() => { if (V.p && $('#vdFrise')) frise(); }, 150); });
  window.Video = { html, monter, depuisImage, animer: ouvrirCreation, redessiner: () => { if (V.p && boite()) dessiner(); } };
})();
