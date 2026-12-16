"""Opt-in real composer test. Launches only a private local build and a fixture.
Run via scripts/test-composer.sh. Requires a Mac with an interactive desktop.
"""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import select
import shutil
import subprocess as sp
import tempfile
from datetime import datetime, timezone
import time
from contextlib import ExitStack

import Quartz as q
import numpy as np
import AppKit as kit
import ApplicationServices as ax

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT/'.build'
APP = BUILD/'Moot.app'
LIB = Path('Library/Application Support/MootVoice')
RUNTIME = Path(os.environ.get('MOOT_TEST_RUNTIME', Path.home()/LIB))
LOG = {}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def attr(element, key):
    code, value = ax.AXUIElementCopyAttributeValue(element, 'AX'+key, None)
    if not code:
        return value


def until(probe, message, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = probe()
        if value:
            return value
        kit.NSRunLoop.currentRunLoop().runUntilDate_(kit.NSDate.dateWithTimeIntervalSinceNow_(.035))
    raise AssertionError(message)


def close(child):
    if child.poll() is None:
        try:
            if child.stdin:
                child.stdin.close()
            else:
                child.terminate()
            child.wait(timeout=4)
        except sp.TimeoutExpired:
            child.kill()
            child.wait()
    if child.stdout:
        child.stdout.close()


def launch(home, stack):
    # Preserve the compiled code. Give this copy a separate preferences domain
    # and redirect FileManager's home before any framework starts.
    sp.run(['codesign','--verify','--deep','--strict',APP],check=True)
    sp.run(['shasum','-a','256','--check','--status',APP/'Contents/Resources/sources.sha256'],
           cwd=ROOT,check=True)
    trial = home/'ComposerTrial.app'
    shutil.copytree(APP,trial)
    info = trial/'Contents/Info.plist'
    meta = plistlib.loads(info.read_bytes())
    meta['CFBundleIdentifier'] = 'local.moot.voice.composertrial'
    info.write_bytes(plistlib.dumps(meta))
    sp.run(['codesign','--sign','-','--force',trial],check=True)
    sp.run(['codesign','--verify','--deep','--strict',trial],check=True)
    binary = Path('Contents/MacOS')/meta['CFBundleExecutable']
    def code(bundle):
        return sp.check_output(['otool','-s','__TEXT','__text',bundle/binary]).splitlines()[1:]
    instructions=code(trial)
    assert instructions==code(APP) and len(instructions)>5
    runtime = home/LIB
    runtime.mkdir(parents=True)
    (runtime/'empty').mkdir()
    shutil.copytree(RUNTIME/'venv',runtime/'venv',symlinks=True)
    sources = sorted((ROOT/'worker').glob('*.py'))
    for f in sources:
        shutil.copy2(f,runtime/f.name)
        assert sha(f)==sha(runtime/f.name)
    for model in ('tiny.bin','base.bin','speech.onnx'):
        if (RUNTIME/model).exists():
            shutil.copyfile(RUNTIME/model,runtime/model)
    manifest = ''.join(f'{sha(runtime/f.name)}  worker/{f.name}\n' for f in sources)
    LOG['build'] = dict(version=meta['CFBundleShortVersionString'],build=meta['CFBundleVersion'],
        base=sp.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        native=sha(APP/binary),trialNative=sha(trial/binary),bundle=meta['CFBundleIdentifier'],
        nativeCodeMatches=True,fixture=sha(ROOT/'tests/composer_fixture.swift'),
        driver=sha(Path(__file__)),startedUTC=datetime.now(timezone.utc).isoformat(),
        worker=hashlib.sha256(manifest.encode()).hexdigest(),engine=sha(runtime/'engine.py'),
        files={f.name:sha(runtime/f.name) for f in sources})
    print('Local native',LOG['build']['native'],'worker', LOG['build']['worker'],flush=True)
    env = dict(os.environ, CFFIXED_USER_HOME=str(home),HOME=str(home))
    child = sp.Popen([trial/binary,'-permissionSetupShown','YES','-voice','Off',
                      '-provider','Local','-auto','YES','-bindings','(0,0,0,0,0)'],
                     cwd=home,env=env,stderr=sp.DEVNULL)
    stack.callback(close,child)
    def running():
        assert child.poll() is None, 'Trial app exited'
        rows = sp.check_output(['ps','-axo','pid=,ppid=,command='],text=True).splitlines()
        procs = [row.split(None,2) for row in rows if len(row.split(None,2))==3]
        for pid,parent,cmd in procs:
            if parent!=str(child.pid) or 'engine.py' not in cmd:
                continue
            assert str(runtime/'engine.py') in cmd, 'Unexpected worker path'
            workers = [c for _,p,c in procs if p==pid]
            return all(any(str(runtime/name) in c for c in workers)
                       for name in ('quick.py','screen_reader.py'))
    until(running,'Expected local engine, quick and screen_reader children',12)
    LOG['isolatedWorkers'] = True
    return child


def foreground():
    app=kit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return app.processIdentifier() if app else None


class Composer:
    def __init__(self, child, fixture):
        self.pid=child.pid
        self.app=ax.AXUIElementCreateApplication(child.pid)
        ax.AXUIElementSetMessagingTimeout(self.app,.3)
        self.fixture=fixture
        self.fields={}
        self.history=[]
        LOG['requests']=self.history

    def snapshot(self, command='state'):
        self.fixture.stdin.write(command+'\n')
        self.fixture.stdin.flush()
        assert select.select([self.fixture.stdout],[],[],2)[0], 'Fixture timed out'
        return json.loads(self.fixture.stdout.readline())

    def controls(self):
        elements=list(attr(self.app,'Windows') or ())
        controls={}
        lines=[]
        for element in elements:
            if len(elements)>100:raise AssertionError('Unexpected trial UI')
            role=attr(element,'Role')
            if role in ('AXButton','AXTextField'):
                name=attr(element,'Description') or attr(element,'Title')
                controls[str(name)]=element
            elif role=='AXStaticText':
                lines.append(str(attr(element,'Value') or ''))
            else:
                elements.extend(attr(element,'Children') or ())
        self.fields=controls
        self.lines=lines
        return controls

    def press(self,name):
        node=until(lambda:self.controls().get(name),'Missing button '+name)
        assert ax.AXUIElementGetPid(node,None)==(0,self.pid)
        if name not in ('Stop','Close'):
            assert foreground()==self.fixture.pid, 'User changed focus. Aborting trial.'
        code=ax.AXUIElementPerformAction(node,'AXPress')
        if name!='Close':assert code==0,(name,code)

    def send(self,phrase):
        if 'Ask Moot' not in self.controls():
            self.press('Type instead')
        node=until(lambda:self.controls().get('Ask Moot'),'Missing composer')
        assert ax.AXUIElementGetPid(node,None)==(0,self.pid)
        assert ax.AXUIElementSetAttributeValue(node,'AXValue',phrase)==0
        assert attr(node,'Value')==phrase
        self.press('Send')

    def request(self,phrase,review=False):
        started=time.monotonic()
        if phrase=='Confirm':
            self.press('Confirm')
        else:
            self.send(phrase)
        def result():
            ui=self.controls()
            if review and 'Confirm' in ui and any('Review' in l for l in self.lines):
                return True
            if 'Type instead' in ui and 'Ready' in self.lines and len(self.lines)>1:
                return True
        try:
            until(result,'No answer to '+phrase,19 if phrase=='Read my screen' else 10)
        finally:
            print(phrase,'=>',self.lines,round(time.monotonic()-started,3),flush=True)
        self.history.append(dict(request=phrase,visible=self.lines,seconds=round(time.monotonic()-started,3)))
        return '\n'.join(self.lines)


def rendered_center(ui):
    """Measure only our trial's transparent canvas, never desktop pixels."""
    def canvas():
        windows = q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly, 0)
        return next((w for w in windows if w['kCGWindowOwnerPID']==ui.pid
                     and w['kCGWindowBounds']['Width']>500 and w['kCGWindowBounds']['Height']>400),None)
    w=until(canvas,'No annotation canvas')
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        png=Path(temp)/'mark.png'
        sp.run(['screencapture','-x','-o','-l'+str(w['kCGWindowNumber']),png],check=True)
        bitmap=kit.NSBitmapImageRep.imageRepWithData_(kit.NSData.dataWithContentsOfFile_(str(png)))
        assert bitmap.hasAlpha() and bitmap.bitsPerPixel()==32
        height,width=bitmap.pixelsHigh(),bitmap.pixelsWide()
        rows=np.frombuffer(bitmap.bitmapData(),dtype=np.uint8)
        pixels=rows.reshape((height,-1))[:,:4*width].reshape((height,width,4))
        ys,xs=np.nonzero(pixels[:,:,3]>90)
        assert len(xs)>20 and max(xs)-min(xs)<width/2
        b=w['kCGWindowBounds']
        diameter=[float((max(xs)-min(xs))*b['Width']/width),float((max(ys)-min(ys))*b['Height']/height)]
        rgb=pixels[ys,xs,:3].astype(int)
        blue=int((rgb[:,2]-rgb[:,0]>50).sum())
        gold=int((rgb[:,0]-rgb[:,2]>50).sum())
        print('Ink diameter in points',diameter,'blue / gold pixels',blue,gold,flush=True)
        LOG.setdefault('inkSamples',[]).append(dict(diameter=diameter,blue=blue,gold=gold))
        return [round(b['X']+(min(xs)+max(xs))*b['Width']/(2*width),2),
                round(b['Y']+(min(ys)+max(ys))*b['Height']/(2*height),2)]


