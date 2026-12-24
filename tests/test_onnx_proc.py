"""Moteur de voix dans son propre processus : son chargement ne fige plus Seydam."""
import threading
import time

import pytest

FAUX = '''
import time
time.sleep(0)
fin = time.perf_counter() + 1.5
while time.perf_counter() < fin:      # comme le vrai : occupe le processeur sans rendre la main
    pass
class SessionOptions: pass
class _E:
    def __init__(self, n): self.name = n
class InferenceSession:
    def __init__(self, chemin, sess_options=None, providers=None):
        if "absent" in chemin: raise FileNotFoundError("modèle absent")
        print("bavardage qui ne doit pas casser les échanges")
    def get_inputs(self): return [_E("a"), _E("b")]
    def run(self, _s, feed):
        if feed.get("mort"): import os; os._exit(3)
        time.sleep(feed.get("attente", 0))
        return [feed["a"] * 2]
'''


@pytest.fixture()
def moteur(tmp_path, monkeypatch):
    from seydam.kits import onnx_proc, tts
    (tmp_path / "onnxruntime.py").write_text(FAUX, encoding="utf-8")
    monkeypatch.setattr(tts, "deps_dir", lambda: tmp_path)
    onnx_proc.arreter()
    yield onnx_proc
    onnx_proc.arreter()


def test_le_programme_reste_libre_pendant_le_chargement(moteur):
    pire, fini = [0.0], threading.Event()

    def temoin():
        d = time.perf_counter()
        while not fini.is_set():
            time.sleep(0.01)
            n = time.perf_counter()
            pire[0], d = max(pire[0], n - d), n
    f = threading.Thread(target=temoin); f.start()
    t = time.perf_counter()
    s = moteur.Session("voix.onnx")
    duree = time.perf_counter() - t
    fini.set(); f.join()
    assert s.entrees == {"a", "b"} and duree > 1.4 and pire[0] < 1.0
    import numpy as np
    assert s.run(None, {"a": np.array([1.5, 2])})[0].tolist() == [3.0, 4.0]


def test_demandes_en_parallele_et_erreurs(moteur):
    s = moteur.Session("voix.onnx")
    lent = []
    f = threading.Thread(target=lambda: lent.append(s.run(None, {"a": 5, "attente": 1.0})[0])); f.start()
    t = time.perf_counter()
    assert s.run(None, {"a": 1})[0] == 2 and time.perf_counter() - t < 0.9  # n'attend pas la phrase en cours
    f.join(5)
    assert lent == [10]
    with pytest.raises(RuntimeError, match="absent"):
        moteur.Session("absent.onnx")
    moteur.oublier()
    assert s.run(None, {"a": 2})[0] == 4  # rouvert tout seul


def test_moteur_tombe_puis_repart(moteur):
    s = moteur.Session("voix.onnx")
    with pytest.raises(RuntimeError):
        s.run(None, {"mort": True})
    assert s.run(None, {"a": 3})[0] == 6
    p = moteur._lien.p
    moteur.arreter()
    assert p.poll() is not None and moteur._lien is None
