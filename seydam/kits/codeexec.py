"""Kit Code : interpréteur Python en bac à sable.

Le code tourne dans un processus Python séparé, en mode isolé (-I), dans un dossier temporaire,
avec une limite de temps. Un « audit hook » installé avant le code bloque : écriture de fichiers hors
du dossier de travail, lancement de processus, réseau, suppression/renommage hors du dossier,
chargement de bibliothèques natives via ctypes. Ce n'est pas une VM, mais ça empêche les accidents
et la plupart des abus.

Disponible : numpy, pandas (pd), matplotlib (plt, figures capturées automatiquement en PNG),
openpyxl (Excel). Les fichiers créés dans le dossier de travail sont rendus à l'utilisateur.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ..util import NO_WINDOW

MAX_OUT_FILE = 25 * 1024 * 1024
MAX_OUT_FILES = 12

# Bibliothèques natives à charger AVANT le verrouillage (elles chargent des DLL), seulement si le code les utilise
PRELOAD = {
    "numpy": (r"\bnumpy\b|\bnp\.", "import numpy as np"),
    "pandas": (r"\bpandas\b|\bpd\.|read_csv|read_excel|DataFrame", "import numpy as np\nimport pandas as pd"),
    "openpyxl": (r"\bopenpyxl\b", "import openpyxl"),
    "matplotlib": (r"\bmatplotlib\b|\bplt\.", "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\nimport PIL.Image"),
}

PRELUDE = r'''
import sys, os, math, statistics, json, csv, re, datetime, random, collections, itertools
_WORK = os.path.realpath(os.getcwd())
def _inside(p, roots):
    try: p = os.path.realpath(p)
    except Exception: return False
    return any(p == r or p.startswith(r + os.sep) for r in roots)
def _hook(event, args):
    if event == "open":
        path, mode = args[0], args[1] or "r"
        if isinstance(path, int): return
        writing = any(c in str(mode) for c in "wax+")
        if writing and not _inside(path, [_WORK]): raise PermissionError("Bac à sable : écriture interdite hors du dossier de travail")
    elif event in ("subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile", "ctypes.dlopen", "socket.connect",
                   "socket.bind", "socket.getaddrinfo", "urllib.Request", "os.remove", "os.rmdir", "os.rename", "shutil.rmtree", "os.chmod", "winreg.OpenKey"):
        if event in ("os.remove", "os.rename", "os.rmdir", "shutil.rmtree", "os.chmod") and args and _inside(str(args[0]), [_WORK]): return
        raise PermissionError(f"Bac à sable : opération interdite ({event})")
'''

HELPERS = r'''
import csv as _csv, json as _json
def read_csv(name):
    """Lit un CSV joint (liste de dictionnaires). Avec pandas : pd.read_csv(name, sep=None, engine="python")."""
    with open(name, newline="", encoding="utf-8-sig") as f:
        sample = f.read(4096); f.seek(0)
        dialect = _csv.Sniffer().sniff(sample, delimiters=",;\t") if sample else _csv.excel
        return list(_csv.DictReader(f, dialect=dialect))
def chart(type, labels, series, title="", x_label="", y_label=""):
    """Graphique interactif dans la conversation. series = {"nom": [valeurs]}"""
    print("@@CHART@@" + _json.dumps({"type": type, "labels": [str(l) for l in labels], "series": [{"name": k, "values": [float(x) for x in v]} for k, v in series.items()],
                                      "title": title, "xLabel": x_label, "yLabel": y_label}, default=float))
if "plt" in globals():
    plt.show = lambda *a, **k: None   # les figures sont enregistrées à la fin
    plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .3,
                         "axes.prop_cycle": __import__("cycler").cycler(color=["#0f766e", "#f59e0b", "#6366f1", "#e11d48", "#0ea5e9", "#84cc16"])})
if "pd" in globals():
    pd.set_option("display.width", 160); pd.set_option("display.max_columns", 30); pd.set_option("display.max_rows", 60)
'''

EPILOGUE = r'''
if "plt" in globals():
    for _n in plt.get_fignums():
        _f = plt.figure(_n)
        if _f.axes:
            _f.tight_layout()
            _f.savefig(f"figure_{_n}.png", bbox_inches="tight")
'''


def _preload(code: str) -> str:
    return "\n".join(stmt for pat, stmt in PRELOAD.values() if re.search(pat, code))


def run_python(code: str, files: dict[str, bytes] | None = None, timeout: int = 60) -> dict:
    """Exécute du code ; renvoie {ok, stdout, stderr, charts, outputs: [{name, data}]}."""
    work = Path(tempfile.mkdtemp(prefix="seydam-code-"))
    try:
        inputs = {Path(n).name for n in (files or {})}
        for name, data in (files or {}).items():
            (work / Path(name).name).write_bytes(data)
        before = {p.name: p.stat().st_mtime for p in work.iterdir()}
        script = (PRELUDE + _preload(code) + "\nsys.addaudithook(_hook)\ndel _hook\n" + HELPERS
                  + "\n# ── code ──\n" + code + "\n# ── fin ──\n" + EPILOGUE)
        (work / "main.py").write_text(script, encoding="utf-8")
        mpl = work / ".mpl"; mpl.mkdir()
        env = {"PYTHONIOENCODING": "utf-8", "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "MPLBACKEND": "Agg", "MPLCONFIGDIR": str(mpl),
               "OPENBLAS_NUM_THREADS": "4", "OMP_NUM_THREADS": "4"}
        try:
            r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "main.py"], cwd=work, capture_output=True, timeout=timeout, env=env, creationflags=NO_WINDOW)
            out, err, ok = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"), r.returncode == 0
        except subprocess.TimeoutExpired:
            out, err, ok = "", f"Temps dépassé ({timeout} s).", False
        charts, lines = [], []
        for line in out.splitlines():
            if line.startswith("@@CHART@@"):
                try:
                    charts.append(json.loads(line[9:]))
                except ValueError:
                    pass
            else:
                lines.append(line)
        # erreurs : on garde la trace du code de l'utilisateur, pas celle du préambule
        err = "\n".join(l for l in err.splitlines() if 'File "' not in l or "main.py" in l)
        outputs = []
        for p in sorted(work.iterdir(), key=lambda p: p.stat().st_mtime):
            if p.is_dir() or p.name == "main.py" or (p.name in inputs and before.get(p.name) == p.stat().st_mtime):
                continue
            if p.stat().st_size <= MAX_OUT_FILE and len(outputs) < MAX_OUT_FILES:
                outputs.append({"name": p.name, "data": p.read_bytes()})
        return {"ok": ok, "stdout": "\n".join(lines)[-8000:], "stderr": err[-3000:], "charts": charts, "outputs": outputs,
                "files": [o["name"] for o in outputs]}
    finally:
        shutil.rmtree(work, ignore_errors=True)
