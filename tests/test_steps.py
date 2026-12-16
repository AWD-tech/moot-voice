from fixture_focus import focused_attribute
"""Moot sequence regressions. Set MOOT_TEST_AX=1 to exercise only our temporary NSPanel."""
import os
from contextlib import nullcontext
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch, Mock

import steps


class CommandTests(unittest.TestCase):
    def test_spoken_window_sequences(self):
        for phrase in ('open it again', 'bring it back', 'restore it', 'unminimise it'):
            self.assertEqual(steps.plan('Switch to Chat GPT, minimize it, then '+phrase),
                             ['switch to ChatGPT','minimize window','restore window'])
        self.assertEqual(steps.plan('Switch to the OpenChat GPT app, hide it, then unhide it.'),
                         ['switch to ChatGPT','hide window','restore window'])
        for phrase in ('hide it then click Help', 'minimize it then minimize it',
                       'restore it then scroll down', 'hide it then switch to Notes then restore it'):
            self.assertEqual(steps.plan(phrase),[])

    def _desktop(self):
        # Isolate sequence logic from all real desktop APIs.
        q = Mock()
        q.norm = str.casefold
        q.ready.return_value = True
        q.objc.autorelease_pool = nullcontext
        q.input_stamp.return_value = (0,0,0)
        q.front_pid = 41
        q.owners = {41:Mock(), 42:Mock()}
        q.windows = {41:['chat'],42:['notes']}
        q.minimized = set()
        q.hidden = set()
        q.trace = []
        q.attrs = {}
        def activate(pid):
            q.front_pid = pid
            return True
        for pid, name in [(41,'ChatGPT'),(42,'Notes')]:
            owner = q.owners[pid]
            owner.localizedName.return_value = name
            owner.processIdentifier.return_value = pid
            owner.isHidden.side_effect = lambda p=pid:p in q.hidden
            owner.activateWithOptions_.side_effect = lambda _,p=pid:activate(p)
        q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_.side_effect = q.owners.get
        q.running_apps.side_effect = lambda name:[o for o in q.owners.values() if o.localizedName()==name]
        q.front.side_effect = lambda:q.front_pid
        q.ax.AXUIElementCreateApplication.side_effect = lambda pid:pid
        def attr(item,key):
            if (item,key) in q.attrs:
                return q.attrs[item,key]
            if key == 'FocusedWindow':
                return q.windows[item][0]
            if key == 'Windows':
                return q.windows[item][:]
            if key == 'Minimized':
                return item in q.minimized
        q.attr = attr
        def switch(action,stop):
            pid = 41 if action.endswith('ChatGPT') else 42
            activate(pid)
            return 'Focused ' + q.owners[pid].localizedName() + '.'
        q.perform.side_effect = switch
        def reference():
            pid = q.front_pid
            win = q.windows[pid][0]
            ref = Mock()
            ref.identify.return_value = {'ref':win}
            def act(command,stop):
                verb = command['verb']
                if command['ref'] != win or win not in q.windows[pid] or stop.is_set():
                    return 'Unavailable.'
                if verb == 'verify':
                    return 'ready' if q.front_pid == pid else 'Unavailable.'
                q.trace.append((verb,win))
                if verb == 'restore':
                    activate(pid)
                    q.minimized.discard(win)
                    q.hidden.discard(pid)
                    return 'Restored.'
                activate(42 if pid == 41 else 41)
                if verb == 'hide':
                    q.hidden.add(pid)
                    return 'Hidden.'
                q.minimized.add(win)
                return 'Minimized.'
            ref.act.side_effect = act
            return ref
        q.WindowReference.side_effect = reference
        return q

    def test_repeated_changes_restore_original_windows(self):
        q = self._desktop()
        mac = steps._Mac(q,lambda:False)
        plan = steps.plan('Switch to Chat GPT, minimize it, then hide Notes, unhide it, then restore Chat GPT.')
        for i,step in enumerate(plan):
            mac.do(i,*steps._command(step))
        self.assertEqual(q.trace,[('minimize','chat'),('hide','notes'),('restore','notes'),('restore','chat')])
        self.assertEqual(mac.pin,(41,41,'chat'))
        self.assertFalse(mac.changed)

    def _chrome_desktop(self):
        q = self._desktop()
        q.owners[41].localizedName.return_value = 'Google Chrome'
        q.windows[41] = ['chrome']
        def labels(owner):
            name = owner.localizedName()
            return [name,'Chrome','Chrome browser'] if name == 'Google Chrome' else [name]
        q.running_apps.side_effect = lambda name:steps.app_names.matches(name,q.owners.values(),labels)
        q.perform.side_effect = None
        q.perform.return_value = 'Unexpected switch.'
        return q

    def test_browser_alias_restores_the_saved_window(self):
        for action in ('restore','show','focus','open','switch to'):
            with self.subTest(action=action):
                q = self._chrome_desktop()
                plan = steps.plan('Minimize Chrome then hide Notes then '+action+' Chrome browser')
                with patch.dict('sys.modules',quick=q):
                    result = steps.execute(plan,lambda:False,lambda _:None)
                self.assertEqual(result,'Verified all 3 steps.')
                self.assertEqual(q.trace,[('minimize','chrome'),('hide','notes'),('restore','chrome')])
                self.assertEqual(q.front_pid,41)
                q.perform.assert_not_called()

    def test_alias_cannot_reactivate_an_app_to_change_it_again(self):
        q = self._chrome_desktop()
        mac = steps._Mac(q,lambda:False)
        mac.do(0,'hide','window')
        with self.assertRaises(steps._Halt):
            mac.do(1,'minimize','Chrome browser')
        q.owners[41].activateWithOptions_.assert_not_called()
        self.assertEqual(q.trace,[('hide','chrome')])

    def test_quit_app_cannot_redirect_its_saved_name_to_an_alias(self):
        for action in ('restore','show'):
            with self.subTest(action=action):
                q = self._chrome_desktop()
                q.owners[42].localizedName.return_value = 'Chrome'
                q.windows[42] = ['other']
                q.front_pid = 42
                mac = steps._Mac(q,lambda:False)
                mac.do(0,'hide','Chrome')
                mac.do(1,'hide','Google Chrome')
                del q.owners[42]
                with self.assertRaisesRegex(steps._Halt,'original app changed'):
                    mac.do(2,action,'Chrome')
                self.assertEqual(q.trace,[('hide','other'),('hide','chrome')])
                q.perform.assert_not_called()

    def test_changed_app_requires_a_unique_matching_process(self):
        for name in ('Google Chrome','Chrome browser'):
            for action in ('restore','show','minimize'):
                for pids in ((42,),(41,42)):
                    with self.subTest(name=name,action=action,pids=pids):
                        q = self._chrome_desktop()
                        mac = steps._Mac(q,lambda:False)
                        mac.do(0,'hide','window')
                        q.owners[42].localizedName.return_value = 'Google Chrome'
                        q.running_apps.side_effect = lambda _: [q.owners[pid] for pid in pids]
                        with self.assertRaises(steps._Halt):
                            mac.do(1,action,name)
                        self.assertEqual(q.trace,[('hide','chrome')])
                        q.perform.assert_not_called()
                        for owner in q.owners.values():
                            owner.activateWithOptions_.assert_not_called()

    def test_restore_rejects_missing_or_replaced_windows(self):
        for replacements in ([], ['replacement'], ['other','chat']):
            q = self._desktop()
            mac = steps._Mac(q,lambda:False)
            mac.do(0,'minimize','window')
            q.windows[41] = replacements
            with self.assertRaises(steps._Halt):
                mac.do(1,'restore','window')
            q.perform.assert_not_called()
            self.assertIn('chatgpt',mac.changed)

    def test_restoration_cancellation_and_ambiguous_next_app(self):
        q = self._desktop()
        stop = Mock(return_value=False)
        mac = steps._Mac(q,stop)
        mac.do(0,'hide','window')
        q.running_apps.side_effect = lambda name:[q.owners[42],q.owners[42]]
        with self.assertRaises(steps._Halt):
            mac.do(1,'minimize','Notes')
        q.owners[42].activateWithOptions_.assert_not_called()
        stop.return_value = True
        with self.assertRaisesRegex(steps._Halt,'Stopped'):
            mac.do(1,'restore','window')
        self.assertEqual(q.trace,[('hide','chat')])

    def test_window_changes_require_observable_results(self):
        for verb in ('minimize','hide'):
            with self.subTest(verb=verb):
                q = self._desktop()
                ref = q.WindowReference()
                ref.act.side_effect = ('ready', 'Hidden.' if verb=='hide' else 'Minimized.')
                q.WindowReference.side_effect = lambda:ref
                with patch.dict('sys.modules', quick=q), patch.object(steps,'time') as clock:
                    clock.monotonic.side_effect = [0,0,2]
                    result = steps.execute([verb+' window','switch to Notes'],lambda:False,lambda _:None)
                self.assertIn('Could not verify the window change', result)
                q.perform.assert_not_called()

    def test_restore_cannot_claim_success_while_still_minimized(self):
        q = self._desktop()
        mac = steps._Mac(q,lambda:False)
        mac.do(0,'minimize','window')
        ref = mac.changed['chatgpt'][1]
        q.front_pid = 41
        ref.act.side_effect = None
        ref.act.return_value = 'Restored.'
        with patch.object(steps,'time') as clock, self.assertRaisesRegex(steps._Halt,'restored window'):
            clock.monotonic.side_effect = [0,2]
            mac.do(1,'restore','window')
        self.assertIn('chatgpt',mac.changed)

    def test_lost_focus_is_not_a_license_to_switch_again(self):
        q = self._desktop()
        mac = steps._Mac(q,lambda:False)
        mac.do(0,'switch to','ChatGPT')
        q.front_pid = 42
        with self.assertRaisesRegex(steps._Halt,'focused window changed'):
            mac.do(1,'switch to','Notes')
        self.assertEqual(q.perform.call_count,1)

    def test_replaced_document_in_same_window_prevents_next_step(self):
        q = self._desktop()
        q.context.return_value = ((0,0,640,480), 'original', 'Editor')
        def progress(message):
            if '2/2' in message:
                q.context.return_value = ((0,0,640,480), 'replacement', 'Editor')
        with patch.dict('sys.modules',quick=q):
            result = steps.execute(['switch to ChatGPT','click Options'],lambda:False,progress)
        self.assertIn('document changed',result)
        q.find.assert_not_called()

    def test_no_main_window_fallback_for_mutations(self):
        q = self._desktop()
        q.attrs[41,'MainWindow'] = 'chat'
        q.attrs[41,'FocusedWindow'] = None
        self.assertIsNone(steps._Mac(q,lambda:False)._front())

    def test_reviewed_menu_targets(self):
        menu = Mock()
        menu.canonical.side_effect = lambda s:s if s in ('find','new window','zoom in') else None
        menu.perform.return_value = None
        with patch.dict('sys.modules',{'menu_actions':menu}):
            self.assertFalse(steps.plan('switch to Notes then menu Send'))
            self.assertEqual(steps.plan('menu find then menu zoom in'),['menu find','menu zoom in'])
            q = self._desktop()
            mac = steps._Mac(q,lambda:False)
            mac.do(0,'menu','find')
            menu.perform.assert_called_once_with(41,'chat','find',mac.stop)
            menu.perform.side_effect = lambda *args:q.windows[41].insert(0,'created')
            mac.do(1,'menu','new window')
            self.assertEqual(mac.pin,(41,41,'created'))
            menu.perform.side_effect = lambda *args:q.windows[41].insert(0,'different')
            with self.assertRaisesRegex(steps._Halt,'focused window changed'):
                mac.do(2,'menu','zoom in')

    def test_menu_verification_failure_stops_the_sequence(self):
        q = self._desktop()
        with patch.dict('sys.modules',quick=q), patch('menu_actions.perform',return_value='Unverified effect.') as press:
            result = steps.execute(['menu find','switch to Notes'],lambda:False,lambda _:None)
        self.assertIn('Unverified effect. No further actions.',result)
        press.assert_called_once()
        q.perform.assert_not_called()

    def test_sequence_boundaries(self):
        for s in (' and then ', ' then ', ', then ', ', ', '; ', ' and ', '. ', '\n'):
            self.assertEqual(steps.plan('Please open Calculator'+s+'minimise it.'),
                             ['open Calculator', 'minimize window'])
        self.assertEqual(steps.plan('click X then click Y'),['click X','click Y'])
        self.assertEqual(steps.plan('switch to Notes, scroll down, then hide it.'),
                         ['switch to Notes','scroll down','hide window'])

    def test_quoted_content(self):
        self.assertEqual(steps.plan('Click Scratch field then type “Hi! Then click Send”'),
                         ['click Scratch','type "Hi! Then click Send"'])
        self.assertFalse(steps.looks_like_plan('type "hello and then click Send"'))

    def test_quoted_label_stays_exact_after_review(self):
        command=steps.plan('click "The Blue Button" then click "The Teal Field"')
        self.assertEqual(steps._command(command[0]),('click','The Blue Button'))
        self.assertEqual(steps._command(command[1]),('click','The Teal Field'))

    def test_never_run_partial_steps(self):
        self.assertFalse(steps.plan('click A'))
        for text in ['click A then erase disk', 'click A then type', 'click B then scroll left',
                     'open file:///tmp/x then scroll down', 'click checkbox then open ../Foo',
                     'open current window then type "X"', 'switch to this then type "X"',
                     'show app then click Blue', 'click s e n d then click Blue',
                     'click X then click Submit', 'click X then click Ｓｅｎｄ', 'click X then click S-e-n-d',
                     'click Help then click S\u200bend', 'click X then click Buy', 'click X then click OK',
                     'click X then click Accept', 'click X then click Run', 'click X then click Remove',
                     'click X then click Discard', ' then '.join(['click X']*9)]:
            with self.subTest(text=text):
                self.assertTrue(steps.looks_like_plan(text))
                self.assertEqual(steps.plan(text), [])
        self.assertIn('Unsupported', steps.execute(['click B','click Send'],lambda:False,self.fail))
        self.assertIn('Name the next app',steps.execute(['hide window','click Blue'],lambda:False,self.fail))

    def test_hostile_labels(self):
        for extra in ({'Description':'Send message'}, {'Title':'Remove'}, {'Subrole':'AXSecureTextField'},
                      {'Help':'Send message'}, {'Hidden':True},
                      {'Identifier':'sendMessageButton'}, {'ProtectedContent':True},
                      {'Title':'Different'}, {'Enabled':None}, {'Title':'Cobalt\u202e'}):
            q = Mock()
            q.attr = lambda el,key:el.get(key)
            element = {'Title':'Cobalt','Description':'Cobalt','Enabled':True,**extra}
            with self.assertRaises(steps._Halt):
                steps._check_control(q,element,'Cobalt')
            self.assertIsNone(steps.control_labels(q,element,'Cobalt'))

    def test_click_rechecks_window_display_and_authorization(self):
        for change in ('window','display','sensitive','role','interrupted'):
            with self.subTest(change=change):
                q = self._desktop()
                xy = (34,58)
                q.find.return_value = [('control',xy)]
                q.attrs.update({('control','Role'):'AXButton',('control','Window'):'chat',
                                ('control','Enabled'):True,('control','Title'):'Options'})
                if change == 'window':
                    q.attrs['control','Window'] = 'notes'
                if change == 'role':
                    q.attrs['control','Role'] = 'AXMenuItem'
                q.point.return_value = xy
                q.on_display.return_value = change != 'display'
                def hit(*_):
                    if change == 'sensitive':
                        q.attrs['control','Identifier'] = 'approvePayment'
                    if change == 'interrupted':
                        q.input_stamp.return_value = (0,1,0)
                    return True
                q.hit.side_effect = hit
                with patch.dict('sys.modules',quick=q):
                    result=steps.execute(['click Options','switch to Notes'],lambda:False,lambda _:None)
                self.assertIn('No further actions.',result)
                q.ax.AXUIElementPerformAction.assert_not_called()
                q.perform.assert_not_called()

    def test_checkpoint_cannot_change_the_dispatch_target(self):
        # The checkpoint writes to the host. An app can change during that IO
        # without any mouse or keyboard event changing the input counters.
        cases = [
            ('click Options', 'focus'), ('click Options', 'document'),
            ('click Options', 'label'), ('click Options', 'switch'),
            ('type "Hello"', 'selection'), ('type "Hello"', 'contents'),
            ('scroll down', 'scrollbar'), ('scroll down', 'position'),
            ('menu show sidebar', 'menu'),
        ]
        for action, change in cases:
            with self.subTest(change=change):
                q = self._desktop()
                q.context.return_value = ('bounds','original')
                q.find.return_value = [('control',(12,20))]
                q.point.return_value = (12,20)
                q.hit.return_value = q.on_display.return_value = True
                q.attrs.update({
                    ('control','Role'):'AXCheckBox', ('control','Window'):'chat',
                    ('control','Title'):'Options', ('control','Enabled'):True, ('control','Value'):0,
                    (41,'FocusedUIElement'):'field', ('field','Role'):'AXTextField',
                    ('field','Window'):'chat', ('field','SelectedTextRange'):(0,0), ('field','Value'):'abc',
                    ('chat','VerticalScrollBar'):'bar', ('bar','Value'):.4,
                    (41,'MenuBar'):'menu', ('menu','Children'):['view'], ('view','Title'):'View',
                    ('view','Children'):['item'], ('item','Role'):'AXMenuItem',
                    ('item','Title'):'Show Sidebar', ('item','Enabled'):True,
                })
                q.ax.AXValueGetValue.side_effect = lambda value,*_:(True,value)
                events = []
                def checkpoint(stage, index):
                    events.append((stage,index))
                    if stage != 'started':return
                    if change == 'focus':q.front_pid = 42
                    if change == 'document':q.context.return_value = ('bounds','replacement')
                    if change == 'label':q.attrs['control','Title'] = 'Other'
                    if change == 'switch':q.attrs['control','Value'] = 1
                    if change == 'selection':q.attrs['field','SelectedTextRange'] = (1,0)
                    if change == 'contents':q.attrs['field','Value'] = 'different'
                    if change == 'scrollbar':q.attrs['chat','VerticalScrollBar'] = 'other'
                    if change == 'position':q.attrs['bar','Value'] = .8
                    if change == 'menu':q.attrs['view','Children'] = []
                with patch.dict('sys.modules',quick=q):
                    result = steps.execute([action,'switch to Notes'],lambda:False,lambda _:None,
                                           checkpoint=checkpoint)
                self.assertIn('No further actions.',result)
                self.assertEqual(events,[('started',1),('sealed',0)])
                q.ax.AXUIElementPerformAction.assert_not_called()
                q.ax.AXUIElementSetAttributeValue.assert_not_called()
                q.perform.assert_not_called()

    def test_click_requires_target_specific_change_before_continuing(self):
        import effects
        q = self._desktop()
        q.find.return_value = [('control',(12,20))]
        q.attrs.update({('control','Role'):'AXCheckBox',('control','Window'):'chat',
                        ('control','Enabled'):True,('control','Title'):'Options',('control','Value'):0})
        q.point.return_value = (12,20)
        q.hit.return_value = q.on_display.return_value = True
        def press(*_):
            q.attrs['other','Value'] = 1
            return 0
        q.ax.AXUIElementPerformAction.side_effect = press
        with patch.dict('sys.modules',quick=q), patch.object(effects,'_VERIFY_TIMEOUT',0):
            result=steps.execute(['click Options','switch to Notes'],lambda:False,lambda _:None)
        self.assertIn('no change verified',result)
        q.ax.AXUIElementPerformAction.assert_called_once_with('control','AXPress')
        q.perform.assert_not_called()

    def test_cancellation(self):
        with patch.dict('sys.modules', quick=self._desktop()),patch.object(steps._Mac,'do') as do:
            result=steps.execute(['click X','click Y'],lambda:do.called,lambda _:None)
            self.assertIn('Stopped',result)
            self.assertEqual(do.call_count,1)

    def test_halt_on_focus_change(self):
        mac = steps._Mac(Mock(), lambda:False)
        mac.pin = (1, 'app', 'window')
        with patch.object(mac,'_front',return_value=(1,'app','other')):
            with self.assertRaises(steps._Halt):
                mac.do(1,'click','X')

    def test_manual_input_or_missing_counters_stop_a_step(self):
        for stamp in ((1,0,0),(0,1,0),(0,0,1),None):
            q = self._desktop()
            mac = steps._Mac(q, lambda:False)
            q.input_stamp.return_value = stamp
            with self.assertRaisesRegex(steps._Halt,'Input changed'):
                mac.do(0,'click','Scratch')
            q.find.assert_not_called()

    def test_interruption_during_effect_check_prevents_next_dispatch(self):
        q = self._desktop()
        def switch(action, stop):
            q.input_stamp.return_value = (0,1,0)
            return 'Focused ChatGPT.'
        q.perform.side_effect = switch
        with patch.dict('sys.modules', quick=q):
            result = steps.execute(['switch to ChatGPT','minimize window'],lambda:False,lambda _:None)
        self.assertIn('Input changed',result)
        q.WindowReference.assert_not_called()

    def test_type_preserves_other_text(self):
        # Isolate focus to avoid stealing keystrokes from a real application.
        q=Mock()
        app,window,field=object(),object(),object()
        attrs={(app,'FocusedUIElement'):field,(field,'Window'):window,
               (field,'Role'):'AXTextField',(field,'Enabled'):True,(field,'SelectedTextRange'):object(),
               (field,'Value'):'🙂 world'}
        q.attr=lambda item,key:attrs.get((item,key))
        q.ax.AXValueGetValue.return_value=(True,(3,5))
        def insert(item,key,value):
            if item==field and key=='AXSelectedText':
                attrs[field,'Value']='🙂 '+value
                return 0
            return -1
        q.ax.AXUIElementSetAttributeValue.side_effect=insert
        mac=steps._Mac(q,lambda:False)
        mac.pin=(1,app,window)
        with patch.object(mac,'_front',return_value=mac.pin):
            mac.do(1,'type','Hi Moot!')
            self.assertEqual(attrs[field,'Value'],'🙂 Hi Moot!')

    def test_typing_must_read_back_and_keep_focus(self):
        for change in ('drop','focus','secure'):
            with self.subTest(change=change):
                q = self._desktop()
                q.attrs.update({(41,'FocusedUIElement'):'field',('field','Window'):'chat',
                                ('field','Enabled'):True,('field','SelectedTextRange'):(0,0),
                                ('field','Role'):'AXTextField',('field','Value'):''})
                q.ax.AXValueGetValue.return_value = (True,(0,0))
                def insert(field,key,target):
                    if change == 'focus':
                        q.attrs[field,'Value'] = target
                        q.attrs[41,'FocusedUIElement'] = 'other'
                    if change == 'secure':
                        q.attrs[field,'Value'] = target
                        q.attrs[field,'Subrole'] = 'AXSecureTextField'
                    return 0
                q.ax.AXUIElementSetAttributeValue.side_effect = insert
                with patch.dict('sys.modules',quick=q):
                    result = steps.execute(['type "Hi Moot!"','switch to Notes'],lambda:False,lambda _:None)
                self.assertIn('No further actions.',result)
                q.ax.AXUIElementSetAttributeValue.assert_called_once_with('field','AXSelectedText','Hi Moot!')
                q.perform.assert_not_called()

    def test_first_type_requires_the_reviewed_selection(self):
        import effects
        q = self._desktop()
        q.attrs.update({(41,'FocusedUIElement'):'field', ('field','Role'):'AXTextField',
                        ('field','Window'):'chat', ('field','SelectedTextRange'):(2,0),
                        ('field','Value'):'Hi'})
        q.ax.AXValueGetValue.side_effect = lambda value,*_:(True,value)
        stamp = effects.field_stamp(q,41,'chat')
        self.assertIsNotNone(stamp)
        q.attrs['field','SelectedTextRange'] = (0,2)
        with patch.dict('sys.modules',quick=q):
            for saved in (None,stamp):
                result=steps.execute(['type "Hello"','switch to Notes'],lambda:False,lambda _:None,
                                     expected=(41,'chat'),expected_field=saved)
                self.assertIn('No further actions.',result)
        q.ax.AXUIElementSetAttributeValue.assert_not_called()
        q.perform.assert_not_called()

    def test_field_replaced_between_steps_prevents_typing(self):
        q = self._desktop()
        q.attrs[41,'FocusedUIElement'] = 'original'
        for field in ('original','replacement'):
            q.attrs.update({(field,'Role'):'AXTextField',(field,'Window'):'chat',
                            (field,'SelectedTextRange'):(0,0),(field,'Value'):''})
        q.ax.AXValueGetValue.return_value = (True,(0,0))
        def progress(message):
            if '2/2' in message:
                q.attrs[41,'FocusedUIElement'] = 'replacement'
        with patch.dict('sys.modules',quick=q):
            result = steps.execute(['switch to ChatGPT','type "Hi!"'],lambda:False,progress)
        self.assertIn('field or selection changed',result)
        q.ax.AXUIElementSetAttributeValue.assert_not_called()

    def test_permissions(self):
        import quick
        with patch.object(quick,'ready',return_value=False):
            result=steps.execute(['click A','click B'],lambda:False,self.fail)
            self.assertIn('Accessibility',result)

    def test_no_sensitive_progress(self):
        progress=[]
        q = self._desktop()
        q.attrs.update({(41,'FocusedUIElement'):'field', ('field','Role'):'AXTextField',
                        ('field','Window'):'chat', ('field','SelectedTextRange'):(0,0),
                        ('field','Value'):''})
        q.ax.AXValueGetValue.return_value = (True,(0,0))
        q.ax.AXUIElementSetAttributeValue.return_value = 1
        with patch.dict('sys.modules',quick=q):
            steps.execute(['switch to ChatGPT','type "private value"'],lambda:False,progress.append)
        self.assertEqual(len(progress),2)
        self.assertNotIn('private', ' '.join(progress))


