#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build
export MOOT_TEST_RUNTIME="${MOOT_TEST_RUNTIME:-$HOME/Library/Application Support/MootVoice}"
export PYTHONPATH="$PWD/worker:$PWD/tests"
py="$MOOT_TEST_RUNTIME/venv/bin/python"
swiftc -swift-version 5 app/Theme.swift app/PermissionSetup.swift tests/PermissionTests.swift -o .build/PermissionTests
.build/PermissionTests
"$py" -m unittest test_live_fixes test_sequences test_steps.CommandTests test_listening test_screen_routing test_followups test_handsfree \
  test_sequence_voice test_sequences_catalog test_menu_actions test_skill_catalog test_skill_voice test_voice_tools
(
  cd .build
  printf 'Stop.' | /usr/bin/say --file-format=WAVE --data-format=LEI16@22050 -o input.wav -f -
  "$py" ../tests/test_turns.py
  "$py" ../tests/test_speech.py
)
if [[ "${1:-}" = "--live" ]]; then
  swiftc tests/steps_target.swift -o .build/StepsTarget
  swiftc tests/sight_fixture.swift -o .build/SightTarget
  MOOT_TEST_AX=1 "$py" -m unittest test_steps.LiveFixture test_driver
  .build/SightTarget >/dev/null & target=$!
  trap 'kill "$target" 2>/dev/null || true' EXIT
  sleep 1.6
  SIGHT_PID="$target" "$py" -m unittest test_sight
fi
