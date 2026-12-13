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


def _start() -> bool:
    global _proc
    with _lock:
        if _proc and _proc.poll() is None:
            return True
        v = load()["voice"]
        if not v.get("installed"):
            return False
        cores = (load().get("hardware") or {}).get("cpu", {}).get("physicalCores", 8)
        threads = str(max(4, min(16, cores * 2 // 3)))
        lang = v.get("lang") or "fr"  # langue par défaut ; chaque requête peut la changer (« auto » : détection, mode conversation)
        P.logs.mkdir(parents=True, exist_ok=True)
        log = open(P.logs / "whisper.log", "w", encoding="utf-8", errors="replace")
        _proc = spawn([v["server"], "-m", v["model"], "--host", "127.0.0.1", "--port", str(PORT), "-t", threads, "-l", lang, "-nf"],
                                 cwd=str(Path(v["server"]).parent), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    for _ in range(120):
        try:
            httpx.get(f"http://127.0.0.1:{PORT}/", timeout=1)
            return True
        except httpx.HTTPError:
            if _proc.poll() is not None:
                return False
            time.sleep(0.5)
    return False


def transcribe(wav: bytes, language: str | None = None) -> str:
    """Le navigateur envoie un WAV 16 kHz mono ; whisper-server renvoie le texte."""
    return transcribe_turn(wav, language)["text"]


# whisper renvoie le nom complet de la langue détectée (« french ») : on garde le code court
WHISPER_LANGS = {"french": "fr", "english": "en", "spanish": "es", "german": "de", "italian": "it", "portuguese": "pt", "arabic": "ar",
                 "dutch": "nl", "russian": "ru", "chinese": "zh", "japanese": "ja", "polish": "pl", "turkish": "tr", "catalan": "ca"}


def transcribe_turn(wav: bytes, language: str | None = None, prompt: str | None = None) -> dict:
    """Un tour de parole : {text, lang (détectée ou imposée), ms}. `language` : code, « auto » ou None (réglage)."""
    if not _start():
        raise RuntimeError("La dictée n'est pas installée (Réglages → Voix).")
    lang = language or load()["voice"].get("lang") or "fr"
    data = {"response_format": "verbose_json", "language": lang, "temperature": "0"}
    if prompt:  # quelques mots du contexte : aide whisper sur les noms propres et la langue
        data["prompt"] = prompt[-200:]
    t0 = time.perf_counter()
    r = httpx.post(f"http://127.0.0.1:{PORT}/inference", files={"file": ("audio.wav", wav, "audio/wav")}, data=data, timeout=120)
    r.raise_for_status()
    j = r.json()
    got = (j.get("detected_language") or j.get("language") or "").lower()
    code = WHISPER_LANGS.get(got, got if len(got) == 2 else None)
    return {"text": (j.get("text") or "").strip(), "lang": code if lang == "auto" else (code or lang),
            "ms": round((time.perf_counter() - t0) * 1000)}


def preload() -> bool:
    """Démarre whisper-server et le fait tourner une fois sur un court silence : le premier vrai tour est rapide."""
    if not _start():
        return False
    import io
    import wave
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 8000)
    try:
        httpx.post(f"http://127.0.0.1:{PORT}/inference", files={"file": ("w.wav", b.getvalue(), "audio/wav")},
                   data={"response_format": "json", "language": "fr"}, timeout=60)
    except httpx.HTTPError:
        pass
    return True


def running() -> bool:
    return bool(_proc and _proc.poll() is None)


def stop() -> None:
    if _proc and _proc.poll() is None:
        _proc.terminate()
