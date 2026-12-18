"""Écriture et lecture sûres des fichiers de données (comptes, réglages, conversations…).

Une coupure de courant juste après un enregistrement peut laisser un fichier rempli de zéros : le remplacement du fichier est
enregistré par le disque avant son contenu. On force donc l'écriture du contenu AVANT le remplacement, et l'on garde la version
précédente à côté (« nom.precedent ») pour les fichiers importants. À la lecture, un fichier abîmé est mis de côté (jamais
effacé) et la version précédente reprend sa place."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path

_LOCK = threading.RLock()


class FichierAbime(RuntimeError, ValueError):
    """Fichier illisible et sans version précédente utilisable."""


def precedent(p: Path) -> Path:
    return p.with_name(p.name + ".precedent")


def _remplacer(src: Path, dst: Path) -> None:
    for i in range(20):
        try:
            os.replace(src, dst)
            break
        except PermissionError:  # Windows : fichier ouvert en lecture à cet instant, on réessaie
            if i == 19:
                raise
            time.sleep(0.01 * (i + 1))
    if os.name != "nt":  # le nom aussi doit être sur le disque (sans objet sous Windows)
        try:
            fd = os.open(dst.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass


def _poser(p: Path, data: bytes, prive: bool) -> None:
    tmp = p.with_name(f"{p.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with open(tmp, "wb") as f:
            if prive:
                try:
                    os.chmod(tmp, 0o600)  # sous Windows, le fichier hérite des droits du profil (déjà privé)
                except OSError:
                    pass
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _remplacer(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _valide(data: bytes) -> bool:
    try:
        json.loads(data.decode("utf-8"))
        return True
    except ValueError:
        return False


def ecrire(p: Path, texte: str, sauvegarde: bool = True, prive: bool = False) -> None:
    """Écriture atomique et durable. `sauvegarde` garde la version précédente (à éviter pour les secrets : un secret retiré
    ne doit pas rester sur le disque)."""
    with _LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        if sauvegarde:
            try:
                ancien = p.read_bytes()
            except OSError:
                ancien = b""
            if ancien and _valide(ancien):  # jamais une version abîmée par-dessus une bonne
                _poser(precedent(p), ancien, prive)
        _poser(p, texte.encode("utf-8"), prive)


def _octets(p: Path) -> bytes:
    for i in range(10):
        try:
            return p.read_bytes()
        except PermissionError:  # Windows : remplacement en cours
            if i == 9:
                raise
            time.sleep(0.01 * (i + 1))
    raise AssertionError


def lire_json(p: Path, apres_reprise=None):
    """Contenu JSON de `p`. Fichier absent : FileNotFoundError. Fichier abîmé : reprise de la version précédente, sinon
    FichierAbime (une ValueError, comme une erreur JSON ordinaire). `apres_reprise(contenu)` ajuste la version reprise avant
    qu'elle soit enregistrée (ex. : fermer les sessions)."""
    data = _octets(p)
    try:
        return json.loads(data.decode("utf-8"))
    except ValueError:
        pass
    with _LOCK:
        data = _octets(p)  # réparé entre-temps par un autre fil ?
        if _valide(data):
            return json.loads(data.decode("utf-8"))
        cote = p.with_name(f"{p.name}.abime-{hashlib.sha256(data).hexdigest()[:8]}")  # une seule copie par contenu
        try:
            if not cote.exists():
                shutil.copy2(p, cote)
        except OSError:
            pass
        try:
            bon = precedent(p).read_bytes()
        except OSError:
            bon = b""
        if bon and _valide(bon):
            contenu = json.loads(bon.decode("utf-8"))
            if apres_reprise:
                apres_reprise(contenu)
                bon = json.dumps(contenu, ensure_ascii=False, indent=1).encode("utf-8")
            _poser(p, bon, prive=True)
            print(f"  ⚠ {p.name} était abîmé : version précédente reprise (copie abîmée : {cote.name}).")
            return contenu
        raise FichierAbime(f"Le fichier {p.name} est abîmé et aucune version précédente n'est utilisable. "
                           f"Restaure une sauvegarde de {p}, ou retire ce fichier pour repartir de zéro.")
