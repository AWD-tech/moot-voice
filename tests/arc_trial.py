"""Fixed offline ARC-AGI-1 public evaluation slice. No downloads or provider.

Run from the checkout with the Moot Python environment after placing the pinned
official ZIP at .build/arc-ag1.zip. Reports are local and contain no task grids.
Each invocation of the solver receives training pairs and one test input only.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import ZipFile


ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/'.build'
SOLVER=ROOT/'worker'/'arc_reasoning.py'
REVISION='399030444e0ab0cc8b4e199870fb20b863846f34'
ARCHIVE_SHA='c57507f289aa398fc22547901ee05af61c8e71e4fe6795b73ee4dd5795bd8950'
PREFIX=f'ARC-AGI-{REVISION}/data/evaluation/'
COUNT=20


def digest(raw):
    return sha256(raw).hexdigest()


def save(name,data):
    contents=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
    (BUILD/name).write_bytes(contents)
    return digest(contents)


def predict(train,query,folder,deadline):
    # No answer, identifier, archive or sibling test inputs enter the child.
    request=json.dumps(dict(train=train,test_input=query),separators=(',',':')).encode()
    remaining=deadline-time.monotonic()
    if remaining<=0:return None,'timeout'
    try:
        child=subprocess.run([sys.executable,'-IB',str(SOLVER)],input=request,capture_output=True,
                             timeout=min(5,remaining),cwd=folder,env={
                                 'HOME':folder,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1',
                                 'VECLIB_MAXIMUM_THREADS':'1'})
    except subprocess.TimeoutExpired:
        return None,'timeout'
    if child.returncode:return None,'error'
    try:answer=json.loads(child.stdout)
    except ValueError:return None,'error'
    if answer is None:return None,'abstained'
    if (type(answer) is not list or not 1<=len(answer)<=30 or type(answer[0]) is not list or
            not 1<=len(answer[0])<=30 or not all(type(row) is list and len(row)==len(answer[0])
            and all(type(v) is int and 0<=v<=9 for v in row) for row in answer)):
        return None,'invalid'
    return answer,'predicted'


def trial():
    raw=(BUILD/'arc-ag1.zip').read_bytes()
    if digest(raw)!=ARCHIVE_SHA:raise SystemExit('ARC archive digest mismatch.')
    with ZipFile(BytesIO(raw)) as archive:
        names=sorted(name for name in archive.namelist()
                     if name.startswith(PREFIX) and re.fullmatch('[0-9a-f]{8}\\.json',name[len(PREFIX):]))
        if len(names)!=400 or len(set(names))!=400:
            raise SystemExit('Unexpected public evaluation inventory.')
        selected=[(Path(path).stem,archive.read(path)) for path in names[:COUNT]]
    solver_hash=digest(SOLVER.read_bytes())
    manifest=dict(dataset='ARC-AGI-1',source='https://github.com/fchollet/ARC-AGI',revision=REVISION,
                  archive_sha256=ARCHIVE_SHA,solver_sha256=solver_hash,
                  harness_sha256=digest(Path(__file__).read_bytes()),python=sys.version.split()[0],
                  split='evaluation',available=len(names),selection='first 20 by ascending filename',
                  attempts_per_input=1,criterion='Every test grid exactly correct. Abstentions count as misses.',
                  tasks=[dict(id=name,sha256=digest(data)) for name,data in selected])
    frozen=save('arc-manifest.json',manifest)
    started=time.monotonic()
    results=[]
    with TemporaryDirectory() as folder:
        for name,data in selected:
            task=json.loads(data)
            if not task['train'] or not task['test']:raise SystemExit('Empty task.')
            if digest(SOLVER.read_bytes())!=solver_hash:raise SystemExit('Solver changed during evaluation.')
            predictions=[predict(task['train'],row['input'],folder,started+90) for row in task['test']]
            outcomes=[]
            # Score only after all top-one predictions for the task are final.
            for (grid,status),case in zip(predictions,task['test']):
                if status=='predicted':
                    status='correct' if grid==case['output'] else 'incorrect'
                outcomes.append(status)
            results.append(dict(id=name,test_count=len(outcomes),outcomes=outcomes,
                                exact=all(flag=='correct' for flag in outcomes)))
    if digest(SOLVER.read_bytes())!=solver_hash:raise SystemExit('Solver changed during evaluation.')
    flags=[flag for result in results for flag in result['outcomes']]
    summary=dict(tasks=len(results),solved=sum(row['exact'] for row in results),
                 test_inputs=len(flags),correct=flags.count('correct'),incorrect=flags.count('incorrect'),
                 abstained=flags.count('abstained'),errors=flags.count('invalid')+flags.count('error'),
                 timeouts=flags.count('timeout'))
    save('arc-trial.json',dict(manifest_sha256=frozen,summary=summary,results=results,
                               elapsed_seconds=round(time.monotonic()-started,3)))
    print(json.dumps(summary))
    return int(bool(summary['errors'] or summary['timeouts']))


if __name__=='__main__':
    sys.exit(trial())
