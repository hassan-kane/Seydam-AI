"""Mode agent : Seydam travaille dans UN dossier choisi par l'utilisateur.

Outils : lister, lire, chercher, écrire, modifier, déplacer vers la corbeille de Seydam, exécuter une commande.
Garde-fous :
  - tout chemin est résolu et doit rester DANS le dossier de travail (pas de « .. », pas de lien qui sort) ;
  - dossiers système et racines de disque refusés comme dossier de travail ;
  - avant chaque modification, l'ancienne version est sauvegardée (annulation possible) ;
  - « supprimer » déplace dans une corbeille interne, rien n'est effacé définitivement ;
  - écritures et commandes demandent l'accord de l'utilisateur, sauf s'il a choisi de les autoriser.
"""
from __future__ import annotations

import copy
import difflib
import fnmatch
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .config import P
from .util import NO_WINDOW, posix_shell

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist", "build", ".seydam"}
MAX_READ = 200_000
TEXT_EXT_DENY = {".exe", ".dll", ".so", ".bin", ".gguf", ".zip", ".7z", ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".mp3", ".mp4", ".wav"}

READ_TOOLS = {"list_files", "read_file", "search_files"}
WRITE_TOOLS = {"write_file", "edit_file", "move_path", "delete_path"}
EXEC_TOOLS = {"run_command"}

