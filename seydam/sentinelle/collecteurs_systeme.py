"""Sentinelle — collecteurs du système : programmes au démarrage, services, comptes administrateurs, partages réseau
et accès à distance (lecture seule)."""
from __future__ import annotations

import json
import re

from .base import LINUX, MACOS, WINDOWS, Contexte, categorie, collecteur, indisponible

categorie("demarrage", "Programmes au démarrage", "Programmes lancés automatiquement à l'ouverture de session ou au démarrage.")
categorie("services", "Services", "Services du système : en cours d'exécution, démarrage automatique, emplacement.")
categorie("comptes", "Comptes administrateurs", "Comptes qui ont les droits d'administration, compte invité.")
categorie("partages", "Partages et accès à distance", "Dossiers partagés sur le réseau, bureau à distance, accès SSH, partage d'écran.")


def _liste(x) -> list:
    return x if isinstance(x, list) else [x] if x else []


def _json(texte: str):
    texte = (texte or "").strip()
    return json.loads(texte) if texte else []


def _echec(r) -> dict:
    return indisponible("delai" if r.delai else "absent" if r.absente else "erreur")


# ── Démarrage ─────────────────────────────────────────────────────────────────
PS_DEMARRAGE = ("$r=@(Get-CimInstance Win32_StartupCommand|%{@{n=[string]$_.Name;c=[string]$_.Command;l=[string]$_.Location;u=[string]$_.User}});"
                "ConvertTo-Json -Compress -Depth 3 -InputObject $r")
MAC_LANCEMENT = ("/Library/LaunchAgents", "/Library/LaunchDaemons", "~/Library/LaunchAgents")
LINUX_AUTOSTART = ("/etc/xdg/autostart", "~/.config/autostart")


def demarrage_windows(texte: str) -> dict:
    el = [{"nom": x.get("n") or "?", "commande": x.get("c") or "", "emplacement": x.get("l") or "", "compte": x.get("u") or ""}
          for x in _liste(_json(texte))]
    return {"etat": "ok", "elements": el}


@collecteur("demarrage", "demarrage",
            lit={WINDOWS: ["Entrées de démarrage automatique (registre Run, dossiers Démarrage) : nom et commande"],
                 MACOS: ["Noms des fichiers des dossiers LaunchAgents et LaunchDaemons"],
                 LINUX: ["Services activés au démarrage (systemd) et dossiers autostart de session"]},
            commandes={WINDOWS: ["Get-CimInstance Win32_StartupCommand"], MACOS: ["ls " + " ".join(MAC_LANCEMENT)],
                       LINUX: ["systemctl list-unit-files --type=service --state=enabled", "ls " + " ".join(LINUX_AUTOSTART)]})
def collecter_demarrage(ctx: Contexte) -> dict:
    ex = ctx.ex
    if ex.systeme == WINDOWS:
        r = ex.powershell("windows.demarrage", PS_DEMARRAGE)
        if not r.ok:
            return _echec(r)
        try:
            return demarrage_windows(r.out)
        except (ValueError, TypeError):
            return indisponible("erreur")
    el, lus = [], 0
    if ex.systeme == MACOS:
        for d in MAC_LANCEMENT:
            noms = ex.lister(d)
            if noms is None:
                continue
            lus += 1
            el += [{"nom": n[:-6] if n.endswith(".plist") else n, "commande": "", "emplacement": d, "compte": "~" in d and "utilisateur" or "système"}
                   for n in noms if not n.startswith(".")]
        return {"etat": "ok", "elements": el} if lus else indisponible("absent")
    r = ex.cmd("linux.demarrage", ["systemctl", "list-unit-files", "--type=service", "--state=enabled", "--no-legend", "--no-pager"])
    if r.ok:
        lus += 1
        for ligne in r.out.splitlines():
            p = ligne.split()
            if p and p[0].endswith(".service"):
                el.append({"nom": p[0][:-8], "commande": "", "emplacement": "systemd", "compte": "système"})
    for d in LINUX_AUTOSTART:
        noms = ex.lister(d)
        if noms is None:
            continue
        lus += 1
        el += [{"nom": n[:-8] if n.endswith(".desktop") else n, "commande": "", "emplacement": d, "compte": "~" in d and "utilisateur" or "système"}
               for n in noms if not n.startswith(".")]
    return {"etat": "ok", "elements": el} if lus else _echec(r)


