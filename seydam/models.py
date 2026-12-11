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
