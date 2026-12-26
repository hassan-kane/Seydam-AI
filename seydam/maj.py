"""Mises à jour de Seydam : chercher une version publiée, la vérifier, la préparer, puis laisser relais.py l'installer.

Rien ne s'installe sans un clic. Une version, c'est trois fichiers publiés ensemble : manifeste.json (numéro, empreinte de l'archive),
manifeste.sig (signature de l'éditeur) et l'archive. Dès que CLE_EDITEUR est remplie, une version sans signature valide est refusée."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from importlib import metadata
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request

from . import __version__, auth, auth_web, errors, fichiers, relais, taches
from .config import P
from .util import warn

router = APIRouter()
DEPOT = "https://github.com/hassan-kane/Seydam-AI/releases/latest/download/"
CLE_EDITEUR = "FEDMKiu9qq2cEnjrOjuzWt3+x3yigfneZc0Cj8lh6kw="  # clé publique Ed25519 (base64) ; la clé privée reste hors ligne, chez l'éditeur (outils/publier.py)
FORMAT = 1              # format des données : à augmenter quand une ancienne version ne saurait plus les lire
MAX_ARCHIVE, MAX_DEPLIE, MAX_FICHIERS = 200 << 20, 800 << 20, 20000
GARDE_DONNEES_S = 3 * 86400
ETAT: dict = {"phase": "", "fait": 0, "total": 0, "erreur": None}
_VERROU = threading.Lock()
_SERVEUR: dict = {}


class MajError(Exception):
    pass


def _base() -> str:
    """Adresse des versions ; une entreprise peut servir les siennes (SEYDAM_MAJ_URL), en HTTPS ou depuis la machine même."""
    u = os.environ.get("SEYDAM_MAJ_URL") or DEPOT
    s = urlsplit(u)
    if s.scheme != "https" and not (s.scheme == "http" and s.hostname in ("127.0.0.1", "localhost")):
        raise MajError("L'adresse des mises à jour doit commencer par https://.")
    return u.rstrip("/") + "/"


def _dossier() -> Path:
    return P.home / "maj"


def _memo() -> dict:
    return relais._lire(_dossier() / "etat.json")


def _noter(**v) -> dict:
    with _VERROU:
        d = {**_memo(), **v}
        fichiers.ecrire(_dossier() / "etat.json", json.dumps(d, ensure_ascii=False), sauvegarde=False)
    return d


def numero(v: str) -> tuple[int, int, int]:
    m = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})", v if isinstance(v, str) else "")
    if not m:
        raise MajError("Cette version de Seydam est mal décrite : elle n'est pas installée.")
    return tuple(int(x) for x in m.groups())


def empeche() -> str | None:
    """Pourquoi cette copie ne se met pas à jour par le bouton (None : elle le peut)."""
    if (relais.RACINE / ".git").exists():
        return "git"
    if not _SERVEUR.get("relais"):
        return "relais"
    try:
        (relais.RACINE / ".maj").mkdir(exist_ok=True)
        t = relais.RACINE / ".maj" / "essai"
        t.write_text("", encoding="utf-8")
        t.unlink()
    except OSError:
        return "droits"
    return None


# ── Chercher ─────────────────────────────────────────────────────────────────
def signature_ok(brut: bytes, signature: bytes | None) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(CLE_EDITEUR)).verify(base64.b64decode(signature or b"", validate=True), brut)
        return True
    except (InvalidSignature, ValueError):
        return False


def verifier(brut: bytes, signature: bytes | None) -> dict:
    """Manifeste valide, et signé par l'éditeur dès que sa clé est connue."""
    if CLE_EDITEUR and not signature_ok(brut, signature):
        raise MajError("La signature de cette version n'est pas celle de l'éditeur : elle n'est pas installée.")
    try:
        m = json.loads(brut)
        numero(m["version"])
        ok = re.fullmatch(r"[\w.-]+\.zip", m["archive"]) and re.fullmatch(r"[0-9a-f]{64}", m["sha256"]) and 0 < int(m["octets"]) <= MAX_ARCHIVE \
            and isinstance(m["format"], int) and isinstance(m.get("notes", ""), str) and re.fullmatch(r"3\.\d+", m["python"])
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise MajError("Cette version de Seydam est mal décrite : elle n'est pas installée.")
    return m


