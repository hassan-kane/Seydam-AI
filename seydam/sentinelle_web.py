"""Routes de Sentinelle (diagnostic de la machine où tourne Seydam). Permission : sentinelle.use (propriétaires et
administrateurs par défaut, car l'analyse lit des informations du système), vérifiée par la garde (auth_web.RULES).

- GET    /api/sentinelle/plan                      ce qui sera lu (par catégorie, avec les commandes), machine analysée
- POST   /api/sentinelle/analyses                  lance l'analyse : {categories, options, consentement: true}
- GET    /api/sentinelle/rapports                  historique (résumés)
- GET    /api/sentinelle/rapports/{id}             rapport complet (+ texte de l'analyse par l'IA s'il existe)
- DELETE /api/sentinelle/rapports/{id}             supprime le rapport et sa conversation d'analyse
- DELETE /api/sentinelle/rapports                  supprime tout l'historique
- POST   /api/sentinelle/rapports/{id}/conversation  conversation d'analyse par l'IA (étiquette « secret »)

En mode serveur (Seydam ouvert au réseau, ou consulté depuis un autre appareil), c'est le SERVEUR qui est analysé :
l'interface l'indique clairement (champ « serveur » du plan et des rapports).
"""
from __future__ import annotations

import asyncio
import threading
import time

from fastapi import APIRouter, HTTPException, Request

from . import auth, auth_web, gouvernance, sentinelle, store
from .sentinelle import rapport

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
        ex = sentinelle.executeur()
        machine = _machine(ex)
        rap = await asyncio.to_thread(rapport.analyser, ex, cats, b.get("options") or {}, machine)
        rap["auteur"] = auth_web.owner_id()
        rap["comparaison"] = None
        rapport.ajouter_comparaison(rap, await asyncio.to_thread(rapport.precedent, machine, rap["t"]))
        await asyncio.to_thread(rapport.enregistrer, rap)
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
