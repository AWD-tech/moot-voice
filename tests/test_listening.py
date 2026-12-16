import asyncio
import unittest
from unittest.mock import patch, AsyncMock
import engine

class ListeningTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.a = engine.Assistant()
        self.a.mic = True
        self.a.ear.voiced = 8000
        self.a.voice = 'off'

    async def test_keyboard_captions_never_shown_or_sent(self):
        with patch.object(engine,'emit') as emit, patch.object(self.a,'start',new_callable=AsyncMock) as send:
            for label in ['(upbeat music)', '[Keyboard clicking]', '♪', ' Upbeat music. ', '(typing) [CLICK]', 'P-'*80]:
                self.a.ear.decode=lambda x:label
                await self.a.partial(None, self.a.epoch)
                await self.a.recognize(None,self.a.epoch)
            self.assertFalse(any(c.kwargs.get('heard') for c in emit.call_args_list))
            send.assert_not_awaited()

    async def test_new_spoken_text_replaces_previous_reply(self):
        self.a.ear.decode=lambda x:'What is on my screen?'
        with patch.object(engine,'emit') as emit:
            await self.a.partial(None,self.a.epoch)
            self.assertEqual(emit.call_args.kwargs['answer'],'')
            self.assertEqual(emit.call_args.kwargs['heard'],'What is on my screen?')

    async def test_screen_prompt_is_local(self):
        with patch.object(engine,'ask',new_callable=AsyncMock) as ask, patch.object(engine,'direct',new_callable=AsyncMock,return_value={'name':'Notes','ref':'notes'}) as desktop, patch.object(self.a.screen,'request',new_callable=AsyncMock,return_value={'answer':'window'}) as capture:
            with patch.object(engine,'emit'):
                await self.a.start("What's currently shown on screen?")
                await self.a.current
            ask.assert_not_awaited()
            desktop.assert_awaited_once()
            self.assertEqual(desktop.await_args.args[-1], "identify")
            capture.assert_not_awaited()

    async def test_old_reply_does_not_become_next_prompt(self):
        with patch.object(engine,'ask',new_callable=AsyncMock,return_value=('ok','')) as ask, patch.object(engine,'emit'):
            await self.a.start('Tell me a story')
            await self.a.current
            await self.a.start('Name a flower')
            await self.a.current
            self.assertFalse(ask.call_args.args[2])

    async def test_loops_never_turn_into_an_input_or_shorten_dictation(self):
        with patch.object(engine,'emit') as emit, patch.object(self.a,'start',new_callable=AsyncMock) as send:
            for loop in ('uh, uh, uh, uh, uh, uh.', 'tri-tri-tri-tri-tri-tri-tri'):
                self.a.ear.decode = lambda x: loop
                await self.a.partial(None, self.a.epoch)
                await self.a.recognize(None, self.a.epoch)
            self.assertFalse(any(c.kwargs.get('heard') for c in emit.call_args_list))
            send.assert_not_awaited()
            original = 'Type ha ha ha ha ha ha on the page.'
            self.a.ear.decode = lambda x: original
            await self.a.recognize(None, self.a.epoch)
            send.assert_awaited_once_with(original)

    def test_preceding_loud_click_does_not_hide_quiet_speech(self):
        import numpy as np
        from unittest.mock import Mock
        listener = engine.Listener()
        listener.detector = Mock()
        listener.detector.update.return_value = 0.
        listener.add(np.full(640,.18,dtype='<f4').tobytes(),16000)
        listener.detector.update.return_value = .94
        for _ in range(10):
            listener.add(np.full(640,.0004,dtype='<f4').tobytes(),16000)
        self.assertGreaterEqual(listener.voiced, 2400)

    async def test_joined_syllable_loop_is_speech_only(self):
        raw = 'Pu' + 'pu' * 249
        with patch.object(engine, 'emit') as emit, patch.object(self.a, 'start', new_callable=AsyncMock) as send:
            for loop in (raw, raw + 'p…', 'Pupu pupu ' * 40, 'tri' * 70 + 'tr'):
                self.a.ear.decode = lambda x: loop
                await self.a.partial(None, self.a.epoch)
                await self.a.recognize(None, self.a.epoch)
            self.assertFalse(any(c.kwargs.get('heard') for c in emit.call_args_list))
            send.assert_not_awaited()
            await self.a.handle(dict(op='send', text=raw))
            send.assert_awaited_once_with(raw)
            for phrase in ('Pupupu.', 'Type ' + raw, 'Please repeat that.'):
                self.assertEqual(engine.transcript(phrase), phrase)

    def test_isolated_click_does_not_set_the_decoder_gain(self):
        import numpy as np
        from unittest.mock import Mock
        listener = engine.Listener()
        listener.model = Mock()
        listener.model.transcribe.return_value = []
        samples = np.full(16000,.0004,dtype='<f4')
        samples[0] = .9
        listener.decode(samples)
        audio = listener.model.transcribe.call_args.args[0]
        self.assertGreater(np.std(audio[:13000]), .01)
        self.assertGreater(float(audio[3000]), .03)
        self.assertLessEqual(float(np.abs(audio).max()), 1.)
        self.assertAlmostEqual(float(samples[3000]), .0004)
