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

from . import platforms
from .config import P
from .loadmode import parse_help
from .util import NO_WINDOW, download, find_file, get_json, info, run, spawn, step, warn

EXE = ".exe" if sys.platform == "win32" else ""
RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8"


class EngineBlocked(RuntimeError):
    """Windows refuse de lancer le moteur (Smart App Control, politique de contrôle des applications, antivirus).
    Tous les builds officiels sont concernés de la même façon : inutile d'essayer un autre backend natif."""

    def __init__(self, message: str, probe: dict):
        super().__init__(message)
        self.probe = probe


def resolve_engine(hw: dict, backend: str, releases: list | None = None) -> dict:
    """Archives officielles de llama.cpp à télécharger pour ce backend sur cette plateforme (+ runtime CUDA publié à part).
    Choix délégué à platforms.select_release (nom de l'archive selon OS, architecture et backend)."""
    plat = platforms.plat_of(hw)
    spec = platforms.resolve(releases if releases is not None else get_json(RELEASES), plat, backend, platforms.main_gpu(hw))
    if not spec:
        raise RuntimeError(f"Aucune version de llama.cpp publiée pour {plat['os']} {plat['arch']} ({backend}).")
    return spec


def _extract(archive: Path, dest: Path) -> None:
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            t.extractall(dest, filter="data")


def verify_sha256(path: Path, expected: str | None) -> bool:
    """Compare la somme SHA-256 publiée par GitHub (champ « digest » de l'archive). Sans somme publiée : rien à comparer.
    Un fichier corrompu est supprimé pour être retéléchargé au prochain essai."""
    if not expected:
        return False
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest().lower() != expected.lower():
        Path(path).unlink(missing_ok=True)
        raise RuntimeError(f"Somme de contrôle incorrecte pour {Path(path).name} : fichier supprimé, relance l'installation.")
    return True


def fetch_assets(spec: dict, dest: Path, on_progress=None) -> list[str]:
    """Télécharge (avec reprise), vérifie la somme SHA-256 publiée et extrait les archives. Renvoie les archives vérifiées."""
    dest.mkdir(parents=True, exist_ok=True)
    checked = []
    for a in spec["assets"]:
        f = download(a["url"], P.downloads / a["name"], a["name"], on_progress)
        if verify_sha256(f, a.get("sha256")):
            checked.append(a["name"])
        _extract(f, dest)
    return checked


def install_engine(spec: dict, on_progress=None) -> dict:
    d = P.engine / f"{spec['build']}-{spec['backend']}"
    checked = fetch_assets(spec, d, on_progress)
    return {**use_engine_dir(d, spec), "verified": checked}


def use_engine_dir(d: Path, spec: dict | None = None) -> dict:
    spec = spec or {}
    server = find_file(Path(d), "llama-server" + EXE)
    if not server:
        raise RuntimeError(f"llama-server introuvable dans {d}")
    bin_dir = server.parent
    if sys.platform != "win32":
        for f in bin_dir.iterdir():
            if (f.name.startswith("llama-") or f.suffix in (".so", ".dylib") or ".so." in f.name) and not os.access(f, os.X_OK):
                f.chmod(f.stat().st_mode | 0o755)
    else:  # le runtime CUDA doit être à côté de l'exécutable
        for dll in Path(d).rglob("*.dll"):
            if re.match(r"^(cudart|cublas)", dll.name, re.I) and not (bin_dir / dll.name).exists():
                shutil.copy2(dll, bin_dir / dll.name)
    probe = platforms.probe_exec(str(server))
    if probe["blocked"]:
        raise EngineBlocked(platforms.block_message(probe), probe)
    ok, out, err = run([str(server), "--help"], timeout=30)
    text = out + err
    if "--model" not in text:
        why = {"dll_missing": "bibliothèque manquante : runtime Visual C++ ou pilote GPU", "bad_image": "build d'une autre architecture"}
        raise RuntimeError(f"llama-server ne démarre pas ({why.get(probe['reason'], 'runtime Visual C++ ou pilote GPU manquant ?')})")
    flags = sorted(set(re.findall(r"(?<![\w-])--?[a-zA-Z][\w-]*", text)))
    _, dout, derr = run([str(server), "--list-devices"], timeout=30)
    devices = [l.strip() for l in (dout + derr).splitlines() if re.match(r"^\s*\w+\d+:", l)]
    return {"dir": str(d), "binDir": str(bin_dir), "server": str(server), "build": spec.get("build", "local"),
            "backend": spec.get("backend", "local"), "cuda": spec.get("cuda"), "flags": flags,
            "flashTakesValue": bool(re.search(r"flash-attn[^\n]*(on\|off|auto)", text, re.I)), "devices": devices,
            "loadModes": parse_help(text)}


