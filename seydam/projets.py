"""Espace Projets : la liste des projets de chaque personne (visible aussi depuis son téléphone), leur avancement, un contrôle
d'entretien à la demande et leur documentation.

La liste est rangée par compte dans projets.json ; elle ne contient que des chemins et des réglages d'affichage. Le contenu
vient toujours du dossier du projet, et l'accès est vérifié à chaque lecture (auth.project_access). Rien n'est modifié ici :
le contrôle d'entretien constate, la personne demande ensuite à Seydam de corriger dans la conversation du projet.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from . import auth, fichiers, studio
from .config import P

_LOCK = threading.RLock()
IGNORES = {"node_modules", "__pycache__", "venv", ".venv", "dist", "build", "target", "vendor", "site-packages"}
CODE = {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".go", ".rs", ".java", ".cs", ".php", ".rb", ".c", ".cpp", ".h", ".swift", ".kt", ".gd", ".lua", ".sql", ".sh"}
MAX_FICHIERS, MAX_DOCS, MAX_PAQUETS = 4000, 200, 400


def _lire() -> dict:
    try:
        d = fichiers.lire_json(P.home / "projets.json")
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _uid(owner: str | None) -> str:
    return owner or auth.legacy_owner()


def _cle(path) -> str:
    return os.path.normcase(str(path))


def noter(owner: str | None, root: Path, **v) -> None:
    """Range le projet dans la liste de la personne (à la création et à chaque ouverture)."""
    with _LOCK:
        d = _lire()
        e = d.setdefault(_uid(owner), {}).setdefault(_cle(root), {"path": str(root)})
        e.update({k: x for k, x in v.items() if k in ("ouvert", "epingle", "archive")})
        e.pop("oublie", None)
        fichiers.ecrire(P.home / "projets.json", json.dumps(d, ensure_ascii=False, indent=1))


def oublier(owner: str | None, path: str) -> None:
    """Retire le projet de la liste. Le dossier n'est pas touché."""
    with _LOCK:
        d = _lire()
        l = d.setdefault(_uid(owner), {})
        if _cle(path) in auth.load()["projects"] or _cle(Path(path).parent) == _cle(studio.dossier_projets()):   # resté sur le disque : retenu comme retiré, sinon le dossier de Seydam le ferait revenir aussitôt
            l[_cle(path)] = {"path": path, "oublie": True}
        elif l.pop(_cle(path), None) is None:
            return
        fichiers.ecrire(P.home / "projets.json", json.dumps(d, ensure_ascii=False, indent=1))


def _connus(owner: str | None, u: dict) -> dict[str, dict]:
    """Projets de la personne : ouverts par elle, partagés avec elle, ou rangés dans le dossier de Seydam et à son nom."""
    out = {k: dict(e) for k, e in _lire().get(_uid(owner), {}).items() if isinstance(e, dict) and e.get("path")}
    enregistres = auth.load()["projects"]
    for k, e in enregistres.items():
        if u.get("id") in (e.get("shares") or {}) or (owner and e.get("owner") == owner):
            out.setdefault(k, {"path": e["path"]})
    try:
        for d in studio.dossier_projets().iterdir():
            k = _cle(d)
            if k not in out and (u.get("implicit") or enregistres.get(k, {}).get("owner") == owner) and studio.meta_path(d).is_file():
                out[k] = {"path": str(d)}
    except OSError:
        pass
    return {k: e for k, e in out.items() if not e.get("oublie")}


def git(root: Path) -> dict | None:
    if not (root / ".git").exists() or not studio.git_available():
        return None
    try:
        r = studio._git(root, "status", "--porcelain=v1", "--branch", timeout=10)
        log = studio._git(root, "log", "-1", "--format=%ct%x1f%s", timeout=10).stdout.decode("utf-8", "replace").strip()
        distant = bool(studio._git(root, "remote", timeout=10).stdout.strip())
    except Exception:  # noqa: BLE001 - Git trop lent ou dépôt abîmé : on montre le projet sans ce détail
        return None
    if r.returncode:
        return None
    lignes = r.stdout.decode("utf-8", "replace").splitlines()
    tete = lignes[0][3:] if lignes and lignes[0].startswith("## ") else ""
    av, re_ = re.search(r"ahead (\d+)", tete), re.search(r"behind (\d+)", tete)
    ts, _, msg = log.partition("\x1f")
    return {"branche": re.sub(r"^(No commits yet on |Initial commit on )", "", tete.split("...")[0].split(" [")[0])[:100], "modifies": len([x for x in lignes[1:] if x.strip()]),
            "avance": int(av[1]) if av else 0, "retard": int(re_[1]) if re_ else 0, "date": int(ts) if ts.isdigit() else None, "message": msg[:160], "distant": distant}


def fiche(e: dict, u: dict) -> dict | None:
    """Une ligne de la liste ; None si la personne n'a plus accès."""
    root = Path(e["path"])
    lvl = auth.project_access(str(root), u)
    if not lvl:
        return None
    base = {"path": str(root), "epingle": bool(e.get("epingle")), "archive": bool(e.get("archive")), "ouvert": e.get("ouvert") or 0, "droit": lvl}
    meta = studio.load(root) if root.is_dir() else None
    if not meta:
        return {**base, "nom": root.name, "absent": True}
    taches = [t for t in studio.parse_tasks(root) if t["priority"] != "plus tard"]
    return {**base, "nom": meta["name"], "type": meta["type"], "mode": meta.get("mode") or "projet", "etape": meta["step"], "faites": len(meta.get("done") or []), "etapes": len(studio.STEPS),
            "taches": [sum(t["done"] for t in taches), len(taches)], "suivante": next((t["title"] for t in taches if not t["done"]), None), "modifie": meta.get("updated") or meta.get("created") or 0,
            "enMarche": bool(studio.RUNS.get(meta["id"], {}).get("running")), "git": git(root)}


