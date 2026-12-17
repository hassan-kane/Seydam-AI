"""Installe le bon build de llama.cpp, découvre ses options, construit les arguments et le lance."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

import httpx

from .config import P
from .loadmode import parse_help
from .util import NO_WINDOW, download, find_file, get_json, info, run, spawn, step, warn

EXE = ".exe" if sys.platform == "win32" else ""
RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8"


def _matchers(hw: dict, backend: str) -> list[dict]:
    arch = "arm64" if hw["os"]["arch"] in ("arm64", "aarch64") else "x64"
    if sys.platform == "darwin":
        return [{"re": rf"bin-macos-{arch}\.(zip|tar\.gz)$", "backend": "metal"}]
    osn, ext = ("win", r"zip") if sys.platform == "win32" else ("ubuntu", r"tar\.gz")
    gpu = next((g for g in hw["gpus"] if not g["integrated"]), None)
    out = []
    if backend == "cuda":
        major = int(float((gpu or {}).get("cudaVersion") or 12))
        out.append({"re": rf"^llama-b\d+-bin-{osn}-cuda-(\d+)\.(\d+)-{arch}\.{ext}$", "backend": "cuda", "maxMajor": major, "cc": (gpu or {}).get("computeCap")})
    if backend in ("cuda", "vulkan"):
        out.append({"re": rf"bin-{osn}-vulkan-{arch}\.{ext}$", "backend": "vulkan"})
    out.append({"re": rf"bin-win-cpu-{arch}\.zip$" if sys.platform == "win32" else rf"bin-ubuntu-{arch}\.tar\.gz$", "backend": "cpu"})
    return out


def resolve_engine(hw: dict, backend: str) -> dict:
    """Archive llama.cpp à télécharger (+ runtime CUDA sous Windows)."""
    for rel in get_json(RELEASES):
        assets = rel.get("assets") or []
        for m in _matchers(hw, backend):
            hits = [a for a in assets if re.search(m["re"], a["name"])]
            if not hits:
                continue
            ver = None
            if m["backend"] == "cuda":
                cands = []
                for a in hits:
                    x = re.search(m["re"], a["name"])
                    maj, mi = int(x[1]), int(x[2])
                    # Blackwell (compute 12.x) exige CUDA ≥ 12.8
                    if maj <= m["maxMajor"] and not ((m["cc"] or 0) >= 12 and maj == 12 and mi < 8):
                        cands.append((maj, mi, a))
                if not cands:
                    continue
                cands.sort(key=lambda c: (-c[0], -c[1]))
                hits, ver = [cands[0][2]], f"{cands[0][0]}.{cands[0][1]}"
            chosen = [hits[0]]
            if m["backend"] == "cuda" and sys.platform == "win32":
                arch = "arm64" if hw["os"]["arch"] in ("arm64", "aarch64") else "x64"
                rt = next((a for a in assets if a["name"] == f"cudart-llama-bin-win-cuda-{ver}-{arch}.zip"), None)
                if rt:
                    chosen.append(rt)
            return {"build": rel["tag_name"], "backend": m["backend"], "cuda": ver,
                    "assets": [{"name": a["name"], "url": a["browser_download_url"], "size": a["size"]} for a in chosen]}
    raise RuntimeError("Aucune version de llama.cpp compatible trouvée pour cette machine.")


def _extract(archive: Path, dest: Path) -> None:
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            t.extractall(dest, filter="data")


def install_engine(spec: dict, on_progress=None) -> dict:
    d = P.engine / f"{spec['build']}-{spec['backend']}"
    d.mkdir(parents=True, exist_ok=True)
    for a in spec["assets"]:
        f = download(a["url"], P.downloads / a["name"], a["name"], on_progress)
        _extract(f, d)
    return use_engine_dir(d, spec)


def use_engine_dir(d: Path, spec: dict | None = None) -> dict:
    spec = spec or {}
    server = find_file(Path(d), "llama-server" + EXE)
    if not server:
        raise RuntimeError(f"llama-server introuvable dans {d}")
    bin_dir = server.parent
    if sys.platform != "win32":
        for f in bin_dir.iterdir():
            if f.name.startswith("llama-"):
                f.chmod(0o755)
    else:  # le runtime CUDA doit être à côté de l'exécutable
        for dll in Path(d).rglob("*.dll"):
            if re.match(r"^(cudart|cublas)", dll.name, re.I) and not (bin_dir / dll.name).exists():
                shutil.copy2(dll, bin_dir / dll.name)
    ok, out, err = run([str(server), "--help"], timeout=30)
    text = out + err
    if "--model" not in text:
        raise RuntimeError("llama-server ne démarre pas (runtime Visual C++ ou pilote GPU manquant ?)")
    flags = sorted(set(re.findall(r"(?<![\w-])--?[a-zA-Z][\w-]*", text)))
    _, dout, derr = run([str(server), "--list-devices"], timeout=30)
    devices = [l.strip() for l in (dout + derr).splitlines() if re.match(r"^\s*\w+\d+:", l)]
    return {"dir": str(d), "binDir": str(bin_dir), "server": str(server), "build": spec.get("build", "local"),
            "backend": spec.get("backend", "local"), "cuda": spec.get("cuda"), "flags": flags,
            "flashTakesValue": bool(re.search(r"flash-attn[^\n]*(on\|off|auto)", text, re.I)), "devices": devices,
            "loadModes": parse_help(text)}


def server_args(engine: dict, plan: dict, model_path: str, port: int) -> list[str]:
    has = lambda f: f in engine["flags"]
    a = ["--model", model_path, "--host", "127.0.0.1", "--port", str(port), "--ctx-size", str(plan["ctx"]),
         "--n-gpu-layers", str(plan["ngl"]), "--threads", str(plan["threads"]), "--batch-size", str(plan["batch"]),
         "--ubatch-size", str(plan["ubatch"]), "--parallel", "1", "--alias", plan["model"]["id"]]
    if has("--threads-batch"):
        # anciens plans : tous les cœurs pour la lecture du prompt, ce qui figeait le PC ; on garde des cœurs libres
        phys = os.cpu_count() or 8
        tb = min(int(plan["threadsBatch"]), max(int(plan["threads"]), min(phys - 4, round(phys * 2 / 3))) if phys > 6 else phys)
        a += ["--threads-batch", str(tb)]
    if plan.get("nCpuMoe") and has("--n-cpu-moe"):
        a += ["--n-cpu-moe", str(plan["nCpuMoe"])]
    if plan.get("flashAttn") and has("--flash-attn"):
        a += ["--flash-attn", "on"] if engine.get("flashTakesValue", True) else ["--flash-attn"]
    if plan.get("kvType", "f16") != "f16" and has("--cache-type-k"):
        a += ["--cache-type-k", plan["kvType"], "--cache-type-v", plan["kvType"]]
    if plan.get("mmprojPath") and has("--mmproj"):
        a += ["--mmproj", plan["mmprojPath"]]
    for f in ("--jinja", "--no-webui", "--metrics"):
        if has(f):
            a.append(f)
    if plan.get("lazy") and has("--lazy-mode"):
        # table « engram » (certains modèles MoE récents) : laissée sur le SSD et lue à la demande, au lieu d'occuper RAM et VRAM
        a += ["--load-mode", "mmap", "--lazy-mode", "on", "--override-tensor", f"{plan['lazy']}=CPU"]
    else:
        # mode de lecture du fichier choisi par mesure sur cette machine et ce disque (voir loadmode.py) ; sans mesure :
        # réglage par défaut du moteur
        from .loadmode import args as load_args
        a += load_args(engine, plan.get("loadMode"))
    # décodage spéculatif mesuré par `seydam tune` (MTP intégré au modèle, n-grammes du contexte pour le code)
    spec = plan.get("spec") or []
    if spec and all(has(x) for x in spec if x.startswith("--")):
        a += list(spec)
    if plan.get("moeCacheMib") and has("--moe-cache-mib"):
        a += ["--moe-cache-mib", str(plan["moeCacheMib"])]
    if has("--fit"):
        a += ["--fit", "off"]  # nos réglages sont déjà calculés
    return a


# Débordement en mémoire partagée (« mémoire unifiée » CUDA) : quand le modèle ne tient pas en VRAM, la carte graphique
# emprunte la mémoire du PC au lieu d'échouer. Bien plus lent (bus PCIe) que le découpage calculé par l'optimiseur :
# filet de sécurité seulement, jamais le réglage par défaut.
UNIFIED_ENV = {"GGML_CUDA_ENABLE_UNIFIED_MEMORY": "1"}
OOM_RE = re.compile(r"out of memory|cudaMalloc failed|failed to allocate|unable to allocate|alloc_buffer.*fail|ErrorOutOfDeviceMemory|"
                    r"not enough memory|insufficient memory|CUDA error: out", re.I)


def is_oom(error: str | None) -> bool:
    """Vrai si l'échec du chargement vient d'un manque de mémoire graphique."""
    return bool(error and OOM_RE.search(error))


def can_spill(engine: dict) -> bool:
    """Le débordement en mémoire partagée n'existe qu'avec le moteur CUDA (NVIDIA)."""
    return (engine.get("backend") or "").lower() == "cuda"


def start_server(engine: dict, plan: dict, model_path: str, port: int, log_file: Path, unified: bool = False) -> subprocess.Popen:
    args = server_args(engine, plan, model_path, port)
    env_extra = UNIFIED_ENV if unified and can_spill(engine) else {}
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_file, "w", encoding="utf-8", errors="replace")
    if env_extra:
        log.write("# débordement en mémoire partagée activé (GGML_CUDA_ENABLE_UNIFIED_MEMORY=1)\n")
    if engine.get("wsl"):  # moteur Linux dans WSL : l'entrée standard reste ouverte, sa fermeture arrête le moteur
        from . import wsl
        models_dir = wsl.sync_models(engine, [model_path, plan.get("mmprojPath")])
        cmd = wsl.command(engine, args, models_dir, env=env_extra)
        log.write(f"> {' '.join(cmd)}\n\n"); log.flush()
        return spawn(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.PIPE)
    log.write(f"> {engine['server']} {' '.join(args)}\n\n"); log.flush()
    return spawn([engine["server"], *engine.get("prefixArgs", []), *args],
                 cwd=engine["binDir"], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                 env={**os.environ, **env_extra} if env_extra else None)


def wait_ready(proc: subprocess.Popen, port: int, log_file: Path, timeout: float = 300) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            return {"ok": False, "error": last_error(log_file) or f"llama-server s'est arrêté (code {proc.returncode})"}
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code == 200:
                return {"ok": True, "ms": int((time.time() - t0) * 1000)}
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return {"ok": False, "error": "délai de chargement dépassé"}


def stop(proc: subprocess.Popen | None) -> None:
    if proc and proc.poll() is None:
        if proc.stdin:  # moteur WSL : fermer l'entrée standard l'arrête proprement
            try:
                proc.stdin.close(); proc.wait(10); return
            except (OSError, subprocess.TimeoutExpired):
                pass
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()


def last_error(log_file: Path) -> str:
    try:
        lines = Path(log_file).read_text(encoding="utf-8", errors="replace").splitlines()
        return " | ".join([l for l in lines if re.search(r"error|failed|out of memory|unable|cannot", l, re.I)][-3:])
    except OSError:
        return ""


def setup_engine(hw: dict, backend: str, engine_dir: str | None = None, on_progress=None) -> dict:
    if engine_dir:
        step(f"Moteur existant : {engine_dir}")
        return use_engine_dir(Path(engine_dir), {"backend": backend})
    step("Recherche du build llama.cpp optimal")
    spec = resolve_engine(hw, backend)
    info(f"llama.cpp {spec['build']} — backend {spec['backend']}" + (f" (CUDA {spec['cuda']})" if spec["cuda"] else ""))
    chain = list(dict.fromkeys([spec["backend"], *(["vulkan"] if spec["backend"] == "cuda" else []), "cpu"]))
    last = None
    for b in chain:  # repli en cascade : CUDA → Vulkan → CPU
        try:
            return install_engine(spec if b == spec["backend"] else resolve_engine(hw, b), on_progress)
        except Exception as e:  # noqa: BLE001
            last = e
            if b != "cpu":
                warn(f"Build {b} inutilisable ({e}). Repli…")
    raise last

def update_engine(state: dict, on_progress=None) -> dict:
    """Met le moteur à jour : installe la dernière publication de llama.cpp À CÔTÉ de la version actuelle (même chemin que
    l'installation : moteur Linux de WSL ou archive officielle), la vérifie (--help, périphériques), puis l'adopte.
    L'ancienne version reste sur le disque et dans state["enginePrevious"] pour un retour arrière."""
    eng = state.get("engine") or {}
    hw = state.get("hardware") or {}
    if eng.get("wsl"):
        from . import wsl
        build, cuda = wsl.resolve_linux_build(hw)
        if build == eng.get("build"):
            return {"updated": False, "build": build}
        new = wsl.install_engine(build, cuda)
        state["engineWsl"] = new
    else:
        backend = eng.get("backend") if eng.get("backend") in ("cuda", "vulkan", "cpu", "metal") else "cpu"
        spec = resolve_engine(hw, backend)
        if spec["build"] == eng.get("build"):
            return {"updated": False, "build": spec["build"]}
        new = install_engine(spec, on_progress)
    state["enginePrevious"], state["engine"] = eng, new
    return {"updated": True, "build": new["build"], "previous": eng.get("build")}
