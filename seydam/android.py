"""Téléphone Android dans le Studio : le vrai émulateur du système, lancé sans fenêtre et montré dans Seydam.

Rien n'est livré avec Seydam : émulateur, adb et image d'Android viennent de leur éditeur, en version fixée et avec empreinte
vérifiée, après accord de la personne sur la licence du kit de développement (elle réserve l'usage aux applications Android et
interdit la redistribution). Un autre kit déjà présent sur la machine n'est ni lu ni modifié : dossier personnel, ports et jeton
sont à part.

Un seul téléphone par machine, tenu par une personne à la fois ; il est remis à zéro quand il change de mains. Les applications
essayées y restent enfermées : elles n'atteignent ni Seydam (appel_du_telephone, vérifié par la garde du serveur) ni les autres
services de l'ordinateur (règles posées dans le téléphone), sauf le port du projet qu'on ouvre exprès."""
from __future__ import annotations

import atexit
import hashlib
import io
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

from . import platforms
from .config import P
from .util import NO_WINDOW, download, spawn

LICENCE = {"nom": "Android Software Development Kit License Agreement", "date": "2019-01-16", "url": "https://developer.android.com/studio/terms"}
BASE = "https://dl.google.com/android/repository/"
IMAGES = BASE + "sys-img/android/"
VERSION = "16"
# système, processeur → (dossier, adresse, empreinte publiée, octets) ; l'image contient un seul dossier au nom du processeur
_X64 = ("img", IMAGES + "x86_64-36_r02.zip", "829c076e8ff448a336097ae25a355b495ba36e2c", 844217077)
_ARM = ("img", IMAGES + "arm64-v8a-36_r02.zip", "62ad6714df790f89c8a8ad32552ffe20bb16fe87", 810736863)
_ADB_MAC = ("", BASE + "platform-tools_r37.0.3-darwin.zip", "d48920e2650321710b4d15d3acd9e277d59cd55b", 16597626)
COMPOSANTS: dict[tuple[str, str], tuple] = {
    ("windows", "x64"): (("", BASE + "emulator-windows_x64-16970787.zip", "d069eab462ea1da4a18e21b0887c4f95ea240ffba26a1760db056a6f1b0c0338", 456613348),
                         ("", BASE + "platform-tools_r37.0.3-win.zip", "89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d", 8188601),
                         ("img", IMAGES + "x86_64-36_r02.zip", "e1b9d9fb665001ef27b16e57d8762a2d54aec6bff617e17506edb8676667b9da", 844217077)),
    ("linux", "x64"): (("", BASE + "emulator-linux_x64-16970787.zip", "5f7314368fc6c05c937f6991bb4106214dc389e7", 350068887),
                       ("", BASE + "platform-tools_r37.0.3-linux.zip", "e1579b288a7ae4e9bc28dedec6a154d78b3c04ed", 9571024), _X64),
    ("macos", "arm64"): (("", BASE + "emulator-darwin_aarch64-16970787.zip", "3ec739595d44092e835f006d806dd380bc8d6dd7", 420629851), _ADB_MAC, _ARM),
    ("macos", "x64"): (("", BASE + "emulator-darwin_x64-16970787.zip", "8845fc2dd60325425e3013dd0ed2c50e0beb68c0", 487638528), _ADB_MAC, _X64)}
