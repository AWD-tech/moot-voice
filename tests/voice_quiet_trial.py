"""Low-volume synthetic speech through the normal packet and voice detector path.

Run with Moot's Python on macOS. The listener cannot act or send requests.
"""
import asyncio
import base64
from unittest.mock import AsyncMock, patch
import os
from pathlib import Path
import sys

import numpy as np
from voice_benchmark import OUTPUT, ROOT, VOICES, distance, keyboard, recognize, synthesize, words

COMMANDS = ('Minimize Google Chrome.', 'Close System Settings.', 'Retry.',
            'Please try again.', 'What can I say?', 'Tell me about screens.')
DICTATION = ('Type the front door is open.',
             'Type the meeting will start in ten minutes.',
             'Type please put the books on the table.',
             'Type I will bring the blue folder to work tomorrow.',
             'Type can you pick up some milk on the way home?',
             'Type we can take the train after lunch.')


async def retry_sequence(engine, listener, pcm):
    # Exercise the full voice-to-request route while simulating denied access
    # followed by a fresh target. Nothing ever touches the user's windows.
    listener.clear()
    driver = AsyncMock(side_effect=['Allow Moot in Accessibility.',
                      {'ref':'fresh','name':'Google Chrome'},'Minimized.'])
    events = []
    blocked = AsyncMock(side_effect=AssertionError('Unexpected provider or desktop call'))
    with (patch.object(engine,'direct',driver), patch.object(engine,'desktop',blocked),
          patch.object(engine,'ask',blocked), patch.object(engine,'emit',side_effect=lambda **e: events.append(e))):
        a = engine.Assistant()
        a.ear, a.voice, a.mic = listener, 'off', True
        a.last_preview = float('inf')
        start = a.start
        async def only_expected(text, *args, **kwargs):
            if words(text) != words(phrase):
                raise AssertionError('Unexpected transcript')
            await start(text, *args, **kwargs)
        a.start = only_expected
        for phrase, expected in [('Minimize Google Chrome.', 'Allow Moot'),
                                 ('What did I just ask?', 'Minimize Google Chrome'),
                                 ('Retry.', 'Minimized.'), ('Retry.', 'I already tried')]:
            events.clear()
            wave = pcm(synthesize(('Samantha',phrase)))
            wave = np.pad(wave*.0011/np.std(wave),(3200,17280)).astype('<f4')
            for i in range(0,len(wave),640):
                await a.handle(dict(op='audio',rate=16000,data=base64.b64encode(wave[i:i+640])))
                if a.hearing:
                    await a.hearing
            if a.current:
                await a.current
            answers = [e['answer'] for e in events if e.get('answer')]
            if not answers or not answers[-1].startswith(expected):
                raise AssertionError(f'{phrase} produced {answers}')
        blocked.assert_not_awaited()
        assert driver.await_count == 3
        assert driver.await_args.args[0] == {'ref':'fresh','verb':'minimize'}
    print('Quiet voice recall, retry and duplicate protection passed with a simulated window.')


def quiet_stops(engine, listener, pcm):
    """Run the isolated Stop decoder on soft packets, never play the output."""
    for voice in VOICES:
        clean = pcm(synthesize((voice, 'Stop.')))
        noise = np.random.default_rng(0).normal(0, .00008, len(clean))
        for level in (.00025, .00055, .0011, .0045):
            guard = engine.PlaybackGuard()
            generation = guard.begin('A sample response.')
            samples = (clean*(level/(np.std(clean)+1e-8)) + noise).astype('<f4')
            for i in range(0, len(samples), 640):
                probe = guard.probe(samples[i:i+640], busy=False)
                if probe is not None and guard.stop_requested(listener.decode(probe, True), generation):
                    break
            else:
                raise AssertionError(f'{voice} at {level} did not stop playback')
    print('8 quiet Stop probes passed.')


async def trial():
    sys.path.insert(0, str(ROOT/'worker'))
    import engine
    from test_speech import pcm
    engine.V = Path(os.environ.get('MOOT_TEST_RUNTIME', Path.home()/'Library/Application Support/MootVoice'))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    listener = engine.Listener()
    listener.warm()
    await retry_sequence(engine, listener, pcm)
    quiet_stops(engine, listener, pcm)
    for items, label in [(COMMANDS, 'command'), (DICTATION, 'dictation')]:
        for level in (.00055, .0011, .0045):
            exact = missed = edits = total = 0
            for voice in VOICES:
                for index, text in enumerate(items):
                    clean = pcm(synthesize((voice,text)))
                    noise = np.random.default_rng(index).normal(0,.00008,len(clean))
                    samples = clean*(level/(np.std(clean)+1e-8)) + noise
                    results, _, _ = await recognize(engine,listener,samples)
                    reference = words(text)
                    errors = distance(reference,words(' '.join(results)))
                    total += len(reference)
                    edits += errors
                    if len(results)==1 and not errors:
                        exact += 1
                    else:
                        missed += not results
                        print(voice, text, results, flush=True)
            print(label,level,'exact',exact,'of',len(items)*len(VOICES),'missed',missed,
                  'word edits',edits,'of',total,flush=True)
    for seed in range(8):
        results, _, visible = await recognize(engine,listener,keyboard(seed),True)
        if results or visible:
            raise AssertionError(f'Unexpected transcript for keyboard {seed}')
    print('8 quiet-room keyboard trials passed.')


if __name__ == '__main__':
    asyncio.run(trial())