def server_args(engine: dict, plan: dict, model_path: str, port: int) -> list[str]:
    has = lambda f: f in engine["flags"]
    # N emplacements (réponses servies en parallèle) : le moteur partage --ctx-size entre eux, on le multiplie donc
    # pour que chaque réponse garde le contexte entier du plan
    n = max(1, int(plan.get("parallel") or 1))
    a = ["--model", model_path, "--host", "127.0.0.1", "--port", str(port), "--ctx-size", str(int(plan["ctx"]) * n),
         "--n-gpu-layers", str(plan["ngl"]), "--threads", str(plan["threads"]), "--batch-size", str(plan["batch"]),
         "--ubatch-size", str(plan["ubatch"]), "--parallel", str(n), "--alias", plan["model"]["id"]]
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


MODES = ("auto", "native", "wsl")


def native_chain(hw: dict, backend: str) -> list[str]:
    """Backends natifs à essayer : celui du plan d'abord, puis les replis de la plateforme (CUDA → Vulkan → CPU…)."""
    chain = platforms.backend_chain(hw, rocm_installed=platforms.rocm_installed())
    return chain[chain.index(backend):] if backend in chain else list(dict.fromkeys([backend, *chain]))


def system_engine() -> dict | None:
    """llama-server déjà installé sur le système (brew, paquet de la distribution) : dernier recours quand aucune archive
    officielle n'existe pour cette plateforme (par exemple les Mac Intel)."""
    exe = shutil.which("llama-server")
    if not exe:
        return None
    eng = use_engine_dir(Path(exe).resolve().parent, {"backend": "local", "build": "system"})
    return {**eng, "system": True}


def blocked_explanation(probe: dict, wsl_used: bool) -> str:
    msg = platforms.block_message(probe)
    if wsl_used:
        return msg + " Seydam utilise donc le moteur Linux officiel de llama.cpp dans WSL, que cette protection ne concerne pas. " \
                     "Les modèles restent sur le disque Windows. " + platforms.SIGNING_NOTE
    return msg + " " + platforms.SIGNING_NOTE


def setup_engine(hw: dict, backend: str, engine_dir: str | None = None, on_progress=None, mode: str = "auto") -> dict:
    """Installe le moteur. Ordre : moteur natif de la plateforme (repli en cascade CUDA → Vulkan → CPU) ; sous Windows,
    s'il est refusé par Smart App Control ou une politique d'application, moteur Linux de WSL (mode « auto ») ;
    mode « wsl » : WSL directement (choix de l'utilisateur) ; mode « native » : jamais WSL."""
    if engine_dir:
        step(f"Moteur existant : {engine_dir}")
        return use_engine_dir(Path(engine_dir), {"backend": backend})
    mode = mode if mode in MODES else "auto"
    on_windows = platforms.os_name() == platforms.WINDOWS
    if mode == "wsl" and on_windows:
        from . import wsl
        step("Moteur Linux dans WSL (choix de l'utilisateur)")
        return {**wsl.install_fallback(hw), "choice": "wsl"}
    step("Recherche du build llama.cpp officiel pour cette machine")
    last: Exception | None = None
    releases = get_json(RELEASES)
    for b in native_chain(hw, backend):
        try:
            spec = resolve_engine(hw, b, releases)
        except RuntimeError as e:
            last = e
            continue
        info(f"llama.cpp {spec['build']} — backend {spec['backend']}" + (f" (CUDA {spec['cuda']})" if spec["cuda"] else ""))
        try:
            return install_engine(spec, on_progress)
        except EngineBlocked as e:
            # tous les builds officiels sont non signés : ni Vulkan ni CPU ne passeront, on ne les télécharge pas
            return _blocked_fallback(hw, e, mode)
        except Exception as e:  # noqa: BLE001
            last = e
            warn(f"Build {b} inutilisable ({e}). Repli…")
    eng = system_engine()
    if eng:
        info(f"llama-server du système : {eng['server']}")
        return eng
    raise last or RuntimeError("Aucun moteur llama.cpp utilisable sur cette machine.")


