"""Reviewed, local, fail-closed macOS command sequences. No model or shell calls."""
import re
import time
import unicodedata
import app_names, handoff

LIMIT = 8
CLICK_ROLES = ('AXButton','AXCheckBox','AXRadioButton','AXSwitch','AXDisclosureTriangle',
               'AXTab','AXTextArea','AXTextField','AXComboBox')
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
    r'commit|merge|push|close|quit|exit|enable|disable|block|report|cancel|'
    r'unsubscribe|start|stop|place|authorise|permission|permissions|'
    r'authenticate|authentication|trust|elevate|administrator|'
    r'restart|reboot|shutdown|shut down|power off|force quit|eject|'
    r'export|broadcast|transmit|sync|resend|email|airdrop|'
    r'permanently|destroy|wipe|format disk|revoke|consent|'
    r'touch id|accessibility|screen recording|full disk access)\b', re.I)

def _label(s):
    return ' '.join(unicodedata.normalize('NFKC', str(s)).casefold().split())

def _sensitive(s):
    # Include accessibility descriptions, hidden-direction characters,
    # full-width text, and accessible identifiers such as "sendMessage".
    words = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', str(s))
    compact = re.sub(r'[^\w\s]|_', '', _label(s))
    return (handoff.protected(s) or not str(s).isprintable() or
            bool(_RISK.search(_label(words).replace('_',' '))) or
            bool(_RISK.search(compact)) or bool(_RISK.search(compact.replace(' ',''))))

def protected_context(q, window, field=None):
    """Refuse implicit actions on modal prompts and private inputs."""
    if field is not None and (q.attr(field,'ProtectedContent') or
            q.attr(field,'Role')=='AXSecureTextField' or q.attr(field,'Subrole')=='AXSecureTextField'):
        return True
    if not window:return False
    return bool(handoff.protected(q.attr(window,'Title')) or q.attr(window,'Modal') or q.attr(window,'ProtectedContent') or
                q.attr(window,'Role') in ('AXSheet','AXDialog','AXAlert') or
                q.attr(window,'Subrole') in ('AXDialog','AXSystemDialog','AXSecurityDialog','AXAlert') or
                q.attr(window,'Sheets'))


def button_risk(q, element):
    """A return-key default or destructive control can have a harmless label."""
    window = q.attr(element, 'Window')
    if protected_context(q, window, element):
        return 'Protected prompt'
    if q.attr(element, 'Role') != 'AXButton':
        return ''
    subrole = q.attr(element, 'Subrole')
    if (subrole in ('AXDestructiveButton', 'AXDeleteButton', 'AXCloseButton')
            or q.attr(element, 'Destructive') == True):
        return 'Destructive button'
    if (subrole == 'AXDefaultButton' or q.attr(element, 'Default') == True
            or (window and q.attr(window, 'DefaultButton') == element)):
        return 'Default button'
    return ''


def _check_control(q, element, target):
    labels = tuple(str(q.attr(element,k) or '') for k in ('Title','Description','PlaceholderValue','Help','Identifier'))
    if button_risk(q, element) or any(_sensitive(s) for s in labels):
        raise _Halt('Review this sensitive action separately.')
    visible = labels[0] or labels[2] or labels[1]
    if (not visible or _label(visible) != _label(target) or
            q.attr(element,'Enabled') != True or q.attr(element,'Hidden') or
            q.attr(element,'ProtectedContent') or q.attr(element,'Subrole') == 'AXSecureTextField'):
        raise _Halt('The visible control changed or could not be verified.')
    return labels


def control_labels(q, element, target):
    """Snapshot all verified labels for rechecking at the moment of dispatch."""
    try:
        return _check_control(q, element, target)
    except _Halt:
        return None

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
        # A leading explicit switch is allowed without a previous window pin.
        # An ambiguous target must never qualify for that exception.
        if verb in _OPEN and _label(target) in (
                'window','current','this','active','app','application','a','the','my'):
            return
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
    return normalize(parts)

def normalize(parts):
    """Validate separate commands without joining and re-splitting quoted text."""
    if not 1 <= len(parts) <= LIMIT:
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


