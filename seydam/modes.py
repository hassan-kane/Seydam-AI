"""Façons de travailler : Atelier « Guidé » ou « Libre » (discussion façon Claude Code), Studio « Projet » ou « Libre ».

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
        d = json.loads(_file().read_text(encoding="utf-8"))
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
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, f)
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
    """Commande de test la plus probable d'un dossier (None si rien de reconnu)."""
    root = Path(root)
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


def expand(text: str, root: Path | None) -> str:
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
        ws = Workspace(str(root))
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


def list_files(root: Path, query: str = "", limit: int = 60) -> list[str]:
    """Fichiers et dossiers pour la complétion de « @ » (les plus courts d'abord parmi ceux qui correspondent)."""
    from .workspace import SKIP_DIRS
    q = (query or "").lower().replace("\\", "/")
    out: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        base = Path(dirpath).relative_to(root).as_posix()
        for n in [d + "/" for d in dirnames] + sorted(filenames):
            rel = n if base == "." else f"{base}/{n}"
            if not q or q in rel.lower():
                out.append(rel)
        if len(out) > 4000:
            break
    tail = q.split("/")[-1]

    def rank(r: str) -> tuple:
        name = r.rstrip("/").split("/")[-1].lower()
        return (bool(tail) and not name.startswith(tail), r.count("/"), len(r))
    out.sort(key=rank)
    return out[:limit]
