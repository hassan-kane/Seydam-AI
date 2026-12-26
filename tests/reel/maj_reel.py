"""Vraies mises à jour, de bout en bout : une copie installée, des versions servies en HTTP local, un vrai environnement Python.

    python tests/reel/maj_reel.py DOSSIER_JETABLE

Tout se passe dans DOSSIER_JETABLE (copie de Seydam, données, environnement Python, clé d'éditeur d'essai). Le moteur est celui des tests."""
import ctypes
import functools
import http.server
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from commun import RACINE, attendre, dire, ouvert, port_libre, preparer, verifier  # noqa: E402

from outils import publier as editeur  # noqa: E402
from seydam.relais import GERES  # noqa: E402

T = Path(sys.argv[1]).resolve() / "Dossier d'été"       # espace, apostrophe et accent : le nom d'un vrai dossier personnel
NT = os.name == "nt"
PHRASE = "phrase jetable pour l'essai"
T.mkdir(parents=True)
src, app, pub, home = T / "source", T / "installée", T / "publié", T / "données"
PORT, MOTEUR, WEB = port_libre(), port_libre(), port_libre()


def git(d, *a) -> None:
    subprocess.run(["git", "-c", "user.name=essai", "-c", "user.email=essai@example.invalid", "-c", "core.autocrlf=false", "-C", str(d), *a], check=True, capture_output=True)


# ── La version installée : les fichiers suivis par Git, comme install.ps1 et install.sh ──
src.mkdir()
ar = subprocess.run(["git", "-c", "core.autocrlf=false", "-C", str(RACINE), "archive", "--format=tar", "HEAD"], check=True, capture_output=True).stdout
subprocess.run(["tar", "-xf", "-"], cwd=src, input=ar, check=True)
git(src, "init", "-q")


def changer(fichier: str, motif: str, par: str) -> None:
    f = src / fichier
    s = f.read_bytes().decode("utf-8")
    n = re.sub(motif, lambda _: par, s, count=1, flags=re.M)
    assert n != s, f"motif introuvable dans {fichier}"
    f.write_bytes(n.encode("utf-8"))


def exiger(**versions) -> None:
    for nom, v in versions.items():
        changer("requirements.txt", rf"^{nom}\b.*$", f"{nom}=={v}")


exiger(segno="1.6.1", zstandard="0.23.0")
changer("seydam/maj.py", r'^CLE_EDITEUR = ".+?"', 'CLE_EDITEUR = ""')     # on part d'une version sans clé ; une clé jetable arrive plus loin
git(src, "add", "-A")
git(src, "commit", "-qm", "1.0.0")
app.mkdir()
for n in GERES:
    if (src / n).is_dir():
        shutil.copytree(src / n, app / n)
    elif (src / n).exists():
        shutil.copy2(src / n, app / n)
VERSION = re.search(r'__version__ = "(.+?)"', (app / "seydam/__init__.py").read_text("utf-8"))[1]

subprocess.run([sys.executable, "-m", "venv", str(app / ".venv")], check=True)      # second emplacement connu de seydam.cmd
PY = str(app / ".venv" / ("Scripts/python.exe" if NT else "bin/python"))
t = time.time()
subprocess.run([PY, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(app / "requirements.txt")], check=True)
dire("environnement Python installé", f"{time.time() - t:.0f} s")


def composants() -> tuple[str, ...]:
    code = "import segno, zstandard; from importlib.metadata import version as v; print(v('segno'), v('zstandard'), zstandard.__version__)"
    return tuple(subprocess.run([PY, "-c", code], check=True, capture_output=True, text=True).stdout.split())


# ── Publier ──
def publier(version: str, *changements, cle: Path | None = None) -> bytes:
    changer("seydam/__init__.py", r'^__version__ = ".*?"', f'__version__ = "{version}"')
    for f in changements:
        f()
    git(src, "add", "-A")
    git(src, "commit", "-qm", version)
    editeur.RACINE = src
    brut = editeur.paquet(pub, "## Nouveautés\n- essai")
    if cle:
        (pub / "manifeste.sig").write_bytes(editeur.signer(brut, cle, PHRASE))
    return brut


class Muet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


pub.mkdir()
web = http.server.ThreadingHTTPServer(("127.0.0.1", WEB), functools.partial(Muet, directory=str(pub)))
threading.Thread(target=web.serve_forever, daemon=True).start()

