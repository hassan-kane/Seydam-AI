"""Studio : projet, verrou d'écriture par étape, plan, points de restauration, aperçu, lancement."""
import shutil
import time

import httpx
import pytest

from seydam import profile, studio
from seydam.workspace import Workspace, WorkspaceError


@pytest.fixture()
def proj(tmp_path):
    root = tmp_path / "mon-jeu"
    root.mkdir()
    meta = studio.create(str(root), "Mon jeu", "jeu", "debutant", "Un petit jeu de plateforme")
    return root, meta


def test_create_and_state(proj):
    root, meta = proj
    assert meta["step"] == "idee" and (root / ".seydam" / "projet.json").exists()
    s = studio.state(root, meta)
    assert [x["id"] for x in s["steps"]][:3] == ["idee", "cadrage", "specs"]
    with pytest.raises(WorkspaceError):
        studio.create(str(root), "x", "web", "debutant")


def test_guard_no_code_before_plan(proj):
    root, meta = proj
    meta["step"] = "specs"
    ws = Workspace(str(root), "t")
    ws.guard = studio.write_guard(meta)
    ws.call("write_file", {"path": "SPEC.md", "content": "# Spec\n"})
    with pytest.raises(WorkspaceError, match="refusée"):
        ws.call("write_file", {"path": "main.py", "content": "print(1)"})
    with pytest.raises(WorkspaceError):
        ws.call("run_command", {"command": "echo hi"})
    with pytest.raises(WorkspaceError):
        ws.call("write_file", {"path": ".seydam/projet.json", "content": "{}"})
    meta["step"] = "maquettes"
    ws.guard = studio.write_guard(meta)
    ws.call("write_file", {"path": "maquettes/01-accueil.html", "content": "<h1>ok</h1>"})
    meta["step"] = "construction"
    ws.guard = studio.write_guard(meta)
    ws.call("write_file", {"path": "main.py", "content": "print(1)"})


def test_validate_flow_and_tasks(proj):
    root, meta = proj
    for step in ("idee", "cadrage"):
        meta = studio.validate_step(root, meta, step)
    with pytest.raises(WorkspaceError, match="SPEC.md"):
        studio.validate_step(root, meta, "specs")
    (root / "SPEC.md").write_text("# Spec", encoding="utf-8")
    meta = studio.validate_step(root, meta, "specs")
    assert meta["step"] == "maquettes"
    (root / "PLAN.md").write_text("# Plan\n## Indispensable\n- [x] T1 · Squelette — Critère : se lance\n- [ ] T2 · Saut — Critère : le héros saute\n"
                                  "## Plus tard\n- [ ] T3 · Musique\n", encoding="utf-8")
    t = studio.parse_tasks(root)
    assert [(x["id"], x["done"], x["priority"]) for x in t] == [("T1", True, "indispensable"), ("T2", False, "indispensable"), ("T3", False, "plus tard")]
    assert t[1]["title"] == "Saut" and t[1]["criterion"] == "le héros saute"
    meta = studio.go_back(root, meta, "cadrage")
    assert meta["step"] == "cadrage" and "specs" in meta["review"] and "specs" not in meta["done"]


@pytest.mark.skipif(not shutil.which("git"), reason="git absent")
def test_checkpoints_and_restore(proj):
    root, meta = proj
    (root / "a.txt").write_text("v1", encoding="utf-8")
    c1 = studio.checkpoint(root, "Point 1")
    (root / "a.txt").write_text("v2", encoding="utf-8")
    (root / "b.txt").write_text("nouveau", encoding="utf-8")
    studio.checkpoint(root, "Point 2")
    assert [c["message"] for c in studio.checkpoints(root)][:2] == ["Point 2", "Point 1"]
    studio.restore(root, c1)
    assert (root / "a.txt").read_text(encoding="utf-8") == "v1" and not (root / "b.txt").exists()
    assert studio.checkpoints(root)[0]["message"].startswith("Retour au point")


