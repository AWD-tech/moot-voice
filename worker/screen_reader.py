"""A separate, disposable process. All window inspection stays on its main thread."""
import sys,json,time,re,select
from collections import deque
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote, urlsplit
import displays, quick
from quick import ax, q, kit, objc, attr, norm

CHANGED="The window changed. Try again."
SECURE="Screen reading paused in a secure field."
DOCUMENT_CHANGED="The active document changed. Ask again."
WATCH_FOCUS="Screen reading paused. I couldn’t verify keyboard focus."
WATCH_ACCESS="Allow Moot in Privacy & Security → Accessibility to check for secure fields before reading."

def frame(o):
    p=attr(o,'Position');sz=attr(o,'Size')
    if p is None or sz is None:return
    ok,p=ax.AXValueGetValue(p,ax.kAXValueCGPointType,None)
    ok2,b=ax.AXValueGetValue(sz,ax.kAXValueCGSizeType,None)
    if ok and ok2 and b.width>1 and b.height>1:
        return (p.x,p.y,b.width,b.height)

def focused_window(app):
    win=attr(app,'FocusedWindow') or attr(app,'MainWindow')
    if win:return None if attr(win,'Minimized') else win
    # Some panels have no key window. A sole visible AX window is unambiguous.
    windows=[w for w in attr(app,'Windows') or () if not attr(w,'Minimized')]
    return windows[0] if len(windows)==1 else None

def watch_focus(app):
    # attr() intentionally collapses AX errors for optional attributes. A
    # protected-field check must instead distinguish timeout from no value.
    code,item=ax.AXUIElementCopyAttributeValue(app,'AXFocusedUIElement',None)
    if code or item is None:return None,WATCH_FOCUS
    for key in ('Role','Subrole','ProtectedContent'):
        code,value=ax.AXUIElementCopyAttributeValue(item,'AX'+key,None)
        if code and (key=='Role' or code not in (ax.kAXErrorAttributeUnsupported,ax.kAXErrorNoValue)):
            return None,WATCH_FOCUS
        if not code and ((key=='ProtectedContent' and value) or value=='AXSecureTextField'):
            return None,SECURE
    return item,None


def protected(element):
    return bool(element and (attr(element,'Subrole')=='AXSecureTextField'
                             or attr(element,'Role')=='AXSecureTextField'
                             or attr(element,'ProtectedContent')))

def visible(pid,win=None):
    """Only return a capture ID that belongs to this focused window."""
    if pid<=0:return
    expected=frame(win) if win else None
    if win and not expected:return
    windows=q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly|q.kCGWindowListExcludeDesktopElements,0)
    matches=[]
    for entry in windows or ():
        if entry['kCGWindowOwnerPID']!=pid or entry.get('kCGWindowAlpha',1)<=0:continue
        if entry['kCGWindowLayer']!=0 and not expected:continue
        rect=tuple(entry['kCGWindowBounds'][k] for k in ('X','Y','Width','Height'))
        if rect[2]<=40 or rect[3]<=32:continue
        if expected and any(abs(a-b)>=3 for a,b in zip(rect,expected)):continue
        matches.append((entry,rect))
    if matches and win:
        title=attr(win,'Title')
        if len(matches)>1:
            matches=[(e,r) for e,r in matches if title and e.get('kCGWindowName')==title]
        elif title and matches[0][0].get('kCGWindowName') not in (None,'',title):
            return
    if len(matches)==1:
        entry,rect=matches[0]
        return entry['kCGWindowNumber'],rect

def clean(t):
    t=' '.join(str(t or '').split())
    if re.search(r'(?i)password|passcode|secret|token|api[ _-]?key|verification code|\b\d{6,}\b|[a-zA-Z0-9_=-]{28}',t):return ''
    return t[:160]

def accessible(win,deadline,states=None):
    todo=deque([win]);n=0
    while todo and n<650 and time.monotonic()<deadline:
        o=todo.popleft();n+=1
        role=attr(o,'Role')
        if (not role or attr(o,'Hidden') or role=='AXSecureTextField' or attr(o,'Subrole')=='AXSecureTextField'
                or attr(o,'ProtectedContent')):continue
        if role in ('AXButton','AXCheckBox','AXRadioButton','AXLink','AXPopUpButton','AXMenuButton','AXTab','AXTextField','AXTextArea','AXComboBox','AXDisclosureTriangle','AXMenuItem','AXSwitch','AXStaticText','AXImage','AXHeading'):
            title=attr(o,'Title') or attr(o,'Description') or attr(o,'PlaceholderValue')
            if not title and role=='AXStaticText':title=attr(o,'Value')
            title=clean(title)
            b=frame(o) if title else None
            if b and b[3]<280:
                if states is not None and role in ('AXCheckBox','AXSwitch'):
                    value=attr(o,'Value')
                    if value in (0,1,'0','1'):
                        states.append((title,int(value),b))
                yield (title,b)
            if role!='AXHeading':continue
        children=attr(o,'VisibleChildren')
        if children is None:children=attr(o,'Children')
        if children:todo.extend(children[:650])

