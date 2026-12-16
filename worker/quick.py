"""Direct macOS controls. Never post a click to a guessed coordinate."""
import ApplicationServices as ax
import Quartz as q
import AppKit as kit
import app_names, handoff

import objc, time, re, os, sys
import displays, hashlib
from collections import deque

def attr(o,key):
    if o is not None:
        code,value=ax.AXUIElementCopyAttributeValue(o,'AX'+key,None)
        if not code:return value
        # AXNoValue can be legitimate in an unfocused document. A transport
        # failure cannot prove there is no focused protected field.
        if key=='FocusedUIElement' and code!=ax.kAXErrorNoValue:
            raise RuntimeError('Could not verify keyboard focus.')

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
    # A nonactivating panel can briefly be key while a typed request is sent.
    # Don't use a last-known PID or guess from window stacking order.
    workspace=kit.NSWorkspace.sharedWorkspace()
    for delay in (.002,.015,.035):
        kit.NSRunLoop.currentRunLoop().runUntilDate_(kit.NSDate.dateWithTimeIntervalSinceNow_(delay))
        owner=workspace.frontmostApplication()
        if owner and owner.bundleIdentifier()!='local.moot.voice':
            pid=owner.processIdentifier()
            if pid>0 and pid not in (os.getpid(),os.getppid()):return pid
        if ready(False):
            system=ax.AXUIElementCreateSystemWide()
            ax.AXUIElementSetMessagingTimeout(system,.1)
            current=attr(system,'FocusedApplication')
            if current:
                code,pid=ax.AXUIElementGetPid(current,None)
                if not code and pid>0 and pid not in (os.getpid(),os.getppid()):
                    app=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
                    if app and app.bundleIdentifier()!='local.moot.voice' and not app.isHidden():return pid
    return -1


def input_stamp():
    # Observe input source counters without recording any key or cursor content.
    try:
        return tuple(q.CGEventSourceCounterForEventType(q.kCGEventSourceStateHIDSystemState,kind)
                     for kind in (q.kCGEventKeyDown,q.kCGEventFlagsChanged,q.kCGEventLeftMouseDown,
                                  q.kCGEventRightMouseDown,q.kCGEventOtherMouseDown,q.kCGEventScrollWheel,
                                  q.kCGEventMouseMoved,q.kCGEventLeftMouseDragged))
    except (ValueError,AttributeError,OSError):
        return None


class InputGuard:
    def __init__(self,stop):
        self.stop=stop
        self.initial=input_stamp()

    def is_set(self):
        return self.stop.is_set() or self.initial is None or self.initial!=input_stamp()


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
                if xy and on_display(win,xy) and hit(o,xy):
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
    if s.width>1 and s.height>1:return p.x,p.y,s.width,s.height


def on_display(win,xy):
    rect=window_rect(win)
    return bool(rect and displays.contains(rect,xy) and
                displays.contains(displays.current_bounds(rect),xy))


def locate_text(win,names,stop):
    # Limit OCR to the visible part of the foreground window, never save frames.
    if not q.CGPreflightScreenCaptureAccess():return
    import Vision
    import screen_reader
    from capture import window_image
    pid=front()
    if pid<=0:return
    app=ax.AXUIElementCreateApplication(pid)
    ax.AXUIElementSetMessagingTimeout(app,.2)
    def valid():
        return (not stop.is_set() and front()==pid and attr(app,'FocusedWindow')==win
                and not screen_reader.protected(attr(app,'FocusedUIElement')))
    if not valid():return
    visible=screen_reader.visible(pid,win)
    if not visible:return
    number,rect=visible
    display=displays.current_bounds(rect)
    if display is None:return
    image=window_image(number,*rect[2:],pid=pid,bounds=rect)
    if image is None or not valid():return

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
        x,y,w,h=displays.vision_rect(rect,box)
        xy=(x+w/2,y+h/2)
        if displays.contains(display,xy) and hit(win,xy):hits[key].append(xy)
    if any(len(hits[k])!=1 for k in names) or not valid():return
    if screen_reader.visible(pid,win)!=visible or displays.current_bounds(rect)!=display:return

    return [hits[k][0] for k in names]

def pointer_free():
    return not any(q.CGEventSourceButtonState(q.kCGEventSourceStateCombinedSessionState,b)
                   for b in (q.kCGMouseButtonLeft,q.kCGMouseButtonRight,q.kCGMouseButtonCenter))


def move_pointer(xy,element,guard,stop):
    import effects
    if not q.CGPreflightPostEventAccess():return 'Allow Accessibility for Moot.'
    if not pointer_free() or not guard():return 'Stopped.'
    if q.CGWarpMouseCursorPosition(xy):return 'Could not move the pointer.'
    def arrived():
        event=q.CGEventCreate(None)
        if not event:return False
        pos=q.CGEventGetLocation(event)
        return (abs(pos.x-xy[0])<=1 and abs(pos.y-xy[1])<=1
                and hit(element,(pos.x,pos.y)) and pointer_free())
    return effects.verify(stop.is_set,guard,arrived,
                          'I couldn’t verify the pointer position.') or 'Pointer position verified.'


