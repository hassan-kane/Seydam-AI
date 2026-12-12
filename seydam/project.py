"""Détection du projet d'un dossier de travail : langages, gestionnaires de paquets et commandes pour tester,
construire, exécuter et vérifier (lint), quel que soit le langage.

Règles :
  - seuls les fichiers du dossier sont lus (fichiers repères, un échantillon borné de l'arborescence) ;
  - un outil n'est proposé que s'il est présent dans le PATH (ou fourni par le projet : gradlew, mvnw) ;
  - les commandes d'installation (paquets, dépendances, outils) ne sont jamais lancées sans l'accord de l'utilisateur :
    `installs()` les reconnaît pour que l'agent demande toujours avant.
Le résumé (`prompt()`) est ajouté au prompt système de l'agent quand il travaille dans un dossier.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Callable

WIN = sys.platform == "win32"
SKIP = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", ".mypy_cache", ".pytest_cache", ".tox",
        "dist", "build", "target", "out", "bin", "obj", ".gradle", ".idea", ".vscode", "vendor", ".dart_tool", "_build", "deps",
        ".stack-work", "dist-newstyle", ".build", "Pods", ".seydam", ".next", ".nuxt", "coverage"}
MAX_FILES = 4000
MAX_DEPTH = 6

# extension → langage (pour compter les fichiers)
EXT = {
    ".py": "python", ".pyw": "python", ".ipynb": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".go": "go", ".rs": "rust", ".java": "java", ".kt": "kotlin", ".kts": "kotlin",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
    ".cs": "csharp", ".fs": "fsharp", ".vb": "vbnet", ".php": "php", ".rb": "ruby", ".swift": "swift", ".dart": "dart",
    ".ex": "elixir", ".exs": "elixir", ".hs": "haskell", ".lhs": "haskell", ".lua": "lua", ".r": "r", ".rmd": "r",
    ".jl": "julia", ".sh": "shell", ".bash": "shell", ".zsh": "shell", ".bats": "shell",
    ".ps1": "powershell", ".psm1": "powershell", ".psd1": "powershell",
}
NAMES = {
    "python": "Python", "javascript": "JavaScript", "typescript": "TypeScript", "go": "Go", "rust": "Rust", "java": "Java",
    "kotlin": "Kotlin", "c": "C", "cpp": "C++", "csharp": "C#", "fsharp": "F#", "vbnet": "VB.NET", "php": "PHP", "ruby": "Ruby",
    "swift": "Swift", "dart": "Dart", "elixir": "Elixir", "haskell": "Haskell", "lua": "Lua", "r": "R", "julia": "Julia",
    "shell": "Shell", "powershell": "PowerShell",
}

# Commandes qui installent quelque chose (paquets, dépendances, outils) : toujours sur accord explicite.
_INSTALL = re.compile(r"""(?ix)
  (^|[;&|(]\s*|\b(?:sudo|exec)\s+)(
      (?:python3?(?:\.\d+)?\s+-m\s+|py\s+(?:-\d[\d.]*\s+)?-m\s+|uv\s+)?pip3?\s+(install|download)\b
    | uv\s+(add|sync|tool\s+install)\b | poetry\s+(install|add|update)\b | pipenv\s+(install|sync)\b | pipx\s+install\b
    | conda\s+(install|create)\b | mamba\s+(install|create)\b
    | npm\s+(install|i|ci|add|update)\b | pnpm\s+(install|i|add|update)\b | yarn(\s*$|\s+(install|add|upgrade)\b) | bun\s+(install|i|add)\b
    | npm\s+(-g|--global)\b | deno\s+(install|add)\b
    | cargo\s+(install|add)\b | go\s+(install|get)\b | gem\s+install\b | bundle(\s*$|\s+(install|add|update)\b)
    | composer\s+(install|require|update)\b | dotnet\s+(add\s+.*\bpackage|tool\s+install|workload\s+install)\b
    | (?:flutter|dart)\s+pub\s+(get|add|upgrade)\b | mix\s+(deps\.get|archive\.install)\b | luarocks\s+install\b
    | cabal\s+install\b | stack\s+install\b | ghcup\s+install\b | rustup\s+(toolchain\s+install|component\s+add|target\s+add)\b
    | (?:apt|apt-get|dnf|yum|zypper|apk|brew|port|snap)\s+(install|add)\b | pacman\s+-S | winget\s+install\b | choco\s+install\b | scoop\s+install\b
    | install-module\b | install-package\b | install-script\b
  )""")
_INSTALL_ANY = re.compile(r"(?i)(install\.packages\s*\(|pkg\.add\s*\(|pkg\.instantiate\s*\(|\|\s*(ba|z)?sh\b|\|\s*iex\b|Invoke-Expression)")


def installs(command: str) -> bool:
    """La commande installe-t-elle un paquet, une dépendance ou un outil ?"""
    c = (command or "").strip()
    return bool(_INSTALL.search(c) or _INSTALL_ANY.search(c))


def chain(*cmds: str) -> str:
    """Enchaîne des commandes, la suivante seulement si la précédente a réussi (PowerShell 5.1 n'a pas « && »)."""
    if WIN:
        return "; ".join([cmds[0]] + [f"if ($?) {{ {c} }}" for c in cmds[1:]])
    return " && ".join(cmds)


def _local(script: str) -> str:
    return f".\\{script}" if WIN else f"./{script}"


def _read(p: Path, limit: int = 200_000) -> str:
    try:
        return p.read_bytes()[:limit].decode("utf-8", "replace")
    except OSError:
        return ""


def _json(p: Path) -> dict:
    try:
        d = json.loads(_read(p))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def scan(root: Path) -> tuple[dict[str, int], set[str]]:
    """Échantillon borné de l'arborescence : nombre de fichiers par langage, et chemins relatifs (posix) vus."""
    counts: dict[str, int] = {}
    seen: set[str] = set()
    n = 0
    base_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).parts) - base_depth
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP and not d.startswith(".")) if depth < MAX_DEPTH else []
        for f in filenames:
            n += 1
            if n > MAX_FILES:
                return counts, seen
            rel = (Path(dirpath) / f).relative_to(root).as_posix()
            seen.add(rel)
            lang = EXT.get(Path(f).suffix.lower())
            if lang:
                counts[lang] = counts.get(lang, 0) + 1
    return counts, seen


