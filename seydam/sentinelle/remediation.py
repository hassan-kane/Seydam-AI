"""Sentinelle — corrections : ce que Sentinelle peut changer elle-même, avec l'accord de la personne à chaque fois.

Règles
- Liste fermée : chaque correction est écrite ici, pour un constat et un système précis. Le navigateur, le modèle et les
  fichiers de rapport ne fournissent jamais de commande ; les rares variables (profils du pare-feu) sont comparées à une
  liste de valeurs permises, car un fichier de rapport est modifiable par n'importe quel programme de la session.
- La personne voit la commande exacte avant de dire oui ; si elle a changé entre-temps (empreinte différente), rien n'est lancé.
- Les droits administrateur sont demandés par le système lui-même (contrôle de compte Windows, fenêtre de macOS, polkit).
  Seydam ne voit jamais le mot de passe et ne contourne aucune protection.
- Rien ne permet de désactiver un antivirus ou un pare-feu, sauf l'annulation d'une correction qui vient de l'activer.
- Les points qui demandent un choix (mises à jour, chiffrement, programmes inconnus) renvoient au réglage du système.
"""
from __future__ import annotations

import hashlib
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

from .base import LINUX, MACOS, REGLE_PORT, WINDOWS

DELAI = 240   # secondes, réponse à la demande d'autorisation comprise
PROFILS = ("Domain", "Private", "Public")


@dataclass(frozen=True)
class Correctif:
    effet: str                                    # ce qui change, en une phrase (traduite par l'interface)
    risque: str                                   # ce qui peut cesser de marcher
    faire: Callable[[dict], str]
    defaire: Callable[[dict], str] | None = None  # None : pas d'annulation depuis Seydam
    relire: str | None = None                     # catégorie à relire pour vérifier, si ce n'est pas celle du constat


@dataclass(frozen=True)
class Guide:
    libelle: str
    uri: str


def _profils(v: dict) -> str:
    xs = [x.strip() for x in str(v.get("profils") or "").split(",") if x.strip()]
    if not xs or any(x not in PROFILS for x in xs):
        raise ValueError("profil de pare-feu inconnu")
    return ",".join(xs)


def _regle(v: dict) -> tuple[int, str]:
    """Port et nom de la règle de pare-feu posée par Sentinelle (nom relu par le collecteur du pare-feu)."""
    port = v.get("port")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
        raise ValueError("port inconnu")
    return port, f"{REGLE_PORT}{port}"


def _fermer(v: dict) -> str:
    port, nom = _regle(v)
    return (f"Remove-NetFirewallRule -Name {nom} -ErrorAction SilentlyContinue; New-NetFirewallRule -Name {nom} -DisplayName 'Seydam Sentinelle, port {port}' "
            f"-Direction Inbound -Action Block -Protocol TCP -LocalPort {port} | Out-Null")


_FW = "/usr/libexec/ApplicationFirewall/socketfilterfw"
_RDP = r"Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' -Name fDenyTSConnections -Value "
_INVITE = "Get-LocalUser | Where-Object { $_.SID -like 'S-1-5-21-*-501' } | "   # par identifiant : le nom dépend de la langue
_PARE_FEU = "Un programme qui attend des connexions d'autres appareils peut demander une autorisation."
_RIEN = "Aucune gêne attendue."
_SANS_INVITE = "Une personne sans compte ne pourra plus ouvrir de session."
_MAC_INVITE = "/usr/bin/defaults write /Library/Preferences/com.apple.loginwindow GuestEnabled -bool "
_MAC_MAJ = "/usr/bin/defaults write /Library/Preferences/com.apple.SoftwareUpdate AutomaticCheckEnabled -bool "

