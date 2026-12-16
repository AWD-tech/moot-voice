# Moot

Moot is a floating voice assistant for Apple silicon Macs. Ask about the front window, draw over a control, or review a sequence of desktop actions before running it. Tap the microphone once to talk. During playback, say “Stop” to interrupt. Wait for Listening before giving a new command. This keeps speaker echo out of ordinary commands and confirmations.

A fresh install uses **Local** for commands and **System** for spoken replies. Those features work without a provider account.

**1.5.0 preview** · [Read the test results and known limitations](docs/behavior.md) before relying on Moot for hands-free access.

## Install from source

Use macOS 26 or later, the Xcode Command Line Tools and [uv](https://docs.astral.sh/uv/getting-started/installation/). If needed, run `xcode-select --install` and, with Homebrew, `brew install uv`.

```sh
git clone https://github.com/AWD-tech/moot-voice.git
cd moot-voice
bash setup.sh
```

Setup builds and signs Moot locally, downloads the speech models and installs a Python 3.13 environment in `~/Library/Application Support/MootVoice`. It opens the app from `/Applications` or, if you lack write access there, `~/Applications`. To update, quit Moot, pull the latest source and rerun setup.

Worker updates reuse the signed app when its native sources match. When setup replaces an existing app, it archives the previous bundle as a verified ZIP under `~/Library/Application Support/MootVoice/backups`. Keep the backup zipped until you need to restore it.

Source builds use ad hoc signing by default. macOS can require new approval when that signature changes. If you have a code signing certificate, you can set `MOOT_SIGN_IDENTITY` to its 40-character SHA-1 fingerprint and optionally set `MOOT_SIGN_KEYCHAIN` to the keychain path when running setup. Keep using the same identity for native updates. Setup checks the [designated requirement](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements) before replacing a certificate-signed app.

## First launch

Choose **Allow** for each feature you want. macOS may ask you to turn on Moot in **System Settings → Privacy & Security**.

| Permission | What it enables |
| --- | --- |
| Microphone | Local speech recognition while the mic is on. You can also type. |
| Camera | Optional. A reviewed camera rule uses local motion tracking. |
| Screen & System Audio Recording | Read visible text in the front window and locate labels. |
| Accessibility | Inspect controls, click and type in other apps. |

Choose **Continue for now** to skip a permission. Return through **Moot → Settings → Permissions**. If a switch is already on and Moot still asks for access, choose **Reopen Moot**. A change to the signed executable can require fresh approval. Keep a single installed copy. If an older installation still appears in Accessibility, remove the stale Moot entry with **−**, add your installed Moot with **+**, and enable it. Reopen Moot when you are ready to end the current voice session.

## Try it

Open a window with a visible Search field. Tap the microphone or press **Control–Option–Space**. Pause between requests.

| Say | Expected behavior |
| --- | --- |
| “Can you see my screen?” | Check local access and the foreground app. Permissions alone cannot guarantee readable text. |
| “Identify the focused app” | Ask macOS for its name. “What about now?” checks again. |
| “Did that work?” | Recheck the last window change or verified single-field edit, or report what Moot could verify at the time. |
| “What’s currently shown on screen?” | Name the front app. Say “Tell me more” for details. |
| “What did I just ask?” | Hear the last eligible request. Say “Retry” or “Try again” after a failed lookup. |
| “Close System Settings” | Close a single verified, unprotected System Settings window with automatic simple actions enabled. Other window closes require review. |
| “Can you minimize it?” | Minimize the window just identified. “Bring it back” restores it. |
| “What PDF is open?” | Name the open PDF. Bring it to the front in Preview and say “Read the PDF” to hear visible text. |
| “Watch my screen” | Follow changes locally. Switch windows, then ask “What changed?” |
| “Circle the Wi-Fi checkbox” | Draw around the named control. If the visible control has a unique accessible identity, the mark follows small movements. |
| “Is it on?” | Read the marked switch or checkbox. “Turn it on” checks before pressing and verifies the new value. Some controls require a direct request and review. |
| “Pause task” | Pause a plan. Ask “What steps are left?” or “Change step two to click Details.” |
| “Resume task” | Show the remaining steps for fresh review. If the previous action might have run, Moot stops the plan. |
| “Circle Search” | Draw around a matching label. Say “Clear marks” to erase it. |
| “Open Calculator, then minimize it” | Hear the plan. Say **Confirm** or **Cancel**. |
| “Stop” | Interrupt a reply and stop watching. Tap the mic again to mute it. |

Say **“Can you minimize the open ChatGPT app?”** for a single direct action. Say **“Run sequence 3”** to switch to ChatGPT, minimize its window and bring it back. Use **“Find sequences for Preview”** to explore more.

- [13,138 linked sequences and offline search](docs/sequences.md)
- [What Moot verifies and where it stops](docs/verification.md)
- [Voice tools, drafts and trusted MCP connections](docs/tools.md)
- [Skillboy, skills.sh and installed skills](docs/skills.md)

The retry feature keeps one short request in memory, available for five minutes. It accepts ordinary questions and named minimize, hide, restore and System Settings close requests. Retry looks up the target again. Once Moot has attempted a window change, name the target again to request another change. You can still ask what you said. Stop, Clear, changing providers and starting a new review clear retry memory. Dictation and approvals cannot be replayed. For pending text, say **“Read back my text”** before confirming.

Moot uses a local window reference for up to two minutes. A new topic or Stop clears the conversation’s reference. A focus question needs only an app name. Reading labels, capturing pixels and changing a window each need their own checks.

Review shows the action and target app for a single click or text insertion. Confirmation expires after 45 seconds. If the reviewed window, control or text selection changes, ask again. For consequential controls, name the action directly and review it separately. A change to a button cannot prove delivery of a message, payment or other external result.

**Settings → Button sounds** turns interface cues on or off. A rising pair means the mic started. A falling pair means the mic stopped. A swish means a request was submitted. Stop, confirmation and ordinary taps each have their own sound. These cues are separate from the voice picker.

**Quick actions** includes Pause task and Resume task. Paused plans stay in memory for up to two minutes. Stop and Clear discard them. A spoken “Read back my text” plays a pending single-field dictation aloud before you confirm. Use this only where other people can safely hear it.

Use **Quick actions → Draw** for freehand marks. Press **Escape** to finish. Click the eye to stop watching without turning off the microphone.

**Control–Option–Period** stops a task. Completed actions remain in effect. Some simple commands can run immediately. Turn off **Settings → Customize shortcuts → Run simple commands immediately** if you want to review them first.

## Hands-free controls

- Ask “What can I click?” to hear verified control types and common labels. Ask “What is number two?” to hear that choice again. Say “Show numbers” and then “Click number one.” Moot can identify up to nine visible, distinct controls. When the view changes, ask for fresh numbers.
- Try “Open Motion settings” to locate an option. Moot can open selected English Settings pages and point at a visible label. This command never toggles a preference.
- Say “Open Documentation link” on a supported public page in Chrome or Safari. Check the exact address before confirming. This path only supports specific HTTPS documentation routes.
- Say “Queue task click Search then click Details”, “List tasks”, then “Start next task”. Queued plans are local to this session. Each plan needs a new review.
- Say “When I clap, clear marks.” Review the rule and give three separate examples with the microphone on. Claps and whistles can be trained. A nod, wave or demonstrated hand path needs camera approval. Camera recognition is experimental.
- Moot saves one rule and can store a numerical sound profile in your local runtime. The allowed actions are scrolling up or down, minimizing the focused window, naming the focused app and clearing marks. Stop disarms the rule. Say “Show trigger status”, “Enable trigger” or “Forget trigger”. It starts paused after relaunch. Make sure the visible target is safe before enabling a rule.
- In a review, use the Confirm button or say “Confirm” after the review appears. A saved shortcut cannot approve an action. A correction, a changed selection or a changed window may require a fresh review.

## Privacy and limits

- Skill discovery can send a topic to public directories. Applying a skill sends its instructions and your task to the chosen provider after confirmation. External tools require local configuration.

- Screen watching requires Accessibility. It follows the front window on the display containing the largest part of that window. Protected focus interrupts watching. Image reading needs Screen Recording and a verified focus check through Accessibility. It can miss image-only changes, hidden content or ambiguous labels. Stop watching before opening sensitive material.
- The local speech and screen readers process audio and window content in memory. Speech recognition targets English. Preview text can change as you finish a sentence. Check the proposed action before approving it.
- Local mode recognizes desktop commands. For general chat, choose **OpenRouter**, **Codex**, **Antigravity** or **Grok** in Settings. OpenRouter uses your existing OpenCode sign-in. The other integrations need their signed-in command-line tools (`codex`, `agy` or `grok`). Requests and conversation text can go to the selected provider. Moot keeps screen reading separate from chat.
- Steps can stop if focus changes or a control cannot be verified. A visible label and a unique target work best.

## Optional voices and visual control

Moot uses macOS Accessibility and local text recognition. It stops when it cannot verify a target. Automatic handoff to Dexter is disabled because the pointer interface cannot guarantee a match to the reviewed control. The [optional setup guide](docs/optional.md) covers eSpeak NG and the separate Dexter installation.

**Juno and Mira** each offer Original, Low and Bright playback. The four variations adjust speed, pitch and tone. Use the [offline voice installation option](docs/optional.md#juno-and-mira) to bundle all six choices.

[Voice by Underdog Woof](https://underdog.ai). These optional voices use [Underdog Woof](https://huggingface.co/LoyalAI/Underdog-Woof) under a [separate noncommercial license](https://huggingface.co/LoyalAI/Underdog-Woof/blob/main/LICENSE). Commercial use requires a separate license.

## Test

After setup, run `bash scripts/test.sh` for permission UI checks with simulated states, command parsing and speech tests with synthesized audio. To exercise disposable windows and real macOS controls, run `bash scripts/test.sh --live` in a graphical session. The terminal running those tests may need separate macOS permissions.

See [voice and sound tests](docs/voice-testing.md) for separate generated speech and opt-in microphone checks.

For the native composer trial, build locally with `bash scripts/build.sh`, then run `bash scripts/test-composer.sh`. This opt-in test briefly focuses a disposable Mac window and presses controls in an isolated copy of the local app. See [how the trial checks the result](docs/verification.md#native-composer-trial).

## License

Moot’s code is [MIT licensed](LICENSE). See [credits and upstream licenses](CREDITS.md) for model, library and design acknowledgments.
