"""Réglages en six groupes : chaque page est rangée une seule fois, dessinée par du code, et protégée comme avant."""
import re
from pathlib import Path

UI = Path(__file__).parent.parent / "seydam" / "ui"
JS = (UI / "reglages.js").read_text(encoding="utf-8")
PAGES = re.findall(r"^    (\w+): \['", JS.split("const PAGES = {")[1].split("\n  };")[0], re.M)
GROUPES = [re.findall(r"'(\w+)'", g) for g in re.findall(r"nt\('[^']*'\), \[([^\]]*)\]\],", JS.split("const GROUPES = [")[1].split("\n  ];")[0])]


def test_chaque_page_a_sa_place():
    assert len(GROUPES) == 6 and sorted(p for g in GROUPES for p in g) == sorted(PAGES)
    code = "".join((UI / f"{f}.js").read_text(encoding="utf-8") for f in ("app", "auth", "org", "gouvernance", "charte"))
    for p in set(PAGES) - {"raccourcis", "capacites", "maj"}:      # ceux-là ouvrent un autre panneau
        assert f"currentTab === '{p}'" in code, p


def test_les_liens_menent_a_une_page_qui_existe():
    for f in UI.glob("*.js"):
        if f.stem not in ("mermaid", "codemirror", "xterm"):
            for t in re.findall(r"(?:openSettings\??\.?|\breglage)\('([\w:]+)'\)", f.read_text(encoding="utf-8")):
                assert t in PAGES or t.startswith("g:"), (f.name, t)


def test_pages_reservees():
    droits = JS.split("const DROITS = {")[1].split("};")[0]
    for p in ("providers", "tools", "learn", "web", "system", "charte", "docs", "models", "org", "gouv", "pilot"):
        assert f"{p}: ['" in droits, p
