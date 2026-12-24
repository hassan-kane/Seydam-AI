// Seydam AI — décor de la page de connexion : un réseau de neurones où circulent des signaux, aux couleurs du logo.
// Purement décoratif : derrière la carte, invisible aux lecteurs d'écran, immobile si le système demande moins d'animations, en pause si l'onglet est caché.
(() => {
  const c = document.createElement('canvas'), g = c.getContext('2d');
  c.className = 'auth-reseau'; c.setAttribute('aria-hidden', 'true'); document.body.prepend(c);
  const calme = matchMedia('(prefers-reduced-motion: reduce)'), sombre = matchMedia('(prefers-color-scheme: dark)');
  const GLYPHES = ['{ }', '</>', '01', 'λ', '∑', '∇', '[ ]', 'if', '=>', 'AI', '#', '&&'];
  let L = 0, H = 0, noeuds = [], liens = [], signaux = [], der = 0, boucle = 0, souris = null;
  const nuit = () => (document.documentElement.dataset.theme || (sombre.matches ? 'dark' : 'light')) === 'dark';

  function construire() {
    const d = Math.min(devicePixelRatio || 1, 2);
    L = innerWidth; H = innerHeight; c.width = L * d; c.height = H * d; g.setTransform(d, 0, 0, d, 0, 0);
    // colonnes de neurones, comme les couches d'un réseau, un peu déplacées pour rester vivantes
    const cols = Math.max(4, Math.round(L / 190)), parCol = Math.max(4, Math.round(H / 150)); noeuds = []; liens = []; signaux = [];
    for (let i = 0; i < cols; i++) for (let j = 0; j < parCol; j++) {
      const x = (i + .5) * L / cols + (Math.random() - .5) * 70, y = (j + .5 + (i % 2 ? .25 : -.25)) * H / parCol + (Math.random() - .5) * 60;
      noeuds.push({ x, y, x0: x, y0: y, col: i, r: 2 + Math.random() * 2.6, p: Math.random() * 6.28, feu: 0, or: Math.random() < .55, t: Math.random() < .3 ? GLYPHES[Math.floor(Math.random() * GLYPHES.length)] : '' });
    }
    for (const a of noeuds) {
      const v = noeuds.filter((b) => b.col === a.col + 1).sort((p, q) => Math.abs(p.y - a.y) - Math.abs(q.y - a.y)).slice(0, 3);
      for (const b of v) { const l = { a, b }; liens.push(l); (a.sorties ||= []).push(l); }
    }
  }
  function lancer(l) { if (l && signaux.length < 26) signaux.push({ l, k: 0, v: .35 + Math.random() * .35 }); }
  function dessiner(t) {
    const dt = Math.min((t - der) / 1000 || 0, .05); der = t;
    const n = nuit(), OR = n ? '247,181,56' : '232,148,18', BLEU = n ? '138,152,235' : '91,108,196', f = n ? 1 : .85;
    g.clearRect(0, 0, L, H);
    for (const p of noeuds) {
      p.x = p.x0 + Math.sin(t / 3800 + p.p) * 9; p.y = p.y0 + Math.cos(t / 4600 + p.p) * 9; p.feu = Math.max(0, p.feu - dt * 1.3);
      if (souris) { const dx = souris.x - p.x, dy = souris.y - p.y, q = Math.hypot(dx, dy); if (q < 170) { p.x += dx * .06; p.y += dy * .06; p.feu = Math.max(p.feu, (1 - q / 170) * .7); } }
    }
    g.lineWidth = 1;
    for (const { a, b } of liens) { g.strokeStyle = `rgba(${BLEU},${(.13 + (a.feu + b.feu) * .12) * f})`; g.beginPath(); g.moveTo(a.x, a.y); g.bezierCurveTo((a.x + b.x) / 2, a.y, (a.x + b.x) / 2, b.y, b.x, b.y); g.stroke(); }
    signaux = signaux.filter((s) => {
      s.k += dt * s.v; const { a, b } = s.l, k = Math.min(s.k, 1), u = 1 - k, mx = (a.x + b.x) / 2;
      const x = u ** 3 * a.x + 3 * u * u * k * mx + 3 * u * k * k * mx + k ** 3 * b.x, y = (u ** 3 + 3 * u * u * k) * a.y + (3 * u * k * k + k ** 3) * b.y;
      const h = g.createRadialGradient(x, y, 0, x, y, 9); h.addColorStop(0, `rgba(${OR},.95)`); h.addColorStop(1, `rgba(${OR},0)`); g.fillStyle = h; g.beginPath(); g.arc(x, y, 9, 0, 6.29); g.fill();
      if (s.k < 1) return true;
      b.feu = 1; if (b.sorties) lancer(b.sorties[Math.floor(Math.random() * b.sorties.length)]);
      return false;
    });
    g.font = '600 14px ui-monospace, Consolas, monospace'; g.textAlign = 'center'; g.textBaseline = 'middle';
    for (const p of noeuds) {
      const col = p.or ? OR : BLEU;
      if (p.feu > .05) { g.fillStyle = `rgba(${col},${p.feu * .22})`; g.beginPath(); g.arc(p.x, p.y, p.r + 11 * p.feu, 0, 6.29); g.fill(); }
      g.fillStyle = `rgba(${col},${(.55 + p.feu * .5) * f})`;
      if (p.t) g.fillText(p.t, p.x, p.y); else { g.beginPath(); g.arc(p.x, p.y, p.r, 0, 6.29); g.fill(); }
    }
    if (!calme.matches && Math.random() < dt * 5) lancer(liens[Math.floor(Math.random() * liens.length)]);
  }
  const image = (t) => { dessiner(t); boucle = requestAnimationFrame(image); };
  function relancer() {
    cancelAnimationFrame(boucle); boucle = 0;
    if (calme.matches) { noeuds.forEach((p, i) => { p.feu = i % 5 ? 0 : .6; }); dessiner(0); } else if (!document.hidden) { der = performance.now(); boucle = requestAnimationFrame(image); }
  }
  let r = 0; addEventListener('resize', () => { clearTimeout(r); r = setTimeout(() => { construire(); relancer(); }, 150); });
  addEventListener('pointermove', (e) => { souris = e.pointerType === 'mouse' ? { x: e.clientX, y: e.clientY } : null; });
  document.addEventListener('visibilitychange', relancer); calme.addEventListener('change', relancer);
  construire(); relancer();
})();