@unittest.skipUnless(os.getenv('MOOT_TEST_AX')=='1','Use MOOT_TEST_AX=1 for the live macOS fixture.')
class LiveFixture(unittest.TestCase):
    def test_live_steps(self):
        import quick as q
        target=Path(__file__).resolve().parent.parent/'.build/StepsTarget'
        p=subprocess.Popen([str(target)],stdout=subprocess.PIPE,text=True)
        try:
            self.assertEqual(p.stdout.readline().strip(),'ready')
            time.sleep(.7)
            with patch.object(q,'attr',focused_attribute(q,p.pid)), patch.object(q,'front',return_value=p.pid), patch.object(q,'input_stamp',return_value=(0,)):
                progress=[]
                stop=lambda:False
                app=q.ax.AXUIElementCreateApplication(p.pid)
                controls=steps.plan('Click Cobalt Check then click Show Details then click Cobalt Check then click Cobalt Check')
                result=steps.execute(controls,stop,progress.append)
                self.assertEqual(result,'Verified all 4 steps.')
                self.assertEqual(len(progress),4)
                field=next(x for x in q.attr(q.attr(app,'FocusedWindow'),'Children') if q.attr(x,'Title')=='Sentinel')
                self.assertFalse(q.attr(field,'Value'))
                # A disabled or missing control cannot cause following actions.
                result=steps.execute(['click Missing','click Sentinel'],stop,progress.append)
                self.assertIn('No unique visible control',result)
                self.assertFalse(q.attr(field,'Value'))
                # Clicking Hide Details a second time leaves the button unchanged.
                # Press alone cannot count as success.
                result=steps.execute(['click Hide Details','click Sentinel'],stop,progress.append)
                self.assertIn('no change verified',result)
                self.assertFalse(q.attr(field,'Value'))
                cancelled=[]
                def report(message):
                    if '2/2' in message:
                        cancelled.append(True)
                result=steps.execute(['click Cobalt Check','click Sentinel'],lambda:bool(cancelled),report)
                self.assertIn('Stopped',result)
                self.assertFalse(q.attr(field,'Value'))
        finally:
            p.terminate()
            out,_ = p.communicate(timeout=3)
        self.assertEqual(out.splitlines(),['Checked','Details shown','Unchecked','Checked','Details shown','Unchecked'])


if __name__ == '__main__':
    unittest.main()
