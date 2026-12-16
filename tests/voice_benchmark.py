"""Offline English speech check. No mic, playback, desktop actions or providers.

Run with the Moot venv on macOS. Pass --models pointing to the installed
worker directory, or stage model files in .build. All generated audio and
JSON reports stay in the ignored .build/eval directory.

Case, punctuation and apostrophes are ignored. WER counts insertions,
deletions and substitutions divided by the number of reference words.
An exact result also requires delivery as a single request. Batch timing
excludes model warmup, live preview work, speech duration and provider calls.
Synthetic trials cannot establish accuracy for a particular person's voice,
room, accent or keyboard.
"""
import argparse
import base64
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / '.build' / 'eval'
VOICES = ('Samantha', 'Daniel')
SENTENCES = (
    "What's currently shown on screen?",
    'Watch my screen.',
    'Open Calculator then minimize it.',
    'What is on my screen right now?',
    'Point to the search button.',
    'Stop watching.',
    'How many windows do I have open?',
    'Read this window.',
    'What changed?',
    'Circle the settings button.',
    'Draw an arrow to the search field.',
    'Can you tell me what is visible on my screen?',
    'Stop.',
    'What is under my cursor?',
    'Click the blue button.',
    'Scroll down.',
    'Open Notes, then click New Note.',
    'What app am I looking at?',
    'Show me what changed.',
    'Please read the text on my screen.',
    'Where is the address bar?',
    'Start drawing.',
    'Add a note saying check this later.',
    'Finish drawing.',
    'Clear all the marks.',
    'What permissions do you need?',
    'Can you see my desktop?',
    'Scroll up a little.',
    'What is the title of this window?',
    'Never mind.',
)


# Distinct wording for final evaluation. Keep separate from tuning.
HOLDOUT = (
    'What is showing on my screen?',
    'Can you read the current window?',
    'Which apps are open right now?',
    'Start watching my screen.',
    'Draw a circle around the volume slider.',
    'Stop drawing.',
    'Please open Safari.',
    'Switch to the calendar.',
    'Open the calculator and then hide it.',
    'Point to the address field.',
    'How many windows are visible?',
    'What am I pointing at?',
    'Tell me what you can see on the display.',
    'Show the changes since last time.',
    'Highlight the sidebar button.',
    'Click on the next tab.',
    'Read the last line of text.',
    'Cancel.',
    'What is the name of the active window?',
    'Write a note saying meet me at noon.',
    'Clear the annotations.',
    'What is different on the screen now?',
    'Minimize this window.',
    'Please stop watching the screen.',
)


def synthesize(item):
    voice, sentence = item
    digest = hashlib.sha256(f'{voice}\n{sentence}'.encode()).hexdigest()[:20]
    path = OUTPUT / f'{digest}.wav'
    if not path.exists():
        partial = path.with_suffix('.part.wav')
        subprocess.run(['/usr/bin/say', '-v', voice, '--file-format=WAVE',
                        '--data-format=LEI16@22050', '-o', str(partial), '-f', '-'],
                       input=sentence.encode(), check=True, timeout=60)
        with wave.open(str(partial)) as f:
            assert f.getnchannels() == 1 and f.getsampwidth() == 2 and f.getnframes()
        partial.replace(path)
    return path


def examples(both, holdout=False):
    return [(voice, text) for i, text in enumerate(HOLDOUT if holdout else SENTENCES)
            for voice in (VOICES if both else [VOICES[i % len(VOICES)]])]


def words(text):
    return re.findall(r'[a-z0-9]+', text.lower().replace('’', '').replace("'", ''))


def distance(reference, received):
    row = list(range(len(received) + 1))
    for i, target in enumerate(reference, 1):
        new = [i]
        for j, token in enumerate(received, 1):
            new.append(min(row[j] + 1, new[j-1] + 1, row[j-1] + int(target != token)))
        row = new
    return row[-1]


def keyboard(seed):
    """Deterministic, synthetic key taps at different rates and volumes."""
    rng = np.random.default_rng(seed)
    samples = rng.normal(0, .0006, 32000)
    t = np.arange(900) / 16000
    for i in range(800, len(samples) - len(t), 1300 + 700 * (seed % 4)):
        offset = i + rng.integers(-140, 140)
        tone = np.sin(2 * np.pi * rng.uniform(390, 1950) * t)
        snap = rng.standard_normal(len(t)) * .55 + tone
        samples[offset:offset+len(t)] += snap * np.exp(-t * 165) * (.046 + .014 * seed)
    return samples.astype('float32')