def gesture(start,end,guard,*,right=False,middle=False,count=1):
    """Pair every attempted down with a preallocated up, even on cancellation."""
    down,up,button=(q.kCGEventLeftMouseDown,q.kCGEventLeftMouseUp,q.kCGMouseButtonLeft)
    if right:down,up,button=q.kCGEventRightMouseDown,q.kCGEventRightMouseUp,q.kCGMouseButtonRight
    if middle:down,up,button=q.kCGEventOtherMouseDown,q.kCGEventOtherMouseUp,q.kCGMouseButtonCenter
    if not q.CGPreflightPostEventAccess():return 'Allow Accessibility for Moot.'
    for i in range(count):
        if not pointer_free() or not guard():return 'Stopped.'
        press=q.CGEventCreateMouseEvent(None,down,start,button)
        release=q.CGEventCreateMouseEvent(None,up,start,button)
        if not press or not release:return 'Couldn’t prepare the pointer.'
        for event in (press,release):
            q.CGEventSetIntegerValueField(event,q.kCGMouseEventClickState,i+1)
            q.CGEventSetIntegerValueField(event,q.kCGMouseEventButtonNumber,button)
        if not guard():return 'Stopped.'
        error=None
        try:
            # Keep simulated events in the logged-in session. Reinjecting at
            # the HID layer trips our physical-input interruption counter.
            q.CGEventPost(q.kCGSessionEventTap,press)
            if end is not None:
                for n in range(1,16):
                    if not guard():
                        error='Stopped.'
                        break
                    xy=tuple(a+(b-a)*n/15 for a,b in zip(start,end))
                    move=q.CGEventCreateMouseEvent(None,q.kCGEventLeftMouseDragged,xy,button)
                    if not move:
                        error='Couldn’t prepare the drag.'
                        break
                    if not guard():
                        error='Stopped.'
                        break
                    q.CGEventSetLocation(release,xy)
                    q.CGEventPost(q.kCGSessionEventTap,move)
                    time.sleep(.012)
        finally:
            q.CGEventPost(q.kCGSessionEventTap,release)
        # Never inject a second up into a real user's click. If macOS cannot
        # confirm release, stop before another gesture or any success report.
        for _ in range(12):
            time.sleep(.01)
            if not q.CGEventSourceButtonState(q.kCGEventSourceStateCombinedSessionState,button):break
        else:return 'I couldn’t verify mouse release. Check the pointer.'
        if error:return error
        if i+1<count:time.sleep(.04)


def visual_drag(win,action,stop,guard,reviewed=None):
    import steps,effects
    drag=re.fullmatch(r'drag\s+(?:the\s+)?(.+?)\s+(?:onto|to)\s+(?:the\s+)?(.+?)[.!]?',action,re.I)
    if not drag or steps._sensitive(action):return 'Name two safe, visible labels.'
    names=[norm(t) for t in drag.groups()]
    if names[0]==names[1] or min(map(len,names))<3:return 'Name two different labels.'
    native=[find(win,name,stop) for name in names]
    if any(len(items)>1 for items in native):return 'Name two unique drag controls.'
    coords=[items[0][1] for items in native] if all(native) else locate_text(win,names,stop)
    if not coords:return 'I couldn’t identify both drag targets.'
    # A drag is only supported for two inspectable controls in this same window.
    def at(xy):
        code,o=ax.AXUIElementCopyElementAtPosition(ax.AXUIElementCreateSystemWide(),*xy,None)
        if not code:return o
    items=[at(xy) for xy in coords]
    if items[0]==items[1]:return 'Name two different drag controls.'
    if any(found and found[0][0]!=item for found,item in zip(native,items)):
        return 'I couldn’t verify the drag targets.'
    def safe(o,name):
        if not o or attr(o,'Window')!=win or attr(o,'Hidden') or attr(o,'ProtectedContent') or attr(o,'Subrole')=='AXSecureTextField':return False
        if steps.button_risk(sys.modules[__name__],o):return False
        labels=[str(attr(o,k) or '') for k in ('Title','Description','Value','Identifier','Help')]
        return not any(steps._sensitive(label) for label in labels) and name in map(norm,labels)
    if not all(safe(o,name) for o,name in zip(items,names)):return 'I couldn’t verify both drag controls.'
    # Bind both ends before review. Resolve both again after confirmation.
    origin=context(win)
    target=(tuple(items),tuple(coords),origin)
    if reviewed is None:return target
    if target!=reviewed:return 'The reviewed drag targets changed.'
    before=point(items[0])
    if not before:return 'I couldn’t verify the item position.'
    def stable():
        return (guard() and context(win)==origin
                and all(on_display(win,xy) and hit(win,xy) for xy in coords)
                and all(safe(o,name) for o,name in zip(items,names)) and not stop.is_set())
    if (not stable() or any(at(xy)!=o or not safe(o,name)
                            for o,xy,name in zip(items,coords,names))):return 'Target changed.'
    error=gesture(*coords,stable)
    if error:return error
    def arrived():
        after=point(items[0])
        return (after and after!=before and attr(items[0],'Window')==win
                and abs(after[0]-coords[1][0])<10 and abs(after[1]-coords[1][1])<10)
    return effects.verify(stop.is_set,guard,arrived,'Drag ended. I couldn’t verify the drop.') or 'Drop position verified.'


def ready(prompt=False):
    return bool(ax.AXIsProcessTrustedWithOptions({ax.kAXTrustedCheckOptionPrompt:prompt}))

