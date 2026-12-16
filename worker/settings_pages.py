"""Explicit read-only System Settings navigation and AX guidance on macOS.
Route names informed by https://github.com/ssbozy/macos-settings-urls
"""
from collections import deque
import re
import time

BUNDLE='com.apple.systempreferences'
AX='Accessibility-Settings.extension?'
# Each route opens a category page only, never a dialog, preference control,
# personal account, app history, network, photo library or access list.
PAGES=[
    ('General','systempreferences.GeneralSettings','Software Update','Language & Region','About','Storage','Date & Time'),
    ('Appearance','Appearance-Settings.extension','Highlight color','Show scroll bars','Icon & widget style'),
    ('Accessibility','Accessibility-Settings.extension','VoiceOver','Zoom','Display','Motion','Hover Text'),
    ('VoiceOver',AX+'VoiceOver','VoiceOver','Open VoiceOver Utility','VoiceOver Training'),
    ('Zoom',AX+'Zoom','Zoom style','Use keyboard shortcuts to zoom'),
    ('Hover Text',AX+'HoverText','Hover Typing','Hover Text'),
    ('Display',AX+'Display','Increase contrast','Reduce transparency','Invert colors'),
    ('Motion',AX+'Motion','Reduce motion','Dim flashing lights'),
    ('Read & Speak',AX+'SpokenContent','Speak selection','System voice'),
    ('Audio Descriptions',AX+'Descriptions','Play audio descriptions when available'),
    ('Audio',AX+'Audio','Play stereo audio as mono','Background sounds'),
    ('Captions',AX+'Captions','Style','Prefer closed captions and SDH'),
    ('Live Captions',AX+'LiveCaptions','Live Captions','Font','Font size'),
    ('Voice Control',AX+'VoiceControl','Voice Control','Language','Microphone','Overlay'),
    ('Keyboard',AX+'Keyboard','Full Keyboard Access','Sticky Keys','Slow Keys'),
    ('Pointer Control',AX+'PointerControl','Double-click speed','Mouse Keys','Head pointer'),
    ('Switch Control',AX+'SwitchControl','Switch Control','Panel Editor','Typing'),
    ('Live Speech',AX+'LiveSpeech','Live Speech','Voice','Language'),
    ('Siri',AX+'Siri','Type to Siri'),
    ('Shortcut',AX+'Shortcut','VoiceOver','Zoom','Display','Motion','Hover Text'),
    ('Menu Bar','ControlCenter-Settings.extension','Automatically hide and show the menu bar','Menu bar size','Allow tinting of the menu bar'),
    ('Desktop & Dock','Desktop-Settings.extension','Magnification','Position on screen','Size','Automatically hide and show the Dock'),
    ('Lock Screen','Lock-Screen-Settings.extension','Start Screen Saver when inactive','Turn display off on battery when inactive','Require password after screen saver begins or display is turned off'),
    ('Trackpad','Trackpad-Settings.extension','Point & Click','Scroll & Zoom'),
    ('Language & Region','Localization-Settings.extension','Region','Preferred Languages'),
]
_ROUTES={p[0]:p[1:] for p in PAGES}
_TOGGLES=('AXSwitch','AXCheckBox')


def _words(value):
    return ' '.join(re.findall('[a-z0-9]+',str(value or '').casefold().replace('&',' and ')))


def parse(text):
    """Only an exact, direct request may select an allowlisted page."""
    if not isinstance(text,str) or len(text)>220 or not text.isprintable():return
    phrase=text.strip(' .!?')
    phrase=re.sub(r'^(?:please |(?:can|could|would) you )+','',phrase,flags=re.I)
    opened=re.fullmatch(r'(?:open|show|go to) (?:the )?(.+?) (?:system )?(?:settings|preferences)',phrase,re.I)
    guided=re.fullmatch(r'(?:show me where to (?:change|find|adjust)|where (?:is|can i change)|point to|find) (?:the )?(.+?)(?: in (?:system )?settings)?',phrase,re.I)
    if not (opened or guided):return
    sought=_words((opened or guided)[1])
    if opened:
        for title in _ROUTES:
            if sought==_words(title):return dict(page=title,target='')
    # Prefer a named option on its own page over a navigation row.
    found=[(title,label) for title,(_, *labels) in _ROUTES.items() for label in labels if _words(label)==sought]
    if guided and not phrase.lower().endswith('settings') and len(sought.split())<2:return
    if len(found)==1:
        title,label=found[0]
        return dict(page=title,target=label)


def _belongs(q,node,win):
    # SwiftUI labels and rows in Settings frequently omits AXWindow. Only accept
    # such labels after a focused-window traversal and actual global hit-test.
    # This read-only exception never applies to an action or a switch.
    owner=q.attr(node,'Window')
    if owner is not None:return owner==win
    if q.attr(node,'Role') not in ('AXStaticText','AXButton','AXRadioButton'):return False
    err,pid=q.ax.AXUIElementGetPid(win,None)
    return not err and pid>0 and q.ax.AXUIElementGetPid(node,None)==(0,pid)


