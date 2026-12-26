"""Balises HTML écrites par le modèle au milieu du texte : jamais montrées brutes."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "seydam" / "ui"
CAS = [
    ("Un<br>deux<br/>trois", "Un\ndeux\ntrois"),
    ("| a | b |\n|---|---|\n| x<br>y | <p>z</p> |", "| a | b |\n|---|---|\n| x\u0003y |  z  |"),
    ("<p>Bonjour <b>toi</b></p><p>Fin</p>", "\n\nBonjour **toi**\n\nFin\n\n"),
    ("- un<br>suite\n- deux", "- un\u0003suite\n- deux"),
    ("<ul><li>a</li><li>b</li></ul>", "\n\n- a\n- b\n\n"),
    ("H<sub>2</sub>O et x<sup>2</sup>", "H₂O et x²"),
    ("La balise `<br>` va à la ligne", "La balise `<br>` va à la ligne"),
    ("a&nbsp;b &amp; c", "a b & c"),
    ("si a < b et c > d", "si a < b et c > d"),
    ("List<String> x", "List<String> x"),
    ("en cours<br", "en cours"),
    ("<table><tr><th>N</th></tr><tr><td>1</td></tr></table>", "\n\n| N |\n| --- |\n| 1 |\n\n"),
]


def test_html_ramene_au_markdown(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    js = tmp_path / "t.js"
    js.write_text(f"const R=require({json.dumps(str(UI / 'render.js'))});console.log(JSON.stringify({json.dumps([c[0] for c in CAS])}.map(R.sansHtml)))", encoding="utf-8")
    r = subprocess.run([node, str(js)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    for (src, attendu), vu in zip(CAS, json.loads(r.stdout)):
        assert vu == attendu, src


LISTES = [
    ("1. A\n\n2. B\n\n3. C", "<ol><li>A</li><li>B</li><li>C</li></ol>"),                                            # lignes vides entre les points
    ("1. **A**\n   - x\n   - y\n2. B", "<ol><li><b>A</b><ul><li>x</li><li>y</li></ul></li><li>B</li></ol>"),            # sous-points
    ("1. A\n\n   suite\n\n2. B", "<ol><li>A<p>suite</p></li><li>B</li></ol>"),
    ("1. A\n- x\n- y\n\n2. B", '<ol><li>A</li></ol><ul><li>x</li><li>y</li></ul><ol start="2"><li>B</li></ol>'),       # sous-points sans retrait : le numéro écrit est gardé
    ("1. A\n\ntexte\n\n1. B\n\ntexte\n\n1. C", '<ol><li>A</li></ol><p>texte</p><ol start="2"><li>B</li></ol><p>texte</p><ol start="3"><li>C</li></ol>'),
    ("1. A\n\n## T\n\n1. B", "<ol><li>A</li></ol><h3>T</h3><ol><li>B</li></ol>"),                                      # autre partie : on repart de 1
    ("1. A\n2. B\n\nfin", "<ol><li>A</li><li>B</li></ol><p>fin</p>"),
    ("- a\n  - b\n    - c\n- d", "<ul><li>a<ul><li>b<ul><li>c</li></ul></li></ul></li><li>d</li></ul>"),
    ("1. A\n```py\nx\n```\n2. B", "<ol><li>A[code]</li><li>B</li></ol>"),
    ("1. A\n```py\nx\n```\nfin", "<ol><li>A</li></ol>[code]<p>fin</p>"),
    ("- a", "<ul><li>a</li></ul>"),
]


def test_listes_numerotees(tmp_path):
    """« 1, 1, 1 » au lieu de « 1, 2, 3 » : une ligne vide ou un sous-point faisait repartir la numérotation."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node absent")
    app = (UI / "app.js").read_text(encoding="utf-8")
    code = app[app.index("function inline(s, cites)"):app.index("function splitThink")]
    code = code.replace(code[code.index("function codeBlock"):code.index("const PUCE")], "function codeBlock() { return '[code]'; }\n")
    js = tmp_path / "t.js"
    js.write_text(f"const R=require({json.dumps(str(UI / 'render.js'))}),esc=R.esc,window={{}};{code};console.log(JSON.stringify({json.dumps([c[0] for c in LISTES])}.map((x)=>md(x))))", encoding="utf-8")
    r = subprocess.run([node, str(js)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    for (src, attendu), vu in zip(LISTES, json.loads(r.stdout)):
        assert vu.replace(' dir="auto"', "") == attendu, src
