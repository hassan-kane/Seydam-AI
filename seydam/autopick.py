"""Choix automatique du modèle par défaut et du modèle de chaque rôle (général, code, raisonnement, vision).

Fait à l'installation d'un modèle, après `seydam tune` et après le banc `seydam bench`, à partir de :
- ce que la machine permet : le plan de l'optimiseur (VRAM, RAM, bande passante détectées) dit si le modèle tient
  et à quelle vitesse ; un modèle qui ne tient pas est écarté ;
- les mesures réelles quand elles existent : tok/s (`plans[id].measured.tg`), secondes de chargement (`plans[id].loadS`),
  débordement en mémoire partagée (`plans[id].unifiedMemory`) ;
- la fiabilité au banc `seydam bench` (`state["bench"][id]`).

Score (plus haut = meilleur), objectif `goal` de l'optimiseur (minTps = vitesse visée) :
    qualité du catalogue
  + 10 × borne(log2(tok/s ÷ minTps), −3, +1)        vitesse : forte pénalité sous la cible, petit bonus au-dessus
  − 15 si tok/s < minTps                             comme l'optimiseur : un modèle qui atteint la vitesse visée passe avant
  −  3 × borne(log2(loadS ÷ seuil_rapide), 0, 3)      chargement plus long que le seuil du routeur (router.quick_load_s)
  + 60 × (réussite − 0,75) × n ÷ (n + 4)             banc : réussite après un retour, pondérée par le nombre de tâches
  − 15 si le modèle déborde en mémoire partagée
  +  5 si le modèle est un spécialiste déclaré du rôle (catalogue)

Un choix manuel (`seydam use`, POST /api/choice) n'est jamais écrasé : `state["choice"][…]["manual"] = True`.
Modèles distants : seuls ceux des serveurs dont l'administrateur a activé « autoPick » entrent dans le choix automatique
(providers.auto_ok) ; les autres restent choisissables à la main. Une API externe n'est jamais choisie d'office tant qu'un modèle
de cette machine existe (providers.d_office).
"""
from __future__ import annotations

import math
import time

from .catalog import by_id
from .optimizer import GOALS, make_plan
from .router import quick_load_s, roles

ROLES = ("general", "code", "reasoning", "vision")
ROLE_LABEL = {"general": "général", "code": "code", "reasoning": "raisonnement", "vision": "vision"}
MIN_TPS = 2.0  # en dessous, un modèle n'est pas utilisable en pratique sur cette machine


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _hw(state: dict) -> dict:
    hw = state.get("hardware") or {}
    return {**hw, "gpus": []} if (state.get("engine") or {}).get("backend") == "cpu" else hw


INCONNU_MAX = 45.0    # fichier apporté par la personne : sa taille ne dit ni son âge, ni sa langue, ni son entraînement


def _quality(entry: dict) -> float:
    cat = by_id(entry["id"]) if entry.get("catalog") else None
    q = float((cat or entry.get("meta") or {}).get("quality") or 40)
    return min(q, INCONNU_MAX) if entry.get("source") == "local" and not cat else q


def _declared(entry: dict) -> list:
    """Rôles de spécialiste déclarés : catalogue, ou rôles choisis (ou déduits à l'installation depuis Hugging Face)."""
    cat = by_id(entry["id"]) if entry.get("catalog") else None
    return entry.get("roles") or (cat or {}).get("roles") or []


def bench_score(state: dict, mid: str) -> tuple[int, int] | None:
    """(tâches réussies après un retour, tâches) au banc de fiabilité, s'il a été passé."""
    b = (state.get("bench") or {}).get(mid) or {}
    n = int(b.get("n") or 0)
    return (round((b.get("pass2") or 0) * n / 100), n) if n else None