class _Ctx:
    def __init__(self, root: Path, which: Callable[[str], str | None]):
        self.root, self.which = root, which
        self.counts, self.files = scan(root)
        self.top = {p for p in self.files if "/" not in p}

    def has(self, *names: str) -> bool:
        return any(n in self.top for n in names)

    def glob_top(self, *suffixes: str) -> list[str]:
        return sorted(p for p in self.top if p.lower().endswith(suffixes))

    def any_file(self, rx: str) -> bool:
        r = re.compile(rx)
        return any(r.search(p) for p in self.files)

    def tool(self, *names: str) -> str | None:
        return next((n for n in names if self.which(n)), None)


def _entry(name: str, tools: list[str], missing: list[str], cmds: dict, notes: list[str] | None = None, kind: str = "") -> dict:
    return {"id": kind, "name": name, "tools": tools, "missing": missing,
            "commands": {k: v for k, v in cmds.items() if v}, "notes": notes or []}


# ── Un détecteur par écosystème ───────────────────────────────────────────────
def _python(c: _Ctx) -> dict | None:
    markers = [m for m in ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Pipfile", "poetry.lock", "uv.lock", "tox.ini") if c.has(m)]
    if not markers and c.counts.get("python", 0) == 0:
        return None
    py = c.tool("python", "python3", "py")
    pyproject = _read(c.root / "pyproject.toml") if c.has("pyproject.toml") else ""
    tools, missing, notes = [], [], []
    runner = ""
    if c.has("uv.lock") or "[tool.uv" in pyproject:
        if c.tool("uv"):
            tools.append("uv"); runner = "uv run "
        else:
            missing.append("uv")
    elif c.has("poetry.lock") or "[tool.poetry" in pyproject:
        if c.tool("poetry"):
            tools.append("poetry"); runner = "poetry run "
        else:
            missing.append("poetry")
    if py:
        tools.append(py)
    elif not runner:
        missing.append("python")
        return _entry("Python", tools, missing, {}, ["Python n'est pas dans le PATH : aucune commande Python possible."], "python")
    pyx = runner + ("python" if runner else py)
    uses_pytest = ("pytest" in pyproject or c.has("pytest.ini", "conftest.py") or "pytest" in _read(c.root / "setup.cfg")
                   or "pytest" in _read(c.root / "tox.ini") or "pytest" in _read(c.root / "requirements-dev.txt")
                   or c.any_file(r"(^|/)(tests?/)?(test_[^/]+|[^/]+_test)\.py$"))
    test = f"{pyx} -m pytest -q" if uses_pytest else (f"{pyx} -m unittest discover" if c.any_file(r"(^|/)test[^/]*\.py$") else "")
    lint = ("ruff check ." if c.tool("ruff") else "flake8" if c.tool("flake8") else
            f"{runner}pylint ." if c.tool("pylint") else f"{pyx} -m compileall -q .")
    entry = next((f for f in ("main.py", "app.py", "manage.py", "run.py", "__main__.py") if c.has(f)), None)
    pkg_main = next((p.split("/")[0] for p in c.files if p.count("/") == 1 and p.endswith("/__main__.py")), None)
    run = (f"{pyx} {entry}" + (" runserver" if entry == "manage.py" else "")) if entry else (f"{pyx} -m {pkg_main}" if pkg_main else "")
    build = f"{pyx} -m build" if pyproject and "[build-system]" in pyproject else ""
    install = ("uv sync" if runner.startswith("uv") else "poetry install" if runner.startswith("poetry") else
               f"{py} -m pip install -r requirements.txt" if c.has("requirements.txt") else f"{py} -m pip install -e ." if pyproject else "")
    if c.tool("mypy") and ("mypy" in pyproject or c.has("mypy.ini")):
        notes.append("Typage : `mypy .`")
    if uses_pytest:
        notes.append("Si pytest est absent de l'environnement, dis-le plutôt que de l'installer.")
    return _entry("Python", tools, missing, {"test": test, "build": build, "run": run, "lint": lint, "install": install}, notes, "python")


def _node(c: _Ctx) -> dict | None:
    if not c.has("package.json"):
        if c.counts.get("javascript", 0) + c.counts.get("typescript", 0) == 0 or c.has("deno.json", "deno.jsonc"):
            return _deno(c) if c.has("deno.json", "deno.jsonc") else None
        node = c.tool("node")
        name = "TypeScript" if c.counts.get("typescript") else "JavaScript"
        main = next((f for f in ("index.js", "main.js", "app.js", "server.js") if c.has(f)), None)
        return _entry(name, [node] if node else [], [] if node else ["node"],
                      {"run": f"node {main}" if node and main else ""}, ["Pas de package.json : fichiers isolés."], "node")
    pkg = _json(c.root / "package.json")
    scripts = pkg.get("scripts") or {}
    declared = str(pkg.get("packageManager") or "").split("@")[0]
    pm = declared or ("pnpm" if c.has("pnpm-lock.yaml") else "yarn" if c.has("yarn.lock") else
                      "bun" if c.has("bun.lockb", "bun.lock") else "npm")
    tools, missing, notes = [], [], []
    if not c.tool(pm):
        missing.append(pm)
        if pm != "npm" and c.tool("npm"):
            notes.append(f"Le projet utilise {pm}, absent du PATH : npm est disponible mais peut produire un autre fichier de verrouillage.")
        pm_ok = None
    else:
        tools.append(pm); pm_ok = pm
    if c.tool("node"):
        tools.append("node")
    elif pm != "bun":
        missing.append("node")
    ts = c.has("tsconfig.json") or c.counts.get("typescript", 0) > 0
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}

    def script(*names: str) -> str:
        if not pm_ok:
            return ""
        n = next((s for s in names if s in scripts), None)
        if not n:
            return ""
        return f"{pm} test" if n == "test" and pm != "bun" else f"{pm} run {n}"
    test = script("test", "test:unit")
    if pm_ok and not test:
        test = ("npx vitest run" if "vitest" in deps else "npx jest" if "jest" in deps else
                "bun test" if pm == "bun" else "node --test" if c.any_file(r"\.test\.m?js$") else "")
    lint = script("lint") or ("npx eslint ." if pm_ok and "eslint" in deps else "")
    if ts and pm_ok and "typescript" in deps:
        notes.append("Vérification des types : `npx tsc --noEmit`.")
    if not (c.root / "node_modules").exists():
        notes.append("node_modules absent : les dépendances ne sont pas installées (demande l'accord avant "
                     f"`{pm} install`).")
    run = script("dev", "start", "serve") or (f"node {pkg['main']}" if pkg.get("main") and c.tool("node") else "")
    name = ("TypeScript" if ts else "JavaScript") + f" ({pm})"
    return _entry(name, tools, missing, {"test": test, "build": script("build"), "run": run, "lint": lint,
                                         "install": f"{pm} install" if pm_ok else ""}, notes, "node")


