#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build
tmp="$(mktemp -d .build/native.XXXXXX)"
trap 'rm -rf "$tmp"' EXIT
app="$tmp/Moot.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
swiftc -swift-version 5 -O app/*.swift -o "$app/Contents/MacOS/Moot"
install -m644 app/Moot.icns "$app/Contents/Resources"
install -m644 app/Info.plist "$app/Contents"
shasum -a 256 app/*.swift app/Info.plist app/Moot.icns scripts/build.sh >"$app/Contents/Resources/sources.sha256"
codesign --sign - --force "$app"
codesign --verify --strict --deep "$app"
if [[ -e .build/Moot.app ]]; then mv .build/Moot.app "$tmp/previous.app"; fi
mv "$app" .build/Moot.app
