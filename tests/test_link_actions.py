"""Local AX doubles only. No navigation or launched apps."""
import threading
import unittest
from unittest.mock import Mock,patch

import link_actions as links


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.stop=threading.Event()
        self.source='https://developer.foobar.org/en/'
        self.target=self.source+'documentation/'
        self.nodes={
            'app':dict(FocusedWindow='win'),
            'win':dict(Role='AXWindow',Title='Reference',Document=self.source,Children=['web']),
            'web':dict(Role='AXWebArea',URL=self.source,Children=['link']),
            'link':dict(Role='AXLink',Title='Docs',URL=self.target,Enabled=True,Window='win')
        }
        self.q=q=Mock()
        q.attr=lambda node,k:self.nodes.get(node,{}).get(k)
        q.front.return_value=88
        q.ax.AXUIElementCreateApplication.return_value='app'
        q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_.return_value.bundleIdentifier.return_value='com.google.Chrome'
        q.norm=str.lower
        q.point.return_value=(20,30)
        q.context=lambda win:(q.attr(win,'Document'),q.attr(win,'Title'))
        self.press=q.ax.AXUIElementPerformAction
        self.enterContext(patch.object(links,'_offer',None))

    def preview(self):
        return links.perform(self.q,dict(op='preview',label=links.parse('Open the Docs link')),self.stop)

    def confirm(self,offer):
        return links.perform(self.q,dict(op='open',token=offer['token']),self.stop)

    def test_changed_document_exactly_once(self):
        self.press.side_effect=lambda *_:self.nodes['win'].update(Document=self.target) or 0
        offer=self.preview()
        self.press.assert_not_called()
        self.assertIn('developer.foobar.org/en/documentation',offer['label'])
        self.assertEqual(self.confirm(offer),'Link navigation verified.')
        self.assertNotIn('verified',self.confirm(offer))
        self.press.assert_called_once_with('link','AXPress')

    def test_exact_same_origin_and_safe_paths(self):
        for unsafe in ('https://127.0.0.1/docs','https://localhost/docs','https://foo.local/docs',
                       'https://foo.internal/docs','http://developer.foobar.org/docs',
                       'https://foobar.org/docs','https://developer.foobar.org:443/docs',
                       'javascript:alert','mailto:abc','https://developer.foobar.org@other.org/docs'):
            self.nodes['link']['URL']=unsafe
            self.assertIsInstance(self.preview(),str)
        for suffix in ['docs?token=abc','docs#x','download','login','me','help/private','logout',
                       'docs/delete','docs/../help','docs%2fhelp','docs.zip','checkout','approve']:
            self.nodes['link']['URL']=self.source+suffix
            self.assertIsInstance(self.preview(),str)
        self.press.assert_not_called()

    def test_unsafe_context(self):
        for extra in ('AXForm','AXSheet','AXDialog','AXSecureTextField','AXWebArea'):
            self.nodes['web']['Children']=['other']
            self.nodes['other']=dict(Role=extra,Children=['link'])
            self.assertIsInstance(self.preview(),str)
        self.nodes['web']['Children']=['link','link']
        self.assertIsInstance(self.preview(),str)
        self.press.assert_not_called()

    def test_target_revalidation_cancel_and_mismatch(self):
        for reason in [dict(URL=self.source+'faq'),dict(Enabled=False),dict(HasPopup=True),dict(Help='Send private message')]:
            with patch.dict(self.nodes['link'],{}):
                offer=self.preview()
                self.nodes['link'].update(reason)
                self.assertNotIn('verified',self.confirm(offer))
        offer=self.preview()
        self.stop.set()
        self.confirm(offer)
        self.press.assert_not_called()
        self.stop.clear()
        self.press.side_effect=lambda *_:self.nodes['win'].update(Document=self.source+'about') or 0
        self.assertNotIn('verified',self.confirm(self.preview()))
        self.press.assert_called_once()

    def test_exact_destination_review(self):
        offer=self.preview()
        self.assertTrue(offer['label'].endswith(self.target))
        self.nodes['link']['URL']=self.target.rstrip('/')
        self.assertIn('changed',self.confirm(offer))
        self.press.assert_not_called()

    def test_chromium_document_fallback(self):
        self.nodes['win'].pop('Document')
        self.assertEqual(links.document(self.q,'win'),self.source)
        self.nodes['win']['Children']=['web','web']
        self.assertIsNone(links.document(self.q,'win'))

    def test_font_reflow_requires_both_hits(self):
        self.q.hit.side_effect=lambda node,pt:pt[0] in (20,21)
        offer=self.preview()
        self.q.point.return_value=(21,30)
        self.press.side_effect=lambda *_:self.nodes['win'].update(Document=self.target) or 0
        self.assertEqual(self.confirm(offer),'Link navigation verified.')
        self.press.assert_called_once()
        self.nodes['win']['Document']=self.source
        offer=self.preview()
        self.q.point.return_value=(50,30)
        self.q.hit.side_effect=lambda node,pt:pt[0]==50
        self.assertIn('changed',self.confirm(offer))
        self.press.assert_called_once()

    def test_canonical_www_redirect_after_ambiguous_ack(self):
        self.press.side_effect=lambda *_:self.nodes['win'].update(
            Document=self.target.replace('https://','https://www.')) or -25204
        self.assertEqual(self.confirm(self.preview()),'Link navigation verified.')
        self.press.assert_called_once()

    def test_evaporating_destination_never_counts(self):
        def redirect(*_):
            self.nodes['win'].update(Document=self.target)
            return 0
        self.press.side_effect=redirect
        with patch.object(links.time,'sleep',side_effect=lambda _:self.nodes['win'].update(
                Document='https://elsewhere.org/en/documentation/')):
            self.assertNotIn('verified',self.confirm(self.preview()))
        self.press.assert_called_once()
