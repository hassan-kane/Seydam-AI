"""Routes de Sentinelle (diagnostic de la machine où tourne Seydam). Permission : sentinelle.use (propriétaires et
administrateurs par défaut, car l'analyse lit des informations du système), vérifiée par la garde (auth_web.RULES).
Corriger, annuler ou accepter un risque demande en plus sentinelle.corriger. Corriger et annuler demandent aussi d'être devant
l'ordinateur (le système y affiche sa demande d'autorisation), et jamais par une clé d'API.

- GET    /api/sentinelle/plan                      ce qui sera lu (par catégorie, avec les commandes), machine analysée
- POST   /api/sentinelle/analyses                  lance l'analyse : {categories, options, consentement: true}
- GET    /api/sentinelle/rapports                  historique (résumés)
- GET    /api/sentinelle/rapports/{id}             rapport complet (+ texte de l'analyse par l'IA s'il existe)
- DELETE /api/sentinelle/rapports/{id}             supprime le rapport et sa conversation d'analyse
- DELETE /api/sentinelle/rapports                  supprime tout l'historique
- GET    /api/sentinelle/centre                    état d'ensemble, domaines, actions, risques acceptés, journal
- POST   /api/sentinelle/corriger                  {rapport, cle, empreinte, consentement: true}
- POST   /api/sentinelle/annuler                   {entree, empreinte, consentement: true}
- POST   /api/sentinelle/ouvrir                    {rapport, cle} : ouvre le réglage du système
- POST   /api/sentinelle/risques                   {rapport, cle} : accepte un risque ; DELETE …/risques/{cle} : le remet à traiter
- PUT    /api/sentinelle/surveillance              {actif, heures, consentement} : relectures régulières
- POST   /api/sentinelle/alertes/vues              alertes lues
- POST   /api/sentinelle/rapports/{id}/conversation  conversation d'analyse par l'IA (étiquette « secret »)

En mode serveur (Seydam ouvert au réseau, ou consulté depuis un autre appareil), c'est le SERVEUR qui est analysé :
l'interface l'indique clairement (champ « serveur » du plan et des rapports).
"""
from __future__ import annotations

import asyncio
import threading
import time

from fastapi import APIRouter, HTTPException, Request

from . import auth, auth_web, fonctions, gouvernance, sentinelle, store
from .sentinelle import centre, rapport, remediation, surveillance

router = APIRouter()
_EN_COURS = threading.Lock()


def _serveur() -> bool:
    """La machine analysée n'est pas forcément celle de l'utilisateur : Seydam est ouvert au réseau ou consulté à distance."""
    ip = auth_web.CLIENT.get()
    return auth.exposed() or bool(ip and not auth.is_loopback(ip))


def _machine(ex) -> dict:
    return {**rapport.machine_courante(ex), "serveur": _serveur()}


@router.get("/api/sentinelle/plan")
def plan():
    ex = sentinelle.executeur()
    from .sentinelle import textes
    return {**rapport.plan(ex), "machine": _machine(ex), "etiquette": rapport.ETIQUETTE, "rapports": len(rapport.liste()),
            "textes": textes.CONSTATS, "raisons": textes.RAISONS}   # phrases sources, traduites par l'interface


def _lire_machine(cats: list[str], options: dict, machine: dict, **champs) -> tuple[dict, dict | None]:
    """Analyse enregistrée et comparée à la précédente : (rapport, rapport précédent)."""
    rap = {**rapport.analyser(sentinelle.executeur(), cats, options, machine), "comparaison": None, **champs}
    prec = rapport.precedent(machine, rap["t"])
    rapport.ajouter_comparaison(rap, prec)
    rapport.enregistrer(rap)
    return rap, prec


