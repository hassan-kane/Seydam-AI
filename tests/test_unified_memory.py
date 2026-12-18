"""Débordement en mémoire partagée : filet de sécurité quand le modèle ne tient pas en mémoire graphique."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_server import MOCK, ROOT, SETUP, free_port  # noqa: E402

from seydam import engine, wsl  # noqa: E402


def test_oom_detection():
    assert engine.is_oom("ggml_backend_cuda_buffer_type_alloc_buffer: cudaMalloc failed: out of memory")
    assert engine.is_oom("CUDA error: out of memory")
    assert not engine.is_oom("délai de chargement dépassé")
    assert not engine.is_oom(None)


def test_spill_only_with_cuda():
    assert engine.can_spill({"backend": "cuda"})
    assert not engine.can_spill({"backend": "vulkan"}) and not engine.can_spill({"backend": "cpu"}) and not engine.can_spill({})


def test_wsl_command_passes_env():
    eng = {"wsl": {"distro": "Ubuntu-24.04", "bin": "/home/x/bin"}}
    cmd = wsl.command(eng, ["--port", "1"], env=engine.UNIFIED_ENV)
    assert "GGML_CUDA_ENABLE_UNIFIED_MEMORY=1" in cmd and cmd.index("GGML_CUDA_ENABLE_UNIFIED_MEMORY=1") < cmd.index("bash")
    assert not any("UNIFIED" in a for a in wsl.command(eng, ["--port", "1"]))


def test_server_retries_with_shared_memory_and_remembers(tmp_path):
    home, notes = tmp_path / "home", tmp_path / "notes"
    home.mkdir(); notes.mkdir()
    model = home / "m.gguf"; model.write_bytes(b"GGUF")
    port, eport = free_port(), free_port()
    env = {**os.environ, "SEYDAM_HOME": str(home), "PYTHONIOENCODING": "utf-8", "MOCK_OOM_UNLESS_UNIFIED": "1"}
    env.pop("GGML_CUDA_ENABLE_UNIFIED_MEMORY", None)
    subprocess.run([sys.executable, "-c", SETUP, str(MOCK), str(model), str(port), str(eport), str(notes)], cwd=ROOT, env=env, check=True)
    log = open(home / "serve.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", f"from seydam.server import serve; serve(port={port}, open_browser=False)"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        s = {}
        for _ in range(120):
            try:
                s = httpx.get(f"http://127.0.0.1:{port}/api/status", timeout=2).json()
                if s["status"] in ("ready", "error"):
                    break
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(0.5)
        assert s.get("status") == "ready", (s, (home / "serve.log").read_text(encoding="utf-8", errors="replace")[-1500:])
        assert s["unifiedMemory"] is True and "mémoire du PC" in s["notice"]
        state = json.loads((home / "state.json").read_text(encoding="utf-8"))
        assert state["plans"]["qwen3-8b"]["unifiedMemory"] is True  # retenu pour les prochains chargements
    finally:
        proc.kill(); proc.wait(10)


def test_reglages_enregistres_avant_d_annoncer_pret():
    """« Prêt » ne s'affiche qu'une fois l'état enregistré : sinon un arrêt juste après perd ce qui vient d'être appris."""
    import inspect
    from seydam import server
    src = inspect.getsource(server)
    pret = src.index('self.info.update(status="ready", loadMs=r["ms"]')
    assert src.rindex("config.save(state)", 0, pret) > src.index('saved["unifiedMemory"] = True')
