"""Mode de chargement du modèle (lecture directe « dio », projection « mmap » ou lecture simple « none »), choisi par mesure.

Le temps de chargement dépend surtout de la façon dont le fichier du modèle est lu, et la meilleure façon dépend
de la machine ET du disque : sous WSL, la lecture classique passe par le cache de pages et peut être plusieurs fois
plus lente que la lecture directe (O_DIRECT) ; sur un disque réseau ou un système de fichiers sans O_DIRECT, la lecture
directe est refusée ou plus lente. Rien n'est donc supposé : on mesure.

Mesure (`probe`) : quelques centaines de Mo lus dans le fichier du modèle lui-même, sans le GPU, en lecture seule,
chaque mode sur une zone différente du fichier (et zone retirée du cache avant les lectures tamponnées), avec une
limite de temps par mode. Résultat rangé dans le plan du modèle : `loadMode`, `loadProbe` (débits en Mo/s, date).

Choix (`decide`) : le mode le plus rapide parmi ceux que le moteur propose ; mmap (réglage par défaut de llama.cpp)
est gardé sauf gain net (≥ GAIN_MIN). Un mode refusé au lancement est retenu dans `loadModeRefused` (voir server.Runtime).
"""
from __future__ import annotations

import mmap
import os
import re
import sys
import time

MiB = 1024 ** 2
CHUNK = 128 * MiB         # lu par mode (au plus) : 3 modes → ~384 Mo
BLOCK = 4 * MiB           # taille des lectures
TIME_LIMIT_S = 4.0        # par mode : un disque lent ou réseau ne bloque pas le lancement
MIN_FILE = 64 * MiB       # en dessous, la mesure ne veut rien dire (et le chargement est de toute façon rapide)
GAIN_MIN = 1.25           # on ne quitte mmap que pour un gain d'au moins 25 %
MODES = ("dio", "mmap", "none")
LABEL = {"dio": "lecture directe", "mmap": "projection mémoire (mmap)", "none": "lecture simple, sans mmap"}

# messages d'un lancement dont la lecture directe est en cause (option inconnue, O_DIRECT refusé, erreur d'E/S)
DIO_FAIL_RE = re.compile(r"O_DIRECT|direct[ -]?i/?o|\bdio\b|load-mode|EINVAL|invalid argument|input/output error|\bEIO\b|"
                         r"read error|failed to read|unknown (value|argument|option)|not supported", re.I)


# ── Modes proposés par le moteur ─────────────────────────────────────────────
def parse_help(text: str) -> list[str] | None:
    """Valeurs acceptées par --load-mode d'après l'aide de llama-server (None si l'aide ne les détaille pas)."""
    m = re.search(r"--load-mode\b(.*(?:\n(?!\s*-)[^\n]*){0,4})", text or "")
    if not m:
        return None
    found = [v for v in ("mmap", "dio", "none", "read", "direct") if re.search(rf"(?<![\w-]){v}(?![\w-])", m[1])]
    return found or None


def available(engine: dict) -> list[str]:
    """Modes que ce moteur sait utiliser. mmap = défaut de llama.cpp, toujours possible."""
    flags = set(engine.get("flags") or [])
    vals = engine.get("loadModes") or (["mmap", "dio"] if "--load-mode" in flags else [])
    out = ["mmap"]
    if "--load-mode" in flags and ("dio" in vals or "direct" in vals):
        out.append("dio")
    if "--no-mmap" in flags or ("--load-mode" in flags and ({"none", "read"} & set(vals))):
        out.append("none")
    return out


def args(engine: dict, mode: str | None) -> list[str]:
    """Arguments de llama-server pour un mode ; [] = comportement par défaut du moteur."""
    flags = set(engine.get("flags") or [])
    vals = engine.get("loadModes") or ["mmap", "dio"]
    if mode == "dio" and "--load-mode" in flags:
        return ["--load-mode", "direct" if "dio" not in vals and "direct" in vals else "dio"]
    if mode == "none":
        if "--no-mmap" in flags:
            return ["--no-mmap"]
        v = next((x for x in ("none", "read") if x in vals), None)
        if "--load-mode" in flags and v:
            return ["--load-mode", v]
    return []


