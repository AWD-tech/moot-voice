"""Explicit opt-in only. Real mouse events confined to our disposable foreground fixture."""
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import quick


@unittest.skipUnless(os.environ.get('MOOT_TEST_POINTER')=='1','real pointer test is opt-in')
class PointerFixture(unittest.TestCase):
    def test_reviewed_move_middle_and_drag(self):
        stop=threading.Event()
        with tempfile.TemporaryDirectory() as temp:
            exe=Path(temp)/'PointerFixture'
            subprocess.run(['swiftc','-swift-version','5',Path(__file__).with_name('pointer_fixture.swift'),
                            '-o',exe],check=True)
            previous=quick.kit.NSWorkspace.sharedWorkspace().frontmostApplication()
            front=quick.front
            with subprocess.Popen([exe],stdout=subprocess.PIPE,text=True,cwd=temp) as child:
                try:
                    for _ in range(45):
                        if front()==child.pid:break
                        time.sleep(.05)
                    self.assertEqual(front(),child.pid)
                    time.sleep(.25)
                    def scoped():
                        return child.pid if front()==child.pid else -1
                    with patch.object(quick,'front',scoped):
                        for command,expected in (
                            ('Scroll down','Scroll verified.'),
                            ('Scroll up','Scroll verified.'),
                            ('Scroll right','Scroll verified.'),
                            ('Scroll left','Scroll verified.'),
                            ('Move pointer to Violet Tile','Pointer position verified.'),
                            ('Middle click Violet Tile','Control change verified.'),
                            ('Right click Jade Pivot','Control change verified.'),
                            ('Drag Copper Dial to Amber Pool','Drop position verified.')):
                            preview=quick.perform(command,stop,'remember')
                            self.assertIsInstance(preview,dict,preview)
                            self.assertEqual(scoped(),child.pid)
                            actual=quick.perform(command,stop,'reviewed')
                            print(command,actual,flush=True)
                            self.assertEqual(actual,expected)
                            self.assertTrue(quick.pointer_free())
                finally:
                    if front()==child.pid and previous and not previous.isTerminated():
                        previous.activateWithOptions_(quick.kit.NSApplicationActivateIgnoringOtherApps)
                    child.terminate()
                    log,_=child.communicate(timeout=4)
                offsets=[(0,0)]
                events=[]
                for line in log.splitlines():
                    if line.startswith('scroll '):offsets.append(tuple(map(float,line.split()[1:])))
                    else:events.append(line)
                print('Fixture clip-view origins',offsets,flush=True)
                for axis in (0,1):
                    delta=[b[axis]-a[axis] for a,b in zip(offsets,offsets[1:])]
                    self.assertTrue(any(d>1 for d in delta) and any(d < -1 for d in delta),delta)
                self.assertEqual(events[:5],['middle down','middle up','right down','right up','down'])
                self.assertIn('drag',events)
                self.assertEqual(events[-1],'up')
                self.assertEqual(events.count('up'),1)
