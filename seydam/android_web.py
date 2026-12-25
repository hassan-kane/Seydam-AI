"""Routes du téléphone Android (/api/android) : installation après accord sur la licence, applications, liaison en direct."""
from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect

from . import android, auth, auth_web, errors
from .config import P

router = APIRouter()


def _srv():
    from . import server
    return server


def _uid() -> str:
    return auth_web.current()["id"]


async def _fil(fn, *args):
    try:
        return await asyncio.to_thread(fn, *args)
    except android.AndroidError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/android")
def etat():
    j = max((j for j in _srv().JOBS.values() if j["kind"] == "android"), key=lambda j: j["started"], default=None)
    pourquoi, t, u = android.impossible(), android.courant(_uid()), _uid()
    return {"installe": android.installe(), "octets": android.octets(), "place": android.PLACE, "licence": android.LICENCE, "version": android.VERSION,
            "impossible": pourquoi, "impossibleCode": errors.classify(pourquoi)[0], "peutInstaller": auth_web.can("reglages.admin"),
            "etat": t.etat if t else "arret", "occupe": android.occupe(u),
            "installation": j and {**{k: j[k] for k in ("id", "status", "done", "total", "error")}, "errorCode": errors.classify(j["error"])[0]}}


@router.post("/api/android/installer")
def installer(b: dict):
    if b.get("licence") != android.LICENCE["date"]:      # la personne accepte elle-même, et la version qu'elle a eue sous les yeux
        raise HTTPException(400, "Lis et accepte d'abord la licence du kit Android.")
    if (why := android.impossible()):
        raise HTTPException(400, why)
    s, qui = _srv(), _uid()
    if (j := next((j for j in s.JOBS.values() if j["kind"] == "android" and j["status"] == "running"), None)):
        return j
    auth.audit("android_licence", qui, licence=android.LICENCE["date"])
    return s.job("android", "Téléphone Android", lambda progress, _j: android.installer(qui, progress))


@router.delete("/api/android/installer")
async def retirer():
    if any(j["kind"] == "android" and j["status"] == "running" for j in _srv().JOBS.values()):
        raise HTTPException(409, "L'installation du téléphone est en cours.")
    await _fil(android.retirer)
    return {"ok": True}


@router.post("/api/android/demarrer")
async def demarrer():
    return {"etat": (await _fil(android.demarrer, _uid())).etat}


@router.post("/api/android/arreter")
async def arreter():
    if android.courant(_uid()):
        await _fil(android.arreter)
    return {"ok": True}


@router.post("/api/android/applications")
async def applications(req: Request):
    """Applications du téléphone, et celles que le projet ouvert a construites."""
    b = await req.json()
    du_projet = await _fil(android.apks, _srv()._project(b)[0]) if b.get("path") else []
    return {"installees": await _fil(android.exiger(_uid()).applications) if android.courant(_uid()) else [], "projet": du_projet}


@router.post("/api/android/application")
async def application(req: Request):
    b = await req.json()
    t, geste = await _fil(android.exiger, _uid()), b.get("geste")
    if geste == "ouvrir":
        await _fil(t.ouvrir, str(b.get("paquet") or ""))
    elif geste == "enlever":
        await _fil(t.enlever, str(b.get("paquet") or ""))
    elif geste == "page":
        await _fil(t.page, str(b.get("url") or ""))
    elif geste == "projet":                                # une application construite dans le projet
        racine, _ = _srv()._project(b)
        if str(b.get("fichier")) not in {a["fichier"] for a in await _fil(android.apks, racine)}:
            raise HTTPException(404, "Application introuvable dans ce projet.")
        return {"paquet": await _fil(t.poser, racine / b["fichier"])}
    else:
        raise HTTPException(400, "Action inconnue.")
    return {"ok": True}


@router.post("/api/android/apk")
async def apk(req: Request):
    """Fichier .apk envoyé tel quel (une application dépasse vite la limite des autres requêtes)."""
    t = await _fil(android.exiger, _uid())
    P.downloads.mkdir(parents=True, exist_ok=True)
    f, n = P.downloads / f"essai-{uuid.uuid4().hex}.apk", 0
    try:
        with open(f, "wb") as sortie:
            async for bloc in req.stream():
                n += len(bloc)
                if n > android.MAX_APK:
                    raise HTTPException(413, "Application trop volumineuse (2 Go au plus).")
                sortie.write(bloc)
        return {"paquet": await _fil(t.poser, f)}
    finally:
        f.unlink(missing_ok=True)


def _agir(t: android.Telephone, m: dict) -> None:
    g = m.get("t")
    if g == "doigt":
        t.toucher(m["x"], m["y"], bool(m["bas"]))
    elif g == "touche":
        t.touche(str(m["k"]))
    elif g == "texte":
        t.ecrire(str(m.get("v") or ""))
    elif g == "tourner":
        t.tourner(bool(m.get("v")))
    elif g == "vider":
        t.pannes.clear()


@router.websocket("/api/android/ws")
async def ws(sock: WebSocket):
    """Réservé à l'interface de Seydam : la garde a déjà vérifié la session, les droits et l'origine."""
    await sock.accept()
    cle, boucle = uuid.uuid4().hex, asyncio.get_running_loop()
    file: asyncio.Queue = asyncio.Queue()
    image: list = [None]            # seule la dernière image compte : une liaison lente en saute, sans retard qui s'accumule

    def nouveau(x) -> None:         # appelé depuis les fils du téléphone
        def poser():
            if isinstance(x, bytes):
                attend, image[0] = image[0] is not None, x
                if not attend:
                    file.put_nowait(None)
            else:
                file.put_nowait(x)
        try:
            boucle.call_soon_threadsafe(poser)
        except RuntimeError:        # Seydam s'arrête
            pass

    async def envoyer():
        while True:
            x = await file.get()
            if x is None:
                x, image[0] = image[0], None
                await sock.send_bytes(x)
            else:
                if x.get("erreur"):
                    x = {**x, **{k: v for k, v in errors.body(x["erreur"]).items() if k != "detail"}}
                await sock.send_text(json.dumps(x, ensure_ascii=False))

    t = android.courant(_uid())
    if not t:
        return await sock.close()
    envoi = asyncio.create_task(envoyer())
    try:
        premier = json.loads(await sock.receive_text())    # hauteur affichée : inutile d'envoyer plus de points
        await asyncio.to_thread(t.regarder, cle, nouveau, premier.get("h") or 900)
        while True:
            m = json.loads(await sock.receive_text())
            try:
                if m.get("t") == "hauteur":
                    await asyncio.to_thread(t.regarder, cle, nouveau, m["h"])
                else:
                    await asyncio.to_thread(_agir, t, m)
            except android.AndroidError as e:
                nouveau({"t": "erreur", "erreur": str(e)})
            except (KeyError, TypeError, ValueError):
                continue
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        envoi.cancel()
        t.partir(cle)               # sans attendre : une liaison coupée net est aussi oubliée
