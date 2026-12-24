"""Façons de travailler : Atelier « Guidé » ou « Libre » (discussion en autonomie), Studio « Projet » ou « Libre ».

- Le mode de l'Atelier est mémorisé par dossier (fichier atelier-modes.json du dossier de Seydam).
- En mode libre, l'agent tient une liste de tâches visible (outil plan_taches), vérifie par les tests et résume.
- Commandes saisies dans le champ : « /plan », « /tests » (développées ici), « @fichier » (contenu joint), « !commande »
  (exécutée directement : c'est l'utilisateur qui la tape). « /diff », « /annuler », « /effacer » sont traitées par l'interface
  avec les routes de atelier_web.py.
Les garde-fous (dossier de travail, sauvegardes, niveaux d'accord) sont ceux de workspace.py et agent.py, inchangés.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from . import fichiers
from .config import P

ATELIER_MODES = ("guide", "libre")
STUDIO_MODES = ("projet", "libre")
_LOCK = threading.Lock()


# ── Mode de l'Atelier, par dossier ───────────────────────────────────────────
def _file() -> Path:
    return P.home / "atelier-modes.json"


def _key(path: str) -> str:
    try:
        p = Path(path).expanduser().resolve()
    except OSError:
        p = Path(path)
    return os.path.normcase(str(p))


def _all() -> dict:
    try:
        d = fichiers.lire_json(_file())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def get_mode(path: str) -> str:
    m = _all().get(_key(path)) if path else None
    return m if m in ATELIER_MODES else "guide"


def set_mode(path: str, mode: str) -> str:
    if mode not in ATELIER_MODES:
        raise ValueError("Mode inconnu : choisis « guide » ou « libre ».")
    with _LOCK:
        d = _all()
        d[_key(path)] = mode
        f = _file()
        f.parent.mkdir(parents=True, exist_ok=True)
        fichiers.ecrire(f, json.dumps(d, ensure_ascii=False, indent=1))
    return mode


# ── Liste de tâches (plan) ───────────────────────────────────────────────────
PLAN_NAME = "plan_taches"
PLAN_TOOL = {"type": "function", "function": {
    "name": PLAN_NAME,
    "description": "Crée ou met à jour ta liste de tâches, affichée en direct à l'utilisateur. Envoie la liste COMPLÈTE à chaque appel "
                   "(3 à 8 tâches courtes et vérifiables). Une seule tâche « en_cours » à la fois ; passe-la à « fait » dès qu'elle est terminée.",
    "parameters": {"type": "object", "properties": {
        "taches": {"type": "array", "items": {"type": "object", "properties": {
            "titre": {"type": "string", "description": "tâche courte, à l'infinitif"},
            "etat": {"type": "string", "enum": ["a_faire", "en_cours", "fait"]}}, "required": ["titre", "etat"]}}},
        "required": ["taches"]}}}
_STATUS = {"a_faire": "todo", "à_faire": "todo", "todo": "todo", "pending": "todo", "en_cours": "doing", "doing": "doing",
           "in_progress": "doing", "fait": "done", "faite": "done", "done": "done", "completed": "done", "termine": "done", "terminé": "done"}


def normalize_plan(args: dict | None) -> list[dict]:
    """Liste propre [{"title", "status": todo|doing|done}] ; tolère des chaînes et des noms de champs anglais."""
    raw = (args or {}).get("taches") or (args or {}).get("tasks") or (args or {}).get("todos") or []
    if isinstance(raw, str):
        raw = [x for x in raw.splitlines() if x.strip()]
    items = []
    for it in raw[:20] if isinstance(raw, list) else []:
        if isinstance(it, str):
            m = re.match(r"\s*(?:[-*]\s*)?(?:\[( |x|X|~)\]\s*)?(.+)", it)
            title, st = m[2], {"x": "done", "X": "done", "~": "doing"}.get(m[1] or " ", "todo")
        elif isinstance(it, dict):
            title = it.get("titre") or it.get("title") or it.get("content") or it.get("text") or ""
            st = _STATUS.get(str(it.get("etat") or it.get("status") or "todo").strip().lower().replace(" ", "_"), "todo")
        else:
            continue
        title = re.sub(r"\s+", " ", str(title)).strip()[:200]
        if title:
            items.append({"title": title, "status": st})
    doing = [i for i, x in enumerate(items) if x["status"] == "doing"]
    for i in doing[1:]:  # une seule tâche en cours
        items[i]["status"] = "todo"
    return items


def plan_result(args: dict | None) -> tuple[str, dict]:
    items = normalize_plan(args)
    if not items:
        return ("Erreur : liste vide. Envoie taches = [{titre, etat}] avec etat a_faire, en_cours ou fait.",
                {"summary": "liste de tâches vide"})
    done = sum(x["status"] == "done" for x in items)
    cur = next((x["title"] for x in items if x["status"] == "doing"), None)
    left = [x["title"] for x in items if x["status"] != "done"]
    txt = f"Liste de tâches à jour : {done}/{len(items)} faites." + (f" En cours : {cur}." if cur else "")
    txt += " Continue avec les outils." if left else " Tout est fait : vérifie (tests) puis résume ce qui a été fait."
    return txt, {"summary": f"{done}/{len(items)} faites", "plan": items}


def unfinished(plan: list[dict] | None) -> list[str]:
    return [x["title"] for x in plan or [] if x["status"] != "done"]


def asks_user(content: str) -> bool:
    """La réponse se termine par une question à l'utilisateur (on ne relance pas le modèle dans ce cas)."""
    lines = [x for x in (content or "").strip().splitlines() if x.strip()]
    return bool(lines) and "?" in "\n".join(lines[-3:])