TOOLS = [
    {"type": "function", "function": {"name": "list_files", "description":
     "Liste les fichiers et dossiers du dossier de travail (ou d'un sous-dossier), avec leur taille. Utilise pattern (ex. '*.py') pour filtrer, recursive pour descendre.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "sous-dossier relatif, '.' par défaut"},
                                                     "pattern": {"type": "string"}, "recursive": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "read_file", "description":
     "Lit un fichier texte du dossier de travail. Renvoie le contenu avec numéros de ligne. start_line/end_line pour un extrait.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}},
                    "required": ["path"]}}},
    {"type": "function", "function": {"name": "search_files", "description":
     "Cherche un texte ou une expression régulière dans les fichiers du dossier de travail. Renvoie fichier:ligne: texte.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "glob": {"type": "string", "description": "ex. '*.py'"},
                                                     "regex": {"type": "boolean"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "write_file", "description":
     "Crée ou remplace entièrement un fichier (contenu complet). Pour une petite modification, préfère edit_file.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "edit_file", "description":
     "Remplace un passage exact d'un fichier par un nouveau texte. old_text doit apparaître exactement une fois (copie-le depuis read_file, sans les numéros de ligne).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}},
                    "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {"name": "move_path", "description": "Déplace ou renomme un fichier ou un dossier à l'intérieur du dossier de travail.",
     "parameters": {"type": "object", "properties": {"source": {"type": "string"}, "destination": {"type": "string"}}, "required": ["source", "destination"]}}},
    {"type": "function", "function": {"name": "delete_path", "description":
     "Met un fichier ou un dossier à la corbeille de Seydam (récupérable, rien n'est effacé définitivement).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "run_command", "description":
     "Exécute une commande dans le dossier de travail (PowerShell sous Windows, bash ailleurs) : tests, build, git status, scripts… "
     "120 s max. Renvoie la sortie et le code de retour.",
     "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}},
]

SYSTEM = (
    "Mode agent : tu travailles directement dans le dossier « {root} » de l'utilisateur, avec des outils pour lister, lire, chercher, "
    "écrire et modifier des fichiers et exécuter des commandes. Méthode :\n"
    "1. Comprends la demande ; si elle est ambiguë sur un point important, pose UNE question avant d'agir.\n"
    "2. Explore d'abord (list_files, search_files, read_file) : ne modifie jamais un fichier que tu n'as pas lu.\n"
    "3. Annonce ton plan en quelques points, puis exécute-le étape par étape.\n"
    "4. Préfère edit_file (modifications ciblées) à write_file pour les fichiers existants.\n"
    "5. Vérifie ton travail : relis les fichiers modifiés, lance les tests ou le programme quand c'est possible, corrige les erreurs.\n"
    "6. Termine par un résumé clair : fichiers créés/modifiés, ce qui a été vérifié, ce qui reste à faire.\n"
    "Les chemins sont relatifs au dossier de travail. Tu ne peux rien faire en dehors. Certaines actions attendent l'accord de l'utilisateur : "
    "s'il refuse, ne réessaie pas la même action, propose une autre approche ou demande-lui ce qu'il préfère."
)

FORBIDDEN = [os.environ.get("SYSTEMROOT", r"C:\Windows"), os.environ.get("ProgramFiles", r"C:\Program Files"),
             os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramData", r"C:\ProgramData"),
             "/bin", "/sbin", "/usr", "/etc", "/boot", "/System", "/Library"]


class WorkspaceError(Exception):
    pass


def validate_root(path: str) -> Path:
    """Dossier de travail acceptable : existe, n'est pas une racine de disque, ni un dossier système, ni le dossier personnel entier."""
    if not path:
        raise WorkspaceError("Aucun dossier choisi.")
    p = Path(path).expanduser()
    try:
        p = p.resolve(strict=True)
    except OSError:
        raise WorkspaceError(f"Dossier introuvable : {path}")
    if not p.is_dir():
        raise WorkspaceError("Ce chemin n'est pas un dossier.")
    if p.parent == p:
        raise WorkspaceError("Choisis un dossier précis, pas la racine d'un disque.")
    if p == Path.home().resolve():
        raise WorkspaceError("Choisis un sous-dossier précis plutôt que tout ton dossier personnel.")
    for f in FORBIDDEN:
        try:
            fr = Path(f).resolve()
        except OSError:
            continue
        if p == fr or fr in p.parents:
            raise WorkspaceError("Dossier système : choisis un dossier de projet ou de documents.")
    if p == P.home.resolve() or P.home.resolve() in p.parents:
        raise WorkspaceError("Le dossier interne de Seydam AI ne peut pas servir de dossier de travail.")
    return p


def _interdit(p: Path) -> bool:
    """Dossier système ou dossier interne de Seydam (ou l'un de leurs sous-dossiers)."""
    for f in [*FORBIDDEN, str(P.home)]:
        try:
            fr = Path(f).resolve()
        except OSError:
            continue
        if p == fr or fr in p.parents:
            return True
    return False


def _cache(p: Path) -> bool:
    """Dossier caché : nom en « . », ou attribut caché / système sous Windows."""
    if p.name.startswith((".", "$")):
        return True
    try:
        return bool(getattr(p.stat(), "st_file_attributes", 0) & 0x6)
    except OSError:
        return True


def _disques() -> list[str]:
    if os.name != "nt":
        return ["/"]
    if hasattr(os, "listdrives"):
        return [d for d in os.listdrives() if os.path.isdir(d)]
    return [f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.isdir(f"{c}:\\")]


def explorer(path: str | None, limite: int = 500) -> dict:
    """Sous-dossiers visibles d'un dossier, pour choisir un dossier de travail depuis un autre appareil. Sans chemin : le dossier
    personnel. Jamais de nom de fichier ; dossiers cachés, système et interne de Seydam écartés."""
    try:
        p = Path(path).expanduser().resolve(strict=True) if path else Path.home().resolve()
    except (OSError, ValueError):
        raise WorkspaceError(f"Dossier introuvable : {path}")
    if not p.is_dir():
        raise WorkspaceError("Ce chemin n'est pas un dossier.")
    if _interdit(p):
        raise WorkspaceError("Dossier système : choisis un dossier de projet ou de documents.")
    noms = []
    try:
        with os.scandir(p) as it:
            for e in it:
                try:
                    if e.is_dir() and not _cache(Path(e.path)) and not _interdit(Path(e.path).resolve()):
                        noms.append({"nom": e.name, "path": e.path})
                except OSError:
                    continue
    except OSError:
        raise WorkspaceError("Seydam n'a pas le droit de lire ce dossier.")
    try:
        validate_root(str(p))
        ok = True
    except WorkspaceError:
        ok = False
    noms.sort(key=lambda x: x["nom"].lower())
    return {"path": str(p), "nom": p.name or str(p), "parent": None if p.parent == p else str(p.parent), "dossiers": noms[:limite],
            "tronque": len(noms) > limite, "choisissable": ok, "personnel": str(Path.home()), "disques": _disques()}


AUTRES_MAX = 8


def _dedans(p: Path, racines) -> bool:
    return any(p == r or r in p.parents for r in racines)


def autres_dossiers(root: Path, chemins) -> dict[str, Path]:
    """Dossiers ouverts en plus du principal : {nom affiché: chemin}. Un dossier déjà couvert par un autre est ignoré ;
    deux dossiers du même nom sont distingués (« api », « api 2 »)."""
    out: dict[str, Path] = {}
    for c in list(chemins or [])[:AUTRES_MAX]:
        p = validate_root(c if isinstance(c, str) else "")
        if _dedans(p, [root, *out.values()]):
            continue
        nom, n, pris = p.name, 2, {x.lower() for x in out} | {root.name.lower()}
        while nom.lower() in pris:
            nom, n = f"{p.name} {n}", n + 1
        out[nom] = p
    return out


def racines(w: dict | None) -> list[Path]:
    """Tous les dossiers ouverts dans une conversation, le principal d'abord."""
    root = validate_root((w or {}).get("path") or "")
    return [root, *autres_dossiers(root, (w or {}).get("autres")).values()]


class Workspace:
    def __init__(self, root: str, conv_id: str = "default", autres=None):
        self.root = validate_root(root)
        self.autres = autres_dossiers(self.root, autres)
        self.conv_id = re.sub(r"[^\w-]", "", conv_id) or "default"
        self.changes: list[dict] = []
        self.guard = None  # Studio : fonction (chemin relatif, outil) -> refus ou None

    def guard_error(self, name: str, args: dict) -> str | None:
        """Refus éventuel imposé par l'étape du Studio (vérifié AVANT de demander l'accord de l'utilisateur)."""
        if not self.guard or name in READ_TOOLS:
            return None
        if name in EXEC_TOOLS:
            return self.guard("", name)
        paths = [args.get("source"), args.get("destination")] if name == "move_path" else [args.get("path")]
        for rel in paths:
            try:
                p = self.resolve(rel or "")
            except WorkspaceError as e:
                return str(e)
            err = self.guard(self.rel(p), name)
            if err:
                return err
        return None

    # ── chemins ──
    def resolve(self, rel: str, must_exist: bool = False) -> Path:
        rel = (rel or ".").strip().strip('"').strip("'")
        p = Path(rel)
        tete = p.parts[0] if p.parts else ""
        autre = None if p.is_absolute() else next((d for n, d in self.autres.items() if n.lower() == tete.removeprefix("@").lower()), None)
        if autre and (tete.startswith("@") or not (self.root / tete).exists()):     # « @api/src/x.py » : dans un autre dossier ouvert
            p = autre.joinpath(*p.parts[1:]).resolve()
            if not _dedans(p, [autre]):
                raise WorkspaceError(f"Chemin hors du dossier de travail refusé : {rel}")
        p = (p if p.is_absolute() else self.root / p).resolve()
        if not _dedans(p, self.racines):
            raise WorkspaceError(f"Chemin hors du dossier de travail refusé : {rel}")
        if must_exist and not p.exists():
            raise WorkspaceError(f"Introuvable : {rel}")
        return p

    @property
    def racines(self) -> list[Path]:
        return [self.root, *self.autres.values()]

    def tools(self) -> list[dict]:
        """Outils proposés au modèle ; avec plusieurs dossiers ouverts, run_command peut viser l'un d'eux."""
        if not self.autres:
            return TOOLS
        out = copy.deepcopy(TOOLS)
        for t in out:
            if t["function"]["name"] == "run_command":
                t["function"]["parameters"]["properties"]["path"] = {"type": "string", "description": "dossier où lancer la commande, ex. '@"
                                                                     + next(iter(self.autres)) + "' ; '.' (dossier principal) par défaut"}
        return out

    def consigne(self) -> str:
        """À ajouter au prompt quand plusieurs dossiers sont ouverts."""
        if not self.autres:
            return ""
        return ("\n\nAutres dossiers ouverts par l'utilisateur, en plus du dossier principal :\n" + "\n".join(f"- @{n} : {p}" for n, p in self.autres.items())
                + "\nUn chemin qui commence par @nom désigne un fichier de ce dossier (ex. @" + next(iter(self.autres)) + "/README.md) ; sans @nom, c'est le "
                  "dossier principal. search_files cherche dans tous les dossiers. Pour lancer une commande ailleurs que dans le dossier principal, donne path.")

    def rel(self, p: Path) -> str:
        for n, d in self.autres.items():
            if _dedans(p, [d]):
                return f"@{n}/{p.relative_to(d).as_posix()}" if p != d else f"@{n}"
        return p.relative_to(self.root).as_posix() if p != self.root else "."

    def _walk(self, base: Path, recursive: bool):
        if not recursive:
            yield from sorted(base.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
            return
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".seydam"))
            for n in sorted(filenames):
                yield Path(dirpath) / n

    # ── sauvegardes ──
    def _backup(self, p: Path) -> str | None:
        if not p.exists():
            return None
        d = P.home / "agent-backups" / self.conv_id / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        d.mkdir(parents=True, exist_ok=True)
        dst = d / p.name
        (shutil.copytree if p.is_dir() else shutil.copy2)(p, dst)
        return str(dst)

    def _record(self, kind: str, path: Path, backup: str | None, extra: dict | None = None) -> dict:
        ch = {"id": uuid.uuid4().hex[:10], "kind": kind, "path": self.rel(path), "abs": str(path), "root": str(next((r for r in self.racines if _dedans(path, [r])), self.root)), "backup": backup, "ts": time.time(), **(extra or {})}
        self.changes.append(ch)
        log = P.home / "agent-backups" / self.conv_id / "changes.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps(ch, ensure_ascii=False) + "\n")
        return ch

    # ── aperçu avant accord ──
    def preview(self, name: str, args: dict) -> dict:
        """Ce que l'utilisateur voit avant d'autoriser : diff, cible, commande."""
        try:
            if name == "write_file":
                p = self.resolve(args.get("path", ""))
                old = self._read_text(p) if p.exists() else ""
                return {"target": self.rel(p), "new": not p.exists(), "diff": _diff(old, args.get("content", ""), self.rel(p))}
            if name == "edit_file":
                p = self.resolve(args.get("path", ""), must_exist=True)
                old = self._read_text(p)
                new = old.replace(args.get("old_text", ""), args.get("new_text", ""), 1)
                return {"target": self.rel(p), "diff": _diff(old, new, self.rel(p))}
            if name == "move_path":
                return {"target": f"{args.get('source')} → {args.get('destination')}"}
            if name == "delete_path":
                return {"target": args.get("path")}
            if name == "run_command":
                return {"target": args.get("command", ""), "cwd": str(self.resolve(args.get("path") or ".", must_exist=True))}
        except WorkspaceError as e:
            return {"target": str(args), "error": str(e)}
        return {}

    def _read_text(self, p: Path) -> str:
        if p.suffix.lower() in TEXT_EXT_DENY:
            raise WorkspaceError(f"Fichier binaire, non lisible comme texte : {self.rel(p)}")
        data = p.read_bytes()[:MAX_READ * 4]
        for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", "replace")

    # ── outils ──
    def call(self, name: str, args: dict) -> tuple[str, dict]:
        """Exécute l'outil ; renvoie (texte pour le modèle, détails pour l'interface)."""
        fn = getattr(self, "t_" + name, None)
        if not fn:
            raise WorkspaceError(f"Outil inconnu : {name}")
        err = self.guard_error(name, args or {})
        if err:
            raise WorkspaceError(err)
        return fn(**{k: v for k, v in (args or {}).items() if v is not None})

    def t_list_files(self, path: str = ".", pattern: str = "", recursive: bool = False) -> tuple[str, dict]:
        base = self.resolve(path, must_exist=True)
        if not base.is_dir():
            raise WorkspaceError(f"Ce n'est pas un dossier : {path}")
        lines, n = [], 0
        for p in self._walk(base, recursive):
            if pattern and not fnmatch.fnmatch(p.name, pattern):
                continue
            if not recursive and p.is_dir() and p.name in SKIP_DIRS:
                continue
            n += 1
            if n > 500:
                lines.append("… (liste tronquée à 500 entrées)"); break
            lines.append(f"{self.rel(p)}/" if p.is_dir() else f"{self.rel(p)}  ({_size(p.stat().st_size)})")
        if recursive and not pattern:   # un dossier vide ne contient aucun fichier à lister : sans cette ligne, le modèle croit qu'il n'existe pas
            lines += [f"{self.rel(p)}/  (vide)" for p in sorted(base.iterdir()) if p.is_dir() and p.name not in SKIP_DIRS and not any(p.iterdir())][:50]
        if base == self.root and not pattern:
            lines += [f"@{x}/  (autre dossier ouvert)" for x in self.autres]
        return ("\n".join(lines) or "(dossier vide)"), {"summary": f"{min(n, 500)} élément{'s' if n > 1 else ''}"}

    def t_read_file(self, path: str, start_line: int | None = None, end_line: int | None = None) -> tuple[str, dict]:
        p = self.resolve(path, must_exist=True)
        if p.is_dir():
            raise WorkspaceError(f"C'est un dossier : {path} (utilise list_files)")
        text = self._read_text(p)
        lines = text.splitlines()
        a = max(1, int(start_line or 1)); b = min(len(lines), int(end_line or len(lines)))
        body = "\n".join(f"{i:>5}│{lines[i - 1]}" for i in range(a, b + 1))
        if len(body) > MAX_READ:
            body = body[:MAX_READ] + f"\n… (tronqué : lis la suite avec start_line)"
        return (body or "(fichier vide)"), {"summary": f"{self.rel(p)} · {len(lines)} lignes", "path": self.rel(p)}

    def t_search_files(self, query: str, glob: str = "", regex: bool = False) -> tuple[str, dict]:
        try:
            rx = re.compile(query if regex else re.escape(query), re.I)
        except re.error as e:
            raise WorkspaceError(f"Expression régulière invalide : {e}")
        hits = []
        for p in itertools.chain.from_iterable(self._walk(r, True) for r in self.racines):
            if (glob and not fnmatch.fnmatch(p.name, glob)) or p.suffix.lower() in TEXT_EXT_DENY or p.stat().st_size > 2_000_000:
                continue
            try:
                for i, line in enumerate(self._read_text(p).splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{self.rel(p)}:{i}: {line.strip()[:200]}")
                        if len(hits) >= 200:
                            break
            except (OSError, WorkspaceError):
                continue
            if len(hits) >= 200:
                break
        return ("\n".join(hits) or "Aucun résultat."), {"summary": f"{len(hits)} résultat{'s' if len(hits) > 1 else ''}"}

    def t_write_file(self, path: str, content: str) -> tuple[str, dict]:
        p = self.resolve(path)
        old = self._read_text(p) if p.exists() else ""
        backup = self._backup(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="")
        ch = self._record("create" if backup is None else "modify", p, backup, {"diff": _diff(old, content, self.rel(p))})
        verb = "créé" if backup is None else "remplacé"
        return f"Fichier {verb} : {self.rel(p)} ({len(content.splitlines())} lignes).", {"summary": f"{self.rel(p)} {verb}", "change": _public(ch)}

    def poser(self, rel: str, contenu: bytes | None) -> dict:
        """Fichier rassemblé après un travail en équipe (None : supprimé) : sauvegardé et annulable comme une écriture ordinaire."""
        p = self.resolve(rel)
        lire = lambda b: "(fichier binaire)" if b"\0" in b[:8000] else b.decode("utf-8", "replace")  # noqa: E731
        avant = lire(p.read_bytes()) if p.is_file() else ""
        backup = self._backup(p)
        if contenu is None:
            os.remove(p)
            return _public(self._record("delete", p, backup))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(contenu)
        return _public(self._record("create" if backup is None else "modify", p, backup, {"diff": _diff(avant, lire(contenu), self.rel(p))}))

    def t_edit_file(self, path: str, old_text: str, new_text: str) -> tuple[str, dict]:
        p = self.resolve(path, must_exist=True)
        text = self._read_text(p)
        n = text.count(old_text) if old_text else 0
        if n != 1:
            # tolérance : fins de ligne Windows
            sans = lambda t: re.sub(r"^ *\d+│", "", t, flags=re.M)   # numéros de ligne de read_file recopiés par le modèle
            if old_text and sans(old_text) != old_text and text.replace("\r\n", "\n").count(sans(old_text)) == 1:
                old_text, new_text = sans(old_text), sans(new_text)
                if text.count(old_text) == 1:
                    return self.t_edit_file(path, old_text, new_text)
            alt = old_text.replace("\n", "\r\n")
            if old_text and text.count(alt) == 1:
                old_text, new_text = alt, new_text.replace("\n", "\r\n")
            else:
                raise WorkspaceError(f"old_text apparaît {n} fois dans {self.rel(p)} (il faut exactement 1) : relis le fichier et copie un passage unique.")
        new = text.replace(old_text, new_text, 1)
        backup = self._backup(p)
        p.write_text(new, encoding="utf-8", newline="")
        ch = self._record("modify", p, backup, {"diff": _diff(text, new, self.rel(p))})
        return f"Modifié : {self.rel(p)}.", {"summary": f"{self.rel(p)} modifié", "change": _public(ch)}

    def t_move_path(self, source: str, destination: str) -> tuple[str, dict]:
        s, d = self.resolve(source, must_exist=True), self.resolve(destination)
        if d.exists():
            raise WorkspaceError(f"La destination existe déjà : {destination}")
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(s), str(d))
        ch = self._record("move", d, None, {"from": self.rel(s), "fromAbs": str(s)})
        return f"Déplacé : {self.rel(s)} → {self.rel(d)}.", {"summary": f"{self.rel(s)} → {self.rel(d)}", "change": _public(ch)}

    def t_delete_path(self, path: str) -> tuple[str, dict]:
        p = self.resolve(path, must_exist=True)
        if p in self.racines:
            raise WorkspaceError("Impossible de supprimer le dossier de travail lui-même.")
        backup = self._backup(p)  # la sauvegarde EST la corbeille
        (shutil.rmtree if p.is_dir() else os.remove)(p)
        ch = self._record("delete", p, backup)
        return f"Mis à la corbeille de Seydam : {self.rel(p)} (récupérable).", {"summary": f"{self.rel(p)} à la corbeille", "change": _public(ch)}

    def t_run_command(self, command: str, path: str = ".") -> tuple[str, dict]:
        cwd = self.resolve(path, must_exist=True)
        if not cwd.is_dir():
            raise WorkspaceError(f"Ce n'est pas un dossier : {path}")
        if sys.platform == "win32":
            # « python » n'est souvent qu'un raccourci du Microsoft Store (code 9009) : on utilise l'interpréteur qui marche vraiment
            from .profile import python_cmd
            py = python_cmd()
            if py and py not in ("python", "python3"):
                command = re.sub(r"(^|[;&|(]\s*)python3?(?=\s|$)", lambda m: m[1] + py, command)
            cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command + "\nexit $LASTEXITCODE"]
        else:
            cmd = posix_shell(command)
        t0 = time.time()
        try:
            r = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=120, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
            out = (r.stdout + r.stderr).decode("utf-8", "replace"); code = r.returncode
        except subprocess.TimeoutExpired as e:
            out = ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace") + "\n(arrêtée : plus de 120 s)"; code = -1
        out = out[-12000:]
        if code == 9009:
            out += "\n(code 9009 : programme introuvable. Vérifie son nom ; les outils installés sont listés dans le profil de la machine.)"
        return f"Code de retour : {code}\n{out}", {"summary": f"code {code} · {time.time() - t0:.1f} s", "command": command, "stdout": out, "exitCode": code}

    # ── annulation ──
    def undo(self, change_id: str) -> str:
        ch = next((c for c in reversed(self.changes) if c["id"] == change_id), None)
        if not ch:
            raise WorkspaceError("Modification introuvable.")
        return undo_change(self.racines, ch)


