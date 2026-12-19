"""Rendu exact d'un document ou d'une présentation en PDF, par Word et PowerPoint (Windows) ou LibreOffice s'ils sont installés sur la machine de Seydam.

On cherche ces programmes dans le PATH et à leur emplacement d'installation habituel, nulle part ailleurs. Le document est
une copie temporaire, ouverte en lecture seule, macros désactivées, sans fenêtre. Une conversion à la fois.
"""
from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

DELAI = 120
_UN = threading.Lock()


class RenduError(RuntimeError):
    pass


def moteur(ext: str = ".docx") -> tuple[str, str] | None:
    """(nom, chemin) du programme qui peut produire le PDF de ce type de fichier, ou None."""
    exe, nom = {".pptx": ("POWERPNT.EXE", "powerpoint"), ".xlsx": ("EXCEL.EXE", "excel")}.get(ext, ("WINWORD.EXE", "word"))
    if sys.platform == "win32":
        for v in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(v)
            p = Path(base) / "Microsoft Office/root/Office16" / exe if base else None
            if p and p.is_file():
                return nom, str(p)
    p = shutil.which("soffice") or shutil.which("libreoffice")
    if p:
        return "libreoffice", p
    fixes = [Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "LibreOffice/program/soffice.exe"] if sys.platform == "win32" else \
        [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")] if sys.platform == "darwin" else []
    return next((("libreoffice", str(x)) for x in fixes if x.is_file()), None)


# Word sans fenêtre : instance neuve, macros interdites (3), aucune question, lecture seule, absent des fichiers récents.
_WORD = r"""
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
function Auto { @(Get-CimInstance Win32_Process -Filter "Name='WINWORD.EXE'" | Where-Object { $_.CommandLine -match '-Embedding' } | ForEach-Object { $_.ProcessId }) }
$avant = Auto
$w = New-Object -ComObject Word.Application
try {
  Auto | Where-Object { $avant -notcontains $_ } | Set-Content -Encoding ascii $env:SEYDAM_PID
  $w.Visible = $false; $w.DisplayAlerts = 0; $w.AutomationSecurity = 3
  $d = $w.Documents.Open($env:SEYDAM_DOC, $false, $true, $false, 'x')
  $d.ExportAsFixedFormat($env:SEYDAM_PDF, 17)
  $d.Close([ref]0)
} finally { $w.Quit([ref]0); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($w) }
"""


# PowerPoint n'a qu'une instance : si l'utilisateur l'a ouvert, on s'en sert sans toucher à ses présentations et sans le fermer.
_POWERPOINT = r"""
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$avant = @(Get-Process POWERPNT -ErrorAction SilentlyContinue).Count
$a = New-Object -ComObject PowerPoint.Application
$sec = $a.AutomationSecurity; $al = $a.DisplayAlerts
try {
  if (-not $avant) { @(Get-Process POWERPNT).Id | Set-Content -Encoding ascii $env:SEYDAM_PID }
  $a.AutomationSecurity = 3; $a.DisplayAlerts = 1
  $p = $a.Presentations.Open($env:SEYDAM_DOC, -1, 0, 0)
  $p.SaveAs($env:SEYDAM_PDF, 32)
  $p.Close()
} finally {
  $a.AutomationSecurity = $sec; $a.DisplayAlerts = $al
  if (-not $avant -and $a.Presentations.Count -eq 0) { $a.Quit() }
  [void][Runtime.InteropServices.Marshal]::ReleaseComObject($a)
}
"""


# Excel : instance neuve et invisible, macros interdites, liens non mis à jour, aucune question.
_EXCEL = r"""
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$avant = @(Get-Process EXCEL -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$x = New-Object -ComObject Excel.Application
try {
  @(Get-Process EXCEL).Id | Where-Object { $avant -notcontains $_ } | Set-Content -Encoding ascii $env:SEYDAM_PID
  $x.Visible = $false; $x.DisplayAlerts = $false; $x.AutomationSecurity = 3; $x.AskToUpdateLinks = $false; $x.EnableEvents = $false
  $c = $x.Workbooks.Open($env:SEYDAM_DOC, 0, $true, [Type]::Missing, 'x', 'x', $true)
  $c.ExportAsFixedFormat(0, $env:SEYDAM_PDF)
  $c.Close($false)
} finally { $x.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($x) }
"""


def _fermer(pid: Path) -> None:
    """Programme bloqué : on ferme seulement l'instance invisible que l'on a lancée, jamais celle de l'utilisateur."""
    n = pid.read_text("ascii").split() if pid.is_file() else []
    if len(n) == 1 and n[0].isdigit():
        subprocess.run(["taskkill", "/F", "/PID", n[0]], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def pdf(data: bytes, ext: str = ".docx") -> bytes:
    m = moteur(ext)
    if not m:
        raise RenduError("Ni PowerPoint ni LibreOffice n'est installé sur la machine de Seydam." if ext == ".pptx" else "Ni Excel ni LibreOffice n'est installé sur la machine de Seydam." if ext == ".xlsx" else "Ni Word ni LibreOffice n'est installé sur la machine de Seydam.")
    with _UN, tempfile.TemporaryDirectory(prefix="seydam-rendu-", ignore_cleanup_errors=True) as t:
        src, out = Path(t) / f"document{ext}", Path(t) / "document.pdf"
        src.write_bytes(data)
        if m[0] != "libreoffice":
            cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode({"word": _WORD, "excel": _EXCEL, "powerpoint": _POWERPOINT}[m[0]].encode("utf-16-le")).decode()]
            env = {**os.environ, "SEYDAM_DOC": str(src), "SEYDAM_PDF": str(out), "SEYDAM_PID": str(Path(t) / "pid")}
        else:
            cmd = [m[1], "--headless", "--norestore", "--nolockcheck", f"-env:UserInstallation={(Path(t) / 'profil').as_uri()}",
                   "--convert-to", "pdf", "--outdir", t, str(src)]
            env = dict(os.environ)
        try:
            r = subprocess.run(cmd, env=env, capture_output=True, timeout=DELAI, stdin=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        except subprocess.TimeoutExpired as e:
            _fermer(Path(t) / "pid")
            raise RenduError("Le rendu a pris trop de temps.") from e
        if r.returncode or not out.is_file():
            raise RenduError("Le rendu du document a échoué.")
        return out.read_bytes()