class _Mac:
    """Keep the focused window pinned unless the plan explicitly changes it."""
    def __init__(self, q, stop):
        self.q, self.cancelled = q, stop
        self.pin = None
        self.expected_field = None
        self.expected_context = None
        self.changed = {}
        self.last_changed = None
        self.inputs = q.input_stamp()
        self.before_dispatch = None

    def dispatching(self):
        # A step can activate an app and then change its window. Mark the
        # first possible mutation once, after read-only validation.
        _cancelled(self.stop)
        if self.before_dispatch:
            # Reporting a checkpoint can block. Focus or the document can
            # change in that time without any physical keyboard input.
            context = self.expected_context
            if self.pin and context is None:
                context = self.q.context(self.pin[2])
            self.before_dispatch()
            self.before_dispatch = None
            _cancelled(self.stop)
            if self.pin:
                self._ensure()
                if self.q.context(self.pin[2]) != context:
                    raise _Halt('The window or document changed.')

    def stop(self):
        if self.cancelled():
            return True
        # Sequences use AX actions only. No sequence issues key or pointer
        # downs, so any physical input during a nested wait is an interruption.
        if self.inputs is None or self.q.input_stamp() != self.inputs:
            raise _Halt('Input changed or could not be checked. Check the current step.')
        return False

    def is_set(self):
        return self.stop()

    def _front(self):
        q = self.q
        pid = q.front()
        if pid <= 0 or pid in (q.os.getpid(), q.os.getppid()):
            return
        owner = q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if not owner or owner.isHidden():
            return
        app = q.ax.AXUIElementCreateApplication(pid)
        q.ax.AXUIElementSetMessagingTimeout(app, .25)
        win = q.attr(app, 'FocusedWindow')
        if not win or q.attr(win, 'Minimized') != False or q.front() != pid:
            return
        return pid, app, win

    def _ensure(self):
        _cancelled(self.stop)
        if not self.pin or self._front() != self.pin:
            raise _Halt('The focused window changed.')
        if protected_context(self.q,self.pin[2],self.q.attr(self.pin[1],'FocusedUIElement')):
            raise _Halt('Leave the protected prompt or field first.')
        _cancelled(self.stop)

    def prepare_next(self, verb):
        # The same AX window can silently switch documents or replace focus.
        # Take the next step's baseline only after observing the previous result.
        self.expected_context = self.expected_field = None
        if not self.pin:
            return
        self._ensure()
        _, app, win = self.pin
        self.expected_context = self.q.context(win)
        if verb == 'type':
            from effects import field_stamp
            self.expected_field = field_stamp(self.q, app, win)
            if self.expected_field is None:
                raise _Halt('No focused text field for the next step.')

    def _matches(self,owner,target):
        if app_names.key(owner.localizedName())==app_names.key(target):
            return True
        matches=self.q.running_apps(target)
        return len(matches)==1 and matches[0].processIdentifier()==owner.processIdentifier()

    def _changed_key(self, target, owners):
        if len(owners) > 1:
            raise _Halt('More than one app matches '+target+'.')
        # A saved name must not fall through to another app's alias if
        # the original process quit. Check both names before accepting a PID.
        names = {app_names.key(target)}
        pid = None
        if owners:
            names.add(app_names.key(owners[0].localizedName()))
            pid = owners[0].processIdentifier()
        match = None
        for key, (pin, _, _, _) in self.changed.items():
            if key in names and pin[0] != pid:
                raise _Halt('The original app changed.')
            if pin[0] == pid:
                match = key
        return match

    def _switch(self, verb, target):
        q = self.q
        if self.changed:
            key = self._changed_key(target, q.running_apps(target))
            if key is not None:
                return self._restore_key(key)
        def current():
            item = self._front()
            if item:
                owner = q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(item[0])
                if owner and self._matches(owner,target):
                    return item
        _cancelled(self.stop)
        self.dispatching()
        result = q.perform(verb + ' ' + target, self)
        if not result or not result.startswith(('Opened ', 'Focused ')):
            raise _Halt(result or 'Could not switch apps.')
        self.pin = _wait(self.stop, current, 4, 'Could not verify the requested app in front.')

    def _window(self, verb, target):
        q = self.q
        pid, _, win = self.pin
        owner = q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if not owner or (target.lower() != 'window' and not self._matches(owner,target)):
            raise _Halt('Focus the named app before changing its window.')
        key = app_names.key(owner.localizedName())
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
        self.dispatching()
        result = reference.act({'verb':verb, 'ref':token}, self)
        if result != ('Minimized.' if verb == 'minimize' else 'Hidden.'):
            raise _Halt('The app refused the window change.')
        def changed():
            if verb == 'minimize':
                return q.attr(win,'Minimized') == True
            return q.front() != pid and owner.isHidden()
        _wait(self.stop, changed, 1.5, 'Could not verify the window change.')
        self.changed[key] = (self.pin, reference, token, verb)
        self.last_changed = key
        self.pin = None

    def _restore(self, target):
        key = self.last_changed if target == 'window' else self._changed_key(target, self.q.running_apps(target))
        return self._restore_key(key)

    def _restore_key(self, key):
        if key not in self.changed:
            raise _Halt('That window was not changed in this sequence.')
        pin, reference, token, verb = self.changed[key]
        pid, _, win = pin
        owner = self.q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if not owner or (verb == 'hide' and not owner.isHidden()) or (
                verb == 'minimize' and self.q.attr(win, 'Minimized') != True):
            raise _Halt('The original window state changed.')
        _cancelled(self.stop)
        self.dispatching()
        if reference.act({'verb':'restore', 'ref':token}, self) != 'Restored.':
            raise _Halt('Could not restore the original window.')
        _wait(self.stop, lambda:self._front() == pin, 1, 'Could not verify the restored window.')
        self.pin = pin
        del self.changed[key]
        self.last_changed = None

    def _focus_named(self, target):
        # After a change there is no safe implicit target. Require exactly
        # one running app, never launch a missing app in order to hide it.
        q = self.q
        owners = q.running_apps(target)
        if len(owners) != 1 or self._changed_key(target, owners) is not None:
            raise _Halt('Name a different running app.')
        owner = owners[0]
        pid = owner.processIdentifier()
        if pid in (q.os.getpid(), q.os.getppid()):
            raise _Halt('Name a different running app.')
        _cancelled(self.stop)
        self.dispatching()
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
        before = tuple(self.q.attr(app,'Windows') or ()) if target == 'new window' else None
        if target == 'new window' and not before:
            raise _Halt('Could not identify existing windows.')
        self._ensure()
        hooks = {"before_dispatch": self.dispatching} if self.before_dispatch else {}
        error = perform(pid, window, target, self.stop, **hooks)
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
        from effects import type_text
        _, app, win = self.pin
        error = type_text(self.q, app, win, target, self.stop, self._ensure, expected=self.expected_field, before_dispatch=self.dispatching)
        if error is not None:
            raise _Halt(error)

    def _scroll(self, target):
        from effects import scroll
        error = scroll(self.q, self.pin[2], target, self.stop, self._ensure, before_dispatch=self.dispatching)
        if error is not None:
            raise _Halt(error)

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
        if role not in CLICK_ROLES:
            raise _Halt('Cannot verify that kind of control.')
        labels = _check_control(q, element, target)
        from effects import click, switch_state
        binary = role in ('AXCheckBox','AXSwitch')
        initial = switch_state(q, element) if binary else None
        def validate():
            if (q.attr(element,'Window') != win or q.point(element) != xy or
                    not q.on_display(win,xy) or not q.hit(element,xy) or
                    q.attr(element,'Role') != role or _check_control(q, element, target) != labels or
                    (binary and switch_state(q, element) != initial)):
                raise _Halt('The control changed.')
            self._ensure()
        def dispatch():
            validate()
            self.dispatching()
            validate()
            if role in ('AXTextArea','AXTextField','AXComboBox'):
                return q.ax.AXUIElementSetAttributeValue(element,'AXFocused',True)
            return q.ax.AXUIElementPerformAction(element,'AXPress')
        error = click(q, app, element, self.stop, self._ensure, dispatch)
        if error is not None:
            raise _Halt(error)

    def do(self, index, verb, target):
        _cancelled(self.stop)
        if self.expected_context is not None and self.q.context(self.pin[2]) != self.expected_context:
            raise _Halt('The window or document changed.')
        if self.pin and (verb in _OPEN or verb == 'restore'):
            self._ensure()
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


