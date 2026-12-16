"""Real AppKit text replacement. Focus alone is scoped to a non-key fixture."""
import asyncio
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import effects
import engine
import quick


class TypingFixture(unittest.IsolatedAsyncioTestCase):
    async def test_review_replace_verify_and_reject_moved_caret(self):
        binary = Path(__file__).resolve().parents[1]/'.build/TypingTarget'
        with subprocess.Popen([str(binary)],stdout=subprocess.PIPE,text=True) as fixture:
            try:
                self.assertEqual(fixture.stdout.readline().strip(),'ready')
                await asyncio.sleep(.5)
                app=quick.ax.AXUIElementCreateApplication(fixture.pid)
                window=quick.attr(app,'Windows')[0]
                items=list(quick.attr(window,'Children'))
                for item in items:
                    if quick.attr(item,'Role')=='AXTextArea':
                        field=item
                        break
                    items.extend(quick.attr(item,'Children') or ())
                else:self.fail('No text area in test panel')
                self.assertEqual(quick.attr(field,'Window'),window)
                self.assertEqual(effects.selection(quick,field),(9,4))
                original=quick.attr
                def scoped(o,key):
                    if o==app and key=='FocusedWindow':return window
                    if o==app and key=='FocusedUIElement':return field
                    return original(o,key)
                async def direct(action,stop,check):
                    return quick.perform(action,stop,check)
                events=[]
                agent=engine.Assistant()
                agent.voice='off'
                async def say(text):
                    await agent.handle(dict(op='send',text=text,reviewID=agent.review_id))
                    await agent.current
                    return next(e['answer'] for e in reversed(events) if e.get('answer'))
                with patch.object(quick,'front',return_value=fixture.pid), patch.object(quick,'attr',scoped), \
                     patch.object(engine,'direct',direct), patch.object(engine,'emit',side_effect=lambda **e:events.append(e)), \
                     patch.object(engine,'ask',side_effect=AssertionError('Unexpected provider')):
                    self.assertIn('Type Moot',await say('Type Moot'))
                    self.assertEqual(quick.attr(field,'Value'),'Hello 🌎 Demo')
                    self.assertEqual(await say('Confirm'),'Text verified.')
                    self.assertEqual(quick.attr(field,'Value'),'Hello 🌎 Moot')
                    self.assertEqual(effects.selection(quick,field),(13,0))
                    self.assertEqual(await say('Verify the typed text'),'The text still matches.')
                    self.assertIn('Type again',await say('Type again'))
                    pos=quick.ax.AXValueCreate(quick.ax.kAXValueCFRangeType,(0,0))
                    self.assertEqual(quick.ax.AXUIElementSetAttributeValue(field,'AXSelectedTextRange',pos),0)
                    self.assertIn('changed',await say('Confirm'))
                    self.assertEqual(quick.attr(field,'Value'),'Hello 🌎 Moot')
            finally:
                fixture.terminate()
                fixture.wait(timeout=3)


class BrowserWriterTests(unittest.TestCase):
    """Exercise the real writer selection with an in-memory WebArea and no live UI."""
    def setUp(self):
        self.nodes={
            'app':dict(FocusedUIElement='field',FocusedWindow='win'),
            'field':dict(Role='AXTextArea',Window='win',Parent='group',
                         Value='Hello 🌎 Demo!',SelectedTextRange=(9,4)),
            'group':dict(Role='AXGroup',Parent='page'),
            'page':dict(Role='AXWebArea')
        }
        self.field=self.nodes['field']
        self.ax=self.enterContext(patch.object(quick,'ax'))
        self.ax.AXValueGetValue.side_effect=lambda raw,*_:(True,raw)
        self.ax.AXUIElementGetPid.return_value=(0,877)
        self.ax.AXUIElementIsAttributeSettable.return_value=(0,True)
        self.enterContext(patch.object(quick,'attr',lambda item,key:self.nodes.get(item,{}).get(key)))
        kit=self.enterContext(patch.object(quick,'kit'))
        self.owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_.return_value
        self.owner.bundleIdentifier.return_value='com.google.Chrome'
        self.write=self.ax.AXUIElementSetAttributeValue
        self.enterContext(patch.object(effects,'_VERIFY_TIMEOUT',0))
        self.stamp=effects.field_stamp(quick,'app','win')

    def insert(self):
        return effects.type_text(quick,'app','win','Mist',lambda:False,lambda:True,expected=self.stamp)

    def test_browser_uses_one_full_value_write_with_utf16_selection(self):
        self.write.side_effect=lambda node,key,value:self.field.update(Value=value,SelectedTextRange=(13,0)) or 0
        self.assertIsNone(self.insert())
        self.write.assert_called_once_with('field','AXValue','Hello 🌎 Mist!')

    def test_no_replay_after_unverified_browser_write(self):
        self.write.return_value=0
        self.assertIn('verify',self.insert())
        self.write.assert_called_once_with('field','AXValue','Hello 🌎 Mist!')

    def test_change_while_choosing_writer_invalidates_review(self):
        self.ax.AXUIElementIsAttributeSettable.side_effect=lambda *_:self.field.update(Value='Changed by user') or (0,True)
        self.assertIn('changed',self.insert())
        self.write.assert_not_called()

    def test_native_chrome_control_never_gets_full_value_write(self):
        self.nodes['page']['Role']='AXToolbar'
        self.write.return_value=0
        self.assertTrue(self.insert())
        self.write.assert_called_once_with('field','AXSelectedText','Mist')

    def test_caret_correction_never_replays_browser_text(self):
        self.ax.AXValueCreate.side_effect=lambda _,value:value
        def write(node,key,value):
            if key=='AXValue':self.field.update(Value=value,SelectedTextRange=(14,0))
            else:self.field.update(SelectedTextRange=value)
            return 0
        self.write.side_effect=write
        self.assertIsNone(self.insert())
        self.assertEqual([c.args[1] for c in self.write.call_args_list],['AXValue','AXSelectedTextRange'])
        self.assertEqual(self.field['SelectedTextRange'],(13,0))

    def test_user_moved_caret_not_overwritten(self):
        self.write.side_effect=lambda node,key,value:self.field.update(Value=value,SelectedTextRange=(2,0)) or 0
        self.assertIn('caret',self.insert())
        self.write.assert_called_once()