env = {k: v for k, v in os.environ.items() if not k.startswith("SEYDAM_")}
env |= {"SEYDAM_HOME": str(home), "PYTHONPATH": str(app), "SEYDAM_MAJ_URL": f"http://127.0.0.1:{WEB}/", "PYTHONUTF8": "1"}
if NT:
    env["USERPROFILE"] = str(T)     # seydam.cmd n'y trouve pas d'autre environnement Python que celui d'essai
preparer(home, PORT, MOTEUR, PY, app, env)
(home / "memory.json").write_text('{"temoin": 1}', "utf-8")
JOURNAL = T / "journal.txt"
c = httpx.Client(base_url=f"http://localhost:{PORT}", headers={"Origin": f"http://localhost:{PORT}"}, timeout=30)


def lancer(direct: bool = False) -> subprocess.Popen:
    k, commande = {}, [PY, "-m", "seydam"]
    if NT and not direct:       # comme une personne : la commande seydam, elle aussi remplacée par les mises à jour
        commande = [os.environ["COMSPEC"], "/d", "/c", str(app / "seydam.cmd")]
    if NT:      # une vraie console, cachée : Ctrl+C y arrive au relais et au serveur, comme dans la fenêtre d'une personne
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, 0)       # un lanceur de tests ignore souvent Ctrl+C, et ses enfants en héritent
        s = subprocess.STARTUPINFO()
        s.dwFlags, s.wShowWindow = subprocess.STARTF_USESHOWWINDOW, 0
        k = {"startupinfo": s, "creationflags": subprocess.CREATE_NEW_CONSOLE}
    p = subprocess.Popen([*commande, "serve", "--no-browser"], cwd=app, env=env, stdin=subprocess.DEVNULL, stdout=open(JOURNAL, "ab"), stderr=subprocess.STDOUT, **k)
    attendre(lambda: c.get("/api/status").json()["status"] == "ready", "Seydam prêt")
    return p


def etat() -> dict:
    return c.get("/api/maj").json()


def chercher() -> httpx.Response:
    return c.post("/api/maj/chercher", json={})


def installer(version: str) -> None:
    r = chercher()
    assert r.status_code == 200 and r.json()["disponible"]["version"] == version and not r.json()["empeche"], r.text
    r = c.post("/api/maj/installer", json={"version": version})
    assert r.status_code == 200, r.text


def en_place(version: str, ok: bool = True, retour: bool = False) -> str:
    t = time.time()

    def pret():
        d = etat()
        if d["travail"]["erreur"]:
            raise AssertionError(d["travail"]["erreur"])
        r = d["resultat"] or {}
        return d["version"] == version and r.get("ok") is ok and bool(r.get("retour")) is retour
    attendre(pret, f"version {version} en place", 300)
    attendre(lambda: c.get("/api/status").json()["status"] == "ready", "moteur relancé")
    return f"{time.time() - t:.0f} s"


def ctrl_c(p: subprocess.Popen) -> None:
    if not NT:
        return p.send_signal(signal.SIGTERM)
    code = ("import ctypes,sys,time; k=ctypes.windll.kernel32; k.FreeConsole(); ok=k.AttachConsole(int(sys.argv[1])); k.SetConsoleCtrlHandler(None,1);"
            "ok=ok and k.GenerateConsoleCtrlEvent(0,0); time.sleep(1); sys.exit(0 if ok else 3)")
    subprocess.run([PY, "-c", code, str(p.pid)], check=True, creationflags=subprocess.CREATE_NO_WINDOW)


def tout_ferme() -> bool:
    return not ouvert(PORT) and not ouvert(MOTEUR)


