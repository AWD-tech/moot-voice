"""Exercise the catalog without opening apps or sending events to a real Mac."""
from contextlib import nullcontext
import hashlib
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

import menu_actions
import sequences
import steps


class _Window:
    Minimized = False

    def __init__(self):
        self.VerticalScrollBar = Obj(Value=.5)


class _App:
    hidden = False

    def __init__(self, name):
        self.name = name
        self.FocusedWindow = _Window()
        self.Windows = [self.FocusedWindow]

    def localizedName(self):
        return self.name

    def isHidden(self):
        return self.hidden


class _Reference:
    def __init__(self, desktop):
        self.desktop = desktop

    def identify(self):
        self.pid = self.desktop.front()
        self.owner = self.desktop.apps[self.pid]
        self.window = self.owner.FocusedWindow
        return {'ref': self.window}

    def act(self, request, _stop):
        assert self.window is request['ref']
        action = request['verb']
        if action == 'restore':
            assert self.window.Minimized or self.owner.hidden
            self.window.Minimized = self.owner.hidden = False
            self.desktop.pid = self.pid
            self.desktop.trace.append((action, self.owner.name))
            return 'Restored.'
        assert self.desktop.front() == self.pid and self.owner.FocusedWindow is self.window
        if action == 'verify':
            return 'ready'
        assert action in ('hide', 'minimize')
        self.desktop.trace.append((action, self.owner.name))
        self.desktop.pid = 0
        if action == 'hide':
            self.owner.hidden = True
            return 'Hidden.'
        self.window.Minimized = True
        return 'Minimized.'


class _Desktop:
    """Emulate just the native boundary, leaving plan, execute and _Mac intact."""
    objc = Obj(autorelease_pool=nullcontext)
    os = Obj(getpid=lambda: -1, getppid=lambda: -2)
    q = Obj(kCGEventSourceStateHIDSystemState=0, kCGEventKeyDown=0,
            CGEventSourceCounterForEventType=lambda *_: 0)
    ready = staticmethod(lambda prompt: True)
    norm = staticmethod(str.casefold)
    attr = staticmethod(lambda item, key: getattr(item, key, None))

    def __init__(self):
        self.pid = 0
        self.apps = {}
        self.trace = []
        self.kit = Obj(NSRunningApplication=Obj(
            runningApplicationWithProcessIdentifier_=self.apps.get))
        self.ax = Obj(AXUIElementCreateApplication=self.apps.get,
                      AXUIElementSetMessagingTimeout=lambda *_: None,
                      AXUIElementSetAttributeValue=self.write,
                      AXUIElementPerformAction=self.press)

    def WindowReference(self):
        return _Reference(self)

    def front(self):
        return self.pid

    def perform(self, command, stop):
        assert command.startswith('switch to ') and not stop.is_set()
        name = command.removeprefix('switch to ')
        self.pid = sequences.APPS.index(name) + 1
        app = self.apps.setdefault(self.pid, _App(name))
        actions = set(sequences.MENUS.get(name, ()))
        if name in sequences.SCROLL:
            actions.add('copy')
        if name in ('Pages', 'Numbers', 'Keynote', 'Notes'):
            actions.add('select all')
        items = []
        for action in actions:
            groups, labels = menu_actions.MENU[action]
            item = Obj(Title=labels[0], Role='AXMenuItem', Enabled=True, action=action)
            items.append(Obj(Title=groups[0], Children=[Obj(Role='AXMenu', Children=[item])]))
        app.MenuBar = Obj(Children=items)
        self.trace.append(('switch to', name))
        return 'Focused ' + name + '.'

    def press(self, item, operation):
        app = self.apps[self.pid]
        assert operation == 'AXPress' and item.Enabled
        if item.action == 'new window':
            app.FocusedWindow = _Window()
            app.Windows = app.Windows + [app.FocusedWindow]
        self.trace.append(('menu', app.name, item.action))
        return 0

    def write(self, bar, key, value):
        app = self.apps[self.pid]
        assert app.name in sequences.SCROLL
        assert key == 'AXValue' and bar is app.FocusedWindow.VerticalScrollBar
        self.trace.append(('scroll', app.name, 'down' if value > bar.Value else 'up'))
        bar.Value = value
        return 0


class CatalogTest(unittest.TestCase):
    def test_bookmarks(self):
        for value in (-1, 0, 1.0, '1', True, None, sequences.COUNT+1):
            with self.assertRaises(ValueError):
                sequences.sequence(value)
        # Don't move existing spoken bookmarks when adding new families.
        self.assertGreaterEqual(sequences.COUNT, 13138)
        original = '\n'.join(sequences.sequence(i) for i in range(1, 13139))
        self.assertEqual(hashlib.sha256(original.encode()).hexdigest(),
                         '03238f0e5f7537d31401682524425bae4bed1247f6cb974f4416abbccdbb5505')

    def test_all_plans_and_effects(self):
        effects = set()
        for number in range(1, sequences.COUNT + 1):
            command = sequences.sequence(number)
            self.assertTrue(steps.looks_like_plan(command), command)
            plan = steps.plan(command)
            self.assertTrue(plan, command)
            mac = _Desktop()
            progress = []
            with patch.dict(sys.modules, quick=mac):
                result = steps.execute(plan, lambda: False, progress.append)
            self.assertEqual(len(progress), len(plan), (number, command, result))
            self.assertEqual(len(mac.trace), len(plan), (number, command, result))
            status = 'Sent' if ' then menu ' in command else 'Verified'
            self.assertEqual(result, f'{status} all {len(plan)} steps.', (number, command, result))
            effects.add(tuple(mac.trace))
        self.assertEqual(len(effects), sequences.COUNT)