def _deno(c: _Ctx) -> dict:
    ok = c.tool("deno")
    return _entry("TypeScript (Deno)", ["deno"] if ok else [], [] if ok else ["deno"],
                  {"test": "deno test", "lint": "deno lint", "run": "deno task start" if ok else "", "build": ""} if ok else {}, [], "deno")


def _simple(c: _Ctx, kind: str, name: str, markers: tuple[str, ...], exe: str, cmds: dict, count_key: str | None = None,
            notes: list[str] | None = None) -> dict | None:
    if not c.has(*markers) and not (count_key and c.counts.get(count_key)):
        return None
    if not c.tool(exe):
        return _entry(name, [], [exe], {}, [f"{exe} n'est pas dans le PATH : impossible de construire ou tester ce projet ici."], kind)
    return _entry(name, [exe], [], cmds, notes, kind)


def _go(c: _Ctx):
    lint = "golangci-lint run" if c.tool("golangci-lint") else "go vet ./..."
    return _simple(c, "go", "Go", ("go.mod", "go.work"), "go",
                   {"test": "go test ./...", "build": "go build ./...", "run": "go run .", "lint": lint, "format": "gofmt -l .",
                    "install": "go mod download"}, "go")


def _rust(c: _Ctx):
    lint = "cargo clippy" if c.tool("cargo-clippy") else "cargo check"
    return _simple(c, "rust", "Rust", ("Cargo.toml",), "cargo",
                   {"test": "cargo test", "build": "cargo build", "run": "cargo run", "lint": lint,
                    "format": "cargo fmt --check" if c.tool("rustfmt") else ""}, None)


