import unittest,asyncio,sys,os,signal
from sight import Sight
class SightTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Scope the helper to a disposable fixture while the user continues working.
        self.screen=Sight()
        self.addAsyncCleanup(self.screen.close)
        self.screen.process=await asyncio.create_subprocess_exec(sys.executable,'-c',
            "import quick,os,runpy; front=quick.front; pid=int(os.environ['SIGHT_PID']); quick.front=lambda:pid if front()==pid else -1; runpy.run_module('screen_reader',run_name='__main__')",
            stdin=-1,stdout=-1)
    async def test_screen_labels(self):
        event=await self.screen.command("Circle the Cobalt Check button")
        self.assertIn("overlay",event)
        self.assertEqual(event["overlay"]["kind"], "circle")
        self.assertAlmostEqual(event["overlay"]["x"],192,delta=10)
        self.assertFalse(self.screen.live)
    async def test_live(self):
        first=await self.screen.command("Watch my screen")
        self.assertTrue(first['watching'],first)
        os.kill(int(os.environ["SIGHT_PID"]),signal.SIGUSR1)
        await asyncio.sleep(2.8)
        changed=await self.screen.command('What changed?')
        self.assertIn("Plum Rainbow",changed['answer'])
        mark=await self.screen.command('Point to that')
        self.assertEqual(mark['overlay']['kind'],'point')
        self.assertAlmostEqual(mark['overlay']['x'],192,delta=10)
        self.assertFalse((await self.screen.command('Stop watching'))['watching'])
        self.assertIsNone(self.screen.process)
