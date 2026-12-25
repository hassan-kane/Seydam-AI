"""Examen de fin de cours : des questions neuves sur chaque leçon, corrigées par Seydam, puis le cours entre dans les notions acquises.

Un cours est acquis quand TOUTES ses notions (une par leçon) ont été validées à l'examen. Résultat d'au moins 60 % : l'essai suivant,
un rattrapage, ne porte que sur ce qui a manqué. En dessous, tout l'examen est à repasser.

Contre la triche, tout ce qui peut l'être est tenu par le serveur, pas par la page :
- les questions sont neuves à chaque essai (ni celles des leçons, ni celles des essais précédents), dans un ordre tiré au sort ;
- la page ne reçoit qu'une question à la fois, sans retour en arrière, et jamais la réponse ni le verdict avant la fin ;
- chaque question a son temps, compté ici ; une réponse en retard ne compte pas ;
- pendant l'examen, Seydam ne répond à aucune question de ce compte, sur aucun appareil ;
- la page signale les sorties (autre onglet, autre fenêtre) : à la troisième, l'essai s'arrête.
Un deuxième appareil ou une autre personne ne se détectent pas : Seydam le dit, et ne filme ni n'enregistre personne.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import threading
import time
import uuid

from . import cours
from .config import P

QUESTIONS_MAX = 60
PETIT_COURS = 12             # jusque-là, deux questions par leçon
SORTIES_MAX = 3
ATTENTE_S = 600              # entre deux essais
SEUIL_RATTRAPAGE = 60        # en %
MARGE_S = 5                  # le temps que la réponse arrive
TEMPS = {"choix": 90, "calcul": 240, "code": 600, "lire": 60, "parler": 120}      # les deux derniers : épreuve orale (oral.py)
_verrou = threading.RLock()
_PREPARE: dict[str, asyncio.Task] = {}


class ExamenError(cours.CoursError):
    pass


# ── Rangement ─────────────────────────────────────────────────────────────────
def _fichier(cid: str):
    if not re.fullmatch(r"[\w-]{1,64}", cid or ""):
        raise ExamenError("Ce cours n'existe pas.")
    return P.home / "examens" / f"{cid}.json"


def _lire_json(f, defaut):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


def _ecrire_json(f, d) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    neuf = f.with_suffix(f".{uuid.uuid4().hex[:6]}.neuf")
    neuf.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    neuf.replace(f)


def lire(cid: str) -> dict:
    return _lire_json(_fichier(cid), {"actuel": None, "essais": [], "validees": [], "posees": []})


def _ecrire(cid: str, d: dict) -> None:
    _ecrire_json(_fichier(cid), d)


def supprimer(cid: str) -> None:
    t = _PREPARE.pop(cid, None)
    if t:
        t.cancel()
    try:
        _fichier(cid).unlink(missing_ok=True)
    except ExamenError:
        pass


# ── Notions acquises (profil de la personne) ──────────────────────────────────
def _profil():
    return P.home / "acquis.json"


def acquis(uid: str | None) -> list[dict]:
    return sorted(_lire_json(_profil(), {}).get(uid or "local", []), key=lambda x: -x["date"])


def noter_oral(uid: str | None, aid: str, date: float) -> None:
    with _verrou:
        d = _lire_json(_profil(), {})
        for x in d.get(uid or "local", []):
            if x["id"] == aid:
                x["oral"] = date
        _ecrire_json(_profil(), d)


def _ajouter_acquis(uid: str | None, a: dict) -> None:
    with _verrou:
        d = _lire_json(_profil(), {})
        l = d.setdefault(uid or "local", [])
        l[:] = [x for x in l if x["id"] != a["id"]] + [a]
        _ecrire_json(_profil(), d)


def oublier_acquis(uid: str | None, aid: str) -> None:
    with _verrou:
        d = _lire_json(_profil(), {})
        d[uid or "local"] = [x for x in d.get(uid or "local", []) if x["id"] != aid]
        _ecrire_json(_profil(), d)


def pour_modele(uid: str | None) -> str:
    """Ce que la personne a validé : le modèle s'appuie dessus au lieu de tout réexpliquer."""
    l = acquis(uid)[:12]
    return ("[Notions acquises, validées par un examen de Seydam] " + " ; ".join(f"{x['matiere']} (niveau {x['niveau']}{', oral compris' if x.get('oral') else ''})" for x in l) + ".") if l else ""


