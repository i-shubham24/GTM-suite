# Shared helpers for start scripts. Sourced, not executed.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"

ensure_env() {
  [ -f "$ROOT/.env" ] || { cp "$ROOT/.env.example" "$ROOT/.env"; echo "Created .env from .env.example (mock mode)"; }
}

ensure_venv() {
  if [ ! -x "$PY" ]; then
    echo "Creating Python venv..."
    python3 -m venv "$ROOT/.venv"
    "$PY" -m pip install -q -e "$ROOT[dev]"
  fi
}
