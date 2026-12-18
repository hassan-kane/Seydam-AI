"""Sentinelle — centre de sécurité : état d'ensemble, domaines protégés, file d'actions, risques acceptés et journal.

Tout est calculé à partir du dernier rapport (règles fixes). « Protégé » n'est affiché que si chaque domaine a vraiment été
vérifié, et récemment ; sinon l'écran dit ce qui manque.

Journal : <dossier Seydam>/sentinelle/journal.json (corrections, annulations, risques acceptés). Il ne contient aucune
commande à relancer : une annulation est toujours reconstruite depuis la liste fermée de remediation.py.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid

from .. import fichiers
from . import rapport, remediation

PERIME_JOURS = 7
JOURNAL_MAX = 300
DOMAINES = (   # identifiant, titre, icône, catégories
    ("reseau", "Réseau et accès", "globe", ("parefeu", "reseau", "partages")),
    ("antivirus", "Antivirus", "shield", ("antivirus",)),
    ("maj", "Mises à jour", "refresh", ("mises_a_jour",)),
    ("disque", "Disque", "database", ("chiffrement",)),
    ("comptes", "Comptes", "lock", ("comptes",)),
    ("demarrage", "Démarrage et services", "sliders", ("demarrage", "services")),
)
PAREFEU_DABORD = "Corrige d'abord le pare-feu : Sentinelle pourra ensuite fermer ce port."
_LOCK = threading.RLock()


def phrases() -> list[str]:
    return [d[1] for d in DOMAINES] + [PAREFEU_DABORD] + remediation.phrases()


def cle(c: dict) -> str:
    """Identifie un constat précis : le même point avec d'autres valeurs (nouveau partage…) redevient à traiter. Les compteurs et
    les durées, qui changent tous les jours, ne comptent pas."""
    v = {k: x for k, x in (c.get("vars") or {}).items() if k not in ("jours", "n")}
    return hashlib.sha256((c["code"] + json.dumps(v, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()[:16]


# ── Journal et risques acceptés ───────────────────────────────────────────────
def _fichier():
    return rapport.dossier() / "journal.json"


def lire_journal() -> dict:
    try:
        d = fichiers.lire_json(_fichier())
    except (OSError, fichiers.FichierAbime):
        d = None
    d = d if isinstance(d, dict) else {}
    return {"entrees": [e for e in d.get("entrees") or [] if isinstance(e, dict)], "acceptes": dict(d.get("acceptes") or {})}


def _modifier(fn):
    with _LOCK:
        d = lire_journal()
        r = fn(d)
        d["entrees"] = d["entrees"][-JOURNAL_MAX:]
        fichiers.ecrire(_fichier(), json.dumps(d, ensure_ascii=False))
        return r


def noter(type_: str, c: dict, auteur: str | None, machine: dict, **extra) -> dict:
    e = {"id": uuid.uuid4().hex[:12], "t": time.time(), "type": type_, "code": c["code"], "vars": c.get("vars") or {},
         "categorie": c["categorie"], "niveau": c["niveau"], "auteur": auteur,
         "machine": {k: machine.get(k) for k in ("nom", "systeme")}, **extra}
    _modifier(lambda d: d["entrees"].append(e))
    return e


def accepter(c: dict, auteur: str | None, machine: dict) -> None:
    _modifier(lambda d: d["acceptes"].__setitem__(cle(c), {"t": time.time(), "auteur": auteur, "code": c["code"]}))
    noter("accepte", c, auteur, machine)


def ne_plus_accepter(k: str) -> bool:
    return bool(_modifier(lambda d: d["acceptes"].pop(k, None)))


def marquer_annulee(eid: str) -> None:
    _modifier(lambda d: [e.update(annulee=True) for e in d["entrees"] if e.get("id") == eid])


def meme_machine(a: dict | None, b: dict | None) -> bool:
    return all((a or {}).get(k) == (b or {}).get(k) for k in ("nom", "systeme"))


# ── État ──────────────────────────────────────────────────────────────────────
def dernier(machine: dict) -> dict | None:
    r = next((r for r in rapport.liste() if meme_machine(r.get("machine"), machine)), None)
    return rapport.lire(r["id"]) if r else None


def etat(rap: dict | None, machine: dict, maintenant: float | None = None) -> dict:
    """Vue d'ensemble. États : inconnu (jamais vérifié), danger, corriger, incomplet (rien à corriger, mais tout n'a pas
    été vérifié ou la vérification est ancienne), protege."""
    j = lire_journal()
    journal = [{**e, "annulation": _annulation(e, machine)} for e in reversed(j["entrees"]) if meme_machine(e.get("machine"), machine)][:60]
    if not rap:
        return {"etat": "inconnu", "perime": False, "rapport": None, "actions": [], "acceptes": [], "journal": journal,
                "domaines": [{"id": i, "titre": t, "icone": ic, "etat": "inconnu", "n": 0} for i, t, ic, _ in DOMAINES]}
    # date de l'analyse complète : relire une seule catégorie après une correction ne rajeunit pas les autres
    perime = (maintenant or time.time()) - rap["t"] > PERIME_JOURS * 86400
    actions, acceptes = [], []
    for c in rap["constats"]:
        if c["niveau"] in ("critique", "attention"):
            x = {**{k: c[k] for k in ("code", "niveau", "categorie", "vars", "preuves", "commandes")}, "cle": cle(c),
                 "remede": _remede(c, rap, machine)}
            (acceptes if x["cle"] in j["acceptes"] else actions).append(x)
    lus = {k for k, x in (rap.get("lectures") or {}).items() if x.get("etat") in ("ok", "partiel")}
    doms = []
    for i, t, ic, cats in DOMAINES:
        ici = [a for a in actions if a["categorie"] in cats]
        e = "danger" if any(a["niveau"] == "critique" for a in ici) else "corriger" if ici else "protege" if set(cats) <= lus else "inconnu"
        doms.append({"id": i, "titre": t, "icone": ic, "etat": e, "n": len(ici)})
    es = {d["etat"] for d in doms}
    ensemble = next((x for x in ("danger", "corriger") if x in es), "incomplet" if "inconnu" in es or perime else "protege")
    return {"etat": ensemble, "perime": perime, "rapport": {k: rap.get(k) for k in ("id", "t", "verifie", "note", "niveau", "demo", "categories", "admin")},
            "domaines": doms, "actions": actions, "acceptes": acceptes, "journal": journal}


def _remede(c: dict, rap: dict, machine: dict) -> dict | None:
    r = remediation.remede(c["code"], machine["systeme"], c["vars"])
    if c["code"] == "reseau.port" and r:   # la règle n'agit que par le pare-feu de Windows
        pf = (rap.get("donnees") or {}).get("parefeu") or {}
        if pf.get("etat") != "ok" or pf.get("tiers"):
            return None
        if not pf.get("actif") or pf.get("profilsInactifs"):
            return {"type": "attente", "texte": PAREFEU_DABORD}
    return r


def _annulation(e: dict, machine: dict) -> dict | None:
    if e.get("type") != "corrige" or e.get("annulee"):
        return None
    code = str(e.get("code"))
    cmd = remediation.commande(code, machine["systeme"], e.get("vars"), annuler=True)
    return {"commande": cmd, "empreinte": remediation.empreinte(code, cmd)} if cmd else None


def entree(eid: str, machine: dict) -> dict | None:
    """Correction encore annulable, avec sa commande d'annulation."""
    e = next((e for e in lire_journal()["entrees"] if e.get("id") == eid and meme_machine(e.get("machine"), machine)), None)
    a = e and _annulation(e, machine)
    return {**e, "annulation": a} if a else None