def switch_mode(state: dict, mode: str, on_progress=None) -> bool:
    """Change le mode du moteur (auto, native, wsl) et installe le moteur correspondant si besoin. L'ancien moteur reste
    sur le disque (engineWindows / engineWsl / enginePrevious). Renvoie True si le moteur a changé."""
    from .optimizer import choose_backend
    if mode not in MODES:
        raise ValueError("mode : auto, native ou wsl")
    if mode == "wsl" and platforms.os_name() != platforms.WINDOWS:
        raise RuntimeError("Le moteur WSL n'existe que sous Windows.")
    old = state.get("engine") or {}
    state["engineMode"] = mode
    if old and bool(old.get("wsl")) == (mode == "wsl") and not old.get("system"):
        return False
    hw = state.get("hardware") or {}
    saved = state.get("engineWindows") if mode != "wsl" else None
    new = None
    if saved and saved.get("server") and Path(saved["server"]).is_file():  # moteur natif déjà installé : réessayé sans téléchargement
        try:
            new = use_engine_dir(Path(saved["dir"]), saved)
            new = {**saved, **new}
        except EngineBlocked as e:
            if mode == "native":
                raise RuntimeError(blocked_explanation(e.probe, False)) from e
            return False
        except RuntimeError:
            new = None
    new = new or setup_engine(hw, choose_backend(hw)[0], mode=mode, on_progress=on_progress)
    if new.get("wsl") and old.get("wsl"):
        return False
    for e in (old, new):
        if e:
            state["engineWsl" if e.get("wsl") else "engineWindows"] = e
    state["engine"], state["enginePrevious"] = new, old or None
    return True


def _blocked_fallback(hw: dict, e: EngineBlocked, mode: str) -> dict:
    from . import wsl
    if mode == "auto" and wsl.available():
        warn(blocked_explanation(e.probe, True))
        eng = wsl.install_fallback(hw)
        return {**eng, "fallback": {"reason": e.probe.get("reason"), "code": str(e.probe.get("code")),
                                   "message": blocked_explanation(e.probe, True)}}
    hint = "" if mode == "native" else " Pour l'utiliser quand même, installe WSL (wsl --install) : Seydam y fera tourner le moteur Linux."
    raise RuntimeError(blocked_explanation(e.probe, False) + hint) from e


def update_engine(state: dict, on_progress=None) -> dict:
    """Met le moteur à jour : installe la dernière publication de llama.cpp À CÔTÉ de la version actuelle (même chemin que
    l'installation : moteur Linux de WSL ou archive officielle), la vérifie (--help, périphériques), puis l'adopte.
    L'ancienne version reste sur le disque et dans state["enginePrevious"] pour un retour arrière."""
    eng = state.get("engine") or {}
    hw = state.get("hardware") or {}
    if eng.get("system"):
        raise RuntimeError("Moteur llama.cpp du système : mets-le à jour avec ton gestionnaire de paquets (brew, apt…).")
    keep = {k: eng[k] for k in ("fallback", "choice") if k in eng}  # pourquoi ce moteur a été choisi : gardé
    if eng.get("wsl"):
        from . import wsl
        build, cuda = wsl.resolve_linux_build(hw) if eng.get("cuda") or eng.get("backend") == "cuda" else wsl.resolve_linux_build(hw, cpu=True)
        if build == eng.get("build"):
            return {"updated": False, "build": build}
        new = {**wsl.install_engine(build, cuda), **keep}
        state["engineWsl"] = new
    else:
        backend = eng.get("backend") if eng.get("backend") in ("cuda", "vulkan", "rocm", "cpu", "metal") else "cpu"
        spec = resolve_engine(hw, backend)
        if spec["build"] == eng.get("build"):
            return {"updated": False, "build": spec["build"]}
        new = {**install_engine(spec, on_progress), **keep}
    state["enginePrevious"], state["engine"] = eng, new
    return {"updated": True, "build": new["build"], "previous": eng.get("build")}
