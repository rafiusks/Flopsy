#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

OUT_DIR="${FLOPSY_BACKEND_RESOURCE_DIR:-src-tauri/resources/backend}"
PY_ENV_DIR="$OUT_DIR/python"
PYTHON_BIN="${PYTHON_BIN:-/opt/homebrew/opt/python@3.12/libexec/bin/python3}"
BACKEND_EXTRAS="${FLOPSY_BACKEND_EXTRAS:-}"

if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || true)"
fi

if [[ -z "$PYTHON_BIN" || ! -x "$PYTHON_BIN" ]]; then
  echo "[package-backend] python3 not found. Install Python 3.12 or set PYTHON_BIN." >&2
  exit 1
fi

if [[ -z "$BACKEND_EXTRAS" && "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]]; then
  BACKEND_EXTRAS="[mlx]"
fi

echo "==> Packaging backend sidecar into $OUT_DIR"
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
: > "$OUT_DIR/.gitkeep"

if [[ "${FLOPSY_BACKEND_SKIP_INSTALL:-0}" == "1" ]]; then
  mkdir -p "$PY_ENV_DIR/bin"
  cat > "$PY_ENV_DIR/bin/flopsy-backend" <<'SH'
#!/bin/sh
exit 0
SH
  chmod +x "$PY_ENV_DIR/bin/flopsy-backend"
else
  "$PYTHON_BIN" -m venv "$PY_ENV_DIR"
  "$PY_ENV_DIR/bin/python" -m pip install --upgrade pip
  "$PY_ENV_DIR/bin/python" -m pip install "./backend${BACKEND_EXTRAS}"
fi

cat > "$OUT_DIR/flopsy-backend" <<'SH'
#!/bin/sh
set -eu
SELF_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$SELF_DIR/python/bin/flopsy-backend" "$@"
SH
chmod +x "$OUT_DIR/flopsy-backend"

echo "==> Backend sidecar ready: $OUT_DIR/flopsy-backend"