# ── Décision ─────────────────────────────────────────────────────────────────
def decide(probe: dict, modes: list[str], refused: list[str] | None = None) -> tuple[str, str]:
    """(mode, raison lisible) à partir des débits mesurés (Mo/s)."""
    refused = set(refused or [])
    speed = {"dio": probe.get("direct"), "mmap": probe.get("mmap") or probe.get("buffered"), "none": probe.get("buffered")}
    cand = {m: s for m, s in speed.items() if m in modes and m not in refused and s}
    if not cand:
        return "mmap", "pas de mesure exploitable : réglage par défaut du moteur"
    best = max(cand, key=cand.get)
    base = cand.get("mmap")
    if base and best != "mmap" and cand[best] < GAIN_MIN * base:
        best = "mmap"
    short = {"dio": "directe", "mmap": "mmap", "none": "simple"}
    txt = ", ".join(f"{short[m]} {cand[m]:.0f} Mo/s" for m in MODES if m in cand)
    return best, f"{LABEL[best]} retenue (lecture {txt})"


def needs_probe(plan: dict, engine: dict, model_path: str) -> bool:
    p = plan.get("loadProbe") or {}
    return (not p or p.get("path") != model_path or p.get("where") != where(engine)
            or sorted(p.get("modes") or []) != sorted(available(engine)))


def where(engine: dict) -> str:
    return "wsl" if engine.get("wsl") else "native"


# ── Mesure, côté Python (moteur natif) ───────────────────────────────────────
def _evict(fd: int, path: str, off: int, n: int) -> None:
    """Retire la zone du cache du système (au mieux), pour mesurer le disque et non la mémoire."""
    if hasattr(os, "posix_fadvise"):
        try:
            os.posix_fadvise(fd, off, n, os.POSIX_FADV_DONTNEED)
        except OSError:
            pass
    elif sys.platform == "win32":  # une ouverture sans cache fait vider le cache du fichier par le système (au mieux)
        h = _win_open(path)
        if h:
            _win_close(h)


def _rate(n: int, dt: float) -> float | None:
    return round(n / MiB / dt, 1) if n >= BLOCK and dt > 0 else None


def read_buffered(path: str, off: int, size: int) -> float | None:
    with open(path, "rb", buffering=0) as f:
        _evict(f.fileno(), path, off, size)
        f.seek(off)
        n, t0 = 0, time.perf_counter()
        while n < size and time.perf_counter() - t0 < TIME_LIMIT_S:
            b = f.read(BLOCK)
            if not b:
                break
            n += len(b)
        return _rate(n, time.perf_counter() - t0)


def read_mmap(path: str, off: int, size: int) -> float | None:
    off -= off % mmap.ALLOCATIONGRANULARITY
    with open(path, "rb") as f:
        size = min(size, os.fstat(f.fileno()).st_size - off)
        _evict(f.fileno(), path, off, size)
        mm = mmap.mmap(f.fileno(), size, access=mmap.ACCESS_READ, offset=off)
        try:
            n, t0, step = 0, time.perf_counter(), mmap.PAGESIZE
            while n < size and time.perf_counter() - t0 < TIME_LIMIT_S:
                end = min(n + BLOCK, size)
                sum(mm[i] for i in range(n, end, step))  # un octet par page : chaque page est réellement lue
                n = end
            return _rate(n, time.perf_counter() - t0)
        finally:
            mm.close()


def read_direct(path: str, off: int, size: int) -> float | None:
    """Lecture qui contourne le cache (O_DIRECT sous Linux, FILE_FLAG_NO_BUFFERING sous Windows). Lève OSError si refusée."""
    off -= off % MiB  # alignement exigé par la lecture directe
    if sys.platform == "win32":
        return _win_direct(path, off, size)
    if not hasattr(os, "O_DIRECT"):
        raise OSError("lecture directe indisponible sur ce système")
    fd = os.open(path, os.O_RDONLY | os.O_DIRECT)
    buf = mmap.mmap(-1, BLOCK)  # tampon aligné sur la page
    try:
        n, t0 = 0, time.perf_counter()
        while n < size and time.perf_counter() - t0 < TIME_LIMIT_S:
            r = os.preadv(fd, [buf], off + n)
            if r <= 0:
                break
            n += r
        return _rate(n, time.perf_counter() - t0)
    finally:
        os.close(fd); buf.close()


