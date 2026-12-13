#!/bin/bash
set -euo pipefail

if [[ $# != 2 ]]; then
    echo 'Usage: build-cli.sh <built Personal Messages.app> <output tar.gz>' >&2
    exit 2
fi

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
app="$1"
archive="$2"
/usr/bin/codesign --verify --deep --strict "$app"
if [[ -e "$archive" ]]; then
    echo "Choose an output path without an existing archive." >&2
    exit 1
fi

work_dir=$(mktemp -d "${TMPDIR:-/tmp}/whatsapp-cli.XXXXXXXX")
trap 'rm -rf -- "$work_dir"' EXIT
payload="$work_dir/personal-messages-cli"
resources="$app/Contents/Resources"
mkdir "$payload"
for component in python whatsapp-bridge LICENSE; do
    /usr/bin/ditto --norsrc --noextattr --qtn "$resources/$component" "$payload/$component"
done
mkdir -p "$payload/.agents/plugins" "$payload/plugins" "$payload/whatsapp-mcp-server"
cp "$root/.agents/plugins/marketplace.json" "$payload/.agents/plugins/"
/usr/bin/ditto --norsrc --noextattr --qtn "$root/plugins/whatsapp-bridge" "$payload/plugins/whatsapp-bridge"
cp "$root/whatsapp-mcp-server/"{main,whatsapp,audio,imessage}.py "$payload/whatsapp-mcp-server/"
"$root/macos/bundle-imsg.sh" "$payload/whatsapp-mcp-server/imsg-runtime"
cp "$root/Start WhatsApp.command" "$payload/"
/bin/bash -n "$payload/Start WhatsApp.command"
"$payload/python/bin/python3" -B -c 'import mcp, requests, sqlite3, ssl'

COPYFILE_DISABLE=1 /usr/bin/tar -czf "$work_dir/release.tar.gz" -C "$work_dir" personal-messages-cli
/usr/bin/tar -tzf "$work_dir/release.tar.gz" | awk '/(^|\/)(__MACOSX|\._[^\/]*|store|messages\.db|whatsapp\.db)(\/|$)/ { bad=1 } END { exit bad }'
mv "$work_dir/release.tar.gz" "$archive"
/usr/bin/shasum -a 256 "$archive"
