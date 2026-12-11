"""Kit Mémoire : préférences et faits durables sur l'utilisateur, rappelés quand c'est pertinent."""
from __future__ import annotations

import json
import time
import uuid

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
    _FILE().write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def _idx() -> Index:
    global _index
    if _index is None:
        _index = Index(P.index / "memory.json")
        known = {d["id"] for d in _index.docs}
        missing = [m for m in _load() if m["id"] not in known]
        if missing:
            _index.add([{"id": m["id"], "text": m["text"]} for m in missing]); _index.save()
    return _index


def all_items() -> list[dict]:
    return sorted(_load(), key=lambda m: -m["created"])


def add(text: str, source: str = "conversation") -> dict:
    same = next((m for m in _load() if m["text"].strip().lower() == text.strip().lower()), None)
    if same:  # pas de doublon si on demande deux fois de retenir la même chose
        return same
    text = text.strip()
    items = _load()
    dup = next((m for m in items if m["text"].lower() == text.lower()), None)
    if dup:
        return dup
    m = {"id": uuid.uuid4().hex[:12], "text": text, "created": time.time(), "source": source}
    items.append(m); _save(items)
    _idx().add([{"id": m["id"], "text": text}]); _idx().save()
    return m


def delete(mid: str) -> None:
    _save([m for m in _load() if m["id"] != mid])
    _idx().remove(lambda d: d["id"] == mid); _idx().save()


def is_relevant(query: str) -> bool:
    """Vrai si un souvenir concerne vraiment la question (sert au badge « mémoire », pas au contexte)."""
    from .retrieval import overlap
    hits = _idx().search(query, 1)
    return bool(hits) and (hits[0]["semantic"] >= 0.5 or overlap(query, hits[0]["text"]))


def relevant(query: str, k: int = 6) -> list[str]:
    """Toutes les mémoires s'il y en a peu, sinon les plus pertinentes pour la question."""
    items = _load()
    if len(items) <= 12:
        return [m["text"] for m in items]
    hits = _idx().search(query, k)
    return [h["text"] for h in hits]
