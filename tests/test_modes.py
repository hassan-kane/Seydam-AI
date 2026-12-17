"""Façons de travailler : Atelier guidé / libre (mode par dossier, liste de tâches, commandes « / », « @ », « ! ») et Studio projet / libre."""
import re

import pytest

from seydam import modes, studio
from seydam.config import P
from seydam.workspace import Workspace, WorkspaceError


@pytest.fixture()
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"; h.mkdir()
    monkeypatch.setattr(P, "home", h)
    return h


def test_mode_per_folder_persists(home, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"; a.mkdir(); b.mkdir()
    assert modes.get_mode(str(a)) == "guide"
    modes.set_mode(str(a), "libre")
    assert modes.get_mode(str(a)) == "libre" and modes.get_mode(str(a / ".")) == "libre" and modes.get_mode(str(b)) == "guide"
    modes.set_mode(str(a), "guide")
    assert modes.get_mode(str(a)) == "guide"
    with pytest.raises(ValueError):
        modes.set_mode(str(a), "autre")
    assert (home / "atelier-modes.json").exists()


def test_plan_tool_normalizes_and_reports():
    items = modes.normalize_plan({"taches": [{"titre": " Lire  le code ", "etat": "fait"}, {"titre": "Corriger", "etat": "en_cours"},
                                             {"title": "Tester", "status": "in_progress"}, {"titre": "", "etat": "fait"}, "- [x] Résumer"]})
    assert items == [{"title": "Lire le code", "status": "done"}, {"title": "Corriger", "status": "doing"},
                     {"title": "Tester", "status": "todo"}, {"title": "Résumer", "status": "done"}]  # une seule tâche en cours
    txt, ev = modes.plan_result({"taches": [{"titre": "A", "etat": "fait"}, {"titre": "B", "etat": "en_cours"}]})
    assert ev["summary"] == "1/2 faites" and "En cours : B" in txt and ev["plan"][1]["status"] == "doing"
    assert modes.unfinished(ev["plan"]) == ["B"]
    txt, ev = modes.plan_result({"taches": []})
    assert "Erreur" in txt and "plan" not in ev
    assert modes.PLAN_TOOL["function"]["name"] == modes.PLAN_NAME
    assert modes.asks_user("J'ai deux options.\nLaquelle préfères-tu ?") and not modes.asks_user("Fait.")


def test_slash_commands_expand(tmp_path):
    root = tmp_path / "p"; root.mkdir()
    (root / "tests").mkdir()
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("print('bonjour')\n", encoding="utf-8")
    t = modes.expand("/plan ajouter un export CSV", root)
    assert "plan_taches" in t and "NE MODIFIE AUCUN fichier" in t and t.endswith("Demande : ajouter un export CSV")
    t = modes.expand("/tests", root)
    assert "python -m pytest -q" in t and "corrige" in t
    t = modes.expand("Explique @src/app.py, merci.", root)
    assert t.startswith("Explique @src/app.py, merci.") and "[Fichier « src/app.py » joint" in t and "print('bonjour')" in t
    assert "Dossier « src »" in modes.expand("regarde @src", root)
    # chemins hors du dossier, adresses e-mail et fichiers absents : ignorés
    for s in ("écris à moi@exemple.fr", "lis @../secret.txt", "lis @absent.py"):
        assert modes.expand(s, root) == s
    assert modes.expand("Bonjour", root) == "Bonjour"
    assert modes.expand("!git log @src", root) == "!git log @src"
    assert modes.direct_command("!git status") == "git status" and modes.direct_command("! ") is None and modes.direct_command("git") is None


def test_detect_tests(tmp_path):
    def d(**files):
        r = tmp_path / str(len(list(tmp_path.iterdir()))); r.mkdir()
        for k, v in files.items():
            (r / k.replace("_dot_", ".")).write_text(v, encoding="utf-8")
        return modes.detect_tests(r)
    assert d(package_dot_json='{"scripts": {"test": "vitest run"}}') == "npm test"
    assert d(package_dot_json='{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}') is None
    # interpréteur réellement disponible : « python » sous Windows et sur la CI, « python3 » sur les Linux sans « python »
    assert re.fullmatch(r"(python3?|py) -m pytest -q", d(test_calc_dot_py="def test_x(): pass"))
    assert d(Cargo_dot_toml="[package]") == "cargo test"
    assert d(go_dot_mod="module x") == "go test ./..."
    assert d(Makefile="all:\n\techo\ntest:\n\techo ok\n") == "make test"
    assert d(readme_dot_md="rien") is None


def test_file_completion(tmp_path):
    root = tmp_path / "c"; root.mkdir()
    (root / "src").mkdir(); (root / "node_modules").mkdir()
    (root / "src" / "main.py").write_text("", encoding="utf-8")
    (root / "main.md").write_text("", encoding="utf-8")
    (root / "node_modules" / "main.js").write_text("", encoding="utf-8")
    assert modes.list_files(root, "main") == ["main.md", "src/main.py"]
    assert "src/" in modes.list_files(root, "")


def test_studio_free_mode(tmp_path):
    root = tmp_path / "libre"; root.mkdir()
    meta = studio.create(str(root), "Libre", "web", "debutant", "Une page météo", mode="libre")
    assert meta["mode"] == "libre" and meta["step"] == "idee"
    ws = Workspace(str(root), "t")
    ws.guard = studio.write_guard(meta)
    ws.call("write_file", {"path": "index.html", "content": "<h1>Météo</h1>"})  # pas de verrou d'étape en mode libre
    with pytest.raises(WorkspaceError):
        ws.call("write_file", {"path": ".seydam/projet.json", "content": "{}"})
    p = studio.prompt(root, meta, {"toolchains": []})
    assert "mode LIBRE" in p and "index.html" in p and "Une page météo" in p and "Étape en cours" not in p
    assert studio.state(root, meta)["preview"]  # l'aperçu suit dès qu'il y a une page
    # bascule vers « Projet » : les étapes reprennent, en tenant compte de l'existant
    meta = studio.update_meta(root, meta, {"mode": "projet"})
    assert meta["mode"] == "projet" and meta["existing"] is True
    ws.guard = studio.write_guard(meta)
    with pytest.raises(WorkspaceError, match="refusée"):
        ws.call("write_file", {"path": "app.js", "content": "1"})
    assert "Étape en cours" in studio.prompt(root, meta, {"toolchains": [], "works": []})
    (tmp_path / "x").mkdir()
    assert studio.create(str(tmp_path / "x"), "x", "web", "debutant")["mode"] == "projet"  # par défaut : Projet
