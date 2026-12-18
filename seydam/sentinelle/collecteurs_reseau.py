"""Sentinelle — collecteur réseau : connexions actives par programme et ports en écoute (lecture seule).

Windows : Get-NetTCPConnection / Get-NetUDPEndpoint et Get-Process (PowerShell) ; macOS : lsof ; Linux : ss.
Sans droits administrateur, le programme de certaines connexions n'est pas visible (processus d'autres comptes) : la
catégorie est alors marquée « partielle », sans rien inventer.

Données normalisées :
  {"etat": "ok"|"partiel", "connexions": [{proto, local, lport, distant, dport, etat, pid, programme, chemin}],
   "ecoute": [{proto, adresse, port, pid, programme, chemin}], "sansProgramme": n}
  etat d'une connexion : « etablie », « ecoute » ou « autre » (fermeture en cours, attente…).
"""
from __future__ import annotations

import json
import re

from .base import LINUX, MACOS, WINDOWS, Contexte, categorie, collecteur, indisponible
from .ipinfo import nette

categorie("reseau", "Réseau : connexions et ports en écoute",
          "Programmes qui communiquent, avec qui (adresse, port), et ports ouverts aux connexions entrantes.")

PS_RESEAU = (
    "$p=@{};Get-Process|%{$p[[int]$_.Id]=@($_.ProcessName,$_.Path)};"
    "$t=@(Get-NetTCPConnection|%{@{a=[string]$_.LocalAddress;b=[int]$_.LocalPort;c=[string]$_.RemoteAddress;d=[int]$_.RemotePort;s=[string]$_.State;i=[int]$_.OwningProcess}});"
    "$u=@(Get-NetUDPEndpoint|%{@{a=[string]$_.LocalAddress;b=[int]$_.LocalPort;i=[int]$_.OwningProcess}});"
    "$q=@($p.GetEnumerator()|%{@{i=$_.Key;n=$_.Value[0];c=$_.Value[1]}});"
    "ConvertTo-Json -Compress -Depth 4 -InputObject @{tcp=$t;udp=$u;proc=$q}"
)
LSOF = ["lsof", "-nP", "-iTCP", "-iUDP", "-FpcPnT"]
SS = ["ss", "-tunap"]

ETATS = {"established": "etablie", "estab": "etablie", "listen": "ecoute", "unconn": "ecoute"}


def _etat(s: str | None) -> str:
    return ETATS.get((s or "").strip().lower(), "autre")


def _nom_prog(n: str | None) -> str | None:
    n = (n or "").strip()
    return n[:-4] if n.lower().endswith(".exe") else (n or None)


def _sep(adr: str) -> tuple[str, int | None]:
    """« 1.2.3.4:443 », « [::1]:631 », « *:22 », « 127.0.0.53%lo:53 » → (adresse, port)."""
    adr = adr.strip()
    if adr.startswith("["):
        h, _, p = adr[1:].partition("]")
        p = p.lstrip(":")
    else:
        h, _, p = adr.rpartition(":")
    h = h.split("%")[0]
    if h in ("*", ""):
        h = "0.0.0.0"
    try:
        return nette(h), int(p) if p not in ("*", "") else None
    except ValueError:
        return nette(h), None


def _finir(connexions: list[dict], ecoute: list[dict], partiel: bool) -> dict:
    sans = sum(1 for c in connexions + ecoute if not c.get("programme"))
    return {"etat": "partiel" if partiel and sans else "ok", "connexions": connexions, "ecoute": ecoute, "sansProgramme": sans}


# ── Windows ───────────────────────────────────────────────────────────────────
def analyser_windows(texte: str, admin: bool = False) -> dict:
    d = json.loads(texte or "{}")
    as_list = lambda x: x if isinstance(x, list) else [x] if x else []  # noqa: E731 - PowerShell : un seul élément → objet
    procs = {int(p["i"]): (_nom_prog(p.get("n")), p.get("c") or None) for p in as_list(d.get("proc"))}
    cx, ec = [], []
    for t in as_list(d.get("tcp")):
        if str(t.get("s") or "").lower() == "bound":
            continue   # port réservé avant une connexion sortante : ni écoute, ni échange
        pid = int(t.get("i") or 0) or None
        nom, chemin = procs.get(pid or -1, (None, None))
        if pid == 4:
            nom = nom or "System"
        e = _etat(t.get("s"))
        loc = nette(t.get("a") or "")
        if e == "ecoute":
            ec.append({"proto": "tcp", "adresse": loc, "port": int(t.get("b") or 0), "pid": pid, "programme": nom, "chemin": chemin})
        else:
            cx.append({"proto": "tcp", "local": loc, "lport": int(t.get("b") or 0), "distant": nette(t.get("c") or ""), "dport": int(t.get("d") or 0),
                       "etat": e, "pid": pid, "programme": nom, "chemin": chemin})
    for u in as_list(d.get("udp")):
        pid = int(u.get("i") or 0) or None
        nom, chemin = procs.get(pid or -1, (None, None))
        ec.append({"proto": "udp", "adresse": nette(u.get("a") or ""), "port": int(u.get("b") or 0), "pid": pid, "programme": nom, "chemin": chemin})
    return _finir(cx, ec, not admin)


