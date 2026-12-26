// Seydam AI — Réglages → Modèles : ajouter un modèle déjà présent sur l'ordinateur (seydam/modeles_locaux.py).
// La personne choisit le dossier ; rien n'est cherché ailleurs, et les fichiers restent où ils sont.
// Ou bien elle envoie le fichier depuis l'appareil qu'elle a en main, par morceaux : une coupure ne fait pas recommencer.
(() => {
  const L = { ouvert: false, infos: null, res: null, occupe: false, envoi: null };   // envoi : {nom, taille, recu, lot, stop}
  const RAISON = { incomplet: nt('incomplet : il manque une partie du modèle'), illisible: nt('fichier abîmé ou illisible'), annexe: nt("n'est pas un modèle de conversation"),
    memoire: nt('trop gros pour la mémoire de cette machine'), moteur: nt('demande un moteur plus récent : mets-le à jour, puis relance la recherche'), architecture: nt('pas encore pris en charge par le moteur') };
  const MODE = { gpu: nt('carte graphique'), 'moe-hybrid': nt('hybride (experts en RAM)'), hybrid: nt('hybride GPU + CPU'), cpu: nt('processeur') };
  function ligne(m) {
    const a = m.avis, detail = [m.fileBytes ? fmtGB(m.fileBytes) : '', a && tr('~{tps} tok/s', { tps: Math.round(a.tps) }), a && tr('contexte {ctx}', { ctx: a.ctx }), a && tr(MODE[a.mode] || a.mode)].filter(Boolean).map(esc).join(' · ');
    return `<div class="row"><div class="grow"><b>${esc(m.name)}</b> ${m.quant ? `<span class="tag-s">${esc(m.quant)}</span>` : ''}${m.vision ? `<span class="tag-s acc">${tr('vision')}</span>` : ''}
      <small>${detail}${m.raison ? `${detail ? ' · ' : ''}<span class="cs-warn">${tr(RAISON[m.raison] || m.raison)}</span>` : ''}</small><small class="ml-ou" title="${esc(m.dossier)}">${esc(m.dossier)}</small></div>
      ${m.installe ? `<span class="tag-s acc">${tr('déjà installé')}</span>` : m.raison ? '' : `<button type="button" class="btn" data-ml-ajouter="${esc(m.cle)}" ${L.occupe ? 'disabled' : ''}>${tr('Ajouter')}</button>`}</div>`;
  }
  function resultat(r) {
    const vide = r.autres ? tr("Ce dossier contient des modèles d'un autre format (safetensors). Seydam lit le format GGUF : cherche une version GGUF du même modèle sur Hugging Face.") : tr('Aucun modèle GGUF dans ce dossier ni dans ses sous-dossiers.');
    return `<p class="fine ml-ou">${esc(r.path)}</p>${r.modeles.map(ligne).join('') || `<p class="sub">${vide}</p>`}
      ${r.ecourtee ? `<p class="fine">${tr('Ce dossier est très grand : la recherche a été écourtée. Choisis un sous-dossier plus précis.')}</p>` : ''}`;
  }
  const html = () => `<button type="button" class="btn" id="mlOuvrir" aria-expanded="${L.ouvert}">${icon('folder')} ${tr("Ajouter un modèle que j'ai déjà")}</button>`;
  function panneau() {
    if (!L.ouvert) return '';
    const e = L.infos?.emplacements || [];
    return `<section class="ml-panneau" aria-label="${tr("Ajouter un modèle que j'ai déjà")}">
      <h4>${tr("Sur l'ordinateur où tourne Seydam")}</h4>
      <p class="sub">${tr("Choisis le dossier de ton modèle GGUF. Rien n'est copié ni téléchargé : le fichier reste à sa place.")}</p>
      <div class="field ml-choix"><button type="button" class="btn primary" data-ml-choisir ${L.occupe ? 'disabled' : ''}>${icon('folder')} ${tr('Choisir un dossier…')}</button>
        ${e.map((x, i) => `<button type="button" class="btn" data-ml-lieu="${i}" title="${esc(x.path)}" ${L.occupe ? 'disabled' : ''}>${esc(x.nom)}</button>`).join('')}</div>
      ${L.infos?.copie ? `<p class="fine">${tr("Le moteur Linux de cette machine fait sa propre copie au premier chargement : prévois la même place sur le disque.")}</p>` : ''}
      <div aria-live="polite">${L.occupe === 'cherche' ? `<p class="sub">${tr('Recherche…')}</p>` : L.res ? resultat(L.res) : ''}</div>
      <h4>${tr("Sur l'appareil que tu utilises")}</h4>
      ${envoiHTML()}</section>`;
  }
  function envoiHTML() {
    const x = L.envoi;
    if (!x) return `<p class="sub">${tr("Envoie un fichier GGUF à Seydam depuis cet ordinateur ou ce téléphone. Si le modèle est en plusieurs parties, choisis-les toutes. Il reste chez toi : l'envoi va seulement jusqu'à ta machine.")}</p>
      <div class="field"><button type="button" class="btn" data-ml-envoyer ${L.occupe ? 'disabled' : ''}>${icon('arrow-up')} ${tr('Envoyer un modèle…')}</button><input type="file" id="mlFichier" multiple hidden></div>`;
    return `<div class="row"><div class="grow"><b>${esc(x.nom)}</b><progress id="mlBarre" max="1" value="${x.recu / x.taille}" aria-label="${tr('Envoi du modèle')}"></progress><small id="mlEtat" role="status">${etatEnvoi()}</small></div>
      <button type="button" class="btn" data-ml-annuler>${tr('Annuler')}</button></div><p class="fine">${tr("Garde cette page ouverte. Si l'envoi se coupe, choisis de nouveau le même fichier : il reprendra où il en était.")}</p>`;
  }
  const etatEnvoi = () => { const x = L.envoi; return x.recu >= x.taille ? tr('Vérification…') : tr('{fait} sur {total} · {pct} %', { fait: fmtGB(x.recu), total: fmtGB(x.taille), pct: Math.floor(100 * x.recu / x.taille) }); };
  const avancer = (n) => { if (!L.envoi) return; L.envoi.recu = n; const b = $('#mlBarre'); if (b) { b.value = n / L.envoi.taille; $('#mlEtat').textContent = etatEnvoi(); } };
  async function envoyer(fichiers, redessiner) {
    if (!fichiers.length || L.envoi) return;
    const adresse = '/api/models/locaux/envoi', x = L.envoi = { nom: fichiers[0].name, taille: fichiers.reduce((n, f) => n + f.size, 0) || 1, recu: 0, stop: false };
    redessiner();
    const quitter = (e) => { e.preventDefault(); }; window.addEventListener('beforeunload', quitter);
    try {
      const p = await api(adresse, { json: { fichiers: fichiers.map((f) => ({ nom: f.name, taille: f.size, date: f.lastModified })) } });
      x.lot = p.lot;
      let avant = 0;
      for (const [i, e] of p.fichiers.entries()) {
        const f = fichiers.find((y) => y.name === e.nom) || fichiers[i]; let recu = e.recu, rates = 0;
        avancer(avant + recu);
        while (recu < e.taille) {
          if (x.stop) return;
          try {
            const r = await api(`${adresse}/${p.lot}?nom=${encodeURIComponent(e.nom)}&debut=${recu}`, { method: 'PUT', body: f.slice(recu, recu + p.morceau), headers: { 'Content-Type': 'application/octet-stream' } });
            recu = r.recu; rates = 0;
          } catch (err) {
            if (!(err instanceof TypeError) || ++rates > 6) throw err;      // TypeError : réseau coupé, on insiste un peu ; le reste est un vrai refus
            await new Promise((ok) => setTimeout(ok, 1000 * rates));
          }
          avancer(avant + recu);
        }
        avant += e.taille;
      }
      if (x.stop) return;
      const j = await api(`${adresse}/${p.lot}/fin`, { method: 'POST' });
      S.jobs.set(j.id, j);
      await refreshStatus();
    } catch (err) { if (!x.stop) toast(err instanceof TypeError ? tr("L'envoi s'est coupé. Choisis de nouveau le même fichier pour reprendre.") : err.message, { error: true, ms: 8000 }); }
    finally { window.removeEventListener('beforeunload', quitter); if (x.stop && x.lot) await api(`${adresse}/${x.lot}`, { method: 'DELETE' }).catch(() => {}); L.envoi = null; redessiner(); }
  }
  async function chercher(path, redessiner) {
    L.occupe = 'cherche'; L.res = null; redessiner();
    try { L.res = await api('/api/models/locaux/chercher', { json: { path } }); } finally { L.occupe = false; }
  }
  /** Clic dans la page Modèles : vrai s'il concernait ce panneau. */
  async function onClick(e, redessiner) {
    const b = e.target.closest('#mlOuvrir, [data-ml-choisir], [data-ml-lieu], [data-ml-ajouter], [data-ml-envoyer], [data-ml-annuler]');
    if (!b) return false;
    if (b.dataset.mlAnnuler !== undefined) { if (L.envoi) L.envoi.stop = true; b.disabled = true; return true; }
    if (L.occupe) return true;
    if (b.dataset.mlEnvoyer !== undefined) { const c = $('#mlFichier'); c.onchange = () => envoyer([...c.files], redessiner); c.click(); return true; }
    try {
      if (b.id === 'mlOuvrir') { L.ouvert = !L.ouvert; if (L.ouvert) L.infos = await api('/api/models/locaux'); }
      else if (b.dataset.mlLieu) await chercher(L.infos.emplacements[+b.dataset.mlLieu].path, redessiner);
      else if (b.dataset.mlAjouter) {
        L.occupe = 'ajoute';
        try {
          const j = await api('/api/models/locaux/ajouter', { json: { cle: b.dataset.mlAjouter } });
          S.jobs.set(j.id, j);
          const m = L.res?.modeles.find((x) => x.cle === b.dataset.mlAjouter); if (m) m.installe = true;
        } finally { L.occupe = false; }
        await refreshStatus();
      } else { b.disabled = true; const p = await Telephone.choisirDossier(L.res?.path); if (p) await chercher(p, redessiner); }
    } catch (err) { toast(err.message, { error: true }); }
    redessiner();
    return true;
  }
  window.ModelesLocaux = { html, panneau, onClick };
})();
