"""A local screen answer binds a window without sharing screen content with chat."""
import unittest
from unittest.mock import patch, AsyncMock
import engine

class FollowUpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.a = engine.Assistant()
        self.a.voice = 'off'
        self.events = []
        self.enterContext(patch.object(engine, 'emit', side_effect=lambda **e:self.events.append(e)))
        self.capture = self.enterContext(patch.object(self.a.screen, 'request', new_callable=AsyncMock,
                                                      return_value={'answer':'Detailed label text'}))
        self.provider = self.enterContext(patch.object(engine, 'ask', new_callable=AsyncMock,return_value=('Chat','')))
        self.actions = []
        async def driver(action, stop, check):
            if check == 'identify':
                return {'name':'ChatGPT','ref':'window-1'}
            self.actions.append((action,check))
            return 'Minimized.'
        self.enterContext(patch.object(engine,'direct',side_effect=driver))

    async def say(self, phrase):
        self.events.clear()
        await self.a.start(phrase)
        if self.a.current:await self.a.current
        return next((e['answer'] for e in reversed(self.events) if e.get('answer')),None)

    async def test_name_and_pronoun(self):
        for prompt in ("What's on screen?", "What's currently shown on screen?",
                       "What app am I looking at?", "What is on my display right now?"):
            self.assertEqual(await self.say(prompt),'ChatGPT')
        for follow in ("Can you minimize it?", "Minimise that window please.",
                       "Could you please minimize that?", "And now minimize it."):
            self.assertEqual(await self.say(follow),'Minimized.')
            self.assertEqual(self.actions[-1],({'ref':'window-1','verb':'minimize'},'reference'))
        self.capture.assert_not_awaited()
        self.provider.assert_not_awaited()

    async def test_detail_is_explicit(self):
        self.assertEqual(await self.say('Describe what is on my screen.'),'Detailed label text')
        self.assertEqual(await self.say('Read the screen.'),'Detailed label text')

    async def test_review_binds_original_window(self):
        self.a.auto=False
        await self.say("What's on screen?")
        self.assertIn('ChatGPT',await self.say('Can you minimize it?'))
        self.assertFalse(self.actions)
        self.assertEqual(await self.say('Confirm'),'Minimized.')
        self.assertEqual(len(self.actions),1)

    async def test_cancel_and_topic_change(self):
        for interruption in ('stop','What is the capital of France?'):
            await self.say("What's on screen?")
            await self.say(interruption)
            await self.say('Can you minimize it?')
            self.assertFalse(self.actions)
