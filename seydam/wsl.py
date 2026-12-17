"""Moteur dans WSL (Windows uniquement) : solution de SECOURS.

Par défaut, Seydam utilise le moteur Windows natif (voir engine.setup_engine). WSL ne sert que si Windows refuse de lancer
le moteur natif (Smart App Control ou politique de contrôle des applications : les builds officiels de llama.cpp ne sont pas
signés), ou si l'utilisateur le choisit (seydam engine wsl). Les programmes Linux de WSL ne sont pas concernés par ces
protections, et WSL2 accède directement au GPU NVIDIA (CUDA). Sans carte NVIDIA, le build Linux CPU est utilisé.

Le moteur Linux officiel de llama.cpp est installé dans ~/seydam-engine/<build> côté Linux.
Les modèles restent dans le dossier de données côté Windows ; ils sont copiés une fois dans ~/seydam-models (lecture
via /mnt/c bien plus lente). Avec le moteur natif, aucune copie n'est faite (voir migrate.py pour les anciens modèles).
Le port est accessible depuis Windows grâce au renvoi automatique de localhost de WSL2.
"""
from __future__ import annotations

import re
import subprocess
import sys

from .loadmode import parse_help
from .util import NO_WINDOW

DEFAULT_DISTROS = ("Ubuntu-24.04", "Ubuntu-22.04", "Ubuntu", "Debian")

# Lance le serveur et l'arrête dès que Windows ferme l'entrée standard (Seydam arrêté, tué ou planté)
# (exec 3<&0 : un processus lancé en arrière-plan par bash reçoit /dev/null comme entrée, on garde donc l'entrée réelle sur le descripteur 3)
LAUNCHER = ('exec 3<&0; cd "$SEYDAM_BIN" && export LD_LIBRARY_PATH="$SEYDAM_BIN" && ./llama-server "$@" & pid=$!; '
            '( cat <&3 >/dev/null; kill $pid 2>/dev/null; sleep 5; kill -9 $pid 2>/dev/null ) & wait $pid')

INSTALL = r'''set -e
mkdir -p ~/seydam-engine/dl && cd ~/seydam-engine/dl
for f in "$@"; do [ -s "$f" ] || curl -fsSL -o "$f" "https://github.com/ggml-org/llama.cpp/releases/download/$BUILD/$f"; done
# sommes SHA-256 publiées par GitHub : une archive corrompue est supprimée (retéléchargée au prochain essai)
if [ -n "$SUMS" ]; then printf '%s\n' "$SUMS" | sha256sum -c --quiet || { printf '%s\n' "$SUMS" | awk '{print $2}' | xargs rm -f; echo "SEYDAM_BADSUM"; exit 3; }; fi
mkdir -p ../$BUILD
for f in "$@"; do tar -xzf "$f" -C ../$BUILD; done
bin="$(dirname "$(find ~/seydam-engine/$BUILD -name llama-server -type f | head -1)")"
# le runtime CUDA (cudart, cuBLAS) est livré dans une archive à part : on le place à côté du moteur
find ~/seydam-engine/$BUILD -name "lib*.so*" -path "*cudart*" -exec cp --update=none {} "$bin"/ \; 2>/dev/null || true
echo "SEYDAM_BIN=$bin"
'''


def available() -> bool:
    return sys.platform == "win32" and bool(distro())


def _wsl(args: list[str], timeout: int = 60, user: str | None = None, stdin: str | None = None) -> subprocess.CompletedProcess:
    cmd = ["wsl.exe"] + (["-u", user] if user else []) + args
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW, input=stdin.encode() if stdin else None)