# ── Préparation ───────────────────────────────────────────────────────────────
def a_couvrir(c: dict, d: dict) -> tuple[list[str], int]:
    """(leçons à vérifier cette fois, questions par leçon)."""
    toutes = [n for n, _l in cours._lecons(c)]
    dernier = d["essais"][-1] if d["essais"] else None
    if dernier and dernier["score"] >= SEUIL_RATTRAPAGE:
        toutes = [n for n in toutes if n not in d["validees"]]
    return toutes[:QUESTIONS_MAX], 2 if len(toutes) <= PETIT_COURS else 1


def verifier_ouverture(cid: str, a_l_oral: bool = False) -> tuple[dict, dict]:
    from . import oral
    c, d = cours.lire(cid), lire(cid)
    if not c:
        raise ExamenError("Ce cours n'existe pas.")
    v = cours.vue(c)
    if not a_l_oral and v["faites"] < v["total"]:
        raise ExamenError("Termine d'abord toutes les leçons du cours.")
    if a_l_oral:
        oral.verifier_ouverture(c, d)
    elif d.get("reussi"):
        raise ExamenError("Tu as déjà réussi cet examen.")
    if (d["actuel"] or {}).get("etat") in ("prepare", "pret", "encours") and (cid in _PREPARE or d["actuel"]["etat"] != "prepare"):
        raise ExamenError("Un examen est déjà ouvert pour ce cours.")
    if not a_l_oral and d["essais"] and time.time() < d["essais"][-1]["fin"] + ATTENTE_S:
        raise ExamenError("Relis d'abord ce qui est à revoir : le prochain essai s'ouvre dix minutes après le dernier.")
    return c, d


def _consigne(c: dict, titre: str, texte: str, deja: list[str], rang: int) -> str:
    base = cours._consigne_exo(c, texte, [], 2)
    return base.replace("Tu prépares UN exercice interactif sur la leçon ci-dessous.", "Tu prépares UNE question d'examen final sur la leçon ci-dessous.").replace(
        "\n\n[Leçon]\n", f"\nLa question vérifie que la notion « {titre} » est comprise, pas apprise par cœur : prends une situation nouvelle, absente de la leçon, avec d'autres valeurs. "
        "Ne donne aucun indice dans l'énoncé. Pour choice, les mauvaises réponses sont des erreurs que l'on fait vraiment, aussi longues et précises que la bonne. "
        "Pour code, seulement dans le langage de la leçon ; s'il n'est pas dans la liste, fais lire un court extrait et demande ce qu'il affiche. "
        "Pour calculation, refais le calcul pas à pas avant d'écrire answer."
        + (" Interroge un autre aspect que la question précédente." if rang else "")
        + ("\nQuestions déjà posées, à ne pas refaire : " + " ; ".join(x[:140] for x in deja[-8:]) if deja else "") + "\n\n[Leçon]\n", 1)


