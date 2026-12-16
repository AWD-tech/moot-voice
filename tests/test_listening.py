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
