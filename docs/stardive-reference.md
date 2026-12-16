# What the Stardive demo shows

The [original video](https://x.com/imnotchalk/status/2133065780858343562?s=12) shows a person speaking while ordinary iPhone apps are in front. The useful product test is whether the requested result appears in the right app and the person can interrupt. An answer inside Moot only proves the calculation.

## Visible results

| Time in the 36.3 second recording | What is visible | What a repeat must check |
| --- | --- | --- |
| Start | The Home Screen says “Automation Running” and gives a two-volume-button stop instruction. | Start a visible session, stop it independently and verify no input follows. The video does not test stopping. |
| 4.5–7.2 s | Calculator opens at 0 and displays 5 × 5 with a result of 25. | Verify the foreground app, expression and result. An answer of 25 alone cannot pass this task. |
| 8–24 s | Google Translate displays English “hello” translated to Chinese. The language picker opens, then the Japanese translation こんにちは appears. | Change the target language without losing the source text. Verify both language and translation. |
| 24–36.3 s | ChatGPT opens. A question about the fastest car sold in Canada appears in the composer. It is still a draft in the last frame. | Verify the exact draft in the intended field. Leave it unsent unless the user asks to send. |

The recording does not demonstrate a cold start without a computer, unrestricted listening, a permanent overlay, the result of sending the draft or a reproducible latency benchmark.

## What the replies add

The author says the setup uses [Developer Mode](https://x.com/imnotchalk/status/2133093022963568735), [requires no jailbreak](https://x.com/imnotchalk/status/2133129931215507833) and selects a [fast OpenRouter endpoint](https://x.com/imnotchalk/status/2133166177920995719). The author also [linked the source](https://x.com/imnotchalk/status/2133148223820960071). These are setup and routing claims. The video alone cannot establish them.

One [reply asks for a result without specifying Calculator](https://x.com/_marc_bohm_/status/2133154335836037466). Moot can do that locally. Naming Calculator adds a requirement to use that app. Other replies raise [safety](https://x.com/goodnewsmanuel/status/2133115439450341408) and [consumer suitability](https://x.com/YossiOfficial/status/2133070599866007855). For Moot, keep the session visible, stop on a target change and wait for explicit approval before consequential actions.

## Installation and runtime are separate

The [published setup](https://github.com/DanielOu1208/stardive/blob/8fa7fbeda4468e36faa2881e6a627a3ad63b00f9/README.md) calls for Xcode 27, signing, iOS 27, Developer Mode, a USB connection and a separate iCTRL automation runner. A Mac starts the runner. The user approves pairing. The author says the cable can then be removed while the runner stays alive. Restarting the phone requires the Mac again. I did not install or pair this runner.

- The [runner client](https://github.com/DanielOu1208/stardive/blob/8fa7fbeda4468e36faa2881e6a627a3ad63b00f9/Core/RunnerClient/Sources/RunnerClient/RunnerClient.swift) uses a paired local connection. The helper supplies the ability to interact with other apps.
- The [session code](https://github.com/DanielOu1208/stardive/blob/8fa7fbeda4468e36faa2881e6a627a3ad63b00f9/App/SessionController.swift) uses speech and model services. Soniox streaming sends audio off the phone. Apple speech is an alternative. Remote inference can expose transcripts, screenshots and screen text to providers. Enabling this needs a clear disclosure and user choice.
- The [agent loop](https://github.com/DanielOu1208/stardive/blob/8fa7fbeda4468e36faa2881e6a627a3ad63b00f9/Core/AgentLoop/Sources/AgentLoop/AgentLoop.swift) starts work on partial speech, waits for final text to type, and cancels on new speech. Batches can limit interruption. Flagged actions have a cancellation countdown. In Moot, silence must never approve a sensitive operation.
- [Screen trust](https://github.com/DanielOu1208/stardive/blob/8fa7fbeda4468e36faa2881e6a627a3ad63b00f9/Core/AgentLoop/Sources/AgentLoop/ScreenTrust.swift) expires after changes such as navigation or scrolling. [Activity status](https://github.com/DanielOu1208/stardive/blob/8fa7fbeda4468e36faa2881e6a627a3ad63b00f9/App/IslandController.swift) uses a Live Activity. A design for iPhone 13 needs controls accessible without a Dynamic Island.

## Moot evidence and limits

The [Moot phone build](../iphone/README.md) opens reviewed web links externally. Ordinary arithmetic runs in Moot. The [Calculator trial](../iphone/README.md#calculator-trial) requires a separate Mac-started helper and approval of the **Moot Calculator** pairing notification. Pairing lasts up to ten minutes. The helper must remain active. Operation after unplugging is unverified.

Moot 0.5.1 build 6 was installed on an iPhone 13. Build 5 verified a long Juno reply on that phone. Separate offline Catalyst tests generated long replies with both Juno and Mira using [Underdog Woof](https://underdog.ai). The app can request a 45-second Lock Screen listening indicator. No live Calculator result, Google Translate change, ChatGPT draft or disconnected relaunch has been verified for build 6.

The 0.5.0 source adds [reviewed translation shortcuts](../iphone/README.md#translate-and-change-languages-by-voice). It supports changing the target language while retaining the original text, before approval or after a matching result. The Catalyst test used a simulated callback. It provides no evidence of tapping Google Translate controls. A phone test needs two configured shortcuts, fresh confirmation for each language, observation of the returned text and a separate check of translation quality.

For the repeat, stop the development session, unplug and reopen Moot. Ask for five times five, then specifically request Calculator. Record which app is visible at each step. A local answer, a shortcut handoff and verified native taps are separate outcomes. Use a disposable draft for any typing test and leave it unsent.
