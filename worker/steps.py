"""Reviewed, local, fail-closed macOS command sequences. No model or shell calls."""
import re
import time
import unicodedata
from collections import deque

LIMIT = 8
_OPEN = ('open', 'show', 'switch to', 'focus')
_VERB = r'(?:switch\s+to|(?:un)?minimi[sz]e|restore|bring|open|show|focus|(?:un)?hide|click|tap|press|scroll|type|menu)'
_SPLIT = re.compile(
    r'[;\n]+|(?:,\s*)?\b(?:and\s+)?then\b,?|(?:,|[.!?]|\band\b)\s*(?=(?:please\s+)?' + _VERB + r'\b)',
    re.I)
# Quoted text is always a literal, including separators and command words.
_QUOTE = re.compile(r'"[^"\n]*"|“[^”\n]*”|(?<!\w)\'[^\'\n]*\'(?!\w)')
_RISK = re.compile(
    r'\b(?:send|compose|message|reply|post|publish|share|submit|forward|invite|upload|'
    r'authorize|agree|allow|approve|accept|grant|confirm|continue|proceed|ok|yes|return|enter|'
    r'purchase|shop|buy|subscribe|pay|order|checkout|transfer|donate|trade|sell|'
    r'delete|erase|discard|remove|trash|empty|reset|clear|save|replace|overwrite|'
    r'lock|unlock|password|passcode|security|private|sign|login|log|'
    r'install|uninstall|download|update|apply|run|execute|call|join|connect|'
    r'commit|merge|push|close|quit|exit|enable|disable|block|report)\b', re.I)

def _label(s):
    return ' '.join(unicodedata.normalize('NFKC', str(s)).casefold().split())

def _sensitive(s):
    # Include accessibility descriptions, hidden-direction characters,
    # full-width text, and button names separated by ASCII punctuation.
    return (not str(s).isprintable() or
            bool(_RISK.search(_label(s).replace('_',' '))) or
            bool(_RISK.search(re.sub(r'[^\w\s]|_', '', _label(s)))))

def _check_control(q, element, target):
    labels = tuple(str(q.attr(element,k) or '') for k in ('Title','Description','PlaceholderValue'))
    if any(_sensitive(s) for s in labels):
        raise _Halt('Review this sensitive action separately.')
    visible = labels[0] or labels[2] or labels[1]
    if (not visible or _label(visible) != _label(target) or
            q.attr(element,'Enabled') != True or q.attr(element,'Subrole') == 'AXSecureTextField'):
        raise _Halt('The visible control changed or could not be verified.')
    return labels

def _parts(text):
    """Mask quoted literals before finding sequence boundaries."""
    literals = []
    def mask(match):
        literals.append(match[0])
        return '\x00%d\x00' % (len(literals)-1)
    if not isinstance(text, str) or len(text) > 2000 or '\0' in text:
        return []
    masked = _QUOTE.sub(mask, text.strip())
    return [re.sub(r'\x00(\d+)\x00', lambda m: literals[int(m[1])], part).strip()
            for part in _SPLIT.split(masked)]

def looks_like_plan(text):
    parts = _parts(text)
    return (len(parts) > 1 and
            bool(re.match(r'^(?:please\s+)?' + _VERB + r'\b', parts[0], re.I)))

def _command(raw):
    if not isinstance(raw, str) or len(raw) > 500 or not raw.isprintable():
        return
    value = re.sub(r'^please\s+', '', raw.strip(), flags=re.I)
    from menu_actions import canonical
    menu = canonical(value)
    if menu:
        return 'menu', menu
    match = re.fullmatch(r'(' + _VERB + r')(?:\s+(.+))?', value, re.I)
    if not match:
        return
    verb = ' '.join(match[1].lower().split()).replace('minimise', 'minimize')
    target = (match[2] or '').strip()
    if verb == 'type':
        # Keep punctuation and case. Even voice dictation cannot insert Return.
        if _QUOTE.fullmatch(target.rstrip('!.')):
            target = target.rstrip('!.')[1:-1]
        if not target.strip() or len(target) > 400 or '"' in target or '“' in target or '”' in target:
            return
        return 'type', target
    target = target.rstrip('!.?').strip()
    if verb in ('click','tap','press'):
        verb = 'click'
        target = re.sub(r'^(?:on\s+)?(?:the\s+)?', '', target, flags=re.I)
        target = re.sub(r'\s+(?:button|link|checkbox|tab|field|icon)$', '', target, flags=re.I)
        if _QUOTE.fullmatch(target):
            target = target[1:-1]
        if _sensitive(target):
            return
    elif verb == 'scroll':
        target = re.sub(r' a little$', '', target.lower())
        if target not in ('up','down'):
            return
    elif verb == 'menu':
        from menu_actions import canonical
        target = canonical(target)
    else:
        from window_commands import window_command
        if verb == 'unhide':
            verb = 'restore'
        # Match the same app aliases and spoken pronouns as single requests.
        command = window_command((verb + ' ' + target).strip())
        if not command:
            return
        verb, target = command
        target = target or 'window'
    if not target or len(target) > 100 or not re.search(r'\w', target):
        return
    return verb, target


