"""Keyboard equivalents for readable native fields. No global shortcuts or held keys."""
import re
import secrets
import time

import effects

_review = None


def parse(text):
    match = re.fullmatch(r'(?:press|hit) (?:the )?(.{1,60})', text.casefold())
    if not match:
        return
    name = ' '.join(re.sub(r'[+–-]', ' ', match[1]).split())
    name = name.removesuffix(' key').removesuffix(' arrow')
    name = re.sub(r'^(?:cmd|command) ', 'command ', name)
    return name if name in ('left','right','shift left','shift right','command a','home','end',
                             'command left','command right','command shift left','command shift right') else ''


def destination(string, selection, key):
    """Index the same UTF-16 composed characters as Cocoa. Never split a surrogate."""
    n = string.length()
    start, size = selection
    end = start + size
    if key == 'command a':return (0,n)
    if key == 'home':return (0,0)
    if key == 'end':return (n,0)
    if key.startswith('command '):
        # Do not guess the active end of an existing selection.
        if size:return
        row = string.lineRangeForRange_((start,0))
        left, right = row.location, row.location+row.length
        while right>left and string.characterAtIndex_(right-1) in (10,13):right-=1
        dest = left if key.endswith('left') else right
    elif size:
        if key.startswith('shift'):return
        return (start if key=='left' else end,0)
    elif key.endswith('left'):
        if start==0:return (start,0)
        dest = string.rangeOfComposedCharacterSequenceAtIndex_(start-1).location
    elif key.endswith('right'):
        if start==n:return (start,0)
        char = string.rangeOfComposedCharacterSequenceAtIndex_(start)
        dest = char.location+char.length
    else:return
    return (min(start,dest),abs(start-dest)) if 'shift' in key else (dest,0)


def handle(q, action, stop):
    global _review
    key=action.get('key','')
    saved,_review=_review,None
    if not key or parse('press '+key)!=key:return 'Unsupported field shortcut.'
    if not q.ready(False):return 'Allow Accessibility first.'
    guard=q.InputGuard(stop)
    pid=q.front()
    if pid<=0:return 'Focus an editable field first.'
    app=q.ax.AXUIElementCreateApplication(pid)
    q.ax.AXUIElementSetMessagingTimeout(app,.2)
    win=q.attr(app,'FocusedWindow')
    snap=effects.field_stamp(q,app,win)
    if not snap:return 'Focus a readable, ordinary text field first.'
    field,selection,digest=snap
    context=q.context(win)
    point=q.point(field)
    def current():
        return (not guard.is_set() and q.front()==pid and q.attr(app,'FocusedWindow')==win and
                q.context(win)==context and q.attr(app,'FocusedUIElement')==field and
                point and point==q.point(field) and q.on_display(win,point) and q.hit(field,point)
                and not guard.is_set())
    target=(pid,win,context,point,snap,key)
    if not current():return 'The focused field changed or is not visible.'
    if action.get('preview'):
        owner=q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if not owner:return 'Focus the intended app first.'
        nonce=secrets.token_hex(16)
        _review=(nonce,time.monotonic(),target)
        return dict(nonce=nonce,app=str(owner.localizedName()))
    if (not saved or saved[0]!=action.get('nonce') or time.monotonic()-saved[1]>45 or saved[2]!=target):
        return 'The reviewed field or selection changed. Ask again.'
    value=q.attr(field,'Value')
    if not isinstance(value,str) or effects.field_stamp(q,app,win)!=snap:return 'The field changed.'
    import hashlib
    if hashlib.sha256(value.encode('utf-16-le')).digest()!=digest:return 'The field changed.'
    new=destination(q.kit.NSString.stringWithString_(value),selection,key)
    if new is None:return 'Collapse the selection first.'
    if new==selection:return 'Already at that position.'
    change=q.ax.AXValueCreate(q.ax.kAXValueCFRangeType,new)
    if not change or not current() or effects.field_stamp(q,app,win)!=snap or guard.is_set():
        return 'Field or selection changed. No key sent.'
    if q.ax.AXUIElementSetAttributeValue(field,'AXSelectedTextRange',change):
        return 'That field did not accept the shortcut.'
    return effects.verify(guard.is_set,current,
        lambda:effects.field_stamp(q,app,win)==(field,new,digest),
        'I couldn’t verify the selection. Check the field.') or 'Selection verified.'