# ── Consignes ────────────────────────────────────────────────────────────────
FREE_SYSTEM = (
    "Mode agent LIBRE : l'utilisateur discute avec toi à propos du dossier « {root} » et tu travailles en autonomie jusqu'au résultat, "
    "comme un développeur dans un terminal. Tu as des outils pour lister, lire, chercher, écrire, modifier des fichiers et exécuter des commandes.\n"
    "Façon de travailler :\n"
    "- Pour une demande simple (question, explication), réponds directement après avoir lu ce qu'il faut.\n"
    "- Pour une demande en plusieurs étapes, établis d'abord ta liste de tâches avec l'outil plan_taches, puis tiens-la à jour "
    "(« en_cours » quand tu commences une tâche, « fait » dès qu'elle est finie). L'utilisateur la voit en direct.\n"
    "- Explore avant d'agir (list_files, search_files, read_file) : ne modifie jamais un fichier que tu n'as pas lu. Préfère edit_file à write_file.\n"
    "- N'annonce pas ce que tu vas faire sans le faire : enchaîne les appels d'outils jusqu'à ce que la tâche soit finie.\n"
    "- Vérifie par les tests : après une modification de code, lance les tests du projet ({tests}) ou, à défaut, exécute le programme. "
    "En cas d'échec, lis l'erreur, corrige et relance ; après 3 essais infructueux, arrête et explique le blocage.\n"
    "- Ne pose une question que si une information indispensable manque ou si l'action serait risquée ou irréversible ; "
    "sinon fais le choix le plus raisonnable et signale-le en une phrase.\n"
    "- Termine par un résumé bref : ce qui a été fait (fichiers), ce qui a été vérifié (commande et résultat), ce qui reste éventuellement.\n"
    "Les chemins sont relatifs au dossier de travail ; tu ne peux rien faire en dehors. Certaines actions attendent l'accord de l'utilisateur : "
    "s'il refuse, ne réessaie pas la même action, propose une autre approche."
)

NUDGE = ("Ta liste de tâches n'est pas terminée ({left}). Continue avec les outils jusqu'à ce que tout soit fait, mets la liste à jour, "
         "vérifie (tests), puis résume. Si tu es bloqué ou as besoin d'une décision de l'utilisateur, dis-le simplement en une phrase.")


def free_system(root: Path) -> str:
    cmd = detect_tests(root)
    return FREE_SYSTEM.format(root=root, tests=f"commande probable : {cmd}" if cmd else "cherche comment les lancer")


