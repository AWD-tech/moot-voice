# Moot 1.5.0 preview · Mac test report

December 16, 2026 · One Apple silicon Mac with 8 GB RAM, macOS 26.4, English UI and one physical display. These are development trials across revisions. Retests on the same tasks measure fixes. They cannot estimate success rates on other users’ Macs.

The closest public reference for Moot’s command and review workflow is [Skydive on Mac](https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac). It describes typed and spoken work, taking action during speech, intervention and on-screen guidance. [HeyClicky for Mac](https://www.heyclicky.com/for-mac) and its [changelog](https://www.heyclicky.com/changelog) are useful references for visual help and follow-ups. Moot has local suggestions, voice preview and numbered controls. Its general visual reasoning, mid-sentence execution and recovery across apps remain limited. This comparison uses published behavior. There was no head-to-head benchmark or access to either product’s internals.

## Practical outcomes

See [individual outcomes](test-results.json). A focused title alone earns no credit. The tests use separate fixtures and the same production handlers as Moot. Only the native composer trial below covers the whole typed interface.

| Attempt | Observed result | Limits |
| --- | --- | --- |
| 25 Settings navigation and pointing tasks | 18/25 initially, 23/25 after fixes. Verified the page, readable heading, target, point and reported value where applicable. | General and Shortcut failed. No control was pressed or preference changed. |
| 20 public sites in isolated Chrome profiles | 7/20 initially, 12/20 after retrying misses. Each counted success followed the reviewed link and verified the expected HTTPS address in the same window. | Several targets were missing, ambiguous or moved. Some sites never yielded the expected page. A final address alone does not prove that all content loaded. |
| 24 app candidates | 7 content or view tasks verified, plus 5 window-only round trips. | 12 further apps were skipped, interrupted, timed out or lacked evidence. A substitute window task cannot satisfy a failed content task. |
| 20 human-verification prompts | 20/20 local handoffs. | Synthetic routing checks only. No live CAPTCHA was attempted or solved. |
| 20 public ARC-AGI-1 evaluation tasks | 3/20, then 4/20, then 4/20. Final run had 15 abstentions and one incorrect grid. | Experimental standalone rule search. These scores do not measure Mac control or the chat providers. |

Only the Settings series reached 90% for a live task group. This preview is unsuitable as the sole way to operate a computer.

- **App content and views.** Dictionary accepted a search for quartz. TextEdit and Script Editor selected text and then the last character in disposable files. Clock changed tabs and returned. System Information scrolled with a measured change. QuickTime exposed a meeting time in a generated video. Chrome changed a checkbox and heading, then inserted “Mist” before “Cloud” with the expected text and caret.
- **Window effects.** Chess, Blender, Calculator, Activity Monitor and Tips minimized and restored. The test could not verify arithmetic or the intended searches in the last three apps. No Blender modeling task passed.
- **No credit.** Logic Pro timed out. Photoshop and Preview were already open, so the harness left existing sessions alone. Font Book was interrupted. FileMerge reported a protected or edited view. Grapher, Icon Composer and Automator lacked verified effects. Aseprite and Xcode lacked an eligible document window. Audio MIDI Setup and ColorSync Utility were still open from earlier checks.
- **Grid benchmark.** [ARC-AGI-1 source](https://github.com/fchollet/ARC-AGI/tree/399030444e0ab0cc8b4e199870fb20b863846f34) was pinned by SHA-256. The harness sorts evaluation filenames, takes the first 20 and supplies only training pairs and a test input to a separate process. Every cell must match. The same public subset was used repeatedly.

## Voice, safety and maintenance

Synthetic speech matched 24/24 phrases with zero submissions on eight simulated keyboard samples. The cue check used 216 isolated trials and 18 overlaps with synthesized Stop. The timing tests measure local signal processing. A microphone signal check alone cannot establish a person’s recognition accuracy. Camera tests inject landmark movements. Physical gestures, accents, background conversations, screen readers running concurrently, multiple physical displays, Spaces, forced kills and other hardware need separate trials.

The default installer checks platform compatibility and pins Python package hashes. A dependency audit of 49 packages reported no known advisories. Bandit flagged the subprocess import and the optional local Woof command at low severity. The command uses a fixed path, an argument list and stdin. Only install a trusted local voice runtime. These are defensive checks. External penetration testing and independent security certification remain outstanding.

The Mac trials use synthetic documents or public pages. Avoid running them while doing other work. They need a graphical session, permissions for the launching process and a separate development checkout. The app harnesses skip existing sessions and stop after physical input. Some public pages and native labels change over time.

```sh
bash scripts/test.sh --live
bash scripts/test-composer.sh
export PYTHONPATH="$PWD/worker:$PWD/tests"
py="$HOME/Library/Application Support/MootVoice/venv/bin/python"
"$py" tests/mac_views.py --run
"$py" tests/website_matrix.py --run
"$py" tests/app_tasks.py --run
"$py" tests/visual_tasks.py --run
"$py" -m unittest test_handoff
"$py" tests/arc_trial.py
```

Chrome is required for the website trials. The video fixture needs ffmpeg. The ARC trial needs the pinned GitHub ZIP at `.build/arc-ag1.zip`. Check [voice testing](voice-testing.md) for separate synthetic and microphone procedures.

## Native build and installed copy

The final isolated composer run used Moot 1.5.0 build 8 with 47 typed requests and review interactions. The executable SHA-256 was `24f489279284571d2317a4fead9dd7fad2db57b5c20670487104cccb1a8df428`. The [composer test](../tests/composer_trial.py) computed worker manifest SHA-256 `f54b00170a03d413f080f1ba30715f651abacec2febb826690ca8b0b0a5cd569`. Local rebuilds can differ.

- The first description returned Copper Comet in 0.677 seconds. After an independent change, “What about now?” returned Plum Rainbow in 0.195 seconds. A cold detailed read previously timed out at six seconds. The corrected build returned the visible text in 4.338 seconds on its final run. This measurement includes no speech recognition or speech output.
- A disposable Mac fixture verified a checkbox press, an edit from “Hello 🌎 Demo” to “Hello 🌎 Moot”, UTF-16 selection changes and rejection after independent target and caret changes. Stop during a delayed second step prevented subsequent effects. Pausing, resuming, clearing, queuing and numbered controls were exercised. A snap rule stayed paused with the mic off and was forgotten on request.
- The measured gold ring occupied 35.5 × 36.5 points before and after an 80-point horizontal move. Its measured center went from 77.75 to 157.75. An earlier trial lost the mark during the move. The fix allows one fresh, read-only lookup for a translated control. Light-page contrast and negative display coordinates have synthetic coverage.
- The separate pointer fixture exercised movement, right and middle buttons, drag release and scrolling. The live regression suite passed ten native control and text tests plus two live sight tests. A synthesized interruption cut playback after 0.254 seconds in one run. These measurements are samples from one machine.
- After installation, the signed bundle and every worker file matched the local test build. The app reopened in Ready. macOS displayed a new microphone permission request. The installed mic check did not produce a new sample. The requesting session was ended, the app reopened and no privacy setting was changed. Recheck microphone, screen recording and Accessibility authorization after a local rebuild. A new signature may require macOS approval.

## Final checks and review history

The final Python regression run executed 315 tests, with 314 passes and one live-only skip. A separate run exercised real AppKit controls and the screen reader. The local sound matcher accepted 150 of 150 generated probes across five profiles with no triggers on 355 synthetic negatives. This tests the matcher in isolation. The integrated replay also exercised enrollment, mute and activation with the speech detector loaded. Without that detector, acoustic shortcuts now pause to avoid conflicts with speech.

Internal review scores are subjective assessments of different changes during development. They are separate from the task scores above. The first two rounds rated action handling, voice and screen handling at 6/6/7 and 7/6/7.5 out of ten. The last review rated actions 7, screen handling 6.5, acoustic trigger reliability 5, camera privacy 8 and voice evidence 6. It exposed a typed-confirmation race, hidden accessibility labels, ambiguous URL display and sound detection during startup. Regression checks followed the fixes. The reviews used models from a single provider. There is no independently established 9.5/10 rating.
