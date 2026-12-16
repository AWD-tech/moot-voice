"""Stable, one-based spoken shortcuts. All entries use the ordinary plan grammar."""
from functools import lru_cache
from itertools import combinations, product


# Public numbers are bookmarks. Append new families at the end of _rows().
APPS = (
    'ChatGPT', 'Safari', 'Notes', 'Mail', 'Preview', 'Finder', 'Messages',
    'Calendar', 'Reminders', 'TextEdit', 'Google Chrome', 'Books', 'Dictionary',
    'Music', 'Photos', 'QuickTime Player', 'System Settings', 'Calculator',
    'Xcode', 'Terminal', 'Visual Studio Code', 'Pages', 'Numbers', 'Keynote',
    'Podcasts',
)
SCROLL = (
    'ChatGPT', 'Safari', 'Preview', 'TextEdit', 'Google Chrome', 'Notes',
    'Mail', 'Finder', 'Books', 'Pages', 'Visual Studio Code', 'Xcode',
)
_PUT_AWAY = ('minimize it', 'hide it')
_SCROLL = ('scroll down', 'scroll up')
_FIND = ('find', 'find next', 'find previous')
_ZOOM = ('zoom in', 'zoom out', 'actual size')
_TABS = ('new tab', 'next tab', 'previous tab')
_PANES = ('show sidebar', 'hide sidebar')
_HISTORY = ('back', 'forward')
_VIEWS = ('day view', 'week view', 'month view', 'year view')

# Menus are contextual. For example, Find Next requires an existing search.
# A command names a supported intent, never a coordinate or an arbitrary key.
MENUS = {
    'Safari': _FIND + _ZOOM + _TABS + _PANES + _HISTORY + ('new window', 'reader view'),
    'Google Chrome': _FIND + _ZOOM + _TABS + _HISTORY + ('new window',),
    'Preview': _FIND + _ZOOM + ('next page', 'previous page', 'first page',
                                'last page', 'table of contents', 'thumbnails', 'show inspector'),
    'Books': ('find', 'next page', 'previous page', 'table of contents'),
    'Dictionary': _HISTORY + ('new window', 'new tab', 'zoom in', 'zoom out'),
    'TextEdit': _FIND + ('show fonts', 'show colors', 'select all'),
    'Pages': _FIND + _ZOOM + ('show fonts', 'show colors', 'table of contents'),
    'Numbers': _FIND + _ZOOM + ('show fonts', 'show colors'),
    'Keynote': _FIND + _ZOOM + ('show fonts', 'show colors'),
    'Notes': _FIND + _PANES + ('show fonts', 'show colors'),
    'Finder': _TABS + _PANES + _HISTORY + ('new window', 'find', 'show info'),
    'Mail': _FIND + ('search',),
    'Messages': ('find',),
    'Calendar': _VIEWS + ('today', 'next', 'previous'),
    'Reminders': ('search', 'show info'),
    'Photos': ('zoom in', 'zoom out', 'show info', 'search'),
    'Music': ('play', 'pause', 'next track', 'previous track', 'search'),
    'Podcasts': ('play', 'pause', 'search'),
    'QuickTime Player': ('play', 'pause', 'actual size'),
    'Xcode': _FIND + _TABS + _HISTORY,
    'Terminal': _FIND + _TABS + ('new window', 'show inspector'),
    'Visual Studio Code': _FIND + _ZOOM + ('new window',),
}


def _switch(app):
    return 'switch to ' + app


def _menu(action):
    return 'menu ' + action


def _rows():
    for app in APPS:
        for change in _PUT_AWAY:
            yield 'Manage windows', _switch(app), change
        for change in _PUT_AWAY:
            yield 'Restore windows', _switch(app), change, 'bring it back'

    for app, actions in MENUS.items():
        for action in actions:
            yield 'Use app menus', _switch(app), _menu(action)

    for view, date in product(_VIEWS, ('today', 'next', 'previous')):
        yield 'Plan a schedule', _switch('Calendar'), _menu(view), _menu(date)

    for app in ('Safari', 'Google Chrome'):
        for move, action in product(_HISTORY + _TABS[1:], _ZOOM + ('find',)):
            yield 'Browse the web', _switch(app), _menu(move), _menu(action)
    for page, action in product(('first page', 'last page', 'next page', 'previous page'),
                                _ZOOM + ('find', 'thumbnails')):
        yield 'Read PDFs', _switch('Preview'), _menu(page), _menu(action)
    for app, action in product(('Pages', 'Numbers', 'Keynote', 'TextEdit', 'Notes'),
                               ('show fonts', 'show colors')):
        yield 'Format a selection', _switch(app), _menu('select all'), _menu(action)
    for app in ('Xcode', 'Terminal'):
        for tab, action in product(_TABS[1:], _FIND):
            yield 'Navigate code and logs', _switch(app), _menu(tab), _menu(action)
    for app, action, dest in product(('Music', 'Podcasts', 'QuickTime Player'),
                                      ('play', 'pause'), APPS):
        if app != dest:
            yield 'Control playback', _switch(app), _menu(action), _switch(dest)

    # Never paste or send. The selection is copied by the app's own Copy menu.
    for source, dest in product(SCROLL, ('Notes', 'Pages', 'TextEdit', 'Mail', 'Messages',
                                         'ChatGPT', 'Numbers', 'Keynote')):
        if source != dest:
            yield 'Collect references', _switch(source), _menu('copy'), _switch(dest)
    for a, b in combinations(('Safari', 'Google Chrome', 'Preview', 'Pages',
                               'Numbers', 'Keynote', 'Visual Studio Code'), 2):
        for zoom in _ZOOM:
            yield 'Match reading sizes', _switch(a), _menu(zoom), _switch(b), _menu(zoom)

    for app, direction in product(SCROLL, _SCROLL):
        yield 'Move through a document', _switch(app), direction
        for change in _PUT_AWAY:
            yield 'Save a reading position', _switch(app), direction, change
    for a, b in product(SCROLL, repeat=2):
        if a == b:
            continue
        for first, second in product(_SCROLL, repeat=2):
            yield 'Compare documents', _switch(a), first, _switch(b), second

    for a, b in combinations(APPS, 2):
        for first, second in product(_PUT_AWAY, repeat=2):
            yield 'Clear two apps', _switch(a), first, _switch(b), second

    for source, dest in product(APPS, repeat=2):
        if source == dest:
            continue
        start, finish = _switch(source), _switch(dest)
        for change in _PUT_AWAY:
            yield 'Change tasks', start, change, finish
            if dest in SCROLL:
                for direction in _SCROLL:
                    yield 'Resume reading', start, change, finish, direction
            if source in SCROLL:
                for direction in _SCROLL:
                    yield 'Pause reading', start, direction, change, finish
            for action in MENUS.get(dest, ()):
                yield 'Change tasks and use a menu', start, change, finish, _menu(action)


@lru_cache(maxsize=1)
def catalog():
    """Immutable (category, command) pairs, generated once in a fixed order."""
    return tuple((category, ' then '.join(actions)) for category, *actions in _rows())


COUNT = len(catalog())


def sequence(number: int) -> str:
    if type(number) is not int or not 1 <= number <= COUNT:
        raise ValueError(f'Choose a sequence from 1 to {COUNT}.')
    return catalog()[number - 1][1]
