"""Accès hors de chez soi par le serveur VPN d'une Freebox : raccourci automatique parmi d'autres (cas général : tunnel.py).

Seydam n'est jamais ouvert sur Internet : seul le port WireGuard de la box l'est, et c'est la box qui vérifie la clé du téléphone.
Le téléphone retrouve ensuite Seydam à la même adresse qu'à la maison. Le fichier donné au téléphone ne fait passer dans le tunnel
que ce qui va à cet ordinateur ; le reste de sa navigation suit son chemin habituel.

La personne autorise Seydam sur l'écran de la box, puis lui accorde elle-même le droit de modifier ses réglages. Seydam ne touche
qu'au serveur WireGuard, aux accès qu'il a créés (leur nom commence par « seydam- ») et, sur demande, à l'adresse fixe de cet
ordinateur. L'autorisation reste sur cette machine ; la clé d'un téléphone n'est ni gardée ni journalisée.
"""
from __future__ import annotations

import configparser
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import socket
import ssl
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from . import __version__, auth, auth_web, config, errors, telephone
from .config import P

BASE = "https://mafreebox.freebox.fr"      # nom que chaque Freebox se donne sur son propre réseau
API = "/api/v8"                            # première version qui connaît WireGuard
RACINES = Path(__file__).parent / "certificats" / "freebox.pem"   # autorités de Free, publiées sur dev.freebox.fr
APPLI = "fr.seydam.ai"
PREFIXE = "seydam-"
ATTENTE_MAX = 180
_LOCK = threading.Lock()
_DEMANDE: dict = {}                        # autorisation en cours : jeton, suivi, début (en mémoire seulement)
router = APIRouter()


class DehorsError(Exception):
    def __init__(self, msg: str, code: str = ""):
        super().__init__(msg)
        self.code = code


MESSAGES = {
    "auth_required": "La Freebox a fermé la session. Réessaie.",
    "invalid_token": "La Freebox ne reconnaît plus Seydam : relie-la de nouveau.",
    "pending_token": "Accepte d'abord Seydam sur l'écran de la Freebox.",
    "insufficient_rights": "Il manque le droit de modifier les réglages de la Freebox.",
    "ratelimited": "La Freebox a reçu trop d'essais. Attends quelques minutes.",
    "new_apps_denied": "La Freebox refuse les nouvelles applications. Autorise-les dans Freebox OS (Gestion des accès), puis réessaie.",
    "apps_denied": "La Freebox refuse l'accès aux applications. Autorise-le dans Freebox OS (Gestion des accès), puis réessaie.",
}


# ── Registre (autorisation de la box, sur cette machine seulement) ───────────
def _fichier() -> Path:
    return P.home / "dehors.json"


