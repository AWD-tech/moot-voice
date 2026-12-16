#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# = 0 || ( $# = 1 && "$1" = --accept-woof-license ) ]] || { echo "Usage: bash scripts/build.sh [--accept-woof-license]" >&2; exit 2; }
mkdir -p .build
tmp="$(mktemp -d .build/native.XXXXXX)"
trap 'rm -rf "$tmp"' EXIT
app="$tmp/Moot.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
swiftc -swift-version 5 -O app/*.swift -o "$app/Contents/MacOS/Moot"
install -m644 licenses/Cuelume.txt app/Moot.icns "$app/Contents/Resources"
install -m644 app/Info.plist "$app/Contents"
if [[ $# = 1 ]]; then
    bash scripts/woof.sh "$1" --bundle "$app/Contents/Resources/Woof"
    chmod -R a+rX "$app/Contents/Resources/Woof"
fi
shasum -a 256 app/*.swift app/Info.plist app/Moot.icns licenses/Cuelume.txt scripts/build.sh scripts/woof.sh >"$app/Contents/Resources/sources.sha256"
codesign --sign - --force "$app"
codesign --verify --strict --deep "$app"
if [[ -e .build/Moot.app ]]; then mv .build/Moot.app "$tmp/previous.app"; fi
mv "$app" .build/Moot.app
