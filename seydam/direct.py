"""Synchronisation en direct entre les appareils d'une même personne, et « Continuer sur un autre appareil ».

Chaque page ouverte garde un flux (`GET /api/direct`, SSE). Il ne transporte que des signaux (« cette conversation a changé »,
« une réponse démarre ou finit ») : la page relit ensuite les données par les routes habituelles, avec leurs contrôles d'accès.
Un signal n'est envoyé qu'aux comptes qui ont accès à la conversation.

« Continuer » envoie à un autre appareil du même compte la conversation à ouvrir et, s'il y en a un, le brouillon. Rien n'est
écrit sur le disque : l'envoi reste en mémoire au plus une heure, jusqu'au prochain passage de l'appareil.

Le flux s'arrête dès que la session est fermée, que le compte est désactivé ou que la connexion automatique ne s'applique plus."""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from . import auth, auth_web, store, taches

BATTEMENT = 15.0        # ligne vide régulière : garde la connexion ouverte et revérifie la session
REGROUPER = 0.25        # plusieurs enregistrements rapprochés ne font qu'un signal
GARDE_ENVOI = 3600
RECENT = 14 * 86400     # appareils proposés : vus dans les deux dernières semaines
MAX_BROUILLON = 20000
MAX_CANAUX = 24         # pages ouvertes par compte ; au-delà, la plus ancienne est fermée
router = APIRouter()
_LOCK = threading.Lock()
_CANAUX: list["Canal"] = []
_ENVOIS: dict[str, dict] = {}   # session destinataire → dernier envoi pas encore reçu


class Canal:
    """Une page ouverte. Les signaux peuvent venir d'un autre fil (analyse, tâche programmée) : ils passent par la boucle."""

    def __init__(self, uid: str, session: str | None, ip: str | None):
        self.uid, self.session, self.ip = uid, session, ip
        self.loop = asyncio.get_running_loop()
        self.attente: dict[tuple, dict] = {}
        self.reveil = asyncio.Event()
        self.ferme = False

    def recevoir(self, cle: tuple, ev: dict) -> None:
        self.attente[cle] = ev
        self.reveil.set()

    def compte(self) -> dict | None:
        """Compte encore autorisé à écouter, relu à chaque envoi."""
        if self.session is None:
            u = auth.solo_user(self.ip)
            return u if u and u["id"] == self.uid else None
        d = auth.load()
        u = d["users"].get(self.uid)
        s = d["sessions"].get(self.session)
        return u if u and not u.get("disabled") and s and s["uid"] == self.uid else None


def _diffuser(cle: tuple, ev: dict, garder=lambda c: True) -> None:
    with _LOCK:
        canaux = [c for c in _CANAUX if garder(c)]
    for c in canaux:
        try:
            c.loop.call_soon_threadsafe(c.recevoir, cle, ev)
        except RuntimeError:  # boucle déjà fermée (arrêt du serveur)
            pass


def fermer_tout() -> None:
    """Arrêt du serveur : chaque flux se termine de lui-même, sinon l'arrêt attendrait la fermeture des pages."""
    with _LOCK:
        canaux = list(_CANAUX)
    for c in canaux:
        c.ferme = True
        c.reveil.set()


def _conversation(quoi: str, c: dict) -> None:
    ev = {"type": quoi, "id": c["id"], "_c": {k: c.get(k) for k in ("id", "owner", "shares")}}
    _diffuser(("conv", c["id"]), ev)


def _tache(t) -> None:
    _diffuser(("tache", t.cid), {"type": "tache", "id": t.cid})


store.ECOUTEURS.append(_conversation)
taches.ECOUTEURS.append(_tache)


def _visible(ev: dict, u: dict) -> bool:
    if ev["type"] == "ouvrir":
        return True
    c = ev.get("_c") or store.get(ev["id"])
    return bool(c and auth.access(c, u))


def _prendre_envoi(session: str | None) -> dict | None:
    with _LOCK:
        for k in [k for k, e in _ENVOIS.items() if time.time() - e["t"] > GARDE_ENVOI]:
            _ENVOIS.pop(k)
        return _ENVOIS.pop(session, None) if session else None


def _ligne(ev: dict) -> str:
    return "data: " + json.dumps({k: v for k, v in ev.items() if k not in ("_c", "t")}, ensure_ascii=False) + "\n\n"


