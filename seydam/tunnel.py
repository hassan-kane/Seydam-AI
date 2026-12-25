"""Accès hors de chez soi, quelle que soit la box : un tunnel WireGuard tenu par Seydam lui-même.

Le chiffrement n'est pas écrit ici. wireproxy (licence ISC, binaire officiel à empreinte vérifiée) fait tourner wireguard-go, le
WireGuard de référence, dans un simple programme : ni droits d'administrateur, ni carte réseau. Il est téléchargé à la première
ouverture, jamais avant.

Ce qu'un appareil peut atteindre : le port de Seydam, rien d'autre sur l'ordinateur ni sur le réseau. Chaque appareil a sa clé et son
adresse ; le retirer suffit à le couper. La clé privée d'un appareil n'est montrée qu'une fois et n'est pas gardée.

    téléphone ══ WireGuard (UDP) ══ wireproxy ── 127.0.0.1 ── porte (HTTPS) ── garde de Seydam (connexion exigée)

La porte est à part du port habituel : tout ce qui y entre est marqué comme venu de loin (`_Passage`). Sans cela, wireproxy, qui
tourne sur cet ordinateur, ferait passer le téléphone pour la personne assise devant et la connexion automatique s'appliquerait.

Quatre voies : « auto » (la box ouvre le port), « main » (la personne l'ouvre), « ipv6 », et « relais » (Seydam sort vers un serveur
WireGuard que la personne ou son organisation héberge : utile quand rien ne peut entrer).
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import configparser
import contextlib
import ipaddress
import json
import platform
import re
import secrets
import shutil
import socket
import subprocess
import tarfile
import threading
import time
import unicodedata
from pathlib import Path

import httpx
import uvicorn
from fastapi import APIRouter, Body, HTTPException, Request

from . import auth, auth_web, config, dehors, platforms, portail, telephone
from .config import P
from .dehors import DehorsError, _noter, _personne, _rendre
from .util import download, spawn, warn

VERSION = "1.1.3"
SOURCE = f"https://github.com/windtf/wireproxy/releases/download/v{VERSION}/"
COMPOSANTS = {      # système, processeur → archive officielle et empreinte publiée avec la version
    ("windows", "x64"): ("wireproxy_windows_amd64.tar.gz", "bce041ea9fe0f8a3351301dcbe29cdf6a523bb25cf9c62f17ebb5699a8051d0f"),
    ("macos", "x64"): ("wireproxy_darwin_amd64.tar.gz", "5d89742a0f381d9508d3ad828a0d300dceee24fa49015427eaff42a23f7a50bd"),
    ("macos", "arm64"): ("wireproxy_darwin_arm64.tar.gz", "28d34342c48c309b628d9c06ab4efc05b82fba49821f360605c02139c02547a5"),
    ("linux", "x64"): ("wireproxy_linux_amd64.tar.gz", "e88c1d090740373fc606c1bafd81d9a5eadc642cce5667616e20e9d7a444f51c"),
    ("linux", "arm64"): ("wireproxy_linux_arm64.tar.gz", "370e00bd2167960d1ecd1c3c1439715bbaa94a0a110a2040468670c9af6021b6"),
}
MTU = 1280                      # passe partout, y compris en 4G et derrière une adresse partagée
VOIES = ("auto", "main", "ipv6")
RECENT = 180                    # WireGuard renouvelle sa poignée de main toutes les deux minutes environ
RONDE = 30
ILLISIBLE = "Ce réglage WireGuard est illisible. Colle le fichier entier, avec une seule section [Peer]."
_VERROU = threading.RLock()
_VIF: dict = {}                 # ce qui tourne : proc, info, porte, fil, box, renouveler, stop
_BOUCLE: asyncio.AbstractEventLoop | None = None
router = APIRouter()


# ── Registre (secrets : fichier privé, sans copie) ────────────────────────────
def _fichier() -> Path:
    return P.home / "tunnel.json"


def _charger() -> dict:
    try:
        return json.loads(_fichier().read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _garder(d: dict) -> None:
    from .mcp import _write_json
    _write_json(_fichier(), d, private=True)


def _paire() -> tuple[str, str]:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    k = X25519PrivateKey.generate()
    return base64.b64encode(k.private_bytes_raw()).decode(), base64.b64encode(k.public_key().public_bytes_raw()).decode()


def _reseau() -> str:
    """Petit réseau privé du tunnel, tiré au sort : il ne doit pas ressembler à celui d'une maison, d'un hôtel ou de cet ordinateur."""
    ici = {a.rsplit(".", 1)[0] for a in auth_web.local_addresses()}
    while True:
        r = f"10.{64 + secrets.randbelow(128)}.{secrets.randbelow(256)}"
        if r not in ici:
            return r


def _neuf() -> dict:
    return {"cle": _paire()[0], "reseau": _reseau(), "port": 20000 + secrets.randbelow(12000), "voie": None, "actif": False, "adresse": None,
            "portExterne": None, "appareils": [], "relais": None}


def _hote(d: dict) -> str | None:
    """Adresse de Seydam dans le tunnel."""
    if d.get("voie") == "relais":
        return d["relais"]["adresses"][0].split("/")[0]
    return f"{d['reseau']}.1" if d.get("reseau") else None


def _lien(d: dict) -> str | None:
    h = _hote(d)
    return h and f"https://{f'[{h}]' if ':' in h else h}:{config.load()['server']['port']}"


def adresse() -> str | None:
    """Adresse de Seydam pour un appareil passé par le tunnel, s'il est ouvert."""
    return _lien(_charger()) if _VIF.get("proc") else None


