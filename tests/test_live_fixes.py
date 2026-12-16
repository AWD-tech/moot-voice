"""Regression tests for mic overlap and privacy changes while Moot is open."""
import asyncio
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock
import wave

import numpy as np
import engine
from speech_gate import SpeechGate


class EchoTests(unittest.TestCase):
    def test_only_normalize_after_voice_detection(self):
        ear = engine.Listener()
        ear.model = Mock()
        ear.model.transcribe.return_value = []
        quiet = np.full(640, .002, dtype='float32')
        self.assertIsNone(ear.add(quiet.tobytes(), 16000, overlap=True))
        self.assertEqual(ear.voiced, 0)
        self.assertEqual(ear.decode(np.zeros(640, dtype='float32')), '')
        ear.model.transcribe.assert_not_called()
        for level, expected in [(.03, .55), (.8, .8), (.001, .096), (.0002, .0192)]:
            ear.decode(np.full(640, level, dtype='float32'))
            self.assertAlmostEqual(float(ear.model.transcribe.call_args.args[0].max()), expected)

    def test_only_duplex_playback_is_quieter(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'reply.wav'
            raw = np.arange(-1600, 1600, dtype='<i2')
            with wave.open(str(path), 'wb') as clip:
                clip.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                clip.writeframes(raw.tobytes())
            normal = path.read_bytes()
            gate = SpeechGate()
            gate.prepare(path, 'Normal')
            self.assertEqual(path.read_bytes(), normal)
            self.assertEqual(gate.prepare(path, 'Listening', duplex=True), .2)
            with wave.open(str(path)) as clip:
                samples = np.frombuffer(clip.readframes(3200), dtype='<i2')
            np.testing.assert_array_equal(samples, raw // 2)
            np.testing.assert_array_equal(gate.reference, samples / 32768.)

    def test_mixed_speech_survives_echo_rejection(self):
        gate = SpeechGate()
        rng = np.random.default_rng(21)
        gate.reference = rng.normal(0, .06, 3200).astype('float32')
        gate.started = time.monotonic()
        gate.until = gate.started + 1
        speaker = gate.reference[600:1283] * .23
        self.assertFalse(gate.filter(speaker).any())
        voice = rng.normal(0, .009, speaker.shape).astype('float32')
        cleaned = gate.filter(speaker + voice)
        self.assertGreater(np.corrcoef(cleaned, voice)[0,1], .99)
        self.assertLess(np.sqrt(np.mean((cleaned-voice)**2)), .001)
        self.assertEqual(cleaned.dtype, np.float32)
        reflected = speaker + gate.reference[597:1280] * .14
        self.assertFalse(gate.filter(reflected).any())
        self.assertGreater(np.corrcoef(gate.filter(voice+reflected), voice)[0,1], .98)


class PermissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_grant_takes_effect_without_replaying_action(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            calls = root/'calls'
            old = engine.V, engine.driver
            engine.V, engine.driver = root, None
            script = (old[0]/'quick.py').read_text()
            # Simulate one helper caching its initial access state until exit.
            mock = """
    from pathlib import Path
    here = Path(__file__).parent
    trusted = (here/'grant').exists()
    def ready(prompt=False):return trusted
    def perform(action,*args):
        with (here/'calls').open('a') as logfile:print(action,file=logfile)
        return 'allowed' if trusted else 'denied'
"""
            script = script.replace('    for line in sys.stdin:', mock+'    for line in sys.stdin:')
            (root/'handoff.py').symlink_to(old[0]/'handoff.py')
            (root/'app_names.py').symlink_to(old[0]/'app_names.py')
            (root/'displays.py').symlink_to(old[0]/'displays.py')
            (root/'quick.py').write_text(script)
            try:
                stop = asyncio.Event()
                self.assertEqual(await engine.direct('first', stop, False), 'denied')
                self.assertIsNone(engine.driver)
                (root/'grant').touch()
                self.assertEqual(await engine.direct('second', stop, False), 'allowed')
                self.assertEqual(calls.read_text().splitlines(), ['first', 'second'])
            finally:
                if engine.driver:
                    engine.driver.stdin.close()
                    await engine.driver.wait()
                engine.V, engine.driver = old
