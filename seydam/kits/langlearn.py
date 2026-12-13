"""Mode « Apprendre une langue » : récapitulatifs de séance (erreurs corrigées, mots appris) et révision."""
from __future__ import annotations

import json
import threading
import time
import uuid

from ..config import P
from .voicechat import parse_notes

_lock = threading.Lock()


def path():
    return P.home / "langlearn.json"


def _load() -> list[dict]:
    try:
        return json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    P.home.mkdir(parents=True, exist_ok=True)
    tmp = path().with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path())


def _dedup(items: list[dict], key: str) -> list[dict]:
    seen, out = set(), []
    for x in items:
        k = (x.get(key) or "").strip().lower()
        if k and k not in seen:
            seen.add(k); out.append(x)
    return out


def recap(messages: list[dict], lang: str, level: str, conversation_id: str | None = None, owner: str | None = None,
          started: float | None = None, start_index: int = 0) -> dict:
    """Récapitulatif d'une séance à partir des réponses de Seydam (blocs <note>), enregistré pour la révision."""
    errors, words, turns = [], [], 0
    for m in messages[start_index:]:
        if m.get("role") == "user":
            turns += 1
        elif m.get("role") == "assistant":
            n = parse_notes(m.get("content") or "")
            errors += n["errors"]; words += n["words"]
    errors, words = _dedup(errors, "said"), _dedup(words, "word")
    item = {"id": uuid.uuid4().hex[:10], "ts": time.time(), "lang": lang, "level": level, "conversationId": conversation_id, "owner": owner,
            "turns": turns, "minutes": round((time.time() - started) / 60, 1) if started else None, "errors": errors, "words": words}
    if turns:
        with _lock:
            items = _load()
            items.append(item)
            _save(items[-500:])
    return item


def sessions(owner: str | None = None, lang: str | None = None) -> list[dict]:
    return [s for s in reversed(_load()) if s.get("owner") == owner and (not lang or s.get("lang") == lang)]


def review(owner: str | None = None, lang: str | None = None, limit: int = 15) -> dict:
    """Mots et erreurs des dernières séances (les plus récents d'abord), pour une séance de révision."""
    words, errors = [], []
    for s in sessions(owner, lang):
        words += s.get("words") or []
        errors += s.get("errors") or []
    words, errors = _dedup(words, "word")[:limit], _dedup(errors, "said")[:limit]
    return {"words": words, "errors": errors,
            "prompt": {"words": [w["word"] for w in words], "errors": [f"{e['said']} → {e['fix']}" for e in errors[:8]]}}


def delete(sid: str, owner: str | None = None) -> None:
    with _lock:
        _save([s for s in _load() if not (s["id"] == sid and s.get("owner") == owner)])
