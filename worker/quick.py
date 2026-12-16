"""Direct macOS controls. Never post a click to a guessed coordinate."""
import ApplicationServices as ax
import Quartz as q
import AppKit as kit

import objc, time, re, os
from collections import deque

def attr(o,key):
    if o is not None:
        code,value=ax.AXUIElementCopyAttributeValue(o,'AX'+key,None)
        if not code:return value

def norm(s):
    return ' '.join(re.findall(r'\w+',str(s).casefold()))

def point(o):
    p,s=attr(o,'Position'),attr(o,'Size')
    if p is None or s is None:return
    ok,p=ax.AXValueGetValue(p,ax.kAXValueCGPointType,None)
    ok2,s=ax.AXValueGetValue(s,ax.kAXValueCGSizeType,None)
    if ok and ok2 and s.width>1 and s.height>1:return p.x+s.width/2,p.y+s.height/2

def hit(o,xy):
    code,h=ax.AXUIElementCopyElementAtPosition(ax.AXUIElementCreateSystemWide(),*xy,None)
    if code:return False
    for i in range(6):
        if h is None:return False
        if h==o:return True
        h=attr(h,'Parent')
    return False

def front():
    kit.NSRunLoop.currentRunLoop().runUntilDate_(kit.NSDate.dateWithTimeIntervalSinceNow_(0.002))
    a=kit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return a.processIdentifier() if a else -1

def find(win,target,stop):
    start=time.monotonic(); todo=deque([win]);matches=[];n=0
    while todo:
        if stop.is_set() or time.monotonic()-start>0.65 or n>1100:return []
        o=todo.popleft();n+=1
        role=attr(o,'Role')
        if role in ('AXButton','AXCheckBox','AXRadioButton','AXLink','AXPopUpButton','AXMenuButton','AXTab','AXTextField','AXTextArea','AXComboBox','AXDisclosureTriangle','AXMenuItem','AXSwitch'):
            names=[attr(o,k) for k in ('Title','Description','PlaceholderValue')]
            if target in [norm(t) for t in names if t] and attr(o,'Enabled')!=False:
                xy=point(o)
                if xy and hit(o,xy):
                    matches.append((o,xy))
                    if len(matches)>1:return matches
        if role not in ('AXStaticText','AXImage','AXButton','AXTextField','AXTextArea','AXLink'):
            children=attr(o,'VisibleChildren')
            if children is None:children=attr(o,'Children')
            if children:todo.extend(children)
    return matches

def window_rect(win):
    pos,size=attr(win,'Position'),attr(win,'Size')
    if pos is None or size is None:return
    ok,p=ax.AXValueGetValue(pos,ax.kAXValueCGPointType,None)
    ok2,s=ax.AXValueGetValue(size,ax.kAXValueCGSizeType,None)
    if not (ok and ok2):return
    r=q.CGRectIntersection(q.CGRectMake(p.x,p.y,s.width,s.height),q.CGDisplayBounds(q.CGMainDisplayID()))
    if r.size.width>20 and r.size.height>20:return r

def locate_text(win,names,stop):
    # Limit OCR to the visible part of the foreground window, never save frames.
    if not q.CGPreflightScreenCaptureAccess():return
    import Vision
    r=window_rect(win)
    if r is None:return
    import screen_reader
    from capture import window_image
    visible=screen_reader.visible(front())
    if not visible:return
    number,(x,y,w,h)=visible
    if abs(r.origin.x-x)>3 or abs(r.origin.y-y)>3 or abs(r.size.width-w)>3 or abs(r.size.height-h)>3:return
    image=window_image(number,w,h)
    if image is None:return
    req=Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setUsesLanguageCorrection_(False)
    handler=Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(image,{})
    ok,_=handler.performRequests_error_([req],None)
    if not ok:return
    hits={k:[] for k in names}
    for observation in req.results() or []:
        choices=observation.topCandidates_(1)
        if not choices or choices[0].confidence()<.7:continue
        key=norm(choices[0].string())
        if key not in hits:continue
        box=observation.boundingBox()
        xy=(r.origin.x+(box.origin.x+box.size.width/2)*r.size.width,r.origin.y+(1-box.origin.y-box.size.height/2)*r.size.height)
        if hit(win,xy):hits[key].append(xy)
    if any(len(hits[k])!=1 for k in names) or stop.is_set():return
    return [hits[k][0] for k in names]

