"""Routes du montage vidéo (espace « Image et vidéo » du Studio). Chaque compte ne voit que ses montages."""
from __future__ import annotations

import asyncio
import re
import shutil
import uuid
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse

from . import auth_web, config, errors, images, images_web, video

router = APIRouter()
_qui, _srv = images_web._qui, images_web._srv
IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff", ".gif")


def _projet(pid: str) -> dict:
    try:
        return video.trouver(pid, _qui())
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


def _faire(fn, *a):
    try:
        return fn(*a)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except video.VideoError as e:
        raise HTTPException(400, str(e)) from e


def _travail(t: dict) -> dict:
    return {**{k: t[k] for k in ("id", "projet", "quoi", "etat", "etape", "fait", "erreur", "resultat")}, "erreurCode": errors.classify(t["erreur"])[0]}


def _public(p: dict) -> dict:
    d = video.racine() / p["id"]
    export = next(iter(d.glob("export.*")), None)
    medias = {k: {x: m.get(x) for x in ("nom", "type", "duree", "son", "w", "h", "paroles")} for k, m in p["medias"].items()}
    return {"id": p["id"], "nom": p["nom"], "medias": medias, "montage": video.valider(p["montage"], p["medias"]), "modifie": p["modifie"],
            "export": export and {"nom": export.name, "octets": export.stat().st_size, "date": export.stat().st_mtime},
            "travaux": [_travail(t) for t in video.TRAVAUX.values() if t["projet"] == p["id"] and t["etat"] == "encours"]}


@router.get("/api/video/etat")
def etat():
    j = max((j for j in _srv().JOBS.values() if j["kind"] == "video"), key=lambda j: j["started"], default=None)
    b, m = video.binaire(), images_web._modele()
    return {"installe": video.installe(), "octets": b[1] if b else None, "peutInstaller": auth_web.can("reglages.admin"), "texte": video.capacites()["texte"],
            "dictee": bool(config.load()["voice"].get("installed")),
            "creation": {"installe": images.installee(images.VIDEO), "octets": images.taille(images.VIDEO), "lente": images.lente(), "impossible": (pq := images.impossible()),
                         "impossibleCode": errors.classify(pq)[0], "nom": images.MODELES[images.VIDEO]["nom"], "durees": list(images.DUREES_VIDEO)},
            "installation": j and {**{k: j[k] for k in ("id", "status", "done", "total", "error")}, "errorCode": errors.classify(j["error"])[0]},
            "redacteurs": images_web.redacteurs(), "redacteur": m and {"nom": m.get("name"), "distant": bool(m.get("remote"))}}


@router.post("/api/video/installer")
def installer():
    s = _srv()
    return next((j for j in s.JOBS.values() if j["kind"] == "video" and j["status"] == "running"), None) \
        or s.job("video", "Montage vidéo", lambda progress, _j: video.installer(progress))


@router.get("/api/video/travaux/{tid}")
def suivre(tid: str):
    t = video.TRAVAUX.get(tid)
    if not t or t["owner"] != _qui():
        raise HTTPException(404, "Travail introuvable.")
    return _travail(t)


@router.post("/api/video/travaux/{tid}/arreter")
def arreter(tid: str):
    suivre(tid)
    video.TRAVAUX[tid]["arret"] = True
    return {"ok": True}


@router.get("/api/video")
def lister():
    out = []
    for p in video.lister(_qui()):
        m = video.valider(p["montage"], p["medias"])
        out.append({"id": p["id"], "nom": p["nom"], "modifie": p["modifie"], "duree": m["duree"], "plans": len(m["plans"]), "vignette": m["plans"][0]["media"] if m["plans"] else None})
    return {"montages": out}


@router.post("/api/video")
async def creer(req: Request):
    return _public(video.creer(str((await req.json()).get("nom") or ""), _qui()))


@router.get("/api/video/{pid}")
def lire(pid: str):
    return _public(_projet(pid))


@router.put("/api/video/{pid}")
async def modifier(pid: str, req: Request):
    b = await req.json()

    def fn(p):
        if isinstance(b.get("nom"), str) and b["nom"].strip():
            p["nom"] = b["nom"].strip()[:80]
        if isinstance(b.get("montage"), dict):
            p["montage"] = video.valider(b["montage"], p["medias"])
    return _public(_faire(video.changer, pid, _qui(), fn))


@router.delete("/api/video/{pid}")
def supprimer(pid: str):
    _faire(video.supprimer, pid, _qui())
    return {"ok": True}


