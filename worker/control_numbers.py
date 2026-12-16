"""Disposable numbered AX controls. Overlay coordinates are never click targets."""
from collections import Counter, deque
from dataclasses import dataclass
import math
import re
import secrets
import time

import displays
import effects
import steps


_FIELDS = ('AXTextField','AXTextArea')
_BINARY = ('AXSwitch','AXCheckBox')
_ROLES = ('AXButton',)+_FIELDS+_BINARY
_PRIVATE = re.compile(r'@|https?://|\d{6,}|\b(?:secret|otp|cvv|passphrase|pin|credit card|api key)\b', re.I)
_CHANGED = 'The controls changed. Say “show numbers” again.'
_UNAVAILABLE = 'No safe, uniquely named controls are available here. This app may not expose its controls to Accessibility.'


@dataclass(frozen=True)
class Item:
    element: object
    role: str
    labels: tuple
    rect: tuple
    before: bool | None

    @property
    def center(self):
        x,y,w,h = self.rect
        return x+w/2,y+h/2

    def mark(self, number):
        x,y = self.center
        return dict(x=x,y=y,width=self.rect[2],height=self.rect[3],text=str(number))


def _name(q, item):
    return str(q.attr(item,'Title') or q.attr(item,'PlaceholderValue') or q.attr(item,'Description') or '')


def _inspect(q, win, item):
    role = q.attr(item,'Role')
    if role not in _ROLES or q.attr(item,'Window')!=win:
        return None
    if role in _FIELDS and not effects.ordinary_field(q,item,win):
        return None
    name = _name(q,item)
    if not q.norm(name) or len(name)>120:
        return None
    labels = steps.control_labels(q,item,name)
    if not labels or any(_PRIVATE.search(s) for s in labels):
        return None
    state = effects.switch_state(q,item) if role in _BINARY else None
    if role in _BINARY and state is None:
        return None
    rect = q.window_rect(item)
    if not rect or not all(map(math.isfinite,rect)) or min(rect[2:])<2:
        return None
    entry = Item(item,role,labels,rect,state)
    if q.on_display(win,entry.center) and q.hit(item,entry.center):
        return entry


def _controls(q, win, stop):
    """Fail on incomplete traversal. Later entries may duplicate earlier labels."""
    queue = deque([win])
    names = Counter()
    found = []
    deadline = time.monotonic()+1.2
    visited = 0
    while queue:
        visited += 1
        if visited>1000 or stop.is_set() or time.monotonic()>deadline:
            return None
        item = queue.popleft()
        role = q.attr(item,'Role')
        if not role:
            return None
        if (role in ('AXStaticText','AXImage','AXSecureTextField','AXSheet','AXDialog','AXAlert')
                or q.attr(item,'Hidden') or q.attr(item,'ProtectedContent')
                or q.attr(item,'Subrole') in ('AXSecureTextField','AXDialog','AXSystemDialog','AXAlert')):
            continue
        if role in _ROLES:
            names[q.norm(_name(q,item))] += 1
            entry = _inspect(q,win,item)
            if entry:
                found.append(entry)
            continue
        children = q.attr(item,'VisibleChildren')
        if children is None:
            children = q.attr(item,'Children')
        if children:
            if visited+len(queue)+len(children)>1000:
                return None
            queue.extend(children)
    if time.monotonic()>deadline or stop.is_set():
        return None
    unique = [entry for entry in found
              if names[q.norm(entry.labels[0] or entry.labels[2] or entry.labels[1])] == 1]
    unique.sort(key=lambda entry:(entry.center[1],entry.center[0]))
    return tuple(unique)


# Arbitrary titles can include a conversation, a password hint or a command.
# Only read common interface terms aloud. Never read a field value or AX help.
_SPEAKABLE = frozenset(
    "search|search field|filter|back|forward|next|previous|home|help|settings|preferences|"
    "options|more|more options|view|details|info|information|sidebar|show sidebar|hide sidebar|"
    "zoom in|zoom out|play|pause|stop|mute|volume|shuffle|repeat|refresh|reload|"
    "sort|list|grid|today|week|month|year|day|edit|find|find next|new tab|address bar|"
    "favorites|bookmarks|history|library|appearance|general|notifications".split("|"))


def _describe(number, entry):
    title, description, placeholder = entry.labels[:3]
    label = (title or placeholder or description).strip().casefold()
    role = {'AXButton':'button','AXCheckBox':'checkbox','AXSwitch':'switch',
            'AXTextField':'text field','AXTextArea':'text area'}[entry.role]
    name = label if label in _SPEAKABLE else role
    state = '' if entry.before is None else (', on' if entry.before else ', off')
    return f'{number}, {name}{state}.'


