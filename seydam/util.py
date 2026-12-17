"""Briques communes : exécution, téléchargement avec reprise, affichage."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

import httpx

GiB = 1024 ** 3
MiB = 1024 ** 2
UA = "seydam-ai/1.0"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

_JOB = None


def _kill_on_exit_job():
    """Windows : Job Object « KILL_ON_JOB_CLOSE ». Quand Seydam s'arrête, même brutalement, Windows ferme les moteurs qu'il a lancés."""
    global _JOB
    if _JOB is not None:
        return _JOB
    import ctypes
    from ctypes import wintypes

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    job = k32.CreateJobObjectW(None, None)
    info = EXTENDED()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info))  # JobObjectExtendedLimitInformation
    _JOB = (k32, job)
    return _JOB


def _linux_pdeathsig():
    import ctypes
    import signal
    ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG


_KEEPER = None


def _in_keeper_thread(fn):
    """Exécute fn dans un fil qui vit aussi longtemps que Seydam. Sous Linux, PR_SET_PDEATHSIG est lié au FIL qui a lancé
    le processus, pas au processus entier : un moteur lancé depuis un fil de travail (chargement d'un modèle, tâche
    de fond) serait arrêté dès la fin de ce fil. Lancé depuis ce fil permanent, il ne s'arrête qu'avec Seydam."""
    global _KEEPER
    import queue
    import threading
    if _KEEPER is None:
        q: queue.Queue = queue.Queue()

        def loop():
            while True:
                f, box, done = q.get()
                try:
                    box["r"] = f()
                except BaseException as e:  # noqa: BLE001 - renvoyée à l'appelant
                    box["e"] = e
                done.set()
        threading.Thread(target=loop, daemon=True, name="seydam-spawn").start()
        _KEEPER = q
    box, done = {}, threading.Event()
    _KEEPER.put((fn, box, done))
    done.wait()
    if "e" in box:
        raise box["e"]
    return box["r"]


# Le sous-shell gardien ne garde ni la sortie ni les erreurs du moteur ouvertes : sinon, celui qui lit le journal du
# moteur jusqu'au bout resterait bloqué tant que Seydam vit.
MAC_WATCHDOG = ('exec 3<&0; "$@" </dev/null 3<&- & pid=$!; trap \'kill $pid 2>/dev/null\' TERM INT; '
                '( cat <&3 >/dev/null; kill $pid 2>/dev/null; sleep 5; kill -9 $pid 2>/dev/null ) >/dev/null 2>&1 & '
                'exec 3<&-; wait $pid')


def spawn(args: list[str], **kw) -> subprocess.Popen:
    """Lance un moteur (llama-server, whisper-server…) qui ne peut pas survivre à Seydam AI : pas de processus orphelin bloquant la VRAM."""
    # Priorité « inférieure à la normale » : les moteurs cèdent le processeur aux applications de l'utilisateur
    low = kw.pop("low_priority", True)
    flags = NO_WINDOW | (getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) if low else 0)
    if sys.platform != "win32" and "preexec_fn" not in kw:
        linux = sys.platform.startswith("linux")

        def pre():  # macOS et Linux : priorité basse (nice 10) ; Linux : arrêt avec Seydam
            if low:
                try:
                    os.nice(10)
                except OSError:
                    pass
            if linux:
                _linux_pdeathsig()
        kw["preexec_fn"] = pre
        if sys.platform == "darwin" and kw.get("stdin") in (None, subprocess.DEVNULL):
            # macOS n'a pas d'équivalent à PR_SET_PDEATHSIG : un petit gardien shell arrête le moteur dès que
            # l'entrée standard se ferme (arrêt normal via stop(), ou mort brutale de Seydam qui ferme le tube).
            args = ["/bin/sh", "-c", MAC_WATCHDOG, "seydam-engine", *args]
            kw["stdin"] = subprocess.PIPE
        if linux:
            return _in_keeper_thread(lambda: subprocess.Popen(args, creationflags=flags, **kw))
    proc = subprocess.Popen(args, creationflags=flags, **kw)
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            k32, job = _kill_on_exit_job()
            k32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(int(proc._handle)))
        except Exception:  # dans le pire des cas, l'arrêt normal (stop()) ferme toujours les moteurs
            pass
    return proc


def run(cmd: list[str], timeout: float = 20, cwd: str | None = None) -> tuple[bool, str, str]:
    """Exécute une commande sans jamais lever d'exception : (ok, stdout, stderr)."""
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=cwd, creationflags=NO_WINDOW)
        dec = lambda b: b.decode("utf-8", "replace")
        return r.returncode == 0, dec(r.stdout), dec(r.stderr)
    except (OSError, subprocess.SubprocessError) as e:
        return False, "", str(e)