def exact_visual(app,win,pid,action,stop):
    click=re.fullmatch(r'click\s+(?:on\s+)?(?:the\s+)?(.+?)\s*(?: button| link)?[.!]?',action,re.I)
    drag=re.fullmatch(r'drag\s+(?:the\s+)?(.+?)\s+(?:onto|to)\s+(?:the\s+)?(.+?)[.!]?',action,re.I)
    if not (click or drag):return
    names=[norm(t) for t in (click or drag).groups()]
    names=[re.sub(r'^(blue|red|green|yellow|orange|purple|gray|grey) ','',t) for t in names]
    if len(set(names))!=len(names) or any(len(t)<3 for t in names):return
    coords=locate_text(win,names,stop)
    if not coords:return
    if stop.is_set() or front()!=pid or attr(app,'FocusedWindow')!=win or not all(hit(win,p) for p in coords):
        return 'Target changed. Please try again.'
    if not q.CGPreflightPostEventAccess():return 'Allow Accessibility for Moot.'
    def post(kind,pt):
        event=q.CGEventCreateMouseEvent(None,kind,pt,q.kCGMouseButtonLeft)
        q.CGEventSetIntegerValueField(event,q.kCGMouseEventClickState,1)
        q.CGEventPost(q.kCGHIDEventTap,event)
    xy=coords[0]
    post(q.kCGEventLeftMouseDown,xy)
    try:
        if drag:
            for i in range(1,16):
                if stop.is_set() or front()!=pid:return 'Stopped.'
                xy=tuple(a+(b-a)*i/15 for a,b in zip(*coords))
                post(q.kCGEventLeftMouseDragged,xy)
                time.sleep(.012)
    finally:post(q.kCGEventLeftMouseUp,xy)
    return 'Drag sent.' if drag else 'Click sent.'

def ready(prompt=False):
    return bool(ax.AXIsProcessTrustedWithOptions({ax.kAXTrustedCheckOptionPrompt:prompt}))

def desktop_answer(query):
    # Only normal on-screen windows in the current Space. No titles or images leave the Mac.
    with objc.autorelease_pool():
        if query=='permissions':
            access=ready(False)
            recording=q.CGPreflightScreenCaptureAccess()
            info=['Window counts work locally.']
            info.append('Screen Recording is on.' if recording else 'Enable Screen & System Audio Recording to read screen text.')
            info.append('Accessibility is on.' if access else 'Enable Accessibility to click and type.')
            if not (access and recording):info.append('Use System Settings → Privacy & Security → Moot under each permission.')
            return ' '.join(info)
        if query=='read':
            from screen_reader import Reader
            return Reader().handle('read')['answer']
        kit.NSRunLoop.currentRunLoop().runUntilDate_(kit.NSDate.dateWithTimeIntervalSinceNow_(.01))
        workspace=kit.NSWorkspace.sharedWorkspace()
        apps={a.processIdentifier():a for a in workspace.runningApplications() if a.activationPolicy()==0}
        if query=='active':
            current=workspace.frontmostApplication()
            return (str(current.localizedName())+' is in front.') if current else 'No foreground app detected.'
        windows=q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly|q.kCGWindowListExcludeDesktopElements,0)
        if windows is None:return 'macOS could not return the current window list.'
        names=[]
        for w in windows:
            p=w['kCGWindowOwnerPID']
            if p not in apps or w['kCGWindowLayer']!=0 or w.get('kCGWindowAlpha',1)<=0:continue
            b=w['kCGWindowBounds']
            if b['Width']<40 or b['Height']<32:continue
            names.append(str(apps[p].localizedName()))
        from collections import Counter
        counts=Counter(names)
        total=len(names)
        noun='window' if total==1 else 'windows'
        line=f'{total} app {noun} on this desktop.'
        if query=='count':return f'{total} {noun}.'
        if query=='apps':line=f'{len(counts)} apps with windows on this desktop.'
        titles=[name+(' ×'+str(num) if num>1 else '') for name,num in counts.items()]
        return line+(' '+', '.join(titles)+'.' if titles else '')

def running_apps(name):
    """Prefer an exact app name. Only accept unambiguous speech aliases."""
    apps = [a for a in kit.NSWorkspace.sharedWorkspace().runningApplications()
            if a.activationPolicy() == 0]
    key = norm(name)
    matches = [a for a in apps if norm(a.localizedName()) == key]
    if not matches and key in ('code x', 'codex'):
        matches = [a for a in apps if a.bundleIdentifier() == 'com.openai.codex']
    return matches