@router.post("/api/sentinelle/analyses")
async def analyser(req: Request):
    b = await req.json()
    if b.get("consentement") is not True:
        raise HTTPException(400, "Lance l'analyse en confirmant la liste de ce qui sera lu.")
    cats = [c for c in (b.get("categories") or []) if c in sentinelle.CATEGORIES]
    if not cats:
        raise HTTPException(400, "Choisis au moins une catégorie.")
    if not _EN_COURS.acquire(blocking=False):
        raise HTTPException(409, "Une analyse Sentinelle est déjà en cours.")
    me = auth_web.current()
    try:
        rap, _ = await asyncio.to_thread(_lire_machine, cats, b.get("options") or {}, _machine(sentinelle.executeur()), auteur=auth_web.owner_id())
    finally:
        _EN_COURS.release()
    # journal d'audit : qui a lancé quoi, jamais le contenu du rapport
    auth.audit("sentinelle_analyse", None if me.get("implicit") else me.get("id"), auth_web.CLIENT.get(), rapport=rap["id"], categories=cats,
               dnsInverse=bool(rap["options"].get("dnsInverse")))
    return rap


@router.get("/api/sentinelle/rapports")
def rapports():
    return {"rapports": rapport.liste()}


def _lire(rid: str) -> dict:
    try:
        rap = rapport.lire(rid)
    except ValueError:
        rap = None
    if not rap:
        raise HTTPException(404, "Rapport introuvable.")
    return rap


def _analyse_ia(rap: dict) -> dict | None:
    """Dernière réponse de la conversation d'analyse, si l'utilisateur peut la lire."""
    cid = rap.get("conversation")
    c = store.get(cid) if cid else None
    if not c or not auth.access(c, auth_web.current()):
        return None
    msgs = [m for m in c.get("messages") or [] if m.get("role") == "assistant" and (m.get("content") or "").strip()]
    return {"conversation": cid, "texte": msgs[0]["content"] if msgs else "", "messages": len(c.get("messages") or [])}


@router.get("/api/sentinelle/rapports/{rid}")
def rapport_un(rid: str):
    rap = _lire(rid)
    return {**rap, "analyseIA": _analyse_ia(rap)}


def _supprimer(rid: str) -> None:
    rap = _lire(rid)
    cid = rap.get("conversation")
    if cid and store.get(cid):
        store.delete(cid)
    rapport.supprimer(rid)


@router.delete("/api/sentinelle/rapports/{rid}")
def supprimer(rid: str):
    _supprimer(rid)
    auth.audit("sentinelle_suppression", auth_web.owner_id(), auth_web.CLIENT.get(), rapport=rid)
    return {"ok": True}


@router.delete("/api/sentinelle/rapports")
def tout_supprimer():
    n = 0
    for r in rapport.liste():
        _supprimer(r["id"]); n += 1
    auth.audit("sentinelle_suppression", auth_web.owner_id(), auth_web.CLIENT.get(), rapports=n)
    return {"ok": True, "supprimes": n}


@router.post("/api/sentinelle/rapports/{rid}/conversation")
def conversation(rid: str):
    """Conversation d'analyse du rapport, étiquetée « secret » : la règle de gouvernance de « secret » (par défaut : rien
    ne quitte cette machine) s'applique à chaque réponse. Le rapport lui-même est joint par le serveur à la consigne du
    modèle (agent.run), jamais par le navigateur."""
    rap = _lire(rid)
    cid = rap.get("conversation")
    c = store.get(cid) if cid else None
    if c and auth.access(c, auth_web.current()):
        return {"conversationId": cid, "existante": True}
    c = store.new(f"Sentinelle — {time.strftime('%d/%m/%Y %H:%M', time.localtime(rap['t']))}", owner=auth_web.owner_id())
    c["label"] = rapport.ETIQUETTE if rapport.ETIQUETTE in gouvernance.LABELS else "secret"
    c["sentinelle"] = rid
    store.save(c)
    rap["conversation"] = c["id"]
    rapport.enregistrer(rap)
    return {"conversationId": c["id"], "existante": False}


# ── Centre de sécurité ────────────────────────────────────────────────────────
ISSUES = {"refus": "Autorisation refusée : rien n'a été changé.",
          "absent": "Ce système ne permet pas à Seydam de demander l'autorisation. Copie la commande et lance-la toi-même.",
          "delai": "Pas de réponse à temps. La correction a peut-être eu lieu : relance une vérification.",
          "echec": "La correction a échoué. Elle est peut-être bloquée par un réglage de ton organisation."}


