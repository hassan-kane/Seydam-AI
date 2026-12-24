"""Kit Mémoire : préférences et faits durables sur l'utilisateur, rappelés quand c'est pertinent."""
from __future__ import annotations

import json
import time
import uuid

from .. import fichiers
from ..config import P
from .retrieval import Index

_FILE = lambda: P.home / "memory.json"
_index: Index | None = None


def _load() -> list[dict]:
    try:
        return json.loads(_FILE().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    P.home.mkdir(parents=True, exist_ok=True)
    fichiers.ecrire(_FILE(), json.dumps(items, ensure_ascii=False, indent=1), sauvegarde=False)  # un souvenir effacé ne reste nulle part


def _idx() -> Index:
    global _index
    if _index is None:
        _index = Index(P.index / "memory.json")
        known = {d["id"] for d in _index.docs}
        missing = [m for m in _load() if m["id"] not in known]
        if missing:
            _index.add([{"id": m["id"], "text": m["text"]} for m in missing]); _index.save()
    return _index


def _mine(m: dict, owner: str | None) -> bool:
    """Chaque compte a sa mémoire ; les souvenirs d'avant les comptes appartiennent au premier administrateur."""
    from .. import auth
    legacy = auth.legacy_owner()
    return (m.get("owner") or legacy) == (owner or legacy)


def all_items(owner: str | None = None) -> list[dict]:
    return sorted([m for m in _load() if _mine(m, owner)], key=lambda m: -m["created"])


def add(text: str, source: str = "conversation", owner: str | None = None, sujet: str | None = None) -> dict:
    same = next((m for m in _load() if _mine(m, owner) and m["text"].strip().lower() == text.strip().lower()), None)
    if same:  # pas de doublon si on demande deux fois de retenir la même chose
        return same
    text = text.strip()
    items = _load()
    dup = next((m for m in items if _mine(m, owner) and m["text"].lower() == text.lower()), None)
    if dup:
        return dup
    m = {"id": uuid.uuid4().hex[:12], "text": text, "created": time.time(), "source": source}
    if owner:
        m["owner"] = owner
    if sujet and sujet != "moi":   # proche, lieu ou projet (voir conscience.py)
        m["sujet"] = sujet
    items.append(m); _save(items)
    _idx().add([{"id": m["id"], "text": text}]); _idx().save()
    return m


def delete(mid: str, owner: str | None = None) -> None:
    if not any(m["id"] == mid and _mine(m, owner) for m in _load()):
        return
    _save([m for m in _load() if m["id"] != mid])
    _idx().remove(lambda d: d["id"] == mid); _idx().save()


def clear(owner: str | None = None) -> int:
    """Tout ce que Seydam a retenu de cette personne."""
    partis = {m["id"] for m in _load() if _mine(m, owner)}
    _save([m for m in _load() if m["id"] not in partis])
    _idx().remove(lambda d: d["id"] in partis); _idx().save()
    return len(partis)


def _ids(owner: str | None) -> set[str]:
    return {m["id"] for m in _load() if _mine(m, owner)}


def is_relevant(query: str, owner: str | None = None) -> bool:
    """Vrai si un souvenir concerne vraiment la question (sert au badge « mémoire », pas au contexte)."""
    from .retrieval import overlap
    mine = _ids(owner)
    hits = [h for h in _idx().search(query, 20) if h["id"] in mine][:1]
    return bool(hits) and (hits[0]["semantic"] >= 0.5 or overlap(query, hits[0]["text"]))


def relevant(query: str, k: int = 6, owner: str | None = None) -> list[str]:
    """Toutes les mémoires s'il y en a peu, sinon les plus pertinentes pour la question."""
    items = [m for m in _load() if _mine(m, owner)]
    if len(items) <= 12:
        return [m["text"] for m in items]
    mine = {m["id"] for m in items}
    hits = [h for h in _idx().search(query, k * 5) if h["id"] in mine][:k]
    return [h["text"] for h in hits]
