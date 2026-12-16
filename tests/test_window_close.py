"""Only a complete, explicit window request can enter review."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
import unittest

import engine
from window_commands import request_text, requested_window_change
from window_close import perform


class RequestedWindowChange(unittest.IsolatedAsyncioTestCase):
    async def test_both_clauses_are_handled_locally_and_reviewed_once(self):
        a = engine.Assistant()
        a.voice = 'off'
        target = {'name':'System Settings', 'ref':'window-1'}
        driver = AsyncMock(side_effect=[target,'ready','Window closed.'])
        with patch.object(engine, 'emit'), patch.object(engine,'ask',new_callable=AsyncMock) as provider, patch.object(engine,'direct',driver):
            await a.start("Do you see the System Settings open on my screen? Can you please close it?")
            await a.current
            self.assertEqual(a.pending[0],{'ref':'window-1','verb':'close'})
            self.assertEqual(driver.await_count,2)
            self.assertEqual(driver.await_args_list[0].args[0]['name'],'System Settings')
            self.assertEqual(driver.await_args_list[1].args[0]['verb'],'verify')
            await a.start('Confirm')
            await a.current
            self.assertEqual(driver.await_args.args[0],{'ref':'window-1','verb':'close'})
            self.assertEqual(a.receipt[2],'Window closed.')
            await a.start('Confirm')
            self.assertEqual(driver.await_count,3)
            provider.assert_not_awaited()

    def test_do_not_infer_a_close(self):
        for raw in ['Do you see System Settings open on my screen?', 'System Sub.',
                    'Do you see System Settings open? Could you please close',
                    'Please do not close it', 'Close every window', 'Close Notes and Mail',
                    'What happens if I close it?', 'Type close it', 'Close this tab']:
            self.assertIsNone(requested_window_change(request_text(raw)),raw)
        self.assertEqual(requested_window_change(request_text('Can you close it?')),('close',None))
        self.assertEqual(requested_window_change('Close System Settings'),('close','System Settings'))

    def test_target_changes_save_sheets_and_rechecks(self):
        owner = Mock()
        owner.isTerminated.return_value = False
        owner.processIdentifier.return_value = 8
        stop = asyncio.Event()
        fields = {('app','FocusedWindow'):'win',('win','Subrole'):'AXStandardWindow',
                  ('win','CloseButton'):'btn',('btn','Window'):'win',('btn','Enabled'):True,
                  ('btn','Subrole'):'AXCloseButton',('app','Windows'):['win']}
        q = SimpleNamespace(front=lambda:8,context=lambda w:((),1),
            attr=lambda obj,name:fields.get((obj,name)),ax=Mock())
        press = q.ax.AXUIElementPerformAction
        def close():
            return perform(q,owner,'app','win',(1,),stop)
        for key, value in [(('app','FocusedWindow'),'other'), (('win','Sheets'),['save']),
                           (('win','Modal'),True), (('btn','Enabled'),False), (('btn','Window'),'other')]:
            with patch.dict(fields,{key:value}):
                self.assertNotEqual(close(),'Window closed.')
                press.assert_not_called()
        def prompt(*args):
            fields['win','Sheets']=['save']
            return 0
        press.side_effect=prompt
        self.assertIn('dialog',close())
        press.assert_called_once_with('btn','AXPress')
        del fields['win','Sheets']
        press.reset_mock()
        def accepted(*args):
            fields['app','Windows']=[]
            return 0
        press.side_effect=accepted
        self.assertEqual(close(),'Window closed.')
        press.assert_called_once_with('btn','AXPress')
