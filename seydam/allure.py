"""Allure de la machine : chaque demande est dosée d'après la vitesse réelle du modèle local, apprise au fil des réponses.

Une machine rapide ne change rien. Une machine lente reçoit moins de texte d'un coup (les passages utiles d'un document au lieu du
document entier), une consigne de travail par petites étapes, et des délais assez longs pour finir : rien n'est coupé parce que
la machine est lente. Les échanges déjà lus restent en mémoire du moteur : l'historique n'est donc jamais réduit pour aller plus vite.
"""
from __future__ import annotations

import json
import threading

from .config import P

LECTURE_S = {False: 30, True: 60}      # secondes de lecture acceptées pour un seul document : conversation, projet
PLANCHER = 6000                        # caractères : en dessous, un document ne dit plus rien d'utile
ANNONCE_S = 12                         # attente annoncée à la personne
CAR = 3.0                              # caractères par jeton (prudent, comme contexte.py)
CONSIGNE = {
    "lente": "Cet ordinateur est lent : va droit au but, l'essentiel d'abord, sans répéter la question ni recopier ce qui existe déjà. "
             "Pour un gros travail, avance par petites étapes complètes : un fichier à la fois, des modifications ciblées plutôt qu'une réécriture, "
             "seulement les passages utiles à lire. Ne sacrifie jamais la justesse, et dis ce qui reste à faire si tu ne finis pas tout.",
    "moyenne": "Pour un gros travail, avance par étapes complètes : un fichier à la fois, des modifications ciblées plutôt qu'une réécriture entière.",
}
_verrou = threading.Lock()
_vues: dict | None = None
_lus: dict[str, tuple[str, int]] = {}  # conversation → (modèle, caractères déjà lus par le moteur)


def _fichier():
    return P.home / "vitesses.json"


def _toutes() -> dict:
    global _vues
    if _vues is None:
        try:
            v = json.loads(_fichier().read_text(encoding="utf-8"))
            _vues = v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            _vues = {}
    return _vues


def noter(mid: str | None, tm: dict | None) -> None:
    """Vitesses de la réponse qui vient de finir. Trop courtes, elles ne veulent rien dire : ignorées."""
    if not mid or not tm:
        return
    neuf = {}
    if (tm.get("prompt_n") or 0) >= 256 and tm.get("prompt_per_second"):
        neuf["pp"] = float(tm["prompt_per_second"])
    if (tm.get("predicted_n") or 0) >= 32 and tm.get("predicted_per_second"):
        neuf["tg"] = float(tm["predicted_per_second"])
    if not neuf:
        return
    with _verrou:
        v = _toutes()
        a = v.get(mid) or {}
        v[mid] = {**a, **{k: round(x if not a.get(k) else 0.7 * a[k] + 0.3 * x, 1) for k, x in neuf.items()}}
        try:
            f = _fichier()
            t = f.with_suffix(".tmp")
            t.write_text(json.dumps(v), encoding="utf-8")
            t.replace(f)
        except OSError:
            pass  # pas de quoi gêner une réponse : la mesure reste en mémoire


def vitesses(state: dict, mid: str | None) -> dict:
    """pp (lecture) et tg (écriture) en jetons par seconde : vues en vrai, sinon mesurées par l'optimiseur, sinon estimées."""
    vu = _toutes().get(mid) or {}
    p = (state.get("plans") or {}).get(mid) or {}
    m, e = p.get("measured") or {}, p.get("estimates") or {}
    return {"pp": vu.get("pp") or m.get("pp") or e.get("pp"), "tg": vu.get("tg") or m.get("tg") or e.get("tps"), "vu": bool(vu)}


def de(state: dict, runtime: dict, projet: bool = False) -> dict:
    """Dosage pour cette demande. `morceau` : caractères au plus pour un document ; `outil` : pour un résultat d'outil."""
    entier = {"niveau": "vive", "pp": None, "tg": None, "morceau": 60000, "outil": 12000, "consigne": ""}
    if runtime.get("remote"):
        return entier  # la vitesse d'un fournisseur ne dépend pas de cette machine
    v = vitesses(state, runtime.get("model"))
    pp, tg = v["pp"], v["tg"]
    niveau = "lente" if (tg and tg < 8) or (pp and pp < 120) else "moyenne" if (tg and tg < 18) or (pp and pp < 350) else "vive"
    r = {**entier, "niveau": niveau, "pp": pp, "tg": tg}
    if pp and niveau != "vive":
        r["morceau"] = int(min(60000, max(PLANCHER, pp * LECTURE_S[bool(projet)] * CAR)))
        r["outil"] = int(min(12000, max(4000, pp * 15 * CAR)))
    if niveau == "lente" or projet:
        r["consigne"] = CONSIGNE.get(niveau, "")
    return r


def patience(a: dict, caracteres: int, defaut: float = 600) -> float:
    """Silence accepté du moteur : le temps de tout lire, largement compté. Une lecture lente n'est pas une panne."""
    return min(max(defaut, caracteres / CAR / a["pp"] * 2 + 120), 7200) if a.get("pp") else defaut


def facteur(a: dict) -> float:
    """Par combien allonger la durée laissée à un travail prévu pour une machine courante (25 jetons par seconde)."""
    return min(max(1.0, 25 / a["tg"]), 6.0) if a.get("tg") else 1.0


def attente(a: dict, conv_id: str | None, mid: str | None, caracteres: int) -> int:
    """Secondes de lecture avant le premier mot, si elles méritent d'être annoncées ; 0 sinon. Ce que le moteur vient de lire
    pour cette conversation ne compte pas."""
    avant = _lus.get(conv_id or "")
    if conv_id:
        if len(_lus) > 200:
            _lus.clear()
        _lus[conv_id] = (mid or "", caracteres)
    if not a.get("pp"):
        return 0
    neuf = caracteres - (avant[1] if avant and avant[0] == mid and avant[1] <= caracteres else 0)
    s = neuf / CAR / a["pp"]
    return round(s / 5) * 5 if s >= ANNONCE_S else 0