def _client() -> httpx.Client:
    return httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "Seydam"})


def chercher() -> dict:
    """Demande la dernière version publiée. Rien n'est envoyé d'autre que la demande."""
    base = _base()
    try:
        with _client() as c:
            r = c.get(urljoin(base, "manifeste.json"))
            if r.status_code == 404:        # aucune version publiée
                return _noter(vu=time.time(), disponible=None)
            r.raise_for_status()
            s = c.get(urljoin(base, "manifeste.sig"))
    except httpx.HTTPError as e:
        raise MajError("Impossible de joindre les mises à jour : vérifie ta connexion Internet, puis réessaie.") from e
    m = verifier(r.content, s.content if s.status_code == 200 else None)
    neuve = numero(m["version"]) > numero(__version__)
    return _noter(vu=time.time(), disponible={**m, "notes": m.get("notes", "")[:6000], "signee": bool(CLE_EDITEUR)} if neuve else None)


# ── Préparer ─────────────────────────────────────────────────────────────────
def deplier(archive: Path, vers: Path) -> None:
    """Archive dépliée sans jamais sortir du dossier, et seulement avec les fichiers de Seydam."""
    relais._effacer(vers)
    vers.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z:
        L = [i for i in z.infolist() if not i.is_dir()]
        if len(L) > MAX_FICHIERS or sum(i.file_size for i in L) > MAX_DEPLIE:
            raise MajError("Cette version de Seydam est mal décrite : elle n'est pas installée.")
        for i in L:
            parts = i.filename.split("/")
            if parts[0] not in relais.GERES or any(p in ("", ".", "..") or re.search(r'[\\:*?"<>|\x00-\x1f]', p) for p in parts) or stat.S_ISLNK(i.external_attr >> 16):
                raise MajError("Cette version de Seydam est mal décrite : elle n'est pas installée.")
            but = vers.joinpath(*parts)
            but.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as s, open(but, "wb") as d:
                shutil.copyfileobj(s, d)
            if but.suffix == ".sh":
                but.chmod(0o755)


def _pip(*args: str) -> str:
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "pip", *args, "--disable-pip-version-check"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    if r.returncode:
        warn("Mise à jour, composants : " + (r.stderr or "").strip()[-300:])
        raise MajError("Les composants de la nouvelle version n'ont pas pu être téléchargés : réessaie plus tard.")
    return r.stdout


def paquets(neuf: Path) -> tuple[list[str], list[str]]:
    """Composants Python à changer, téléchargés d'avance avec ceux d'aujourd'hui : l'installation et le retour marchent sans Internet."""
    if (neuf / "requirements.txt").read_bytes() == (relais.RACINE / "requirements.txt").read_bytes():
        return [], []
    r = json.loads(_pip("install", "--dry-run", "--quiet", "--only-binary=:all:", "--report", "-", "-r", str(neuf / "requirements.txt")))
    apres = {x["metadata"]["name"]: x["metadata"]["version"] for x in r["install"]}
    avant = {}
    for n in apres:
        try:
            avant[n] = metadata.version(n)
        except metadata.PackageNotFoundError:
            continue
    roues = _dossier() / "roues"
    relais._effacer(roues)
    roues.mkdir(parents=True)
    listes = [[f"{n}=={v}" for n, v in d.items()] for d in (apres, avant)]
    for noms in listes:
        if noms:
            _pip("download", "--quiet", "--no-deps", "--only-binary=:all:", "-d", str(roues), *noms)
    return listes[0], listes[1]


