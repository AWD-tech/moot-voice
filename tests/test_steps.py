from fixture_focus import focused_attribute
"""Moot sequence regressions. Set MOOT_TEST_AX=1 to exercise only our temporary NSPanel."""
import os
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
        q.front_pid = 41
        q.owners = {41:Mock(), 42:Mock()}
        q.windows = {41:['chat'],42:['notes']}
        q.minimized = set()
        q.hidden = set()
        q.trace = []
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
                      {'Title':'Different'}, {'Enabled':None}, {'Title':'Cobalt\u202e'}):
            q = Mock()
            q.attr = lambda el,key:el.get(key)
            element = {'Title':'Cobalt','Description':'Cobalt','Enabled':True,**extra}
            with self.assertRaises(steps._Halt):
                steps._check_control(q,element,'Cobalt')

    def test_cancellation(self):
        import quick
        with patch.object(quick,'ready',return_value=True),patch.object(steps._Mac,'do') as do:
            result=steps.execute(['click X','click Y'],lambda:do.called,lambda _:None)
            self.assertIn('Stopped',result)
            self.assertEqual(do.call_count,1)

    def test_halt_on_focus_change(self):
        mac = steps._Mac(Mock(), lambda:False)
        mac.pin = (1, 'app', 'window')
        with patch.object(mac,'_front',return_value=(1,'app','other')):
            with self.assertRaises(steps._Halt):
                mac.do(1,'click','X')

    def test_keyboard_activity(self):
        with patch.object(steps,'keyboard_events',side_effect=[1,2]):
            mac=steps._Mac(Mock(), lambda:False)
            with self.assertRaisesRegex(steps._Halt,'Keyboard activity'):
                mac.do(0,'click','Scratch')

    def test_type_preserves_other_text(self):
        # Isolate focus to avoid stealing keystrokes from a real application.
        q=Mock()
        app,window,field=object(),object(),object()
        attrs={(app,'FocusedUIElement'):field,(field,'Window'):window,
               (field,'Role'):'AXTextField',(field,'SelectedTextRange'):object(),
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

    def test_permissions(self):
        import quick
        with patch.object(quick,'ready',return_value=False):
            result=steps.execute(['click A','click B'],lambda:False,self.fail)
            self.assertIn('Accessibility',result)

    def test_no_sensitive_progress(self):
        import quick
        progress=[]
        with patch.object(quick,'ready',return_value=True),patch.object(steps._Mac,'do'):
            steps.execute(['click Scratch','type "private value"'],lambda:False,progress.append)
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
            with patch.object(q,'attr',focused_attribute(q,p.pid)), patch.object(q,'front',return_value=p.pid), patch.object(steps,'keyboard_events',return_value=0):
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