async def _preparer(cid: str, runtime: dict, textes: dict[str, str]) -> None:
    c, d = cours.lire(cid), lire(cid)
    lecons, par = a_couvrir(c, d)
    titres = {n: l["titre"] for n, l in cours._lecons(c)}
    questions, vides = [], []
    try:
        for n in lecons:
            faites = 0
            for k in range(par + 2):   # deux essais de plus si rien de fiable n'est sorti
                if k >= par and faites:
                    break
                deja = [e["enonce"] for e in cours._exos(c, n)] + [x["t"] for x in d["posees"] if x["n"] == n] + [q["enonce"] for q in questions if q["lecon"] == n]
                dit = _consigne(c, titres[n], textes.get(n) or titres[n], deja, k) + cours._consigne_langue(c, n)
                e, _why = await cours.fabriquer(cid, runtime, dit, n, "choice" if cours.langue_apprise(c) else None)
                if not e:   # le plus sûr pour un petit modèle : une question à choix
                    e, _why = await cours.fabriquer(cid, runtime, dit + "\n\nPour cette question, kind est obligatoirement \"choice\".", n, "choice")
                if e and e["enonce"] not in deja:
                    if e["genre"] == "choix":   # ordre des réponses tiré au sort : la bonne est souvent proposée en premier
                        bonne = e["choix"][e["bonne"]]
                        random.SystemRandom().shuffle(e["choix"])
                        e["bonne"] = e["choix"].index(bonne)
                    questions.append(e)
                    faites += 1
                with _verrou:
                    x = lire(cid)
                    if (x["actuel"] or {}).get("etat") != "prepare":
                        return   # abandonné entre-temps
                    x["actuel"]["faites"] = x["actuel"].get("faites", 0) + (k < par)
                    _ecrire(cid, x)
            if not faites:
                vides.append(n)
        with _verrou:
            x = lire(cid)
            if (x["actuel"] or {}).get("etat") != "prepare":
                return
            if vides:   # toutes les notions doivent être vérifiées : un examen à trous ne prouverait rien
                x["actuel"] = {"etat": "echec", "manquent": [titres[n] for n in vides]}
            else:
                random.SystemRandom().shuffle(questions)
                x["actuel"].update(etat="pret", questions=questions)
                x["posees"] = (x["posees"] + [{"n": q["lecon"], "t": q["enonce"][:300]} for q in questions])[-400:]
            _ecrire(cid, x)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - modèle injoignable, moteur arrêté : l'écran propose de recommencer
        with _verrou:
            x = lire(cid)
            if (x["actuel"] or {}).get("etat") == "prepare":
                x["actuel"] = {"etat": "echec", "manquent": []}
                _ecrire(cid, x)
    finally:
        _PREPARE.pop(cid, None)


def lancer(cid: str, uid: str | None, runtime: dict, textes: dict[str, str], a_l_oral: bool = False) -> None:
    from . import oral
    with _verrou:
        c, d = verifier_ouverture(cid, a_l_oral)
        lecons, par = a_couvrir(c, d)
        d["actuel"] = {"etat": "prepare", "uid": uid, "faites": 0, "total": len(lecons) * par, "rattrapage": len(lecons) < len(list(cours._lecons(c)))}
        if a_l_oral:
            d["actuel"] = {"etat": "prepare", "uid": uid, "faites": 0, "total": 1, "oral": True}
        _ecrire(cid, d)
    _PREPARE[cid] = asyncio.get_running_loop().create_task(oral.preparer(cid, runtime) if a_l_oral else _preparer(cid, runtime, textes))


# ── Passage ───────────────────────────────────────────────────────────────────
_EN_COURS: dict[str, tuple[str, float]] = {}      # compte → (cours, fin au plus tard) : Seydam ne répond pas pendant ce temps


def occupe(uid: str | None) -> bool:
    """Ce compte passe un examen en ce moment."""
    x = _EN_COURS.get(uid or "local")
    if not x or time.time() > x[1]:
        _EN_COURS.pop(uid or "local", None)
        return False
    a = lire(x[0])["actuel"] or {}
    if a.get("etat") == "encours":
        with _verrou:
            _avancer(x[0])
        a = lire(x[0])["actuel"] or {}
    return a.get("etat") == "encours"


def _duree(a: dict, q: dict) -> float:
    return TEMPS[q["genre"]] * (2 if a.get("plus") else 1)


def _avancer(cid: str) -> dict:
    """Passe les questions dont le temps est écoulé, même si la page a été fermée ; termine l'examen à la dernière."""
    d = lire(cid)
    a = d["actuel"]
    if not a or a["etat"] != "encours":
        return d
    if a.get("recu", 0) > time.time() - 90:      # une réponse parlée est en cours de transcription : son temps ne compte pas
        return d
    change = a.pop("recu", None) is not None
    while a["i"] < len(a["questions"]) and time.time() > a["debut"] + _duree(a, a["questions"][a["i"]]) + MARGE_S:
        a["debut"] += _duree(a, a["questions"][a["i"]]) + MARGE_S
        a["reponses"].append(None)
        a["i"] += 1
        change = True
    if a["i"] >= len(a["questions"]):
        a["etat"] = "correction"
        change = True
    if change:
        _ecrire(cid, d)
    return d