def distro() -> str | None:
    try:
        r = _wsl(["-l", "-q"], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    names = [n.strip() for n in r.stdout.decode("utf-16-le", "ignore").replace("\x00", "").splitlines() if n.strip()]
    names = [n for n in names if not n.startswith("docker-desktop")]
    return next((d for d in DEFAULT_DISTROS if d in names), names[0] if names else None)


def linux_path(p: str) -> str:
    """C:\\Users\\x\\f.gguf → /mnt/c/Users/x/f.gguf ; \\\\wsl.localhost\\Ubuntu\\home\\u\\f → /home/u/f"""
    u = re.match(r"^[\\/]{2}wsl(?:\.localhost|\$)[\\/][^\\/]+[\\/](.*)$", p or "", re.I)
    if u:
        return "/" + u[1].replace(chr(92), "/")
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", p or "")
    return f"/mnt/{m[1].lower()}/{m[2].replace(chr(92), '/')}" if m else p


def on_windows_drive(lp: str) -> bool:
    """Vrai si le chemin Linux pointe sur un lecteur Windows (/mnt/c/…), lu lentement depuis WSL."""
    return bool(re.match(r"^/mnt/[a-z]/", lp or ""))


def bash(d: str, script: str, *args: str, timeout: int = 600, root: bool = False) -> tuple[bool, str]:
    r = _wsl(["-d", d, "--", "bash", "-s", "--", *args], timeout=timeout, user="root" if root else None, stdin=script)
    return r.returncode == 0, (r.stdout + r.stderr).decode("utf-8", "replace")


def has_gpu(d: str) -> bool:
    ok, out = bash(d, "nvidia-smi -L", timeout=60)
    return ok and "GPU" in out


def resolve_linux_build(hw: dict | None = None, build: str | None = None, cpu: bool | None = None) -> tuple[str, str | None]:
    """(build, version CUDA) du moteur Linux officiel à installer : la publication demandée (ou la plus récente qui
    convient), et la plus haute version CUDA publiée que le pilote de la carte accepte. Rien n'est fixé d'avance.
    Sans carte NVIDIA (ou cpu=True) : build Linux CPU, version CUDA None."""
    from .engine import RELEASES
    from .util import get_json
    gpu = next((g for g in (hw or {}).get("gpus", []) if g.get("vendor") == "nvidia"), None)
    max_major = int(float(gpu["cudaVersion"])) if gpu and gpu.get("cudaVersion") else 99
    if cpu is None:
        cpu = hw is not None and not gpu
    for rel in get_json(RELEASES):
        tag = rel["tag_name"]
        if build and tag != build:
            continue
        names = {a["name"] for a in rel.get("assets") or []}
        if cpu:
            if f"llama-{tag}-bin-ubuntu-x64.tar.gz" in names:
                return tag, None
            continue
        vers = sorted({(int(m[1]), int(m[2])) for n in names
                       if (m := re.match(rf"^llama-{re.escape(tag)}-bin-ubuntu-cuda-(\d+)\.(\d+)-x64\.tar\.gz$", n))
                       and f"cudart-llama-{tag}-bin-ubuntu-cuda-{m[1]}.{m[2]}-x64.tar.gz" in names}, reverse=True)
        vers = [v for v in vers if v[0] <= max_major]
        if vers:
            return tag, f"{vers[0][0]}.{vers[0][1]}"
    if build:
        return resolve_linux_build(hw, cpu=cpu)  # la publication du moteur Windows n'existe pas en Linux : la plus récente
    raise RuntimeError("Aucun moteur llama.cpp Linux compatible trouvé pour WSL.")


def linux_files(build: str, cuda: str | None) -> list[str]:
    if cuda:
        return [f"llama-{build}-bin-ubuntu-cuda-{cuda}-x64.tar.gz", f"cudart-llama-{build}-bin-ubuntu-cuda-{cuda}-x64.tar.gz"]
    return [f"llama-{build}-bin-ubuntu-x64.tar.gz"]


def _sums(build: str, files: list[str]) -> str:
    """Lignes « somme  fichier » pour sha256sum, d'après les sommes publiées (vide si indisponibles)."""
    from .util import get_json
    try:
        rel = get_json(f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{build}")
    except Exception:  # noqa: BLE001 - la vérification est un plus : l'installation continue sans
        return ""
    digests = {a["name"]: (a.get("digest") or "") for a in rel.get("assets") or []}
    return "\n".join(f"{digests[f].split(':', 1)[1]}  {f}" for f in files if digests.get(f, "").startswith("sha256:"))


def install_engine(build: str, cuda: str | None) -> dict:
    """Moteur Linux officiel de llama.cpp (CUDA, ou CPU si cuda est None) + bibliothèque OpenMP."""
    d = distro()
    if not d:
        raise RuntimeError("WSL n'est pas installé (wsl --install).")
    if not re.fullmatch(r"b\d+", build or ""):
        raise RuntimeError(f"Publication llama.cpp invalide : {build}")
    files = linux_files(build, cuda)
    sums = _sums(build, files)
    ok, out = bash(d, f"export BUILD={build}\nexport SUMS='{sums}'\n" + INSTALL, *files, timeout=1800)
    if "SEYDAM_BADSUM" in out:
        raise RuntimeError("Somme de contrôle incorrecte pour le moteur Linux téléchargé : archive supprimée, relance l'installation.")
    if not ok:
        raise RuntimeError(f"Installation du moteur dans WSL impossible : {out[-400:]}")
    m = re.search(r"^SEYDAM_BIN=(.+)$", out, re.M)
    if not m:
        raise RuntimeError(f"Moteur introuvable après installation dans WSL : {out[-300:]}")
    bin_dir = m[1].strip()
    ok, out = bash(d, f'cd "{bin_dir}" && LD_LIBRARY_PATH=. ./llama-server --version', timeout=60)
    if "libgomp" in out:  # bibliothèque OpenMP absente des images Ubuntu minimales
        bash(d, "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq libgomp1", timeout=900, root=True)
    return describe(d, bin_dir, build, cuda)


def describe(d: str, bin_dir: str, build: str, cuda: str | None) -> dict:
    ok, text = bash(d, f'cd "{bin_dir}" && LD_LIBRARY_PATH=. ./llama-server --help', timeout=60)
    if "--model" not in text:
        raise RuntimeError(f"llama-server ne démarre pas dans WSL : {text[-300:]}")
    flags = sorted(set(re.findall(r"(?<![\w-])--?[a-zA-Z][\w-]*", text)))
    _, dev = bash(d, f'cd "{bin_dir}" && LD_LIBRARY_PATH=. ./llama-server --list-devices', timeout=60)
    devices = [l.strip() for l in dev.splitlines() if re.match(r"^\s*\w+\d+:", l)]
    if cuda and not any(d.startswith("CUDA") for d in devices):
        raise RuntimeError("Le moteur WSL ne voit pas la carte graphique (runtime CUDA absent ou pilote NVIDIA trop ancien).")
    return {"dir": bin_dir, "binDir": bin_dir, "server": "wsl.exe", "build": build, "backend": "cuda" if cuda else "cpu", "cuda": cuda, "flags": flags,
            "flashTakesValue": bool(re.search(r"flash-attn[^\n]*(on\|off|auto)", text, re.I)), "devices": devices,
            "loadModes": parse_help(text), "wsl": {"distro": d, "bin": bin_dir}}


MODELS = "~/seydam-models"
SYNC = r'''set -e
mkdir -p ~/seydam-models
for src in "$@"; do
  dst=~/seydam-models/$(basename "$src")
  if [ ! -f "$dst" ] || [ "$(stat -c %s "$src")" != "$(stat -c %s "$dst")" ]; then cp "$src" "$dst.part" && mv "$dst.part" "$dst"; fi
done
echo "SEYDAM_MODELS=$HOME/seydam-models"
'''


def sync_models(engine: dict, paths: list[str]) -> str:
    """Copie (une fois) les modèles sur le disque Linux : lus via /mnt/c, ils chargent ~20× plus lentement
    et la génération perd la moitié de sa vitesse."""
    from .gguf import split_parts
    # modèle en plusieurs parties : toutes les parties, côte à côte (le moteur les retrouve par leur nom)
    paths = [str(x) for p in paths if p for x in (split_parts(p) if str(p).lower().endswith(".gguf") else [p])]
    paths = [p for p in paths if on_windows_drive(linux_path(p))]  # déjà sur le disque Linux : rien à copier
    if not paths:
        return ""
    ok, out = bash(engine["wsl"]["distro"], SYNC, *[linux_path(p) for p in paths], timeout=3600)
    if not ok:
        raise RuntimeError(f"Copie des modèles dans WSL impossible : {out[-300:]}")
    return re.search(r"^SEYDAM_MODELS=(.+)$", out, re.M)[1].strip()


REMOVE = r'''for f in "$@"; do
  case "$f" in
    /*) p="$f";;
    */*|..|.|"") continue;;
    *) p="$HOME/seydam-models/$f";;
  esac
  case "$p" in */../*|*/./*) continue;; "$HOME"/seydam-models/*|/root/seydam-models/*) ;; *) continue;; esac
  [ -e "$p" ] || [ -e "$p.part" ] || continue
  rm -f -- "$p" "$p.part" && echo "REMOVED=$p"
done
'''


def remove_models(d: str, names: list[str]) -> list[str]:
    """Supprime des fichiers de modèles côté Linux : un nom simple désigne la copie ~/seydam-models/<nom> ; un chemin
    absolu doit être dans ~/seydam-models. Tout autre chemin est ignoré (vérifié ici et dans le script)."""
    names = [n for n in names if n and "\\" not in n and n not in (".", "..") and "/../" not in n
             and ("/" not in n or (n.startswith("/") and linux_managed(n)))]
    if not names:
        return []
    ok, out = bash(d, REMOVE, *names, timeout=120)
    if not ok:
        raise RuntimeError(f"Suppression des copies dans WSL impossible : {out[-300:]}")
    return re.findall(r"^REMOVED=(.+)$", out, re.M)


def linux_managed(p: str) -> bool:
    """Vrai si le fichier est dans le dossier de modèles de Seydam côté Linux (~/seydam-models, sous-dossiers compris)."""
    return bool(re.match(r"^/(?:home/[^/]+|root)/seydam-models/", linux_path(p or "")))


def command(engine: dict, args: list[str], models_dir: str | None = None, env: dict | None = None) -> list[str]:
    """Ligne de commande Windows qui lance llama-server dans WSL avec des chemins convertis."""
    conv, out = {"--model", "--mmproj", "-m", "--lora", "--model-draft"}, []
    for i, a in enumerate(args):
        if i and args[i - 1] in conv:
            a = linux_path(a) if (not models_dir or not on_windows_drive(linux_path(a))) else models_dir + "/" + re.split(r"[\\/]", a)[-1]  # pas de « \ » dans une f-string : Python 3.11
        out.append(a)
    w = engine["wsl"]
    return ["wsl.exe", "-d", w["distro"], "--exec", "env",  # --exec : pas de shell intermédiaire qui réinterpréterait les arguments
            f"SEYDAM_BIN={w['bin']}", *(f"{k}={v}" for k, v in (env or {}).items()), "nice", "-n", "10", "bash", "-c", LAUNCHER, "llama-server", *out]


def blocked_on_windows(server: str) -> bool:
    """Vrai si Windows refuse d'exécuter le moteur (Smart App Control / politique de contrôle des applications)."""
    from .platforms import probe_exec
    return probe_exec(server)["blocked"]


def install_fallback(hw: dict | None, build: str | None = None) -> dict:
    """Moteur de secours dans WSL : CUDA si la carte NVIDIA est visible dans WSL, sinon CPU."""
    d = distro()
    if not d:
        raise RuntimeError("WSL n'est pas installé (wsl --install).")
    nvidia = any(g.get("vendor") == "nvidia" for g in (hw or {}).get("gpus") or [])
    cpu = not (nvidia and has_gpu(d))
    tag, cuda = resolve_linux_build(hw, build, cpu=cpu)
    return install_engine(tag, cuda)


NATIVE_RECHECK_DAYS = 7


def ensure_engine(state: dict) -> bool:
    """Choisit le moteur au lancement, sous Windows. Renvoie True si l'état a changé.
    - moteur natif refusé par Windows (Smart App Control…) → moteur Linux de WSL (sauf mode « native ») ;
    - moteur WSL de secours alors qu'un moteur natif est déjà installé → nouvel essai du natif (au plus une fois par
      semaine : chaque refus peut afficher une notification de Windows) ; s'il passe, retour au natif.
    Aucun réglage de sécurité n'est jamais modifié."""
    import time
    from .platforms import SIGNING_NOTE, block_message, probe_exec
    eng = state.get("engine") or {}
    mode = state.get("engineMode") or "auto"
    if sys.platform != "win32" or not eng:
        return False
    if eng.get("wsl"):
        native = state.get("engineWindows") or {}
        last = state.get("nativeProbe") or {}
        if mode != "auto" or eng.get("choice") == "wsl" or not native.get("server") or \
                time.time() - (last.get("t") or 0) < NATIVE_RECHECK_DAYS * 86400:
            return False
        from pathlib import Path
        if not Path(native["server"]).is_file():
            return False
        probe = probe_exec(native["server"])
        state["nativeProbe"] = {"t": time.time(), "blocked": probe["blocked"], "reason": probe.get("reason")}
        if probe["blocked"] or not probe["ok"]:
            return True  # date de l'essai enregistrée
        state["engineWsl"], state["engine"] = eng, {k: v for k, v in native.items() if k != "fallback"}
        return True
    if not eng.get("server") or eng.get("system"):
        return False
    probe = probe_exec(eng["server"])
    if not probe["blocked"]:
        return False
    if mode == "native" or not available():
        raise RuntimeError(block_message(probe) + (" Installe WSL (wsl --install) pour que Seydam AI fasse tourner le moteur "
                                                   "sous Linux. " if mode != "native" else " ") + SIGNING_NOTE)
    saved = state.get("engineWsl")
    try:
        new = describe(saved["wsl"]["distro"], saved["wsl"]["bin"], saved["build"], saved.get("cuda")) if saved else None
    except RuntimeError:
        new = None
    if not new:
        new = install_fallback(state.get("hardware"), eng.get("build") if eng.get("build") not in (None, "local") else None)
    new["fallback"] = {"reason": probe.get("reason"), "code": str(probe.get("code")),
                       "message": block_message(probe) + " Moteur Linux de WSL utilisé à la place. " + SIGNING_NOTE}
    state["engineWindows"], state["engine"], state["engineWsl"] = eng, new, new
    state["nativeProbe"] = {"t": time.time(), "blocked": True, "reason": probe.get("reason")}
    return True
