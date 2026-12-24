"""Routes des cours (/api/cours) : chacun ne voit que les cours des conversations auxquelles il a accès."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from . import auth_web, cours, labo, store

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
    return {"cours": [c for c in cours.lister(auth_web.owner_id()) if store.get(c["id"])], "labo": labo.langues_pretes()}


@router.get("/api/cours/{cid}")
def un(cid: str):
    return cours.vue(_acces(cid, "read"))


@router.post("/api/cours/{cid}/lecon")
async def lecon(cid: str, req: Request):
    b = await req.json()
    _acces(cid, "edit")
    try:
        return cours.vue(cours.marquer(cid, str(b.get("n")), bool(b.get("faite"))))
    except cours.CoursError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/cours/{cid}/prerequis")
async def prerequis(cid: str, req: Request):
    """{i, etat: null | "connu" | "revu"} : une notion à connaître avant le cours."""
    _acces(cid, "edit")
    b = await req.json()
    try:
        return cours.vue(await asyncio.to_thread(cours.prerequis, cid, int(b.get("i", -1)), b.get("etat")))
    except (cours.CoursError, ValueError, TypeError) as e:
        raise HTTPException(400, str(e) if isinstance(e, cours.CoursError) else "Notion introuvable.") from e


@router.post("/api/cours/{cid}/exercices/{eid}")
async def essai(cid: str, eid: str, req: Request):
    b = await req.json()
    _acces(cid, "edit")
    try:
        if b.get("solution"):
            return await asyncio.to_thread(cours.reveler, cid, eid)
        return await asyncio.to_thread(cours.essayer, cid, eid, b.get("reponse"))
    except (cours.CoursError, labo.LaboError) as e:
        raise HTTPException(400, str(e)) from e
