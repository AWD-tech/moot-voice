#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
runtime="${MOOT_TEST_RUNTIME:-$HOME/Library/Application Support/MootVoice}"
exec "$runtime/venv/bin/python" -B tests/composer_trial.py