def desktop_answer(query):
    # Only normal on-screen windows in the current Space. No titles or images leave the Mac.
    with objc.autorelease_pool():
        if query=='capabilities':
            current=WindowReference().identify()
            access=ready(False)
            recording=q.CGPreflightScreenCaptureAccess()
            name=current.get('name') if isinstance(current,dict) else None
            lines=[name+' is in front.' if name else 'I can’t identify the foreground app right now.']
            if access and isinstance(current,dict) and current.get('ref'):
                lines.append('Accessibility can inspect this window and check supported changes.')
            elif access:lines.append('Accessibility is on, but I can’t verify a focused window.')
            else:lines.append('Allow Accessibility to inspect controls and verify changes.')
            lines.append('Screen Recording is on.' if recording else 'Screen Recording is off. Image text needs it.')
            lines.append('Screen checks run locally. Chat receives no screen feed.')
            return ' '.join(lines)
        if query=='permissions':
            access=ready(False)
            recording=q.CGPreflightScreenCaptureAccess()
            info=['Window counts use macOS.']
            info.append('Screen Recording is on.' if recording else 'Enable Screen & System Audio Recording for text in images.')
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
            current=apps.get(front())
            return (str(current.localizedName())+' is in front.') if current else 'No foreground app detected.'
        windows=q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly|q.kCGWindowListExcludeDesktopElements,0)
        if windows is None:return 'macOS could not return the current window list.'
        names=[]
        display=None
        if query.endswith('/display'):
            query=query.removesuffix('/display')
            pid=front()
            if pid>0 and ready(False):
                app=ax.AXUIElementCreateApplication(pid)
                ax.AXUIElementSetMessagingTimeout(app,.15)
                win=attr(app,'FocusedWindow')
                if win:display=displays.current_bounds(window_rect(win))
            if not display:display=displays.current_bounds()
            if not display:return 'I couldn’t identify the current display.'
        for w in windows:
            p=w['kCGWindowOwnerPID']
            if p not in apps or w['kCGWindowLayer']!=0 or w.get('kCGWindowAlpha',1)<=0:continue
            b=w['kCGWindowBounds']
            if b['Width']<40 or b['Height']<32:continue
            if display and displays.current_bounds((b['X'],b['Y'],b['Width'],b['Height']))!=display:continue
            names.append(str(apps[p].localizedName()))
        from collections import Counter
        counts=Counter(names)
        total=len(names)
        noun='window' if total==1 else 'windows'
        scope='display' if display else 'desktop'
        line=f'{total} app {noun} on this {scope}.'
        if query=='count':return f'{total} {noun}.'
        if query=='apps':line=f'{len(counts)} apps with windows on this {scope}.'
        titles=[name+(' ×'+str(num) if num>1 else '') for name,num in counts.items()]
        return line+(' '+', '.join(titles)+'.' if titles else '')

def running_apps(name):
    return app_names.running(name)


def missing_app(name):
    paths=app_names.installed(name)
    if len(paths)>1:return 'More than one app matches '+name+'.'
    if paths:return paths[0].stem+' isn’t running.'
    return 'I can’t find '+name+'.'


def choose_window(app, verb):
    focused = attr(app,'FocusedWindow') or attr(app,'MainWindow')
    if not verb:
        return focused
    windows = [w for w in attr(app,'Windows') or []
               if attr(w,'Subrole') == 'AXStandardWindow']
    if verb == 'minimize':
        # Chromium can keep reporting its last minimized main window.
        # Never move from a sheet to the document behind it.
        if focused is not None and focused not in windows:
            return None
        visible = [w for w in windows if attr(w,'Minimized') == False]
        if focused is not None and focused in visible:
            return focused
        # The focused window may still point to a minimized Chromium window.
        # Use a live main window only if macOS identifies it among these windows.
        if len(visible) > 1:
            main = attr(app,'MainWindow')
            if main in visible:
                return main
        if len(visible) == 1:
            return visible[0]
        if visible:
            return None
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


def visible_focus(owner,app,pid,expected=None):
    """Bracket the live AX reads with a foreground check on the same process."""
    if pid<=0 or front()!=pid:return False
    focused=attr(app,'FocusedWindow')
    return (focused is not None and (expected is None or focused==expected)
            and attr(focused,'Subrole')=='AXStandardWindow'
            and attr(focused,'Minimized')==False
            and focused in (attr(app,'Windows') or [])
            and attr(app,'FocusedWindow')==focused and front()==pid
            and owner.processIdentifier()==pid and not owner.isTerminated() and not owner.isHidden())


def wait_for_focus(owner,app,pid,stop,expected=None,origin=None):
    name=str(owner.localizedName())
    for _ in range(45):
        if stop.is_set():return 'Stopped.'
        if owner.isTerminated():break
        if visible_focus(owner,app,pid,expected):
            if expected is not None and context(expected)[1:]!=origin:
                return 'The window or document changed.'
            if stop.is_set():return 'Stopped.'
            return 'Restored.' if expected is not None else 'Focused '+name+'.'
        time.sleep(.04)
    if stop.is_set():return 'Stopped.'
    return 'I couldn’t verify a visible window for '+name+'.'


def open_installed(path,stop):
    """A launch request can succeed before the app has a visible window."""
    requested=os.path.realpath(path)
    url=kit.NSURL.fileURLWithPath_(str(path))
    workspace=kit.NSWorkspace.sharedWorkspace()
    if stop.is_set():return 'Stopped.'
    if not workspace.openURL_(url):return 'Could not open that app.'
    for _ in range(55):
        if stop.is_set():return 'Stopped.'
        pid=front()
        owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) if pid>0 else None
        bundle=owner.bundleURL() if owner else None
        actual=bundle.path() if bundle and bundle.isFileURL() else None
        if actual and os.path.realpath(actual)==requested and owner.processIdentifier()==pid:
            app=ax.AXUIElementCreateApplication(pid)
            ax.AXUIElementSetMessagingTimeout(app,.2)
            name=str(owner.localizedName() or path.stem)
            if visible_focus(owner,app,pid):
                if stop.is_set():return 'Stopped.'
                return 'Opened '+name+'.'
        time.sleep(.05)
    if stop.is_set():return 'Stopped.'
    return 'I couldn’t verify that the requested app opened.'


