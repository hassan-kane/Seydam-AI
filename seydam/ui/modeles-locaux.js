// Seydam AI — Réglages → Modèles : ajouter un modèle déjà présent sur l'ordinateur (seydam/modeles_locaux.py).
// La personne choisit le dossier ; rien n'est cherché ailleurs, et les fichiers restent où ils sont.
(() => {
  const L = { ouvert: false, infos: null, res: null, occupe: false };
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
  const html = () => `<button type="button" class="btn" id="mlOuvrir" aria-expanded="${L.ouvert}">${icon('folder')} ${tr("Ajouter depuis l'ordinateur")}</button>`;
  function panneau() {
    if (!L.ouvert) return '';
    const e = L.infos?.emplacements || [];
    return `<section class="ml-panneau" aria-label="${tr("Ajouter depuis l'ordinateur")}">
      <p class="sub">${tr("Un modèle GGUF est déjà sur l'ordinateur où tourne Seydam ? Choisis son dossier. Rien n'est téléchargé, et le fichier reste à sa place.")}</p>
      <div class="field ml-choix"><button type="button" class="btn primary" data-ml-choisir ${L.occupe ? 'disabled' : ''}>${icon('folder')} ${tr('Choisir un dossier…')}</button>
        ${e.map((x, i) => `<button type="button" class="btn" data-ml-lieu="${i}" title="${esc(x.path)}" ${L.occupe ? 'disabled' : ''}>${esc(x.nom)}</button>`).join('')}</div>
      ${L.infos?.copie ? `<p class="fine">${tr("Le moteur Linux de cette machine fait sa propre copie au premier chargement : prévois la même place sur le disque.")}</p>` : ''}
      <div aria-live="polite">${L.occupe === 'cherche' ? `<p class="sub">${tr('Recherche…')}</p>` : L.res ? resultat(L.res) : ''}</div></section>`;
  }
  async function chercher(path, redessiner) {
    L.occupe = 'cherche'; L.res = null; redessiner();
    try { L.res = await api('/api/models/locaux/chercher', { json: { path } }); } finally { L.occupe = false; }
  }
  /** Clic dans la page Modèles : vrai s'il concernait ce panneau. */
  async function onClick(e, redessiner) {
    const b = e.target.closest('#mlOuvrir, [data-ml-choisir], [data-ml-lieu], [data-ml-ajouter]');
    if (!b) return false;
    if (L.occupe) return true;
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
