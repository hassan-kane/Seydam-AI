"""Paillasses : calculs justes, chaque expérience tient à tous ses réglages, catalogue du modèle accordé à l'interface, cahier de chacun."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from seydam import config, paillasses
from test_auth import PW, PW2, app, client, home, login  # noqa: F401

UI = Path(__file__).resolve().parents[1] / "seydam" / "ui"
FAUX_NAVIGATEUR = r"""
global.window = global; const fs = require('fs'), ui = %s;
global.nt = (s) => s; global.tr = (s, a) => s.replace(/\{(\w+)\}/g, (m, k) => (a && a[k] !== undefined ? a[k] : m)); global.esc = (s) => String(s).replace(/[&<>"]/g, (c) => '&#' + c.charCodeAt(0) + ';');
global.I18N = { number: (x, o) => new Intl.NumberFormat('fr', o).format(x), lang: 'fr' }; global.icon = () => ''; global.md = (s) => s; global.S = {}; global.api = async () => ({ modeles: [] }); global.localStorage = { getItem() { return null; }, setItem() {} };
global.MutationObserver = class { observe() {} }; global.document = { documentElement: {}, createElement: () => ({}) }; global.Labo = { prete: () => true, L: {} }; global.$ = () => null; global.$$ = () => [];
for (const f of ['sciences.js', 'paillasses.js', 'paillasses-chimie.js', 'paillasses-autres.js', 'virtuelles.js']) (0, eval)(fs.readFileSync(ui + '/' + f, 'utf-8'));
const dire = (x) => console.log(JSON.stringify(x));
"""


def _node(tmp_path, code):
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    js = tmp_path / "t.js"
    js.write_text(FAUX_NAVIGATEUR % json.dumps(str(UI)) + code, encoding="utf-8")
    r = subprocess.run([node, str(js)], capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_calculs_connus(tmp_path):
    r = _node(tmp_path, r"""
const X = Sciences, eq = (s) => { const r = X.equilibrer(s); return [r.gauche.map((x) => x.n), r.droite.map((x) => x.n)]; }, rate = (f) => { try { f(); return 'accepté'; } catch (e) { return e.message; } };
dire({ propane: eq('C3H8 + O2 -> CO2 + H2O'), permanganate: eq('MnO4^- + Fe^2+ + H^+ -> Mn^2+ + Fe^3+ + H2O'), impossible: rate(() => X.equilibrer('H2 + O2 -> CO2')),
  glucose: X.masse('C6H12O6'), sulfate: X.masse('CuSO4·5H2O'), elements: X.ELEMENTS.length, ph: [[.1, 25, .1, 0], [.1, 25, .1, 12.5, 4.76], [.1, 25, .1, 25, 4.76], [.1, 25, .1, 25], [.1, 25, .1, 50]].map((a) => X.ph(...a)),
  carre: X.expression('-x^2').val(3), implicite: X.expression('2x^2+3x-1').val(2), code: rate(() => X.expression('alert(1)')), binomiale: X.binomiale(10, .5, 5), implique: X.logique('A => B').lignes.map((l) => l.at(-1)),
  vigenere: X.vigenere('ATTACKATDAWN', 'LEMON'), tri: ['bulles', 'insertion', 'selection', 'rapide'].map((m) => X.trier([5, 3, 9, 1, 7, 2], m).etapes.at(-1)[0].join('')) });""")
    assert r["propane"] == [[1, 5], [3, 4]] and r["permanganate"] == [[1, 5, 8], [1, 5, 4]] and r["impossible"] != "accepté"
    assert abs(r["glucose"] - 180.156) < .01 and abs(r["sulfate"] - 249.68) < .02 and r["elements"] == 118
    assert all(abs(a - b) < .02 for a, b in zip(r["ph"], (1.0, 4.76, 8.73, 7.0, 12.52)))
    assert r["carre"] == -9 and r["implicite"] == 13 and r["code"] != "accepté" and abs(r["binomiale"] - .24609) < 1e-4
    assert [bool(x) for x in r["implique"]] in ([True, True, False, True], [True, False, True, True]) and r["vigenere"] == "LXFOPVEFRNHR" and set(r["tri"]) == {"123579"}


def test_chaque_experience_tient(tmp_path):
    """Réglages de départ, puis chaque curseur à ses deux bouts et chaque choix : jamais d'erreur imprévue ni de NaN à l'écran."""
    r = _node(tmp_path, r"""
const maux = [], ids = [...Paillasses.LISTE.keys()]; let n = 0;
for (const p of Paillasses.LISTE.values()) {
  const v0 = Paillasses.valeurs(p, {}), cas = [v0];
  for (const c of p.champs) { if (c.g === 'n') cas.push({ ...v0, [c.k]: c.min }, { ...v0, [c.k]: c.max }); if (c.g === 'c') for (const [a] of typeof c.opts === 'function' ? c.opts(v0) : c.opts) cas.push({ ...v0, [c.k]: a }); if (c.g === 't' || c.g === 'z') cas.push({ ...v0, [c.k]: '' }, { ...v0, [c.k]: '<img src=x onerror=1> ;;' }); }
  if (p.faire && !p.monter) for (const c of cas) for (const t of p.duree ? [0, p.duree(c)] : [0]) {
    n++; let r; try { r = p.faire(Paillasses.valeurs(p, c), t, { v: c, p, o: {}, el: {} }) || {}; } catch (e) { if (Paillasses.dire(e) === e.message) maux.push([p.id, e.message, c]); continue; }
    const h = (r.html || '') + JSON.stringify(r.vals || []); if (/NaN|undefined|Infinity|<img/.test(h)) maux.push([p.id, h.match(/.{0,30}(NaN|undefined|Infinity|<img).{0,20}/)[0], c]);
  }
}
dire({ maux: maux.slice(0, 12).map((m) => JSON.stringify(m).slice(0, 300)), n, ids, champs: Object.fromEntries([...Paillasses.LISTE.values()].map((p) => [p.id, p.champs.map((c) => [c.k, c.g, c.min, c.max, c.g === 'c' && typeof c.opts !== 'function' ? c.opts.map((o) => o[0]) : null])])) });""")
    assert r["maux"] == [] and r["n"] > 250
    # le catalogue donné au modèle parle des mêmes expériences et des mêmes réglages
    assert set(r["ids"]) == set(paillasses.CATALOGUE)
    for i, (_q, _m, reglages) in paillasses.CATALOGUE.items():
        champs = {c[0]: c for c in r["champs"][i]}
        for k, dit in reglages.items():
            assert k in champs, (i, k)
            if dit and not isinstance(dit[0], str):
                assert champs[k][1] == "n" and champs[k][2] <= dit[0] and dit[1] <= champs[k][3], (i, k, champs[k])
            elif dit and champs[k][4]:
                assert set(dit) <= set(champs[k][4]), (i, k, champs[k][4])


def test_choisir():
    for texte, attendu in {"Explique-moi le dosage d'un acide par une base": "titrage", "Comment équilibrer une réaction chimique ?": "equation", "La loi d'Ohm et les circuits en dérivation": "circuit",
                           "Les réseaux de neurones": "neurones", "la décroissance radioactive du carbone 14": "radioactivite", "photosynthèse et enzymes": "enzyme", "Le tri à bulles": "tri"}.items():
        assert paillasses.choisir(texte)[0][0] == attendu, texte
    for texte in ("Écris une lettre de motivation", "Quel temps fait-il à Bamako ?", "Quelle est la capitale du Mali ?", "Corrige mon courriel", "Je travaille sur un nouveau projet"):
        assert paillasses.pour_modele(texte) == "", texte
    dit = paillasses.pour_modele("les oscillations d'un ressort", True)
    assert '{"id": "ressort"}' in dit and "k 1-200" in dit and len(dit) < 1600


def test_bloc_ajoute_a_une_lecon():
    lecon = "Un ressort exerce une force proportionnelle à son allongement : la loi de Hooke. Il oscille."
    b = paillasses.bloc_manquant("Le ressort et la loi de Hooke", lecon)
    assert json.loads(re.search(r"```paillasse\n(.+)\n```", b)[1]) == {"id": "ressort"}
    assert not paillasses.bloc_manquant("Le ressort et la loi de Hooke", lecon + b) and not paillasses.bloc_manquant("L'imparfait", "Une leçon de grammaire")


def test_cahier(home, monkeypatch):  # noqa: F811
    from seydam import auth
    monkeypatch.setattr(config.P, "home", home); monkeypatch.setattr(paillasses, "MAX_NOTES", 3)
    for i in range(4):
        n = paillasses.noter("awa", {"paillasse": "ressort", "valeurs": {"k": i}, "note": "x" * 9000, "resultats": [["Période", "1 s"], "faux"]})
    assert len(n["note"]) == 4000 and n["resultats"] == [["Période", "1 s"]]
    assert [x["valeurs"]["k"] for x in paillasses.notes("awa")] == [3, 2, 1] and paillasses.notes("moussa") == []
    paillasses.effacer("moussa", n["id"]); assert len(paillasses.notes("awa")) == 3
    paillasses.effacer("awa", n["id"]); assert len(paillasses.notes("awa")) == 2
    for faux in ({"paillasse": "inconnue", "valeurs": {}}, {"paillasse": "ressort", "valeurs": 3}, {"paillasse": "ressort", "valeurs": {str(i): "é" * 40_000 for i in range(9)}}):
        with pytest.raises(ValueError):
            paillasses.noter("awa", faux)


def test_cahier_par_le_web(app):  # noqa: F811
    from seydam import auth
    auth.create_user("awa", PW, "admin"); auth.create_user("moussa", PW2, "membre")
    a, m = client(app), client(app, "10.1.2.4"); login(a, "awa", PW); login(m, "moussa", PW2)
    assert client(app, "10.1.2.5").get("/api/labo/cahier").status_code == 401
    n = a.post("/api/labo/cahier", json={"paillasse": "titrage", "valeurs": {"vb": 20}, "note": "virage"}).json()
    assert a.get("/api/labo/cahier").json()["notes"][0]["note"] == "virage" and m.get("/api/labo/cahier").json()["notes"] == []
    m.delete(f"/api/labo/cahier/{n['id']}"); assert len(a.get("/api/labo/cahier").json()["notes"]) == 1
    assert a.post("/api/labo/cahier", json={"paillasse": "rien", "valeurs": {}}).status_code == 400