def choose_window(app, verb):
    focused = attr(app,'FocusedWindow') or attr(app,'MainWindow')
    if not verb:
        return focused
    windows = [w for w in attr(app,'Windows') or []
               if attr(w,'Subrole') == 'AXStandardWindow']
    if verb == 'restore':
        minimized = [w for w in windows if attr(w,'Minimized')]
        if len(minimized) == 1:
            return minimized[0]
        if minimized:
            return None
    if focused is not None:
        return focused
    visible = [w for w in windows if attr(w,'Minimized') == False]
    if len(visible) == 1:
        return visible[0]
    if len(windows) == 1:
        return windows[0]


class WindowReference:
    """One short-lived AX reference, independent of the multi-step review target."""
    def __init__(self):
        self.saved=None

    def identify(self,request=None):
        import uuid
        self.saved=None
        target=(request or {}).get('name')
        verb=(request or {}).get('verb')
        if target:
            apps=running_apps(target)
            if not apps:return 'I can’t find '+target+'.'
            if len(apps)>1:return 'More than one app matches '+target+'.'
            owner=apps[0]
            pid=owner.processIdentifier()
        else:
            pid=front()
            owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if not owner or pid==os.getppid() or owner.bundleIdentifier()=='local.moot.voice':
            return 'Which app?' if verb else {'name':'Desktop','ref':None}
        name=str(owner.localizedName() or 'Desktop')
        if not ready(False):return {'name':name,'ref':None}
        app=ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app,.25)
        window=choose_window(app,verb)
        if not window or (not target and front()!=pid):
            if verb:return 'I couldn’t identify one '+name+' window.'
            return {'name':name,'ref':None}
        token=uuid.uuid4().hex
        self.saved=(token,time.monotonic(),owner,window)
        return {'name':name,'ref':token}

    def act(self,action,stop):
        missing='That window is no longer available.'
        if not self.saved or not isinstance(action,dict):return missing
        token,stamp,owner,window=self.saved
        if token!=action.get('ref') or time.monotonic()-stamp>120 or owner.isTerminated():return missing
        if not ready(False):return 'Allow Accessibility for Moot.'
        app=ax.AXUIElementCreateApplication(owner.processIdentifier())
        ax.AXUIElementSetMessagingTimeout(app,.2)
        if not any(w==window for w in attr(app,'Windows') or []):return missing
        if stop.is_set():return 'Stopped.'
        verb=action.get('verb')
        if verb=='menu':
            from menu_actions import perform as send_menu
            error=send_menu(owner.processIdentifier(),window,action.get('menu'),stop.is_set)
            return error or 'Menu action sent.'
        if verb=='verify':
            return 'ready' if front()==owner.processIdentifier() and (attr(app,'FocusedWindow') or attr(app,'MainWindow'))==window else missing
        if verb=='hide':return 'Hidden.' if owner.hide() else 'I couldn’t hide that app.'
        if verb not in ('minimize','restore'):return 'Unsupported action.'
        minimized=verb=='minimize'
        if minimized and attr(window,'FullScreen'):
            return 'That window is full screen.'
        if attr(window,'Minimized')!=minimized:
            if stop.is_set():return 'Stopped.'
            error=ax.AXUIElementSetAttributeValue(window,'AXMinimized',minimized)
            if error and attr(window,'Minimized')!=minimized:
                # Only try the actual AX button if the property is unsupported.
                # A timeout may already have triggered the animation.
                button=attr(window,'MinimizeButton') if minimized and error in (-25205,-25206) else None
                if not button or attr(button,'Enabled')!=True or stop.is_set():
                    return 'I couldn’t change that window.'
                if ax.AXUIElementPerformAction(button,'AXPress'):
                    return 'I couldn’t minimize that window.'
            for _ in range(30):
                if stop.is_set():return 'Stopped.'
                if attr(window,'Minimized')==minimized:break
                time.sleep(.035)
            else:return 'I couldn’t verify the change.'
        if minimized:return 'Minimized.'
        if stop.is_set():return 'Stopped.'
        if owner.isHidden():owner.unhide()
        if not owner.activateWithOptions_(kit.NSApplicationActivateIgnoringOtherApps):return 'I couldn’t focus it.'
        ax.AXUIElementPerformAction(window,'AXRaise')
        for _ in range(20):
            if stop.is_set():return 'Stopped.'
            if (front()==owner.processIdentifier() and attr(window,'Minimized')==False
                    and (attr(app,'FocusedWindow') or attr(app,'MainWindow'))==window):
                return 'Restored.'
            time.sleep(.035)
        return 'I couldn’t verify that window is in front.'