def _win_open(path: str):
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = ctypes.c_void_p
    h = k32.CreateFileW(str(path), 0x80000000, 0x1 | 0x2, None, 3, 0x20000000 | 0x08000000, None)  # GENERIC_READ, NO_BUFFERING|SEQUENTIAL
    return None if h in (None, ctypes.c_void_p(-1).value) else h


def _win_close(h) -> None:
    import ctypes
    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h))


def _win_direct(path: str, off: int, size: int) -> float | None:
    import ctypes
    k32 = ctypes.windll.kernel32
    h = _win_open(path)
    if not h:
        raise OSError(f"lecture directe refusée (erreur Windows {k32.GetLastError()})")
    k32.VirtualAlloc.restype = ctypes.c_void_p
    buf = k32.VirtualAlloc(None, BLOCK, 0x3000, 0x04)  # mémoire alignée sur la page, comme l'exige la lecture sans cache
    try:
        if not k32.SetFilePointerEx(ctypes.c_void_p(h), ctypes.c_longlong(off), None, 0):
            raise OSError("positionnement impossible")
        got = ctypes.c_ulong(0)
        n, t0 = 0, time.perf_counter()
        while n < size and time.perf_counter() - t0 < TIME_LIMIT_S:
            if not k32.ReadFile(ctypes.c_void_p(h), ctypes.c_void_p(buf), BLOCK, ctypes.byref(got), None):
                if n:
                    break
                raise OSError(f"lecture directe refusée (erreur Windows {k32.GetLastError()})")
            if not got.value:
                break
            n += got.value
        return _rate(n, time.perf_counter() - t0)
    finally:
        k32.VirtualFree(ctypes.c_void_p(buf), 0, 0x8000)
        _win_close(h)


def _zones(size: int, chunk: int) -> dict:
    """Une zone distincte du fichier par mode : aucune lecture ne profite du cache laissé par une autre."""
    return {"direct": int(size * 0.10), "buffered": int(size * 0.40), "mmap": int(size * 0.70)}


