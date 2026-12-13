"""Éditeur intégré (IDE) : détection des éditeurs installés, ouverture confinée, fichiers, recherche/remplacement, Git."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seydam import ide, workspace


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Sauvegardes et corbeille de Seydam dans un dossier temporaire (jamais dans le vrai dossier de l'utilisateur)."""
    h = tmp_path / "seydam-home"
    h.mkdir()
    monkeypatch.setattr(workspace.P, "home", h)
    ide._CACHE.update(t=0.0, list=None)
    return h


@pytest.fixture()
def proj(tmp_path):
    root = tmp_path / "projet"
    (root / "src").mkdir(parents=True)
    (root / "src" / "main.py").write_text("def hello():\n    return 'Bonjour'\n\nprint(hello())\n", encoding="utf-8", newline="")
    (root / "src" / "util.py").write_text("HELLO = 'hello'\nhelloWorld = 1\n", encoding="utf-8", newline="")
    (root / "README.md").write_text("# Projet\nhello\n", encoding="utf-8", newline="")
    (root / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0")
    (root / "node_modules" / "x").mkdir(parents=True)
    (root / "node_modules" / "x" / "i.js").write_text("hello", encoding="utf-8", newline="")
    return root


@pytest.fixture()
def client():
    app = FastAPI()
    app.include_router(ide.router)
    return TestClient(app)


# ── détection des éditeurs ──
def test_detect_editors_from_path(monkeypatch, tmp_path):
    exe = str(tmp_path / "code.cmd")
    monkeypatch.setattr(ide.shutil, "which", lambda c: exe if c == "code" else None)
    monkeypatch.setattr(ide, "_known_paths", lambda eid: [])
    eds = ide.editors(refresh=True)
    assert [e["id"] for e in eds] == ["vscode"] and eds[0]["exe"] == exe
    pub = ide.public_editors()
    assert pub == [{"id": "vscode", "name": "Visual Studio Code", "line": True}]  # le chemin de l'exécutable reste côté serveur


def test_detect_editors_known_install_paths(monkeypatch, tmp_path):
    sub = tmp_path / "subl.exe"
    sub.write_text("")
    monkeypatch.setattr(ide.shutil, "which", lambda c: None)
    monkeypatch.setattr(ide, "_known_paths", lambda eid: [tmp_path / "absent.exe", sub] if eid == "sublime" else [])
    assert [e["id"] for e in ide.editors(refresh=True)] == ["sublime"]


def test_known_paths_are_fixed_locations():
    for eid, *_ in ide.EDITORS:
        for p in ide._known_paths(eid):
            assert isinstance(p, Path) and p.is_absolute()


def test_open_argv_per_family(tmp_path):
    root, f = tmp_path, tmp_path / "a.py"
    ed = lambda fam: {"exe": "X", "family": fam}
    assert ide.open_argv(ed("vscode"), root, f, 12) == ["X", str(root), "-g", f"{f}:12"]
    assert ide.open_argv(ed("vscode"), root, None, None) == ["X", str(root)]
    assert ide.open_argv(ed("jetbrains"), root, f, 3) == ["X", str(root), "--line", "3", str(f)]
    assert ide.open_argv(ed("colon"), root, f, 5) == ["X", str(root), f"{f}:5"]
    assert ide.open_argv(ed("terminal"), root, f, 7) == ["X", "+7", str(f)]
    assert ide.open_argv(ed("plain"), root, None, None) == ["X", str(root)]


def test_launch_only_detected_editors(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(ide.subprocess, "Popen", lambda argv, **kw: calls.append(argv))
    monkeypatch.setattr(ide, "editors", lambda refresh=False: [{"id": "zed", "name": "Zed", "family": "colon", "exe": "zed.exe"}])
    with pytest.raises(workspace.WorkspaceError):
        ide.launch("calc.exe", tmp_path)
    with pytest.raises(workspace.WorkspaceError):
        ide.launch("vscode", tmp_path)
    assert ide.launch("zed", tmp_path) == "Zed" and calls == [["zed.exe", str(tmp_path)]]


@pytest.mark.skipif(sys.platform != "win32", reason="lanceurs .cmd : Windows")
def test_launch_refuses_batch_metacharacters(monkeypatch, tmp_path):
    monkeypatch.setattr(ide.subprocess, "Popen", lambda *a, **k: pytest.fail("ne doit pas être lancé"))
    monkeypatch.setattr(ide, "editors", lambda refresh=False: [{"id": "vscode", "name": "VS Code", "family": "vscode", "exe": r"C:\x\code.cmd"}])
    bad = tmp_path / "a&calc"
    bad.mkdir()
    with pytest.raises(workspace.WorkspaceError, match="caractères spéciaux"):
        ide.launch("vscode", bad)


def test_open_route_confined(client, proj, monkeypatch):
    calls = []
    monkeypatch.setattr(ide.subprocess, "Popen", lambda argv, **kw: calls.append(argv))
    monkeypatch.setattr(ide, "editors", lambda refresh=False: [{"id": "vscode", "name": "Visual Studio Code", "family": "vscode", "exe": "code"}])
    r = client.post("/api/ide/open", json={"path": str(proj), "editor": "vscode", "file": "src/main.py", "line": 4})
    assert r.status_code == 200 and r.json()["editor"] == "Visual Studio Code"
    assert calls[-1][:3] == ["code", str(proj.resolve()), "-g"] and calls[-1][3].endswith("main.py:4")
    outside = proj.parent / "secret.txt"
    outside.write_text("x")
    for f in ["../secret.txt", str(outside), "src/../../secret.txt"]:
        r = client.post("/api/ide/open", json={"path": str(proj), "editor": "vscode", "file": f})
        assert r.status_code == 400, f
    assert client.post("/api/ide/open", json={"path": str(proj), "editor": "notepad"}).status_code == 400
    assert client.post("/api/ide/open", json={"path": str(Path.home()), "editor": "vscode"}).status_code == 400
    assert len(calls) == 1
    assert client.get("/api/ide/editors").json() == {"editors": [{"id": "vscode", "name": "Visual Studio Code", "line": True}]}


# ── fichiers ──
def test_tree_read_write(client, proj, home):
    files = client.post("/api/ide/tree", json={"path": str(proj)}).json()["files"]
    paths = {f["path"] for f in files}
    assert {"src", "src/main.py", "README.md", "image.png"} <= paths and not any(p.startswith("node_modules") for p in paths)
    r = client.post("/api/ide/read", json={"path": str(proj), "file": "src/main.py"}).json()
    assert r["content"].startswith("def hello") and r["encoding"] == "UTF-8" and r["eol"] == "LF"
    assert client.post("/api/ide/read", json={"path": str(proj), "file": "image.png"}).json()["binary"] is True
    r = client.post("/api/ide/write", json={"path": str(proj), "file": "src/main.py", "content": "print(1)\r\n"})
    assert r.status_code == 200
    assert (proj / "src" / "main.py").read_bytes() == b"print(1)\r\n"  # fins de ligne conservées
    assert list((home / "agent-backups").rglob("*main.py*"))  # sauvegarde avant modification
    (proj / "latin.txt").write_bytes("café".encode("cp1252"))
    r = client.post("/api/ide/read", json={"path": str(proj), "file": "latin.txt"}).json()
    assert r["content"] == "café" and r["encoding"] == "Windows 1252"


def test_file_ops_confined(client, proj):
    p = str(proj)
    for route, body in [("read", {"file": "../x"}), ("write", {"file": "../x.txt", "content": "x"}), ("create", {"file": "../evil.txt"}),
                        ("rename", {"from": "README.md", "to": "../README.md"}), ("delete", {"file": ".."}), ("delete", {"file": "."}),
                        ("write", {"file": ".git/config", "content": "x"}), ("create", {"file": ".seydam/x.json"}), ("write", {"file": "a.txt"})]:
        r = client.post(f"/api/ide/{route}", json={"path": p, **body})
        assert r.status_code == 400, (route, body)
    assert not (proj.parent / "x.txt").exists() and not (proj.parent / "evil.txt").exists() and (proj / "README.md").exists()
    assert client.post("/api/ide/tree", json={"path": "C:\\" if sys.platform == "win32" else "/"}).status_code == 400


def test_create_rename_delete(client, proj, home):
    p = str(proj)
    assert client.post("/api/ide/create", json={"path": p, "file": "docs/guide.md"}).json()["file"] == "docs/guide.md"
    assert (proj / "docs" / "guide.md").is_file()
    assert client.post("/api/ide/create", json={"path": p, "file": "docs/guide.md"}).status_code == 400  # existe déjà
    assert client.post("/api/ide/create", json={"path": p, "file": "lib", "dir": True}).json()["dir"] is True
    r = client.post("/api/ide/rename", json={"path": p, "from": "docs/guide.md", "to": "lib/guide.md"}).json()
    assert r["to"] == "lib/guide.md" and (proj / "lib" / "guide.md").exists() and not (proj / "docs" / "guide.md").exists()
    r = client.post("/api/ide/delete", json={"path": p, "file": "lib"})
    assert r.status_code == 200 and r.json()["trashed"] and not (proj / "lib").exists()
    assert any((home / "agent-backups").rglob("guide.md"))  # dans la corbeille, récupérable


# ── recherche et remplacement ──
def test_search_options(client, proj):
    s = lambda **kw: client.post("/api/ide/search", json={"path": str(proj), **kw}).json()
    r = s(query="hello")
    files = {f["file"] for f in r["files"]}
    assert files == {"src/main.py", "src/util.py", "README.md"}  # node_modules et binaires ignorés
    m = next(f for f in r["files"] if f["file"] == "src/main.py")["matches"][0]
    assert (m["line"], m["col"], m["len"]) == (1, 5, 5)
    assert s(query="hello", case=True)["total"] == r["total"] - 1  # HELLO exclu
    assert s(query="hello", word=True)["total"] == r["total"] - 1  # helloWorld exclu
    assert s(query=r"hel+o\(", regex=True)["total"] == 2
    assert {f["file"] for f in s(query="hello", include="*.py")["files"]} == {"src/main.py", "src/util.py"}
    assert {f["file"] for f in s(query="hello", exclude="src/")["files"]} == {"README.md"}
    assert client.post("/api/ide/search", json={"path": str(proj), "query": "(", "regex": True}).status_code == 400


def test_replace_with_backups(client, proj, home):
    r = client.post("/api/ide/replace", json={"path": str(proj), "query": "hello", "replace": r"salut\1", "word": True, "case": True}).json()
    assert r["count"] == 4 and set(r["files"]) == {"src/main.py", "src/util.py", "README.md"}
    assert "def salut\\1():" in (proj / "src" / "main.py").read_text(encoding="utf-8")  # texte littéral, pas de référence de groupe
    assert (proj / "src" / "util.py").read_text(encoding="utf-8").startswith("HELLO")
    assert list((home / "agent-backups").rglob("*README.md*"))
    r = client.post("/api/ide/replace", json={"path": str(proj), "query": r"HEL(LO)", "replace": r"X\1", "regex": True, "case": True, "files": ["src/util.py"]}).json()
    assert r["count"] == 1 and (proj / "src" / "util.py").read_text(encoding="utf-8").startswith("XLO")
    assert client.post("/api/ide/replace", json={"path": str(proj), "query": "a", "replace": "b", "files": ["../x"]}).status_code == 400


# ── Git ──
needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git absent")


def git(root, *a):
    return subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True, encoding="utf-8")


def init_repo(root):
    git(root, "init", "-q")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "commit.gpgsign", "false")


