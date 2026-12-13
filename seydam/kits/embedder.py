"""Petit modèle d'embeddings (EmbeddingGemma 300M) servi par un 2e llama-server, sur CPU."""
from __future__ import annotations

import subprocess
import threading
import time

import httpx
import numpy as np

from ..config import P, load
from ..util import NO_WINDOW, download, spawn

REPO = "ggml-org/embeddinggemma-300M-GGUF"
FILE = "embeddinggemma-300M-Q8_0.gguf"
PORT = 8093
_proc: subprocess.Popen | None = None
_lock = threading.Lock()
_failed = False


def path():
    return P.models / FILE


def installed() -> bool:
    return path().exists()


def install_embedder(on_progress=None) -> None:
    download(f"https://huggingface.co/{REPO}/resolve/main/{FILE}", path(), FILE, on_progress)


def _healthy() -> bool:
    try:
        return httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=1).status_code == 200
    except httpx.HTTPError:
        return False


def _start() -> bool:
    global _proc, _failed
    with _lock:
        if _proc and _proc.poll() is None:
            return True
        if _failed or not installed():
            return False
        st = load()
        if not st.get("engine"):
            return False
        threads = str(max(2, min(6, round((st["hardware"] or {}).get("cpu", {}).get("physicalCores", 4) / 4))))
        P.logs.mkdir(parents=True, exist_ok=True)
        log = open(P.logs / "embedder.log", "w", encoding="utf-8", errors="replace")
        _proc = spawn([st["engine"]["server"], *st["engine"].get("prefixArgs", []), "--model", str(path()), "--embedding",
                                  "--host", "127.0.0.1", "--port", str(PORT), "--n-gpu-layers", "0", "--threads", threads,
                                  "--ctx-size", "2048", "--batch-size", "2048", "--ubatch-size", "2048", "--parallel", "1"],
                                 cwd=st["engine"]["binDir"], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    for _ in range(120):
        if _healthy():
            return True
        if _proc.poll() is not None:
            _failed = True
            return False
        time.sleep(0.5)
    return False


def embed(texts: list[str]) -> np.ndarray | None:
    """Embeddings normalisés (n × d) ; None si le modèle n'est pas disponible."""
    if not texts or not _start():
        return None
    out = []
    try:
        for i in range(0, len(texts), 16):
            batch = [t[:3000] for t in texts[i:i + 16]]
            r = httpx.post(f"http://127.0.0.1:{PORT}/v1/embeddings", json={"input": batch}, timeout=120)
            r.raise_for_status()
            out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
    except httpx.HTTPError:
        return None
    v = np.asarray(out, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-8)


def stop() -> None:
    if _proc and _proc.poll() is None:
        _proc.terminate()