@router.post("/api/video/{pid}/medias")
async def importer(pid: str, file: UploadFile):
    p = _projet(pid)
    if not video.installe():
        raise HTTPException(400, "L'outil vidéo n'est pas installé.")
    if file.size and file.size > video.OCTETS_MAX:
        raise HTTPException(413, "Fichier trop volumineux (8 Go max).")
    nom = re.sub(r"[\x00-\x1f/\\]", "_", file.filename or "")[:120] or "fichier"
    ext = "." + nom.rsplit(".", 1)[-1].lower() if "." in nom else ""
    if ext in IMAGES:
        data = await file.read(50 * 1000 * 1000 + 1)
        if len(data) > 50e6:
            raise HTTPException(413, "Fichier trop volumineux (50 Mo max).")
        await asyncio.to_thread(_faire, video.ajouter_image, p, data, nom)
        return {"projet": _public(_projet(pid))}
    tmp = video.racine() / pid / f"recu-{uuid.uuid4().hex[:8]}{re.sub(r'[^a-z0-9.]', '', ext)[:6]}"

    def copier():
        if shutil.disk_usage(video.racine()).free < (file.size or 0) * 2 + 10 ** 9:
            raise HTTPException(507, "Plus assez de place sur le disque.")
        with open(tmp, "wb") as f:
            shutil.copyfileobj(file.file, f, 1 << 20)
    await asyncio.to_thread(copier)

    def fn(t):
        try:
            return video.ajouter(p, tmp, nom, t)
        finally:
            tmp.unlink(missing_ok=True)
    return {"travail": _travail(_faire(video.lancer, "import", p, fn))}


@router.post("/api/video/{pid}/image/{iid}")
def depuis_galerie(pid: str, iid: str):
    """Une image créée dans Seydam rejoint le montage."""
    p = _projet(pid)
    d, m = images_web._trouver(iid)
    _faire(video.ajouter_image, p, (d / "image.png").read_bytes(), m.get("demande") or "image")
    return _public(_projet(pid))


@router.delete("/api/video/{pid}/medias/{mid}")
def retirer(pid: str, mid: str):
    return _public(_faire(video.changer, pid, _qui(), lambda p: video.retirer_media(p, mid)))


