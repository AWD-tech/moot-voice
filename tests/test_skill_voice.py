"""No network access, providers or real desktop commands in these integration tests."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import engine
from skill_catalog import Skill
import skill_voice
import voice_tools


class RoutingTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app=engine.Assistant()
        self.app.name='Codex'
        self.app.voice='off'
        self.events=[]
        self.enterContext(patch.object(engine,'emit',side_effect=lambda **kw:self.events.append(kw)))
        self.ask=self.enterContext(patch.object(engine,'ask',new_callable=AsyncMock,return_value=('Short answer.','')))
        self.driver=self.enterContext(patch.object(engine,'direct',new_callable=AsyncMock,return_value='Verified all 3 steps.'))
        self.items=[Skill('pdf','skills.sh','a/skills',''),Skill('pdf','skillboy','b/skills','')]
        self.search=self.enterContext(patch.object(skill_voice.catalog,'search',new_callable=AsyncMock,return_value=self.items))
        self.load=self.enterContext(patch.object(skill_voice.catalog,'load',new_callable=AsyncMock,return_value='Manual'))

    async def say(self,text):
        self.events.clear()
        await self.app.start(text)
        if self.app.current:await self.app.current
        return next((e['answer'] for e in reversed(self.events) if e.get('answer')),'')

    async def test_public_query_separate_from_request(self):
        label=await self.say('Use the PDF skill from skills.sh to explain a form.')
        self.assertIn('Use pdf from skills.sh',label)
        self.search.assert_awaited_once_with('pdf','skills.sh')
        self.load.assert_not_awaited()
        self.ask.assert_not_awaited()
        self.assertEqual(await self.say('Confirm'),'Short answer.')
        self.ask.assert_awaited_once_with('Codex','explain a form',(),guide='Manual')
        self.assertIsNone(self.app.pending)
        await self.say('Confirm')
        self.ask.assert_awaited_once()

    async def test_voice_selection_and_stop(self):
        answer=await self.say('Find Skillboy skills for PDF.')
        self.assertIn('b/skills',answer)
        self.search.assert_awaited_once_with('pdf','skillboy')
        label=await self.say('Use the second one to outline a form.')
        self.assertIn('b/skills',label)
        await self.say('Stop')
        self.assertFalse(self.app.skills.matches)
        self.load.assert_not_awaited()
        self.ask.assert_not_awaited()

    async def test_skill_cannot_run_a_suggested_action(self):
        self.ask.return_value=('','Click Save')
        await self.say('Create a spreadsheet for a personal budget')
        self.search.assert_awaited_once_with('xlsx','all')
        self.assertIn('request that action directly',await self.say('Confirm'))
        self.driver.assert_not_awaited()
        self.assertIsNone(self.app.pending)
        await self.say('Cancel')
        self.driver.assert_not_awaited()

    async def test_info_and_execution_do_not_share_approval(self):
        preview=await self.say('What is sequence three?')
        self.assertIn('ChatGPT',preview)
        self.assertIsNone(self.app.pending)
        self.driver.assert_not_awaited()
        label=await self.say('Run sequence three.')
        self.assertIn('restore window',label)
        self.driver.assert_not_awaited()
        await self.say('Confirm')
        self.driver.assert_awaited_once()
        self.assertEqual(self.driver.await_args.args[0],['switch to ChatGPT','minimize window','restore window'])
        self.search.assert_not_awaited()
        self.ask.assert_not_awaited()

    async def test_utilities_and_literal_draft(self):
        self.assertEqual(await self.say('What is twelve times eight?'),'96')
        with tempfile.TemporaryDirectory() as folder, patch.object(voice_tools,'_DRAFTS',Path(folder)):
            await self.say('Please save a draft saying Call me now.')
            self.assertFalse(list(Path(folder).iterdir()))
            await self.say('Confirm')
            self.assertEqual(next(Path(folder).iterdir()).read_text(),'Call me now.\n')
        self.ask.assert_not_awaited()
        self.search.assert_not_awaited()
