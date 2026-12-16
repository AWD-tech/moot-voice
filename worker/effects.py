"""Dispatch one grounded AX action. Only repeat reads, never a mutation."""
from collections import deque
import hashlib
import re
import time
import unicodedata


_VERIFY_TIMEOUT = .85
_FIELDS = ('AXTextField', 'AXTextArea', 'AXComboBox')
_PRIVATE = re.compile(
    r'password|passcode|passphrase|secret|token|creditcard|debitcard|securitycode|'
    r'cardnumber|apikey|privatekey|onetime(code|password)|pincode|\b(pin|otp|cvv|cvc)\b', re.I)


def _interrupted(stop, guard):
    if stop():
        return 'Stopped.'
    valid = guard()
    if stop():
        return 'Stopped.'
    if valid is False:
        return 'The target changed. Check before trying again.'


def verify(stop, guard, observed, failure):
    """Guard both sides of readback, including a successful asynchronous read."""
    deadline = time.monotonic() + _VERIFY_TIMEOUT
    while True:
        error = _interrupted(stop, guard)
        if error:
            return error
        if observed():
            return _interrupted(stop, guard)
        if stop():
            return 'Stopped.'
        if time.monotonic() >= deadline:
            return failure
        time.sleep(.035)


def ordinary_field(q, field, win):
    if (not field or not win or q.attr(field, 'Role') not in _FIELDS or
            q.attr(field, 'Window') != win or q.attr(field, 'Subrole') == 'AXSecureTextField' or
            q.attr(field, 'ProtectedContent') or q.attr(field, 'Enabled') == False or
            q.attr(field, 'Hidden')):
        return False
    for key in ('Title', 'Description', 'PlaceholderValue', 'Identifier', 'Help'):
        label = unicodedata.normalize('NFKC', str(q.attr(field, key) or '')).replace('_', ' ')
        if _PRIVATE.search(label) or _PRIVATE.search(re.sub(r'[\W_]', '', label)):
            return False
    return True


def selection(q, field):
    value = q.attr(field, 'SelectedTextRange')
    if value is None:
        return None
    try:
        ok, result = q.ax.AXValueGetValue(value, q.ax.kAXValueCFRangeType, None)
        if ok:
            start, size = result
            if isinstance(start, int) and isinstance(size, int) and min(start, size) >= 0:
                return start, size
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _field_snapshot(q, app, win):
    field = q.attr(app, 'FocusedUIElement')
    if not ordinary_field(q, field, win):
        return None
    bounds = selection(q, field)
    value = q.attr(field, 'Value')
    if bounds is None or not isinstance(value, str):
        return None
    # AX ranges are measured in UTF-16 code units, including surrogate pairs.
    start, size = bounds
    try:
        raw = value.encode('utf-16-le')
        end = 2 * (start + size)
        if end > len(raw):
            return None
        prefix, suffix = raw[:2*start], raw[end:]
        prefix.decode('utf-16-le')
        suffix.decode('utf-16-le')
    except UnicodeError:
        return None
    stamp = field, bounds, hashlib.sha256(raw).digest()
    return stamp, prefix, suffix


def field_stamp(q, app, win):
    """Ephemeral review identity. Keep the field contents out of reviews and logs."""
    snapshot = _field_snapshot(q, app, win)
    return snapshot[0] if snapshot else None