def _invalid_transition(commands):
    for i, (verb, target) in enumerate(commands):
        changed = i and commands[i-1][0] in ('hide','minimize')
        if changed and verb not in _OPEN and verb != 'restore':
            if verb not in ('hide','minimize') or target == 'window':
                return 'Name the next app after minimizing or hiding a window.'
        if verb == 'restore' and not (changed or (
                target != 'window' and any(v in ('hide','minimize') for v, _ in commands[:i]))):
            return 'Restore a window minimized or hidden in this sequence.'


def plan(text):
    parts = _parts(text)
    if not 2 <= len(parts) <= LIMIT:
        return []
    commands = [_command(p) for p in parts]
    if not all(commands) or _invalid_transition(commands):
        return []
    # Preserve quotes on typed literals until execution so that no re-parsing
    # can turn a phrase like "then click" into another action.
    reviewed = []
    for command in commands:
        verb,target = command
        phrase = f'{verb} {target}'
        if verb == 'type' or _command(phrase) != command:
            phrase = f'{verb} "{target}"'
        if _command(phrase) != command:
            return []
        reviewed.append(phrase)
    return reviewed


class _Halt(Exception):
    pass


def _cancelled(stop):
    if stop():
        raise _Halt('Stopped.')


def _wait(stop, probe, seconds, failure):
    end = time.monotonic() + seconds
    while True:
        _cancelled(stop)
        result = probe()
        if result:
            return result
        if time.monotonic() >= end:
            raise _Halt(failure)
        time.sleep(.05)


def keyboard_events(q):
    # Compare only event counts. Do not capture keys or typed text.
    return q.q.CGEventSourceCounterForEventType(q.q.kCGEventSourceStateHIDSystemState, q.q.kCGEventKeyDown)