def _jvm(c: _Ctx) -> dict | None:
    kotlin = c.counts.get("kotlin", 0) > 0 or c.has("build.gradle.kts")
    name = "Kotlin" if kotlin and not c.counts.get("java") else "Java/Kotlin" if kotlin else "Java"
    java = c.tool("java")
    if c.has("pom.xml"):
        mvn = _local("mvnw.cmd" if WIN else "mvnw") if c.has("mvnw", "mvnw.cmd") and java else c.tool("mvn")
        if not mvn:
            return _entry(f"{name} (Maven)", [], ["mvn" if java else "java"], {}, ["Maven n'est pas disponible."], "maven")
        return _entry(f"{name} (Maven)", [mvn, java] if java else [mvn], [] if java else ["java"],
                      {"test": f"{mvn} -q test", "build": f"{mvn} -q package", "run": "", "lint": f"{mvn} -q verify",
                       "install": f"{mvn} dependency:resolve"}, [], "maven")
    if c.has("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"):
        wrapper = c.has("gradlew", "gradlew.bat")
        gr = (_local("gradlew.bat" if WIN else "gradlew") if wrapper and java else c.tool("gradle"))
        if not gr:
            return _entry(f"{name} (Gradle)", [], ["java" if wrapper else "gradle"], {}, ["Gradle n'est pas disponible."], "gradle")
        android = c.any_file(r"AndroidManifest\.xml$")
        return _entry(f"{name} (Gradle)" + (" — Android" if android else ""), [gr] + ([java] if java else []), [],
                      {"test": f"{gr} test", "build": f"{gr} build" if not android else f"{gr} assembleDebug",
                       "run": "" if android else f"{gr} run", "lint": f"{gr} check" if not android else f"{gr} lint"}, [], "gradle")
    if c.counts.get("java") or c.counts.get("kotlin"):
        javac = c.tool("javac", "kotlinc")
        return _entry(name, [javac] if javac else [], [] if javac else ["javac"], {}, ["Sources sans Maven ni Gradle."], "java")
    return None


