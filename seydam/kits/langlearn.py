"""Mode « Apprendre une langue » : récapitulatifs de séance (erreurs corrigées, mots appris) et révision."""
from __future__ import annotations

import json
import re
import threading
import time
import uuid

from .. import fichiers
from ..config import P
from .voicechat import parse_notes

_lock = threading.Lock()


def path():
    return P.home / "langlearn.json"


def _load() -> list[dict]:
    try:
        return fichiers.lire_json(path())
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    P.home.mkdir(parents=True, exist_ok=True)
    fichiers.ecrire(path(), json.dumps(items, ensure_ascii=False, indent=1))


def _dedup(items: list[dict], key: str) -> list[dict]:
    seen, out = set(), []
    for x in items:
        k = (x.get(key) or "").strip().lower()
        if k and k not in seen:
            seen.add(k); out.append(x)
    return out


_FORME = {"type": "json_schema", "json_schema": {"name": "bilan", "schema": {"type": "object", "required": ["errors", "words"], "properties": {
    "errors": {"type": "array", "maxItems": 12, "items": {"type": "object", "required": ["n", "fix", "why", "kind"], "properties": {
        "n": {"type": "integer"}, "fix": {"type": "string"}, "why": {"type": "string"}, "kind": {"enum": ["language", "transcription", "style"]}}}},
    "words": {"type": "array", "maxItems": 10, "items": {"type": "object", "required": ["word", "meaning"], "properties": {"word": {"type": "string"}, "meaning": {"type": "string"}}}}}}}}


def _nu(t: str) -> str:
    return re.sub(r"[\W_]+", " ", t or "").strip().casefold()


async def corriger(runtime: dict, messages: list[dict], lang: str, native: str) -> dict:
    """Fautes et mots de la séance, relevés d'un coup à la fin : pendant la conversation, un petit modèle oublie souvent de les noter.
    Seules les fautes de langue certaines restent ; ce qui ressemble à une phrase mal reconnue ne compte pas."""
    from .. import contexte, router
    from .voicechat import lang_name
    dits = [m["content"].strip()[:400] for m in messages if m.get("role") == "user" and (m.get("content") or "").strip()][-40:]
    if not dits:
        return {"errors": [], "words": []}
    echange = "\n".join(("PARTENAIRE: " + re.sub(r"<note>[\s\S]*?(</note>|$)", "", m.get("content") or "").strip()[:300]) if m.get("role") == "assistant" else f"PERSONNE: {(m.get('content') or '')[:400]}"
                        for m in messages if m.get("role") in ("user", "assistant"))[-9000:]
    T, N = lang_name(lang), lang_name(native)
    q = (f"Une personne apprend le {T} ({lang_name(lang, True)}). Voici ses phrases numérotées, transcrites automatiquement de sa voix, donc parfois mal reconnues.\n"
         + "\n".join(f"{i}. {d}" for i, d in enumerate(dits, 1)) + f"\n\nL'échange, pour le contexte :\n{echange}\n\n"
         f"Réponds par un objet JSON. errors : seulement les phrases en {T} qui contiennent une vraie faute (une entrée par phrase au plus) : n (numéro), fix (toute la phrase corrigée, sans changer le sens), "
         f"why (l'explication en {N}, une phrase courte), kind : language (faute de langue certaine), transcription (phrase étrange ou hors sujet, sans doute mal reconnue), style (correct, mais on dirait mieux autrement). "
         f"Une phrase juste n'y figure pas ; une phrase en {N} non plus. words : 3 à 10 mots ou expressions utiles de l'échange, word en {T}, meaning en {N}.")
    brut = await contexte._demander(runtime, {"messages": [{"role": "user", "content": q}], "max_tokens": 1800, "temperature": 0.1, **({} if runtime.get("remote") else {"response_format": _FORME}),
                                              "chat_template_kwargs": router.reasoning_kwargs(runtime.get("model"), False)})
    a = json.loads(brut[brut.find("{"):brut.rfind("}") + 1], strict=False)
    errors = []
    for e in a.get("errors") or []:
        n = e.get("n")
        if e.get("kind") != "language" or not isinstance(n, int) or not 1 <= n <= len(dits) or not _nu(e.get("fix")) or _nu(e["fix"]) == _nu(dits[n - 1]):
            continue
        errors.append({"said": dits[n - 1], "fix": str(e["fix"]).strip()[:400], "why": str(e.get("why") or "").strip()[:200]})
    return {"errors": errors, "words": [{"word": str(w["word"])[:80], "meaning": str(w.get("meaning") or "")[:120]} for w in a.get("words") or [] if isinstance(w, dict) and w.get("word")]}


def recap(messages: list[dict], lang: str, level: str, conversation_id: str | None = None, owner: str | None = None,
          started: float | None = None, start_index: int = 0, cours: dict | None = None, releve: dict | None = None) -> dict:
    """Récapitulatif d'une séance à partir des réponses de Seydam (blocs <note>), enregistré pour la révision."""
    errors, words, turns = [], [], 0
    for m in messages[start_index:]:
        if m.get("role") == "user":
            turns += 1
        elif m.get("role") == "assistant":
            n = parse_notes(m.get("content") or "")
            errors += n["errors"]; words += n["words"]
    if releve:   # relevé de fin de séance : il remplace les fautes notées au vol et complète les mots
        errors, words = releve["errors"], words + releve["words"]
    errors, words = _dedup(errors, "said"), _dedup(words, "word")
    item = {"id": uuid.uuid4().hex[:10], "ts": time.time(), "lang": lang, "level": level, "conversationId": conversation_id, "owner": owner,
            "turns": turns, "minutes": round((time.time() - started) / 60, 1) if started else None, "errors": errors, "words": words, **({"cours": cours} if cours else {})}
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


def retirer(sid: str, dit: str, owner: str | None = None) -> dict | None:
    """Une correction contestée (phrase mal reconnue) sort de la séance → la séance."""
    with _lock:
        items = _load()
        for s in items:
            if s["id"] == sid and s.get("owner") == owner:
                s["errors"] = [e for e in s["errors"] if e["said"].lower() != dit.lower()]
                _save(items)
                return s
    return None


def delete(sid: str, owner: str | None = None) -> None:
    with _lock:
        _save([s for s in _load() if not (s["id"] == sid and s.get("owner") == owner)])