class NumberSession:
    def __init__(self):
        self.clear()

    def clear(self):
        self.token = self.origin = self.review = None
        self.deadline = 0
        self.page = 0
        self.items = ()

    def _end(self, op, message):
        self.clear()
        return {} if op=='validate' else dict(answer=message,verified=False)

    def handle(self,q,request,stop):
        op = request.get('op')
        if op=='show':
            self.clear()
        elif not self.token or self.token!=request.get('token'):
            # An obsolete timer or Hide must never dismiss a newer page.
            return {} if op=='validate' else dict(answer='Say “show numbers” first.',verified=False)
        elif op=='hide':
            return self._end(op,'Numbers hidden.')
        elif op not in ('click','next','validate','describe') or time.monotonic()>=self.deadline:
            return self._end(op,'Numbers expired. Say “show numbers” again.')

        if op=='click':
            stop = q.InputGuard(stop)
        if not q.ready(False):
            return self._end(op,'Allow Accessibility for Moot first.')
        pid = q.front()
        if pid<=0 or stop.is_set():
            return self._end(op,_CHANGED)
        app = q.ax.AXUIElementCreateApplication(pid)
        q.ax.AXUIElementSetMessagingTimeout(app,.18)
        win = q.attr(app,'FocusedWindow')
        focus = q.attr(app,'FocusedUIElement')
        if not win or q.attr(win,'Minimized')!=False or steps.protected_context(q,win,focus):
            return self._end(op,'Focus an ordinary window first.')
        context = q.context(win)
        display = displays.current_bounds(context[0]) if context[0] else None
        origin = (pid,win,context,display,focus)
        if not display or (op!='show' and self.origin!=origin):
            return self._end(op,_CHANGED)

        def valid(allow_focus_change=False):
            focused = q.attr(app,'FocusedUIElement')
            return (not stop.is_set() and q.ready(False) and q.front()==pid and
                    q.attr(app,'FocusedWindow')==win and q.attr(win,'Minimized')==False and
                    (allow_focus_change or focused==focus) and not steps.protected_context(q,win,focused)
                    and q.context(win)==context and displays.current_bounds(context[0])==display
                    and not stop.is_set())

        shown = self.items[9*self.page:9*self.page+9]
        if op=='validate':
            if (not all(_inspect(q,win,entry.element)==entry for entry in shown)
                    or not valid() or time.monotonic()>=self.deadline):
                return self._end(op,_CHANGED)
            return dict(token=self.token)

        entries = _controls(q,win,stop)
        if not entries:
            return self._end(op,_UNAVAILABLE if op=='show' else _CHANGED)
        if not valid() or (op!='show' and (entries!=self.items or time.monotonic()>=self.deadline)):
            return self._end(op,_CHANGED)

        if op in ('show','next'):
            pages = (len(entries)+8)//9
            if op=='show':self.describing=request.get('describe') is True
            self.page = 0 if op=='show' else (self.page+1)%pages
            self.items,self.origin,self.review = entries,origin,None
            self.token = secrets.token_hex(16)
            self.deadline = time.monotonic()+45
            shown = entries[9*self.page:9*self.page+9]
            marks = [entry.mark(i) for i,entry in enumerate(shown,1)]
            message = f'{len(marks)} numbered controls.' if len(marks)>1 else 'One numbered control.'
            if self.describing:
                message += ' ' + ' '.join(_describe(i,entry) for i,entry in enumerate(shown,1))
            if pages>1:
                message += f' Page {self.page+1} of {pages}. Say “next numbers” for more.'
            return dict(answer=message,marks=marks,token=self.token,page=self.page+1,pages=pages)

        number = request.get('number')
        if type(number) is not int or not 1<=number<=len(shown):
            return self._end(op,'That number is unavailable. Say “show numbers” again.')
        item = shown[number-1]
        if op=='describe':
            return dict(answer=_describe(number,item),token=self.token)
        if request.get('preview') and 'review' not in request:
            nonce = secrets.token_hex(16)
            self.review = (number,nonce)
            return dict(answer=f'Click number {number}.',token=self.token,review=nonce)
        if self.review or 'review' in request:
            if self.review!=(number,request.get('review')) or request.get('preview'):
                return self._end(op,'The reviewed number changed. Say “show numbers” again.')

        # Consume before dispatch. Neither a timeout nor a second confirmation
        # can repeat this action. Recheck both identity and state at the press.
        expiry = self.deadline
        self.clear()
        def press():
            if (_inspect(q,win,item.element)!=item or not valid()
                    or time.monotonic()>=expiry or stop.is_set()):
                return _CHANGED
            if item.role in _FIELDS:
                return q.ax.AXUIElementSetAttributeValue(item.element,'AXFocused',True)
            return q.ax.AXUIElementPerformAction(item.element,'AXPress')
        error = effects.click(q,app,item.element,stop.is_set,lambda:valid(True),press)
        return dict(answer=error or 'Control change verified.',verified=not error)


session = NumberSession()
