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


ROLES = ("general", "code", "reasoning", "vision")


def roles(model: dict) -> set[str]:
    """Rôles d'un modèle installé : ceux choisis par l'utilisateur (ou déduits à l'installation depuis Hugging Face),
    sinon ceux du catalogue ; un projecteur d'images ajoute toujours la vision."""
    if model.get("roles"):
        r = {x for x in model["roles"] if x in ROLES}
        if model.get("mmproj"):
            r.add("vision")
        return r or {"general"}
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

# Seuil « chargement rapide » : en discussion, on ne change de modèle pour une seule réponse que si le chargement
# du nouveau modèle ne dépasse pas ce seuil (sauf image). Il dépend de la machine (disque, moteur, mode de lecture) :
#     seuil = borne(QUICK_FACTOR × plus court loadS mesuré parmi les modèles installés, QUICK_MIN_S, QUICK_MAX_S)
# c.-à-d. « pas beaucoup plus long que le chargement le plus rapide possible ici », jamais moins de 5 s (toujours
# acceptable) ni plus de 20 s (toujours visible). Sans aucune mesure : QUICK_DEFAULT_S.
QUICK_FACTOR, QUICK_MIN_S, QUICK_MAX_S, QUICK_DEFAULT_S = 1.5, 5.0, 20.0, 8.0


def quick_load_s(load_s: dict | None) -> float:
    vals = [float(v) for v in (load_s or {}).values() if v and v > 0]
    if not vals:
        return QUICK_DEFAULT_S
    return max(QUICK_MIN_S, min(QUICK_MAX_S, QUICK_FACTOR * min(vals)))


def choose(text: str, has_image: bool, installed: list[dict], current_id: str | None, want: str | None = None,
           speeds: dict | None = None, load_s: dict | None = None, preferred: dict | None = None,
           voice: bool = False) -> tuple[str | None, str]:
    """Renvoie (id du modèle à utiliser ou None pour garder l'actuel, raison). `want` impose un rôle (étape du Studio), sauf image jointe.
    `speeds` : {id: tokens/s mesurés} ; parmi les modèles qui ont le rôle, le plus rapide est préféré.
    `load_s` : {id: secondes de chargement mesurées} ; en discussion, un modèle lent à charger n'est pris que pour une image.
    `preferred` : {rôle: {"id", "manual"}} choisi par autopick (ou imposé par l'utilisateur, manual=True).
    `voice` : conversation vocale en cours → jamais de changement (un rechargement couperait la conversation) ;
    seul un choix explicite de l'utilisateur (menu des modèles) change alors de modèle."""
    speeds, load_s, preferred = speeds or {}, load_s or {}, preferred or {}
    if voice and current_id:
        return None, ""
    if len(installed) < 2:
        return None, ""
    studio = want is not None
    want = "vision" if has_image else (want or need(text, has_image))
    if not studio and want != "vision":
        # changer de modèle pour une seule réponse ne vaut la peine que si le chargement est imperceptible
        quick = quick_load_s({m["id"]: load_s.get(m["id"]) for m in installed})
        installed = [m for m in installed if m["id"] == current_id or (load_s.get(m["id"]) or 99) <= quick]
        if len(installed) < 2:
            return None, ""
    cur = next((m for m in installed if m["id"] == current_id), None)
    cands = [m for m in installed if want in roles(m)]
    fastest = max(cands, key=lambda m: speeds.get(m["id"], 0), default=None)
    pref = preferred.get(want) or {}
    pid = pref.get("id") if any(m["id"] == pref.get("id") for m in cands) else None
    if cur and want in roles(cur):
        if pref.get("manual") and pid == cur["id"]:
            return None, ""   # choisi à la main pour ce travail : jamais échangé contre un plus rapide
        if pid and pid != cur["id"] and pref.get("manual"):
            return pid, "modèle choisi pour ce rôle"
        if fastest and fastest["id"] != cur["id"] and speeds.get(fastest["id"], 0) >= SWITCH_GAIN * max(speeds.get(cur["id"], 0), 1):
            return fastest["id"], f"{round(speeds[fastest['id']])} tok/s au lieu de {round(speeds.get(cur['id'], 0))}"
        return None, ""
    if want == "general":
        # une question simple n'impose rien ; seule une image en cours de route oblige à repartir sur la vision
        return None, ""
    if not cands:
        return None, ""
    label = {"vision": "image jointe", "code": "question de code", "reasoning": "problème de raisonnement"}.get(want, want)
    return (pid or (fastest if speeds else cands[0])["id"]), label


def voice_pick(loaded: list[str], speeds: dict | None = None) -> str | None:
    """Modèle pour la conversation vocale : le plus rapide parmi ceux DÉJÀ chargés (jamais de chargement)."""
    speeds = speeds or {}
    return max(loaded, key=lambda m: speeds.get(m, 0), default=None)


FORT_RE = re.compile(r"\b(réfléchis|raisonne|étape par étape|step by step|think (hard|carefully)|démontre|démonstration|prouve|prove|theorem|théorème|olympiade)\b", re.I)


def effort(text: str, projet: bool = False) -> str:
    """Dose de réflexion d'un modèle qui sait la régler. Réfléchir au maximum à chaque message multipliait l'attente par trois ou
    quatre sans rien gagner sur les questions courantes : on ne le fait que si la personne le demande ou pour une démonstration."""
    t = text or ""
    if FORT_RE.search(t):
        return "high"
    return "medium" if projet or need(t, False) != "general" or len(t) > 400 or re.search(r"\d", t) else "low"


def reasoning_kwargs(model_id: str | None, thinking: bool, dose: str = "medium") -> dict:
    """Paramètres du gabarit de conversation selon la manière dont le modèle réfléchit."""
    cat = by_id(model_id or "") or {}
    kind = cat.get("reasoning") or ("toggle" if (model_id or "").startswith("qwen3") and "-vl" not in (model_id or "") else None)
    if kind == "effort":
        return {"reasoning_effort": dose if thinking else "low"}
    if kind == "toggle":
        return {"enable_thinking": bool(thinking)}
    return {}
