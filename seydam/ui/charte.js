/* Réglages → Charte graphique : couleurs, polices, logo et modèles de l'entreprise, appliqués aux documents créés par Seydam.
   On importe un fichier, on ajuste ; chaque changement est enregistré aussitôt. L'aperçu suit les réglages. */
(() => {
  'use strict';
  const NOMS = { dk2: nt('Sombre (titres, fonds)'), accent1: nt('Principale'), accent2: nt('Secondaire'), accent3: nt('Complément 1'), accent4: nt('Complément 2'),
    accent5: nt('Complément 3'), accent6: nt('Complément 4'), dk1: nt('Texte'), lt2: nt('Fond clair') };
  const TROUVE = { couleurs: nt('couleurs'), polices: nt('polices'), logo: nt('logo'), modele: nt('modèle') };
  const POLICES = ['Aptos', 'Arial', 'Calibri', 'Cambria', 'Century Gothic', 'Garamond', 'Georgia', 'Helvetica', 'Segoe UI', 'Tahoma', 'Times New Roman', 'Trebuchet MS', 'Verdana'];
  const TYPES = '.pptx,.potx,.docx,.dotx,.pdf,.png,.jpg,.jpeg,.webp';
  let C = null, connue = null, rang = 0;

  const lum = (h) => { const v = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const sur = (h) => (1.05 / (lum(h) + 0.05) >= 3 ? '#FFFFFF' : '#1F2430');     // même règle que charte.texte_sur
  const coul = (k) => '#' + C.couleurs[k];
  const pol = (k) => esc(`"${(C[k] || C.textes || C.titres || 'Calibri').replace(/["\\;]/g, '')}", sans-serif`).replace(/&quot;/g, "'");

  function apercu() {
    const logo = C.logo ? `<img src="/api/charte/logo.png?${rang}" alt="">` : '';
    return `<div class="ch-apercu" aria-hidden="true">
      <div class="ch-dia" style="background:${coul('dk2')};color:#fff;font-family:${pol('titres')}">${logo ? `<span class="ch-plaque">${logo}</span>` : ''}<b>${tr('Titre de la présentation')}</b><i style="background:${coul('accent2')}"></i></div>
      <div class="ch-dia ch-page" style="background:#fff;color:${coul('dk1')};font-family:${pol('textes')}"><b style="color:${coul('dk2')};font-family:${pol('titres')}">${tr('Titre')}</b><span>${tr('Un paragraphe de texte, comme dans tes documents.')}</span>
        <table><tr style="background:${coul('accent1')};color:${sur(coul('accent1'))}"><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr><tr style="background:${coul('lt2')}"><td>3</td><td>4</td></tr></table>
        <em>${['accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6'].map((k) => `<i style="background:${coul(k)}"></i>`).join('')}</em>${logo}</div></div>`;
  }

  function dessiner(B) {
    const choisir = `<input type="file" id="chFichier" accept="${TYPES}" multiple hidden>`;
    if (!C) {
      B.innerHTML = `<h3>${tr('Charte graphique')}</h3><p class="sub">${tr('Donne les couleurs, les polices et le logo de ton entreprise : les documents Word, PowerPoint et Excel créés par Seydam les suivront tout seuls.')}</p>
        <button type="button" class="ch-depot" id="chDepot">${icon('upload')}<b>${tr('Importer un fichier')}</b><small>${tr('Un modèle PowerPoint ou Word, un logo, ou la charte en PDF')}</small></button>${choisir}
        <p class="fine"><button type="button" class="btn ghost" id="chMain">${tr('Choisir les couleurs à la main')}</button></p>`;
      return;
    }
    const police = (k, l) => `<label class="ch-police"><span>${l}</span><input list="chPolices" data-police="${k}" value="${esc(C[k] || '')}" placeholder="Calibri" maxlength="60"></label>`;
    B.innerHTML = `<h3>${tr('Charte graphique')}</h3><p class="sub">${tr('Donne les couleurs, les polices et le logo de ton entreprise : les documents Word, PowerPoint et Excel créés par Seydam les suivront tout seuls.')}</p>
      ${apercu()}
      <label class="switch-row"><span class="switch"><input type="checkbox" id="chAuto" ${C.auto ? 'checked' : ''}><i></i></span> ${tr('Appliquer toute seule aux nouveaux documents')}</label>
      <div class="field"><input id="chNom" value="${esc(C.nom)}" placeholder="${tr('Nom de la charte')}" aria-label="${tr('Nom de la charte')}" maxlength="80"></div>
      <h3>${tr('Couleurs')}</h3><div class="ch-couleurs">${Object.entries(NOMS).map(([k, n]) => `<label><input type="color" data-couleur="${k}" value="${coul(k).toLowerCase()}"><span>${tr(n)}<small>${coul(k)}</small></span></label>`).join('')}</div>
      <h3>${tr('Polices')}</h3><div class="ch-polices">${police('titres', tr('Titres'))}${police('textes', tr('Texte'))}</div><datalist id="chPolices">${POLICES.map((p) => `<option value="${p}">`).join('')}</datalist>
      <p class="fine">${tr('Une police absente de l\'ordinateur qui ouvre le document est remplacée par une police proche.')}</p>
      <h3>${tr('Logo et modèles')}</h3>
      <div class="row"><div class="grow">${C.logo ? `<img class="ch-logo" src="/api/charte/logo.png?${rang}" alt="${tr('Logo')}">` : `<b>${tr('Logo')}</b><small>${tr('Aucun logo.')}</small>`}</div>${C.logo ? `<button type="button" class="btn danger" data-retirer="logo">${tr('Retirer')}</button>` : ''}</div>
      ${[['.docx', 'Word'], ['.pptx', 'PowerPoint']].map(([e, n]) => `<div class="row"><div class="grow"><b>${tr('Modèle {nom}', { nom: n })}</b><small>${C.modeles[e] ? esc(C.modeles[e]) : tr('Aucun : Seydam utilise sa propre mise en page, aux couleurs de la charte.')}</small></div>${C.modeles[e] ? `<button type="button" class="btn danger" data-retirer="${e}">${tr('Retirer')}</button>` : ''}</div>`).join('')}
      <div class="ch-actions"><button type="button" class="btn primary" id="chDepot">${tr('Importer un fichier')}</button>${choisir}<span class="spacer"></span><button type="button" class="btn danger" data-retirer="tout">${tr('Supprimer la charte')}</button></div>`;
  }

  function recevoir(r) { C = r.charte; connue = C; rang++; }

  async function rendre(B) {
    recevoir(await api('/api/charte'));
    if (currentTab !== 'charte') return;
    dessiner(B);
    const agir = async (fn) => { try { recevoir(await fn()); if (currentTab === 'charte') dessiner(B); return C; } catch (e) { toast(e.message, { error: true }); } };
    const regler = (json) => agir(() => api('/api/charte', { method: 'PUT', json }));
    const importer = async (fichiers) => {
      for (const f of fichiers) {
        const fd = new FormData(); fd.append('file', f);
        const c = await agir(() => api('/api/charte/import', { method: 'POST', body: fd }));
        if (c) toast(tr('{file} : {quoi}', { file: f.name, quoi: I18N.list((c.trouve || []).map((x) => tr(TROUVE[x]))) }));
      }
    };
    B.onclick = (e) => {
      const t = e.target.closest('button'); if (!t) return;
      if (t.id === 'chDepot') B.querySelector('#chFichier').click();
      else if (t.id === 'chMain') regler({ nom: '' });
      else if (t.dataset.retirer) {
        const q = t.dataset.retirer;
        if (q === 'tout' && !confirm(tr('Supprimer la charte, son logo et ses modèles ? Les documents déjà créés ne changent pas.'))) return;
        agir(() => api('/api/charte/' + encodeURIComponent(q), { method: 'DELETE' }));
      }
    };
    B.onchange = (e) => {
      const t = e.target;
      if (t.id === 'chFichier') { const l = [...t.files]; t.value = ''; importer(l); }
      else if (t.dataset.couleur) regler({ couleurs: { [t.dataset.couleur]: t.value } });
      else if (t.dataset.police) regler({ [t.dataset.police]: t.value });
      else if (t.id === 'chNom') regler({ nom: t.value });
      else if (t.id === 'chAuto') regler({ auto: t.checked });
    };
    B.ondragover = (e) => { if (currentTab === 'charte' && e.dataTransfer?.types?.includes('Files')) { e.preventDefault(); e.stopPropagation(); B.querySelector('.ch-depot')?.classList.add('sur'); } };
    B.ondragleave = () => B.querySelector('.ch-depot')?.classList.remove('sur');
    B.ondrop = (e) => { if (currentTab !== 'charte' || !e.dataTransfer?.files?.length) return; e.preventDefault(); e.stopPropagation(); importer([...e.dataTransfer.files]); };
  }

  const _render = renderTab;
  renderTab = async function () { return currentTab === 'charte' ? rendre($('#tabBody')) : _render(); };
  // le panneau des documents propose « Appliquer la charte » seulement s'il y en a une
  window.Charte = { existe: () => !!connue, charger: async () => { if (connue === null) try { connue = (await api('/api/charte')).charte || false; } catch { connue = null; } return !!connue; } };
})();
