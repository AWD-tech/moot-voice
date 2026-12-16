"""Opt-in, foreground Moot utility tasks. No model, synthetic keys, scripts or saved edits."""
import argparse
from collections import deque
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import time
from urllib.parse import unquote, urlsplit

from app_matrix import APPS, ROOT, identifier, kit, matches, pump, quick, steps, untouched
import effects
import menu_actions

REPORT = ROOT/'.build/app-tasks.json'
SEARCH = {'dictionary':'quartz', 'font-book':'Helvetica', 'activity-monitor':'Finder', 'tips':'keyboard'}
DOCS = {'textedit':('.txt','A brief note about the moon'),
        'script-editor':('.applescript','-- A brief note about the moon')}
EXTRA = ['grapher','filemerge','icon-composer','automator','blender','audio-midi-setup','logic']
KEYS = ['calculator', *SEARCH, *DOCS, 'clock', 'system-information', 'chess', *EXTRA]
attr = quick.attr


class Halt(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Halt(reason)


def wait(test, seconds=1.5):
    end = time.monotonic()+seconds
    while time.monotonic()<end:
        pump()
        if test():
            return True
    return False


class Trial:
    def __init__(self, key, workspace, stamp, deadline, fixture):
        self.key, self.workspace, self.stamp, self.deadline = key, workspace, stamp, deadline
        self.fixture = fixture
        self.path = APPS[key]
        self.bundle = identifier(self.path)
        self.child = self.app = self.win = None
        self.row = dict(app=key,bundle=self.bundle,cleanup='not_launched',checks=[],commands=0)

    def is_set(self):
        return (time.monotonic() >= self.deadline or not untouched(self.stamp) or
                not matches(self.workspace,self.child,self.bundle))

    def current(self):
        require(untouched(self.stamp),'interrupted')
        require(time.monotonic()<self.deadline,'timeout')
        require(matches(self.workspace,self.child,self.bundle),'front_changed')
        # During an expensive search the AX server can time out on a single read.
        # Retry reads only. Never adopt a replacement AX window.
        win=attr(self.app,'FocusedWindow')
        if win is None and not self.is_set():
            pump()
            win=attr(self.app,'FocusedWindow')
        require(self.win and win==self.win and not self.is_set(),'window_changed')
        require(not attr(self.win,'Edited') and not steps.protected_context(
            quick,self.win,attr(self.app,'FocusedUIElement')), 'protected_or_edited')
        doc = attr(self.win,'Document')
        if self.fixture:
            path = unquote(urlsplit(str(doc or '')).path)
            require(path and Path(path).resolve()==self.fixture.resolve(), 'fixture_not_verified')
        else:
            require(not doc, 'unexpected_document')

    def launch(self):
        require(bool(self.bundle), 'not_installed')
        require(not kit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(self.bundle),'already_open')
        previous = {c.processIdentifier() for c in self.workspace.runningApplications()}
        config = kit.NSWorkspaceOpenConfiguration.configuration()
        config.setAddsToRecentItems_(False)
        config.setPromptsUserIfNeeded_(False)
        config.setAllowsRunningApplicationSubstitution_(False)
        config.setCreatesNewApplicationInstance_(True)
        config.setArguments_(['--factory-startup','--disable-autoexec'] if self.key=='blender'
                             else ['-ApplePersistenceIgnoreState','YES'])
        launched = []
        url = kit.NSURL.fileURLWithPath_(str(self.path))
        def done(child,error):
            launched.append(child if error is None else None)
        require(untouched(self.stamp),'interrupted')
        if self.fixture:
            self.workspace.openURLs_withApplicationAtURL_configuration_completionHandler_(
                [kit.NSURL.fileURLWithPath_(str(self.fixture))],url,config,done)
        else:
            self.workspace.openApplicationAtURL_configuration_completionHandler_(url,config,done)
        self.row['cleanup']='launch_unverified'
        require(wait(lambda:launched,self.deadline-time.monotonic()) and launched[0],'launch_failed')
        child=launched[0]
        pid=child.processIdentifier()
        require(pid not in previous and child.bundleIdentifier()==self.bundle and child.bundleURL()
                and Path(child.bundleURL().path()).resolve()==self.path.resolve(),'wrong_instance')
        self.child=child
        self.row['pid']=pid
        self.app=quick.ax.AXUIElementCreateApplication(pid)
        quick.ax.AXUIElementSetMessagingTimeout(self.app,.2)
        def ready():
            if not untouched(self.stamp):raise Halt('interrupted')
            if not child.isFinishedLaunching() or self.is_set():return False
            win=attr(self.app,'FocusedWindow')
            return win and attr(win,'Minimized')==False and (not self.fixture or attr(win,'Document'))
        require(wait(ready,self.deadline-time.monotonic()),'no_window')
        wait(lambda:False,1.5 if self.key in ('activity-monitor','font-book','logic') else .9)
        quick.ax.AXUIElementSetMessagingTimeout(self.app,.65)
        self.win=attr(self.app,'FocusedWindow')
        self.current()

    def cleanup(self):
        if not self.child:return
        if self.child.isTerminated():
            self.row['cleanup']='exited'
        elif (not untouched(self.stamp) or self.child.bundleIdentifier()!=self.bundle
              or any(attr(w,'Edited') for w in attr(self.app,'Windows') or ())):
            self.row['cleanup']='left_after_input_or_edits'
        else:
            self.child.terminate()
            self.row['cleanup']='terminated' if wait(self.child.isTerminated,3) else 'termination_pending'

    def command(self, action, check=False):
        self.current()
        self.row['commands']+=1
        result=quick.perform(action,self,check)
        self.current()
        return result

    def verify(self,name,condition):
        require(wait(condition),'unverified_'+name)
        self.current()
        self.row['checks'].append(name)

    def nodes(self):
        queue=deque([self.win])
        for _ in range(900):
            if not queue:return
            require(not self.is_set(),'target_changed')
            node=queue.popleft()
            if attr(node,'Hidden') or attr(node,'ProtectedContent'):continue
            role=attr(node,'Role')
            yield node,role
            if role not in ('AXStaticText','AXTextArea','AXTextField','AXButton','AXRow','AXImage'):
                children=attr(node,'VisibleChildren')
                queue.extend((attr(node,'Children') if children is None else children) or ())

    def target(self,words,roles):
        for word in words:
            matches=quick.find(self.win,word,self)
            if len(matches)!=1:continue
            node,_=matches[0]
            if attr(node,'Role') not in roles:continue
            found=quick.click_target('click '+word,self.win,self)
            if isinstance(found,tuple) and found[0]==node and not found[-1]:
                return word,node
        return None,None

    def search(self):
        self.row['task']='enter_search_query'
        term=SEARCH[self.key]
        field=attr(self.app,'FocusedUIElement')
        if attr(field,'Subrole')!='AXSearchField':
            word,field=self.target(('search','search fonts','search tips','search processes',
                                    'search dictionary','filter'),('AXTextField','AXComboBox'))
            if field is not None:
                require(attr(field,'Subrole')=='AXSearchField','no_search_control')
                require(attr(field,'Value')=='','existing_query')
                self.command('click '+word)
            else:
                bar=attr(self.app,'MenuBar')
                available=next((name for name in ('search','find') if
                    len(menu_actions._lookup(quick,bar,name,self.is_set))==1),None)
                require(available,'no_search_control')
                self.menu(available)
                field=attr(self.app,'FocusedUIElement')
                require(attr(field,'Subrole')=='AXSearchField','no_search_control')
            self.verify('search_focused',lambda:attr(self.app,'FocusedUIElement')==field)
        require(effects.ordinary_field(quick,field,self.win) and attr(field,'Value')=='' and
                attr(field,'Subrole')=='AXSearchField' and quick.point(field) and
                quick.hit(field,quick.point(field)), 'need_empty_visible_search')
        action='type '+term
        review=self.command(action,'remember')
        require(isinstance(review,dict) and not review.get('requiresExplicit') and
                quick.previous_field[0]==field and attr(field,'Value')=='','search_review_blocked')
        result=self.command(action,'reviewed')
        self.verify('exact_query',lambda:attr(field,'Value')==term and attr(field,'Window')==self.win)
        require(result=='Text verified.','driver_unverified')

    def document(self):
        self.row['task']='select_document_then_last_character'
        field=attr(self.app,'FocusedUIElement')
        value=attr(field,'Value')
        require(attr(field,'Role')=='AXTextArea' and isinstance(value,str) and
                value.rstrip('\n')==DOCS[self.key][1],'fixture_text_mismatch')
        for key,bounds in [('command a',(0,len(value))),('right',(len(value),0)),('shift left',(len(value)-1,1))]:
            if effects.selection(quick,field)==bounds:continue
            review=self.command(dict(key=key,preview=True),'key')
            require(isinstance(review,dict) and review.get('nonce'),'shortcut_review_blocked')
            result=self.command(dict(key=key,nonce=review['nonce']),'key')
            self.verify(key.replace(' ','_'),lambda:attr(self.app,'FocusedUIElement')==field and
                        attr(field,'Value')==value and effects.selection(quick,field)==bounds)
            require(result=='Selection verified.','driver_unverified')
        require(len(self.row['checks'])>=2,'selection_not_changed')

    def calculator(self):
        self.row['task']='calculate_four_plus_two'
        def display(text):
            for node,role in self.nodes():
                if role not in ('AXStaticText','AXTextField','AXTextArea','AXDisplay','AXGroup'):continue
                if attr(attr(node,'Parent'),'Role')=='AXButton':continue
                for key in ('Value','Description','Title'):
                    raw=str(attr(node,key)).lower().replace(' ','').replace('＋','+')
                    raw=raw.removeprefix('display:').removeprefix('result:').replace('plus','+')
                    if raw==text and quick.point(node) and quick.on_display(self.win,quick.point(node)):
                        return True
            return False
        # Never log previous calculations or clear a non-empty screen.
        if not display('0') or display('6'):
            self.row['display_roles']=sorted({r for _,r in self.nodes() if r and r.startswith('AX')})
            raise Halt('need_idle_display')
        for aliases,text in [(('4','four'),'4'),(('add','plus','addition'),'4+'),
                             (('2','two'),'4+2'),(('equals','equal'),'6')]:
            word,node=self.target(aliases,('AXButton',))
            require(node is not None,'button_unavailable_'+aliases[0])
            require(not display(text),'ambiguous_display')
            result=self.command('click '+word)
            self.verify('display_'+text,lambda:display(text))
            if result!='Control change verified.':
                self.row['independent_readback_required']=True

    def tabs(self):
        self.row['task']='switch_view_then_restore'
        names={'clock':('stopwatch','world clock','alarms','timers','alarm','timer'),
               'grapher':('2d graph','3d graph','2d','3d'),
               'activity-monitor':('cpu','memory','energy','disk','network')}[self.key]
        choices=[]
        def chosen(node):
            return attr(node,'Selected')==True or attr(node,'Value') in (1,'1')
        for name in names:
            label,node=self.target((name,),('AXRadioButton','AXButton','AXTab'))
            if node is not None:choices.append((label,node))
        prior=[pair for pair in choices if chosen(pair[1])]
        other=[pair for pair in choices if not chosen(pair[1]) and pair[0] in (names[:2] if self.key=='clock' else names)]
        require(len(prior)==1 and other,'views_unavailable')
        for action,(name,node) in [('view_changed',other[0]),('view_restored',prior[0])]:
            self.command('click '+name)
            self.verify(action,lambda:chosen(node) and sum(chosen(n) for _,n in choices)==1)

    def scroll(self):
        self.row['task']='scroll_hardware_report'
        bars=[attr(n,'VerticalScrollBar') for n,role in self.nodes() if role=='AXScrollArea']
        bars=[b for b in bars if b and isinstance(attr(b,'Value'),(int,float))]
        require(bars,'no_scroll_position')
        before=[attr(b,'Value') for b in bars]
        result=self.command('scroll down')
        self.verify('scroll_advanced',lambda:any(isinstance(attr(b,'Value'),(int,float)) and
                    attr(b,'Value')>v for b,v in zip(bars,before)))
        require(result=='Scroll verified.','driver_unverified')

    def menu(self,name):
        target=self.command({},'identify')
        require(isinstance(target,dict) and target.get('ref') and
                quick.window_reference.saved[-1]==self.win,'missing_reference')
        status=self.command(dict(ref=target['ref'],verb='menu',menu=name),'reference')
        require(status=='Menu change verified.','menu_change_unverified')

    def compare_fields(self):
        # Move focus between file inputs. Never enter a path or start comparison.
        self.row['task']='switch_compare_inputs'
        fields=[]
        for side in ('left','right'):
            word,node=self.target((side,side+' file',side+' path'),('AXTextField','AXComboBox'))
            require(node is not None and effects.ordinary_field(quick,node,self.win) and
                    attr(node,'Value')=='','no_empty_pair')
            fields.append((word,node))
        require(fields[0][1]!=fields[1][1],'no_empty_pair')
        if attr(self.app,'FocusedUIElement')==fields[0][1]:fields.reverse()
        for word,node in fields:
            require(attr(node,'Value')=='','field_changed')
            result=self.command('click '+word)
            self.verify(word.replace(' ','_')+'_focused',lambda:attr(self.app,'FocusedUIElement')==node
                        and attr(node,'Value')=='')
            require(result=='Control change verified.','driver_unverified')

    def panel(self):
        self.row['task']='toggle_sidebar_and_restore'
        bar=attr(self.app,'MenuBar')
        def available():
            return [action for action in ('show sidebar','hide sidebar') if
                    len(menu_actions._lookup(quick,bar,action,self.is_set))==1]
        initial=available()
        require(len(initial)==1,'no_sidebar')
        alternate='show sidebar' if initial[0]=='hide sidebar' else 'hide sidebar'
        self.menu(initial[0])
        self.verify('sidebar_changed',lambda:available()==[alternate])
        self.menu(alternate)
        self.verify('sidebar_restored',lambda:available()==initial)

    def window_roundtrip(self):
        self.row['task']='minimize_and_restore_window'
        target=self.command({},'identify')
        require(isinstance(target,dict) and target.get('ref') and
                quick.window_reference.saved[-1]==self.win,'missing_reference')
        class Backoff:
            def is_set(inner):
                return not untouched(self.stamp) or time.monotonic()>=self.deadline
        stop=Backoff()
        for verb,want in [('minimize',True),('restore',False)]:
            require(not stop.is_set() and not self.child.isTerminated(),'interrupted')
            self.row['commands']+=1
            result=quick.perform(dict(ref=target['ref'],verb=verb),stop,'reference')
            require(wait(lambda:attr(self.win,'Minimized')==want),'unverified_'+verb)
            self.row['checks'].append(verb)
            require(result==('Minimized.' if want else 'Restored.'),'driver_unverified')
        self.current()

    def run(self):
        self.launch()
        try:
            if self.key in SEARCH:self.search()
            elif self.fixture:self.document()
            elif self.key in ('clock','grapher'):self.tabs()
            elif self.key=='calculator':self.calculator()
            elif self.key=='system-information':self.scroll()
            elif self.key=='filemerge':self.compare_fields()
            elif self.key in ('automator','icon-composer'):self.panel()
            else:self.window_roundtrip()
        except Halt as error:
            # Only offer a separate window task when no mutation was attempted.
            # Preserve the original limitation instead of passing the intended task.
            if self.row['commands'] or str(error) not in (
                    'no_search_control','no_sidebar','no_empty_pair','views_unavailable','need_idle_display',
                    'button_unavailable_4','need_empty_visible_search'):raise
            self.current()
            self.row['unavailable_task']=self.row['task']
            self.row['reason']=str(error)
            if self.key in ('activity-monitor','tips'):
                try:
                    if self.key=='activity-monitor':self.tabs()
                    else:self.panel()
                    return
                except Halt as alternative:
                    if self.row['commands'] or str(alternative) not in ('no_sidebar','views_unavailable'):raise
                    self.row['alternative_unavailable']=str(alternative)
            self.window_roundtrip()
        self.current()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--only',default=','.join(KEYS))
    parser.add_argument('--timeout',type=int,default=20)
    args=parser.parse_args()
    keys=list(dict.fromkeys(args.only.split(',')))
    if not set(keys)<=set(KEYS) or not 6<=args.timeout<=60:parser.error('Invalid app list or timeout.')
    if not args.run:
        print(','.join(keys))
        return
    if not quick.ready(False):parser.error('Accessibility required.')
    workspace=kit.NSWorkspace.sharedWorkspace()
    original=workspace.frontmostApplication()
    stamp=quick.input_stamp()
    REPORT.parent.mkdir(exist_ok=True)
    report=json.loads(REPORT.read_text()) if REPORT.exists() else {'results':{}}
    manifest=hashlib.sha256()
    for path in sorted((ROOT/'worker').glob('*.py'))+[Path(__file__),ROOT/'tests/app_matrix.py']:
        manifest.update(path.name.encode()+b'\0'+path.read_bytes())
    try:
        for key in keys:
            if not untouched(stamp):break
            with quick.objc.autorelease_pool():
                fixture=None
                if key in DOCS:
                    suffix,value=DOCS[key]
                    fixture=Path(tempfile.mkdtemp(prefix='MootTask-'))/('Example'+suffix)
                    fixture.write_text(value)
                start=time.monotonic()
                trial=Trial(key,workspace,stamp,start+args.timeout,fixture)
                row=trial.row
                try:
                    trial.run()
                    row['status']='verified'
                except Halt as error:
                    row['status']=str(error)
                except Exception as error:
                    row['status']='error_'+type(error).__name__
                finally:
                    trial.cleanup()
                    # Never remove a file the user took over, even in our private temporary folder.
                    if fixture and row['cleanup'] in ('terminated','exited','not_launched'):
                        if fixture.is_file() and fixture.read_bytes()==DOCS[key][1].encode():
                            fixture.unlink()
                            try:fixture.parent.rmdir()
                            except OSError:pass
                row.update(source_sha256=manifest.hexdigest(),seconds=round(time.monotonic()-start,2),
                           utc=datetime.now(timezone.utc).isoformat())
                report['results'][key]=row
                temp=REPORT.with_suffix('.tmp')
                temp.write_text(json.dumps(report,indent=2)+'\n')
                temp.replace(REPORT)
                print(key,row['status'],row['checks'],row['cleanup'],flush=True)
                if row['cleanup'] not in ('terminated','exited','not_launched'):break
    finally:
        if original and not original.isTerminated() and untouched(stamp):
            original.activateWithOptions_(kit.NSApplicationActivateIgnoringOtherApps)


if __name__=='__main__':
    main()
