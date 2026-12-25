"""Routes du laboratoire (/api/labo) : langages installés, installation, un essai à la fois par personne."""
from __future__ import annotations

import asyncio
import base64
import binascii

from fastapi import APIRouter, HTTPException, Request

from fastapi.responses import FileResponse

from . import auth_web, errors, labo, paillasses, virtuelles

router = APIRouter()


def _srv():
    from . import server
    return server


@router.get("/api/labo")
def etat():
    j = max((j for j in _srv().JOBS.values() if j["kind"] == "labo"), key=lambda j: j["started"], default=None)
    pourquoi = labo.impossible()
    return {"langues": [{"id": k, "nom": n, "prete": labo.prete(k), "paquet": labo.paquet(k)} for k, n in labo.LANGUES.items()], "paquets": labo.catalogue(),
            "impossible": pourquoi, "impossibleCode": errors.classify(pourquoi)[0], "peutInstaller": auth_web.can("reglages.admin"),
            "installation": j and {**{k: j[k] for k in ("id", "status", "done", "total", "file", "error")}, "errorCode": errors.classify(j["error"])[0]}}


@router.post("/api/labo/installer")
def installer(b: dict):
    voulus = [k for k in b.get("paquets") or [] if k in labo.PAQUETS]
    if (why := labo.impossible()):
        raise HTTPException(400, why)
    s = _srv()
    return next((j for j in s.JOBS.values() if j["kind"] == "labo" and j["status"] == "running"), None) \
        or s.job("labo", "Laboratoire", lambda progress, _j: labo.installer(voulus, progress))


@router.delete("/api/labo/installer")
def retirer(paquet: str | None = None):
    labo.retirer(paquet)
    return {"ok": True}


def _travail(sorte: str) -> dict | None:
    return max((j for j in _srv().JOBS.values() if j["kind"] == sorte), key=lambda j: j["started"], default=None)


@router.get("/api/labo/virtuelles")
def machines():
    j, pourquoi = _travail("virtuelles"), labo.impossible()
    return {"modeles": virtuelles.etat(), "impossible": pourquoi, "peutInstaller": auth_web.can("reglages.admin"),
            "installation": j and {**{k: j[k] for k in ("id", "status", "done", "total", "file", "error")}, "errorCode": errors.classify(j["error"])[0]}}


@router.get("/api/labo/virtuelles/fichier/{nom}")
def fichier_machine(nom: str):
    if not (f := virtuelles.servi(nom)):
        raise HTTPException(404)
    type_ = {"js": "text/javascript", "wasm": "application/wasm"}.get(nom.rsplit(".", 1)[1], "application/octet-stream")
    return FileResponse(f, media_type=type_, headers={"Cache-Control": "private, max-age=604800" if nom.endswith(".gz") else "no-cache"})   # la page met la version dans l'adresse


@router.post("/api/labo/installer/virtuelles")
def installer_machines(b: dict):
    voulus = [k for k in b.get("modeles") or [] if k in virtuelles.MODELES]
    if (why := labo.impossible()):
        raise HTTPException(400, why)
    if any(j["kind"] == "labo" and j["status"] == "running" for j in _srv().JOBS.values()):
        raise HTTPException(409, "Le laboratoire installe déjà autre chose : réessaie dans un instant.")
    j = _travail("virtuelles")
    return j if j and j["status"] == "running" else _srv().job("virtuelles", "Machines virtuelles", lambda progress, _j: virtuelles.installer(voulus, progress))


@router.delete("/api/labo/installer/virtuelles")
def retirer_machines():
    virtuelles.retirer()
    return {"ok": True}


@router.post("/api/labo/executer")
async def executer(req: Request):
    b = await req.json()
    fichiers = []
    for f in (b.get("fichiers") if isinstance(b.get("fichiers"), list) else [])[:10]:
        try:
            fichiers.append({"nom": str(f["nom"])[:120], "data": base64.b64decode(f["data"], validate=True)})
        except (KeyError, TypeError, binascii.Error) as e:
            raise HTTPException(400, "Fichier illisible.") from e
    try:
        return await asyncio.to_thread(labo.executer, str(b.get("langue") or ""), str(b.get("code") or ""), str(b.get("entree") or ""), fichiers,
                                       int(b.get("duree") or labo.DUREE), auth_web.owner_id() or "local")
    except labo.LaboError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/labo/cahier")
def cahier():
    return {"notes": paillasses.notes(auth_web.owner_id())}


@router.post("/api/labo/cahier")
async def noter(req: Request):
    try:
        return await asyncio.to_thread(paillasses.noter, auth_web.owner_id(), await req.json())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.delete("/api/labo/cahier/{i}")
def effacer(i: str):
    paillasses.effacer(auth_web.owner_id(), i)
    return {"ok": True}


@router.post("/api/labo/arreter")
def arreter():
    return {"ok": labo.arreter(auth_web.owner_id() or "local")}
