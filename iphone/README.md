# Moot for iPhone

Install one app, **Moot**. Open Talk to type or speak. Open Phone for app actions and your shortcut phrases. Work holds notes and tasks. Mac pairing is optional and separate from controlling the iPhone.

## Install once and use on the phone

This development build needs signing, a provisioned device and Developer Mode at install time. The ordinary app runs while its development profile remains valid. The Mac pairing tab is optional. Leave it unpaired for the phone-only demo.

| Goal | What works on the iPhone | Approval or helper |
| --- | --- | --- |
| Open or use an app | Use an available app action, link or shortcut. For example, bind “Calculator now” to an Open App shortcut for Calculator. | Review each shortcut request. The separate Calculator trial requires pairing. |
| Tap another app’s controls | Use [Apple Voice Control](https://support.apple.com/guide/iphone/use-voice-control-iph2c21a3c88/ios) for visible controls. | Enable it under Accessibility. iOS handles those gestures. Moot cannot inspect or verify them. |
| Keep an entry point visible | In Phone → Hands-free access, follow the [AssistiveTouch](https://support.apple.com/guide/iphone/use-assistivetouch-iph96b21954/ios) setup. Assign a shortcut if offered, or use Siri. | Requires user setup. The floating button belongs to iOS. Moot has no permanent overlay above other apps. |
| Speak from another app | Say “Siri, talk to Moot” or set up [Vocal Shortcuts](https://support.apple.com/guide/iphone/use-vocal-shortcuts-iph7f242ea2c/27/ios/27). | iOS listens for the wake phrase and opens Moot. Unlock and grant microphone and speech permissions. |
| Finish a sentence while switching apps | Tap **Record a voice draft**, approve recording and wait for the mic to start. Speak and switch apps. Return to review your words before sending. | One local utterance, up to 45 seconds. Silence, lock, audio interruptions and iOS suspension can stop capture. No automatic background execution. |
| Run supervised UI tests | An Xcode test can open selected apps and interact with specified controls. | Requires a separate signed test runner and a live supervised session. The standard build excludes the test runner. |

[Apple’s app sandbox](https://support.apple.com/guide/security/sec15bfe098e/web) limits access to other apps. Microphone access and the [audio background mode](https://developer.apple.com/documentation/avfaudio/avaudiosession/category-swift.struct/record) do not grant unlimited execution or permission to control other apps. Setup is optional. No accessibility setting is changed by Moot.

## Listening and spoken replies

Moot listens for up to 45 seconds per recording. When iOS allows Live Activities, the Lock Screen can show the listening status and remaining time. It contains no transcript. Recording may end early.

Choose **Juno** or **Mira** in Settings. Moot reads English replies locally with [Underdog Woof](https://underdog.ai). Long answers render in sections. If Woof cannot speak a reply, it stays on screen. There is no system voice fallback.

## Calculator trial

Start **Moot Trial** from the Mac with Developer Mode enabled on the phone. In **Phone → Pair Calculator helper**, approve only the **Moot Calculator** notification you requested. Pairing lasts up to ten minutes. While paired, requests naming Calculator can run without another confirmation. Use **Disconnect Calculator** to end the session.

The helper must stay active. Pairing, continued operation after unplugging and a live Calculator result remain unverified. Ordinary arithmetic runs inside Moot.

## Use your signed-in AI app

1. Sign in to the provider’s iPhone app. Check that Shortcuts offers an action that accepts a question and returns text, for example [Ask Claude](https://support.claude.com/en/articles/10263469-use-claude-app-intents-shortcuts-and-widgets-on-ios).
2. Open Moot → Settings → Chat provider. Choose the provider and enter the name of an existing shortcut, or select **Create in Shortcuts**. Set the question to **Shortcut Input**, return the response as text and save with that exact name. Provider names are presets. Availability depends on the installed app and account.
3. Return to Moot, choose **Try a question**, send it and review the shortcut name and text before approval. Each question sends only that text. Inspect the shortcut yourself because it can have additional actions. Your provider’s usage limits apply.

Moot receives text through [Shortcuts callbacks](https://support.apple.com/guide/shortcuts/use-x-callback-url-apdcd7f20a6f/ios). The callback is matched to one pending request and expires after two minutes. Stop, another command or a new process invalidates it. Only chat accepts response text. It never executes a response. No subscription password or API key goes into Moot. On-device chat remains optional on compatible phones.

## Translate and change languages by voice

1. In Apple Shortcuts, create one shortcut per destination language. Each shortcut must take **Shortcut Input** as its source text, translate into that fixed language and return translated text as the last output. Inspect the actions and any external services before using them.
2. Open **Phone → Add voice command → Translation**. Enter the language and exact shortcut name. Repeat for a second language, such as Chinese and Japanese. Moot remembers the link without changing existing exact phrases. Unlinked installations keep their chosen chat provider for ordinary translation questions.
3. Ask **“Translate hello into Chinese.”** Check the text, language and shortcut. To correct the review, tap **Speak confirmation** and say **“Actually, in Japanese.”** The old approval expires. Approve the new request separately.
4. After a shortcut returns text, say **“Now in Japanese”** within 90 seconds. Moot reuses your original words for one follow-up and asks for approval again. A different request, cancellation, leaving Moot after the result, locking or expiry clears that context. A missing translation link prompts you to set one up.

For hands-free review, enable **Settings → Listen for confirmation**. With spoken replies enabled, Moot reads the translation details before starting a separate decision recording. Say **“Run once”** or **“Cancel”**. Automatic decisions require a final speech recognition result. Anyone nearby can hear and respond. Use this only in a suitable setting.

Moot checks the callback against the pending shortcut and accepts one text result. It treats that text as an answer only. It cannot confirm what happened inside a third-party app, inspect the shortcut's steps, verify the language, or prove a screen changed. These shortcuts run through iOS without the Mac test runner.

## What runs on the phone

| Try saying | What happens after review |
| --- | --- |
| “Walking directions to Union Station” | Ask Apple Maps for a route. You choose whether to start navigating. |
| “Search Apple Music for Debussy” | Send the search using an Apple Music link. App Store and Maps searches also have dedicated links. |
| “Calculate 23 plus 19” | Show 42 locally. “Five times five” and “25 divided by 5” also run inside Moot. Calculator stays closed. |
| “Open example.org” | Confirm before opening a website outside Moot. iOS chooses the destination app. “Search the web for …” sends a search to DuckDuckGo. |
| “Draft message I’m on my way” | Open the iOS message editor with that text. Choose recipients and send it yourself. “Draft email …” works with a configured Mail account. |
| “Draft event Team lunch” | Fill the Calendar editor's title. Pick a time and save in the editor. |
| “Remind me to pack lunch” | Request Reminders access, add an undated item to the default list and check its identifier and title in a fresh store. |
| “Open Shortcuts” | Open Shortcuts without running anything. |
| “Run shortcut Morning Light” | Request an existing shortcut by name. Add “with input …” to include text. A shortcut callback does not verify every step. |

In **Phone → Add voice command**, connect an exact phrase to a shortcut that already exists on this iPhone. For example, make a shortcut in Shortcuts that opens your preferred notes app, then link “Open my notes” to it in Moot. Review the steps first. A shortcut can change data or share it with other people. The phrase and name stay in Moot’s local data.

**Settings → Listen for confirmation** is optional. A spoken request can start a second recording for “Run once” or “Cancel”. Nearby speech can confirm a request. Keep this off in shared spaces. Typed shortcut requests still require a separate decision. Reviews expire after 45 seconds and become invalid when work changes.

Speech uses installed on-device recognition where available. Tap the microphone to interrupt speech. Current-screen questions require a screenshot you select. Vision reads and marks the selection in Moot. It has no general view into other apps. iOS decides which app handles each link. An accepted link does not prove the destination displayed the intended content.

## Run and test

For offline speech, use Python 3 with NumPy and the pinned [Underdog Woof](https://huggingface.co/LoyalAI/Underdog-Woof) runtime. From `iphone/`, run `Scripts/pack-woof` to generate `App/Woof/model.bin` before building. It reads `/Applications/Moot.app/Contents/Resources/Woof` by default. Set `MOOT_WOOF_BUNDLE` to use another directory containing `underdog_woof/` and `woof_int8.npz`. Run `Scripts/test-woof` for a silent Catalyst test of long replies and cancellation.

[Voice by Underdog Woof](https://underdog.ai) · Copyright 2026 Conway. The native C++ port uses Accelerate and converted weights. The decoder derives from Kyutai’s Mimi. See the [credits](App/Woof/NOTICE) and [Underdog Non-Commercial License 1.0](App/Woof/LICENSE). Commercial use of the model or its audio requires a separate license.

Open [Moot.xcodeproj](Moot.xcodeproj) in Xcode 26 or later. Choose your development team, select an unlocked iPhone with Developer Mode and run **MootMobile**. The app retains the original mobile bundle identifier. There is no second Developer installation. The deployment target is iOS 18. Unified [Maps links](https://developer.apple.com/documentation/mapkit/unified-map-urls) require iOS 18.4 or later. The [Mac companion](MacPeer/README.md) is optional.

For supervised tests, sign MootDriver and MootPad as well. The Xcode test runner is a development tool. It is excluded from the normal app bundle.

1. To run disposable fixture tests, run MootPad once and stop it. Choose **MootMobile → Product → Test** to check reading, toggling, opening details, scrolling, typing and cancellation.
2. To test other apps, choose **MootSupervised → Product → Test** and keep Xcode connected. Use a test device and avoid private screens. Xcode can collect diagnostics. The Phone tab switches to supervised controls for this session.
3. Try “Show stopwatch” or “Calculate 23 plus 19”. Review the exact request. Confirm once, inspect the destination and return to Moot within a minute. Stop the test in Xcode to interrupt a gesture. Cancelling inside Moot discards pending feedback.
4. The three-minute test session supports opening Clock, Calendar, Reminders, Notes, Calculator, Maps, Safari, Photos and Music. The driver checks Clock tabs and can attempt addition, multiplication and exact integer division in an idle Calculator. Language and layout changes can prevent a match.

The [reference study](../docs/iphone.md) covers Poki and iCTRL. Moot uses a single request interface, separate user approval, expiring commands and result checks. It does not implement Poki’s in-process device automation or run an iCTRL server. General cross-app taps, typing and scrolling remain unavailable outside the supervised test environment.

Run these commands from this directory. Regenerate the project with XcodeGen after editing project.yml.

```sh
Scripts/check
Scripts/window-check --run
Scripts/build MootMobile catalyst
```

Use `Scripts/check --without-icon` if the asset compiler reports a missing simulator runtime. This only checks unsigned bundles. For this fallback, run `Scripts/phone-icons` to render both sizes from the iOS Icon Composer source, include the files in the bundle and set the primary icon file to `AppIconMoot60x60` before signing. The Mac icon includes extra padding. For device installation, use development signing. Keep credentials, provisioning files and device identifiers outside the repository.

## Test record · 16 December 2026

See the [Stardive recording, public replies and runtime comparison](../docs/stardive-reference.md) for the native app test cases.

- **iPhone 13, 0.5.1 build 6** — Installed. Live Calculator control and operation after disconnecting from the Mac remain unverified.
- **iPhone 13, 0.5.1 build 5** — Verified a long Juno reply on the phone. Separate offline Catalyst tests generated long replies with both Juno and Mira and checked cancellation without speaker playback.
- **Physical iPhone 13, 0.4.1 build 3** — Installed the signed app and verified the installed version. No embedded browser remains. The device was locked at the launch check. No disconnected run or cross-app tap is claimed.
- **0.5.0 build 4, local only** — 39 Swift tests passed. The Catalyst smoke test injected spoken text, corrected a translation before approval, rejected the stale approval, inspected a simulated handoff URL, accepted one matching callback, rejected a replay and confirmed the next review retained the original source. No actual shortcut, microphone, speaker or phone was used for this test. Unsigned device and simulator SDK builds passed with the icon fallback. No device install for this build.
- **Earlier local test** — 34 Swift tests and four offline Mac pairing suites passed. Catalyst verified spoken multiplication as transcript text, external link review cancellation, notes, task transitions, a shortcut binding and cancellation, draft routing, OCR, stale-image handling and a simulated runner receipt. Rendered Talk, Work and Phone in a UIKit window.
- **Packaging** — Device and simulator SDK builds passed. Checked that the ordinary app excluded the XCTest runner and contained App Intent metadata. The simulator runtime was unavailable. The signed device build used raster versions of the project icon.
- **Physical iPhone 13** — Each original edition launched. Instrumented builds of both handled a typed sample note, task creation from injected transcript text, UI visibility and local OCR. The merged 0.2.0 build showed the Phone tab and refused a supervised operation without a session. A test invocation of “Open Shortcuts” showed a review. The harness confirmed that test request. Moot backgrounded and the Shortcuts process appeared. The instrumented build was replaced by the regular signed build. Only one Moot app remained installed. Its normal signed build launched after unlocking and its process was still running three seconds later.
- **Historical browser test, 0.4.0 build 2** — The temporary instrumented app ran without a supervised session while attached by cable. The request handler answered “Calculate 23 plus 19” with 42. “Calculator now” returned Voice Control guidance without opening Calculator. A test ChatGPT selection reached review and was cancelled without sending. A request opened the real IANA site. The test rejected an absent link, followed “Root Zone Management”, checked the destination path and title, measured scroll movement in both directions and returned to the original URL. Speech inputs were injected as transcripts. A prior Wikipedia attempt stopped when a prompt covered the English link.
- **Previous regular build, 0.4.0** — After the test, reinstalled the signed standard app, verified the signature, confirmed its process launched and checked the icon returned by iOS. The white margin disappeared. The phone was still wired during launch. No driver was running.
- **Disconnected repeat** — End testing, unplug the cable and quit and reopen Moot on the phone. Repeat “Calculate 23 plus 19” and “Calculator now” without a bound shortcut. Record the last visible result. A local sum, an instruction and a verified tap in another app are three different outcomes. Disconnecting and reopening by hand remains unverified.
- **Still unverified** — Live microphone, background speech, wake phrase, AssistiveTouch, Voice Control, voice confirmation, provider account reply, actual shortcut workflows, other external destinations, saving to Reminders, message, email and Calendar editors, Xcode UI tests, live pairing and VoiceOver. No simulator run, App Store review or broad iOS automation claim.
