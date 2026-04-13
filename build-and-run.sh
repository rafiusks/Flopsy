#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

BIN="./src-tauri/target/debug/flopsy"
INSTALL_PATH="/Applications/Flopsy.app"
CONTENTS="$INSTALL_PATH/Contents"
MACOS_DIR="$CONTENTS/MacOS"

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
# Kill any running instance first
pkill -f "Flopsy.app/Contents/MacOS/flopsy" 2>/dev/null || true
sleep 0.5

rm -rf "$INSTALL_PATH"
mkdir -p "$MACOS_DIR" "$CONTENTS/Resources"

# Copy the fresh binary
cp "$BIN" "$MACOS_DIR/flopsy"

# Create Info.plist
cat > "$CONTENTS/Info.plist" << 'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleExecutable</key>
  <string>flopsy</string>
  <key>CFBundleIdentifier</key>
  <string>com.flopsy.app</string>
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
