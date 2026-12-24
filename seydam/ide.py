"""IDE de Seydam : routes de l'éditeur intégré (façon VS Code) et ouverture du projet dans un IDE installé.

Garde-fous :
  - le dossier est validé par workspace.validate_root et chaque chemin est confiné à ce dossier (Workspace.resolve) ;
  - les écritures passent par Workspace (sauvegarde avant modification, suppression = corbeille de Seydam) ;
  - « Ouvrir dans… » ne lance que des éditeurs détectés (PATH ou emplacements d'installation connus), jamais une commande libre.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from . import workspace
from .util import NO_WINDOW

router = APIRouter()
UI = Path(__file__).parent / "ui"
VENDOR = UI / "vendor"
TREE_SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".seydam", ".mypy_cache", ".pytest_cache", ".idea", ".vs"}
MAX_EDIT = 5_000_000          # au-delà, le fichier est trop gros pour l'éditeur
MAX_MATCHES = 2000


# ── Éditeurs installés ────────────────────────────────────────────────────────
# id, nom affiché, commandes du PATH, famille (façon d'ouvrir un fichier à une ligne)
EDITORS = [
    ("vscode", "Visual Studio Code", ["code"], "vscode"),
    ("vscode-insiders", "VS Code Insiders", ["code-insiders"], "vscode"),
    ("cursor", "Cursor", ["cursor"], "vscode"),
    ("windsurf", "Windsurf", ["windsurf"], "vscode"),
    ("idea", "IntelliJ IDEA", ["idea", "idea64"], "jetbrains"),
    ("pycharm", "PyCharm", ["pycharm", "pycharm64"], "jetbrains"),
    ("webstorm", "WebStorm", ["webstorm", "webstorm64"], "jetbrains"),
    ("rider", "Rider", ["rider", "rider64"], "jetbrains"),
    ("clion", "CLion", ["clion", "clion64"], "jetbrains"),
    ("goland", "GoLand", ["goland", "goland64"], "jetbrains"),
    ("phpstorm", "PhpStorm", ["phpstorm", "phpstorm64"], "jetbrains"),
    ("rustrover", "RustRover", ["rustrover", "rustrover64"], "jetbrains"),
    ("fleet", "Fleet", ["fleet"], "plain"),
    ("sublime", "Sublime Text", ["subl"], "colon"),
    ("zed", "Zed", ["zed"], "colon"),
    ("visualstudio", "Visual Studio", ["devenv"], "plain"),
    ("nvim", "Neovim", ["nvim"], "terminal"),
]
JB_DIR = {"idea": "IntelliJ IDEA", "pycharm": "PyCharm", "webstorm": "WebStorm", "rider": "JetBrains Rider", "clion": "CLion",
          "goland": "GoLand", "phpstorm": "PhpStorm", "rustrover": "RustRover"}
_CACHE: dict = {"t": 0.0, "list": None}
_LOCK = threading.Lock()


def _known_paths(eid: str) -> list[Path]:
    """Emplacements d'installation standard (aucun parcours du disque : chemins fixes et un seul dossier JetBrains)."""
    out: list[Path] = []
    if sys.platform == "win32":
        la, pf, pf86 = os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        fixed = {
            "vscode": [rf"{la}\Programs\Microsoft VS Code\bin\code.cmd", rf"{pf}\Microsoft VS Code\bin\code.cmd"],
            "vscode-insiders": [rf"{la}\Programs\Microsoft VS Code Insiders\bin\code-insiders.cmd", rf"{pf}\Microsoft VS Code Insiders\bin\code-insiders.cmd"],
            "cursor": [rf"{la}\Programs\cursor\resources\app\bin\cursor.cmd", rf"{la}\Programs\Cursor\resources\app\bin\cursor.cmd"],
            "windsurf": [rf"{la}\Programs\Windsurf\bin\windsurf.cmd"],
            "sublime": [rf"{pf}\Sublime Text\subl.exe", rf"{pf}\Sublime Text 3\subl.exe"],
            "zed": [rf"{la}\Programs\Zed\bin\zed.exe", rf"{la}\Programs\Zed\Zed.exe"],
            "fleet": [rf"{la}\Programs\Fleet\Fleet.exe"],
            "nvim": [rf"{pf}\Neovim\bin\nvim.exe"],
        }
        out += [Path(p) for p in fixed.get(eid, []) if p and not p.startswith("\\")]
        if eid in JB_DIR:
            out.append(Path(la) / "JetBrains" / "Toolbox" / "scripts" / f"{eid}.cmd")       # scripts générés par JetBrains Toolbox
            jb = Path(pf) / "JetBrains"
            if jb.is_dir():  # un seul dossier connu, listé sur un niveau
                for d in sorted(jb.iterdir(), reverse=True):
                    if d.name.startswith(JB_DIR[eid]):
                        out.append(d / "bin" / f"{eid}64.exe")
        if eid == "visualstudio":
            vswhere = Path(pf86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
            if vswhere.is_file():
                try:
                    r = subprocess.run([str(vswhere), "-latest", "-property", "productPath"], capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
                    if r.stdout.strip():
                        out.append(Path(r.stdout.strip().splitlines()[0]))
                except (OSError, subprocess.SubprocessError):
                    pass
    elif sys.platform == "darwin":
        apps = {"vscode": "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code",
                "cursor": "/Applications/Cursor.app/Contents/Resources/app/bin/cursor",
                "windsurf": "/Applications/Windsurf.app/Contents/Resources/app/bin/windsurf",
                "sublime": "/Applications/Sublime Text.app/Contents/SharedSupport/bin/subl",
                "zed": "/Applications/Zed.app/Contents/MacOS/cli"}
        if eid in apps:
            out.append(Path(apps[eid]))
        if eid in JB_DIR:
            out.append(Path.home() / "Library" / "Application Support" / "JetBrains" / "Toolbox" / "scripts" / eid)
    else:
        if eid in JB_DIR:
            out.append(Path.home() / ".local" / "share" / "JetBrains" / "Toolbox" / "scripts" / eid)
        if eid == "vscode":
            out.append(Path("/snap/bin/code"))
    return out


def editors(refresh: bool = False) -> list[dict]:
    """Éditeurs disponibles : [{id, name, family, exe}] (exe reste côté serveur, jamais envoyé tel quel à exécuter)."""
    with _LOCK:
        if _CACHE["list"] is not None and not refresh and time.time() - _CACHE["t"] < 300:
            return _CACHE["list"]
        found = []
        for eid, name, cmds, fam in EDITORS:
            exe = next((w for c in cmds if (w := shutil.which(c))), None)
            if not exe:
                exe = next((str(p) for p in _known_paths(eid) if p.is_file()), None)
            if exe:
                found.append({"id": eid, "name": name, "family": fam, "exe": exe})
        _CACHE.update(t=time.time(), list=found)
        return found


def public_editors(refresh: bool = False) -> list[dict]:
    return [{"id": e["id"], "name": e["name"], "line": e["family"] in ("vscode", "jetbrains", "colon", "terminal")} for e in editors(refresh)]


BATCH_UNSAFE = re.compile(r'[&|<>^%!"\r\n]')


def open_argv(ed: dict, root: Path, file: Path | None, line: int | None) -> list[str]:
    """Ligne de commande pour ouvrir le dossier (et éventuellement un fichier à une ligne) dans l'éditeur."""
    exe, fam, r = ed["exe"], ed["family"], str(root)
    f = str(file) if file else None
    ln = max(1, int(line or 1))
    if fam == "vscode":
        return [exe, r] + (["-g", f"{f}:{ln}"] if f else [])
    if fam == "jetbrains":
        return [exe, r] + (["--line", str(ln), f] if f else [])
    if fam == "colon":
        return [exe, r] + ([f"{f}:{ln}"] if f else [])
    if fam == "terminal":
        return [exe] + ([f"+{ln}", f] if f else [r])
    return [exe, f or r]


def launch(editor_id: str, root: Path, file: Path | None = None, line: int | None = None) -> str:
    ed = next((e for e in editors() if e["id"] == editor_id), None)
    if not ed:
        raise workspace.WorkspaceError("Éditeur non détecté sur cette machine.")
    argv = open_argv(ed, root, file, line)
    if sys.platform == "win32" and ed["exe"].lower().endswith((".cmd", ".bat")) and any(BATCH_UNSAFE.search(a) for a in argv[1:]):
        # un script .cmd passe par cmd.exe : on refuse les caractères qui pourraient y être interprétés
        raise workspace.WorkspaceError("Ce chemin contient des caractères spéciaux (& | < > ^ % ! \") : ouvre le dossier sans le fichier.")
    flags = NO_WINDOW
    if ed["family"] == "terminal":
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(argv, cwd=str(root), creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, start_new_session=sys.platform != "win32")
    return ed["name"]


# ── Fichiers ──────────────────────────────────────────────────────────────────
def _ws(path: str, ecrire: bool = True) -> workspace.Workspace:
    """Dossier de l'éditeur. Un projet enregistré au nom de quelqu'un suit ses partages, en lecture comme en écriture."""
    from . import auth, auth_web
    try:
        ws = workspace.Workspace(path, "ide")
    except workspace.WorkspaceError as e:
        raise HTTPException(400, str(e)) from e
    if auth.project_entry(str(ws.root)):
        droit = auth.project_access(str(ws.root), auth_web.current())
        if not droit:
            raise HTTPException(403, "Ce projet n'est pas partagé avec toi.")
        if ecrire and droit == "read":
            raise HTTPException(403, "Lecture seule : ce projet est partagé avec toi en lecture, ou ton compte n'a pas accès à la machine hôte.")
    return ws


def _guard_internal(ws: workspace.Workspace, p: Path) -> None:
    parts = Path(ws.rel(p)).parts
    if ".git" in parts or ".seydam" in parts:
        raise workspace.WorkspaceError("Dossier géré par Git ou par Seydam : modification refusée depuis l'éditeur.")


def tree(root: Path, limit: int = 5000) -> list[dict]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted((d for d in dirnames if d not in TREE_SKIP), key=str.lower)
        rel = Path(dirpath).relative_to(root).as_posix()
        for d in dirnames:
            out.append({"path": f"{rel}/{d}" if rel != "." else d, "dir": True})
        for f in sorted(filenames, key=str.lower):
            try:
                size = os.stat(os.path.join(dirpath, f)).st_size
            except OSError:
                size = 0
            out.append({"path": f"{rel}/{f}" if rel != "." else f, "dir": False, "size": size})
            if len(out) >= limit:
                return out
    return out


def read(ws: workspace.Workspace, rel: str) -> dict:
    p = ws.resolve(rel, must_exist=True)
    if p.is_dir():
        raise workspace.WorkspaceError("C'est un dossier.")
    size = p.stat().st_size
    if size > MAX_EDIT:
        raise workspace.WorkspaceError(f"Fichier trop gros pour l'éditeur ({size // 1_000_000} Mo).")
    data = p.read_bytes()
    if b"\0" in data[:8000] or p.suffix.lower() in workspace.TEXT_EXT_DENY:
        return {"file": ws.rel(p), "binary": True, "size": size}
    enc = "UTF-8"
    for e in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(e)
            enc = {"utf-8": "UTF-8", "utf-8-sig": "UTF-8 BOM", "cp1252": "Windows 1252", "latin-1": "ISO 8859-1"}[e]
            break
        except UnicodeDecodeError:
            continue
    eol = "CRLF" if "\r\n" in text else "LF"
    return {"file": ws.rel(p), "content": text, "encoding": enc, "eol": eol, "size": size, "mtime": p.stat().st_mtime}


def write(ws: workspace.Workspace, rel: str, content: str) -> dict:
    p = ws.resolve(rel)
    _guard_internal(ws, p)
    _, ev = ws.t_write_file(ws.rel(p), content)
    return {"file": ws.rel(p), "saved": True, "mtime": p.stat().st_mtime, "change": ev.get("change")}


def create(ws: workspace.Workspace, rel: str, is_dir: bool) -> dict:
    p = ws.resolve(rel)
    _guard_internal(ws, p)
    if p.exists():
        raise workspace.WorkspaceError(f"Existe déjà : {ws.rel(p)}")
    if is_dir:
        p.mkdir(parents=True)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("", encoding="utf-8")
    return {"file": ws.rel(p), "dir": is_dir}


def rename(ws: workspace.Workspace, src: str, dst: str) -> dict:
    s, d = ws.resolve(src, must_exist=True), ws.resolve(dst)
    _guard_internal(ws, s); _guard_internal(ws, d)
    if s == ws.root:
        raise workspace.WorkspaceError("Impossible de renommer le dossier de travail lui-même.")
    ws.t_move_path(ws.rel(s), ws.rel(d))
    return {"from": ws.rel(s), "to": ws.rel(d)}


def delete(ws: workspace.Workspace, rel: str) -> dict:
    p = ws.resolve(rel, must_exist=True)
    _guard_internal(ws, p)
    _, ev = ws.t_delete_path(ws.rel(p))
    return {"file": ws.rel(p), "trashed": True, "change": ev.get("change")}


# ── Recherche et remplacement dans les fichiers ───────────────────────────────
def _pattern(query: str, regex: bool, case: bool, word: bool) -> re.Pattern:
    if not query:
        raise workspace.WorkspaceError("Recherche vide.")
    src = query if regex else re.escape(query)
    if word:
        src = rf"\b(?:{src})\b"
    try:
        return re.compile(src, 0 if case else re.IGNORECASE)
    except re.error as e:
        raise workspace.WorkspaceError(f"Expression régulière invalide : {e}") from e


def _globs(s: str) -> list[str]:
    return [g.strip() for g in (s or "").split(",") if g.strip()]


def _match_glob(rel: str, globs: list[str]) -> bool:
    from fnmatch import fnmatch
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch(rel, g) or fnmatch(name, g) or fnmatch(rel, f"{g.rstrip('/')}/*") or rel.startswith(g.rstrip("/*") + "/") for g in globs)


def _candidates(ws: workspace.Workspace, include: str, exclude: str):
    inc, exc = _globs(include), _globs(exclude)
    for f in tree(ws.root, limit=20000):
        if f["dir"] or f["size"] > 2_000_000:
            continue
        rel = f["path"]
        if Path(rel).suffix.lower() in workspace.TEXT_EXT_DENY:
            continue
        if inc and not _match_glob(rel, inc):
            continue
        if exc and _match_glob(rel, exc):
            continue
        yield rel


def search(ws: workspace.Workspace, query: str, regex=False, case=False, word=False, include="", exclude="") -> dict:
    rx = _pattern(query, regex, case, word)
    files, total, truncated = [], 0, False
    for rel in _candidates(ws, include, exclude):
        p = ws.root / rel
        try:
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8000]:
            continue
        text = data.decode("utf-8", "replace")
        hits = []
        for i, line in enumerate(text.splitlines(), 1):
            for m in rx.finditer(line):
                hits.append({"line": i, "col": m.start() + 1, "len": max(1, m.end() - m.start()), "text": line[:400]})
                total += 1
                if total >= MAX_MATCHES:
                    truncated = True
                    break
            if truncated:
                break
        if hits:
            files.append({"file": rel, "matches": hits})
        if truncated:
            break
    return {"files": files, "total": total, "truncated": truncated}


