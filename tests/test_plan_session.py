"""Resume only the undispatched tail. No real app, speech service or provider."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import engine
import plan_session
import steps
import test_steps


class PlanSessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.plan = plan_session.PlanSession()
        self.addCleanup(self.plan.clear)
        self.actions = ['click Cobalt', 'click Jade', 'click Orchid']
        self.plan.review(self.actions)

    async def test_status_has_no_command_or_private_text(self):
        self.plan.review(['type "Secret"', 'click Jade'])
        self.assertIn('0 of 2', self.plan.status())
        self.assertNotIn('Secret', self.plan.status())
        self.assertIsNone(self.plan.begin(self.actions))

    async def test_malformed_or_incomplete_checkpoint_stream_is_not_resumable(self):
        for stages in [
                [], [('started',1)], [('started',1),('verified',1)],
                [('started',1),('sealed',0)], [('verified',1),('sealed',0)],
                [('started',2),('sealed',0)], [('sealed',0),('started',1)],
                [('started',1),('verified',1),('sealed',0)]]:
            with self.subTest(stages=stages):
                self.plan.review(self.actions)
                run = self.plan.begin(self.actions)
                for event in stages:
                    run.checkpoint(*event)
                self.plan.finish(run)
                self.assertFalse(self.plan.active())
                self.assertIn('may have run', self.plan.status())

    async def test_edited_steps_revalidate_without_splitting_literals(self):
        self.assertEqual(self.plan.revise(2, 'type “Then click Send”'),
                         ['click Cobalt','type "Then click Send"','click Orchid'])
        for replacement in ('click Send','click A then click B', 'click Ｓｅｎｄ', 'restore it'):
            self.assertFalse(self.plan.revise(1, replacement))
        self.assertFalse(self.plan.revise(0,'click A'))
        self.assertFalse(self.plan.revise(4,'click A'))
        self.assertIsNone(plan_session.command('pause music',True))
        self.assertIsNone(plan_session.command('pause',False))

    async def test_expiry_and_stop_ignore_late_replies(self):
        run = self.plan.begin(self.actions)
        self.plan.clear()
        run.checkpoint('sealed',0)
        self.plan.finish(run)
        self.assertFalse(self.plan.active())
        self.plan.review(self.actions)
        self.plan.deadline = 1
        self.assertFalse(self.plan.active())
        self.assertFalse(self.plan.remaining)

    async def test_checkpoint_at_real_click_dispatch_boundary(self):
        q = test_steps.CommandTests()._desktop()
        xy = (12,20)
        q.attrs.update({('c','Role'):'AXCheckBox',('c','Window'):'chat',
                        ('c','Enabled'):True,('c','Title'):'Cobalt',('c','Value'):0})
        q.point.return_value = xy
        q.hit.return_value = q.on_display.return_value = True
        stopped = False
        def find(_win,target,_guard):
            nonlocal stopped
            if target=='cobalt':return [('c',xy)]
            stopped = True
            return []
        q.find.side_effect = find
        run = self.plan.begin(self.actions)
        def press(*_):
            self.assertEqual((run.started,run.verified),(1,0))
            q.attrs['c','Value'] = 1
            return 0
        q.ax.AXUIElementPerformAction.side_effect = press
        with patch.dict('sys.modules',quick=q):
            result = steps.execute(self.actions,lambda:stopped,lambda _:None,
                                   checkpoint=run.checkpoint)
        self.assertIn('Stopped',result)
        self.plan.finish(run)
        self.assertEqual(self.plan.remaining,('click Jade','click Orchid'))
        self.assertFalse(self.plan.revise(1,'click Cobalt'))
        self.assertEqual(self.plan.revise(2,'click Violet'),['click Violet','click Orchid'])
        q.ax.AXUIElementPerformAction.assert_called_once()

    async def test_single_step_requires_resumption_flag(self):
        self.assertIn('2–8',steps.execute(['click A'],lambda:False,self.fail))
        self.assertIn('Unsupported',steps.execute(['click Send'],lambda:False,self.fail,allow_single=True))
        q = test_steps.CommandTests()._desktop()
        progress = plan_session.Progress(1)
        with patch.dict('sys.modules',quick=q):
            result = steps.execute(['switch to Notes'],lambda:False,lambda _:None,
                                   checkpoint=progress.checkpoint,allow_single=True)
        self.assertTrue(progress.complete)
        self.assertEqual(progress.verified,1)
        self.assertEqual(result,'Verified the remaining step.')


class PlanRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.a = engine.Assistant()
        self.addCleanup(self.a.plan.clear)
        self.events = []
        self.enterContext(patch.object(engine,'emit',side_effect=lambda **e:self.events.append(e)))
        self.speech = self.enterContext(patch.object(self.a,'read',new_callable=AsyncMock))
        self.ask = self.enterContext(patch.object(engine,'ask',new_callable=AsyncMock))
        self.enterContext(patch.object(engine,'direct',side_effect=self.direct))
        self.running = asyncio.Event()
        self.executed = []
        self.changed = self.uncertain = False

    async def direct(self,action,stop,check):
        if check=='remember':return 'ready'
        if check=='identify':return {'ref':'fixture','name':'Fixture'}
        if check=='verify':return 'changed' if self.changed else 'ready'
        if check!='steps':raise AssertionError(check)
        self.executed.append(tuple(action))
        stop.checkpoint('started',1)
        if self.uncertain:
            stop.checkpoint('sealed',0)
            return 'Could not verify step 1.'
        stop.checkpoint('verified',1)
        if len(action)>1:
            self.running.set()
            await asyncio.wait_for(stop.wait(),2)
        stop.checkpoint('sealed',1)
        return 'Stopped.' if stop.is_set() else 'Verified the remaining step.'

    async def request(self,text):
        await self.a.start(text)
        if self.a.current:await self.a.current

    async def test_pause_middle_change_remaining_and_reconfirm(self):
        await self.request('Click Cobalt then click Jade')
        await self.a.start('confirm')
        await asyncio.wait_for(self.running.wait(),1)
        await self.request('pause task')
        self.assertIn('1 of 2',self.speech.await_args.args[0])
        self.assertIsNone(self.a.pending)
        await self.request('plan status')
        self.assertIn('1 of 2',self.speech.await_args.args[0])
        await self.request('change step one to click Violet')
        self.assertIsNone(self.a.pending)
        await self.request('change step two to click Orchid')
        self.assertIn('Fixture',self.speech.await_args.args[0])
        self.assertEqual(self.a.pending[0],['click Orchid'])
        self.assertEqual(len(self.executed),1)
        await self.request('confirm')
        self.assertEqual(self.executed,[('click Cobalt','click Jade'),('click Orchid',)])
        await self.request('resume task')
        self.assertIn('2 of 2',self.speech.await_args.args[0])
        self.assertIsNone(self.a.pending)
        self.ask.assert_not_awaited()

    async def test_replacement_requires_review_and_stop_discards(self):
        await self.request('Click Cobalt then click Jade')
        await self.request('Actually, click Send instead')
        self.assertIsNone(self.a.pending)
        await self.request('Actually, click Orchid instead')
        self.assertEqual(self.a.pending[0],['click Orchid','click Jade'])
        await self.request('pause task')
        await self.request('confirm')
        self.assertFalse(self.executed)
        await self.request('resume plan')
        self.assertEqual(self.a.pending[0],['click Orchid','click Jade'])
        await self.request('stop')
        await self.request('resume task')
        self.assertIsNone(self.a.pending)
        self.assertFalse(self.executed)
        self.ask.assert_not_awaited()

    async def test_changed_window_or_unknown_write_blocks_resume(self):
        await self.request('Click Cobalt then click Jade')
        self.changed = True
        await self.request('resume task')
        self.assertIsNone(self.a.pending)
        self.assertFalse(self.executed)
        self.changed = False
        self.uncertain = True
        await self.request('resume task')
        await self.request('confirm')
        await self.request('resume task')
        self.assertIsNone(self.a.pending)
        self.assertIn('may have run',self.speech.await_args.args[0])
        self.assertEqual(len(self.executed),1)

    async def test_no_resume_after_explicit_cancel_clear_or_provider_change(self):
        for event in ({'op':'clear'},{'op':'stop'},{'op':'options','provider':'Codex','voice':'off'}):
            await self.request('Click Cobalt then click Jade')
            await self.a.handle(event)
            self.assertFalse(self.a.plan.active(),event)
            await self.request('resume task')
            self.assertIsNone(self.a.pending)