def execute(steps, stop, report, expected=None, expected_field=None, *, checkpoint=None, allow_single=False):
    """Execute only after explicit confirmation. Never retry an issued action."""
    if not isinstance(steps,list) or not (1 if allow_single else 2) <= len(steps) <= LIMIT:
        return 'Review a sequence of 2–8 actions.'
    commands = [_command(step) for step in steps]
    if not all(commands):
        return 'Unsupported sequence. Review each action separately.'
    invalid = _invalid_transition(commands)
    if invalid:
        return invalid
    if expected and commands[0][0] == 'type' and expected_field is None:
        return 'The reviewed text field was not identified. No further actions.'
    import quick as q
    if not q.ready(False):
        return 'Enable Accessibility for Moot in Privacy & Security first.'
    with q.objc.autorelease_pool():
        control = _Mac(q, stop)
        control.expected = expected
        control.expected_field = expected_field
        verified = 0
        try:
            for i, (verb, target) in enumerate(commands):
                _cancelled(stop)
                report(f'Step {i+1}/{len(commands)} · {verb.capitalize()}')
                if checkpoint:
                    control.before_dispatch = lambda n=i+1:checkpoint('started',n)
                control.do(i,verb,target)
                verified = i+1
                if checkpoint:checkpoint('verified',verified)
                _cancelled(control.stop)
                if i+1 < len(commands):
                    control.prepare_next(commands[i+1][0])
        except _Halt as exc:
            return f'Step {i+1}/{len(commands)}. {exc} No further actions.'
        except Exception:
            return f'Could not verify step {i+1}/{len(commands)}. No further actions.'
        finally:
            # A killed helper cannot emit this. The host must then assume
            # the last write might have been issued and decline to resume.
            if checkpoint:checkpoint('sealed',verified)
    if len(commands)==1:return 'Verified the remaining step.'
    return f'Verified all {len(commands)} steps.'