def metrics(state: dict, entry: dict) -> dict | None:
    """Vitesse (mesurée sinon estimée pour CE matériel), chargement, débordement ; None si le modèle ne tient pas.
    Modèle distant : mesure légère côté client (providers.measure), jamais de plan de l'optimiseur ni de chargement."""
    if entry.get("remote"):
        from .providers import metrics as remote_metrics
        return remote_metrics(state, entry)
    p = (state.get("plans") or {}).get(entry["id"])
    if not p:
        from .models import as_candidate
        hw = _hw(state)
        if not hw:
            return None
        try:
            p = make_plan(hw, goal=state.get("goal", "balanced"), models=[as_candidate(entry)])
        except (KeyError, TypeError, ValueError):
            return None
        if p.get("error"):
            return None
    tg = (p.get("measured") or {}).get("tg")
    pp = (p.get("measured") or {}).get("pp") or (p.get("estimates") or {}).get("pp")
    tps = tg or (p.get("estimates") or {}).get("tps") or 0
    if tps < MIN_TPS:
        return None
    return {"tps": float(tps), "measured": bool(tg), "loadS": p.get("loadS"), "spill": bool(p.get("unifiedMemory")),
            "ttft": round(PROMPT_TOKENS / pp, 1) if pp else None}


# Délai avant le premier mot : une requête type (consignes + outils + historique) fait ~3 000 tokens à lire.
# Au-delà de ~2 s d'attente, la conversation paraît lente, quelle que soit la vitesse d'écriture ensuite.
PROMPT_TOKENS = 3000
TTFT_OK_S = 2.0


def score(state: dict, entry: dict, role: str, m: dict, quick: float) -> float:
    goal = GOALS.get(state.get("goal"), GOALS["balanced"])
    s = _quality(entry) + 10 * _clamp(math.log2(m["tps"] / goal["minTps"]), -3, 1) - (15 if m["tps"] < goal["minTps"] else 0)
    if m.get("loadS"):
        s -= 3 * _clamp(math.log2(m["loadS"] / quick), 0, 3)
    b = bench_score(state, entry["id"])
    if b:
        ok, n = b
        s += 60 * (ok / n - 0.75) * n / (n + 4)
    if m.get("spill"):
        s -= 15
    if m.get("ttft") and role == "general":  # discussion et voix : la réactivité compte ; code/raisonnement : la qualité prime
        s -= 12 * _clamp(math.log2(m["ttft"] / TTFT_OK_S), 0, 3)  # attendre ~6 s à chaque message se ressent vraiment
    if role != "general" and role in _declared(entry):
        s += 5
    if role == "general" and "general" not in roles(entry):  # un spécialiste peut discuter, mais un généraliste passe avant
        s -= 6
    return s


def _why(state: dict, entry: dict, role: str, m: dict, quick: float, best_quality: bool, alone: bool) -> str:
    parts = [f"serveur distant {entry.get('providerName') or ''}".strip()] if m.get("remote") else []
    if role != "general" and role in _declared(entry):
        parts.append(f"spécialiste {ROLE_LABEL[role]}")
    if m.get("loadS"):
        parts.append(f"rapide à charger ({m['loadS']:.0f} s)" if m["loadS"] <= quick else f"chargement {m['loadS']:.0f} s")
    parts.append(f"{m['tps']:.0f} tok/s" if m["measured"] else f"~{m['tps']:.0f} tok/s estimés")
    if m.get("ttft") and role == "general":
        parts.append(f"répond en ~{m['ttft']:.0f} s" if m["ttft"] >= 1.5 else "répond aussitôt")
    b = bench_score(state, entry["id"])
    if b:
        parts.append(f"{b[0]}/{b[1]} au banc")
    if best_quality and not alone:
        parts.append("le plus capable de ceux qui tiennent sur cette machine")
    if m.get("spill"):
        parts.append("déborde en mémoire partagée")
    if alone:
        parts.append("seul modèle adapté installé")
    return "choisi pour : " + ", ".join(parts)


