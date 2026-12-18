"""Sentinelle — jeux de données SYNTHÉTIQUES (mode démonstration et tests).

Ils imitent les sorties des commandes lues par les collecteurs (PowerShell en JSON, lsof, ss, systemctl…) pour une
machine fictive par système. Aucune de ces valeurs ne vient d'une vraie machine. Les dates sont calculées à partir de
« maintenant » pour que la démonstration reste parlante dans le temps.
"""
from __future__ import annotations

import datetime as dt
import json
import time

from .base import REGLE_PORT


def _date(maintenant: float, jours: int) -> str:
    return dt.datetime.fromtimestamp(maintenant - jours * 86400, dt.timezone.utc).strftime("%Y-%m-%d")


# ── Windows ───────────────────────────────────────────────────────────────────
def windows(maintenant: float) -> dict:
    proc = [{"i": 4, "n": "System", "c": None}, {"i": 1104, "n": "svchost", "c": "C:\\Windows\\System32\\svchost.exe"},
            {"i": 5120, "n": "chrome", "c": "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"},
            {"i": 6230, "n": "OneDrive", "c": "C:\\Users\\demo\\AppData\\Local\\Microsoft\\OneDrive\\OneDrive.exe"},
            {"i": 7311, "n": "ms-teams", "c": "C:\\Program Files\\WindowsApps\\MSTeams\\ms-teams.exe"},
            {"i": 7420, "n": "Spotify", "c": "C:\\Users\\demo\\AppData\\Roaming\\Spotify\\Spotify.exe"},
            {"i": 8800, "n": "syncdrv", "c": "C:\\Users\\demo\\AppData\\Local\\Temp\\syncdrv\\syncdrv.exe"},
            {"i": 9001, "n": "llama-server", "c": "C:\\Users\\demo\\seydam\\engine\\llama-server.exe"},
            {"i": 3388, "n": "MsMpEng", "c": None}]
    tcp = [
        {"a": "0.0.0.0", "b": 445, "c": "0.0.0.0", "d": 0, "s": "Listen", "i": 4},
        {"a": "0.0.0.0", "b": 3389, "c": "0.0.0.0", "d": 0, "s": "Listen", "i": 1104},
        {"a": "0.0.0.0", "b": 135, "c": "0.0.0.0", "d": 0, "s": "Listen", "i": 1104},
        {"a": "127.0.0.1", "b": 8090, "c": "0.0.0.0", "d": 0, "s": "Listen", "i": 9001},
        {"a": "0.0.0.0", "b": 5900, "c": "0.0.0.0", "d": 0, "s": "Listen", "i": 8800},
        {"a": "192.168.1.20", "b": 50110, "c": "142.250.74.110", "d": 443, "s": "Established", "i": 5120},
        {"a": "192.168.1.20", "b": 50111, "c": "142.250.74.110", "d": 443, "s": "Established", "i": 5120},
        {"a": "192.168.1.20", "b": 50112, "c": "151.101.1.140", "d": 443, "s": "Established", "i": 5120},
        {"a": "192.168.1.20", "b": 50120, "c": "13.107.42.14", "d": 443, "s": "Established", "i": 6230},
        {"a": "192.168.1.20", "b": 50130, "c": "52.112.0.10", "d": 443, "s": "Established", "i": 7311},
        {"a": "192.168.1.20", "b": 50140, "c": "35.186.224.25", "d": 443, "s": "Established", "i": 7420},
        {"a": "192.168.1.20", "b": 50150, "c": "185.199.110.10", "d": 8443, "s": "Established", "i": 8800},
        {"a": "192.168.1.20", "b": 50151, "c": "93.184.215.14", "d": 80, "s": "Established", "i": 1104},
        {"a": "192.168.1.20", "b": 50160, "c": "192.168.1.50", "d": 445, "s": "Established", "i": 4},
        {"a": "192.168.1.20", "b": 50170, "c": "20.190.160.20", "d": 443, "s": "Established", "i": 2240},
        {"a": "192.168.1.20", "b": 50171, "c": "142.250.74.110", "d": 443, "s": "TimeWait", "i": 0},
        {"a": "0.0.0.0", "b": 50180, "c": "0.0.0.0", "d": 0, "s": "Bound", "i": 5120},
        {"a": "127.0.0.1", "b": 50190, "c": "127.0.0.1", "d": 8090, "s": "Established", "i": 5120},
    ]
    udp = [{"a": "0.0.0.0", "b": 5353, "i": 1104}, {"a": "0.0.0.0", "b": 137, "i": 4}]
    services = [
        {"n": "WinDefend", "d": "Service Microsoft Defender Antivirus", "s": "Running", "m": "Auto", "p": "\"C:\\ProgramData\\Microsoft\\Windows Defender\\platform\\MsMpEng.exe\"", "a": "LocalSystem"},
        {"n": "Dnscache", "d": "Client DNS", "s": "Running", "m": "Auto", "p": "C:\\Windows\\system32\\svchost.exe -k NetworkService", "a": "NT AUTHORITY\\NetworkService"},
        {"n": "TermService", "d": "Services Bureau à distance", "s": "Running", "m": "Manual", "p": "C:\\Windows\\System32\\svchost.exe -k NetworkService", "a": "NT AUTHORITY\\NetworkService"},
        {"n": "Spooler", "d": "Spouleur d'impression", "s": "Running", "m": "Auto", "p": "C:\\Windows\\System32\\spoolsv.exe", "a": "LocalSystem"},
        {"n": "AnyDesk", "d": "AnyDesk Service", "s": "Running", "m": "Auto", "p": "\"C:\\Program Files (x86)\\AnyDesk\\AnyDesk.exe\" --service", "a": "LocalSystem"},
        {"n": "SyncDrvSvc", "d": "Sync Driver Helper", "s": "Running", "m": "Auto", "p": "C:\\Users\\demo\\AppData\\Local\\Temp\\syncdrv\\syncsvc.exe", "a": "LocalSystem"},
        {"n": "wuauserv", "d": "Windows Update", "s": "Stopped", "m": "Manual", "p": "C:\\Windows\\system32\\svchost.exe -k netsvcs", "a": "LocalSystem"},
    ]
    return {
        "systeme": "windows", "admin": False, "accueil": "C:\\Users\\demo",
        "commandes": {
            "windows.reseau": json.dumps({"tcp": tcp, "udp": udp, "proc": proc}),
            "windows.parefeu": json.dumps({"p": [{"n": "Domain", "e": "True", "i": "NotConfigured"}, {"n": "Private", "e": "True", "i": "NotConfigured"},
                                                 {"n": "Public", "e": "False", "i": "NotConfigured"}], "x": []}),
            "windows.antivirus": json.dumps({"d": {"svc": True, "av": True, "rt": True, "age": 2, "tp": True},
                                             "x": [{"n": "Windows Defender", "s": 397568}]}),
            "windows.maj": json.dumps({"h": [{"id": "KB5049999", "d": _date(maintenant, 62)}, {"id": "KB5048888", "d": _date(maintenant, 95)}],
                                       "v": {"n": "Microsoft Windows 11 Professionnel", "b": "26100"}, "rb": True}),
            "windows.chiffrement": json.dumps({"sd": "C:", "err": "droits", "sh": 2}),
            "windows.demarrage": json.dumps([
                {"n": "OneDrive", "c": "\"C:\\Users\\demo\\AppData\\Local\\Microsoft\\OneDrive\\OneDrive.exe\" /background", "l": "HKU\\S-1-5-21\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run", "u": "DEMO\\demo"},
                {"n": "Spotify", "c": "\"C:\\Users\\demo\\AppData\\Roaming\\Spotify\\Spotify.exe\" --autostart", "l": "HKU\\S-1-5-21\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run", "u": "DEMO\\demo"},
                {"n": "SecurityHealth", "c": "%windir%\\system32\\SecurityHealthSystray.exe", "l": "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run", "u": "Public"},
                {"n": "syncdrv", "c": "C:\\Users\\demo\\AppData\\Local\\Temp\\syncdrv\\syncdrv.exe -hidden", "l": "HKU\\S-1-5-21\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run", "u": "DEMO\\demo"}]),
            "windows.services": json.dumps(services),
            "windows.comptes": json.dumps({"a": [{"n": "DEMO\\demo", "t": "User", "s": "Local"}, {"n": "DEMO\\Administrateur", "t": "User", "s": "Local"}],
                                           "g": [False], "b": [True]}),
            "windows.partages": json.dumps({"s": [{"n": "ADMIN$", "p": "C:\\Windows", "d": "Administration à distance", "t": 2147483648},
                                                  {"n": "C$", "p": "C:\\", "d": "Partage par défaut", "t": 2147483648},
                                                  {"n": "IPC$", "p": "", "d": "IPC distant", "t": 2147483651},
                                                  {"n": "Photos", "p": "C:\\Users\\demo\\Pictures", "d": "", "t": 0}], "rdp": 0, "smb1": False}),
        },
    }


