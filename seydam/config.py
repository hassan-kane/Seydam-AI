"""Emplacement des données et état persistant.

Dossier : SEYDAM_HOME, sinon ~/.seydam-ai s'il existe (installations existantes), sinon l'emplacement conventionnel
de chaque système (voir platforms.data_home)."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from . import fichiers
from .platforms import data_home

HOME = data_home()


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


# Capacités (appelées « kits » avant l'arrivée des kits installables : les clés « kits » et « kitPreset » de l'état
# et la route /api/kits sont gardées telles quelles pour la compatibilité).
DEFAULT_KITS = {"web": True, "memory": True, "docs": True, "code": True, "data": True,
                "vision": True, "voice": True, "learn": True, "knowledge": True}
PRESETS = {
    "complet": dict.fromkeys(DEFAULT_KITS, True),
    "hors-ligne": {**dict.fromkeys(DEFAULT_KITS, True), "web": False},
    "recherche": {k: k in ("web", "docs", "memory", "learn", "knowledge") for k in DEFAULT_KITS},
    "minimal": dict.fromkeys(DEFAULT_KITS, False),
}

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
    "engineMode": "auto",  # auto : moteur natif, WSL en secours (Windows) ; native : jamais WSL ; wsl : WSL imposé
    # fournisseurs de modèles distants (voir providers.py) ; les API externes restent refusées tant qu'un administrateur ne les autorise pas
    "providers": {"allowExternal": False, "servers": []},
}


def load() -> dict:
    try:
        data = fichiers.lire_json(P.state)
        out = copy.deepcopy(DEFAULT)
        out.update(data)
        for k in ("kits", "docs", "voice", "code", "server", "providers"):
            out[k] = {**copy.deepcopy(DEFAULT[k]), **(data.get(k) or {})}  # copie : les listes par défaut ne sont jamais partagées
        if out["voice"].get("lang") == "bm":  # dictée en bambara, retirée : trop peu fiable
            out["voice"]["lang"] = "fr"
        return out
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULT)


def save(state: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    fichiers.ecrire(P.state, json.dumps(state, indent=2, ensure_ascii=False))