def _charger() -> dict:
    try:
        return json.loads(_fichier().read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _garder(d: dict) -> None:
    from .mcp import _write_json      # même écriture privée que les secrets des outils connectés
    _write_json(_fichier(), d, private=True)


# ── Échanges avec la box ──────────────────────────────────────────────────────
def _tls() -> ssl.SSLContext:
    c = ssl.create_default_context(cafile=str(RACINES))
    c.verify_flags &= ~ssl.VERIFY_X509_STRICT   # les certificats des Freebox omettent une extension exigée depuis Python 3.13 ; chaîne et nom restent vérifiés
    return c


def _client() -> httpx.Client:
    return httpx.Client(base_url=BASE, verify=_tls(), timeout=8, trust_env=False, follow_redirects=False)


def _demander(c: httpx.Client, methode: str, chemin: str, corps: dict | None = None, brut: bool = False):
    try:
        r = c.request(methode, chemin, json=corps)
    except httpx.HTTPError as e:
        raise DehorsError("La Freebox ne répond pas. Vérifie que cet ordinateur est sur son réseau.", "muette") from e
    if brut and r.status_code == 200:
        return r.text
    try:
        d = r.json()
    except ValueError as e:
        raise DehorsError("La Freebox a répondu de façon inattendue.", "inattendu") from e
    if not isinstance(d, dict) or not d.get("success"):
        code = str((d or {}).get("error_code") or "") if isinstance(d, dict) else ""
        raise DehorsError(MESSAGES.get(code) or "La Freebox a refusé cette demande.", code)
    return d.get("result")


def decouvrir() -> dict | None:
    """La Freebox de ce réseau, ou None (autre box, ou identité non prouvée par les autorités de Free)."""
    try:
        with _client() as c:
            d = c.get("/api_version").json()
        return {"nom": str(d.get("box_model_name") or d.get("device_name") or "Freebox")[:60], "uid": str(d["uid"]),
                "recente": int(str(d.get("api_version") or "0").split(".")[0]) >= 8}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return None


def relier() -> None:
    box = decouvrir()
    if not box:
        raise DehorsError("Aucune Freebox trouvée sur ce réseau.")
    if not box["recente"]:
        raise DehorsError("Cette Freebox n'est pas à jour. Redémarre-la, puis réessaie.")
    with _client() as c:
        r = _demander(c, "POST", f"{API}/login/authorize/", {"app_id": APPLI, "app_name": "Seydam AI", "app_version": __version__,
                                                            "device_name": socket.gethostname()[:40] or "Seydam"})
    with _LOCK:
        _DEMANDE.clear()
        _DEMANDE.update(jeton=r["app_token"], suivi=int(r["track_id"]), uid=box["uid"], debut=time.time())


def suivre() -> str | None:
    """Où en est l'autorisation : « attente », « refus », « delai », ou None s'il n'y en a pas (ou plus : elle vient d'être accordée)."""
    with _LOCK:
        d = dict(_DEMANDE)
    if not d:
        return None
    if time.time() - d["debut"] > ATTENTE_MAX:
        etat = "timeout"
    else:
        with _client() as c:
            etat = _demander(c, "GET", f"{API}/login/authorize/{d['suivi']}").get("status")
    if etat == "pending":
        return "attente"
    with _LOCK:
        if _DEMANDE.get("jeton") != d["jeton"]:      # une autre page a déjà conclu, ou relancé la demande
            return "attente" if _DEMANDE else None
        _DEMANDE.clear()
        if etat == "granted":
            _garder({"jeton": d["jeton"], "uid": d["uid"], "depuis": time.time()})
            return None
    return "delai" if etat == "timeout" else "refus"


@contextmanager
def _session():
    """Session ouverte sur la box, refermée ensuite. Rend (client, droit de modifier)."""
    d = _charger()
    if not d.get("jeton"):
        raise DehorsError("Relie d'abord ta Freebox.", "non_liee")
    with _client() as c:
        defi = _demander(c, "GET", f"{API}/login/")["challenge"]
        r = _demander(c, "POST", f"{API}/login/session/", {"app_id": APPLI, "app_version": __version__,
                      "password": hmac.new(d["jeton"].encode(), defi.encode(), hashlib.sha1).hexdigest()})
        c.headers["X-Fbx-App-Auth"] = r["session_token"]
        try:
            yield c, bool((r.get("permissions") or {}).get("settings"))
        finally:
            try:
                c.post(f"{API}/login/logout/")
            except httpx.HTTPError:
                pass


@contextmanager
def _modifier():
    with _session() as (c, droit):
        if not droit:
            raise DehorsError(MESSAGES["insufficient_rights"], "insufficient_rights")
        yield c


# ── Cet ordinateur ────────────────────────────────────────────────────────────
def _ici() -> str | None:
    """Adresse de cet ordinateur sur le réseau de la box, celle que le téléphone utilise déjà à la maison."""
    for a in telephone.adresses():
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if ip.version == 4 and ip.is_private and not ip.is_loopback and not ip.is_link_local:
            return a
    return None


def _ouvert() -> bool:
    return not auth.is_loopback(auth.LISTEN.get("host") or "127.0.0.1")


def _adresse() -> str | None:
    ip = _ici()
    if not ip or not _ouvert():
        return None
    schema = "https" if (P.home / "tls" / "cert.pem").exists() and not auth.LISTEN.get("proxy") else "http"
    return f"{schema}://{ip}:{config.load()['server']['port']}"


def _bail(c: httpx.Client, ip: str) -> dict | None:
    return next((x for x in _demander(c, "GET", f"{API}/dhcp/dynamic_lease/") or [] if x.get("ip") == ip), None)


def _fixe(c: httpx.Client, ip: str) -> bool:
    return any(x.get("ip") == ip for x in _demander(c, "GET", f"{API}/dhcp/static_lease/") or [])


# ── Accès des téléphones ──────────────────────────────────────────────────────
def _wireguard(c: httpx.Client) -> list[dict]:
    return [u for u in _demander(c, "GET", f"{API}/vpn/user/") or [] if u.get("type") == "wireguard"]


def _login(nom: str, pris: set[str]) -> str:
    s = unicodedata.normalize("NFKD", str(nom or "")).encode("ascii", "ignore").decode().lower()
    s = PREFIXE + (re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:20].strip("-") or "telephone")
    return next(x for x in [s, *(f"{s}-{i}" for i in range(2, 200))] if x not in pris)


