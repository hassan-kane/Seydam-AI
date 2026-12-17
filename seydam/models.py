"""Téléchargement des modèles GGUF (Hugging Face) et import de fichiers locaux."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

from .catalog import by_id
from .config import P
from .gguf import read_gguf
from .util import download, get_json


def _tree(repo: str) -> list[dict]:
    return get_json(f"https://huggingface.co/api/models/{repo}/tree/main")


def resolve_file(repo: str, quant: str) -> dict:
    """Nom exact du fichier d'une quantification (pas de devinette)."""
    tree = _tree(repo)
    f = next((x for x in tree if x["type"] == "file" and not x["path"].lower().startswith("mmproj")
              and x["path"].upper().endswith(f"-{quant}.GGUF")), None)
    if not f:
        avail = [m[1] for x in tree if (m := re.search(r"-([A-Z0-9_]+)\.gguf$", x["path"], re.I))]
        raise RuntimeError(f"{quant} indisponible dans {repo}. Disponibles : {', '.join(avail)}")
    return {"file": f["path"], "size": f["size"], "url": f"https://huggingface.co/{repo}/resolve/main/{quote(f['path'])}"}


def resolve_mmproj(repo: str, quant: str = "Q8_0") -> dict:
    files = [x for x in _tree(repo) if re.match(r"^mmproj.*\.gguf$", x["path"], re.I)]
    f = next((x for x in files if x["path"].upper().endswith(f"-{quant}.GGUF")), None) or next((x for x in files if "f16" in x["path"].lower()), None) \
        or (files[0] if files else None)
    if not f:
        raise RuntimeError(f"Pas de projecteur vision dans {repo}")
    return {"file": f["path"], "size": f["size"], "url": f"https://huggingface.co/{repo}/resolve/main/{quote(f['path'])}"}


def download_size(mid: str, quant: str) -> int:
    m = by_id(mid)
    total = resolve_file(m["repo"], quant)["size"]
    if m.get("mmproj"):
        total += resolve_mmproj(m["repo"], m["mmproj"]["quant"])["size"]
    return total


def pull_model(state: dict, mid: str, quant: str, on_progress=None) -> dict:
    m = by_id(mid)
    if not m:
        raise RuntimeError(f"Modèle inconnu : {mid}")
    r = resolve_file(m["repo"], quant)
    mmproj = None
    if m.get("mmproj"):
        p = resolve_mmproj(m["repo"], m["mmproj"]["quant"])
        mmproj = str(download(p["url"], P.models / p["file"], p["file"], on_progress))
    dest = download(r["url"], P.models / r["file"], r["file"], on_progress)
    return _register(state, {"id": m["id"], "name": m["name"], "quant": quant, "path": str(dest), "mmproj": mmproj,
                             "vision": bool(mmproj), "fileBytes": dest.stat().st_size, "catalog": True})


def import_model(state: dict, file: str, mmproj: str | None = None) -> dict:
    meta = read_gguf(file)
    return _register(state, {"id": meta["id"], "name": meta["name"], "quant": meta["quant"], "path": meta["path"], "fileBytes": meta["fileBytes"],
                             "mmproj": str(Path(mmproj).resolve()) if mmproj else None, "vision": bool(mmproj), "meta": meta})


def _register(state: dict, entry: dict) -> dict:
    state["models"] = [x for x in state["models"] if x["id"] != entry["id"]] + [entry]
    return entry


def as_candidate(entry: dict) -> dict:
    base = by_id(entry["id"]) if entry.get("catalog") else entry["meta"]
    return {**base, "local": True, "path": entry["path"], "mmprojPath": entry.get("mmproj"), "fileBytes": entry["fileBytes"], "quant": entry["quant"]}


# ── Désinstallation et rôles ──────────────────────────────────────────────────
def _files_of(entry: dict) -> list[str]:
    from .gguf import split_parts
    out = [str(p) for p in split_parts(entry["path"])] if entry.get("path") else []
    return out + ([entry["mmproj"]] if entry.get("mmproj") else [])


