"""Numbering tests use a synthetic AX hierarchy. No window, camera or real input."""
import json
import threading
import unittest
from unittest.mock import patch

import control_numbers
import displays
import effects
import quick


class Numbers(unittest.TestCase):
    def setUp(self):
        self.stop = threading.Event()
        self.items = [f'item{i}' for i in range(12)]
        self.app = dict(FocusedWindow='window',FocusedUIElement='field')
        self.window = dict(Role='AXWindow',Minimized=False,Children=self.items)
        self.nodes = dict(app=self.app,window=self.window,field=dict(Role='AXTextArea',Window='window'))
        self.rect = {'window':(-840,10,600,700)}
        for i,key in enumerate(self.items):
            self.nodes[key] = dict(Role='AXCheckBox',Title=f'Box {i}',Value=0,Window='window',Enabled=True)
            self.rect[key] = (-690,100+i*36,160,28)
        self.session = control_numbers.NumberSession()
        self.enterContext(patch.object(control_numbers,'session',self.session))
        self.enterContext(patch.object(effects,'_VERIFY_TIMEOUT',0))
        self.enterContext(patch.object(quick,'attr',lambda obj,k:self.nodes.get(obj,{}).get(k)))
        self.enterContext(patch.object(quick,'window_rect',self.rect.get))
        self.ax = self.enterContext(patch.object(quick,'ax'))
        self.ax.AXUIElementCreateApplication.return_value='app'
        self.press = self.ax.AXUIElementPerformAction
        self.press.side_effect=lambda item,_:self.nodes[item].update(Value=1) or 0
        self.focus = self.ax.AXUIElementSetAttributeValue
        self.focus.side_effect=lambda item,*_:self.app.update(FocusedUIElement=item) or 0
        self.front = self.enterContext(patch.object(quick,'front',return_value=155))
        self.access = self.enterContext(patch.object(quick,'ready',return_value=True))
        self.hit = self.enterContext(patch.object(quick,'hit',return_value=True))
        self.inputs = self.enterContext(patch.object(quick,'input_stamp',return_value=(0,)))
        self.screens = self.enterContext(patch.object(displays,'all_bounds',return_value=((-900,0,900,790),)))
        self.token = None

    def send(self,op,**params):
        params.setdefault('token',self.token)
        result=quick.perform(dict(op=op,**params),self.stop,'numbers')
        json.dumps(result)
        if result.get('token'):
            self.token=result['token']
        return result

    def test_page_rotation_expiry_and_exact_press(self):
        first=self.send('show')
        self.assertEqual(first['page'],1)
        self.assertEqual(first['pages'],2)
        self.assertEqual(len(first['marks']),9)
        self.assertEqual(first['marks'][0],dict(x=-610,y=114,width=160,height=28,text='1'))
        self.assertNotIn('Box',str(first))
        second=self.send('next')
        self.assertNotEqual(first['token'],second['token'])
        self.assertEqual(len(second['marks']),3)
        self.assertFalse(self.send('click',token=first['token'],number=1)['verified'])
        self.assertEqual(self.send('validate'),{'token':second['token']})
        self.assertTrue(self.send('click',number=2)['verified'])
        self.assertFalse(self.send('click',number=2)['verified'])
        self.press.assert_called_once_with('item10','AXPress')
        self.send('show')
        self.session.deadline-=46
        self.assertEqual(self.send('validate'),{})

    def test_skip_ambiguous_sensitive_and_unsafe(self):
        self.nodes['item0']['Title']='Box 1'
        self.nodes['item2']['Title']='Delete'
        self.nodes['item3']['Help']='Send a message'
        self.nodes['item4']['Role']='AXStaticText'
        self.nodes['item5']['Role']='AXButton'
        self.window['DefaultButton']='item5'
        self.nodes['item6']['Value']=2
        self.nodes['item7']['Role']='AXLink'
        self.nodes['item8']['Enabled']=False
        self.nodes['item9'].update(Role='AXTextField',Subrole='AXSecureTextField')
        self.hit.side_effect=lambda node,point:node!='item10'
        marks=self.send('show')['marks']
        self.assertEqual([m['y'] for m in marks],[510])
        self.assertTrue(self.send('click',number=1)['verified'])
        self.press.assert_called_once_with('item11','AXPress')

    def test_focus_only_on_ordinary_field_and_only_after_confirm(self):
        self.nodes['item0'].update(Role='AXTextField',Title='Memo')
        self.send('show')
        review=self.send('click',number=1,preview=True)
        self.focus.assert_not_called()
        self.assertTrue(self.send('click',number=1,review=review['review'])['verified'])
        self.focus.assert_called_once_with('item0','AXFocused',True)
        self.press.assert_not_called()

    def test_review_cannot_be_reused_substituted_or_omitted(self):
        for kwargs in ({'number':1},{'number':1,'review':'invalid'},{'number':2}):
            self.send('show')
            nonce=self.send('click',number=1,preview=True)['review']
            if kwargs['number']==2:kwargs['review']=nonce
            self.assertFalse(self.send('click',**kwargs)['verified'])
            self.assertFalse(self.send('click',number=1,review=nonce)['verified'])
        self.press.assert_not_called()

    def test_changed_context_or_controls_invalidate(self):
        for group,change in ((self.app,{'FocusedWindow':'other'}),(self.window,{'Document':'new tab'}),
                             (self.window,{'Modal':True}),(self.window,{'Sheets':['sheet']}),
                             (self.nodes['field'],{'ProtectedContent':True}),
                             (self.nodes['item0'],{'Value':1}),(self.nodes['item0'],{'Hidden':True}),
                             (self.nodes['item0'],{'Identifier':'authorizePayment'}),
                             (self.rect,{'item0':(-695,120,160,28)})):
            with self.subTest(change=change):
                self.send('show')
                with patch.dict(group,change):
                    self.assertEqual(self.send('validate'),{})
                    self.assertFalse(self.send('click',number=1)['verified'])
        self.press.assert_not_called()

    def test_matching_label_cannot_transfer_when_replaced(self):
        self.send('show')
        self.nodes['new']=self.nodes['item0'].copy()
        self.rect['new']=self.rect['item0']
        self.items[0]='new'
        self.assertFalse(self.send('click',number=1)['verified'])
        self.press.assert_not_called()

    def test_unverified_press_does_not_retry(self):
        self.press.side_effect=lambda item,_:self.nodes[item].update(Selected=True) or 0
        self.send('show')
        self.assertFalse(self.send('click',number=1)['verified'])
        self.assertFalse(self.send('click',number=1)['verified'])
        self.press.assert_called_once()

    def test_cancelled_or_interrupted(self):
        self.send('show')
        self.send('hide')
        self.assertFalse(self.send('click',number=1)['verified'])
        self.send('show')
        self.inputs.side_effect=[(0,),(1,)]
        self.assertFalse(self.send('click',number=1)['verified'])
        self.press.assert_not_called()

    def test_unavailable_and_invalid_requests(self):
        for n in (-1,0,True,'1',10):
            self.send('show')
            self.assertFalse(self.send('click',number=n)['verified'])
        self.items.clear()
        self.assertIn('Accessibility',self.send('show')['answer'])
        self.access.return_value=False
        self.assertIn('Accessibility',self.send('show')['answer'])
        self.press.assert_not_called()

    def test_describe_is_local_private_and_revalidated(self):
        self.nodes['item0']['Title']='Search'
        self.nodes['item1']['Title']='Alice Johnson'
        self.nodes['item2']['Title']='Forward'
        self.nodes['item3']['Title']='123456789'
        result=self.send('show',describe=True)
        self.assertIn('1, search, off.',result['answer'])
        self.assertNotIn('Alice',str(result))
        self.assertNotIn('123456',str(result))
        self.assertNotIn('Forward',str(result))
        original=self.session.deadline
        self.assertIn('checkbox',self.send('describe',number=2)['answer'])
        self.assertEqual(self.session.deadline,original)
        self.nodes['item0']['Title']='Home'
        self.assertIn('changed',self.send('describe',number=1)['answer'])
        self.assertFalse(self.send('click',number=1)['verified'])
        self.press.assert_not_called()
        self.focus.assert_not_called()