# ── Services ──────────────────────────────────────────────────────────────────
PS_SERVICES = ("$r=@(Get-CimInstance Win32_Service|%{@{n=[string]$_.Name;d=[string]$_.DisplayName;s=[string]$_.State;m=[string]$_.StartMode;"
               "p=[string]$_.PathName;a=[string]$_.StartName}});ConvertTo-Json -Compress -Depth 3 -InputObject $r")
_ETAT_SVC = {"running": "actif", "stopped": "arrete"}
_DEM_SVC = {"auto": "auto", "manual": "manuel", "disabled": "desactive", "boot": "auto", "system": "auto"}


def services_windows(texte: str) -> dict:
    el = [{"nom": x.get("n") or "?", "affichage": x.get("d") or "", "etat": _ETAT_SVC.get(str(x.get("s")).lower(), "autre"),
           "demarrage": _DEM_SVC.get(str(x.get("m")).lower(), "autre"), "chemin": x.get("p") or "", "compte": x.get("a") or ""}
          for x in _liste(_json(texte))]
    return {"etat": "ok", "elements": el}


def services_launchctl(texte: str) -> dict:
    el = []
    for ligne in (texte or "").splitlines()[1:]:   # « PID Status Label »
        p = ligne.split(None, 2)
        if len(p) == 3:
            el.append({"nom": p[2], "affichage": "", "etat": "actif" if p[0].isdigit() else "arrete", "demarrage": "autre", "chemin": "", "compte": ""})
    return {"etat": "ok", "elements": el}


def services_systemd(texte: str) -> dict:
    el = []
    for ligne in (texte or "").splitlines():
        p = ligne.split(None, 4)
        if p and p[0].endswith(".service"):
            el.append({"nom": p[0][:-8], "affichage": p[4] if len(p) > 4 else "", "etat": "actif" if len(p) > 3 and p[3] == "running" else "autre",
                       "demarrage": "autre", "chemin": "", "compte": ""})
    return {"etat": "ok", "elements": el}


@collecteur("services", "services",
            lit={WINDOWS: ["Liste des services : nom, état, mode de démarrage, exécutable et compte"],
                 MACOS: ["Liste des services launchd chargés (nom, en cours ou non)"], LINUX: ["Services systemd en cours d'exécution"]},
            commandes={WINDOWS: ["Get-CimInstance Win32_Service"], MACOS: ["launchctl list"],
                       LINUX: ["systemctl list-units --type=service --state=running"]})
def collecter_services(ctx: Contexte) -> dict:
    ex = ctx.ex
    try:
        if ex.systeme == WINDOWS:
            r = ex.powershell("windows.services", PS_SERVICES, 60)
            return services_windows(r.out) if r.ok else _echec(r)
        if ex.systeme == MACOS:
            r = ex.cmd("macos.launchctl", ["launchctl", "list"])
            return services_launchctl(r.out) if r.ok else _echec(r)
        r = ex.cmd("linux.services", ["systemctl", "list-units", "--type=service", "--state=running", "--no-legend", "--no-pager", "--plain"])
        return services_systemd(r.out) if r.ok else _echec(r)
    except (ValueError, TypeError):
        return indisponible("erreur")


# ── Comptes administrateurs ───────────────────────────────────────────────────
PS_COMPTES = ("$r=@{};try{$r.a=@(Get-LocalGroupMember -SID 'S-1-5-32-544' -ErrorAction Stop|%{@{n=[string]$_.Name;t=[string]$_.ObjectClass;s=[string]$_.PrincipalSource}})}"
              "catch{try{$g=(New-Object Security.Principal.SecurityIdentifier 'S-1-5-32-544').Translate([Security.Principal.NTAccount]).Value.Split('\\')[1];"
              "$r.a=@(([ADSI]('WinNT://./'+$g+',group')).Invoke('Members')|%{@{n=[string]$_.GetType().InvokeMember('Name','GetProperty',$null,$_,$null);t='';s=''}})}catch{}};"
              "$r.g=@(Get-LocalUser|?{$_.SID.Value -like '*-501'}|%{[bool]$_.Enabled});"
              "$r.b=@(Get-LocalUser|?{$_.SID.Value -like '*-500'}|%{[bool]$_.Enabled});"
              "ConvertTo-Json -Compress -Depth 3 -InputObject $r")