STUDIO_FREE = (
    "\n\n## STUDIO SEYDAM — projet « {name} » ({type}), mode LIBRE, niveau {level}\n"
    "Pas d'étapes imposées : l'utilisateur décrit ce qu'il veut et vous itérez ensemble en discutant. Règles :\n"
    "- Construis tout de suite une première version qui fonctionne, petite, puis améliore-la à chaque message.\n"
    "- Un fichier n'existe que si tu appelles write_file (ou edit_file). N'écris jamais le contenu d'un fichier dans ta réponse.\n"
    "- Projet web, ou sans préférence de technologie : un index.html à la racine (HTML, CSS et JavaScript sans étape de construction), "
    "pour que l'aperçu se mette à jour en direct à chaque modification. Après chaque modification d'un projet web, appelle verifier_apercu et corrige les erreurs.\n"
    "- Autre type de projet : enregistre la technologie et la commande de lancement avec studio_projet (run, test, preview=run), "
    "puis vérifie en lançant le programme ou ses tests avec run_command.\n"
    "- Pour une demande en plusieurs étapes, tiens une liste de tâches avec plan_taches.\n"
    "- Ne pose de question que si c'est indispensable ; sinon fais un choix raisonnable et dis-le en une ligne.\n"
    "- Termine chaque réponse par une ou deux phrases : ce qui a changé et ce que l'utilisateur peut essayer ensuite.\n"
    "- Projet inspiré d'un jeu ou d'un logiciel existant : reprends le genre et les mécaniques, jamais son nom, ses personnages, "
    "son logo, ses images ou ses sons ; invente un univers original.\n"
    "- Les modèles tournent en local : fichiers compacts, modifications ciblées.\n"
    "{level_rule}"
)


def studio_prompt(root: Path, meta: dict, machine: dict) -> str:
    from . import studio
    s = STUDIO_FREE.format(name=meta["name"], type=studio.TYPES.get(meta["type"], meta["type"]), level=studio.LEVELS.get(meta.get("level"), ""),
                           level_rule=studio.LEVEL_RULE.get(meta.get("level"), ""))
    tools = ", ".join(f"{t['name']} (commande : {t['cmd']})" for t in machine.get("toolchains", []) if t.get("available")) or "aucun détecté"
    s += f"\nOutils de développement installés : {tools}."
    if meta.get("stack", {}).get("preferred"):
        s += f"\nChoix de l'utilisateur pour la technologie : {meta['stack']['preferred']}."
    if meta.get("idea"):
        s += f"\n\n## Idée de départ (mots de l'utilisateur)\n{meta['idea']}"
    if meta.get("stack"):
        s += "\n\n## Choix techniques enregistrés\n" + json.dumps(meta["stack"], ensure_ascii=False)
    if meta.get("existing"):
        s += "\n\nCe dossier contenait déjà des fichiers : explore-le (list_files, read_file) avant de modifier quoi que ce soit."
    return s