def _libre(c: httpx.Client, conf: dict, comptes: list[dict]) -> str:
    """Première adresse du réseau privé de la box que personne n'a réservée."""
    pris = {u.get("ip_reservation") for u in comptes} | {r.get("ip") for r in (_demander(c, "GET", f"{API}/vpn/ip_pool/") or {}).get("reservations") or []}
    a, b = int(ipaddress.IPv4Address(conf["ip_start"])), int(ipaddress.IPv4Address(conf["ip_end"]))
    for n in range(a, min(b, a + 1024) + 1):
        if str(ipaddress.IPv4Address(n)) not in pris:
            return str(ipaddress.IPv4Address(n))
    raise DehorsError("La Freebox n'a plus de place pour un nouvel accès. Retire un appareil.")


def _allumer(c: httpx.Client) -> dict:
    """Allume le serveur WireGuard s'il est éteint. Le port change seulement s'il est hors de la plage de la ligne (adresse partagée)."""
    conf = _demander(c, "GET", f"{API}/vpn/wireguard/config/")
    chg: dict = {}
    if not conf.get("enabled"):
        chg["enabled"] = True
    bas, haut, port = (int(conf.get(k) or 0) for k in ("min_port", "max_port", "port"))
    if bas and haut and not bas <= port <= haut:
        debut = max(bas, 1024)
        if debut > haut:
            raise DehorsError("La Freebox ne propose aucun port utilisable pour le VPN.")
        chg["port"] = debut + secrets.randbelow(haut - debut + 1)
    return _demander(c, "PUT", f"{API}/vpn/wireguard/config/", chg) or conf if chg else conf


def reduire(texte: str, ip: str) -> str:
    """Réglage WireGuard de la box, limité à cet ordinateur : le reste du téléphone ne passe pas par la maison."""
    p = configparser.ConfigParser(interpolation=None, strict=True, delimiters=("=",))
    p.optionxform = str
    try:
        p.read_string(texte)
        moi, pair = p["Interface"], p["Peer"]
        garde = {"Interface": ("PrivateKey", "Address", "MTU"), "Peer": ("PublicKey", "PresharedKey", "Endpoint", "PersistentKeepalive")}
        lignes = {s: {k.lower(): v.strip() for k, v in p[s].items()} for s in garde}
        if not (lignes["Interface"].get("privatekey") and moi and pair and lignes["Peer"].get("publickey") and lignes["Peer"].get("endpoint")):
            raise KeyError
    except (configparser.Error, KeyError) as e:
        raise DehorsError("Le réglage donné par la Freebox est illisible.") from e
    lignes["Peer"].setdefault("persistentkeepalive", "25")
    out = []
    for s, cles in garde.items():
        out += [f"[{s}]", *(f"{k} = {lignes[s][k.lower()]}" for k in cles if lignes[s].get(k.lower()))]
        out += [f"AllowedIPs = {ip}/32"] if s == "Peer" else [""]
    return "\n".join(out) + "\n"


