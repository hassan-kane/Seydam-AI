"""Navigateur intégré : liaison en direct avec l'interface (images de la page dans un sens, clics et touches dans l'autre)."""
from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from . import auth_web, navigateur

router = APIRouter()


@router.get("/api/navigateur/etat")
def etat():
    n = navigateur.ouvert(auth_web.current()["id"])
    return {"disponible": navigateur.disponible(), "ouvert": bool(n), **({"url": n.etat()["url"]} if n else {})}


def _agir(n: navigateur.Nav, m: dict) -> None:
    t = m.get("t")
    if t == "souris":
        n.souris(m["g"], m["x"], m["y"], str(m.get("b") or "left"), int(m.get("n") or 1), float(m.get("dy") or 0), float(m.get("dx") or 0), int(m.get("m") or 0))
    elif t == "touche":
        n.clavier(str(m["k"]), bool(m.get("bas", True)), str(m.get("c") or ""), int(m.get("m") or 0))
    elif t == "texte":
        n.ecrire(str(m.get("v") or ""))
    elif t == "ouvrir":
        n.ouvrir(str(m.get("url") or ""))
    elif t in ("reculer", "avancer"):
        n.aller(-1 if t == "reculer" else 1)
    elif t == "recharger":
        n.recharger()
    elif t == "panneau":
        n.ajuster(float(m["w"]), float(m["h"]))
    elif t == "appareil":
        n.regler(str(m.get("v")))


@router.websocket("/api/navigateur/ws")
async def ws(sock: WebSocket):
    """Réservé à l'interface de Seydam : la garde a déjà vérifié la session, les droits et l'origine."""
    await sock.accept()
    uid, cle, boucle = auth_web.current()["id"], uuid.uuid4().hex, asyncio.get_running_loop()
    file: asyncio.Queue = asyncio.Queue()
    image: list = [None]            # seule la dernière image compte : une liaison lente saute des images, sans retard qui s'accumule

    def nouveau(x) -> None:         # appelé depuis le fil du navigateur
        def poser():
            if isinstance(x, bytes):
                attend, image[0] = image[0] is not None, x
                if attend:
                    return
                file.put_nowait(None)
            else:
                file.put_nowait(x)
        boucle.call_soon_threadsafe(poser)

    async def envoyer():
        while True:
            x = await file.get()
            if x is None:
                x, image[0] = image[0], None
                await sock.send_bytes(x)
            else:
                await sock.send_text(json.dumps(x, ensure_ascii=False))

    n = None
    envoi = asyncio.create_task(envoyer())
    try:
        n = await asyncio.to_thread(navigateur.obtenir, uid)
        await asyncio.to_thread(n.regarder, cle, nouveau)
        while True:
            try:
                m = json.loads(await sock.receive_text())
                await asyncio.to_thread(_agir, n, m)
            except navigateur.NavError as e:
                nouveau({"t": "erreur", "message": str(e)})
            except (KeyError, TypeError, ValueError):
                continue
    except navigateur.NavError as e:
        try:
            await sock.send_text(json.dumps({"t": "erreur", "message": str(e), "fin": True}, ensure_ascii=False))
            await sock.close()
        except (RuntimeError, WebSocketDisconnect):
            pass
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        envoi.cancel()
        if n:
            await asyncio.to_thread(n.partir, cle)