@router.get("/api/video/{pid}/medias/{mid}/{quoi}")
def media(pid: str, mid: str, quoi: str):
    p = _projet(pid)
    m = p["medias"].get(mid)
    if not m or quoi not in ("lire", "bande.jpg"):
        raise HTTPException(404)
    f = video.racine() / pid / "medias" / (m.get("apercu") or m["fichier"] if quoi == "lire" or m["type"] == "image" else f"{mid}.bande.jpg")
    if not f.exists():
        raise HTTPException(404)
    genre = {".mp4": "video/mp4", ".mov": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".png": "image/png", ".jpg": "image/jpeg", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
             ".ogg": "audio/ogg", ".flac": "audio/flac"}.get(f.suffix.lower(), "application/octet-stream")
    return FileResponse(f, media_type=genre, headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.post("/api/video/{pid}/silences/{plan}")
def silences(pid: str, plan: str):
    p = _projet(pid)
    m = _faire(video.sans_silences, p, plan)
    return _public(video.changer(pid, _qui(), lambda q: q.update(montage=video.valider(m, q["medias"]))))


@router.post("/api/video/{pid}/paroles")
async def paroles(pid: str, req: Request):
    """Transcrit les médias montés qui parlent et n'ont pas encore de paroles ; puis affiche les sous-titres."""
    b, p, moi = await req.json(), _projet(pid), _qui()
    langue = b.get("langue") if re.fullmatch(r"[a-z]{2}|auto", str(b.get("langue"))) else "auto"
    vises = [k for k in dict.fromkeys(x["media"] for x in video.valider(p["montage"], p["medias"])["plans"]) if p["medias"][k]["son"] and (b.get("refaire") or not p["medias"][k].get("paroles"))]

    def fn(t):
        for k in vises:
            r = video.transcrire(p, k, langue, t)
            video.changer(pid, moi, lambda q, k=k, r=r: q["medias"].get(k, {}).update(paroles=r))
        video.changer(pid, moi, lambda q: q["montage"].update(soustitres={**q["montage"]["soustitres"], "actif": True}))
    return _travail(_faire(video.lancer, "paroles", p, fn))


@router.put("/api/video/{pid}/paroles/{mid}")
async def corriger(pid: str, mid: str, req: Request):
    """Corrections de la personne : {i: texte} ; un texte vide retire la ligne."""
    b = await req.json()

    def fn(p):
        md = p["medias"].get(mid)
        if not md or not isinstance(b, dict):
            raise video.VideoError("Média introuvable.")
        md["paroles"] = [{**s, "t": str(b.get(str(i), s["t"]))[:300]} for i, s in enumerate(md.get("paroles") or [])]
    return _public(_faire(video.changer, pid, _qui(), fn))


@router.post("/api/video/{pid}/demander")
async def demander(pid: str, req: Request):
    """« Raccourcis à 30 secondes », « ajoute un titre au début »… : le modèle propose, la page montre et sait annuler."""
    b = await req.json()
    p, demande = _projet(pid), str(b.get("demande") or "").strip()
    m = images_web._modele(b.get("redacteur"))
    if not demande:
        raise HTTPException(400, "Dis ce qu'il faut changer.")
    if not m:
        raise HTTPException(400, "Aucun modèle n'est prêt : choisis-en un, puis réessaie.")
    rt = await images_web.contexte(m)
    p["montage"] = video.valider(p["montage"], p["medias"])
    try:
        nouveau, reponse = await video.demander(rt, p, demande)
    except video.VideoError as e:
        raise HTTPException(502, str(e)) from e
    q = await asyncio.to_thread(_faire, video.changer, pid, _qui(), lambda q: q.update(montage=video.valider(nouveau, q["medias"])))
    return {"projet": _public(q), "reponse": reponse}


@router.post("/api/video/{pid}/creer")
async def creer_clip(pid: str, req: Request):
    """Une courte vidéo créée d'après une description (et une image de la galerie, si elle est donnée), posée à la fin du montage."""
    b = await req.json()
    p, demande = _projet(pid), str(b.get("prompt") or "").strip()
    if not demande:
        raise HTTPException(400, "Décris la vidéo à créer.")
    if not images.installee(images.VIDEO):
        raise HTTPException(400, "La création de vidéos n'est pas installée.")
    if not video.installe():
        raise HTTPException(400, "L'outil vidéo n'est pas installé.")
    image = None
    if b.get("image"):
        try:
            image = (images.trouver(b["image"], _qui())[0] / "image.png").read_bytes()
        except (LookupError, OSError) as e:
            raise HTTPException(404, "Image introuvable.") from e
    prompt = demande
    if b.get("preciser", True) and (m := images_web._modele(b.get("redacteur"))):
        prompt = await images.preciser(await images_web.contexte(m), demande, False, images.CONSIGNE_VIDEO) or demande
    fmt = b.get("format") if b.get("format") in images.FORMATS_VIDEO else p["montage"].get("format")
    s, sec = _srv(), b.get("secondes")

    def fn(t):
        def suivi(etape, fait, total):  # le calcul compte pour un quart du temps, la finition pour le reste
            part = fait / total if total else 0
            t["fait"] = max(t["fait"], {"sampling": 5 + 20 * part, "tiling": 25 + 68 * part if t["fait"] >= 20 else 0, "encoding": 95}.get(etape, 0))
        try:
            with s.carte_libre():
                data = images.generer_video(prompt, fmt, sec, image, None, suivi, lambda: t["arret"])
        except (images.ImageError, RuntimeError) as e:
            raise video.VideoError(str(e)) from e
        f = video.racine() / pid / f"creation-{t['id']}.webm"
        f.write_bytes(data)
        try:
            return video.ajouter(p, f, demande[:60], t)
        finally:
            f.unlink(missing_ok=True)
    return _travail(_faire(video.lancer, "creation", p, fn))


@router.post("/api/video/{pid}/exporter")
async def exporter(pid: str, req: Request):
    h = (await req.json()).get("hauteur")
    p = _projet(pid)
    if any(t["projet"] == pid and t["quoi"] == "export" and t["etat"] == "encours" for t in video.TRAVAUX.values()):
        raise HTTPException(409, "Cette vidéo est déjà en cours d'export.")
    return _travail(_faire(video.lancer, "export", p, lambda t: video.exporter(p, t, h if h in (720, 1080) else 1080)))


@router.get("/api/video/{pid}/export")
def telecharger(pid: str):
    p = _projet(pid)
    f = next(iter((video.racine() / pid).glob("export.*")), None)
    if not f:
        raise HTTPException(404, "Cette vidéo n'a pas encore été exportée.")
    return FileResponse(f, media_type="video/webm" if f.suffix == ".webm" else "video/mp4", filename=(re.sub(r"[^\w\- ]", "", p["nom"]).strip() or "video") + f.suffix)


@router.get("/api/video/{pid}/soustitres.srt")
def sous_titres(pid: str):
    p = _projet(pid)
    nom = quote((re.sub(r"[^\w\- ]", "", p["nom"]).strip() or "video") + ".srt")
    return PlainTextResponse(video.srt(p), media_type="application/x-subrip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{nom}"})