# ── macOS ─────────────────────────────────────────────────────────────────────
def macos(maintenant: float) -> dict:
    lsof = "\n".join([
        "p312", "cmDNSResponder", "f8", "PUDP", "n*:5353",
        "p640", "crapportd", "f5", "PTCP", "n*:49152", "TST=LISTEN",
        "p1500", "cSafari", "f30", "PTCP", "n192.168.1.30:51000->17.253.144.10:443", "TST=ESTABLISHED",
        "f31", "PTCP", "n192.168.1.30:51001->142.250.74.110:443", "TST=ESTABLISHED",
        "p1620", "cDropbox", "f12", "PTCP", "n192.168.1.30:51010->162.125.19.131:443", "TST=ESTABLISHED",
        "p1700", "cSlack", "f18", "PTCP", "n192.168.1.30:51020->34.237.73.95:443", "TST=ESTABLISHED",
        "p1800", "cpostgres", "f4", "PTCP", "n*:5432", "TST=LISTEN",
        "p1900", "cllama-server", "f3", "PTCP", "n127.0.0.1:8090", "TST=LISTEN",
        "p2000", "capsd", "f9", "PTCP", "n[2a01:e0a:1::30]:51030->[2620:149:a44::2]:5223", "TST=ESTABLISHED",
    ]) + "\n"
    sharing = ("List of Share Points\nname:\t\tPublic\npath:\t\t/Users/demo/Public\n\tafp:\t{\n\t\tname:\tPublic\n\t}\n\tsmb:\t{\n\t\tname:\tPublic\n\t}\n")
    return {
        "systeme": "macos", "admin": False, "accueil": "/Users/demo",
        "commandes": {
            "macos.lsof": lsof,
            "macos.parefeu.etat": "Firewall is disabled. (State = 0)\n",
            "macos.parefeu.furtif": "Firewall stealth mode is off\n",
            "macos.gatekeeper": "assessments enabled\n",
            "macos.sip": "System Integrity Protection status: enabled.\n",
            "macos.xprotect": "5287\n",
            "macos.version": "15.2\n",
            "macos.softwareupdate": ("{\n    AutomaticCheckEnabled = 1;\n    AutomaticDownload = 1;\n    LastRecommendedUpdatesAvailable = 2;\n"
                                     f"    LastSuccessfulDate = \"{_date(maintenant, 20)} 09:12:44 +0000\";\n}}\n"),
            "macos.filevault": "FileVault is On.\n",
            "macos.launchctl": "PID\tStatus\tLabel\n312\t0\tcom.apple.mDNSResponder\n-\t0\tcom.apple.screensharing\n1620\t0\tcom.getdropbox.dropbox.helper\n1800\t0\thomebrew.mxcl.postgresql\n",
            "macos.admins": "GroupMembership: root demo\n",
            "macos.invite": "0\n",
            "macos.sharing": sharing,
            "macos.desactives": ('disabled services = {\n\t"com.openssh.sshd" => enabled\n\t"com.apple.screensharing" => disabled\n}\n'),
        },
        "dossiers": {"/Library/LaunchAgents": ["com.getdropbox.dropbox.plist"], "/Library/LaunchDaemons": ["com.example.vpnhelper.plist"],
                     "~/Library/LaunchAgents": ["homebrew.mxcl.postgresql.plist", "com.demo.updater.plist"]},
    }


