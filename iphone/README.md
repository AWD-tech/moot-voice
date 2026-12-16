# Moot for iPhone

Both editions accept spoken and typed requests on the iPhone. The optional [Mac companion](MacPeer/README.md) is a separate feature. See the [design notes and project credits](../docs/iphone.md) for background on Poki and iCTRL.

## Run Moot Developer

Use Xcode 26 or later and an unlocked test iPhone running iOS 18 or later. Xcode can collect screenshots and diagnostics. Close private content before testing.

1. Open [Moot.xcodeproj](Moot.xcodeproj). Select the iPhone as the destination. Choose your development team under Signing & Capabilities for MootDeveloper, MootDriver and MootPad. Follow Apple's device trust and Developer Mode prompts.
2. To practice on the disposable fixture, run the MootPad scheme once and stop it. Run **Product → Test** with the MootDeveloper scheme to exercise reading, checking and unchecking a switch, opening details, scrolling, typing and cancellation. These tests use Moot Pad only.
3. To try actual iPhone apps, select **MootSupervised → Product → Test**. Keep Xcode connected. This starts a supervised session for up to three minutes. Running MootDeveloper alone leaves the runner inactive.
4. In Moot, type or say “Show stopwatch” or “Calculate 23 plus 19”. Review the proposed action. Tap **Run once** or speak “Run once” as a second request. To interrupt an action in progress, stop the test in Xcode. Cancelling in Moot discards pending feedback.
5. Check the destination app. Return to Moot within one minute of the proposal to receive the result. Expired requests require a fresh review.

The runner accepts “Open” followed by Clock, Calendar, Reminders, Notes, Calculator, Maps, Safari, Photos or Music. Opening an app checks its foreground state. Extra operations cover Clock tabs and one addition of two integers from 1 through 999 in an idle Calculator. The driver checks visible controls and results. Different labels, languages or layouts can prevent a match. The runner has no general command interface.

## Run Moot Mobile

Choose your development team for MootMobile and run its scheme. The Mobile build excludes the UI test runner and Developer tab. These features are shared with Developer.

- **Talk** accepts typed input and single spoken requests with live partial text where local speech recognition is available. Grant microphone and speech access when requested. Tap the microphone to interrupt a spoken reply. Optional on-device model support depends on device and OS eligibility.
- **Work** keeps task status and a local note. Relaunching pauses active work. A task entry does not start background automation.
- **Read an image** uses Vision on a screenshot you select. Highlights appear inside Moot. Provide a fresh image after a screen change. There is no continuous view of other apps.
- **“Remind me to pack lunch”** proposes an unscheduled item in the default list. Review it before granting Reminders access. Moot checks for the saved item by identifier. Scheduled reminders are unsupported.
- **“Run shortcut Morning Light”** or **“Run shortcut Log Note with input: Pick up milk”** hands off to an existing shortcut after review. Only choose shortcuts you trust. A callback alone cannot verify every effect of a shortcut.
- **Mac** lets you opt into a temporary, mutually approved session to query the frontmost Mac app or add to the companion scratchpad. No pairing is needed for iPhone tasks.

## Reproduce the checks

Run these commands from this directory. The Xcode project is included. If you edit [project.yml](project.yml), regenerate it with XcodeGen.

```sh
Scripts/check
Scripts/window-check --run
Scripts/build MootDeveloper catalyst
Scripts/build MootMobile catalyst
```

If the asset compiler requires a missing simulator runtime, use `Scripts/check --without-icon` to check unsigned bundles without compiling the app icon. Install a compatible simulator runtime in Xcode for simulator execution. An unsigned bundle cannot be installed on a regular iPhone.

### Evidence from 16 December 2026

| Check | Observed result |
| --- | --- |
| Swift package | 18 tests passed. Included request validation, task state, expiry and replay handling. |
| Mac companion | Four offline suites passed. No live network test. |
| Mac Catalyst | Both editions built with the icon. Smoke checks passed for tasks, notes, cancellation, review, handoff, fresh image requests and OCR on a generated image. The developer receipt was synthetic. |
| Layout | Rendered Talk, Work and Developer at 390 × 820 points in a Mac Catalyst window. |
| iPhone and simulator SDKs | Unsigned arm64 builds of both editions, Moot Pad and the runner passed bundle checks with the icon omitted. Checked App Intents metadata and Mobile separation from test code. |
| Physical device and simulator | No live run. Signing was blocked, the paired phone timed out and no compatible simulator runtime was installed. |

Pending device checks include microphone accuracy, spoken interruptions, VoiceOver, live app switching, Clock and Calculator results, fixture interactions, permission refusals, Reminders persistence, shortcut callbacks and network pairing. No device installation or distribution build has been verified.