window_reference=WindowReference()

previous_target=None

def perform(action,stop,check=False,visual=False):
    if check=='identify':return window_reference.identify(action)
    if check=='reference':return window_reference.act(action,stop)
    if isinstance(check,str) and check.startswith("local/"):return desktop_answer(check[6:])
    with objc.autorelease_pool():
        if not ready(check is True):
            return 'Allow Moot in System Settings → Privacy & Security → Accessibility, then try again.'
        pid=front()
        if pid<=0:return 'Focus the target app first.'
        app=ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app,0.25)
        win=attr(app,'FocusedWindow') or attr(app,'MainWindow')
        global previous_target
        if check=='remember':
            previous_target=(pid,win) if win else None
            return 'ready' if previous_target else 'Focus a window first.'
        if check=='verify':
            return 'ready' if previous_target and previous_target==(pid,win) else 'The target window changed. Ask again.'
        if check:
            return 'Direct controls ready.' if win else 'Accessibility is on. Focus an app with a window.'
        window_cmd=re.fullmatch(r'(minimi[sz]e|hide|show|open|switch to|focus)\s+(.+)',action,re.I)
        if window_cmd:
            verb=window_cmd[1].lower()
            name=re.sub(r'^(the |my )| (app|application|window)$','',norm(window_cmd[2]))
            owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            if name not in ('window','current','current window','this','this window','app','active','active window'):
                apps=running_apps(name)
                if not apps and verb in ('open','show','focus','switch to'):
                    import pathlib
                    paths=[f for root in ('/Applications','/System/Applications','/System/Applications/Utilities',os.path.expanduser('~/Applications')) for f in pathlib.Path(root).glob('*.app') if norm(f.stem)==name]
                    if len(paths)==1 and not stop.is_set():
                        ok=kit.NSWorkspace.sharedWorkspace().openURL_(kit.NSURL.fileURLWithPath_(str(paths[0])))
                        return 'Opened '+paths[0].stem+'.' if ok else 'Could not open that app.'
                if len(apps)!=1:return 'Cannot find a unique running app called '+name+'.'
                owner=apps[0]
            if not owner or stop.is_set():return 'Stopped.'
            if verb=='hide':return 'Hidden.' if owner.hide() else 'Could not hide this app.'
            if verb.startswith('minimi'):
                app=ax.AXUIElementCreateApplication(owner.processIdentifier())
                window=attr(app,'FocusedWindow') or attr(app,'MainWindow')
                if not window:return 'No active window for '+str(owner.localizedName())+'.'
                if stop.is_set():return 'Stopped.'
                rc=ax.AXUIElementSetAttributeValue(window,'AXMinimized',True)
                return 'Minimized '+str(owner.localizedName())+'.' if not rc else 'This window cannot be minimized.'
            # Activating a running app alone can leave its only window in the Dock.
            target=ax.AXUIElementCreateApplication(owner.processIdentifier())
            ax.AXUIElementSetMessagingTimeout(target,.2)
            windows=[w for w in attr(target,'Windows') or [] if attr(w,'Subrole')=='AXStandardWindow']
            if windows and all(attr(w,'Minimized') for w in windows):
                if len(windows)>1:return 'Several windows are minimized. Which one?'
                if stop.is_set():return 'Stopped.'
                if ax.AXUIElementSetAttributeValue(windows[0],'AXMinimized',False):
                    return 'I couldn’t restore that window.'
            if stop.is_set():return 'Stopped.'
            if not owner.activateWithOptions_(kit.NSApplicationActivateIgnoringOtherApps):
                return 'Could not switch apps.'
            for _ in range(24):
                if stop.is_set():return 'Stopped.'
                if front()==owner.processIdentifier() and (not windows or any(attr(w,'Minimized')==False for w in windows)):
                    return 'Focused '+str(owner.localizedName())+'.'
                time.sleep(.035)
            return 'I couldn’t verify the app is in front.'
        if not win:return 'Focus the target window first.'
        if pid==os.getppid():return 'Focus another app before sending a desktop action.'
        if visual:return exact_visual(app,win,pid,action,stop)
        if action.lower().startswith('type '):
            field=attr(app,'FocusedUIElement')
            if attr(field,'Role') not in ('AXTextField','AXTextArea','AXComboBox') or attr(field,'Subrole')=='AXSecureTextField':return 'Focus a regular text field first.'
            text=action.split(maxsplit=1)[1]
            if stop.is_set() or front()!=pid or attr(app,'FocusedUIElement')!=field:return 'Stopped.'
            rc=ax.AXUIElementSetAttributeValue(field,'AXSelectedText',text)
            if not rc:return 'Text inserted.'
            if rc not in (-25205,-25206,-25200):return 'Text field did not accept typing.'
            return None
        scroll=re.fullmatch(r'scroll (up|down)(?: a little)?[.!]?',action,re.I)
        if scroll:
            xy=point(win)
            if not xy or not hit(win,xy):return None
            event=q.CGEventCreateScrollWheelEvent(None,q.kCGScrollEventUnitLine,1,6 if scroll[1].lower()=='up' else -6)
            q.CGEventSetLocation(event,xy)
            if stop.is_set() or front()!=pid:return 'Stopped.'
            q.CGEventPostToPid(pid,event)
            return 'Scroll sent.'
        m=re.fullmatch(r'(?:(right|double)[ -])?click\s+(?:on\s+)?(?:the\s+)?(.+)',action,re.I)
        if not m:return None
        target=norm(m[2])
        target=re.sub(r' (?:button|link|checkbox|tab|field|icon)$','',target)
        target=re.sub(r'^(?:blue|green|orange|red|yellow|purple|gray|grey) ','',target)
        if not target:return None
        matches=find(win,target,stop)
        if stop.is_set():return 'Stopped.'
        if len(matches)>1:return 'Multiple matches. Name a more specific target.'
        if not matches:return None
        o,xy=matches[0]
        if front()!=pid or attr(app,'FocusedWindow')!=win or point(o)!=xy or not hit(o,xy) or stop.is_set():return 'Target changed. Please try again.'
        right=(m[1] or '').lower()=='right'
        down,up,button=(q.kCGEventRightMouseDown,q.kCGEventRightMouseUp,q.kCGMouseButtonRight) if right else (q.kCGEventLeftMouseDown,q.kCGEventLeftMouseUp,q.kCGMouseButtonLeft)
        cnt=2 if (m[1] or '').lower()=='double' else 1
        if not q.CGPreflightPostEventAccess():return 'Allow Accessibility for Moot.'
        for i in range(cnt):
            if stop.is_set() or front()!=pid or not hit(o,xy):return 'Stopped.'
            for kind in (down,up):
                event=q.CGEventCreateMouseEvent(None,kind,xy,button)
                q.CGEventSetIntegerValueField(event,q.kCGMouseEventClickState,i+1)
                q.CGEventPost(q.kCGHIDEventTap,event)
            if i+1<cnt:time.sleep(.05)
        return 'Click sent.'

