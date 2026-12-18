"""Sentinelle — qui est derrière une adresse IP, sans service en ligne.

- Portée de l'adresse (module ipaddress, aucune requête) : cette machine, réseau local / privé, multidiffusion, publique.
- Pays et organisation : base LOCALE facultative, au format libre « ip2asn » (fichiers TSV : début, fin, numéro d'AS,
  pays, organisation), à déposer dans <dossier Seydam>/sentinelle/ip2asn-v4.tsv (et ip2asn-v6.tsv). Sans base : inconnus.
- Résolution inverse (nom d'hôte) : interroge le serveur DNS configuré, donc une requête réseau externe. Elle n'est faite
  que si l'utilisateur coche l'option (désactivée par défaut), et seulement pour les adresses publiques, avec un délai court.
"""
from __future__ import annotations

import bisect
import concurrent.futures as cf
import gzip
import ipaddress
import socket
import threading
from pathlib import Path

PORTEES = ("machine", "locale", "multidiffusion", "publique", "inconnue")


def portee(ip: str) -> str:
    try:
        a = ipaddress.ip_address((ip or "").split("%")[0])
    except ValueError:
        return "inconnue"
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    if a.is_loopback or a.is_unspecified:
        return "machine"
    if a.is_multicast:
        return "multidiffusion"
    if a.is_private or a.is_link_local or a.is_reserved or (isinstance(a, ipaddress.IPv4Address) and a in ipaddress.ip_network("100.64.0.0/10")):
        return "locale"
    return "publique"


def nette(ip: str) -> str:
    """Adresse sans zone (fe80::1%eth0) ni préfixe IPv4 mappé (::ffff:1.2.3.4)."""
    ip = (ip or "").split("%")[0].strip("[]")
    try:
        a = ipaddress.ip_address(ip)
        if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
            return str(a.ipv4_mapped)
        return str(a)
    except ValueError:
        return ip


# ── Base locale (facultative) ─────────────────────────────────────────────────
class BaseLocale:
    """Plages triées → (pays, organisation). Chargée à la demande, gardée en mémoire."""

    def __init__(self, fichiers: list[Path]):
        self.debuts: list[int] = []
        self.lignes: list[tuple[int, int, str, str]] = []
        for f in fichiers:
            self._charger(f)
        ordre = sorted(range(len(self.lignes)), key=lambda i: self.lignes[i][0])
        self.lignes = [self.lignes[i] for i in ordre]
        self.debuts = [x[0] for x in self.lignes]

    def _charger(self, f: Path) -> None:
        try:
            ouvrir = gzip.open if f.suffix == ".gz" else open
            with ouvrir(f, "rt", encoding="utf-8", errors="replace") as h:
                for ligne in h:
                    p = ligne.rstrip("\n").split("\t")
                    if len(p) < 5 or p[2] in ("0", ""):
                        continue   # plage non attribuée
                    try:
                        a, b = int(ipaddress.ip_address(p[0])), int(ipaddress.ip_address(p[1]))
                    except ValueError:
                        continue
                    self.lignes.append((a, b, p[3].strip().upper()[:2], p[4].strip()[:120]))
        except OSError:
            pass

    def __len__(self) -> int:
        return len(self.lignes)

    def chercher(self, ip: str) -> tuple[str, str] | None:
        try:
            n = int(ipaddress.ip_address(nette(ip)))
        except ValueError:
            return None
        i = bisect.bisect_right(self.debuts, n) - 1
        if i >= 0 and self.lignes[i][0] <= n <= self.lignes[i][1]:
            pays, org = self.lignes[i][2], self.lignes[i][3]
            return (pays if pays not in ("NONE", "ZZ", "") else ""), org
        return None


_BASE: dict[str, BaseLocale] = {}
_LOCK = threading.Lock()


def fichiers_base(dossier: Path) -> list[Path]:
    return [p for n in ("ip2asn-v4.tsv", "ip2asn-v4.tsv.gz", "ip2asn-v6.tsv", "ip2asn-v6.tsv.gz") if (p := dossier / n).is_file()]


def base(dossier: Path) -> BaseLocale | None:
    fs = fichiers_base(dossier)
    if not fs:
        return None
    cle = "|".join(f"{f}:{f.stat().st_mtime_ns}" for f in fs)
    with _LOCK:
        if cle not in _BASE:
            _BASE.clear()
            _BASE[cle] = BaseLocale(fs)
        return _BASE[cle]


# ── Résolution inverse (option, désactivée par défaut) ────────────────────────
def noms_inverses(ips: list[str], delai: float = 4.0, maxi: int = 60, resoudre=None) -> dict[str, str]:
    """Nom d'hôte de chaque adresse publique (au plus `maxi`), en parallèle, dans un délai global. Les échecs sont ignorés."""
    resoudre = resoudre or (lambda ip: socket.gethostbyaddr(ip)[0])
    cibles = [ip for ip in dict.fromkeys(ips) if portee(ip) == "publique"][:maxi]
    out: dict[str, str] = {}
    if not cibles:
        return out
    ex = cf.ThreadPoolExecutor(max_workers=min(16, len(cibles)))
    try:
        futs = {ex.submit(resoudre, ip): ip for ip in cibles}
        done, _ = cf.wait(futs, timeout=delai)
        for f in done:
            try:
                nom = f.result()
                if nom:
                    out[futs[f]] = str(nom)[:200]
            except Exception:  # noqa: BLE001 - adresse sans nom
                pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return out
