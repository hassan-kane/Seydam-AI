"""Demander à la box d'ouvrir un port UDP : NAT-PMP (RFC 6886), PCP (RFC 6887) ou UPnP IGD.

Rien ici ne part tout seul : ces fonctions ne servent qu'après un clic d'administrateur (voir tunnel.py), puis pour renouveler ou
fermer ce qu'il a ouvert. Seydam ne parle qu'à la passerelle de cet ordinateur : une réponse venue d'ailleurs est ignorée, et une
box qui renverrait vers une autre adresse est refusée. Aucun service extérieur n'est interrogé.
"""
from __future__ import annotations

import ipaddress
import re
import secrets
import socket
import struct
import sys
import time
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit
from xml.sax.saxutils import escape

import httpx

from .util import run

PORT_PMP = 5351
GROUPE = ("239.255.255.250", 1900)      # adresse de découverte UPnP du réseau local
PORT_SSDP = 1900
DUREE = 7200                            # deux heures, renouvelées à mi-chemin (durée conseillée par la RFC 6886)
ESSAIS_PMP = (0.25, 0.5, 1.0)           # secondes d'attente, de plus en plus longues
ATTENTE_SSDP = 2.5
MAX_XML = 256 * 1024
NOM = "Seydam AI"


class PortailError(Exception):
    pass


MUETTE = "Ta box n'ouvre pas de port elle-même. Ouvre-le à la main, ou choisis une autre façon."
REFUS = "Ta box a refusé d'ouvrir le port. Ouvre-le à la main, ou choisis une autre façon."


# ── Où est la box ? (tables du système : aucun paquet envoyé) ─────────────────
def passerelle() -> str | None:
    """Adresse privée de la box, ou None (pas de box : ordinateur directement sur Internet, ou hors réseau)."""
    try:
        gw = {"win32": _gw_windows, "darwin": _gw_mac}.get(sys.platform, _gw_linux)()
        ip = ipaddress.IPv4Address(gw or "")
    except (OSError, ValueError, AttributeError):
        return None
    return str(ip) if ip.is_private and not ip.is_loopback and not ip.is_unspecified else None


def _gw_windows() -> str | None:
    import ctypes
    ligne = (ctypes.c_uint32 * 14)()                       # MIB_IPFORWARDROW ; le quatrième champ est le saut suivant
    but = struct.unpack("<I", socket.inet_aton("192.0.2.1"))[0]
    if ctypes.WinDLL("iphlpapi.dll").GetBestRoute(ctypes.c_uint32(but), ctypes.c_uint32(0), ctypes.byref(ligne)):
        return None
    return socket.inet_ntoa(struct.pack("<I", ligne[3]))


def _gw_linux() -> str | None:
    routes = []
    with open("/proc/net/route", encoding="ascii") as f:
        for l in f.read().splitlines()[1:]:
            c = l.split()
            if c[1] == "00000000" and int(c[3], 16) & 2:
                routes.append((int(c[6]), socket.inet_ntoa(struct.pack("=I", int(c[2], 16)))))
    return min(routes)[1] if routes else None


def _gw_mac() -> str | None:
    m = re.search(r"gateway:\s*([\d.]+)", run(["/sbin/route", "-n", "get", "default"], 5)[1])
    return m and m[1]


def _source(famille: int, vers: tuple) -> str | None:
    """Adresse d'ici qui mène à `vers`. « connect » en UDP choisit la route, sans rien envoyer."""
    try:
        with socket.socket(famille, socket.SOCK_DGRAM) as s:
            s.connect(vers)
            return s.getsockname()[0].split("%")[0]
    except OSError:
        return None


def moi(gw: str) -> str | None:
    return _source(socket.AF_INET, (gw, 9))


def ipv6() -> str | None:
    """Adresse IPv6 de cet ordinateur, si elle est joignable depuis Internet (ni locale, ni passage 6to4 ou Teredo)."""
    a = _source(socket.AF_INET6, ("2001:db8::9", 9))       # adresse réservée à la documentation
    try:
        ip = ipaddress.IPv6Address(a or "")
        ip = next((s for s in map(ipaddress.IPv6Address, _ipv6_stables()) if s.packed[:8] == ip.packed[:8]), ip)
    except ValueError:
        return None
    return str(ip) if ip.is_global and not ip.sixtofour and not ip.teredo else None


