"""Choix automatique du modèle selon la demande, parmi les modèles installés.

Un seul gros modèle tient en mémoire à la fois et changer coûte quelques secondes : on ne change
que si la demande le justifie clairement (image → vision, code → spécialiste code, problème
difficile → modèle de raisonnement), sinon on garde le modèle chargé.
"""
from __future__ import annotations

import re

from .catalog import by_id

CODE_RE = re.compile(r"```|\b(code|coder|script|fonction|function|classe|class|bug|débogu|debug|compil|refactor|regex|sql|api|python|javascript|typescript"
                     r"|java|rust|golang|c\+\+|html|css|react|django|flask|stack ?trace|traceback|exception|erreur de syntaxe|programme)\b", re.I)
HARD_RE = re.compile(r"\b(démontre|démonstration|prouve|preuve|résous|résoudre|équation|intégrale|dérivée|probabilit|optimis|énigme|casse-tête|logique"
                     r"|raisonne|étape par étape|step by step|prove|theorem|théorème|olympiade|combinatoire|complexité)\b", re.I)


def roles(model: dict) -> set[str]:
    cat = by_id(model["id"]) if model.get("catalog") else None
    r = set((cat or {}).get("roles") or [])
    if model.get("mmproj"):
        r.add("vision")
    return r or {"general"}


def need(text: str, has_image: bool) -> str:
    if has_image:
        return "vision"
    if CODE_RE.search(text or ""):
        return "code"
    if HARD_RE.search(text or ""):
        return "reasoning"
    return "general"


SWITCH_GAIN = 1.6  # un rechargement ne vaut la peine que si l'autre modèle est nettement plus rapide
QUICK_LOAD_S = 8   # au-delà, un changement se voit : en discussion, on ne change plus que si c'est indispensable (image)


def choose(text: str, has_image: bool, installed: list[dict], current_id: str | None, want: str | None = None,
           speeds: dict | None = None, load_s: dict | None = None) -> tuple[str | None, str]:
    """Renvoie (id du modèle à utiliser ou None pour garder l'actuel, raison). `want` impose un rôle (étape du Studio), sauf image jointe.
    `speeds` : {id: tokens/s mesurés} ; parmi les modèles qui ont le rôle, le plus rapide est préféré.
    `load_s` : {id: secondes de chargement mesurées} ; en discussion, un modèle lent à charger n'est pris que pour une image."""
    speeds, load_s = speeds or {}, load_s or {}
    if len(installed) < 2:
        return None, ""
    studio = want is not None
    want = "vision" if has_image else (want or need(text, has_image))
    if not studio and want != "vision":
        # changer de modèle pour une seule réponse ne vaut la peine que si le chargement est imperceptible
        installed = [m for m in installed if m["id"] == current_id or (load_s.get(m["id"]) or 99) <= QUICK_LOAD_S]
        if len(installed) < 2:
            return None, ""
    cur = next((m for m in installed if m["id"] == current_id), None)
    cands = [m for m in installed if want in roles(m)]
    fastest = max(cands, key=lambda m: speeds.get(m["id"], 0), default=None)
    if cur and want in roles(cur):
        if fastest and fastest["id"] != cur["id"] and speeds.get(fastest["id"], 0) >= SWITCH_GAIN * max(speeds.get(cur["id"], 0), 1):
            return fastest["id"], f"{round(speeds[fastest['id']])} tok/s au lieu de {round(speeds.get(cur['id'], 0))}"
        return None, ""
    if want == "general":
        # une question simple n'impose rien ; seule une image en cours de route oblige à repartir sur la vision
        return None, ""
    if not cands:
        return None, ""
    label = {"vision": "image jointe", "code": "question de code", "reasoning": "problème de raisonnement"}.get(want, want)
    return (fastest if speeds else cands[0])["id"], label


def reasoning_kwargs(model_id: str | None, thinking: bool) -> dict:
    """Paramètres du gabarit de conversation selon la manière dont le modèle réfléchit."""
    cat = by_id(model_id or "") or {}
    kind = cat.get("reasoning") or ("toggle" if (model_id or "").startswith("qwen3") and "-vl" not in (model_id or "") else None)
    if kind == "effort":
        return {"reasoning_effort": "high" if thinking else "low"}
    if kind == "toggle":
        return {"enable_thinking": bool(thinking)}
    return {}
