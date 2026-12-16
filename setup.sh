#!/bin/bash
# Install from source. Grant permissions only after the final app is in place.
set -euo pipefail
cd "$(dirname "$0")"
fail() { echo "$*" >&2; exit 1; }
[[ "$(uname -sm)" = "Darwin arm64" && "$(sw_vers -productVersion | cut -d. -f1)" -ge 26 ]] || fail "Requires Apple silicon and macOS 26 or later."
xcrun --find swiftc >/dev/null || fail "Install the Xcode command line tools with xcode-select --install."
command -v uv >/dev/null || fail "Install uv first. With Homebrew, run brew install uv."
stage=false
woof=""
if [[ ${1:-} = --accept-woof-license ]]; then woof="$1"; shift; fi
case "${1:-}" in
  --stage)
    [[ $# = 2 && "$2" = /* && ! -e "$2" ]] || fail "Use --stage with a new absolute directory."
    stage=true; root="$2"; apps="$root/Applications"; mkdir -p "$apps" ;;
  "")
    apps=/Applications
    if [[ ! -w "$apps" ]]; then apps="$HOME/Applications"; mkdir -p "$apps"; fi
    root="$HOME"
    if pgrep -x Moot >/dev/null; then fail "Quit Moot before updating. Your current session was left open."; fi
    for existing in /Applications/Moot.app "$HOME/Applications/Moot.app"; do
      [[ ! -e "$existing" || "$existing" = "$apps/Moot.app" ]] || fail "Another Moot exists in $existing. Keep a single copy to avoid permission conflicts."
    done ;;
  *) fail "Usage: bash setup.sh [--accept-woof-license] [--stage /new/absolute/path]" ;;
esac
app="$apps/Moot.app"
dir="$root/Library/Application Support/MootVoice"
if [[ -e "$app" || -L "$app" ]]; then
  [[ ! -L "$app" && "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist")" = local.moot.voice ]] || fail "Another application already owns $app."
fi
mkdir -p .build
reuse=false
# Preserve a previously chosen offline voice package across updates.
if [[ -d "$app/Contents/Resources/Woof" ]]; then woof=--accept-woof-license; fi
if [[ -f "$app/Contents/Resources/sources.sha256" && ( -z "$woof" || -d "$app/Contents/Resources/Woof" ) ]] && codesign --verify --deep --strict "$app" &&
   shasum -a 256 app/*.swift app/Info.plist app/Moot.icns licenses/Cuelume.txt scripts/build.sh scripts/woof.sh | cmp -s - "$app/Contents/Resources/sources.sha256"; then
  reuse=true
else
  bash scripts/build.sh ${woof:+"$woof"}
fi
umask 077
mkdir -p "$dir/empty"
uv venv --allow-existing --python 3.13 "$dir/venv"
uv pip sync --python "$dir/venv/bin/python" --require-hashes requirements.lock
verified() { [[ -f "$1" && "$(shasum -a 256 "$1" | cut -d' ' -f1)" = "$2" ]]; }
fetch() {
  local file="$1" expected="$2" url="$3"
  if verified "$dir/$file" "$expected"; then return; fi
  if ! verified ".build/$file" "$expected"; then
    curl --fail --location --show-error --retry 3 --connect-timeout 20 --max-time 900 \
      "$url" -o ".build/$file.part"
    verified ".build/$file.part" "$expected" || fail "Checksum mismatch for $file."
    mv ".build/$file.part" ".build/$file"
  fi
  install -m600 ".build/$file" "$dir/$file"
}
fetch tiny.bin c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en-q5_1.bin
fetch base.bin 4baf70dd0d7c4247ba2b81fafd9c01005ac77c2f9ef064e00dcf195d0e2fdd2f https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en-q5_1.bin
fetch speech.onnx f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31 https://raw.githubusercontent.com/snakers4/silero-vad/446da2ad95fc90d67a3b12e12ea3f5410b9b3ec4/src/silero_vad/data/silero_vad.onnx
"$dir/venv/bin/python" -Es -m compileall -q worker
for src in worker/*.py; do
  file="$dir/${src##*/}"
  install -m600 "$src" "$file.next"
  mv -f "$file.next" "$file"
done
(cd "$dir" && venv/bin/python -Es -c 'import engine, quick, screen_reader, Vision, pywhispercpp.model')
if ! $reuse; then
  tmp="$(mktemp -d "$apps/.moot.XXXXXX")"
  ditto .build/Moot.app "$tmp/Moot.app"
  codesign --verify --deep --strict "$tmp/Moot.app"
  if [[ -e "$app" ]]; then mv "$app" "$tmp/previous.app"; fi
  if ! mv "$tmp/Moot.app" "$app"; then
    if [[ -d "$tmp/previous.app" ]]; then mv "$tmp/previous.app" "$app"; fi
    fail 'Could not place the new application.'
  fi
  if [[ -d "$tmp/previous.app" ]]; then
    mkdir -p "$dir/backups"
    mv "$tmp/previous.app" "$dir/backups/Moot-$(date +%s).app"
  fi
  rmdir "$tmp"
fi
codesign --verify --deep --strict "$app"
echo "Ready at $app"
if ! $stage; then open "$app"; fi
