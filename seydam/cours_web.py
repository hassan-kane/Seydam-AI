"""Routes des cours (/api/cours) : chacun ne voit que les cours des conversations auxquelles il a accès."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from . import auth_web, config, cours, examen, gouvernance, labo, store

router = APIRouter()


def _acces(cid: str, droit: str) -> dict:
    conv = store.get(cid)
    if not conv:
        raise HTTPException(404, "Ce cours n'existe pas.")
    auth_web.conv_access(conv, droit)
    c = cours.lire(cid)
    if not c:
        raise HTTPException(404, "Ce cours n'existe pas.")
    return c


@router.get("/api/cours")
def liste():
    return {"cours": [c for c in cours.lister(auth_web.owner_id()) if store.get(c["id"])], "labo": labo.langues_pretes(), "acquis": examen.acquis(auth_web.owner_id())}


@router.delete("/api/cours/acquis/{aid}")
def acquis_retirer(aid: str):
    examen.oublier_acquis(auth_web.owner_id(), aid)
    return {"acquis": examen.acquis(auth_web.owner_id())}


def _textes(conv: dict) -> dict[str, str]:
    """Texte de chaque leçon, par numéro."""
    ms = conv["messages"]
    return {x["lecon"]: ms[i + 1].get("content") or "" for i, x in enumerate(ms[:-1]) if x.get("lecon") and ms[i + 1]["role"] == "assistant"}


def pour_pratique(x) -> dict | None:
    """La leçon {id, n} à pratiquer en conversation : ce que le partenaire doit savoir."""
    if not isinstance(x, dict):
        return None
    c, n = _acces(str(x.get("id")), "read"), str(x.get("n"))
    l = dict(cours._lecons(c)).get(n)
    if not l:
        return None
    return {"titre": l["titre"], "matiere": c["matiere"], "texte": _textes(store.get(str(x["id"]))).get(n, "")[:5000], "erreurs": cours.pratique(c, n).get("erreurs") or []}


# ── Examen de fin de cours ────────────────────────────────────────────────────
def _candidat(cid: str) -> None:
    """Seule la personne à qui appartient le cours passe son examen : il compte dans son profil."""
    c = _acces(cid, "edit")
    if c.get("owner") != auth_web.owner_id():
        raise HTTPException(403, "Seule la personne à qui appartient ce cours peut passer l'examen.")


async def _etat(cid: str) -> dict:
    e = await asyncio.to_thread(examen.etat, cid)
    if e["etat"] == "correction":
        await asyncio.to_thread(examen.corriger, cid, auth_web.owner_id())
        e = await asyncio.to_thread(examen.etat, cid)
    return e


@router.get("/api/cours/{cid}/examen")
async def examen_etat(cid: str):
    _candidat(cid)
    return await _etat(cid)


@router.post("/api/cours/{cid}/examen")
async def examen_agir(cid: str, req: Request):
    """{action: preparer | commencer (plus: temps doublé) | repondre (id, reponse) | sortie | abandonner}"""
    from . import images_web, server
    _candidat(cid)
    b = await req.json()
    dit, a = None, b.get("action")
    try:
        if a == "preparer":
            await asyncio.to_thread(examen.verifier_ouverture, cid)
            conv, st = store.get(cid), config.load()
            m = images_web._modele(server.user_model(st))
            if not m:
                raise HTTPException(400, "Aucun modèle n'est prêt pour préparer l'examen.")
            if not gouvernance.modele_permis(st, gouvernance.etiquette_conversation(conv), m["id"]):
                raise HTTPException(403, "Ce modèle n'est pas permis pour cette conversation : choisis-en un autre.")
            examen.lancer(cid, auth_web.owner_id(), await images_web.contexte(m), _textes(conv))
        elif a == "commencer":
            await asyncio.to_thread(examen.commencer, cid, auth_web.owner_id(), bool(b.get("plus")))
        elif a == "repondre":
            dit = await asyncio.to_thread(examen.repondre, cid, str(b.get("id")), b.get("reponse"))
        elif a == "sortie":
            await asyncio.to_thread(examen.sortie, cid)
        elif a == "abandonner":
            await asyncio.to_thread(examen.abandonner, cid)
        else:
            raise HTTPException(400, "Action inconnue.")
    except (cours.CoursError, labo.LaboError) as e:
        raise HTTPException(400, str(e)) from e
    return {**await _etat(cid), "dit": dit}


@router.get("/api/cours/{cid}")
def un(cid: str):
    return examen.joindre(cid, cours.vue(_acces(cid, "read")))


@router.post("/api/cours/{cid}/lecon")
async def lecon(cid: str, req: Request):
    b = await req.json()
    _acces(cid, "edit")
    try:
        return examen.joindre(cid, cours.vue(cours.marquer(cid, str(b.get("n")), bool(b.get("faite")))))
    except cours.CoursError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/cours/{cid}/prerequis")
async def prerequis(cid: str, req: Request):
    """{i, etat: null | "connu" | "revu"} : une notion à connaître avant le cours."""
    _acces(cid, "edit")
    b = await req.json()
    try:
        return examen.joindre(cid, cours.vue(await asyncio.to_thread(cours.prerequis, cid, int(b.get("i", -1)), b.get("etat"))))
    except (cours.CoursError, ValueError, TypeError) as e:
        raise HTTPException(400, str(e) if isinstance(e, cours.CoursError) else "Notion introuvable.") from e


@router.post("/api/cours/{cid}/exercices/{eid}")
async def essai(cid: str, eid: str, req: Request):
    b = await req.json()
    _acces(cid, "edit")
    try:
        if b.get("solution"):
            r = await asyncio.to_thread(cours.reveler, cid, eid)
        else:
            r = await asyncio.to_thread(cours.essayer, cid, eid, b.get("reponse"))
        return {**r, "cours": examen.joindre(cid, r["cours"])}
    except (cours.CoursError, labo.LaboError) as e:
        raise HTTPException(400, str(e)) from e