def latency(values):
    return dict(n=len(values), p50_ms=round(float(np.percentile(values,50)),1) if values else None,
                p95_ms=round(float(np.percentile(values,95)),1) if values else None)


async def recognize(engine, listener, samples, probe_preview=False):
    """Feed 40 ms packets and capture submitted commands, never execute them."""
    assistant = engine.Assistant()
    assistant.ear = listener
    listener.clear()
    submitted = []
    events = []
    engine.emit = lambda **event: events.append(event)

    async def intercept(text, *args, **kwargs):
        submitted.append(text)

    assistant.start = intercept
    assistant.mic = True
    # Speech timing isolates final recognition. For noise, await the first
    # requested partial at the moment it is scheduled. Otherwise a batch feed
    # can finish before any visible transcript has time to reach the display.
    assistant.last_preview = 0.0 if probe_preview else float('inf')
    start = time.monotonic()
    padded = np.pad(samples, (3200, 14400)).astype('<f4')
    for i in range(0, len(padded), 640):
        await assistant.handle(dict(op='audio', rate=16000,
                                    data=base64.b64encode(padded[i:i+640])))
        if probe_preview and assistant.preview is not None:
            await assistant.preview
            assistant.last_preview = float('inf')
            probe_preview = False
        if assistant.hearing and not assistant.hearing.done():
            await assistant.hearing
    if any('failed' in event.get('answer', '').lower() for event in events):
        raise RuntimeError('Recognition error in worker')
    visible = [e['heard'] for e in events if e.get('heard', '').strip()]
    return submitted, round(1000 * (time.monotonic() - start)), visible


async def run(args):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.worker.resolve()))
    import engine
    from speech_gate import resample
    engine.V = args.models.resolve()
    if not any((engine.V / name).is_file() for name in ('tiny.bin', 'base.bin')):
        raise SystemExit('Pass --models with the directory containing the speech models')
    items = [] if args.noise_only else examples(args.both, args.name == 'holdout')
    listener = engine.Listener()
    listener.warm()
    rows = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for (voice, text), path in zip(items, pool.map(synthesize, items)):
            with wave.open(str(path)) as f:
                x = np.frombuffer(f.readframes(f.getnframes()), '<i2').astype('float32') / 32768
                samples = resample(x, f.getframerate())
            submitted, ms, _ = await recognize(engine, listener, samples)
            expected = words(text)
            actual = words(' '.join(submitted))
            errors = distance(expected, actual)
            row = dict(voice=voice, text=text, submitted=submitted, errors=errors,
                       count=len(expected), exact=not errors and len(submitted) == 1, processing_ms=ms)
            rows.append(row)
            print(json.dumps(row), flush=True)
    typing = []
    for seed in range(8):
        submitted, ms, visible = await recognize(engine, listener, keyboard(seed), probe_preview=True)
        typing.append(dict(seed=seed, submitted=submitted, visible=visible, processing_ms=ms))
        print(json.dumps(typing[-1]), flush=True)
    errors = sum(row['errors'] for row in rows)
    count = sum(row['count'] for row in rows)
    exact = sum(row['exact'] for row in rows)
    summary = dict(sentences=len(rows), words=count, edits=errors, wer=errors/count if count else None,
                   exact=exact, exact_rate=exact/len(rows) if rows else None,
                   median_processing_ms=float(np.median([r['processing_ms'] for r in rows])) if rows else None,
                   batch_processing=latency([r['processing_ms'] for r in rows]),
                   keyboard_false_previews=sum(bool(item['visible']) for item in typing),
                   keyboard_false_triggers=sum(bool(item['submitted']) for item in typing),
                   keyboard_trials=len(typing))
    print(json.dumps(summary))
    name = args.name + ('-noise' if args.noise_only else '')
    (OUTPUT / (name + '.json')).write_text(json.dumps(
        dict(summary=summary, speech=rows, typing=typing), indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', type=Path, default=ROOT/'worker')
    parser.add_argument('--models', type=Path, default=ROOT/'.build')
    parser.add_argument('--noise-only', action='store_true', help='Only run keyboard trials.')
    parser.add_argument('--both', action='store_true', help='Run every sentence in both voices.')
    parser.add_argument('--name', default='current', choices=['current', 'baseline', 'holdout'],
                        help='Use holdout to test a separate set of 24 phrases.')
    asyncio.run(run(parser.parse_args()))