def locate(items,target):
    target=norm(target)
    for candidate in dict.fromkeys([target,re.sub(r' (?:button|tab|link|field|icon|checkbox|menu|switch)$','',target)]):
        if not candidate:continue
        matches=[]
        for label,(x,y,w,h) in items:
            if norm(label)!=candidate:continue
            pt=(x+w/2,y+h/2)
            if not any(abs(pt[0]-a['x'])<8 and abs(pt[1]-a['y'])<8 for a in matches):
                matches.append(dict(x=pt[0],y=pt[1],width=w,height=h))
        if matches:return matches
    return []

def pdf_reference(document,title):
    """Use AXDocument as a display hint only. Never return a file path."""
    try:
        url=urlsplit(document)
    except ValueError:
        return '',None
    path=Path(unquote(url.path) if url.scheme else document)
    if path.suffix.casefold()=='.pdf':
        return clean(path.name),None
    # A window title is a display hint only. Never open a path taken from it.
    if url.scheme=='file' or (not url.scheme and path.is_absolute()):return '',None
    match=re.match(r'(.+?\.pdf)(?:$|\s+[–—\-(|])',title,re.I)
    return (clean(Path(match[1]).name),None) if match else ('',None)

def preview_title(display=None):
    """Only identify a single visible Preview PDF. Do not read background text."""
    names=[]
    windows=q.CGWindowListCopyWindowInfo(
        q.kCGWindowListOptionOnScreenOnly|q.kCGWindowListExcludeDesktopElements,0) or []
    for owner in kit.NSRunningApplication.runningApplicationsWithBundleIdentifier_('com.apple.Preview'):
        if owner.isHidden():continue
        pid=owner.processIdentifier()
        bounds=[w['kCGWindowBounds'] for w in windows
                if w['kCGWindowOwnerPID']==pid and w['kCGWindowLayer']==0]
        if not bounds:continue
        app=ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app,.12)
        for win in attr(app,'Windows') or []:
            if attr(win,'Minimized'):continue
            box=frame(win)
            if display and not displays.intersection(box,display):continue
            if not box or not any(all(abs(value-b[key])<3 for value,key in zip(
                box,('X','Y','Width','Height'))) for b in bounds):continue
            name,_=pdf_reference(str(attr(win,'Document') or ''),str(attr(win,'Title') or ''))
            if name:names.append(name)
            if len(names)>1:return "Several PDFs are open in Preview. Bring one to the front."
    if names:return f"Preview has {names[0]} open."
    return "I can’t identify an open PDF. Bring a PDF window to the front."