def comptes_windows(texte: str) -> dict:
    d = _json(texte) or {}
    admins = []
    for a in _liste(d.get("a")):
        t = str(a.get("t") or "").lower()
        admins.append({"nom": a.get("n") or "?", "type": "groupe" if t == "group" else "utilisateur", "source": a.get("s") or ""})
    if not admins and d.get("a") is None:
        return indisponible("erreur")
    g, b = _liste(d.get("g")), _liste(d.get("b"))
    return {"etat": "ok", "admins": admins, "invite": bool(g[0]) if g else None, "adminIntegre": bool(b[0]) if b else None}


@collecteur("comptes", "comptes",
            lit={WINDOWS: ["Membres du groupe Administrateurs", "État des comptes Invité et Administrateur intégré"],
                 MACOS: ["Membres du groupe admin, compte invité"], LINUX: ["Membres des groupes sudo, wheel et admin"]},
            commandes={WINDOWS: ["Get-LocalGroupMember -SID S-1-5-32-544", "Get-LocalUser"],
                       MACOS: ["dscl . -read /Groups/admin GroupMembership", "defaults read /Library/Preferences/com.apple.loginwindow GuestEnabled"],
                       LINUX: ["getent group sudo wheel admin"]})
def collecter_comptes(ctx: Contexte) -> dict:
    ex = ctx.ex
    if ex.systeme == WINDOWS:
        r = ex.powershell("windows.comptes", PS_COMPTES)
        if not r.ok:
            return _echec(r)
        try:
            return comptes_windows(r.out)
        except (ValueError, TypeError):
            return indisponible("erreur")
    if ex.systeme == MACOS:
        r = ex.cmd("macos.admins", ["dscl", ".", "-read", "/Groups/admin", "GroupMembership"])
        if not r.ok:
            return _echec(r)
        noms = r.out.split(":", 1)[1].split() if ":" in r.out else []
        g = ex.cmd("macos.invite", ["defaults", "read", "/Library/Preferences/com.apple.loginwindow", "GuestEnabled"])
        return {"etat": "ok", "admins": [{"nom": n, "type": "utilisateur", "source": "local"} for n in noms if n != "root"],
                "invite": None if not g.ok else g.out.strip() == "1", "adminIntegre": None}
    r = ex.cmd("linux.admins", ["getent", "group", "sudo", "wheel", "admin"])
    if r.absente:
        return indisponible("absent")
    noms = []
    for ligne in r.out.splitlines():
        p = ligne.strip().split(":")
        if len(p) >= 4 and p[3]:
            noms += [x for x in p[3].split(",") if x]
    return {"etat": "ok", "admins": [{"nom": n, "type": "utilisateur", "source": "local"} for n in dict.fromkeys(noms)], "invite": None, "adminIntegre": None}


# ── Partages et accès à distance ──────────────────────────────────────────────
PS_PARTAGES = ("$r=@{};$r.s=@(Get-CimInstance Win32_Share|%{@{n=[string]$_.Name;p=[string]$_.Path;d=[string]$_.Description;t=[int64]$_.Type}});"
               "$v=Get-ItemProperty 'HKLM:\\System\\CurrentControlSet\\Control\\Terminal Server' -Name fDenyTSConnections;if($v){$r.rdp=[int]$v.fDenyTSConnections};"
               "try{$r.smb1=[bool](Get-SmbServerConfiguration -ErrorAction Stop).EnableSMB1Protocol}catch{};"
               "ConvertTo-Json -Compress -Depth 3 -InputObject $r")
_TYPE_PARTAGE = {0: "disque", 1: "imprimante", 2: "peripherique", 3: "ipc"}


