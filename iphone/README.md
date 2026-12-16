# Moot for iPhone

Use **Talk** to type or speak, **Phone** for app actions and shortcut phrases, and **Work** for notes and tasks. The **Mac** tab pairs Moot with a Mac separately. You can leave it unpaired for all the phone features below.

## Try these requests

In **Talk**, swipe across the suggested requests. Tap one to edit it before submitting. The same examples appear in **Phone** and **Settings**.

- “Scroll YouTube Shorts” or “Scroll X twice”
- “Search YouTube for street photography”
- “Search Reddit for mechanical keyboards”
- “Search Pinterest for poster design”
- “Search GitHub for SwiftUI”
- “Open Instagram”, “Open Twitch” or “Open Discord”

Direct app searches open a universal link without another tap. Requests received through an external shortcut and potentially sensitive queries still require review. An app can decline a link or open its home page. Check the results in the target app. Moot does not switch to a browser or interact with posts. App launches use paired App Control or a linked shortcut.

## Install and use Moot

The ordinary development app needs a provisioned iPhone, signing and Developer Mode. It runs while its development profile remains valid. Most features use Moot alone. [App Control](#app-control) also needs **Moot Trial**, a separate signed test runner started from a Mac.

| Goal | What works on the iPhone | Approval or helper |
| --- | --- | --- |
| Open or use an app | Use an available app action, link or shortcut. For example, bind “Instagram now” to an Open App shortcut for Instagram. | Review each shortcut request. For direct control of supported apps, see [App Control](#app-control). |
| Tap another app’s controls | Use [Apple Voice Control](https://support.apple.com/guide/iphone/use-voice-control-iph2c21a3c88/ios) for visible controls. | Enable it under Accessibility. iOS handles those gestures. Moot cannot inspect or verify them. |
| Keep an entry point visible | In Phone → Hands-free access, follow the [AssistiveTouch](https://support.apple.com/guide/iphone/use-assistivetouch-iph96b21954/ios) setup. Assign a shortcut if offered, or use Siri. | Requires user setup. The floating button belongs to iOS. Moot has no permanent overlay above other apps. |
| Speak from another app | Say “Siri, talk to Moot” or set up [Vocal Shortcuts](https://support.apple.com/guide/iphone/use-vocal-shortcuts-iph7f242ea2c/27/ios/27). | iOS listens for the wake phrase and opens Moot. Unlock and grant microphone and speech permissions. |
| Finish a sentence while switching apps | Tap **+ → Record a voice draft**, approve recording and wait for the mic to start. Speak and switch apps. Return to review your words before sending. | One local utterance, up to 45 seconds. Silence, lock, audio interruptions and iOS suspension can stop capture. No automatic background execution. |
| Run supervised UI tests | An Xcode test can open selected apps and interact with specified controls. | Requires a separate signed test runner and a live supervised session. The standard build excludes the test runner. |

[Apple’s app sandbox](https://support.apple.com/guide/security/sec15bfe098e/web) limits access to other apps. Microphone access and the [audio background mode](https://developer.apple.com/documentation/avfaudio/avaudiosession/category-swift.struct/record) do not grant unlimited execution or permission to control other apps. Setup is optional. No accessibility setting is changed by Moot.

## Listening and spoken replies

From another app, say **“Siri, talk to Moot”**. Unlock if asked, then speak when Moot starts listening. **“Siri, ask Moot”** takes one request through Siri. The second route can only prepare a message draft, even when the words include “and send”. It cannot approve a pending review. You can also assign the Talk to Moot action to an [iOS Vocal Shortcut](https://support.apple.com/guide/iphone/use-vocal-shortcuts-iph7f242ea2c/ios).

Moot automatically chooses an available on-device recognizer using iOS language and region preferences, with English command vocabulary. It checks final alternatives for a few common app-name transcription errors. This does not identify a speaker’s accent or translate commands.

In **Talk → Keep listening across apps**, say “Hey Moot, open X”, then “Hey Moot, scroll”, “Hey Moot, like this post” or “Hey Moot, open Messages”. Say “Stop listening” to end. Pause stops local waiting. It cannot undo an action already dispatched or pause another app’s player. The helper checks the last foreground app before acting. Switching independently or ten minutes of inactivity can break that chain. Start again in Moot. This session requires a running helper for cross-app controls. Audio stays on device. A lock, loss of microphone input, audio interruption or iOS suspension may end the session. Nearby voices can trigger commands.

Single requests and **Talk → + → Record a voice draft** last up to 45 seconds. The hands-free session rotates on-device speech requests. It never starts on reboot. **+** also contains screenshot selection and reply drafting. Tasks and notes live in **Work**, and app controls live in **Phone**.

Choose **Juno** or **Mira** in Settings. Moot reads English replies locally with [Underdog Woof](https://underdog.ai). Long answers render in sections. If Woof cannot speak a reply, it stays on screen. There is no system voice fallback.

## App Control

These instructions cover **0.5.4 build 10** with the **V3** helper. Device tests for app build 10 are pending. The [test record](#test-record--16-december-2026) separates earlier phone results from local checks.

### Pair once

1. Unlock the iPhone and ensure Developer Mode is enabled. From your Mac, start the separately signed **Moot Trial** test runner on the phone. Installing or opening Moot alone cannot start the runner. Use the [matching helper build](#build-the-optional-helper).
2. In **Moot → Phone**, tap **Pair App Control**. Within two minutes, switch to **Moot Trial** to review the request. Notifications are optional. Tapping the **Moot on this iPhone** notification opens the review. You can also press and hold the notification for actions.
3. Choose **Allow** only for the request you just started. Choose **Deny** for anything unexpected. Opening a notification never grants access. Return to Moot and check for **App Control is ready** before asking for an action.

The two-minute limit applies to the request. Once saved, pairing has no time limit. Moot and Moot Trial each keep a private iPhone Keychain entry accessible only while unlocked, with no cloud sync.

The helper remembers one client. Approving a new pairing replaces the previous one. Earlier trial versions need fresh approval. If Moot says it could only connect for this session, its key was not saved. If the helper cannot save a grant, it refuses actions with that grant.

**If the helper stops**, use `iphone/Scripts/start-trial DEVICE` on the Mac with the installed development helper. It retries an iOS backgrounding timeout during startup with increasing delays up to 16 seconds. Stop with Ctrl-C. A successful startup ends the retry cycle. In the foreground on an unlocked phone, Moot retries a saved connection after 1, 2, 4, 8 and 16 seconds, then every 16 seconds while the helper remains unreachable. It never repeats an uncertain action.

**Forget pairing** in Moot clears the local key and asks the helper to revoke it. If the helper was offline or removal failed, open Moot Trial and use **Forget pairing** there too. Check for **Pairing removed**.

### Supported actions

Start in Moot with the iPhone unlocked. App Control recognizes [43 apps](Lab/DeviceCommand.swift). Install the one you want to open. App versions, screen layout and language can affect verification.

| Request | What to expect while connected |
| --- | --- |
| “Scroll YouTube Shorts” or “Scroll X” | Request two swipes. Say “once”, “twice” or “three times” for a specific count. Start on X Home or a YouTube screen with the Shorts tab. Leaving the app, locking or losing verification stops the session. |
| “Scroll X and like any video that has to do with AI video generation” | Looks for one matching post with a video and an available Like button. If the helper sees only a window it tries one native scroll and stops without a blind tap. |
| “Like X post” followed by a canonical `https://x.com/handle/status/123` link | Check the post link and signed-in account, then choose **Like this post**. No batch likes. The helper requires an exact native post identifier, author and unambiguous button. If the app does not expose those details, finish manually. |
| “Open Calculator” or “5 times 5 in Calculator” | Runs directly after pairing. For arithmetic, start with Calculator showing only 0. Moot Trial checks the expression and result as it presses keys. It supports addition, multiplication and exact division of two whole numbers from 1 through 999. “Five times five” on its own stays inside Moot. |
| “Show Stopwatch” | Clock can switch to Stopwatch, World Clock, Alarms or Timers. Selecting a tab does not start a timer or change alarms. |
| “Open Google Translate” or “Open Clock” | Run immediately when paired. The helper checks whether the requested app came to the foreground. |

The paired helper can open these apps. Additional in-app actions are limited to the cases described above.

- **Apple apps** include Calendar, Reminders, Notes, Maps, Safari, Photos, Music, App Store, Books, Compass, Podcasts, Translate, Apple TV, Weather and Messages (iMessage).
- **Social and messaging apps** include Instagram, Reddit, X (Twitter), Threads, Facebook, Messenger, TikTok, Snapchat, Discord, WhatsApp, Telegram, Twitch and LinkedIn.
- **Other apps** include Chrome, Firefox, Google Maps, Google Translate, ChatGPT, Claude, Gemini, Perplexity, GitHub, Spotify, YouTube, YouTube Music and Netflix.

Say “Open Discord” or “Open Instagram” to request a launch. Naming a social app alone leaves it closed. Opening apps, switching Clock tabs and scrolling start directly. A typed direct link gets a separate review. An explicit spoken command for a specific post can run after target checks. With **Settings → Listen for confirmation** enabled, eligible requests can start a separate recording for review. Say “Run once” or “Confirm” to approve, or “Cancel” to decline. Questions and combined instructions do not approve an action. Nearby speech can count as a decision.

App Control cannot type a draft, send a message, change a translation language or tap arbitrary controls outside the supervised gesture workflow. For a launch, the helper checks only that the requested app stays in front. An explicit scroll request checks visible accessibility labels and may use local image recognition to confirm feed changes. Feed checks run locally. For an explicit topic Like with a provider selected, Moot may offer a matching caption for review before sharing it with that provider. For Clock and Calculator controls, it stops on unexpected prompts or a lock. Moot Trial may use on-device text recognition to read the Calculator display. The helper returns the outcome and app identifier to Moot. If verification fails or times out, inspect the app before retrying. A key may already have been pressed.

## Background actions

**Settings → Background actions → Connect OpenRouter** accepts an OpenRouter key. The iPhone keeps it in its own Keychain and defaults to `openrouter/free`. For an explicitly authorized paid development session, launch the debug app with `--moot-paid-vision`. That session uses `openai/gpt-4.1-mini` through OpenRouter and can incur API charges. Relaunching without the flag restores the free route. Disconnect removes the saved credential. This setting is separate from the chat provider. Connecting sends supported action requests to OpenRouter. A topic check can include up to 280 characters of the visible X caption. A request explicitly referencing a chosen screenshot can include up to 90 characters of extracted text. Private codes and sensitive-looking inputs are filtered locally. In a paid session, the Instagram check may also send a small crop of the matched account header after the helper verifies its handle, badge and visible grid. The planner never sends a full screen, account password, contact list or pairing key.

Try “Bring Instagram to the foreground”, “Find @nasa on Instagram”, or “Scroll Instagram”. For a verified profile, a request such as “Find NASA’s Instagram and like the first 2 posts” triggers an account check. Moot opens the profile using a native app link. A Like requires provider recognition, a matching live handle and provider confirmation of the evidence. The helper can follow the open post feed and check the heart in the action row after a double tap. If it cannot read the posts, it stops. Only the first requested positions count, including already-liked items. For longer requests, the helper can return to Moot between batches. Each continuation requires a new single-use proof, the same session and account, and the same ordered grid. It stops on gaps, changed posts, missing feedback or expired proof. It never retries an uncertain Like. Live results appear below.

## Use your signed-in AI app

1. Sign in to the provider’s iPhone app. Check that Shortcuts offers an action that accepts a question and returns text, for example [Ask Claude](https://support.claude.com/en/articles/10263469-use-claude-app-intents-shortcuts-and-widgets-on-ios).
2. Open Moot → Settings → Chat and reply provider. Choose the provider and enter the name of an existing shortcut, or select **Create in Shortcuts**. Set the question to **Shortcut Input**, return the response as text and save with that exact name. Provider names are presets. Availability depends on the installed app and account.
3. Return to Moot, choose **Try a question**, send it and review the shortcut name and text before approval. Each question sends only that text. Inspect the shortcut yourself because it can have additional actions. Your provider’s usage limits apply.

Moot receives text through [Shortcuts callbacks](https://support.apple.com/guide/shortcuts/use-x-callback-url-apdcd7f20a6f/ios). The callback is matched to one pending request and expires after two minutes. Stop, another command or a new process invalidates it. For chat, translation and reply drafts the answer is text only. For supported ambiguous navigation requests, the provider selects one action from a locally scoped list. Try “Bring Instagram to the foreground”. If you explicitly reference an attached screenshot, the review may include up to 90 characters of locally read text. For X video review only the proposed caption goes into the prompt, with no screenshot or session token. The helper binds the candidate to its session and rechecks the same native card before tapping once. Only an in-range action number works. Instructions, unknown choices and stale responses are discarded. Planning expires in 90 seconds. The helper still needs readable UI. A provider cannot recover an invisible feed. Shortcuts use the account signed into the selected app. On-device chat remains optional on compatible phones.

## Draft a reply

Open **Talk → + → Draft a reply**.

1. Say “Reply saying I’ll call later” to review your words for Messages. Or choose **Talk → Draft a reply** and enter the message you want to answer. You can also say “They said Coffee tomorrow?” while editing or choose a line from a screenshot you selected. Moot cannot read an unseen conversation.
2. For a suggestion, select **Suggest a reply** or say “Help me reply to Coffee tomorrow?” An external provider requires review of the shortcut and prompt, including the supplied message. A compatible on-device model can also suggest text. Edit the result before using it.
3. Choose **Messages** or **Share** and review the exact draft separately. You can also say “Use this in Messages” or “Share this reply”. You choose the recipient and send or post it yourself. This unaddressed flow leaves the recipient blank. For a named contact, use the separate command below.

Use a short line without passwords or codes. Leaving Moot or locking the phone clears the draft. A matching pending shortcut can return a new suggestion after the handoff. Locking the phone cancels that pending request. Drafting and sharing use iOS editors without Moot Trial.

## Address a message by voice

Say **“Open iMessage, respond to Alex with I’m on my way and send.”** Allow Contacts access to the intended person. Moot checks for one exact match and one number among the contacts you allowed. Check the name, number and message. This prepares a new message to that number. It does not inspect an existing thread. By default, press Send in the [Apple message editor](https://developer.apple.com/documentation/messageui/mfmessagecomposeviewcontroller). Messages chooses the transport. A send result cannot prove delivery.

### Optional direct voice sending

1. In Shortcuts, make a shortcut named **Moot Send Message**. Add **Get Dictionary from Input** using Shortcut Input. Extract the values of the keys `recipient` and `message` separately from that dictionary.
2. First preview both fields with **Show Result**, using test data. Then replace the preview with **Send Message**, using only the recipient value as the destination and the message value as the body. Check the shortcut before trusting it. [Apple’s shortcut URL](https://support.apple.com/en-is/guide/shortcuts/apd624386f42/10.0/ios/27) passes the phone number and message to that shortcut as JSON text.
3. Enable **Use my send shortcut** only for a shortcut you trust. A request through the microphone inside Moot ending with “and send” can invoke it immediately for a unique match. Nearby voices may trigger a send. Typed requests still use review. “Ask Moot” through Siri cannot trigger a direct send.
4. The shortcut can send immediately. iOS may require further approval. Moot cannot inspect the shortcut or verify delivery. Check Messages before retrying.

## Teach gestures

Install the updated development helper and open **Phone → Teach gestures**. Enter the installed app’s name, choose **Preview app**, and demonstrate on Moot’s preview. These are real actions. Choose a harmless starting screen. Use a tap, double tap with the toggle, stationary hold or straight drag. Each step opens the target and returns a fresh preview. To change apps during teaching, edit the app name and preview again.

Give the sequence a unique name and save it. Return the target app to the same starting state. Choose **Run once** or say “Run routine” followed by its name in Talk. Replay leaves the destination visible. Check the last screen if interrupted. Check before retrying because an unverified gesture may already have taken effect.

The paired helper needs to be running. Saved routines contain normalized points, gesture timing, app identifiers, hashed screen landmarks and small grayscale samples. Full previews stay in memory and travel over the authenticated device-local channel. New helper credentials invalidate old step signatures. Protected prompts, keyboards, changing layouts and unrecognized controls can stop a sequence. Use up to 16 verified gestures. Imported videos alone do not supply precise touch data. Multi-finger and curved paths, arbitrary text input and silent recording of other apps are outside this mode.

## Watch and Learn

- Ask “Research Duolingo” to look up a public app by name. Moot sends the extracted name and storefront country to Apple and reads text in up to three public previews locally. It caches the version and labels and refreshes them on the next lookup after seven days. A configured provider shortcut can review public labels with your approval. Its answer is guidance only.
- When Moot asks for help, say “Remember that practice starts on the Learn tab.” Ask “Recall Duolingo” later. “Forget about Duolingo” clears the app entry, including preview labels. Unscoped facts go under “general”. Lessons persist in protected local app data without an expiry. Uninstalling or clearing data can remove them. Keep credentials out of lessons.
- For an existing iOS shortcut, say “When I say practice, run shortcut Daily Practice”. Say “Practice” to review it. A saved description alone does not execute gestures. Recording imports can infer swipes from moving text. They cannot reconstruct arbitrary touches.

In **Phone**, choose **Start watching**, perform supported steps in Moot, then stop and review before saving. Replay one step at a time. Approvals still apply. Moot cannot observe arbitrary taps in other apps. You can select a short screen recording for local text recognition and review suggested steps. Video, contact information and message bodies are excluded from saved steps.

The Mac tab supports a saved, Mac-initiated Tailscale connection using the [development setup](MacPeer/README.md#remember-a-tailscale-pairing). Switching apps leaves a trusted connection open. Device lock, suspension, sleep and network changes can interrupt traffic. Resume Moot on both devices to reconnect. The manual phone-initiated mode remembers the Mac address and needs a new port and code check for each new connection. The [optional Mac peer](MacPeer/README.md) supports a private Tailscale address for the Mac connection. App Control still uses the helper on the iPhone. The Mac must start that helper again if it stops. For development, pass `--pair-tailscale MAC_IP` to the companion and `--pair-tailscale MAC_IP PORT` to the debug iPhone app. Compare and approve the codes on both devices.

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
| “Search Reddit for hiking” or “Find jazz on YouTube” | Review the query. Moot asks iOS to open the installed app using a universal link, without a browser fallback. Check the app yourself. Moot cannot verify results or interact with posts. |
| “Search Apple Music for Debussy” | Send the search using an Apple Music link. App Store and Maps searches also have dedicated links. |
| “Calculate 23 plus 19” | Show 42 locally. “Five times five” and “25 divided by 5” also run inside Moot. Calculator stays closed. |
| “Open example.org” | Confirm before opening a website outside Moot. iOS chooses the destination app. “Search the web for …” sends a search to DuckDuckGo. |
| “Draft message I’m on my way” | Open the iOS message editor with that text. Choose recipients and send it yourself. “Draft email …” works with a configured Mail account. |
| “Draft event Team lunch” | Fill the Calendar editor's title. Pick a time and save in the editor. |
| “Remind me to pack lunch” | Request Reminders access, add an undated item to the default list and check its identifier and title in a fresh store. |
| “Open Shortcuts” | Open Shortcuts without running anything. |
| “Run shortcut Morning Light” | Request an existing shortcut by name. Add “with input …” to include text. A shortcut callback does not verify every step. |

In **Phone → Add voice command**, connect an exact phrase to a shortcut that already exists on this iPhone. For example, make a shortcut in Shortcuts that opens your preferred notes app, then link “Open my notes” to it in Moot. Review the steps first. A shortcut can change data or share it with other people. The phrase and name stay in Moot’s local data.

**Settings → Listen for confirmation** is optional. A spoken request can start a second recording for “Run once” or “Cancel”. Nearby speech can confirm a request. Keep this off in shared spaces. Typed shortcut requests still require a separate decision. Shortcut and draft reviews expire after 45 seconds. App Control reviews expire after 30 seconds.

Speech uses installed on-device recognition where available. Tap the microphone to interrupt speech. Current-screen questions require a screenshot you select. Vision reads and marks the selection in Moot. It has no general view into other apps. iOS decides which app handles each link. An accepted link does not prove the destination displayed the intended content.

## Run and test

For offline speech, use Python 3 with NumPy and the pinned [Underdog Woof](https://huggingface.co/LoyalAI/Underdog-Woof) runtime. From `iphone/`, run `Scripts/pack-woof` to generate `App/Woof/model.bin` before building. It reads `/Applications/Moot.app/Contents/Resources/Woof` by default. Set `MOOT_WOOF_BUNDLE` to use another directory containing `underdog_woof/` and `woof_int8.npz`. Run `Scripts/test-woof` for a silent Catalyst test of long replies and cancellation.

[Voice by Underdog Woof](https://underdog.ai) · Copyright 2026 Conway. The native C++ port uses Accelerate and converted weights. The decoder derives from Kyutai’s Mimi. See the [credits](App/Woof/NOTICE) and [Underdog Non-Commercial License 1.0](App/Woof/LICENSE). Commercial use of the model or its audio requires a separate license.

Open [Moot.xcodeproj](Moot.xcodeproj) in Xcode 26 or later. Choose your development team, select an unlocked iPhone with Developer Mode and run **MootMobile**. The app retains the original mobile bundle identifier. There is no second Developer installation. The deployment target is iOS 18. Unified [Maps links](https://developer.apple.com/documentation/mapkit/unified-map-urls) require iOS 18.4 or later. The [Mac companion](MacPeer/README.md) is optional.

### Build the optional helper

From `iphone/`, run [`Scripts/build-trial`](Scripts/build-trial) with Git, Python 3, XcodeGen and the iOS SDK. The first run fetches [the pinned Stardive revision](https://github.com/DanielOu1208/stardive/tree/8fa7fbeda4468e36faa2881e6a627a3ad63b00f9) into `../.build/stardive`. Later runs require that checkout to be clean. Use `Scripts/build-trial --prepare-only NEW_DIRECTORY` to inspect the modified sources without building.

The script produces an unsigned `../.build/MootTrial/Debug-iphoneos/iCTRLUITests-Runner.app`. Development signing, provisioning, installing and starting the test runner from the Mac are separate steps. The runner is excluded from MootMobile. Its modified iCTRL service accepts local pairing and only three authenticated operations on this iPhone. The V3 readiness reply identifies the current helper process. Actions and disconnection must match that process. No general iCTRL commands or network access from other devices are enabled.

### Supervised tests

The **MootSupervised** Xcode session is a separate test path. Sign MootDriver and MootPad as well. The Xcode test runner is excluded from the normal app bundle.

1. To run disposable fixture tests, run MootPad once and stop it. Choose **MootMobile → Product → Test** to check reading, toggling, opening details, scrolling, typing and cancellation.
2. To test other apps, choose **MootSupervised → Product → Test** and keep Xcode connected. Use a test device and avoid private screens. Xcode can collect diagnostics. The Phone tab switches to supervised controls for this session.
3. Try “Show stopwatch” or “Calculate 23 plus 19”. Review the exact request. Confirm once, inspect the destination and return to Moot within a minute. Stop the test in Xcode to interrupt a gesture. Cancelling inside Moot discards pending feedback.
4. The three-minute test session uses the same [app list](Lab/DeviceCommand.swift). The driver checks Clock tabs and can attempt addition, multiplication and exact integer division in an idle Calculator. Language and layout changes can prevent a match.

The [reference study](../docs/iphone.md) covers Poki and iCTRL. MootMobile contains a client for the separate, restricted helper. It does not embed Poki’s automation engine or a general iCTRL server.

### Local checks

Run these commands from this directory. Regenerate the project with XcodeGen after editing project.yml.

```sh
Scripts/check
Scripts/window-check --run
Scripts/build MootMobile catalyst
```

Use `Scripts/check --without-icon` if the asset compiler reports a missing simulator runtime. This only checks unsigned bundles. For this fallback, run `Scripts/phone-icons` to render both sizes from the iOS Icon Composer source, include the files in the bundle and set the primary icon file to `AppIconMoot60x60` before signing. The Mac icon includes extra padding. For device installation, use development signing. Keep credentials, provisioning files and device identifiers outside the repository.

## Test record · 16 December 2026

See the [Stardive recording, public replies and runtime comparison](../docs/stardive-reference.md) for the native app test cases.

- **App build 9 with Moot Trial build 10, physical iPhone** — Calculator displayed **5 × 5 = 25** twice. Pairing survived a helper restart without another approval. The Mac still starts the helper. Unplugged operation and recovery after a phone reboot remain unverified.
- **0.5.6 build 25** — Build 24’s helper opened Instagram Home instead of the requested account. The standalone Moot app link reached the profile. Build 25 uses that route for account checks and reports the number of readable UI elements without logging their content.
- **0.5.6 build 24** — The iPhone app and separate helper compiled and passed local signature verification. All 87 unit tests, 12 Catalyst smoke groups and 5 offline peer suites passed. Tests include a ten-post request, progress across batches, duplicate and missing posts, and usernames containing “verified”. These checks do not establish that a live Instagram grid is readable, that any post was liked, or that a live Tailscale session connected.
- **0.5.6 builds 18–21** — On the wireless iPhone 13, Moot sent a native X swipe and the mirrored timeline moved. The helper found no readable labels or OCR text, so its own verification failed and it did not tap Like. The YouTube Home screen exposed no verified Shorts tab. On build 21, the typed request “Bring Instagram to the foreground” used OpenRouter in the background. Instagram appeared in Mirroring, the helper returned opened and Moot displayed “Instagram opened.” No live speech or real message send was tested.
- **0.5.6 app build 14** — After the owner approved the runner, both X and YouTube opened on the physical phone. X showed its Home timeline but the helper could not identify it. YouTube stayed on Home following a Shorts tab tap. Both attempts stopped without reporting a successful swipe. These failures prompted a local visual fallback and checks for delayed loading.
- **0.5.6 app build 13** — 68 Swift unit tests and 11 Catalyst smoke groups passed. All seven example phrases went through the assistant as typed requests and injected transcripts. The tests checked the destination reviews or the unpaired launch instructions. The separate physical test opened YouTube with “street photography” in its search field and a results page. The other app searches were not verified on device. Continuous listening now stops when the engine delivers no input signal for four seconds.
- **0.5.6 app build 12** — With USB unplugged and the existing helper running, the reviewed Clock request reached the Stopwatch tab in 4.438 seconds of helper time. The phone showed the expected result and Moot reported it correctly. A message command with no recipient stopped before Contacts or Messages. Mirroring reported the microphone unavailable even though Moot showed Listening. Swift tests used synthetic contacts and commands. Shortcut activation, voice review and wake phrases were tested with simulated inputs. No message was sent by the test harness. Physical voice activation, a configured sending shortcut, remote Tailscale and screen recording recognition need separate checks.
- **0.5.5 app build 11** — With USB disconnected, iPhone Mirroring showed the Watch and Learn controls and a one-step Instagram routine. The helper reported Instagram and Messages launches. The draft matched the requested words. The phone owner sent it manually. Delivery was not measured.
- **0.5.4 app build 10, wireless** — After unplugging USB and reopening Moot, the running helper opened Calculator. “Calculate 23 plus 19 in Calculator” displayed 42. An original Woof sentence played through Mirroring. This used a running helper and Wi-Fi. No physical iPhone microphone test or independent cold start was performed.
- **0.5.4 app build 10** — On a physical iPhone 13 with Trial 11, typed “Open iMessage” and “Open YouTube” each passed review and reached the requested foreground app without pairing again. The helper took 542 ms and 1,883 ms respectively, excluding typing and review. No messages were sent. 54 Swift unit tests and nine Catalyst smoke checks passed. The checks used injected transcripts, simulated shortcut callbacks and synthetic helper receipts. They covered strict voice decisions, draft review and changes, forged callbacks, treating provider output as text and clearing drafts on lock. Phone testing of the other listed apps, social searches, reply workflows and voice review is pending.
- **0.5.3 build 8** — The App Control instructions describe source behavior. Pairing, recovery after restarting either process, revocation, live actions and unplugged use still need device verification for this build.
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
- **Still unverified** — Live microphone, background speech, wake phrase, AssistiveTouch, Voice Control, voice confirmation, provider account reply, actual shortcut workflows, other external destinations, saving to Reminders, message, email and Calendar editors, the separate MootSupervised tests, pairing revocation and VoiceOver. No simulator run, App Store review or broad iOS automation claim.
