# Seydam AI — installation Windows : Python 3.11+, environnement virtuel, puis détection et optimisation du matériel
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
function Find-Python {
  foreach ($c in @('py -3', 'python')) {
    try { $v = & ([scriptblock]::Create("$c -c `"import sys; print(sys.version_info >= (3, 11))`"")) 2>$null; if ($v -eq 'True') { return $c } } catch {}
  }
  return $null
}
$py = Find-Python
if (-not $py) {
  Write-Host "Python 3.11+ est requis. Installation via winget..." -ForegroundColor Yellow
  winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements --override "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1"
  $env:Path = [Environment]::GetEnvironmentVariable('Path','User') + ';' + [Environment]::GetEnvironmentVariable('Path','Machine')
  $py = Find-Python
  if (-not $py) { throw "Python introuvable après installation : ouvre un nouveau terminal et relance install.ps1" }
}
# Environnement dans un chemin court et stable (certaines DLL refusent les chemins > 260 caractères)
$venv = Join-Path $env:USERPROFILE '.seydam-ai\venv'
$env:PYTHONPATH = $here
if (-not (Test-Path "$venv\Scripts\python.exe")) { & ([scriptblock]::Create("$py -m venv `"$venv`"")) }
& "$venv\Scripts\python.exe" -m pip install --upgrade --quiet pip
& "$venv\Scripts\python.exe" -m pip install --quiet -r "$here\requirements.txt"
# Commande « seydam » disponible dans tout terminal (seydam code, seydam serve…) : dossier ajouté au PATH de l'utilisateur
$userPath = [Environment]::GetEnvironmentVariable('Path','User')
if (-not (($userPath -split ';') -contains $here)) {
  [Environment]::SetEnvironmentVariable('Path', ((@($userPath, $here) | Where-Object { $_ }) -join ';'), 'User')
  Write-Host "Commande 'seydam' ajoutée au PATH (ouvre un nouveau terminal pour l'utiliser)."
}
& "$venv\Scripts\python.exe" -m seydam setup @args
