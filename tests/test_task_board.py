"""Task drafts never retain approval or expose dictated values in summaries."""
import unittest
from unittest.mock import patch

import engine
import steps
import task_board
import test_steps


class BoardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.b = task_board.TaskBoard()
        self.addCleanup(self.b.clear)

    async def test_independent_drafts_confirmed_completion_only(self):
        b=self.b
        self.assertIn('queued',b.command('Queue task click Cobalt'))
        self.assertIn('queued',b.command('Queue task type "Secret"'))
        self.assertNotIn('Secret',b.command('list tasks'))
        commands=b.command('start next task')
        self.assertEqual(commands,['click Cobalt'])
        self.assertIsNone(b.begin(commands))
        b.review(commands)
        self.assertIn('unverified',b.command('finish task'))
        self.assertEqual(b.command('switch to task two'),['type "Secret"'])
        self.assertIn('Task 1 paused',b.command('list tasks'))
        self.assertEqual(b.command('resume task 1'),commands)
        b.review(commands)
        run=b.begin(commands)
        run.checkpoint('started',1)
        run.checkpoint('verified',1)
        run.checkpoint('sealed',1)
        b.finish(run)
        self.assertIn('Task 1 finished',b.command('list tasks'))
        self.assertIsInstance(b.command('resume task 1'),str)
        self.assertIn('removed',b.command('cancel task two'))
        self.assertNotIn('Task 2',b.command('list tasks'))

    async def test_capacity_expiry_and_unsafe_actions(self):
        b=self.b
        for text in ('click Send','click Jade then click Buy','run a shell command'):
            self.assertNotIn('queued',b.command('queue task '+text))
        for i in range(task_board.LIMIT):
            self.assertIn('queued',b.command('Queue task scroll down'))
        self.assertIn('full',b.command('Queue task click Cobalt'))
        b.tasks[2].plan.deadline=1
        self.assertIn('queued',b.command('Queue task click Violet'))
        self.assertNotIn('Task 2',b.command('list tasks'))
        b.clear()
        self.assertEqual(b.command('list tasks'),'No recent tasks.')

    async def test_nonclick_preflight_can_pause_before_write(self):
        b=self.b
        commands=['scroll down','click Jade']
        self.assertTrue(b.new())
        b.review(commands)
        run=b.begin(commands)
        q=test_steps.CommandTests()._desktop()
        with patch.dict('sys.modules',quick=q),patch('effects._scroll_target',return_value=None):
            steps.execute(commands,lambda:False,lambda _:None,checkpoint=run.checkpoint)
        b.finish(run)
        self.assertIn('paused',b.command('list tasks'))
        self.assertEqual(b.command('resume task one'),commands)

    async def test_lost_restore_does_not_replay_prior_minimize(self):
        b=self.b
        commands=['minimize window','restore window']
        b.new()
        b.review(commands)
        run=b.begin(commands)
        run.checkpoint('started',1)
        run.checkpoint('verified',1)
        run.checkpoint('sealed',1)
        b.finish(run)
        self.assertIn('named app',b.command('resume task'))
        self.assertFalse(b.begin(commands))

    async def test_end_to_end_requires_fresh_review(self):
        a=engine.Assistant()
        a.voice='off'
        self.addCleanup(a.plan.clear)
        writes=[]
        async def driver(action,stop,check):
            if check=='identify':return {'ref':'id','name':'Fixture'}
            if check in ('remember','verify'):return 'ready'
            self.assertEqual(check,'steps')
            stop.checkpoint('started',1)
            writes.append(action)
            stop.checkpoint('verified',1)
            stop.checkpoint('sealed',1)
            return 'Verified the remaining step.'
        self.enterContext(patch.object(engine,'emit'))
        self.enterContext(patch.object(engine,'direct',side_effect=driver))
        async def request(text):
            await a.start(text)
            if a.current:await a.current
        await request('Queue task click Jade')
        self.assertFalse(a.pending)
        await request('start next task')
        self.assertTrue(a.pending)
        await request('pause task')
        await request('confirm')
        self.assertFalse(writes)
        await request('resume task one')
        self.assertTrue(a.pending)
        self.assertFalse(writes)
        await request('confirm')
        self.assertEqual(writes,[['click Jade']])
        self.assertIn('finished',a.plan.command('list tasks'))
        await request('stop')
        self.assertFalse(a.plan.tasks)