if __name__=='__main__':
    import sys,json,select
    class Stop:
        def is_set(self):
            return bool(select.select([sys.stdin],[],[],0)[0])
    # Leave the first privacy check until a request arrives. The user may
    # still be granting access while this helper starts in the background.
    front()
    for line in sys.stdin:
        row=json.loads(line)
        if row.get('cancel'):continue
        try:
            if row['check']=='steps':
                import steps
                commands=row['action']
                named=commands[0].startswith(('open ','show ','switch to ','focus '))
                guard='ready' if named else perform('',Stop(),'verify')
                pin=None if named else previous_target
                previous_target=None
                if guard!='ready':result=guard
                else:
                    result=steps.execute(commands,Stop().is_set,
                        lambda msg:print(json.dumps({'progress':msg}),flush=True),expected=pin)
            else:result=perform(row['action'],Stop(),row['check'],row.get('visual',False))
        except Exception as exc:result='Direct control failed. '+type(exc).__name__
        if not ready(False) or (row['check'] in ('local/permissions','local/read') and
                                not q.CGPreflightScreenCaptureAccess()):
            # macOS can cache a negative privacy check for the process lifetime.
            # Retire this helper without repeating the command.
            print(json.dumps({'retire':result}),flush=True)
            break
        print(json.dumps(result),flush=True)