# ── Tests du projet ──────────────────────────────────────────────────────────
def detect_tests(root: Path) -> str | None:
    """Commande de test la plus probable d'un dossier (None si rien de reconnu) : d'abord celle des outils présents
    dans le PATH (detect_project), sinon une estimation d'après les fichiers repères."""
    root = Path(root)
    try:
        found = next((s["commands"]["test"] for s in detect_project(root)["stacks"] if s["commands"].get("test")), None)
    except OSError:
        found = None
    if found:
        return found
    try:
        names = {p.name for p in root.iterdir()}
    except OSError:
        return None
    if "package.json" in names:
        try:
            t = (json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts") or {}).get("test", "")
            if t and "no test specified" not in t:
                return "npm test"
        except (OSError, ValueError):
            pass
    py_tests = (root / "tests").is_dir() or any(n.startswith("test_") and n.endswith(".py") for n in names) or "pytest.ini" in names
    if py_tests or "conftest.py" in names:
        return "python -m pytest -q"
    if "pyproject.toml" in names:
        try:
            if "pytest" in (root / "pyproject.toml").read_text(encoding="utf-8", errors="replace"):
                return "python -m pytest -q"
        except OSError:
            pass
    for f, cmd in (("Cargo.toml", "cargo test"), ("go.mod", "go test ./..."), ("pom.xml", "mvn -q test"), ("build.gradle", "gradle test"),
                   ("build.gradle.kts", "gradle test"), ("mix.exs", "mix test"), ("composer.json", "composer test")):
        if f in names:
            return cmd
    if any(n.endswith((".sln", ".csproj")) for n in names):
        return "dotnet test"
    if "Makefile" in names:
        try:
            if re.search(r"^test\s*:", (root / "Makefile").read_text(encoding="utf-8", errors="replace"), re.M):
                return "make test"
        except OSError:
            pass
    return None


# ── Commandes saisies dans le champ ──────────────────────────────────────────
COMMANDS = [
    {"cmd": "/plan", "args": "<demande>", "desc": "Établir la liste de tâches sans rien modifier, puis attendre ton feu vert", "where": "serveur"},
    {"cmd": "/tests", "args": "", "desc": "Lancer les tests du projet et corriger ce qui échoue", "where": "serveur"},
    {"cmd": "/diff", "args": "", "desc": "Voir toutes les modifications de cette conversation", "where": "interface"},
    {"cmd": "/annuler", "args": "", "desc": "Annuler la dernière modification de fichier", "where": "interface"},
    {"cmd": "/effacer", "args": "", "desc": "Repartir d'une conversation vide (le dossier reste ouvert)", "where": "interface"},
    {"cmd": "/aide", "args": "", "desc": "Rappeler les commandes", "where": "interface"},
]
_AT_RE = re.compile(r"(?<![\w@])@((?:[\w.\-]+[/\\])*[\w.\-]+)")
MAX_AT = 20000


def direct_command(text: str) -> str | None:
    """« !commande » : commande que l'utilisateur exécute lui-même (pas de modèle)."""
    t = (text or "").strip()
    return (t[1:].strip() or None) if t.startswith("!") else None


def expand(text: str, root: Path | None, autres=None) -> str:
    """Développe /plan, /tests et @fichier en consignes pour le modèle. Le reste du texte est gardé tel quel."""
    t = (text or "").strip()
    if t.startswith("!"):  # commande directe : gardée telle quelle
        return t
    low = t.lower()
    if low == "/plan" or low.startswith("/plan "):
        ask = t[5:].strip() or "la demande précédente"
        t = ("Établis d'abord ta liste de tâches pour la demande ci-dessous avec l'outil plan_taches, en explorant le dossier si besoin "
             "(lecture seulement). NE MODIFIE AUCUN fichier et ne lance aucune commande qui change quelque chose. "
             "Présente la liste en quelques lignes, avec les points à trancher s'il y en a, puis attends mon feu vert.\n\nDemande : " + ask)
    elif low == "/tests" or low.startswith("/tests "):
        cmd = detect_tests(root) if root else None
        extra = t[6:].strip()
        t = ((f"Lance les tests du projet (commande probable : `{cmd}`). " if cmd else
              "Trouve comment tester ce projet (tests existants, sinon exécution du programme) et lance-les. ")
             + "S'il y a des échecs, analyse-les, corrige le code puis relance jusqu'à ce qu'ils passent. "
               "Termine par le résultat des tests et la liste des corrections." + (f"\n\nPrécision : {extra}" if extra else ""))
    if root is None or "@" not in t:
        return t
    from .workspace import Workspace, WorkspaceError
    try:
        ws = Workspace(str(root), autres=autres)
    except WorkspaceError:
        return t
    joined, seen = [], set()
    for m in _AT_RE.finditer(t):
        rel = m[1].rstrip(".,;:!?")
        if rel in seen or len(joined) >= 6:
            continue
        seen.add(rel)
        try:
            p = ws.resolve(rel, must_exist=True)
            if p.is_dir():
                txt, _ = ws.t_list_files(rel)
                joined.append(f"[Dossier « {ws.rel(p)} » mentionné par l'utilisateur]\n{txt[:4000]}")
            elif p.stat().st_size <= 2_000_000:
                body = ws._read_text(p)
                cut = len(body) > MAX_AT
                joined.append(f"[Fichier « {ws.rel(p)} » joint par l'utilisateur{' (début seulement)' if cut else ''}]\n```\n{body[:MAX_AT]}\n```")
        except (WorkspaceError, OSError):
            continue
    return t + ("\n\n" + "\n\n".join(joined) if joined else "")


def list_files(root: Path, query: str = "", limit: int = 60, autres: dict[str, Path] | None = None) -> list[str]:
    """Fichiers et dossiers pour la complétion de « @ » (les plus courts d'abord parmi ceux qui correspondent).
    Ceux des autres dossiers ouverts commencent par le nom de leur dossier."""
    from .workspace import SKIP_DIRS
    q = (query or "").lower().replace("\\", "/")
    out: list[str] = []
    for prefixe, dossier in [("", root), *((f"{n}/", d) for n, d in (autres or {}).items())]:
        trouves = 0
        if prefixe and (not q or q in prefixe.lower()):
            out.append(prefixe)
        for dirpath, dirnames, filenames in os.walk(dossier):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
            base = Path(dirpath).relative_to(dossier).as_posix()
            for n in [d + "/" for d in dirnames] + sorted(filenames):
                rel = prefixe + (n if base == "." else f"{base}/{n}")
                if not q or q in rel.lower():
                    out.append(rel)
                    trouves += 1
            if trouves > 4000:
                break
    tail = q.split("/")[-1]

    def rank(r: str) -> tuple:
        name = r.rstrip("/").split("/")[-1].lower()
        return (bool(tail) and not name.startswith(tail), r.count("/"), len(r))
    out.sort(key=rank)
    return out[:limit]


# ── Langages et outils du projet (tous langages) ─────────────────────────────
# Détection : fichiers repères et échantillon borné de l'arborescence du dossier. Un outil n'est proposé que s'il est
# dans le PATH (ou fourni par le projet : gradlew, mvnw). Les commandes d'installation demandent toujours l'accord
# (installs(), utilisé par workspace.needs_approval). Le résumé (project_prompt) va dans le prompt système de l'agent.
import shutil  # noqa: E402
import sys  # noqa: E402
from typing import Callable  # noqa: E402

WIN = sys.platform == "win32"
PROJECT_SKIP = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", ".mypy_cache", ".pytest_cache", ".tox",
        "dist", "build", "target", "out", "bin", "obj", ".gradle", ".idea", ".vscode", "vendor", ".dart_tool", "_build", "deps",
        ".stack-work", "dist-newstyle", ".build", "Pods", ".seydam", ".next", ".nuxt", "coverage"}
