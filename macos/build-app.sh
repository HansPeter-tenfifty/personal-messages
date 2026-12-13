#!/bin/bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
destination="${1:-$root/dist}"
mkdir -p "$destination"
destination=$(cd "$destination" && pwd -P)
app="$destination/WhatsApp Bridge.app"
if [[ -e "$app" ]]; then
    echo "Choose an output folder without an existing WhatsApp Bridge.app." >&2
    exit 1
fi

build_dir=$(mktemp -d "${TMPDIR:-/tmp}/whatsapp-app.XXXXXXXX")
trap 'rm -rf -- "$build_dir"' EXIT
staged_app="$build_dir/WhatsApp Bridge.app"
resources="$staged_app/Contents/Resources"
mkdir -p "$staged_app/Contents/MacOS" "$resources/whatsapp-bridge" "$resources/whatsapp-mcp-server"

python=$(uv python find --managed-python 3.11)
python_dir=$(cd "$(dirname "$python")/.." && pwd -P)
/usr/bin/ditto "$python_dir" "$resources/python"
(
    cd "$root/whatsapp-mcp-server"
    uv export --locked --no-dev --no-emit-project > "$build_dir/requirements.txt"
    uv pip install --python "$python" --require-hashes --no-deps --link-mode copy \
        --target "$resources/python/lib/python3.11/site-packages" -r "$build_dir/requirements.txt"
)
cp "$root/whatsapp-mcp-server/"{main,whatsapp,audio}.py "$resources/whatsapp-mcp-server/"
cp "$root/Start WhatsApp.command" "$root/LICENSE" "$resources/"
mkdir -p "$resources/.agents/plugins" "$resources/plugins/whatsapp-bridge"
cp "$root/.agents/plugins/marketplace.json" "$resources/.agents/plugins/"
cp "$root/plugins/whatsapp-bridge/"{plugin.json,mcp.json,start-mcp.sh} "$resources/plugins/whatsapp-bridge/"

(
    cd "$root/whatsapp-bridge"
    MACOSX_DEPLOYMENT_TARGET=13.0 GOMAXPROCS=2 go build -p 2 -trimpath \
        -o "$resources/whatsapp-bridge/whatsapp-bridge" .
)

arch=$(/usr/bin/uname -m)
/usr/bin/swiftc -j 2 -target "$arch-apple-macosx13.0" -parse-as-library \
    "$root/macos/WhatsAppBridge.swift" -o "$staged_app/Contents/MacOS/WhatsAppBridge"
cat > "$staged_app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleExecutable</key><string>WhatsAppBridge</string>
  <key>CFBundleIdentifier</key><string>com.tenfifty.whatsapp-bridge</string>
  <key>CFBundleName</key><string>WhatsApp Bridge</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1.1</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
/usr/bin/plutil -lint "$staged_app/Contents/Info.plist"
/usr/bin/codesign --force --sign - "$staged_app"
/usr/bin/codesign --verify --strict "$staged_app"
mv "$staged_app" "$app"
printf '%s\n' "$app"
