"""Couche plateforme : ce que Seydam installe et lance selon le système (Windows, macOS, Linux), l'architecture et le GPU.

Tout ce qui dépend de l'OS passe par ici, sous forme de fonctions pures (testables en simulant n'importe quelle machine) :
- `current()` : système et architecture normalisés ;
- `backend_chain()` : moteurs llama.cpp à essayer, dans l'ordre (le premier qui démarre est gardé) ;
- `select_release()` : archives officielles de ggml-org/llama.cpp (GitHub Releases) à télécharger pour un backend ;
- `classify_launch()` : un exécutable a-t-il été refusé par Windows (Smart App Control, politique de contrôle des
  applications, antivirus) ? Seydam ne modifie jamais ces protections : il bascule sur un autre moteur et l'explique ;
- `whisper_asset()` : binaire officiel de whisper.cpp quand il existe ;
- `data_home()` : dossier des données selon les conventions de chaque système, sans casser ~/.seydam-ai.
"""
from __future__ import annotations

import os
import platform as _platform
import re
import sys
from pathlib import Path

WINDOWS, MACOS, LINUX = "windows", "macos", "linux"
GiB = 1024 ** 3


# ── Système et architecture ──────────────────────────────────────────────────
def os_name(sys_platform: str | None = None) -> str:
    p = sys_platform or sys.platform
    if p == "win32":
        return WINDOWS
    if p == "darwin":
        return MACOS
    return LINUX


def norm_arch(machine: str | None = None) -> str:
    m = (machine if machine is not None else _platform.machine()).lower()
    if m in ("x86_64", "amd64", "x64", "i686-64"):
        return "x64"
    if m in ("arm64", "aarch64", "armv8", "armv8l"):
        return "arm64"
    return m or "x64"


def current(sys_platform: str | None = None, machine: str | None = None) -> dict:
    return {"os": os_name(sys_platform), "arch": norm_arch(machine)}


def plat_of(hw: dict | None) -> dict:
    """Plateforme décrite par le profil matériel (hw["os"]) ; à défaut, celle de la machine courante."""
    o = (hw or {}).get("os") or {}
    return current(o.get("platform"), o.get("arch")) if o.get("platform") else current()


# ── Choix du moteur ──────────────────────────────────────────────────────────
def main_gpu(hw: dict) -> dict | None:
    return next((g for g in (hw or {}).get("gpus") or [] if not g.get("integrated")), None)


def backend_chain(hw: dict, plat: dict | None = None, rocm_installed: bool = False) -> list[str]:
    """Moteurs à essayer, du plus rapide au plus sûr. Le CPU termine toujours la liste (sauf Metal, toujours présent sur
    Apple Silicon). ROCm n'est proposé que si le runtime ROCm est installé sur la machine (sinon Vulkan, plus simple)."""
    plat = plat or plat_of(hw)
    g = main_gpu(hw)
    vendor, vram = (g or {}).get("vendor"), (g or {}).get("vram") or 0
    if plat["os"] == MACOS:
        return ["metal"] if plat["arch"] == "arm64" else ["cpu"]
    chain: list[str] = []
    if vendor == "nvidia" and vram >= 2 * GiB:
        chain += ["cuda", "vulkan"]
    elif vendor == "amd" and vram >= 2 * GiB:
        chain += (["rocm"] if plat["os"] == LINUX and plat["arch"] == "x64" and rocm_installed else []) + ["vulkan"]
    elif vendor == "intel" and vram >= 2 * GiB:
        chain += ["vulkan"]
    return chain + ["cpu"]


def rocm_installed() -> bool:
    """Runtime ROCm présent (Linux) : outil rocminfo dans le PATH ou installation standard /opt/rocm."""
    import shutil
    return sys.platform.startswith("linux") and bool(shutil.which("rocminfo") or Path("/opt/rocm/lib").is_dir())


# ── Archives officielles de llama.cpp ────────────────────────────────────────
EXT = r"(?:zip|tar\.gz)"


def asset_regex(plat: dict, backend: str) -> str | None:
    """Expression du nom de l'archive principale (groupe « ver » : version CUDA/ROCm quand elle existe)."""
    a, o = plat["arch"], plat["os"]
    if o == MACOS:
        return rf"^llama-b\d+-bin-macos-{a}\.{EXT}$" if backend in ("metal", "cpu") else None
    osn = "win" if o == WINDOWS else "ubuntu"
    if backend == "cuda":
        return rf"^llama-b\d+-bin-{osn}-cuda-(?P<ver>\d+\.\d+)-{a}\.{EXT}$"
    if backend == "vulkan":
        return rf"^llama-b\d+-bin-{osn}-vulkan-{a}\.{EXT}$"
    if backend == "rocm":
        return rf"^llama-b\d+-bin-{osn}-rocm-(?P<ver>[\d.]+)-{a}\.{EXT}$"
    if backend == "cpu":
        return rf"^llama-b\d+-bin-win-cpu-{a}\.{EXT}$" if o == WINDOWS else rf"^llama-b\d+-bin-ubuntu-{a}\.{EXT}$"
    return None