def _ipv6_stables() -> list[str]:
    """Adresses IPv6 qui restent. Les autres, tirées au sort pour la vie privée, changent en quelques jours : le téléphone se perdrait."""
    try:
        if sys.platform == "win32":
            return run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "Get-NetIPAddress -AddressFamily IPv6 -AddressState Preferred | "
                        "Where-Object { $_.SuffixOrigin -ne 'Random' -and $_.PrefixOrigin -ne 'WellKnown' } | ForEach-Object IPAddress"], 15)[1].split()
        if sys.platform == "darwin":
            return re.findall(r"inet6 ([0-9a-f:]+) prefixlen \d+ (?!.*(?:temporary|deprecated))", run(["/sbin/ifconfig"], 5)[1])
        with open("/proc/net/if_inet6", encoding="ascii") as f:       # drapeaux : 0x01 temporaire, 0x20 périmée
            return [str(ipaddress.IPv6Address(int(c[0], 16))) for c in map(str.split, f) if not int(c[4], 16) & 0x21]
    except (OSError, ValueError, IndexError):
        return []


def publique(ip: str | None) -> bool:
    """Adresse joignable depuis Internet ? 100.64.0.0/10 (adresse partagée par le fournisseur) et les adresses privées ne le sont pas."""
    try:
        a = ipaddress.ip_address(ip or "")
    except ValueError:
        return False
    return a.is_global and not a.is_multicast


# ── NAT-PMP et PCP ────────────────────────────────────────────────────────────
def _demander(gw: str, msg: bytes, bon) -> bytes | None:
    """Question en UDP à la box seule : la prise est reliée à son adresse, le système jette ce qui vient d'ailleurs."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((gw, PORT_PMP))
            for attente in ESSAIS_PMP:
                s.send(msg)
                fin = time.monotonic() + attente
                while (reste := fin - time.monotonic()) > 0:
                    s.settimeout(reste)
                    try:
                        r = s.recv(1100)
                    except socket.timeout:
                        break
                    if bon(r):
                        return r
        except OSError:                 # port fermé : la box ne connaît pas ce protocole
            return None
    return None


def _pmp_adresse(gw: str) -> str | None:
    r = _demander(gw, b"\0\0", lambda r: len(r) >= 12 and r[0] == 0 and r[1] == 128)
    return socket.inet_ntoa(r[8:12]) if r and r[2:4] == b"\0\0" else None


def _pmp_ouvrir(gw: str, interne: int, externe: int, duree: int) -> tuple[int, int]:
    r = _demander(gw, struct.pack("!BBHHHI", 0, 1, 0, interne, externe if duree else 0, duree),
                  lambda r: len(r) >= 16 and r[0] == 0 and r[1] == 129 and struct.unpack("!H", r[8:10])[0] == interne)
    if not r:
        raise PortailError(MUETTE)
    code, _, _, port, d = struct.unpack("!HIHHI", r[2:16])
    if code or duree and not (port and d):
        raise PortailError(REFUS)
    return port, d


def _pcp_entete(ici: str, op: int, duree: int) -> bytes:
    return struct.pack("!BBHI", 2, op, 0, duree) + ipaddress.IPv6Address(f"::ffff:{ici}").packed


def _pcp_present(gw: str, ici: str) -> bool:
    """Simple salut (ANNOUNCE) : rien n'est ouvert."""
    r = _demander(gw, _pcp_entete(ici, 0, 0), lambda r: len(r) >= 24 and r[0] == 2 and r[1] == 128)
    return bool(r) and r[3] == 0


