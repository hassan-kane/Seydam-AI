// Seydam AI — Laboratoire : écrire et exécuter du code ou un langage scientifique dans un bac à sable (seydam/labo.py). Écran du
// Studio, et bouton « Exécuter » des blocs de code dans les conversations.
(() => {
  const K = 'seydam.labo', lu = () => { try { return JSON.parse(localStorage.getItem(K) || '{}'); } catch { return {}; } };
  const L = { etat: null, editeur: null, fichiers: [], occupe: false, resultat: null, zone: null, ...lu() };
  L.codes ||= {}; L.langue ||= 'python';
  const garder = () => { try { localStorage.setItem(K, JSON.stringify({ langue: L.langue, codes: L.codes, entree: L.entree })); } catch { /* mémoire pleine : rien de grave */ } };
  const EXT = { python: 'py', sql: 'sql', r: 'r', c: 'c', cpp: 'cpp', js: 'js', ts: 'ts', ruby: 'rb', lua: 'lua', prolog: 'pl', smiles: 'txt', octave: 'm', java: 'java', go: 'go', rust: 'rs', php: 'php', perl: 'perl', csharp: 'cs' };
  const ALIAS = { py: 'python', python3: 'python', sqlite: 'sql', 'c++': 'cpp', cc: 'cpp', javascript: 'js', typescript: 'ts', rb: 'ruby', matlab: 'octave', golang: 'go', rs: 'rust', pl: 'perl', 'c#': 'csharp', cs: 'csharp' };
  const nom = (id) => L.etat?.langues.find((x) => x.id === id)?.nom || { python: 'Python', sql: 'SQL', r: 'R', c: 'C', cpp: 'C++', js: 'JavaScript', ts: 'TypeScript', ruby: 'Ruby', lua: 'Lua', prolog: 'Prolog', smiles: 'SMILES', octave: 'Octave', java: 'Java', go: 'Go', rust: 'Rust', php: 'PHP', perl: 'Perl', csharp: 'C#' }[id] || id;
  const EXEMPLES = [
    [nt('Mathématiques'), nt('Dériver, intégrer, résoudre'), 'python', 'from sympy import *\nx = symbols("x")\nf = x**2 * exp(-x)\nshow(diff(f, x))\nshow(integrate(f, (x, 0, oo)))\nsolve(x**3 - 6*x**2 + 11*x - 6, x)'],
    [nt('Physique'), nt('Pendule réel et pendule idéal'), 'python', 'import numpy as np\nimport matplotlib.pyplot as plt\nfrom scipy.integrate import solve_ivp\n\ng, l, angle = 9.81, 1.0, 1.2\nt = np.linspace(0, 10, 500)\ns = solve_ivp(lambda t, y: [y[1], -g / l * np.sin(y[0])], (0, 10), [angle, 0], t_eval=t)\nplt.plot(t, s.y[0], label="θ″ = −g/l · sin θ")\nplt.plot(t, angle * np.cos(np.sqrt(g / l) * t), "--", label="θ″ = −g/l · θ")\nplt.xlabel("t (s)"); plt.ylabel("θ (rad)"); plt.legend()'],
    [nt('Chimie'), nt('Dessiner des molécules'), 'smiles', 'CC(=O)Oc1ccccc1C(=O)O aspirine\nCn1cnc2c1c(=O)n(C)c(=O)n2C caféine\nCCO.CC(=O)O>>CC(=O)OCC.O'],
    [nt('Chimie'), nt('Équilibrer une réaction'), 'python', 'import re\nfrom sympy import Matrix, lcm\n\ngauche, droite = ["C3H8", "O2"], ["CO2", "H2O"]\natomes = lambda f: {a: int(n or 1) for a, n in re.findall(r"([A-Z][a-z]?)(\\d*)", f)}\nF = gauche + droite\nE = sorted({a for f in F for a in atomes(f)})\nM = Matrix([[atomes(f).get(e, 0) * (1 if f in gauche else -1) for f in F] for e in E])\nv = M.nullspace()[0]\nv = v * lcm([k.q for k in v])\nprint(" + ".join(f"{k} {f}" for k, f in zip(v, gauche)), "→", " + ".join(f"{k} {f}" for k, f in zip(v[len(gauche):], droite)))'],
    [nt('Biologie'), nt("Traduire un brin d'ADN"), 'python', 'from Bio.Seq import Seq\n\nadn = Seq("ATGGCCATTGTAATGGGCCGCTGAAAGGGTGCCCGATAG")\nprint(adn.transcribe())\nprint(adn.translate(to_stop=True))\nprint(f"GC : {100 * (adn.count(\'G\') + adn.count(\'C\')) / len(adn):.1f} %")'],
    [nt('Statistiques'), nt('Régression linéaire'), 'r', 'm <- lm(dist ~ speed, data = cars)\nsummary(m)\nplot(cars, pch = 19, col = "#0f766e")\nabline(m, col = "#f59e0b", lwd = 2)'],
    [nt('Cryptographie'), nt('RSA pas à pas'), 'python', 'from math import gcd\n\np, q = 61, 53\nn, phi = p * q, (p - 1) * (q - 1)\ne = 17\nassert gcd(e, phi) == 1\nd = pow(e, -1, phi)\nm = 65\nc = pow(m, e, n)\nprint(f"n={n}  e={e}  d={d}")\nprint(f"{m} → {c} → {pow(c, d, n)}")'],
    [nt('Intelligence artificielle'), nt('Reconnaître des chiffres écrits à la main'), 'python', 'import matplotlib.pyplot as plt\nfrom sklearn.datasets import load_digits\nfrom sklearn.model_selection import train_test_split\nfrom sklearn.neural_network import MLPClassifier\n\nX, y = load_digits(return_X_y=True)\nXa, Xt, ya, yt = train_test_split(X / 16, y, random_state=0)\nm = MLPClassifier((32,), max_iter=600, random_state=0).fit(Xa, ya)\nprint(f"{m.score(Xt, yt):.1%}")\nplt.plot(m.loss_curve_)'],
    [nt('Logique'), nt('Une famille en Prolog'), 'prolog', 'parent(awa, moussa).\nparent(moussa, fatou).\nparent(moussa, ibrahim).\nancetre(X, Y) :- parent(X, Y).\nancetre(X, Y) :- parent(X, Z), ancetre(Z, Y).\n\n?- ancetre(awa, Qui).\n?- parent(P, fatou).'],
    [nt('Informatique'), nt("Crible d'Ératosthène"), 'cpp', '#include <iostream>\n#include <vector>\n\nint main() {\n    const int n = 100;\n    std::vector<bool> premier(n + 1, true);\n    for (int i = 2; i * i <= n; ++i)\n        if (premier[i])\n            for (int j = i * i; j <= n; j += i) premier[j] = false;\n    for (int i = 2; i <= n; ++i)\n        if (premier[i]) std::cout << i << \' \';\n}'],
    [nt('Informatique'), nt('Interroger une base de données'), 'sql', "CREATE TABLE ventes (ville TEXT, mois INT, total REAL);\nINSERT INTO ventes VALUES ('Bamako', 1, 120), ('Bamako', 2, 150), ('Paris', 1, 90), ('Paris', 2, 200);\nSELECT ville, SUM(total) AS total, AVG(total) AS moyenne FROM ventes GROUP BY ville ORDER BY total DESC;"],
    [nt('Physique'), nt('Ressort amorti avec Octave'), 'octave', 'm = 1; k = 20; c = 0.6;\nf = @(t, y) [y(2); -(k * y(1) + c * y(2)) / m];\n[t, y] = ode45(f, [0 10], [1; 0]);\nplot(t, y(:, 1), "b", t, exp(-c * t / (2 * m)), "k--");\nxlabel("t (s)"); ylabel("x (m)"); legend("x(t)", "exp(-ct/2m)");\nA = [4 1; 2 3];\n[V, D] = eig(A)'],
    [nt('Informatique'), nt('Des formes et leur aire'), 'java', 'import java.util.List;\n\npublic class Main {\n    sealed interface Forme permits Cercle, Rectangle {}\n    record Cercle(double r) implements Forme {}\n    record Rectangle(double l, double h) implements Forme {}\n\n    static double aire(Forme f) {\n        return switch (f) {\n            case Cercle c -> Math.PI * c.r() * c.r();\n            case Rectangle r -> r.l() * r.h();\n        };\n    }\n\n    public static void main(String[] args) {\n        for (Forme f : List.of(new Cercle(1), new Rectangle(2, 3)))\n            System.out.printf("%s : %.2f%n", f, aire(f));\n    }\n}'],
    [nt('Informatique'), nt('Travailler à plusieurs avec Go'), 'go', 'package main\n\nimport (\n\t"fmt"\n\t"sync"\n)\n\nfunc main() {\n\tresultats := make(chan int, 5)\n\tvar attente sync.WaitGroup\n\tfor i := 1; i <= 5; i++ {\n\t\tattente.Add(1)\n\t\tgo func(n int) {\n\t\t\tdefer attente.Done()\n\t\t\tresultats <- n * n\n\t\t}(i)\n\t}\n\tattente.Wait()\n\tclose(resultats)\n\tsomme := 0\n\tfor r := range resultats {\n\t\tsomme += r\n\t}\n\tfmt.Println(somme)\n}'],
    [nt('Informatique'), nt('Compter des mots en Rust'), 'rust', 'use std::collections::BTreeMap;\n\nfn main() {\n    let texte = "un pas puis un autre pas";\n    let mut compte: BTreeMap<&str, u32> = BTreeMap::new();\n    for mot in texte.split_whitespace() {\n        *compte.entry(mot).or_insert(0) += 1;\n    }\n    for (mot, n) in &compte {\n        println!("{mot} : {n}");\n    }\n}'],
    [nt('Informatique'), nt('Trier une liste en PHP'), 'php', '<?php\n$villes = ["Bamako" => 2.8, "Paris" => 2.1, "Dakar" => 1.2];\narsort($villes);\nforeach ($villes as $nom => $millions) {\n    printf("%-8s %.1f M\\n", $nom, $millions);\n}'],
    [nt('Informatique'), nt('Chercher des dates avec Perl'), 'perl', 'use strict;\nuse warnings;\n\nmy $texte = "Du 24/12/2026 au 01/01/2027.";\nwhile ($texte =~ m{(\\d{2})/(\\d{2})/(\\d{4})}g) {\n    print "$3-$2-$1\\n";\n}'],
    [nt('Informatique'), nt('Des mesures avec C#'), 'csharp', 'record Mesure(string Ville, double Temperature);\n\nvar mesures = new List<Mesure> { new("Bamako", 38.5), new("Paris", 19.2), new("Dakar", 27.1), new("Bamako", 41.0) };\n\nforeach (var v in mesures.GroupBy(m => m.Ville).OrderByDescending(g => g.Max(m => m.Temperature)))\n    Console.WriteLine($"{v.Key,-8} {v.Average(m => m.Temperature):F1} °C");'],
  ];
  const prete = (id) => (L.etat ? L.etat.langues.some((x) => x.id === id && x.prete) : (S.status?.labo || []).includes(id));
  const PAQUETS = [nt('Python scientifique et SQL'), nt('Chimie (SMILES)'), nt('C et C++'), nt('R (statistiques)'), nt('Octave (calcul numérique, proche de MATLAB)'), nt('Bibliothèques scientifiques')]; void PAQUETS;   // noms donnés par le serveur, à traduire
  const mo = (o) => tr('{n} Mo', { n: Math.max(1, Math.round(o / 1e6)) });

  // ── résultat (écran et conversations) ──
  const ARRETS = { temps: nt('Arrêté : temps dépassé.'), sortie: nt('Arrêté : trop de sortie.'), memoire: nt('Arrêté : mémoire épuisée.'), panne: nt("Arrêté : le langage est tombé en panne."), demande: nt('Arrêté.') };
  const TITRES = { 'Molécule': nt('Molécule'), 'Formule': nt('Formule'), 'Donneurs H': nt('Donneurs H'), 'Accepteurs H': nt('Accepteurs H'), 'Cycles': nt('Cycles') };
  const data = (e) => `data:${e.mime};base64,${e.data}`;
  function resultatHTML(r) {
    const corps = r.elements.map((e, i) => {
      if (e.t === 'out') return `<pre class="lb-out">${esc(e.x)}</pre>`;
      if (e.t === 'err') return `<pre class="lb-err">${esc(e.x)}</pre>`;
      if (e.t === 'latex') return `<div class="lb-tex">${md('$$' + e.x + '$$')}</div>`;
      if (e.t === 'table') return `<div class="lb-table"><table><thead><tr>${e.cols.map((c) => `<th>${esc(TITRES[c] ? tr(TITRES[c]) : c)}</th>`).join('')}</tr></thead><tbody>${e.lignes.map((l) => `<tr>${l.map((v) => `<td${typeof v === 'number' ? ' class="n"' : ''}>${esc(v ?? '')}</td>`).join('')}</tr>`).join('')}</tbody></table>${e.total > e.lignes.length ? `<small>${tr('{n} lignes au total', { n: e.total })}</small>` : ''}</div>`;
      if (e.t === 'image' && /^image\/(png|svg\+xml)$/.test(e.mime)) return `<img class="lb-img" src="${data(e)}" alt="${tr('Figure')}">`;
      if (e.t === 'fichier') return `<button type="button" class="btn sm" data-lb="fichier" data-i="${i}">${icon('download')} ${esc(e.nom)}</button>`;
      return '';
    }).join('');
    return `${corps || `<p class="fine">${tr('Terminé, sans rien afficher.')}</p>`}<p class="lb-fin ${r.ok ? 'ok' : 'non'}">${icon(r.ok ? 'check' : 'info')} ${r.arret ? tr(ARRETS[r.arret]) : r.ok ? tr('Exécuté') : tr('Erreur')} · ${I18N.number(Math.round(r.ms / 100) / 10)} s</p>`;
  }
  function telecharger(e) {
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([Uint8Array.from(atob(e.data), (c) => c.charCodeAt(0))])); a.download = e.nom; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }
  const lancer = (langue, code, plus = {}) => api('/api/labo/executer', { json: { langue, code, ...plus } });

  // ── écran ──
  async function monter(el) {
    L.zone = el; el.onclick = clic; el.onchange = change;
    if (!L.etat) el.innerHTML = `<p class="sub"><span class="spin"></span> ${tr('Chargement…')}</p>`;
    try { L.etat = await api('/api/labo'); } catch (e) { el.innerHTML = `<p class="fine">${esc(e.message)}</p>`; return; }
    if (L.etat.installation?.status === 'running') suivre();
    dessiner();
  }
  const pretes = () => L.etat.langues.filter((x) => x.prete);
  function installerHTML(premiere) {
    const e = L.etat, reste = e.paquets.filter((p) => !p.installe), j = e.installation;
    if (e.impossible) return `<p class="fine">${esc(I18N.err(e.impossibleCode, null, e.impossible))}</p>`;
    if (j?.status === 'running') return `<div id="lbProg" role="status"></div>`;
    const la = premiere || !e.peutInstaller ? [] : e.paquets.filter((p) => p.installe);
    const retirables = la.length ? `<h4>${tr('Déjà installés')}</h4><ul class="lb-paquets">${la.map((p) => `<li><b>${esc(tr(p.nom))}</b><button type="button" class="btn sm" data-lb="retirer" data-p="${p.id}">${L.aRetirer === p.id ? tr('Confirmer le retrait') : tr('Retirer')}</button></li>`).join('')}</ul>` : '';
    if (!reste.length) return premiere ? '' : `<p class="fine">${tr('Tous les langages sont installés.')}</p>${retirables}`;
    if (!e.peutInstaller) return `<p class="fine">${tr("Demande à un administrateur de l'installer.")}</p>`;
    const base = reste.filter((p) => p.essentiel), moteur = e.paquets.some((p) => p.installe) ? 0 : Math.max(0, ...base.map((p) => p.octets)) && 44e6;
    return `${premiere && base.length ? `<button type="button" class="btn primary big" data-lb="installer" data-p="${base.map((p) => p.id).join(',')}">${icon('download')} ${tr("Installer l'essentiel ({n})", { n: mo(base.reduce((s, p) => s + p.octets, 0) - moteur * (base.length - 1)) })}</button><p class="fine">${tr('Python scientifique, SQL, chimie, Prolog, Lua et JavaScript.')}</p>` : ''}
      <ul class="lb-paquets">${reste.map((p) => `<li><div><b>${esc(tr(p.nom))}</b><small>${mo(p.octets)} · ${esc(p.licence)}</small></div><button type="button" class="btn sm" data-lb="installer" data-p="${p.id}">${icon('download')} ${tr('Installer')}</button></li>`).join('')}</ul>${retirables}`;
  }
  function dessiner() {
    const z = L.zone; if (!z?.isConnected || !L.etat) return;
    if (!pretes().length) {
      z.innerHTML = `<section class="st-card lb-vide">${icon('flask')}<h3>${tr('Un laboratoire pour expérimenter')}</h3><p>${tr("Calcul, simulations, statistiques, molécules, programmes : écris et exécute sans risque. Chaque essai est enfermé, sans accès à Internet ni à tes fichiers.")}</p>${installerHTML(true)}</section>`;
      return avancement();
    }
    if (!prete(L.langue)) L.langue = pretes()[0].id;
    const dis = [...new Set(EXEMPLES.map((x) => x[0]))];
    z.innerHTML = `<div class="lb"><section class="st-card lb-essai"><div class="lb-barre"><select id="lbLangue" aria-label="${tr('Langage')}">${L.etat.langues.map((x) => `<option value="${x.id}" ${x.id === L.langue ? 'selected' : ''} ${x.prete ? '' : 'disabled'}>${esc(x.nom)}${x.prete ? '' : ` · ${tr('à installer')}`}</option>`).join('')}</select>
          <select id="lbExemple" aria-label="${tr('Exemples')}"><option value="">${tr('Exemples…')}</option>${dis.map((d) => `<optgroup label="${esc(tr(d))}">${EXEMPLES.map((x, i) => (x[0] === d ? `<option value="${i}" ${prete(x[2]) ? '' : 'disabled'}>${esc(tr(x[1]))}</option>` : '')).join('')}</optgroup>`).join('')}</select>
          <span class="spacer"></span><button type="button" class="btn primary" data-lb="executer" title="Ctrl+↵"></button></div>
        <div id="lbCode" class="lb-code"></div>
        <details class="lb-plus" ${L.entree || L.fichiers.length ? 'open' : ''}><summary>${tr('Données et saisie')}</summary>
          <label class="fld"><span>${tr("Ce que le programme lira au clavier")}</span><textarea id="lbEntree" rows="2" data-sans-voix>${esc(L.entree || '')}</textarea></label>
          <div class="lb-fichiers">${L.fichiers.map((f, i) => `<span class="chip">${esc(f.nom)}<button type="button" class="x" data-lb="oter" data-i="${i}" aria-label="${tr('Retirer')}">${icon('x')}</button></span>`).join('')}<label class="btn sm">${icon('paperclip')} ${tr('Ajouter un fichier')}<input type="file" id="lbFichier" multiple hidden></label></div></details></section>
      <section class="st-card lb-res"><div class="st-card-h">${icon('flask')}<div><h3>${tr('Résultat')}</h3><small>${tr('Enfermé : ni Internet, ni tes fichiers. Rien n\'est gardé après l\'essai.')}</small></div></div><div id="lbRes" aria-live="polite"></div></section>
      <details class="st-card lb-langs" ${L.aRetirer !== undefined ? 'open' : ''}><summary>${tr('Ajouter ou retirer des langages')}</summary>${installerHTML(false)}</details></div>`;
    editeur(); boutons(); montrer(); avancement();
  }
  function editeur() {
    const h = $('#lbCode'); if (!h) return;
    const doc = L.codes[L.langue] ?? EXEMPLES.find((x) => x[2] === L.langue)?.[3] ?? '';
    const change = (t) => { L.codes[L.langue] = t; clearTimeout(L.min); L.min = setTimeout(garder, 400); };
    if (!window.CM) { Studio.loadCM().then(() => h.isConnected && editeur()); return; }
    L.editeur?.destroy(); h.textContent = '';
    L.editeur = CM.createEditor(h, { doc, name: 'essai.' + EXT[L.langue], onChange: change, onSave: executer });
  }
  function boutons() {
    const b = $('[data-lb="executer"]', L.zone); if (!b) return;
    b.innerHTML = L.occupe ? `${icon('stop')} ${tr('Arrêter')}` : `${icon('play')} ${tr('Exécuter')}`;
  }
  function montrer() {
    const z = $('#lbRes'); if (!z) return;
    z.innerHTML = L.occupe ? `<p class="sub"><span class="spin"></span> ${tr('Exécution…')}</p>` : L.resultat ? `${resultatHTML(L.resultat)}<button type="button" class="btn sm" data-lb="demander">${icon('chat')} ${L.resultat.ok ? tr("Me l'expliquer") : tr("Comprendre l'erreur")}</button>` : `<p class="fine">${tr('Choisis un exemple ou écris le tien, puis exécute.')}</p>`;
  }
  async function executer() {
    if (L.occupe) { api('/api/labo/arreter', { json: {} }).catch(() => {}); return; }
    const code = L.editeur ? L.editeur.getDoc() : L.codes[L.langue] || '';
    L.entree = $('#lbEntree')?.value || ''; garder();
    L.occupe = true; L.resultat = null; boutons(); montrer();
    try { L.resultat = await lancer(L.langue, code, { entree: L.entree, fichiers: L.fichiers }); L.dernier = { langue: L.langue, code }; } catch (e) { toast(e.message, { error: true }); }
    L.occupe = false; boutons(); montrer();
    if (innerWidth < 900) $('.lb-res', L.zone)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
  function texteDe(r) { return r.elements.filter((e) => e.t === 'out' || e.t === 'err' || e.t === 'latex').map((e) => e.x).join('\n').slice(0, 3000); }
  function demander() {
    const { langue, code } = L.dernier, r = L.resultat, t = texteDe(r);
    setMode('chat'); newChat();
    const i = $('#input');
    i.value = `${r.ok ? tr("Explique-moi pas à pas ce que fait ce programme et ce que montre son résultat.") : tr("Explique-moi cette erreur et propose une correction.")}\n\n\`\`\`${langue}\n${code}\n\`\`\`${t ? `\n\n${tr('Résultat')} :\n\`\`\`\n${t}\n\`\`\`` : ''}`;
    i.dispatchEvent(new Event('input', { bubbles: true })); i.focus();
  }
  async function clic(e) {
    const b = e.target.closest('[data-lb]'); if (!b) return; const g = b.dataset.lb;
    if (g === 'executer') return executer();
    if (g === 'demander') return demander();
    if (g === 'fichier') return telecharger(L.resultat.elements[+b.dataset.i]);
    if (g === 'oter') { L.fichiers.splice(+b.dataset.i, 1); L.entree = $('#lbEntree').value; return dessiner(); }
    if (g === 'retirer') {   // deux appuis : le premier demande confirmation
      const p = b.dataset.p; if (L.aRetirer !== p) { L.aRetirer = p; return dessiner(); }
      L.aRetirer = null; try { await api('/api/labo/installer?paquet=' + p, { method: 'DELETE' }); } catch (x) { toast(x.message, { error: true }); } return suivre();
    }
    if (g === 'installer') { try { await api('/api/labo/installer', { json: { paquets: b.dataset.p.split(',') } }); L.etat = await api('/api/labo'); dessiner(); suivre(); } catch (x) { toast(x.message, { error: true }); } }
  }
  function change(e) {
    if (e.target.id === 'lbLangue') { L.langue = e.target.value; L.resultat = null; garder(); editeur(); montrer(); }
    if (e.target.id === 'lbExemple' && e.target.value !== '') { const x = EXEMPLES[+e.target.value]; L.langue = x[2]; L.codes[x[2]] = x[3]; $('#lbLangue').value = x[2]; e.target.value = ''; L.resultat = null; garder(); editeur(); montrer(); }
    if (e.target.id === 'lbFichier') lire([...e.target.files]);
  }
  async function lire(fs) {
    for (const f of fs.slice(0, 10)) {
      if (f.size > 20e6) { toast(tr('Fichier trop lourd (20 Mo au plus).'), { error: true }); continue; }
      const d = await new Promise((r) => { const l = new FileReader(); l.onload = () => r(l.result.split(',')[1] || ''); l.readAsDataURL(f); });
      L.fichiers = [...L.fichiers.filter((x) => x.nom !== f.name), { nom: f.name, data: d }];
    }
    L.entree = $('#lbEntree')?.value || ''; dessiner();
  }
  function avancement() {
    const z = $('#lbProg'), j = L.etat.installation; if (!z || !j) return;
    const p = j.total ? Math.round(100 * j.done / j.total) : 0; z.innerHTML = `<progress max="100" value="${p}"></progress><small>${tr('Installation…')} ${esc(j.file ? tr(j.file) : '')} · ${p} %</small>`;
  }
  async function suivre() {
    clearTimeout(L.suivi);
    try { L.etat = await api('/api/labo'); } catch { /* réessaie */ }
    const j = L.etat.installation;
    if (j?.status === 'running') { avancement(); L.suivi = setTimeout(suivre, 900); return; }
    if (j?.error) toast(I18N.err(j.errorCode, null, j.error), { error: true });
    if (S.status) S.status.labo = pretes().map((x) => x.id);
    dessiner();
  }

  // ── blocs de code des conversations ──
  const deBloc = (lang) => { const l = ALIAS[String(lang).toLowerCase()] || String(lang).toLowerCase(); return (S.status?.labo || []).includes(l) ? l : null; };
  const bouton = (lang) => { const l = deBloc(lang); return l ? `<button type="button" class="lb-mod" title="${tr('Modifier le code avant de l\'exécuter')}">${icon('pencil')}<span>${tr('Modifier')}</span></button><button type="button" class="lb-run" data-lang="${l}" title="${tr('Exécuter dans le laboratoire')}">${icon('play')}<span>${tr('Exécuter')}</span></button>` : ''; };
  document.addEventListener('click', async (e) => {
    const f = e.target.closest('.lb-bloc [data-lb="fichier"]'); if (f) return telecharger(f.closest('.lb-bloc').resultat.elements[+f.dataset.i]);
    const mo = e.target.closest('.lb-mod');
    if (mo) { const c = mo.closest('.codeblock').querySelector('pre code'); c.contentEditable = 'plaintext-only'; c.spellcheck = false; c.setAttribute('role', 'textbox'); c.focus(); return; }
    const b = e.target.closest('.lb-run'); if (!b || b.disabled) return;
    const bloc = b.closest('.codeblock'), code = bloc.querySelector('pre code').textContent;
    let z = bloc.nextElementSibling; if (!z?.classList.contains('lb-bloc')) { z = document.createElement('div'); z.className = 'lb-bloc'; bloc.after(z); }
    b.disabled = true; z.innerHTML = `<p class="sub"><span class="spin"></span> ${tr('Exécution…')}</p>`;
    try { z.resultat = await lancer(b.dataset.lang, code); z.innerHTML = resultatHTML(z.resultat); } catch (x) { z.innerHTML = `<pre class="lb-err">${esc(x.message)}</pre>`; }
    b.disabled = false;
  });
  window.Labo = { monter, bouton, lancer, resultatHTML, texteDe, telecharger, nom, prete, L };
})();
