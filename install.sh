#!/usr/bin/env sh
# Seydam AI — installation macOS / Linux
#   ./install.sh [--no-setup] [options de « seydam setup »…]
# Étapes : Python 3.11+, environnement virtuel, dépendances, commande « seydam » dans le PATH, puis « seydam setup »
# (détection du matériel, moteur llama.cpp officiel : Metal, CUDA, Vulkan, ROCm ou CPU).
# Variables : SEYDAM_HOME (dossier des données), SEYDAM_BIN_DIR (dossier de la commande, ~/.local/bin par défaut),
#             SEYDAM_PYTHON (interpréteur à utiliser).
set -eu

here="$(cd "$(dirname "$0")" && pwd)"
os="$(uname -s)"
say() { printf '  %s\n' "$*"; }
die() { printf '\n  ✖ %s\n\n' "$*" >&2; exit 1; }

run_setup=1
if [ "${1:-}" = "--no-setup" ]; then run_setup=0; shift; fi

# ── Dossier des données : même règle que seydam/platforms.py (data_home) ──
if [ -n "${SEYDAM_HOME:-}" ]; then data="$SEYDAM_HOME"
elif [ -d "$HOME/.seydam-ai" ]; then data="$HOME/.seydam-ai"          # installation existante : jamais déplacée
elif [ "$os" = "Darwin" ]; then data="$HOME/Library/Application Support/seydam-ai"
else data="${XDG_DATA_HOME:-$HOME/.local/share}/seydam-ai"
fi
mkdir -p "$data"

# ── Python 3.11+ ──
py_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; }
py=""
for c in ${SEYDAM_PYTHON:-} python3.13 python3.12 python3.11 python3 python; do
  p="$(command -v "$c" 2>/dev/null || true)"
  if [ -n "$p" ] && py_ok "$p"; then py="$p"; break; fi
done
if [ -z "$py" ]; then
  if [ "$os" = "Darwin" ]; then hint="brew install python@3.12  (ou l'installeur de python.org)"
  elif command -v apt-get >/dev/null 2>&1; then hint="sudo apt install python3 python3-venv"
  elif command -v dnf >/dev/null 2>&1; then hint="sudo dnf install python3"
  elif command -v pacman >/dev/null 2>&1; then hint="sudo pacman -S python"
  elif command -v zypper >/dev/null 2>&1; then hint="sudo zypper install python311"
  else hint="installe Python 3.11 ou plus récent avec le gestionnaire de paquets du système"; fi
  die "Python 3.11+ est requis. Par exemple : $hint"
fi
say "Python : $py ($("$py" -c 'import platform; print(platform.python_version())'))"

# ── Environnement virtuel ──
venv="$data/venv"
if [ -x "$venv/bin/python" ] && ! "$venv/bin/python" -c 'import sys' >/dev/null 2>&1; then
  say "Environnement virtuel cassé (Python mis à jour ?) : recréé"; rm -rf "$venv"
fi
if [ ! -x "$venv/bin/python" ]; then
  log="$(mktemp)"
  if ! "$py" -m venv "$venv" >"$log" 2>&1; then
    err="$(cat "$log")"; rm -rf "$venv"
    case "$err" in
      *ensurepip*|*python3-venv*)
        # Debian/Ubuntu sans python3-venv : environnement sans pip, puis pip installé par l'amorce officielle de PyPA
        say "ensurepip absent : pip installé avec l'amorce officielle (bootstrap.pypa.io)"
        "$py" -m venv --without-pip "$venv" >"$log" 2>&1 || { rm -f "$log"; die "Le module venv de Python manque. Par exemple : sudo apt install python3-venv"; }
        gp="$(mktemp)"
        if command -v curl >/dev/null 2>&1; then curl -fsSL https://bootstrap.pypa.io/get-pip.py -o "$gp"
        elif command -v wget >/dev/null 2>&1; then wget -qO "$gp" https://bootstrap.pypa.io/get-pip.py
        else rm -rf "$venv" "$gp" "$log"; die "Le module venv de Python manque. Par exemple : sudo apt install python3-venv"; fi
        "$venv/bin/python" "$gp" --quiet >"$log" 2>&1 || { err="$(cat "$log")"; rm -rf "$venv" "$gp" "$log"; die "Installation de pip impossible : $err"; }
        rm -f "$gp" ;;
      *) rm -f "$log"; die "Création de l'environnement virtuel impossible : $err" ;;
    esac
  fi
  rm -f "$log"
fi
say "Dépendances Python (quelques minutes la première fois)…"
"$venv/bin/python" -m pip install --upgrade --quiet pip
"$venv/bin/python" -m pip install --quiet -r "$here/requirements.txt"

# ── Commande « seydam » ──
# chemins protégés pour une chaîne entre guillemets doubles (espaces, $, `, \ et " compris)
q() { printf '%s' "$1" | sed 's/[\\"$`]/\\&/g'; }
# (le lanceur vit dans le dossier des données : « seydam/ » est déjà le nom du paquet Python dans le dépôt)
mkdir -p "$data/bin"
launcher="$data/bin/seydam"
cat > "$launcher" <<EOS
#!/usr/bin/env sh
# Lanceur de Seydam AI (généré par install.sh)
SEYDAM_HOME="\${SEYDAM_HOME:-$(q "$data")}"
export SEYDAM_HOME
PYTHONPATH="$(q "$here")\${PYTHONPATH:+:\$PYTHONPATH}" exec "$(q "$venv/bin/python")" -m seydam "\$@"
EOS
chmod +x "$launcher"

bin="${SEYDAM_BIN_DIR:-$HOME/.local/bin}"
mkdir -p "$bin"
ln -sf "$launcher" "$bin/seydam"
case ":$PATH:" in
  *":$bin:"*) say "Commande « seydam » installée dans $bin" ;;
  *)
    shell_name="$(basename "${SHELL:-sh}")"
    line="export PATH=\"$(q "$bin"):\$PATH\"  # Seydam AI"
    case "$shell_name" in
      zsh) rcs="$HOME/.zshrc" ;;
      bash) if [ "$os" = "Darwin" ]; then rcs="$HOME/.bash_profile"; else rcs="$HOME/.bashrc"; fi ;;
      fish) rcs=""; mkdir -p "$HOME/.config/fish/conf.d"
            printf 'fish_add_path %s  # Seydam AI\n' "$bin" > "$HOME/.config/fish/conf.d/seydam.fish" ;;
      *) rcs="$HOME/.profile" ;;
    esac
    if [ -n "$rcs" ] && ! grep -qs '# Seydam AI' "$rcs"; then printf '\n%s\n' "$line" >> "$rcs"; fi
    say "Commande « seydam » installée dans $bin (ajouté au PATH : ouvre un nouveau terminal pour l'utiliser)"
    ;;
esac

if [ "$run_setup" = 1 ]; then
  SEYDAM_HOME="$data" PYTHONPATH="$here" "$venv/bin/python" -m seydam setup "$@"
else
  say "Installation terminée. Lance : seydam setup"
fi