def _pcp_ouvrir(gw: str, ici: str, interne: int, externe: int, duree: int, nonce: bytes) -> tuple[int, int, str | None]:
    corps = nonce + struct.pack("!B3xHH", 17, interne, externe if duree else 0) + ipaddress.IPv6Address("::ffff:0.0.0.0").packed
    r = _demander(gw, _pcp_entete(ici, 1, duree) + corps, lambda r: len(r) >= 60 and r[0] == 2 and r[1] == 129 and r[24:36] == nonce)
    if not r:
        raise PortailError(MUETTE)
    d, (port,) = struct.unpack("!I", r[4:8])[0], struct.unpack("!H", r[42:44])
    if r[3] or duree and not (port and d):
        raise PortailError(REFUS)
    v4 = ipaddress.IPv6Address(r[44:60]).ipv4_mapped
    return port, d, str(v4) if v4 else None


# ── UPnP IGD ──────────────────────────────────────────────────────────────────
def _chez_elle(url: str, gw: str) -> str:
    """Une description UPnP ne peut mener qu'à la box elle-même : sinon, un appareil du réseau ferait appeler n'importe quoi à Seydam."""
    u = urlsplit(url)
    if u.scheme != "http" or u.hostname != gw or u.username or u.password or not u.port and u.netloc != gw:
        raise PortailError(MUETTE)
    return url


def _http(gw: str, methode: str, url: str, **k) -> tuple[int, ET.Element]:
    try:
        _chez_elle(url, gw)
        with httpx.Client(timeout=4, trust_env=False, follow_redirects=False) as c, c.stream(methode, url, **k) as r:
            brut = b""
            for b in r.iter_bytes():
                brut += b
                if len(brut) > MAX_XML:
                    raise PortailError(MUETTE)
            texte = brut.decode("utf-8")
            if "<!DOCTYPE" in texte.upper() or "<!ENTITY" in texte.upper():      # jamais utile ici, et porte d'entrée des bombes XML
                raise PortailError(MUETTE)
            return r.status_code, ET.fromstring(texte)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, ET.ParseError) as e:
        raise PortailError(MUETTE) from e


def _nom(e: ET.Element) -> str:
    return e.tag.rsplit("}", 1)[-1]