def type_text(q, app, win, text, stop, guard, *, expected=None, verified=None, before_dispatch=None):
    error = _interrupted(stop, guard)
    if error:
        return error
    snapshot = _field_snapshot(q, app, win)
    if not snapshot or not isinstance(text, str) or not text or not text.isprintable():
        return 'Focus an ordinary, readable text field with a valid selection.'
    stamp, prefix, suffix = snapshot
    field = stamp[0]
    if expected is not None and stamp != expected:
        return 'The reviewed field or selection changed.'
    try:
        replacement = text.encode('utf-16-le')
        raw = prefix + replacement + suffix
        result = raw.decode('utf-16-le')
    except UnicodeError:
        return 'Cannot verify this text.'
    # Chrome can advertise AXSelectedText as settable and silently ignore it.
    # Choose the writer before the final read. Never replay a failed write.
    chrome = getattr(q, 'chrome_plain_field', None)
    whole = chrome is not None and chrome(field) is True
    key, payload = ('AXValue', result) if whole else ('AXSelectedText', text)
    error = _interrupted(stop, guard)
    if error:
        return error
    if field_stamp(q, app, win) != stamp:
        return 'The text field or selection changed.'
    if before_dispatch:
        before_dispatch()
    error = _interrupted(stop, guard)
    if error:
        return error
    if q.attr(app, 'FocusedUIElement') != field or selection(q, field) != stamp[1] or stop():
        return 'Stopped. Check the focused field.'
    if (whole or before_dispatch) and (field_stamp(q, app, win) != stamp or stop()):
        return 'The reviewed field or selection changed.'
    if q.ax.AXUIElementSetAttributeValue(field, key, payload):
        return 'Could not verify insertion. Check the field before trying again.'

    def same_field():
        return (guard() is not False and q.attr(app, 'FocusedUIElement') == field
                and ordinary_field(q, field, win))

    # Replacing a selection with identical text leaves the value unchanged.
    # In that case read back the resulting caret as evidence of insertion.
    unchanged = hashlib.sha256(raw).digest() == stamp[2]
    caret = (len(prefix) + len(replacement)) // 2

    def inserted():
        return (q.attr(field, 'Value') == result and
                (not unchanged or selection(q, field) == (caret, 0)))

    error = verify(stop, same_field, inserted,
                   'Could not verify the inserted text. Check the field before trying again.')
    if not error and whole and selection(q, field) != (caret, 0):
        # Chrome's value setter can move the caret to the end. Only correct
        # that specific side effect on the verified field. Never retype text.
        end = (len(raw)//2, 0)
        failure = 'Text matches. I couldn’t verify the caret. Check before continuing.'
        if (_interrupted(stop,same_field) or
                field_stamp(q,app,win)!=(field,end,hashlib.sha256(raw).digest())):
            return failure
        caret_value = q.ax.AXValueCreate(q.ax.kAXValueCFRangeType, (caret, 0))
        if (not caret_value or _interrupted(stop,same_field) or
                selection(q,field)!=end or q.attr(field,'Value')!=result or stop()):
            return failure
        if q.ax.AXUIElementSetAttributeValue(field,'AXSelectedTextRange',caret_value):
            return failure
        error = verify(stop,same_field,lambda: inserted() and selection(q,field)==(caret,0),failure)
    if not error and verified is not None:
        verified(field, hashlib.sha256(raw).digest())
    return error


def _scroll_target(q, win, stop, axis):
    todo = deque([win])
    found = None
    deadline = time.monotonic() + .65
    visited = 0
    while todo:
        visited += 1
        if stop() or time.monotonic() > deadline or visited > 1100:
            return None
        area = todo.popleft()
        if q.attr(area, 'Hidden'):
            continue
        bar = q.attr(area, axis)
        if bar is not None:
            point = q.point(area)
            if point and q.on_display(win, point) and q.hit(area, point):
                if found and found[1] != bar:
                    return None
                found = area, bar, point
        if q.attr(area, 'Role') not in ('AXRow', 'AXStaticText', 'AXImage', 'AXTextField'):
            children = q.attr(area, 'VisibleChildren')
            if children is None:
                children = q.attr(area, 'Children')
            todo.extend(children or [])
    return found if time.monotonic() <= deadline else None


def _position(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


def scroll(q, win, direction, stop, guard, *, before_dispatch=None):
    error = _interrupted(stop, guard)
    if error:
        return error
    axis = 'HorizontalScrollBar' if direction in ('left', 'right') else 'VerticalScrollBar'
    target = _scroll_target(q, win, stop, axis)
    if stop():
        return 'Stopped.'
    if not target or direction not in ('up', 'down', 'left', 'right'):
        return 'Need exactly one visible, accessible scroll area.'
    area, bar, point = target
    start = q.attr(bar, 'Value')
    if not _position(start):
        return 'Cannot read the scroll position.'
    sign = 1 if direction in ('down', 'right') else -1
    destination = max(0, min(1, start + sign * .2))
    if start == destination:
        return 'Already at the edge.'

    def same_area():
        return (guard() is not False and q.attr(area, axis) == bar and
                q.point(area) == point and q.on_display(win, point) and q.hit(area, point))

    error = _interrupted(stop, same_area)
    if error:
        return error
    if q.attr(bar, 'Value') != start or guard() is False or stop():
        return 'Stopped. The scroll position may have changed.'
    if before_dispatch:
        before_dispatch()
        error = _interrupted(stop, same_area)
        if error:
            return error
        if q.attr(bar, 'Value') != start or stop():
            return 'Stopped. The scroll position may have changed.'
    if q.ax.AXUIElementSetAttributeValue(bar, 'AXValue', destination):
        return 'The app did not confirm scrolling. Check before trying again.'

    def moved():
        value = q.attr(bar, 'Value')
        return _position(value) and sign * (value - start) > 0

    return verify(stop, same_area, moved, 'Could not verify scrolling. Check before trying again.')


def switch_state(q, element):
    # Mixed or unreadable states must never be treated as off.
    value = q.attr(element, 'Value')
    if value in (0, '0', False):
        return False
    if value in (1, '1', True):
        return True


def click(q, app, element, stop, guard, dispatch):
    """The caller revalidates the hit and authorization inside dispatch."""
    error = _interrupted(stop, guard)
    if error:
        return error
    role = q.attr(element, 'Role')
    if not role or q.attr(element, 'Enabled') == False or q.attr(element, 'Hidden'):
        return 'The control is unavailable.'
    field = role in _FIELDS
    window = q.attr(element, 'Window')
    binary = role in ('AXCheckBox', 'AXSwitch')
    if binary:
        initial = switch_state(q, element)
        if initial is None:
            return 'I couldn’t read the switch state.'
    toggle = role in ('AXRadioButton', 'AXTab', 'AXDisclosureTriangle')
    keys = ('Selected', 'Expanded', 'Value') if toggle else ('Selected', 'Expanded', 'Title')
    before = {} if field or binary else {key: q.attr(element, key) for key in keys}
    error = _interrupted(stop, guard)
    if error:
        return error
    if binary and switch_state(q, element) != initial:
        return 'The switch changed. Ask again.'
    status = dispatch()
    if status:
        return status if isinstance(status, str) else 'The app did not confirm the press. Check the control.'

    def changed():
        if (q.attr(element, 'Role') != role or q.attr(element, 'Hidden') or
                q.attr(element, 'Window') != window):
            return False
        if field:
            return q.attr(app, 'FocusedUIElement') == element
        if binary:
            return switch_state(q, element) == (not initial)
        for key, old in before.items():
            if old is not None:
                new = q.attr(element, key)
                if new is not None and new != old:
                    return True
        return False

    return verify(stop, guard, changed,
                  'Control pressed, but no change verified. Check it before retrying.')
