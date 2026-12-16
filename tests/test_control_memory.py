"""A label can suggest a target. Only the same visible control can receive a press."""
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import unittest
from unittest.mock import patch

import control_memory
import displays
import effects
import quick
import steps


class Controls(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.slots = {
            'app': dict(FocusedWindow='win'),
            'win': dict(Role='AXWindow', Title='Lab', Document='doc', Minimized=False),
            'button': dict(Role='AXCheckBox', Window='win', Title='Cobalt Check', Enabled=True, Value=0),
        }
        self.rect = (60, 80, 220, 30)
        self.window = (0, 12, 800, 480)
        self.button = self.slots['button']
        self.display = (0, 0, 1280, 720)
        self.enterContext(patch.object(displays, 'current_bounds', side_effect=lambda rect:self.display))
        self.enterContext(patch.object(control_memory, 'memory', control_memory.ControlMemory()))
        self.enterContext(patch.object(effects, '_VERIFY_TIMEOUT', 0))
        self.enterContext(patch.object(quick, 'ready', return_value=True))
        self.enterContext(patch.object(quick, 'input_stamp', return_value=(0,)))
        self.front = self.enterContext(patch.object(quick, 'front', return_value=234))
        self.hit = self.enterContext(patch.object(quick, 'hit', return_value=True))
        self.enterContext(patch.object(quick, 'attr', lambda node,key:self.slots.get(node,{}).get(key)))
        self.enterContext(patch.object(quick, 'window_rect', lambda node:self.window if node=='win' else self.rect))
        self.enterContext(patch.object(quick, 'point', return_value=(170,95)))
        self.ax = self.enterContext(patch.object(quick, 'ax'))
        self.ax.AXUIElementCreateApplication.return_value = 'app'
        self.press = self.ax.AXUIElementPerformAction
        self.press.side_effect = lambda *_: self.button.update(Value=1-self.button['Value']) or 0
        kit = self.enterContext(patch.object(quick, 'kit'))
        kit.NSRunningApplication.runningApplicationWithProcessIdentifier_.return_value.localizedName.return_value = 'Lab'
        self.elements = ['button']
        self.enterContext(patch.object(quick, 'find', self.find))

    def find(self, win, target, stop):
        x,y,w,h = self.rect
        return [(e,(x+w/2,y+h/2)) for e in self.elements if quick.norm(self.slots[e]['Title']) == target]

    def test_translated_ink_never_expands_to_label_width(self):
        self.slots['app']['FocusedUIElement']='button'
        from types import SimpleNamespace
        target=SimpleNamespace(ink_deadline=0,ink_rect=self.rect,
            ink_mark=dict(x=72,y=95,width=16,height=16,ink='gold'))
        rect=(140,80,220,30)
        result=control_memory._circle(quick,target,'app',rect,{},lambda:True)
        self.assertEqual((result['x'],result['width']),(152,16))
        self.assertIsNone(control_memory._circle(quick,target,'app',self.rect,{},lambda:False))

    def send(self, op, **extras):
        if op != 'locate':
            extras.setdefault('token', self.token)
        response = quick.perform(dict(op=op, **extras), self.stop, 'control')
        json.dumps(response)
        return response

    def locate(self):
        self.stop.clear()
        response = self.send('locate', label=self.button['Title'], kind='circle')
        self.token = response['token']
        return response

    def test_switch_readback_is_live_and_idempotent(self):
        self.assertEqual(self.locate()['overlay'], dict(kind='circle',x=170,y=95,width=220,height=30))
        self.assertFalse(self.send('state')['state'])
        self.assertTrue(self.send('on')['state'])
        self.assertIn('already on', self.send('on')['answer'])
        self.press.assert_called_once_with('button','AXPress')
        self.button['Value'] = 0
        self.assertFalse(self.send('state')['state'])
        self.assertTrue(self.send('click')['state'])
        self.assertFalse(self.send('off')['state'])
        self.assertEqual(self.press.call_count,3)

    def test_named_toggle_requires_same_state_and_exact_boolean_readback(self):
        for role in ('AXCheckBox','AXSwitch'):
            for change in ('prior','selected','mixed','valid'):
                with self.subTest(role=role,change=change):
                    self.button.update(Role=role,Value=0,Selected=False)
                    self.press.reset_mock()
                    self.assertIsInstance(quick.perform('Click Cobalt Check',self.stop,'remember'),dict)
                    if change=='prior':self.button.update(Value=1)
                    def press(*_):
                        self.button.update(Selected=True,Value={'mixed':2,'valid':1}.get(change,0))
                        return 0
                    self.press.side_effect=press
                    outcome=quick.perform('Click Cobalt Check',self.stop,'reviewed')
                    self.assertEqual(outcome=='Control change verified.',change=='valid')
                    self.assertEqual(self.press.call_count,int(change!='prior'))

    def test_reviewed_pointer_readback_checks_actual_location(self):
        action='Move pointer to Cobalt Check'
        with patch.object(quick,'q') as cg:
            cg.CGEventSourceButtonState.return_value=False
            cg.CGWarpMouseCursorPosition.return_value=0
            for x in (20,170):
                cg.CGEventGetLocation.return_value.x=x
                cg.CGEventGetLocation.return_value.y=95
                self.assertIsInstance(quick.perform(action,self.stop,'remember'),dict)
                answer=quick.perform(action,self.stop,'reviewed')
                self.assertEqual(answer=='Pointer position verified.',x==170)
            self.assertEqual(cg.CGWarpMouseCursorPosition.call_count,2)
            self.assertIsInstance(quick.perform(action,self.stop,'remember'),dict)
            self.hit.return_value=False
            self.assertNotEqual(quick.perform(action,self.stop,'reviewed'),'Pointer position verified.')
            self.assertEqual(cg.CGWarpMouseCursorPosition.call_count,2)
            cg.CGEventPost.assert_not_called()
            self.press.assert_not_called()

    def test_middle_click_uses_center_button_and_release_is_checked(self):
        with patch.object(quick,'q') as cg,patch.object(quick.time,'sleep'):
            cg.CGEventSourceButtonState.side_effect=[False]*3+[True]*12
            cg.CGEventCreateMouseEvent.side_effect=['down','up']
            self.assertIn('release',quick.gesture((12,20),None,lambda:True,middle=True))
            self.assertEqual([c.args[1] for c in cg.CGEventPost.call_args_list],['down','up'])
            self.assertEqual([c.args[1] for c in cg.CGEventCreateMouseEvent.call_args_list],
                             [cg.kCGEventOtherMouseDown,cg.kCGEventOtherMouseUp])
            for call in cg.CGEventCreateMouseEvent.call_args_list:
                self.assertEqual(call.args[3],cg.kCGMouseButtonCenter)

    def test_sensitive_review_rejects_popup_switch_and_recycled_row_changes(self):
        self.button.update(Role='AXButton',Title='Send')
        self.slots['app']['FocusedUIElement']='items'
        self.slots['win']['Children']=['button','items','address','switch','check']
        self.slots.update(items=dict(Role='AXList',Window='win',SelectedRows=['row']),
                          row=dict(Role='AXRow',Identifier='reused',Children=['cell']),
                          cell=dict(Role='AXCell',Children=['name']),
                          name=dict(Role='AXStaticText',Value='Recipient A'),
                          address=dict(Role='AXPopUpButton',Value='Recipient B'),
                          switch=dict(Role='AXSwitch',Value=1),
                          check=dict(Role='AXCheckBox',Value=0))
        for item, edits in [('address',dict(Value='Recipient C')),('name',dict(Value='Recipient D')),
                            ('switch',dict(Value=0)),('check',dict(Value=1)),('row',dict(Children=None))]:
            with self.subTest(item=item):
                self.assertIsInstance(quick.perform('Click Send',self.stop,'remember'),dict)
                self.assertNotIn('Recipient',repr(quick.previous_field))
                with patch.dict(self.slots[item],edits):
                    self.assertIn('changed',quick.perform('Click Send',self.stop,'reviewed'))
                self.press.assert_not_called()
        self.slots['address'].pop('Value')
        self.assertNotIsInstance(quick.perform('Click Send',self.stop,'remember'),dict)

    def test_explicit_remark_changes_following_frames(self):
        self.locate()
        for kind in ('arrow','point','circle'):
            self.assertEqual(self.send('track',kind=kind)['overlay']['kind'],kind)
            self.assertEqual(self.send('track')['overlay']['kind'],kind)
        self.assertEqual(self.send('track',kind='draw')['overlay']['kind'],'circle')
        self.press.assert_not_called()

    def test_missing_focus_blocks_consequential_review_only(self):
        self.button.update(Role='AXButton', Title='Send')
        self.slots['win']['Children'] = ['button']
        self.assertNotIsInstance(quick.perform('Click Send',self.stop,'remember'),dict)
        self.press.assert_not_called()
        self.button.update(Role='AXCheckBox',Title='Cobalt Check')
        self.locate()
        self.assertTrue(self.send('on')['verified'])

    def test_review_binds_private_fields_and_selected_objects(self):
        self.button.update(Role='AXButton',Title='Send')
        self.slots['app']['FocusedUIElement'] = 'items'
        self.slots['win']['Children'] = ['button','items','recipient','body']
        self.slots['items'] = dict(Role='AXList',Window='win',SelectedChildren=['row'])
        self.slots['row'] = dict(Role='AXRow',Title='First item')
        self.slots['other'] = self.slots['row'].copy()
        self.slots['recipient'] = dict(Role='AXTextField',Window='win',Value='Alice')
        self.slots['body'] = dict(Role='AXTextArea',Window='win',Value='Secret message')
        for item, edits in [('items',dict(SelectedChildren=['other'])),
                            ('items',dict(SelectedChildren=None)),('row',dict(Title='Second item')),
                            ('recipient',dict(Value='Bob')),('body',dict(Value='Different message')),
                            ('body',dict(Value=None)),('app',dict(FocusedUIElement=None))]:
            with self.subTest(item=item,edits=edits):
                preview = quick.perform('Click Send',self.stop,'remember')
                self.assertIsInstance(preview,dict)
                for raw in ('Alice','Secret message','First item'):
                    self.assertNotIn(raw,repr(quick.previous_field))
                with patch.dict(self.slots[item],edits):
                    self.assertIn('changed', quick.perform('Click Send',self.stop,'reviewed'))
                self.press.assert_not_called()
        self.slots['items']['SelectedChildren'] = []
        self.assertNotIsInstance(quick.perform('Click Send',self.stop,'remember'),dict)

    def test_window_moves_during_read_rechecks_same_target_once(self):
        self.locate()
        def move(win,target,stop):
            self.rect=(140,80,220,30)
            self.window=(80,12,800,480)
            return self.find(win,target,stop)
        with patch.object(quick,'find',side_effect=move):
            reply=self.send('track')
        self.assertEqual(reply['overlay']['x'],250)
        self.assertEqual(reply['token'],self.token)
        self.press.assert_not_called()

    def test_display_crossing_tracks_without_transferring_authorization(self):
        self.locate()
        self.window = (30, 12, 800, 480)
        self.rect = (90, 80, 220, 30)
        self.assertEqual(self.send('track')['overlay']['x'], 200)
        self.window = (-1024, 80, 800, 480)
        self.rect = (-884, 200, 220, 30)
        self.display = (-1280, -100, 1280, 960)
        self.assertEqual(self.send('track')['overlay']['x'], -774)
        self.assertIn('display changed', self.send('on')['answer'])
        self.press.assert_not_called()

    def test_stop_and_untrusted_or_stale_targets_do_nothing(self):
        for change in ('interrupt','expire','token','app','window','document','hidden','disabled',
                       'secure','ambiguous','replacement','subrole','help','unknown state','offscreen'):
            with self.subTest(change=change):
                self.locate()
                token = self.token
                if change == 'interrupt': self.stop.set()
                if change == 'expire': control_memory.memory.target.created -= 121
                if change == 'token': token = 'bad'
                if change == 'app': self.front.return_value = 456
                if change == 'window': self.slots['app']['FocusedWindow'] = 'other'
                if change == 'document': self.slots['win']['Document'] = 'new'
                if change == 'hidden': self.button['Hidden'] = True
                if change == 'disabled': self.button['Enabled'] = False
                if change == 'secure':
                    self.slots['app']['FocusedUIElement'] = 'pwd'
                    self.slots['pwd'] = dict(Subrole='AXSecureTextField')
                if change in ('ambiguous','replacement'):
                    self.slots['other'] = self.button.copy()
                    self.elements = ['button','other'] if change=='ambiguous' else ['other']
                if change == 'subrole': self.button['Subrole'] = 'AXSecureTextField'
                if change == 'help': self.button['Help'] = 'Send payment'
                if change == 'unknown state': self.button['Value'] = 2
                if change == 'offscreen': self.hit.return_value = False
                self.assertNotIn('token', self.send('on',token=token))
                self.press.assert_not_called()
                self.front.return_value = 234
                self.slots['app'] = dict(FocusedWindow='win')
                self.slots['win']['Document'] = 'doc'
                self.button = self.slots['button'] = dict(Role='AXCheckBox', Window='win',
                                                         Title='Cobalt Check', Enabled=True, Value=0)
                self.elements = ['button']
                self.hit.return_value = True

    def test_readback_wrong_state_or_interrupt_never_retries(self):
        for stop in (True, False):
            self.locate()
            def dispatch(*_):
                if stop:
                    self.button['Value'] = 1
                    self.stop.set()
                else:
                    self.button['Value'] = 2
                return 0
            self.press.side_effect = dispatch
            self.assertNotIn('verified', self.send('on'))
            self.press.assert_called_once()
            self.press.reset_mock()
            self.button['Value'] = 0

    def test_preview_is_one_use_and_bound_to_the_action_state_focus_and_frame(self):
        for change in ('wrong op','frame','focus','state','wrong nonce','missing nonce','valid'):
            with self.subTest(change=change):
                self.locate()
                nonce = self.send('on',preview=True)['review']
                self.press.assert_not_called()
                op = 'off' if change == 'wrong op' else 'on'
                if change == 'frame': self.rect = (120, 90, 220, 30)
                if change == 'focus': self.slots['app']['FocusedUIElement'] = 'button'
                if change == 'state': self.button['Value'] = 1
                kwargs = {} if change == 'missing nonce' else {'review':'bad' if change == 'wrong nonce' else nonce}
                response = self.send(op, **kwargs)
                self.assertNotIn('verified',self.send(op,review=nonce))
                if change == 'valid':
                    self.assertTrue(response['verified'])
                    self.press.assert_called_once()
                else:
                    self.assertNotIn('verified',response)
                    self.press.assert_not_called()
                self.slots['app'].pop('FocusedUIElement',None)
                self.button['Value'] = 0

    def test_buttons_with_sensitive_roles_need_explicit_review(self):
        self.slots['app']['FocusedUIElement'] = 'button'
        self.slots['win']['Children'] = ['button']
        self.button.update(Role='AXButton', Title='Go')
        for key, value in [('Subrole','AXDestructiveButton'),('Default',True),('Destructive',True)]:
            with patch.dict(self.button, {key:value}):
                self.locate()
                self.assertNotIn('verified', self.send('click'))
                self.assertIsNone(steps.control_labels(quick,'button','Go'))
                self.assertIsNone(quick.perform('Click Go',self.stop))
                self.assertTrue(quick.perform('Click Go',self.stop,'remember')['requiresExplicit'])
        self.slots['win']['DefaultButton'] = 'button'
        self.assertEqual(steps.button_risk(quick, 'button'),'Default button')
        self.press.assert_not_called()

    def test_sensitive_label_supports_guidance_only(self):
        self.button['Title'] = 'Send'
        self.locate()
        with patch.object(steps,'control_labels',return_value=control_memory.memory.target.labels):
            self.assertNotIn('review', self.send('click',preview=True))
        self.assertIsNone(self.send('locate',label='Blue Send'))
        self.assertIsNone(self.send('locate',label='Send field'))
        self.press.assert_not_called()

    def test_delayed_forget_cannot_cancel_a_newer_reference(self):
        previous = self.locate()['token']
        self.locate()
        self.send('forget',token=previous)
        self.assertIn('token',self.send('track'))
        self.send('forget')
        self.assertNotIn('token',self.send('on'))
        self.press.assert_not_called()

    def test_ocr_child_needs_explicit_review_repeated_match_and_state_evidence(self):
        self.slots['app']['FocusedUIElement'] = 'button'
        self.slots['win']['Children'] = ['button']
        self.button['Title'] = ''
        self.slots['child'] = dict(Window='win',Role='AXStaticText',Value='Cobalt',Parent='button')
        self.ax.AXUIElementCopyElementAtPosition.return_value = 0, 'child'
        with patch.object(quick, 'locate_text',return_value=[(150,95)]) as scan:
            self.assertIsNone(quick.perform('Click Cobalt',self.stop))
            scan.assert_not_called()
            for change in ('child','ocr','hidden','private','offscreen','different parent','valid'):
                with self.subTest(change=change), patch.dict(self.slots['child']), patch.dict(self.button):
                    scan.return_value = [(150,95)]
                    preview = quick.perform('Click Cobalt',self.stop,'remember')
                    self.assertTrue(preview['requiresExplicit'])
                    if change == 'child': self.slots['child']['Value'] = 'Jade'
                    if change == 'ocr': scan.return_value = [(162,95)]
                    if change == 'hidden': self.slots['child']['Hidden'] = True
                    if change == 'private': self.button['Identifier'] = 'sendMessage'
                    if change == 'offscreen': scan.return_value = [(150,250)]
                    if change == 'different parent': self.slots['child']['Parent'] = 'other'
                    outcome = quick.perform('Click Cobalt',self.stop,'reviewed')
                    if change == 'valid':
                        self.assertEqual(outcome,'Control change verified.')
                        self.press.assert_called_once_with('button','AXPress')
                    else:self.press.assert_not_called()

    def test_missing_drag_event_releases_the_mouse(self):
        with patch.object(quick,'q') as cg:
            cg.CGEventSourceButtonState.return_value=False
            cg.CGEventCreateMouseEvent.side_effect = ['press','release',None]
            self.assertIn('drag',quick.gesture((4,4),(28,32),lambda:True))
            self.assertEqual([c.args[1] for c in cg.CGEventPost.call_args_list],['press','release'])


@unittest.skipUnless(os.environ.get('MOOT_TEST_AX')=='1','requires the disposable Mac fixture')
class LiveControls(unittest.TestCase):
    def test_mark_on_readback_no_repeat_off(self):
        from fixture_focus import focused_attribute
        binary = Path(__file__).resolve().parents[1]/'.build/StepsTarget'
        with subprocess.Popen([str(binary)],stdout=subprocess.PIPE,text=True) as panel:
            try:
                self.assertEqual(panel.stdout.readline().strip(),'ready')
                time.sleep(.45)
                stop = threading.Event()
                with patch.object(quick, 'attr', focused_attribute(quick,panel.pid)), \
                     patch.object(quick, 'front', return_value=panel.pid), \
                     patch.object(control_memory, 'memory',control_memory.ControlMemory()):
                    mark = quick.perform(dict(op='locate',label='Cobalt Check',kind='circle'),stop,'control')
                    self.assertEqual(mark['overlay']['kind'],'circle')
                    def run(op, **kwargs):
                        return quick.perform(dict(op=op,token=mark['token'], **kwargs),stop,'control')
                    self.assertFalse(run('state')['state'])
                    self.assertTrue(run('on')['verified'])
                    self.assertTrue(run('state')['state'])
                    self.assertIn('already on', run('on')['answer'])
                    review = run('off',preview=True)
                    self.assertFalse(run('off',review=review['review'])['state'])
            finally:
                panel.terminate()
                logged,_ = panel.communicate(timeout=3)
            self.assertEqual(logged.splitlines(), ['Checked','Unchecked'])
