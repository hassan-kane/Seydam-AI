"""Kit Voix : dictée locale avec whisper.cpp (whisper-server). La lecture utilise les voix locales du système (navigateur)."""
from __future__ import annotations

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

PORT = 8094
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
        lang = v.get("lang") or "fr"  # langue fixée : ~2× plus rapide que la détection automatique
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
    if not _start():
        raise RuntimeError("La dictée n'est pas installée (Réglages → Voix).")
    r = httpx.post(f"http://127.0.0.1:{PORT}/inference", files={"file": ("audio.wav", wav, "audio/wav")},
                   data={"response_format": "json", "language": language or load()["voice"].get("lang") or "fr", "temperature": "0"}, timeout=120)
    r.raise_for_status()
    return (r.json().get("text") or "").strip()


def stop() -> None:
    if _proc and _proc.poll() is None:
        _proc.terminate()
