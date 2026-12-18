"""Sentinelle — collecteurs de protection : pare-feu, antivirus, mises à jour, chiffrement du disque (lecture seule).

Chaque collecteur renvoie des données normalisées identiques d'un système à l'autre (voir les docstrings), ou
indisponible(raison) quand l'information ne peut pas être lue (outil absent, droits administrateur requis…).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time

from .base import LINUX, MACOS, REGLE_PORT, WINDOWS, Contexte, categorie, collecteur, indisponible

categorie("parefeu", "Pare-feu", "État du pare-feu du système (activé, profils, connexions entrantes).")
categorie("antivirus", "Antivirus et protections intégrées", "Antivirus actif, protection en temps réel, fraîcheur des signatures.")
categorie("mises_a_jour", "Mises à jour du système", "Date des dernières mises à jour, mises à jour en attente, redémarrage requis.")
categorie("chiffrement", "Chiffrement du disque", "Chiffrement du disque système (BitLocker, FileVault, LUKS).")


def _liste(x) -> list:
    return x if isinstance(x, list) else [x] if x else []


def _json(texte: str) -> dict:
    texte = (texte or "").strip()
    return json.loads(texte) if texte else {}


def _maintenant(ctx: Contexte) -> float:
    return float(ctx.options.get("maintenant") or time.time())


def _jours(date_iso: str | None, maintenant: float) -> int | None:
    if not date_iso:
        return None
    try:
        d = dt.datetime.strptime(date_iso[:10], "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp()
    except ValueError:
        return None
    return max(0, int((maintenant - d) // 86400))


def etat_securitycenter(s: int) -> tuple[bool, bool]:
    """productState du Centre de sécurité Windows → (actif, à jour). Octet du milieu 0x10/0x11 : actif ; dernier octet 0 : à jour."""
    return ((s >> 8) & 0xFF) in (0x10, 0x11), (s & 0xFF) == 0x00


# ── Pare-feu ──────────────────────────────────────────────────────────────────
PS_PAREFEU = ("$r=@{};$r.p=@(Get-NetFirewallProfile|%{@{n=[string]$_.Name;e=[string]$_.Enabled;i=[string]$_.DefaultInboundAction}});"
              "$r.x=@(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName FirewallProduct|%{@{n=[string]$_.displayName;s=[int]$_.productState}});"
              "$r.b=@(Get-NetFirewallRule -Name '" + REGLE_PORT + "*'|?{[string]$_.Enabled -eq 'True' -and [string]$_.Action -eq 'Block'}|%{[string]$_.Name});"
              "ConvertTo-Json -Compress -Depth 4 -InputObject $r")
SOCKETFILTER = "/usr/libexec/ApplicationFirewall/socketfilterfw"


def parefeu_windows(texte: str) -> dict:
    d = _json(texte)
    profils = [{"nom": p.get("n") or "?", "actif": str(p.get("e")).lower() == "true",
                "entrant": "autoriser" if str(p.get("i")).lower() == "allow" else "bloquer"} for p in _liste(d.get("p"))]
    produits = []
    for x in _liste(d.get("x")):
        actif, _ = etat_securitycenter(int(x.get("s") or 0))
        produits.append({"nom": x.get("n") or "?", "actif": actif})
    if not profils and not produits:
        return indisponible("erreur")
    tiers = any(p["actif"] for p in produits if "windows" not in p["nom"].lower())
    inactifs = [p["nom"] for p in profils if not p["actif"]]
    return {"etat": "ok", "outil": "Pare-feu Windows Defender", "profils": profils, "produits": produits, "profilsInactifs": inactifs,
            "actif": any(p["actif"] for p in profils) or tiers, "tiers": tiers,
            "portsBloques": sorted(int(n[len(REGLE_PORT):]) for n in _liste(d.get("b")) if str(n).startswith(REGLE_PORT) and n[len(REGLE_PORT):].isdigit()),
            "entrantAutorise": [p["nom"] for p in profils if p["actif"] and p["entrant"] == "autoriser"]}


@collecteur("parefeu", "parefeu",
            lit={WINDOWS: ["Profils du pare-feu Windows (activé, action par défaut pour l'entrant)", "Pare-feu tiers déclarés au Centre de sécurité", "Règles de pare-feu posées par Sentinelle"],
                 MACOS: ["État du pare-feu d'applications et du mode furtif"],
                 LINUX: ["État de ufw, firewalld ou nftables"]},
            commandes={WINDOWS: ["Get-NetFirewallProfile", "Get-NetFirewallRule -Name Seydam-Sentinelle-Port-*", "Get-CimInstance root/SecurityCenter2 FirewallProduct"],
                       MACOS: [SOCKETFILTER + " --getglobalstate", SOCKETFILTER + " --getstealthmode"],
                       LINUX: ["ufw status", "cat /etc/ufw/ufw.conf", "systemctl is-active ufw firewalld nftables", "firewall-cmd --state"]})
def collecter_parefeu(ctx: Contexte) -> dict:
    ex = ctx.ex
    if ex.systeme == WINDOWS:
        r = ex.powershell("windows.parefeu", PS_PAREFEU)
        if not r.ok:
            return indisponible("delai" if r.delai else "absent" if r.absente else "erreur")
        try:
            return parefeu_windows(r.out)
        except (ValueError, TypeError):
            return indisponible("erreur")
    if ex.systeme == MACOS:
        g = ex.cmd("macos.parefeu.etat", [SOCKETFILTER, "--getglobalstate"])
        if g.absente or not g.out.strip():
            return indisponible("absent" if g.absente else "erreur")
        actif = bool(re.search(r"enabled|State = [12]", g.out, re.I)) and not re.search(r"disabled|State = 0", g.out, re.I)
        f = ex.cmd("macos.parefeu.furtif", [SOCKETFILTER, "--getstealthmode"])
        furtif = None if not f.out.strip() else bool(re.search(r"\b(enabled|on)\b", f.out, re.I)) and not re.search(r"disabled|off", f.out, re.I)
        return {"etat": "ok", "outil": "Pare-feu d'applications macOS", "actif": actif, "furtif": furtif, "profils": [], "produits": [], "profilsInactifs": []}
    # Linux : ufw (sa configuration se lit sans droits), sinon firewalld, sinon nftables
    outils, actif = [], None
    u = ex.cmd("linux.ufw", ["ufw", "status"])
    if u.ok and "status:" in u.out.lower():
        outils.append("ufw"); actif = "status: active" in u.out.lower()
    else:
        conf = ex.lire("/etc/ufw/ufw.conf")
        if conf is not None:
            outils.append("ufw"); actif = bool(re.search(r"^\s*ENABLED\s*=\s*yes", conf, re.M | re.I))
    s = ex.cmd("linux.systemctl.parefeu", ["systemctl", "is-active", "ufw", "firewalld", "nftables"])
    lignes = [x.strip() for x in s.out.splitlines()] if not s.absente else []
    unites = dict(zip(("ufw", "firewalld", "nftables"), lignes + [""] * 3))
    if unites.get("firewalld") == "active":
        outils.append("firewalld"); actif = True
    else:
        fw = ex.cmd("linux.firewalld", ["firewall-cmd", "--state"])
        if fw.out.strip() == "running":
            outils.append("firewalld"); actif = True
    if unites.get("nftables") == "active":
        outils.append("nftables"); actif = True
    if not outils:
        if s.absente:
            return indisponible("absent")
        return {"etat": "ok", "outil": None, "actif": False, "profils": [], "produits": [], "profilsInactifs": [], "aucunOutil": True}
    return {"etat": "ok", "outil": ", ".join(dict.fromkeys(outils)), "actif": bool(actif), "profils": [], "produits": [], "profilsInactifs": []}


# ── Antivirus ─────────────────────────────────────────────────────────────────
PS_ANTIVIRUS = ("$r=@{};$m=Get-MpComputerStatus;if($m){$r.d=@{svc=[bool]$m.AMServiceEnabled;av=[bool]$m.AntivirusEnabled;"
                "rt=[bool]$m.RealTimeProtectionEnabled;age=[int]$m.AntivirusSignatureAge;tp=[bool]$m.IsTamperProtected}};"
                "$r.x=@(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntivirusProduct|%{@{n=[string]$_.displayName;s=[int]$_.productState}});"
                "ConvertTo-Json -Compress -Depth 4 -InputObject $r")
XPROTECT = "/Library/Apple/System/Library/CoreServices/XProtect.bundle/Contents/Info"


def antivirus_windows(texte: str) -> dict:
    d = _json(texte)
    produits = []
    for x in _liste(d.get("x")):
        actif, a_jour = etat_securitycenter(int(x.get("s") or 0))
        produits.append({"nom": x.get("n") or "?", "actif": actif, "aJour": a_jour})
    m = d.get("d") or None
    tr = sig = tp = None
    if m:
        defender = {"nom": "Microsoft Defender Antivirus", "actif": bool(m.get("av")) and bool(m.get("svc")), "aJour": None}
        if not any("defender" in p["nom"].lower() for p in produits):
            produits.insert(0, defender)
        tr, sig, tp = bool(m.get("rt")), m.get("age"), m.get("tp")
        if sig is not None and int(sig) >= 0:
            sig = int(sig)
            for p in produits:
                if "defender" in p["nom"].lower():
                    p["aJour"] = sig <= 7 if p["aJour"] is None else p["aJour"]
        else:
            sig = None
    if not produits:
        return {"etat": "ok", "produits": [], "tempsReel": None, "signaturesJours": None, "actif": False}
    actifs = [p for p in produits if p["actif"]]
    # la protection en temps réel mesurée est celle de Defender : sans objet si un autre antivirus est le principal
    defender_actif = any("defender" in p["nom"].lower() for p in actifs)
    return {"etat": "ok", "produits": produits, "actif": bool(actifs), "tempsReel": tr if defender_actif else (True if actifs else tr),
            "signaturesJours": sig if defender_actif else None, "protectionFalsification": tp if defender_actif else None}


@collecteur("antivirus", "antivirus",
            lit={WINDOWS: ["État de Microsoft Defender (activé, temps réel, âge des signatures)", "Antivirus déclarés au Centre de sécurité"],
                 MACOS: ["État de Gatekeeper, de la protection de l'intégrité du système et version de XProtect"],
                 LINUX: ["Présence et état de ClamAV"]},
            commandes={WINDOWS: ["Get-MpComputerStatus", "Get-CimInstance root/SecurityCenter2 AntivirusProduct"],
                       MACOS: ["spctl --status", "csrutil status", "defaults read " + XPROTECT + " CFBundleShortVersionString"],
                       LINUX: ["systemctl is-active clamav-daemon clamav-freshclam"]})
def collecter_antivirus(ctx: Contexte) -> dict:
    ex = ctx.ex
    if ex.systeme == WINDOWS:
        r = ex.powershell("windows.antivirus", PS_ANTIVIRUS)
        if not r.ok:
            return indisponible("delai" if r.delai else "absent" if r.absente else "erreur")
        try:
            return antivirus_windows(r.out)
        except (ValueError, TypeError):
            return indisponible("erreur")
    if ex.systeme == MACOS:
        gk = ex.cmd("macos.gatekeeper", ["spctl", "--status"])
        sip = ex.cmd("macos.sip", ["csrutil", "status"])
        xp = ex.cmd("macos.xprotect", ["defaults", "read", XPROTECT, "CFBundleShortVersionString"])
        if gk.absente and sip.absente:
            return indisponible("absent")
        g = None if not (gk.out + gk.err).strip() else "enabled" in (gk.out + gk.err).lower()
        s = None if not sip.out.strip() else bool(re.search(r"status:\s*enabled", sip.out, re.I))
        v = xp.out.strip() if xp.ok else None
        return {"etat": "ok", "produits": [{"nom": "XProtect", "actif": v is not None, "aJour": None, "version": v}], "actif": v is not None or bool(g),
                "tempsReel": None, "signaturesJours": None, "gatekeeper": g, "sip": s}
    r = ex.cmd("linux.clamav", ["systemctl", "is-active", "clamav-daemon", "clamav-freshclam"])
    if r.absente:
        return indisponible("absent")
    l = [x.strip() for x in r.out.splitlines()] + ["", ""]
    produits = [{"nom": "ClamAV", "actif": l[0] == "active", "aJour": l[1] == "active" if l[1] else None}] if "active" in l[:2] else []
    return {"etat": "ok", "produits": produits, "actif": bool(produits and produits[0]["actif"]), "tempsReel": None, "signaturesJours": None,
            "facultatif": True}   # sous Linux, un antivirus est rarement nécessaire sur un poste personnel


# ── Mises à jour ──────────────────────────────────────────────────────────────
PS_MAJ = ("$r=@{};$r.h=@(Get-HotFix|?{$_.InstalledOn}|%{@{id=[string]$_.HotFixID;d=$_.InstalledOn.ToString('yyyy-MM-dd')}});"
          "$o=Get-CimInstance Win32_OperatingSystem;$r.v=@{n=[string]$o.Caption;b=[string]$o.BuildNumber};"
          "$r.rb=[bool](Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired');"
          "ConvertTo-Json -Compress -Depth 4 -InputObject $r")


def maj_windows(texte: str, maintenant: float) -> dict:
    d = _json(texte)
    dates = sorted((h.get("d") for h in _liste(d.get("h")) if h.get("d")), reverse=True)
    v = d.get("v") or {}
    derniere = dates[0] if dates else None
    return {"etat": "ok", "version": " ".join(x for x in (v.get("n"), f"({v.get('b')})" if v.get("b") else "") if x).strip() or None,
            "derniere": derniere, "joursDepuis": _jours(derniere, maintenant), "redemarrage": bool(d.get("rb")), "enAttente": None,
            "auto": None, "correctifs": len(dates)}


def _plist_val(texte: str, cle: str) -> str | None:
    m = re.search(rf"^\s*{cle}\s*=\s*\"?([^\";\n]*)\"?;", texte or "", re.M)
    return m.group(1).strip() if m else None


@collecteur("mises_a_jour", "mises_a_jour",
            lit={WINDOWS: ["Liste des correctifs installés et leur date", "Version de Windows, redémarrage en attente"],
                 MACOS: ["Version de macOS et réglages de mise à jour automatique (sans interroger les serveurs d'Apple)"],
                 LINUX: ["Paquets à mettre à jour d'après le cache local (simulation, sans téléchargement)", "Redémarrage requis, mises à jour automatiques"]},
            commandes={WINDOWS: ["Get-HotFix", "Get-CimInstance Win32_OperatingSystem"],
                       MACOS: ["sw_vers -productVersion", "defaults read /Library/Preferences/com.apple.SoftwareUpdate"],
                       LINUX: ["apt-get -s upgrade", "systemctl is-enabled unattended-upgrades", "cat /etc/os-release"]})
def collecter_maj(ctx: Contexte) -> dict:
    ex, now = ctx.ex, _maintenant(ctx)
    if ex.systeme == WINDOWS:
        r = ex.powershell("windows.maj", PS_MAJ, 60)
        if not r.ok:
            return indisponible("delai" if r.delai else "absent" if r.absente else "erreur")
        try:
            return maj_windows(r.out, now)
        except (ValueError, TypeError):
            return indisponible("erreur")
    if ex.systeme == MACOS:
        v = ex.cmd("macos.version", ["sw_vers", "-productVersion"])
        p = ex.cmd("macos.softwareupdate", ["defaults", "read", "/Library/Preferences/com.apple.SoftwareUpdate"])
        if v.absente:
            return indisponible("absent")
        txt = p.out if p.ok else ""
        derniere = _plist_val(txt, "LastSuccessfulDate")
        attente = _plist_val(txt, "LastRecommendedUpdatesAvailable")
        auto = _plist_val(txt, "AutomaticCheckEnabled")
        return {"etat": "ok" if p.ok else "partiel", "version": ("macOS " + v.out.strip()) if v.ok else None, "derniere": derniere[:10] if derniere else None,
                "joursDepuis": _jours(derniere, now), "enAttente": int(attente) if attente and attente.isdigit() else None,
                "redemarrage": None, "auto": None if auto is None else auto == "1"}
    osr = ex.lire("/etc/os-release") or ""
    m = re.search(r'^PRETTY_NAME="?([^"\n]*)', osr, re.M)
    version = m.group(1) if m else None
    redemarrage = ex.existe("/var/run/reboot-required")
    a = ex.cmd("linux.apt", ["apt-get", "-s", "-o", "Debug::NoLocking=1", "upgrade"], 60)
    if a.ok:
        inst = [x for x in a.out.splitlines() if x.startswith("Inst ")]
        secu = sum(1 for x in inst if "-security" in x)
        stamp = ex.date("/var/lib/apt/periodic/update-success-stamp") or ex.date("/var/cache/apt/pkgcache.bin")
        derniere = dt.datetime.fromtimestamp(stamp, dt.timezone.utc).strftime("%Y-%m-%d") if stamp else None
        auto = ex.cmd("linux.unattended", ["systemctl", "is-enabled", "unattended-upgrades"])
        return {"etat": "ok", "version": version, "gestionnaire": "apt", "enAttente": len(inst), "securite": secu, "redemarrage": redemarrage,
                "derniere": derniere, "joursDepuis": _jours(derniere, now),
                "auto": None if auto.absente or not auto.out.strip() else auto.out.strip() == "enabled"}
    # autres gestionnaires (dnf, zypper, pacman) : compter les mises à jour interrogerait le réseau → non fait
    return {"etat": "partiel", "version": version, "gestionnaire": None, "enAttente": None, "redemarrage": redemarrage, "derniere": None,
            "joursDepuis": None, "auto": None}


# ── Chiffrement ───────────────────────────────────────────────────────────────
PS_CHIFFREMENT = ("$r=@{sd=$env:SystemDrive};try{$r.v=@(Get-BitLockerVolume -ErrorAction Stop|%{@{m=[string]$_.MountPoint;p=[string]$_.ProtectionStatus;"
                  "s=[string]$_.VolumeStatus;t=[string]$_.VolumeType;e=[string]$_.EncryptionMethod}})}catch{$r.err='droits'};"
                  "try{$r.sh=(New-Object -ComObject Shell.Application).NameSpace($env:SystemDrive+'\\').Self.ExtendedProperty('System.Volume.BitLockerProtection')}catch{};"
                  "ConvertTo-Json -Compress -Depth 4 -InputObject $r")
SHELL_BITLOCKER = {1: True, 3: True, 6: True, 2: False, 8: False, 5: False}   # 5 : suspendu ; 8 : en attente d'activation


def chiffrement_windows(texte: str) -> dict:
    d = _json(texte)
    sd = (d.get("sd") or "C:").upper()
    vols = []
    for v in _liste(d.get("v")):
        on = str(v.get("p")).lower() == "on"
        vols.append({"nom": v.get("m") or "?", "chiffre": on, "systeme": (v.get("m") or "").upper().startswith(sd) or str(v.get("t")).lower() == "operatingsystem",
                     "methode": v.get("e") if v.get("e") not in (None, "", "None") else None, "suspendu": not on and "fullyencrypted" in str(v.get("s")).lower()})
    if vols:
        sysv = next((v for v in vols if v["systeme"]), vols[0])
        return {"etat": "ok", "outil": "BitLocker", "volumes": vols, "systeme": sysv["chiffre"], "suspendu": sysv["suspendu"]}
    sh = d.get("sh")
    if isinstance(sh, int) and sh in SHELL_BITLOCKER:   # lu sans droits administrateur (Explorateur)
        return {"etat": "partiel", "outil": "BitLocker", "volumes": [{"nom": sd, "chiffre": SHELL_BITLOCKER[sh], "systeme": True, "methode": None, "suspendu": sh == 5}],
                "systeme": SHELL_BITLOCKER[sh], "suspendu": sh == 5}
    if d.get("err") == "droits":
        return indisponible("droits", outil="BitLocker")
    return indisponible("absent", outil="BitLocker")


def chiffrement_lsblk(texte: str) -> dict:
    d = _json(texte)

    def points(n):
        mp = n.get("mountpoints") or [n.get("mountpoint")]
        return [x for x in mp if x]

    def chemin_racine(n, pile):
        pile = pile + [n]
        if "/" in points(n):
            return pile
        for c in n.get("children") or []:
            r = chemin_racine(c, pile)
            if r:
                return r
        return None

    for dev in d.get("blockdevices") or []:
        p = chemin_racine(dev, [])
        if p:
            chiffre = any(x.get("type") == "crypt" or x.get("fstype") == "crypto_LUKS" for x in p)
            return {"etat": "ok", "outil": "LUKS", "volumes": [{"nom": p[-1].get("name") or "/", "chiffre": chiffre, "systeme": True, "methode": "LUKS" if chiffre else None}],
                    "systeme": chiffre}
    return indisponible("erreur", outil="LUKS")


@collecteur("chiffrement", "chiffrement",
            lit={WINDOWS: ["État BitLocker des volumes (sans droits administrateur : celui du disque système seulement)"],
                 MACOS: ["État de FileVault"], LINUX: ["Disposition des disques et volumes chiffrés (LUKS)"]},
            commandes={WINDOWS: ["Get-BitLockerVolume", "Shell.Application System.Volume.BitLockerProtection"], MACOS: ["fdesetup status"],
                       LINUX: ["lsblk -J -o NAME,TYPE,FSTYPE,MOUNTPOINTS"]})
def collecter_chiffrement(ctx: Contexte) -> dict:
    ex = ctx.ex
    if ex.systeme == WINDOWS:
        r = ex.powershell("windows.chiffrement", PS_CHIFFREMENT)
        if not r.ok:
            return indisponible("delai" if r.delai else "absent" if r.absente else "erreur")
        try:
            return chiffrement_windows(r.out)
        except (ValueError, TypeError):
            return indisponible("erreur")
    if ex.systeme == MACOS:
        r = ex.cmd("macos.filevault", ["fdesetup", "status"])
        if r.absente or not r.out.strip():
            return indisponible("absent" if r.absente else "erreur", outil="FileVault")
        on = bool(re.search(r"FileVault is On", r.out, re.I))
        return {"etat": "ok", "outil": "FileVault", "volumes": [{"nom": "/", "chiffre": on, "systeme": True, "methode": "FileVault" if on else None}],
                "systeme": on, "enCours": "progress" in r.out.lower()}
    r = ex.cmd("linux.lsblk", ["lsblk", "-J", "-o", "NAME,TYPE,FSTYPE,MOUNTPOINTS"])
    if not r.ok:   # lsblk ancien : MOUNTPOINT au singulier
        r = ex.cmd("linux.lsblk.ancien", ["lsblk", "-J", "-o", "NAME,TYPE,FSTYPE,MOUNTPOINT"])
    if r.absente:
        return indisponible("absent", outil="LUKS")
    if not r.ok:
        return indisponible("erreur", outil="LUKS")
    try:
        return chiffrement_lsblk(r.out)
    except (ValueError, TypeError):
        return indisponible("erreur", outil="LUKS")