def cudart_names(plat: dict, tag: str, ver: str) -> list[str]:
    """Runtime CUDA (cudart, cuBLAS) publié à part : noms possibles, du plus courant au plus ancien."""
    a = plat["arch"]
    if plat["os"] == WINDOWS:
        return [f"cudart-llama-bin-win-cuda-{ver}-{a}.zip", f"cudart-llama-{tag}-bin-win-cuda-{ver}-{a}.zip"]
    return [f"cudart-llama-{tag}-bin-ubuntu-cuda-{ver}-{a}.tar.gz", f"cudart-llama-bin-ubuntu-cuda-{ver}-{a}.tar.gz"]


def cuda_ok(ver: str, gpu: dict | None) -> bool:
    """Version CUDA du build acceptée par le pilote (même version majeure ou plus ancienne) et par la carte : Blackwell
    (capacité de calcul 12.x) exige CUDA ≥ 12.8."""
    maj, mi = (int(x) for x in ver.split(".")[:2])
    driver = (gpu or {}).get("cudaVersion")
    if driver and maj > int(float(driver)):
        return False
    return not (((gpu or {}).get("computeCap") or 0) >= 12 and maj == 12 and mi < 8)


def _asset(a: dict) -> dict:
    d = a.get("digest") or ""
    return {"name": a["name"], "url": a["browser_download_url"], "size": a.get("size") or 0,
            "sha256": d.split(":", 1)[1].lower() if d.lower().startswith("sha256:") else None}


def select_release(release: dict, plat: dict, backend: str, gpu: dict | None = None) -> dict | None:
    """Archives d'une publication pour ce backend, ou None. Pour CUDA : la plus haute version acceptée par le pilote,
    plus son runtime CUDA s'il est publié à part."""
    rx = asset_regex(plat, backend)
    if not rx:
        return None
    assets = release.get("assets") or []
    hits = [(a, re.match(rx, a["name"])) for a in assets]
    hits = [(a, m) for a, m in hits if m]
    if backend == "cuda":
        hits = [(a, m) for a, m in hits if cuda_ok(m["ver"], gpu)]
        hits.sort(key=lambda h: tuple(-int(x) for x in h[1]["ver"].split(".")))
    if not hits:
        return None
    a, m = hits[0]
    ver = m.groupdict().get("ver")
    chosen = [_asset(a)]
    if backend == "cuda":
        names = {x["name"]: x for x in assets}
        rt = next((names[n] for n in cudart_names(plat, release["tag_name"], ver) if n in names), None)
        if rt:
            chosen.append(_asset(rt))
    return {"build": release["tag_name"], "backend": backend, "cuda": ver if backend == "cuda" else None,
            "rocm": ver if backend == "rocm" else None, "assets": chosen}


def resolve(releases: list[dict], plat: dict, backend: str, gpu: dict | None = None) -> dict | None:
    """Première publication (la plus récente) qui contient une archive pour ce backend."""
    for rel in releases:
        spec = select_release(rel, plat, backend, gpu)
        if spec:
            return spec
    return None


# ── whisper.cpp ──────────────────────────────────────────────────────────────
def whisper_asset_regex(plat: dict) -> str | None:
    """Binaire officiel de whisper.cpp (whisper-server compris). macOS : aucun binaire publié (brew ou compilation)."""
    if plat["os"] == WINDOWS:
        return r"^whisper-bin-x64\.zip$" if plat["arch"] == "x64" else rf"^whisper-bin-win-cpu-{plat['arch']}\.zip$"
    if plat["os"] == LINUX:
        return rf"^whisper-bin-ubuntu-{plat['arch']}\.{EXT}$"
    return None


def whisper_asset(releases: list[dict], plat: dict) -> dict | None:
    rx = whisper_asset_regex(plat)
    if not rx:
        return None
    for rel in releases:
        a = next((x for x in rel.get("assets") or [] if re.match(rx, x["name"])), None)
        if a:
            return {**_asset(a), "build": rel["tag_name"]}
    return None


# ── Exécutable refusé par Windows ────────────────────────────────────────────
# Codes renvoyés quand Windows refuse de lancer un programme : CreateProcess échoue (erreur Win32) ou le processus
# s'arrête aussitôt (code NTSTATUS), par exemple si une DLL non signée est refusée au chargement.
BLOCK_WINERRORS = {
    1260: "policy",       # ERROR_ACCESS_DISABLED_BY_POLICY (stratégie de restriction logicielle, AppLocker)
    225: "antivirus",     # ERROR_VIRUS_INFECTED
    226: "antivirus",     # ERROR_VIRUS_DELETED
    **{c: "app_control" for c in range(4550, 4600)},  # ERROR_SYSTEM_INTEGRITY_* (Smart App Control, App Control for Business)
}
BLOCK_STATUS = {
    0xC0E90002: "app_control",  # STATUS_SYSTEM_INTEGRITY_POLICY_VIOLATION
    0xC0000428: "app_control",  # STATUS_INVALID_IMAGE_HASH (signature refusée, souvent une DLL)
    0xC0000361: "policy",       # STATUS_ACCESS_DISABLED_BY_POLICY_DEFAULT
    0xC0000362: "policy",       # STATUS_ACCESS_DISABLED_BY_POLICY_PATH
    0xC0000363: "policy",       # STATUS_ACCESS_DISABLED_BY_POLICY_PUBLISHER
    0xC0000364: "policy",       # STATUS_ACCESS_DISABLED_BY_POLICY_OTHER
}
MISSING_STATUS = {0xC0000135: "dll_missing", 0xC0000139: "dll_missing", 0xC000007B: "bad_image"}

