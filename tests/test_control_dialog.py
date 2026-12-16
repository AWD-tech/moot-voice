"""Exercise the same local intent routing for typing and final speech."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import control_dialog
import engine


class Dialog(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.a=engine.Assistant()
        self.a.voice='off'
        self.events=[]
        self.enterContext(patch.object(engine,'emit',side_effect=lambda **e:self.events.append(e)))
        self.ask=self.enterContext(patch.object(engine,'ask',new_callable=AsyncMock,return_value=('Answer','')))
        self.enterContext(patch.object(engine,'direct',side_effect=self.driver))
        self.ops=[]
        self.on=False

    async def asyncTearDown(self):
        self.a.drop_control()
        if self.a.tracker:
            self.a.tracker.cancel()
            await asyncio.gather(self.a.tracker,return_exceptions=True)

    async def driver(self,request,stop,check):
        self.assertEqual(check,'control')
        self.ops.append(request)
        op=request['op']
        reply=dict(token='abc',app='Lab',label='Cobalt')
        if op=='locate':
            return dict(reply,overlay=dict(x=55,y=20,kind=request['kind']),answer='Marked Cobalt.')
        self.assertEqual(request['token'],'abc')
        if request.get('preview'):
            return dict(reply,review='nonce',answer='Turn Cobalt on in Lab')
        if op in ('on','off'):
            self.on=op=='on'
        return dict(reply,verified=True,answer='on' if self.on else 'off')

    async def say(self,text):
        self.events.clear()
        await self.a.start(text)
        if self.a.current:await self.a.current
        return next((e['answer'] for e in reversed(self.events) if e.get('answer')),'')

    async def test_followup_and_manual_change(self):
        self.assertIn('Marked',await self.say('Show me the Cobalt switch'))
        self.assertEqual(await self.say('Can you turn it on?'),'on')
        self.on=False
        self.assertEqual(await self.say('Did that work?'),'off')
        self.assertEqual(await self.say('Check it'),'off')
        self.assertEqual(self.ops[-1]['op'],'state')
        self.assertEqual(await self.say('Actually, turn it back off'),'off')
        self.assertEqual(self.ops[-1]['op'],'off')
        self.ask.assert_not_awaited()

    async def test_confirmation_and_dismiss(self):
        self.a.auto=False
        await self.say('Circle Cobalt')
        self.assertIn('Lab',await self.say('Turn it on'))
        self.assertFalse(self.on)
        self.assertEqual(await self.say('Confirm'),'on')
        self.assertEqual(self.ops[-1]['review'],'nonce')
        await self.a.handle(dict(op='dismiss',anchor='abc'))
        self.assertIn('first',await self.say('Turn it off'))
        self.assertTrue(self.on)
        self.ask.assert_not_awaited()

    async def test_unrelated_turn_revokes_reference(self):
        for turn in ('Stop','What is the capital of France?'):
            await self.say('Circle Cobalt')
            await self.say(turn)
            self.assertIn('first',await self.say('Click it'))
            self.assertIsNone(self.a.pending)
        self.assertFalse(self.on)

    def test_narration_is_not_consent(self):
        for text in ('How do I turn it on','Do not turn it on','Click it and send','Type turn it on'):
            self.assertIsNone(control_dialog.followup(text))
        self.assertIsNone(control_dialog.mark_request('Where is Toronto'))