def liste(owner: str | None, u: dict) -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as ex:       # un appel à Git par projet : quelques-uns à la fois
        out = [x for x in ex.map(lambda e: fiche(e, u), list(_connus(owner, u).values())[:200]) if x]
    return sorted(out, key=lambda x: (x["archive"], not x["epingle"], -max(x["ouvert"], x.get("modifie") or 0)))


# ── Documentation ─────────────────────────────────────────────────────────────
def _parcours(root: Path):
    """Fichiers du projet, sans suivre les liens ni entrer dans les dossiers générés."""
    n = 0
    for d, dossiers, noms in os.walk(root, followlinks=False):
        dossiers[:] = sorted(x for x in dossiers if x not in IGNORES and not x.startswith("."))
        for x in sorted(noms):
            n += 1
            if n > MAX_FICHIERS:
                return
            p = Path(d) / x
            if not p.is_symlink():
                yield p


def docs(root: Path) -> list[dict]:
    """Documents Markdown du projet, avec leur titre. README d'abord, puis docs/, puis le reste."""
    out = []
    for p in _parcours(root):
        if p.suffix.lower() not in (".md", ".markdown"):
            continue
        rel = p.relative_to(root).as_posix()
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                tete = f.read(3000)
            st = p.stat()
        except OSError:
            continue
        m = re.search(r"^#\s+(.+?)\s*#*$", re.sub(r"```.*?(```|$)", "", tete, flags=re.S), re.M)
        out.append({"fichier": rel, "titre": re.sub(r"[*_`]", "", m[1])[:120] if m else p.stem, "date": st.st_mtime, "taille": st.st_size})
        if len(out) >= MAX_DOCS:
            break
    return sorted(out, key=lambda x: (x["fichier"].lower() != "readme.md", "/" in x["fichier"] and not x["fichier"].lower().startswith("doc"), x["fichier"].lower()))


# ── Entretien ─────────────────────────────────────────────────────────────────
def paquets(root: Path) -> dict[str, list[tuple[str, str]]]:
    """Dépendances à version exacte : requirements*.txt (PyPI) et package-lock.json (npm)."""
    py, npm = set(), set()
    for p in sorted(root.glob("requirements*.txt"))[:5]:
        for l in p.read_text(encoding="utf-8", errors="replace").splitlines()[:2000]:
            m = re.match(r"^\s*([A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?\s*==\s*([\w.!+-]+)", l)
            if m:
                py.add((m[1], m[2]))
    lock = root / "package-lock.json"
    if lock.is_file() and lock.stat().st_size < 20_000_000:
        try:
            for k, x in (json.loads(lock.read_text(encoding="utf-8")).get("packages") or {}).items():
                if "node_modules/" in k and isinstance(x, dict) and x.get("version") and not x.get("link"):
                    npm.add((x.get("name") or k.rsplit("node_modules/", 1)[1], str(x["version"])))
        except (ValueError, AttributeError):
            pass
    return {k: sorted(v)[:MAX_PAQUETS] for k, v in (("PyPI", py), ("npm", npm)) if v}


def entretien(root: Path, client=None) -> dict:
    """Ce qui mérite un coup d'œil. client : accès à la base des failles (noms et versions de paquets, rien d'autre)."""
    from . import progres
    points, code, notes, tests = [], 0.0, 0, False
    for p in _parcours(root):
        if p.suffix.lower() not in CODE:
            continue
        rel = p.relative_to(root).as_posix().lower()
        tests = tests or bool(re.search(r"(^|/)(tests?|__tests__|specs?)/|(^|/)test_|[._]test\.|[._]spec\.", rel))
        try:
            st = p.stat()
            code = max(code, st.st_mtime)
            if st.st_size < 400_000:
                notes += len(re.findall(r"\b(?:TODO|FIXME)\b", p.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    D = docs(root)
    lisez = next((d for d in D if d["fichier"].lower() == "readme.md"), None)
    if code and (not lisez or lisez["taille"] < 80):
        points.append({"id": "readme", "niveau": "moyen"})
    elif code and code - max(d["date"] for d in D) > 30 * 86400:
        points.append({"id": "docs_agees", "niveau": "faible", "n": int((code - max(d["date"] for d in D)) / 86400)})
    if code and not tests:
        points.append({"id": "tests", "niveau": "faible"})
    if notes:
        points.append({"id": "notes", "niveau": "faible", "n": notes})
    g = git(root)
    if g and g["modifies"]:
        points.append({"id": "modifies", "niveau": "faible", "n": g["modifies"]})
    if g and g["retard"]:
        points.append({"id": "retard", "niveau": "moyen", "n": g["retard"]})
    if code and not g and studio.git_available():
        points.append({"id": "sans_git", "niveau": "moyen"})
    deps, failles, injoignable, bilan = paquets(root), [], False, {}
    if client and deps:
        try:
            for eco, l in deps.items():
                failles += progres.failles(client, l, eco, bilan)
        except Exception:  # noqa: BLE001 - pas de réseau : le reste du contrôle est valable
            injoignable = True
    if failles:
        points.insert(0, {"id": "failles", "niveau": "haut", "n": len({(f["paquet"], f["version"]) for f in failles})})   # des dépendances, pas des failles
    return {"points": points, "failles": failles, "omises": bilan.get("omises", 0), "paquets": sum(map(len, deps.values())), "injoignable": injoignable, "date": time.time()}
