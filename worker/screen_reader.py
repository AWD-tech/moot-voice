"""A separate, disposable process. All window inspection stays on its main thread."""
import sys,json,time,re,select
from collections import deque
from pathlib import Path
from urllib.parse import unquote, urlsplit
import quick
from quick import ax, q, kit, objc, attr, norm

def frame(o):
    p=attr(o,'Position');sz=attr(o,'Size')
    if p is None or sz is None:return
    ok,p=ax.AXValueGetValue(p,ax.kAXValueCGPointType,None)
    ok2,b=ax.AXValueGetValue(sz,ax.kAXValueCGSizeType,None)
    if ok and ok2 and b.width>1 and b.height>1:
        return (p.x,p.y,b.width,b.height)

def visible(pid):
    windows=q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly|q.kCGWindowListExcludeDesktopElements,0)
    for win in windows or ():
        b=win['kCGWindowBounds']
        if win['kCGWindowOwnerPID']==pid and win['kCGWindowLayer']==0 and b['Width']>40 and b['Height']>32:
            return win['kCGWindowNumber'],tuple(b[k] for k in ('X','Y','Width','Height'))

def clean(t):
    t=' '.join(str(t or '').split())
    if re.search(r'(?i)password|passcode|secret|token|api[ _-]?key|verification code|\b\d{6,}\b|[a-zA-Z0-9_=-]{28}',t):return ''
    return t[:160]

def accessible(win,deadline):
    todo=deque([win]);n=0
    while todo and n<650 and time.monotonic()<deadline:
        o=todo.popleft();n+=1
        role=attr(o,'Role')
        if not role or attr(o,'Subrole')=='AXSecureTextField':continue
        if role in ('AXButton','AXCheckBox','AXRadioButton','AXLink','AXPopUpButton','AXMenuButton','AXTab','AXTextField','AXTextArea','AXComboBox','AXDisclosureTriangle','AXMenuItem','AXSwitch','AXStaticText','AXImage','AXHeading'):
            title=attr(o,'Title') or attr(o,'Description') or attr(o,'PlaceholderValue')
            if not title and role=='AXStaticText':title=attr(o,'Value')
            title=clean(title)
            b=frame(o) if title else None
            if b and b[3]<280:yield (title,b)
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
    """Return a display name and (only for a local AXDocument) a file path."""
    try:
        url=urlsplit(document)
    except ValueError:
        return '',None
    path=Path(unquote(url.path) if url.scheme else document)
    if path.suffix.casefold()=='.pdf':
        local=url.scheme in ('','file') and url.netloc in ('','localhost') and path.is_absolute()
        return clean(path.name),path if local else None
    # A window title is a display hint only. Never open a path taken from it.
    if url.scheme=='file' or (not url.scheme and path.is_absolute()):return '',None
    match=re.match(r'(.+?\.pdf)(?:$|\s+[–—\-(|])',title,re.I)
    return (clean(Path(match[1]).name),None) if match else ('',None)

def preview_title():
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
            if not box or not any(all(abs(value-b[key])<3 for value,key in zip(
                box,('X','Y','Width','Height'))) for b in bounds):continue
            name,_=pdf_reference(str(attr(win,'Document') or ''),str(attr(win,'Title') or ''))
            if name:names.append(name)
            if len(names)>1:return "Several PDFs are open in Preview. Bring one to the front."
    if names:return f"Preview has {names[0]} open."
    return "I can’t identify an open PDF. Bring a PDF window to the front."

def preview_page(path,title):
    """Bounded fallback when Preview exposes a local file but OCR is unavailable."""
    try:
        if not path or path.is_symlink() or not path.is_file() or path.stat().st_size>32*1024*1024:
            return ''
        doc=q.PDFDocument.alloc().initWithURL_(kit.NSURL.fileURLWithPath_(str(path)))
        if not doc or doc.isLocked() or not doc.allowsCopying():return ''
        count=doc.pageCount()
        # Do not guess a page on multi-page documents.
        match=re.search(r'\bpage\s+(\d+)\s+(?:of|/)\s*(\d+)\b',title,re.I)
        if count!=1 and (not match or int(match[2])!=count):return ''
        number=int(match[1]) if match else 1
        if not 1<=number<=count:return ''
        text=doc.pageAtIndex_(number-1).string() or ''
        return '\n'.join(filter(None,map(clean,text[:5000].splitlines())))[:1700]
    except (OSError,ValueError,AttributeError):
        return ''

