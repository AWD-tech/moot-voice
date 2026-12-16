# Moot for iPhone

Install one app, **Moot**. Open Talk to type or speak. Open Phone for app actions and your shortcut phrases. Work holds notes and tasks. Mac pairing is optional and separate from controlling the iPhone.

## What runs on the phone

| Try saying | What happens after review |
| --- | --- |
| “Walking directions to Union Station” | Ask Apple Maps for a route. You choose whether to start navigating. |
| “Search Apple Music for Debussy” | Send the search using an Apple Music link. App Store and Maps searches also have dedicated links. |
| “Open example.org” | Hand a plain HTTPS website to iOS. “Search the web for …” sends a search to DuckDuckGo. |
| “Draft message I’m on my way” | Open the iOS message editor with that text. Choose recipients and send it yourself. “Draft email …” works with a configured Mail account. |
| “Draft event Team lunch” | Fill the Calendar editor's title. Pick a time and save in the editor. |
| “Remind me to pack lunch” | Request Reminders access, add an undated item to the default list and check its identifier and title in a fresh store. |
| “Open Shortcuts” | Open Shortcuts without running anything. |
| “Run shortcut Morning Light” | Request an existing shortcut by name. Add “with input …” to include text. A shortcut callback does not verify every step. |

In **Phone → Add voice command**, connect an exact phrase to a shortcut that already exists on this iPhone. For example, make a shortcut in Shortcuts that opens your preferred notes app, then link “Open my notes” to it in Moot. Review the steps first. A shortcut can change data or share it with other people. The phrase and name stay in Moot’s local data.

**Settings → Listen for confirmation** is optional. A spoken request can start a second recording for “Run once” or “Cancel”. Nearby speech can confirm a request. Keep this off in shared spaces. Typed requests still require a separate decision. Reviews expire after 45 seconds and become invalid when work changes.

Speech uses installed on-device recognition where available. Tap the microphone to interrupt speech. Current-screen questions require a screenshot you select. Vision reads and marks the selection in Moot. It has no general view into other apps. iOS decides which app handles each link. An accepted link does not prove the destination displayed the intended content.

## Run and test

Open [Moot.xcodeproj](Moot.xcodeproj) in Xcode 26 or later. Choose your development team, select an unlocked iPhone with Developer Mode and run **MootMobile**. The app retains the original mobile bundle identifier. There is no second Developer installation. The deployment target is iOS 18. Unified [Maps links](https://developer.apple.com/documentation/mapkit/unified-map-urls) require iOS 18.4 or later. The [Mac companion](MacPeer/README.md) is optional.

For supervised tests, sign MootDriver and MootPad as well. The Xcode test runner is a development tool. It is excluded from the normal app bundle.

1. To run disposable fixture tests, run MootPad once and stop it. Choose **MootMobile → Product → Test** to check reading, toggling, opening details, scrolling, typing and cancellation.
2. To test other apps, choose **MootSupervised → Product → Test** and keep Xcode connected. Use a test device and avoid private screens. Xcode can collect diagnostics. The Phone tab switches to supervised controls for this session.
3. Try “Show stopwatch” or “Calculate 23 plus 19”. Review the exact request. Confirm once, inspect the destination and return to Moot within a minute. Stop the test in Xcode to interrupt a gesture. Cancelling inside Moot discards pending feedback.
4. The three-minute test session supports opening Clock, Calendar, Reminders, Notes, Calculator, Maps, Safari, Photos and Music. Clock tabs and one addition in an idle Calculator have extra checks. Language and layout changes can prevent a match.

The [reference study](../docs/iphone.md) covers Poki and iCTRL. Moot uses a single request interface, separate user approval, expiring commands and result checks. It does not implement Poki’s in-process device automation or run an iCTRL server. General cross-app taps, typing and scrolling remain unavailable outside the supervised test environment.

Run these commands from this directory. Regenerate the project with XcodeGen after editing project.yml.

```sh
Scripts/check
Scripts/window-check --run
Scripts/build MootMobile catalyst
```

Use `Scripts/check --without-icon` if the asset compiler reports a missing simulator runtime. This only checks unsigned bundles. For device installation, use development signing. Keep credentials, provisioning files and device identifiers outside the repository.

## Test record · 16 December 2026

- **Local** — 22 Swift tests and four offline Mac pairing suites passed. Catalyst verified notes, task transitions, a shortcut binding and cancellation, draft routing, OCR, stale-image handling and a simulated runner receipt. Rendered Talk, Work and Phone in a UIKit window.
- **Packaging** — Device and simulator SDK builds passed. Checked that the ordinary app excluded the XCTest runner and contained App Intent metadata. The simulator runtime was unavailable. The signed device build used raster versions of the project icon.
- **Physical iPhone 13** — Each original edition launched. Instrumented builds of both handled a typed sample note, task creation from injected transcript text, UI visibility and local OCR. The merged 0.2.0 build showed the Phone tab and refused a supervised operation without a session. A test invocation of “Open Shortcuts” showed a review. The harness confirmed that test request. Moot backgrounded and the Shortcuts process appeared. The instrumented build was replaced by the regular signed build. Only one Moot app remained installed. Its normal signed build launched after unlocking and its process was still running three seconds later.
- **Still unverified** — Live microphone and voice confirmation, actual shortcut workflows, other external destinations, saving to Reminders, message, email and Calendar editors, Xcode UI tests, live pairing and VoiceOver. No simulator run, App Store review or broad iOS automation claim.