class WindowReference:
    """One short-lived AX reference, independent of the multi-step review target."""
    def __init__(self):
        self.saved=None
        self.minimized_token=None

    def show_app(self,owner,stop):
        pid=owner.processIdentifier()
        if pid<=0 or owner.isTerminated():return 'The app closed. Ask again.'
        app=ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app,.2)
        current=attr(app,'Windows')
        if current is None:return 'I couldn’t verify the app’s windows.'
        windows=[w for w in current if attr(w,'Subrole')=='AXStandardWindow']
        # Activation alone can leave every window in the Dock, or none open.
        if not current or (windows and all(attr(w,'Minimized')==True for w in windows)):
            return self.show_minimized_app(owner,app,windows,stop)
        if stop.is_set():return 'Stopped.'
        if not owner.activateWithOptions_(kit.NSApplicationActivateIgnoringOtherApps):
            return 'Could not switch apps.'
        return wait_for_focus(owner,app,pid,stop)

    def show_minimized_app(self,owner,app,windows,stop):
        """An app request names no document. Prefer the exact window we put away."""
        if stop.is_set():return 'Stopped.'
        pid=owner.processIdentifier()
        if owner.isTerminated():return 'The app closed. Ask again.'
        name=str(owner.localizedName())
        if self.saved:
            token,stamp,previous,window=self.saved
            if (token==self.minimized_token and time.monotonic()-stamp<=120
                    and previous.processIdentifier()==pid):
                if previous.isTerminated() or window not in windows:
                    self.saved=self.minimized_token=None
                    return 'The windows changed. Ask again.'
                result=self.act({'verb':'restore','ref':token},stop)
                if stop.is_set():return 'Stopped.'
                return 'Focused '+name+'.' if result=='Restored.' else result
        # Let macOS reopen this bundle and the app select its own window.
        url=owner.bundleURL()
        if not url or not url.isFileURL():return 'I couldn’t verify the app.'
        workspace=kit.NSWorkspace.sharedWorkspace()
        current=attr(app,'Windows')
        if (current is None or len(current)!=len(windows)
                or any(w not in current or attr(w,'Subrole')!='AXStandardWindow'
                       or attr(w,'Minimized')!=True for w in windows)):
            return 'The windows changed. Ask again.'
        if owner.isTerminated() or owner.processIdentifier()!=pid:return 'The app closed. Ask again.'
        if stop.is_set():return 'Stopped.'
        if not workspace.openURL_(url):return 'I couldn’t reopen '+name+'.'
        return wait_for_focus(owner,app,pid,stop)

    def identify(self,request=None):
        import uuid
        self.saved=None
        target=(request or {}).get('name')
        verb=(request or {}).get('verb')
        if target:
            apps=running_apps(target)
            if verb=='installed':
                return 'Yes.' if apps or app_names.installed(target) else 'I couldn’t find that app.'
            if not apps and verb=='running':return 'No.'
            if not apps:return missing_app(target)
            if len(apps)>1:return 'More than one app matches '+target+'.'
            owner=apps[0]
            pid=owner.processIdentifier()
        else:
            pid=front()
            owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) if pid>0 else None
        if not owner or pid==os.getppid() or owner.bundleIdentifier()=='local.moot.voice':
            return 'Which app?' if verb else 'No foreground app detected.'
        name=str(owner.localizedName() or 'Desktop')
        if not ready(False):
            if not target and front()!=pid:return 'Focus changed. Ask again.'
            if verb in ('minimize','hide','restore','close'):
                return 'Allow Moot in Privacy & Security → Accessibility, then repeat the request.'
            return {'name':name,'ref':None}
        app=ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app,.25)
        window=choose_window(app,verb) if target else attr(app,'FocusedWindow')
        if not target and front()!=pid:return 'Focus changed. Ask again.'
        if verb=='focus' and not visible_focus(owner,app,pid,window):
            # A follow-up to "show" may only refer to a verified foreground
            # window. The user can switch documents before this second read.
            return {'name':name,'ref':None}
        if not window:
            if verb and verb!='running':return 'I couldn’t identify one '+name+' window.'
            return {'name':name,'ref':None}
        token=uuid.uuid4().hex
        self.origin=context(window)[1:]
        self.implicit=not target or verb=='focus'
        self.saved=(token,time.monotonic(),owner,window)
        result={'name':name,'ref':token}
        if verb=='close' and target=='System Settings':
            from window_close import system_settings
            result['systemSettings']=system_settings(owner)
        return result

    def act(self,action,stop):
        missing='That window is no longer available.'
        if not self.saved or not isinstance(action,dict):return missing
        token,stamp,owner,window=self.saved
        if token!=action.get('ref') or time.monotonic()-stamp>120 or owner.isTerminated():return missing
        if not ready(False):return 'Allow Accessibility for Moot.'
        pid=owner.processIdentifier()
        app=ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(app,.2)
        if not any(w==window for w in attr(app,'Windows') or []):return missing
        if stop.is_set():return 'Stopped.'
        verb=action.get('verb')
        if context(window)[1:]!=self.origin:return 'The window or document changed.'
        if self.implicit and verb not in ('restore','state') and (
                front()!=owner.processIdentifier() or attr(app,'FocusedWindow')!=window):
            return 'The focused window changed.'
        if stop.is_set():return 'Stopped.'
        if verb=='state':
            if owner.isHidden():return 'It’s hidden.'
            state=attr(window,'Minimized')
            if state is None:return 'I couldn’t verify its current state.'
            if state:return 'It’s minimized.'
            if front()==owner.processIdentifier() and attr(app,'FocusedWindow')==window:return 'It’s in front.'
            return 'It’s neither hidden nor minimized.'
        if verb=='close':
            from window_close import perform as close_window
            self.saved=None
            return close_window(sys.modules[__name__],owner,app,window,self.origin,stop,
                                settings_only=action.get('settingsOnly') is True)
        if verb=='menu':
            from menu_actions import perform as send_menu
            error=send_menu(owner.processIdentifier(),window,action.get('menu'),stop.is_set)
            return error or 'Menu change verified.'
        if verb=='verify':
            return 'ready' if front()==owner.processIdentifier() and attr(app,'FocusedWindow')==window else missing
        if verb=='hide':
            if not owner.isHidden() and not owner.hide():return 'I couldn’t hide that app.'
            for _ in range(25):
                if stop.is_set():return 'Stopped.'
                if owner.isTerminated():return missing
                if owner.isHidden() and front()!=owner.processIdentifier():return 'Hidden.'
                time.sleep(.04)
            return 'I couldn’t verify that the app is hidden.'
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
        if minimized:
            if stop.is_set():return 'Stopped.'
            if attr(window,'Minimized')!=True:return 'I couldn’t verify the change.'
            if stop.is_set():return 'Stopped.'
            self.minimized_token=token
            return 'Minimized.'
        self.minimized_token=None
        if context(window)[1:]!=self.origin:return 'The window or document changed.'
        if stop.is_set():return 'Stopped.'
        if owner.isHidden():
            if stop.is_set():return 'Stopped.'
            owner.unhide()
            for _ in range(20):
                if stop.is_set():return 'Stopped.'
                if not owner.isHidden():break
                time.sleep(.035)
            else:return 'I couldn’t verify that the app is visible.'
        if stop.is_set():return 'Stopped.'
        if not owner.activateWithOptions_(kit.NSApplicationActivateIgnoringOtherApps):return 'I couldn’t focus it.'
        for _ in range(20):
            if stop.is_set():return 'Stopped.'
            if front()==owner.processIdentifier():break
            time.sleep(.03)
        else:return 'I couldn’t verify focus.'
        if attr(app,'FocusedWindow')!=window:
            if (window not in (attr(app,'Windows') or []) or context(window)[1:]!=self.origin
                    or owner.isTerminated() or front()!=pid):return 'The window or document changed.'
            if stop.is_set():return 'Stopped.'
            ax.AXUIElementPerformAction(window,'AXRaise')
        return wait_for_focus(owner,app,pid,stop,window,self.origin)


