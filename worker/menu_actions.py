"""English macOS menu actions. Never synthesize shortcuts in an unknown context."""
import re
import time

import effects

# Match exact accessible menu titles within known top-level menus. Never search
# file history, Services, bookmarks, window titles, or user-defined menu trees.
_GROUPS = {
    'edit': {
        'find': ('find', 'find in page', 'find in document'),
        'find next': ('find next',), 'find previous': ('find previous',),
        'search': ('search', 'search mail'),
        'select all': ('select all',), 'copy': ('copy',),
    },
    'view window format tools file': {
        'zoom in': ('zoom in', 'increase zoom'), 'zoom out': ('zoom out', 'decrease zoom'),
        'actual size': ('actual size', 'reset zoom', '100%'),
        'show sidebar': ('show sidebar',), 'hide sidebar': ('hide sidebar',),
        'reader view': ('show reader', 'show reader view', 'enter reader view'),
        'show fonts': ('show fonts', 'fonts'), 'show colors': ('show colors', 'show colours'),
        'show inspector': ('show inspector','inspector'), 'show info': ('show info','get info'),
        'table of contents': ('table of contents',), 'thumbnails': ('thumbnails',),
        'day view': ('day','day view','by day'), 'week view': ('week','week view','by week'),
        'month view': ('month','month view','by month'), 'year view': ('year','year view','by year'),
    },
    'file': {'new window': ('new window',), 'new tab': ('new tab',)},
    'window tab view': {
        'next tab': ('show next tab','next tab','select next tab'),
        'previous tab': ('show previous tab','previous tab','select previous tab'),
    },
    'go history view navigate': {
        'next page': ('next page',), 'previous page': ('previous page',),
        'first page': ('first page',), 'last page': ('last page',),
        'back': ('back','go back'), 'forward': ('forward','go forward'),
        'today': ('today','go to today'), 'next': ('next',), 'previous': ('previous',),
    },
    'controls playback': {
        'next track': ('next track','next'),
        'previous track': ('previous track','previous'),
        'play': ('play','resume'), 'pause': ('pause',),
    },
}
MENU = {key:(groups.split(),labels) for groups,items in _GROUPS.items() for key,labels in items.items()}
_ALIASES = {'reset zoom':'actual size','larger':'zoom in','smaller':'zoom out',
            'make it bigger':'zoom in','make it smaller':'zoom out',
            'go back':'back','go forward':'forward',
            'copy that':'copy','select everything':'select all','show reader':'reader view',
            'play music':'play','pause music':'pause','skip track':'next track',
            'find on page':'find','find in page':'find','search this page':'find'}


def canonical(name):
    word = ' '.join(str(name).casefold().strip(' .!?').split())
    word = re.sub(r'^(?:menu |go to |switch to |open (?:a |the )?|create (?:a )?)','',word)
    word = re.sub(r'^(show|hide) the ',r'\1 ',word)
    word = _ALIASES.get(word.removeprefix('the '),word.removeprefix('the '))
    return word if word in MENU else None


def _label(title):
    return ' '.join(str(title or '').casefold().rstrip('.…').split())


def _lookup(q, bar, action, stop):
    groups, labels = MENU[action]
    end = time.monotonic()+1.2
    found = []
    for top in q.attr(bar,'Children') or []:
        if _label(q.attr(top,'Title')) not in groups:continue
        todo = list(q.attr(top,'Children') or [])
        while todo:
            if stop() or time.monotonic()>end:
                return []
            item = todo.pop()
            role = q.attr(item,'Role')
            if role=='AXMenu':
                todo.extend(q.attr(item,'Children') or [])
            elif role=='AXMenuItem':
                title = _label(q.attr(item,'Title'))
                if q.attr(item,'Enabled')!=True or q.attr(item,'Hidden'):continue
                if title in labels and not q.attr(item,'Children'):
                    found.append(item)
                elif title in ('find','zoom','font','sidebar','go to','tabs'):
                    todo.extend(q.attr(item,'Children') or [])
    return [] if stop() or time.monotonic() > end else found


_INVERSE = {
    'show sidebar': ('hide sidebar',), 'hide sidebar': ('show sidebar',),
    'reader view': ('hide reader', 'hide reader view', 'exit reader view'),
    'show fonts': ('hide fonts',), 'show colors': ('hide colors', 'hide colours'),
    'show inspector': ('hide inspector',), 'show info': ('hide info',),
    'play': ('pause',), 'pause': ('play', 'resume'),
}
_CHECKED = {'table of contents', 'thumbnails', 'day view', 'week view', 'month view', 'year view'}


