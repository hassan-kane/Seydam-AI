#!/usr/bin/env sh
# Seydam AI — installation Linux / macOS
set -e
here="$(cd "$(dirname "$0")" && pwd)"
py="$(command -v python3 || command -v python || true)"
[ -n "$py" ] && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11+ est requis (ex. : sudo apt install python3 python3-venv / brew install python)"; exit 1; }
[ -x "$HOME/.seydam-ai/venv/bin/python" ] || "$py" -m venv "$HOME/.seydam-ai/venv"
"$HOME/.seydam-ai/venv/bin/python" -m pip install --upgrade --quiet pip
"$HOME/.seydam-ai/venv/bin/python" -m pip install --quiet -r "$here/requirements.txt"
cat > "$here/seydam" <<EOS
#!/usr/bin/env sh
PYTHONPATH="$here" exec "$HOME/.seydam-ai/venv/bin/python" -m seydam "\$@"
EOS
chmod +x "$here/seydam"
PYTHONPATH="$here" "$HOME/.seydam-ai/venv/bin/python" -m seydam setup "$@"