def partages_windows(texte: str) -> dict:
    d = _json(texte) or {}
    parts = []
    for s in _liste(d.get("s")):
        t = int(s.get("t") or 0)
        parts.append({"nom": s.get("n") or "?", "chemin": s.get("p") or "", "description": s.get("d") or "",
                      "type": _TYPE_PARTAGE.get(t & 0xFFFF, "autre"), "special": bool(t & 0x80000000) or (s.get("n") or "").endswith("$")})
    rdp = d.get("rdp")
    return {"etat": "ok", "partages": parts, "bureauDistant": None if rdp is None else int(rdp) == 0, "ssh": None,
            "partageEcran": None, "smb1": d.get("smb1")}


def partages_sharing(texte: str) -> list[dict]:
    """Sortie de « sharing -l » (macOS) : un bloc par partage, « name: » et « path: » en début de ligne (les lignes
    indentées décrivent les protocoles du partage)."""
    parts = []
    for ligne in (texte or "").splitlines():
        m = re.match(r"^(name|path):\s*(.*)$", ligne)
        if not m:
            continue
        if m.group(1) == "name":
            parts.append({"nom": m.group(2).strip(), "chemin": "", "description": "", "type": "disque", "special": False})
        elif parts:
            parts[-1]["chemin"] = m.group(2).strip()
    return parts


def partages_linux(exports: str | None, smb: str | None) -> list[dict]:
    parts = []
    for ligne in (exports or "").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#"):
            parts.append({"nom": ligne.split()[0], "chemin": ligne.split()[0], "description": "NFS", "type": "disque", "special": False})
    section = None
    for ligne in (smb or "").splitlines():
        ligne = ligne.strip()
        m = re.match(r"^\[([^\]]+)\]", ligne)
        if m:
            section = m.group(1).strip()
            if section.lower() not in ("global", "printers", "print$", "homes"):
                parts.append({"nom": section, "chemin": "", "description": "Samba", "type": "disque", "special": False})
        elif section and parts and parts[-1]["nom"] == section and re.match(r"^path\s*=", ligne, re.I):
            parts[-1]["chemin"] = ligne.split("=", 1)[1].strip()
    return parts


@collecteur("partages", "partages",
            lit={WINDOWS: ["Dossiers et imprimantes partagés", "Bureau à distance autorisé ou non", "Protocole SMB 1 (si lisible)"],
                 MACOS: ["Dossiers partagés", "Connexion à distance (SSH) et partage d'écran activés ou non"],
                 LINUX: ["Partages NFS (/etc/exports) et Samba (smb.conf)", "Service SSH actif ou non"]},
            commandes={WINDOWS: ["Get-CimInstance Win32_Share", "Get-ItemProperty Terminal Server fDenyTSConnections", "Get-SmbServerConfiguration"],
                       MACOS: ["sharing -l", "launchctl print-disabled system"],
                       LINUX: ["cat /etc/exports /etc/samba/smb.conf", "systemctl is-active ssh sshd"]})
def collecter_partages(ctx: Contexte) -> dict:
    ex = ctx.ex
    if ex.systeme == WINDOWS:
        r = ex.powershell("windows.partages", PS_PARTAGES)
        if not r.ok:
            return _echec(r)
        try:
            return partages_windows(r.out)
        except (ValueError, TypeError):
            return indisponible("erreur")
    if ex.systeme == MACOS:
        s = ex.cmd("macos.sharing", ["sharing", "-l"])
        dis = ex.cmd("macos.desactives", ["launchctl", "print-disabled", "system"])
        if s.absente and dis.absente:
            return indisponible("absent")

        def actif(label):
            m = re.search(rf'"{re.escape(label)}"\s*=>\s*(\w+)', dis.out or "")
            return None if not m else m.group(1).lower() in ("false", "enabled")
        return {"etat": "ok" if s.ok else "partiel", "partages": partages_sharing(s.out) if s.ok else [], "bureauDistant": None,
                "ssh": actif("com.openssh.sshd"), "partageEcran": actif("com.apple.screensharing"), "smb1": None}
    exports, smb = ex.lire("/etc/exports"), ex.lire("/etc/samba/smb.conf")
    r = ex.cmd("linux.ssh", ["systemctl", "is-active", "ssh", "sshd"])
    ssh = None if r.absente else any(x.strip() == "active" for x in r.out.splitlines())
    return {"etat": "ok", "partages": partages_linux(exports, smb), "bureauDistant": None, "ssh": ssh, "partageEcran": None, "smb1": None}