def _tab_probe(q, window, action):
    groups = [c for c in q.attr(window, 'Children') or [] if q.attr(c, 'Role') == 'AXTabGroup']
    if len(groups) != 1:
        return None
    group = groups[0]
    tabs = list(q.attr(group, 'Tabs') or [])
    current = q.attr(group, 'Value')
    if current not in tabs:
        return None
    if action == 'new tab':
        def created():
            after = list(q.attr(group, 'Tabs') or [])
            added = [t for t in after if t not in tabs]
            return (len(after) == len(tabs) + 1 and len(added) == 1 and
                    q.attr(group, 'Value') == added[0])
        return created
    if len(tabs) < 2:
        return None
    delta = 1 if action == 'next tab' else -1
    target = tabs[(tabs.index(current) + delta) % len(tabs)]
    return lambda: (list(q.attr(group, 'Tabs') or []) == tabs and q.attr(group, 'Value') == target)


def _toolbar_probe(q, window, action):
    zoom = action in ('zoom in', 'zoom out', 'actual size')
    title = 'zoom' if zoom else 'page'
    controls = []
    for toolbar in q.attr(window, 'Children') or []:
        if q.attr(toolbar, 'Role') != 'AXToolbar' or q.attr(toolbar, 'Hidden'):
            continue
        for child in q.attr(toolbar, 'Children') or []:
            if (q.attr(child, 'Role') in ('AXTextField', 'AXPopUpButton', 'AXComboBox') and
                    _label(q.attr(child, 'Title') or q.attr(child, 'Description')) == title and
                    q.attr(child, 'Subrole') != 'AXSecureTextField' and
                    not q.attr(child, 'ProtectedContent') and not q.attr(child, 'Hidden')):
                controls.append(child)
    if len(controls) != 1:
        return None

    def read():
        value = str(q.attr(controls[0], 'Value') or '').strip()
        if zoom:
            match = re.fullmatch(r'(\d{1,4})\s*%', value)
            if match:
                return int(match[1]), None
        else:
            match = re.fullmatch(r'(\d+)\s*(?:of|/)\s*(\d+)', value)
            if match and 1 <= int(match[1]) <= int(match[2]):
                return int(match[1]), int(match[2])

    before = read()
    if before is None:
        return None
    start, total = before

    def changed():
        after = read()
        if not after or after[1] != total or after == before:
            return False
        if action == 'zoom in':
            return after[0] > start
        if action == 'zoom out':
            return after[0] < start
        return after[0] == {'actual size': 100, 'first page': 1, 'last page': total,
                            'next page': start + 1, 'previous page': start - 1}[action]
    return changed


