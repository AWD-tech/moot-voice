#!/bin/bash
# Download the separately licensed runtime only after explicit opt-in.
set -euo pipefail
umask 077
dir="$HOME/Library/Application Support/MootVoice"
rev=be702960539777fc3f698e54335276a8391b00f9
if [[ ${1:-} != --accept-woof-license || ( $# != 1 && ( $# != 3 || ${2:-} != --bundle ) ) ]]; then
    echo "Voice by Underdog Woof · https://underdog.ai"
    echo "Review the noncommercial license before installation."
    echo "https://huggingface.co/LoyalAI/Underdog-Woof/blob/$rev/LICENSE"
    echo "If you accept, run bash scripts/woof.sh --accept-woof-license"
    exit 2
fi
if [[ $# == 3 ]]; then
    dir="$(dirname "$3")"
    dest="$3"
else
    [[ -f "$dir/woof_speech.py" ]] || { echo "Run bash setup.sh first."; exit 1; }
    dest="$dir/woof"
fi
[[ ! -e "$dest" && ! -L "$dest" ]] || { echo "Woof is already installed."; exit 1; }
tmp=$(mktemp -d "$dir/.woof.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/underdog_woof"
while read -r digest file; do
    if [[ -f ".build/woof/$file" && "$(shasum -a 256 ".build/woof/$file" | cut -d' ' -f1)" = "$digest" ]]; then
        install -m600 ".build/woof/$file" "$tmp/$file"
    else
        curl --proto '=https' --proto-redir '=https' --fail --location --silent --show-error --retry 3 --connect-timeout 30 --max-time 900 \
        "https://huggingface.co/LoyalAI/Underdog-Woof/resolve/$rev/$file" \
        -o "$tmp/$file"
    fi
    [[ $(shasum -a 256 "$tmp/$file" | cut -d' ' -f1) == "$digest" ]] || {
        echo "Checksum mismatch for $file" >&2
        exit 1
    }
done <<'HASHES'
784c4a353d15f370ff387f74bde64f50a2041df9c6f2338c3d8a2f781b944de5  LICENSE
0849de251c109869d24f8a0b520260afa10594334ae3d0c06b75e68be1e2c623  NOTICE
aaacf02b28eabce10280a60c2699d4e40d4ca5aa22170d169b64943fee7849f7  underdog_woof/__init__.py
737f9823169c5337f49dbc27ab51f0ceab5d5d0302e6c0f3aad051ad13562a3b  underdog_woof/__main__.py
f6d7c39ec8a58bb6ab1d36ee6ee0eae3c543aac8dddaa29f4065e72706c7c044  underdog_woof/normalize.py
6bf6bd4760474b991230a523d3f17b423012646737000b8974bd257875308a71  underdog_woof/respell.py
e22d1e2a92f4d28c3784abbb889d77609dcecd1856bf6e65f03432b803a8d220  underdog_woof/runtime.py
f46ae52b24fae666ebe1dc55ebf644da757f238f1bb0408a3cc2dadb39eaf6e8  underdog_woof/textsplit.py
4c700d4015390bb6e34c1f7362f87ea75acfb45144d2fbc45cf00d5739b66abc  underdog_woof/respell.tsv
d895fbbe84b8f4f461e3e94ab48b1164353b1988ce8d365f5aa8263d0de1203e  woof_int8.npz
HASHES
mv "$tmp" "$dest"
echo "Voice by Underdog Woof · https://underdog.ai"
echo "Juno and Mira include Low and Bright variations."
