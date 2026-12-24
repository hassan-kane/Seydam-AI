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