window_reference=WindowReference()

previous_target=None
previous_field=None
review=None
last_text=None


def visual_child(win, parent, child, xy, target):
    """Require OCR and the AX tree to agree on a custom control's visible child."""
    import steps
    if (not parent or attr(parent,'Window')!=win or attr(child,'Window')!=win
            or attr(child,'Parent')!=parent or attr(child,'Role')!='AXStaticText'
            or attr(child,'Hidden') or attr(child,'ProtectedContent')
            or not on_display(win,xy) or not hit(child,xy)
            or not displays.contains(window_rect(parent),xy)):
        return False
    role=attr(parent,'Role')
    if role not in ('AXButton','AXCheckBox','AXSwitch','AXRadioButton','AXDisclosureTriangle'):
        return False
    # Avoid dispatching when there's no observable state to read back.
    keys=('Selected','Expanded') if role=='AXButton' else ('Selected','Expanded','Value')
    if not any(attr(parent,key) is not None for key in keys):return False
    labels=[str(attr(child,k) or '') for k in ('Value','Title','Description','Help','Identifier')]
    return (norm(labels[0] or labels[1])==target and not any(steps._sensitive(s) for s in labels)
            and not steps.button_risk(sys.modules[__name__],parent))


_MOVE=re.compile(r'move (?:the )?(?:mouse|pointer|cursor) to (.+)',re.I)


def click_target(action,win,stop,ocr=False):
    import effects
    move=_MOVE.fullmatch(action)
    if move:action='click '+move[1]
    match=re.fullmatch(r'(?:(right|double|middle)[ -])?click\s+(?:on\s+)?(?:the\s+)?(.+)',action,re.I)
    if not match:return
    # Keep colors and other distinguishing words. A "red" request cannot
    # safely dispatch to a control for which the color is unknown.
    target=norm(match[2])
    if not target:return
    matches=find(win,target,stop)
    role_suffix={'button':('AXButton', 'AXRadioButton'),'checkbox':('AXCheckBox',),
                 'switch':('AXSwitch','AXCheckBox'),'tab':('AXTab',),
                 'field':('AXTextField','AXTextArea','AXComboBox')}
    prefix,_,suffix=target.rpartition(' ')
    required=None
    if not matches and prefix and suffix in role_suffix:
        target,required=prefix,role_suffix[suffix]
        matches=find(win,target,stop)
    if len(matches)>1:return 'Multiple matches. Name a more specific target.'
    witness=None
    if not matches and ocr:
        coords=locate_text(win,[target],stop)
        if coords:
            code,element=ax.AXUIElementCopyElementAtPosition(ax.AXUIElementCreateSystemWide(),*coords[0],None)
            if not code and attr(element,'Role')=='AXStaticText' and not match[1]:
                parent=attr(element,'Parent')
                if not visual_child(win,parent,element,coords[0],target):return
                witness=(element,coords[0],target)
                element=parent
            if not code and attr(element,'Window')==win and point(element) and hit(element,point(element)):
                matches=[(element,point(element))]
    if not matches:return
    element,xy=matches[0]
    labels=tuple(str(attr(element,k) or '') for k in ('Title','Description','PlaceholderValue','Help','Identifier'))
    # A matching accessibility hint must not mask a different primary title.
    name=labels[0] or labels[2] or labels[1] or (target if witness else '')
    if (norm(name)!=target or attr(element,'Enabled')!=True or attr(element,'Hidden') or
            attr(element,'Subrole')=='AXSecureTextField' or attr(element,'ProtectedContent')):
        return 'I couldn’t verify the visible control.'
    import steps
    role=attr(element,'Role')
    if attr(element,'Window')!=win or role not in steps.CLICK_ROLES or (required and role not in required):
        return 'I couldn’t verify the control in this window.'
    if any(steps._sensitive(label) for label in labels) and not steps._sensitive(name):
        return 'That control has a sensitive action. Name it explicitly.'
    risk=steps.button_risk(sys.modules[__name__],element) or ('Visual control' if witness else '')
    kind='move' if move else (match[1] or '').lower()
    before=effects.switch_state(sys.modules[__name__],element) if role in ('AXCheckBox','AXSwitch') else None
    return element,xy,labels,role,kind,witness,before,risk


