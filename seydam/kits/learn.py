"""Kit Apprentissage : 👍 / 👎 / corrections, réutilisés comme exemples et exportables (SFT / DPO)."""
from __future__ import annotations

import json
import time

from ..config import P
from .retrieval import Index

_FILE = lambda: P.home / "feedback.jsonl"
_index: Index | None = None


def _all() -> list[dict]:
    try:
        return [json.loads(l) for l in _FILE().read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


def _write(items: list[dict]) -> None:
    P.home.mkdir(parents=True, exist_ok=True)
    _FILE().write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items), encoding="utf-8")


def _idx() -> Index:
    global _index
    if _index is None:
        _index = Index(P.index / "corrections.json")
    return _index


def record(conv_id: str, msg_index: int, question: str, answer: str, rating: str | None, correction: str | None = None,
           skill: str | None = None) -> dict:
    """Une seule entrée par message : la dernière action de l'utilisateur fait foi."""
    items = [x for x in _all() if not (x["convId"] == conv_id and x["msgIndex"] == msg_index)]
    entry = {"convId": conv_id, "msgIndex": msg_index, "question": question, "answer": answer, "rating": rating,
             "correction": (correction or "").strip() or None, "ts": time.time()}
    if skill:  # réponse produite par une compétence : la correction lui servira en priorité
        entry["skill"] = skill
    if rating or entry["correction"]:
        items.append(entry)
    _write(items)
    key = f"{conv_id}:{msg_index}"
    _idx().remove(lambda d: d["key"] == key)
    if entry["correction"] or rating == "up":
        _idx().add([{"key": key, "text": question, "answer": entry["correction"] or answer, "kind": "correction" if entry["correction"] else "validée",
                     **({"skill": skill} if skill else {})}])
    _idx().save()
    return entry


def stats(conversations: int) -> dict:
    items = _all()
    return {"utiles": sum(1 for x in items if x["rating"] == "up" and not x["correction"]),
            "aRevoir": sum(1 for x in items if x["rating"] == "down" and not x["correction"]),
            "corrections": sum(1 for x in items if x["correction"]), "conversations": conversations}


def examples(question: str, k: int = 2, skill: str | None = None) -> list[dict]:
    """Réponses validées/corrigées pour des questions proches (seuil de similarité élevé).
    Hors compétence : seulement les corrections générales ; avec une compétence : les siennes et les générales."""
    hits = _idx().search(question, k + 4, flt=lambda d: d.get("skill") in (None, skill))
    return [h for h in hits if h["semantic"] > 0.75 or h["lexical"] > 0.8 and h["rawLex"] > 4][:k]


def for_skill(skill: str) -> list[dict]:
    """Corrections et réponses validées obtenues avec une compétence (à transformer en exemples de référence)."""
    return [{"question": x["question"], "answer": x["correction"] or x["answer"], "corrected": bool(x["correction"]), "ts": x["ts"]}
            for x in _all() if x.get("skill") == skill and (x["correction"] or x["rating"] == "up")]


def export(kind: str = "dpo") -> str:
    out = []
    for x in _all():
        if kind == "dpo" and x["correction"]:
            out.append({"prompt": x["question"], "chosen": x["correction"], "rejected": x["answer"]})
        elif kind == "sft" and (x["correction"] or x["rating"] == "up"):
            out.append({"messages": [{"role": "user", "content": x["question"]}, {"role": "assistant", "content": x["correction"] or x["answer"]}]})
    return "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in out)
