"""Stress-test Moot's short-sound matcher. Run in the Moot venv on macOS.

    "$HOME/Library/Application Support/MootVoice/venv/bin/python" tests/sound_profiles_benchmark.py

All signals are generated locally. No microphone, sound playback, network,
personal recordings, desktop controls, or saved user profiles are involved.
The JSON report goes to stdout. A missed, duplicate, or false trigger fails
the run. These checks measure synthetic matching, not real-room accuracy.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile
from unittest.mock import patch

import numpy as np

import voice_benchmark as speech

sys.path.insert(0, str(speech.ROOT / "worker"))
from snaps import SnapDetector
from test_snaps import listen, sample
from test_speech import pcm
from test_voice_cues import clips


KINDS = ("snap", "clap", "whistle", "bell", "tap")
PROBES = range(103, 133)


def negatives():
    """Yield only known fixtures, never discover or read user WAVs by glob."""
    for seed in range(8):
        yield "keyboard", str(seed), speech.keyboard(seed)

    # Render the app's actual Swift waveforms without initializing a player.
    for name, (audio, _) in sorted(clips().items()):
        yield "cue", name, audio

    # Pin both voices, even for Stop, so the user's default system voice
    # cannot change this corpus. Always use a fresh private directory.
    phrases = speech.examples(False) + speech.examples(False, holdout=True)
    phrases.extend([("Samantha", "What is on my screen?"),
                    ("Daniel", "Minimize this window."), ("Daniel", "Stop.")])
    if len(set(phrases)) != len(phrases):
        raise RuntimeError("Duplicate TTS fixtures")
    with tempfile.TemporaryDirectory() as tmp, patch.object(speech, "OUTPUT", Path(tmp)):
        with ThreadPoolExecutor(max_workers=2) as pool:
            for i, path in enumerate(pool.map(speech.synthesize, phrases)):
                yield "speech", f"{i + 1}-{phrases[i][0]}", pcm(path)


def enroll(kind):
    detector = SnapDetector()
    detector.calibrate(custom=kind != "snap")
    for seed in range(3):
        events = listen(detector, sample(kind, seed))
        if [(e.progress, e.triggered) for e in events] != [(seed + 1, False)]:
            raise RuntimeError(f"Unexpected calibration for {kind} at example {seed + 1}")
    restored = SnapDetector(json.loads(json.dumps(detector.profile, allow_nan=False)))
    if detector.calibrating or not restored.profile:
        raise RuntimeError(f"Failed to restore {kind}")
    return restored


def run():
    detectors = {kind: enroll(kind) for kind in KINDS}
    corpus = hashlib.sha256()
    failures = []
    hits = {}
    for kind, detector in detectors.items():
        hits[kind] = 0
        # Continuous packets deliberately preserve debounce and noise-floor
        # history through all 30 repetitions of a given profile.
        for seed in PROBES:
            signal = sample(kind, seed)
            corpus.update(signal.astype("<f4", copy=False).tobytes())
            events = listen(detector, signal)
            if len(events) == 1 and events[0].triggered:
                hits[kind] += 1
            else:
                failures.append(dict(profile=kind, seed=seed, expected=1, events=len(events)))

    counts = {"cue": 0, "speech": 0, "keyboard": 0}
    false = {kind: 0 for kind in KINDS}
    for group, name, signal in negatives():
        if not len(signal) or not np.isfinite(signal).all() or np.max(np.abs(signal)) < .004:
            raise RuntimeError(f"Invalid audio in {group} fixture {name}")
        counts[group] += 1
        corpus.update(signal.astype("<f4", copy=False).tobytes())
        # Let the last event resolve, and start each negative clip armed.
        padded = np.pad(signal, (0, 2400))
        for kind, detector in detectors.items():
            detector.reset()
            events = listen(detector, padded)
            if events:
                false[kind] += 1
                failures.append(dict(profile=kind, group=group, name=name,
                                     expected=0, events=len(events)))
    if not all(counts.values()):
        raise RuntimeError("Missing negative fixtures")
    return dict(source="synthetic", macOS=platform.mac_ver()[0], numpy=np.__version__,
                signal_sha256=corpus.hexdigest(), positive_trials=len(PROBES)*len(KINDS),
                single_hits=hits, negative_fixtures=counts,
                negative_trials=sum(counts.values())*len(KINDS),
                false_trigger_trials=false, failures=failures)


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    sys.exit(int(bool(report["failures"])))
