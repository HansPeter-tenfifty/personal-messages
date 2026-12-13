#!/bin/bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
destination="${1:-$root/dist}"
mkdir -p "$destination"
staging=$(mktemp -d "${TMPDIR:-/tmp}/whatsapp-claude.XXXXXXXX")
trap 'rm -rf -- "$staging"' EXIT
cp "$root/claude/manifest.json" "$root/claude/server.cjs" "$root/LICENSE" "$staging/"
npx --yes @anthropic-ai/mcpb@2.1.2 pack "$staging" "$destination/Personal-Messages.mcpb"
