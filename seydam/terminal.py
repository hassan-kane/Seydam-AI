"""Terminal intégré : les shells du système hôte (PowerShell, cmd, Git Bash, distributions WSL, bash/zsh…),
dans un vrai pseudo-terminal (ConPTY sous Windows, pty ailleurs), relié à l'interface par WebSocket.

Détection : uniquement le PATH, `wsl -l -q` et /etc/shells. Aucune exploration du disque.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

WIN = sys.platform == "win32"
_CACHE: list[dict] | None = None
# UTF-8 pour ce terminal seulement (accents corrects avec git, Python…) ; aucun réglage du système n'est modifié
UTF8_PS = "[Console]::InputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8"
SESSIONS: dict[str, "Session"] = {}


def _wsl_distros() -> list[str]:
    exe = shutil.which("wsl.exe") or shutil.which("wsl")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "-l", "-q"], capture_output=True, timeout=8,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    txt = out.decode("utf-16-le", "ignore") if b"\x00" in out else out.decode("utf-8", "ignore")
    names = [n.strip().strip("\x00") for n in txt.splitlines()]
    # distributions internes de Docker : pas des terminaux utilisables
    return [n for n in names if n and not n.lower().startswith("docker-desktop")]


def shells(refresh: bool = False) -> list[dict]:
    """Liste des terminaux disponibles : [{id, name, kind}]. Le premier est celui par défaut."""
    global _CACHE
    if _CACHE is not None and not refresh:
        return _CACHE
    found: list[dict] = []

    def add(id_, name, argv, kind):
        if not any(s["id"] == id_ for s in found):
            found.append({"id": id_, "name": name, "argv": argv, "kind": kind})

    if WIN:
        if p := shutil.which("pwsh"):
            add("pwsh", "PowerShell 7", [p, "-NoLogo", "-NoExit", "-Command", UTF8_PS], "powershell")
        if p := shutil.which("powershell"):
            add("powershell", "Windows PowerShell", [p, "-NoLogo", "-NoExit", "-Command", UTF8_PS], "powershell")
        if p := shutil.which("cmd"):
            add("cmd", "Invite de commandes", [p, "/K", "chcp 65001>nul"], "cmd")
        # Git Bash : le bash.exe de Git (pas le lanceur WSL de System32)
        if g := shutil.which("git"):
            for up in Path(g).resolve().parents[:3]:  # Git\cmd\git.exe ou Git\mingw64\bin\git.exe
                if (b := up / "bin" / "bash.exe").exists() and (up / "git-bash.exe").exists():
                    add("gitbash", "Git Bash", [str(b), "--login", "-i"], "bash")
                    break
        for d in _wsl_distros():
            add(f"wsl:{d}", f"{d} (WSL)", ["wsl.exe", "-d", d], "wsl")
    else:
        cands = []
        if os.environ.get("SHELL"):
            cands.append(os.environ["SHELL"])
        try:
            cands += [l.strip() for l in Path("/etc/shells").read_text().splitlines() if l.strip().startswith("/")]
        except OSError:
            pass
        for c in cands:
            name = Path(c).name
            if name in ("nologin", "false") or not os.access(c, os.X_OK):
                continue
            add(name, name, [c, "-l"] if name in ("bash", "zsh") else [c], name)
    _CACHE = found
    return found


def public() -> list[dict]:
    return [{k: s[k] for k in ("id", "name", "kind")} for s in shells()]


def argv_for(shell_id: str, cwd: str) -> list[str]:
    s = next((x for x in shells() if x["id"] == shell_id), None) or (shells() or [None])[0]
    if not s:
        raise RuntimeError("Aucun terminal trouvé sur ce système.")
    argv = list(s["argv"])
    if s["kind"] == "wsl":
        argv += ["--cd", cwd]  # wsl accepte un chemin Windows et le traduit
    return argv


class Session:
    """Un pseudo-terminal. `on_data(str)` est appelé depuis un thread de lecture ; `on_exit()` à la fin."""

    def __init__(self, sid: str, shell_id: str, cwd: str, cols: int, rows: int, on_data, on_exit):
        self.sid, self.on_data, self.on_exit, self.closed = sid, on_data, on_exit, False
        argv = argv_for(shell_id, cwd)
        env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor", "PYTHONIOENCODING": "utf-8"}
        if WIN:
            from winpty import PtyProcess
            self.proc = PtyProcess.spawn(argv, cwd=cwd, dimensions=(rows, cols), env=env)
        else:
            import pty
            import fcntl
            import struct
            import termios
            pid, fd = pty.fork()
            if pid == 0:  # enfant
                os.chdir(cwd)
                os.execvpe(argv[0], argv, env)
            self.pid, self.fd = pid, fd
            fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        try:
            while not self.closed:
                if WIN:
                    data = self.proc.read(4096)
                    if not data and not self.proc.isalive():
                        break
                else:
                    data = os.read(self.fd, 4096).decode("utf-8", "replace")
                    if not data:
                        break
                if data:
                    self.on_data(data)
        except (EOFError, OSError):
            pass
        finally:
            self.closed = True
            self.on_exit()

    def write(self, data: str):
        if self.closed:
            return
        if WIN:
            self.proc.write(data)
        else:
            os.write(self.fd, data.encode())

    def resize(self, cols: int, rows: int):
        cols, rows = max(10, min(int(cols), 500)), max(2, min(int(rows), 200))
        if self.closed:
            return
        if WIN:
            self.proc.setwinsize(rows, cols)
        else:
            import fcntl
            import struct
            import termios
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def close(self):
        if self.closed and not (WIN and self.proc.isalive()):
            return
        self.closed = True
        try:
            if WIN:
                # arrêt de l'arbre de processus lancé depuis ce terminal
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.proc.terminate(force=True)
            else:
                import signal
                os.killpg(os.getpgid(self.pid), signal.SIGHUP)
        except Exception:  # noqa: BLE001 — déjà terminé
            pass


def close_all():
    for s in list(SESSIONS.values()):
        s.close()
    SESSIONS.clear()
