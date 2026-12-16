"""Synthetic acoustic checks. No microphone, playback or action dispatch."""
import json
import unittest
import numpy as np
from snaps import SnapDetector
from voice_benchmark import keyboard


def sample(kind,seed=0,rate=16000,gain=1):
    rng=np.random.default_rng(seed)
    t=np.arange(round(.36*rate))/rate
    noise=rng.normal(size=len(t))
    tone=lambda hz:np.sin(2*np.pi*hz*t)
    if kind=='snap':
        x=(noise+.5*tone(2350))*np.exp(-130*t)
    elif kind=='clap':
        x=noise*np.exp(-29*t)
    elif kind=='tap':
        x=tone(280)*np.exp(-110*t)
    elif kind=='bell':
        x=(tone(1050)+.4*tone(2100))*np.exp(-9*t)
    elif kind=='whistle':
        x=tone(1820)*np.sin(np.pi*t/.36)**2
    elif kind=='speech':
        x=(tone(180)+.4*tone(540)+.3*tone(720))*(.65+.35*tone(5))
    elif kind=='cue':
        x=tone(586)*np.exp(-70*t)
    data=np.pad(x*.07*gain,(rate//9,rate//4))
    return (data+rng.normal(0,.0004,len(data))).astype(np.float32)


def listen(d,x,rate=16000,packet=342):
    return [event for i in range(0,len(x),packet) if (event:=d.feed(x[i:i+packet],rate))]


class SnapTests(unittest.TestCase):
    def learn(self,kind='clap'):
        d=SnapDetector()
        d.calibrate(custom=True)
        for i in range(3):
            events=listen(d,sample(kind,i))
            self.assertEqual([(e.progress,e.triggered) for e in events],[(i+1,False)],(kind,i))
        self.assertFalse(d.calibrating)
        self.assertEqual(set(d.profile),{'version','mode','bands','level','duration','decay'})
        return SnapDetector(json.loads(json.dumps(d.profile)))

    def test_learn_and_reset(self):
        d=SnapDetector()
        self.assertEqual(listen(d,sample('clap')),[])
        d=self.learn()
        for rate in (16000,44100,48000):
            d.reset()
            events=listen(d,sample('clap',8,rate,.8),rate)
            self.assertEqual([e.triggered for e in events],[True],rate)
        d.calibrate(custom=True)
        self.assertIsNone(d.profile)
        d.reset()
        self.assertFalse(listen(d,sample('clap')))

    def test_negative(self):
        d=self.learn()
        for kind in ('speech','snap','cue','tap','whistle','bell'):
            self.assertEqual(listen(d,sample(kind)),[],kind)
        for seed in range(8):
            self.assertEqual(listen(d,keyboard(seed)),[],seed)

    def test_retired_detector_and_stored_profile_stay_disabled(self):
        sound=self.learn()
        old=SnapDetector(dict(sound.profile,mode='snap'))
        self.assertIsNone(old.profile)
        old.calibrate(custom=False)
        self.assertFalse(old.calibrating)
        for seed in range(4):
            self.assertFalse(listen(old,sample('snap',seed)))

    def test_discard_partial_sample(self):
        d=SnapDetector()
        d.calibrate(custom=True)
        listen(d,sample('clap')[:2100])
        d.discard_sample()
        self.assertEqual(listen(d,np.zeros(16000)),[])
        self.assertIsNone(d.profile)

    def test_custom(self):
        for kind in ('tap','bell','whistle','clap'):
            d=self.learn(kind)
            self.assertEqual(d.profile['mode'],'custom')
            for seed in range(4,14):
                self.assertEqual([e.triggered for e in listen(d,sample(kind,seed))],[True],kind)
            for other in ('speech','cue','snap','tap','bell','whistle','clap'):
                if other!=kind:self.assertEqual(listen(d,sample(other)),[],(kind,other))

    def test_echo_and_invalid_profiles(self):
        d=self.learn('tap')
        x=sample('tap')
        self.assertEqual(len(listen(d,x+.5*np.roll(x,2400))),1)
        for bad in (None,[],{},dict(d.profile,bands=[1]),dict(d.profile,level=float('nan')),
                    dict(d.profile,mode='voice'),dict(d.profile,version=True)):
            self.assertIsNone(SnapDetector(bad).profile)

    def test_mixed_examples_cannot_arm(self):
        d=SnapDetector()
        d.calibrate(custom=True)
        for kind in ('tap','bell','whistle'):
            listen(d,sample(kind))
        self.assertIsNone(d.profile)
        self.assertTrue(d.calibrating)