def _native(c: _Ctx) -> list[dict]:
    out = []
    if c.has("CMakeLists.txt"):
        if c.tool("cmake"):
            gen = []
            if c.tool("ninja"):
                gen = ["-G Ninja"]
            cfg = " ".join(["cmake -S . -B build", *gen])
            out.append(_entry("C/C++ (CMake)", ["cmake"] + (["ninja"] if gen else []) + ([t] if (t := c.tool("ctest")) else []), [],
                              {"build": chain(cfg, "cmake --build build"), "test": chain(cfg, "cmake --build build", "ctest --test-dir build --output-on-failure"),
                               "lint": "clang-tidy" if c.tool("clang-tidy") else ""}, ["Le dossier build/ est le dossier de compilation."], "cmake"))
        else:
            out.append(_entry("C/C++ (CMake)", [], ["cmake"], {}, ["CMake n'est pas dans le PATH."], "cmake"))
    if c.has("meson.build"):
        ok = c.tool("meson")
        out.append(_entry("C/C++ (Meson)", ["meson"] if ok else [], [] if ok else ["meson"],
                          {"build": chain("meson setup build", "meson compile -C build"), "test": "meson test -C build"} if ok else {}, [], "meson"))
    if c.has("Makefile", "makefile", "GNUmakefile"):
        mk = c.tool("make", "mingw32-make", "gmake")
        text = _read(c.root / next(f for f in ("Makefile", "makefile", "GNUmakefile") if c.has(f)))
        targets = set(re.findall(r"^([A-Za-z][\w.-]*)\s*:(?!=)", text, re.M))
        cmds = {"build": mk or "", "test": f"{mk} test" if mk and ("test" in targets or "check" in targets) else "",
                "lint": f"{mk} lint" if mk and "lint" in targets else "", "run": f"{mk} run" if mk and "run" in targets else ""}
        if mk and "check" in targets and "test" not in targets:
            cmds["test"] = f"{mk} check"
        out.append(_entry("Make", [mk] if mk else [], [] if mk else ["make"], cmds,
                          [f"Cibles : {', '.join(sorted(targets)[:15])}"] if targets else [], "make"))
    if not out and (c.counts.get("c") or c.counts.get("cpp")):
        cc = c.tool("gcc", "clang", "cl", "g++", "clang++")
        out.append(_entry("C/C++", [cc] if cc else [], [] if cc else ["gcc ou clang"], {},
                          ["Sources sans système de construction : compile fichier par fichier."], "c"))
    return out


def _dotnet(c: _Ctx):
    sln = c.glob_top(".sln", ".slnx", ".csproj", ".fsproj", ".vbproj")
    if not sln and not any(p.endswith((".csproj", ".fsproj")) for p in c.files):
        return None
    lang = "F#" if c.counts.get("fsharp") else "C#"
    return _simple(c, "dotnet", f"{lang} (.NET)", tuple(sln) or ("__none__",), "dotnet",
                   {"test": "dotnet test", "build": "dotnet build", "run": "dotnet run", "lint": "dotnet format --verify-no-changes",
                    "install": "dotnet restore"}, "csharp" if not sln else None)


def _php(c: _Ctx):
    if not c.has("composer.json") and not c.counts.get("php"):
        return None
    php, comp = c.tool("php"), c.tool("composer")
    cj = _json(c.root / "composer.json")
    scripts = cj.get("scripts") or {}
    test = ("composer test" if comp and "test" in scripts else
            (_local("vendor/bin/phpunit").replace("/", "\\") if WIN else "vendor/bin/phpunit") if c.has("phpunit.xml", "phpunit.xml.dist") and php else "")
    lint = "composer lint" if comp and "lint" in scripts else ("vendor/bin/phpstan analyse" if c.has("phpstan.neon") else "")
    tools = [t for t in (php, comp) if t]
    missing = [n for n, t in (("php", php), ("composer", comp)) if not t and (n == "php" or c.has("composer.json"))]
    notes = [] if (c.root / "vendor").exists() or not c.has("composer.json") else ["vendor/ absent : dépendances non installées (accord requis pour `composer install`)."]
    main = next((f for f in ("index.php", "artisan") if c.has(f)), None)
    run = ("php artisan serve" if main == "artisan" else "php -S localhost:8000" if main else "") if php else ""
    return _entry("PHP", tools, missing, {"test": test, "lint": lint or ("php -l" if php else ""), "run": run,
                                         "install": "composer install" if comp and c.has("composer.json") else ""}, notes, "php")


