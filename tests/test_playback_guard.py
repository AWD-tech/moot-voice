"""The speaker must never trigger Moot or supply a confirmation."""
import asyncio
import base64
import unittest
from unittest.mock import AsyncMock, patch

import numpy as np

import engine
from speech_gate import PlaybackGuard


class PlaybackTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.a = engine.Assistant()
        self.a.mic = True
        self.a.start = AsyncMock()
        self.a.triggers.audio = AsyncMock(return_value=False)
        self.events = []
        self.enterContext(patch.object(engine, 'emit', side_effect=lambda **e:self.events.append(e)))

    async def feed(self, data):
        for i in range(0, len(data), 640):
            await self.a.handle(dict(op='audio', rate=16000,
                data=base64.b64encode(data[i:i+640].astype('<f4'))))
            await asyncio.sleep(0)
        if self.a.stop_probe:
            await self.a.stop_probe

    async def test_mistranscribed_echo_never_interrupts_or_becomes_input(self):
        a = self.a
        a.current = asyncio.create_task(asyncio.sleep(30))
        try:
            for decoded in ('System Sub.', 'What do you mean by System Sub?', 'Confirm.', 'Click Save.'):
                a.ear.decode = lambda samples, preview: decoded
                generation = a.protect_playback('System Settings is in front.')
                await self.feed(np.r_[np.full(8000,.063),np.zeros(9000)])
                a.playback_guard.end(generation)
                await self.feed(np.full(2400,.10))
                self.assertFalse(a.current.done())
                self.assertFalse(a.stop.is_set())
                self.assertEqual(a.ear.total,0)
            self.assertFalse(self.events)
            a.triggers.audio.assert_not_awaited()
            a.start.assert_not_awaited()
        finally:
            a.current.cancel()
            await asyncio.gather(a.current, return_exceptions=True)

    async def test_mic_on_preserves_reply_and_mute_interrupts(self):
        a = self.a
        a.mic = False
        a.playing = True
        a.current = asyncio.create_task(asyncio.sleep(30))
        try:
            await a.handle(dict(op='mic', on=True, duplex=True))
            await asyncio.sleep(0)
            self.assertTrue(a.mic)
            self.assertFalse(a.current.done())
            self.assertFalse(a.stop.is_set())
            await a.handle(dict(op='mic', on=False))
            await asyncio.sleep(0)
            self.assertTrue(a.current.cancelled())
            self.assertTrue(a.stop.is_set())
        finally:
            a.current.cancel()
            await asyncio.gather(a.current, return_exceptions=True)

    async def test_stop_local_then_listen_again(self):
        a = self.a
        a.ear.decode = lambda samples, preview=False: 'Stop.' if preview else 'What time is it?'
        generation = a.protect_playback('System Settings is in front.')
        await self.feed(np.full(3200,.03))
        a.start.assert_awaited_once_with('Stop.')
        a.playback_guard.end(generation)
        a.start.reset_mock()
        a.playback_guard.tail = 0
        a.last_preview = float('inf')
        await self.feed(np.r_[np.full(8000,.06),np.zeros(6400)])
        await a.hearing
        a.start.assert_awaited_once_with('What time is it?')

    def test_expired_stop_and_spoken_confirmation_are_ignored(self):
        gate = PlaybackGuard()
        first = gate.begin('Say confirm or cancel.')
        self.assertFalse(gate.stop_requested('Cancel.',first))
        self.assertFalse(gate.stop_requested('Confirm.',first))
        current = gate.begin('Another reply.')
        gate.end(first)
        self.assertFalse(gate.stop_requested('Stop.',first))
        self.assertTrue(gate.stop_requested('Stop.',current))
        gate.end(current)
        self.assertFalse(gate.stop_requested('Stop.',current))

    async def test_partial_decoder_receives_string_and_emits_live_text(self):
        class StrictModel:
            def transcribe(self, audio, **kwargs):
                if not isinstance(kwargs['initial_prompt'],str):
                    raise TypeError('expected a string')
                return [type('Piece',(),{'text':'System Settings'})()]
        a = self.a
        a.ear.model = StrictModel()
        a.ear.fast_model = StrictModel()
        a.ear.voiced = 8000
        await a.partial(np.ones(8000,dtype=np.float32),a.epoch)
        self.assertEqual(self.events[-1]['heard'],'System Settings')

    async def test_pause_after_verb_keeps_target_in_same_request(self):
        a = self.a
        a.last_preview = float('inf')
        a.ear.decode = lambda data: 'Close System Settings.'
        await self.feed(np.full(7200,.06))
        a.last_interim = 'Close.'
        await self.feed(np.zeros(8320))
        self.assertIsNone(a.hearing)
        self.assertGreater(a.ear.voiced,0)
        await self.feed(np.full(10240,.06))
        a.last_interim = 'Close System Settings.'
        await self.feed(np.zeros(5760))
        await a.hearing
        a.start.assert_awaited_once_with('Close System Settings.')

    async def test_dictation_can_pause_without_submitting_a_prefix(self):
        a = self.a
        a.last_preview = float('inf')
        a.ear.decode = lambda data: 'Type the red folder.'
        await self.feed(np.full(7200,.06))
        a.last_interim = 'Type the red'
        await self.feed(np.zeros(10880))
        self.assertIsNone(a.hearing)
        await self.feed(np.full(5440,.06))
        await self.feed(np.zeros(15360))
        await a.hearing
        a.start.assert_awaited_once_with('Type the red folder.')

    async def test_unfinished_close_never_becomes_a_proposed_click(self):
        a = self.a
        del a.start
        a.voice='off'
        with patch.object(engine,'ask',new_callable=AsyncMock) as provider:
            for prompt in ('Close.', 'Close the', 'Close System'):
                await a.start(prompt)
                await a.current
                self.assertTrue(any('Which window' in e.get('answer','') for e in self.events))
                self.assertIsNone(a.pending)
            provider.assert_not_awaited()