def exercise_followups(ui):
    start=ui.snapshot()[0]['hits'][0]
    assert 'Marked' in ui.request('Circle the Cobalt Check checkbox')
    time.sleep(.72)
    before=rendered_center(ui)
    ui.snapshot('move')
    time.sleep(1.1)
    after=rendered_center(ui)
    print('Rendered centers',before,after,flush=True)
    assert abs(after[0]-before[0]-80)<3 and abs(after[1]-before[1])<3
    LOG['trackedMark']=[before,after]
    for sample in LOG['inkSamples']:
        w,h=sample['diameter']
        assert abs(w-h)<5 and 24<=w<=48,sample
        assert max(sample['blue'],sample['gold'])>20,sample
    assert 'is on' in ui.request('Turn it on')
    assert ui.snapshot()[0]['hits']==[start+1,0,0]
    assert 'already on' in ui.request('Turn it on again')
    assert ui.snapshot()[0]['hits']==[start+1,0,0]
    assert 'is on' in ui.request('Is it still on?')
    ui.snapshot('flip')
    assert 'is off' in ui.request('What about now?')
    assert 'is on' in ui.request('Turn it on')
    assert 'is off' in ui.request('Actually, turn it back off')
    actual=ui.snapshot()
    assert actual[0]['hits']==[start+3,0,0] and not any(actual[0]['checks'])
    LOG['switch']=actual
    ui.snapshot('second')
    until(lambda:ui.snapshot()[1]['key'],'Second fixture failed to focus')
    reply=ui.request('Turn it on')
    assert 'changed' in reply or 'first' in reply or 'again' in reply,reply
    assert ui.snapshot()[1]['hits']==[0,0,0]
    ui.snapshot('first')
    until(lambda:ui.snapshot()[0]['key'],'First fixture failed to focus')
    ui.snapshot('rename')
    assert 'Watching' in ui.request('Watch my screen')
    ui.snapshot('change')
    time.sleep(.85)
    assert 'Plum Rainbow' in ui.request('What changed?')
    assert 'off' in ui.request('Stop watching')
    assert 'Orchid' in ui.request('Click Cobalt Check then click Orchid Gate',review=True)
    ui.press('Quick actions')
    ui.press('Pause task')
    until(lambda:ui.controls() and 'Ready' in ui.lines and any('Paused' in l for l in ui.lines),'Pause failed')
    assert ui.snapshot()[0]['hits']==[start+3,0,0]
    assert 'Orchid Gate' in ui.request('Resume task',review=True)
    assert ui.snapshot()[0]['hits']==[start+3,0,0]
    # Stop must discard the unconfirmed plan, including its retry state.
    ui.press('Stop')
    until(lambda:'Ask Moot' in ui.controls() and 'Ready' in ui.lines,'Stop did not settle')
    assert 'No' in ui.request('Resume task')
    assert ui.snapshot()[0]['hits']==[start+3,0,0]
    assert 'queued' in ui.request('Queue task click Cobalt Check then click Jade Sentinel')
    assert 'queued' in ui.request('List tasks')
    assert 'Jade Sentinel' in ui.request('Start next task',review=True)
    assert ui.snapshot()[0]['hits']==[start+3,0,0]
    ui.press('Stop')
    until(lambda:'Ask Moot' in ui.controls() and 'Ready' in ui.lines,'Queue stop failed')
    assert ui.snapshot()[0]['hits']==[start+3,0,0]
    assert 'Show numbers' in ui.request('What can I say?')
    assert 'numbered control' in ui.request('Show numbers')
    assert 'verified' in ui.request('Click number one')
    assert ui.snapshot()[0]['hits']==[start+4,0,0]
    assert 'numbered control' in ui.request('Show numbers')
    ui.snapshot('second')
    until(lambda:ui.snapshot()[1]['key'],'Second fixture failed to focus')
    rejected=ui.request('Click number one')
    assert 'changed' in rejected or 'first' in rejected,rejected
    assert ui.snapshot()[1]['hits']==[0,0,0]
    ui.snapshot('first')
    until(lambda:ui.snapshot()[0]['key'],'First fixture failed to focus')
    assert 'microphone' in ui.request('When I snap my fingers scroll down',review=True)
    assert 'saved' in ui.request('Confirm')
    assert 'paused' in ui.request('Show trigger status')
    assert 'forgotten' in ui.request('Forget trigger')
    LOG['displays']=len(kit.NSScreen.screens())
    if LOG['displays']>1:
        assert 'Marked' in ui.request('Circle Cobalt Check')
        ui.snapshot('external')
        time.sleep(1.2)
        external=rendered_center(ui)
        assert any(abs(a-b)>200 for a,b in zip(after,external))
        LOG['externalMark']=external
        assert 'display changed' in ui.request('Turn it off').lower()
        assert ui.snapshot()[0]['hits']==[start+4,0,0]