def _ruby(c: _Ctx):
    if not c.has("Gemfile", "Rakefile", ".gemspec") and not c.counts.get("ruby") and not c.glob_top(".gemspec"):
        return None
    rb, bundle = c.tool("ruby"), c.tool("bundle")
    ex = "bundle exec " if bundle and c.has("Gemfile") else ""
    rails = c.has("bin") and c.any_file(r"^bin/rails$")
    test = (f"{ex}rspec" if c.any_file(r"^spec/") else f"{ex}rails test" if rails else f"{ex}rake test" if c.has("Rakefile") else "")
    lint = f"{ex}rubocop" if c.tool("rubocop") or "rubocop" in _read(c.root / "Gemfile") else ""
    return _entry("Ruby", [t for t in (rb, bundle) if t], [] if rb else ["ruby"],
                  {"test": test if rb else "", "lint": lint if rb else "", "run": f"{ex}rails server" if rails else "",
                   "install": "bundle install" if bundle and c.has("Gemfile") else ""}, [], "ruby")


def _swift(c: _Ctx):
    if c.has("Package.swift"):
        return _simple(c, "swift", "Swift (SwiftPM)", ("Package.swift",), "swift",
                       {"test": "swift test", "build": "swift build", "run": "swift run", "lint": "swiftlint" if c.tool("swiftlint") else ""})
    if any(p.endswith((".xcodeproj/project.pbxproj", ".xcworkspace/contents.xcworkspacedata")) for p in c.files) or c.counts.get("swift"):
        xb = c.tool("xcodebuild")
        return _entry("Swift (Xcode)", [xb] if xb else [], [] if xb else ["xcodebuild (macOS)"],
                      {"build": "xcodebuild build", "test": "xcodebuild test"} if xb else {}, [], "xcode")
    return None


def _dart(c: _Ctx):
    if not c.has("pubspec.yaml"):
        return None
    flutter = "flutter:" in _read(c.root / "pubspec.yaml") or c.has("android", "ios")
    exe = "flutter" if flutter else "dart"
    cmds = ({"test": "flutter test", "build": "flutter build", "run": "flutter run", "lint": "flutter analyze", "install": "flutter pub get"}
            if flutter else {"test": "dart test", "build": "dart compile exe bin/main.dart" if c.any_file(r"^bin/main\.dart$") else "",
                             "run": "dart run", "lint": "dart analyze", "format": "dart format --output=none --set-exit-if-changed .",
                             "install": "dart pub get"})
    return _simple(c, "dart", "Flutter" if flutter else "Dart", ("pubspec.yaml",), exe, cmds)


def _elixir(c: _Ctx):
    return _simple(c, "elixir", "Elixir (Mix)", ("mix.exs",), "mix",
                   {"test": "mix test", "build": "mix compile", "run": "mix run", "lint": "mix format --check-formatted",
                    "install": "mix deps.get"})


def _haskell(c: _Ctx):
    if c.has("stack.yaml"):
        return _simple(c, "haskell", "Haskell (Stack)", ("stack.yaml",), "stack",
                       {"test": "stack test", "build": "stack build", "run": "stack run", "lint": "hlint ." if c.tool("hlint") else ""})
    if c.has("cabal.project") or c.glob_top(".cabal"):
        return _simple(c, "haskell", "Haskell (Cabal)", ("cabal.project", *c.glob_top(".cabal")), "cabal",
                       {"test": "cabal test", "build": "cabal build", "run": "cabal run", "lint": "hlint ." if c.tool("hlint") else ""})
    if c.counts.get("haskell"):
        return _simple(c, "haskell", "Haskell", (), "ghc", {"build": "ghc Main.hs" if c.has("Main.hs") else ""}, "haskell")
    return None