@router.get("/api/sentinelle/centre")
def centre_etat():
    machine = _machine(sentinelle.executeur())
    e = centre.etat(centre.dernier(machine), machine)
    s = surveillance.lire()
    return {**e, "alertes": surveillance.alertes(e["journal"]), "surveillance": {k: s[k] for k in ("actif", "heures", "categories", "erreur")}, "machine": machine, "local": auth_web.client_local(),
            "peutCorriger": auth_web.can("sentinelle.corriger")}


def _agir(req: Request) -> None:
    """Change la machine : permission dédiée, devant l'ordinateur, dans l'interface (pas par une clé d'API)."""
    auth_web.require("sentinelle.corriger")
    if req.headers.get("authorization"):
        raise HTTPException(403, "Une clé d'API ne peut pas modifier la machine : utilise l'interface de Seydam.")
    auth_web.require_local("Va sur l'ordinateur qui fait tourner Seydam : c'est lui qui affichera la demande d'autorisation.")


def _point(b: dict) -> tuple[dict, dict]:
    """(constat, machine) : seulement dans le dernier rapport de cette machine, relu sur le disque."""
    machine = rapport.machine_courante(sentinelle.executeur())
    rap = centre.dernier(machine)
    c = next((c for c in rap["constats"] if centre.cle(c) == b.get("cle") and c["niveau"] in ("critique", "attention")), None) if rap else None
    if not c or rap["id"] != b.get("rapport"):
        raise HTTPException(409, "La situation a changé depuis l'affichage : actualise Sentinelle.")
    return c, machine


def _executer(code: str, vars: dict, commande: str, categorie: str, machine: dict, annuler: bool) -> bool | None:
    """Lance la commande, puis relit la catégorie : le point est-il encore là ? (None : impossible à dire)"""
    issue = sentinelle.corriger(code, commande, annuler)
    if issue != "ok":
        raise HTTPException(409 if issue in ("refus", "delai") else 400, ISSUES[issue])
    rap = centre.dernier(machine)
    if not rap or categorie not in rap["categories"]:
        return None
    rapport.relire(sentinelle.executeur(), rap, categorie, rapport.precedent(machine, rap["t"]))
    rapport.enregistrer(rap)
    if rap["lectures"][categorie]["etat"] not in ("ok", "partiel"):
        return None
    return any(c["code"] == code and c["vars"].get("port") == vars.get("port") for c in rap["constats"])


async def _changer(commande: str, c: dict, machine: dict, annuler: bool = False) -> bool | None:
    if not _EN_COURS.acquire(blocking=False):
        raise HTTPException(409, "Une analyse Sentinelle est déjà en cours.")
    cat = remediation.CORRECTIFS[(c["code"], machine["systeme"])].relire or c["categorie"]
    evt, qui = "sentinelle_annulation" if annuler else "sentinelle_correction", (auth_web.owner_id(), auth_web.CLIENT.get())
    auth.audit(evt, *qui, point=c["code"], etape="demande")   # avant d'agir : la trace reste même si Seydam s'arrête
    try:
        present = await asyncio.to_thread(_executer, c["code"], c["vars"], commande, cat, machine, annuler)
    except HTTPException as e:
        auth.audit(evt, *qui, point=c["code"], etape="echec")
        centre.noter("echec", c, qui[0], machine, raison=e.detail)
        raise
    finally:
        _EN_COURS.release()
    auth.audit(evt, *qui, point=c["code"], etape="fait")
    return present


@router.post("/api/sentinelle/corriger")
async def corriger(req: Request):
    _agir(req)
    b = await req.json()
    c, machine = _point(b)
    cmd = remediation.commande(c["code"], machine["systeme"], c["vars"])
    if not cmd:
        raise HTTPException(400, "Sentinelle ne sait pas corriger ce point elle-même.")
    if b.get("consentement") is not True or b.get("empreinte") != remediation.empreinte(c["code"], cmd):
        raise HTTPException(400, "Relis la modification proposée, puis confirme-la.")
    present = await _changer(cmd, c, machine)
    confirme = None if present is None else not present
    centre.noter("corrige", c, auth_web.owner_id(), machine, confirme=confirme)
    return {"confirme": confirme}


