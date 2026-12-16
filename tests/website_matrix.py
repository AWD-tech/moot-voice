"""Opt-in, reviewed public page checks. Each launch has an empty Chrome profile."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'worker'))
import quick,link_actions
import threading
from urllib.parse import urlsplit
from screen_reader import Reader,locate

OUT=ROOT/'.build/web-matrix.json'
CHROME=Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
# Fixed public pages, expected page title fragment, then visible body anchors.
PAGES=[
    ('example.org','Example Domain','Example Domain','Learn more'),
    ('www.iana.org','Internet Assigned Numbers Authority','Domain Names','Number Resources','Protocol Assignments'),
    ('www.python.org','Python','Downloads','Documentation','Community','Success Stories'),
    ('www.rust-lang.org','Rust','Learn','Governance','Get started','Tools'),
    ('go.dev','Go','Learn','Documentation','Why Go','Solutions'),
    ('www.sqlite.org','SQLite','About SQLite','Documentation','Download','Support'),
    ('www.postgresql.org','PostgreSQL','Documentation','Download','Community','About'),
    ('www.w3.org','W3C','Standards','Groups','About','Get involved'),
    ('www.gnu.org','GNU','About GNU','Software','Philosophy','Licenses'),
    ('www.kernel.org','Linux Kernel','Latest Release','HTTP','Git'),
    ('www.debian.org','Debian','Our Community','Our Operating System','Download'),
    ('www.freebsd.org','FreeBSD','Documentation','Get FreeBSD','Community'),
    ('git-scm.com','Git','Documentation','About','Community','Downloads'),
    ('www.lua.org','Lua','documentation','about','download','community'),
    ('www.perl.org','Perl','Download','Learn','Documentation','Community'),
    ('www.ruby-lang.org/en/','Ruby','Downloads','Documentation','Libraries','Community'),
    ('www.r-project.org','R:','The R Project for Statistical Computing','Getting Started','CRAN'),
    ('www.julialang.org','Julia','Download','Learn','Documentation','Community'),
    ('www.haskell.org','Haskell','Downloads','Documentation','Community','Get started'),
    ('www.apache.org','Apache','Projects','Community','Foundation','Support Apache'),
    ('www.openbsd.org','OpenBSD','Download','FAQ','Manual Pages','Donations'),
    ('www.vim.org','Vim','download','documentation','community','news'),
    ('www.llvm.org','LLVM','Documentation','Getting Started','Community','Download'),
    ('www.gnuplot.info','gnuplot','Documentation','Download','Demos'),
    ('www.cmake.org','CMake','Documentation','Download','Resources'),
    ('www.php.net','PHP','Downloads','Documentation','Get Involved'),
    ('www.w3schools.com','W3Schools','Tutorials','Exercises','Certificates'),
    ('www.gimp.org','GIMP','Download','Tutorials','Documentation'),
    ('www.blender.org','Blender','Download','Support','Get Involved'),
]


# Fixed tasks are separate from the production URL allowlist.
TASKS=[
    ('Learn more','iana.org/help/example-domains'),
    ('Domain Names','iana.org/domains'),
    ('Documentation','python.org/doc'),
    ('Learn','rust-lang.org/learn'),
    ('Learn','go.dev/learn'),
    ('Documentation','sqlite.org/docs.html'),
    ('Documentation','postgresql.org/docs'),
    ('Standards & groups','w3.org/standards'),
    ('Software','gnu.org/software'),
    ('FAQ','kernel.org/category/faq.html'),
    ('User Support','debian.org/support'),
    ('About','freebsd.org/about'),
    ('command-line tools','git-scm.com/tools/command-line'),
    ('documentation','lua.org/docs.html'),
    ('Learn','perl.org/learn.html'),
    ('Docs','ruby-lang.org/en/documentation'),
    ('About R','r-project.org/about.html'),
    ('Learn','julialang.org/learning'),
    ('Documentation','haskell.org/documentation'),
    ('Projects','apache.org/projects'),
]
ASSIGNED={page[0]:task for page,task in zip(PAGES,TASKS)}


def navigate(path,row,app,win,scoped):
    label,expected=ASSIGNED[path]
    command=link_actions.parse('Open '+label+' link')
    guard=quick.InputGuard(threading.Event())
    start=link_actions.document(quick,win)
    preview=link_actions.perform(quick,dict(op='preview',label=command),guard)
    if not isinstance(preview,dict):return False
    offered=urlsplit(preview['label'].split(' at ')[-1])
    if offered.scheme!='https' or offered.netloc.removeprefix('www.')+offered.path.rstrip('/')!=expected:
        row['unexpected']=True
        return False
    scoped()
    row['review']=True
    original=link_actions._target
    reviewed=link_actions._offer[3]
    def observe(*args):
        result=original(*args)
        if not result:row['recheck']='unavailable'
        elif result!=reviewed:
            names=('pid','app','window','node','point','source','url','context','exact')
            row['recheck']=[key for key,a,b in zip(names,reviewed,result) if a!=b]
        return result
    with patch.object(link_actions,'_target',observe):
        reply=link_actions.perform(quick,dict(op='open',token=preview['token']),guard)
    row['verified']=reply=='Link navigation verified.'
    row['stale']=reply.startswith('Link changed')
    row['unverified']=reply.startswith('Could not verify')
    if row['unverified']:time.sleep(.4)
    scoped()
    current=link_actions.document(quick,win)
    url=urlsplit(str(current or ''))
    row['sameWindow']=quick.attr(app,'FocusedWindow')==win
    row['changed']=bool(current and current!=start)
    row['destination']=bool(current!=start and quick.attr(app,'FocusedWindow')==win and
        url.scheme=='https' and not url.query and not url.fragment and
        url.netloc.removeprefix('www.')+url.path.rstrip('/')==expected)
    return True


class Interrupted(Exception):
    pass


def visit(path,title,anchors,row,stamp):
    def check():
        if not stamp or quick.input_stamp()!=stamp:raise Interrupted
    check()
    with tempfile.TemporaryDirectory(prefix='moot-matrix-',ignore_cleanup_errors=True) as home:
        p=subprocess.Popen([CHROME,'--user-data-dir='+home,'--no-first-run','--disable-background-networking',
            '--no-default-browser-check','--disable-sync','--disable-extensions','--disable-notifications',
            '--force-renderer-accessibility','--window-position=20,80','--window-size=1120,720',
            '--new-window','https://'+path],stderr=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stdin=subprocess.DEVNULL)
        try:
            front=quick.front
            end=time.monotonic()+12
            while front()!=p.pid:
                check()
                if p.poll() is not None or time.monotonic()>end:return
                time.sleep(.06)
            def scoped():
                check()
                if p.poll() is not None or front()!=p.pid:raise Interrupted
                return p.pid
            with patch.object(quick,'front',scoped):
                reader=Reader()
                app=quick.ax.AXUIElementCreateApplication(p.pid)
                quick.ax.AXUIElementSetMessagingTimeout(app,.2)
                while time.monotonic()<end:
                    time.sleep(.12)
                    scoped()
                    win=quick.attr(app,'FocusedWindow')
                    actual=str(quick.attr(win,'Title') or '')
                    if title.casefold() not in actual.casefold():continue
                    row['title']=True
                    if not row.get('settled'):
                        time.sleep(.85)
                        scoped()
                        row['settled']=True
                    if path in ASSIGNED and navigate(path,row,app,win,scoped):return
                    result=reader.handle('summary')
                    if (reader.pid!=p.pid or reader.win!=win or reader.title!=actual or reader.error
                            or title.casefold() not in result['answer'].casefold()):continue
                    row['summary']=True
                    if path in ASSIGNED:anchors=(ASSIGNED[path][0],)
                    for anchor in anchors:
                        hits=locate(reader.items,anchor)
                        if len(hits)!=1:continue
                        row['label']=True
                        before=hits[0]
                        mark=reader.handle('find',target=anchor,kind='point').get('overlay')
                        scoped()
                        if not mark or reader.win!=win or reader.pid!=p.pid or reader.title!=actual:continue
                        if (mark['kind']=='point' and abs(mark['x']-before['x'])<=before['width']/2+2 and
                                abs(mark['y']-before['y'])<=before['height']/2+2 and
                                quick.attr(app,'FocusedWindow')==win and quick.attr(win,'Title')==actual):
                            row['mark']=True
                            if path not in ASSIGNED:return
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
            time.sleep(.18)


def run(resume,extras=False,continue_pass=False):
    selected=PAGES if extras else PAGES[:20]
    primary={p[0].split('/')[0] for p in PAGES[:20]}
    if not CHROME.is_file() or not quick.ready(False):return 2
    previous=quick.kit.NSWorkspace.sharedWorkspace().frontmostApplication()
    stamp=quick.input_stamp()
    rows={}
    earlier_failures=[]
    if OUT.is_file():
        report=json.loads(OUT.read_text())
        prior=report['pages']+report.get('extras',[])
        for path,*_ in PAGES:
            domain=path.split('/')[0]
            for result in prior+report.get('earlier_failures',[]):
                if result.get('domain')==domain and result.get('verified') is False:
                    earlier_failures.append(dict(domain=domain,summary=result.get('summary') is True,
                                                 label=result.get('label') is True,verified=False))
            for r in prior:
                if r.get('domain')==domain and (continue_pass or
                    (resume and all(r.get(k) is True for k in ('verified','destination')))):
                    rows[domain]=dict(r,resumed=True)
    OUT.parent.mkdir(exist_ok=True)
    def save(interrupted):
        with tempfile.NamedTemporaryFile(dir=OUT.parent,mode='w',delete=False) as f:
            json.dump(dict(interrupted=interrupted,earlier_failures=earlier_failures,
                           pages=[r for d,r in rows.items() if d in primary],
                           extras=[r for d,r in rows.items() if d not in primary]),f,indent=2)
        Path(f.name).replace(OUT)
    def passed():
        return sum(r['verified'] and r['destination'] for d,r in rows.items() if d in primary)
    try:
        time.sleep(.5)
        for path,title,*anchors in selected:
            domain=path.split('/')[0]
            if domain in rows:continue
            started=time.monotonic()
            row=dict(domain=domain,summary=False,label=False,mark=False,review=False,verified=False,destination=False)
            try:visit(path,title,anchors,row,stamp)
            except Interrupted:raise
            except Exception:row['error']=True
            row['seconds']=round(time.monotonic()-started,3)
            rows[domain]=row
            save(False)
            print(json.dumps(row),flush=True)
    except (KeyboardInterrupt,Exception):
        save(True)
        return 2
    if previous and not previous.isTerminated() and quick.input_stamp()==stamp:
        previous.activateWithOptions_(0)
    return 0 if passed()>=20 else 1


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true',required=True)
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--continue-pass',action='store_true',help='Resume an interrupted pass, keeping its failures.')
    parser.add_argument('--extras',action='store_true')
    args=parser.parse_args()
    sys.exit(run(args.resume,args.extras,args.continue_pass))