def probe_native(path: str, modes: list[str]) -> dict:
    size = os.path.getsize(path)
    out = {"bytes": size}
    if size < MIN_FILE:
        return {**out, "skipped": "fichier trop petit pour une mesure"}
    chunk = min(CHUNK, size // 5)
    z = _zones(size, chunk)
    readers = {"buffered": read_buffered, "mmap": read_mmap, "direct": read_direct}
    wanted = ["buffered"] + (["mmap"] if "mmap" in modes else []) + (["direct"] if "dio" in modes else [])
    for k in wanted:
        try:
            out[k] = readers[k](path, z[k], chunk)
        except (OSError, ValueError) as e:
            out[k] = None
            out[k + "Error"] = str(e)[:200]
    out["mb"] = round(chunk * len(wanted) / MiB)
    return out


# ── Mesure, côté WSL (moteur Linux) : dd, présent partout ────────────────────
WSL_PROBE = r'''f="$1"; n="$2"
size=$(stat -c %s "$f") || exit 3
blocks=$((size / 4194304))
one() { LC_ALL=C timeout -s INT 6 dd if="$f" of=/dev/null bs=4M count="$n" skip="$2" $1 2>&1 | grep -E "copied|dd:" | tail -1; }
echo "SIZE $size"
echo "DIRECT $(one iflag=direct $((blocks / 10)))"
LC_ALL=C dd if="$f" iflag=nocache count=0 status=none 2>/dev/null
echo "BUFFERED $(one '' $((blocks * 4 / 10)))"
'''
_DD = re.compile(r"(\d+) bytes.*copied, ([\d.]+) s")


def parse_wsl(out: str) -> dict:
    res: dict = {}
    for key, name in (("DIRECT", "direct"), ("BUFFERED", "buffered")):
        m = re.search(rf"^{key} (.*)$", out, re.M)
        line = m[1] if m else ""
        d = _DD.search(line)
        if d and float(d[2]) > 0 and int(d[1]) >= BLOCK:
            res[name] = round(int(d[1]) / MiB / float(d[2]), 1)
        else:
            res[name] = None
            res[name + "Error"] = (line or "pas de résultat")[:200]
    s = re.search(r"^SIZE (\d+)", out, re.M)
    if s:
        res["bytes"] = int(s[1])
    res["mmap"] = res.get("buffered")  # sous Linux, mmap passe par le même cache de pages que la lecture tamponnée
    return res


def probe_wsl(engine: dict, model_path: str, size: int) -> dict:
    from . import wsl
    if size < MIN_FILE:
        return {"bytes": size, "skipped": "fichier trop petit pour une mesure"}
    models_dir = wsl.sync_models(engine, [model_path])  # la mesure porte sur le fichier que le moteur lira
    lp = wsl.linux_path(model_path)
    name = re.split(r"[\\/]", model_path)[-1]
    target = f"{models_dir}/{name}" if models_dir else lp
    n = max(1, min(CHUNK, size // 5) // BLOCK)
    ok, out = wsl.bash(engine["wsl"]["distro"], WSL_PROBE, target, str(n), timeout=60)
    return {**parse_wsl(out), "mb": n * 2 * BLOCK // MiB}


# ── Point d'entrée ───────────────────────────────────────────────────────────
def probe(engine: dict, model_path: str, size: int | None = None) -> dict:
    """Mesure + décision. Ne lève pas : en cas de souci, le réglage par défaut du moteur est gardé."""
    modes = available(engine)
    base = {"path": model_path, "where": where(engine), "modes": modes, "date": time.time()}
    if modes == ["mmap"]:
        return {**base, "mode": "mmap", "why": "seul mode proposé par le moteur"}
    try:
        size = size or (os.path.getsize(model_path) if os.path.exists(model_path) else 0)
        r = probe_wsl(engine, model_path, size) if engine.get("wsl") else probe_native(model_path, modes)
    except Exception as e:  # noqa: BLE001 - la mesure ne doit jamais empêcher le chargement
        r = {"error": str(e)[:200]}
    if r.get("skipped") or r.get("error"):
        return {**base, **r, "mode": "mmap", "why": r.get("skipped") or f"mesure impossible ({r['error']}) : réglage par défaut"}
    mode, why = decide(r, modes)
    return {**base, **r, "mode": mode, "why": why}


def apply(plan: dict, probe_result: dict, engine: dict) -> dict:
    """Range la mesure dans le plan et choisit le mode, en tenant compte des modes déjà refusés par ce moteur."""
    refused = [x["mode"] for x in plan.get("loadModeRefused") or [] if x.get("build") == engine.get("build")]
    mode = probe_result.get("mode") or "mmap"
    if mode in refused:
        mode, _ = decide(probe_result, probe_result.get("modes") or available(engine), refused)
    plan["loadProbe"] = probe_result
    plan["loadMode"] = mode
    return plan


def refuse(plan: dict, engine: dict, mode: str, error: str) -> dict:
    """Retient qu'un mode a échoué au lancement avec ce moteur, et repasse au réglage par défaut."""
    plan["loadModeRefused"] = [x for x in plan.get("loadModeRefused") or [] if x.get("mode") != mode] + \
        [{"mode": mode, "build": engine.get("build"), "error": (error or "")[:300], "date": time.time()}]
    plan["loadMode"] = "mmap"
    return plan


def ensure(plan: dict, engine: dict, model_path: str, size: int | None = None, force: bool = False) -> bool:
    """Mesure si nécessaire (premier lancement, autre disque ou autre moteur, ou `force`). Renvoie True si le plan a changé."""
    if plan.get("lazy") or not (force or needs_probe(plan, engine, model_path)):
        return False  # table engram : le moteur impose mmap pour la lecture à la demande
    apply(plan, probe(engine, model_path, size), engine)
    return True


def is_dio_failure(error: str | None) -> bool:
    return bool(error and DIO_FAIL_RE.search(error))
