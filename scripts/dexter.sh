#!/bin/bash
# Optional Dexter-1 visual fallback. No global MCP config is changed.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
dir="$HOME/Library/Application Support/MootVoice"
base="$dir/dexter"
rev=ea80ceb79aeb5815b3e1f7d556d64b18dbd65609
model=145b45ae6225c1623f0da38c93705b7cb0a6a4c6
digest=c9d26f306ee454327d4b07efb5ba13d9e158a0bc16bb0edf251630dcc7153c62
[[ -x "$dir/venv/bin/python" ]] || { echo "Run bash setup.sh first."; exit 1; }
for target in "$dir/control-mcp" "$base"; do
  [[ ! -e "$target" && ! -L "$target" ]] || { echo "Already exists at $target"; exit 1; }
done
command -v uv >/dev/null
tmp=$(mktemp -d "$dir/.dexter.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
curl --fail --location --show-error --retry 3 --connect-timeout 30 --max-time 900 \
    "https://codeload.github.com/Steelman-Labs/dexter/tar.gz/$rev" -o "$tmp/source.tar.gz"
[[ $(shasum -a 256 "$tmp/source.tar.gz" | cut -d' ' -f1) == "$digest" ]] || {
  echo "Dexter source checksum mismatch." >&2
  exit 1
}
tar -xzf "$tmp/source.tar.gz" -C "$tmp"
"$dir/venv/bin/python" -Es scripts/dexter_patch.py "$tmp/dexter-$rev" "$model"
# Virtual environments contain absolute paths, so build them in place.
mv "$tmp/dexter-$rev" "$base"
trap 'rm -rf "$tmp" "$base"' EXIT
cp scripts/dexter.py "$base/moot_entry.py"
uv sync --project "$base" --package dexter-mcp --frozen --no-dev --python 3.13
uv sync --project "$base/src/server" --frozen --no-dev --python 3.13
"$base/src/server/.venv/bin/python" -Is -c \
    'import sys; from huggingface_hub import snapshot_download; snapshot_download("SteelmanLabs/Dexter-1-0.8B", revision=sys.argv[1])' "$model"
cat >"$tmp/launch" <<'SH'
#!/bin/sh
set -eu
umask 077
base="$(dirname "$0")/dexter"
exec "$base/.venv/bin/python" -Is "$base/moot_entry.py"
SH
chmod 700 "$tmp/launch"
ln "$tmp/launch" "$dir/control-mcp"
trap 'rm -rf "$tmp"' EXIT
echo "Dexter-1 is ready. Moot starts it on demand."