def _managed(path: str) -> bool:
    """Seydam ne supprime que ce qu'il a téléchargé : ~/.seydam-ai/models, ou ~/seydam-models côté Linux (WSL).
    Un GGUF importé depuis un autre dossier reste à sa place."""
    import os
    from . import wsl
    a, root = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(P.models))  # sans accès disque
    if a.startswith(root + os.sep):
        return True
    return wsl.linux_managed(path) and not wsl.on_windows_drive(wsl.linux_path(path))


def uninstall(state: dict, mid: str, engine: dict | None = None) -> dict:
    """Retire un modèle : fichiers Windows (toutes les parties + projecteur vision), copies Linux de WSL, plan, banc,
    choix par rôle. Un fichier encore utilisé par un autre modèle installé est gardé. Renvoie ce qui a été fait."""
    from . import autopick, wsl
    entry = next((m for m in state.get("models") or [] if m["id"] == mid), None)
    if not entry:
        raise RuntimeError("modèle non installé")
    others = [m for m in state["models"] if m["id"] != mid]
    used = {str(Path(f)).lower() for m in others for f in _files_of(m)}
    used_names = {Path(f).name.lower() for m in others for f in _files_of(m)}
    removed, kept, linux, unc = [], [], [], []
    for f in _files_of(entry):
        if str(Path(f)).lower() in used:
            kept.append({"path": f, "why": "shared"})
            continue
        if not _managed(f):
            kept.append({"path": f, "why": "external"})
            continue
        lp = wsl.linux_path(f)
        if wsl.linux_managed(f) and not wsl.on_windows_drive(lp):
            unc.append(f)  # fichier déjà sur le disque Linux (\\wsl.localhost\…) : supprimé par WSL
            linux.append(lp)
        else:
            for p in (Path(f), Path(f + ".part")):
                try:
                    p.unlink(missing_ok=True)
                except OSError as e:
                    raise RuntimeError(f"Suppression impossible : {p} ({e})") from e
            removed.append(f)
            if Path(f).name.lower() not in used_names:
                linux.append(Path(f).name)  # copie faite par wsl.sync_models
    wsl_removed, wsl_error = [], None
    eng = engine or state.get("engine") or {}
    distro = (eng.get("wsl") or (state.get("engineWsl") or {}).get("wsl") or {}).get("distro")
    if linux and distro:
        try:
            wsl_removed = wsl.remove_models(distro, linux)
        except (RuntimeError, OSError) as e:
            wsl_error = str(e)
    elif unc:  # pas de moteur WSL enregistré : suppression directe par le chemin réseau de WSL
        for f in unc:
            try:
                Path(f).unlink(missing_ok=True)
                removed.append(f)
            except OSError as e:
                wsl_error = str(e)
    # dossier hf/<dépôt> vide : retiré
    for f in removed:
        d = Path(f).parent
        try:
            if d != P.models and d.resolve().is_relative_to(P.models.resolve()) and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass
    state["models"] = others
    for k in ("plans", "bench"):
        (state.get(k) or {}).pop(mid, None)
    if state.get("active") == mid:
        state["active"] = None
    autopick.apply(state)  # choix manuels sur ce modèle oubliés, rôles recalculés
    if state.get("active") is None and others:
        state["active"] = others[0]["id"]
    return {"id": mid, "removed": removed, "kept": kept, "wsl": wsl_removed, "wslError": wsl_error}


def set_roles(state: dict, mid: str, roles: list[str]) -> dict:
    from . import autopick
    from .router import ROLES
    entry = next((m for m in state.get("models") or [] if m["id"] == mid), None)
    if not entry:
        raise RuntimeError("modèle non installé")
    r = [x for x in dict.fromkeys(roles or []) if x in ROLES]
    if not r:
        raise ValueError("au moins un rôle : general, code, reasoning ou vision")
    entry["roles"] = r
    autopick.apply(state)
    return entry
