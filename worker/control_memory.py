"""One ephemeral native control reference, shared by pointing, acting and readback.

An overlay coordinate, a label alone, and a provider response cannot authorize a
press. AX references and review stamps never leave this local driver process.
"""
from dataclasses import dataclass
import secrets
import time

import displays
import effects
import ink_target
import steps


@dataclass
class Target:
    token: str
    created: float
    pid: int
    window: object
    document: bytes
    display: tuple
    element: object
    role: str
    labels: tuple
    label: str
    kind: str
    app: str
    crossed: bool = False
    ink_deadline: float = 0
    ink_rect: tuple = ()
    ink_mark: dict | None = None
    last_rect: tuple = ()


def _private(q, app):
    field = q.attr(app, 'FocusedUIElement')
    return field is not None and (
        q.attr(field, 'Role') == 'AXSecureTextField'
        or q.attr(field, 'Subrole') == 'AXSecureTextField'
        or q.attr(field, 'ProtectedContent'))


def _mark(kind, rect, display):
    x, y, w, h = rect
    x, y = x+w/2, y+h/2
    if kind != 'circle':
        y += min(h/2, 12) * (1 if y < display[1]+display[3]/2 else -1)
    return dict(kind=kind, x=x, y=y, width=w, height=h)


def _circle(q, target, app, rect, mark, valid):
    # Keep relative annotation geometry and color only. Never cache a frame.
    if q.attr(app, 'FocusedUIElement') is None:
        target.ink_mark = None
        return mark
    old, cached = target.ink_rect, target.ink_mark
    if cached and old != rect and old[2:] == rect[2:] and 'ink' in cached:
        # The exact same AX control has moved. Translate its local sample
        # immediately, then measure again after the movement settles.
        if not valid():
            return None
        translated = dict(cached,x=cached['x']+rect[0]-old[0],y=cached['y']+rect[1]-old[1])
        target.ink_mark, target.ink_rect = translated, rect
        target.ink_deadline = time.monotonic()+.45
        return translated
    if time.monotonic() < target.ink_deadline:
        if cached and old[2:]==rect[2:]:
            return dict(cached,x=cached['x']+rect[0]-old[0],y=cached['y']+rect[1]-old[1])
        return mark
    target.ink_deadline = time.monotonic()+1.5
    if q.ax.AXUIElementGetPid(app,None)!=(0,target.pid):
        return mark
    from screen_reader import watch_focus, visible
    focus, error = watch_focus(app)
    if error or not focus:
        return mark
    window = visible(target.pid,target.window)
    if not window:
        return mark
    def validate():
        return (valid() and q.ready(False) and watch_focus(app)==(focus,None)
                and visible(target.pid,target.window)==window)
    measured = ink_target.refine(mark,pid=target.pid,window=window,role=target.role,
                                 label=target.label,validate=validate)
    if measured is None or not validate():
        return None
    # A slow color refresh should not turn a small checkmark into a giant
    # circle. Reuse only the same validated geometry, never stale pixels.
    if 'ink' not in measured and getattr(target,'ink_mark',None) and target.ink_rect==rect:
        measured=target.ink_mark
    target.ink_mark, target.ink_rect = measured, rect
    target.ink_deadline=time.monotonic()+1.5
    return measured


