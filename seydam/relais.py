"""Le processus qui garde Seydam ouvert, et qui installe une mise à jour pendant que Seydam est arrêté.

`seydam serve` lance ce relais, qui lance le vrai serveur et attend. Quand le serveur s'arrête avec le code CODE, le relais lit
l'ordre laissé par maj.py, sauvegarde les données, échange les fichiers, relance Seydam et attend sa première réponse. Si elle ne
vient pas, l'ancienne version, ses composants et ses données reviennent, puis Seydam redémarre.

Seulement la bibliothèque standard, et rien d'autre de Seydam : ce fichier tourne pendant que les autres sont remplacés."""
from __future__ import annotations

import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

CODE = 75                       # « relance-moi » : le serveur a laissé un ordre
ATTENTE_S = 240                 # première réponse de la nouvelle version (premier import, antivirus, disque lent)
RACINE = Path(__file__).resolve().parents[1]
GERES = ("seydam", "docs", "tests", "outils", "README.md", "LICENSE", "NOTICE", "requirements.txt", "install.ps1", "install.sh", "seydam.cmd", "manifeste.json")
# données qu'une nouvelle version peut réécrire au démarrage ; ni modèles, ni moteurs, ni fichiers déposés par les personnes
DOSSIERS = ("conversations", "keys", "designs", "documents", "cours", "examens", "kits", "charte", "sentinelle", "labo", "tls", "knowledge")
MAX_FICHIER = 60 * 1024 * 1024


def _lire(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_name(p.name + ".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(t, p)


def _dire(t: str) -> None:
    print(f"  {t}", flush=True)


# ── Fichiers ─────────────────────────────────────────────────────────────────
def _insister(geste, secondes: float = 20):
    """Windows garde un fichier fermé quelques instants (antivirus, indexation) : on réessaie avant d'abandonner."""
    fin = time.time() + secondes
    while True:
        try:
            return geste()
        except OSError:
            if time.time() > fin:
                raise
            time.sleep(0.4)


def _effacer(p: Path) -> None:
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


def echanger(racine: Path, neuf: Path, ancien: Path) -> None:
    """Met les fichiers de `neuf` à la place de ceux de `racine`, qui partent dans `ancien`. En cas d'échec, tout est remis."""
    _effacer(ancien)
    ancien.mkdir(parents=True)
    faits: list[tuple[Path, Path]] = []

    def deplacer(a: Path, b: Path):
        _insister(lambda: os.rename(a, b))
        faits.append((a, b))
    try:
        for nom in GERES:
            if (racine / nom).exists():
                deplacer(racine / nom, ancien / nom)
            if (neuf / nom).exists():
                deplacer(neuf / nom, racine / nom)
    except OSError:
        for a, b in reversed(faits):
            _insister(lambda a=a, b=b: os.rename(b, a))
        raise


def sauver_donnees(home: Path, vers: Path) -> None:
    _effacer(vers)
    vers.mkdir(parents=True)
    if os.name != "nt":
        vers.chmod(0o700)
    sources = [p for p in home.iterdir() if p.is_file() and p.suffix in (".json", ".jsonl", ".txt")]
    sources += [p for d in DOSSIERS for p in (home / d).rglob("*") if p.is_file()]
    for p in sources:
        try:
            if p.stat().st_size <= MAX_FICHIER:
                but = vers / p.relative_to(home)
                but.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, but)
        except FileNotFoundError:
            continue


def rendre_donnees(home: Path, depuis: Path) -> None:
    for p in depuis.rglob("*"):
        if p.is_file():
            but = home / p.relative_to(depuis)
            but.parent.mkdir(parents=True, exist_ok=True)
            _insister(lambda p=p, but=but: shutil.copy2(p, but))


def poser_paquets(noms: list[str], roues: Path) -> None:
    """Composants Python déjà téléchargés : rien n'est pris sur Internet à ce moment."""
    if not noms:
        return
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-index", "--no-deps",
                        "--find-links", str(roues), *noms], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise OSError("pip : " + (r.stderr or r.stdout).strip()[-300:])


# ── Serveur ──────────────────────────────────────────────────────────────────
def _sans_console() -> bool:
    if os.name != "nt":
        return False
    import ctypes
    return not ctypes.windll.kernel32.GetConsoleWindow()


def _lancer(args: list[str], jeton: str = "") -> subprocess.Popen:
    env = {**os.environ, "SEYDAM_RELAIS": str(os.getpid()), "SEYDAM_MAJ_JETON": jeton}
    k = {"creationflags": subprocess.CREATE_NO_WINDOW} if _sans_console() else {}   # Seydam lancé en arrière-plan : pas de fenêtre noire
    for nom in ("stdin", "stdout", "stderr"):       # sans cela, un journal ou un tuyau n'arrive pas jusqu'au serveur sous Windows
        try:
            getattr(sys, nom).fileno()
            k[nom] = getattr(sys, nom)
        except (AttributeError, OSError, ValueError):
            k[nom] = subprocess.DEVNULL
    return subprocess.Popen([sys.executable, "-m", "seydam", *args], env=env, **k)