def essayer(neuf: Path) -> None:
    """La nouvelle version se charge-t-elle, à part, avec un dossier de données vide ?"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        env = {**os.environ, "PYTHONPATH": str(neuf), "SEYDAM_HOME": t, "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, "-c", "import seydam.server"], cwd=t, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if r.returncode:
        warn("Mise à jour, essai : " + r.stderr.strip()[-300:])
        raise MajError("La nouvelle version ne démarre pas sur cet ordinateur : rien n'a été changé.")


def preparer(m: dict) -> dict:
    """Télécharge, vérifie, déplie et essaie. Seydam continue de marcher pendant ce temps."""
    if sys.version_info < (3, int(m["python"].split(".")[1])):
        raise MajError(f"Cette version demande Python {m['python']} ou plus récent.")
    libre = shutil.disk_usage(relais.RACINE).free
    if libre < m["octets"] * 6 + (500 << 20):
        raise MajError("Il manque de la place sur le disque pour installer la mise à jour.")
    ETAT.update(phase="telecharge", fait=0, total=m["octets"])
    archive, h = _dossier() / "archive.zip", hashlib.sha256()
    archive.parent.mkdir(parents=True, exist_ok=True)
    try:
        with _client() as c, c.stream("GET", urljoin(_base(), m["archive"])) as r, open(archive, "wb") as f:
            r.raise_for_status()
            for b in r.iter_bytes(1 << 18):
                ETAT["fait"] += len(b)
                if ETAT["fait"] > m["octets"]:
                    break
                h.update(b)
                f.write(b)
    except httpx.HTTPError as e:
        raise MajError("Impossible de joindre les mises à jour : vérifie ta connexion Internet, puis réessaie.") from e
    if ETAT["fait"] != m["octets"] or h.hexdigest() != m["sha256"]:
        archive.unlink(missing_ok=True)
        raise MajError("Le fichier reçu n'est pas celui de l'éditeur : il a été effacé, rien n'a été changé.")
    ETAT.update(phase="verifie")
    neuf = relais.RACINE / ".maj" / "neuf"
    try:
        deplier(archive, neuf)
    except (zipfile.BadZipFile, OSError) as e:
        raise MajError("Cette version de Seydam est mal décrite : elle n'est pas installée.") from e
    archive.unlink(missing_ok=True)
    apres, avant = paquets(neuf)
    if not apres:       # sinon l'essai demanderait les nouveaux composants : le relais vérifie de toute façon la première réponse
        essayer(neuf)
    return {"version": m["version"], "avant": __version__, "format": m["format"], "paquets": apres, "paquetsAvant": avant}


# ── Installer ────────────────────────────────────────────────────────────────
def brancher(serveur) -> None:
    """Appelé quand le serveur va écouter : il pourra s'arrêter seul, et dire au relais qu'il répond."""
    jeton = os.environ.pop("SEYDAM_MAJ_JETON", "")
    _SERVEUR.update(srv=serveur, relais="SEYDAM_RELAIS" in os.environ)

    def arreter():
        serveur.should_exit = True
    relais.surveiller_parent(arreter)
    menage(time.time())

    def temoigner():
        from . import ecoute
        while not serveur.started:
            if serveur.should_exit:
                return
            time.sleep(0.2)
        if (ecoute.occupant(serveur.config.port) or "").startswith("seydam"):       # une vraie page est servie, pas seulement un port ouvert
            relais._ecrire(_dossier() / "temoin.json", {"jeton": jeton, "version": __version__})
    if jeton:
        threading.Thread(target=temoigner, daemon=True).start()


def redemarrer(ordre: dict) -> None:
    relais._ecrire(_dossier() / "ordre.json", ordre)
    _SERVEUR["code"] = relais.CODE
    _SERVEUR["srv"].should_exit = True


def code_sortie() -> int:
    return _SERVEUR.get("code", 0)


def menage(now: float) -> None:
    """La copie des données d'avant contient aussi les secrets : elle ne reste pas plus longtemps que nécessaire."""
    r = relais._lire(_dossier() / "resultat.json")
    if r and now - r.get("date", 0) > GARDE_DONNEES_S:
        relais._effacer(_dossier() / "donnees")


def precedente() -> dict | None:
    """Version d'avant encore gardée, si elle sait lire les données d'aujourd'hui."""
    r, m = relais._lire(_dossier() / "resultat.json"), relais._lire(relais.RACINE / ".maj" / "ancien" / "manifeste.json")
    if not r.get("ok") or r.get("version") != __version__ or not (relais.RACINE / ".maj" / "ancien" / "seydam").is_dir():
        return None
    return {"version": r["avant"], "possible": m.get("format", 1) == FORMAT}


