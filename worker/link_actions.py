"""Reviewed public documentation navigation. Only exact HTTPS routes are eligible."""
from collections import deque
import re
import secrets
import time
from urllib.parse import urlsplit

import steps

# Only ordinary public documentation routes. No free-form path segments,
# account IDs, parameters, credentials, deep links, resources or file types.
_INFO = (r'about|learn|learning|docs?|documentation|reference|guides?|tutorials?|help|'
         r'faq|manual|support|getting-started|overview|examples|index|introduction|'
         r'quickstart|standards|software|projects|community-resources|command-line|'
         r'features|news|history|specification|resources|book|domains')
_LOCALE = r'(?:en|es|de|fr|it|pt|ja|zh|ko|nl|sv|da|pl|tr|hi|ar|uk|fi|no|ru)'
_DOCUMENT = re.compile(rf'/(?:{_LOCALE}/)?(?:(?:category|tools|help|docs?|reference|guide|manual)/)?'
                       rf'(?:{_INFO})(?:\.html?)?')
_PRIVATE = {'admin','account','accounts','api','auth','bank','billing','checkout','corp',
            'home','internal','intranet','invalid','lan','local','localhost','mail','onion',
            'payment','portal','private','secure','signin','test','vpn','wallet','xn--'}
_offer=None


def parse(text):
    m=re.fullmatch(r'open (?:the )?(.+?) link[.!?]?',text.strip(),re.I)
    if m:return m[1]


def _url(value):
    raw=str(value or '')
    if not re.fullmatch(r'https://[a-z0-9.-]+(?:/[a-zA-Z0-9._/-]*)?',raw):return
    url=urlsplit(raw)
    host=url.netloc
    parts=host.split('.')
    if (len(host)>253 or len(parts)<2 or not re.fullmatch('[a-z]{2,24}',parts[-1])
            or any(p in _PRIVATE or p.startswith('xn--') or not re.fullmatch(
                '[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',p) for p in parts)
            or host.endswith(('.nip.io','.sslip.io','.localtest.me','.home.arpa'))
            or '//' in url.path):
        return
    return host,url.path.rstrip('/') or '/'


def _source(url):
    return bool(url and (url[1]=='/' or re.fullmatch('/'+_LOCALE,url[1]) or _DOCUMENT.fullmatch(url[1])))


def _same_site(left,right):
    return left.removeprefix('www.')==right.removeprefix('www.')


def _allowed(source,destination):
    return bool(_source(source) and destination and _same_site(source[0],destination[0])
                and source[1]!=destination[1] and _DOCUMENT.fullmatch(destination[1]))


def document(q,win):
    """Chromium sometimes publishes the document only on its web area."""
    direct=q.attr(win,'Document')
    if direct:return str(direct)
    todo=deque([win])
    found=[]
    end=time.monotonic()+.45
    while todo:
        if time.monotonic()>end:return
        node=todo.popleft()
        role=q.attr(node,'Role')
        if role=='AXWebArea':
            found.append(str(q.attr(node,'URL') or ''))
        elif role not in ('AXStaticText','AXLink','AXImage','AXButton','AXTextField','AXTextArea'):
            todo.extend(q.attr(node,'Children') or [])
    if len(found)==1:return found[0]