# ── Linux ─────────────────────────────────────────────────────────────────────
def linux(maintenant: float) -> dict:
    ss = "\n".join([
        "Netid State  Recv-Q Send-Q Local Address:Port   Peer Address:Port Process",
        'udp   UNCONN 0      0      127.0.0.53%lo:53       0.0.0.0:*     users:(("systemd-resolve",pid=610,fd=13))',
        'udp   UNCONN 0      0            0.0.0.0:5353     0.0.0.0:*     users:(("avahi-daemon",pid=700,fd=12))',
        'tcp   LISTEN 0      128          0.0.0.0:22       0.0.0.0:*     users:(("sshd",pid=812,fd=3))',
        'tcp   LISTEN 0      511          0.0.0.0:6379     0.0.0.0:*',
        'tcp   LISTEN 0      4096       127.0.0.1:8090     0.0.0.0:*     users:(("llama-server",pid=2400,fd=7))',
        'tcp   LISTEN 0      50                 *:21             *:*',
        'tcp   ESTAB  0      0       192.168.1.40:43210 142.250.74.110:443 users:(("firefox",pid=3100,fd=88))',
        'tcp   ESTAB  0      0       192.168.1.40:43211 104.16.132.229:443 users:(("firefox",pid=3100,fd=89))',
        'tcp   ESTAB  0      0       192.168.1.40:22    192.168.1.12:51522 users:(("sshd",pid=4100,fd=4))',
        'tcp   ESTAB  0      0       192.168.1.40:40100 91.189.91.82:80',
        'tcp   TIME-WAIT 0   0       192.168.1.40:40101 91.189.91.82:80',
    ]) + "\n"
    apt = "\n".join(["NOTE: This is only a simulation!", "Reading package lists...",
                     "Inst openssl [3.0.13-0ubuntu3.1] (3.0.13-0ubuntu3.4 Ubuntu:24.04/noble-updates, Ubuntu:24.04/noble-security [amd64])",
                     "Inst libssl3t64 [3.0.13-0ubuntu3.1] (3.0.13-0ubuntu3.4 Ubuntu:24.04/noble-security [amd64])",
                     "Inst htop [3.3.0-4] (3.3.0-4build1 Ubuntu:24.04/noble-updates [amd64])",
                     "Conf openssl (3.0.13-0ubuntu3.4 Ubuntu:24.04/noble-updates, Ubuntu:24.04/noble-security [amd64])"]) + "\n"
    lsblk = json.dumps({"blockdevices": [{"name": "nvme0n1", "type": "disk", "fstype": None, "mountpoints": [None], "children": [
        {"name": "nvme0n1p1", "type": "part", "fstype": "vfat", "mountpoints": ["/boot/efi"]},
        {"name": "nvme0n1p2", "type": "part", "fstype": "ext4", "mountpoints": ["/"]}]}]})
    return {
        "systeme": "linux", "admin": False, "accueil": "/home/demo",
        "commandes": {
            "linux.ss": ss,
            "linux.ufw": {"rc": 1, "out": "", "err": "ERROR: You need to be root to run this script\n"},
            "linux.systemctl.parefeu": {"rc": 3, "out": "active\ninactive\ninactive\n"},
            "linux.clamav": {"rc": 3, "out": "inactive\ninactive\n"},
            "linux.apt": apt,
            "linux.unattended": "enabled\n",
            "linux.lsblk": lsblk,
            "linux.demarrage": "cron.service enabled enabled\nssh.service enabled enabled\nredis-server.service enabled enabled\nvsftpd.service enabled enabled\n",
            "linux.services": ("cron.service loaded active running Regular background program processing daemon\n"
                               "ssh.service loaded active running OpenBSD Secure Shell server\n"
                               "redis-server.service loaded active running Advanced key-value store\n"),
            "linux.admins": "sudo:x:27:demo,backup\n",
            "linux.ssh": {"rc": 3, "out": "active\ninactive\n"},
        },
        "fichiers": {"/etc/ufw/ufw.conf": "# /etc/ufw/ufw.conf\nENABLED=no\nLOGLEVEL=low\n",
                     "/etc/os-release": 'PRETTY_NAME="Ubuntu 24.04.1 LTS"\nNAME="Ubuntu"\n',
                     "/etc/exports": "# partages NFS\n/srv/partage 192.168.1.0/24(rw,sync)\n",
                     "/etc/samba/smb.conf": "[global]\n   workgroup = WORKGROUP\n[musique]\n   path = /srv/musique\n   read only = yes\n"},
        "existe": ["/var/run/reboot-required"],
        "dates": {"/var/lib/apt/periodic/update-success-stamp": maintenant - 3 * 86400},
        "dossiers": {"/etc/xdg/autostart": ["gnome-keyring-ssh.desktop"], "~/.config/autostart": []},
    }