def _reglage(c: httpx.Client, login: str) -> dict:
    ip = _ici()
    if not ip:
        raise DehorsError("Cet ordinateur n'a pas d'adresse sur le réseau de la Freebox.")
    t = reduire(_demander(c, "GET", f"{API}/vpn/download_config/wireguard/{quote(login, safe='')}/plain", brut=True), ip)
    return {"login": login, "texte": t, "svg": telephone._svg(t)}


def _des_notres(login: str) -> str:
    if not re.fullmatch(re.escape(PREFIXE) + r"[a-z0-9-]{1,30}", login or ""):
        raise DehorsError("Cet accès n'a pas été créé par Seydam.")
    return login


def ajouter(nom: str) -> dict:
    if not _adresse():
        raise DehorsError("Ouvre d'abord Seydam à ton réseau : Réglages → Comptes → Réseau, puis redémarre-le.")
    with _LOCK, _modifier() as c:
        conf, comptes = _allumer(c), _wireguard(c)
        tous = {u.get("login") for u in _demander(c, "GET", f"{API}/vpn/user/") or []}
        login = _login(nom, tous)
        _demander(c, "POST", f"{API}/vpn/user/", {"login": login, "type": "wireguard", "ip_reservation": _libre(c, conf, comptes),
                                                  "conf_wireguard": {"keepalive": 25, "psk": True}})
        try:
            return _reglage(c, login)
        except DehorsError:
            _demander(c, "DELETE", f"{API}/vpn/user/{login}")      # pas d'accès ouvert dont personne n'a la clé
            raise


def montrer(login: str) -> dict:
    with _modifier() as c:
        return _reglage(c, _des_notres(login))


def retirer(login: str) -> None:
    with _LOCK, _modifier() as c:
        _demander(c, "DELETE", f"{API}/vpn/user/{_des_notres(login)}")


def allumer(actif: bool) -> None:
    with _LOCK, _modifier() as c:
        if actif:
            _allumer(c)
        else:
            _demander(c, "PUT", f"{API}/vpn/wireguard/config/", {"enabled": False})


def fixer() -> None:
    """Demande à la box de toujours donner la même adresse à cet ordinateur : le réglage du téléphone reste valable."""
    ip = _ici()
    with _LOCK, _modifier() as c:
        if not ip or _fixe(c, ip):
            return
        b = _bail(c, ip)
        if not b:
            raise DehorsError("La Freebox ne connaît pas l'adresse de cet ordinateur : elle est peut-être déjà fixée dans ses propres réglages.")
        _demander(c, "POST", f"{API}/dhcp/static_lease/", {"ip": ip, "mac": b["mac"], "comment": "Seydam AI"})


