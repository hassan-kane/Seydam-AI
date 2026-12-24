// Seydam AI — Design : plusieurs écrans en une demande (liste à relire, puis un écran après l'autre) et prototype cliquable (« Lancer »).
(() => {
  let X = null;   // ce que design.js prête : { D, J, frameSvg, expand, resolve, snapshot, changed, index, fit, save, curFrame, renderRight, busy }
  const PLUSIEURS = /\b([ée]crans?\s*(?:pour|d'une?|:)|[ée]crans|screens|application|appli|app|prototype|parcours|pantallas|telas|schermate|schermen|bildschirme|ekranlar|ekrany)\b|экран|画面|屏幕|界面|شاشات|تطبيق/i;
  const E = { plan: null, prompt: '', coche: null, stop: false, preset: '' };

  const vide = () => !X.D.doc.frames.some((f) => f.children.length);
  const veut = (texte) => E.coche ?? (vide() && PLUSIEURS.test(texte));

  document.addEventListener('input', (e) => {   // la case suit ce qui est écrit, tant que la personne n'y a pas touché
    if (e.target.id !== 'dzAsk' || E.coche !== null) return;
    const c = document.getElementById('ecMulti'); if (c) c.checked = veut(e.target.value);
  });

  // ── liste des écrans ──
  function choixHTML() {
    if (E.plan) return '';
    return `<label class="ec-choix"><input type="checkbox" id="ecMulti" ${E.coche ? 'checked' : ''}> ${tr('Plusieurs écrans reliés entre eux')}</label>`;
  }
  function planHTML() {
    if (!E.plan) return '';
    const l = E.plan.ecrans;
    return `<div class="ec-plan"><b>${tr('Les écrans prévus')}</b><p class="fine">${tr('Renomme, complète ou retire avant de lancer le dessin.')}</p>
      <ol>${l.map((e, i) => `<li><div><input data-ec-nom="${i}" value="${esc(e.nom)}" aria-label="${tr("Nom de l'écran")}"><textarea data-ec-contenu="${i}" rows="2" aria-label="${tr("Contenu de l'écran")}">${esc(e.contenu)}</textarea></div>
        <button type="button" class="icon-btn" data-ec-retirer="${i}" title="${tr('Retirer')}" aria-label="${tr('Retirer')}">${icon('x')}</button></li>`).join('')}</ol>
      <div class="dz-acts"><button type="button" class="btn sm" id="ecAjouter">${icon('plus')} ${tr('Ajouter un écran')}</button></div>
      <div class="dz-acts"><button type="button" class="btn primary" id="ecGo" ${l.length ? '' : 'disabled'}>${icon('sparkles')} ${tr('Dessiner {n} écrans', { n: l.length })}</button><button type="button" class="btn ghost" id="ecAnnuler">${tr('Annuler')}</button></div></div>`;
  }
  const arretHTML = () => (E.encours ? `<button type="button" class="btn sm" id="ecStop" ${E.stop ? 'disabled' : ''}>${E.stop ? tr('Arrêt après cet écran…') : tr('Arrêter après cet écran')}</button>` : '');

  function lirePlan() {
    X.D.host.querySelectorAll('[data-ec-nom]').forEach((i) => {
      const e = E.plan.ecrans[+i.dataset.ecNom], vieux = e.nom, neuf = i.value.trim(); if (!neuf || neuf === vieux) return;
      e.nom = neuf;   // renommé : les liens et la barre commune suivent
      [E.plan.navigation, ...E.plan.ecrans.map((x) => x.vers)].forEach((l) => l.forEach((v, k) => { if (v === vieux) l[k] = neuf; }));
    });
    X.D.host.querySelectorAll('[data-ec-contenu]').forEach((i) => { E.plan.ecrans[+i.dataset.ecContenu].contenu = i.value.trim(); });
  }
  const dire = (role, text) => X.D.doc.chat.push({ role, text, ts: Date.now() / 1000 });

  async function proposer(texte) {
    const { D } = X;
    E.prompt = texte; E.preset = X.curFrame()?.preset || 'mobile';
    dire('user', texte); D.right = 'ai'; X.busy(true);
    const doc = D.doc;
    try {
      const r = await api('/api/design/ecrans', { json: X.J({ prompt: texte, preset: E.preset, modele: vide() ? null : X.curFrame(), existants: D.doc.frames.filter((f) => f.children.length).map((f) => ({ id: f.id, nom: f.name })) }) });
      if (D.doc !== doc) return;
      E.plan = r.plan; dire('assistant', tr('Voici {n} écrans. Relis la liste, puis lance le dessin.', { n: r.plan.ecrans.length }));
    } catch (e) { dire('assistant', '⚠ ' + e.message); }
    X.busy(false);
  }
  async function dessiner() {
    const { D } = X; lirePlan();
    const plan = E.plan; plan.ecrans = plan.ecrans.filter((e) => e.nom); if (!plan.ecrans.length) return;
    const doc = D.doc, base = vide() ? null : X.curFrame();
    E.plan = null; E.stop = false; E.encours = true;
    X.snapshot();
    if (!base) D.doc.frames = D.doc.frames.filter((f) => f.children.length);
    let modele = base, faits = 0, y = 0; const perdus = [];
    for (let i = 0; i < plan.ecrans.length && !E.stop; i++) {
      X.busy(true, tr('Écran {i} sur {n} : {nom}', { i: i + 1, n: plan.ecrans.length, nom: plan.ecrans[i].nom }));
      try {
        const r = await api('/api/design/ecrans', { json: X.J({ prompt: E.prompt, preset: E.preset, plan, i, modele }) });
        if (D.doc !== doc && !D.doc.frames) return;
        const f = r.cadre;
        const col = faits % 5;   // rangés par lignes de cinq, sous ce qui existe déjà
        if (!col) y = D.doc.frames.length ? Math.max(...D.doc.frames.map((a) => a.y + a.h)) + 160 : 0;
        f.x = col * (f.w + 120); f.y = y;
        D.doc.frames.push(f); faits++; modele ||= r.cadre;
        X.index(); X.changed(); X.fit();
      } catch (e) { perdus.push(plan.ecrans[i].nom); if (!faits && i === 0) { dire('assistant', '⚠ ' + e.message); break; } }
    }
    E.encours = false;
    if (!D.doc.frames.length) D.doc.frames = JSON.parse(D.hist.pop()).frames;
    // les liens vers un écran jamais dessiné ne mènent nulle part : retirés
    const ids = new Set(D.doc.frames.map((f) => f.id));
    const nettoyer = (l) => l.forEach((n) => { if (n.link?.startsWith('#ecran:') && !ids.has(n.link.slice(7))) delete n.link; if (n.children) nettoyer(n.children); });
    D.doc.frames.forEach((f) => nettoyer(f.children));
    if (faits) dire('assistant', tr('{n} écrans dessinés et reliés. « Lancer » les fait défiler comme une vraie application.', { n: faits }) + (perdus.length ? ' ' + tr('Non dessinés : {noms}.', { noms: perdus.join(', ') }) : ''));
    X.busy(false); X.changed(); X.fit(); X.save(tr('IA : {text}', { text: E.prompt.slice(0, 80) }));
  }

  // ── prototype ──
  const APPAREILS = { mobile: 'tel', tablette: 'tab' };
  function zones(f) {
    const out = [];
    const voir = (n) => {
      if (n.hidden) return;
      const g = n.type === 'instance' ? X.expand(n) : n; if (!g) return;
      const r = X.resolve(g), lien = n.link || g.link;
      if (lien) {   // au moins 40 px de côté : assez pour un doigt
        const w = Math.max(r.w || 0, 40), h = Math.max(r.h || 0, 40);
        out.push({ x: r.x - (w - (r.w || 0)) / 2, y: r.y - (h - (r.h || 0)) / 2, w, h, lien, dit: texteDe(g) });
      }
      (g.children || []).forEach(voir);
    };
    f.children.forEach(voir);
    return out.sort((a, b) => b.w * b.h - a.w * a.h);   // les plus petites au-dessus
  }
  const texteDe = (n) => n.text || n.name || (n.children || []).map(texteDe).find(Boolean) || '';

  function lancer(depart) {
    const doc = X.D.doc, cadres = doc.frames.filter((f) => f.children.length);
    if (!cadres.length) return toast(tr('Dessine au moins un écran avant de lancer.'));
    const pile = [cadres.some((f) => f.id === depart) ? depart : cadres[0].id];
    const avant = document.activeElement;
    const o = document.createElement('div');
    o.className = 'pr-fond'; o.setAttribute('role', 'dialog'); o.setAttribute('aria-modal', 'true'); o.setAttribute('aria-label', tr('Prototype'));
    o.innerHTML = `<div class="pr-barre"><button type="button" class="icon-btn" data-pr="retour" title="${tr('Retour')}" aria-label="${tr('Retour')}">${icon('back2')}</button>
      <button type="button" class="icon-btn" data-pr="debut" title="${tr('Recommencer')}" aria-label="${tr('Recommencer')}">${icon('refresh')}</button>
      <select aria-label="${tr('Écran')}">${cadres.map((f) => `<option value="${esc(f.id)}">${esc(f.name)}</option>`).join('')}</select><span class="spacer"></span>
      <button type="button" class="btn sm" data-pr="zones" aria-pressed="false">${tr('Zones cliquables')}</button>
      <button type="button" class="icon-btn" data-pr="plein" title="${tr('Plein écran')}" aria-label="${tr('Plein écran')}">${icon('expand')}</button>
      <button type="button" class="icon-btn" data-pr="fermer" title="${tr('Fermer')}" aria-label="${tr('Fermer')}">${icon('x')}</button></div>
      <div class="pr-scene"><div class="pr-app"><div class="pr-vue" tabindex="0"></div></div></div>`;
    document.body.append(o);
    const app = o.querySelector('.pr-app'), vue = o.querySelector('.pr-vue'), sel = o.querySelector('select');
    const cadre = () => cadres.find((f) => f.id === pile.at(-1));
    function taille() {
      const f = cadre(), s = o.querySelector('.pr-scene'), petit = innerWidth <= 640, genre = petit ? '' : APPAREILS[f.preset] || (f.w <= 480 ? 'tel' : 'web');
      app.dataset.genre = genre;
      const marge = petit ? 0 : genre === 'web' ? 32 : 72, visible = genre === 'web' || petit ? f.h : Math.min(f.h, f.w <= 480 ? 844 : 1194);
      const k = petit ? s.clientWidth / f.w : Math.min((s.clientWidth - marge) / f.w, genre === 'web' ? 1 : (s.clientHeight - marge) / visible, genre === 'web' ? 1 : 1.25);
      vue.style.width = f.w * k + 'px'; vue.style.height = Math.min(visible * k, s.clientHeight - (petit ? 0 : marge)) + 'px';
      const p = vue.firstElementChild; if (p) { p.style.width = f.w * k + 'px'; p.style.height = f.h * k + 'px'; }
    }
    function montrer(sens = '') {
      const f = cadre();
      vue.innerHTML = `<div class="pr-page ${sens}">${X.frameSvg(f, 'pr')}${zones(f).map((z) => `<button type="button" class="pr-zone" data-lien="${esc(z.lien)}" aria-label="${esc(z.dit || tr('Lien'))}"
        style="left:${z.x / f.w * 100}%;top:${z.y / f.h * 100}%;width:${z.w / f.w * 100}%;height:${z.h / f.h * 100}%"></button>`).join('')}</div>`;   /* rtl-ok : position mesurée dans le dessin */
      vue.scrollTop = 0; sel.value = f.id; o.querySelector('[data-pr=retour]').disabled = pile.length < 2; taille();
    }
    const aller = (id) => { if (id !== pile.at(-1) && cadres.some((f) => f.id === id)) { pile.push(id); montrer('va'); } };
    const retour = () => { if (pile.length > 1) { pile.pop(); montrer('vient'); } };
    const fermer = () => { removeEventListener('resize', taille); document.removeEventListener('keydown', touche, true); if (document.fullscreenElement) document.exitFullscreen(); o.remove(); avant?.focus?.(); };
    function touche(e) {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (!document.fullscreenElement) fermer(); }
      else if (e.key === 'ArrowLeft' && e.target !== sel) retour();
      else if (e.key === 'Tab') {
        const l = [...o.querySelectorAll('button:not(:disabled), select, .pr-vue')], i = l.indexOf(document.activeElement), j = i + (e.shiftKey ? -1 : 1);
        e.preventDefault(); (l[j] || (e.shiftKey ? l.at(-1) : l[0])).focus();
      }
    }
    o.addEventListener('click', (e) => {
      const z = e.target.closest('.pr-zone'), b = e.target.closest('[data-pr]')?.dataset.pr;
      if (z) {
        const l = z.dataset.lien;
        if (l === '#retour') return retour();
        if (l.startsWith('#ecran:')) return aller(l.slice(7));
        if (/^(https?:|mailto:|tel:)/.test(l)) return void open(l, '_blank', 'noopener');
      }
      if (b === 'retour') retour();
      else if (b === 'debut') { pile.length = 1; montrer('vient'); }
      else if (b === 'zones') { const on = o.classList.toggle('voir'); e.target.closest('button').setAttribute('aria-pressed', on); }
      else if (b === 'plein') { if (document.fullscreenElement) document.exitFullscreen(); else o.requestFullscreen?.().catch(() => {}); }
      else if (b === 'fermer') fermer();
      else if (e.target.closest('.pr-page')) { vue.classList.add('montre'); setTimeout(() => vue.classList.remove('montre'), 500); }   // clic à côté : les zones s'éclairent
    });
    sel.onchange = () => aller(sel.value);
    document.addEventListener('keydown', touche, true); addEventListener('resize', taille);
    montrer(); vue.focus();
  }

  // ── lien d'un élément (inspecteur) ──
  function lienHTML(n) {
    const l = n.link || '', moi = X.D.idx.get(n.id)?.frame?.id, cadres = X.D.doc.frames.filter((f) => f.id !== moi);
    const interne = l === '#retour' || l.startsWith('#ecran:');
    return `<label class="dz-field"><span>${tr('Au clic')}</span><select data-ec-lien><option value="">${tr('Rien')}</option>${cadres.map((f) => `<option value="#ecran:${esc(f.id)}" ${l === '#ecran:' + f.id ? 'selected' : ''}>${esc(tr('Aller à {nom}', { nom: f.name }))}</option>`).join('')}
      <option value="#retour" ${l === '#retour' ? 'selected' : ''}>${tr("Revenir à l'écran précédent")}</option><option value="*" ${l && !interne ? 'selected' : ''}>${tr('Ouvrir une adresse')}</option></select></label>
      ${l && !interne || E.adresse === n.id ? `<label class="dz-field"><span>${tr('Adresse')}</span><input value="${esc(interne ? '' : l)}" placeholder="https://…" data-dz-prop="link" data-text></label>` : ''}`;
  }

  /** Clics et saisies de ces blocs ; vrai si c'était pour nous. */
  function clic(t) {
    if (t.id === 'dzLancer') { lancer(X.curFrame()?.id); return true; }
    if (t.id === 'ecGo') { dessiner(); return true; }
    if (t.id === 'ecAnnuler') { E.plan = null; X.renderRight(); return true; }
    if (t.id === 'ecStop') { E.stop = true; X.renderRight(); return true; }
    if (t.id === 'ecAjouter') { lirePlan(); E.plan.ecrans.push({ nom: tr('Nouvel écran'), contenu: '', vers: [] }); X.renderRight(); return true; }
    if (t.dataset.ecRetirer) { lirePlan(); E.plan.ecrans.splice(+t.dataset.ecRetirer, 1); X.renderRight(); return true; }
    return false;
  }
  function change(t) {
    if (t.id === 'ecMulti') { E.coche = t.checked; return true; }
    if (t.dataset.ecLien === undefined) return false;
    const n = X.D.sel.map((id) => X.D.idx.get(id)?.node).filter(Boolean)[0]; if (!n) return true;
    X.snapshot(); E.adresse = t.value === '*' ? n.id : null;
    if (t.value && t.value !== '*') n.link = t.value; else delete n.link;
    X.changed(); X.renderRight(); return true;
  }
  const oublier = () => { E.plan = null; E.coche = null; E.encours = false; };
  window.Ecrans = { brancher: (x) => { X = x; }, choixHTML, planHTML, arretHTML, lienHTML, veut, proposer, lancer, clic, change, oublier };
})();