MAX_FILES = 4000
MAX_DEPTH = 6

# extension → langage (pour compter les fichiers)
LANG_EXT = {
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
LANG_NAMES = {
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


def _scan(root: Path) -> tuple[dict[str, int], set[str]]:
    """Échantillon borné de l'arborescence : nombre de fichiers par langage, et chemins relatifs (posix) vus."""
    counts: dict[str, int] = {}
    seen: set[str] = set()
    n = 0
    base_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).parts) - base_depth
        dirnames[:] = sorted(d for d in dirnames if d not in PROJECT_SKIP and not d.startswith(".")) if depth < MAX_DEPTH else []
        for f in filenames:
            n += 1
            if n > MAX_FILES:
                return counts, seen
            rel = (Path(dirpath) / f).relative_to(root).as_posix()
            seen.add(rel)
            lang = LANG_EXT.get(Path(f).suffix.lower())
            if lang:
                counts[lang] = counts.get(lang, 0) + 1
    return counts, seen


class _Ctx:
    def __init__(self, root: Path, which: Callable[[str], str | None]):
        self.root, self.which = root, which
        self.counts, self.files = _scan(root)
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
        n = next((s for s in names if s in scripts and "no test specified" not in str(scripts[s])), None)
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


def detect_project(root: str | Path, which: Callable[[str], str | None] | None = None) -> dict:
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
    langs = sorted(({"id": k, "name": LANG_NAMES[k], "files": n} for k, n in c.counts.items()), key=lambda x: -x["files"])
    git = (root / ".git").exists()
    return {"root": str(root), "languages": langs, "stacks": stacks, "git": git,
            "gitTool": bool(c.which("git")), "shell": "PowerShell" if WIN else "bash",
            "tools": sorted({t for s in stacks for t in s["tools"]}), "missing": sorted({t for s in stacks for t in s["missing"]})}


CMD_LABEL = {"test": "tests", "build": "construire", "run": "exécuter", "lint": "vérifier (lint)", "format": "format", "install": "installer (SUR ACCORD)"}


def project_prompt(root: str | Path, info: dict | None = None) -> str:
    """Texte pour le prompt système : langages, outils présents, commandes utiles, règles d'installation."""
    d = info or detect_project(root)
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
                lines.append(f"    {CMD_LABEL[k]} : `{s['commands'][k]}`")
        for n in s["notes"]:
            lines.append(f"    note : {n}")
    lines.append(f"Git : {'dépôt git' if d['git'] else 'pas de dépôt git'}" + ("" if d["gitTool"] else " (git absent du PATH)") + ".")
    lines.append(f"Les commandes de run_command passent par {d['shell']}" +
                 (" (enchaîne avec « ; if ($?) { … } », pas « && »)" if WIN else "") + ".")
    lines.append("Règles : utilise ces commandes pour vérifier ton travail (tests, build, lint). N'utilise que les outils présents ; "
                 "si un outil manque, dis-le et propose la commande d'installation sans la lancer. N'installe AUCUN paquet, "
                 "dépendance ni outil sans l'accord explicite de l'utilisateur.")
    return "\n".join(lines)
