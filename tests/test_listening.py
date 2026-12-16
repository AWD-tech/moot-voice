import asyncio
import unittest
from unittest.mock import patch, AsyncMock
import engine

class SpokenWindowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.a=engine.Assistant()
        self.a.mic=True
        self.a.voice='off'
        self.events=[]
        self.enterContext(patch.object(engine,'emit',side_effect=lambda **e:self.events.append(e)))
        self.apps=self.enterContext(patch.object(engine.app_names,'installed',return_value=['Notes.app']))
        self.ask=self.enterContext(patch.object(engine,'ask',new_callable=AsyncMock,return_value=('OK','')))
        self.calls=[]
        async def driver(action,stop,check):
            self.calls.append((action,check))
            if check=='identify':
                return dict(name=action['name'] or 'Front',ref='fresh')
            return 'Hidden.'
        self.enterContext(patch.object(engine,'direct',side_effect=driver))

    async def hear(self,text,overlap=''):
        self.a.ear.decode=lambda audio:text
        await self.a.recognize(None,self.a.epoch,overlap)
        if self.a.current:await self.a.current

    async def test_ask_once_and_use_fresh_name(self):
        self.a.subject=('Old','stale',engine.time.monotonic())
        await self.hear('Please hide.')
        self.assertFalse(self.calls)
        self.assertTrue(any('Which app' in e.get('answer','') for e in self.events))
        await self.hear('Notes.')
        self.apps.assert_called_once_with('Notes')
        self.ask.assert_not_awaited()
        await self.hear('Notes.')
        self.assertEqual(self.calls,[({'name':'Notes','verb':'hide'},'identify'),
                                     ({'verb':'hide','ref':'fresh'},'reference')])

    async def test_ambiguous_expired_and_interrupted_replies(self):
        for reason in ('ambiguous','missing','expired','mic','cancel','unrelated','overlap','interruption'):
            await self.hear('Minimise.')
            self.apps.return_value=['Notes.app']
            if reason=='ambiguous':self.apps.return_value=['A','B']
            if reason=='missing':self.apps.return_value=[]
            if reason=='expired':self.a.awaiting_app=('minimize',engine.time.monotonic()-1)
            if reason=='mic':await self.a.handle(dict(op='mic',on=True))
            if reason=='cancel':await self.hear('Cancel.')
            if reason=='unrelated':await self.hear('What time is it?')
            if reason=='interruption':self.a.interrupt()
            await self.hear('Notes.', 'Which app?' if reason=='overlap' else '')
            await self.hear('Notes.')
            self.assertFalse(self.calls,reason)

    async def test_typed_and_explicit_front_window_keep_their_meaning(self):
        await self.a.handle(dict(op='send',text='hide'))
        await self.a.current
        await self.hear('Minimize this window.')
        self.assertEqual([action['name'] for action,check in self.calls if check=='identify'],['',''])

    async def test_named_corrections_replace_review_and_respect_manual_mode(self):
        await self.hear('Actually, open Notes.')
        self.assertEqual(self.calls,[('open Notes',False)])
        self.a.auto=False
        await self.hear('Hide Notes.')
        await self.hear('No, I meant minimize Chrome.')
        self.assertEqual(self.calls[-1],({'name':'Chrome','verb':'minimize'},'identify'))
        self.assertEqual(self.a.pending[0],{'ref':'fresh','verb':'minimize'})
        await self.hear('Cancel.')
        await self.hear('Confirm.')
        self.assertEqual(len(self.calls),3)
        self.ask.assert_not_awaited()

    def test_correction_never_extracts_an_embedded_action(self):
        for text in ('Type Actually, open Notes.', 'Actually, confirm.', 'Actually, open Notes?',
                     'Actually, “open Notes”', 'Actually, do not open Notes.',
                     'No, I meant hide Notes then open Chrome.', 'Actually, minimize it.'):
            self.assertEqual(engine.spoken_correction(text),text)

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