BLOCK_MESSAGE = {
    "app_control": ("Windows (Smart App Control ou contrôle des applications) refuse de lancer {name}, un programme officiel "
                    "de llama.cpp qui n'est pas signé numériquement. Seydam ne modifie aucun réglage de sécurité."),
    "policy": "Une stratégie de sécurité de Windows (AppLocker ou restriction logicielle) interdit de lancer {name}.",
    "antivirus": "L'antivirus a bloqué {name}.",
}


def classify_launch(returncode: int | None = None, error: BaseException | None = None) -> dict:
    """Résultat d'un essai de lancement : {"ok", "blocked", "reason"}. reason ∈ app_control, policy, antivirus,
    dll_missing, bad_image, not_found, error."""
    if error is not None:
        we = getattr(error, "winerror", None)
        if we in BLOCK_WINERRORS:
            return {"ok": False, "blocked": True, "reason": BLOCK_WINERRORS[we], "code": we}
        if isinstance(error, FileNotFoundError):
            return {"ok": False, "blocked": False, "reason": "not_found", "code": we}
        return {"ok": False, "blocked": False, "reason": "error", "code": we, "detail": str(error)}
    rc = (returncode or 0) & 0xFFFFFFFF
    if rc in BLOCK_STATUS:
        return {"ok": False, "blocked": True, "reason": BLOCK_STATUS[rc], "code": hex(rc)}
    if rc in MISSING_STATUS:
        return {"ok": False, "blocked": False, "reason": MISSING_STATUS[rc], "code": hex(rc)}
    return {"ok": rc == 0, "blocked": False, "reason": None if rc == 0 else "error", "code": rc}


def probe_exec(path: str, args: tuple[str, ...] = ("--version",), timeout: float = 60) -> dict:
    """Lance `path --version` et classe le résultat (bloqué par Windows ou non). Sortie gardée pour le diagnostic."""
    import subprocess
    flags = 0x08000000 if sys.platform == "win32" else 0
    try:
        r = subprocess.run([str(path), *args], capture_output=True, timeout=timeout, creationflags=flags, cwd=str(Path(path).parent))
    except subprocess.TimeoutExpired:
        return {"ok": False, "blocked": False, "reason": "timeout", "code": None, "output": ""}
    except OSError as e:
        return {**classify_launch(error=e), "output": str(e)}
    out = (r.stdout + r.stderr).decode("utf-8", "replace")
    res = classify_launch(r.returncode)
    # llama-server --version écrit sa version et renvoie 0 ; certains builds anciens renvoient 1 en l'écrivant quand même
    if not res["ok"] and not res["blocked"] and res["reason"] == "error" and re.search(r"version:\s*\d+", out):
        res = {"ok": True, "blocked": False, "reason": None, "code": r.returncode}
    return {**res, "output": out[-2000:]}


def block_message(probe: dict, name: str = "llama-server") -> str:
    return BLOCK_MESSAGE.get(probe.get("reason") or "", "Windows refuse de lancer {name}.").format(name=name)


SIGNING_NOTE = ("Quand Seydam et ses moteurs seront distribués signés (Azure Trusted Signing ou certificat OV/EV), "
                "ce blocage disparaîtra et le moteur natif sera utilisé.")


# ── Dossier des données ──────────────────────────────────────────────────────
def data_home(env: dict | None = None, home: Path | None = None, sys_platform: str | None = None,
              exists=lambda p: Path(p).exists()) -> Path:
    """SEYDAM_HOME s'il est défini ; sinon ~/.seydam-ai s'il existe déjà (installations existantes, jamais déplacées) ;
    sinon l'emplacement conventionnel : ~/.seydam-ai sous Windows (chemin court, voir install.ps1),
    ~/Library/Application Support/seydam-ai sous macOS, $XDG_DATA_HOME/seydam-ai (~/.local/share) sous Linux.
    Même logique dans install.sh."""
    env = os.environ if env is None else env
    home = Path(home or Path.home())
    if env.get("SEYDAM_HOME"):
        return Path(env["SEYDAM_HOME"])
    legacy = home / ".seydam-ai"
    o = os_name(sys_platform)
    if o == WINDOWS or exists(legacy):
        return legacy
    if o == MACOS:
        return home / "Library" / "Application Support" / "seydam-ai"
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / "seydam-ai"
