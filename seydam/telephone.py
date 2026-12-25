"""Connecter un téléphone (ou un autre appareil) sans retaper son mot de passe, et application installable.

Principe : une personne déjà connectée affiche un QR code. Il contient un jeton à usage unique, valable 5 minutes, placé dans
l'ancre de l'adresse (« #tel=… » : jamais envoyée au serveur ni écrite dans un journal). Le téléphone montre le compte,
demande confirmation, puis échange le jeton contre sa propre session, visible et révocable dans Réglages → Compte.

Le jeton n'est gardé que sous forme d'empreinte, en mémoire. Il tombe avec la session qui l'a créé (déconnexion, changement de
mot de passe, compte désactivé)."""
from __future__ import annotations

import io
import secrets
import socket
import threading
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import auth, auth_web

UI = Path(__file__).parent / "ui"
DUREE = 300
METHODE = "téléphone (QR code)"
_LIENS: dict[str, dict] = {}  # empreinte du jeton → compte, session d'origine, expiration
_LOCK = threading.Lock()
router = APIRouter()


def adresses() -> list[str]:
    """Adresses de cette machine, la plus utile d'abord : celle de la carte qui mène au réseau (Wi-Fi, câble), avant celles des
    cartes virtuelles (machines virtuelles, WSL). Aucun paquet n'est envoyé : « connect » en UDP choisit seulement la route."""
    out = auth_web.local_addresses()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # adresse réservée à la documentation
            ip = s.getsockname()[0]
        if not ip.startswith("127."):
            out = [ip] + [a for a in out if a != ip]
    except OSError:
        pass
    return out


def _bases(req: Request) -> list[str]:
    """Adresses à proposer au téléphone : celle qu'utilise déjà la personne si elle passe par le réseau, sinon celles de la machine."""
    h = req.url.hostname or ""
    if auth.LISTEN.get("proxy") or not (auth.is_loopback(h) or h == "localhost"):
        return [auth_web._origin(req)]
    if auth.is_loopback(auth.LISTEN.get("host") or "127.0.0.1"):
        return []
    port = req.url.port or (443 if req.url.scheme == "https" else 80)
    return [f"{req.url.scheme}://{a}:{port}" for a in adresses()]


def _svg(texte: str) -> str:
    import segno
    buf = io.BytesIO()
    segno.make(texte, error="m").save(buf, kind="svg", scale=5, border=3, dark="#000000", light="#ffffff", xmldecl=False, svgns=True, omitsize=True)  # la page donne la taille : sans viewBox, un code dense serait rogné
    return buf.getvalue().decode()


def _purge(now: float) -> None:
    for k in [k for k, v in _LIENS.items() if v["fin"] < now]:
        _LIENS.pop(k)


def _valide(jeton: str, consommer: bool) -> dict:
    """Compte lié à un jeton encore valable (session d'origine ouverte, compte actif), sinon 403."""
    k, now = auth._h(str(jeton or "")), time.time()
    with _LOCK:
        _purge(now)
        lien = _LIENS.pop(k, None) if consommer else _LIENS.get(k)
    if lien:
        d = auth.load()
        u = d["users"].get(lien["uid"])
        if u and not u.get("disabled") and (d["sessions"].get(lien["session"]) or {}).get("uid") == lien["uid"]:
            return u
    raise HTTPException(403, "Ce QR code a expiré ou a déjà servi. Affiche-en un nouveau sur l'ordinateur.")


@router.post("/api/auth/telephone/lien")
def creer_lien(req: Request):
    u, s = auth_web._me(), auth_web.SESSION.get()
    bases = _bases(req)
    if not bases:  # avant la session : sur un ordinateur seul, la connexion automatique n'en ouvre pas
        return {"reseau": False}
    if not s:
        raise HTTPException(400, "Connecte-toi dans un navigateur pour relier un téléphone.")
    jeton, now = secrets.token_urlsafe(24), time.time()
    with _LOCK:
        _purge(now)
        for k in [k for k, v in _LIENS.items() if v["session"] == s["key"]]:  # un seul QR code valable par session
            _LIENS.pop(k)
        _LIENS[auth._h(jeton)] = {"uid": u["id"], "session": s["key"], "fin": now + DUREE}
    auth.audit("telephone_lien", u["id"], auth_web._ip(req))
    liens = [f"{b}/login#tel={jeton}" for b in bases]
    return {"reseau": True, "duree": DUREE, "liens": [{"adresse": b, "lien": x, "svg": _svg(x)} for b, x in zip(bases[:4], liens)],
            "certLocal": req.url.scheme == "https" and not auth.LISTEN.get("proxy") and auth_web.cert_is_self_signed()}


@router.post("/api/auth/telephone/info")
async def info(req: Request):
    u = _valide((await req.json()).get("jeton"), consommer=False)
    return {"nom": u.get("display") or u["name"]}


@router.post("/api/auth/telephone/connexion")
async def connexion(req: Request):
    try:
        u = _valide((await req.json()).get("jeton"), consommer=True)
    except HTTPException:
        auth.audit("telephone_refuse", None, auth_web._ip(req))
        raise
    return auth_web._start_session(req, u, METHODE)


# ── Application installable ───────────────────────────────────────────────────
@router.get("/manifest.webmanifest")
def manifeste():
    return JSONResponse({
        "id": "/", "name": "Seydam AI", "short_name": "Seydam", "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#171615", "theme_color": "#171615",
        "icons": [{"src": "/ui/brand/icone-512.png?v=2", "sizes": "512x512", "type": "image/png"},
                  {"src": "/ui/brand/apple-touch-icon-180.png?v=2", "sizes": "180x180", "type": "image/png"},
                  {"src": "/ui/brand/favicon.svg?v=2", "sizes": "any", "type": "image/svg+xml"}],
    }, media_type="application/manifest+json", headers={"Cache-Control": "max-age=3600"})


@router.get("/sw.js")
def service_worker():
    return FileResponse(UI / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})