def replace(ws: workspace.Workspace, query: str, repl: str, regex=False, case=False, word=False, include="", exclude="",
            only: list[str] | None = None) -> dict:
    rx = _pattern(query, regex, case, word)
    changed, count = [], 0
    targets = only if only else list(_candidates(ws, include, exclude))
    for rel in targets:
        p = ws.resolve(rel, must_exist=True)
        _guard_internal(ws, p)
        if p.is_dir() or p.stat().st_size > 2_000_000:
            continue
        data = p.read_bytes()
        if b"\0" in data[:8000]:
            continue
        text = data.decode("utf-8", "replace")
        try:
            new, n = rx.subn(repl if regex else repl.replace("\\", "\\\\"), text)
        except (re.error, IndexError) as e:
            raise workspace.WorkspaceError(f"Remplacement invalide : {e}") from e
        if n:
            ws.t_write_file(ws.rel(p), new)  # sauvegarde avant modification, annulable
            changed.append(ws.rel(p)); count += n
    return {"files": changed, "count": count}


# ── Git ───────────────────────────────────────────────────────────────────────
def _git(root: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=root, capture_output=True, timeout=timeout,
                          creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)


STATUS = {"M": "modifié", "A": "ajouté", "D": "supprimé", "R": "renommé", "C": "copié", "U": "conflit", "?": "nouveau", "T": "type changé"}


