"""Opt-in content tasks on disposable sample documents. No menu writes or private documents."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
from unittest.mock import patch
from urllib.parse import urlsplit,unquote

from app_tasks import APPS,ROOT,Trial,attr,quick,kit,require,wait,Halt,untouched
import screen_reader,visual_questions

OUT=ROOT/'.build/visual-tasks.json'
APPS['xcode']=Path('/Applications/Xcode.app')
TASKS={
    'preview':('What is the invoice total on this document?','$42.30'),
    'quicktime-player':('What is the meeting time on this video?','9 AM'),
    'colorsync-utility':('Sample the center color',None),
    'aseprite':('Sample the center color',None),
    'photoshop':('What is the project name on this image?','Plum Rainbow'),
    'xcode':('Select the complete sample text, then select its last character',None)
}


class Visual(Trial):
    def inspect(self):
        request,expected=TASKS[self.key]
        self.row['task']=request
        self.launch()
        if self.key=='xcode':
            self.document()
            return
        pid=self.child.processIdentifier()
        front=quick.front
        def pinned():
            self.current()
            return pid if front()==pid else -1
        reader=screen_reader.Reader()
        op,target=visual_questions.parse(request.strip('?'))
        with patch.object(quick,'front',pinned):
            for attempt in range(2):
                self.current()
                answer=reader.handle(op,target)['answer']
                self.row['commands']+=1
                self.current()
                if expected and answer==expected:
                    self.row['checks'].append('exact_visible_value')
                    return
                if expected is None:
                    match=re.fullmatch('Center color is #([0-9A-F]{6})[.]',answer)
                    if match and max(abs(a-b) for a,b in zip(bytes.fromhex(match[1]),(32,130,176)))<=6:
                        self.row['checks'].append('sRGB_within_6')
                        return
                if reader.error==screen_reader.WATCH_FOCUS:raise Halt('unverified_keyboard_focus')
                if reader.error:raise Halt('stale_or_unavailable')
                wait(lambda:False,.55)
        raise Halt('visible_result_unverified')


def run(keys):
    exe=ROOT/'.build/VisualFixture'
    subprocess.run(['swiftc',Path(__file__).with_name('VisualFixture.swift'),'-o',exe],check=True)
    report=json.loads(OUT.read_text()) if OUT.exists() else {}
    ws=kit.NSWorkspace.sharedWorkspace()
    previous=ws.frontmostApplication()
    stamp=quick.input_stamp()
    for key in keys:
        if not untouched(stamp):break
        with tempfile.TemporaryDirectory(prefix='Moot-visual-') as folder:
            f=Path(folder)/'MootPalette.png'
            subprocess.run([exe,f],check=True)
            if key=='xcode':
                f=f.with_suffix('.txt')
                f.write_text('First line. Second line.')
            if key=='quicktime-player':
                video=f.with_suffix('.mov')
                subprocess.run(['ffmpeg','-v','error','-loop','1','-i',f,'-t','3','-r','10',
                                '-c:v','h264','-pix_fmt','yuv420p',video],check=True)
                f=video
            trial=Visual(key,ws,stamp,time.monotonic()+23,f)
            with quick.objc.autorelease_pool():
                try:
                    trial.inspect()
                    trial.row['status']='verified'
                except Halt as err:trial.row['status']=str(err)
                except Exception as err:trial.row['status']=type(err).__name__
                finally:trial.cleanup()
            report[key]=trial.row
            print(key,trial.row['status'],trial.row['cleanup'],flush=True)
            OUT.write_text(json.dumps(report,indent=2)+'\n')
            if trial.row['cleanup'] in ('left_after_input_or_edits','termination_pending','launch_unverified'):break
    if untouched(stamp) and previous and not previous.isTerminated():previous.activateWithOptions_(0)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--run',action='store_true',required=True)
    parser.add_argument('--only',default=','.join(TASKS))
    args=parser.parse_args()
    chosen=args.only.split(',')
    if not set(chosen)<=set(TASKS):parser.error('Invalid app')
    run(chosen)