class ControlMemory:
    def __init__(self):
        self.target = self.approval = None

    def forget(self, reason='The control changed. Point it out again.'):
        self.target = self.approval = None
        return dict(answer=reason)

    def handle(self, q, request, stop):
        prior = self.target
        result = self._handle(q,request,stop)
        # The window can move between measuring an AX element and validating
        # its pixels. Retry one read only for translation of that same element.
        # Never replay a press or carry a pending approval into a new frame.
        if (request.get('op')!='track' or not prior or self.target or
                request.get('token')!=prior.token or not prior.last_rect or
                stop.is_set() or q.front()!=prior.pid or not q.ready(False)):
            return result
        app = q.ax.AXUIElementCreateApplication(prior.pid)
        current = q.window_rect(prior.element)
        if (not current or current==prior.last_rect or current[2:]!=prior.last_rect[2:]
                or q.attr(app,'FocusedWindow')!=prior.window or _private(q,app)
                or q.context(prior.window)[1]!=prior.document or stop.is_set()):
            return result
        self.target,self.approval=prior,None
        return self._handle(q,request,stop)

    def _handle(self, q, request, stop):
        op = request.get('op')
        if op == 'forget':
            # A delayed dismissal of one mark must not clear its successor.
            if not self.target or request.get('token') != self.target.token:
                return dict(answer='No matching control.')
            return self.forget('Forgot the control.')
        locate = op == 'locate'
        mutate = op in ('on', 'off', 'click')
        if locate:
            self.forget()
            label = request.get('label')
            kind = request.get('kind', 'point')
            if (not isinstance(label, str) or not label.strip() or not label.isprintable()
                    or len(label) > 160 or kind not in ('circle', 'point', 'arrow')):
                return None
        else:
            if not self.target or self.target.token != request.get('token'):
                return dict(answer='Point out the control first.')
            if time.monotonic() - self.target.created > 120:
                return self.forget('That reference expired. Point it out again.')
            if op not in ('state', 'track') and not mutate:
                return self.forget()
            label, kind = self.target.label, self.target.kind
        if mutate:
            stop = q.InputGuard(stop)
        pid = q.front()
        if (stop.is_set() or not q.ready(False) or pid <= 0
                or (not locate and pid != self.target.pid)):
            return None if locate else self.forget()
        app = q.ax.AXUIElementCreateApplication(pid)
        q.ax.AXUIElementSetMessagingTimeout(app, .2)
        win = q.attr(app, 'FocusedWindow')
        if not win or q.attr(win, 'Minimized') != False or _private(q, app):
            return None if locate else self.forget()
        context = q.context(win)
        display = displays.current_bounds(context[0]) if context[0] else None
        if not display or (not locate and
                (win != self.target.window or context[1] != self.target.document)):
            return None if locate else self.forget()

        # Search again to reject aliases, duplicate controls and reused labels.
        resolved = q.click_target('click ' + label, win, stop)
        if not isinstance(resolved, tuple):
            return None if locate else self.forget()
        element, xy, labels, role, _, _, _, risk = resolved
        rect = q.window_rect(element)
        if not rect or xy != (rect[0]+rect[2]/2, rect[1]+rect[3]/2):
            return None if locate else self.forget()
        if locate:
            owner = q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            name = labels[0] or labels[2] or labels[1]
            if not owner or not name.isprintable() or len(name) > 160:
                return None
            self.target = Target(secrets.token_hex(16), time.monotonic(), pid, win,
                                 context[1], display, element, role, labels, name, kind,
                                 str(owner.localizedName()))
        t = self.target
        if (element, role, labels) != (t.element, t.role, t.labels):
            return self.forget()
        # Read-only annotations may follow a window onto a different screen.
        # Existing authorization never travels between displays.
        if display != t.display:
            t.crossed = True
            t.display, t.ink_mark, t.ink_deadline = display, None, 0
            self.approval = None
        if mutate and t.crossed:
            return self.forget('The display changed. Point it out again.')

        def same_window():
            return (not stop.is_set() and q.front() == pid and q.attr(app, 'FocusedWindow') == win
                    and q.attr(win, 'Minimized') == False and not _private(q, app)
                    and q.context(win) == context and displays.current_bounds(context[0]) == display
                    and not stop.is_set())

        def same_control():
            return (same_window() and q.attr(element, 'Window') == win and q.attr(element, 'Role') == role
                    and q.window_rect(element) == rect and q.hit(element, xy)
                    and steps.control_labels(q, element, t.label) == labels and not stop.is_set())

        if not same_window() or q.window_rect(element) != rect or not q.hit(element, xy):
            return self.forget()
        reply = dict(token=t.token, label=t.label, app=t.app)
        if locate or op == 'track':
            if op == 'track' and request.get('kind') in ('circle','point','arrow'):
                t.kind = request['kind']
            mark = _mark(t.kind, rect, display)
            if t.kind == 'circle':
                def valid_mark():
                    return (same_window() and q.window_rect(element)==rect
                            and q.attr(element,'Window')==win and q.attr(element,'Role')==role
                            and q.hit(element,xy) and not q.attr(element,'Hidden')
                            and not q.attr(element,'ProtectedContent')
                            and tuple(str(q.attr(element,k) or '') for k in
                                      ('Title','Description','PlaceholderValue','Help','Identifier'))==labels)
                mark = _circle(q,t,app,rect,mark,valid_mark)
                if mark is None or not displays.contains(display,(mark['x'],mark['y'])):
                    return self.forget()
            t.last_rect=rect
            return dict(reply, overlay=mark, answer='Marked '+t.label+'.')
        # A mark is never consent. Check every hint independently of the
        # ordinary click path, even for explicitly reviewed pronoun requests.
        if risk or any(steps._sensitive(s) for s in labels):
            return self.forget('Name that action and its target directly for review.')
        toggle = role in ('AXSwitch', 'AXCheckBox')
        before = effects.switch_state(q, element) if toggle else None
        if op == 'state':
            if before is None or not same_window():
                return self.forget('I couldn’t verify its current state.')
            return dict(reply, state=before, answer=f'{t.label} is {"on" if before else "off"}.')
        if not same_control():
            return self.forget()
        if before is None and (op != 'click' or toggle):
            return self.forget('I need a switch or checkbox with a readable state.')
        expected = (not before if op == 'click' else op == 'on') if toggle else None
        focus = q.review_focus(app, win, consequential=False)
        if focus is None:
            return self.forget('I couldn’t verify the focused field.')
        stamp = (op, context, rect, focus, before)
        approval, self.approval = self.approval, None
        if 'review' in request or (approval and not request.get('preview')):
            if (not approval or approval[0] != request.get('review') or approval[1] != stamp
                    or time.monotonic() - approval[2] > 45 or request.get('preview')):
                return self.forget('The reviewed control changed or expired. Ask again.')
        if toggle and before == expected:
            return dict(reply, state=before, verified=True,
                        answer=f'{t.label} is already {"on" if before else "off"}.')
        if request.get('preview'):
            nonce = secrets.token_hex(16)
            self.approval = nonce, stamp, time.monotonic()
            text = 'Click '+t.label if op == 'click' else 'Turn '+t.label+' '+op
            return dict(reply, review=nonce, answer=text+' in '+t.app)

        def press():
            if (steps.protected_context(q,win,q.attr(app,'FocusedUIElement'))
                    or not same_control() or q.review_focus(app, win, consequential=False) != focus
                    or (toggle and effects.switch_state(q, element) != before) or stop.is_set()):
                return 'The control changed. Ask again.'
            if role in ('AXTextField', 'AXTextArea', 'AXComboBox'):
                if not effects.ordinary_field(q, element, win):
                    return 'Focus an ordinary field first.'
                return q.ax.AXUIElementSetAttributeValue(element, 'AXFocused', True)
            return q.ax.AXUIElementPerformAction(element, 'AXPress')

        if toggle:
            error = press()
            if error:
                return self.forget(error if isinstance(error, str) else 'Could not confirm the press.')
            error = effects.verify(stop.is_set, same_control, lambda: effects.switch_state(q, element) == expected,
                                   'I couldn’t verify the switch. Check before trying again.')
            if error:
                return self.forget(error)
            return dict(reply, verified=True, state=expected,
                        answer=f'{t.label} is {"on" if expected else "off"}.')
        error = effects.click(q, app, element, stop.is_set, same_window, press)
        if error:
            return self.forget(error)
        return dict(reply, verified=True, answer='Control change verified.')


memory = ControlMemory()
