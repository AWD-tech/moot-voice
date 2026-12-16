import asyncio,unittest
import engine
class SequenceTest(unittest.IsolatedAsyncioTestCase):
    async def test_review(self):
        events=[];sent=[]
        async def direct(action,stop,check,visual=False):
            sent.append((action,check))
            return 'ready' if check=='remember' else 'Verified all 2 steps.'
        old=engine.direct,engine.emit
        engine.direct=direct;engine.emit=lambda **d:events.append(d)
        try:
            a=engine.Assistant()
            a.voice='off'
            await a.start("Click Cobalt Check and then click Show Details")
            await a.current
            self.assertEqual(sent,[(['click Cobalt Check','click Show Details'],'remember')])
            self.assertIn("2.",next(e['pending'] for e in events if e.get('pending')))
            await a.start('confirm')
            await a.current
            self.assertEqual(sent[-1],(['click Cobalt Check','click Show Details'],'steps'))
            self.assertFalse(a.pending)
            await a.start('confirm')
            self.assertEqual(len(sent),2)
            await a.start('click A then delete my files')
            await a.current
            self.assertFalse(a.pending)
            self.assertEqual(len(sent),2)
        finally:engine.direct,engine.emit=old