def git_status(root: Path) -> dict:
    if not shutil.which("git"):
        return {"available": False, "repo": False, "reason": "Git n'est pas installé."}
    r = _git(root, "rev-parse", "--is-inside-work-tree")
    if r.returncode != 0:
        return {"available": True, "repo": False}
    prefix = _git(root, "rev-parse", "--show-prefix").stdout.decode("utf-8", "replace").strip()  # dossier de travail dans un dépôt plus grand
    s = _git(root, "status", "--porcelain=v1", "-z", "-b", "--untracked-files=all", "--", ".")
    raw = s.stdout.decode("utf-8", "replace").split("\0")
    branch, files, i = "", [], 0
    while i < len(raw):
        e = raw[i]
        i += 1
        if not e:
            continue
        if e.startswith("## "):
            branch = e[3:].split("...")[0].replace("No commits yet on ", "")
            continue
        x, y, path = e[0], e[1], e[3:]
        orig = None
        if x in "RC":
            orig = raw[i] if i < len(raw) else None
            i += 1
        if prefix:
            if not path.startswith(prefix):
                continue
            path = path[len(prefix):]
            orig = orig[len(prefix):] if orig and orig.startswith(prefix) else orig
        code = "?" if x == "?" else (y if y.strip() else x)
        files.append({"path": path, "from": orig, "code": code, "label": STATUS.get(code, code), "staged": x not in " ?", "unstaged": y not in " "})
    return {"available": True, "repo": True, "branch": branch or "HEAD", "files": files}


