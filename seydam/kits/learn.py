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


_anciens: dict[str, str | None] = {}   # conversation → compte, pour les avis d'avant l'enregistrement du compte


def compte(x: dict) -> str | None:
    """Compte à qui appartient un avis : une correction ne sert jamais aux réponses d'un autre compte."""
    from .. import auth, store
    if "owner" in x:
        return x["owner"] or auth.legacy_owner()
    cid = x.get("convId") or str(x.get("key") or "").rpartition(":")[0]
    if cid not in _anciens:
        c = store.get(cid) if cid else None
        # conversation supprimée : on ne sait plus à qui c'était ; repris seulement s'il n'y a qu'une personne
        _anciens[cid] = auth.owner_of(c or {}) if c or len(auth.load()["users"]) <= 1 else None
    return _anciens[cid]


def _moi(owner: str | None) -> str | None:
    from .. import auth
    return owner or auth.legacy_owner()


def record(conv_id: str, msg_index: int, question: str, answer: str, rating: str | None, correction: str | None = None,
           skill: str | None = None, owner: str | None = None) -> dict:
    """Une seule entrée par message : la dernière action de l'utilisateur fait foi."""
    items = [x for x in _all() if not (x["convId"] == conv_id and x["msgIndex"] == msg_index)]
    entry = {"convId": conv_id, "msgIndex": msg_index, "question": question, "answer": answer, "rating": rating,
             "correction": (correction or "").strip() or None, "ts": time.time(), "owner": owner}
    if skill:  # réponse produite par une compétence : la correction lui servira en priorité
        entry["skill"] = skill
    if rating or entry["correction"]:
        items.append(entry)
    _write(items)
    key = f"{conv_id}:{msg_index}"
    _idx().remove(lambda d: d["key"] == key)
    if entry["correction"] or rating == "up":
        _idx().add([{"key": key, "text": question, "answer": entry["correction"] or answer, "kind": "correction" if entry["correction"] else "validée", "owner": owner,
                     **({"skill": skill} if skill else {})}])
    _idx().save()
    return entry


def stats(conversations: int) -> dict:
    items = _all()
    return {"utiles": sum(1 for x in items if x["rating"] == "up" and not x["correction"]),
            "aRevoir": sum(1 for x in items if x["rating"] == "down" and not x["correction"]),
            "corrections": sum(1 for x in items if x["correction"]), "conversations": conversations}


def examples(question: str, k: int = 2, skill: str | None = None, owner: str | None = None) -> list[dict]:
    """Réponses validées/corrigées pour des questions proches (seuil de similarité élevé).
    Hors compétence : seulement les corrections générales ; avec une compétence : les siennes et les générales."""
    moi = _moi(owner)
    hits = _idx().search(question, k + 4, flt=lambda d: d.get("skill") in (None, skill) and compte(d) == moi)
    return [h for h in hits if h["semantic"] > 0.75 or h["lexical"] > 0.8 and h["rawLex"] > 4][:k]


def for_skill(skill: str, owner: str | None = None) -> list[dict]:
    """Corrections et réponses validées obtenues avec une compétence (à transformer en exemples de référence)."""
    return [{"question": x["question"], "answer": x["correction"] or x["answer"], "corrected": bool(x["correction"]), "ts": x["ts"]}
            for x in _all() if x.get("skill") == skill and compte(x) == _moi(owner) and (x["correction"] or x["rating"] == "up")]


def avis(owner: str | None) -> list[dict]:
    """Avis et corrections de ce compte, les plus récents d'abord."""
    moi = _moi(owner)
    return sorted((x for x in _all() if compte(x) == moi), key=lambda x: -x["ts"])


def export(kind: str = "dpo") -> str:
    out = []
    for x in _all():
        if kind == "dpo" and x["correction"]:
            out.append({"prompt": x["question"], "chosen": x["correction"], "rejected": x["answer"]})
        elif kind == "sft" and (x["correction"] or x["rating"] == "up"):
            out.append({"messages": [{"role": "user", "content": x["question"]}, {"role": "assistant", "content": x["correction"] or x["answer"]}]})
    return "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in out)