# ── Lire un réglage WireGuard donné par une box ou un serveur ─────────────────
def _cle_valide(s: str) -> str:
    if len(base64.b64decode(s, validate=True)) != 32:
        raise ValueError
    return s


def lire_reglage(texte: str) -> dict:
    """Chaque valeur est vérifiée avant de servir : rien du fichier n'est recopié tel quel."""
    p = configparser.ConfigParser(interpolation=None, strict=True, delimiters=("=",), inline_comment_prefixes=("#",))
    try:
        if len(texte) > 8192:
            raise ValueError
        p.read_string(texte.lstrip("\ufeff"))
        moi, pair = p["Interface"], p["Peer"]
        adresses = [str(ipaddress.ip_interface(a.strip())) for a in moi["address"].split(",")]
        bout = pair["endpoint"].strip()
        m = re.fullmatch(r"(?:\[([0-9A-Fa-f:]+)\]|([A-Za-z0-9.-]{1,253})):(\d{1,5})", bout)
        if not m or not 0 < int(m[3]) < 65536 or m[1] and not ipaddress.IPv6Address(m[1]):
            raise ValueError
        mtu = int(moi.get("mtu") or MTU)
        if not 576 <= mtu <= 9000:
            raise ValueError
        return {"cle": _cle_valide(moi["privatekey"].strip()), "adresses": adresses, "mtu": mtu, "serveur": _cle_valide(pair["publickey"].strip()),
                "psk": _cle_valide(pair["presharedkey"].strip()) if pair.get("presharedkey") else None, "bout": bout,
                "permis": [str(ipaddress.ip_network(a.strip(), strict=False)) for a in (pair.get("allowedips") or "").split(",") if a.strip()]}
    except (configparser.Error, KeyError, ValueError, binascii.Error, AttributeError) as e:
        raise DehorsError(ILLISIBLE) from e


def _texte(r: dict, permis: list[str], plus: str = "") -> str:
    return "\n".join(["[Interface]", f"PrivateKey = {r['cle']}", f"Address = {', '.join(r['adresses'])}", f"MTU = {r['mtu']}", "", "[Peer]", f"PublicKey = {r['serveur']}",
                      *([f"PresharedKey = {r['psk']}"] if r["psk"] else []), f"Endpoint = {r['bout']}", "PersistentKeepalive = 25",
                      f"AllowedIPs = {', '.join(permis)}"]) + "\n" + plus


def importer(texte: str) -> dict:
    """Réglage créé par le VPN d'une box, limité à cet ordinateur. Il est rendu, jamais gardé."""
    r = lire_reglage(texte)
    if not dehors._adresse():
        raise DehorsError("Ouvre d'abord Seydam à ton réseau : Réglages → Comptes → Réseau, puis redémarre-le.")
    t = _texte(r, [f"{dehors._ici()}/32"])
    return {"nom": "seydam", "texte": t, "svg": telephone._svg(t), "adresse": dehors._adresse(), "svgAdresse": telephone._svg(dehors._adresse())}