CORRECTIFS: dict[tuple[str, str], Correctif] = {
    ("parefeu.inactif", WINDOWS): Correctif(
        "Active le pare-feu Windows sur tous les réseaux.", _PARE_FEU,
        lambda v: "Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True",
        lambda v: "Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled False"),
    ("parefeu.profils_inactifs", WINDOWS): Correctif(
        "Active le pare-feu Windows sur les réseaux où il est coupé.", _PARE_FEU,
        lambda v: f"Set-NetFirewallProfile -Profile {_profils(v)} -Enabled True",
        lambda v: f"Set-NetFirewallProfile -Profile {_profils(v)} -Enabled False"),
    ("parefeu.entrant_autorise", WINDOWS): Correctif(
        "Bloque par défaut les connexions entrantes non autorisées.", _PARE_FEU,
        lambda v: f"Set-NetFirewallProfile -Profile {_profils(v)} -DefaultInboundAction Block",
        lambda v: f"Set-NetFirewallProfile -Profile {_profils(v)} -DefaultInboundAction Allow"),
    ("antivirus.temps_reel", WINDOWS): Correctif(
        "Réactive la vérification des fichiers en temps réel par Microsoft Defender.", _RIEN,
        lambda v: "Set-MpPreference -DisableRealtimeMonitoring $false"),
    ("antivirus.signatures", WINDOWS): Correctif(
        "Télécharge les dernières signatures de Microsoft Defender.", "Aucune gêne attendue. Demande une connexion Internet.",
        lambda v: "Update-MpSignature"),
    ("chiffrement.suspendu", WINDOWS): Correctif(
        "Reprend la protection BitLocker du disque système.", _RIEN,
        lambda v: "Resume-BitLocker -MountPoint $env:SystemDrive | Out-Null"),
    ("comptes.invite", WINDOWS): Correctif(
        "Désactive le compte Invité de Windows.", _SANS_INVITE,
        lambda v: _INVITE + "Disable-LocalUser", lambda v: _INVITE + "Enable-LocalUser"),
    ("partages.smb1", WINDOWS): Correctif(
        "Désactive l'ancien protocole de partage SMB 1.",
        "Un très vieil appareil (imprimante, disque réseau) peut ne plus accéder aux partages.",
        lambda v: "Set-SmbServerConfiguration -EnableSMB1Protocol $false -Force",
        lambda v: "Set-SmbServerConfiguration -EnableSMB1Protocol $true -Force"),
    ("partages.bureau_distant", WINDOWS): Correctif(
        "Refuse les connexions Bureau à distance vers cet ordinateur.",
        "Tu ne pourras plus prendre la main sur cet ordinateur par ce moyen.",
        lambda v: _RDP + "1", lambda v: _RDP + "0"),
    ("reseau.port", WINDOWS): Correctif(
        "Ajoute au pare-feu Windows une règle qui bloque ce port pour les autres appareils.",
        "Les autres appareils ne pourront plus joindre ce service. Le programme, lui, n'est pas arrêté.",
        _fermer, lambda v: f"Remove-NetFirewallRule -Name {_regle(v)[1]}", relire="parefeu"),
    ("parefeu.inactif", MACOS): Correctif(
        "Active le coupe-feu de macOS.", _PARE_FEU,
        lambda v: f"{_FW} --setglobalstate on", lambda v: f"{_FW} --setglobalstate off"),
    ("comptes.invite", MACOS): Correctif(
        "Désactive le compte Invité de macOS.", _SANS_INVITE, lambda v: _MAC_INVITE + "false", lambda v: _MAC_INVITE + "true"),
    ("maj.auto", MACOS): Correctif(
        "Active la recherche automatique des mises à jour.", _RIEN, lambda v: _MAC_MAJ + "true", lambda v: _MAC_MAJ + "false"),
    ("maj.auto", LINUX): Correctif(
        "Active l'installation automatique des mises à jour de sécurité.", _RIEN,
        lambda v: "systemctl enable --now unattended-upgrades", lambda v: "systemctl disable --now unattended-upgrades"),
}

_W_MAJ = Guide("Ouvrir Windows Update", "ms-settings:windowsupdate")
_W_AV = Guide("Ouvrir Sécurité Windows", "windowsdefender:")
_W_CPT = Guide("Ouvrir les comptes", "ms-settings:otherusers")
_MAC = "x-apple.systempreferences:"
_M_MAJ = Guide("Ouvrir les mises à jour", _MAC + "com.apple.Software-Update-Settings.extension")
_M_PARTAGE = Guide("Ouvrir les réglages de partage", _MAC + "com.apple.Sharing-Settings.extension")
_M_SECU = Guide("Ouvrir Confidentialité et sécurité", _MAC + "com.apple.settings.PrivacySecurity.extension")
GUIDES: dict[tuple[str, str], Guide] = {
    **{(c, WINDOWS): _W_MAJ for c in ("maj.anciennes", "maj.en_attente", "maj.securite", "maj.redemarrage", "maj.auto")},
    **{(c, WINDOWS): _W_AV for c in ("antivirus.aucun", "antivirus.perime")},
    **{(c, WINDOWS): _W_CPT for c in ("comptes.admin_integre", "comptes.nombreux")},
    ("demarrage.suspect", WINDOWS): Guide("Ouvrir les programmes au démarrage", "ms-settings:startupapps"),
    ("services.suspect", WINDOWS): Guide("Ouvrir les applications installées", "ms-settings:appsfeatures"),
    ("chiffrement.non", WINDOWS): Guide("Ouvrir le chiffrement de l'appareil", "ms-settings:deviceencryption"),
    ("partages.dossiers", WINDOWS): Guide("Ouvrir les réglages réseau", "ms-settings:network-status"),
    **{(c, MACOS): _M_MAJ for c in ("maj.anciennes", "maj.en_attente", "maj.securite", "maj.redemarrage")},
    **{(c, MACOS): _M_PARTAGE for c in ("partages.dossiers", "partages.ecran")},
    **{(c, MACOS): _M_SECU for c in ("chiffrement.non", "antivirus.gatekeeper")},
    ("demarrage.suspect", MACOS): Guide("Ouvrir les éléments d'ouverture", _MAC + "com.apple.LoginItems-Settings.extension"),
}


def phrases() -> list[str]:
    return [s for c in CORRECTIFS.values() for s in (c.effet, c.risque)] + [g.libelle for g in GUIDES.values()]


def empreinte(code: str, commande: str) -> str:
    return hashlib.sha256(f"{code}\n{commande}".encode()).hexdigest()[:24]