def test_apercu_ne_cherche_pas_le_nom_de_la_machine(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getfqdn", lambda *a: pytest.fail("recherche du nom de la machine : lente sur certains Mac"))
    assert studio._serve_preview() > 0


def test_preview_server_injects_reload(proj):
    root, meta = proj
    (root / "index.html").write_text("<html><body><h1>Salut</h1></body></html>", encoding="utf-8")
    (root / "secret.txt").write_text("x", encoding="utf-8")
    meta = studio.update_meta(root, meta, {"preview": "web", "entry": "index.html"})
    url = studio.preview_url(meta, root)
    r = httpx.get(url)
    assert r.status_code == 200 and "Salut" in r.text and "__seydam/v/" in r.text
    base = url.rsplit("/", 1)[0]
    assert httpx.get(base + "/../../../etc/passwd").status_code in (403, 404)
    assert httpx.get(base + "/.seydam/projet.json").status_code == 404
    port = url.split(":")[2].split("/")[0]
    v1 = httpx.get(f"http://127.0.0.1:{port}/__seydam/v/{meta['id']}").text
    time.sleep(0.05)
    (root / "index.html").write_text("<html><body><h1>Modifié</h1></body></html>", encoding="utf-8")
    assert httpx.get(f"http://127.0.0.1:{port}/__seydam/v/{meta['id']}").text != v1


def test_run_and_output(proj):
    root, meta = proj
    (root / "hello.py").write_text("print('bonjour du jeu')\n", encoding="utf-8")
    meta = studio.update_meta(root, meta, {"run": "python hello.py", "preview": "run"})
    studio.run(root, meta)
    for _ in range(100):
        o = studio.run_output(meta["id"])
        if not o["running"]:
            break
        time.sleep(0.1)
    assert o["code"] == 0 and any("bonjour du jeu" in x for x in o["lines"])


def test_profile_tiers():
    st = {"hardware": {"gpus": [{"vram": 12 * 1024 ** 3, "name": "GPU", "integrated": False}], "ram": {"total": 32 * 1024 ** 3}, "cpu": {"name": "cpu"}},
          "models": [{"id": "qwen3-coder-30b-a3b", "name": "Coder", "catalog": True}], "active": "qwen3-coder-30b-a3b",
          "plans": {"qwen3-coder-30b-a3b": {"ctx": 32768, "measured": {"tg": 45, "pp": 1300}}}}
    p = profile.build(st)
    assert p["tier"] == "avance"
    assert p["roles"]["code"]["name"] == "Coder" and p["roles"]["general"]["fallback"]
    assert next(w for w in p["works"] if w["id"] == "image")["verdict"] == "no"
    st["plans"]["qwen3-coder-30b-a3b"]["measured"]["tg"] = 6
    assert profile.build(st)["tier"] == "essentiel"
    assert profile.project_time(st, 10)["text"].startswith("~")


def test_guard_paths_and_frozen_mockups(tmp_path):
    from seydam import studio
    g = studio.write_guard({"step": "construction"})
    assert g(".seydam/projet.json", "write_file")
    assert g("./.seydam/x", "write_file")
    assert g("maquettes/index.html", "write_file")
    assert g("index.html", "write_file") is None
    assert g(".gitignore", "write_file") is None
    assert g("maquettes", "run_command") is None


def test_terminal_shells_detected():
    from seydam import terminal
    sh = terminal.public()
    assert sh and all({"id", "name", "kind"} <= set(s) for s in sh)


def test_technique_waits_for_user_choice():
    from seydam import studio
    m = {"step": "technique", "turns": {"technique": 1}, "stack": {}}
    assert studio.write_guard(m)("TECHNIQUE.md", "write_file")
    m["turns"]["technique"] = 2
    assert studio.write_guard(m)("TECHNIQUE.md", "write_file") is None
    assert studio.write_guard({"step": "technique", "turns": {}, "stack": {"preferred": "Rust"}})("TECHNIQUE.md", "write_file") is None


def test_lint_web_finds_unloaded_and_missing_scripts(tmp_path):
    from seydam import studio
    (tmp_path / "src").mkdir()
    (tmp_path / "index.html").write_text('<html><body><script src="src/main.js"></script><script src="src/absent.js"></script></body></html>', encoding="utf-8")
    (tmp_path / "src" / "main.js").write_text("Audio2.init();\n", encoding="utf-8")
    (tmp_path / "src" / "audio.js").write_text("const Audio2 = { init() {} };\n", encoding="utf-8")
    probs = studio.lint_web(tmp_path, "index.html")
    assert any("absent.js" in p for p in probs)
    assert any("src/audio.js n'est chargé" in p for p in probs)


def test_uncheck_reverts_tasks(tmp_path):
    from seydam import studio
    (tmp_path / "PLAN.md").write_text("# Plan\n## Indispensable\n- [x] T1 · A — Critère : a\n- [x] T2 · B — Critère : b\n", encoding="utf-8")
    studio.uncheck(tmp_path, ["T2"])
    done = {t["id"]: t["done"] for t in studio.parse_tasks(tmp_path)}
    assert done == {"T1": True, "T2": False}


def test_run_tests_node_files(tmp_path):
    import shutil
    from seydam import studio
    if not shutil.which("node"):
        return
    (tmp_path / "test").mkdir()
    (tmp_path / "test" / "ok.test.js").write_text("console.log('ok')\n", encoding="utf-8")
    assert studio.run_tests({}, tmp_path)[0] is True
    (tmp_path / "test" / "ko.test.js").write_text("console.log('ECHEC'); process.exit(1)\n", encoding="utf-8")
    ok, msg = studio.run_tests({}, tmp_path)
    assert ok is False and "ko.test.js" in msg
    assert studio.run_tests({}, tmp_path / "test")[0] is None  # pas de tests trouvés