async def flux(canal: Canal):
    """Signaux d'une page, jusqu'à sa fermeture ou la fin de sa session."""
    with _LOCK:
        _CANAUX.append(canal)
        for vieux in [c for c in _CANAUX if c.uid == canal.uid][:-MAX_CANAUX]:
            vieux.ferme = True
            vieux.loop.call_soon_threadsafe(vieux.reveil.set)
    canal.reveil.set()   # un envoi attend peut-être déjà cet appareil
    try:
        yield _ligne({"type": "pret"})
        while True:
            try:
                await asyncio.wait_for(canal.reveil.wait(), BATTEMENT)
                if canal.attente and not canal.ferme:
                    await asyncio.sleep(REGROUPER)
            except asyncio.TimeoutError:
                yield ": ok\n\n"
            canal.reveil.clear()
            u = canal.compte()
            if not u or canal.ferme:
                return
            evs, canal.attente = list(canal.attente.values()), {}
            for ev in evs:
                if _visible(ev, u):
                    yield _ligne(ev)
            envoi = _prendre_envoi(canal.session)
            if envoi:
                yield _ligne(envoi)
    finally:
        with _LOCK:
            if canal in _CANAUX:
                _CANAUX.remove(canal)


@router.get("/api/direct")
async def direct():
    u, s, ip = auth_web.current(), auth_web.SESSION.get(), auth_web.CLIENT.get()
    canal = Canal(u["id"], s and s["key"], ip)
    if not canal.compte():  # clé d'API : pas d'appareil à synchroniser
        raise HTTPException(403, "Connecte-toi dans un navigateur pour suivre tes appareils.")
    return StreamingResponse(flux(canal), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ── Continuer sur un autre appareil ───────────────────────────────────────────
SYSTEMES = ((r"iPhone", "iPhone", "tel"), (r"iPad", "iPad", "tel"), (r"Android", "Android", "tel"), (r"Windows", "Windows", "pc"),
            (r"Macintosh|Mac OS", "Mac", "pc"), (r"CrOS", "ChromeOS", "pc"), (r"Linux", "Linux", "pc"))
NAVIGATEURS = ((r"Edg", "Edge"), (r"OPR|Opera", "Opera"), (r"SamsungBrowser", "Samsung Internet"), (r"Firefox|FxiOS", "Firefox"),
               (r"Chrome|CriOS", "Chrome"), (r"Safari", "Safari"))


def nom_appareil(ua: str) -> tuple[str, str]:
    """Nom lisible et type (tel, pc) d'un appareil, d'après ce que son navigateur déclare."""
    nom, genre = next(((n, g) for r, n, g in SYSTEMES if re.search(r, ua or "")), ("", "pc"))
    nav = next((n for r, n in NAVIGATEURS if re.search(r, ua or "")), "")
    return " · ".join(x for x in (nom, nav) if x), genre


def _autres(uid: str, session: str | None) -> list[dict]:
    now = time.time()
    return [s for s in auth.list_sessions(uid, session) if not s["current"] and now - s["last"] < RECENT] if session else []


def nombre_autres() -> int:
    """Pour afficher ou non le bouton « Continuer »."""
    s = auth_web.SESSION.get()
    return len(_autres(auth_web.current()["id"], s and s["key"]))


@router.get("/api/appareils")
def appareils():
    s = auth_web.SESSION.get()
    with _LOCK:
        ouverts = {c.session for c in _CANAUX}
    out = []
    for x in _autres(auth_web.current()["id"], s and s["key"]):
        nom, genre = nom_appareil(x["ua"])
        out.append({"id": x["id"], "nom": nom, "genre": genre, "vu": x["last"], "ouvert": x["key"] in ouverts})
    return {"appareils": sorted(out, key=lambda a: not a["ouvert"])}


@router.post("/api/appareils/{aid}/ouvrir")
async def ouvrir(aid: str, req: Request):
    b = await req.json()
    s = auth_web.SESSION.get()
    cible = next((x for x in _autres(auth_web.current()["id"], s and s["key"]) if x["id"] == aid), None)
    if not cible:
        raise HTTPException(404, "Cet appareil n'est plus connecté à ton compte.")
    cid, brouillon = b.get("conversationId") or None, b.get("brouillon") or ""
    if not isinstance(brouillon, str) or len(brouillon) > MAX_BROUILLON:
        raise HTTPException(400, "Brouillon trop long pour être envoyé à un autre appareil.")
    titre = auth_web.conv_access(store.get(str(cid)), "read")["title"] if cid else ""
    if not cid and not brouillon.strip():
        raise HTTPException(400, "Ouvre une conversation ou écris un message avant de continuer ailleurs.")
    k = cible["key"]
    with _LOCK:
        _ENVOIS[k] = {"type": "ouvrir", "id": cid, "titre": titre, "brouillon": brouillon, "de": nom_appareil(s["ua"])[0], "t": time.time()}
        canaux = [c for c in _CANAUX if c.session == k]
    if canaux:  # la page ouverte le plus récemment
        canaux[-1].loop.call_soon_threadsafe(canaux[-1].reveil.set)
    return {"ok": True, "ouvert": bool(canaux)}