def _probe(q, app, window, item, action):
    """Capture the baseline before AXPress. Missing evidence blocks dispatch."""
    def focus():
        return q.attr(app, 'FocusedUIElement')

    if action == 'new window':
        before = list(q.attr(app, 'Windows') or [])
        if window not in before:
            return None

        def created():
            windows = list(q.attr(app, 'Windows') or [])
            added = [w for w in windows if w not in before]
            return (len(windows) == len(before) + 1 and len(added) == 1 and
                    q.attr(app, 'FocusedWindow') == added[0] and not q.attr(added[0], 'Minimized'))
        return created

    if action in ('find', 'search'):
        previous = focus()

        def searching():
            field = focus()
            return (field is not None and field != previous and effects.ordinary_field(q, field, window)
                    and (q.attr(field, 'Subrole') == 'AXSearchField' or any(
                        re.search(r'\b(find|search)\b', _label(q.attr(field, key)))
                        for key in ('Title', 'Description', 'PlaceholderValue'))))
        return searching

    if action == 'copy':
        # Observe the pasteboard revision only. Never read or restore its contents.
        field = focus()
        if (not field or q.attr(field, 'Window') != window or q.attr(field, 'ProtectedContent') or
                q.attr(field, 'Subrole') == 'AXSecureTextField'):
            return None
        if q.attr(field, 'Role') in ('AXTextField', 'AXTextArea', 'AXComboBox'):
            if not effects.ordinary_field(q, field, window):
                return None
            selected = effects.selection(q, field)
            if not selected or not selected[1]:
                return None
        board = q.kit.NSPasteboard.generalPasteboard()
        count = board.changeCount()
        return lambda: focus() == field and board.changeCount() > count

    if action in ('find next', 'find previous', 'select all'):
        field = focus()
        if not effects.ordinary_field(q, field, window):
            return None
        before = effects.selection(q, field)
        if before is None:
            return None

        def selected():
            if focus() != field or not effects.ordinary_field(q, field, window):
                return False
            current = effects.selection(q, field)
            if not current or current == before or current[1] == 0:
                return False
            if action == 'select all':
                value = q.attr(field, 'Value')
                return isinstance(value, str) and current == (0, len(value.encode('utf-16-le')) // 2)
            return True
        return selected

    if action in _INVERSE:
        return lambda: _label(q.attr(item, 'Title')) in _INVERSE[action]
    if action in _CHECKED and not q.attr(item, 'MenuItemMarkChar'):
        return lambda: bool(q.attr(item, 'MenuItemMarkChar'))
    if action in ('new tab', 'next tab', 'previous tab'):
        return _tab_probe(q, window, action)
    if action in ('back', 'forward'):
        doc = q.attr(window, 'Document')
        if isinstance(doc, str) and doc:
            def navigated():
                new = q.attr(window, 'Document')
                return isinstance(new, str) and bool(new) and new != doc
            return navigated
    if action in ('zoom in', 'zoom out', 'actual size', 'next page', 'previous page',
                  'first page', 'last page'):
        return _toolbar_probe(q, window, action)
    return None


def perform(pid, window, action, stop, *, before_dispatch=None):
    """Issue one approved menu action, then wait for its own observable effect."""
    import quick as q
    import steps
    if action not in MENU:
        return 'Unsupported menu action.'
    if stop():
        return 'Stopped.'
    app = q.ax.AXUIElementCreateApplication(pid)
    q.ax.AXUIElementSetMessagingTimeout(app, .2)

    def same():
        return (q.front() == pid and q.attr(app, 'FocusedWindow') == window and
                not q.attr(window, 'Minimized'))

    if not window or not same():
        return 'The active window changed.'
    field = q.attr(app, 'FocusedUIElement')
    if steps.protected_context(q,window,field):
        return 'Leave the protected prompt or field first.'
    matches = _lookup(q, q.attr(app, 'MenuBar'), action, stop)
    if stop():
        return 'Stopped.'
    if len(matches) != 1:
        return 'No unique available menu item for ' + action + '.'
    item = matches[0]
    def permitted():
        # A familiar visible title alone cannot authorize a repurposed
        # command or a destructive shortcut in an unfamiliar application.
        if (q.attr(item,'Role') != 'AXMenuItem' or q.attr(item,'Destructive') or
                q.attr(item,'ProtectedContent') or q.attr(item,'MenuItemCmdChar') in
                ('\r','\n','\x03','\x08','\x7f','↩','⌫','⌦')):
            return False
        for key in ('Description','Help','Identifier'):
            hint = q.attr(item,key)
            if hint and _label(hint) not in MENU[action][1] and steps._sensitive(hint):
                return False
        return not steps.protected_context(q,window,field)
    if not permitted():
        return 'Menu action unavailable in this context.'
    if not same() or q.attr(app, 'FocusedUIElement') != field:
        return 'The active window or focus changed.'
    observed = _probe(q, app, window, item, action)
    if observed is None:
        return 'Cannot verify ' + action + ' here. No menu action taken.'
    def unchanged():
        return (_label(q.attr(item, 'Title')) in MENU[action][1] and
                q.attr(item, 'Enabled') == True and not q.attr(item, 'Hidden') and not q.attr(item, 'Children') and
                q.attr(app, 'FocusedUIElement') == field and permitted() and same() and not stop())
    if not unchanged():
        return 'The menu or window changed.'
    if before_dispatch:
        before_dispatch()
        if _lookup(q, q.attr(app, 'MenuBar'), action, stop) != [item] or not unchanged():
            return 'The menu or window changed.'
    if q.ax.AXUIElementPerformAction(item, 'AXPress'):
        return 'The app did not confirm the menu action. Check before trying again.'
    guard = (lambda: q.front() == pid) if action == 'new window' else same
    return effects.verify(stop, guard, observed,
                          'Menu pressed, but no change verified. Check it before retrying.')
