"""Opt-in Mac read-only smoke tests. No OCR, providers, clicks or keystrokes."""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'worker'))
import AppKit as kit
import engine
import quick
import screen_reader
import steps

REPORT = ROOT/'.build/app-matrix.json'
APPS = {}


def include(folder, names):
    for name in names.split('|'):
        APPS[name.lower().replace(' ','-')] = Path(folder)/(name+'.app')


include('/System/Applications','Calculator|Chess|Clock|Dictionary|Font Book|Tips|TextEdit|Preview|QuickTime Player|Automator')
include('/System/Applications/Utilities','Grapher|ColorSync Utility|Audio MIDI Setup|Script Editor|Digital Color Meter|System Information|Activity Monitor')
include('/System/Library/CoreServices/Applications','DVD Player|About This Mac')
include('/Applications/Xcode.app/Contents/Applications','FileMerge|Create ML|Reality Composer Pro')
include('/Applications','Aseprite|Glyphs 3|Icon Composer')
APPS.update(photoshop=Path('/Applications/Adobe Photoshop 2026/Adobe Photoshop 2026.app'),
            logic=Path('/Applications/Logic Pro.app'),blender=Path('/Applications/Blender.app'))


def identifier(path):
    bundle = kit.NSBundle.bundleWithPath_(str(path))
    return str(bundle.bundleIdentifier()) if bundle and bundle.bundleIdentifier() else None


def pump():
    kit.NSRunLoop.currentRunLoop().runUntilDate_(kit.NSDate.dateWithTimeIntervalSinceNow_(.025))


def untouched(stamp):
    return stamp is not None and quick.input_stamp()==stamp


def matches(workspace, child, bundle):
    front=workspace.frontmostApplication()
    return bool(front and not child.isTerminated() and front.processIdentifier()==child.processIdentifier()
                and front.bundleIdentifier()==bundle and child.bundleIdentifier()==bundle)


def unsafe_window(win,app):
    return (quick.attr(win,'Edited') or quick.attr(win,'Document') or
            steps.protected_context(quick,win,quick.attr(app,'FocusedUIElement')))


async def probe(row,child,workspace,stamp):
    pid=child.processIdentifier()
    def focused():
        return untouched(stamp) and matches(workspace,child,row['bundle'])
    if not focused():
        row['status']='focus_lost'
        return
    assistant=engine.Assistant()
    assistant.voice='off'
    assistant.name='Local'
    answers=[]
    def collect(**event):
        if event.get('answer'):
            answers.append(event['answer']==str(child.localizedName()))
    with patch.object(engine,'emit',collect):
        await assistant.handle(dict(op='send',text='Identify the focused app.'))
        await assistant.current
    pump()
    row['focus_answer']=bool(answers and answers[-1] and focused())
    if not focused():
        row['status']='focus_lost'
        return
    app=quick.ax.AXUIElementCreateApplication(pid)
    quick.ax.AXUIElementSetMessagingTimeout(app,.18)
    win=quick.attr(app,'FocusedWindow')
    if not win:
        row['status']='no_focused_window'
        return
    if unsafe_window(win,app):
        row['status']='document_or_prompt'
        return
    visible=screen_reader.visible(pid,win)
    row['visible_window']=bool(visible and visible[0] and quick.attr(win,'Minimized')==False)
    if not row['visible_window'] or not focused():
        row['status']='window_unverified'
        return
    # Collect counts only. Never call OCR or send labels to the conversation engine.
    reader=screen_reader.Reader()
    reader.sample(brief=True)
    row['reader_valid']=bool(not reader.error and reader.pid==pid and reader.win==win and
                             reader.window==visible and reader.valid() and focused())
    if row['reader_valid']:
        row['visible_labels']=len(reader.items)
        class Backoff:
            def is_set(self):
                return not untouched(stamp)
        if focused() and not unsafe_window(win,app):
            page=quick.perform({'op':'show'},Backoff(),'numbers')
            if page and page.get('token'):
                try:
                    row['numbered_controls']=len(page['marks'])
                    checked=quick.perform({'op':'validate','token':page['token']},Backoff(),'numbers')
                    row['numbers_valid']=bool(checked.get('token')==page['token'] and focused())
                finally:
                    quick.perform({'op':'hide','token':page['token']},Backoff(),'numbers')
            else:
                row['numbered_controls']=0
        row['stable']=bool(focused() and reader.valid())
    reader.discard('')
    row['status']='observed' if focused() else 'focus_lost'