def which(name: str) -> str | None:
    return shutil.which(name)


def posix_shell(command: str) -> list[str]:
    """Commande shell sous macOS et Linux : bash en shell de connexion (PATH de l'utilisateur), sinon /bin/sh
    (systèmes minimaux sans bash)."""
    b = shutil.which("bash")
    return [b, "-lc", command] if b else ["/bin/sh", "-c", command]


def get_json(url: str):
    r = httpx.get(url, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.json()


ProgressFn = Callable[[dict], None]


def download(url: str, dest: Path, label: str | None = None, on_progress: ProgressFn | None = None) -> Path:
    """Téléchargement avec reprise (.part + Range) et progression."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        return dest
    label = label or dest.name
    part = dest.with_name(dest.name + ".part")
    start = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": UA}
    if start:
        headers["Range"] = f"bytes={start}-"
    with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=httpx.Timeout(30, read=120)) as r:
        if r.status_code == 416:
            part.replace(dest)
            return dest
        if r.status_code >= 400:
            raise RuntimeError(f"Téléchargement impossible (HTTP {r.status_code}) : {url}")
        if r.status_code != 206:
            start = 0
        total = start + int(r.headers.get("content-length") or 0)
        done, t0, last = start, time.time(), 0.0
        with open(part, "ab" if start else "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                done += len(chunk)
                now = time.time()
                if now - last > 0.25:
                    last = now
                    info = {"label": label, "done": done, "total": total, "speed": (done - start) / max(now - t0, 1e-3)}
                    (on_progress or _bar)(info)
    (on_progress or _bar)({"label": label, "done": done, "total": total, "speed": 0, "end": True})
    part.replace(dest)
    return dest


def _bar(p: dict) -> None:
    pct = p["done"] / p["total"] if p["total"] else 0
    fill = round(pct * 28)
    sp = f" {p['speed'] / MiB:.1f} Mo/s" if p["speed"] else ""
    sys.stderr.write(f"\r  {p['label'][:38]:<38} {'█' * fill}{'░' * (28 - fill)} {pct * 100:3.0f}% "
                     f"{fmt_bytes(p['done'])}/{fmt_bytes(p['total'])}{sp}   " + ("\n" if p.get("end") else ""))
    sys.stderr.flush()


def fmt_bytes(b: float) -> str:
    if not b:
        return "0"
    return f"{b / GiB:.1f} Go" if b >= GiB else f"{b / MiB:.0f} Mo"


def find_file(root: Path, name: str, depth: int = 4) -> Path | None:
    root = Path(root)
    if depth < 0 or not root.is_dir():
        return None
    for p in root.iterdir():
        if p.is_file() and p.name.lower() == name.lower():
            return p
    for p in root.iterdir():
        if p.is_dir():
            r = find_file(p, name, depth - 1)
            if r:
                return r
    return None


_TTY = sys.stdout.isatty()


def _c(code):
    return lambda s: f"\x1b[{code}m{s}\x1b[0m" if _TTY else str(s)


bold, dim, green, yellow, cyan, red = _c(1), _c(2), _c(32), _c(33), _c(36), _c(31)


def step(msg: str) -> None:
    print(cyan("▸ ") + bold(msg), flush=True)


def info(msg: str) -> None:
    print("  " + msg, flush=True)


def warn(msg: str) -> None:
    print(yellow("  ⚠ " + msg), flush=True)