def git_diff(ws: workspace.Workspace, rel: str) -> dict:
    p = ws.resolve(rel)
    r = ws.rel(p)
    head = _git(ws.root, "show", f"HEAD:./{r}")
    original = head.stdout.decode("utf-8", "replace") if head.returncode == 0 else ""
    modified = ""
    if p.is_file():
        info = read(ws, r)
        if info.get("binary"):
            raise workspace.WorkspaceError("Fichier binaire : pas de comparaison possible.")
        modified = info["content"]
    return {"file": r, "original": original, "modified": modified}


def git_init(root: Path) -> dict:
    if not shutil.which("git"):
        raise workspace.WorkspaceError("Git n'est pas installé.")
    r = _git(root, "init", "-q")
    if r.returncode != 0:
        raise workspace.WorkspaceError(r.stderr.decode("utf-8", "replace")[-300:])
    return git_status(root)


def git_commit(ws: workspace.Workspace, message: str, files: list[str] | None = None) -> dict:
    message = (message or "").strip()
    if not message:
        raise workspace.WorkspaceError("Écris un message de commit.")
    root = ws.root
    if not _git(root, "config", "user.email").stdout.strip():
        raise workspace.WorkspaceError("Git ne connaît pas encore ton identité : dans le terminal, lance "
                                       "git config --global user.name \"Ton nom\" puis git config --global user.email \"toi@exemple.com\".")
    if files:
        rels = [ws.rel(ws.resolve(f)) for f in files]
        r = _git(root, "add", "-A", "--", *rels)
    else:
        r = _git(root, "add", "-A")
    if r.returncode != 0:
        raise workspace.WorkspaceError(r.stderr.decode("utf-8", "replace")[-300:])
    c = _git(root, "commit", "-q", "-m", message[:2000])
    if c.returncode != 0:
        out = (c.stdout + c.stderr).decode("utf-8", "replace").strip()
        raise workspace.WorkspaceError("Commit impossible : " + (out[-300:] or "rien à valider."))
    return {"commit": _git(root, "rev-parse", "--short", "HEAD").stdout.decode().strip(), **git_status(root)}


