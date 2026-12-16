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

    async def test_named_settings_close_stays_local_and_uses_bound_window(self):
        for raw in ('close system settings', 'Close, System Settings.',
                    'Close the System Settings window that I have open on my Mac.',
                    'I request the action directly, I ask you to close system settings that is open to my Mac.',
                    'Could you please close the System Settings window on my Mac?',
                    'Close System Settings that’s currently open on my screen.'):
            a = engine.Assistant()
            a.voice='off'
            target={'name':'System Settings','ref':'one','systemSettings':True}
            driver=AsyncMock(side_effect=[target,'Window closed.'])
            with patch.object(engine,'emit'), patch.object(engine,'ask',new_callable=AsyncMock) as provider, patch.object(engine,'direct',driver):
                await a.handle(dict(op='send',text=raw))
                await a.current
                provider.assert_not_awaited()
                self.assertEqual(driver.await_count,2,raw)
                self.assertEqual(driver.await_args_list[0].args[0],dict(name='System Settings',verb='close'))
                self.assertEqual(driver.await_args.args[0],dict(ref='one',verb='close',settingsOnly=True))
                self.assertIsNone(a.pending)
                self.assertEqual(a.receipt[2],'Window closed.')
                await a.start('Did it close?')
                await a.current
                self.assertEqual(driver.await_count,2)
                provider.assert_not_awaited()

    async def test_review_preferences_and_ambiguous_commands(self):
        for raw in ('I did not ask you to close System Settings', 'If you close System Settings, what happens?',
                    'They said close System Settings.', 'Can you tell me how to close System Settings?',
                    'Close System Settings and erase my Mac.', 'Close my Settings tab', 'Close system',
                    'Click close System Settings', 'Do not close system settings.', 'Type close System Settings'):
            self.assertNotEqual(requested_window_change(request_text(raw)),('close','System Settings'),raw)
        for auto, verified in ((False,True),(True,False)):
            a=engine.Assistant()
            a.voice='off'
            a.auto=auto
            target=dict(name='System Settings', ref='one', systemSettings=verified)
            driver=AsyncMock(side_effect=[target,'ready'])
            with patch.object(engine,'emit'),patch.object(engine,'direct',driver):
                await a.start('Close System Settings')
                await a.current
            self.assertEqual(driver.await_args.args[0]['verb'],'verify')
            self.assertEqual(a.pending[0],dict(ref='one',verb='close'))

    def test_settings_close_checks_bundle_window_and_interruption(self):
        owner=Mock()
        owner.isTerminated.return_value=False
        owner.isHidden.return_value=False
        owner.processIdentifier.return_value=42
        owner.bundleIdentifier.return_value='com.apple.systempreferences'
        owner.bundleURL.return_value.path.return_value='/System/Applications/System Settings.app'
        fields={('app','FocusedWindow'):'win', ('app','Windows'):['win'],
                ('win','Modal'):False,('win','Minimized'):False,('win','Subrole'):'AXStandardWindow',
                ('win','CloseButton'):'btn', ('btn','Window'):'win',
                ('btn','Enabled'):True, ('btn','Subrole'):'AXCloseButton'}
        stop=asyncio.Event()
        q=SimpleNamespace(front=lambda:42,context=lambda w:((),1),kit=Mock(),
                          attr=lambda o,k: fields.get((o,k)),ax=Mock())
        def close():
            return perform(q,owner,'app','win',(1,),stop,settings_only=True)
        press=q.ax.AXUIElementPerformAction
        for key,value in [(('app','Windows'),['win','extra']), (('win','Sheets'),['alert']),
                          (('win','Edited'),True), (('win','Document'),'untitled'),
                          (('win','Modal'),True), (('win','Minimized'),True)]:
            with patch.dict(fields,{key:value}):
                self.assertNotEqual(close(),'Window closed.')
        owner.bundleIdentifier.return_value='other.app'
        self.assertNotEqual(close(),'Window closed.')
        owner.bundleIdentifier.return_value='com.apple.systempreferences'
        q.front=Mock(side_effect=[9,9,91])
        self.assertNotEqual(close(),'Window closed.')
        press.assert_not_called()
        q.front=Mock(side_effect=[9,9,42,42,42])
        def accepted(*args):
            fields['app','Windows']=[]
            return 0
        press.side_effect=accepted
        self.assertEqual(close(),'Window closed.')
        press.assert_called_once_with('btn','AXPress')

    def test_settings_exit_with_disconnected_ax_is_verified_without_retry(self):
        owner=Mock()
        owner.isTerminated.return_value=False  # cached Cocoa value can lag
        owner.processIdentifier.return_value=98
        state={('app','FocusedWindow'):'win',('win','Subrole'):'AXStandardWindow',
               ('win','CloseButton'):'btn',('btn','Window'):'win',
               ('btn','Enabled'):True,('btn','Subrole'):'AXCloseButton'}
        q=SimpleNamespace(front=lambda:98,context=lambda w:((),1),ax=Mock(),
                          attr=lambda o,k:state.get((o,k)))
        q.ax.AXUIElementPerformAction.return_value=0
        with patch('window_close.os.kill',side_effect=[None,ProcessLookupError(),ProcessLookupError()]) as probe:
            self.assertEqual(perform(q,owner,'app','win',(1,),asyncio.Event()),'Window closed.')
            self.assertEqual(probe.call_count,3)
            probe.assert_called_with(98,0)
            q.ax.AXUIElementPerformAction.assert_called_once()
        q.ax.AXUIElementPerformAction.reset_mock()
        with patch('window_close.os.kill',side_effect=PermissionError()),patch('window_close.time.sleep'):
            self.assertIn('couldn’t verify',perform(q,owner,'app','win',(1,),asyncio.Event()))
        q.ax.AXUIElementPerformAction.assert_called_once()

    async def test_denied_access_is_distinct_from_missing_chrome_window(self):
        import quick
        owner=Mock()
        owner.localizedName.return_value='Google Chrome'
        owner.processIdentifier.return_value=577
        app=engine.Assistant()
        app.voice='off'
        async def identify(request,stop,check):
            self.assertEqual(check,'identify')
            return quick.WindowReference().identify(request)
        with patch.object(quick,'ready',return_value=False), patch.object(quick,'running_apps',return_value=[owner]), \
             patch.object(engine,'direct',side_effect=identify) as dispatch,patch.object(engine,'emit') as emit, \
             patch.object(engine,'ask',new_callable=AsyncMock) as provider:
            await app.start('Minimize Google Chrome.')
            await app.current
            replies=[e.kwargs['answer'] for e in emit.call_args_list if e.kwargs.get('answer')]
            self.assertIn('Privacy & Security',replies[-1])
            self.assertNotIn('focus',replies[-1])
            self.assertEqual(dispatch.await_count,1)
            provider.assert_not_awaited()
            self.assertIsNone(app.pending)

    def test_minimize_targets_only_a_visible_standard_window(self):
        import quick
        fields={('app','FocusedWindow'):'old',('app','Windows'):['old','visible'],
                ('old','Subrole'):'AXStandardWindow',('old','Minimized'):True,
                ('visible','Subrole'):'AXStandardWindow',('visible','Minimized'):False,
                ('other','Subrole'):'AXStandardWindow',('other','Minimized'):False}
        with patch.object(quick,'attr',side_effect=lambda o,k:fields.get((o,k))):
            self.assertEqual(quick.choose_window('app','minimize'),'visible')
            fields['app','Windows'].append('other')
            self.assertIsNone(quick.choose_window('app','minimize'))
            fields['app','FocusedWindow']='other'
            self.assertEqual(quick.choose_window('app','minimize'),'other')
            fields['app','FocusedWindow']='alert'
            self.assertIsNone(quick.choose_window('app','minimize'))
