"""Exercise macOS menu lookup against a simulated Accessibility tree."""
import sys
from types import SimpleNamespace as AX
import unittest
from unittest.mock import Mock, patch

import menu_actions
import effects
import steps


def item(title, *children, enabled=True):
    menus = [AX(Role='AXMenu', Children=list(children))] if children else []
    return AX(Role='AXMenuItem', Title=title, Enabled=enabled, Children=menus)


def group(title, *children):
    return AX(Role='AXMenuBarItem', Title=title, Enabled=True,
              Children=[AX(Role='AXMenu', Children=list(children))])


class MenuTests(unittest.TestCase):
    def setUp(self):
        self.window = object()
        self.bar = AX(Role='AXMenuBar', Children=[])
        self.app = AX(FocusedWindow=self.window, MenuBar=self.bar)
        self.stop = Mock(return_value=False)
        self.press = Mock(return_value=0)
        self.q = AX(attr=lambda node, key: getattr(node, key, None),
                    front=Mock(return_value=42),
                    ax=AX(AXUIElementCreateApplication=lambda pid:self.app,
                          AXUIElementSetMessagingTimeout=Mock(),
                          AXUIElementPerformAction=self.press))
        self.enterContext(patch.dict(sys.modules, quick=self.q))

    def perform(self, action):
        return menu_actions.perform(42, self.window, action, self.stop)

    def test_allowed_submenu_and_ellipsis(self):
        target = item('Find…')
        self.bar.Children = [group('Edit', item('Find', target, item('Find Next')))]
        def find(*_):
            self.app.FocusedUIElement = AX(Role='AXTextField', Subrole='AXSearchField', Window=self.window)
            return 0
        self.press.side_effect = find
        self.assertIsNone(self.perform('find'))
        self.press.assert_called_once_with(target, 'AXPress')

    def test_disallow_unrelated_groups_and_nested_history(self):
        self.bar.Children = [
            group('File', item('Open Recent', item('New Window'))),
            group('Services', item('New Window')),
            group('File', item('New Window with Profile')),
        ]
        self.assertTrue(self.perform('new window'))
        self.press.assert_not_called()

    def test_protected_prompts_and_private_fields_block_menu_and_steps(self):
        self.bar.Children=[group('Edit',item('Find'))]
        for key,value in [('Modal',True),('Subrole','AXSystemDialog'),('Role','AXSheet'),('Sheets',[object()])]:
            self.window=self.app.FocusedWindow=AX(**{key:value})
            self.assertIn('protected',self.perform('find'))
            self.assertTrue(steps.button_risk(self.q,AX(Role='AXSwitch',Window=self.window)))
        self.window=self.app.FocusedWindow=object()
        self.app.FocusedUIElement=AX(Role='AXSecureTextField')
        self.assertIn('protected',self.perform('find'))
        self.press.assert_not_called()

    def test_harmless_title_cannot_authorize_a_different_effect(self):
        for key,value in [('Identifier','sendMessage'),('Help','Approve payment'),
                          ('Destructive',True),('MenuItemCmdChar','\r'),('MenuItemCmdChar','⌫')]:
            target=item('Find')
            setattr(target,key,value)
            self.bar.Children=[group('Edit',target)]
            self.assertTrue(self.perform('find'))
        self.press.assert_not_called()
        for label in ('Authenticate','Restart','Full Disk Access','Trust','AirDrop','Screen Recording'):
            self.assertFalse(steps.plan('Click Blue then click '+label))

    def test_missing_disabled_and_ambiguous_targets(self):
        for entries in ([], [item('Copy', enabled=False)], [item('Copy'), item('Copy')]):
            with self.subTest(entries=entries):
                self.bar.Children = [group('Edit', *entries)]
                self.assertTrue(self.perform('copy'))
                self.press.assert_not_called()

    def test_unlisted_action_rejected_before_accessing_desktop(self):
        for action in ('Delete', 'Send', 'Quit', 'Copy and send', 'Save As', 'Copy\nQuit'):
            with self.subTest(action=action):
                self.assertIsNone(menu_actions.canonical(action))
                self.assertFalse(steps.plan('switch to Notes then menu '+action))
                self.assertTrue(self.perform(action))
        self.q.front.assert_not_called()
        self.press.assert_not_called()

    def test_cancel_or_window_change_during_lookup(self):
        original = menu_actions._lookup
        for change in ('stop', 'pid', 'window', 'title', 'enabled'):
            with self.subTest(change=change):
                self.stop.return_value = False
                self.q.front.return_value = 42
                self.app.FocusedWindow = self.window
                target = item('Find')
                self.bar.Children = [group('Edit', target)]

                def lookup(*args):
                    found = original(*args)
                    self.assertEqual(found, [target])
                    if change == 'stop':
                        self.stop.return_value = True
                    elif change == 'pid':
                        self.q.front.return_value = 43
                    elif change == 'window':
                        self.app.FocusedWindow = object()
                    elif change == 'title':
                        target.Title = 'Close'
                    else:
                        target.Enabled = False
                    return found

                with patch.object(menu_actions, '_lookup', lookup):
                    self.assertTrue(self.perform('find'))
                self.press.assert_not_called()

    def test_timeout_discards_partial_matches(self):
        # A pending sibling could duplicate the one item already found.
        target = item('Copy')
        self.bar.Children = [group('Edit', item('Paste'), target)]
        clock = Mock(return_value=0)
        def attr(node, key):
            if node is target and key == 'Enabled':
                clock.return_value = 10
            return getattr(node, key, None)
        self.q.attr = attr
        with patch.object(menu_actions, 'time', AX(monotonic=clock)):
            self.assertTrue(self.perform('copy'))
        self.assertEqual(clock.return_value, 10)
        self.press.assert_not_called()

    def test_failed_press_is_never_retried(self):
        target = item('Find')
        self.bar.Children = [group('Edit', target)]
        self.press.return_value = -25204
        self.assertTrue(self.perform('find'))
        self.press.assert_called_once_with(target, 'AXPress')

    def test_missing_evidence_blocks_press(self):
        self.bar.Children = [group('Window',item('Show Next Tab'))]
        self.assertIn('Cannot verify',self.perform('next tab'))
        self.press.assert_not_called()

    def test_acknowledgement_and_unrelated_focus_do_not_prove_a_result(self):
        target = item('Find')
        self.bar.Children = [group('Edit', target)]
        def wrong_field(*_):
            self.app.FocusedUIElement = AX(Role='AXTextField',Subrole='AXSearchField',Window=object())
            return 0
        self.press.side_effect = wrong_field
        with patch.object(effects,'_VERIFY_TIMEOUT',0):
            self.assertIn('no change verified',self.perform('find'))
        self.press.assert_called_once_with(target,'AXPress')

    def test_cancellation_after_dispatch_stops_follow_up(self):
        target = item('Find')
        self.bar.Children = [group('Edit',target)]
        def cancel(*_):
            self.stop.return_value = True
            return 0
        self.press.side_effect = cancel
        self.assertEqual(self.perform('find'),'Stopped.')
        self.press.assert_called_once_with(target,'AXPress')
