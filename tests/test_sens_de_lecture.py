"""Affichage de droite à gauche : les feuilles de style parlent de début et de fin, jamais de gauche et de droite."""
import re
from pathlib import Path

UI = Path(__file__).parent.parent / "seydam" / "ui"
# terminal et toile de dessin : toujours de gauche à droite
FEUILLES = [f for f in sorted(UI.glob("*.css")) if f.name not in ("xterm.css", "design.css")]


def test_styles_sans_gauche_ni_droite():
    fautes = []
    for f in FEUILLES:
        for n, ligne in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"(?<![\w-])(margin|padding|border)-(left|right)(?=[-:])|text-align: *right", ligne) \
                    or (re.search(r"[;{\s](left|right):", ligne) and "left: 50%" not in ligne):
                fautes.append(f"{f.name}:{n}: {ligne.strip()[:90]}")
    assert not fautes, "utilise margin-inline-start, inset-inline-end… :\n" + "\n".join(fautes)


def test_sens_pose_avec_la_langue():
    js = (UI / "i18n.js").read_text(encoding="utf-8")
    assert "documentElement.dir = RTL.has(l)" in js and "'ar'" in js


def test_catalogue_arabe_complet_et_propre():
    """Les six formes du pluriel arabe, des chiffres 0-9, et ni voyelles inutiles ni autre alphabet."""
    import json
    cat = json.loads((UI / "locales" / "ar.json").read_text(encoding="utf-8"))
    for k, v in cat.items():
        if isinstance(v, dict):
            assert set(v) == {"zero", "one", "two", "few", "many", "other"}, k
        for t in v.values() if isinstance(v, dict) else [v]:
            assert not re.search("[\u064c-\u0650\u0660-\u0669\u0400-\u04ff\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", t), (k, t)
