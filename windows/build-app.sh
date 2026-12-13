#!/bin/bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
destination="${1:-$root/dist}"
mkdir -p "$destination"
destination=$(cd "$destination" && pwd -P)
archive="$destination/Personal-Messages-Windows-x64.zip"
if [[ -e "$archive" ]]; then
    echo "Choose an output folder without an existing Windows ZIP." >&2
    exit 1
fi

build_dir=$(mktemp -d "${TMPDIR:-/tmp}/whatsapp-windows.XXXXXXXX")
trap 'rm -rf -- "$build_dir"' EXIT
package="$build_dir/Personal Messages"
mkdir -p "$package/whatsapp-mcp-server"

python_archive='cpython-3.11.18%2B20261211-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
python_sha256=75454ad2bff6ccd362b42fef35fce26edcd49716d8df47fb68ef0161c579da91
curl -fLSs --max-time 120 \
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261211/$python_archive" \
    -o "$build_dir/python.tar.gz"
printf '%s  %s\n' "$python_sha256" "$build_dir/python.tar.gz" | shasum -a 256 -c -
tar -xzf "$build_dir/python.tar.gz" -C "$package"
test -f "$package/python/python.exe"

(
    cd "$root/whatsapp-mcp-server"
    uv export --locked --no-dev --no-emit-project > "$build_dir/requirements.txt"
    uv pip install --python-version 3.11 --python-platform x86_64-pc-windows-msvc \
        --require-hashes --no-deps --only-binary :all: --link-mode copy \
        --target "$package/python/Lib/site-packages" -r "$build_dir/requirements.txt"
)
cp "$root/whatsapp-mcp-server/"{main,whatsapp,audio,imessage}.py "$package/whatsapp-mcp-server/"
cp "$root/LICENSE" "$package/"

(
    cd "$root/whatsapp-bridge"
    export GOOS=windows GOARCH=amd64 CGO_ENABLED=0 GOMAXPROCS=2
    go build -p 2 -trimpath -ldflags '-H windowsgui' -o "$package/whatsapp-bridge.exe" .
    go build -p 2 -trimpath -ldflags '-H windowsgui' -o "$package/Personal Messages.exe" ./cmd/windows-setup
)

(cd "$build_dir" && zip -qr "$build_dir/windows.zip" 'Personal Messages')
unzip -tq "$build_dir/windows.zip"
mv "$build_dir/windows.zip" "$archive"
printf '%s\n' "$archive"