def commande(code: str, systeme: str, vars: dict | None, annuler: bool = False) -> str | None:
    """Commande exacte, ou None si ce point ne se corrige pas (ou ne s'annule pas) depuis Seydam."""
    c = CORRECTIFS.get((code, systeme))
    fn = c and (c.defaire if annuler else c.faire)
    try:
        return fn(vars or {}) if fn else None
    except ValueError:
        return None


def remede(code: str, systeme: str, vars: dict | None) -> dict | None:
    """Ce que l'interface peut proposer pour un constat : correction (« auto ») ou réglage du système à ouvrir (« guide »)."""
    cmd = commande(code, systeme, vars)
    if cmd:
        c = CORRECTIFS[(code, systeme)]
        return {"type": "auto", "effet": c.effet, "risque": c.risque, "commande": cmd, "empreinte": empreinte(code, cmd),
                "annulable": c.defaire is not None}
    g = GUIDES.get((code, systeme))
    return {"type": "guide", "libelle": g.libelle} if g else None


# ── Exécution, avec l'autorisation demandée par le système ────────────────────
def elever(commande: str) -> str:
    """Lance une commande de CORRECTIFS avec les droits administrateur. Renvoie « ok », « refus » (autorisation refusée),
    « delai », « absent » (pas de moyen de demander l'autorisation) ou « echec »."""
    if sys.platform == "win32":
        return _windows(commande)
    if sys.platform == "darwin":
        txt = commande.replace("\\", "\\\\").replace('"', '\\"')
        argv = ["/usr/bin/osascript", "-e", f'do shell script "{txt}" with administrator privileges']
    else:
        argv = shlex.split(commande) if os.geteuid() == 0 else ["pkexec", *shlex.split(commande)]
    try:
        p = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=DELAI)
    except FileNotFoundError:
        return "absent"
    except subprocess.TimeoutExpired:
        return "delai"
    except OSError:
        return "echec"
    if p.returncode == 0:
        return "ok"
    refus = b"-128" in p.stderr if sys.platform == "darwin" else argv[0] == "pkexec" and p.returncode == 126
    return "refus" if refus else "echec"


def _windows(commande: str) -> str:
    import ctypes
    buf = ctypes.create_unicode_buffer(260)   # dossier donné par Windows, pas par une variable d'environnement modifiable
    ctypes.windll.kernel32.GetSystemDirectoryW(buf, 260)
    # commande en clair : elle reste lisible dans les détails de la demande de Windows
    script = "$ErrorActionPreference='Stop'; try { " + commande + " } catch { exit 1 }; exit 0"
    rc = _lancer_windows(buf.value + r"\WindowsPowerShell\v1.0\powershell.exe",
                         subprocess.list2cmdline(["-NoProfile", "-NonInteractive", "-Command", script]), "runas")
    return rc if isinstance(rc, str) else "ok" if rc == 0 else "echec"


def _lancer_windows(programme: str, arguments: str, verbe: str, delai: int = DELAI) -> int | str:
    """ShellExecuteEx : la façon prévue par Windows de demander l'autorisation (verbe « runas »). Code de sortie, ou
    « refus », « delai », « echec »."""
    import ctypes
    from ctypes import wintypes as w

    class INFO(ctypes.Structure):
        _fields_ = [("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR), ("lpFile", w.LPCWSTR),
                    ("lpParameters", w.LPCWSTR), ("lpDirectory", w.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", w.LPCWSTR), ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD),
                    ("hIcon", w.HANDLE), ("hProcess", w.HANDLE)]
    shell, noyau = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    shell.ShellExecuteExW.argtypes, shell.ShellExecuteExW.restype = [ctypes.POINTER(INFO)], w.BOOL
    noyau.WaitForSingleObject.argtypes, noyau.WaitForSingleObject.restype = [w.HANDLE, w.DWORD], w.DWORD
    noyau.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    noyau.CloseHandle.argtypes = [w.HANDLE]
    # 0x40 : garder le processus pour attendre sa fin ; 0x400 : pas de boîte d'erreur de Windows
    i = INFO(cbSize=ctypes.sizeof(INFO), fMask=0x40 | 0x400, lpVerb=verbe, lpFile=programme, lpParameters=arguments, nShow=0)
    if not shell.ShellExecuteExW(ctypes.byref(i)):
        return "refus" if ctypes.get_last_error() == 1223 else "echec"   # 1223 : la personne a répondu non
    if not i.hProcess:
        return "echec"
    try:
        if noyau.WaitForSingleObject(i.hProcess, delai * 1000) != 0:
            return "delai"
        rc = w.DWORD()
        noyau.GetExitCodeProcess(i.hProcess, ctypes.byref(rc))
        return int(rc.value)
    finally:
        noyau.CloseHandle(i.hProcess)


def ouvrir(code: str, systeme: str) -> bool:
    """Ouvre le réglage du système lié à un constat (adresse prise dans GUIDES, jamais reçue)."""
    g = GUIDES.get((code, systeme))
    if not g:
        return False
    try:
        if systeme == WINDOWS:
            os.startfile(g.uri)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["/usr/bin/open", g.uri], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False
