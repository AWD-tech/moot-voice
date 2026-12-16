import json
from pathlib import Path
import stat
import tempfile
import unittest

from snap_rules import SnapRule,parse


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=self.base/'rule.json'
        self.rule=SnapRule(self.path)
        self.profile={'version':1,'mode':'snap','bands':[1/12]*12,'level':.06,'decay':.22,'duration':.08}

    def test_explicit_single_commands(self):
        for text,mode,command in (
            ('When I snap my finger, minimize this window.','snap','minimize this window'),
            ('When I snap my fingers do scroll up','snap','scroll up'),
            ('When I clap my hands, clear the marks','sound','clear marks'),
            ('When you hear a whistle scroll down','sound','scroll down'),
            ('When I make this sound, minimize it','sound','minimize this window'),
            ('When I wave my hand, identify the focused app','motion','identify the focused app'),
            ('When you see a nod, scroll up','motion','scroll up'),
            ('When I make this gesture, scroll down','motion','scroll down')):
            with self.subTest(text=text):
                kind,data=parse(text)
                self.assertEqual((kind,data['mode'],data['command']),('set',mode,command))
        for phrase in ('click save','scroll up then send','send me an email','type 123','run tool','open Notes','confirm','scroll down\nthen click'):
            self.assertEqual(parse('When I snap my fingers '+phrase),('invalid',None))
        self.assertIsNone(parse('Tell me about snapping turtles'))

    def test_named_snap_phrases_have_one_canonical_target(self):
        rule=dict(command='minimize Google Chrome',mode='snap',trigger='snap')
        for phrase in (
            'When I snap my fingers, minimize Google Chrome',
            'Use a finger snap to minimize Google Chrome',
            'If I snap, minimize the Chrome browser',
            'Minimize Chrome when I snap my fingers',
            'Whenever I snap my fingers, I want you to minimize Google Chrome',
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse(phrase),('set',rule))
        self.rule.apply('set',rule)
        self.assertFalse(self.rule.ready)
        self.assertTrue(self.rule.save_profile(self.profile))
        restored=SnapRule(self.path)
        self.assertTrue(restored.ready)
        self.assertEqual(restored.command,rule['command'])

    def test_named_snap_rejects_extra_actions_and_tampered_storage(self):
        for phrase in (
            'When I snap my fingers, minimize Google Chrome and open Notes',
            'If I snap, minimize Chrome then click Send',
            'Use a finger snap to minimize Chrome and Safari',
            'Minimize Chrome and send a message when I snap my fingers',
            'When I snap, close Google Chrome',
            'When I snap, minimize Google Chrome\nthen click Send',
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse(phrase),('invalid',None))
        self.rule.apply(*parse('when I snap scroll up'))
        self.assertTrue(self.rule.save_profile(self.profile))
        saved=json.loads(self.path.read_text())
        for command in ('minimize Google Chrome and open Notes','close Google Chrome'):
            self.path.write_text(json.dumps(dict(saved,command=command)))
            self.assertFalse(SnapRule(self.path).ready)

    def test_motion_restarts_disabled_after_pause(self):
        self.rule.apply(*parse('when I nod scroll down'))
        self.assertTrue(self.rule.ready)
        self.rule.apply(*parse('pause motion'))
        saved=SnapRule(self.path)
        self.assertFalse(saved.ready)
        self.assertEqual(saved.command,'scroll down')
        saved.apply(*parse('re-enable motion'))
        self.assertTrue(saved.ready)
        self.assertIn('scroll down',saved.apply(*parse('gesture status')))
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode),0o600)
        saved.apply(*parse('forget my snap command'))
        self.assertFalse(self.path.exists())
        self.assertFalse(saved.ready)

    def test_malformed_and_unsafe_storage(self):
        self.rule.apply(*parse('when I nod scroll down'))
        clean=json.loads(self.path.read_text())
        for update in ({'version':True},{'enabled':'false'},{'command':'click Send'},{'audio':[42]},
                       {'mode':'snap'},{'profile':self.profile},{'trigger':[]}):
            self.path.write_text(json.dumps(dict(clean,**update)))
            self.assertFalse(SnapRule(self.path).ready)
        self.path.write_text(json.dumps(clean))
        self.path.chmod(0o644)
        self.assertFalse(SnapRule(self.path).ready)
        self.path.chmod(0o600)
        link=self.base/'link'
        link.symlink_to(self.path)
        self.assertFalse(SnapRule(link).ready)
        SnapRule(link).apply('forget')
        self.assertTrue(self.path.exists())

    def test_recalibration_and_mode_isolation(self):
        self.rule.apply(*parse('when I snap scroll down'))
        self.assertFalse(self.rule.ready)
        self.assertFalse(self.rule.save_profile(dict(self.profile,audio=[42])))
        self.assertTrue(self.rule.save_profile(self.profile))
        saved=SnapRule(self.path)
        self.assertTrue(saved.ready)
        saved.apply(*parse('recalibrate my snap command'))
        self.assertTrue(saved.ready)
        saved.apply(*parse('when I clap scroll up'))
        self.assertFalse(saved.ready)
        self.assertFalse(saved.save_profile(self.profile))
        self.assertTrue(saved.save_profile(dict(self.profile,mode='custom')))
        self.assertTrue(SnapRule(self.path).ready)