def exercise(ui):
    until(lambda:foreground()==ui.fixture.pid,'Fixture not in front')
    until(lambda:'Ask Moot' in ui.controls() and 'Ready' in ui.lines,'Composer not ready',24)
    until(lambda:foreground()==ui.fixture.pid and ui.snapshot()[0]['key'],'Fixture lost focus before the trial')
    assert 'ComposerFixture' in ui.request('Identify the focused app.')
    LOG['initial']=ui.snapshot()
    before=ui.request('Describe my screen.')
    assert 'Copper Comet' in before,before
    LOG['changedLabel']=ui.snapshot('change')
    assert LOG['changedLabel'][0]['label']=='Plum Rainbow'
    assert LOG['changedLabel'][0]['title']==LOG['initial'][0]['title']=='Lab'
    after=ui.request('What about now?')
    assert 'Plum Rainbow' in after and 'Copper Comet' not in after,after

    assert 'Plum Rainbow' in ui.request('Read my screen')
    LOG['secondLabel']=ui.snapshot('rename')
    assert LOG['secondLabel'][0]['label']=='Mint Lantern'
    assert LOG['secondLabel'][0]['title']=='Lab'
    answer=ui.request('What about now?')
    assert 'Mint Lantern' in answer and 'Plum Rainbow' not in answer,answer
    assert 'Control change verified' in ui.request('Click Cobalt Check')
    actual=ui.snapshot()
    assert actual[0]['hits']==[1,0,0] and actual[0]['checks']==[True,False,False],actual
    LOG['click']=actual
    # Same labels and same application, but a different native window.
    pair='Click Cobalt Check then click Jade Sentinel'
    assert 'Cobalt' in ui.request(pair,review=True)
    ui.snapshot('second')
    until(lambda:ui.snapshot()[1]['key'],'Second fixture failed to focus')
    changed=ui.request('Confirm')
    assert 'changed' in changed.lower(),changed
    actual=ui.snapshot()
    assert actual[0]['hits']==[1,0,0] and actual[1]['hits']==[0,0,0],actual
    LOG['changedWindow']=actual

    ui.snapshot('first')
    until(lambda:ui.snapshot()[0]['key'],'First fixture failed to focus')
    assert 'Type Moot' in ui.request('Type Moot',review=True)
    original=ui.snapshot()[0]
    assert original['text']=='Hello 🌎 Demo' and original['range']==[9,4],original
    assert 'Text verified' in ui.request('Confirm')
    actual=ui.snapshot()
    assert actual[0]['text']=='Hello 🌎 Moot' and actual[0]['range']==[13,0],actual
    LOG['edited']=actual
    assert 'still matches' in ui.request('Verify the typed text')
    assert 'Press shift left' in ui.request('Press Shift Left',review=True)
    assert 'Selection verified' in ui.request('Confirm')
    assert ui.snapshot()[0]['range']==[12,1]
    assert 'Press command a' in ui.request('Press Command A',review=True)
    assert 'Selection verified' in ui.request('Confirm')
    assert ui.snapshot()[0]['range']==[0,13]
    assert 'Press end' in ui.request('Press End',review=True)
    assert 'Selection verified' in ui.request('Confirm')
    assert ui.snapshot()[0]['range']==[13,0]
    LOG['selection']=ui.snapshot()
    assert 'Type again' in ui.request('Type again',review=True)
    ui.snapshot('caret')
    moved=ui.request('Confirm')
    assert 'changed' in moved.lower(),moved
    actual=ui.snapshot()
    assert actual[0]['text']=='Hello 🌎 Moot' and actual[0]['range']==[0,0],actual
    LOG['changedSelection']=actual

    # Hold the next target disabled until after Stop. It must never be pressed.
    triple='Click Cobalt Check then click Orchid Gate then click Jade Sentinel'
    assert 'Cobalt' in ui.request(triple,review=True)
    ui.press('Confirm')
    until(lambda:ui.snapshot()[0]['hits']==[2,0,0],'First step did not execute')
    until(lambda:ui.controls() and any('Step 2/3' in line for line in ui.lines),
          'Did not enter second step',1.1)
    LOG['beforeStop']=ui.lines
    assert not ui.snapshot()[0]['gateEnabled']
    interrupted=time.monotonic()
    ui.press('Stop')
    until(lambda:'Ask Moot' in ui.controls() and 'Ready' in ui.lines,'Stop did not settle')
    assert ui.snapshot('enable')[0]['gateEnabled']
    LOG['gateEnabledSecondsAfterStop']=round(time.monotonic()-interrupted,3)
    assert LOG['gateEnabledSecondsAfterStop']<1.0,'Could not test before the normal step deadline'
    time.sleep(1.6)
    actual=ui.snapshot()
    assert actual[0]['hits']==[2,0,0] and actual[1]['hits']==[0,0,0],actual
    assert actual[0]['checks']==[False,False,False] and actual[0]['text']=='Hello 🌎 Moot',actual
    LOG['afterStop']=actual
    print('Stop during step 2, final state', actual, flush=True)
    assert 'ComposerFixture' in ui.request('Which application has focus?')


