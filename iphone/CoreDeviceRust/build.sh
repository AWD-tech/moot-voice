#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

TOOLCHAIN_BIN="$(dirname "$(rustup which --toolchain 1.95.0 cargo)")"
export PATH="$TOOLCHAIN_BIN:$PATH"
export IPHONEOS_DEPLOYMENT_TARGET=18.0

echo "Using rustc: $(rustc --version)"
echo "Building libmoot_coredevice.a for aarch64-apple-ios..."
cargo build --release --target aarch64-apple-ios

echo "Building libmoot_coredevice.a for aarch64-apple-ios-sim..."
cargo build --release --target aarch64-apple-ios-sim

OUT="../../.build/MootCoreDevice.xcframework"
rm -rf "$OUT"
xcodebuild -create-xcframework \
  -library target/aarch64-apple-ios/release/libmoot_coredevice.a -headers include \
  -library target/aarch64-apple-ios-sim/release/libmoot_coredevice.a -headers include \
  -output "$OUT"

echo "Built $OUT"