def undo_change(dossiers: list[Path], ch: dict) -> str:
    """dossiers : ceux de la conversation. Celui où la modification a été faite compte aussi, même refermé depuis."""
    p = Path(ch["abs"])
    if ch.get("root"):
        dossiers = [*dossiers, validate_root(ch["root"])]
    if not _dedans(p, dossiers):
        raise WorkspaceError("Chemin hors du dossier de travail.")
    if ch["kind"] == "create":
        if p.exists():
            trash = P.home / "agent-backups" / "undone" / uuid.uuid4().hex[:8]
            trash.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(trash / p.name))
        return f"Création annulée : {ch['path']}"
    if ch["kind"] in ("modify", "delete"):
        b = Path(ch["backup"])
        if p.exists():
            (shutil.rmtree if p.is_dir() else os.remove)(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree if b.is_dir() else shutil.copy2)(b, p)
        return f"Version précédente restaurée : {ch['path']}"
    if ch["kind"] == "move":
        src = Path(ch["fromAbs"])
        if not _dedans(src, dossiers):
            raise WorkspaceError("Chemin hors du dossier de travail.")
        shutil.move(str(p), str(src))
        return f"Déplacement annulé : {ch['path']} → {ch['from']}"
    raise WorkspaceError("Type de modification inconnu.")


