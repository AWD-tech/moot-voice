#!/bin/bash
# Compile a local app bundle and run protocol tests. Never launch the GUI.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .build
app=".build/Moot Mac Peer.app"
target="$(uname -m)-apple-macos14.0"
swift=(xcrun --sdk macosx swiftc -swift-version 5 -target "$target")

"${swift[@]}" ../Pairing/PairingSession.swift Tests/PairingTests.swift -o .build/PairingTests
.build/PairingTests

plutil -lint Info.plist MootMacPeer.entitlements
mkdir -p "$app/Contents/MacOS"
cp Info.plist "$app/Contents/Info.plist"
"${swift[@]}" -O ../Pairing/*.swift MootMacPeer.swift -o "$app/Contents/MacOS/MootMacPeer"
codesign --force --sign - --timestamp=none --entitlements MootMacPeer.entitlements "$app"
codesign --verify --strict "$app"
printf 'Built %s/%s\n' "$PWD" "$app"
