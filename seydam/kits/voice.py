"""Kit Voix : dictée locale avec whisper.cpp (whisper-server). La lecture passe par les voix neuronales locales (kits/tts.py),
sinon par les voix du système (navigateur)."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import zipfile
import tarfile
from pathlib import Path

import httpx

from ..config import P, load, save
from ..util import NO_WINDOW, download, find_file, get_json, spawn

PORT = int(os.environ.get("SEYDAM_WHISPER_PORT") or 8094)
RELEASES = "https://api.github.com/repos/ggml-org/whisper.cpp/releases?per_page=6"
_proc: subprocess.Popen | None = None
_lock = threading.Lock()
EXE = ".exe" if sys.platform == "win32" else ""


def pick_model(hw: dict) -> str:
    """Large-v3-turbo (quantifié) si le CPU est costaud, sinon small : bon français dans les deux cas."""
    return "ggml-large-v3-turbo-q5_0.bin" if (hw or {}).get("cpu", {}).get("physicalCores", 4) >= 10 else "ggml-small-q8_0.bin"


def _asset() -> dict:
    pat = r"^whisper-bin-x64\.zip$" if sys.platform == "win32" else r"^whisper-bin-ubuntu-x64\.tar\.gz$" if sys.platform.startswith("linux") else None
    if not pat:
        raise RuntimeError("Sur macOS : installe whisper.cpp avec « brew install whisper-cpp ».")
    for rel in get_json(RELEASES):
        a = next((x for x in rel.get("assets") or [] if re.match(pat, x["name"])), None)
        if a:
            return {"name": a["name"], "url": a["browser_download_url"], "size": a["size"], "build": rel["tag_name"]}
    raise RuntimeError("Aucune version de whisper.cpp trouvée.")


def install(on_progress=None) -> dict:
    st = load()
    model = pick_model(st.get("hardware"))
    d = P.engine / "whisper"
    server = None
    if sys.platform == "darwin":
        from shutil import which
        server = which("whisper-server")
        if not server:
            raise RuntimeError("Installe whisper.cpp avec « brew install whisper-cpp ».")
    else:
        a = _asset()
        f = download(a["url"], P.downloads / a["name"], a["name"], on_progress)
        d.mkdir(parents=True, exist_ok=True)
        if f.name.endswith(".zip"):
            zipfile.ZipFile(f).extractall(d)
        else:
            tarfile.open(f).extractall(d, filter="data")
        server = find_file(d, "whisper-server" + EXE) or find_file(d, "server" + EXE)
        if not server:
            raise RuntimeError("whisper-server introuvable dans l'archive.")
        if sys.platform != "win32":
            Path(server).chmod(0o755)
    mpath = download(f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{model}", P.models / model, model, on_progress)
    st["voice"].update(installed=True, server=str(server), model=str(mpath))
    save(st)
    return st["voice"]


# Deux whisper-server : la DICTÉE (modèle précis, large-v3-turbo sur un gros processeur) et la CONVERSATION (modèle
# rapide, small ou base), qui ne tourne que pendant une session vocale, sur son propre port.
CONV_PORT = int(os.environ.get("SEYDAM_WHISPER_CONV_PORT") or 8095)
_conv: subprocess.Popen | None = None


def conv_model(hw: dict | None) -> str:
    """Modèle de conversation : < 300 ms pour une phrase. small (meilleur) si le processeur a de la marge, sinon base.
    Mesures (24 cœurs, 16 fils, contexte audio réduit) : small ~200 ms pour 4,7 s de parole, ~100 ms pour un morceau d'1 s ;
    base ~100 ms / ~50 ms."""
    cores = (hw or {}).get("cpu", {}).get("physicalCores", 4)
    return "ggml-small-q8_0.bin" if cores >= 12 else "ggml-base-q8_0.bin"


def conv_model_path() -> Path:
    return P.models / conv_model(load().get("hardware"))


def conv_ready() -> bool:
    return bool(load()["voice"].get("installed")) and conv_model_path().exists()


def install_conv(on_progress=None) -> Path:
    m = conv_model(load().get("hardware"))
    return download(f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{m}", P.models / m, m, on_progress)


def _threads() -> str:
    cores = (load().get("hardware") or {}).get("cpu", {}).get("physicalCores", 8)
    return str(max(2, min(12, cores // 2)))  # la moitié des cœurs : le PC reste fluide pendant la voix


def _launch(conv: bool) -> bool:
    global _proc, _conv
    with _lock:
        proc = _conv if conv else _proc
        if proc and proc.poll() is None:
            return True
        v = load()["voice"]
        if not v.get("installed"):
            return False
        model = str(conv_model_path()) if conv else v["model"]
        if conv and not Path(model).exists():
            return False
        port = CONV_PORT if conv else PORT
        lang = v.get("lang") or "fr"  # langue par défaut ; chaque requête peut la changer (« auto » : détection)
        P.logs.mkdir(parents=True, exist_ok=True)
        log = open(P.logs / ("whisper-conv.log" if conv else "whisper.log"), "w", encoding="utf-8", errors="replace")
        proc = spawn([v["server"], "-m", model, "--host", "127.0.0.1", "--port", str(port), "-t", _threads(), "-l", lang, "-nf"],
                     cwd=str(Path(v["server"]).parent), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        if conv:
            _conv = proc
        else:
            _proc = proc
    for _ in range(120):
        try:
            httpx.get(f"http://127.0.0.1:{port}/", timeout=1)
            return True
        except httpx.HTTPError:
            if proc.poll() is not None:
                return False
            time.sleep(0.25)
    return False


def _start() -> bool:
    return _launch(False)


def transcribe(wav: bytes, language: str | None = None) -> str:
    """Le navigateur envoie un WAV 16 kHz mono ; whisper-server renvoie le texte."""
    return transcribe_turn(wav, language, conv=False)["text"]


# whisper renvoie le nom complet de la langue détectée (« french ») : on garde le code court
WHISPER_LANGS = {"french": "fr", "english": "en", "spanish": "es", "german": "de", "italian": "it", "portuguese": "pt", "arabic": "ar",
                 "dutch": "nl", "russian": "ru", "chinese": "zh", "japanese": "ja", "polish": "pl", "turkish": "tr", "catalan": "ca"}


def audio_ctx(wav: bytes) -> int:
    """Contexte audio de whisper ajusté à la durée (1500 = 30 s) : un morceau court se transcrit 3 à 8 fois plus vite."""
    n = max(0, len(wav) - 44) / 32000  # WAV 16 kHz, 16 bits, mono
    return min(1500, int(n * 50) + 64)


def transcribe_turn(wav: bytes, language: str | None = None, prompt: str | None = None, conv: bool = True) -> dict:
    """Un tour (ou un morceau) de parole : {text, lang, ms, model}. `language` : code, « auto » ou None (réglage).
    conv=True : modèle rapide de conversation s'il est prêt, sinon le modèle de dictée."""
    use_conv = conv and _launch(True)
    if not use_conv and not _start():
        raise RuntimeError("La dictée n'est pas installée (Réglages → Voix).")
    lang = language or load()["voice"].get("lang") or "fr"
    data = {"response_format": "verbose_json", "language": lang, "temperature": "0", "audio_ctx": str(audio_ctx(wav)), "no_timestamps": "true"}
    if prompt:  # quelques mots du contexte : aide whisper sur les noms propres et la langue
        data["prompt"] = prompt[-200:]
    t0 = time.perf_counter()
    r = httpx.post(f"http://127.0.0.1:{CONV_PORT if use_conv else PORT}/inference", files={"file": ("audio.wav", wav, "audio/wav")}, data=data, timeout=120)
    r.raise_for_status()
    j = r.json()
    got = (j.get("detected_language") or j.get("language") or "").lower()
    code = WHISPER_LANGS.get(got, got if len(got) == 2 else None)
    return {"text": (j.get("text") or "").strip(), "lang": code if lang == "auto" else (code or lang),
            "ms": round((time.perf_counter() - t0) * 1000), "model": "conv" if use_conv else "dictee"}


def _warm(port: int) -> None:
    import io
    import wave
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)
    try:
        httpx.post(f"http://127.0.0.1:{port}/inference", files={"file": ("w.wav", b.getvalue(), "audio/wav")},
                   data={"response_format": "json", "language": "fr", "audio_ctx": "128"}, timeout=60)
    except httpx.HTTPError:
        pass


def preload() -> bool:
    """Session vocale : démarre le whisper de conversation (sinon celui de dictée) et le fait tourner une fois à vide."""
    if _launch(True):
        _warm(CONV_PORT)
        return True
    if not _start():
        return False
    _warm(PORT)
    return True


def running() -> bool:
    return bool((_conv and _conv.poll() is None) or (_proc and _proc.poll() is None))


def stop_conv() -> None:
    """Fin de session vocale : le whisper de conversation libère la mémoire."""
    global _conv
    if _conv and _conv.poll() is None:
        _conv.terminate()
    _conv = None


def stop() -> None:
    stop_conv()
    if _proc and _proc.poll() is None:
        _proc.terminate()