# ── Composant (wireproxy) ─────────────────────────────────────────────────────
def _composant() -> tuple[str, str] | None:
    arm = platform.machine().lower() in ("arm64", "aarch64")
    so = platforms.os_name()
    return COMPOSANTS.get((so, "arm64" if arm and so != "windows" else "x64"))      # Windows sur ARM fait tourner la version x64


def _exe() -> Path:
    return P.home / "tunnel" / f"wireproxy-{VERSION}" / ("wireproxy.exe" if platforms.os_name() == "windows" else "wireproxy")


def installer() -> None:
    if _exe().exists():
        return
    from .engine import verify_sha256
    c = _composant()
    if not c or platform.machine().lower() not in ("amd64", "x86_64", "arm64", "aarch64"):
        raise DehorsError("Le tunnel de Seydam n'existe pas encore pour ce type d'ordinateur.")
    try:
        f = download(SOURCE + c[0], P.downloads / f"{VERSION}-{c[0]}", "Tunnel", lambda _i: None)
        verify_sha256(f, c[1])
        _exe().parent.mkdir(parents=True, exist_ok=True)
        tmp = _exe().with_suffix(".part")
        with tarfile.open(f) as t, t.extractfile(_exe().name) as s, open(tmp, "wb") as d:     # ce fichier-là, et lui seul
            shutil.copyfileobj(s, d)
        tmp.chmod(0o755)
        tmp.replace(_exe())
        f.unlink(missing_ok=True)
    except (RuntimeError, OSError, httpx.HTTPError, tarfile.TarError, KeyError, TypeError) as e:
        warn(f"Tunnel, composant : {e}")
        raise DehorsError("Le composant du tunnel n'a pas pu être téléchargé : réessaie plus tard.") from e


# ── Porte : l'entrée de Seydam pour ce qui sort du tunnel ─────────────────────
class _Passage:
    """Marque chaque demande comme venue de loin. L'adresse affichée dans le journal est celle du tunnel."""

    def __init__(self, app, hote: str):
        self.app, self.hote = app, hote

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope = {**scope, "client": (self.hote, (scope.get("client") or ("", 0))[1]), "seydam_tunnel": self.hote}
        await self.app(scope, receive, send)


class _Porte(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):          # Ctrl+C appartient au serveur principal
        yield


def _ouvrir_porte(hote: str) -> tuple[_Porte, object, int]:
    from .server import app
    if not _BOUCLE or not _BOUCLE.is_running():
        raise DehorsError("Seydam n'est pas prêt : réessaie dans un instant.")
    cert, key = auth_web.ensure_cert()
    prise = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    prise.bind(("127.0.0.1", 0))
    # proxy_headers : sinon, un X-Forwarded-For envoyé par le téléphone serait cru, puisque wireproxy appelle depuis cet ordinateur
    s = _Porte(uvicorn.Config(_Passage(app, hote), log_level="warning", lifespan="off", proxy_headers=False, ssl_certfile=cert, ssl_keyfile=key,
                              timeout_graceful_shutdown=2))
    fil = asyncio.run_coroutine_threadsafe(s.serve([prise]), _BOUCLE)
    fin = time.monotonic() + 10
    while not s.started and not fil.done() and time.monotonic() < fin:
        time.sleep(0.02)
    if not s.started:
        s.should_exit = True
        raise DehorsError("Seydam n'est pas prêt : réessaie dans un instant.")
    return s, fil, prise.getsockname()[1]


# ── Lancer et arrêter ─────────────────────────────────────────────────────────
def _conf(d: dict, porte: int) -> str:
    fin = f"\n[TCPServerTunnel]\nListenPort = {config.load()['server']['port']}\nTarget = 127.0.0.1:{porte}\n"
    if d["voie"] == "relais":
        return _texte(d["relais"], d["relais"]["permis"] or ["0.0.0.0/0", "::/0"], fin)
    pairs = "".join(f"\n[Peer]\nPublicKey = {a['pub']}\nPresharedKey = {a['psk']}\nAllowedIPs = {a['ip']}/32\n" for a in d["appareils"])
    return f"[Interface]\nPrivateKey = {d['cle']}\nAddress = {d['reseau']}.1/32\nListenPort = {d['port']}\nMTU = {MTU}\n{pairs}{fin}"