def _lua(c: _Ctx):
    rock = c.glob_top(".rockspec")
    if not rock and not c.counts.get("lua"):
        return None
    love = c.has("main.lua") and c.has("conf.lua")
    lua = c.tool("lua", "luajit", "lua5.4", "lua54")
    tools = [t for t in (lua, c.tool("love") if love else None, c.tool("luarocks"), c.tool("busted"), c.tool("luacheck")) if t]
    cmds = {"test": "busted" if c.tool("busted") and c.any_file(r"^spec/") else "",
            "lint": "luacheck ." if c.tool("luacheck") else "",
            "run": "love ." if love and c.tool("love") else (f"{lua} main.lua" if lua and c.has("main.lua") else ""),
            "install": f"luarocks install --only-deps {rock[0]}" if rock and c.tool("luarocks") else ""}
    missing = [] if lua or (love and c.tool("love")) else ["lua" + (" ou love" if love else "")]
    return _entry("Lua" + (" (LÖVE)" if love else ""), tools, missing, cmds, [], "lua")


def _r(c: _Ctx):
    if not c.has("DESCRIPTION", "renv.lock", ".Rprofile") and not c.counts.get("r"):
        return None
    rs = c.tool("Rscript")
    pkg = c.has("DESCRIPTION") and "Package:" in _read(c.root / "DESCRIPTION")
    test = ("Rscript -e \"devtools::test()\"" if pkg else
            "Rscript -e \"testthat::test_dir('tests/testthat')\"" if c.any_file(r"^tests/testthat/") else "")
    main = next((f for f in ("main.R", "app.R", "run.R") if c.has(f)), None)
    return _entry("R" + (" (paquet)" if pkg else ""), [rs] if rs else [], [] if rs else ["Rscript"],
                  {"test": test, "build": "R CMD build ." if pkg else "", "run": f"Rscript {main}" if main else "",
                   "lint": "Rscript -e \"lintr::lint_dir()\""} if rs else {},
                  ["testthat, devtools et lintr doivent déjà être installés dans R (ne les installe pas sans accord)."] if rs else [], "r")


def _julia(c: _Ctx):
    toml = _read(c.root / "Project.toml") if c.has("Project.toml") else ""
    if not (toml and ("uuid" in toml or c.counts.get("julia"))) and not c.counts.get("julia"):
        return None
    main = next((f for f in ("main.jl", "run.jl") if c.has(f)), None)
    return _simple(c, "julia", "Julia", ("Project.toml",), "julia",
                   {"test": "julia --project -e \"using Pkg; Pkg.test()\"", "run": f"julia --project {main}" if main else "",
                    "install": "julia --project -e \"using Pkg; Pkg.instantiate()\""}, "julia")


def _shell(c: _Ctx):
    if not c.counts.get("shell"):
        return None
    sh = c.tool("bash", "sh")
    bats = c.tool("bats") if c.any_file(r"\.bats$") else None
    return _entry("Shell", [t for t in (sh, c.tool("shellcheck"), bats) if t], [] if sh else ["bash"],
                  {"test": "bats test" if bats and c.any_file(r"^test/.*\.bats$") else "",
                   "lint": "shellcheck **/*.sh" if c.tool("shellcheck") and not WIN else "shellcheck (fichier par fichier)" if c.tool("shellcheck") else ""},
                  ["Sous Windows, lance un script avec `bash script.sh` (Git Bash ou WSL) si bash est disponible."] if WIN else [], "shell")


def _powershell(c: _Ctx):
    if not c.counts.get("powershell"):
        return None
    ps = c.tool("pwsh", "powershell")
    pester = c.any_file(r"\.Tests\.ps1$")
    return _entry("PowerShell", [ps] if ps else [], [] if ps else ["pwsh"],
                  {"test": "Invoke-Pester" if ps and pester else "",
                   "lint": "Invoke-ScriptAnalyzer -Path . -Recurse" if ps else ""},
                  ["Pester et PSScriptAnalyzer sont des modules : s'ils manquent, demande avant Install-Module."] if ps else [], "powershell")


