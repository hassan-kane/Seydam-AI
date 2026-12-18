"""Sentinelle — surveillance facultative : mêmes lectures que l'analyse, relancées à intervalle régulier tant que Seydam tourne.

Désactivée par défaut. L'activer vaut accord pour relire exactement les catégories de la dernière analyse ; la liste est
gardée et ne grandit pas toute seule. La surveillance ne corrige jamais rien : elle signale.

Une alerte ne part que pour du nouveau : un point à corriger absent de l'analyse précédente, ou un port, un compte
administrateur, un programme au démarrage ou un partage jamais vu. Les programmes qui ouvrent et ferment leurs ports tous les
jours ne préviennent donc qu'une fois. Les ports dynamiques (49152 et plus) sont ignorés : le système les change à chaque
démarrage.
"""
from __future__ import annotations

import json
import threading
import time

from .. import fichiers
from . import centre, rapport

HEURES = (6, 24, 168)
RAPPORTS_AUTO = 30           # rapports automatiques gardés (les analyses lancées à la main ne sont jamais supprimées ici)
PORT_DYNAMIQUE = 49152
DEFAUT = {"actif": False, "heures": 24, "categories": [], "connus": {}, "vues": 0.0, "erreur": None, "essai": 0.0}
# champ de la comparaison → (texte de l'alerte, catégorie, niveau)
NOUVEAUTES = {"nouveauxPorts": ("alerte.port", "reseau", "attention"), "nouveauxAdmins": ("alerte.admin", "comptes", "critique"),
              "nouveauxDemarrage": ("alerte.demarrage", "demarrage", "attention"), "nouveauxPartages": ("alerte.partage", "partages", "attention")}
_LOCK = threading.RLock()


def _fichier():
    return rapport.dossier() / "surveillance.json"


def lire() -> dict:
    try:
        d = fichiers.lire_json(_fichier())
    except (OSError, fichiers.FichierAbime):
        d = None   # fichier absent ou perdu : désactivée, l'accord est à redonner
    return {**DEFAUT, **(d if isinstance(d, dict) else {})}


def modifier(**champs) -> dict:
    with _LOCK:
        d = {**lire(), **champs}
        fichiers.ecrire(_fichier(), json.dumps(d, ensure_ascii=False))
        return d


def _presents(rap: dict) -> dict[str, set[str]]:
    """Ce qui existe dans un rapport, par type de nouveauté."""
    ports = {f"{e['proto']}/{e['port']}" for p in rap.get("programmes") or [] for e in p["ecoute"] if (e["port"] or 0) < PORT_DYNAMIQUE}
    x = {"nouveauxPorts": ports}
    for k, cat, champ in (("nouveauxAdmins", "comptes", "admins"), ("nouveauxDemarrage", "demarrage", "elements"), ("nouveauxPartages", "partages", "partages")):
        d = (rap.get("donnees") or {}).get(cat) or {}
        x[k] = {str(e["nom"]) for e in d.get(champ) or [] if e.get("nom")} if d.get("etat") in ("ok", "partiel") else set()
    return x


def activer(rap: dict, heures: int) -> dict:
    return modifier(actif=True, heures=heures, categories=list(rap["categories"]), erreur=None, vues=time.time(),
                    connus={k: sorted(v) for k, v in _presents(rap).items()})


def due(dernier: dict | None, maintenant: float | None = None) -> bool:
    d, now = lire(), maintenant or time.time()
    if not d["actif"] or not d["categories"]:
        return False
    if d["erreur"] and now - d["essai"] < 3600:   # échec récent : on ne martèle pas la machine
        return False
    return not dernier or now - dernier["t"] >= d["heures"] * 3600


def examiner(rap: dict, prec: dict | None, machine: dict) -> list[dict]:
    """Alertes d'une analyse automatique, inscrites au journal."""
    d, presents, out = lire(), _presents(rap), []
    connus = {k: set(v) for k, v in d["connus"].items()}
    for k, (code, cat, niveau) in NOUVEAUTES.items():
        if k in connus:
            nv = sorted(presents[k] - connus[k])
            if nv:
                out.append({"code": code, "categorie": cat, "niveau": niveau, "vars": {"noms": ", ".join(nv[:10])}})
        connus[k] = connus.get(k, set()) | presents[k]
    if prec:
        avant, acceptes = {centre.cle(c) for c in prec["constats"]}, centre.lire_journal()["acceptes"]
        out += [c for c in rap["constats"] if c["niveau"] in ("critique", "attention") and c["categorie"] in prec["categories"]
                and c["code"] != "reseau.nouveau" and centre.cle(c) not in avant and centre.cle(c) not in acceptes]
    modifier(connus={k: sorted(v) for k, v in connus.items()}, erreur=None)
    return [centre.noter("alerte", c, None, machine) for c in out]


def alertes(journal: list[dict]) -> list[dict]:
    vues = lire()["vues"]
    return [e for e in journal if e.get("type") == "alerte" and e.get("t", 0) > vues]


def nombre() -> int:
    """Alertes non vues (pastille de l'onglet) ; rapide : appelé à chaque lecture de l'état de Seydam."""
    return len(alertes(centre.lire_journal()["entrees"])) if _fichier().exists() else 0


def elaguer() -> None:
    autos = [r for r in rapport.liste() if r.get("auto") and not r.get("conversation")]
    for r in autos[RAPPORTS_AUTO:]:
        rapport.supprimer(r["id"])