def etat() -> dict:
    d = _charger()
    out = {"box": None, "liee": bool(d.get("jeton")), "demande": None, "droit": False, "erreur": None, "adresse": _adresse(), "reseau": _ouvert(),
           "actif": False, "acces": [], "autres": 0, "fixe": None, "partagee": False}
    box = decouvrir()
    out["box"] = box and {"nom": box["nom"], "recente": box["recente"]}
    if not box:
        return out
    try:
        out["demande"] = suivre()
        out["liee"] = bool((d := _charger()).get("jeton"))
        if not out["liee"] or out["demande"] == "attente":
            return out
        if d.get("uid") != box["uid"]:      # autre box (déménagement, échange) : son autorisation ne vaut plus rien ici
            raise DehorsError("Ce n'est pas la Freebox reliée : relie celle-ci.", "autre_box")
        with _session() as (c, droit):
            conf = _demander(c, "GET", f"{API}/vpn/wireguard/config/")
            la = {x.get("user"): x for x in _demander(c, "GET", f"{API}/vpn/connection/") or [] if x.get("authenticated")}
            comptes, ip = _wireguard(c), _ici()
            miens = [u for u in comptes if str(u.get("login") or "").startswith(PREFIXE)]
            bas, haut = int(conf.get("min_port") or 0), int(conf.get("max_port") or 0)
            out.update(droit=droit, actif=bool(conf.get("enabled")), autres=len(comptes) - len(miens), fixe=_fixe(c, ip) if ip else None,
                       partagee=bool(haut and haut - bas < 60000),
                       acces=[{"login": u["login"], "nom": u["login"][len(PREFIXE):], "connecte": u["login"] in la,
                               "depuis": (la.get(u["login"]) or {}).get("auth_time")} for u in miens])
    except DehorsError as e:
        out["erreur"] = {"message": str(e), "code": e.code, "msgCode": errors.classify(str(e))[0]}
    return out


# ── Routes (administrateurs ; auth_web.RULES) ─────────────────────────────────
def _personne(req: Request) -> None:
    """Ces réglages ouvrent une porte sur la maison : une personne connectée, jamais une clé d'API."""
    if not auth_web.SESSION.get() and req.headers.get("authorization"):
        raise HTTPException(403, "Une clé d'API ne peut pas gérer l'accès hors de chez toi.")


def _faire(fn, *a):
    try:
        return fn(*a)
    except DehorsError as e:
        raise HTTPException(400, str(e)) from e
    except (KeyError, TypeError, ValueError) as e:      # réponse de la box sans les champs attendus
        raise HTTPException(502, "La Freebox a répondu de façon inattendue.") from e


def _rendre(d: dict) -> JSONResponse:
    return JSONResponse(d, headers={"Cache-Control": "no-store"})


def _noter(action: str, **k) -> None:
    auth.audit(action, auth_web.current()["id"], None, **k)


@router.get("/api/dehors/freebox")
def lire(req: Request):
    _personne(req)
    return _rendre(_faire(etat))


@router.post("/api/dehors/freebox/relier")
def r_relier(req: Request):
    _personne(req)
    _faire(relier)
    _noter("dehors_demande")
    return _rendre(_faire(etat))


@router.delete("/api/dehors/freebox/relier")
def r_oublier(req: Request):
    _personne(req)
    with _LOCK:
        _DEMANDE.clear()
        _fichier().unlink(missing_ok=True)
    _noter("dehors_oublie")
    return _rendre(_faire(etat))


@router.post("/api/dehors/freebox/acces")
def r_ajouter(req: Request, b: dict = Body(default={})):
    _personne(req)
    r = _faire(ajouter, str(b.get("nom") or "")[:60])
    _noter("dehors_acces_ajoute", acces=r["login"])
    return _rendre({**r, "etat": _faire(etat)})


@router.post("/api/dehors/freebox/acces/{login}/code")
def r_montrer(login: str, req: Request):
    _personne(req)
    r = _faire(montrer, login)
    _noter("dehors_code_montre", acces=login)
    return _rendre(r)


@router.delete("/api/dehors/freebox/acces/{login}")
def r_retirer(login: str, req: Request):
    _personne(req)
    _faire(retirer, login)
    _noter("dehors_acces_retire", acces=login)
    return _rendre(_faire(etat))


@router.put("/api/dehors/freebox")
def r_allumer(req: Request, b: dict = Body(default={})):
    _personne(req)
    _faire(allumer, bool(b.get("actif")))
    _noter("dehors_serveur", actif=bool(b.get("actif")))
    return _rendre(_faire(etat))


@router.post("/api/dehors/freebox/adresse")
def r_fixer(req: Request):
    _personne(req)
    _faire(fixer)
    _noter("dehors_adresse_fixe")
    return _rendre(_faire(etat))