JEUX = {"windows": windows, "macos": macos, "linux": linux}


def jeu(systeme: str, maintenant: float | None = None) -> dict:
    return JEUX[systeme](maintenant or time.time())


# ── Corrections simulées : elles changent le jeu d'essai, jamais la machine ───
_CORRIGES: set[str] = set()
_EFFETS = {
    ("windows", "parefeu.profils_inactifs"): ("windows.parefeu", '"e": "False"', '"e": "True"'),
    ("windows", "partages.bureau_distant"): ("windows.partages", '"rdp": 0', '"rdp": 1'),
    ("macos", "parefeu.inactif"): ("macos.parefeu.etat", "disabled. (State = 0)", "enabled. (State = 1)"),
}


def simuler(code: str, commande: str, annuler: bool = False) -> str:
    if code == "reseau.port":
        code = REGLE_PORT + commande.split(REGLE_PORT)[1].split()[0]
    _CORRIGES.discard(code) if annuler else _CORRIGES.add(code)
    return "ok"


def jeu_courant(systeme: str) -> dict:
    d = jeu(systeme)
    for (s, code), (cmd, a, b) in _EFFETS.items():
        if s == systeme and code in _CORRIGES:
            d["commandes"][cmd] = d["commandes"][cmd].replace(a, b)
    if systeme == "windows":
        pf = json.loads(d["commandes"]["windows.parefeu"])
        pf["b"] = sorted(x for x in _CORRIGES if x.startswith(REGLE_PORT))
        d["commandes"]["windows.parefeu"] = json.dumps(pf)
    return d