async def exercise(key,path,workspace,stamp,timeout):
    bundle=identifier(path)
    row=dict(app=key,bundle=bundle,status='not_installed',cleanup='not_launched')
    if not bundle:return row
    if kit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle):
        row['status']='already_open'
        return row
    if not untouched(stamp):
        row['status']='interrupted'
        return row
    launched=[]
    configuration=kit.NSWorkspaceOpenConfiguration.configuration()
    configuration.setAddsToRecentItems_(False)
    configuration.setPromptsUserIfNeeded_(False)
    configuration.setAllowsRunningApplicationSubstitution_(False)
    configuration.setCreatesNewApplicationInstance_(True)
    args=['--factory-startup','--disable-autoexec'] if key=='blender' else ['-ApplePersistenceIgnoreState','YES']
    configuration.setArguments_(args)
    started=time.monotonic()
    deadline=started+timeout
    url=kit.NSURL.fileURLWithPath_(str(path))
    previous={a.processIdentifier() for a in workspace.runningApplications()}
    workspace.openApplicationAtURL_configuration_completionHandler_(url,configuration,
        lambda child,error:launched.append(child if error is None else None))
    while not launched and time.monotonic()<deadline:
        pump()
    if not launched or not launched[0]:
        row['status']='launch_failed' if launched else 'launch_timeout'
        if not launched:row['cleanup']='unknown_late_launch'
        return row
    child=launched[0]
    pid=child.processIdentifier()
    if (pid in previous or child.bundleIdentifier()!=bundle or not child.bundleURL()
            or Path(child.bundleURL().path()).resolve()!=path.resolve()):
        row['status']='launch_identity_unverified'
        row['cleanup']='left_untouched'
        return row
    row.update(pid=pid,status='focus_timeout',cleanup='pending')
    app=quick.ax.AXUIElementCreateApplication(pid)
    quick.ax.AXUIElementSetMessagingTimeout(app,.18)
    try:
        ready_since=None
        while time.monotonic()<deadline and untouched(stamp):
            pump()
            if child.isTerminated():
                row['status']='exited'
                break
            if not child.isFinishedLaunching() or not matches(workspace,child,bundle):
                ready_since=None
                continue
            now=time.monotonic()
            if ready_since is None:ready_since=now
            if now-ready_since<.65 or (not quick.attr(app,'FocusedWindow') and now-ready_since<2):
                continue
            row['verified_front_pid_bundle']=True
            async with asyncio.timeout(max(.1,deadline-now)):
                await probe(row,child,workspace,stamp)
            if time.monotonic()>deadline:row['status']='observation_timeout'
            break
    except TimeoutError:
        row['status']='observation_timeout'
    except Exception as exc:
        row['status']='error_'+type(exc).__name__
    finally:
        if child.isTerminated():
            row['cleanup']='exited'
        elif not untouched(stamp):
            row['cleanup']='left_after_input'
            row['status']='interrupted'
        elif any(quick.attr(w,'Edited') for w in quick.attr(app,'Windows') or ()):
            row['cleanup']='left_edited'
        elif child.bundleIdentifier()==bundle and untouched(stamp):
            # Only ask our exact untouched process to exit. Never force or answer prompts.
            child.terminate()
            end=time.monotonic()+2.5
            while not child.isTerminated() and time.monotonic()<end and untouched(stamp):pump()
            row['cleanup']='terminated' if child.isTerminated() else 'termination_pending'
        row['seconds']=round(time.monotonic()-started,2)
    return row


async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--only',default='')
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--timeout',type=float,default=17)
    args=parser.parse_args()
    keys=list(dict.fromkeys(args.only.split(','))) if args.only else list(APPS)
    if not set(keys)<=set(APPS) or not 4<=args.timeout<=90:
        parser.error('Use allowlisted names and a timeout from 4 to 90 seconds.')
    if not args.run:
        print(','.join(k for k in keys if APPS[k].is_dir()))
        return
    if not quick.ready(False):parser.error('Accessibility is required.')
    manifest=hashlib.sha256()
    for path in sorted((ROOT/'worker').glob('*.py'))+[Path(__file__)]:
        manifest.update(path.name.encode()+b'\0'+path.read_bytes())
    report=dict(source_sha256=manifest.hexdigest(),results={})
    if REPORT.exists() and (args.resume or args.only):
        previous=json.loads(REPORT.read_text())
        report['results']=previous['results']
    REPORT.parent.mkdir(exist_ok=True)
    workspace=kit.NSWorkspace.sharedWorkspace()
    original=workspace.frontmostApplication()
    await engine.start_driver()
    stamp=quick.input_stamp()
    try:
        for key in keys:
            if not untouched(stamp):break
            old=report['results'].get(key,{})
            if args.resume and old.get('status')=='observed' and old.get('source_sha256')==report['source_sha256']:
                continue
            with quick.objc.autorelease_pool():
                row=await exercise(key,APPS[key],workspace,stamp,args.timeout)
                row.update(source_sha256=report['source_sha256'],utc=datetime.now(timezone.utc).isoformat())
                report['results'][key]=row
                tmp=REPORT.with_suffix('.tmp')
                tmp.write_text(json.dumps(report,indent=2)+'\n')
                tmp.replace(REPORT)
                print(key,row['status'],row['cleanup'],flush=True)
                if not untouched(stamp) or row['cleanup'] in ('unknown_late_launch','left_edited','termination_pending'):
                    break
    finally:
        if engine.driver:await engine.retire(engine.driver)
        if original and not original.isTerminated() and untouched(stamp):
            original.activateWithOptions_(kit.NSApplicationActivateIgnoringOtherApps)
        if not untouched(stamp):print('Stopped on desktop input.',flush=True)


if __name__=='__main__':
    asyncio.run(main())
