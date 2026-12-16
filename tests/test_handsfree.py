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

    async def test_conversational_leadin_uses_app_path_not_a_proposed_click(self):
        for spoken, name in [
            ('Okay, show Google Chrome.', 'Google Chrome'),
            ('OK. Please show the Chrome browser.', 'Chrome browser'),
            ('Hey Moot, okay, could you show Safari?', 'Safari'),
            ('All right, show Notes.', 'Notes'),
            ('Ok, show me Google Chrome.', 'Google Chrome'),
            ('Show me the Google Chrome app.', 'Google Chrome'),
            ('Alright, show me the App Store, please.', 'App Store'),
            ('Okay, show Chrome for me.', 'Chrome'),
        ]:
            self.actions.clear()
            await self.hear(spoken)
            self.assertEqual(self.actions, [('show '+name, False)], spoken)
            self.assertIsNone(self.a.pending)
        self.provider.assert_not_called()

    async def test_reported_app_request_is_not_a_fresh_click(self):
        await self.hear('How does that even answer my question? I said open Google Chrome and you said several windows are open. What the fuck?')
        self.provider.assert_not_awaited()
        self.assertFalse(self.actions)
        self.assertIsNone(self.a.pending)
        reply=self.speech.await_args.args[0]
        self.assertIn('open Google Chrome', reply)
        self.assertIn('window', reply)
        self.assertNotIn('several', reply)
        self.assertIsNone(self.a.receipt)
        self.assertFalse(self.a.memory.request)

    async def test_complaint_clears_previous_window_and_pending_review(self):
        self.a.auto=False
        await self.hear('Minimize ChatGPT.')
        self.assertTrue(self.a.subject and self.a.pending)
        await self.hear('I said, “open Google Chrome,” and you said several windows were open.')
        self.assertIn('open Google Chrome',self.speech.await_args.args[0])
        self.assertIsNone(self.a.subject)
        self.assertIsNone(self.a.pending)
        await self.hear('Confirm.')
        await self.hear('Retry.')
        self.assertFalse(self.actions)
        self.provider.assert_not_awaited()

    async def test_quotes_reports_and_negation_do_not_offer_or_replay_actions(self):
        for words in ('I said open Google Chrome.', 'I said, “Open Google Chrome.”',
                      'I asked you to launch Safari.', 'I told you to show Notes.',
                      'They said open Safari.', '“Okay, show Google Chrome.”',
                      'If I say open Chrome, what happens?', 'I asked to launch Safari.',
                      'Do not open Chrome.', 'Okay, don’t show Chrome.',
                      'Can you not launch Chrome?', 'I told you not to open Notes.',
                      'I don’t want you to open Chrome.', 'Quote open Chrome unquote.',
                      'I never said open Google Chrome.', 'I said not to open Notes.'):
            with self.subTest(words):
                await self.hear(words)
                self.assertIsNone(self.a.pending)
                self.assertFalse(self.a.memory.request)
                self.assertFalse(self.actions or self.targets)
        self.provider.assert_not_awaited()

    async def test_dictation_and_draft_keep_reported_words(self):
        body='I said open Google Chrome and you said several windows are open.'
        await self.hear('Please type '+body)
        self.assertEqual(self.a.pending[0], 'type '+body)
        for verb in ('Create','Save','Write'):
            await self.hear(verb+' a draft saying '+body)
            self.assertEqual(self.a.pending[0].label.splitlines()[-1], body)
        self.assertFalse(self.actions)
        self.provider.assert_not_awaited()

    async def test_show_me_still_reads_the_screen_and_tracks_changes(self):
        self.a.screen.live=True
        with patch.object(self.a.screen, 'request', new_callable=AsyncMock,
                          return_value={'answer':'Visible text.'}) as observe:
            await self.hear('Show me the screen.')
            observe.assert_awaited_once_with('read')
            await self.hear('Show me what changed.')
            observe.assert_awaited_with('find',target='that',kind='point')
            await self.hear('Show me where Search is.')
            observe.assert_awaited_with('find',target='Search',kind='point')
        self.assertEqual(self.actions,[({'op':'locate','label':'Search','kind':'point'},'control')])
        self.provider.assert_not_awaited()

    async def test_show_me_a_named_app_on_screen_does_not_read_other_windows(self):
        with patch.object(self.a.screen, 'request', new_callable=AsyncMock,
                          return_value={'answer':'Visible text.'}) as observe:
            await self.hear('Show me Google Chrome on my screen.')
            await self.hear('Show me the Chrome browser on my display.')
            observe.assert_not_awaited()
            self.assertEqual(self.actions,[('show Google Chrome',False),('show Chrome browser',False)])
            await self.hear('Show me the text on my screen.')
            observe.assert_awaited_once_with('read')
            self.assertEqual(len(self.actions),2)
        self.provider.assert_not_awaited()

    async def test_unsafe_or_ambiguous_leadins_never_offer_a_click(self):
        for words in ('Okay, click Pay.', 'OK, confirm.', 'Okay, close System Settings.',
                      'Okay, press Send.', 'Okay, open the Help link.',
                      'Okay, show it.', 'Okay, launch sequence 3.',
                      'Okay, open Safari and hide Finder.', 'Okay, open Safari if ready.',
                      'Okay, show Chrome. Click Send.', 'Okay, show the Pay button.',
                      'Launch Safari then click Send.', 'Launch it.', 'Launch Pay.'):
            with self.subTest(words):
                await self.hear(words)
                self.assertFalse(self.actions or self.targets)
                self.assertIsNone(self.a.pending)
        self.provider.assert_not_awaited()

    async def test_app_leadin_review_and_launch(self):
        await self.hear('Okay, launch Chrome.')
        await self.hear('Launch Safari.')
        self.assertEqual(self.actions,[('open Chrome',False),('open Safari',False)])
        self.a.auto=False
        await self.hear('OK, show Google Chrome.')
        self.assertTrue(self.a.pending)
        self.assertEqual(self.a.pending[0],'show Google Chrome')
        self.provider.assert_not_awaited()

    def test_conversational_leadin_is_not_authority(self):
        for text in ('Okay, confirm', 'OK, click Pay', 'Okay, close System Settings',
                     'Okay, open Safari and hide Finder','Okay, open Safari when ready',
                     'Okay, then open Safari','Okay, do not show Chrome', 'Okay, show Chrome and then send it'):
            self.assertEqual(engine.request_text(text),text)
        self.assertEqual(engine.request_text('Type Okay, show Google Chrome.'),
                         'Type Okay, show Google Chrome.')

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