class Reader:
    live=False
    last=None
    referent=None
    change="No change yet."
    def __init__(self):
        self.items=[]
        self.error=""
        self.name=""
        self.title=""
        self.vision=[]
        self.sampled=0
    def sample(self,brief=False):
        pid=quick.front()
        owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        name=str(owner.localizedName()) if owner else "Desktop"
        self.items=[]
        self.error=''
        self.name=name
        self.title=''
        self.pid=pid
        self.window=visible(pid)
        if not self.window:
            self.error="Focus an app window first."
            return
        if quick.ready(False):
            app=ax.AXUIElementCreateApplication(pid)
            ax.AXUIElementSetMessagingTimeout(app,.15)
            win=attr(app,'FocusedWindow') or attr(app,'MainWindow') or (attr(app,'Windows') or [None])[0]
            if attr(attr(app,'FocusedUIElement'),'Subrole')=='AXSecureTextField':
                self.error="Screen reading paused in a secure field."
                return
            if win:
                self.title=clean(attr(win,'Title'))
                self.items=list(accessible(win,time.monotonic()+(.18 if brief else .38)))
        if not quick.ready(False) and not q.CGPreflightScreenCaptureAccess():
            self.error="Allow Moot in Privacy & Security → Accessibility or Screen & System Audio Recording."


    def ocr(self):
        if not self.window or not q.CGPreflightScreenCaptureAccess():return []
        # Exclude other apps, our microphone, and our own annotations.
        import Vision
        number,(x,y,w,h)=self.window
        try:
            from capture import window_image
            image=window_image(number,w,h)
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
                b=obs.boundingBox()
                results.append((t,(x+w*b.origin.x,y+h*(1-b.origin.y-b.size.height),w*b.size.width,h*b.size.height)))
        return results[:220]

    def pdf(self,read):
        # Resolve the focused window on every turn. This works without a
        # usable display capture and never enumerates documents on disk.
        if not quick.ready(False):
            self.live=False
            return dict(answer="Allow Accessibility for Moot to identify the open PDF.",restart=True)
        pid=quick.front()
        app=ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app,.15)
        win=attr(app,'FocusedWindow') or attr(app,'MainWindow')
        def secure():
            return attr(attr(app,'FocusedUIElement'),'Subrole')=='AXSecureTextField'
        if secure():return dict(answer="Screen reading paused in a secure field.")
        owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if read and (not owner or owner.bundleIdentifier()!='com.apple.Preview'):
            return dict(answer="Bring the PDF to the front in Preview to read it.")
        if not win:return dict(answer="Bring the PDF to the front in Preview." if read else preview_title())
        def reference():
            return str(attr(win,'Document') or ''),str(attr(win,'Title') or '')
        doc,title=reference()
        name,path=pdf_reference(doc,title)
        if not name:return dict(answer="Bring the PDF to the front in Preview." if read else preview_title())
        def current():
            return (quick.front()==pid and (attr(app,'FocusedWindow') or attr(app,'MainWindow'))==win
                    and not secure() and reference()==(doc,title))
        changed=dict(answer="The active document changed. Ask again.")
        if not current():return changed
        if not read:return dict(answer=f"{name} is open.")

        # Read the identified current Preview page without waiting for screen pixels.
        text=preview_page(path,title) if path else ''
        if not current():return changed
        # Keep one-shot PDF inspection separate from the active watch session.
        probe=Reader()
        probe.window=visible(pid)
        if probe.window and not text:
            try:
                x,y,w,h=probe.window[1]
                lines=[t for t,(_,top,_,_) in probe.ocr() if top>y+min(72,h*.12) and t!=name]
                if visible(pid)!=probe.window:return changed
                text='\n'.join(lines)[:1700]
            except Exception:
                text=''
        if not current():return changed
        if not current():return changed
        if text:return dict(answer=f"{name}\n{text}")
        return dict(answer=f"{name} is open. I couldn’t read the page. Check Screen Recording for Moot.")

    def refresh(self,brief=False):
        self.sample(brief)
        self.vision=[]
        if self.error:
            self.last=self.referent=None
            self.change="No change yet."
            return
        if (not self.items and not self.title) or (not brief and len(self.items)<3):
            self.vision=self.ocr()
        if quick.front()!=self.pid or visible(self.pid)!=self.window:
            self.error="The window changed. Try again."
            self.items=[];self.vision=[]
            self.last=self.referent=None
            self.change="No change yet."
            return
        self.sampled=time.monotonic()
        labels=tuple(dict.fromkeys(t for t,b in self.items+self.vision))[:180]
        # Only resolve “that” against a unique, still-visible item in this window.
        current=(self.name,labels)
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
        self.last=current

    def ink_box(self,box,target):
        # An AX row often includes the entire horizontal gutter. Anchor the mark
        # to the actual glyphs when Vision finds one label inside that row.
        if box['width'] <= max(96,len(target)*11):return box
        try:
            words=self.ocr()
        except Exception:
            return box
        within=[m for m in locate(words,target)
                if abs(m['x']-box['x']) <= box['width']/2 and
                   abs(m['y']-box['y']) <= box['height']/2]
        if len(within)==1 and within[0]['width']<box['width']:
            return within[0]
        return box

    def handle(self,op,target='',kind=''):
        if op in ('pdf_title','pdf_read'):return self.pdf(op=='pdf_read')
        if op in ('watch','summary','read','changes') or time.monotonic()-self.sampled>.4 or quick.front()!=self.pid or self.error or self.window!=visible(self.pid):
            # Never serve the previous answer, even if the window ID is unchanged.
            self.refresh(brief=(op=='summary' and not self.live))
            if self.error=="The window changed. Try again." and op=='watch':
                time.sleep(.16)
                self.refresh()
        if self.error:
            if self.error.startswith("Allow Moot"):
                self.live=False
                return dict(answer=self.error,restart=True)
            return dict(answer=self.error)
        if op=='watch':
            self.live=True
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
                if not self.vision:self.vision=self.ocr()
                matches=locate(self.vision,target)
            if len(matches)>1:return dict(answer="Several matches. Name a unique label.")
            if not matches:return dict(answer="I couldn’t find that label in "+self.name+".")
            mark=self.ink_box(matches[0],target) if self.items and not self.vision else matches[0]
            if kind in ('point','arrow'):
                bounds=q.CGDisplayBounds(q.CGMainDisplayID())
                direction=1 if mark['y'] < bounds.size.height/2 else -1
                # Keep the tip on the label edge and the pointer off the letters.
                mark['y']+=direction*min(12,mark['height']/2)
            if quick.front()!=self.pid or visible(self.pid)!=self.window:return dict(answer="The window moved. Try again.")
            self.referent=(self.window[0],target)
            return dict(overlay=dict(kind=kind,**mark),answer="Marked "+target+".")
        if op=='cursor':
            pos=q.CGEventGetLocation(q.CGEventCreate(None))
            candidates=sorted((w*h,t) for t,(x,y,w,h) in self.items+self.vision if x<=pos.x<=x+w and y<=pos.y<=y+h)
            self.referent=(self.window[0],candidates[0][1]) if candidates else None
            return dict(answer=candidates[0][1] if candidates else 'No visible label under your pointer.')
        if op=='read' and not self.vision:self.vision=self.ocr()
        if quick.front()!=self.pid or visible(self.pid)!=self.window:
            return dict(answer="The window changed. Try again.")
        labels=list(dict.fromkeys(t for t,b in self.vision+self.items))
        if op=='summary':
            # Keep content in the first sentence, which the compact panel displays.
            chrome={'close','minimize','zoom','full screen','enter full screen','toolbar'}
            text=[s for s in dict.fromkeys([self.title]+labels)
                  if s and s!=self.name and s.casefold() not in chrome]
            if text:
                summary=', '.join(text[:6])
                if len(summary)>190:summary=summary[:187].rsplit(' ',1)[0]+'…'
                return dict(answer=self.name+" shows "+summary)
        if not labels:return dict(answer=self.name+" is in front. No readable labels.")
        return dict(answer=self.name+". "+'\n'.join(labels)[:1800])

def dispatch(reader,line):
    try:reply=reader.handle(**json.loads(line))
    except Exception as exc:
        reader=Reader()
        reply={'answer':'Screen unavailable. '+type(exc).__name__}
    print(json.dumps(dict(reply,watching=reader.live)),flush=True)
    # Keep only imports warm. Outside watch mode discard all titles, labels,
    # screen coordinates and references before accepting another request.
    return reader if reader.live else Reader()

if __name__=='__main__':
    reader=Reader()
    while True:
        ready=select.select([sys.stdin],[],[],1.3 if reader.live else None)[0]
        with objc.autorelease_pool():
            if not ready:
                try:reader.refresh()
                except Exception:
                    reader.error='Unable to refresh. Check screen permissions.'
                    reader.last=reader.referent=None;reader.items=[];reader.vision=[]
                continue
            line=sys.stdin.readline()
            if not line:break
            reader=dispatch(reader,line)
            del line