def _mesures(info: int) -> dict[str, dict]:
    """État de chaque pair, demandé à wireproxy. Il cache lui-même les clés privées."""
    out: dict[str, dict] = {}
    pair: dict = {}
    with httpx.Client(trust_env=False, timeout=2) as c:
        for l in c.get(f"http://127.0.0.1:{info}/metrics").text.splitlines():
            k, _, v = l.partition("=")
            if k == "public_key":
                pair = out[base64.b64encode(bytes.fromhex(v)).decode()] = {}
            else:
                pair[k] = v
    return out


def _lancer(d: dict) -> None:
    """Porte puis wireproxy. Sans appareil, rien à écouter : rien n'est lancé."""
    if _VIF.get("proc") or d["voie"] != "relais" and not d["appareils"]:
        return
    s, fil, porte = _ouvrir_porte(_hote(d))
    with socket.socket() as x:
        x.bind(("127.0.0.1", 0))
        info = x.getsockname()[1]
    f = P.home / "tunnel" / f"{secrets.token_hex(6)}.conf"
    proc = None
    try:
        from .fichiers import ecrire
        ecrire(f, _conf(d, porte), sauvegarde=False, prive=True)
        proc = spawn([str(_exe()), "-s", "-c", str(f), "-i", f"127.0.0.1:{info}"], low_priority=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, cwd=str(f.parent))
        fin = time.monotonic() + 10
        while True:
            try:
                _mesures(info)
                break
            except (httpx.HTTPError, ValueError):
                if proc.poll() is not None or time.monotonic() > fin:
                    raise DehorsError("Le tunnel n'a pas démarré : son port est peut-être déjà pris. Réessaie.") from None
                time.sleep(0.1)
    except (DehorsError, OSError) as e:
        if proc:
            proc.kill()
        s.should_exit = True
        raise e if isinstance(e, DehorsError) else DehorsError("Le tunnel n'a pas démarré : son port est peut-être déjà pris. Réessaie.") from e
    finally:
        f.unlink(missing_ok=True)       # lu au démarrage : les clés ne restent que dans tunnel.json
    _VIF.update(proc=proc, info=info, porte=s, fil=fil)


def _couper() -> None:
    p, s, fil = _VIF.pop("proc", None), _VIF.pop("porte", None), _VIF.pop("fil", None)
    if p:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
    if s:
        s.should_exit = True
        if _BOUCLE and _BOUCLE.is_running():
            with contextlib.suppress(Exception):
                fil.result(5)


def _port(d: dict) -> None:
    """Voie « auto » : la box ouvre ou renouvelle le port. L'adresse Internet notée est celle qu'elle donne."""
    if not _VIF.get("box"):
        gw = portail.passerelle()
        _VIF["box"] = gw and portail.sonder(gw)
    b = _VIF["box"]
    if not b:
        raise DehorsError(portail.MUETTE)
    r = portail.ouvrir(b, d["port"], d.get("portExterne") or d["port"])
    if not portail.publique(r["adresse"]):
        portail.fermer(b, d["port"], r["port"])
        raise DehorsError("Ton adresse Internet est partagée avec d'autres foyers : personne ne peut te joindre directement. Choisis une autre façon.")
    _VIF["renouveler"] = time.monotonic() + max(60, r["duree"] / 2)
    d.update(adresse=r["adresse"], portExterne=r["port"])


def _demarrer(d: dict) -> None:
    if d["voie"] == "auto":
        _port(d)
    elif d["voie"] == "ipv6":
        d["adresse"] = portail.ipv6() or d["adresse"]
    _lancer(d)
    if not _VIF.get("stop"):
        _VIF["stop"] = threading.Event()
        threading.Thread(target=_veiller, args=(_VIF["stop"],), daemon=True, name="tunnel").start()