def review_focus(app,win,*,consequential=True):
    """Bind consent to focus, selected objects and editable contents, never raw text."""
    import effects
    module=sys.modules[__name__]
    field=attr(app,'FocusedUIElement')
    if field is None:
        return None if consequential else (None,)
    role=attr(field,'Role')
    if (not role or role=='AXSecureTextField' or attr(field,'Subrole')=='AXSecureTextField'
            or attr(field,'ProtectedContent')):return None
    editable=('AXTextArea','AXTextField','AXComboBox')
    stamp=(field,role)
    if role in editable:
        stamp=effects.field_stamp(module,app,win)
        if stamp is None:return None
    if not consequential:return stamp
    if field!=win and attr(field,'Window')!=win:return None

    # A Send button can remain unchanged while the recipient, message or
    # selection changes elsewhere in the window. Incomplete scans fail closed.
    children=attr(win,'Children')
    if children is None or len(children)>256:return None
    deadline=time.monotonic()+.55
    bindings=[]
    todo=deque(children)
    if field!=win and field not in children:todo.append(field)
    visited=0
    while todo:
        visited+=1
        if visited>256 or time.monotonic()>deadline:return None
        item=todo.popleft()
        kind=attr(item,'Role')
        if (not kind or kind=='AXSecureTextField' or attr(item,'Subrole')=='AXSecureTextField'
                or attr(item,'ProtectedContent')):return None
        if kind in editable:
            if not effects.ordinary_field(module,item,win):return None
            value=attr(item,'Value')
            if not isinstance(value,str):return None
            bindings.append((item,kind,hashlib.sha256(value.encode()).digest()))
        elif kind in ('AXPopUpButton','AXMenuButton','AXCheckBox','AXRadioButton','AXSwitch','AXSlider'):
            value=attr(item,'Value')
            if not isinstance(value,(str,int,float)) or value=='':return None
            content=(value,attr(item,'Title'),attr(item,'Description'),attr(item,'Selected'))
            bindings.append((item,kind,hashlib.sha256(repr(content).encode()).digest()))
        elif kind in ('AXList','AXTable','AXOutline','AXBrowser','AXGrid','AXCollection','AXTabGroup'):
            selected=[]
            readable=False
            for key in ('SelectedRows','SelectedChildren','SelectedCells','SelectedItems'):
                rows=attr(item,key)
                if rows is None:continue
                if len(rows)>64:return None
                readable=True
                for row in rows:
                    if (attr(row,'ProtectedContent') or attr(row,'Subrole')=='AXSecureTextField'
                            or attr(row,'Role')=='AXSecureTextField'):return None
                    # A virtualized list can recycle the same row for a new item.
                    identity=tuple(str(attr(row,k) or '') for k in ('Identifier','Title','Description','Value'))
                    if not any(identity[1:]) and not attr(row,'Children'):return None
                    if len(todo)+visited>=256:return None
                    todo.append(row)  # Recycled rows can keep their ID while the visible cells change.
                    selected.append((key,row,hashlib.sha256(repr(identity).encode()).digest()))
            if not readable or (item==field and not selected):return None
            bindings.append((item,kind,tuple(selected)))
            continue
        elif kind in ('AXStaticText','AXToken','AXRow','AXCell'):
            content=tuple(str(attr(item,k) or '') for k in ('Identifier','Title','Description','Value','Selected'))
            if not any(content[1:4]) and not attr(item,'Children'):return None
            bindings.append((item,kind,hashlib.sha256(repr(content).encode()).digest()))
        elif attr(item,'Editable'):
            return None
        nested=attr(item,'Children')
        if not nested and kind in ('AXWebArea','AXDocument','AXGroup','AXScrollArea'):return None
        if nested:
            if visited+len(todo)+len(nested)>256:return None
            todo.extend(nested)
    if (attr(app,'FocusedUIElement')!=field or attr(app,'FocusedWindow')!=win
            or time.monotonic()>deadline):return None
    return stamp,tuple(bindings)


def pin(action,pid,app,win,stop):
    import effects, steps
    global previous_target,previous_field,review
    previous_target=previous_field=review=None
    if not win or attr(win,'Minimized')!=False:return 'I couldn’t verify a focused window.'
    first=action[0] if isinstance(action,list) else action
    if first.lower().startswith('type '):
        previous_field=effects.field_stamp(sys.modules[__name__],app,win)
        if previous_field is None:return 'Focus an ordinary, readable text field first.'
    target=None
    risk=''
    if isinstance(action,str) and action.lower().startswith('drag '):
        target=visual_drag(win,action,stop,None)
        if isinstance(target,str):return target
    if isinstance(action,str) and (_MOVE.fullmatch(action) or re.match(r'(?:(?:right|double|middle)[ -])?click ',action,re.I)):
        target=click_target(action,win,stop,ocr=True)
        if isinstance(target,str):return target
        if not target:return 'I couldn’t identify a unique, accessible control.'
        risk=target[-1]
        if target[3] in ('AXCheckBox','AXSwitch') and target[4]!='move' and target[-2] is None:
            return 'I couldn’t read the switch state.'
        if risk or steps._sensitive(action):
            previous_field=review_focus(app,win)
            if previous_field is None:return 'I couldn’t verify the field for that action.'
    if stop.is_set() or front()!=pid or attr(app,'FocusedWindow')!=win:return 'Focus changed. Ask again.'
    previous_target=(pid,win)
    review=(time.monotonic(),hashlib.sha256(repr(action).encode()).digest(),target,context(win))
    if isinstance(action,list) or not action:return 'ready'
    owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if not owner:return 'I couldn’t verify the app.'
    info={'app':str(owner.localizedName())}
    if risk:info.update(requiresExplicit=True,warning=risk)
    return info