def compute(state: dict) -> dict:
    """Choix automatique, sans tenir compte des choix manuels : {"default": {...}, "roles": {rôle: {...}}}."""
    from .providers import d_office, entries, evite
    # modèles de cette machine et modèles distants permis au choix automatique par l'administrateur
    installed = list(state.get("models") or []) + [e for e in entries(state, auto=True) if d_office(state, e) and not evite(state, e)]
    load_s = {k: p.get("loadS") for k, p in (state.get("plans") or {}).items() if any(m["id"] == k for m in installed)}
    quick = quick_load_s(load_s)
    usable = [(e, m) for e in installed for m in [metrics(state, e)] if m]
    out: dict = {"roles": {}}

    def pick(role: str, pool: list) -> dict | None:
        if not pool:
            return None
        ranked = sorted(pool, key=lambda em: -score(state, em[0], role, em[1], quick))
        e, m = ranked[0]
        top_q = max(_quality(x) for x, _ in pool)
        return {"id": e["id"], "name": e.get("name", e["id"]), "manual": False,
                "score": round(score(state, e, role, m, quick), 1),
                "why": _why(state, e, role, m, quick, _quality(e) >= top_q, len(pool) == 1)}

    general = pick("general", usable)  # tout modèle sait discuter : le choix se fait sur la qualité ET la réactivité
    out["default"] = general
    for role in ROLES:
        c = pick(role, [em for em in usable if role in roles(em[0])])
        if c is None and role != "vision" and general:
            c = {**general, "why": f"aucun modèle {ROLE_LABEL[role]} installé : modèle par défaut", "fallback": True}
        if c:
            out["roles"][role] = c
    out["quickLoadS"] = quick
    return out


def apply(state: dict) -> dict:
    """Met à jour state["choice"] (et state["active"] si le modèle par défaut est automatique). Choix manuels conservés."""
    from .providers import all_models
    ids = {m["id"] for m in all_models(state)}
    new = compute(state)
    old = state.get("choice") or {}
    keep = lambda c: bool(c and c.get("manual") and c.get("id") in ids)  # noqa: E731
    ch = {"default": old.get("default") if keep(old.get("default")) else new.get("default"),
          "roles": {r: (old.get("roles") or {}).get(r) if keep((old.get("roles") or {}).get(r)) else new["roles"].get(r) for r in ROLES},
          "quickLoadS": new["quickLoadS"], "date": time.time()}
    ch["roles"] = {r: c for r, c in ch["roles"].items() if c}
    state["choice"] = ch
    if ch.get("default"):
        state["active"] = ch["default"]["id"]
    return ch


def set_manual(state: dict, slot: str, mid: str | None) -> dict:
    """Impose un modèle (slot = "default" ou un rôle) ; mid=None rend le choix à l'automatique."""
    if slot != "default" and slot not in ROLES:
        raise ValueError(f"rôle inconnu : {slot}")
    ch = state.setdefault("choice", {"roles": {}})
    ch.setdefault("roles", {})
    if mid is None:
        if slot == "default":
            ch.pop("default", None)
        else:
            ch["roles"].pop(slot, None)
        return apply(state)
    from .providers import all_models
    e = next((m for m in all_models(state) if m["id"] == mid), None)
    if not e:
        raise ValueError("modèle non installé")
    c = {"id": mid, "name": e.get("name", mid), "manual": True, "why": "choisi par toi"}
    if slot == "default":
        ch["default"] = c
    else:
        ch["roles"][slot] = c
    return apply(state)


def startup_model(state: dict) -> str | None:
    """Modèle à charger au démarrage : le choix manuel s'il existe, sinon le dernier modèle utilisé."""
    d = (state.get("choice") or {}).get("default") or {}
    from .providers import all_models
    if d.get("manual") and any(m["id"] == d.get("id") for m in all_models(state)):
        return d["id"]
    return state.get("active")


def preferred(state: dict) -> dict:
    """{rôle: {"id", "manual"}} pour le routeur."""
    return {r: {"id": c["id"], "manual": bool(c.get("manual"))}
            for r, c in ((state.get("choice") or {}).get("roles") or {}).items() if c and not c.get("fallback")}


def public(state: dict) -> dict:
    ch = state.get("choice") or {}
    slim = lambda c: c and {k: c.get(k) for k in ("id", "name", "why", "manual")}  # noqa: E731
    load_s = {k: p.get("loadS") for k, p in (state.get("plans") or {}).items()}
    return {"default": slim(ch.get("default")), "roles": {r: slim(c) for r, c in (ch.get("roles") or {}).items()},
            "quickLoadS": round(quick_load_s(load_s), 1), "date": ch.get("date")}
