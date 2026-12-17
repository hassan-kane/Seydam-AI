"""Modèles rangés dans WSL (\\\\wsl.localhost\\<distribution>\\…) alors que le moteur est natif.

Avec le moteur WSL, certains modèles ont pu être enregistrés directement sur le disque Linux. Le moteur Windows natif sait
les lire par ce chemin réseau (si WSL est démarré), mais plus lentement et en dépendant de WSL. Seydam PROPOSE donc :
- « copy » : copier vers le disque Windows (dossier des modèles de Seydam) ; l'original reste dans WSL ;
- « move » : copier, vérifier (taille identique), puis retirer l'original — uniquement sur demande explicite ;
- « keep » : les laisser où ils sont (le choix est retenu, la question n'est plus posée).
Rien n'est jamais supprimé automatiquement. Les copies faites par l'ancien moteur WSL dans ~/seydam-models (doublons de
fichiers Windows) sont seulement signalées ; leur suppression reste une action de l'utilisateur.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from .config import P

WSL_UNC = re.compile(r"^[\\/]{2}wsl(?:\.localhost|\$)[\\/]", re.I)


def on_wsl(path: str | None) -> bool:
    return bool(path and WSL_UNC.match(str(path)))


def _files(entry: dict) -> list[str]:
    from .gguf import split_parts
    out: list[str] = []
    if entry.get("path"):
        try:
            out += [str(p) for p in split_parts(entry["path"])]
        except OSError:
            out.append(entry["path"])
    if entry.get("mmproj"):
        out.append(entry["mmproj"])
    return out


def _size(p: str) -> int | None:
    try:
        return os.path.getsize(p)
    except OSError:
        return None


def candidates(state: dict) -> list[dict]:
    """Modèles installés dont au moins un fichier est sur le disque Linux de WSL."""
    out = []
    for m in state.get("models") or []:
        files = [f for f in _files(m) if on_wsl(f)]
        if files:
            sizes = [_size(f) for f in files]
            out.append({"id": m["id"], "name": m.get("name") or m["id"], "files": files,
                        "bytes": sum(s or 0 for s in sizes), "reachable": all(s is not None for s in sizes)})
    return out


def status(state: dict) -> dict:
    """À proposer ? Seulement avec un moteur natif, des modèles dans WSL, et aucune décision « garder » pour eux."""
    eng = state.get("engine") or {}
    kept = set((state.get("migration") or {}).get("kept") or [])
    cands = candidates(state)
    pending = [c for c in cands if c["id"] not in kept]
    try:
        free = shutil.disk_usage(P.models if P.models.exists() else P.home if P.home.exists() else Path.home()).free
    except OSError:
        free = None
    return {"native": bool(eng) and not eng.get("wsl"), "models": cands, "pending": [c["id"] for c in pending],
            "propose": bool(eng) and not eng.get("wsl") and bool(pending),
            "bytes": sum(c["bytes"] for c in pending), "free": free, "dest": str(P.models / "wsl")}


def _copy(src: str, dst: Path) -> None:
    """Copie sûre : fichier .part, taille vérifiée, puis renommage. Un fichier déjà copié (même taille) est gardé."""
    size = os.path.getsize(src)
    if dst.exists() and dst.stat().st_size == size:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    shutil.copyfile(src, part)
    if part.stat().st_size != size:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"Copie incomplète : {src}")
    part.replace(dst)


def run(state: dict, action: str, ids: list[str] | None = None, on_progress=None) -> dict:
    """Applique le choix de l'utilisateur aux modèles indiqués (tous ceux qui sont dans WSL par défaut)."""
    if action not in ("copy", "move", "keep"):
        raise ValueError("action : copy, move ou keep")
    cands = [c for c in candidates(state) if ids is None or c["id"] in ids]
    mig = state.setdefault("migration", {})
    if action == "keep":
        mig["kept"] = sorted(set(mig.get("kept") or []) | {c["id"] for c in cands})
        return {"action": "keep", "models": [c["id"] for c in cands], "copied": [], "removed": []}
    need = sum(c["bytes"] for c in cands)
    free = shutil.disk_usage(P.home if P.home.exists() else Path.home()).free
    if need and free < need + 2 * 1024 ** 3:
        raise RuntimeError(f"Espace insuffisant sur le disque Windows : {need / 1024 ** 3:.1f} Go à copier, "
                           f"{free / 1024 ** 3:.1f} Go libres (2 Go gardés en réserve).")
    copied, removed, errors = [], [], []
    for c in cands:
        if not c["reachable"]:
            errors.append({"id": c["id"], "error": "fichier inaccessible (WSL arrêté ou fichier absent)"})
            continue
        entry = next(m for m in state["models"] if m["id"] == c["id"])
        mapping: dict[str, str] = {}
        try:
            for f in c["files"]:
                dst = P.models / "wsl" / re.sub(r'[<>:"|?*]', "_", Path(f.replace("\\", "/")).name)
                if on_progress:
                    on_progress({"label": dst.name, "done": 0, "total": _size(f) or 0, "speed": 0})
                _copy(f, dst)
                mapping[f] = str(dst)
        except (OSError, RuntimeError) as e:
            errors.append({"id": c["id"], "error": str(e)})
            continue
        # le modèle pointe désormais vers les fichiers Windows (le chemin principal reste la première partie)
        for k in ("path", "mmproj"):
            if entry.get(k) in mapping:
                entry[k] = mapping[entry[k]]
        copied += list(mapping.values())
        if action == "move":
            for f in mapping:
                try:
                    if _size(f) == _size(mapping[f]):  # dernière vérification avant de retirer l'original
                        Path(f).unlink()
                        removed.append(f)
                except OSError as e:
                    errors.append({"id": c["id"], "error": f"original gardé ({e})"})
    return {"action": action, "models": [c["id"] for c in cands], "copied": copied, "removed": removed, "errors": errors}


def wsl_copies(state: dict) -> list[dict]:
    """Doublons laissés par l'ancien moteur WSL : copies dans ~/seydam-models de modèles rangés sur le disque Windows.
    Liste seulement (rien n'est supprimé ici)."""
    eng = state.get("engine") or {}
    d = ((state.get("engineWsl") or {}).get("wsl") or {}).get("distro")
    if eng.get("wsl") or not d:
        return []
    from . import wsl
    names = {Path(f).name for m in state.get("models") or [] for f in _files(m) if not on_wsl(f)}
    if not names:
        return []
    ok, out = wsl.bash(d, 'cd ~/seydam-models 2>/dev/null && for f in "$@"; do [ -f "$f" ] && echo "$(stat -c %s "$f") $f"; done; true',
                       *sorted(names), timeout=60)
    found = [l.split(" ", 1) for l in out.splitlines() if re.match(r"^\d+ ", l)]
    return [{"name": n, "bytes": int(s)} for s, n in found]
