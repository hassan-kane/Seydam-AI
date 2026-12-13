"""Détection de parole Silero VAD (MIT, ONNX ~2 Mo) côté serveur.

Le navigateur découpe les tours de parole avec un détecteur d'énergie adaptatif (instantané, sans modèle) ; ici, avant
d'appeler whisper, Silero vérifie que le morceau contient vraiment de la voix (toux, porte, clavier, écho de la lecture…)
et retire les silences du début et de la fin : moins de tours fantômes, moins d'hallucinations de whisper, plus rapide.
Sans onnxruntime ni modèle, tout est considéré comme de la parole (comportement d'avant).
"""
from __future__ import annotations

import io
import threading
import wave

from ..config import P
from ..util import download

URL = "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx"
_sess = None
_lock = threading.Lock()


def path():
    return P.models / "vad" / "silero_vad.onnx"


def install(on_progress=None):
    return download(URL, path(), "Silero VAD", on_progress)


def available() -> bool:
    from . import tts
    return path().exists() and tts.deps_ok() and not tts.fake()


def _session():
    global _sess
    if _sess is None:
        from . import tts
        tts._import_path()
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.inter_op_num_threads = 1, 1
        _sess = ort.InferenceSession(str(path()), sess_options=o, providers=["CPUExecutionProvider"])
    return _sess


def read_wav16(data: bytes):
    import numpy as np
    with wave.open(io.BytesIO(data)) as w:
        if w.getframerate() != 16000 or w.getsampwidth() != 2:
            return None
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        if w.getnchannels() > 1:
            a = a.reshape(-1, w.getnchannels())[:, 0]
    return a.astype(np.float32) / 32768


def probs(audio) -> list[float]:
    """Probabilité de parole par fenêtre de 32 ms (512 échantillons à 16 kHz)."""
    import numpy as np
    s = _session()
    state, ctx, out = np.zeros((2, 1, 128), dtype=np.float32), np.zeros(64, dtype=np.float32), []
    sr = np.array(16000, dtype=np.int64)
    with _lock:
        for i in range(0, len(audio) - 511, 512):
            chunk = audio[i:i + 512]
            x = np.concatenate([ctx, chunk])[None, :].astype(np.float32)
            p, state = s.run(None, {"input": x, "state": state, "sr": sr})
            ctx = chunk[-64:]
            out.append(float(p[0][0]))
    return out


def analyse(wav: bytes, threshold: float = 0.5) -> dict:
    """{speech: s de parole, trimmed: WAV sans les silences du bord, ok: assez de voix pour un tour}."""
    if not available():
        return {"ok": True, "speech": None, "trimmed": wav}
    a = read_wav16(wav)
    if a is None or len(a) < 512:
        return {"ok": a is None, "speech": None, "trimmed": wav}
    pr = probs(a)
    voiced = [i for i, p in enumerate(pr) if p >= threshold]
    speech = len(voiced) * 0.032
    if not voiced:
        return {"ok": False, "speech": 0.0, "trimmed": wav}
    lo, hi = max(0, voiced[0] * 512 - 4800), min(len(a), (voiced[-1] + 1) * 512 + 6400)  # 0,3 s avant, 0,4 s après
    import numpy as np
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes((np.clip(a[lo:hi], -1, 1) * 32767).astype(np.int16).tobytes())
    return {"ok": speech >= 0.2, "speech": round(speech, 2), "trimmed": b.getvalue()}
