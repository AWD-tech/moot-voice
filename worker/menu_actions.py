"""English macOS menu actions. Never synthesize shortcuts in an unknown context."""
import re
import time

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
    return found


def perform(pid,window,action,stop):
    """An accepted AXPress is a request. Do not claim the app changed content."""
    import quick as q
    if action not in MENU:return 'Unsupported menu action.'
    app = q.ax.AXUIElementCreateApplication(pid)
    q.ax.AXUIElementSetMessagingTimeout(app,.2)
    def same():
        return not stop() and q.front()==pid and (q.attr(app,'FocusedWindow') or q.attr(app,'MainWindow'))==window
    if not window or not same():return 'The active window changed.'
    matches = _lookup(q,q.attr(app,'MenuBar'),action,stop)
    if len(matches)!=1:return 'No unique available menu item for '+action+'.'
    item = matches[0]
    if (_label(q.attr(item,'Title')) not in MENU[action][1] or
            q.attr(item,'Enabled')!=True or q.attr(item,'Hidden') or not same()):
        return 'The menu or window changed.'
    if q.ax.AXUIElementPerformAction(item,'AXPress'):
        return 'The app declined that menu action.'
    return None
