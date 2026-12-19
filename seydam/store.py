"""Historique des conversations, un fichier JSON par conversation."""
from __future__ import annotations

import json
import os
import re
import time
import uuid

from . import fichiers
from .config import P


ECOUTEURS: list = []  # prévenus de chaque changement : f("conv" | "suppr", conversation), voir direct.py


def _path(cid: str):
    if not re.fullmatch(r"[a-f0-9]{8,32}", cid or ""):
        raise ValueError("identifiant invalide")
    return P.conversations / f"{cid}.json"


def new(title: str = "Nouvelle conversation", owner: str | None = None) -> dict:
    c = {"id": uuid.uuid4().hex[:16], "title": title, "created": time.time(), "updated": time.time(), "messages": []}
    if owner:  # sans propriétaire : conversation de l'ordinateur (mode solo), rattachée au premier administrateur
        c["owner"] = owner
    save(c)
    return c


def get(cid: str) -> dict | None:
    try:
        return json.loads(_path(cid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(c: dict, touch: bool = True, annoncer: bool = True) -> None:
    """Écriture atomique (fichier temporaire puis remplacement) : une réponse enregistrée au fil de l'eau ne doit jamais
    laisser un fichier à moitié écrit à un lecteur. `touch=False` garde la date de mise à jour ;
    `annoncer=False` : enregistrement intermédiaire, sans prévenir les autres appareils."""
    P.conversations.mkdir(parents=True, exist_ok=True)
    if touch or "updated" not in c:
        c["updated"] = time.time()
    f = _path(c["id"])
    fichiers.ecrire(f, json.dumps(c, ensure_ascii=False), sauvegarde=False)  # sans copie : une conversation supprimée disparaît vraiment
    if annoncer:
        for f in ECOUTEURS:
            f("conv", c)


def delete(cid: str) -> None:
    c = get(cid)
    _path(cid).unlink(missing_ok=True)
    from . import documents
    documents.supprimer_conv(cid)  # ses documents ouverts partent avec elle
    if c:
        for f in ECOUTEURS:
            f("suppr", c)


def listing(query: str = "") -> list[dict]:
    out = []
    q = query.lower().strip()
    if not P.conversations.exists():
        return out
    for f in P.conversations.glob("*.json"):
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if q and q not in c["title"].lower() and not any(q in (m.get("content") or "").lower() for m in c["messages"]):
            continue
        out.append({"id": c["id"], "title": c["title"], "updated": c["updated"], "count": len(c["messages"]),
                    "workspace": (c.get("workspace") or {}).get("path"), "studio": c.get("studio"),
                    "sentinelle": c.get("sentinelle"), "owner": c.get("owner"), "shares": c.get("shares") or {}})
    return sorted(out, key=lambda x: -x["updated"])


def count() -> int:
    return len(list(P.conversations.glob("*.json"))) if P.conversations.exists() else 0