def run():
    if not __debug__:raise RuntimeError('Run with assertions enabled')
    assert ax.AXIsProcessTrusted(), 'Accessibility is required for the trial driver'
    with tempfile.TemporaryDirectory(prefix='composer.',dir=BUILD) as path, ExitStack() as stack:
        home=Path(path)
        exe=home/'ComposerFixture'
        sp.run(['swiftc','-swift-version','5',ROOT/'tests/composer_fixture.swift','-o',exe],check=True)
        previous=kit.NSWorkspace.sharedWorkspace().frontmostApplication()
        child=launch(home,stack)
        # Finish loading first. Keep the time this trial needs foreground short.
        probe=Composer(child,None)
        until(lambda:'Ask Moot' in probe.controls() and 'Ready' in probe.lines,'Composer not ready',30)
        until(lambda:q.CGEventSourceSecondsSinceLastEventType(q.kCGEventSourceStateHIDSystemState,q.kCGAnyInputEventType)>5,
              'Input in use. The fixture did not take focus.',90)
        fixture=sp.Popen([exe],stdin=sp.PIPE,stdout=sp.PIPE,text=True,cwd=home,
                         env=dict(os.environ,CFFIXED_USER_HOME=path,HOME=path))
        stack.callback(close,fixture)
        ui=Composer(child,fixture)
        try:
            exercise(ui)
            exercise_followups(ui)
        except BaseException:
            print('Trial UI:',list(ui.controls()),ui.lines,flush=True)
            raise
        finally:
            if child.poll() is None and 'Close' in ui.controls():
                ui.press('Close')
                child.wait(timeout=4)
            if foreground()==fixture.pid and previous and not previous.isTerminated():
                previous.activateWithOptions_(kit.NSApplicationActivateIgnoringOtherApps)
    LOG['passed']=True
    (BUILD/'composer-trial.json').write_text(json.dumps(LOG,indent=2)+'\n')
    print('Composer trial passed.')


if __name__=='__main__':
    run()