def commencer(cid: str, uid: str | None, plus: bool) -> None:
    with _verrou:
        d = lire(cid)
        a = d["actuel"]
        if not a or a["etat"] != "pret":
            raise ExamenError("L'examen n'est pas prêt.")
        if occupe(uid):
            raise ExamenError("Tu passes déjà un examen.")
        a.update(etat="encours", i=0, reponses=[], debut=time.time(), commence=time.time(), sorties=0, plus=bool(plus))
        _ecrire(cid, d)
        _EN_COURS[uid or "local"] = (cid, time.time() + sum(_duree(a, q) + MARGE_S for q in a["questions"]))


def repondre(cid: str, qid: str, reponse) -> str | None:
    """Enregistre la réponse et passe à la suivante. « illisible » : la personne peut la réécrire, sans rien apprendre d'autre."""
    with _verrou:
        d = _avancer(cid)
        a = d["actuel"]
        if not a or a["etat"] != "encours" or a["questions"][a["i"]]["id"] != qid:
            return "retard"
        q = a["questions"][a["i"]]
        if a.get("oral"):
            if a.get("recu"):
                raise ExamenError("Seydam écoute déjà ta réponse.")
            reponse = None       # à l'oral, seul le son répond (oral.repondre) ; la page ne peut que passer
    if q["genre"] == "calcul" and str(reponse or "").strip() and cours._juger_calcul(str(reponse), q["attendu"], q["tolerance"]) is None:
        return "illisible"
    with _verrou:
        d = lire(cid)
        a = d["actuel"]
        if a["etat"] != "encours" or a["questions"][a["i"]]["id"] != qid:
            return "retard"
        a["reponses"].append(reponse if isinstance(reponse, int) and not isinstance(reponse, bool) else str(reponse)[:20_000] if reponse is not None else None)
        a["i"] += 1
        a["debut"] = time.time()
        if a["i"] >= len(a["questions"]):
            a["etat"] = "correction"
        _ecrire(cid, d)
    return None


def sortie(cid: str) -> None:
    """La personne a quitté la page. À la troisième fois, l'essai s'arrête et ne valide rien."""
    with _verrou:
        d = _avancer(cid)
        a = d["actuel"]
        if a and a["etat"] == "encours":
            a["sorties"] += 1
            if a["sorties"] >= SORTIES_MAX:
                a["etat"], a["arret"] = "correction", "sorties"
            _ecrire(cid, d)


def abandonner(cid: str) -> None:
    with _verrou:
        d = _avancer(cid)
        a = d["actuel"]
        if not a:
            return
        if a["etat"] == "encours":
            a["etat"], a["arret"] = "correction", "abandon"
        elif a["etat"] in ("prepare", "pret", "echec"):
            d["actuel"] = None
        _ecrire(cid, d)
    t = _PREPARE.pop(cid, None)
    if t:
        t.cancel()


def liberer(cid: str, uid: str | None) -> None:
    if _EN_COURS.get(uid or "local", ("",))[0] == cid:
        _EN_COURS.pop(uid or "local", None)


# ── Correction ────────────────────────────────────────────────────────────────
def _juste(q: dict, rep) -> bool:
    if rep is None or rep == "":
        return False
    if q["genre"] == "choix":
        return rep == q["bonne"]
    if q["genre"] == "calcul":
        return bool(cours._juger_calcul(str(rep), q["attendu"], q["tolerance"]))
    return cours._juger_code(q, str(rep))[0]