def etat() -> dict:
    d, r = _memo(), relais._lire(_dossier() / "resultat.json")
    dispo = d.get("disponible")
    if dispo and numero(dispo["version"]) <= numero(__version__):
        dispo = None
    return {"version": __version__, "vu": d.get("vu"), "disponible": dispo and {k: dispo.get(k) for k in ("version", "notes", "octets", "signee", "date")},
            "empeche": empeche(), "travail": {**ETAT, "code": errors.classify(ETAT["erreur"] or "")[0]}, "resultat": r and {k: r.get(k) for k in ("ok", "version", "avant", "date", "retour")} or None,
            "precedente": precedente()}


# ── Routes (permission reglages.admin, voir auth_web.py) ─────────────────────
def _refus(e: Exception, code: int = 400):
    raise HTTPException(code, str(e)) from e


def _pret_a_arreter(force: bool) -> None:
    if empeche():
        raise HTTPException(409, "Cette copie de Seydam ne peut pas se mettre à jour par ce bouton.")
    if ETAT["phase"]:
        raise HTTPException(409, "Une mise à jour est déjà en cours.")
    if not force and taches.TACHES.actives():
        raise HTTPException(409, "Des réponses sont en cours : attends qu'elles finissent, puis relance la mise à jour.")


@router.get("/api/maj")
def maj_etat():
    return etat()


@router.post("/api/maj/chercher")
async def maj_chercher():
    try:
        await asyncio.to_thread(chercher)
    except MajError as e:
        _refus(e, 502)
    return etat()


@router.post("/api/maj/installer")
async def maj_installer(req: Request):
    b = await req.json()
    m = _memo().get("disponible")
    if not m or m["version"] != b.get("version") or numero(m["version"]) <= numero(__version__):
        raise HTTPException(409, "Cette version n'est plus proposée : relance la vérification.")
    _pret_a_arreter(bool(b.get("force")))
    uid, ip = auth_web.owner_id(), auth_web.CLIENT.get()
    ETAT.update(phase="telecharge", fait=0, total=m["octets"], erreur=None)

    def travail():
        try:
            ordre = preparer(m)
            auth.audit("mise_a_jour", uid, ip, version=m["version"], avant=__version__)
            fin = time.time() + 120
            ETAT["phase"] = "attend"
            while taches.TACHES.actives() and time.time() < fin:       # les réponses commencées pendant la préparation finissent
                time.sleep(0.5)
            ETAT["phase"] = "installe"
            time.sleep(1.5)     # l'écran a le temps de l'apprendre
            redemarrer(ordre)
        except MajError as e:
            ETAT.update(phase="", erreur=str(e))
        except Exception as e:  # noqa: BLE001 - une préparation ratée ne change rien
            warn(f"Mise à jour : {type(e).__name__}: {e}")
            ETAT.update(phase="", erreur="La préparation de la mise à jour a échoué : rien n'a été changé.")
    threading.Thread(target=travail, daemon=True).start()
    return etat()


@router.post("/api/maj/revenir")
async def maj_revenir(req: Request):
    b, p = await req.json(), precedente()
    if not p or p["version"] != b.get("version"):
        raise HTTPException(409, "La version précédente n'est plus gardée.")
    if not p["possible"]:
        raise HTTPException(409, "La version précédente ne sait pas lire les données d'aujourd'hui : le retour n'est plus possible.")
    _pret_a_arreter(bool(b.get("force")))
    r = relais._lire(_dossier() / "resultat.json")
    auth.audit("mise_a_jour_retour", auth_web.owner_id(), auth_web.CLIENT.get(), version=p["version"], avant=__version__)
    ETAT.update(phase="installe", erreur=None)
    threading.Timer(1.5, redemarrer, ({"version": p["version"], "avant": __version__, "retour": True, "paquets": r.get("paquets") or [],
                                       "paquetsAvant": r.get("paquetsAvant") or []},)).start()
    return etat()
