"""Dictée en bambara, que whisper ne connaît pas.

- Modèle : soloni-114m-tdt-ctc-v3 de RobotsMali (CC-BY-4.0, à citer), 456 Mo, sur le processeur avec l'onnxruntime des voix.
- Le fichier d'origine (.nemo) est utilisé tel quel : `bambara.onnx.gz`, livré avec Seydam, ne contient que la structure du modèle
  et la position de chaque poids dans ce fichier. Rien à convertir, aucune bibliothèque à installer. Valable pour cette
  version exacte du fichier, d'où la révision fixée et l'empreinte vérifiée.
- Qualité mesurée ici : environ un mot sur trois à corriger (33 % sur nyana-eval, 45 phrases ; 42 % sur 120 phrases de
  Bam_ASR_Eval_500). C'est un premier jet à relire, et l'interface le dit. Pas de ponctuation. 100 fois plus rapide que la parole.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import os
import threading
import time
import wave
from functools import lru_cache
from pathlib import Path

from ..config import P
from ..util import download
from . import tts

LANGUE, NOM, MO = "bm", "Bamanankan", 456
FICHIER = "soloni-114m-tdt-ctc-v3.nemo"
URL = f"https://huggingface.co/RobotsMali/soloni-114m-tdt-ctc-v3/resolve/1fe9795ff73ce96e8eea13b85ab1d76f511e86e0/{FICHIER}"
EMPREINTE = "5b2b9392ec740bf26b2fe930a4a256a9b369268706204a2ce6ef7a308f639b70"
STRUCTURE = Path(__file__).with_name("bambara.onnx.gz")
# positions dans le fichier d'origine : (début, octets)
_FILTRES, _FENETRE, _VOCABULAIRE = (419520, 82240), (417792, 1600), (3072, 5253)
VIDE = 512          # « rien » de la CTC
MARGE = 4800        # 0,3 s de silence avant et après : les premiers et derniers sons sont mieux reconnus
_verrou = threading.Lock()
_ouvert = False


def dossier() -> Path:
    return P.models / "bambara"


def pret() -> bool:
    return (dossier() / FICHIER).exists() and tts.deps_ok()


def installer(on_progress=None) -> None:
    if not tts.deps_ok():
        tts.install([], on_progress)
    f = dossier() / FICHIER
    download(URL, f, "Dictée en bambara", on_progress)
    with open(f, "rb") as x:
        ok = hashlib.file_digest(x, "sha256").hexdigest() == EMPREINTE
    if not ok:
        f.unlink()
        raise RuntimeError("Le fichier reçu n'est pas celui attendu : réessaie.")


def retirer() -> None:
    from . import onnx_proc
    onnx_proc.oublier()
    for n in (FICHIER, "bambara.onnx"):
        (dossier() / n).unlink(missing_ok=True)
    _donnees.cache_clear()


def _structure() -> Path:
    """La structure, posée à côté des poids (onnxruntime ne lit que dans le même dossier) ; refaite après une mise à jour."""
    f, b = dossier() / "bambara.onnx", gzip.decompress(STRUCTURE.read_bytes())
    if not f.exists() or f.read_bytes() != b:
        f.write_bytes(b)
    return f


@lru_cache(1)
def _donnees():
    import numpy as np
    with open(dossier() / FICHIER, "rb") as x:
        def lire(o_n):
            x.seek(o_n[0])
            return x.read(o_n[1])
        filtres = np.frombuffer(lire(_FILTRES), "<f4").reshape(80, 257)
        fenetre = np.pad(np.frombuffer(lire(_FENETRE), "<f4"), (56, 56))
        voc = [ligne.split("\t")[0] for ligne in lire(_VOCABULAIRE).decode("utf-8").split("\n") if ligne]
    return filtres, fenetre, voc


def _spectre(x, filtres, fenetre):
    """Son 16 kHz → spectre attendu par le modèle (1, trames de 10 ms, 80 bandes)."""
    import numpy as np
    x = np.concatenate([x[:1], x[1:] - 0.97 * x[:-1]])
    n = len(x) // 160
    t = np.lib.stride_tricks.sliding_window_view(np.pad(x, (256, 256)), 512)[::160][:n] * fenetre
    m = np.log((np.abs(np.fft.rfft(t, 512)) ** 2) @ filtres.T + 2 ** -24)
    return ((m - m.mean(0)) / (m.std(0, ddof=1) + 1e-5)).astype(np.float32)[None]


def _texte(indices, voc: list[str]) -> str:
    out, avant = [], VIDE
    for i in indices:
        if i != avant and i != VIDE and voc[i] not in ("<unk>", "<pad>"):
            out.append(voc[i])
        avant = i
    return " ".join("".join(out).replace("▁", " ").split())


def _son(wav: bytes):
    import numpy as np
    try:
        with wave.open(io.BytesIO(wav)) as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1 or w.getframerate() != 16000:
                raise RuntimeError("Enregistrement illisible.")
            return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
    except (wave.Error, EOFError) as e:
        raise RuntimeError("Enregistrement illisible.") from e


def _session():
    global _ouvert
    from .onnx_proc import Session
    _ouvert = True
    return Session(_structure(), max(1, min(6, (os.cpu_count() or 4) // 2)))


def liberer() -> None:
    """Dictée finie : rend la mémoire (environ un demi-gigaoctet). Rouvert en moins d'une seconde ; les voix aussi, à la demande."""
    global _ouvert
    with _verrou:
        if _ouvert:
            from . import onnx_proc
            onnx_proc.oublier()
            _ouvert = False


def precharger() -> None:
    """Dès l'ouverture du micro : onnxruntime met parfois plus de dix secondes à démarrer sous Windows."""
    with _verrou:
        _donnees()
        _session()


def transcrire(wav: bytes) -> dict:
    """Même réponse que voice.transcribe_turn."""
    import numpy as np
    if not pret():
        raise RuntimeError("La dictée en bambara n'est pas installée (Réglages → Voix).")
    t0, x = time.perf_counter(), _son(wav)
    out = {"text": "", "lang": LANGUE, "model": "bambara", "logprob": None, "dropped": None, "seconds": round(len(x) / 16000, 2)}
    if len(x) < 1600 or float(np.sqrt(np.mean(x ** 2))) < 0.0015:   # sans voix, le modèle invente des syllabes
        return {**out, "dropped": "silence", "ms": 0}
    filtres, fenetre, voc = _donnees()
    bord, mots = np.zeros(MARGE, np.float32), []
    with _verrou:
        s = _session()
        for i in range(0, len(x), 30 * 16000):   # par tranches de 30 s : la mémoire demandée croît avec le carré de la durée
            m = x[i:i + 30 * 16000]
            if len(m) >= 1600:
                lp = s.run(None, {"mel": _spectre(np.concatenate([bord, m, bord]), filtres, fenetre)})[0][0]
                mots.append(_texte(lp.argmax(-1).tolist(), voc))
    return {**out, "text": " ".join(filter(None, mots)), "ms": round((time.perf_counter() - t0) * 1000)}
