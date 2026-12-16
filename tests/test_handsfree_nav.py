import unittest
from handsfree import parse,category


class Navigation(unittest.TestCase):
    def test_help(self):
        self.assertEqual(category('What can I say?'),'general')
        self.assertIn('Show numbers',parse('Help with voice commands')[1])
        self.assertIn('screen',parse('Screens',category='general')[1])
        self.assertIsNone(parse('screens'))
        self.assertIn('Bright',parse('read faster')[1])
        self.assertEqual(parse('Preview Mira Bright'),('preview','mira bright'))
        self.assertEqual(parse('Test voice'),('preview',None))

    def test_access(self):
        for text in ('mute microphone','Stop listening.','go quiet','Please mute my mic'):
            self.assertEqual(parse(text),('mute',None))
        self.assertEqual(parse('Switch to typing'),('typing',None))
        self.assertEqual(parse('Turn off camera'),('pauseTrigger',None))
        self.assertEqual(parse('Show trigger status'),('triggerStatus',None))

    def test_numbers(self):
        for text,value in [('show numbers','show'),('hide the numbers','hide'),('next numbers','next')]:
            self.assertEqual(parse(text),('numbers',value))
        self.assertEqual(parse('Click number two.'),('number',2))
        self.assertEqual(parse('Tap #99'),('number',99))
        for text,n in [('press three',3),('choose twenty-one',21),('click 4',4)]:
            self.assertIsNone(parse(text))
            self.assertEqual(parse(text,numbered=True),('number',n))
        for text in ('click number 0','click number two then click three','press number 102'):
            self.assertEqual(parse(text)[0],'help')

    def test_no_unrelated_dispatch_or_private_repeat(self):
        for text in ('do not show numbers','type click number one','how do I mute my mic','click Send'):
            self.assertIsNone(parse(text,numbered=True))
        self.assertEqual(parse('repeat that',last='Done.'),('repeat','Done.'))
        for last in ('Password 1234','secret','abc@site.org','x'*221,'one\ntwo',None):
            self.assertIn('No recent',parse('say that again',last=last)[1])

    def test_control_discovery_is_read_only(self):
        for request in ('What can I click?', 'Read the controls', 'What buttons are available here?'):
            self.assertEqual(parse(request), ('numbers','discover'))
        self.assertEqual(parse("What's number three?",numbered=True), ('describe',3))
        for request in ('type what can I click', 'read the controls then press one', 'what is number five and click it'):
            self.assertIsNone(parse(request, numbered=True))