class Reader:
    def __init__(self):
        self.live=False
        self.discard('')

    def discard(self,error):
        # Purge live labels and watch history together. A later “what changed?”
        # must never read out a label from a previous window or a secure field.
        if error in (SECURE,WATCH_ACCESS,WATCH_FOCUS):self.live=False
        self.pid=-1
        self.app=self.win=self.window=self.display=self.focus=None
        self.identity=None
        self.screen_only=False
        self.scope=None
        self.items=[]
        self.error=error
        self.name=""
        self.title=""
        self.vision=[]
        self.captured=False
        self.switches={}
        self.current_switches=[]
        self.last=self.referent=None
        self.change="No change yet."

    def match(self):
        # Do not fall through to another window when AX cannot disambiguate.
        if self.app is not None and not self.win and attr(self.app,'Windows'):return
        match=visible(self.pid,self.win)
        if match:return match
        if self.win:return (None,frame(self.win))  # AX labels still work without pixels.

    def document(self):
        # Compare full tab identity without retaining a raw document path or URL.
        title=str(attr(self.win,'Title') or '')
        document=str(attr(self.win,'Document') or '')
        return clean(title),sha256((title+'\0'+document).encode()).digest()

    def validate(self):
        if quick.front()!=self.pid:return CHANGED
        if self.screen_only and (quick.ready(False) or not q.CGPreflightScreenCaptureAccess()):return CHANGED
        if self.app is not None:
            if not quick.ready(False):return WATCH_ACCESS if self.live else CHANGED
            if focused_window(self.app)!=self.win:return CHANGED
            focus,error=watch_focus(self.app)
            if error:return error
            if focus!=self.focus or self.document()[1]!=self.identity:return CHANGED
        if self.match()!=self.window:return CHANGED
        if self.display and displays.current_bounds(self.window[1])!=self.display:return CHANGED

    def onscreen(self,items):
        for text,rect in items:
            x,y,w,h=rect
            center=(x+w/2,y+h/2)
            if not displays.contains(self.window[1],center) or not displays.contains(self.display,center):continue
            clipped=displays.intersection(rect,self.window[1])
            clipped=displays.intersection(clipped,self.display)
            if clipped:yield text,clipped

    def sample(self,brief=False):
        pid=quick.front()
        if pid<=0:
            self.error="No foreground app detected."
            return
        owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        name=str(owner.localizedName()) if owner else "Desktop"
        self.items=[];self.vision=[];self.current_switches=[]
        self.error=''
        self.name=name
        self.title=''
        self.pid=pid
        self.app=self.win=self.display=self.identity=self.focus=None
        self.screen_only=not quick.ready(False)
        if not self.screen_only:
            self.app=ax.AXUIElementCreateApplication(pid)
            ax.AXUIElementSetMessagingTimeout(self.app,.15)
            self.win=focused_window(self.app)
            self.focus,self.error=watch_focus(self.app)
            if self.error:return
            self.title,self.identity=self.document()
        else:
            self.error=WATCH_ACCESS
            return
        self.window=self.match()
        if not self.window:
            self.error=f"{name} is in front. I couldn’t identify one visible window."
            return
        if self.window[1]:
            self.display=displays.current_bounds(self.window[1])
            if not self.display:
                self.error=f"{name} is in front. Its window isn’t on an active display."
                return
            if self.win:
                self.items=list(self.onscreen(accessible(self.win,time.monotonic()+(.18 if brief else .38),
                                                        self.current_switches if self.live else None)))

    def ocr(self):
        if not self.window or self.window[0] is None or not q.CGPreflightScreenCaptureAccess():return []
        # Exclude other apps, our microphone, and our own annotations.
        import Vision
        number,(x,y,w,h)=self.window
        try:
            from capture import window_image
            image=window_image(number,w,h,pid=self.pid,bounds=self.window[1])
        except (AttributeError,RuntimeError,TypeError):
            return []
        if image is None:return []
        req=Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        req.setUsesLanguageCorrection_(False)
        handler=Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(image,{})
        ok,_=handler.performRequests_error_([req],None)
        results=[]
        if ok:
            for obs in req.results() or ():
                choices=obs.topCandidates_(1)
                if not choices or choices[0].confidence()<.5:continue
                t=clean(choices[0].string())
                if not t:continue
                results.append((t,displays.vision_rect(self.window[1],obs.boundingBox())))
        return list(self.onscreen(results))[:220] if q.CGPreflightScreenCaptureAccess() else []

    def pdf(self,read):
        # Resolve the focused window on every turn. This works without a
        # usable display capture and never enumerates documents on disk.
        if not quick.ready(False):
            self.live=False
            return dict(answer="Allow Accessibility for Moot to identify the open PDF.",restart=True)
        pid=quick.front()
        if pid<=0:return dict(answer="No foreground app detected.")
        app=ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app,.15)
        win=focused_window(app)
        focus,error=watch_focus(app)
        if error:
            self.discard(error)
            return dict(answer=error)
        owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if read and (not owner or owner.bundleIdentifier()!='com.apple.Preview'):
            return dict(answer="Bring the PDF to the front in Preview to read it.")
        def reference():
            return str(attr(win,'Document') or ''),str(attr(win,'Title') or '')
        doc,title=reference()
        name,_=pdf_reference(doc,title)
        def current():
            return (quick.front()==pid and quick.ready(False) and watch_focus(app)==(focus,None)
                    and focused_window(app)==win and reference()==(doc,title))
        changed=dict(answer=DOCUMENT_CHANGED)
        if not current():return changed
        if not name:
            if read:return dict(answer="Bring the PDF to the front in Preview.")
            display=displays.current_bounds(frame(win) if win else None)
            background=preview_title(display)
            return dict(answer=background) if current() else changed
        if not read:return dict(answer=f"{name} is open.")

        # The visible page region is the complete scope. Never open a document
        # path supplied by another application or read text outside the viewport.
        text=''
        if not current():return changed
        # Keep one-shot PDF inspection separate from the active watch session.
        probe=Reader()
        probe.pid=pid
        probe.window=visible(pid,win)
        if probe.window:
            try:
                x,y,w,h=probe.window[1]
                probe.display=displays.current_bounds(probe.window[1])
                if not probe.display or not current():return changed
                lines=[t for t,(_,top,_,_) in probe.ocr() if top>y+min(72,h*.12) and t!=name]
                if visible(pid,win)!=probe.window or displays.current_bounds(probe.window[1])!=probe.display:return changed
                text='\n'.join(lines)[:1700]
            except Exception:
                text=''
        if not current():return changed
        if text:return dict(answer=f"{name}\n{text}")
        return dict(answer=f"{name} is open. I couldn’t read the page. Check Screen Recording for Moot.")

    def refresh(self,brief=False,read=False):
        self.sample(brief)
        self.vision=[]
        self.captured=False
        if self.error:
            self.discard(self.error)
            return
        if read or (not self.items and not self.title) or (not brief and len(self.items)<3):
            if not self.capture_text():return
        elif not self.valid():return
        labels=tuple(dict.fromkeys(t for t,b in self.items+self.vision))[:180]
        # Only resolve “that” against a unique, still-visible item in this window.
        current=(self.name,labels)
        scope=(self.pid,self.win,self.window[0],self.display,self.identity)
        if self.scope and scope!=self.scope:
            self.referent=None
            self.change=(f"Switched from {self.last[0]} to {self.name}." if self.last[0]!=self.name
                         else "The focused window changed.")
            self.last=None
        self.scope=scope
        if self.referent and (self.window[0]!=self.referent[0] or self.referent[1] not in labels):
            self.referent=None
        if self.last and current!=self.last:
            previous,old=self.last
            added=[t for t in labels if t not in old]
            gone=[t for t in old if t not in labels]
            if previous!=self.name:self.change=f"Switched from {previous} to {self.name}."
            elif added:
                self.change="Now visible in "+self.name+" — "+", ".join(added[:5])
                self.referent=(self.window[0],added[0]) if len(added)==1 else None
            elif gone:self.change="No longer visible — "+", ".join(gone[:5])
            else:self.change="The order of the visible labels changed."
        if self.live:
            switches={}
            for label,value,rect in self.current_switches:
                if not list(self.onscreen([(label,rect)])):continue
                # Duplicate captions are ambiguous. Never pick one by order.
                switches[label]=value if label not in switches else None
            changed=[key for key,value in switches.items() if value is not None
                     and self.switches.get(key) is not None and self.switches[key]!=value]
            if self.last==current and len(changed)==1:
                key=changed[0]
                self.change=key+(' is on.' if switches[key] else ' is off.')
                self.referent=(self.window[0],key)
            self.switches=switches
        self.last=current

    def valid(self):
        error=self.validate()
        if error:self.discard(error)
        return not error

    def capture_text(self):
        if not self.valid():return False
        if self.captured:return True
        self.vision=self.ocr()
        self.captured=True
        return self.valid()

    def ink_box(self,box,target):
        # An AX row often includes the entire horizontal gutter. Anchor the mark
        # to the actual glyphs when Vision finds one label inside that row.
        if box['width'] <= max(96,len(target)*11):return box
        if not self.capture_text():return
        within=[m for m in locate(self.vision,target)
                if abs(m['x']-box['x']) <= box['width']/2 and
                   abs(m['y']-box['y']) <= box['height']/2]
        if len(within)==1 and within[0]['width']<box['width']:
            return within[0]
        return box

    def handle(self,op,target='',kind=''):
        if op=='center_color':
            import visual_questions
            self.sample(brief=True)
            if self.error:
                self.discard(self.error)
                return dict(answer=self.error)
            return dict(answer=visual_questions.center(self))
        if op in ('pdf_title','pdf_read'):
            result=self.pdf(op=='pdf_read')
            if result['answer'] in (SECURE,DOCUMENT_CHANGED):self.discard(result['answer'])
            return result
        if op=='changes' and not self.live and self.error in (SECURE,WATCH_ACCESS,WATCH_FOCUS):
            return dict(answer=self.error)
        if op=='watch':self.live=True
        # A window ID can outlive many tab, focus and content changes.
        self.refresh(brief=(op=='summary' and not self.live),read=op in ('read','extract'))
        if self.error==CHANGED and op=='watch':
            time.sleep(.16)
            self.refresh()
        if self.error:
            if op=='watch':self.live=False
            if self.error.startswith("Allow Moot"):
                self.live=False
                return dict(answer=self.error,restart=True)
            return dict(answer=self.error)
        if op=='extract':
            import visual_questions
            return dict(answer=visual_questions.extract((text for text,_ in self.items+self.vision),target))
        if op=='watch':
            return dict(answer="Watching "+self.name+" locally. Ask “What changed?” or say “Stop watching”.")
        if op=='changes':
            answer=self.change
            self.change="No new changes."
            return dict(answer=answer)
        if op=='find':
            if target.casefold() in ('it','this','that','what changed','the change','the new item'):
                if not self.referent:return dict(answer="Name the visible label you want to mark.")
                target=self.referent[1]
            matches=locate(self.items,target)
            if not matches:
                if not self.vision and not self.capture_text():return dict(answer=self.error)
                matches=locate(self.vision,target)
            if len(matches)>1:return dict(answer="Several matches. Name a unique label.")
            if not matches:return dict(answer="I couldn’t find that label in "+self.name+".")
            mark=self.ink_box(matches[0],target) if self.items and not self.vision else matches[0]
            if not mark:return dict(answer=self.error)
            if kind=='circle' and self.app is not None and self.focus is not None:
                import ink_target
                def safe():
                    return self.valid() and watch_focus(self.app)==(self.focus,None)
                if safe():
                    mark=ink_target.refine(mark,pid=self.pid,window=self.window,
                                           label=target,validate=safe)
                    if not mark:return dict(answer=self.error or CHANGED)
            if kind in ('point','arrow'):
                bounds=self.display
                direction=1 if mark['y'] < bounds[1]+bounds[3]/2 else -1
                # Keep the tip on the label edge and the pointer off the letters.
                mark['y']+=direction*min(12,mark['height']/2)
            if not self.valid():return dict(answer=self.error)
            self.referent=(self.window[0],target)
            return dict(overlay=dict(kind=kind,**mark),answer="Marked "+target+".")
        if op=='cursor':
            pos=q.CGEventGetLocation(q.CGEventCreate(None))
            if not self.valid():return dict(answer=self.error)
            candidates=sorted((w*h,t) for t,(x,y,w,h) in self.items+self.vision if x<=pos.x<=x+w and y<=pos.y<=y+h)
            self.referent=(self.window[0],candidates[0][1]) if candidates else None
            return dict(answer=candidates[0][1] if candidates else 'No visible label under your pointer.')
        labels=list(dict.fromkeys(t for t,b in self.vision+self.items))
        if op=='summary':
            # Keep content in the first sentence, which the compact panel displays.
            chrome={'close','minimize','zoom','full screen','enter full screen','toolbar'}
            text=[s for s in dict.fromkeys([self.title]+labels)
                  if s and s!=self.name and (s==self.title or s.casefold() not in chrome)]
            if text:
                summary=', '.join(text[:6])
                if len(summary)>190:summary=summary[:187].rsplit(' ',1)[0]+'…'
                return dict(answer=self.name+" shows "+summary)
        if not labels:return dict(answer=self.name+" is in front. No readable labels.")
        return dict(answer=self.name+" — "+'\n'.join(labels)[:1800])