# ── Routes ────────────────────────────────────────────────────────────────────
async def _body(req: Request) -> dict:
    try:
        b = await req.json()
    except ValueError as e:
        raise HTTPException(400, "JSON invalide") from e
    return b if isinstance(b, dict) else {}


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except (workspace.WorkspaceError, OSError, subprocess.SubprocessError) as e:
        raise HTTPException(400, str(e)) from e


async def _call(fn, *a, **kw):
    import asyncio
    return await asyncio.to_thread(_run, fn, *a, **kw)


@router.get("/ui/vendor/{rel:path}")
def vendor_file(rel: str):
    """Bibliothèques embarquées (Monaco, pdf.js) : fichiers statiques confinés à ui/vendor, mis en cache."""
    f = (VENDOR / rel).resolve()
    if VENDOR.resolve() not in f.parents or not f.is_file():
        raise HTTPException(404)
    # .mjs : sur certains Windows le type vient du registre, et un module mal typé est refusé par le navigateur
    return FileResponse(f, media_type="text/javascript" if f.suffix in (".js", ".mjs") else None, headers={"Cache-Control": "public, max-age=604800"})


@router.get("/api/ide/editors")
async def ide_editors(refresh: int = 0):
    import asyncio
    return {"editors": await asyncio.to_thread(public_editors, bool(refresh))}


