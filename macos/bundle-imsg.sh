#!/bin/bash
set -euo pipefail

output=$1
version=v0.22.0
sha256=45dd38290a956e208cb5a4031fca172c550297a29d9704179e00f2263a5211bb
scratch=$(mktemp -d "${TMPDIR:-/tmp}/bridge-imsg.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
base_url="https://github.com/openclaw/imsg/releases/download/$version"
curl -fsSL --retry 2 "$base_url/imsg-macos.zip" -o "$scratch/imsg.zip"
printf '%s  %s\n' "$sha256" "$scratch/imsg.zip" | /usr/bin/shasum -a 256 -c
/usr/bin/ditto -x -k "$scratch/imsg.zip" "$scratch/archive"
/usr/bin/codesign --verify --strict "$scratch/archive/imsg"
mkdir -p "$output"
cp "$scratch/archive/imsg" "$output/"
for bundle in "$scratch/archive/"*.bundle; do
    /usr/bin/ditto "$bundle" "$output/$(basename "$bundle")"
done
curl -fsSL --retry 2 "https://raw.githubusercontent.com/openclaw/imsg/$version/LICENSE" -o "$output/LICENSE"
/usr/bin/codesign --verify --strict "$output/imsg"