def context(win):
    identity=(str(attr(win,'Document') or ''),str(attr(win,'Title') or ''))
    return window_rect(win),hashlib.sha256(repr(identity).encode()).digest()


def chrome_plain_field(field):
    """Use one writer selected before dispatch for browser web text controls."""
    if attr(field,'Role') not in ('AXTextArea','AXTextField'):return False
    code,pid=ax.AXUIElementGetPid(field,None)
    if code or not pid:return False
    owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if not owner or owner.bundleIdentifier()!='com.google.Chrome':return False
    node=field
    for _ in range(24):
        node=attr(node,'Parent')
        if not node:return False
        if attr(node,'Role')=='AXWebArea':
            return ax.AXUIElementIsAttributeSettable(field,'AXValue',None)==(0,True)
    return False


def perform(action,stop,check=False,visual=False):
    global previous_target,previous_field,review,last_text
    if check=='settings':
        import settings_pages
        with objc.autorelease_pool():
            return settings_pages.open_page(action,stop)
    if check=='link':
        import link_actions
        with objc.autorelease_pool():
            return link_actions.perform(sys.modules[__name__],action,InputGuard(stop))
    if check=='numbers':
        from control_numbers import session
        with objc.autorelease_pool():
            return session.handle(sys.modules[__name__],action,stop)
    if check=='control':
        from control_memory import memory
        with objc.autorelease_pool():
            return memory.handle(sys.modules[__name__],action,stop)
    if check=='key':
        from key_actions import handle
        with objc.autorelease_pool():
            return handle(sys.modules[__name__],action,stop)
    if check=='identify':return window_reference.identify(action)
    if isinstance(check,str) and check.startswith("local/"):return desktop_answer(check[6:])
    # Moving the pointer cancels input dispatch. A read-only text check
    # still verifies field, window, document and focus even during movement.
    if check!='text_state':stop=InputGuard(stop)
    if check=='reference':return window_reference.act(action,stop)
    reviewed=check=='reviewed'
    if reviewed:
        saved,field,prior=review,previous_field,previous_target
        review=previous_target=previous_field=None
    with objc.autorelease_pool():
        if not ready(check is True):
            from window_commands import ACCESS_REQUIRED
            return ACCESS_REQUIRED
        window_cmd=(re.fullmatch(r'(minimi[sz]e|hide|show|open|switch to|focus)\s+(.+)',action,re.I)
                    if isinstance(action,str) else None)
        pid=front()
        if pid>0:
            app=ax.AXUIElementCreateApplication(pid)
            ax.AXUIElementSetMessagingTimeout(app,0.25)
            win=attr(app,'FocusedWindow')
        elif not check and window_cmd and window_cmd[1].lower() in ('open','show','focus','switch to'):
            # A named launch doesn't depend on the previously focused app.
            win=None
        else:return 'Focus the target app first.'
        if check=='text_state':
            import effects
            if last_text and time.monotonic()-last_text[0]<=120 and last_text[1:3]==(pid,win):
                stamp=effects.field_stamp(sys.modules[__name__],app,win)
                if (stamp and (stamp[0],stamp[2],context(win)[1])==last_text[3:] and front()==pid
                        and attr(app,'FocusedWindow')==win and not stop.is_set()):
                    return 'The text still matches.'
            return 'I couldn’t confirm the text in the same field.'
        last_text=None
        if check=='remember':
            import steps
            if steps.protected_context(sys.modules[__name__],win,attr(app,'FocusedUIElement')):
                return 'Leave the protected prompt or field first.'
            return pin(action,pid,app,win,stop)
        if check=='verify' or reviewed:
            if not reviewed:saved,prior=review,previous_target
            if (not saved or not win or prior!=(pid,win) or time.monotonic()-saved[0]>45
                or hashlib.sha256(repr(action).encode()).digest()!=saved[1] or context(win)!=saved[3]):
                return 'The reviewed target changed or expired. Ask again.'
            if not reviewed:return 'ready'
        elif check:
            return 'Direct controls ready.' if win else 'Accessibility is on. Focus an app with a window.'
        if stop.is_set():return 'Stopped.'

        if window_cmd:
            verb=window_cmd[1].lower()
            name=re.sub(r'^(the |my )| (app|application|window)$','',window_cmd[2].strip(),flags=re.I)
            if name.casefold() not in ('window','current','current window','this','this window','app','active','active window'):
                apps=running_apps(name)
                if not apps and verb in ('open','show','focus','switch to'):
                    paths=app_names.installed(name)
                    if len(paths)>1:return 'More than one app matches '+name+'.'
                    if not paths:return 'I can’t find '+name+'.'
                    return open_installed(paths[0],stop)
                if not apps:return missing_app(name)
                if len(apps)>1:return 'More than one app matches '+name+'.'
                owner=apps[0]
            else:
                if pid<=0:return 'Focus the target app first.'
                owner=kit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            if not owner or stop.is_set():return 'Stopped.'
            if verb=='hide' or verb.startswith('minimi'):
                verb='hide' if verb=='hide' else 'minimize'
                reference=WindowReference()
                target=reference.identify({'name':str(owner.localizedName()),'verb':verb})
                if not isinstance(target,dict) or not target.get('ref'):return 'I couldn’t identify that window.'
                return reference.act({'ref':target['ref'],'verb':verb},stop)

            return window_reference.show_app(owner,stop)
        if not win:return 'Focus the target window first.'
        import effects,steps
        module=sys.modules[__name__]
        def protected():
            return steps.protected_context(module,win,attr(app,'FocusedUIElement'))
        if protected():return 'Leave the protected prompt or field first.'
        def guard():
            return (not stop.is_set() and front()==pid and attr(app,'FocusedWindow')==win
                    and attr(win,'Minimized')==False and not protected() and not stop.is_set())
        if not guard():return 'Focus changed. Ask again.'
        if action.lower().startswith('type '):
            if not reviewed or field is None:return 'Review the text and field first.'
            text=action[5:]
            if not text.isprintable() or not text.strip():return 'Use plain text without special keys.'
            def verified(element,digest):
                global last_text
                last_text=(time.monotonic(),pid,win,element,digest,context(win)[1])
            error=effects.type_text(module,app,win,text,stop.is_set,guard,expected=field,verified=verified)
            return error or 'Text verified.'
        scroll=re.fullmatch(r'scroll (up|down|left|right)(?: a little)?[.!]?',action,re.I)
        if scroll:
            return effects.scroll(module,win,scroll[1].lower(),stop.is_set,guard) or 'Scroll verified.'
        if action.lower().startswith('drag '):
            if not reviewed:return 'Review the drag first.'
            if saved[2] is None:return 'Review both drag targets first.'
            return visual_drag(win,action,stop,guard,saved[2])
        if not reviewed and steps._sensitive(action):return 'This control needs explicit review.'
        target=click_target(action,win,stop,ocr=reviewed)
        if stop.is_set():return 'Stopped.'
        if isinstance(target,str):return target
        if not target:return 'I couldn’t verify the reviewed control.' if reviewed else None
        if reviewed and target!=saved[2]:return 'The reviewed control changed. Ask again.'
        element,xy,labels,role,kind,witness,before,risk=target
        if any(handoff.protected(label) for label in labels):return handoff.MESSAGE
        if risk and not reviewed:return None  # require an explicit, separately reviewed request
        if risk or any(steps._sensitive(label) for label in labels):
            if not reviewed or field is None:return 'This control needs explicit review.'
            if field!=review_focus(app,win):return 'The reviewed input changed. Ask again.'
        def stable():
            return (guard() and point(element)==xy and on_display(win,xy) and hit(element,xy)
                    and attr(element,'Role')==role and attr(element,'Enabled')==True
                    and attr(element,'Window')==win and attr(element,'Subrole')!='AXSecureTextField'
                    and not attr(element,'Hidden') and not attr(element,'ProtectedContent')
                    and (visual_child(win,element,*witness) if witness else steps.button_risk(module,element)==risk)
                    and tuple(str(attr(element,k) or '') for k in ('Title','Description','PlaceholderValue','Help','Identifier'))==labels
                    and (not reviewed or (context(win)==saved[3] and
                         (field is None or field==review_focus(app,win)))) and not stop.is_set())
        if kind=='move':
            if not reviewed:return 'Review the pointer action first.'
            return move_pointer(xy,element,stable,stop)
        def dispatch():
            if not stable():return 'The control changed. Ask again.'
            if role in ('AXCheckBox','AXSwitch'):
                if before is None or effects.switch_state(module,element)!=before or stop.is_set():
                    return 'The switch changed. Ask again.'
                if kind=='double':return 'Use a single click for switches.'
            if kind:
                if not reviewed:return 'Review the pointer action first.'
                return gesture(xy,None,stable,right=kind=='right',middle=kind=='middle',count=2 if kind=='double' else 1)
            if role in ('AXTextArea','AXTextField','AXComboBox'):
                return ax.AXUIElementSetAttributeValue(element,'AXFocused',True)
            return ax.AXUIElementPerformAction(element,'AXPress')
        return effects.click(module,app,element,stop.is_set,guard,dispatch) or 'Control change verified.'


