"""Diagrammes : bloc isolé, code encore en cours d'arrivée, réparation prudente des libellés, bibliothèque sans exécution de texte."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).parents[1] / "seydam" / "ui"
DEBUT = """global.document={documentElement:{dataset:{}},addEventListener(){}};global.window={};global.MutationObserver=class{observe(){}};
global.matchMedia=()=>({matches:false,addEventListener(){}});global.tr=(x)=>x;global.icon=()=>'';global.esc=(s)=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
require(process.argv[1]);const D=window.Diagrammes;"""


def js(code):
    if not shutil.which("node"):
        pytest.skip("Node absent")
    r = subprocess.run(["node", "-e", DEBUT + code, str(UI / "diagrammes.js")], capture_output=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_reparation_prudente():
    cas = {"A[a (b)] --> B{x: y}": 'A["a (b)"] --> B{"x: y"}', "A -->|oui (1)| B": 'A -->|"oui (1)"| B'}
    intacts = ["A[(base)]", "A[[sous]]", "A((rond))", "A{{hexa}}", 'A["ok (x)"]', "A[/entree (x)/]", "A[simple]"]
    r = js(f"console.log(JSON.stringify({json.dumps(list(cas) + intacts)}.map(D.reparer)))")
    assert r == list(cas.values()) + intacts


def test_contenu_echappe():
    h = js("""console.log(JSON.stringify(D.bloc('A["<img src=x onerror=alert(1)>"]')))""")
    assert "<img" not in h and "&lt;img" in h
    assert js("console.log(JSON.stringify([D.est('mermaid'),D.est('Mermaid'),D.est('js'),D.est()]))") == [True, True, False, False]


def test_bibliotheque_compatible_avec_la_politique_de_securite():
    s = (UI / "mermaid.js").read_text(encoding="utf-8")
    assert not re.search(r"\beval\(|new Function\(", s)
    assert "securityLevel: 'strict'" in (UI / "diagrammes.js").read_text(encoding="utf-8")
    assert "MIT" in (UI / "mermaid.LICENSE.txt").read_text(encoding="utf-8")


def test_le_langage_d_un_bloc_est_garde_dans_un_document():
    from seydam import documents, office
    nom, data = office.create({"filename": "notes.md", "blocks": [{"type": "code", "lang": "mermaid", "text": "flowchart LR\n A --> B"}, {"type": "code", "lang": "x`y", "text": "z"}]})
    s = data.decode()
    assert "```mermaid" in s and "x`y" not in s
    assert [b.get("lang") for b in documents.Markdown(data).blocs()][0] == "mermaid"
