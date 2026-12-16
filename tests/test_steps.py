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
