"""Local PCM and adapter checks. No playback, network or model required."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np

import voice_profiles
import woof_speech


class WoofProfileTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / 'test.wav'
        self.hz = 24000

    def clip(self, samples, channels=1):
        with wave.open(str(self.path),'wb') as audio:
            audio.setparams((channels,2,self.hz,0,'NONE','not compressed'))
            audio.writeframes(np.asarray(samples,dtype='<i2').tobytes())

    def test_six_choices_keep_originals_and_shift_pitch_and_tempo(self):
        profiles = voice_profiles.PROFILES
        self.assertEqual(list(profiles),['juno','juno low','juno bright','mira','mira low','mira bright'])
        for name, profile in profiles.items():
            with self.subTest(name=name):
                self.assertEqual(profile.speaker,name.split()[0])
                self.clip(30000*np.sin(2*np.pi*200*np.arange(self.hz)/self.hz))
                original = self.path.read_bytes()
                voice_profiles.process(self.path, profile)
                if name == profile.speaker:
                    self.assertEqual(self.path.read_bytes(),original)
                with wave.open(str(self.path)) as audio:
                    self.assertEqual(audio.getframerate(),self.hz)
                    samples = np.frombuffer(audio.readframes(audio.getnframes()),dtype='<i2')
                self.assertEqual(len(samples),round(self.hz/profile.rate))
                peak_hz = np.argmax(np.abs(np.fft.rfft(samples))) * self.hz / len(samples)
                self.assertAlmostEqual(peak_hz,200*profile.rate,delta=1)
                self.assertLessEqual(np.max(np.abs(samples)),32000)

    def test_malformed_or_truncated_source_rejected_before_processing(self):
        self.clip([0]*400,channels=2)
        with self.assertRaises(ValueError):
            voice_profiles.process(self.path,voice_profiles.PROFILES['juno low'])
        self.clip([1]*400)
        self.path.write_bytes(self.path.read_bytes()[:-4])
        with self.assertRaises(ValueError):
            voice_profiles.process(self.path,voice_profiles.PROFILES['mira'])

    def test_bundle_has_priority_and_missing_files_fall_back(self):
        local=self.root/'woof'
        bundled=self.root/'bundle'
        for root in [local,bundled]:
            (root/'underdog_woof').mkdir(parents=True)
            (root/'underdog_woof/__init__.py').touch()
            (root/'woof_int8.npz').touch()
        with patch.object(woof_speech,'__file__',str(self.root/'worker.py')), \
             patch.dict(os.environ,MOOT_WOOF_BUNDLE=str(bundled)):
            self.assertEqual(woof_speech.model_root(),bundled)
            (bundled/'woof_int8.npz').unlink()
            self.assertEqual(woof_speech.model_root(),local)
            (local/'underdog_woof/__init__.py').unlink()
            self.assertIsNone(woof_speech.model_root())

    def test_sealed_adapter_writes_no_bytecode_and_errors_preserve_previous_clip(self):
        package=self.root/'underdog_woof'
        package.mkdir()
        (self.root/'woof_int8.npz').touch()
        self.clip([0,1234,-1234]*800)
        source=self.path.read_bytes()
        (package/'__init__.py').write_text('''
from pathlib import Path
class Woof:
    def __init__(self,voice):
        assert voice=='mira'
    def __call__(self,text,seed):
        assert seed==0
        return (Path(__file__).parent.parent/'test.wav').read_bytes() if text=='ok' else b'bad'
    def save(self,path,data):
        Path(path).write_bytes(data)
''')
        command = [sys.executable,'-Es',woof_speech.__file__,'mira bright',str(self.path)]
        env = dict(os.environ,MOOT_WOOF_BUNDLE=str(self.root))
        subprocess.run(command,input=b'ok',check=True,env=env)
        self.assertFalse((package/'__pycache__').exists())
        ready = self.path.read_bytes()
        self.assertNotEqual(source,ready)
        failed=subprocess.run(command,input=b'bad',capture_output=True,env=env)
        self.assertNotEqual(failed.returncode,0)
        self.assertEqual(self.path.read_bytes(),ready)