@needs_git
def test_git_status_diff_commit(client, proj):
    p = str(proj)
    assert client.post("/api/ide/git", json={"path": p}).json() == {"available": True, "repo": False}
    init_repo(proj)
    git(proj, "add", "-A")
    git(proj, "commit", "-qm", "init")
    (proj / "src" / "main.py").write_text("def hello():\n    return 'Salut'\n", encoding="utf-8", newline="")
    (proj / "nouveau.txt").write_text("x", encoding="utf-8", newline="")
    (proj / "README.md").unlink()
    st = client.post("/api/ide/git", json={"path": p}).json()
    codes = {f["path"]: f["code"] for f in st["files"]}
    assert st["repo"] and st["branch"] and codes == {"src/main.py": "M", "nouveau.txt": "?", "README.md": "D"}
    d = client.post("/api/ide/git/diff", json={"path": p, "file": "src/main.py"}).json()
    assert "Bonjour" in d["original"] and "Salut" in d["modified"]
    d = client.post("/api/ide/git/diff", json={"path": p, "file": "README.md"}).json()
    assert d["original"].startswith("# Projet") and d["modified"] == ""
    assert client.post("/api/ide/git/commit", json={"path": p, "message": "  "}).status_code == 400
    r = client.post("/api/ide/git/commit", json={"path": p, "message": "Deuxième version"}).json()
    assert r["commit"] and r["files"] == []
    assert git(proj, "log", "-1", "--format=%s").stdout.strip() == "Deuxième version"
    assert client.post("/api/ide/git/commit", json={"path": p, "message": "rien"}).status_code == 400  # rien à valider


