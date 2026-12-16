# Moot for iPhone

**Original feasibility study · 16 December 2026**

See the [iPhone project and test results](../iphone/README.md) for the current implementation. This page describes the original proposal.

Moot can be a hands-free assistant on an iPhone. The key decision is which device performs each action. I would ship voice, task continuity and supported iPhone actions first, with an optional connection to the user's Mac. I would keep unrestricted cross-app automation out of the consumer build.

## What someone could ask

| Request | Proposed behavior | Boundary |
| --- | --- | --- |
| “Read this. Slower. Stop.” | Speak text shared with Moot. Adjust or interrupt playback immediately. | Start with Apple speech synthesis. Measure model size, heat and latency before promising Woof voices. |
| “What does this button do?” | Explain a shared screenshot, mark the button in Moot and offer spoken guidance. With consent, use a live shared frame when supported. | Screen recording conveys pixels. It grants no tap permission. A picture alone cannot prove keyboard focus or a selection. |
| “What about now?” | Get another frame and check its age. Ask for a new screenshot when sharing has stopped. | Never use an old image as the current screen. Protected or missing content stays unknown. |
| “Start a new task. Resume the first one.” | Keep separate task IDs, user preferences, checkpoints and pending approvals. Restore the queue after relaunch and recheck the target. | A saved queue does not keep an iPhone process running. |
| “Send this to Sam.” | Preview the exact content and recipient through a supported integration or system composer. Require the user's decision. | Opening the composer only proves it opened. If delivery is unknown, say so. |
| “Tap that button in another app.” | Use an explicit integration if available. Otherwise guide the user through Apple's Voice Control by label, number or grid. | iOS does not expose a general-purpose cross-app click driver to ordinary downloaded apps. |
| “On my Mac, minimize the PDF.” | A paired, available Mac checks its current window, performs the approved action and reports the verified result. | This requires a new authenticated companion connection and existing Mac permissions. A disconnected Mac cannot execute. |

## What carries over

The Mac [panel and process launcher](../app/main.swift) use AppKit and a separate Python environment. [Desktop actions](../worker/quick.py) rely on macOS Accessibility and Quartz. Those interfaces need iOS replacements. Reuse the behavior and test cases in the [task board](../worker/task_board.py), [verified effects](../worker/effects.py) and [behavior guide](behavior.md). Keep the Mac worker on the Mac.

Build the phone UI in SwiftUI. Support large text, VoiceOver labels, Switch Control, audible start and stop cues, typed corrections and an always-reachable cancel action. Offer a Siri shortcut so a person can start without touching a microphone button. Confirm that speech cancellation works during playback. Never assume indefinite background listening or an always-on-top panel across apps.

## Two useful reference projects

- **[Poki](https://github.com/JosssphZhou/poki/tree/5d37f720f30e091bc5b706adba455b40791a378f)** documents computer-assisted setup followed by operation on the phone without a permanently connected Mac. Its [automation transport](https://github.com/JosssphZhou/poki/blob/5d37f720f30e091bc5b706adba455b40791a378f/native/ios-app/Poki/Runtime/InProcessWDA.swift) defaults to an in-process path and also supports a separate WebDriverAgent runner. Setup involves signing, Developer Mode, Automation Mode and a local connection. The [approval policy](https://github.com/JosssphZhou/poki/blob/5d37f720f30e091bc5b706adba455b40791a378f/native/ios-app/Poki/Sessions/ApprovalClassifier.swift) distinguishes the owner's speech from the agent's claims. Adopt that separation and pause for a specific decision. [AGPL-3.0](https://github.com/JosssphZhou/poki/blob/5d37f720f30e091bc5b706adba455b40791a378f/LICENSE).
- **[iCTRL](https://github.com/Gu3hi/ictrl/tree/c1e4268859ba858d1579f7b846a56cb40641b7f6)** exposes a paired [XCUITest runner](https://github.com/Gu3hi/ictrl/blob/c1e4268859ba858d1579f7b846a56cb40641b7f6/iCTRLUITests/iCTRLUITests.swift) for UI inspection and interaction. It requires developer setup, including a developer disk image that can need remounting after reboot. Its [screen settling logic](https://github.com/Gu3hi/ictrl/blob/c1e4268859ba858d1579f7b846a56cb40641b7f6/iCTRLUITests/ScreenSettle.swift) suggests waiting for transitions after an action. A stable image alone cannot prove the intended result. Check the expected destination or value as well. [Apache-2.0](https://github.com/Gu3hi/ictrl/blob/c1e4268859ba858d1579f7b846a56cb40641b7f6/LICENSE).

These are source and documentation observations. Neither project was installed or tested here. No code was imported into MIT-licensed Moot. A separate, supervised test target on an owned development device could evaluate cross-app research. It should use disposable data, explicitly paired sessions, and a visible stop control. Keep test drivers and privileged automation dependencies out of the shipping target.

## Distribution and privacy

- [Apple's sandbox](https://support.apple.com/guide/security/security-of-runtime-process-sec15bfe098e/web) limits access to other apps. Use [App Shortcuts](https://developer.apple.com/design/human-interface-guidelines/app-shortcuts) for Moot actions, user-configured workflows, supported app integrations and user-selected files. Apple's [Voice Control](https://support.apple.com/guide/iphone/use-voice-control-iph2c21a3c88/ios) is a direct control option for users.
- Use [live speech recognition](https://developer.apple.com/documentation/speech/recognizing-speech-in-live-audio) and [spoken replies](https://developer.apple.com/documentation/avfaudio/avspeechsynthesizer) with explicit microphone permission. Treat language and offline support as device-dependent. Keep typed input available.
- Apple's [iOS screen capture sample](https://developer.apple.com/documentation/screencapturekit/capturing-screen-content-on-ios) requires iOS 27 or later and presents the system sharing picker. Start with shared screenshots on older devices. Discard screen buffers on stop, lock or interruption. Use on-device processing where possible. Ask before transmitting personal data to a named AI provider.
- [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) 2.5.1, 2.5.2, 2.5.4, 2.5.14 and 5.1.2 cover public APIs, executable code, background work, recording disclosure and data sharing. Review 4.2.7 if adding remote desktop mirroring. Approval is untested. [XCUIAutomation](https://developer.apple.com/documentation/xcuiautomation) is a UI test facility. Free [Personal Team provisioning](https://developer.apple.com/help/account/basics/about-your-developer-account) requires periodic reinstallation.

## First prototype and pass criteria

1. On a physical iPhone, start from Siri, speak, interrupt a reply and resume a different queued task using only voice. Log elapsed time and errors without recording private content.
2. Share two distinct screens. Verify that “What about now?” describes the second one. Stop sharing and confirm that a third request reports no current view.
3. Run one supported shortcut and one unsupported cross-app request. Confirm a visible result for the first and a hands-free handoff for the second. Test with permissions denied and while offline.
4. Pair with a Mac by confirming both devices. Bind each one-time approval to the task, destination, content and current target. Revoke pairing, switch windows or lose the connection during an action. Stop, check the result and never blindly replay.
5. Test with VoiceOver, large text, Switch Control, a Bluetooth headset, calls, screen lock and low power. Record failures and unsupported combinations separately from passing trials.