def _soap(gw: str, svc: dict, action: str, **args) -> dict[str, str]:
    corps = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
             f'<s:Body><u:{action} xmlns:u="{svc["type"]}">' + "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in args.items()) + f"</u:{action}></s:Body></s:Envelope>")
    statut, x = _http(gw, "POST", svc["url"], content=corps.encode(), headers={"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{svc["type"]}#{action}"'})
    d = {_nom(e): (e.text or "").strip() for e in x.iter()}
    if statut != 200 or "errorCode" in d:
        raise PortailError(d.get("errorCode") or REFUS)
    return d


def _upnp_chercher(gw: str, ici: str) -> dict | None:
    """Service « ouvrir un port » de la box, avec son adresse Internet. Les autres appareils qui répondent sont ignorés."""
    lieux: list[str] = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind((ici, 0))
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            for but in (GROUPE, (gw, PORT_SSDP)):
                for v in (1, 2):
                    s.sendto((f"M-SEARCH * HTTP/1.1\r\nHOST: {GROUPE[0]}:{GROUPE[1]}\r\nMAN: \"ssdp:discover\"\r\nMX: 1\r\n"
                              f"ST: urn:schemas-upnp-org:device:InternetGatewayDevice:{v}\r\n\r\n").encode(), but)
        except OSError:
            return None
        fin = time.monotonic() + ATTENTE_SSDP
        while (reste := fin - time.monotonic()) > 0 and not lieux:
            s.settimeout(reste)
            try:
                r, de = s.recvfrom(4096)
            except socket.timeout:
                break
            except OSError:             # Windows signale ainsi un port fermé en face
                continue
            m = re.search(rb"^location:[ \t]*(\S+)", r, re.I | re.M)
            if de[0] == gw and m:
                lieux.append(m[1].decode("latin-1"))
    for lieu in lieux:
        try:
            statut, x = _http(gw, "GET", lieu)
            if statut != 200:
                continue
            for e in x.iter():
                if _nom(e) != "service":
                    continue
                d = {_nom(f): (f.text or "").strip() for f in e}
                if not re.fullmatch(r"urn:schemas-upnp-org:service:WAN(IP|PPP)Connection:\d", d.get("serviceType", "")):
                    continue
                svc = {"type": d["serviceType"], "url": _chez_elle(urljoin(lieu, d.get("controlURL", "")), gw)}
                try:
                    ip = _soap(gw, svc, "GetExternalIPAddress").get("NewExternalIPAddress")
                    return {**svc, "externe": str(ipaddress.IPv4Address(ip or ""))}
                except (PortailError, ValueError):
                    continue            # connexion éteinte : la box en décrit parfois plusieurs
        except (PortailError, ValueError):
            continue
    return None


def _upnp_a_un_autre(gw: str, svc: dict, ici: str, port: int) -> bool:
    try:
        r = _soap(gw, svc, "GetSpecificPortMappingEntry", NewRemoteHost="", NewExternalPort=port, NewProtocol="UDP")
    except PortailError:
        return False
    return r.get("NewInternalClient") not in (None, "", ici)


def _upnp_ouvrir(gw: str, svc: dict, ici: str, interne: int, externe: int, duree: int) -> tuple[int, int]:
    if not duree:
        if not _upnp_a_un_autre(gw, svc, ici, externe):
            _soap(gw, svc, "DeletePortMapping", NewRemoteHost="", NewExternalPort=externe, NewProtocol="UDP")
        return 0, 0
    for port in (externe, *(20000 + secrets.randbelow(12000) for _ in range(3))):
        if _upnp_a_un_autre(gw, svc, ici, port):           # certaines box remplaceraient sans prévenir l'ouverture d'un autre appareil
            continue
        for d in (duree, 0):                               # 725 : cette box ne connaît que les ouvertures sans fin
            try:
                _soap(gw, svc, "AddPortMapping", NewRemoteHost="", NewExternalPort=port, NewProtocol="UDP", NewInternalPort=interne, NewInternalClient=ici,
                      NewEnabled=1, NewPortMappingDescription=NOM, NewLeaseDuration=d)
                return port, duree
            except PortailError as e:
                if str(e) == "718":
                    break
                if str(e) != "725" or not d:
                    raise PortailError(REFUS) from e
    raise PortailError(REFUS)


# ── Usage commun ──────────────────────────────────────────────────────────────
def sonder(gw: str) -> dict | None:
    """Comment cette box accepte d'ouvrir un port, sans rien ouvrir : {gw, ici, methode, externe, …} ou None."""
    ici = moi(gw)
    if not ici:
        return None
    b = {"gw": gw, "ici": ici, "externe": None}
    if (ip := _pmp_adresse(gw)):
        return {**b, "methode": "natpmp", "externe": ip}
    if _pcp_present(gw, ici):
        return {**b, "methode": "pcp", "nonce": secrets.token_bytes(12)}
    if (svc := _upnp_chercher(gw, ici)):
        return {**b, "methode": "upnp", "svc": svc, "externe": svc["externe"]}
    return None


def ouvrir(b: dict, interne: int, externe: int, duree: int = DUREE) -> dict:
    """Ouvre ou renouvelle. Rend {port, duree, adresse} : la box peut choisir un autre port, et son adresse peut avoir changé."""
    adresse = b["externe"]
    if b["methode"] == "natpmp":
        port, d = _pmp_ouvrir(b["gw"], interne, externe, duree)
        adresse = _pmp_adresse(b["gw"]) or adresse
    elif b["methode"] == "pcp":
        port, d, adresse = _pcp_ouvrir(b["gw"], b["ici"], interne, externe, duree, b["nonce"])
    else:
        port, d = _upnp_ouvrir(b["gw"], b["svc"], b["ici"], interne, externe, duree)
        try:
            adresse = _soap(b["gw"], b["svc"], "GetExternalIPAddress").get("NewExternalIPAddress") or adresse
        except PortailError:
            pass
    return {"port": port, "duree": d, "adresse": adresse}


def fermer(b: dict, interne: int, externe: int) -> None:
    try:
        ouvrir(b, interne, externe, 0)
    except PortailError:                # box éteinte ou changée : l'ouverture s'efface d'elle-même à la fin de sa durée
        pass
