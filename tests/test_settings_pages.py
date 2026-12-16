"""Synthetic settings tests only, no screen access or navigation."""
import unittest
from unittest.mock import patch
import settings_pages as pages


class SettingsTests(unittest.TestCase):
    def test_all_pages(self):
        self.assertEqual(len(set(p[0] for p in pages.PAGES)),25)
        for title,path,*anchors in pages.PAGES:
            self.assertTrue(anchors)
            self.assertEqual(pages.parse(f'Open {title} settings'),dict(page=title,target=''))

    def test_guide(self):
        self.assertEqual(pages.parse('Show me where to change Reduce Motion?'),
                         dict(page='Motion',target='Reduce motion'))
        for text in ('Enable Reduce Motion','Open Motion settings and click it',
                     'Open https://example.com settings','Find language in settings','Point to typing'):
            self.assertIsNone(pages.parse(text))

    def test_untrusted(self):
        for action in [None,{},dict(page='General',target='Arbitrary'),dict(page='https:',target=''),
                       dict(page='Motion',target='',url='bad')]:
            self.assertNotIn('overlay',pages.open_page(action,None))

    def test_verified_label(self):
        tree={'w':dict(Children=['s','a'],Title='Motion',Role='AXWindow'),
              's':dict(Role='AXOutline',Children=['b']),
              'a':dict(Role='AXSwitch',Title='Reduce motion',Window='w'),
              'b':dict(Role='AXSwitch',Title='Reduce motion',Window='w')}
        def lookup():return pages._find('w',['Reduce motion'],lambda:False)
        with patch('quick.attr',side_effect=lambda n,k:tree[n].get(k)), \
             patch('screen_reader.frame',side_effect=lambda n:(0,0,900,600) if n=='w' else (400,150,90,38)), \
             patch('displays.current_bounds',return_value=(0,0,1500,950)),patch('quick.hit',return_value=True) as hit:
            self.assertEqual(lookup()[1][0],'a')
            tree['w']['Children'].append('b')
            self.assertIsNone(lookup())
            tree['b']['Window']='other'
            self.assertEqual(lookup()[1][0],'a')
            hit.return_value=False
            self.assertIsNone(lookup())