def _veiller(stop: threading.Event) -> None:
    """Renouvelle l'ouverture du port et relance le tunnel s'il est tombé."""
    while not stop.wait(RONDE):
        with _VERROU:
            if stop.is_set():
                return
            d = _charger()
            if not d.get("actif"):
                return
            try:
                if d["voie"] == "auto" and time.monotonic() >= _VIF.get("renouveler", 0):
                    try:
                        _port(d)
                    except (DehorsError, portail.PortailError):
                        _VIF.pop("box", None)       # box redémarrée ou changée : on la cherche de nouveau au prochain tour
                    _garder(d)
                if _VIF.get("proc") and _VIF["proc"].poll() is not None:
                    _couper()
                _lancer(d)
            except DehorsError as e:
                warn(f"Tunnel : {e}")


def arreter() -> None:
    """Ferme tout sans rien oublier : appelé aussi quand Seydam s'arrête."""
    with _VERROU:
        if _VIF.get("stop"):
            _VIF.pop("stop").set()
        _couper()
        b, d = _VIF.pop("box", None), _charger()
        if b and d.get("portExterne"):
            portail.fermer(b, d["port"], d["portExterne"])
        _VIF.clear()


def brancher(boucle: asyncio.AbstractEventLoop) -> None:
    """Seydam démarre. Un accès laissé ouvert par la personne se rouvre ; sinon, rien ne se passe et rien n'est envoyé."""
    global _BOUCLE
    _BOUCLE = boucle

    def rouvrir():
        with _VERROU:
            d = _charger()
            if not d.get("actif") or auth.needs_setup() or not _exe().exists():
                return
            try:
                _demarrer(d)
                _garder(d)
            except (DehorsError, portail.PortailError) as e:
                warn(f"Tunnel : {e}")
                if not _VIF.get("stop"):            # réseau pas encore là : la ronde réessaie
                    _VIF["stop"] = threading.Event()
                    threading.Thread(target=_veiller, args=(_VIF["stop"],), daemon=True, name="tunnel").start()
    if _charger().get("actif"):
        threading.Thread(target=rouvrir, daemon=True).start()


# ── Ce que la personne demande ────────────────────────────────────────────────
def verifier() -> dict:
    """Ce qui est possible sur ce réseau. Seule la box est interrogée, et rien n'y est changé."""
    gw = portail.passerelle()
    b = gw and portail.sonder(gw)
    ext, v6 = b["externe"] if b else None, portail.ipv6()
    if not gw and portail.publique(seule := auth_web.adresse_principale()):       # serveur directement sur Internet : pas de box à ouvrir
        return {"box": None, "ici": seule, "ouvre": False, "externe": seule, "libre": True, "ipv6": v6, "voie": "main"}
    libre = None if ext is None else portail.publique(ext)
    voie = "relais" if not gw else "auto" if b and libre is not False else ("ipv6" if v6 else "relais") if libre is False else "main"
    return {"box": gw, "ici": gw and portail.moi(gw), "ouvre": bool(b), "externe": ext, "libre": libre, "ipv6": v6, "voie": voie}


def _adresse_internet(s: str) -> str:
    s = str(s or "").strip().strip("[]").lower()
    try:
        ip = ipaddress.ip_address(s)
    except ValueError:
        if not re.fullmatch(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]", s):
            raise DehorsError("Adresse illisible. Exemple : 203.0.113.7 ou maison.exemple.fr.") from None
        if s.rsplit(".", 1)[1] in ("local", "lan", "home", "box", "internal", "localdomain"):
            raise DehorsError("Cette adresse ne marche que chez toi. Il faut l'adresse Internet de ta box.") from None
        return s
    if not portail.publique(s):
        raise DehorsError("Cette adresse ne marche que chez toi. Il faut l'adresse Internet de ta box.")
    return str(ip)


def ouvrir(voie: str, adresse: str = "", port=None) -> None:
    if auth.needs_setup():
        raise DehorsError("Crée d'abord ton compte administrateur (Réglages → Compte).")
    if voie not in VOIES:
        raise DehorsError("Choisis d'abord une façon d'entrer.")
    with _VERROU:
        d = {**_neuf(), **_charger()}
        if voie == "ipv6":
            ou = portail.ipv6()
            if not ou:
                raise DehorsError("Cet ordinateur n'a pas d'adresse IPv6 sur Internet.")
        else:
            ou = _adresse_internet(adresse) if voie == "main" else None
        if port not in (None, "") and voie != "auto":
            if not re.fullmatch(r"\d{4,5}", str(port)) or not 1024 <= int(port) <= 65535:
                raise DehorsError("Choisis un port entre 1024 et 65535.")
            d["port"] = int(port)
        installer()
        arreter()
        d.update(voie=voie, adresse=ou, portExterne=None if voie == "auto" else d["port"])
        _engager(d)