def corriger(cid: str, uid: str | None) -> None:
    """Corrige l'essai fini, met à jour les notions validées et, si toutes le sont, le profil."""
    with _verrou:   # une seule correction à la fois, même si deux pages la demandent
        d = _avancer(cid)
        a, c = d["actuel"], cours.lire(cid)
        if not a or a["etat"] != "correction" or a.get("oral") or not c:
            return
        reps = a["reponses"] + [None] * (len(a["questions"]) - len(a["reponses"]))
        lignes = [{"lecon": q["lecon"], "titre": q["titre"], "enonce": q["enonce"], "genre": q["genre"], "langue": q.get("langue"), "juste": _juste(q, r),
                   "donnee": q["choix"][r] if q["genre"] == "choix" and isinstance(r, int) and 0 <= r < len(q["choix"]) else None if r is None else str(r),
                   "solution": cours.solution(q), "reponse": q.get("attendu") if q["genre"] == "calcul" else None} for q, r in zip(a["questions"], reps)]
        titres = {n: l["titre"] for n, l in cours._lecons(c)}
        vues = list(dict.fromkeys(x["lecon"] for x in lignes))
        ok = [] if a.get("arret") else [n for n in vues if all(x["juste"] for x in lignes if x["lecon"] == n)]
        if not a.get("rattrapage"):
            d["validees"] = []
        d["validees"] = [n for n in titres if n in {*d["validees"], *ok}]
        essai = {"fin": time.time(), "duree": round(time.time() - a["commence"]), "score": round(100 * len(d["validees"]) / max(len(titres), 1)), "justes": sum(x["juste"] for x in lignes),
                 "total": len(lignes), "rattrapage": bool(a.get("rattrapage")), "sorties": a["sorties"], "plus": a["plus"], "arret": a.get("arret"),
                 "aRevoir": [{"n": n, "titre": t} for n, t in titres.items() if n not in d["validees"]], "lignes": lignes}
        if a.get("arret"):   # essai interrompu : les bonnes réponses ne sont pas montrées
            essai["lignes"] = []
        for x in d["essais"]:
            x["lignes"] = []
        d["essais"] = (d["essais"] + [essai])[-20:]
        d["reussi"] = not essai["aRevoir"]
        d["actuel"] = None
        _ecrire(cid, d)
        liberer(cid, uid)
        if d["reussi"]:
            _ajouter_acquis(uid, {"id": cid, "matiere": c["matiere"], "niveau": c["niveau"], "date": essai["fin"], "essais": len(d["essais"]),
                                  "sorties": essai["sorties"], "plus": essai["plus"], "notions": list(titres.values())})


def joindre(cid: str, v: dict) -> dict:
    """Le cours pour l'écran, avec l'état de son examen."""
    with _verrou:
        d = _avancer(cid)
    return {**v, "examen": {"ouvert": v["faites"] >= v["total"], "reussi": bool(d.get("reussi")), "etat": (d["actuel"] or {}).get("etat"), "oral": bool((d.get("oral") or {}).get("reussi"))}}


# ── Ce que la page reçoit ─────────────────────────────────────────────────────
def etat(cid: str) -> dict:
    """Jamais la réponse, ni les autres questions."""
    from . import oral
    with _verrou:
        d = _avancer(cid)
        a, c = d["actuel"], cours.lire(cid)
        if a and a["etat"] == "prepare" and cid not in _PREPARE:   # Seydam a redémarré pendant la préparation
            a = d["actuel"] = {"etat": "echec", "manquent": [], "oral": bool(a.get("oral"))}
            _ecrire(cid, d)
        elif a and a["etat"] == "encours" and (a.get("uid") or "local") not in _EN_COURS:   # … ou pendant l'examen
            _EN_COURS[a.get("uid") or "local"] = (cid, time.time() + sum(_duree(a, q) + MARGE_S for q in a["questions"][a["i"]:]))
    v = cours.vue(c)
    lecons, par = a_couvrir(c, d)
    der = d["essais"][-1] if d["essais"] else None
    out = {"ouvert": v["faites"] >= v["total"], "restent": v["total"] - v["faites"], "reussi": bool(d.get("reussi")), "dernier": der, "nbEssais": len(d["essais"]),
           "prochain": der and not d.get("reussi") and max(0, round(der["fin"] + ATTENTE_S - time.time())) or 0, "sortiesMax": SORTIES_MAX,
           "notions": len(lecons), "questions": len(lecons) * par, "rattrapage": len(lecons) < v["total"], "etat": a["etat"] if a else None, "oral": oral.etat(c, d)}
    if a and a["etat"] == "prepare":
        out.update(faites=a["faites"], total=a["total"])
    elif a and a["etat"] == "pret":
        out.update(total=len(a["questions"]), minutes=round(sum(TEMPS[q["genre"]] for q in a["questions"]) / 60))
    elif a and a["etat"] == "echec":
        out["manquent"] = a.get("manquent") or []
    elif a and a["etat"] == "encours":
        q = a["questions"][a["i"]]
        out.update(i=a["i"], total=len(a["questions"]), sorties=a["sorties"], reste=max(0, round(a["debut"] + _duree(a, q) - time.time())), duree=round(_duree(a, q)),
                   question={k: q.get(k) for k in ("id", "genre", "enonce", "choix", "langue", "depart")})
    return out
