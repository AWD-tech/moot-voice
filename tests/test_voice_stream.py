"""Deterministic packet tests. No microphone, real desktop or provider calls."""
import asyncio
import base64
import threading
import unittest
from unittest.mock import AsyncMock, patch

import numpy as np

import engine
from voice_benchmark import keyboard


class VoiceStreamTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.assistant=engine.Assistant()
        self.assistant.mic=True
        self.assistant.voice='off'
        self.assistant.last_preview=float('inf')
        self.assistant.start=AsyncMock()
        self.events=[]
        self.enterContext(patch.object(engine,'emit',side_effect=lambda **e:self.events.append(e)))

    async def feed(self, data, length=640):
        for offset in range(0,len(data),length):
            raw=data[offset:offset+length].astype('<f4')
            await self.assistant.handle(dict(op='audio',data=base64.b64encode(raw),rate=16000))

    async def utterance(self):
        await self.feed(np.r_[np.full(6400,.03),np.zeros(6400)])

    async def test_pause_after_incomplete_window_preview_waits_for_final_name(self):
        worker=self.assistant
        for verb in ('hide','minimize','minimise','restore'):
            worker.last_interim='Please '+verb+'.'
            worker.ear.decode=lambda audio:verb+' Notes'
            worker.hearing=None
            await self.utterance()
            self.assertIsNone(worker.hearing)
            worker.start.assert_not_awaited()
            worker.last_interim=verb+' Chrome'
            await self.utterance()
            await worker.hearing
            worker.start.assert_awaited_once_with(verb+' Notes')
            worker.start.reset_mock()

    async def test_stop_during_delayed_app_lookup_discards_reply(self):
        worker=self.assistant
        del worker.start
        worker.ear.decode=lambda audio:'Hide.'
        driver=self.enterContext(patch.object(engine,'direct',new_callable=AsyncMock))
        await self.utterance()
        await worker.hearing
        await worker.current
        entered,release=threading.Event(),threading.Event()
        def installed(name):
            entered.set()
            assert release.wait(3)
            return ['Notes.app']
        self.enterContext(patch.object(engine.app_names,'installed',side_effect=installed))
        worker.ear.decode=lambda audio:'Notes.'
        try:
            await self.utterance()
            self.assertTrue(await asyncio.to_thread(entered.wait,1))
            await worker.handle(dict(op='stop'))
        finally:
            release.set()
        await worker.hearing
        driver.assert_not_awaited()

    async def test_cue_and_echo_residue_clear_missing_target(self):
        worker=self.assistant
        del worker.start
        driver=self.enterContext(patch.object(engine,'direct',new_callable=AsyncMock))
        self.enterContext(patch.object(engine,'ask',new_callable=AsyncMock,return_value=('OK','')))
        lookup=self.enterContext(patch.object(engine.app_names,'installed',return_value=['Notes.app']))
        for gate in (worker.gate,worker.cue_gate):
            worker.ear.decode=lambda audio:'Hide.'
            await worker.recognize(None,worker.epoch)
            await worker.current
            gate.reference=np.random.default_rng(42).normal(0,.08,3200).astype('<f4')
            gate.started=engine.time.monotonic()
            gate.until=gate.started+1
            await self.feed(gate.reference)
            self.assertTrue(gate.echo_present)
            worker.ear.decode=lambda audio:'Notes.'
            await worker.recognize(None,worker.epoch)
            await worker.current
        lookup.assert_not_called()
        driver.assert_not_awaited()

    async def test_new_speech_replaces_blocked_decode(self):
        worker=self.assistant
        entered,release=threading.Event(),threading.Event()
        def decode(audio):
            if entered.is_set():return 'Stop.'
            entered.set()
            assert release.wait(3)
            return 'Click Cobalt Check'
        worker.ear.decode=decode
        await self.utterance()
        first=worker.hearing
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait,1))
            await self.utterance()
            self.assertIsNot(first,worker.hearing)
        finally:
            release.set()
        await asyncio.gather(first,worker.hearing)
        worker.start.assert_awaited_once_with('Stop.')

    async def test_review_must_predate_entire_confirmation(self):
        worker=self.assistant
        worker.ear.decode=lambda audio:'Confirm.'
        # Prompt appears halfway through another utterance.
        await self.feed(np.full(3200,.03))
        worker.pending=('Click Send',engine.time.monotonic())
        await self.feed(np.r_[np.full(3200,.03),np.zeros(6400)])
        await worker.hearing
        worker.start.assert_not_awaited()
        self.assertIn('confirm again',self.events[-1]['answer'])
        await self.utterance()
        await worker.hearing
        worker.start.assert_awaited_once_with('Confirm.')

    async def test_removed_words_cannot_manufacture_approval(self):
        worker=self.assistant
        worker.pending=('Click Send',engine.time.monotonic())
        worker.ear.decode=lambda audio:'[Do not] confirm.'
        await self.utterance()
        await worker.hearing
        worker.start.assert_not_awaited()

    async def test_stop_wins_even_when_prompt_contains_stop(self):
        worker=self.assistant
        worker.ear.decode=lambda audio:'Stop.'
        await worker.recognize(None,worker.epoch,'You can say stop at any time')
        worker.start.assert_awaited_once_with('Stop.')

    async def test_long_speech_never_dispatches_truncated_or_tail_commands(self):
        worker=self.assistant
        worker.ear.decode=lambda audio:'Click Cobalt Check'
        await self.feed(np.full(348160,.03))
        self.assertTrue(worker.ear.discarding)
        await self.feed(np.zeros(6400))
        self.assertFalse(worker.ear.discarding)
        self.assertIsNone(worker.hearing)
        worker.start.assert_not_awaited()
        await self.utterance()
        await worker.hearing
        worker.start.assert_awaited_once()

    async def test_fallback_rejects_key_bursts_while_vad_is_loading(self):
        worker=self.assistant
        worker.ear.decode=lambda audio:'Click'
        worker.current=asyncio.create_task(asyncio.sleep(5))
        try:
            # 48 kHz native tap packets and 40 ms benchmark packets.
            for length in (342,640):
                for seed in range(8):
                    await self.feed(keyboard(seed),length)
                    await self.feed(np.zeros(6400),length)
            self.assertIsNone(worker.hearing)
            self.assertFalse(worker.stop.is_set())
            self.assertFalse(any(e.get('heard') for e in self.events))
        finally:
            worker.current.cancel()
            await asyncio.gather(worker.current,return_exceptions=True)

    async def test_stop_and_mic_off_suppress_queued_decode(self):
        for op in ('mic','stop'):
            worker=self.assistant
            worker.mic=True
            worker.ear.decode=lambda audio:'Confirm'
            async with worker.decode_lock:
                await self.utterance()
                await worker.handle(dict(op=op,on=False))
            await worker.hearing
            worker.start.assert_not_awaited()

    async def test_review_cannot_approve_audio_buffered_before_vad_onset(self):
        worker=self.assistant
        worker.ear.decode=lambda audio:'Confirm.'
        await self.feed(np.full(684,.03),342)
        self.assertEqual(worker.ear.voiced,0)
        worker.pending=('Click Send',engine.time.monotonic())
        await self.feed(np.r_[np.full(6400,.03),np.zeros(6400)],342)
        await worker.hearing
        worker.start.assert_not_awaited()
        self.assertIn('confirm again',self.events[-1]['answer'])
        await self.utterance()
        await worker.hearing
        worker.start.assert_awaited_once_with('Confirm.')

    async def test_caption_removal_never_creates_an_action(self):
        worker=self.assistant
        for raw in ('[Do not] click Cobalt', '(Do not) turn it on', 'click [Do not] Send'):
            worker.ear.decode=lambda audio:raw
            await worker.recognize(None,worker.epoch)
        worker.start.assert_not_awaited()
        worker.ear.decode=lambda audio:'[noise] Stop.'
        await worker.recognize(None,worker.epoch)
        worker.start.assert_awaited_once_with('Stop.')

    async def test_readback_never_authorizes_any_action(self):
        worker=self.assistant
        del worker.start
        worker.task=AsyncMock()
        worker.readback=AsyncMock()
        now=engine.time.monotonic()
        for pending in (None,('Click Send',now),({'op':'on'},now),(['click A','click B'],now),
                        ('Type expired',now-46),('Click Save',now-46)):
            worker.pending=pending
            await worker.start('Read back my text')
            self.assertIsNone(worker.current)
        worker.readback.assert_not_awaited()
        worker.pending=('Type this',now)
        await worker.start('Read back my dictation')
        await worker.current
        worker.readback.assert_awaited_once_with('this')
        worker.task.assert_not_awaited()

    async def test_stop_and_mic_off_win_during_both_drain_waits(self):
        for controlling in (True,False):
            for op in ('mic','stop'):
                with self.subTest(controlling=controlling,op=op):
                    worker=engine.Assistant()
                    worker.mic=True
                    worker.ear.decode=lambda audio:'Click Cobalt Check'
                    worker.task=AsyncMock()
                    worker.controlling=controlling
                    release=asyncio.Event()
                    async def previous():
                        try:
                            await release.wait()
                        except asyncio.CancelledError:
                            await release.wait()
                        finally:
                            worker.controlling=False
                    old=worker.current=asyncio.create_task(previous())
                    worker.hearing=asyncio.create_task(worker.recognize(None,worker.epoch))
                    try:
                        await asyncio.wait_for(worker.stop.wait(),1)
                        await worker.handle(dict(op=op,on=False))
                    finally:
                        release.set()
                    await worker.hearing
                    await old
                    self.assertIs(worker.current,old)
                    worker.task.assert_not_awaited()

    async def test_newer_request_owns_drain(self):
        worker=self.assistant
        del worker.start
        worker.task=AsyncMock()
        worker.controlling=True
        release=asyncio.Event()
        async def previous():
            await release.wait()
            worker.controlling=False
        worker.current=asyncio.create_task(previous())
        earlier=asyncio.create_task(worker.start('Click Cobalt Check'))
        await asyncio.wait_for(worker.stop.wait(),1)
        newer=asyncio.create_task(worker.start('What changed?'))
        await asyncio.sleep(0)
        release.set()
        await asyncio.gather(earlier,newer)
        await worker.current
        worker.task.assert_awaited_once_with('What changed?','',False)

    async def test_stop_wins_even_while_player_has_not_acknowledged_stop(self):
        worker=self.assistant
        worker.playing=True
        worker.ear.decode=lambda audio:'Stop.'
        await worker.recognize(None,worker.epoch,'Say Stop or cancel.')
        worker.start.assert_awaited_once_with('Stop.')

    async def test_confirm_after_finished_playback_keeps_echo_filter(self):
        worker=self.assistant
        worker.ear.decode=lambda audio:'Confirm.'
        worker.pending=('Click Cobalt',engine.time.monotonic())
        reference=np.random.default_rng(42).normal(0,.08,3200).astype('<f4')
        worker.gate.reference=reference
        worker.gate.text='Say confirm or cancel.'
        worker.gate.started=engine.time.monotonic()
        worker.gate.until=worker.gate.started+1
        worker.gate.finish()
        await self.feed(reference)
        self.assertFalse(worker.ear.voiced)
        self.assertTrue(worker.gate.echo_present)
        await self.utterance()
        await worker.hearing
        worker.start.assert_awaited_once_with('Confirm.')

    async def test_confirm_during_playback_needs_another_confirmation(self):
        worker=self.assistant
        worker.playing=True
        worker.pending=('Click Cobalt',engine.time.monotonic())
        worker.ear.decode=lambda audio:'Confirm.'
        await worker.recognize(None,worker.epoch)
        worker.start.assert_not_awaited()
        self.assertEqual(self.events[-1]['state'],'Repeat confirm')

    async def test_previous_cue_tail_survives_next_button_press(self):
        import io,wave
        from speech_gate import resample
        gate=self.assistant.cue_gate
        for seed in (1,2):
            with io.BytesIO() as data:
                samples=np.random.default_rng(seed).integers(-2000,2000,2400,dtype='<i2')
                if seed==1:old=resample(samples.astype('float32')/32768,24000)
                with wave.open(data,'wb') as out:
                    out.setparams((1,2,24000,0,'NONE','not compressed'))
                    out.writeframes(samples.tobytes())
                gate.prepare_cue(data.getvalue())
        self.assertLess(np.max(abs(gate.filter(old[320:960]))),.001)

    async def test_screen_preview_warms_only_imports(self):
        worker=self.assistant
        worker.screen.warm=AsyncMock()
        worker.screen.request=AsyncMock()
        worker.last_interim='Describe my screen'
        await self.feed(np.full(1920,.03))
        await worker.prewarm
        worker.screen.warm.assert_awaited_once()
        worker.screen.request.assert_not_awaited()
        worker.start.assert_not_awaited()

    async def test_ingress_keeps_stop_responsive_while_typed_request_waits(self):
        worker=self.assistant
        del worker.start
        worker.task=AsyncMock()
        worker.controlling=True
        release=asyncio.Event()
        async def previous():
            await release.wait()
            worker.controlling=False
        worker.current=asyncio.create_task(previous())
        reader=asyncio.StreamReader()
        ingress=asyncio.create_task(engine.ingress(worker,reader))
        reader.feed_data(b'{"op":"send","text":"Click Cobalt"}\n')
        try:
            await asyncio.wait_for(worker.stop.wait(),1)
            reader.feed_data(b'{"op":"stop"}\n{"op":"mic","on":false}\n{"op":"options","provider":"Local","voice":"system","auto":false}\n')
            async with asyncio.timeout(1):
                while worker.auto:await asyncio.sleep(0)
            self.assertFalse(worker.mic)
            self.assertTrue(any(event.get('heard')=='Stopped' for event in self.events))
        finally:
            release.set()
            reader.feed_eof()
            await ingress
            await worker.current
        worker.task.assert_not_awaited()