# ── macOS (lsof, sortie par champs) ───────────────────────────────────────────
def analyser_lsof(texte: str, admin: bool = False) -> dict:
    cx, ec = [], []
    pid, nom, proto, nomf, etat = None, None, None, None, None

    def vider():
        nonlocal nomf, etat
        if nomf is None:
            return
        if "->" in nomf:
            a, b = nomf.split("->", 1)
            la, lp = _sep(a)
            ra, rp = _sep(b)
            cx.append({"proto": (proto or "tcp").lower(), "local": la, "lport": lp, "distant": ra, "dport": rp,
                       "etat": _etat(etat) if etat else "etablie", "pid": pid, "programme": nom, "chemin": None})
        else:
            la, lp = _sep(nomf)
            if (proto or "").upper() == "UDP" or _etat(etat) == "ecoute":
                ec.append({"proto": (proto or "tcp").lower(), "adresse": la, "port": lp, "pid": pid, "programme": nom, "chemin": None})
        nomf, etat = None, None

    for ligne in (texte or "").splitlines():
        if not ligne:
            continue
        k, v = ligne[0], ligne[1:]
        if k == "p":
            vider(); pid = int(v) if v.isdigit() else None; nom = None
        elif k == "c":
            nom = v
        elif k == "f":
            vider(); proto = None
        elif k == "P":
            proto = v
        elif k == "n":
            vider(); nomf = v
        elif k == "T" and v.startswith("ST="):
            etat = v[3:]
    vider()
    return _finir(cx, ec, not admin)


# ── Linux (ss) ────────────────────────────────────────────────────────────────
_SS_PROC = re.compile(r'\("([^"]*)",pid=(\d+)')


def analyser_ss(texte: str, admin: bool = False) -> dict:
    cx, ec = [], []
    for ligne in (texte or "").splitlines():
        p = ligne.split()
        if len(p) < 6 or p[0].lower() not in ("tcp", "udp"):
            continue   # en-tête (« Netid State… ») ou autre protocole
        proto, st, loc, dist = p[0].lower(), p[1], p[4], p[5]
        m = _SS_PROC.search(" ".join(p[6:]))
        nom, pid = (m.group(1), int(m.group(2))) if m else (None, None)
        la, lp = _sep(loc)
        ra, rp = _sep(dist)
        e = _etat(st)
        if e == "ecoute" and (proto == "tcp" or rp is None):
            ec.append({"proto": proto, "adresse": la, "port": lp, "pid": pid, "programme": nom, "chemin": None})
        else:
            cx.append({"proto": proto, "local": la, "lport": lp, "distant": ra, "dport": rp, "etat": "etablie" if e == "ecoute" else e,
                       "pid": pid, "programme": nom, "chemin": None})
    return _finir(cx, ec, not admin)


@collecteur("reseau", "reseau",
            lit={WINDOWS: ["Connexions TCP actives et points d'écoute UDP (adresses, ports, état)", "Nom et chemin des programmes concernés"],
                 MACOS: ["Connexions TCP/UDP ouvertes (adresses, ports, état) et programmes concernés"],
                 LINUX: ["Connexions TCP/UDP ouvertes (adresses, ports, état) et programmes concernés"]},
            commandes={WINDOWS: ["Get-NetTCPConnection", "Get-NetUDPEndpoint", "Get-Process"], MACOS: [" ".join(LSOF)], LINUX: [" ".join(SS)]})
def collecter_reseau(ctx: Contexte) -> dict:
    ex = ctx.ex
    if ex.systeme == WINDOWS:
        r = ex.powershell("windows.reseau", PS_RESEAU, 60)
        fn = analyser_windows
    elif ex.systeme == MACOS:
        r = ex.cmd("macos.lsof", LSOF, 30)
        fn = analyser_lsof
    else:
        r = ex.cmd("linux.ss", SS, 30)
        fn = analyser_ss
    if r.absente:
        return indisponible("absent")
    if r.delai:
        return indisponible("delai")
    if not r.out.strip():
        # lsof sans aucune connexion visible renvoie 1 ; sinon c'est une erreur
        return _finir([], [], not ex.admin) if r.rc in (0, 1) else indisponible("erreur")
    try:
        return fn(r.out, ex.admin)
    except (ValueError, KeyError, TypeError):
        return indisponible("erreur")
