"""Licence de Seydam et mentions des composants tiers : présentes, complètes, livrées et lisibles depuis l'interface."""
import re
from pathlib import Path

from seydam.relais import GERES

RACINE = Path(__file__).resolve().parents[1]
TIERS = (RACINE / "seydam/ui/licences-tiers.txt").read_text(encoding="utf-8")


def test_licence_livree_avec_chaque_version():
    texte = (RACINE / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in texte and "Copyright 2026 Seydam Group" in texte
    assert "Apache ECharts" in (RACINE / "NOTICE").read_text(encoding="utf-8")
    assert {"LICENSE", "NOTICE"} <= set(GERES)


def test_chaque_bibliotheque_python_est_citee():
    lignes = (RACINE / "requirements.txt").read_text(encoding="utf-8-sig").splitlines()
    noms = [re.split(r"[<>=!~;\[ ]", x)[0] for x in lignes if x.strip() and not x.startswith("#")]
    assert len(noms) > 20 and not [n for n in noms if not re.search(rf"\b{re.escape(n)}\b", TIERS)]


def test_chaque_composant_copie_est_cite():
    ui = RACINE / "seydam/ui"
    attendus = {"monaco": "Monaco Editor", "pdfjs": "PDF.js"}
    assert {d.name for d in (ui / "vendor").iterdir() if d.is_dir()} == set(attendus)
    for nom in (*attendus.values(), "CodeMirror", "xterm.js", "Lucide", "Mermaid", "JSZip", "docx-preview", "pptx-renderer", "Caveat", "Poppins"):
        assert nom in TIERS, nom
    for chemin in re.findall(r"seydam/[\w./-]+\w", TIERS):   # aucun renvoi vers un fichier absent
        assert (RACINE / chemin).exists(), chemin


def test_lisibles_depuis_l_interface():
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient
    from seydam import server
    app = FastAPI()
    app.get("/ui/licence.txt")(server.licence)
    app.get("/ui/{name}")(server.ui_file)
    c = TestClient(app)
    for url, mot in (("/ui/licence.txt", "Apache License"), ("/ui/licences-tiers.txt", "Bibliothèques Python")):
        r = c.get(url)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain; charset=utf-8") and mot in r.text