@needs_git
def test_git_subfolder_of_bigger_repo(client, tmp_path):
    repo = tmp_path / "depot"
    sub = repo / "apps" / "web"
    sub.mkdir(parents=True)
    (sub / "index.html").write_text("<p>a</p>", encoding="utf-8", newline="")
    (repo / "autre.txt").write_text("a", encoding="utf-8", newline="")
    init_repo(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    (sub / "index.html").write_text("<p>b</p>", encoding="utf-8", newline="")
    (repo / "autre.txt").write_text("b", encoding="utf-8", newline="")
    st = client.post("/api/ide/git", json={"path": str(sub)}).json()
    assert [(f["path"], f["code"]) for f in st["files"]] == [("index.html", "M")]  # chemins relatifs au dossier, rien d'extérieur
    d = client.post("/api/ide/git/diff", json={"path": str(sub), "file": "index.html"}).json()
    assert d["original"] == "<p>a</p>" and d["modified"] == "<p>b</p>"


@needs_git
def test_git_init_and_identity_required(client, proj, monkeypatch):
    st = client.post("/api/ide/git/init", json={"path": str(proj)}).json()
    assert st["repo"] is True and (proj / ".git").is_dir()
    # sans identité Git, le commit explique quoi faire au lieu d'en inventer une
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(proj.parent / "vide.gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    r = client.post("/api/ide/git/commit", json={"path": str(proj), "message": "x"})
    assert r.status_code == 400 and "git config --global user.name" in r.json()["detail"]


def test_vendor_files_confined(client):
    assert client.get("/ui/vendor/monaco/vs/loader.js").status_code == 200
    assert client.get("/ui/vendor/monaco/LICENSE.txt").status_code == 200
    assert client.get("/ui/vendor/../ide.py").status_code == 404
    assert client.get("/ui/vendor/%2e%2e/ide.js").status_code == 404
