"""Routes de la création d'images (espace « Image et vidéo » du Studio). Chaque compte ne voit que ses images."""
from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from . import auth_web, errors, gouvernance, images

router = APIRouter()


def _srv():
    from . import server
    return server


def _qui() -> str | None:
    return auth_web.owner_id()


def _public(t: dict) -> dict:
    return {**{k: t[k] for k in ("id", "prompt", "etat", "etape", "fait", "total", "n", "erreur")}, "erreurCode": errors.classify(t["erreur"])[0], "images": [_image(m) for m in t["images"]], "duree": t.get("duree")}


def _image(m: dict) -> dict:
    return {k: m.get(k) for k in ("id", "demande", "prompt", "seed", "modele", "modeleId", "format", "sources", "w", "h", "created")}


def _trouver(iid: str):
    try:
        return images.trouver(iid, _qui())
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


def _modele(mid: str | None = None) -> dict | None:
    """Modèle de langage qui aide (descriptions, montage), parmi ceux que ce compte a le droit d'utiliser : celui demandé, sinon
    celui déjà prêt."""
    s = _srv()
    if mid:
        return next((x for x in s.allowed_models(s.config.load()) if x["id"] == mid), None)
    m = s.RT.info["model"] or {}
    if s.RT.info["status"] != "ready" or m.get("id") not in {x["id"] for x in s.allowed_models(s.config.load())}:
        return None
    return m


def redacteurs() -> list[dict]:
    s = _srv()
    charge, st = s.RT.loaded_local(), s.config.load()
    # conseillé : déjà en mémoire sur cette machine, sinon le modèle général retenu ; jamais une API externe d'office
    vus = [x["id"] for x in s.allowed_models(st) if not x.get("remote")]
    bon = charge if charge in vus else next((i for i in [((((st.get("choice") or {}).get("roles") or {}).get("general")) or {}).get("id"), *vus] if i in vus), None)
    return [{"conseille": x["id"] == bon, "id": x["id"], "nom": x.get("name") or x["id"], "distant": bool(x.get("remote")), "charge": x["id"] == charge or bool(x.get("remote"))}
            for x in s.allowed_models(s.config.load())]


async def contexte(m: dict) -> dict:
    """De quoi appeler ce modèle. Un modèle local qui n'est pas chargé l'est d'abord, sans jamais couper une réponse en cours."""
    s = _srv()
    if not m.get("remote") and m["id"] != s.RT.loaded_local():
        fait = await asyncio.to_thread(s._charger, m["id"], False, False)
        if not fait:
            raise HTTPException(409, "Le moteur local sert une autre réponse : réessaie dans un instant, ou choisis le modèle déjà chargé."
                                if fait is None else "Ce modèle n'a pas pu démarrer : choisis-en un autre.")
    return gouvernance.attacher(s.RT.ctx_for(m["id"]) or s.RT.ctx(), None, _qui(), "discussion")


@router.get("/api/images/etat")
def etat():
    j = max((j for j in _srv().JOBS.values() if j["kind"] == "images"), key=lambda j: j["started"], default=None)
    pourquoi = images.impossible()
    m = _modele()
    return {"installee": images.installee(), "impossible": pourquoi, "impossibleCode": errors.classify(pourquoi)[0], "lente": images.lente(), "octets": images.taille(), "modeles": images.catalogue(), "redacteurs": redacteurs(), "modele": images.MODELES[images.modele(None)]["nom"],
            "installation": j and {**{k: j[k] for k in ("id", "status", "done", "total", "error")}, "errorCode": errors.classify(j["error"])[0]}, "formats": images.FORMATS, "peutInstaller": auth_web.can("reglages.admin"),
            "redacteur": m and {"nom": m.get("name"), "distant": bool(m.get("remote"))},
            "travaux": [_public(t) for t in images.TRAVAUX.values() if t["owner"] == _qui() and t["etat"] == "encours"]}


@router.post("/api/images/installer")
def installer(modele: str = images.DEFAUT):
    if modele not in images.MODELES:
        raise HTTPException(404, "modèle inconnu")
    if (why := images.impossible()):
        raise HTTPException(400, why)
    s = _srv()
    return next((j for j in s.JOBS.values() if j["kind"] == "images" and j["status"] == "running"), None) \
        or s.job("images", "Création d'images", lambda progress, _j: images.installer(progress, modele))


@router.delete("/api/images/installer")
def retirer(modele: str | None = None):
    images.retirer(modele if modele in images.MODELES else None)
    return {"ok": True}


@router.get("/api/images")
def lister():
    return {"images": [_image(m) for m in images.lister(_qui())]}


@router.post("/api/images/creer")
async def creer(req: Request):
    b = await req.json()
    demande = str(b.get("prompt") or "").strip()
    if not demande:
        raise HTTPException(400, "Décris l'image à créer.")
    mid = b["modele"] if b.get("modele") in images.IMAGES else images.conseil(demande, bool(b.get("sources")))
    if not images.installee(mid):
        raise HTTPException(400, "La création d'images n'est pas installée.")
    if b.get("sources") and not images.MODELES[mid]["retouche"]:
        raise HTTPException(400, "Ce modèle ne sait pas retoucher une image : choisis-en un autre.")
    sources = []
    for iid in (b.get("sources") or [])[:images.REFS_MAX]:
        d, _ = _trouver(iid)
        sources.append((iid, (d / "image.png").read_bytes()))
    prompt, m = demande, _modele(b.get("redacteur")) if b.get("preciser", True) else None
    if m:
        rt = await contexte(m)
        prompt = await images.preciser(rt, demande, bool(sources)) or demande
    n = b.get("n") if b.get("n") in (1, 2, 3, 4) else 1
    seed = b.get("seed") if isinstance(b.get("seed"), int) and not isinstance(b.get("seed"), bool) else None
    try:
        return _public(images.lancer(prompt, b.get("format"), sources, n, _qui(), seed, demande, mid))
    except images.ImageError as e:
        raise HTTPException(429, str(e)) from e


def _travail(tid: str) -> dict:
    t = images.TRAVAUX.get(tid)
    if not t or t["owner"] != _qui():
        raise HTTPException(404, "Création introuvable.")
    return t


@router.get("/api/images/travaux/{tid}")
def suivre(tid: str):
    return _public(_travail(tid))


@router.post("/api/images/travaux/{tid}/arreter")
def arreter(tid: str):
    _travail(tid)["arret"] = True
    return {"ok": True}


@router.post("/api/images/importer")
async def importer(file: UploadFile):
    """Une photo ou une image de la personne entre dans sa galerie, pour être retouchée."""
    data = await file.read()
    if len(data) > 50e6:
        raise HTTPException(413, "Fichier trop volumineux (50 Mo max).")
    try:
        png = await asyncio.to_thread(images.preparer, data, 2048)
    except images.ImageError as e:
        raise HTTPException(415, str(e)) from e
    nom = re.sub(r"[^\w.\- ]", "_", file.filename or "")[:80]
    return _image(await asyncio.to_thread(lambda: images.enregistrer(png, _qui(), demande=nom, prompt="", seed=None, modele=None, format=None, sources=[])))


@router.get("/api/images/{iid}/{quoi}")
def fichier(iid: str, quoi: str):
    d, _ = _trouver(iid)
    if quoi not in ("image.png", "vignette.jpg"):
        raise HTTPException(404)
    return FileResponse(d / quoi, headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.delete("/api/images/{iid}")
def supprimer(iid: str):
    _trouver(iid)
    images.supprimer(iid, _qui())
    return {"ok": True}
