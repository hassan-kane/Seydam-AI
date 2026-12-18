"""Historique des conversations, un fichier JSON par conversation."""
from __future__ import annotations

import json
import os
import re
import time
import uuid

from .config import P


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


def save(c: dict, touch: bool = True) -> None:
    """Écriture atomique (fichier temporaire puis remplacement) : une réponse enregistrée au fil de l'eau ne doit jamais
    laisser un fichier à moitié écrit à un lecteur. `touch=False` garde la date de mise à jour."""
    P.conversations.mkdir(parents=True, exist_ok=True)
    if touch or "updated" not in c:
        c["updated"] = time.time()
    f = _path(c["id"])
    tmp = f.with_name(f"{f.stem}.{os.getpid()}.{time.time_ns()}.tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    for i in range(20):
        try:
            os.replace(tmp, f)
            return
        except PermissionError:  # Windows : fichier ouvert en lecture à cet instant, on réessaie
            time.sleep(0.01 * (i + 1))
    try:  # dernier recours : écriture directe
        f.write_text(tmp.read_text(encoding="utf-8"), encoding="utf-8")
    finally:
        tmp.unlink(missing_ok=True)


def delete(cid: str) -> None:
    _path(cid).unlink(missing_ok=True)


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
