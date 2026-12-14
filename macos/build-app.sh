#!/bin/bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
destination="${1:-$root/dist}"
mkdir -p "$destination"
destination=$(cd "$destination" && pwd -P)
app="$destination/Personal Messages.app"
arch=$(/usr/bin/uname -m)
case "$arch" in
    arm64) archive="$destination/Personal-Messages-macOS-Apple-Silicon.zip" ;;
    x86_64) archive="$destination/Personal-Messages-macOS-Intel.zip" ;;
    *) echo "Unsupported Mac architecture: $arch" >&2; exit 1 ;;
esac
signing_identity="${WHATSAPP_MAC_SIGN_IDENTITY:--}"
notary_profile="${WHATSAPP_MAC_NOTARY_PROFILE:-}"
if [[ -e "$app" || -e "$archive" ]]; then
    echo "Choose an output folder without an existing app or release ZIP." >&2
    exit 1
fi
if [[ "$signing_identity" != - && -z "$notary_profile" || "$signing_identity" == - && -n "$notary_profile" ]]; then
    echo 'Set both WHATSAPP_MAC_SIGN_IDENTITY and WHATSAPP_MAC_NOTARY_PROFILE for a notarized build.' >&2
    exit 1
fi

build_dir=$(mktemp -d "${TMPDIR:-/tmp}/whatsapp-app.XXXXXXXX")
trap 'rm -rf -- "$build_dir"' EXIT
staged_app="$build_dir/Personal Messages.app"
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
cp "$root/whatsapp-mcp-server/"{main,whatsapp,audio,imessage}.py "$resources/whatsapp-mcp-server/"
"$root/macos/bundle-imsg.sh" "$resources/whatsapp-mcp-server/imsg-runtime"
cp "$root/Start WhatsApp.command" "$root/LICENSE" "$resources/"
mkdir -p "$resources/.agents/plugins" "$resources/plugins/whatsapp-bridge"
cp "$root/.agents/plugins/marketplace.json" "$resources/.agents/plugins/"
cp "$root/plugins/whatsapp-bridge/"{plugin.json,mcp.json,start-mcp.sh} "$resources/plugins/whatsapp-bridge/"

(
    cd "$root/whatsapp-bridge"
    MACOSX_DEPLOYMENT_TARGET=13.0 GOMAXPROCS=2 go build -p 2 -trimpath \
        -o "$resources/whatsapp-bridge/whatsapp-bridge" .
)

/usr/bin/swiftc -j 2 -target "$arch-apple-macosx13.0" -parse-as-library \
    "$root/macos/WhatsAppBridge.swift" -o "$staged_app/Contents/MacOS/WhatsAppBridge"
cat > "$staged_app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleExecutable</key><string>WhatsAppBridge</string>
  <key>CFBundleIdentifier</key><string>com.tenfifty.whatsapp-bridge</string>
  <key>CFBundleName</key><string>Personal Messages</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.1.12</string>
  <key>CFBundleVersion</key><string>13</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
/usr/bin/plutil -lint "$staged_app/Contents/Info.plist"
if [[ "$signing_identity" == - ]]; then
    /usr/bin/codesign --force --sign - "$staged_app"
else
    while IFS= read -r -d '' binary; do
        if [[ $(/usr/bin/file -b "$binary") == Mach-O* ]]; then
            /usr/bin/codesign --force --options runtime --timestamp --sign "$signing_identity" "$binary"
        fi
    done < <(/usr/bin/find "$resources" -type f \( -perm -111 -o -name '*.dylib' -o -name '*.so' \) -print0)
    /usr/bin/codesign --force --options runtime --timestamp --sign "$signing_identity" "$staged_app"
    /usr/bin/ditto -c -k --norsrc --noextattr --qtn --keepParent "$staged_app" "$build_dir/notarization.zip"
    /usr/bin/xcrun notarytool submit "$build_dir/notarization.zip" --keychain-profile "$notary_profile" --wait
    /usr/bin/xcrun stapler staple "$staged_app"
fi
/usr/bin/codesign --verify --deep --strict "$staged_app"

# Keep metadata sidecars out of the signed app during Finder extraction.
release_zip="$build_dir/release.zip"
/usr/bin/ditto -c -k --norsrc --noextattr --qtn --keepParent "$staged_app" "$release_zip"
/usr/bin/unzip -Z1 "$release_zip" | awk '/(^|\/)(__MACOSX|\._[^\/]*)(\/|$)/ { bad=1 } END { exit bad }'
expanded="$build_dir/expanded"
mkdir "$expanded"
/usr/bin/unzip -q "$release_zip" -d "$expanded"
/usr/bin/codesign --verify --deep --strict "$expanded/Personal Messages.app"
if [[ -n "$notary_profile" ]]; then
    /usr/bin/xcrun stapler validate "$expanded/Personal Messages.app"
    /usr/sbin/spctl --assess --type execute "$expanded/Personal Messages.app"
fi

mv "$staged_app" "$app"
mv "$release_zip" "$archive"
printf '%s\n' "$app" "$archive"
