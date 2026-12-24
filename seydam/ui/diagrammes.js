// Seydam AI — Diagrammes : les blocs ```mermaid sont dessinés (réponses, documents, Studio).
// Chaque diagramme devient une image isolée : son contenu ne peut ni s'exécuter ni toucher la page. Rien ne sort de Seydam.
(() => {
  const faits = new Map();      // thème + source → { url, l, h, svg } ou { erreur }
  let charge = null, file = Promise.resolve(), num = 0, prevu = 0;
  const sombre = () => (document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark';
  const cle = (src) => (sombre() ? 'n' : 'j') + src;

  function charger() {
    if (window.mermaid) return Promise.resolve();
    return charge ||= new Promise((ok, non) => { const s = document.createElement('script'); s.src = '/ui/mermaid.js'; s.onload = ok; s.onerror = () => { charge = null; non(new Error('mermaid')); }; document.head.append(s); });
  }
  const BOUTONS = () => `<button type="button" data-diag="loupe" title="${tr('Agrandir')}" aria-label="${tr('Agrandir')}">${icon('search')}</button>
    <button type="button" data-diag="svg" title="${tr('Télécharger le diagramme')}" aria-label="${tr('Télécharger le diagramme')}">${icon('download')}</button>`;
  /** HTML d'un diagramme : l'image si elle est prête, sinon la place qu'elle prendra. */
  function bloc(src) {
    return `<figure class="diag" contenteditable="false" data-src="${esc(src)}">${corps(src, faits.get(cle(src)))}</figure>`;
  }
  function corps(src, d) {
    const code = `<details class="diag-code"><summary>${tr('Voir le code')}</summary><pre><code>${esc(src)}</code></pre></details>`;
    if (!d) return `<div class="diag-att" role="status"><span class="spin"></span> ${tr('Dessin du diagramme…')}</div>${code}`;
    if (d.erreur) return `<p class="diag-err">${tr("Ce diagramme contient une erreur et n'a pas pu être dessiné. Demande à Seydam de le corriger.")}</p>${code.replace('<details', '<details open')}`;
    return `<div class="diag-img"><img src="${d.url}" width="${d.l}" height="${d.h}" alt="${tr('Diagramme')}"></div><figcaption>${code}<span class="diag-act">${BOUTONS()}</span></figcaption>`;
  }
  // Faute la plus courante des modèles : des parenthèses ou des deux-points dans un libellé sans guillemets.
  const reparer = (s) => s.replace(/(\w)\[(?!\([^\]\n]*\)\]|[/\\][^\]\n]*[/\\]\])([^\]"[\n]*[(){}:;][^\]"[\n]*)\](?!\])/g, '$1["$2"]').replace(/(\w)\{([^}"{\n]*[()[\]:;][^}"{\n]*)\}(?!\})/g, '$1{"$2"}').replace(/\|([^|"\n]*[()[\]{}][^|"\n]*)\|/g, '|"$1"|');

  async function dessiner(src) {
    const k = cle(src);
    if (faits.has(k)) return;
    try { await charger(); } catch { return; }       // réseau coupé : on réessaiera au prochain affichage
    const n = sombre(), v = n ? { primaryColor: '#3a3560', primaryTextColor: '#f3f1ff', primaryBorderColor: '#f5a623', lineColor: '#b7b4c9', secondaryColor: '#2c2a45', tertiaryColor: '#232138', background: '#17162a' }
      : { primaryColor: '#fdeecb', primaryTextColor: '#1d1a2b', primaryBorderColor: '#e09a1a', lineColor: '#5d5a6b', secondaryColor: '#eceaf6', tertiaryColor: '#f4f4ec', background: '#ffffff' };
    (n ? ['#8a5a10', '#544a9c', '#1f6f6b', '#8f3f2c', '#2f5597', '#5f6430', '#7a3f73', '#3f6b3a'] : ['#fbd58c', '#cfc8f2', '#b5e0dc', '#f6c3b5', '#c3d6f8', '#dfe2b4', '#ecc6e6', '#c8e3c3'])
      .forEach((c, i) => { v['pie' + (i + 1)] = c; v['cScale' + i] = c; v['cScaleLabel' + i] = v.primaryTextColor; v['cScaleInv' + i] = v.lineColor; });
    Object.assign(v, { pieSectionTextColor: v.primaryTextColor, pieLegendTextColor: v.primaryTextColor, pieTitleTextColor: v.primaryTextColor, pieStrokeColor: v.background, pieOuterStrokeColor: v.lineColor, git0: n ? '#8a5a10' : '#fbd58c', gitBranchLabel0: v.primaryTextColor });
    mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'base', darkMode: n, themeVariables: { ...v, fontFamily: 'system-ui, sans-serif', fontSize: '15px' }, htmlLabels: false, flowchart: { htmlLabels: false }, maxTextSize: 40000 });
    let texte = src, bon = await mermaid.parse(src, { suppressErrors: true }).catch(() => false);
    if (!bon) { texte = reparer(src); bon = texte !== src && await mermaid.parse(texte, { suppressErrors: true }).catch(() => false); }
    if (!bon) return void faits.set(k, { erreur: true });
    const id = `diag-${++num}`;
    try {
      let { svg } = await mermaid.render(id, texte);
      const vb = /viewBox="([-\d.e]+) ([-\d.e]+) ([\d.e]+) ([\d.e]+)"/.exec(svg), l = Math.ceil(+vb?.[3] || 600), h = Math.ceil(+vb?.[4] || 400);
      svg = svg.replace(/<svg([^>]*)>/, (_, a) => `<svg${a.replace(/\s(width|height)="[^"]*"/g, '').replace(/max-width:\s*[\d.]+px;?/, '')} width="${l}" height="${h}">`).replace(/<br>/g, '<br/>');
      faits.set(k, { svg, l, h, url: URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' })) });
    } catch { faits.set(k, { erreur: true }); } finally { document.getElementById(id)?.remove(); document.getElementById('d' + id)?.remove(); }
  }
  /** Remplit les diagrammes visibles qui attendent, un par un. */
  function passer() {
    prevu = 0;
    for (const f of document.querySelectorAll('figure.diag')) {
      const src = f.dataset.src, k = cle(src);
      if (f.dataset.fait === k) continue;
      if (f.dataset.fait === undefined && faits.has(k) && !f.querySelector('.diag-att')) { f.dataset.fait = k; continue; }
      f.dataset.fait = k;
      file = file.then(() => dessiner(src)).then(() => { if (f.isConnected && f.dataset.fait === k && faits.has(k)) f.innerHTML = corps(src, faits.get(k)); });
    }
  }
  const demander = () => { prevu ||= setTimeout(passer, 60); };
  new MutationObserver((l) => { if (l.some((m) => m.type === 'attributes' || [...m.addedNodes].some((x) => x.nodeType === 1 && (x.matches('figure.diag') || x.querySelector('figure.diag'))))) demander(); })
    .observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-theme'] });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', demander);

  function loupe(d) {
    const g = document.createElement('dialog'); g.className = 'diag-loupe';
    g.innerHTML = `<header><button type="button" class="btn" data-z="-1" aria-label="${tr('Réduire')}">−</button><button type="button" class="btn" data-z="1" aria-label="${tr('Agrandir')}">+</button>
      <button type="button" class="btn" data-z="0">${tr('Fermer')}</button></header><div><img src="${d.url}" alt="${tr('Diagramme')}"></div>`;
    document.body.append(g); g.showModal();
    const img = g.querySelector('img'), z = g.querySelector('div');
    let e = Math.min((z.clientWidth - 24) / d.l, (z.clientHeight - 24) / d.h, 3);
    const poser = () => { img.style.width = Math.round(d.l * e) + 'px'; }; poser();
    g.addEventListener('click', (x) => { const b = x.target.closest('[data-z]'); if (x.target === g || b?.dataset.z === '0') { g.close(); return g.remove(); } if (b) { e = Math.max(.1, Math.min(8, e * (b.dataset.z > 0 ? 1.3 : 1 / 1.3))); poser(); } });
    g.addEventListener('close', () => g.remove());
  }
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-diag], .diag-img img'), f = b?.closest('figure.diag'), d = f && faits.get(cle(f.dataset.src));
    if (!d?.url) return;
    if (b.dataset.diag !== 'svg') return loupe(d);
    const a = document.createElement('a'); a.href = d.url; a.download = 'diagramme.svg'; a.click();
  });
  window.Diagrammes = { bloc, est: (lang) => /^mermaid$/i.test(lang || ''), reparer };
})();