def _arreter(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    if os.name == "nt":     # avec ses propres programmes (moteur) : sinon ils garderaient la carte graphique et les fichiers
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    else:
        p.terminate()
    try:
        p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def _repond(p: subprocess.Popen, temoin: Path, jeton: str, attente: float) -> bool:
    fin = time.time() + attente
    while time.time() < fin and p.poll() is None:
        if _lire(temoin).get("jeton") == jeton:
            return True
        time.sleep(0.3)
    return False


def appliquer(ordre: dict, home: Path, racine: Path, relancer, attente: float = ATTENTE_S):
    """Installe ce que dit l'ordre, puis relance. Rend le serveur relancé ; le résultat est écrit pour l'interface."""
    maj, atelier = home / "maj", racine / ".maj"
    neuf, ancien, roues, donnees, resultat = atelier / "neuf", atelier / "ancien", maj / "roues", maj / "donnees", maj / "resultat.json"
    version, avant, p, echange, poses = ordre["version"], ordre["avant"], None, False, False
    _dire(f"Installation de Seydam {version}…")
    if ordre.get("retour"):         # l'ancienne version, gardée là, devient celle à installer
        neuf = atelier / "retour"
    try:
        if ordre.get("retour"):
            _effacer(neuf)
            _insister(lambda: os.rename(ancien, neuf))
        sauver_donnees(home, donnees)
        poses = True
        poser_paquets(ordre.get("paquets") or [], roues)
        echanger(racine, neuf, ancien)
        echange = True
        jeton = secrets.token_hex(8)
        p = relancer(jeton)
        if not _repond(p, maj / "temoin.json", jeton, attente):
            raise RuntimeError("la nouvelle version n'a pas répondu")
        _ecrire(resultat, {"ok": True, "version": version, "avant": avant, "date": time.time(), "retour": bool(ordre.get("retour")),
                           "paquets": ordre.get("paquetsAvant") or [], "paquetsAvant": ordre.get("paquets") or []})
        _dire(f"Seydam {version} est installé.")
        return p
    except Exception as e:  # noqa: BLE001 - quoi qu'il arrive, l'ancienne version doit revenir
        _dire(f"La mise à jour a échoué ({e}). Je remets la version {avant}…")
        if p:
            _arreter(p)
        if echange:
            rate = atelier / "rate"
            echanger(racine, ancien, rate)
            _effacer(rate)
            rendre_donnees(home, donnees)
        elif ordre.get("retour") and neuf.exists() and not ancien.exists():
            os.rename(neuf, ancien)
        if poses:
            try:
                poser_paquets(ordre.get("paquetsAvant") or [], roues)
            except OSError as x:
                _dire(f"Composants non remis : {x}")
        _effacer(donnees)
        _ecrire(resultat, {"ok": False, "version": version, "avant": avant, "date": time.time(), "raison": str(e)[:300], "retour": bool(ordre.get("retour"))})
        return relancer("")


def tenir(args: list[str], home: Path | None = None) -> int:
    if home is None:
        from .platforms import data_home
        home = data_home()
    ordre_f, courant = home / "maj" / "ordre.json", {}
    ordre_f.unlink(missing_ok=True)     # un ordre resté d'un arrêt brutal n'est jamais rejoué

    def fini(*_):
        if courant.get("p"):
            courant["p"].terminate()
    signal.signal(signal.SIGINT, lambda *_: None)       # Ctrl+C arrive aussi au serveur : c'est lui qui s'arrête proprement
    if os.name != "nt":
        signal.signal(signal.SIGTERM, fini)
        signal.signal(signal.SIGHUP, fini)
    suite = [*(args or ["serve"])]
    if "--no-browser" not in suite:
        suite.append("--no-browser")    # la page ouverte se recharge seule

    def relancer(jeton):
        courant["p"] = _lancer(suite, jeton)
        return courant["p"]
    p = courant["p"] = _lancer(args)
    while True:
        code = p.wait()
        ordre = _lire(ordre_f)
        ordre_f.unlink(missing_ok=True)
        if code != CODE or not ordre:
            return code
        p = appliquer(ordre, home, RACINE, relancer)


def surveiller_parent(arreter) -> None:
    """Côté serveur : si le relais disparaît (fenêtre fermée, programme arrêté), le serveur s'arrête aussi."""
    pid = int(os.environ.pop("SEYDAM_RELAIS", "0") or 0)
    if not pid:
        return

    def attendre():
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32
            k.OpenProcess.restype = ctypes.c_void_p
            k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            h = k.OpenProcess(0x00100000, False, pid)       # SYNCHRONIZE
            if h:
                k.WaitForSingleObject(h, 0xFFFFFFFF)
        else:
            while os.getppid() == pid:
                time.sleep(1)
        arreter()
        time.sleep(20)
        os._exit(1)
    threading.Thread(target=attendre, daemon=True).start()