def _target(q,label,stop):
    pid=q.front()
    if pid<=0 or stop.is_set():return
    owner=q.kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if not owner or owner.bundleIdentifier() not in ('com.google.Chrome','com.apple.Safari'):return
    app=q.ax.AXUIElementCreateApplication(pid)
    q.ax.AXUIElementSetMessagingTimeout(app,.2)
    win=q.attr(app,'FocusedWindow')
    if not win or steps.protected_context(q,win,q.attr(app,'FocusedUIElement')):return
    source=_url(document(q,win))
    if not _source(source):return
    todo=deque([(win,False)])
    deadline=time.monotonic()+1.8
    hits=[]
    while todo:
        if stop.is_set() or time.monotonic()>deadline:return
        node,inside=todo.popleft()
        role=q.attr(node,'Role')
        if role in ('AXStaticText','AXImage','AXButton','AXTextField','AXTextArea'):continue
        subrole=q.attr(node,'Subrole')
        if role in ('AXSheet','AXDialog','AXAlert','AXSecureTextField') or subrole in (
                'AXSecureTextField','AXApplicationDialog','AXApplicationAlertDialog'):return
        if role=='AXWebArea':
            if inside or _url(q.attr(node,'URL'))!=source:continue
            inside=True
        if role=='AXForm' or subrole=='AXLandmarkForm':continue
        if role=='AXLink' and inside:
            name=q.attr(node,'Title') or q.attr(node,'Description')
            if not name or q.norm(name)!=q.norm(label):continue
            point=q.point(node)
            if not point or not q.on_display(win,point) or not q.hit(node,point):continue
            exact=str(q.attr(node,'URL') or '')
            url=_url(exact)
            if (not _allowed(source,url) or q.attr(node,'Window')!=win or q.attr(node,'Hidden')
                    or q.attr(node,'Enabled')!=True or q.attr(node,'ProtectedContent')
                    or q.attr(node,'HasPopup') or q.attr(node,'Download')
                    or any(steps._sensitive(q.attr(node,k) or '') for k in ('Title','Description','Help'))):return
            hits.append((pid,app,win,node,point,source,url,q.context(win),exact))
        elif role!='AXLink':
            children=q.attr(node,'VisibleChildren')
            if children is None:children=q.attr(node,'Children')
            if children:todo.extend((child,inside) for child in children)
    if len(hits)==1:return hits[0]


def perform(q,action,stop):
    global _offer
    previous,_offer=_offer,None
    failed='No unique safe public documentation link. No action taken.'
    if stop.is_set() or not q.ready(False):return failed
    if action.get('op')=='preview':
        label=action.get('label')
        if not isinstance(label,str) or not re.fullmatch(r'[a-zA-Z0-9 &.-]{1,60}',label) or steps._sensitive(label):return failed
        target=_target(q,label,stop)
        if not target or stop.is_set():return failed
        token=secrets.token_hex(16)
        _offer=(token,time.monotonic(),label,target)
        return dict(label='Open '+label+' at '+target[8],token=token)
    if (action.get('op')!='open' or not previous or previous[0]!=action.get('token')
            or time.monotonic()-previous[1]>45):return 'Review the link again.'
    target=previous[3]
    pid,app,win,node,point,source,url,context,exact=target
    current=_target(q,previous[2],stop)
    # Fonts can move a link's center after page load. Keep the original
    # reviewed hit, require the same AX link at both points, then use AXPress.
    # Never post a mouse event to a cached coordinate.
    if (not current or current[:4]!=target[:4] or current[5:]!=target[5:]
            or q.front()!=pid or q.attr(app,'FocusedWindow')!=win
            or q.context(win)!=context or _url(document(q,win))!=source
            or str(q.attr(node,'URL') or '')!=exact or not q.hit(node,point) or not q.hit(node,current[4])
            or steps.protected_context(q,win,q.attr(app,'FocusedUIElement')) or stop.is_set()):
        return 'Link changed. Review again.'
    unknown='Could not verify navigation. Check the browser.'
    # AX may time out after the browser accepted a navigation. Never repeat
    # the press. Only an observed destination can establish success.
    q.ax.AXUIElementPerformAction(node,'AXPress')
    deadline=time.monotonic()+5
    matched=False
    while time.monotonic()<deadline:
        if stop.is_set() or q.front()!=pid:return unknown
        focused=q.attr(app,'FocusedWindow')
        if focused and focused!=win:return unknown
        actual=_url(document(q,win)) if focused else None
        if actual and not _same_site(actual[0],source[0]):return unknown
        arrived=(actual and actual[1]==url[1] and q.attr(win,'Title') and
                 q.context(win)!=context and not steps.protected_context(q,win,q.attr(app,'FocusedUIElement')))
        if arrived and matched and q.front()==pid and q.attr(app,'FocusedWindow')==win and not stop.is_set():
            return 'Link navigation verified.'
        if actual and actual[1] not in (source[1],url[1]):return unknown
        matched=bool(arrived)
        time.sleep(.08)
    return unknown
