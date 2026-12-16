#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .build
export MOOT_TEST_RUNTIME="${MOOT_TEST_RUNTIME:-$HOME/Library/Application Support/MootVoice}"
export PYTHONPATH="$PWD/worker:$PWD/tests"
py="$MOOT_TEST_RUNTIME/venv/bin/python"
for module in MotionCamera NextSteps; do
    swiftc -swift-version 5 "app/$module.swift" "tests/${module}Tests.swift" -o ".build/${module}Tests"
    ".build/${module}Tests"
done
swiftc -swift-version 5 app/Theme.swift app/PermissionSetup.swift tests/PermissionTests.swift -o .build/PermissionTests
.build/PermissionTests
swiftc -swift-version 5 app/Theme.swift app/Diagram.swift app/Overlay.swift tests/InkTests.swift -o .build/InkTests
.build/InkTests
swiftc -swift-version 5 app/Diagram.swift tests/DiagramTests.swift -o .build/DiagramTests
.build/DiagramTests
"$py" -m unittest test_live_fixes test_sequences test_steps.CommandTests test_listening test_playback_guard test_retry test_window_close test_screen_routing test_followups test_handsfree \
  test_arc_reasoning test_settings_pages test_link_actions test_triggers test_handoff test_control_numbers test_handsfree_nav test_snap_rules test_snaps test_ink_target test_woof_profiles test_diagram test_key_actions test_task_board test_control_dialog test_plan_session test_voice_stream test_control_memory test_app_names test_grounding test_observations test_effects test_sequence_voice test_sequences_catalog test_menu_actions test_skill_catalog test_skill_voice test_voice_tools
(
  cd .build
  printf 'Stop.' | /usr/bin/say --file-format=WAVE --data-format=LEI16@22050 -o input.wav -f -
  "$py" ../tests/test_turns.py
  "$py" ../tests/test_speech.py
)
if [[ "${1:-}" = "--live" ]]; then
  swiftc tests/steps_target.swift -o .build/StepsTarget
  swiftc tests/typing_target.swift -o .build/TypingTarget
  swiftc tests/sight_fixture.swift -o .build/SightTarget
  MOOT_TEST_AX=1 "$py" -m unittest test_control_memory.LiveControls test_steps.LiveFixture test_driver test_typing_live
  .build/SightTarget --active >/dev/null & target=$!
  trap 'kill "$target" 2>/dev/null || true' EXIT
  sleep 1.6
  SIGHT_PID="$target" "$py" -m unittest test_sight
fi
