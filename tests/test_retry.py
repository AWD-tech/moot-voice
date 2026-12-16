"""Short-lived local request memory. Retry is never an approval."""
from unittest.mock import AsyncMock,Mock,patch
import unittest
import numpy as np
import engine
import woof_speech


class RecallTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.a=engine.Assistant()
        self.a.voice='off'
        self.events=[]
        self.enterContext(patch.object(engine,'emit',side_effect=lambda **e:self.events.append(e)))
        self.driver=self.enterContext(patch.object(engine,'direct',new_callable=AsyncMock))
        self.provider=self.enterContext(patch.object(engine,'ask',new_callable=AsyncMock))
        self.provider.return_value=('Paris.','')

    async def say(self,t):
        self.events.clear()
        await self.a.handle(dict(op='send',text=t))
        if self.a.current:await self.a.current
        return next((e['answer'] for e in reversed(self.events) if e.get('answer')),'')

    async def test_retry_after_denied_minimize_reacquires_and_runs_only_once(self):
        self.driver.side_effect=['Allow Moot in Accessibility.',{'ref':'fresh','name':'Google Chrome'},'Minimized.']
        await self.say('Minimize Google Chrome.')
        self.assertIn('Minimize Google Chrome',await self.say('What did I just ask?'))
        self.assertEqual(await self.say('Retry.'),'Minimized.')
        self.assertEqual(self.driver.await_args.args[0],{'verb':'minimize','ref':'fresh'})
        self.assertIn('Minimize Google Chrome',await self.say('What did I previously ask?'))
        self.assertIn('already tried',await self.say('Retry.'))
        self.assertEqual(self.driver.await_count,3)
        self.provider.assert_not_awaited()

    async def test_spoken_retry_after_unverified_dispatch_never_moves_a_second_window(self):
        self.a.mic=True
        self.driver.side_effect=[{'ref':'first','name':'Google Chrome'},'Unable to verify.']
        for text in ('Minimize Google Chrome.', 'Retry.', 'What did I ask last?'):
            self.a.ear.decode=Mock(return_value=text)
            await self.a.recognize(np.ones(16000),self.a.epoch)
            await self.a.current
        self.assertEqual(self.driver.await_count,2)
        self.assertEqual(self.events[-2]['answer'],'Minimize Google Chrome.')
        self.provider.assert_not_awaited()

    async def test_retry_never_promotes_a_provider_proposal(self):
        self.provider.side_effect=[engine.Problem('No connection.'),('','minimize Google Chrome')]
        await self.say('What is the capital of France?')
        self.assertIn('name the action',await self.say('Retry it.'))
        self.assertIsNone(self.a.pending)
        self.driver.assert_not_awaited()

    async def test_question_retry_and_repeat(self):
        self.provider.side_effect=[engine.Problem('No connection.'),('Paris.','')]
        await self.say('What is the capital of France?')
        self.assertEqual(await self.say('Could you try again?'),'Paris.')
        self.assertEqual(self.provider.await_args.args[1],'What is the capital of France?')
        self.assertEqual(await self.say('Repeat that.'),'Paris.')
        self.assertEqual(self.provider.await_count,2)

    async def test_named_show_recalls_words_and_only_retries_before_dispatch(self):
        denied='Allow Moot in System Settings → Privacy & Security → Accessibility, then try again.'
        self.driver.side_effect=[denied,'Focused Google Chrome.',{'name':'Google Chrome','ref':'chrome'}]
        phrase='Okay, show Google Chrome.'
        self.assertEqual(await self.say(phrase),denied)
        self.assertEqual(await self.say('What is the last thing I asked you?'),phrase)
        self.assertEqual(await self.say('Try that command again.'),'Focused Google Chrome.')
        self.assertEqual(await self.say('What did I just ask?'),phrase)
        self.assertIn('already tried',await self.say('Retry.'))
        self.assertEqual([c.args[0] for c in self.driver.await_args_list],[
            'show Google Chrome','show Google Chrome',{'name':'Google Chrome','verb':'focus'}])
        self.provider.assert_not_awaited()

    async def test_unverified_launch_and_pronoun_never_replay(self):
        self.driver.return_value='I couldn’t verify that the requested app opened.'
        await self.say('Open Google Chrome.')
        self.assertIn('already tried',await self.say('Retry.'))
        self.assertEqual(await self.say('Minimize it.'),'Which window?')
        self.assertEqual(self.driver.await_count,1)
        self.provider.assert_not_awaited()

    async def test_status_check_does_not_lose_the_original_command_or_allow_replay(self):
        phrase='OK, minimize the Chrome browser.'
        self.driver.side_effect=[{'name':'Google Chrome','ref':'win'},'Minimized.','It’s minimized.']
        self.assertEqual(await self.say(phrase),'Minimized.')
        self.assertEqual(await self.say('What did I just ask?'),phrase)
        self.assertEqual(await self.say('Did you minimize it?'),'It’s minimized.')
        self.assertEqual(await self.say('What did I just ask?'),phrase)
        self.assertIn('already tried',await self.say('Retry.'))
        self.assertEqual(self.driver.await_count,3)
        self.provider.assert_not_awaited()

    async def test_stop_clear_change_provider_and_timeout(self):
        for op in ('stop','clear','options','timeout'):
            await self.say('What is the capital of France?')
            if op=='timeout':self.a.memory.stamp-=301
            else:await self.a.handle(dict(op=op,provider='Codex',voice='off'))
            self.provider.reset_mock()
            self.assertIn('no recent',(await self.say('Retry')).lower())
            self.provider.assert_not_awaited()

    async def test_retry_cannot_replay_private_text_or_approve(self):
        self.driver.return_value='ready'
        await self.say('Type blue jay')
        self.assertTrue(self.a.pending)
        self.driver.reset_mock()
        for text in ('Retry', 'What was my last request?', 'Confirm'):
            self.assertNotIn('blue jay',await self.say(text))
        self.driver.assert_not_awaited()
        self.provider.assert_not_awaited()

    def test_pronunciation_only_respells_whole_word(self):
        self.assertEqual(woof_speech.spoken_text('Retry, retrying, retry, re-try.'),
                         'Ree try, retrying, ree try, ree try.')

    def test_soft_speech_and_silence(self):
        ear=engine.Listener()
        ear.detector=Mock()
        ear.detector.update.return_value=.90
        for i in range(12):
            ear.add(np.full(320,.0005,dtype='<f4').tobytes(),16000)
        self.assertGreater(ear.voiced,2500)
        ear.clear()
        for i in range(12):
            ear.add(np.full(320,.00006,dtype='<f4').tobytes(),16000)
        self.assertFalse(ear.voiced)
