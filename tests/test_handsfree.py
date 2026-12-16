"""Recognized commands should use verified Mac controls without a chat round trip."""
import unittest
from unittest.mock import AsyncMock, patch

import engine


class HandsFreeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.a = engine.Assistant()
        self.a.mic = True
        self.events, self.targets, self.actions = [], [], []
        self.enterContext(patch.object(engine, 'emit', side_effect=lambda **e:self.events.append(e)))
        self.speech = self.enterContext(patch.object(self.a, 'read', new_callable=AsyncMock))
        self.provider = self.enterContext(patch.object(engine, 'ask', new_callable=AsyncMock,
                            return_value=('Advice', 'Click the yellow minimize button in ChatGPT')))

        async def driver(action, stop, check):
            if check == 'remember':
                return 'ready'
            if check == 'identify':
                self.targets.append(action)
                if action and action['name'] not in ('', 'ChatGPT', 'Notes'):
                    return 'Which app?'
                return {'name':'ChatGPT','ref':'chat-1'}
            self.actions.append((action, check))
            if action == 'switch to ChatGPT':
                return 'Focused ChatGPT.'
            return 'Minimized.'
        self.enterContext(patch.object(engine, 'direct', side_effect=driver))

    async def hear(self, words, overlap=''):
        self.a.ear.decode = lambda x:words
        await self.a.recognize(None, self.a.epoch, overlap)
        if self.a.current:
            await self.a.current

    async def test_named_app_commands(self):
        for words in ('Can you minimize the open Chat GPT app?',
                      'Minimize the OpenChat GPT app.',
                      'Would you please minimise Chat G P T for me?',
                      'Moot, minimize ChatGPT.',
                      'Minimize the ChatGPT app that is open.',
                      'Can you minimize the chat GPT window, please?'):
            with self.subTest(words):
                self.actions.clear()
                await self.hear(words)
                self.assertEqual(self.actions, [({'verb':'minimize','ref':'chat-1'}, 'reference')])
                self.assertEqual(self.targets[-1]['name'], 'ChatGPT')
                self.assertFalse(self.a.pending)
        self.provider.assert_not_awaited()
        await self.hear('Bring it back.')
        self.assertEqual(self.actions[-1], ({'verb':'restore','ref':'chat-1'}, 'reference'))

    async def test_current_and_named_restore(self):
        await self.hear('Could you minimize this window?')
        self.assertEqual(self.targets[-1]['name'], '')
        await self.hear('Please restore the Chat GPT window.')
        self.assertEqual(self.targets[-1]['name'], 'ChatGPT')
        self.assertEqual(self.actions[-1][0]['verb'], 'restore')
        self.provider.assert_not_awaited()

    async def test_wrong_name_does_not_act_on_front_window(self):
        await self.hear('Can you minimize the OpenShift GPT app?')
        self.assertFalse(self.actions)
        self.assertFalse(self.a.pending)
        self.provider.assert_not_awaited()
        self.speech.assert_awaited_with('Which app?')

    async def test_review_is_voice_operable(self):
        self.a.auto = False
        await self.hear('Please minimize Chat GPT.')
        self.assertFalse(self.actions)
        self.assertTrue(self.a.pending)
        self.assertIn('confirm', self.speech.await_args.args[0].lower())
        await self.hear('Confirm.', 'Prior reply')
        self.assertFalse(self.actions)
        self.assertTrue(self.a.pending)
        await self.hear('Confirm.')
        self.assertEqual(self.actions, [({'verb':'minimize','ref':'chat-1'}, 'reference')])
        await self.hear('Minimize ChatGPT.')
        await self.hear('Cancel.')
        await self.hear('Confirm.')
        self.assertEqual(len(self.actions), 1)

    async def test_no_automatic_model_steps_or_ambiguous_speech(self):
        for phrase in ('How do I minimize ChatGPT?', "Don't minimize ChatGPT.",
                       'Can you minimize ChatGPT then open Notes?', 'Could you click Send?'):
            await self.hear(phrase)
            self.assertFalse(self.actions)
            await self.hear('Cancel.')
        await self.hear('Minimize Chat GPT.', 'Prior reply')
        self.assertTrue(self.a.pending)
        self.assertFalse(self.actions)

    async def test_normalize_simple_navigation(self):
        for words, command in [('Can you please scroll down?', 'scroll down'),
                               ('Could you switch to Chat GPT?', 'switch to ChatGPT'),
                               ('OpenChat GPT', 'open ChatGPT')]:
            await self.hear(words)
            self.assertEqual(self.actions[-1], (command, False))
        self.provider.assert_not_awaited()

    async def test_switch_then_minimize_then_reopen(self):
        await self.hear('Can you switch to Chat GPT?')
        await self.hear('Minimize it.')
        await self.hear('Open it again.')
        self.assertEqual(self.actions, [('switch to ChatGPT',False),
            ({'verb':'minimize','ref':'chat-1'},'reference'),
            ({'verb':'restore','ref':'chat-1'},'reference')])
        self.provider.assert_not_awaited()
