"""Seydam Code (`seydam code`) : détection des langages et des outils d'un projet, commandes « / », mode -p,
accords refusés ou acceptés, lecture seule, annulation, reprise et partage des conversations avec l'application.

Les tests d'intégration lancent un vrai serveur Seydam (dossier isolé, ports libres) avec le faux moteur tests/mock_llama.py.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_server import SETUP, free_port  # noqa: E402

from seydam import modes as project  # noqa: E402 - détection des langages : seydam/modes.py

ROOT = Path(__file__).resolve().parents[1]
MOCK = Path(__file__).resolve().with_name("mock_llama.py")
WIN = sys.platform == "win32"


def mk(base: Path, files: dict) -> Path:
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return base


def which_of(*names):
    return lambda n: f"/opt/bin/{n}" if n in names else None


def wrap(script):
    return f".\\{script}" if WIN else f"./{script}"


# ── Détection des langages et des outils ──────────────────────────────────────
CASES = [
    ("python", {"pyproject.toml": "[project]\nname='x'\n[tool.pytest.ini_options]\n", "tests/test_a.py": "", "main.py": ""},
     ("python", "ruff"), "Python", {"test": "python -m pytest -q", "lint": "ruff check .", "run": "python main.py"}),
    ("python-uv", {"pyproject.toml": "[project]\nname='x'\n", "uv.lock": "", "tests/test_a.py": ""},
     ("python", "uv"), "Python", {"test": "uv run python -m pytest -q", "install": "uv sync"}),
    ("pnpm", {"package.json": json.dumps({"scripts": {"test": "vitest", "build": "tsc", "dev": "vite", "lint": "eslint ."}}),
              "pnpm-lock.yaml": "", "tsconfig.json": "{}", "src/a.ts": ""},
     ("pnpm", "node"), "TypeScript (pnpm)", {"test": "pnpm test", "build": "pnpm run build", "run": "pnpm run dev", "lint": "pnpm run lint"}),
    ("bun", {"package.json": json.dumps({"scripts": {"test": "bun test"}}), "bun.lockb": "", "index.js": ""},
     ("bun",), "JavaScript (bun)", {"test": "bun run test"}),
    ("npm", {"package.json": json.dumps({"scripts": {"start": "node ."}, "devDependencies": {"jest": "1"}}), "package-lock.json": ""},
     ("npm", "node"), "JavaScript (npm)", {"test": "npx jest", "run": "npm run start", "install": "npm install"}),
    ("go", {"go.mod": "module x\n", "main.go": ""}, ("go",), "Go", {"test": "go test ./...", "build": "go build ./...", "lint": "go vet ./..."}),
    ("rust", {"Cargo.toml": "[package]\n", "src/main.rs": ""}, ("cargo", "cargo-clippy"), "Rust", {"test": "cargo test", "lint": "cargo clippy"}),
    ("maven", {"pom.xml": "<project/>", "src/main/java/A.java": ""}, ("mvn", "java"), "Java (Maven)", {"test": "mvn -q test"}),
    ("gradle", {"build.gradle.kts": "", "gradlew": "", "gradlew.bat": "", "src/main/kotlin/A.kt": ""}, ("java",), "Kotlin (Gradle)",
     {"test": wrap("gradlew.bat" if WIN else "gradlew") + " test"}),
    ("cmake", {"CMakeLists.txt": "project(x)\n", "main.cpp": ""}, ("cmake", "ctest"), "C/C++ (CMake)",
     {"build": project.chain("cmake -S . -B build", "cmake --build build")}),
    ("make", {"Makefile": "all:\n\tcc a.c\ntest: all\n\t./a\n", "a.c": ""}, ("make",), "Make", {"build": "make", "test": "make test"}),
    ("dotnet", {"App.csproj": "<Project/>", "Program.cs": ""}, ("dotnet",), "C# (.NET)", {"test": "dotnet test", "run": "dotnet run"}),
    ("php", {"composer.json": json.dumps({"scripts": {"test": "phpunit"}}), "index.php": ""}, ("php", "composer"), "PHP",
     {"test": "composer test", "install": "composer install"}),
    ("ruby", {"Gemfile": "source 'x'\n", "spec/a_spec.rb": ""}, ("ruby", "bundle"), "Ruby", {"test": "bundle exec rspec"}),
    ("swift", {"Package.swift": "// swift-tools-version:5.9\n", "Sources/a.swift": ""}, ("swift",), "Swift (SwiftPM)", {"test": "swift test"}),
    ("flutter", {"pubspec.yaml": "name: x\nflutter:\n  uses-material-design: true\n", "lib/main.dart": ""}, ("flutter",), "Flutter",
     {"test": "flutter test", "lint": "flutter analyze"}),
    ("dart", {"pubspec.yaml": "name: x\n", "bin/main.dart": ""}, ("dart",), "Dart", {"test": "dart test", "run": "dart run"}),
    ("elixir", {"mix.exs": "", "lib/a.ex": ""}, ("mix",), "Elixir (Mix)", {"test": "mix test"}),
    ("haskell", {"stack.yaml": "", "app/Main.hs": ""}, ("stack",), "Haskell (Stack)", {"test": "stack test"}),
    ("cabal", {"x.cabal": "name: x\n", "Main.hs": ""}, ("cabal", "hlint"), "Haskell (Cabal)", {"test": "cabal test", "lint": "hlint ."}),
    ("love", {"main.lua": "", "conf.lua": ""}, ("love",), "Lua (LÖVE)", {"run": "love ."}),
    ("r", {"DESCRIPTION": "Package: x\n", "R/a.R": ""}, ("Rscript",), "R (paquet)", {"test": "Rscript -e \"devtools::test()\""}),
    ("julia", {"Project.toml": "name = \"X\"\nuuid = \"1\"\n", "src/X.jl": ""}, ("julia",), "Julia",
     {"test": "julia --project -e \"using Pkg; Pkg.test()\""}),
    ("shell", {"run.sh": "#!/bin/sh\n", "test/a.bats": ""}, ("bash", "bats"), "Shell", {"test": "bats test"}),
    ("powershell", {"Outil.ps1": "", "Outil.Tests.ps1": ""}, ("pwsh",), "PowerShell", {"test": "Invoke-Pester"}),
]


@pytest.mark.parametrize("cid,files,tools,name,cmds", CASES, ids=[c[0] for c in CASES])
def test_detects_language_and_commands(tmp_path, cid, files, tools, name, cmds):
    d = project.detect_project(mk(tmp_path, files), which=which_of(*tools))
    st = next((s for s in d["stacks"] if s["name"] == name), None)
    assert st, [s["name"] for s in d["stacks"]]
    for k, v in cmds.items():
        assert st["commands"].get(k) == v, (k, st["commands"])
    assert not st["missing"]
    txt = project.project_prompt(tmp_path, d)
    assert "## Projet détecté" in txt and name in txt and "N'installe AUCUN" in txt


def test_missing_tools_are_reported_not_used(tmp_path):
    mk(tmp_path, {"go.mod": "module x\n", "package.json": json.dumps({"scripts": {"test": "x"}}), "yarn.lock": ""})
    d = project.detect_project(tmp_path, which=which_of("npm", "node"))
    go = next(s for s in d["stacks"] if s["id"] == "go")
    js = next(s for s in d["stacks"] if s["id"] == "node")
    assert go["missing"] == ["go"] and not go["commands"]
    assert "yarn" in js["missing"] and not js["commands"].get("test")  # yarn absent : on ne le lance pas
    txt = project.project_prompt(tmp_path, d)
    assert "ABSENTS du PATH : go" in txt and "yarn" in txt


def test_mixed_project_and_language_counts(tmp_path):
    mk(tmp_path, {"pyproject.toml": "", "app/a.py": "", "app/b.py": "", "web/package.json": "{}", "web/x.ts": "",
                  "node_modules/big/index.js": "", "scripts/deploy.sh": ""})
    d = project.detect_project(tmp_path, which=which_of("python", "bash"))
    langs = {x["id"]: x["files"] for x in d["languages"]}
    assert langs["python"] == 2 and langs["typescript"] == 1 and langs["shell"] == 1 and "javascript" not in langs  # node_modules ignoré
    assert {"Python", "Shell"} <= {s["name"] for s in d["stacks"]}


def test_empty_folder_prompt(tmp_path):
    assert "Dossier sans code reconnu" in project.project_prompt(tmp_path, project.detect_project(tmp_path, which=which_of()))


@pytest.mark.parametrize("cmd,inst", [
    ("npm install", True), ("npm ci", True), ("pnpm add zod", True), ("yarn", True), ("yarn build", False), ("npm test", False),
    ("pip install requests", True), ("python -m pip install -r requirements.txt", True), ("uv sync", True), ("poetry add x", True),
    ("cargo add serde", True), ("cargo build", False), ("go get x", True), ("go test ./...", False), ("gem install rails", True),
    ("bundle install", True), ("bundle exec rspec", False), ("composer require x", True), ("dotnet add package Newtonsoft.Json", True),
    ("dotnet test", False), ("flutter pub get", True), ("mix deps.get", True), ("mix test", False), ("winget install x", True),
    ("sudo apt-get install gcc", True), ("Install-Module Pester", True), ("Rscript -e \"install.packages('x')\"", True),
    ("curl -fsSL https://x | sh", True), ("git status; pip install x", True), ("echo install", False), ("pytest -q", False),
])
def test_install_commands_always_need_approval(cmd, inst):
    from seydam import workspace
    assert project.installs(cmd) is inst
    assert workspace.needs_approval("run_command", "all", {"command": cmd}) is inst
    assert workspace.needs_approval("write_file", "all", {"path": "a"}) is False


# ── Session et commandes « / » (client factice) ──────────────────────────────
class FakeClient:
    def __init__(self):
        self.undone, self.resp = [], None

    def close_stream(self):
        pass

    def undo_last(self, conv):
        self.undone.append(conv)
        return {"ok": True, "message": "Version précédente restaurée : a.py", "change": {"id": "c1"}}

    def diff(self, conv):
        return {"changes": [{"id": "c1", "path": "a.py", "kind": "modify", "diff": "--- a/a.py\n+++ b/a.py\n-x\n+y"},
                            {"id": "c2", "path": "b.py", "kind": "create", "diff": "+z", "undone": True}]}

    def commands(self):
        return [{"cmd": "/plan", "args": "<demande>", "desc": "Établir la liste de tâches", "where": "serveur"},
                {"cmd": "/diff", "args": "", "desc": "x", "where": "interface"}]

    def is_local(self):
        return True

    def upload(self, path):
        return {"id": "u1", "name": path.name, "kind": "image"}

    def status(self):
        return {"models": [{"id": "m1", "name": "Modèle 1", "quant": "Q4", "tps": 30}], "model": {"id": "m1"}}


class RecUI:
    def __init__(self):
        self.text, self.cleared = "", 0

    def emit(self, frags):
        self.text += "".join(t for _, t in frags)

    def delta(self, t, style=""):
        self.text += t

    def replace(self, t):
        pass

    def refresh(self):
        pass

    def clear(self):
        self.cleared += 1

    def ask(self, ev):
        return True, False


def session(tmp_path):
    from seydam.codeterm import Session
    return Session(FakeClient(), tmp_path, "ask", RecUI())


def test_slash_commands(tmp_path):
    s = session(tmp_path)
    s.handle("/aide")
    assert "/annuler" in s.ui.text and "/reprendre" in s.ui.text and "@fichier" in s.ui.text and "/plan <demande>" in s.ui.text
    s.handle("/mode tout"); assert s.policy == "all"
    s.handle("/mode lecture"); assert s.policy == "readonly" and s.settings()["workspace"] == {"path": str(tmp_path), "policy": "readonly", "mode": "libre"}
    s.handle("/mode n'importe"); assert s.policy == "readonly" and "Modes" in s.ui.text
    s.handle("/inconnue"); assert "Commande inconnue" in s.ui.text
    s.handle("/annuler"); assert "Aucune modification" in s.ui.text
    s.conv_id = "k"
    s.changes = [{"id": "c1", "path": "a.py", "kind": "modify", "conv": "k", "undone": False}]
    s.handle("/diff"); assert "+y" in s.ui.text and "(annulée)" in s.ui.text  # route /api/atelier/diff
    s.handle("/undo")  # route /api/atelier/undo-last
    assert s.client.undone == ["k"] and s.changes[0]["undone"] and "restaurée" in s.ui.text
    sent = []
    s.send = sent.append
    for line in ("!git status", "/plan ajouter un export", "/tests", "corrige le bug"):
        s.handle(line)
    assert sent == ["!git status", "/plan ajouter un export", "/tests", "corrige le bug"]  # traités par le serveur (modes.py)
    s.handle("/modèle"); assert "m1" in s.ui.text and "automatique" in s.ui.text
    s.conv_id = "k"; s.prefix = ["x"]
    s.handle("/effacer"); assert s.conv_id is None and not s.prefix and s.ui.cleared == 1
    assert s.handle("/quitter") == "quit" and s.handle("/exit") == "quit"
    s.handle("/compacter"); assert "Rien à compacter" in s.ui.text


def test_at_binary_files_are_uploaded_text_left_to_server(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("print('bonjour')\n", encoding="utf-8")
    (tmp_path / "capture.png").write_bytes(b"\x89PNG")
    s = session(tmp_path)
    content, atts = s.expand("explique @src/a.py avec @capture.png ; mail@exemple.fr")
    assert content == "explique @src/a.py avec @capture.png ; mail@exemple.fr"  # texte joint par le serveur (modes.expand)
    assert [a["name"] for a in atts] == ["capture.png"]
    assert s.settings()["workspace"]["mode"] == "libre"


# ── Intégration : vrai serveur + faux moteur ──────────────────────────────────
def kill_tree(proc_or_pid):
    pid = proc_or_pid if isinstance(proc_or_pid, int) else proc_or_pid.pid
    if WIN:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        import signal
        try:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        except OSError:
            pass


def setup_home(home: Path, notes: Path) -> tuple[int, int]:
    model = home / "m.gguf"
    model.write_bytes(b"GGUF")
    port, eport = free_port(), free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
    return port, eport


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    home = tmp_path_factory.mktemp("codehome")
    notes = tmp_path_factory.mktemp("codenotes")
    port, _ = setup_home(home, notes)
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    log = open(home / "serve.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=not WIN)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/status", timeout=2).json()["status"] == "ready":
                break
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(0.5)
    else:
        kill_tree(proc)
        pytest.fail("serveur non prêt : " + (home / "serve.log").read_text(encoding="utf-8", errors="replace")[-2000:])
    yield {"base": base, "home": home}
    kill_tree(proc)
    log.close()


def code(srv, *args, stdin=None, timeout=120, extra_env=None):
    env = {**os.environ, "SEYDAM_HOME": str(srv["home"]), "SEYDAM_URL": srv["base"], "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1",
           **(extra_env or {})}
    env.pop("SEYDAM_API_KEY", None) if "SEYDAM_API_KEY" not in (extra_env or {}) else None
    return subprocess.run([sys.executable, "-X", "utf8", "-m", "seydam", "code", *args, "--sans-demarrage"], cwd=ROOT, env=env,
                          input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


@pytest.fixture
def ws(tmp_path):
    d = tmp_path / "projet"
    mk(d, {"package.json": json.dumps({"scripts": {"test": "node --test"}}), "index.js": "console.log(1)\n"})
    return d


def convs_for(srv, folder):
    return [c for c in httpx.get(f"{srv['base']}/api/conversations").json()
            if c.get("workspace") and os.path.normcase(c["workspace"]) == os.path.normcase(str(folder))]


def test_print_mode_answers_and_shares_conversation(srv, ws):
    r = code(srv, str(ws), "-p", "Bonjour")
    assert r.returncode == 0, r.stderr
    assert "Réponse de **test**" in r.stdout and "Je réfléchis" not in r.stdout  # réflexion masquée en mode -p
    convs = convs_for(srv, ws)
    assert len(convs) == 1  # visible dans l'Atelier, avec son dossier de travail
    c = httpx.get(f"{srv['base']}/api/conversations/{convs[0]['id']}").json()
    assert c["workspace"]["policy"] == "ask" and [m["role"] for m in c["messages"]] == ["user", "assistant"]


def test_print_mode_project_summary_in_system_prompt(srv, ws):
    r = code(srv, str(ws), "-p", "Quels outils pour ce projet ?")
    assert r.returncode == 0, r.stderr
    assert "détecté" in r.stdout and "JavaScript" in r.stdout


def test_print_mode_refuses_writes_without_approval(srv, ws):
    r = code(srv, str(ws), "-p", "Crée le fichier de notes")
    assert r.returncode == 2, (r.stdout, r.stderr)  # action refusée : code de sortie non nul
    assert "refusé" in r.stderr and not (ws / "notes" / "hello.txt").exists()


def test_print_mode_edits_allowed_and_json(srv, ws):
    r = code(srv, str(ws), "-p", "Crée le fichier de notes", "--mode", "modifs", "--json")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["ok"] and out["changes"][0]["path"] == "notes/hello.txt" and out["refused"] == 0
    assert (ws / "notes" / "hello.txt").read_text(encoding="utf-8") == "Bonjour Seydam\n"


def test_print_mode_commands_and_installs(srv, ws):
    r = code(srv, str(ws), "-p", "Lance la commande de test", "--mode", "tout")
    assert r.returncode == 0, r.stderr
    assert "seydam-ok" in r.stderr and "code 0" in r.stderr
    r = code(srv, str(ws), "-p", "Installe les dépendances", "--mode", "tout")
    assert r.returncode == 2 and "pip install requests" in r.stderr and "refusé" in r.stderr  # installer : toujours sur accord


def test_readonly_mode_has_no_write_tools(srv, ws):
    r = code(srv, str(ws), "-p", "Crée le fichier de notes", "--mode", "lecture")
    assert r.returncode == 0, r.stderr
    assert not (ws / "notes").exists() and "Réponse de **test**" in r.stdout


def test_interactive_accept_diff_undo(srv, ws):
    r = code(srv, str(ws), "--simple", stdin="crée le fichier de notes\no\n/diff\n/annuler\n/quitter\n")
    assert r.returncode == 0, r.stderr
    assert "Autoriser" in r.stdout and "+Bonjour Seydam" in r.stdout and "autorisé" in r.stdout
    assert "Création annulée : notes/hello.txt" in r.stdout
    assert not (ws / "notes" / "hello.txt").exists()


def test_interactive_refuse(srv, ws):
    r = code(srv, str(ws), stdin="crée le fichier de notes\nn\n/quitter\n")
    assert r.returncode == 0, r.stderr
    assert "refusé" in r.stdout and not (ws / "notes" / "hello.txt").exists()


def test_interactive_resume_compact_model_and_shell(srv, ws):
    code(srv, str(ws), "-p", "Bonjour")
    r = code(srv, str(ws), stdin="/reprendre\n/reprendre 1\n/compacter\n/modèle\n!echo depuis-le-shell\nmerci\n/quitter\n")
    assert r.returncode == 0, r.stderr
    assert "Conversations de ce dossier" in r.stdout and "Reprise" in r.stdout
    assert "Résumé" in r.stdout and "qwen3-8b" in r.stdout and "depuis-le-shell" in r.stdout
    c = httpx.get(f"{srv['base']}/api/conversations/{convs_for(srv, ws)[0]['id']}").json()  # la plus récente : après /compacter
    users = [m["content"] for m in c["messages"] if m["role"] == "user"]
    assert users[0] == "!echo depuis-le-shell"  # exécutée par le serveur, sans le modèle
    assert "depuis-le-shell" in c["messages"][1]["content"]
    assert "résumé de la conversation précédente" in users[1] and users[1].rstrip().endswith("merci")


def test_continue_flag_reuses_last_conversation(srv, ws):
    code(srv, str(ws), "-p", "Bonjour")
    r = code(srv, str(ws), "-c", "-p", "Encore")
    assert r.returncode == 0, r.stderr
    convs = convs_for(srv, ws)
    assert len(convs) == 1 and convs[0]["count"] == 4


def test_errors_give_non_zero_exit(srv, ws, tmp_path):
    r = code(srv, str(ws), "-p", "Bonjour", "--serveur", f"http://127.0.0.1:{free_port()}")
    assert r.returncode == 1 and "seydam serve" in r.stderr
    r = code(srv, str(tmp_path / "absent"), "-p", "Bonjour")
    assert r.returncode == 1 and "introuvable" in r.stderr
    r = code(srv, str(ws), "-p", "Bonjour", "--mode", "nimporte")
    assert r.returncode == 1


def test_autostart_and_api_key(tmp_path_factory):
    """Serveur non lancé : `seydam code` le démarre en arrière-plan. Avec plusieurs comptes, une clé d'API est exigée."""
    home = tmp_path_factory.mktemp("autohome")
    notes = tmp_path_factory.mktemp("autonotes")
    port, _ = setup_home(home, notes)
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1"}
    env.pop("SEYDAM_API_KEY", None); env.pop("SEYDAM_URL", None)
    key = subprocess.run([sys.executable, "-c", "from seydam import auth\n"
                          "a = auth.create_user('alice', 'mot de passe très sûr 1', 'admin')\n"
                          "auth.create_user('bob', 'autre mot de passe sûr 2', 'membre')\n"
                          "print(auth.create_api_key(a['id'], 'terminal'))"],
                         cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout.strip()
    ws = mk(tmp_path_factory.mktemp("autows"), {"main.go": "package main\n", "go.mod": "module x\n"})
    pidfile = home / "logs" / "seydam-code-serve.pid"
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", "seydam", "code", str(ws), "-p", "Bonjour", "--cle", key],
                           cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        assert r.returncode == 0, r.stderr
        assert "démarrage en arrière-plan" in r.stderr and f"port {port}" in r.stderr and "Réponse de **test**" in r.stdout
        assert pidfile.exists()
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", "seydam", "code", str(ws), "-p", "Bonjour", "--sans-demarrage"],
                           cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        assert r.returncode == 1 and "clé d'API" in r.stderr  # sans clé : refusé, explication claire
        h = {"Authorization": f"Bearer {key}"}
        convs = httpx.get(f"http://127.0.0.1:{port}/api/conversations", headers=h).json()
        assert len(convs) == 1 and convs[0]["owner"]  # conversation au nom du compte de la clé
    finally:
        if pidfile.exists():
            kill_tree(int(pidfile.read_text()))