PLACE = 9 << 30                     # archives, composants dépliés et données du téléphone
LARGEUR, HAUTEUR, DENSITE = 720, 1560, 320
REPOS_S = 900                       # personne ne le regarde : il s'endort (son état est gardé)
DEMARRAGE_S = 240
MAX_APK = 2 << 30
PAQUET = re.compile(r"^[A-Za-z][\w]*(\.[A-Za-z][\w]*)+$")
TOUCHES = {"Enter", "Backspace", "Tab", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Delete", "Home", "End", "GoHome", "GoBack", "AppSwitch"}
_VERROU = threading.RLock()
_TEL: "Telephone | None" = None


class AndroidError(RuntimeError):
    pass


def dossier() -> Path:
    return P.home / "android"


def _cle() -> tuple[str, str]:
    return platforms.os_name(), "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"


def _exe(*chemin: str) -> Path:
    return dossier().joinpath(*chemin).with_suffix(".exe" if platforms.os_name() == "windows" else "")


def _version() -> str:
    return hashlib.sha256(json.dumps(COMPOSANTS.get(_cle())).encode()).hexdigest()[:16]


def installe() -> bool:
    try:
        return json.loads((dossier() / "installe.json").read_text(encoding="utf-8"))["version"] == _version()
    except (OSError, ValueError, KeyError):
        return False


def octets() -> int:
    return sum(c[3] for c in COMPOSANTS.get(_cle(), ()))


def impossible() -> str | None:
    """Ce qui empêche le téléphone de tourner ici. Seydam ne change jamais un réglage du système : il dit lequel manque."""
    if _cle() not in COMPOSANTS:
        return "Le téléphone Android n'existe pas encore pour ce type d'ordinateur."
    if platforms.os_name() == "windows" and not _hyperviseur():
        return "Windows doit d'abord activer la « Plateforme de l'hyperviseur Windows » (Fonctionnalités de Windows, puis redémarrage). Seydam ne change pas ce réglage à ta place."
    if platforms.os_name() == "linux" and not os.access("/dev/kvm", os.R_OK | os.W_OK):
        return "Ce compte n'a pas accès à la virtualisation (/dev/kvm). Active-la dans le BIOS, ou ajoute le compte au groupe kvm."
    return None


def _hyperviseur() -> bool:
    try:
        import ctypes
        present, ecrit = ctypes.c_int64(0), ctypes.c_uint32(0)
        return ctypes.WinDLL("WinHvPlatform.dll").WHvGetCapability(0, ctypes.byref(present), 8, ctypes.byref(ecrit)) == 0 and bool(present.value & 1)
    except (OSError, AttributeError):
        return False


# ── Installation ──────────────────────────────────────────────────────────────
def _verifier(f: Path, attendu: str) -> None:
    h = hashlib.new("sha1" if len(attendu) == 40 else "sha256")
    with open(f, "rb") as src:
        for bloc in iter(lambda: src.read(1 << 20), b""):
            h.update(bloc)
    if h.hexdigest() != attendu:
        f.unlink(missing_ok=True)
        raise AndroidError("Un composant d'Android est arrivé abîmé : il a été supprimé, relance l'installation.")


def _deplier(f: Path, vers: Path) -> None:
    import zipfile
    with zipfile.ZipFile(f) as z:
        z.extractall(vers)              # zipfile retire « .. » et les racines des chemins
        if sys.platform != "win32":     # droits d'exécution et liens, que zipfile ignore
            for i in z.infolist():
                mode, c = i.external_attr >> 16, vers / i.filename
                if (mode & 0o170000) == 0o120000:
                    cible = z.read(i).decode()
                    if cible.startswith("/") or not (c.parent / cible).resolve().is_relative_to(vers.resolve()):
                        raise AndroidError("Un composant d'Android est arrivé abîmé : il a été supprimé, relance l'installation.")
                    c.unlink()
                    c.symlink_to(cible)
                elif mode & 0o111 and c.is_file():
                    c.chmod(0o755)


def installer(qui: str, progress=None) -> None:
    """À n'appeler qu'après l'accord de la personne sur LICENCE (vérifié par la route)."""
    if (why := impossible()):
        raise AndroidError(why)
    if installe():
        return
    P.home.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(P.home).free < PLACE:
        raise AndroidError("Il faut 9 Go libres sur le disque pour le téléphone Android.")
    retirer()
    d = dossier()
    total, fait = octets(), 0
    for ou, url, empreinte, n in COMPOSANTS[_cle()]:
        def suivre(i, base=fait):
            if progress:
                progress({**i, "label": "Téléphone Android", "done": base + i["done"], "total": total})
        f = download(url, P.downloads / url.rsplit("/", 1)[1], "Téléphone Android", suivre)
        _verifier(f, empreinte)
        _deplier(f, d / ou)
        f.unlink(missing_ok=True)
        fait += n
    (d / "installe.json").write_text(json.dumps({"version": _version(), "licence": LICENCE, "accordDe": qui, "le": int(time.time())}, ensure_ascii=False), encoding="utf-8")


def retirer() -> None:
    arreter()
    (dossier() / "installe.json").unlink(missing_ok=True)
    for _ in range(60):                 # l'émulateur laisse un veilleur une vingtaine de secondes, qui tient ses fichiers
        shutil.rmtree(dossier(), ignore_errors=True)
        if not dossier().exists():
            return
        time.sleep(0.5)


# ── Isolement : reconnaître un appel venu du téléphone ────────────────────────
_vus: dict[tuple[str, int], tuple[float, bool]] = {}


def allume() -> bool:
    return bool(_TEL and _TEL.vivant())


def appel_du_telephone(ip: str | None, port: int | None) -> bool:
    """L'émulateur relaie les connexions de ses applications : pour Seydam, elles viennent de cet ordinateur, donc de son
    propriétaire. On cherche à quel programme appartient la connexion ; celles du téléphone sont refusées."""
    if not ip or not port or not allume():
        return False
    now, cle = time.monotonic(), (ip, port)
    if (v := _vus.get(cle)) and now - v[0] < 15:
        return v[1]
    try:
        chemin = _programme(ip, port)
    except Exception:  # noqa: BLE001 - système inhabituel : même règle que « introuvable »
        chemin = None
    # connexion déjà refermée : on ne sait plus d'où elle venait ; dans le doute, refus
    r = True if chemin is None else bool(chemin) and Path(chemin).is_relative_to(dossier().resolve())
    if len(_vus) > 2000:
        _vus.clear()
    _vus[cle] = (now, r)
    return r


def _programme(ip: str, port: int) -> str | None:
    """Programme qui tient cette extrémité de connexion ; "" s'il appartient au système ou à un autre compte."""
    ip = ip.removeprefix("::ffff:")
    if sys.platform == "win32":
        return _programme_windows(ip, port)
    if sys.platform == "darwin":
        r = subprocess.run(["/usr/sbin/lsof", "-nP", f"-iTCP@{f'[{ip}]' if ':' in ip else ip}:{port}", "-sTCP:ESTABLISHED", "-Fpn"], capture_output=True, text=True, timeout=5)
        pid = None
        for l in r.stdout.splitlines():
            if l[0] == "p":
                pid = l[1:]
            elif l[0] == "n" and l[1:].split("->")[0].endswith(f":{port}") and pid:
                return subprocess.run(["/bin/ps", "-o", "comm=", "-p", pid], capture_output=True, text=True, timeout=5).stdout.strip()
        return None
    for table in ("tcp", "tcp6"):
        for l in Path(f"/proc/net/{table}").read_text().splitlines()[1:]:
            c = l.split()
            if c[3] != "01" or int(c[1].rsplit(":", 1)[1], 16) != port:
                continue
            inode = f"socket:[{c[9]}]"
            for fd in Path("/proc").glob("[0-9]*/fd/*"):
                try:
                    if os.readlink(fd) == inode:
                        return os.readlink(fd.parent.parent / "exe")
                except OSError:
                    continue
            return ""
    return None


def _programme_windows(ip: str, port: int) -> str | None:
    import ctypes
    from ctypes import wintypes
    v6 = ":" in ip
    brut = socket.inet_pton(socket.AF_INET6 if v6 else socket.AF_INET, ip.split("%")[0])
    table = ctypes.WinDLL("iphlpapi.dll").GetExtendedTcpTable
    taille = wintypes.DWORD(0)
    tampon = None
    for _ in range(5):                  # la table peut grandir entre la mesure et la lecture
        if table(tampon, ctypes.byref(taille), False, 23 if v6 else 2, 5, 0) == 0 and tampon:
            break
        tampon = ctypes.create_string_buffer(taille.value + 4096)
        taille.value += 4096
    else:
        raise OSError("table des connexions illisible")
    b = tampon.raw
    n, ligne = int.from_bytes(b[:4], "little"), 56 if v6 else 24
    for i in range(n):
        l = b[4 + i * ligne:4 + (i + 1) * ligne]
        adresse, p, etat, pid = (l[:16], l[20:22], l[48:52], l[52:56]) if v6 else (l[4:8], l[8:10], l[:4], l[20:24])
        if int.from_bytes(p, "big") != port or adresse != brut or int.from_bytes(etat, "little") == 2:
            continue
        k32 = ctypes.WinDLL("kernel32.dll")
        k32.OpenProcess.restype = wintypes.HANDLE
        h = k32.OpenProcess(0x1000, False, int.from_bytes(pid, "little"))
        if not h:
            return None if pid == b"\0\0\0\0" else ""
        try:
            nom, long = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
            return nom.value if k32.QueryFullProcessImageNameW(wintypes.HANDLE(h), 0, nom, ctypes.byref(long)) else ""
        finally:
            k32.CloseHandle(wintypes.HANDLE(h))
    return None


# ── Messages de l'émulateur : le strict nécessaire de protobuf ────────────────
def _nb(n: int) -> bytes:
    n &= (1 << 64) - 1
    o = b""
    while n > 127:
        o += bytes([n & 127 | 128])
        n >>= 7
    return o + bytes([n])


def _ch(k: int, x) -> bytes:
    if isinstance(x, int):
        return _nb(k << 3) + _nb(x)
    x = x.encode() if isinstance(x, str) else x
    return _nb(k << 3 | 2) + _nb(len(x)) + x


def _lire(b: bytes) -> dict:
    i, d = 0, {}

    def var() -> int:
        nonlocal i
        r = s = 0
        while True:
            c = b[i]
            i += 1
            r |= (c & 127) << s
            s += 7
            if c < 128:
                return r
    while i < len(b):
        t = var()
        k, genre = t >> 3, t & 7
        if genre == 0:
            d[k] = var()
        elif genre == 2:
            n = var()
            d[k] = b[i:i + n]
            i += n
        else:
            i += 8 if genre == 1 else 4
    return d


def _ports() -> tuple[int, int, int]:
    """Console (paire), adb interne et commande : au-delà de ceux qu'un autre kit surveille (5554 à 5585)."""
    def libre(p: int) -> bool:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return True
            except OSError:
                return False
    for p in range(5600, 5680, 2):
        if libre(p) and libre(p + 1) and libre(p + 100) and libre(p + 101):
            return p, p + 100, p + 101
    raise AndroidError("Aucun port libre pour le téléphone Android.")


# ── Le téléphone ──────────────────────────────────────────────────────────────
class Telephone:
    def __init__(self, uid: str):
        self.uid, self.etat, self.erreur = uid, "demarrage", ""
        self.console, self.port_adb, self.port_rpc = _ports()
        self.proc: subprocess.Popen | None = None
        self.canal = None
        self.jeton: tuple = ()
        self.vues: dict[str, tuple] = {}         # spectateur → (rappel, hauteur voulue)
        self.image: bytes | None = None
        self.taille = (LARGEUR, HAUTEUR)
        self.paysage = False
        self.pannes: deque[str] = deque(maxlen=120)
        self.vu = time.monotonic()
        self._flux = None
        self._journal: subprocess.Popen | None = None
        self._service: subprocess.Popen | None = None
        self._fin = threading.Event()

    # démarrage et arrêt
    def _env(self) -> dict:
        """Un dossier personnel propre : ni clés, ni jeton, ni réglages d'un autre kit de développement."""
        chez = dossier() / "chez"
        tmp = chez / "local" / "Temp"
        tmp.mkdir(parents=True, exist_ok=True)
        e = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ANDROID", "ADB_", "QT_"))}
        return {**e, "ANDROID_SDK_ROOT": str(dossier()), "ANDROID_HOME": str(dossier()), "ANDROID_USER_HOME": str(chez / "android"),
                "ANDROID_EMULATOR_HOME": str(chez / "android"), "ANDROID_AVD_HOME": str(dossier() / "avd"), "ANDROID_ADB_SERVER_PORT": str(self.port_adb),
                "HOME": str(chez), "USERPROFILE": str(chez), "HOMEDRIVE": chez.drive, "HOMEPATH": str(chez)[len(chez.drive):], "XDG_RUNTIME_DIR": str(tmp),
                "LOCALAPPDATA": str(chez / "local"), "APPDATA": str(chez / "roaming"), "TEMP": str(tmp), "TMP": str(tmp), "TMPDIR": str(tmp)}

    def _appareil(self) -> bool:
        """Fiche du téléphone. Vrai s'il faut le remettre à zéro : il servait à quelqu'un d'autre."""
        avd = dossier() / "avd"
        a = avd / "seydam.avd"
        a.mkdir(parents=True, exist_ok=True)
        (dossier() / "chez" / "android").mkdir(parents=True, exist_ok=True)
        cpu = "arm64-v8a" if _cle()[1] == "arm64" else "x86_64"
        (avd / "seydam.ini").write_text(f"avd.ini.encoding=UTF-8\npath={a}\npath.rel=avd/seydam.avd\ntarget=android-36\n", encoding="utf-8")
        c = {"AvdId": "seydam", "avd.ini.encoding": "UTF-8", "abi.type": cpu, "hw.cpu.arch": cpu.split("-")[0], "hw.cpu.ncore": min(4, max(2, (os.cpu_count() or 4) // 2)),
             "hw.ramSize": 2048, "hw.lcd.width": LARGEUR, "hw.lcd.height": HAUTEUR, "hw.lcd.density": DENSITE, "hw.keyboard": "yes", "hw.mainKeys": "no",
             "hw.gpu.enabled": "yes", "hw.gpu.mode": "auto", "hw.camera.back": "none", "hw.camera.front": "none", "hw.audioInput": "no", "hw.audioOutput": "no",
             "hw.initialOrientation": "portrait", "disk.dataPartition.size": "4G", "image.sysdir.1": f"img/{cpu}/", "tag.id": "default", "PlayStore.enabled": "no", "showDeviceFrame": "no"}
        (a / "config.ini").write_text("".join(f"{k}={v}\n" for k, v in c.items()), encoding="utf-8")
        m = dossier() / "personne.txt"
        avant = m.read_text(encoding="utf-8") if m.exists() else ""
        m.write_text(self.uid, encoding="utf-8")
        return avant != self.uid

    def lancer(self) -> None:
        threading.Thread(target=self._demarrer, daemon=True, name="android").start()

    def _demarrer(self) -> None:
        try:
            neuf = self._appareil()
            annonces = dossier() / "chez" / "local" / "Temp" / "avd" / "running"
            shutil.rmtree(annonces, ignore_errors=True)
            # adb se détacherait de lui-même : lancé ainsi, il s'arrête avec Seydam, même brutalement
            self._service = spawn([str(_exe("platform-tools", "adb")), "nodaemon", "server"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, env=self._env(), cwd=str(dossier()))
            args = [str(_exe("emulator", "emulator")), "@seydam", "-port", str(self.console), "-grpc", str(self.port_rpc), "-grpc-use-token", "-no-window", "-no-audio",
                    "-no-boot-anim", "-no-metrics", "-no-location-ui", "-no-sim", "-gpu", "auto", *(["-wipe-data"] if neuf else [])]
            with open(dossier() / "emulateur.log", "wb") as journal:
                self.proc = spawn(args, stdin=subprocess.DEVNULL, stdout=journal, stderr=subprocess.STDOUT, env=self._env(), cwd=str(dossier()))
            limite = time.monotonic() + DEMARRAGE_S
            self.jeton = (("authorization", "Bearer " + self._attendre(limite, lambda: self._lire_jeton(annonces))),)
            self._attendre(limite, lambda: self._sh("getprop sys.boot_completed", 10) == "1")
            self._isoler()
            import grpc
            self.canal = grpc.insecure_channel(f"127.0.0.1:{self.port_rpc}", options=[("grpc.max_receive_message_length", 1 << 26), ("grpc.enable_http_proxy", 0)])
            self._sh("settings put global window_animation_scale 0.5; settings put global transition_animation_scale 0.5; svc power stayon true")
            self.etat, self.vu = "pret", time.monotonic()
            for f in (self._images, self._pannes, self._surveiller):
                threading.Thread(target=f, daemon=True, name=f"android-{f.__name__}").start()
        except Exception as e:  # noqa: BLE001 - dit à la personne, le téléphone est refermé
            if not self._fin.is_set():
                self.erreur = str(e) if isinstance(e, AndroidError) else "Le téléphone Android n'a pas pu démarrer."
                self.fermer("erreur")
        self._prevenir()

    def _attendre(self, limite: float, essai):
        while time.monotonic() < limite:
            if self._fin.is_set() or self.proc and self.proc.poll() is not None:
                raise AndroidError("Le téléphone Android s'est arrêté pendant son démarrage.")
            try:
                if (r := essai()):
                    return r
            except (OSError, subprocess.SubprocessError, AndroidError):
                pass
            time.sleep(0.4)
        raise AndroidError("Le téléphone Android met trop de temps à démarrer.")

    @staticmethod
    def _lire_jeton(annonces: Path) -> str | None:
        """Jeton écrit par l'émulateur que Seydam vient de lancer, dans le dossier de cet émulateur."""
        for f in annonces.glob("pid_*.ini"):
            for l in f.read_text(encoding="utf-8", errors="replace").splitlines():
                if l.startswith("grpc.token="):
                    return l.split("=", 1)[1].strip()
        return None

    def _isoler(self) -> None:
        """10.0.2.2 et fec0::2 désignent l'ordinateur vu du téléphone. Seul le compte système du téléphone peut lever la règle."""
        for outil, cible in (("iptables", "10.0.2.2"), ("ip6tables", "fec0::2")):
            regle = f"OUTPUT -d {cible} -j REJECT"
            self._sh(f"su 0 {outil} -C {regle} 2>/dev/null || su 0 {outil} -I {regle}")
        if "REJECT" not in self._sh("su 0 iptables -S OUTPUT"):
            raise AndroidError("Le téléphone Android n'a pas pu être isolé de cet ordinateur : il a été arrêté.")

    def vivant(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def fermer(self, etat: str = "arret") -> None:
        """Arrêt propre : l'émulateur garde l'état du téléphone, qui revient en quelques secondes la fois suivante."""
        if self._fin.is_set():
            return
        pret = self.etat == "pret"
        self._fin.set()
        self.etat = etat
        for x in (self._flux, self.canal):
            try:
                x and (x.cancel() if x is self._flux else x.close())
            except Exception:  # noqa: BLE001 - déjà fermé
                pass
        if self._journal:
            self._journal.kill()
        if self.vivant() and pret:
            try:
                self._adb("emu", "kill", delai=10)
                self.proc.wait(30)
            except (OSError, subprocess.SubprocessError, AndroidError):
                pass
        if self.vivant():
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True, creationflags=NO_WINDOW)
            else:
                self.proc.kill()
        if self._service:
            self._service.kill()
        self._prevenir()

    # commandes
    def _adb(self, *args: str, delai: float = 30) -> str:
        cmd = [str(_exe("platform-tools", "adb")), "-s", f"emulator-{self.console}", *args]
        r = subprocess.run(cmd, capture_output=True, timeout=delai, env=self._env(), stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        sortie = (r.stdout + (r.stderr if r.returncode else b"")).decode("utf-8", "replace").strip()
        if r.returncode and args[0] != "shell":
            raise AndroidError(sortie[-400:] or "Le téléphone Android ne répond pas.")
        return sortie

    def _sh(self, commande: str, delai: float = 30) -> str:
        return self._adb("shell", commande, delai=delai)

    def _rpc(self, nom: str, message: bytes) -> bytes:
        self.pret()
        import grpc
        try:
            return self.canal.unary_unary("/android.emulation.control.EmulatorController/" + nom, request_serializer=bytes, response_deserializer=bytes)(
                message, metadata=self.jeton, timeout=5)
        except (grpc.RpcError, ValueError) as e:
            raise AndroidError("Le téléphone Android ne répond pas.") from e

    def pret(self) -> None:
        if self.etat != "pret":
            raise AndroidError("Le téléphone Android n'est pas démarré.")
        self.vu = time.monotonic()

    # image
    def regarder(self, cle: str, rappel, hauteur: int = 900) -> None:
        nouvelle = max(400, min(HAUTEUR, int(hauteur)))
        avant = self._hauteur()
        self.vues[cle] = (rappel, nouvelle)
        self.vu = time.monotonic()
        rappel(self.public())
        if self.image:
            rappel(self.image)
        if self._flux and self._hauteur() != avant:
            self._flux.cancel()                          # reprend à la nouvelle taille

    def partir(self, cle: str) -> None:
        self.vues.pop(cle, None)
        self.vu = time.monotonic()
        if not self.vues and self._flux:
            self._flux.cancel()

    def _hauteur(self) -> int:
        return max((h for _, h in list(self.vues.values())), default=900)

    def _images(self) -> None:
        import grpc
        from PIL import Image
        while not self._fin.is_set():
            if not self.vues:
                self._fin.wait(0.15)
                continue
            h = self._hauteur()
            try:
                self._flux = self.canal.unary_stream("/android.emulation.control.EmulatorController/streamScreenshot", request_serializer=bytes, response_deserializer=bytes)(
                    _ch(1, 2) + _ch(3, h) + _ch(4, h), metadata=self.jeton)
                for m in self._flux:
                    x = _lire(m)
                    f = _lire(x.get(1, b""))
                    l, ht = f.get(3, 0), f.get(4, 0)
                    if not l or len(x.get(4, b"")) != l * ht * 3:
                        continue
                    im = Image.frombuffer("RGB", (l, ht), x[4], "raw", "RGB", 0, 1)
                    if self.paysage:                     # l'émulateur garde le sens du téléphone debout : on redresse
                        im = im.transpose(Image.Transpose.ROTATE_90)
                    o = io.BytesIO()
                    im.save(o, "JPEG", quality=80)
                    self.image, self.taille = o.getvalue(), im.size
                    for rappel, _ in list(self.vues.values()):
                        rappel(self.image)
            except (grpc.RpcError, ValueError):
                self._fin.wait(0.3)

    # gestes et touches (positions entre 0 et 1, indépendantes de la taille affichée)
    def toucher(self, x: float, y: float, appuye: bool) -> None:
        if self.paysage:
            x, y = 1 - float(y), float(x)
        px, py = (round(max(0.0, min(1.0, float(v))) * (t - 1)) for v, t in ((x, LARGEUR), (y, HAUTEUR)))
        self._rpc("sendTouch", _ch(1, _ch(1, px) + _ch(2, py) + _ch(3, 0) + _ch(4, 60 if appuye else 0) + _ch(5, 10)))

    def touche(self, nom: str) -> None:
        if nom not in TOUCHES:
            raise AndroidError("Touche inconnue.")
        self._rpc("sendKey", _ch(2, 2) + _ch(4, nom))

    def ecrire(self, texte: str) -> None:
        texte = texte[:5000]
        if texte.isascii() and texte.isprintable():
            self._rpc("sendKey", _ch(5, texte))
        elif texte:                                       # accents et autres écritures : par le presse-papiers du téléphone
            self._rpc("setClipboard", _ch(1, texte))
            time.sleep(0.25)
            self._sh("input keyevent 279")

    def tourner(self, paysage: bool) -> None:
        self.pret()
        self._sh(f"cmd window user-rotation lock {1 if paysage else 0}")
        self.paysage = paysage
        self._prevenir()

    # applications
    def applications(self) -> list[str]:
        self.pret()
        return sorted(l.removeprefix("package:") for l in self._sh("pm list packages -3").splitlines() if PAQUET.match(l.removeprefix("package:")))

    def poser(self, apk: Path) -> str:
        """Installe (ou met à jour) puis ouvre une application. Renvoie son nom de paquet."""
        self.pret()
        with open(apk, "rb") as f:
            if f.read(4) != b"PK\3\4":
                raise AndroidError("Ce fichier n'est pas une application Android (.apk).")
        self.pannes.clear()
        try:
            self._adb("install", "-r", "-t", str(apk), delai=300)
        except AndroidError as e:
            code = re.search(r"INSTALL_[A-Z_]+", str(e))
            raise AndroidError(REFUS.get(code[0] if code else "", f"Android a refusé l'application ({code[0] if code else 'raison inconnue'}).")) from e
        recents = re.findall(r"Package \[([\w.]+)\].*?lastUpdateTime=([\d: -]+)", self._sh("dumpsys package packages | grep -E 'Package \\[|lastUpdateTime'"), re.S)
        miennes = set(self.applications())
        paquet = max(((quand, p) for p, quand in recents if p in miennes), default=("", ""))[1]
        if paquet:
            self.ouvrir(paquet)
        return paquet

    def ouvrir(self, paquet: str) -> None:
        self.pret()
        if not PAQUET.match(paquet or ""):
            raise AndroidError("Application introuvable dans le téléphone.")
        if "No activities found" in self._sh(f"monkey -p {paquet} -c android.intent.category.LAUNCHER 1"):
            raise AndroidError("Cette application n'a pas d'écran à ouvrir.")

    def enlever(self, paquet: str) -> None:
        if paquet not in self.applications():
            raise AndroidError("Application introuvable dans le téléphone.")
        self._adb("uninstall", paquet)

    def page(self, url: str) -> None:
        """Ouvre une page dans le téléphone. Celle d'un projet : seul son port est relié, jamais celui de Seydam."""
        from . import navigateur
        self.pret()
        try:
            url = navigateur.adresse(url)
        except navigateur.NavError as e:
            raise AndroidError(str(e)) from e
        u = urlsplit(url)
        if navigateur.local(url):
            port = u.port or (443 if u.scheme == "https" else 80)
            self._adb("reverse", f"tcp:{port}", f"tcp:{port}")
        self._sh("am start -a android.intent.action.VIEW -d '" + url.replace("'", "%27") + "'")

    # pannes des applications essayées
    def _pannes(self) -> None:
        cmd = [str(_exe("platform-tools", "adb")), "-s", f"emulator-{self.console}", "logcat", "-b", "crash", "-v", "raw", "-T", "1"]
        self._journal = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=self._env(), creationflags=NO_WINDOW)
        dernier = 0.0
        for l in self._journal.stdout:
            t = l.decode("utf-8", "replace").rstrip()
            if not t or t.startswith("--------- "):
                continue
            self.pannes.append(t[:400])
            if time.monotonic() - dernier > 0.5:
                dernier = time.monotonic()
                threading.Timer(0.6, self._prevenir).start()

    def _surveiller(self) -> None:
        while not self._fin.wait(2):
            if not self.vivant():
                self.erreur = "Le téléphone Android s'est arrêté."
                return self.fermer("erreur")
            if not self.vues and time.monotonic() - self.vu > REPOS_S:
                return self.fermer()

    def public(self) -> dict:
        return {"t": "etat", "etat": self.etat, "erreur": self.erreur, "paysage": self.paysage, "pannes": list(self.pannes)}

    def _prevenir(self) -> None:
        for rappel, _ in list(self.vues.values()):
            rappel(self.public())


REFUS = {
    "INSTALL_FAILED_NO_MATCHING_ABIS": "Cette application est faite pour un autre processeur : construis-la aussi pour x86_64 (arm64 sur un Mac récent).",
    "INSTALL_FAILED_OLDER_SDK": "Cette application demande une version d'Android plus récente que celle du téléphone.",
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": "Une autre version de cette application est installée avec une signature différente : retire-la d'abord.",
    "INSTALL_FAILED_VERSION_DOWNGRADE": "Une version plus récente de cette application est déjà installée : retire-la d'abord.",
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": "Le téléphone n'a plus assez de place.",
    "INSTALL_PARSE_FAILED_NO_CERTIFICATES": "Cette application n'est pas signée : construis la version de test (debug).",
}


# ── Accès ─────────────────────────────────────────────────────────────────────
def courant(uid: str) -> Telephone | None:
    t = _TEL
    return t if t and t.uid == uid else None


def exiger(uid: str) -> Telephone:
    if not (t := courant(uid)):
        raise AndroidError("Le téléphone Android n'est pas démarré.")
    return t


def occupe(uid: str) -> bool:
    return bool(_TEL and _TEL.uid != uid and _TEL.vivant())


def demarrer(uid: str) -> Telephone:
    global _TEL
    with _VERROU:
        if (why := impossible()):
            raise AndroidError(why)
        if not installe():
            raise AndroidError("Le téléphone Android n'est pas encore installé.")
        if occupe(uid):
            raise AndroidError("Le téléphone Android sert à quelqu'un d'autre en ce moment.")
        if _TEL and _TEL.uid == uid and _TEL.etat in ("demarrage", "pret"):
            return _TEL
        arreter()                                         # un arrêt en cours finit d'abord d'enregistrer l'état
        _TEL = Telephone(uid)
        _TEL.lancer()
        return _TEL


def arreter() -> None:
    global _TEL
    with _VERROU:
        if _TEL:
            _TEL.fermer()
            try:
                _TEL.proc and _TEL.proc.wait(40)
            except subprocess.TimeoutExpired:
                pass
        _TEL = None                                       # après : tant qu'il vit, ses appels restent refusés


atexit.register(arreter)


def apks(racine: Path) -> list[dict]:
    """Applications construites par le projet, la plus récente d'abord. Dossiers de dépendances ignorés."""
    out, vus = [], 0
    for d, sous, fichiers in os.walk(racine):
        sous[:] = [s for s in sous if s not in ("node_modules", ".git", ".gradle", ".venv", "venv", "intermediates") and not (Path(d) / s).is_symlink()]
        vus += 1
        if vus > 20000:
            break
        for f in fichiers:
            if f.lower().endswith(".apk"):
                c = Path(d) / f
                s = c.stat()
                out.append({"fichier": c.relative_to(racine).as_posix(), "octets": s.st_size, "le": s.st_mtime})
    return sorted(out, key=lambda a: -a["le"])[:20]
