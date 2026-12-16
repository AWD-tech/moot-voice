"""Test full review, confirmation and driver subprocess using only our demo panel."""
from pathlib import Path
import asyncio,sys,subprocess,tempfile,unittest
import engine

class DriverTest(unittest.IsolatedAsyncioTestCase):
 async def test_steps(self):
    with tempfile.TemporaryDirectory() as tmp:
        target=subprocess.Popen([str(Path(__file__).resolve().parent.parent/'.build/StepsTarget')],stdout=subprocess.PIPE,text=True)
        old=engine.V,engine.emit
        events=[]
        try:
            self.assertEqual(target.stdout.readline().strip(),'ready')
            await asyncio.sleep(.55)
            engine.V=Path(tmp)
            engine.emit=lambda **e:events.append(e)
            # Scope the driver and step runner to the same nonactivating test panel.
            fixture=(old[0]/'quick.py').read_text().replace("if __name__=='__main__':",
                f"""if __name__=='__main__':
    import sys
    sys.modules['quick']=sys.modules[__name__]
    from fixture_focus import focused_attribute
    attr=focused_attribute(sys.modules[__name__],{target.pid})
    front=lambda:{target.pid}""")
            (engine.V/'fixture_focus.py').symlink_to(Path(__file__).resolve().parent/'fixture_focus.py'); (engine.V/'quick.py').write_text(fixture)
            for file in ('handoff.py','control_numbers.py','steps.py','window_commands.py','menu_actions.py','app_names.py','effects.py','displays.py'):(engine.V/file).symlink_to(old[0]/file)
            a=engine.Assistant()
            a.voice='off'
            await a.start('Click Cobalt Check then click Show Details')
            await a.current
            self.assertTrue(a.pending,events)
            self.assertFalse(any('Step 1/2' in str(d) for d in events))
            await a.start('confirm')
            await a.current
            self.assertTrue(any(d.get('answer')=='Verified all 2 steps.' for d in events),events)
            self.assertTrue(any('Step 2/2' in str(d) for d in events))
            await a.start('click Missing then click Cobalt Check')
            await a.current
            self.assertTrue(a.pending)
            await a.start('confirm')
            await asyncio.sleep(.25)
            await a.handle(dict(op='stop'))
            await a.current
            await a.start('How many windows do I have open?')
            await a.current
            self.assertTrue(any(' window' in d.get('answer','') for d in events))
            # Same pipeline as the composer, scoped to a real non-key panel.
            await a.handle(dict(op='send',text='Identify the focused app'))
            await a.current
            self.assertTrue(any(d.get('answer')=='StepsTarget' for d in events),events)
            await a.handle(dict(op='send',text='Click Cobalt Check'))
            await a.current
            self.assertTrue(any(d.get('answer')=='Control change verified.' for d in events),events)
        finally:
            target.terminate()
            stdout,_=target.communicate(timeout=3)
            if engine.driver:
                engine.driver.stdin.close()
                await engine.driver.wait()
                engine.driver=None
            engine.V,engine.emit=old
        self.assertEqual(stdout.splitlines(),['Checked','Details shown','Unchecked'])
