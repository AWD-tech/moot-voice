# Moot

Moot is a floating voice assistant for Apple silicon Macs. Ask about the front window, draw over a control, or review a sequence of desktop actions before running it. Tap the microphone once to talk. Speak over a reply to interrupt it.

A fresh install uses **Local** for commands and **System** for spoken replies. Those features work without a provider account.

## Install from source

Use macOS 26 or later, the Xcode Command Line Tools and [uv](https://docs.astral.sh/uv/getting-started/installation/). If needed, run `xcode-select --install` and, with Homebrew, `brew install uv`.

```sh
git clone https://github.com/AWD-tech/moot-voice.git
cd moot-voice
bash setup.sh
```

Setup builds and signs Moot locally, downloads the speech models and installs a Python 3.13 environment in `~/Library/Application Support/MootVoice`. It opens the app from `/Applications` or, if you lack write access there, `~/Applications`. To update, quit Moot, pull the latest source and rerun setup.

## First launch

Choose **Allow** for each feature you want. macOS may ask you to turn on Moot in **System Settings → Privacy & Security**.

| Permission | What it enables |
| --- | --- |
| Microphone | Local speech recognition while the mic is on. You can also type. |
| Screen & System Audio Recording | Read visible text in the front window and locate labels. |
| Accessibility | Inspect controls, click and type in other apps. |

Choose **Continue for now** to skip a permission. Return through **Moot → Settings → Permissions**. If a switch is already on and Moot still asks for access, choose **Reopen Moot**. A change to the signed executable can require fresh approval. Keep a single installed copy.

## Try it

Open a window with a visible Search field. Tap the microphone or press **Control–Option–Space**. Pause between requests.

| Say | Expected behavior |
| --- | --- |
| “What’s currently shown on screen?” | Name the front app. Say “Tell me more” for details. |
| “Can you minimize it?” | Minimize the window just identified. “Bring it back” restores it. |
| “What PDF is open?” | Name the open PDF. Bring it to the front in Preview and say “Read the PDF” to hear the text. |
| “Watch my screen” | Follow changes locally. Switch windows, then ask “What changed?” |
| “Circle Search” | Draw around a matching label. Say “Clear marks” to erase it. |
| “Open Calculator, then minimize it” | Hear the plan. Say **Confirm** or **Cancel**. |
| “Stop” | Interrupt a reply and stop watching. Tap the mic again to mute it. |

Say **“Can you minimize the open ChatGPT app?”** for a single direct action. Say **“Run sequence 3”** to switch to ChatGPT, minimize its window and bring it back. Use **“Find sequences for Preview”** to explore more.

- [13,138 linked sequences and offline search](docs/sequences.md)
- [Voice tools, drafts and trusted MCP connections](docs/tools.md)
- [Skillboy, skills.sh and installed skills](docs/skills.md)

Moot retains a local reference to the window it named for up to two minutes. A new topic or Stop clears it.

Use **Quick actions → Draw** for freehand marks. Press **Escape** to finish. Click the eye to stop watching without turning off the microphone.

**Control–Option–Period** stops a task. Completed actions remain in effect. Some simple commands can run immediately. Turn off **Settings → Customize shortcuts → Run simple commands immediately** if you want to review them first.

## Privacy and limits

- Skill discovery can send a topic to public directories. Applying a skill sends its instructions and your task to the chosen provider after confirmation. External tools require local configuration.

- Screen watching follows the front window. It can miss image-only changes, hidden content or ambiguous labels. Stop watching before opening sensitive material.
- The local speech and screen readers process audio and window content in memory. Speech recognition targets English. Preview text can change as you finish a sentence. Check the proposed action before approving it.
- Local mode recognizes desktop commands. For general chat, choose **OpenRouter**, **Codex**, **Antigravity** or **Grok** in Settings. OpenRouter uses your existing OpenCode sign-in. The other integrations need their signed-in command-line tools (`codex`, `agy` or `grok`). Requests and conversation text can go to the selected provider. Moot keeps screen reading separate from chat.
- Steps can stop if focus changes or a control cannot be verified. A visible label and a unique target work best.

## Optional voices and visual control

See the [optional setup guide](docs/optional.md) for eSpeak NG and [Steelman Labs Dexter-1](https://github.com/Steelman-Labs/dexter), a local visual fallback that can process screenshots and control the pointer.

**Juno and Mira** · [Voice by Underdog Woof](https://underdog.ai). These optional voices use [Underdog Woof](https://huggingface.co/LoyalAI/Underdog-Woof) under a [separate noncommercial license](https://huggingface.co/LoyalAI/Underdog-Woof/blob/main/LICENSE). Commercial use requires a separate license.

## Test

After setup, run `bash scripts/test.sh` for permission UI checks with simulated states, command parsing and speech tests with synthesized audio. To exercise disposable windows and real macOS controls, run `bash scripts/test.sh --live` in a graphical session. The terminal running those tests may need separate macOS permissions.

## License

Moot’s code is [MIT licensed](LICENSE). See [credits and upstream licenses](CREDITS.md) for model, library and design acknowledgments.
