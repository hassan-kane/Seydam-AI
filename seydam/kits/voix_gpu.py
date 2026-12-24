"""Voix neuronale calculée par la carte graphique, pour les langues que Piper ne couvre pas avec une licence libre (arabe).

Modèle : VoxCPM2 (Apache-2.0, 30 langues), converti par ggml-org. Il tourne sur le moteur llama.cpp déjà installé, dans un
second processus qui n'existe que pendant l'usage : démarré à la première phrase (ou à l'ouverture d'une conversation en arabe),
arrêté après trois minutes sans parole, et tout de suite si un modèle local a besoin de la carte.
Mesuré sur une RTX 5070 Ti Laptop : premier son 0,25 s, une seconde de voix calculée en 0,2 s, 6,5 Go de mémoire graphique.
Sur processeur il est trois fois plus lent que la parole : il n'est donc pas proposé sans carte graphique.
"""
from __future__ import annotations

import base64
import re
import subprocess
import threading
import time
import wave
from pathlib import Path

import httpx

from ..config import P, load
from ..util import download, info, warn
from . import nombres_ar

REV = "7ea3060b0878d56dc14325b24daadd18de7a943c"
HF = f"https://huggingface.co/ggml-org/VoxCPM2-GGUF/resolve/{REV}"
FICHIERS = {"VoxCPM2-Q8_0.gguf": "b09cd3afab454f23922632fd474aa0d5d667e128e8bf36e81e77ec7e71fac64b", "mmproj-VoxCPM2-BF16.gguf": "2d0be367461d11e12a8544487491936a8f1d61d70d5313bb25dd50a4693be2ee"}
MO = 3410                    # taille du téléchargement
VRAM_MIB = 6900              # mémoire graphique libre nécessaire (6,5 Go mesurés, plus une marge)
BUILD_MIN = 13146            # première version du moteur vérifiée avec ce modèle
PORT = 8096
REPOS_S = 180                # sans phrase pendant ce temps, la carte est libérée
# La voix : décrite en toutes lettres une fois, puis son propre échantillon sert de référence, pour qu'elle reste la même.
REFERENCE = "(صوت امرأة شابة، دافئ وواضح وهادئ)أهلا وسهلا بك. أنا سيدام، ويسعدني أن أتحدث معك اليوم باللغة العربية."

OCCUPEE = "La mémoire de la carte graphique est occupée par le modèle local : la voix arabe reprendra quand elle sera libre."
GARDER = [lambda: False]     # voice_web : une conversation dans cette langue est ouverte
_proc: subprocess.Popen | None = None
_ref: str | None = None
_vu = 0.0
_refus: tuple[float, str] = (0.0, "")
_verrou = threading.RLock()


class Indisponible(LookupError):
    """La voix ne peut pas parler maintenant : le navigateur prend une voix du système."""


def dossier() -> Path:
    return P.models / "voices" / "voxcpm2"


def installee() -> bool:
    return all((dossier() / f).exists() for f in FICHIERS)


def impossible(st: dict | None = None) -> str | None:
    """Pourquoi cette machine ne peut pas faire tourner la voix (None : elle le peut)."""
    st = st or load()
    e, gpus = st.get("engine") or {}, (st.get("hardware") or {}).get("gpus") or []
    if max((g.get("vram") or 0 for g in gpus if not g.get("integrated")), default=0) < 8 * 1000 ** 3:
        return "Cette voix demande une carte graphique d'au moins 8 Go."
    if not e.get("server") or e.get("wsl") or e.get("backend") == "cpu":
        return "Cette voix demande le moteur local, avec carte graphique : installe un modèle local d'abord."
    m = re.fullmatch(r"b(\d+)", str(e.get("build") or ""))
    if m and int(m[1]) < BUILD_MIN:
        return "Mets à jour le moteur local pour utiliser cette voix."
    return None


def installer(on_progress=None) -> None:
    from ..engine import verify_sha256
    if (why := impossible()):
        raise RuntimeError(why)
    for f, sha in FICHIERS.items():
        neuf = not (dossier() / f).exists()
        download(f"{HF}/{f}", dossier() / f, "Voix arabe", on_progress)
        if neuf:
            verify_sha256(dossier() / f, sha)


def retirer() -> None:
    global _ref
    arreter()
    _ref = None
    for f in dossier().glob("*"):
        f.unlink(missing_ok=True)


# ── Processus de la voix ──────────────────────────────────────────────────────
def active() -> bool:
    return bool(_proc and _proc.poll() is None)


def arreter() -> None:
    """Libère la carte graphique (modèle local à charger, repos, fermeture de Seydam)."""
    global _proc
    from ..engine import stop
    p, _proc = _proc, None
    stop(p)


