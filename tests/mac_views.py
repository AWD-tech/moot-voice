"""Opt-in local read-only checks. Use an idle, English macOS 26 desktop.
Run tests/mac_views.py --run [--resume]. Never open an existing Settings session.
Navigation reference https://github.com/ssbozy/macos-settings-urls
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'worker'))
import AppKit as kit
import ApplicationServices as ax
import settings_pages as pages
import quick
import screen_reader as sr

BUNDLE='com.apple.systempreferences'
OUT=ROOT/'.build/mac-views.json'
PAGES=pages.PAGES
clock=time.monotonic


class Yield(Exception):
    pass


def idle(seconds):
    kit.NSRunLoop.currentRunLoop().runUntilDate_(kit.NSDate.dateWithTimeIntervalSinceNow_(seconds))


def front():
    app=kit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return app.processIdentifier() if app else None


def read(node,key):
    err,value=ax.AXUIElementCopyAttributeValue(node,'AX'+key,None)
    return None if err else value


def canonical(value):
    return ' '.join(str(value or '').casefold().replace('…','').strip('.').split())


def verify(win,title,anchors,result):
    """Independently hit-test the actual point, label and optional switch value."""
    mark=result.get('overlay') or {}
    label=result.get('setting')
    if label not in anchors or mark.get('kind')!='point':return False
    x,y=mark['x'],mark['y']
    l,t,w,h=sr.frame(win)
    if not l+w*.25<x<l+w or not t+38<y<t+h:return False
    err,node=ax.AXUIElementCopyElementAtPosition(ax.AXUIElementCreateSystemWide(),x,y,None)
    if err:return False
    for _ in range(6):
        if not node or node==win:return False
        role=read(node,'Role')
        keys=('Title','Description','Value') if role=='AXStaticText' else ('Title','Description')
        if role==result.get('role') and any(canonical(read(node,k))==canonical(label) for k in keys):
            parent=read(node,'Window')
            if read(node,'Hidden'):return False
            if parent is None and role in ('AXStaticText','AXButton','AXRadioButton'):
                err,pid=ax.AXUIElementGetPid(node,None)
                if err or pid!=front() or ax.AXUIElementGetPid(win,None)!=(0,pid):return False
            elif parent!=win:return False
            left,top,width,height=sr.frame(node)
            if not left<=x<left+width or not top<=y<top+height:return False
            value=read(node,'Value') if role in ('AXSwitch','AXCheckBox') else None
            expected=f'{title} — {label}.'
            if value in (0,1,'0','1'):
                expected=f'{label} is '+('on.' if int(value) else 'off.')
            return result.get('answer')==expected
        node=read(node,'Parent')
    return False


def run(resume):
    rows=[]
    if resume and OUT.is_file():
        for row in json.loads(OUT.read_text())['pages']:
            if (row.get('category') in {p[0] for p in PAGES} and row.get('ax') is True
                    and row.get('reader') is True and row.get('mark') is True and row.get('task') is True):
                rows.append(dict(row,resumed=True))
    def save(state):
        data=dict(state=state,pages=rows)
        OUT.parent.mkdir(exist_ok=True)
        tmp=OUT.with_suffix('.json.tmp')
        with tmp.open('x') as stream:json.dump(data,stream,indent=2)
        os.replace(tmp,OUT)
    def running():
        return kit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE)
    if running() or not ax.AXIsProcessTrusted():
        print('Skipped. Requires closed Settings and Accessibility.')
        return 2
    previous=kit.NSWorkspace.sharedWorkspace().frontmostApplication()
    stamp=quick.input_stamp()
    owned=None
    def guard():
        if not stamp or quick.input_stamp()!=stamp:raise Yield
        if owned and (owned.isTerminated() or front()!=owned.processIdentifier()):raise Yield
    state='complete'
    try:
        idle(.45)
        guard()
        if running() or front()!=previous.processIdentifier():raise Yield
        for title,path,*anchors in PAGES:
            if any(r['category']==title for r in rows):continue
            guard()
            row=dict(category=title,ax=False,reader=False,mark=False)
            started=clock()
            try:
                class Halt:
                    def is_set(self):
                        return quick.input_stamp()!=stamp
                request='Open '+title+' settings'
                result=pages.open_page(pages.parse(request),Halt())
                row.update(request=request,task=False)
                idle(.08)
                guard()
                if not owned:
                    apps=running()
                    if len(apps)!=1 or apps[0].processIdentifier()!=front():raise Yield
                    owned=apps[0]
                app=ax.AXUIElementCreateApplication(owned.processIdentifier())
                ax.AXUIElementSetMessagingTimeout(app,.15)
                win=read(app,'FocusedWindow')
                if not win or read(win,'Sheets') or read(win,'Modal'):raise Yield
                name=canonical(read(win,'Title'))
                if name!=canonical(title):
                    row['error']='unconfirmed page'
                    continue
                row['ax']=True
                guard()
                reader=sr.Reader()
                summary=reader.handle('summary')
                guard()
                row['reader']=(not reader.error and reader.pid==owned.processIdentifier() and reader.win==win
                    and canonical(reader.title)==name and canonical(summary['answer']).startswith('system settings shows '+name))
                row['mark']=verify(win,title,anchors,result)
                if row['mark']:
                    row.update(setting=result['setting'],role=result['role'],answer=result['answer'])
                if read(app,'FocusedWindow')!=win or canonical(read(win,'Title'))!=name:
                    row.update(reader=False,mark=False,error='changed')
                guard()
                row['task']=row['ax'] and row['reader'] and row['mark']
            except (KeyboardInterrupt,Yield):
                raise
            except Exception as exc:
                row['error']=type(exc).__name__
            finally:
                row['seconds']=round(clock()-started,3)
                rows.append(row)
                save('running')
                print(json.dumps(row),flush=True)
        guard()
        if owned and owned.terminate() and previous and not previous.isTerminated():
            if quick.input_stamp()==stamp:previous.activateWithOptions_(0)
    except (KeyboardInterrupt,Yield):
        state='interrupted'
    finally:
        save(state)
    return 0 if state=='complete' and {r['category'] for r in rows if r.get('task')}=={p[0] for p in PAGES} else 1


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true',required=True)
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    sys.exit(run(args.resume))
