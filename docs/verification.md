# What Moot can verify

A conversation provider sees the submitted text and selected chat history. It cannot establish which Mac window has focus or whether an action worked. The previous prompt described local abilities to that provider, while the screen reader could reject a foreground app that had no matching capture window. That combination produced contradictory answers.

## The local path

1. [Chat routing](../worker/engine.py) handles focus, capability and result questions locally. “What about now?” requests another check. [App lookup](../worker/app_names.py) resolves installed and running app names, including speech that splits compound names.
2. [Window inspection](../worker/screen_reader.py) checks the foreground process, window, focused field, document and current display. [Capture](../worker/capture.py) checks the window owner and bounds. The reader discards a delayed result if its target changed. An app name can still be available when no window can be read.
3. [Desktop controls](../worker/quick.py) check the reviewed action, window and target before dispatch. A consequential control needs an explicit request and a separate confirmation. A skill or chat response cannot supply this approval. Stopping or speaking over an action interrupts further dispatch. Pointer gestures schedule a matching release even on an exception.
4. [Action checks](../worker/effects.py) inspect the affected control. For text, Moot uses the original selection in UTF-16 units to calculate the expected full field value. It inserts once and reads back the result. [Menu commands](../worker/menu_actions.py) require a way to observe the expected change. A failed check ends the [sequence](../worker/steps.py). A timeout can occur after an app has acted, so Moot avoids replaying the action.
5. “Did that work?” rechecks the last window or verified single-field edit when possible. For other actions, Moot distinguishes earlier evidence from current state. Stop or a new topic clears the conversational reference.

## Follow-ups, controls and privacy

- Marking a uniquely named accessible control creates a local reference for up to two minutes. Its position is refreshed only while the mark is active. A changed label, lost focus, secure field, ambiguous match or dismissal invalidates the reference. A move to another display requires a new reference before acting. An OCR-only mark cannot authorize “click it.”
- “Is it still on?” reads the current switch or checkbox value. Explicit on and off commands check the desired state before pressing and verify it afterwards. Moot cannot infer that a remote service accepted a change from a button press.
- Watch mode samples window identity and focus more frequently than it reads labels. It reports readable checkbox changes. A protected field or revoked access stops the watch and clears the eye indicator. Moot never sends desktop imagery to the chat provider.
- A paused plan stores verified progress and remaining instructions in memory. A started but unverified action blocks automatic recovery. Resuming requires a new target check and new confirmation. It cannot replay a verified step.
- The local safety rules check control roles, visible names, hints and identifiers. The consequential-action check also binds focused fields, selected rows and editable contents where accessible. Unknown custom controls can lack these signals. Keep automatic actions off for sensitive work.

## Test coverage

Run `bash scripts/test.sh --live` in a configured checkout. The suite uses temporary Mac panels for clicks, text editing, screen changes and label targeting. Test focus is scoped to those panels so an action cannot land in a personal app. The speech test feeds synthesized audio through local transcription and checks interruption. The tests do not require a paid chat provider.

The 13,138 catalog entries run on simulated app controls. The test expects 12,881 complete sequences and 257 safe stops where calendar navigation or media track changes lack evidence. These numbers describe simulated coverage. They do not measure recognition accuracy or real-world completion rates.

## Native composer trial

`bash scripts/test-composer.sh` checks the native build against its source manifest, copies it into a temporary home, assigns a separate bundle identifier and signs the test copy locally. It compares the executable code sections, copies the current Python worker sources, and checks the launched helper paths. It uses the configured runtime’s Python dependencies and models. Chat stays in Local mode with voice output off.

The test requires a graphical Mac session with Accessibility. It brings a temporary AppKit fixture to the front. The driver uses macOS Accessibility to fill **Ask Moot** and press **Send**, **Confirm** and **Stop** in the test process. Moot uses its regular focus detection. No test override supplies a window or screen answer. The fixture reports its own text, selection and action counts independently of Moot’s replies.

The trial changes a visible label without changing the window title, switches to a second window with identical controls, moves the selection before confirmation, and interrupts a sequence while the next control is disabled. It then enables the control before the normal wait expires and checks that no later action fires. The last successful run writes its build hashes, visible replies and fixture observations to `.build/composer-trial.json`.

The second part of the composer trial measures the rendered annotation on its own transparent canvas, moves the disposable window 80 points, tests idempotent switch commands, changes state independently, swaps targets, checks local watching and exercises Pause, Resume and Stop. When a second screen is present the fixture moves to it and tests renewed authorization. A single display cannot exercise that branch.

## Remaining work

- Add app-specific evidence for media, calendar and custom-drawn controls. A clicked button alone cannot prove an external transaction. Independent service receipts would be needed.
- A visual model needs to propose targets bound to the current window and display, let Moot approve each input and support reliable cancellation. Automatic Dexter handoff is disabled pending that integration.
- Continuous shared audio and vision would need a separate, opt-in provider connection. Current screen reading stays local. Accessibility is required to detect protected fields. One-time image reading also needs this check.
- Validate physical multi-monitor setups, diverse speakers, additional third-party apps, and recovery from forced process termination. The suite simulates display geometry, user input and interrupted pointer posts. It cannot guarantee release after a hard process kill.
