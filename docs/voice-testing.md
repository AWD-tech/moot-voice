# Voice checks on a Mac

Run these commands in a Moot checkout after setup. They use the local speech models. No commands reach an app, a tool or a conversation provider.

```bash
runtime="$HOME/Library/Application Support/MootVoice"
"$runtime/venv/bin/python" tests/voice_benchmark.py --models "$runtime" --name holdout
"$runtime/venv/bin/python" tests/voice_mic_trial.py --synthetic
"$runtime/venv/bin/python" tests/voice_quiet_trial.py
"$runtime/venv/bin/python" tests/test_voice_cues.py
```

The batch check synthesizes 24 English phrases and eight keyboard-noise samples. It writes synthetic fixtures and a score report to the ignored `.build/eval` folder. Batch time excludes speech duration and live previews.

The timed check replays four phrases, one silent sample and one keyboard sample at normal speed. It runs the live preview, interruption and final recognition paths. A sleeping task stands in for ongoing work. Recognized text goes to a counter.

The button check compiles the app’s actual tone generator. It tests each tone alone at three gain levels and several input packet sizes, then mixes the same sounds with synthesized “Stop” requests. The test uses audio buffers directly and leaves speakers and microphone off.

## Playback and interruption

Run `bash scripts/test.sh` for the playback guard, live captions and close-window regressions. The worker speech test feeds the original synthesized reply back into the listener, injects a spoken Stop, and checks that the pending action cannot be confirmed afterwards. The guard tests also simulate incorrect transcriptions, a stale stop, an echoed confirmation and a mic toggle during playback.

For a manual check, enable the mic, select **Preview voice** and keep quiet until Listening returns. Verify that the complete sentence plays once and no new prompt appears. Repeat while saying **Stop**. Wait for Listening before starting another request. Ordinary speech is discarded during playback and the following 300 milliseconds. Do not rely on an interruption to undo a completed action.

In local testing, three simulated room echoes of Juno saying “System Settings is in front” used delays of 30, 120 and 240 milliseconds with different gains and playback rates. No extra request or interruption occurred. A separate installed-worker test enabled simulated input during preparation, completed the 2.4 second Juno preview and returned to Listening. An initial hardware trial lost its connection. Later trials are recorded below.

## Quiet speech and retry

The quiet trial scales two synthesized English voices to RMS levels of 0.00055, 0.0011 and 0.0045, then adds seeded noise at 0.00008. Six commands and six short dictations run at each level. Word edits include number formatting. “Ten” transcribed as “10” counts as one edit. The trial also sends four quiet utterances through the listener with a simulated window. It checks a denied lookup, recall, a fresh lookup and one dispatch, then refuses a second dispatch.

On an Apple silicon Mac with macOS 26.4, the original detector missed all 12 commands at the lowest level. With bounded gain and adjusted short-utterance decoding, the listener detected all 72 samples. These are development examples, with repeated phrases across levels.

| Synthetic samples | Exact requests | Word edits |
| --- | --- | --- |
| Low-volume commands | 35/36 | 2/108 |
| Low-volume dictation | 23/36 | 16/306 |
| Separate standard-volume holdout | 24/24 | 0/125 |

One “Retry” became “We try.” Other errors included “folder” becoming “solder” and “Type” becoming “Ty.” Six dictation failures were number formatting. None of eight synthetic keyboard tracks produced a caption or request. Four timed requests finished correctly with a median of 421 ms from the end of speech to the transcript. These figures do not measure a particular person's voice.

Woof gets a spoken spelling of “ree-try” for the single word “retry.” Generated Juno and Mira audio decoded as “retry” in the test sentence. Automatic transcription also recognized the original spelling, so a listener still needs to judge the pronunciation.

## Optional speaker and microphone conversation

Run in a quiet room with the app's own listening session stopped. This opt-in test plays audible prompts and replies. Use a terminal that has microphone permission. The test helper uses the app's VoiceAudio code. It keeps mic samples in memory, limits requests to fixed phrases and disables desktop dispatch. The helper exits after 85 seconds at most.

```bash
runtime="$HOME/Library/Application Support/MootVoice"
"$runtime/venv/bin/python" tests/voice_room_trial.py --live-room
```

The default uses local help. Add `--codex` to send three predefined geography questions and their conversation history to your configured Codex provider. Use `--source` to test the checkout worker. The test checks the transcript, answer, player completion and acoustic correlation with the recorded input.

On the built-in MacBook Air speakers and microphone, one earlier run stalled on a follow-up. A later run completed France, Italy and Spain in 47.1 seconds with Paris, Rome and Madrid in the answers. All three Juno replies reached playback completion. The microphone matched each reply and there were no extra requests. System speech generated the questions. This run preceded the quiet speech and retry changes. Human speech with the latest worker is still unverified.

A separate live “Close System Settings” trial reproduced a false negative when the app exited. After the fix, Moot reported “Window closed” and the process was gone. The harness retained an outdated app reference and marked the run failed. A follow-up with a pause verified the close by process lookup, but picked up an unexpected extra transcript and ended before playback finished. That trial failed. Chrome selection, permission denial and retry were checked with simulated targets. Live Chrome control from the updated app remains unverified.

The short-command path and longer pauses for incomplete speech were informed by OpenSkydive's public [command parser](https://github.com/nafisfaysal/OpenSkydive/blob/3fdacc372ddf80f18f7cb0e863e9c843c08784a5/Sources/OpenSkydive/Commands.swift) and [speech boundaries](https://github.com/nafisfaysal/OpenSkydive/blob/3fdacc372ddf80f18f7cb0e863e9c843c08784a5/Sources/OpenSkydive/SpeechBoundary.swift). Moot checks its own target identity and outcome.

## Optional microphone check

Use this only when you want to speak aloud. Run it in an interactive terminal.

```bash
"$HOME/Library/Application Support/MootVoice/venv/bin/python" tests/voice_mic_trial.py --microphone
```

The runner compiles a temporary helper from Moot’s audio input code. macOS may request microphone permission for the terminal. Press Return before each of six trials. Wait for the listening message, then follow the prompt. Each trial runs for six seconds. Press Control-C to end the check early. The runner keeps microphone audio and transcripts in memory and prints aggregate results only.

## Interpret the results

- **Exact requests** counts single submissions matching the phrase after normalizing case and punctuation.
- **Onset to interrupt signal** estimates time from the first active audio packet to the worker requesting a stop. The measured signal precedes any physical speaker or mouse response.
- **End to correct transcript** estimates time from the last active packet to a correct final transcript. It includes waiting for silence. Both estimates use an RMS threshold of 0.006. Background noise can shift either estimate.
- **False requests, previews and interruptions** count noise trials with each event. A missed interruption indicates that the worker did not signal a stop during a speech trial.

Check the sample count beside each median and 95th percentile. Four spoken phrases give a quick local check. Collect a larger set across speakers, microphones and rooms before estimating everyday accuracy. Use the separate [composer trial](verification.md) for real desktop actions.