def _engager(d: dict) -> None:
    """L'accès n'est noté ouvert que s'il s'ouvre vraiment."""
    try:
        _demarrer(d)
    except (DehorsError, portail.PortailError):
        arreter()
        raise
    d["actif"] = True
    _garder(d)


def relier(texte: str) -> None:
    """Voie « relais » : Seydam se connecte lui-même au serveur WireGuard indiqué. Rien n'est ouvert ici."""
    if auth.needs_setup():
        raise DehorsError("Crée d'abord ton compte administrateur (Réglages → Compte).")
    r = lire_reglage(texte)
    with _VERROU:
        installer()
        arreter()
        _engager({**_neuf(), **_charger(), "voie": "relais", "relais": r, "adresse": None, "portExterne": None})


def basculer(actif: bool) -> None:
    with _VERROU:
        d = _charger()
        if not d.get("voie"):
            raise DehorsError("Choisis d'abord une façon d'entrer.")
        arreter()
        if actif:
            installer()
            _engager(d)
        else:
            d["actif"] = False
            _garder(d)


def oublier() -> None:
    with _VERROU:
        arreter()
        _fichier().unlink(missing_ok=True)


def _code(d: dict, a: dict, cle: str) -> dict:
    ou = f"[{d['adresse']}]" if ":" in d["adresse"] else d["adresse"]
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    pub = base64.b64encode(X25519PrivateKey.from_private_bytes(base64.b64decode(d["cle"])).public_key().public_bytes_raw()).decode()
    t = _texte({"cle": cle, "adresses": [f"{a['ip']}/32"], "mtu": MTU, "serveur": pub, "psk": a["psk"], "bout": f"{ou}:{d['portExterne']}"}, [f"{d['reseau']}.1/32"])
    return {"id": a["id"], "nom": a["nom"], "texte": t, "svg": telephone._svg(t), "adresse": _lien(d), "svgAdresse": telephone._svg(_lien(d))}


def _pour_appareils() -> dict:
    d = _charger()
    if not d.get("actif") or d["voie"] == "relais":
        raise DehorsError("Ouvre d'abord l'accès.")
    return d


def _appliquer(d: dict) -> None:
    """Le tunnel relit la liste des appareils. Les autres se reconnectent seuls en quelques secondes."""
    _couper()
    _garder(d)
    _lancer(d)


def _cles(d: dict, a: dict) -> str:
    cle, a["pub"] = _paire()
    a.update(psk=base64.b64encode(secrets.token_bytes(32)).decode(), bout=f"{d['adresse']}:{d['portExterne']}", depuis=int(time.time()))
    return cle


def ajouter(nom: str) -> dict:
    with _VERROU:
        d = _pour_appareils()
        prises = {a["ip"] for a in d["appareils"]}
        ip = next((x for x in (f"{d['reseau']}.{n}" for n in range(2, 255)) if x not in prises), None)
        if not ip:
            raise DehorsError("Le tunnel est plein : retire un appareil.")
        nom = "".join(c for c in unicodedata.normalize("NFC", str(nom or "")) if c.isprintable()).strip()[:40]
        a = {"id": secrets.token_hex(4), "nom": nom or "Appareil", "ip": ip}
        cle = _cles(d, a)
        d["appareils"].append(a)
        _appliquer(d)
        return _code(d, a, cle)


def _trouver(d: dict, id_: str) -> dict:
    a = next((a for a in d.get("appareils") or [] if a["id"] == id_), None)
    if not a:
        raise DehorsError("Cet appareil n'existe plus.")
    return a


def refaire(id_: str) -> dict:
    """Nouvelle clé pour un appareil : l'ancienne cesse de marcher."""
    with _VERROU:
        d = _pour_appareils()
        a = _trouver(d, id_)
        cle = _cles(d, a)
        _appliquer(d)
        return _code(d, a, cle)


def retirer(id_: str) -> str:
    with _VERROU:
        d = _charger()
        a = _trouver(d, id_)
        d["appareils"].remove(a)
        if d.get("actif"):
            _appliquer(d)
        else:
            _garder(d)
        return a["nom"]