class _Mac:
    """Keep the focused window pinned unless the plan explicitly changes it."""
    def __init__(self, q, stop):
        self.q, self.stop = q, stop
        self.pin = None
        self.changed = {}
        self.last_changed = None
        self.keys = keyboard_events(q)

    def is_set(self):
        return self.stop()

    def _front(self):
        q = self.q
        pid = q.front()
        if pid <= 0 or pid in (q.os.getpid(), q.os.getppid()):
            raise _Halt('Focus a target app first.')
        app = q.ax.AXUIElementCreateApplication(pid)
        q.ax.AXUIElementSetMessagingTimeout(app, .25)
        win = q.attr(app, 'FocusedWindow') or q.attr(app, 'MainWindow')
        if not win:
            return
        return pid, app, win

    def _ensure(self):
        _cancelled(self.stop)
        if keyboard_events(self.q) != self.keys:
            raise _Halt('Keyboard activity detected. Check the current step.')
        if not self.pin or self._front() != self.pin:
            raise _Halt('The focused window changed.')
        _cancelled(self.stop)

    def _switch(self, verb, target):
        q = self.q
        if q.norm(target) in self.changed:
            return self._restore(target)
        def current():
            item = self._front()
            if item:
                owner = q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(item[0])
                if owner and q.norm(owner.localizedName()) == q.norm(target):
                    return item
        _cancelled(self.stop)
        result = q.perform(verb + ' ' + target, self)
        if not result or not result.startswith(('Opened ', 'Focused ')):
            raise _Halt(result or 'Could not switch apps.')
        self.pin = _wait(self.stop, current, 4, 'Could not verify the requested app in front.')

    def _window(self, verb, target):
        q = self.q
        pid, _, win = self.pin
        owner = q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if not owner or (target.lower() != 'window' and q.norm(owner.localizedName()) != q.norm(target)):
            raise _Halt('Focus the named app before changing its window.')
        key = q.norm(owner.localizedName())
        if key in self.changed:
            raise _Halt('Restore the previous window first.')
        reference = q.WindowReference()
        info = reference.identify()
        if not isinstance(info, dict) or not info.get('ref'):
            raise _Halt('Could not identify that window.')
        token = info['ref']
        if reference.act({'verb':'verify', 'ref':token}, self) != 'ready':
            raise _Halt('The focused window changed.')
        self._ensure()
        result = reference.act({'verb':verb, 'ref':token}, self)
        if result != ('Minimized.' if verb == 'minimize' else 'Hidden.'):
            raise _Halt('The app refused the window change.')
        def changed():
            if verb == 'minimize':
                return q.attr(win,'Minimized') == True
            return q.front() != pid and owner.isHidden()
        _wait(self.stop, changed, 1.5, 'Could not verify the window change.')
        self.changed[key] = (self.pin, reference, token)
        self.last_changed = key
        self.pin = None

    def _restore(self, target):
        key = self.last_changed if target == 'window' else self.q.norm(target)
        if key not in self.changed:
            raise _Halt('That window was not changed in this sequence.')
        pin, reference, token = self.changed[key]
        _cancelled(self.stop)
        if reference.act({'verb':'restore', 'ref':token}, self) != 'Restored.':
            raise _Halt('Could not restore the original window.')
        self.pin = pin
        self._ensure()
        del self.changed[key]
        self.last_changed = None

    def _focus_named(self, target):
        # After a change there is no safe implicit target. Require exactly
        # one running app, never launch a missing app in order to hide it.
        q = self.q
        owners = q.running_apps(target)
        if len(owners) != 1 or q.norm(target) in self.changed:
            raise _Halt('Name a different running app.')
        owner = owners[0]
        pid = owner.processIdentifier()
        if pid in (q.os.getpid(), q.os.getppid()):
            raise _Halt('Name a different running app.')
        _cancelled(self.stop)
        if not owner.activateWithOptions_(q.kit.NSApplicationActivateIgnoringOtherApps):
            raise _Halt('Could not focus the named app.')
        def focused():
            item = self._front()
            if item and item[0] == pid and q.attr(item[2],'Minimized') == False:
                return item
        self.pin = _wait(self.stop,focused,2,'Could not verify the named app.')

    def _menu(self, target):
        from menu_actions import perform
        pid, app, window = self.pin
        before = self.q.attr(app,'Windows') if target == 'new window' else None
        if target == 'new window' and not before:
            raise _Halt('Could not identify existing windows.')
        self._ensure()
        error = perform(pid, window, target, self.stop)
        if error is not None:
            raise _Halt(error)
        if target == 'new window':
            def created():
                item = self._front()
                if item and item[0] != pid:
                    raise _Halt('The focused app changed.')
                added = [w for w in self.q.attr(app,'Windows') or [] if w not in before]
                if len(added) > 1:
                    raise _Halt('Several windows opened.')
                if item and added == [item[2]]:
                    return item
            self.pin = _wait(self.stop,created,2,'Could not verify the new window.')
        self._ensure()

    def _type(self, target):
        q = self.q
        _, app, win = self.pin
        field = q.attr(app, 'FocusedUIElement')
        if (q.attr(field, 'Role') not in ('AXTextField','AXTextArea','AXComboBox') or
                q.attr(field, 'Subrole') == 'AXSecureTextField' or
                q.attr(field,'Window') != win or
                any(re.search(r'password|passcode|secret|token|credit card|security code', str(q.attr(field,k)), re.I)
                    for k in ('Title','Description','PlaceholderValue'))):
            raise _Halt('Focus an ordinary, non-secret text field.')
        value = q.attr(field,'Value')
        selection = q.attr(field,'SelectedTextRange')
        if not isinstance(value,str) or selection is None:
            raise _Halt('Cannot verify typing in that field.')
        ok, r = q.ax.AXValueGetValue(selection, q.ax.kAXValueCFRangeType, None)
        original = value.encode('utf-16-le')
        if not ok or r[0] < 0 or r[1] < 0 or 2*(r[0]+r[1]) > len(original):
            raise _Halt('Cannot verify the text selection.')
        expected = original[:2*r[0]] + target.encode('utf-16-le') + original[2*(r[0]+r[1]):]
        self._ensure()
        updated = q.attr(field,'SelectedTextRange')
        if (not updated or q.ax.AXValueGetValue(updated,q.ax.kAXValueCFRangeType,None) != (True,r)
                or q.attr(app,'FocusedUIElement') != field or q.attr(field,'Value') != value):
            raise _Halt('The text selection changed.')
        _cancelled(self.stop)
        if q.ax.AXUIElementSetAttributeValue(field, 'AXSelectedText', target):
            raise _Halt('The field refused to insert text.')
        def verified():
            self._ensure()
            after = q.attr(field,'Value')
            return isinstance(after,str) and after.encode('utf-16-le') == expected
        _wait(self.stop, verified, 1, 'The inserted text did not match.')

    def _scroll(self, target):
        q = self.q
        _, _, win = self.pin
        todo, bars = deque([win]), []
        until = time.monotonic()+1
        while todo:
            _cancelled(self.stop)
            if time.monotonic() > until:
                raise _Halt('Could not identify one scroll area.')
            item = todo.popleft()
            bar = q.attr(item,'VerticalScrollBar')
            if bar:
                bars.append(bar)
                if len(bars)>1:break
            if q.attr(item,'Role') not in ('AXRow','AXStaticText','AXImage','AXTextField'):
                todo.extend(q.attr(item,'VisibleChildren') or q.attr(item,'Children') or [])
        if len(bars) != 1:
            raise _Halt('Need exactly one accessible scroll area.')
        bar = bars[0]
        start = q.attr(bar,'Value')
        if not isinstance(start,(float,int)):
            raise _Halt('Cannot read the scroll position.')
        direction = 1 if target == 'down' else -1
        pos = max(0, min(1, start+direction*.2))
        if pos == start:
            raise _Halt('Already at the edge.')
        self._ensure()
        if q.ax.AXUIElementSetAttributeValue(bar,'AXValue',pos):
            raise _Halt('The app refused to scroll.')
        def moved():
            self._ensure()
            value = q.attr(bar,'Value')
            return isinstance(value,(int,float)) and (value-start)*direction > 0
        _wait(self.stop, moved, 1, 'Could not verify scrolling.')

    def _click(self, target):
        q = self.q
        _, app, win = self.pin
        def match():
            self._ensure()
            found = q.find(win, q.norm(target), self)
            if len(found)>1:
                raise _Halt('Several controls have that name.')
            return found[0] if found else None
        element, xy = _wait(self.stop, match, 1.25, 'No unique visible control matched.')
        role = q.attr(element,'Role')
        labels = _check_control(q, element, target)
        # Only the pressed control counts as evidence. A changing clock,
        # unrelated sibling text or dropped accessibility request proves nothing.
        toggle = role in ('AXCheckBox','AXRadioButton','AXSwitch','AXTab')
        keys = ('Selected','Expanded','Value') if toggle else ('Title','Enabled','Selected','Expanded')
        before = {key:q.attr(element,key) for key in keys}
        self._ensure()
        if (q.point(element) != xy or not q.hit(element,xy) or q.attr(element,'Role') != role or
                _check_control(q, element, target) != labels):
            raise _Halt('The control changed.')
        _cancelled(self.stop)
        field = role in ('AXTextArea','AXTextField','AXComboBox')
        if field:
            rc = q.ax.AXUIElementSetAttributeValue(element,'AXFocused',True)
        else:
            rc = q.ax.AXUIElementPerformAction(element,'AXPress')
        if rc:
            raise _Halt('The control did not accept the action.')
        def changed():
            self._ensure()
            if field:
                return q.attr(app,'FocusedUIElement') == element
            if q.attr(element,'Role') != role:
                return False
            for key, old in before.items():
                new = q.attr(element,key)
                if old is not None and new is not None and new != old:
                    return True
            return False
        _wait(self.stop, changed, 1.3, 'Control pressed, but no change verified. Check it before retrying.')

    def do(self, index, verb, target):
        _cancelled(self.stop)
        if keyboard_events(self.q) != self.keys:
            raise _Halt('Keyboard activity detected. Check the current step.')
        if verb in _OPEN:
            return self._switch(verb,target)
        if verb == 'restore':
            return self._restore(target)
        if index == 0:
            self.pin = _wait(self.stop,self._front,.75,"Focus the target window first.")
            if getattr(self,'expected',None) and (self.pin[0],self.pin[2]) != self.expected:
                raise _Halt('The reviewed window changed.')
        elif not self.pin and verb in ('hide','minimize') and target != 'window':
            self._focus_named(target)
        self._ensure()
        if verb in ('minimize','hide'):
            self._window(verb,target)
        elif verb == 'type':
            self._type(target)
        elif verb == 'scroll':
            self._scroll(target)
        elif verb == 'click':
            self._click(target)
        elif verb == 'menu':
            self._menu(target)
        else:
            raise _Halt('Unsupported step.')