def _tasks(c: _Ctx) -> list[dict]:
    """Lanceurs de tâches génériques : justfile, Taskfile."""
    out = []
    if c.has("justfile", "Justfile", ".justfile"):
        ok = c.tool("just")
        out.append(_entry("just", ["just"] if ok else [], [] if ok else ["just"], {"run": "just --list"} if ok else {},
                          ["Recettes listées par `just --list`."], "just"))
    if c.has("Taskfile.yml", "Taskfile.yaml"):
        ok = c.tool("task")
        out.append(_entry("Task", ["task"] if ok else [], [] if ok else ["task"], {"run": "task --list"} if ok else {}, [], "task"))
    return out


def _which(name: str) -> str | None:
    """PATH uniquement ; sous Windows, « python » peut n'être qu'un raccourci vers le Microsoft Store : on vérifie qu'il répond."""
    if WIN and name in ("python", "python3", "py"):
        from .profile import _works
        return shutil.which(name) if _works(name, "python") else None
    return shutil.which(name)


DETECTORS = [_python, _node, _go, _rust, _jvm, _dotnet, _php, _ruby, _swift, _dart, _elixir, _haskell, _lua, _r, _julia]


def detect(root: str | Path, which: Callable[[str], str | None] | None = None) -> dict:
    """Résumé structuré du projet : {languages: [{id, name, files}], stacks: [...], git, tools, missing}."""
    root = Path(root).resolve()
    c = _Ctx(root, which or _which)
    stacks = []
    for d in DETECTORS:
        e = d(c)
        if e:
            stacks.append(e)
    stacks += _native(c)
    for d in (_shell, _powershell):
        e = d(c)
        if e:
            stacks.append(e)
    stacks += _tasks(c)
    langs = sorted(({"id": k, "name": NAMES[k], "files": n} for k, n in c.counts.items()), key=lambda x: -x["files"])
    git = (root / ".git").exists()
    return {"root": str(root), "languages": langs, "stacks": stacks, "git": git,
            "gitTool": bool(c.which("git")), "shell": "PowerShell" if WIN else "bash",
            "tools": sorted({t for s in stacks for t in s["tools"]}), "missing": sorted({t for s in stacks for t in s["missing"]})}


LABEL = {"test": "tests", "build": "construire", "run": "exécuter", "lint": "vérifier (lint)", "format": "format", "install": "installer (SUR ACCORD)"}


def prompt(root: str | Path, info: dict | None = None) -> str:
    """Texte pour le prompt système : langages, outils présents, commandes utiles, règles d'installation."""
    d = info or detect(root)
    if not d["languages"] and not d["stacks"]:
        return ("\n\n## Projet\nDossier sans code reconnu. Les commandes passent par " + d["shell"] +
                ". N'installe rien (paquet, outil) sans l'accord explicite de l'utilisateur.")
    lines = ["", "", "## Projet détecté"]
    if d["languages"]:
        lines.append("Langages : " + ", ".join(f"{x['name']} ({x['files']} fichier{'s' if x['files'] > 1 else ''})" for x in d["languages"][:8]) + ".")
    for s in d["stacks"]:
        lines.append(f"- {s['name']}" + (f" — outils : {', '.join(s['tools'])}" if s["tools"] else "") +
                     (f" — ABSENTS du PATH : {', '.join(s['missing'])}" if s["missing"] else ""))
        for k in ("test", "build", "run", "lint", "format", "install"):
            if s["commands"].get(k):
                lines.append(f"    {LABEL[k]} : `{s['commands'][k]}`")
        for n in s["notes"]:
            lines.append(f"    note : {n}")
    lines.append(f"Git : {'dépôt git' if d['git'] else 'pas de dépôt git'}" + ("" if d["gitTool"] else " (git absent du PATH)") + ".")
    lines.append(f"Les commandes de run_command passent par {d['shell']}" +
                 (" (enchaîne avec « ; if ($?) { … } », pas « && »)" if WIN else "") + ".")
    lines.append("Règles : utilise ces commandes pour vérifier ton travail (tests, build, lint). N'utilise que les outils présents ; "
                 "si un outil manque, dis-le et propose la commande d'installation sans la lancer. N'installe AUCUN paquet, "
                 "dépendance ni outil sans l'accord explicite de l'utilisateur.")
    return "\n".join(lines)
