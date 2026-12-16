# Voice checks on a Mac

Run these commands in a Moot checkout after setup. They use the local speech models. No commands reach an app, a tool or a conversation provider.

```bash
runtime="$HOME/Library/Application Support/MootVoice"
"$runtime/venv/bin/python" tests/voice_benchmark.py --models "$runtime" --name holdout
"$runtime/venv/bin/python" tests/voice_mic_trial.py --synthetic
"$runtime/venv/bin/python" tests/test_voice_cues.py
```

The batch check synthesizes 24 English phrases and eight keyboard-noise samples. It writes synthetic fixtures and a score report to the ignored `.build/eval` folder. Batch time excludes speech duration and live previews.

The timed check replays four phrases, one silent sample and one keyboard sample at normal speed. It runs the live preview, interruption and final recognition paths. A sleeping task stands in for ongoing work. Recognized text goes to a counter.

The button check compiles the app’s actual tone generator. It tests each tone alone at three gain levels and several input packet sizes, then mixes the same sounds with synthesized “Stop” requests. The test uses audio buffers directly and leaves speakers and microphone off.

## Playback and interruption

Run `bash scripts/test.sh` for the playback guard, live captions and close-window regressions. The worker speech test feeds the original synthesized reply back into the listener, injects a spoken Stop, and checks that the pending action cannot be confirmed afterwards. The guard tests also simulate incorrect transcriptions, a stale stop, an echoed confirmation and a mic toggle during playback.

For a manual check, enable the mic, select **Preview voice** and keep quiet until Listening returns. Verify that the complete sentence plays once and no new prompt appears. Repeat while saying **Stop**. Wait for Listening before starting another request. Ordinary speech is discarded during playback and the following 300 milliseconds. Do not rely on an interruption to undo a completed action.

In local testing, three simulated room echoes of Juno saying “System Settings is in front” used delays of 30, 120 and 240 milliseconds with different gains and playback rates. No extra request or interruption occurred. A separate installed-worker test enabled simulated input during preparation, completed the 2.4 second Juno preview and returned to Listening. The physical mic-and-speaker test lost its connection. A complete live conversation remains unverified.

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