def dispatch(reader,line):
    request_id=None
    try:
        message=json.loads(line)
        request_id=message.pop('requestID',None)
        reply=reader.handle(**message)
    except Exception as exc:
        reader=Reader()
        reply={'answer':'Screen unavailable. '+type(exc).__name__}
    print(json.dumps(dict(reply,watching=reader.live,requestID=request_id)),flush=True)
    # Keep only imports warm. Outside watch mode discard all titles, labels,
    # screen coordinates and references before accepting another request.
    return reader if reader.live else Reader()

def poll_watch(reader,sampled):
    if not reader.live:return sampled
    try:
        # Inspect focus more often than the expensive label/OCR pass.
        if reader.window and time.monotonic()-sampled < (.6 if reader.items else 1.3):
            error=reader.validate()
            if not error:return sampled
            if error in (SECURE,WATCH_ACCESS,WATCH_FOCUS):
                reader.discard(error)
                return sampled
        reader.refresh()
        return time.monotonic()
    except Exception:
        reader.live=False
        reader.discard('Unable to refresh. Check screen permissions.')
        return sampled
    finally:
        # Never transmit labels, field values or coordinates without a query.
        if not reader.live:print('{"event":"watchStopped"}',flush=True)

if __name__=='__main__':
    reader=Reader()
    if '--signal-ready' in sys.argv:print('ready',flush=True)
    sampled=0.
    while True:
        ready=select.select([sys.stdin],[],[],.22 if reader.live else None)[0]
        with objc.autorelease_pool():
            if not ready:
                sampled=poll_watch(reader,sampled)
                continue
            line=sys.stdin.readline()
            if not line:break
            reader=dispatch(reader,line)
            del line