@router.post("/api/sentinelle/annuler")
async def annuler(req: Request):
    _agir(req)
    b = await req.json()
    machine = rapport.machine_courante(sentinelle.executeur())
    e = centre.entree(str(b.get("entree")), machine)
    if not e:
        raise HTTPException(409, "Cette correction ne peut plus être annulée d'ici.")
    if b.get("consentement") is not True or b.get("empreinte") != e["annulation"]["empreinte"]:
        raise HTTPException(400, "Relis la modification proposée, puis confirme-la.")
    await _changer(e["annulation"]["commande"], e, machine, annuler=True)
    centre.marquer_annulee(e["id"])
    centre.noter("annule", e, auth_web.owner_id(), machine)
    return {"ok": True}


@router.post("/api/sentinelle/ouvrir")
async def ouvrir(req: Request):
    _agir(req)
    c, machine = _point(await req.json())
    if sentinelle.mode_demo():
        return {"ok": True, "demo": True}
    if not await asyncio.to_thread(remediation.ouvrir, c["code"], machine["systeme"]):
        raise HTTPException(400, "Impossible d'ouvrir ce réglage.")
    return {"ok": True}


@router.post("/api/sentinelle/risques")
async def accepter_risque(req: Request):
    auth_web.require("sentinelle.corriger")
    c, machine = _point(await req.json())
    centre.accepter(c, auth_web.owner_id(), machine)
    auth.audit("sentinelle_risque", auth_web.owner_id(), auth_web.CLIENT.get(), point=c["code"], accepte=True)
    return {"ok": True}


@router.delete("/api/sentinelle/risques/{k}")
def reprendre_risque(k: str):
    auth_web.require("sentinelle.corriger")
    if centre.ne_plus_accepter(k):
        auth.audit("sentinelle_risque", auth_web.owner_id(), auth_web.CLIENT.get(), accepte=False)
    return {"ok": True}


# ── Surveillance facultative ──────────────────────────────────────────────────
@router.put("/api/sentinelle/surveillance")
async def regler_surveillance(req: Request):
    auth_web.require("sentinelle.corriger")
    b = await req.json()
    if not b.get("actif"):
        surveillance.modifier(actif=False)
    else:
        rap = centre.dernier(rapport.machine_courante(sentinelle.executeur()))
        if not rap:
            raise HTTPException(400, "Lance d'abord une vérification : la surveillance relira les mêmes informations.")
        if b.get("consentement") is not True or b.get("heures") not in surveillance.HEURES:
            raise HTTPException(400, "Confirme ce que la surveillance va relire.")
        surveillance.activer(rap, b["heures"])
    auth.audit("sentinelle_surveillance", auth_web.owner_id(), auth_web.CLIENT.get(), actif=bool(b.get("actif")), heures=b.get("heures"))
    return {"ok": True}


@router.post("/api/sentinelle/alertes/vues")
def alertes_vues():
    surveillance.modifier(vues=time.time())
    return {"ok": True}


def passage() -> bool:
    """Une relecture automatique si elle est due. Renvoie True si l'analyse a eu lieu."""
    if not surveillance.lire()["actif"]:
        return False
    machine = rapport.machine_courante(sentinelle.executeur())
    if not surveillance.due(centre.dernier(machine)) or not _EN_COURS.acquire(blocking=False):
        return False
    try:
        surveillance.modifier(essai=time.time())
        rap, prec = _lire_machine(surveillance.lire()["categories"], {}, {**machine, "serveur": auth.exposed()}, auteur=None, auto=True)
        surveillance.examiner(rap, prec, machine)
        surveillance.elaguer()
        return True
    except Exception as e:  # noqa: BLE001 - la surveillance ne doit jamais arrêter Seydam ; l'échec s'affiche dans Sentinelle
        surveillance.modifier(erreur=type(e).__name__)
        return False
    finally:
        _EN_COURS.release()


def demarrer(premier: float = 120, pas: float = 300) -> None:
    """Fil de surveillance : attend que Seydam soit lancé, puis regarde toutes les cinq minutes si une relecture est due."""
    def boucle():
        time.sleep(premier)
        while True:
            try:
                if fonctions.active("sentinelle"):
                    passage()
            except Exception:  # noqa: BLE001 - disque plein… : nouvel essai au tour suivant
                pass
            time.sleep(pas)
    threading.Thread(target=boucle, name="sentinelle-surveillance", daemon=True).start()
