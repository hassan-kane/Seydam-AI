"""Emplacement des données (~/.seydam-ai) et état persistant."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

HOME = Path(os.environ.get("SEYDAM_HOME") or Path.home() / ".seydam-ai")


class P:
    home = HOME
    engine = HOME / "engine"
    models = HOME / "models"
    downloads = HOME / "downloads"
    logs = HOME / "logs"
    index = HOME / "index"
    library = HOME / "library"
    conversations = HOME / "conversations"
    state = HOME / "state.json"


DEFAULT_KITS = {"web": True, "memory": True, "docs": True, "code": True, "data": True,
                "vision": True, "voice": True, "learn": True}

DEFAULT = {
    "version": 1,
    "hardware": None,      # profil détecté
    "engine": None,        # {binDir, server, build, backend, flags[]...}
    "models": [],          # [{id, name, path, mmproj, quant, fileBytes, catalog|meta}]
    "active": None,
    "plans": {},           # id modèle -> plan optimisé (après autotune)
    "goal": "balanced",
    "server": {"port": 8090, "enginePort": 8091},
    "autoModel": True,
    "kits": DEFAULT_KITS,
    "kitPreset": "complet",
    "docs": {"folders": []},
    "voice": {"installed": False, "model": None, "server": None, "autoRead": False},
    "code": {"python": True},
}


def load() -> dict:
    try:
        data = json.loads(P.state.read_text(encoding="utf-8"))
        out = copy.deepcopy(DEFAULT)
        out.update(data)
        for k in ("kits", "docs", "voice", "code", "server"):
            out[k] = {**DEFAULT[k], **(data.get(k) or {})}
        return out
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT)


def save(state: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = P.state.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(P.state)
