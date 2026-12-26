"""Réponses en cours, notées sur le disque : si Seydam s'arrête avant qu'une réponse soit écrite, elle repart au démarrage.

Seulement les discussions simples (ni Atelier, ni Studio, ni outil déjà utilisé : une action ne doit pas être refaite),
seulement avec un modèle local (aucune demande payante relancée sans la personne), et une seule fois."""
from __future__ import annotations

import json
import threading
import time

from .config import P

DELAI_S = 3600        # au-delà, la personne est passée à autre chose : « Continuer » reste proposé
TEXTE_MAX = 600       # réponse déjà bien avancée : gardée telle quelle, avec « Continuer »
_VERROU = threading.Lock()


def _lire() -> dict:
    try:
        d = json.loads((P.home / "reprises.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire(d: dict) -> None:
    f = P.home / "reprises.json"
    try:
        if not d:
            f.unlink(missing_ok=True)
            return
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)
    except OSError:
        pass  # confort seulement : la réponse elle-même n'en dépend pas


def noter(cid: str, uid: str, settings: dict | None) -> None:
    with _VERROU:
        _ecrire({**_lire(), cid: {"uid": uid, "ts": time.time(), "settings": settings or {}}})


def oublier(cid: str) -> None:
    with _VERROU:
        d = _lire()
        if d.pop(cid, None) is not None:
            _ecrire(d)


def prendre() -> dict:
    """Réponses à reprendre, retirées de la liste : un redémarrage en boucle ne les relance pas sans fin."""
    with _VERROU:
        d = _lire()
        _ecrire({})
    return {k: v for k, v in d.items() if isinstance(v, dict) and time.time() - (v.get("ts") or 0) < DELAI_S}


def possible(c: dict | None) -> bool:
    if not c or not c.get("messages") or c.get("studio") or c.get("task") or c.get("sentinelle") or (c.get("workspace") or {}).get("path"):
        return False
    m = c["messages"][-1]
    if m["role"] == "user":
        return True
    return bool(m.get("interrupted")) and not m.get("tools") and len(m.get("content") or "") < TEXTE_MAX