P = lancer()
try:
    verifier(etat()["version"] == VERSION and composants() == ("1.6.1", "0.23.0", "0.23.0"), "version installée", VERSION)
    r = chercher()
    verifier(r.status_code == 200 and r.json()["disponible"] is None, "aucune version publiée : rien n'est proposé")

    publier("1.1.0")
    with zipfile.ZipFile(pub / "seydam-ai-1.1.0.zip") as z:
        verifier(b"\r" not in z.read("install.sh"), "install.sh publié avec les fins de ligne de Mac et Linux")
    installer("1.1.0")
    dire("1.1.0 installée", en_place("1.1.0"))
    verifier(json.loads((home / "memory.json").read_text("utf-8")) == {"temoin": 1} and "maj.js" in c.get("/").text, "données gardées, page servie")
    verifier(etat()["precedente"] == {"version": VERSION, "possible": True}, "version précédente gardée")

    # une version qui abîme une donnée, change des composants, puis plante
    def casser():
        changer("seydam/server.py", r"^def _ecouter\(\*\*reglages\) -> None:\r?\n",
                "def _ecouter(**reglages) -> None:\n    (P.home / 'memory.json').write_text('ABIME'); raise RuntimeError('version cassée exprès')\n")
    publier("1.2.0", casser, lambda: exiger(segno="1.6.6", zstandard="0.25.0"))
    installer("1.2.0")
    dire("1.2.0 cassée : 1.1.0 revenue seule", en_place("1.1.0", ok=False))
    verifier(json.loads((home / "memory.json").read_text("utf-8")) == {"temoin": 1}, "donnée abîmée rendue")
    verifier(composants() == ("1.6.1", "0.23.0", "0.23.0"), "composants d'avant remis", composants())

    z = pub / "seydam-ai-1.2.0.zip"
    b = bytearray(z.read_bytes())
    b[5000] ^= 1
    z.write_bytes(b)
    installer("1.2.0")
    e = attendre(lambda: etat()["travail"]["erreur"], "refus de l'archive modifiée", 60)
    verifier("n'est pas celui de l'éditeur" in e and etat()["version"] == "1.1.0" and not (home / "maj/archive.zip").exists(), "archive modifiée refusée", e)

    def reparer():
        git(src, "checkout", "HEAD~1", "--", "seydam/server.py")
    publier("1.3.0", reparer, lambda: changer("requirements.txt", r"^segno.*$", "segno==1.6.6\ntabulate==0.9.0"))
    installer("1.3.0")
    dire("1.3.0 installée", en_place("1.3.0"))
    verifier(composants() == ("1.6.6", "0.25.0", "0.25.0"), "composants Python changés pour de vrai", composants())

    r = c.post("/api/maj/revenir", json={"version": "1.1.0"})
    verifier(r.status_code == 200, "retour demandé", r.text if r.status_code != 200 else "")
    dire("retour à 1.1.0", en_place("1.1.0", retour=True))
    verifier(composants() == ("1.6.1", "0.23.0", "0.23.0"), "composants de 1.1.0 remis", composants())

    # ── Signature : une clé jetable, créée ici ──
    cle, autre = T / "clé", T / "autre clé"
    publique = editeur.creer_cle(cle, PHRASE)
    editeur.creer_cle(autre, PHRASE)
    publier("1.4.0", lambda: changer("seydam/maj.py", r'^CLE_EDITEUR = ""', f'CLE_EDITEUR = "{publique}"'), cle=cle)
    installer("1.4.0")
    dire("1.4.0 installée, elle exige une signature", en_place("1.4.0"))

    def refusee(quoi: str) -> None:
        r = chercher()
        verifier(r.status_code == 502 and "signature" in r.text and etat()["disponible"] is None, f"{quoi} : refusée", r.json().get("detail"))
    brut = publier("1.5.0")
    refusee("version non signée")
    (pub / "manifeste.sig").write_bytes(editeur.signer(brut, autre, PHRASE))
    refusee("version signée par une autre clé")
    (pub / "manifeste.sig").write_bytes(editeur.signer(brut, cle, PHRASE))
    (pub / "manifeste.json").write_bytes(brut.replace(b"essai", b"piege"))
    refusee("manifeste modifié après signature")
    (pub / "manifeste.json").write_bytes(brut)
    installer("1.5.0")
    verifier(etat()["disponible"]["signee"] is True, "version bien signée proposée")
    dire("1.5.0 signée installée", en_place("1.5.0"))

    # ── Arrêts ──
    t = time.time()
    ctrl_c(P)
    code = P.wait(60)
    attendre(tout_ferme, "tout est fermé", 10)
    verifier(True, "arrêt propre (Ctrl+C ou demande du système)", f"code {code}, {time.time() - t:.1f} s")
    P = lancer(direct=True)
    verifier(etat()["version"] == "1.5.0", "redémarrage : 1.5.0 toujours là")
    P.kill()        # relais disparu brutalement : le serveur et le moteur s'arrêtent seuls
    P.wait()
    attendre(tout_ferme, "serveur et moteur arrêtés après la perte du relais", 45)
    dire("relais tué : serveur et moteur arrêtés seuls")
except BaseException:
    print("── journal ──\n" + JOURNAL.read_text("utf-8", "replace")[-5000:], flush=True)
    raise
finally:
    if P.poll() is None:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(P.pid)], capture_output=True) if NT else P.kill()
    web.shutdown()
print("Mises à jour : tout est vérifié.")
