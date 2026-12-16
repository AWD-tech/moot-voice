"""In-memory AX transitions only. Never touch the desktop, pasteboard or event queue."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import effects
import menu_actions


class Node:
    """AX identity matters, even for controls with identical labels and values."""

    def __init__(self, **values):
        self.__dict__.update(values)


class EffectTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(effects, '_VERIFY_TIMEOUT', 0))
        self.write = Mock(return_value=0)
        self.press = Mock(return_value=0)
        self.guard = Mock(return_value=True)
        self.stop = Mock(return_value=False)
        self.win = Node(Role='AXWindow')
        self.field = Node(Role='AXTextField', Window=self.win, Value='🙂 hello!',
                          SelectedTextRange=(3, 5))
        self.app = Node(FocusedWindow=self.win, FocusedUIElement=self.field, Windows=[self.win])
        self.q = SimpleNamespace(
            attr=lambda node, key: getattr(node, key, None),
            ax=SimpleNamespace(AXUIElementSetAttributeValue=self.write,
                               AXUIElementPerformAction=self.press,
                               AXUIElementCreateApplication=lambda pid: self.app,
                               AXUIElementSetMessagingTimeout=Mock(),
                               kAXValueCFRangeType=4,
                               AXValueGetValue=lambda value, *_: (True, value)),
            front=Mock(return_value=73), hit=Mock(return_value=True),
            point=lambda area: (-512, 150), on_display=Mock(return_value=True))
        self.enterContext(patch.dict(sys.modules, quick=self.q))

    def type(self, text='test', **kwargs):
        return effects.type_text(self.q, self.app, self.win, text, self.stop, self.guard, **kwargs)

    def test_selection_replacement_uses_utf16_and_preserves_surrounding_text(self):
        def write(field, key, text):
            field.Value = '🙂 ' + text + '!'
            return 0
        self.write.side_effect = write
        self.assertIsNone(self.type('J🌍'))
        self.write.assert_called_once_with(self.field, 'AXSelectedText', 'J🌍')

    def test_invalid_ranges_cannot_split_a_surrogate_or_extend_past_end(self):
        for bounds in (None, (-1, 0), (0, -1), (1, 0), (0, 1), (9, 1), (10, 0), (0,), (0.5, 0)):
            with self.subTest(bounds=bounds):
                self.field.SelectedTextRange = bounds
                self.assertTrue(self.type())
        self.write.assert_not_called()

    def test_sensitive_unreadable_and_other_window_fields_declined_before_writing(self):
        for changes in (dict(Subrole='AXSecureTextField'), dict(ProtectedContent=True),
                        dict(PlaceholderValue='Credit Card'), dict(Description='Ｐａｓｓｗｏｒｄ'),
                        dict(Identifier='api_key'), dict(Title='One-time code'), dict(Value=None),
                        dict(Window=Node()), dict(Enabled=False), dict(Hidden=True)):
            with self.subTest(changes=changes), patch.dict(vars(self.field), changes):
                self.assertIsNone(effects.field_stamp(self.q, self.app, self.win))
                self.assertTrue(self.type())
        self.write.assert_not_called()

    def test_stale_review_and_focus_movement_block_writes(self):
        stamp = effects.field_stamp(self.q, self.app, self.win)
        for changes in (dict(Value='🙂 other!'), dict(SelectedTextRange=(0, 0))):
            with patch.dict(vars(self.field), changes):
                self.assertTrue(self.type(expected=stamp))
        self.app.FocusedUIElement = Node(**vars(self.field))
        self.assertTrue(self.type(expected=stamp))
        self.write.assert_not_called()

    def test_selection_changes_during_preflight_cancel_the_write(self):
        def guard():
            if self.guard.call_count == 2:
                self.field.SelectedTextRange = (0, 0)
            return True
        self.guard.side_effect = guard
        self.assertTrue(self.type())
        self.write.assert_not_called()

    def test_identical_replacement_requires_caret_evidence(self):
        self.assertTrue(self.type('hello'))
        self.write.side_effect = lambda *_: setattr(self.field, 'SelectedTextRange', (8, 0))
        self.assertIsNone(self.type('hello'))

    def test_no_blind_replay_or_text_leak_after_partial_write(self):
        def write(field, key, text):
            field.Value = text  # Surrounding text was lost.
            return 0
        self.write.side_effect = write
        error = self.type('private payload')
        self.assertTrue(error)
        self.assertNotIn('private payload', error)
        self.assertNotIn('hello', error)
        self.write.assert_called_once()

    def test_readback_must_belong_to_same_field_even_when_text_matches(self):
        def write(field, key, text):
            field.Value = '🙂 ' + text + '!'
            self.app.FocusedUIElement = Node(**vars(field))
            return 0
        self.write.side_effect = write
        self.assertTrue(self.type())
        self.write.assert_called_once()

    def test_interrupt_during_readback_prevents_success(self):
        def attr(node, key):
            if self.write.called and node is self.field and key == 'Value':
                self.stop.return_value = True
                return '🙂 test!'
            return getattr(node, key, None)
        self.q.attr = attr
        self.assertIn('Stopped', self.type())
        self.write.assert_called_once()

    def test_guard_prevents_post_to_stale_window(self):
        self.guard.side_effect = [True, False]
        self.assertTrue(self.type())
        self.write.assert_not_called()

    def click(self, node):
        return effects.click(self.q, self.app, node, self.stop, self.guard, self.press)

    def test_unrelated_change_accepted_press_and_focus_loss_are_not_success(self):
        node = Node(Role='AXCheckBox', Title='Check', Value=False)
        def unrelated():
            self.win.Title = 'Changed'
            node.Title = 'Different label'
            return 0
        self.press.side_effect = unrelated
        self.assertIn('no change verified', self.click(node))
        self.press.assert_called_once()
        def lost_focus():
            node.Value = True
            self.guard.return_value = False
            return 0
        self.press.side_effect = lost_focus
        self.assertTrue(self.click(node))

    def test_expected_control_change_or_target_field_focus(self):
        button = Node(Role='AXButton', Title='Show Details')
        self.press.side_effect = lambda: setattr(button, 'Title', 'Hide Details')
        self.assertIsNone(self.click(button))
        checkbox = Node(Role='AXCheckBox', Value=0)
        self.press.side_effect = lambda: setattr(checkbox, 'Value', 1)
        self.assertIsNone(self.click(checkbox))
        self.app.FocusedUIElement = None
        self.press.side_effect = lambda: setattr(self.app, 'FocusedUIElement', self.field)
        self.assertIsNone(self.click(self.field))

    def test_delayed_effect_polls_reads_only(self):
        check = Node(Role='AXCheckBox', Value=0)
        with patch.object(effects, '_VERIFY_TIMEOUT', 1), patch.object(
                effects.time, 'sleep', side_effect=lambda _: setattr(check, 'Value', 1)):
            self.assertIsNone(self.click(check))
        self.press.assert_called_once()

    def scroll(self):
        return effects.scroll(self.q, self.win, 'down', self.stop, self.guard)

    def test_scroll_checks_visible_display_and_expected_direction(self):
        bar = self.win.VerticalScrollBar = Node(Value=.4)
        self.q.on_display.return_value = False
        self.assertTrue(self.scroll())
        self.write.assert_not_called()
        self.q.on_display.return_value = True
        self.write.side_effect = lambda *args: setattr(bar, 'Value', .2)
        self.assertTrue(self.scroll())
        self.write.side_effect = lambda node, key, pos: setattr(node, 'Value', pos)
        self.assertIsNone(self.scroll())
        self.assertEqual(self.write.call_count, 2)

    def test_horizontal_scroll_changes_only_requested_axis(self):
        self.win.VerticalScrollBar = Node(Value=.3)
        self.win.HorizontalScrollBar = Node(Value=.5)
        self.write.side_effect = lambda node, key, pos: setattr(node, 'Value', pos)
        for direction, expected in [('right',.7),('left',.5)]:
            self.assertIsNone(effects.scroll(self.q, self.win, direction, self.stop, self.guard))
            self.assertAlmostEqual(self.win.HorizontalScrollBar.Value,expected)
            self.assertEqual(self.win.VerticalScrollBar.Value,.3)

    def test_scroll_requires_unique_target_and_same_bar_after_dispatch(self):
        bar = self.win.VerticalScrollBar = Node(Value=.4)
        self.win.Children = [Node(VerticalScrollBar=Node(Value=.4))]
        self.assertTrue(self.scroll())
        self.write.assert_not_called()
        self.win.Children = []
        def replace(node, key, pos):
            bar.Value = pos
            self.win.VerticalScrollBar = Node(Value=pos)
        self.write.side_effect = replace
        self.assertTrue(self.scroll())
        self.write.assert_called_once()

    def menu(self, action):
        groups, labels = menu_actions.MENU[action]
        self.item = Node(Role='AXMenuItem', Title=labels[0], Enabled=True)
        self.app.MenuBar = Node(Children=[Node(Title=groups[0], Children=[self.item])])
        return menu_actions.perform(73, self.win, action, self.stop)

    def test_menu_requires_own_effect_and_same_focus(self):
        self.press.side_effect = lambda *_: setattr(self.win, 'Title', 'Something else')
        self.assertIn('no change verified', self.menu('show sidebar'))
        self.press.assert_called_once()
        def change(item, operation):
            item.Title = 'Hide Sidebar'
            self.app.FocusedWindow = Node()
        self.press.side_effect = change
        self.assertTrue(self.menu('show sidebar'))
        self.app.FocusedWindow = self.win
        self.press.side_effect = lambda item, op: setattr(item, 'Title', 'Hide Sidebar')
        self.assertIsNone(self.menu('show sidebar'))

    def test_menu_does_not_dispatch_an_unobservable_action(self):
        self.assertIn('No menu action taken', self.menu('zoom in'))
        self.press.assert_not_called()

    def test_new_window_needs_a_new_identity_and_focus(self):
        existing = Node()
        self.app.Windows.append(existing)
        self.press.side_effect = lambda *_: setattr(self.app, 'FocusedWindow', existing)
        self.assertTrue(self.menu('new window'))
        self.app.FocusedWindow = self.win
        def create(*_):
            self.app.FocusedWindow = Node()
            self.app.Windows.append(self.app.FocusedWindow)
        self.press.side_effect = create
        self.assertIsNone(self.menu('new window'))

    def test_menu_select_all_verifies_the_entire_utf16_range(self):
        self.press.side_effect = lambda *_: setattr(self.field, 'SelectedTextRange', (0, 8))
        self.assertTrue(self.menu('select all'))
        self.press.side_effect = lambda *_: setattr(self.field, 'SelectedTextRange', (0, 9))
        self.assertIsNone(self.menu('select all'))

    def test_copy_uses_revision_without_reading_clipboard_contents(self):
        board = Node(changeCount=Mock(side_effect=[2, 2, 2, 3]))
        self.q.kit = Node(NSPasteboard=Node(generalPasteboard=lambda: board))
        self.assertTrue(self.menu('copy'))
        self.assertIsNone(self.menu('copy'))

    def test_cannot_copy_from_protected_fields(self):
        self.field.Subrole = 'AXSecureTextField'
        self.assertTrue(self.menu('copy'))
        self.press.assert_not_called()

    def test_tab_change_and_numeric_toolbar_values_are_directional(self):
        tabs = [Node(), Node(), Node()]
        group = Node(Role='AXTabGroup', Tabs=tabs, Value=tabs[0])
        zoom = Node(Role='AXPopUpButton', Title='Zoom', Value='100%')
        page = Node(Role='AXTextField', Title='Page', Value='7 of 10')
        self.win.Children = [group, Node(Role='AXToolbar', Children=[zoom, page])]
        self.press.side_effect = lambda *_: setattr(group, 'Value', tabs[2])
        self.assertTrue(self.menu('next tab'))
        self.press.side_effect = lambda *_: setattr(group, 'Value', tabs[0])
        self.assertIsNone(self.menu('next tab'))
        self.press.side_effect = lambda *_: setattr(zoom, 'Value', '80%')
        self.assertTrue(self.menu('zoom in'))
        self.press.side_effect = lambda *_: setattr(page, 'Value', '8 of 10')
        self.assertIsNone(self.menu('next page'))