def etat() -> dict:
    """Lecture du registre et de wireproxy, sur cet ordinateur : rien n'est envoyé sur le réseau."""
    d, m = _charger(), {}
    if _VIF.get("proc"):
        with contextlib.suppress(httpx.HTTPError, ValueError, KeyError):
            m = _mesures(_VIF["info"])

    def vu(pub):
        return int((m.get(pub) or {}).get("last_handshake_time_sec") or 0)
    r, bout = d.get("relais") or {}, f"{d.get('adresse')}:{d.get('portExterne')}"
    return {"compte": not auth.needs_setup(), "actif": bool(d.get("actif")), "voie": d.get("voie"), "lien": _lien(d) if d.get("voie") else None,
            "tourne": bool(_VIF.get("proc") and _VIF["proc"].poll() is None), "port": d.get("port"), "externe": d.get("portExterne"), "adresse": d.get("adresse"),
            "windows": platforms.os_name() == "windows", "installe": _exe().exists(), "possible": bool(_composant()), "reseau": dehors._ouvert(), "ici": dehors._adresse(), "freebox": bool(dehors._charger().get("jeton")),
            "relais": {"serveur": r["bout"], "vu": vu(r["serveur"]), "connecte": time.time() - vu(r["serveur"]) < RECENT} if d.get("voie") == "relais" else None,
            "appareils": [{"id": a["id"], "nom": a["nom"], "vu": vu(a["pub"]), "connecte": time.time() - vu(a["pub"]) < RECENT,
                           "perime": bool(d.get("actif") and d.get("adresse")) and a["bout"] != bout} for a in d.get("appareils") or []]}


# ── Routes (administrateurs ; auth_web.RULES) ─────────────────────────────────
def _faire(fn, *a):
    try:
        return fn(*a)
    except (DehorsError, portail.PortailError) as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/dehors")
def lire(req: Request):
    _personne(req)
    return _rendre(etat())


@router.post("/api/dehors/verifier")
def r_verifier(req: Request):
    _personne(req)
    r = _faire(verifier)
    _noter("tunnel_reseau_verifie")
    return _rendre(r)


@router.post("/api/dehors/tunnel")
def r_ouvrir(req: Request, b: dict = Body(default={})):
    _personne(req)
    _faire(ouvrir, str(b.get("voie") or ""), str(b.get("adresse") or ""), b.get("port"))
    _noter("tunnel_ouvert", voie=str(b.get("voie")))
    return _rendre(etat())


@router.put("/api/dehors/tunnel")
def r_basculer(req: Request, b: dict = Body(default={})):
    _personne(req)
    _faire(basculer, bool(b.get("actif")))
    _noter("tunnel_ouvert" if b.get("actif") else "tunnel_ferme")
    return _rendre(etat())


@router.delete("/api/dehors/tunnel")
def r_oublier(req: Request):
    _personne(req)
    _faire(oublier)
    _noter("tunnel_oublie")
    return _rendre(etat())


@router.post("/api/dehors/relais")
def r_relier(req: Request, b: dict = Body(default={})):
    _personne(req)
    _faire(relier, str(b.get("texte") or ""))
    _noter("tunnel_ouvert", voie="relais")
    return _rendre(etat())


@router.post("/api/dehors/importer")
def r_importer(req: Request, b: dict = Body(default={})):
    _personne(req)
    return _rendre(_faire(importer, str(b.get("texte") or "")))


@router.post("/api/dehors/appareils")
def r_ajouter(req: Request, b: dict = Body(default={})):
    _personne(req)
    r = _faire(ajouter, str(b.get("nom") or ""))
    _noter("tunnel_appareil_ajoute", appareil=r["nom"])
    return _rendre({**r, "etat": etat()})


@router.post("/api/dehors/appareils/{id_}/code")
def r_refaire(id_: str, req: Request):
    _personne(req)
    r = _faire(refaire, id_)
    _noter("tunnel_code_refait", appareil=r["nom"])
    return _rendre({**r, "etat": etat()})


@router.delete("/api/dehors/appareils/{id_}")
def r_retirer(id_: str, req: Request):
    _personne(req)
    _noter("tunnel_appareil_retire", appareil=_faire(retirer, id_))
    return _rendre(etat())