def execute_steps(commands,stop,emit):
    import steps
    global previous_target,previous_field,review
    named=commands[0].startswith(('open ','show ','switch to ','focus '))
    guard='ready' if named else perform(commands,stop,'verify')
    target_pin=None if named else previous_target
    field=None if named else previous_field
    previous_target=previous_field=review=None
    if guard!='ready':
        # No action entered the dispatcher. A new review can safely start at step one.
        emit({'checkpoint':'sealed','count':0})
        return guard
    return steps.execute(commands,stop.is_set,lambda msg:emit({'progress':msg}),
                         expected=target_pin,expected_field=field,allow_single=True,
                         checkpoint=lambda stage,count:emit({'checkpoint':stage,'count':count}))


if __name__=='__main__':
    import json,select,signal
    # Unwind a held gesture through its finally block on normal termination.
    def terminate(signum,frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM,terminate)
    sys.modules['quick']=sys.modules[__name__]
    class Stop:
        def is_set(self):
            return bool(select.select([sys.stdin],[],[],0)[0])
    # Leave the first privacy check until a request arrives. The user may
    # still be granting access while this helper starts in the background.
    front()
    if '--signal-ready' in sys.argv:print('ready',flush=True)
    for line in sys.stdin:
        row=json.loads(line)
        if row.get('cancel'):continue
        try:
            if row['check']=='steps':
                result=execute_steps(row['action'],Stop(),lambda event:print(json.dumps(event),flush=True))
            else:result=perform(row['action'],Stop(),row['check'],row.get('visual',False))
        except Exception as exc:result='Direct control failed. '+type(exc).__name__
        if not ready(False) or (row['check'] in ('local/permissions','local/read','local/capabilities') and
                                not q.CGPreflightScreenCaptureAccess()):
            # macOS can cache a negative privacy check for the process lifetime.
            # Retire this helper without repeating the command.
            print(json.dumps({'retire':result}),flush=True)
            break
        print(json.dumps(result),flush=True)
