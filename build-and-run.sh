#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

BIN="./src-tauri/target/debug/flopsy"
INSTALL_PATH="/Applications/Flopsy.app"
CONTENTS="$INSTALL_PATH/Contents"
MACOS_DIR="$CONTENTS/MacOS"
APP_IDENTIFIER="com.flopsy.desktop"
BACKEND_BIN="./backend/.venv/bin/flopsy-backend"
RESOURCE_BACKEND_DIR="$CONTENTS/Resources/backend"
PYTHON_BIN="${PYTHON_BIN:-/opt/homebrew/opt/python@3.12/libexec/bin/python3}"
BACKEND_EXTRAS=""

if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || true)"
fi

if [[ -z "$PYTHON_BIN" || ! -x "$PYTHON_BIN" ]]; then
  echo "[build-and-run] python3 not found. Install Python 3.12 or set PYTHON_BIN." >&2
  exit 1
fi

if [[ ! -d node_modules ]]; then
  echo "==> Installing frontend dependencies (npm ci)..."
  npm ci
fi

if [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]]; then
  BACKEND_EXTRAS="[mlx]"
fi

if [[ ! -x "$BACKEND_BIN" ]]; then
  echo "==> Setting up Python backend venv with $("$PYTHON_BIN" --version)..."
  "$PYTHON_BIN" -m venv backend/.venv
  backend/.venv/bin/python -m pip install --upgrade pip
  backend/.venv/bin/python -m pip install -e "./backend${BACKEND_EXTRAS}"
elif [[ "$BACKEND_EXTRAS" == "[mlx]" ]] && ! backend/.venv/bin/python -c 'import mflux' >/dev/null 2>&1; then
  echo "==> Installing Apple Silicon backend extras (mflux)..."
  backend/.venv/bin/python -m pip install -e "./backend${BACKEND_EXTRAS}"
fi

echo "==> Building Flopsy (tauri build --debug --features dev-mcp)..."
# tauri build --debug runs `npm run build` + cargo build, sets the env vars
# that make the binary use frontendDist instead of the :1420 dev server,
# so the resulting $BIN runs standalone. Plain `cargo build` produces a
# dev-mode binary that still expects Vite at :1420.
#
# --features dev-mcp enables the tauri-plugin-mcp-bridge plugin so smoke
# tests can drive the app via Tauri MCP (debug builds only).
npm run tauri build -- --debug --no-bundle --features dev-mcp

if [[ ! -x "$BIN" ]]; then
  echo "[build-and-run] binary not found at $BIN" >&2
  exit 1
fi

echo "==> Packaging into $INSTALL_PATH..."
# Kill any running instance first. `pkill` does not give Tauri a graceful
# shutdown path, so clean up the sidecar explicitly as well.
pkill -f "Flopsy.app/Contents/MacOS/flopsy" 2>/dev/null || true
pkill -f "$(pwd)/backend/.venv/bin/flopsy-backend" 2>/dev/null || true
pkill -f "$(pwd)/src-tauri/../backend/.venv/bin/flopsy-backend" 2>/dev/null || true
sleep 0.5

rm -rf "$INSTALL_PATH"
mkdir -p "$MACOS_DIR" "$CONTENTS/Resources"

# Copy the fresh binary
cp "$BIN" "$MACOS_DIR/flopsy"

# Debug app bundles use the same resource-sidecar contract as release
# bundles, but point at the local development venv to avoid copying a large
# Python environment on every smoke run.
mkdir -p "$RESOURCE_BACKEND_DIR"
BACKEND_BIN_ABS="$(cd "$(dirname "$BACKEND_BIN")" && pwd)/$(basename "$BACKEND_BIN")"
cat > "$RESOURCE_BACKEND_DIR/flopsy-backend" <<SH
#!/bin/sh
exec "$BACKEND_BIN_ABS" "\$@"
SH
chmod +x "$RESOURCE_BACKEND_DIR/flopsy-backend"

# Create Info.plist
cat > "$CONTENTS/Info.plist" << PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key>
  <string>flopsy</string>
  <key>CFBundleIdentifier</key>
  <string>$APP_IDENTIFIER</string>
  <key>CFBundleName</key>
  <string>Flopsy</string>
  <key>CFBundleDisplayName</key>
  <string>Flopsy</string>
  <key>CFBundleVersion</key>
  <string>0.1.0</string>
  <key>CFBundleShortVersionString</key>
  <string>0.1.0</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>NSHighResolutionCapable</key>
  <true/>
</dict>
</plist>
PLIST

# Copy icon if it exists
ICON_SRC="./src-tauri/icons/icon.icns"
if [[ -f "$ICON_SRC" ]]; then
  cp "$ICON_SRC" "$CONTENTS/Resources/icon.icns"
  # Add icon reference to plist
  /usr/libexec/PlistBuddy -c "Add :CFBundleIconFile string icon" "$CONTENTS/Info.plist" 2>/dev/null || true
fi

echo "==> Launching Flopsy..."
open "$INSTALL_PATH"