@router.post("/api/ide/open")
async def ide_open(req: Request):
    from . import auth_web
    auth_web.require_local("L'éditeur s'ouvrirait sur l'ordinateur de Seydam, pas sur cet appareil.")
    b = await _body(req)
    ws = _ws(b.get("path") or "")
    f = None
    if b.get("file"):
        f = _run(ws.resolve, b["file"], must_exist=True)
    name = await _call(launch, str(b.get("editor") or ""), ws.root, f, b.get("line"))
    return {"ok": True, "editor": name}


@router.post("/api/ide/tree")
async def ide_tree(req: Request):
    ws = _ws((await _body(req)).get("path") or "", False)
    return {"root": str(ws.root), "name": ws.root.name, "files": await _call(tree, ws.root)}


@router.post("/api/ide/read")
async def ide_read(req: Request):
    b = await _body(req)
    return await _call(read, _ws(b.get("path") or "", False), b.get("file") or "")


@router.post("/api/ide/write")
async def ide_write(req: Request):
    b = await _body(req)
    if not isinstance(b.get("content"), str):
        raise HTTPException(400, "Contenu manquant.")
    return await _call(write, _ws(b.get("path") or ""), b.get("file") or "", b["content"])


@router.post("/api/ide/create")
async def ide_create(req: Request):
    b = await _body(req)
    return await _call(create, _ws(b.get("path") or ""), b.get("file") or "", bool(b.get("dir")))


@router.post("/api/ide/rename")
async def ide_rename(req: Request):
    b = await _body(req)
    return await _call(rename, _ws(b.get("path") or ""), b.get("from") or "", b.get("to") or "")


@router.post("/api/ide/delete")
async def ide_delete(req: Request):
    b = await _body(req)
    return await _call(delete, _ws(b.get("path") or ""), b.get("file") or "")


@router.post("/api/ide/search")
async def ide_search(req: Request):
    b = await _body(req)
    return await _call(search, _ws(b.get("path") or "", False), b.get("query") or "", bool(b.get("regex")), bool(b.get("case")), bool(b.get("word")),
                       b.get("include") or "", b.get("exclude") or "")


@router.post("/api/ide/replace")
async def ide_replace(req: Request):
    b = await _body(req)
    return await _call(replace, _ws(b.get("path") or ""), b.get("query") or "", b.get("replace") or "", bool(b.get("regex")), bool(b.get("case")),
                       bool(b.get("word")), b.get("include") or "", b.get("exclude") or "", b.get("files") or None)


@router.post("/api/ide/git")
async def ide_git(req: Request):
    ws = _ws((await _body(req)).get("path") or "", False)
    return await _call(git_status, ws.root)


@router.post("/api/ide/git/diff")
async def ide_git_diff(req: Request):
    b = await _body(req)
    return await _call(git_diff, _ws(b.get("path") or "", False), b.get("file") or "")


@router.post("/api/ide/git/init")
async def ide_git_init(req: Request):
    ws = _ws((await _body(req)).get("path") or "")
    return await _call(git_init, ws.root)


@router.post("/api/ide/git/commit")
async def ide_git_commit(req: Request):
    b = await _body(req)
    return await _call(git_commit, _ws(b.get("path") or ""), b.get("message") or "", b.get("files") or None)
