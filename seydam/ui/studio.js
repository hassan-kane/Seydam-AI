/* Seydam Studio — de l'idée au logiciel fini (voir docs/studio-spec.md).
   Utilise les fonctions globales de app.js : $, $$, api, toast, icon, esc, md, S, send, openConv, renderConvs, renderMessages. */
(() => {
  Object.assign(ICONS, {
    play: '<path d="M7 4v16l13-8z"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    phone: '<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>',
    tablet: '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M11 18h2"/>',
    gamepad: '<path d="M6 11h4M8 9v4M15 12h.01M18 10h.01"/><rect x="2" y="6" width="20" height="12" rx="6"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    flag: '<path d="M4 22V4M4 4h13l-2 4 2 4H4"/>',
    save: '<path d="M5 3h11l3 3v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8V3M7 21v-7h10v7"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    bug: '<rect x="8" y="6" width="8" height="14" rx="4"/><path d="M12 20v-9M3 13h5M16 13h5M4 7l4 2M20 7l-4 2M4 19l4-2M20 19l-4-2M9 4l1.5 2M15 4l-1.5 2"/>',
  });

  const ST = { cur: null, profile: null, tab: 'preview', device: 'desktop', errors: [], file: null, editor: null, doc: 'SPEC.md', mock: null,
    tree: [], out: null, poll: null, cmLoading: null, refreshT: 0, solo: null, solos: null, dmeta: null };
  const TYPE_ICON = { web: 'globe', jeu: 'gamepad', mobile: 'phone', bureau: 'monitor', cli: 'terminal', api: 'database', donnees: 'chart', autre: 'sparkles' };
  const TYPE_WORK = { web: 'page', jeu: 'game', mobile: 'app', bureau: 'app', cli: 'script', api: 'script', donnees: 'script', autre: 'page' };
  const VERDICT = { ok: ['ok', nt('Recommandé ici')], slow: ['slow', nt('Possible, mais long')], no: ['no', nt('Déconseillé ici')], unknown: ['slow', nt('Non mesuré')] };
  const STUDIO_TYPES = { web: nt('Site ou appli web'), jeu: nt('Jeu vidéo'), mobile: nt('Appli mobile'), bureau: nt('Logiciel de bureau'), cli: nt('Outil / script'), api: nt('API ou serveur'), donnees: nt('Données / analyse'), autre: nt('Autre') };
  const HINT = {
    idee: nt('Décris ton idée, ou corrige la reformulation de Seydam…'), cadrage: nt('Réponds à la question de Seydam…'),
    specs: nt('Demande une correction du cahier des charges…'), maquettes: nt("Décris l'écran voulu, ou joins un croquis…"),
    technique: nt("Une préférence de langage ou d'outil ?"), plan: nt("Demande d'ajuster le plan…"),
    construction: nt('Demande la tâche suivante, ou décris un problème…'), livraison: nt('Que faut-il vérifier ou préparer ?'),
  };
  // suggestions seulement : n'importe quel langage ou framework peut être saisi
  const LANG_SUGGEST = ['Python', 'JavaScript', 'TypeScript', 'HTML/CSS/JavaScript', 'Three.js', 'Phaser', 'Babylon.js', 'PixiJS', 'React', 'Vue', 'Svelte',
    'Next.js', 'Angular', 'Node.js', 'Express', 'FastAPI', 'Django', 'Flask', 'Pygame', 'Godot (GDScript)', 'Godot (C#)', 'Unity (C#)', 'Unreal (C++)',
    'Bevy (Rust)', 'Love2D (Lua)', 'Raylib (C)', 'C', 'C++', 'C#', '.NET / WPF', 'Avalonia', 'Java', 'Spring Boot', 'Kotlin', 'Jetpack Compose', 'Swift',
    'SwiftUI', 'Flutter (Dart)', 'React Native', 'Expo', 'Electron', 'Tauri', 'Qt (C++)', 'PyQt / PySide', 'Tkinter', 'Go', 'Rust', 'Zig', 'PHP', 'Laravel',
    'Ruby', 'Ruby on Rails', 'Elixir', 'Haskell', 'OCaml', 'Scala', 'R', 'Julia', 'MATLAB', 'SQL', 'Bash', 'PowerShell', 'Lua', 'Arduino (C++)',
    'MicroPython', 'Solidity', 'WebAssembly'];

  // ── utilitaires ──
  const P = () => ST.cur?.path;
  const call = (url, json = {}) => api(url, { json: { path: P(), ...json } });
  const ago = (ts) => I18N.ago(ts);
  const stepName = (id) => ST.cur?.steps.find((s) => s.id === id)?.name ? tr(ST.cur.steps.find((s) => s.id === id).name) : id;
  function recent() { try { return JSON.parse(localStorage.getItem('seydam.projects') || '[]'); } catch { return []; } }
  function remember(st) { localStorage.setItem('seydam.projects', JSON.stringify([{ path: st.path, name: st.meta.name, type: st.meta.type }, ...recent().filter((p) => p.path !== st.path)].slice(0, 6))); }
  function policy() { return localStorage.getItem('seydam.studioPolicy.' + ST.cur?.meta.id) || 'edits'; }
  function loadCM() {
    if (window.CM) return Promise.resolve();
    return ST.cmLoading ||= new Promise((res, rej) => { const s = document.createElement('script'); s.src = '/ui/codemirror.js'; s.onload = res; s.onerror = rej; document.head.append(s); });
  }

  // ── entrée / sortie du mode ──
  async function enter() {
    $('#studio').hidden = false;
    if (S.conv?.studio && S.conv.workspace?.path && S.conv.workspace.path !== P()) return openProject(S.conv.workspace.path, { keepConv: true });
    if (ST.cur) { mountChat(); return; }
    if (ST.solo && $('#stSoloBody')) return;  // design autonome ouvert : la toile reste en place
    renderHome();
    ST.profile = ST.profile || await api('/api/profile').catch(() => null);
    if (!ST.cur) renderHome();
  }
  function leave() {
    $('#studio').hidden = true;
    const main = $('.main'); if ($('#chat').parentElement !== main) main.append($('#chat'));
    stopPoll();
    ST.cur = null; renderConvs();
  }
  /** la conversation est abritée hors du Studio avant tout nouvel affichage : sinon elle serait effacée avec lui */
  function abriterChat() { const c = $('#chat'); if ($('#studio').contains(c)) $('.main').append(c); }
  function mountChat() { const slot = $('#stChat'); if (slot && $('#chat').parentElement !== slot) slot.append($('#chat')); placeholder(); }
  const isFree = () => ST.cur?.meta?.mode === 'libre';  // « Libre » : on décrit et on itère, sans étapes imposées
  function placeholder() { if (S.mode === 'studio' && ST.cur) $('#input').placeholder = isFree() ? tr('Décris ce que tu veux, ou ce qu\'il faut changer…') : tr(HINT[ST.cur.meta.step] || 'Écris à Seydam…'); }

  // ── accueil : ta machine + nouveau projet ──
  function machineHTML(p) {
    if (!p) return `<div class="st-card"><p class="muted"><span class="spin"></span> ${tr('Analyse de ta machine…')}</p></div>`;
    const m = p.machine;
    const works = p.works.map((w) => `<li class="w-${(VERDICT[w.verdict] || VERDICT.unknown)[0]}"><i></i><span>${esc(tr(w.label))}</span><b>${esc(tr(w.time))}</b></li>`).join('');
    const roles = Object.entries({ general: tr('Discussion'), reasoning: tr('Réflexion'), code: tr('Code'), vision: tr('Images') })
      .map(([k, l]) => k === 'vision' && (!p.roles[k] || p.roles[k].fallback) ? `<span class="chip">${l} : <b>${tr('aucun modèle')}</b></span>`
        : p.roles[k] ? `<span class="chip">${l} : <b>${esc(p.roles[k].name)}</b>${p.roles[k].fallback ? ` <small>(${tr('polyvalent')})</small>` : ''}</span>` : '').join('');
    const tools = p.toolchains.map((t) => `<span class="tool ${t.available ? 'on' : ''}" title="${esc(t.version || tr('non installé'))}">${t.available ? icon('check') : ''}${esc(t.name)}</span>`).join('');
    return `<section class="st-card st-machine">
      <div class="st-card-h">${icon('cpu')}<div><h3>${tr('Ta machine')}</h3><small>${esc([m.gpu && `${m.gpu} · ${I18N.size(m.vram * 1e9)}`, tr('{size} de RAM', { size: I18N.size(m.ram * 1e9) }), tr('{size} libres', { size: I18N.size(m.disk * 1e9) })].filter(Boolean).join(' · '))}</small></div>
        <span class="tier tier-${p.tier}">${esc(tr(p.tierName))}</span></div>
      <p class="st-tier-txt">${esc(tr(p.tierText))}</p>
      <div class="tier-bar">${p.tiers.map((t) => `<span class="${t.id === p.tier ? 'on' : ''}">${esc(tr(t.name))}</span>`).join('')}</div>
      <h4>${tr('Ce que tu peux faire, et en combien de temps')}</h4><ul class="works">${works}</ul>
      <h4>${tr('Modèles attribués')}</h4><div class="roles">${roles}</div>
      <h4>${tr('Outils de développement installés sur cet ordinateur')}</h4><div class="tools">${tools}</div>
      <p class="fine">${tr('Durées estimées à partir des vitesses mesurées sur cette machine. Outils vérifiés dans le PATH uniquement.')}</p></section>`;
  }
  const ESP = 'seydam.studioEspace', FACON = 'seydam.studioFacon';
  const avecDesign = () => window.Fonctions?.active('design') ?? true;
  const permis = (k) => window.Fonctions?.active(k) ?? true;
  const MEDIA = 'seydam-studio-media';   // dans « Image et vidéo » : images ou vidéo
  const avecImages = () => (!!window.Images && permis('images')) || (!!window.Video && permis('video'));
  const media = () => (!permis('images') || (localStorage.getItem(MEDIA) === 'video' && permis('video')) ? 'video' : 'images');
  const mediaHTML = () => `${permis('images') && permis('video') ? `<div class="im-quoi" role="group" aria-label="${tr('Image et vidéo')}">${[['images', 'image', nt('Images')], ['video', 'film', nt('Vidéo')]].map(([k, ic, l]) => `<button type="button" data-media="${k}" aria-pressed="${media() === k}">${icon(ic)}${tr(l)}</button>`).join('')}</div>` : ''}${media() === 'video' ? Video.html() : Images.html()}`;
  const espace = () => { const e = localStorage.getItem(ESP); return (e === 'design' && avecDesign()) || (e === 'images' && avecImages()) || (e === 'projets' && window.Projets) || (e === 'labo' && avecLabo()) ? e : 'code'; };   // Code, Design et Images : des espaces séparés
  const avecLabo = () => !!window.Labo && permis('labo');
  const facon = () => (localStorage.getItem(FACON) === 'projet' ? 'projet' : 'libre');
  /** ce qui est déjà saisi survit à un nouvel affichage (analyse de la machine terminée, changement de langue…) */
  function garder(faire) {
    const box = $('#studio'), v = [...box.querySelectorAll('input[id], textarea[id], select[id]')].map((x) => [x.id, x.value]), type = $('input[name=npType]:checked')?.value, foc = document.activeElement?.id;
    faire();
    for (const [id, val] of v) { const x = document.getElementById(id); if (x && val && box.contains(x) && (x.tagName !== 'SELECT' || [...x.options].some((o) => o.value === val))) x.value = val; }
    const r = type && $(`input[name=npType][value="${type}"]`); if (r) r.checked = true;
    if (foc && box.contains(document.getElementById(foc))) document.getElementById(foc).focus({ preventScroll: true });
  }
  const renderHome = () => garder(dessinerAccueil);
  function dessinerAccueil() {
    abriterChat();
    const esp = espace(), box = $('#studio');
    box.className = 'studio home';
    box.innerHTML = `<div class="st-home"><header class="st-accueil"><h1>${tr('Studio')}</h1>
        ${avecDesign() || avecImages() || window.Projets ? `<div class="st-espaces" role="group" aria-label="${tr('Espace du Studio')}">${[['code', 'code', nt('Code')], ['design', 'pencil', nt('Design')], ['images', 'image', nt('Image et vidéo')], ['labo', 'flask', nt('Laboratoire')], ['projets', 'folder', nt('Projets')]].filter(([k]) => k === 'code' || (k === 'labo' ? avecLabo() : k === 'projets' ? window.Projets : k === 'design' ? avecDesign() : avecImages())).map(([k, ic, l]) => `<button type="button" data-espace="${k}" aria-pressed="${esp === k}">${icon(ic)}<span>${tr(l)}</span></button>`).join('')}</div>` : ''}</header>
      ${esp === 'design' ? `<div class="st-cols" id="stDesigns">${solosHTML()}</div>` : esp === 'images' ? mediaHTML() : esp === 'projets' ? '<div id="stProjets"></div>' : esp === 'labo' ? '<div id="stLabo"></div>' : codeHTML()}</div>`;
    if (esp === 'design') loadSolos(); else if (esp === 'images') (media() === 'video' ? Video : Images).monter(); else if (esp === 'projets') Projets.monter($('#stProjets')); else if (esp === 'labo') Paillasses.monter($('#stLabo')); else recentsCommuns();
  }
  /** Les projets récents viennent de la liste commune à tous les appareils de la personne. */
  async function recentsCommuns() {
    if (!window.Projets || Date.now() - (ST.recentsLus || 0) < 5000) return;
    ST.recentsLus = Date.now();
    try {
      const l = (await Projets.charger()).filter((p) => !p.absent && !p.archive).slice(0, 6).map((p) => ({ path: p.path, name: p.nom, type: p.type })), avant = JSON.stringify(recent());
      if (JSON.stringify(l) === avant) return;
      localStorage.setItem('seydam.projects', JSON.stringify(l));
      if ($('#npIdea')?.isConnected && $('#studio').classList.contains('home')) renderHome();
    } catch { /* hors ligne : la liste de ce navigateur reste */ }
  }
  function codeHTML() {
    const p = ST.profile, rec = recent(), libre = facon() === 'libre';
    const verdictOf = (t) => { const w = p?.works.find((x) => x.id === TYPE_WORK[t]); return w ? VERDICT[w.verdict] || VERDICT.unknown : null; };
    return `<div class="st-cols">
        <section class="st-card st-new"><div class="np-modes np-haut" role="radiogroup" aria-label="${tr('Façon de travailler')}">
            <label class="np-mode"><input type="radio" name="npMode" value="libre" ${libre ? 'checked' : ''}><span><b>${icon('chat')} ${tr('Libre')}</b><small>${tr('Une conversation : tu décris, Seydam construit tout de suite.')}</small></span></label>
            <label class="np-mode"><input type="radio" name="npMode" value="projet" ${libre ? '' : 'checked'}><span><b>${icon('flag')} ${tr('Projet')}</b><small>${tr('Étapes guidées : brief, cahier des charges, maquettes, plan, livrables.')}</small></span></label></div>
          <label class="fld"><span>${tr('Que veux-tu créer ?')}</span><textarea id="npIdea" rows="${libre ? 5 : 4}" placeholder="${tr('Décris librement ce que tu veux créer : à quoi ça sert, pour qui, ce qui compte le plus…')}"></textarea></label>
          <label class="fld"><span>${tr('Dossier du projet')} ${libre ? `<small>(${tr('facultatif')})</small>` : ''}</span><div class="row2"><input id="npPath" placeholder="${esc(libre ? tr('Créé automatiquement') : tr('ex. {path} (dossier vide de préférence)', { path: 'C:\\Users\\toi\\Projets\\mon-jeu' }))}"><button type="button" class="btn" id="npPick">${icon('folder')} ${tr('Choisir…')}</button></div></label>
          ${libre ? `<p class="fine">${tr('Sans choix de ta part, Seydam crée un dossier dans {path}.', { path: `<code>${esc(S.status?.projets || 'Seydam')}</code>` })}</p>` : ''}
          ${libre ? '' : `<label class="fld"><span>${tr('Nom')}</span><input id="npName" placeholder="${tr('ex. Fruit Ninja des montagnes')}"></label>
          <div class="fld"><span>${tr('Type de projet')}</span><div class="types">${Object.entries(STUDIO_TYPES).map(([k, l], i) => { const v = verdictOf(k);
            return `<label class="type"><input type="radio" name="npType" value="${k}" ${i === 0 ? 'checked' : ''}><span>${icon(TYPE_ICON[k])}<b>${tr(l)}</b>${v ? `<small class="v-${v[0]}">${tr(v[1])}</small>` : ''}</span></label>`; }).join('')}</div></div>
          <div class="fld two"><label><span>${tr('Ton niveau')}</span><select id="npLevel"><option value="debutant">${tr('Débutant — explique-moi tout')}</option><option value="confirme">${tr('Confirmé — va droit au but')}</option></select></label>
            <label><span>${tr('Langage ou framework')} <small>(${tr('facultatif')})</small></span><input id="npLang" list="npLangList" placeholder="${tr('Laisse vide : Seydam te proposera les plus adaptés')}" autocomplete="off">
              <datalist id="npLangList">${LANG_SUGGEST.map((v) => `<option value="${esc(v)}">`).join('')}</datalist></label></div>
          <p class="fine">${tr('Rien ne sera codé avant que le cahier des charges soit validé.')}</p>`}
          <div class="st-new-foot"><button type="button" class="btn primary big" id="npCreate">${icon(libre ? 'send' : 'flag')} ${libre ? tr('Commencer') : tr('Créer le projet et commencer')}</button></div>
        </section>
        <div class="st-side"><section class="st-card"><div class="st-card-h">${icon('folder')}<div><h3>${tr('Projets')}</h3><small>${tr('Rouvrir un projet, ou faire entrer un dossier existant dans le Studio')}</small></div></div>
            ${rec.map((r) => `<button type="button" class="recent-row" data-open="${esc(r.path)}">${icon(TYPE_ICON[r.type] || 'folder')}<span><b>${esc(r.name)}</b><small>${esc(r.path)}</small></span></button>`).join('') || `<p class="muted fine">${tr("Aucun projet pour l'instant.")}</p>`}
            <div class="row2"><input id="opPath" aria-label="${tr("Chemin d'un projet ou d'un dossier existant")}" placeholder="${tr("Chemin d'un projet ou d'un dossier existant")}"><button type="button" class="btn" id="opGo">${tr('Ouvrir')}</button></div></section>
          <details class="st-machine-pli"><summary>${icon('cpu')}<span>${tr('Ta machine')}${p ? ` · <small>${esc(tr(p.tierName))}</small>` : ''}</span><span class="chev">${icon('chevron')}</span></summary>${machineHTML(p)}</details></div>
      </div>`;
  }

  // ── designs autonomes : affiche, logo, maquette… sans projet, ou liés à un projet dont ils deviennent le front-end ──
  async function loadSolos() {
    if (window.Fonctions?.active('design') === false) return;
    try {
      const [l, m] = await Promise.all([api('/api/design/solo/list', { json: {} }), ST.dmeta || api('/api/design/meta')]);
      ST.solos = l.designs; ST.dmeta = m;
    } catch { ST.solos ||= []; }
    const box = $('#stDesigns'); if (box && !ST.cur && !ST.solo) garder(() => { box.innerHTML = solosHTML(); });
  }
  function solosHTML() {
    const L = ST.solos, M = ST.dmeta;
    const cats = M ? [...new Set(M.presets.map((p) => p.cat))] : [];
    const presets = `<option value="auto" selected>${tr('Laisser Seydam choisir')}</option>` + cats.map((c) => `<optgroup label="${esc(tr(c))}">${M.presets.filter((p) => p.cat === c).map((p) => `<option value="${p.id}">${esc(tr(p.label))} · ${p.w} × ${p.h}</option>`).join('')}</optgroup>`).join('');
    const row = (d) => `<div class="sd-row"><button type="button" class="recent-row" data-solo="${esc(d.id)}">${icon(d.project ? 'link' : 'pencil')}<span><b>${esc(d.name)}</b>
      <small>${d.project ? (d.broken ? tr('Projet lié introuvable') : tr('Front-end de « {name} »', { name: esc(d.projectName || '') })) : tr('Design autonome')} · ${d.mode === 'libre' ? tr('Libre') : tr('Projet')} · ${tr('{n} cadres', { n: d.frames })}</small></span></button>
      <button type="button" class="icon-btn" data-solo-del="${esc(d.id)}" title="${tr('Mettre à la corbeille')}">${icon('trash')}</button></div>`;
    return `<section class="st-card"><div class="st-card-h">${icon('sparkles')}<div><h3>${tr('Nouveau design')}</h3><small>${tr('Affiche, logo, maquette, carte, diapositive… sans projet. Tu pourras le lier à un projet pour en faire le front-end.')}</small></div></div>
      <div class="sd-new"><input id="sdName" placeholder="${tr('ex. Page d\'accueil, Logo, Affiche du concert')}" aria-label="${tr('Nom')}">
        <select id="sdPreset" aria-label="${tr('Format')}">${presets}</select>
        <select id="sdMode" aria-label="${tr('Façon de travailler')}"><option value="libre">${tr('Libre')}</option><option value="projet">${tr('Projet')}</option></select>
        <button type="button" class="btn primary" id="sdCreate" ${M ? '' : 'disabled'}>${icon('sparkles')} ${tr('Créer le design')}</button></div></section>
      <section class="st-card st-designs"><div class="st-card-h">${icon('pencil')}<div><h3>${tr('Designs')}</h3></div></div>
      ${L === null ? `<p class="muted fine"><span class="spin"></span> ${tr('Chargement…')}</p>` : L.map(row).join('') || `<p class="muted fine">${tr('Aucun design pour l\'instant.')}</p>`}</section>`;
  }
  async function createSolo() {
    const btn = $('#sdCreate'); btn.disabled = true;
    try {
      const r = await api('/api/design/solo/create', { json: { name: $('#sdName').value.trim() || tr('Design'), preset: $('#sdPreset').value, mode: $('#sdMode').value } });
      openSolo(r.solo);
    } catch (e) { toast(e.message, { error: true }); btn.disabled = false; }
  }
  function openSolo(d) {
    if (!d) return;
    if (window.Design?.mounted) Design.unmount();
    ST.solo = d;
    abriterChat(); $('#studio').className = 'studio solo';
    $('#studio').innerHTML = `<div class="st-top st-solo-top" id="stSoloTop"></div><div class="st-solo-body st-pbody" id="stSoloBody"></div>`;
    renderSoloTop();
    Design.mount($('#stSoloBody'), { design: d.id, file: d.file, solo: d, path: d.project && !d.broken ? d.project : null, meta: { mode: d.mode },
      onBack: soloHome, onLink: linkMenu, onSolo: (s) => { ST.solo = s; renderSoloTop(); } });
  }
  function soloHome() { window.Design?.flush?.(); window.Design?.unmount(); ST.solo = null; renderHome(); }
  function renderSoloTop() {
    const d = ST.solo, top = $('#stSoloTop'); if (!d || !top) return;
    const status = d.project ? (d.broken ? `<span class="chip warn">${tr('Projet lié introuvable')}</span>` : `<span class="chip">${icon('link')} ${tr('Front-end de « {name} »', { name: esc(d.projectName || '') })}</span>`)
      : `<span class="chip">${tr('Design autonome')}</span>`;
    top.innerHTML = `<button type="button" class="st-home-btn icon-btn" id="sdHome" title="${tr('Accueil du Studio')}">${icon('folder')}</button>
      <div class="st-proj"><b>${esc(d.name)}</b><small>${tr('Design')}</small></div>${status}
      <span class="spacer"></span>
      <div class="st-act">${d.project && !d.broken ? `<button type="button" class="btn" id="sdOpenProj">${icon('external')} ${tr('Ouvrir le projet')}</button>` : ''}
        <button type="button" class="btn" id="sdLink">${icon('link')} ${d.project ? tr('Changer de projet') : tr('Lier à un projet…')}</button>
        ${d.project ? `<button type="button" class="btn" id="sdUnlink">${tr('Délier')}</button>` : ''}</div>`;
  }
  function linkMenu() {
    $('#sdMenu')?.remove();
    const rec = recent(), m = document.createElement('div'); m.className = 'st-link-menu'; m.id = 'sdMenu';
    m.innerHTML = `<b>${tr('Lier à un projet')}</b>
      <p class="fine muted">${tr('Le design reste ici, à un seul endroit. Le projet le voit dans son onglet Design et « Transformer en code » écrit dans ce projet.')}</p>
      ${rec.length ? `<label class="fld"><span>${tr('Projets récents')}</span><select id="sdLinkRec"><option value="">—</option>${rec.map((r) => `<option value="${esc(r.path)}">${esc(r.name)} · ${esc(r.path)}</option>`).join('')}</select></label>` : ''}
      <label class="fld"><span>${tr('Dossier du projet')}</span><input id="sdLinkPath" placeholder="${esc(tr('Chemin d\'un projet, ou d\'un dossier où en créer un'))}"></label>
      <div class="row2"><button type="button" class="btn primary" id="sdLinkGo">${icon('link')} ${tr('Lier')}</button><button type="button" class="btn" id="sdLinkCancel">${tr('Annuler')}</button></div>`;
    const b = $('#sdLink')?.getBoundingClientRect();
    if (b) Object.assign(m.style, { top: b.bottom + 6 + 'px', right: Math.max(8, innerWidth - b.right) + 'px' });
    document.body.append(m); $('#sdLinkPath').focus();
  }
  async function doLink(project) {
    const d = ST.solo; if (!d) return;
    try {
      let create = false;
      if (project) {
        const st = await api('/api/studio/open', { json: { path: project } });
        if (st.project === null) {
          if (!confirm(tr('Ce dossier n\'est pas encore un projet du Studio. Y créer un projet dont ce design sera le front-end ?'))) return;
          create = true;
        }
      }
      const r = await api('/api/design/solo/link', { json: { design: d.id, project, create, name: d.name } });
      $('#sdMenu')?.remove();
      ST.solo = r.solo; renderSoloTop();
      Design.update({ path: r.solo.project && !r.solo.broken ? r.solo.project : null, solo: r.solo });
      if (r.solo.project) { const pm = await api('/api/studio/open', { json: { path: r.solo.project } }).catch(() => null); if (pm?.meta) remember(pm); }
      toast(project ? tr('Design lié au projet « {name} ».', { name: r.solo.projectName || '' }) : tr('Design délié : il reste dans tes designs autonomes.'));
    } catch (e) { toast(e.message, { error: true }); }
  }
  async function pickInto(input) {
    try { const p = await Telephone.choisirDossier(input.value); if (p) input.value = p; } catch (e) { toast(e.message, { error: true }); }
  }
  async function create() {
    const path = $('#npPath').value.trim(), idea = $('#npIdea').value.trim(), mode = facon(), libre = mode === 'libre';
    if (!path && !libre) return toast(tr('Choisis un dossier pour le projet.'), { error: true });
    if (!idea) return toast(tr('Décris ton idée en quelques phrases.'), { error: true });
    const btn = $('#npCreate'); btn.disabled = true;
    try {
      let st = await api('/api/studio/create', { json: libre ? { path, idea, mode } : { path, name: $('#npName').value.trim(), type: $('input[name=npType]:checked').value, level: $('#npLevel').value, idea, mode } });
      if ($('#npLang')?.value.trim()) st = await api('/api/studio/meta', { json: { path: st.path, fields: { preferred: $('#npLang').value.trim() } } });
      await openProject(st.path, { state: st, newConv: true });
      kickoff(libre ? idea : tr('Voici mon idée :') + `\n\n${idea}`);
    } catch (e) { toast(e.message, { error: true }); } finally { btn.disabled = false; }
  }
  async function openPath(path) {
    try {
      const st = await api('/api/studio/open', { json: { path } });
      if (st.project === null) {  // dossier sans projet : on prépare la création
        localStorage.setItem(ESP, 'code'); renderHome(); $('#npPath').value = st.path; if ($('#npName')) $('#npName').value = st.name;
        toast(st.empty ? tr('Dossier vide : décris ton idée pour créer le projet.') : tr('Ce dossier contient déjà des fichiers : Seydam les analysera avant toute modification.'), { ms: 6000 });
        $('#npIdea').focus(); return;
      }
      await openProject(st.path, { state: st });
    } catch (e) { toast(e.message, { error: true }); }
  }

  // ── projet ouvert ──
  async function openProject(path, { state = null, keepConv = false, newConv = false } = {}) {
    const st = state || await api('/api/studio/open', { json: { path } });
    if (ST.solo) { window.Design?.flush?.(); window.Design?.unmount(); ST.solo = null; }
    ST.cur = st; ST.errors = []; ST.file = null; ST.mock = null; ST.tab = st.preview ? 'preview' : st.meta.mode === 'libre' ? 'code' : 'docs';
    ST.gauche = st.meta.mode !== 'libre'; ST.panneau = st.meta.mode !== 'libre' || !!st.preview; ST.panneauFerme = false;
    remember(st);
    abriterChat(); $('#studio').className = 'studio project'; disposer();
    $('#studio').innerHTML = `<div class="st-top" id="stTop"></div><div class="st-body"><aside class="st-left" id="stLeft"></aside>
      <div class="st-chat" id="stChat"></div><section class="st-panel"><nav class="st-tabs" id="stTabs"></nav><div class="st-pbody" id="stPanel"></div></section></div>`;
    mountChat();
    renderTop(); renderLeft(); renderPanel(); loadTree();
    if (!keepConv) {
      S.conv = null;
      if (!newConv) {
        const convs = await api('/api/conversations').catch(() => []);
        const last = convs.filter((c) => c.studio === st.meta.id).sort((a, b) => b.updated - a.updated)[0];
        if (last) { await openConv(last.id); mountChat(); }
      }
      renderMessages();
    }
    renderConvs(); placeholder();
    if (st.running) pollOut();
  }
  /** colonnes visibles : les détails et le résultat s'ouvrent et se ferment */
  function disposer() { const c = $('#studio').classList; c.toggle('sans-gauche', !ST.gauche); c.toggle('sans-panneau', !ST.panneau); }
  function montrer(tab) { if (tab) ST.tab = tab; ST.panneau = true; disposer(); renderTop(); renderPanel(); }
  async function refresh() {
    if (!ST.cur) return;
    try { ST.cur = await api('/api/studio/open', { json: { path: P() } }); } catch { return; }
    if (isFree() && !ST.panneau && !ST.panneauFerme && (ST.cur.preview || ST.aChange)) { ST.tab = ST.cur.preview ? 'preview' : 'code'; ST.panneau = $('#studio').clientWidth > 700; disposer(); }  // le résultat apparaît dès qu'il existe
    ST.aChange = false;
    renderTop(); renderLeft(); if (ST.tab !== 'code') renderPanel(); placeholder();
  }
  function renderTop() {
    const st = ST.cur, m = st.meta, cur = m.step;
    renderEquipe();
    const items = st.steps.map((s, i) => {
      const cls = s.id === cur ? 'cur' : m.review?.includes(s.id) ? 'review' : m.done.includes(s.id) ? 'done' : 'todo';
      const mark = cls === 'done' ? icon('check') : cls === 'review' ? '!' : i + 1;
      return `<li class="${cls}"><button type="button" data-step="${s.id}" title="${esc(tr(s.goal))}${cls === 'done' || cls === 'review' ? ' — ' + tr('cliquer pour revenir à cette étape') : ''}"><i>${mark}</i><span>${esc(tr(s.name))}</span></button></li>`;
    }).join('');
    const finished = cur === 'livraison' && m.done.includes('livraison');
    const free = isFree();
    $('#stTop').innerHTML = `<button type="button" class="st-home-btn icon-btn" id="stHome" title="${tr('Tous les projets')}">${icon('folder')}</button>
      <div class="st-proj"><b>${esc(m.name)}</b><small${free ? ` title="${esc(st.path)}"` : ''}>${free ? esc(st.path) : `${esc(tr(st.types[m.type] || m.type))} · ${esc(tr(st.levels[m.level] || ''))}`}${m.stack?.language ? ' · ' + esc(m.stack.language) : ''}</small></div>
      ${free ? '<span class="spacer"></span>' : `<ol class="st-steps">${items}</ol>`}
      <div class="st-act">${st.estimate?.seconds ? `<span class="chip" title="${tr('Estimation sur ta machine, tâches restantes ({model})', { model: esc(st.estimate.model || '') })}">${icon('clock')} ${esc(st.estimate.text)}</span>` : ''}
        ${free ? `<button type="button" class="btn sm" id="stGauche" aria-pressed="${ST.gauche}">${icon('sidebar')} <span>${tr('Détails')}</span></button><button type="button" class="btn sm" id="stPanneau" aria-pressed="${ST.panneau}">${icon('eye')} <span>${tr('Résultat')}</span></button>`
          : `<button type="button" class="btn ghost sm" data-st-mode="libre" title="${esc(tr('Quitter les étapes et continuer en simple conversation'))}">${icon('chat')} <span>${tr('Passer en libre')}</span></button>`}
        ${free ? '' : finished ? `<span class="chip ok">${tr('Projet livré')}</span>` : `<button type="button" class="btn primary" id="stValidate" title="${tr('Valide l\'étape « {step} » et passe à la suivante', { step: esc(stepName(cur)) })}">${icon('check')} ${tr("Valider l'étape")}</button>`}</div>`;
  }
  function renderLeft() {
    const st = ST.cur, tasks = st.tasks;
    const pol = policy();
    const taskHTML = tasks.length ? `<section class="st-sec"><h4>${tr('Tâches')} <small>${tasks.filter((t) => t.done).length}/${tasks.length}</small></h4>
      <div class="tasks">${tasks.map((t) => `<div class="task ${t.done ? 'done' : ''} p-${t.priority.replace(' ', '-')}" title="${esc(t.criterion ? tr('Critère : {text}', { text: t.criterion }) : '')}">
        <span class="tk">${t.done ? icon('check') : ''}</span><span class="tt"><b>${esc(t.id)}</b> ${esc(t.title)}</span>
        ${!t.done && st.meta.step === 'construction' ? `<button type="button" class="icon-btn" data-task="${esc(t.id)}" title="${tr('Réaliser cette tâche')}">${icon('play')}</button>` : ''}</div>`).join('')}</div></section>` : '';
    const files = ST.tree.filter((f) => !f.dir).slice(0, 400);
    $('#stLeft').innerHTML = `${taskHTML}
      <section class="st-sec"><h4>${tr('Fichiers')} <button type="button" class="icon-btn" id="stTreeRefresh" title="${tr('Actualiser')}">${icon('refresh')}</button></h4>
        <div class="files">${files.map((f) => `<button type="button" class="file ${ST.file?.name === f.path ? 'on' : ''}" data-file="${esc(f.path)}" title="${esc(f.path)}">${icon('file')}<span>${esc(f.path)}</span></button>`).join('') || `<p class="muted fine">${tr("Aucun fichier pour l'instant.")}</p>`}</div></section>
      <section class="st-sec"><h4>${tr('Points de restauration')}</h4>${st.git ? (st.checkpoints.map((c, i) => `<div class="cp"><span><b>${esc(c.message)}</b><small>${ago(c.ts)}</small></span>${i ? `<button type="button" class="btn ghost sm" data-restore="${esc(c.id)}">${tr('Revenir')}</button>` : `<small class="muted">${tr('actuel')}</small>`}</div>`).join('') || `<p class="muted fine">${tr('Créés à chaque étape validée et à chaque tâche terminée.')}</p>`)
        : `<p class="muted fine">${tr('Installe Git pour avoir des points de restauration.')}</p>`}</section>
      <section class="st-sec"><h4>${tr('Autorisations')}</h4><select id="stPolicy">
        <option value="ask" ${pol === 'ask' ? 'selected' : ''}>${tr('Demander avant chaque modification')}</option>
        <option value="edits" ${pol === 'edits' ? 'selected' : ''}>${tr('Modifications libres, commandes sur accord')}</option>
        <option value="all" ${pol === 'all' ? 'selected' : ''}>${tr('Tout autoriser')}</option></select>
        <p class="fine">${isFree() ? tr('Mode libre : Seydam peut modifier tous les fichiers du projet (sauvegardes et points de restauration conservés).') : tr('Avant la construction, Seydam ne peut écrire que les documents du projet.')}</p></section>`;
  }

  // ── panneau de droite ──
  const TABS = [['preview', 'eye', nt('Aperçu')], ['nav', 'globe', nt('Navigateur')], ['android', 'phone', nt('Téléphone')], ['code', 'code', nt('Code')], ['design', 'pencil', nt('Design')], ['docs', 'book', nt('Documents')], ['output', 'terminal', nt('Sortie')]];
  function renderTabs() {
    $('#stTabs').innerHTML = TABS.filter(([k]) => (k !== 'nav' || (window.Fonctions?.active('navigateur') ?? true)) && (k !== 'android' || !!window.Android?.actif()) && (k !== 'design' || (avecDesign() && (ST.cur.designs || ST.tab === 'design'))) && (k !== 'docs' || !isFree() || Object.values(ST.cur.docs).some(Boolean))).map(([k, ic, l]) => `<button type="button" data-tab="${k}" title="${tr(l)}" aria-label="${tr(l)}" class="${ST.tab === k ? 'on' : ''}">${icon(ic)}<span>${tr(l)}</span>${k === 'preview' && ST.errors.length ? `<em>${ST.errors.length}</em>` : ''}${k === 'output' && ST.out?.running ? '<em class="live"></em>' : ''}</button>`).join('');
  }
  function pvBarHTML() {
    const st = ST.cur, mocks = st.mockups || [];
    return `<div class="pv-bar"><div class="seg">${[['desktop', 'monitor'], ['tablet', 'tablet'], ['phone', 'phone']].map(([d, ic]) => `<button type="button" data-device="${d}" class="${ST.device === d ? 'on' : ''}" title="${d === 'desktop' ? tr('Ordinateur') : d === 'tablet' ? tr('Tablette') : tr('Téléphone')}">${icon(ic)}</button>`).join('')}</div>
        ${mocks.length ? `<select id="pvMock"><option value="">${st.preview ? tr('Application') : tr('Choisir une maquette')}</option>${mocks.map((m) => `<option ${ST.mock === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}</select>` : ''}
        <span class="spacer"></span>
        ${ST.errors.length ? `<button type="button" class="btn danger sm" id="pvFix" title="${esc(ST.errors.slice(-3).join('\n'))}">${icon('bug')} ${ST.errors.length} erreur${ST.errors.length > 1 ? 's' : ''} · Corriger</button>` : ''}
        <button type="button" class="icon-btn" id="pvReload" title="Recharger">${icon('refresh')}</button>
        <button type="button" class="icon-btn" id="pvOpen" title="${tr('Ouvrir dans un onglet')}">${icon('external')}</button></div>`;
  }
  function renderPanel() {
    renderTabs();
    const B = $('#stPanel'), st = ST.cur;
    if (ST.tab !== 'code' && ST.editor) { ST.editor.destroy(); ST.editor = null; }
    if (ST.tab !== 'code' && $('#stIde')) { window.IDE.unmount(); $('#studio').classList.remove('ide-wide'); }
    if (ST.tab !== 'nav' && window.Navigateur?.monte) Navigateur.unmount();
    if (ST.tab !== 'android' && window.Android?.monte) Android.unmount();
    if (ST.tab === 'android') { if (!B.querySelector(':scope > .an')) { B.innerHTML = ''; Android.mount(B, { projet: () => ({ path: P(), url: ST.out?.running ? ST.out.url : '' }), corriger: (t) => kickoff(tr("L'application s'est arrêtée dans le téléphone Android. Corrige le problème :") + `\n\n\`\`\`\n${t}\n\`\`\``) }); } return; }
    if (ST.tab === 'nav') { if (!B.querySelector(':scope > .nv')) { B.innerHTML = ''; Navigateur.mount(B); } return; }
    if (ST.tab !== 'design' && window.Design?.mounted) Design.unmount();  // espace Design (design.js)
    if (ST.tab === 'design' && window.Design) { if (Design.mounted && Design.root === P() && B.querySelector('#dz')) Design.update({ meta: st.meta }); else Design.mount(B, { path: P(), meta: st.meta, onWide: (on) => $('#studio').classList.toggle('design-wide', on) }); return; }
    if (ST.tab === 'preview') {
      const url = ST.mock ? null : st.preview;
      B.innerHTML = `${pvBarHTML()}
        <div class="pv-stage d-${ST.device}" id="pvStage">${url || ST.mock ? `<iframe id="pvFrame" title="${tr('Aperçu')}" sandbox="allow-scripts allow-same-origin allow-forms allow-modals allow-pointer-lock allow-popups"></iframe>`
          : `<div class="pv-empty">${icon('eye')}<p>${st.meta.stack?.preview === 'run' ? tr("Lance ce projet depuis l'onglet <b>Sortie</b> : s'il a une page web, elle s'ouvre dans <b>Navigateur</b>.") : tr("L'aperçu apparaît dès qu'il y a quelque chose à montrer : maquettes (étape 4) ou page du projet.")}</p></div>`}</div>`;
      if (ST.mock) api('/api/studio/mockup', { json: { path: P(), file: ST.mock } }).then((r) => { const f = $('#pvFrame'); if (f) f.src = r.url; });
      else if (url) $('#pvFrame').src = url;
    } else if (ST.tab === 'code' && window.IDE) { // éditeur intégré (Monaco) : explorateur, recherche, Git, exécution
      if (!($('#stIde') && IDE.mounted && IDE.root === P())) {
        B.innerHTML = '<div class="st-ide" id="stIde"></div>';
        IDE.mount($('#stIde'), { root: P(), ctx: 'studio', title: st.meta.name, onWide: (on) => $('#studio').classList.toggle('ide-wide', on) });
      }
    } else if (ST.tab === 'code') {
      B.innerHTML = `<div class="ed-bar"><span class="ed-name">${ST.file ? `${icon('file')}<b>${esc(ST.file.name)}</b>${ST.file.dirty ? `<i class="dirty" title="${tr('Modifié, non enregistré')}"></i>` : ''}` : `<span class="muted">${tr('Choisis un fichier à gauche')}</span>`}</span>
        <span class="spacer"></span>${ST.file ? `<button type="button" class="btn sm" id="edSave" ${ST.file.dirty ? '' : 'disabled'}>${icon('save')} ${tr('Enregistrer')} <kbd>${tr('Ctrl')} S</kbd></button>` : ''}</div><div class="ed-host" id="edHost"></div>`;
      if (ST.file) mountEditor();
    } else if (ST.tab === 'docs') {
      const docs = Object.entries(st.docs).filter(([, v]) => v).map(([k]) => k);
      if (!docs.includes(ST.doc)) ST.doc = docs[0];
      B.innerHTML = `<div class="doc-bar">${docs.map((d) => `<button type="button" data-doc="${esc(d)}" class="${ST.doc === d ? 'on' : ''}">${esc(d)}</button>`).join('') || `<span class="muted">${tr('Les documents du projet (cahier des charges, technique, plan…) apparaîtront ici.')}</span>`}
        <span class="spacer"></span>${ST.doc ? `<button type="button" class="btn ghost sm" data-edit="${esc(ST.doc)}">${icon('pencil')} ${tr('Modifier')}</button>` : ''}</div><div class="doc-body md" id="docBody"></div>`;
      if (ST.doc) api('/api/studio/file', { json: { path: P(), file: ST.doc } }).then((r) => { const el = $('#docBody'); if (el) el.innerHTML = md(r.content); }).catch(() => {});
    } else if (ST.tab === 'output') {
      const o = ST.out || {}, run = st.meta.stack?.run || '';
      B.innerHTML = `<div class="out-bar"><input id="outCmd" value="${esc(o.command || run)}" placeholder="${tr("Commande de lancement (choisie à l'étape Technique)")}">
        ${o.running ? `<button type="button" class="btn sm" id="outStop">${icon('stop')} ${tr('Arrêter')}</button>` : `<button type="button" class="btn primary sm" id="outRun">${icon('play')} ${tr('Lancer')}</button>`}
        ${o.code ? `<button type="button" class="btn danger sm" id="outFix">${icon('bug')} ${tr('Corriger')}</button>` : ''}</div>
        <pre class="out" id="outPre">${esc((o.lines || []).join('\n')) || `<span class="muted">${tr("La sortie du programme s'affiche ici.")}</span>`}${o.running === false && o.code !== undefined && o.code !== null ? `\n<span class="${o.code ? 'bad' : 'good'}">— ${tr('terminé, code {code}', { code: o.code })}</span>` : ''}</pre>`;
      const pre = $('#outPre'); pre.scrollTop = pre.scrollHeight;
    }
  }
  async function openFile(name) {
    if (window.IDE) { ST.tab = 'code'; renderPanel(); return IDE.openFile(name); }
    if (ST.file?.dirty && !confirm(tr('{file} a des modifications non enregistrées. Les abandonner ?', { file: ST.file.name }))) return;
    try {
      const r = await api('/api/studio/file', { json: { path: P(), file: name } });
      ST.file = { name: r.file, content: r.content, dirty: false }; ST.tab = 'code';
      await loadCM(); renderPanel(); renderLeft();
    } catch (e) { toast(e.message, { error: true }); }
  }
  function mountEditor() {
    if (!window.CM) { loadCM().then(() => ST.tab === 'code' && renderPanel()); return; }
    if (ST.editor) ST.editor.destroy();
    ST.editor = CM.createEditor($('#edHost'), { doc: ST.file.content, name: ST.file.name,
      onChange: (t) => { const was = ST.file.dirty; ST.file.dirty = t !== ST.file.content; if (was !== ST.file.dirty) { $('#edSave') && ($('#edSave').disabled = !ST.file.dirty); renderEdName(); } },
      onSave: () => saveFile() });
  }
  function renderEdName() { const n = $('.ed-name'); if (n && ST.file) n.innerHTML = `${icon('file')}<b>${esc(ST.file.name)}</b>${ST.file.dirty ? `<i class="dirty" title="${tr('Modifié, non enregistré')}"></i>` : ''}`; }
  async function saveFile() {
    if (!ST.file || !ST.editor) return;
    const text = ST.editor.getDoc();
    try { await api('/api/studio/file', { json: { path: P(), file: ST.file.name, content: text } }); ST.file.content = text; ST.file.dirty = false; renderEdName(); $('#edSave') && ($('#edSave').disabled = true); toast(tr('Enregistré')); }
    catch (e) { toast(e.message, { error: true }); }
  }
  async function loadTree() { try { ST.tree = (await call('/api/studio/tree')).files; } catch { ST.tree = []; } renderLeft(); }

  // ── exécution ──
  function stopPoll() { clearInterval(ST.poll); ST.poll = null; }
  function pollOut() {
    stopPoll();
    const tick = async () => {
      if (!ST.cur) return stopPoll();
      try { ST.out = await call('/api/studio/output'); } catch { return; }
      if (ST.lance && ST.out.url && Navigateur.actif()) { ST.lance = false; montrer('nav'); Navigateur.ouvrir(ST.out.url); }
      else if (ST.tab === 'output') renderPanel(); else if ($('#stTabs')) renderTabs();
      if (!ST.out.running) { stopPoll(); ST.lance = false; renderPanel(); }
    };
    tick(); ST.poll = setInterval(tick, 700);
  }

  // ── conversation guidée ──
  function kickoff(text) { if (S.streaming) return; $('#input').value = text; send(); }
  function fix(kind) {
    const errs = kind === 'preview' ? ST.errors.slice(-8) : (ST.out?.lines || []).slice(-40);
    if (!errs.length) return;
    kickoff(kind === 'preview' ? tr("L'aperçu affiche ces erreurs, corrige-les :") + `\n\n${errs.map((e) => '- ' + e).join('\n')}`
      : tr("Le programme (commande : {command}) s'est terminé avec le code {code}. Voici la fin de sa sortie, corrige le problème :", { command: ST.out.command, code: ST.out.code }) + `\n\n\`\`\`\n${errs.join('\n')}\n\`\`\``);
    ST.errors = [];
  }

  // ── événements ──
  document.addEventListener('click', async (e) => {
    if (S.mode !== 'studio' || !e.target.closest('#studio')) return;
    const t = e.target.closest('button, [data-open]'); if (!t) return;
    if (t.id === 'npPick') return pickInto($('#npPath'));
    if (t.id === 'npCreate') return create();
    if (t.dataset.media) { localStorage.setItem(MEDIA, t.dataset.media); renderHome(); $(`[data-media="${t.dataset.media}"]`)?.focus(); return; }
    if (t.dataset.espace) { localStorage.setItem(ESP, t.dataset.espace); renderHome(); $(`[data-espace="${t.dataset.espace}"]`)?.focus(); return; }
    if (t.id === 'stGauche') { ST.gauche = !ST.gauche; disposer(); renderTop(); $('#stGauche').focus(); return; }
    if (t.id === 'stPanneau') { ST.panneau = !ST.panneau; ST.panneauFerme = !ST.panneau; disposer(); renderTop(); if (ST.panneau) renderPanel(); $('#stPanneau').focus(); return; }
    if (t.id === 'sdCreate') return createSolo();
    if (t.dataset.solo) return openSolo(ST.solos?.find((d) => d.id === t.dataset.solo));
    if (t.dataset.soloDel) {
      if (!confirm(tr('Mettre ce design à la corbeille de Seydam ?'))) return;
      try { await api('/api/design/solo/delete', { json: { design: t.dataset.soloDel } }); ST.solos = ST.solos.filter((d) => d.id !== t.dataset.soloDel); $('#stDesigns').innerHTML = solosHTML(); } catch (err) { toast(err.message, { error: true }); }
      return;
    }
    if (t.id === 'sdHome') return soloHome();
    if (t.id === 'sdLink') return linkMenu();
    if (t.id === 'sdUnlink') { if (confirm(tr('Délier ce design du projet ? Il reste dans les designs autonomes du Studio.'))) doLink(''); return; }
    if (t.id === 'sdOpenProj') { const path = ST.solo.project; await openProject(path); montrer('design'); return; }
    if (t.dataset.open) return openPath(t.dataset.open);
    if (t.id === 'opGo') { const v = $('#opPath').value.trim(); if (v) openPath(v); return; }
    if (t.id === 'stHome') { window.detachLive?.(); ST.cur = null; S.conv = null; const main = $('.main'); main.append($('#chat')); renderHome(); renderConvs(); ST.profile ||= await api('/api/profile').catch(() => null); renderHome(); return; }
    if (t.id === 'stValidate') {
      const step = ST.cur.meta.step;
      t.disabled = true;
      try {
        ST.cur = await call('/api/studio/validate', { step });
        renderTop(); renderLeft(); renderPanel(); placeholder();
        toast(tr('Étape « {step} » validée.', { step: stepName(step) }) + (ST.cur.git ? ' ' + tr('Point de restauration créé.') : ''));
        if (ST.cur.meta.step !== step) kickoff(tr("L'étape « {step} » est validée. Passons à l'étape « {next} ».", { step: stepName(step), next: stepName(ST.cur.meta.step) }));
      } catch (err) { toast(err.message, { error: true }); t.disabled = false; }
      return;
    }
    if (t.dataset.step) {
      const id = t.dataset.step, li = t.parentElement;
      if (!li.classList.contains('done') && !li.classList.contains('review')) return toast(li.classList.contains('cur') ? tr("C'est l'étape en cours.") : tr('Cette étape se débloque quand les précédentes sont validées.'));
      if (S.streaming) return;
      if (!confirm(tr("Revenir à l'étape « {step} » ? Les étapes suivantes resteront faites mais seront marquées « à revoir ».", { step: stepName(id) }))) return;
      try { ST.cur = await call('/api/studio/back', { step: id }); renderTop(); renderLeft(); renderPanel(); placeholder(); } catch (err) { toast(err.message, { error: true }); }
      return;
    }
    if (t.dataset.stMode) {
      const mode = t.dataset.stMode; if (mode === (ST.cur.meta.mode || 'projet') || S.streaming) return;
      if (!confirm(tr('Continuer ce projet en mode libre ? Les étapes disparaissent. Tes fichiers et tes documents restent.'))) return;
      try {
        ST.cur = await call('/api/studio/meta', { fields: { mode } });
        renderTop(); renderLeft(); renderPanel(); placeholder(); if (!S.conv?.messages?.length) renderMessages();
disposer();
      } catch (err) { toast(err.message, { error: true }); }
      return;
    }
    if (t.dataset.task) return kickoff(tr('Réalise la tâche {id} du plan.', { id: t.dataset.task }));
    if (t.dataset.file) return openFile(t.dataset.file);
    if (t.id === 'stTreeRefresh') return loadTree();
    if (t.dataset.restore) {
      if (S.streaming) return;
      if (!confirm(tr("Revenir à ce point ? L'état actuel est d'abord sauvegardé : tu pourras y revenir."))) return;
      try { const r = await call('/api/studio/restore', { id: t.dataset.restore }); ST.cur = r; toast(r.message); ST.file = null; renderTop(); renderLeft(); renderPanel(); loadTree(); } catch (err) { toast(err.message, { error: true }); }
      return;
    }
    if (t.dataset.tab) { if (ST.tab === 'code' && t.dataset.tab !== 'code' && ST.file?.dirty && !confirm(tr('Modifications non enregistrées : les abandonner ?'))) return;
      if (t.dataset.tab !== 'code' && ST.file?.dirty) ST.file.dirty = false;
      ST.tab = t.dataset.tab; if (ST.tab === 'code' && !window.IDE) await loadCM().catch(() => {}); renderPanel(); return; }
    if (t.dataset.device) { ST.device = t.dataset.device; renderPanel(); return; }
    if (t.id === 'pvReload') { const f = $('#pvFrame'); if (f) f.src = f.src; return; }
    if (t.id === 'pvOpen') { const f = $('#pvFrame'); if (f?.src) window.open(f.src, '_blank', 'noopener'); return; }
    if (t.id === 'pvFix') return fix('preview');
    if (t.dataset.doc) { ST.doc = t.dataset.doc; renderPanel(); return; }
    if (t.dataset.edit) return openFile(t.dataset.edit);
    if (t.id === 'edSave') return saveFile();
    if (t.id === 'outRun') {
      const cmd = $('#outCmd').value.trim();
      try { await call('/api/studio/run', { command: cmd }); ST.out = { running: true, lines: [], command: cmd }; ST.lance = true; renderPanel(); pollOut(); } catch (err) { toast(err.message, { error: true }); }
      return;
    }
    if (t.id === 'outStop') { await call('/api/studio/stop').catch(() => {}); return; }
    if (t.id === 'outFix') return fix('output');
  });
  document.addEventListener('click', (e) => {  // menu « Lier à un projet » (posé sur <body>, hors de #studio)
    const m = $('#sdMenu'); if (!m) return;
    if (e.target.id === 'sdLinkCancel') return m.remove();
    if (e.target.closest('#sdLinkGo')) { const v = $('#sdLinkPath').value.trim() || $('#sdLinkRec')?.value || ''; if (v) doLink(v); return; }
    if (!e.target.closest('#sdMenu') && !e.target.closest('#sdLink,#dzNeedLink')) m.remove();
  });
  document.addEventListener('change', (e) => {
    if (e.target.id === 'sdLinkRec' && e.target.value) $('#sdLinkPath').value = e.target.value;
    if (e.target.name === 'npMode') { localStorage.setItem(FACON, e.target.value); renderHome(); $(`input[name=npMode][value="${e.target.value}"]`)?.focus(); return; }
    if (e.target.id === 'stPolicy') localStorage.setItem('seydam.studioPolicy.' + ST.cur.meta.id, e.target.value);
    if (e.target.id === 'pvMock') { ST.mock = e.target.value || null; renderPanel(); }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target.id === 'opPath') { e.preventDefault(); const v = e.target.value.trim(); if (v) openPath(v); }
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.target.id === 'npIdea' && facon() === 'libre') { e.preventDefault(); create(); }
  });
  window.addEventListener('message', (e) => {  // erreurs et journal de l'aperçu (script injecté par le serveur d'aperçu)
    const d = e.data; if (!ST.cur || !d || !d.seydam) return;
    if (d.seydam === 'load') { ST.errors = []; }
    else if (d.seydam === 'error') { ST.errors.push(d.msg); ST.errors = ST.errors.slice(-20); }
    else return;
    renderTabs();
    const bar = $('.pv-bar'); if (ST.tab === 'preview' && bar) bar.outerHTML = pvBarHTML();  // la barre seulement : l'aperçu n'est pas rechargé
  });

  // ── API pour app.js ──
  window.Studio = {
    loadCM,
    get cur() { return ST.cur; },
    machineHTML,
    enter, leave, openPath,
    workspace: () => ST.cur ? { path: ST.cur.path, policy: policy() } : { path: null },
    onChange(change) {
      clearTimeout(ST.refreshT);
      ST.refreshT = setTimeout(async () => {
        if (!ST.cur) return;  // design autonome ouvert hors d'un projet : rien à rafraîchir
        ST.aChange = !!change; await refresh(); loadTree(); window.IDE?.onExternalChange(change?.path);
        if (change && ST.file && change.path === ST.file.name && !ST.file.dirty) {
          try { const r = await api('/api/studio/file', { json: { path: P(), file: ST.file.name } }); ST.file.content = r.content; if (ST.editor) ST.editor.setDoc(r.content); } catch {}
        }
      }, 500);
    },
    montrerNavigateur() { if (ST.cur && ST.tab !== 'nav' && !ST.file?.dirty && !(window.IDE?.mounted && IDE.dirty)) montrer('nav'); },
    onTasks(ev) { toast(tr('Tâche {ids} terminée.', { ids: ev.done.join(', ') }) + (ev.checkpoint ? ' ' + tr('Point de restauration créé.') : '')); refresh(); },
    emptyHTML() {
      if (!ST.cur) return '';
      if (isFree()) return `<div class="empty st-empty"><div class="logo">${icon('chat')}</div><h2>${tr('Mode libre')}</h2><p class="empty-sub">${tr("Décris ce que tu veux créer ou changer. Seydam construit tout de suite, l'aperçu se met à jour au fil de l'eau, et vous itérez en discutant.")}</p></div>`;
      const s = ST.cur.steps.find((x) => x.id === ST.cur.meta.step);
      return `<div class="empty st-empty"><div class="logo">${icon('code')}</div><h2>${esc(tr(s.name))}</h2><p class="empty-sub">${esc(tr(s.goal))}. ${ST.cur.meta.step === 'idee' ? tr('Décris ton idée pour commencer.') : tr('Écris à Seydam pour avancer.')}</p></div>`;
    },
  };
  window.addEventListener('seydam:lang', () => { if (S.mode !== 'studio') return; if (ST.cur) { renderTop(); renderLeft(); if (ST.tab !== 'code') renderPanel(); placeholder(); } else if ($('#studio') && !$('#studio').hidden) enter(); });
  if (S.mode === 'studio') enter();
})();
