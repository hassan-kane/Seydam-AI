"""onnxruntime (voix neuronales, détection de parole) dans un processus à part.

Son chargement examine tout le matériel pendant une dizaine de secondes sur certains PC Windows, sans jamais rendre la main :
dans le processus de Seydam, aucune page ne répondait pendant ce temps, à chaque démarrage. Ici, seul le petit processus attend.
Échanges par les tubes standard, entre Seydam et son propre enfant ; il s'arrête avec lui.
"""
from __future__ import annotations

import pickle
import subprocess
import sys
import threading
from concurrent.futures import Future
from pathlib import Path

ATTENTE_S = 90
_verrou = threading.Lock()
_lien: "_Lien | None" = None


def _lire(f):
    tete = f.read(4)
    if len(tete) < 4:
        return None
    n = int.from_bytes(tete, "little")
    corps = f.read(n)
    return pickle.loads(corps) if len(corps) == n else None


def _ecrire(f, obj) -> None:
    b = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
    f.write(len(b).to_bytes(4, "little") + b)
    f.flush()


class _Lien:
    def __init__(self, deps: str):
        from ..util import spawn
        self.p = spawn([sys.executable, str(Path(__file__).resolve()), deps], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.envoi, self.attentes, self.n = threading.Lock(), {}, 0
        self.rompu = False       # tube fermé : le système met un instant de plus à déclarer le processus fini
        threading.Thread(target=self._reponses, daemon=True).start()

    def vivant(self) -> bool:
        return not self.rompu and self.p.poll() is None

    def _reponses(self) -> None:
        try:
            while (r := _lire(self.p.stdout)) is not None:
                f = self.attentes.pop(r[0], None)
                if f:
                    f.set_exception(RuntimeError(r[2])) if r[2] else f.set_result(r[1])
        except (OSError, ValueError, EOFError, pickle.UnpicklingError):
            pass
        self.rompu = True
        for k in list(self.attentes):
            f = self.attentes.pop(k, None)
            if f:
                f.set_exception(RuntimeError("Le moteur de voix s'est arrêté."))

    def demander(self, *quoi):
        f: Future = Future()
        with self.envoi:
            self.n += 1
            k = self.n
            self.attentes[k] = f
            try:
                _ecrire(self.p.stdin, (k, *quoi))
            except (OSError, ValueError) as e:
                self.rompu = True
                self.attentes.pop(k, None)
                raise RuntimeError("Le moteur de voix s'est arrêté.") from e
        if not self.vivant() and not f.done():  # mort entre-temps : le fil de lecture a peut-être déjà fini
            self.attentes.pop(k, None)
            raise RuntimeError("Le moteur de voix s'est arrêté.")
        return f.result(ATTENTE_S)


def _demander(*quoi):
    global _lien
    for essai in (0, 1):
        with _verrou:
            if _lien is None or not _lien.vivant():
                from . import tts
                _lien = _Lien(str(tts.deps_dir()))
            lien = _lien
        try:
            return lien.demander(*quoi)
        except RuntimeError:
            if essai or lien.vivant():  # vraie erreur du modèle ; processus tombé : relancé une fois
                raise


class Session:
    """Même usage qu'onnxruntime.InferenceSession, pour ce dont Seydam se sert."""

    def __init__(self, chemin, fils: int = 1):
        self.chemin, self.fils = str(chemin), fils
        self.entrees = _demander("ouvrir", self.chemin, self.fils)

    def run(self, _sorties, feed: dict):
        return _demander("calculer", self.chemin, self.fils, feed)


def oublier() -> None:
    """Libère les modèles chargés, rouverts à la demande."""
    lien = _lien
    if lien and lien.vivant():
        try:
            lien.demander("oublier", "", 0)
        except RuntimeError:
            pass


def arreter() -> None:
    global _lien
    with _verrou:
        lien, _lien = _lien, None
    if lien and lien.p.poll() is None:
        try:
            lien.p.stdin.close()
            lien.p.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            lien.p.kill()


def _servir(deps: str) -> None:  # processus enfant
    entree, sortie = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr      # rien d'autre que les réponses dans le tube
    sys.path.insert(0, deps)
    import onnxruntime as ort
    sessions, ouverture, ecriture = {}, threading.Lock(), threading.Lock()

    def session(chemin, fils):
        with ouverture:
            if chemin not in sessions:
                o = ort.SessionOptions()
                o.intra_op_num_threads, o.inter_op_num_threads = fils, 1
                sessions[chemin] = ort.InferenceSession(chemin, sess_options=o, providers=["CPUExecutionProvider"])
            return sessions[chemin]

    def faire(k, op, chemin, fils, feed=None):
        try:
            if op == "oublier":
                with ouverture:
                    sessions.clear()
                with ecriture:
                    _ecrire(sortie, (k, None, None))
                return
            s = session(chemin, fils)
            r, err = ({i.name for i in s.get_inputs()} if op == "ouvrir" else s.run(None, feed)), None
        except Exception as e:  # noqa: BLE001 - rapportée à Seydam
            r, err = None, str(e)[:500] or type(e).__name__
        with ecriture:
            _ecrire(sortie, (k, r, err))

    while (m := _lire(entree)) is not None:
        threading.Thread(target=faire, args=m, daemon=True).start()


if __name__ == "__main__":
    sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != Path(__file__).resolve().parent]  # kits/ cacherait des modules standard
    _servir(sys.argv[1])