def ceder() -> None:
    """Un modèle local va se charger : il passe avant la voix."""
    global _refus
    if installee():
        _refus = (time.time() + 60, OCCUPEE)
        arreter()


def _veille() -> None:
    while active():
        time.sleep(5)
        if time.time() - _vu > REPOS_S and not GARDER[0]():
            arreter()


def demarrer() -> None:
    global _proc, _vu, _refus
    from .. import hardware
    from ..engine import wait_ready
    from ..util import spawn
    with _verrou:
        _vu = time.time()
        if active():
            return
        if time.time() < _refus[0]:            # pas de nouvel essai à chaque phrase
            raise Indisponible(_refus[1])
        st = load()
        why = "Voix non installée." if not installee() else impossible(st)
        libre = None if why else hardware.free_vram_mib()
        if libre is not None and libre < VRAM_MIB:
            why = OCCUPEE
        if not why:
            e, log = st["engine"], P.logs / "voix-gpu.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "w", encoding="utf-8", errors="replace") as f:
                _proc = spawn([e["server"], *e.get("prefixArgs", []), "--model", str(dossier() / "VoxCPM2-Q8_0.gguf"),
                               "--mmproj", str(dossier() / "mmproj-VoxCPM2-BF16.gguf"), "--host", "127.0.0.1", "--port", str(PORT),
                               "--ctx-size", "4096", "--parallel", "1", "--n-gpu-layers", "999", "--threads", "4"],
                              cwd=e.get("binDir"), stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            r = wait_ready(_proc, PORT, log, 60)
            if not r["ok"]:
                arreter()
                why = "La voix arabe n'a pas pu démarrer."
                warn(f"{why} {r['error']}")
        if why:
            _refus = (time.time() + 20, why)
            raise Indisponible(why)
        info(f"Voix arabe prête en {r['ms'] / 1000:.1f} s")
        threading.Thread(target=_veille, daemon=True).start()


def _demande(texte: str, ref: str | None) -> tuple[bytes, int]:
    j = {"input": texte, "seed": 7, "response_format": "pcm16", "flow_steps": 10, **({"speaker_ref_b64": ref} if ref else {})}
    r = httpx.post(f"http://127.0.0.1:{PORT}/tts", json=j, timeout=90)
    if r.status_code != 200:
        raise Indisponible("La voix arabe n'a pas répondu.")
    m = re.search(r"rate=(\d+)", r.headers.get("content-type", ""))
    return r.content, int(m[1]) if m else 48000


def _reference() -> str:
    global _ref
    if _ref is None:
        f = dossier() / "reference-ar.wav"
        if not f.exists():
            pcm, rate = _demande(REFERENCE, None)
            tmp = f.with_suffix(".tmp")
            with wave.open(str(tmp), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
            tmp.replace(f)
        _ref = base64.b64encode(f.read_bytes()).decode()
    return _ref


def dire(texte: str, vitesse: float = 1.0):
    """Une phrase → (échantillons int16, fréquence)."""
    global _vu
    import numpy as np
    with _verrou:
        demarrer()
        try:
            pcm, rate = _demande(nombres_ar.en_lettres(texte), _reference())
        except httpx.HTTPError as e:
            raise Indisponible("La voix arabe n'a pas répondu.") from e
        _vu = time.time()
    return etirer(np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype=np.int16), rate, vitesse), rate


def etirer(pcm, rate: int, vitesse: float):
    """Change le débit sans changer la hauteur de la voix (recouvrement de fenêtres calées par ressemblance, « WSOLA »)."""
    import numpy as np
    vitesse = max(0.5, min(2.0, vitesse))
    n = rate // 33 // 2 * 2                     # fenêtres d'environ 30 ms
    if abs(vitesse - 1) < 0.03 or len(pcm) < 4 * n:
        return pcm
    pas, marge, x = n // 2, rate // 125, np.concatenate([pcm.astype(np.float32), np.zeros(2 * n, dtype=np.float32)])
    fen, sortie = np.hanning(n + 1)[:n].astype(np.float32), np.zeros(int(len(pcm) / vitesse) + 2 * n, dtype=np.float32)
    pos, k = 0, 0
    while True:
        out = k * pas
        vise = int(out * vitesse)
        if vise + n >= len(pcm) or out + n >= len(sortie):
            break
        if k:                                   # la fenêtre qui prolonge le mieux la précédente, autour de l'endroit visé
            suite, a = x[pos + pas:pos + pas + n], max(0, vise - marge)
            zone = x[a:vise + marge + n]
            pos = a + int(np.argmax(np.correlate(zone, suite, "valid")))
        sortie[out:out + n] += x[pos:pos + n] * fen
        k += 1
    return np.clip(sortie[:(k + 1) * pas], -32768, 32767).astype(np.int16)