def find_change(conv_id: str, change_id: str) -> dict | None:
    log = P.home / "agent-backups" / re.sub(r"[^\w-]", "", conv_id) / "changes.jsonl"
    if not log.exists():
        return None
    for line in reversed(log.read_text(encoding="utf-8").splitlines()):
        try:
            ch = json.loads(line)
        except ValueError:
            continue
        if ch.get("id") == change_id:
            return ch
    return None


def needs_approval(name: str, policy: str, args: dict | None = None) -> bool:
    """policy : "ask" (lecture libre, le reste sur accord), "edits" (modifications libres, commandes sur accord), "all" (tout libre).
    Une commande qui installe quelque chose (paquet, dépendance, outil) demande toujours l'accord, quel que soit le niveau."""
    if name in READ_TOOLS:
        return False
    if name in EXEC_TOOLS and args:
        from .modes import installs
        if installs(str(args.get("command") or "")):
            return True
    if name in WRITE_TOOLS:
        return policy not in ("edits", "all")
    return policy != "all"


def pick_folder(initial: str | None = None) -> str | None:
    """Ouvre le sélecteur de dossier natif du système (Seydam tourne sur l'ordinateur de l'utilisateur)."""
    code = ("import tkinter as t, tkinter.filedialog as f, sys\nr=t.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
            "print(f.askdirectory(title='Dossier de travail de Seydam AI', initialdir=sys.argv[1] or None) or '')")
    try:
        r = subprocess.run([sys.executable, "-c", code, initial or ""], capture_output=True, timeout=600)
        out = r.stdout.decode("utf-8", "replace").strip()
        return out or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _diff(old: str, new: str, name: str) -> str:
    d = difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{name}", f"b/{name}", lineterm="", n=2)
    out = "\n".join(d)
    return out[:20000] + ("\n… (diff tronqué)" if len(out) > 20000 else "")


def _size(n: int) -> str:
    return f"{n / 1048576:.1f} Mo" if n >= 1048576 else f"{max(1, round(n / 1024))} ko" if n >= 1024 else f"{n} o"


def _public(ch: dict) -> dict:
    return {k: ch.get(k) for k in ("id", "kind", "path", "from", "diff")}
