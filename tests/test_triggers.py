"""Test enrollment, authorization, cancellation, and exact local command routing."""
import asyncio
import os
import base64
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,Mock,patch
import engine
import handoff
from test_snaps import sample


class TriggerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.runtime=Path(os.environ.get("MOOT_TEST_RUNTIME",engine.V))
        base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(engine,'V',base))
        self.events=[]
        self.enterContext(patch.object(engine,'emit',side_effect=lambda **e:self.events.append(e)))
        self.ask=self.enterContext(patch.object(engine,'ask',new_callable=AsyncMock))
        self.host=engine.Assistant()
        self.host.voice='off'
        self.rules=self.host.triggers
        self.host.name='Codex'

    async def send(self,phrase):
        await self.host.handle({'op':'send','text':phrase})
        if self.host.current:await self.host.current

    async def approve(self):
        await self.host.handle(dict(op='approve',reviewID=self.host.review_id))
        await self.host.current

    async def test_camera_requires_review_and_one_live_session(self):
        await self.send('When I wave my hand, clear marks')
        self.assertTrue(self.host.pending)
        self.assertFalse(self.rules.session)
        self.assertFalse(any('cameraStart' in e for e in self.events))
        await self.approve()
        token=self.rules.session
        self.assertTrue(token)
        self.assertTrue(any(e.get('cameraStart')=='wave' for e in self.events))
        async def report(event,ident=token):
            await self.host.handle(dict(op='motion',triggerID=ident,event=event))
        await report('trigger')
        await report('started','wrong')
        self.assertFalse(self.rules.camera)
        await report('started')
        self.rules.after=0
        await report('trigger')
        await self.host.current
        await report('trigger')
        await self.host.handle(dict(op='stop'))
        self.rules.after=0
        await report('trigger')
        self.assertFalse(self.rules.session)
        self.assertEqual([e.get('overlay',{}).get('kind') for e in self.events].count('clear'),1)
        self.ask.assert_not_called()

    async def test_sound_stays_paused_without_detector(self):
        await self.send('When I clap, clear marks')
        await self.approve()
        self.assertFalse(self.rules.session)
        self.assertTrue(any('speech detector' in e.get('answer','') for e in self.events))

    async def test_named_snap_reviews_and_learns_before_one_verified_minimize(self):
        # Keep speech detection deterministic while passing real synthetic PCM
        # through the microphone packet handler and the snap matcher.
        self.host.ear.detector=Mock()
        self.host.ear.detector.update.return_value=0.
        driver=self.enterContext(patch.object(engine,'direct',new_callable=AsyncMock))
        driver.side_effect=[{'name':'Google Chrome','ref':'chrome-window'},'Minimized.']
        await self.host.handle(dict(op='mic',on=True))
        await self.send('Minimize Chrome when I snap my fingers')
        self.assertTrue(self.host.pending)
        self.assertTrue(any('minimize Google Chrome' in e.get('pending','') for e in self.events))
        pending=self.host.pending
        start=self.enterContext(patch.object(self.host,'start',wraps=self.host.start))

        async def snap(seed):
            pcm=sample('snap',seed)
            for i in range(0,len(pcm),640):
                data=base64.b64encode(pcm[i:i+640].astype('<f4'))
                await self.host.handle(dict(op='audio',rate=16000,data=data))

        await snap(8)
        self.assertIs(self.host.pending,pending)
        self.assertFalse(self.rules.rule.path.exists())
        self.assertFalse(self.rules.session)
        start.assert_not_awaited()
        driver.assert_not_awaited()
        await self.approve()
        start.reset_mock()
        driver.assert_not_awaited()
        self.assertTrue(self.rules.training)
        self.assertFalse(self.rules.rule.ready)
        self.rules.after=0
        for i in range(3):
            await snap(i)
            self.assertEqual(self.rules.rule.ready,i==2)
            start.assert_not_awaited()
            driver.assert_not_awaited()

        self.rules.after=0
        await snap(4)
        await self.host.current
        await snap(5)  # A second sound during the cooldown cannot repeat the action.
        start.assert_awaited_once_with('minimize Google Chrome')
        self.assertEqual([(c.args[0],c.args[2]) for c in driver.await_args_list],[
            ({'name':'Google Chrome','verb':'minimize'},'identify'),
            ({'ref':'chrome-window','verb':'minimize'},'reference'),
        ])
        self.assertFalse(self.host.pending)
        self.assertTrue(any(e.get('answer')=='Minimized.' for e in self.events))
        self.ask.assert_not_awaited()

    async def test_compound_snap_never_dispatches_or_creates_a_review(self):
        with patch.object(engine,'direct',new_callable=AsyncMock) as driver:
            for phrase in ('When I snap, minimize Google Chrome then click Send',
                           'If I snap, minimize Chrome and open Notes',
                           'Close Google Chrome when I snap'):
                await self.send(phrase)
                self.assertFalse(self.host.pending)
                self.assertFalse(self.rules.session)
                self.assertFalse(self.rules.rule.path.exists())
            driver.assert_not_awaited()
            self.ask.assert_not_awaited()

    async def test_mic_packets_during_prompt_do_not_expire_or_train_the_session(self):
        model=self.runtime/'speech.onnx'
        for rate in (16000,44100,48000):
            with self.subTest(rate=rate), patch.object(engine,'V',engine.V/str(rate)):
                self.events.clear()
                self.host=engine.Assistant()
                self.host.voice='off'
                if model.is_file():
                    self.host.ear.detector=engine.VoiceDetector(model)
                else:
                    self.host.ear.detector=Mock()
                    self.host.ear.detector.update.return_value=0.
                rules=self.host.triggers
                await self.host.handle(dict(op='mic',on=True))
                await self.send('When I snap my fingers, clear marks')

                async def snap(seed):
                    pcm=sample('snap',seed,rate)
                    for i in range(0,len(pcm),1024):
                        data=base64.b64encode(pcm[i:i+1024].astype('<f4'))
                        await self.host.handle(dict(op='audio',rate=rate,data=data))

                async def synthesize(text,voice,assistant):
                    # The mic is already streaming before speaker playback begins.
                    self.assertTrue(assistant.playing)
                    self.assertFalse(rules.listening)
                    await snap(9)
                    self.assertTrue(rules.session)
                    self.assertFalse(rules.listening)

                self.host.voice='system'
                with patch.object(engine,'speak',side_effect=synthesize) as prompt:
                    await self.approve()
                    prompt.assert_awaited_once()
                self.host.voice='off'
                self.assertTrue(rules.listening)
                self.assertFalse(any('timed out' in e.get('answer','') for e in self.events))
                rules.after=0
                for i in range(3):
                    await snap(i)
                    self.assertEqual(rules.rule.ready,i==2)
                def clears():
                    return sum(e.get('overlay',{}).get('kind')=='clear' for e in self.events)
                self.assertEqual(clears(),0)
                rules.after=0
                await snap(4)
                await self.host.current
                self.assertEqual(clears(),1)
                self.ask.assert_not_awaited()

    async def test_calibrate_audio_relaunch_and_mute(self):
        model=self.runtime/'speech.onnx'
        if not model.is_file():self.skipTest('Requires installed speech detector')
        self.host.ear.detector=engine.VoiceDetector(model)
        await self.send('When I snap my fingers, clear marks')
        self.assertFalse(self.rules.rule.path.exists())
        await self.approve()
        self.assertIn('paused',self.rules.status())
        await self.host.handle(dict(op='mic',on=True))
        self.assertIn('learning',self.rules.status())
        self.rules.after=0
        async def play(i):
            clip=sample('snap',i)
            for pos in range(0,len(clip),640):
                data=base64.b64encode(clip[pos:pos+640].astype('<f4'))
                await self.host.handle(dict(op='audio',rate=16000,data=data))
        for i in range(3):await play(i)
        self.assertTrue(self.rules.rule.ready)
        self.assertFalse(engine.Assistant().triggers.session)
        self.rules.after=0
        await play(4)
        await self.host.current
        await self.host.handle(dict(op='mic',on=False))
        await play(5)
        self.assertFalse(self.rules.session)
        self.assertEqual([e.get('overlay',{}).get('kind') for e in self.events].count('clear'),1)
        await self.send('Forget trigger')
        self.assertFalse(self.rules.rule.path.exists())
        self.ask.assert_not_called()

    async def test_handoff_clears_pending_and_refuses_ambient_approval(self):
        await self.send('When I nod, scroll down')
        self.assertTrue(self.host.pending)
        await self.send('Solve the CAPTCHA')
        self.assertFalse(self.host.pending)
        self.assertTrue(any(e.get('answer')==handoff.MESSAGE for e in self.events))
        await self.send('When I snap my fingers, send the message')
        self.assertFalse(self.host.pending)
        self.assertFalse(self.rules.rule.path.exists())
        self.ask.assert_not_called()

    async def test_camera_or_audio_cannot_approve_or_replace_review(self):
        await self.send('When I nod, scroll down')
        await self.approve()
        self.rules.camera=True
        self.rules.after=0
        self.host.publish_review('Type example','Example')
        pending=self.host.pending
        await self.rules.fire(self.host)
        self.assertIs(self.host.pending,pending)
        await self.host.handle(dict(op='motion',event='error:Permission denied.',triggerID=self.rules.session))
        self.assertFalse(self.rules.camera)
        self.assertIs(self.host.pending,pending)

    async def test_offline_help_and_preview_dont_use_a_provider(self):
        await self.send('What can I say?')
        await self.send('Triggers')
        await self.send('Repeat that')
        self.assertTrue(any('snap' in e.get('answer','') for e in self.events))
        with patch.object(engine,'speak',new_callable=AsyncMock) as speak:
            await self.send('Preview Juno Bright')
            self.assertEqual(speak.await_args.args[1],'juno bright')
        self.assertEqual(self.host.voice,'off')
        await self.send('Stop listening')
        self.assertTrue(any(e.get('inputMode')=='mute' for e in self.events))
        self.ask.assert_not_called()
