"""Exercise the catalog without opening apps or sending events to a real Mac."""
from contextlib import nullcontext
import hashlib
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

import app_names
import menu_actions
import sequences
import steps


# These intents remain valid bookmarks. Without a track/date indicator
# their effects cannot be observed, so the worker must stop before AXPress.
UNOBSERVABLE = {'next track','previous track','today','next','previous'}


class _Window:
    Minimized = False

    def __init__(self):
        self.VerticalScrollBar = Obj(Value=.5)
        self.Document = 'about:source'
        self.zoom = Obj(Role='AXTextField',Title='Zoom',Value='80%')
        self.page = Obj(Role='AXTextField',Title='Page',Value='3 of 10')
        tabs = [Obj(Role='AXRadioButton',Title=str(i)) for i in range(3)]
        self.group = Obj(Role='AXTabGroup', Tabs=tabs, Value=tabs[1])
        self.Children = [self.group, Obj(Role='AXToolbar',Children=[self.zoom,self.page])]


class _App:
    hidden = False

    def __init__(self, name, pid):
        self.pid = pid
        self.name = name
        self.FocusedWindow = _Window()
        self.Windows = [self.FocusedWindow]
        self.FocusedUIElement = Obj(Role='AXTextField',Window=self.FocusedWindow,
                                    Value='cat cat cat',SelectedTextRange=(4,3))

    def localizedName(self):
        return self.name

    def processIdentifier(self):
        return self.pid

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
    input_stamp = staticmethod(lambda: (0,0,0))
    context = staticmethod(lambda win: ((0,0,100,100),win.Document,None))
    point = staticmethod(lambda area:(25,25) if isinstance(area,_Window) else None)
    on_display = staticmethod(lambda win,p:isinstance(win,_Window) and p == (25,25))
    hit = staticmethod(lambda area,p: isinstance(area,_Window) and p == (25,25))
    ready = staticmethod(lambda prompt: True)
    norm = staticmethod(str.casefold)
    attr = staticmethod(lambda item, key: getattr(item, key, None))

    def __init__(self):
        self.pid = 0
        self.apps = {}
        self.trace = []
        self.copies = 0
        self.pasteboard = Obj(changeCount=lambda:self.copies)
        self.kit = Obj(NSRunningApplication=Obj(
            runningApplicationWithProcessIdentifier_=self.apps.get),
            NSPasteboard=Obj(generalPasteboard=lambda:self.pasteboard))
        self.ax = Obj(AXUIElementCreateApplication=self.apps.get,
                      AXUIElementSetMessagingTimeout=lambda *_: None,
                      AXValueGetValue=lambda value,*_:(True,value),kAXValueCFRangeType=1,
                      AXUIElementSetAttributeValue=self.write,
                      AXUIElementPerformAction=self.press)

    def WindowReference(self):
        return _Reference(self)

    def front(self):
        return self.pid

    def running_apps(self, name):
        return app_names.matches(name, self.apps.values(), lambda app: [app.localizedName()])

    def perform(self, command, stop):
        assert command.startswith('switch to ') and not stop.is_set()
        name = command.removeprefix('switch to ')
        self.pid = sequences.APPS.index(name) + 1
        app = self.apps.setdefault(self.pid, _App(name, self.pid))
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
        action = item.action
        win = app.FocusedWindow
        field = app.FocusedUIElement
        if action == 'new window':
            app.FocusedWindow = _Window()
            app.Windows = app.Windows + [app.FocusedWindow]
        elif action in ('find','search'):
            app.FocusedUIElement = Obj(Role='AXTextField',Subrole='AXSearchField',Window=win)
        elif action in ('find previous','find next','select all'):
            field.SelectedTextRange = {'find previous':(0,3),'find next':(8,3),
                                       'select all':(0,len(field.Value))}[action]
        elif action == 'copy':
            self.copies += 1
        elif action in ('zoom in','zoom out','actual size'):
            win.zoom.Value = {'zoom in':'90%','zoom out':'70%','actual size':'100%'}[action]
        elif action.endswith(' page'):
            number = {'first page':1,'last page':10,'previous page':2,'next page':4}[action]
            win.page.Value = f'{number} of 10'
        elif action in ('back','forward'):
            win.Document = 'about:' + action
        elif action in ('new tab','next tab','previous tab'):
            tabs = win.group.Tabs
            if action == 'new tab':
                tabs = tabs + [Obj(Role='AXRadioButton',Title='New')]
                win.group.Tabs = tabs
            win.group.Value = tabs[{'new tab':-1,'next tab':2,'previous tab':0}[action]]
        elif action == 'reader view':
            item.Title = 'Hide Reader'
        elif action.endswith(' view') or action in ('table of contents','thumbnails'):
            item.MenuItemMarkChar = '✓'
        elif action.startswith('show '):
            item.Title = 'hide ' + action[5:]
        else:
            item.Title = {'play':'pause','pause':'play','hide sidebar':'show sidebar'}[action]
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
        blocked = set()
        for number in range(1, sequences.COUNT + 1):
            command = sequences.sequence(number)
            self.assertTrue(steps.looks_like_plan(command), command)
            plan = steps.plan(command)
            self.assertTrue(plan, command)
            mac = _Desktop()
            progress = []
            with patch.dict(sys.modules, quick=mac):
                result = steps.execute(plan, lambda: False, progress.append)
            first = next((i for i,step in enumerate(plan)
                          if step.startswith('menu ') and step[5:] in UNOBSERVABLE), None)
            if first is not None:
                self.assertIn('Cannot verify '+plan[first][5:]+' here.',result,(number, command, result))
                self.assertEqual(len(progress),first+1)
                self.assertEqual(len(mac.trace),first)
                blocked.add(tuple(plan))
                continue
            self.assertEqual(len(progress), len(plan), (number, command, result))
            self.assertEqual(len(mac.trace), len(plan), (number, command, result))
            self.assertEqual(result, f'Verified all {len(plan)} steps.', (number, command, result))
            effects.add(tuple(mac.trace))
        self.assertEqual(len(effects) + len(blocked), sequences.COUNT)