def execute(steps, stop, report, expected=None):
    """Execute only after explicit confirmation. Never retry an issued action."""
    if not isinstance(steps,list) or not 2 <= len(steps) <= LIMIT:
        return 'Review a sequence of 2–8 actions.'
    commands = [_command(step) for step in steps]
    if not all(commands):
        return 'Unsupported sequence. Review each action separately.'
    invalid = _invalid_transition(commands)
    if invalid:
        return invalid
    import quick as q
    if not q.ready(False):
        return 'Enable Accessibility for Moot in Privacy & Security first.'
    with q.objc.autorelease_pool():
        control = _Mac(q, stop)
        control.expected = expected
        for i, (verb, target) in enumerate(commands):
            try:
                _cancelled(stop)
                report(f'Step {i+1}/{len(commands)} · {verb.capitalize()}')
                control.do(i,verb,target)
                _cancelled(stop)
            except _Halt as exc:
                return f'Step {i+1}/{len(commands)}. {exc} No further actions.'
            except Exception:
                return f'Could not verify step {i+1}/{len(commands)}. No further actions.'
    # macOS can acknowledge a menu press before its effects appear.
    if any(verb == 'menu' for verb, _ in commands):
        return f'Sent all {len(commands)} steps.'
    return f'Verified all {len(commands)} steps.'