def _find(win,labels,stopped):
    import quick as q
    from screen_reader import frame
    import displays
    bounds=frame(win)
    if not bounds:return
    x,y,w,h=bounds
    names={_words(label):label for label in labels}
    todo=deque([win])
    end=time.monotonic()+1.4
    matches={}
    while todo:
        if stopped() or time.monotonic()>end:return
        item=todo.popleft()
        role=q.attr(item,'Role')
        if role in ('AXOutline','AXToolbar','AXTextField','AXTextArea','AXSheet') or q.attr(item,'Hidden'):continue
        rect=frame(item)
        if rect and rect[0]+rect[2]<x+w*.25:continue
        if rect and item!=win and 0<rect[3]<150:
            left,top,width,height=rect
            point=(left+width/2,top+height/2)
            if x+w*.25<point[0]<x+w and y+38<point[1]<y+h:
                keys=('Title','Description','Value') if role=='AXStaticText' else ('Title','Description')
                for key in keys:
                    label=names.get(_words(q.attr(item,key)))
                    if not label:continue
                    if label==q.attr(win,'Title') and role not in _TOGGLES:continue
                    if (_belongs(q,item,win) and displays.current_bounds(point=point)
                            and q.hit(item,point)):
                        matches.setdefault(label,[]).append((item,point,role,key,rect))
                    break
        children=q.attr(item,'VisibleChildren')
        if children is None:children=q.attr(item,'Children')
        if children:
            if len(children)>400:return
            todo.extend(children)
    for label in labels:
        choices=matches.get(label,[])
        controls=[a for a in choices if a[2] in _TOGGLES]
        candidates=controls or choices
        if len(candidates)==1:return label,candidates[0]


def open_page(action,stop):
    """Navigate once. Never press a control or change a preference."""
    import quick as q
    import displays
    from screen_reader import frame
    fail=dict(answer='I couldn’t verify that setting. Check System Settings.')
    if not isinstance(action,dict) or set(action)!={'page','target'}:return fail
    title,label=action['page'],action['target']
    if type(title) is not str or title not in _ROUTES or type(label) is not str:return fail
    path,*labels=_ROUTES[title]
    if label and label not in labels:return fail
    if not q.ready(False):return dict(answer='Allow Accessibility to locate settings.')
    guard=q.InputGuard(stop)
    workspace=q.kit.NSWorkspace.sharedWorkspace()
    before=workspace.frontmostApplication()
    if not before or guard.is_set():return fail
    url=q.kit.NSURL.URLWithString_('x-apple.systempreferences:com.apple.'+path)
    if guard.is_set() or not workspace.openURL_(url):return fail
    end=time.monotonic()+6
    pid=prior=None
    while time.monotonic()<end:
        q.kit.NSRunLoop.currentRunLoop().runUntilDate_(q.kit.NSDate.dateWithTimeIntervalSinceNow_(.10))
        if guard.is_set():return fail
        owner=workspace.frontmostApplication()
        if not owner:return fail
        if owner.bundleIdentifier()!=BUNDLE:
            if pid or owner.processIdentifier()!=before.processIdentifier():return fail
            continue
        if pid and pid!=owner.processIdentifier():return fail
        pid=owner.processIdentifier()
        app=q.ax.AXUIElementCreateApplication(pid)
        q.ax.AXUIElementSetMessagingTimeout(app,.15)
        win=q.attr(app,'FocusedWindow')
        if not win:continue
        if q.attr(win,'Sheets') or q.attr(win,'Modal'):return fail
        if _words(q.attr(win,'Title'))!=_words(title):
            prior=None
            continue
        found=_find(win,[label] if label else labels,guard.is_set)
        if not found:
            prior=None
            continue
        name,(node,point,role,key,rect)=found
        stamp=(win,node,rect,name,role,frame(win),displays.current_bounds(point=point))
        if stamp!=prior:
            prior=stamp
            continue
        value=q.attr(node,'Value') if role in _TOGGLES else None
        if (guard.is_set() or q.front()!=pid or q.attr(app,'FocusedWindow')!=win
            or _words(q.attr(win,'Title'))!=_words(title) or q.attr(win,'Sheets') or q.attr(win,'Modal')
            or not stamp[-1] or frame(win)!=stamp[-2] or displays.current_bounds(point=point)!=stamp[-1]
            or not _belongs(q,node,win) or frame(node)!=rect or q.attr(node,'Hidden')
            or _words(q.attr(node,key))!=_words(name) or q.attr(node,'Role')!=role
            or not q.hit(node,point) or guard.is_set()):return fail
        answer=f'{title} — {name}.'
        if value in (0,1,'0','1') and q.attr(node,'Value')==value:
            answer=f'{name} is '+('on.' if int(value) else 'off.')
        return dict(answer=answer,setting=name,role=role,overlay=dict(kind='point',x=point[0],y=point[1]))
    return fail
