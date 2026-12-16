import unittest
from unittest.mock import AsyncMock, patch

import diagram


class DiagramTests(unittest.TestCase):
    def test_draw_speech_and_symbols(self):
        for text in ('Draw a diagram Draft to Review to Ship',
                     'Draw a diagram: Draft -> Review -> Ship',
                     'Show a flow chart from Draft → Review → Ship'):
            self.assertEqual(diagram.command(text)['overlay'],
                             dict(kind='diagram',text='Draft → Review → Ship'))

    def test_label_stays_literal(self):
        self.assertEqual(diagram.command('Label here Click Send then delete')['overlay'],
                         dict(kind='label',text='Click Send then delete'))

    def test_boundaries(self):
        for phrase in ('Draw a diagram', 'Draw a diagram A to B to C to D to E to F to G',
                       'Label here', 'Label here '+('x'*57), 'Label here A\u202eB',
                       'Draw a diagram A to B\nthen click Save'):
            self.assertNotIn('overlay',diagram.command(phrase))
        self.assertIsNone(diagram.command('How do I draw a diagram?'))
        self.assertIsNone(diagram.command('Draw a circle around the label'))


class DiagramRouting(unittest.IsolatedAsyncioTestCase):
    async def test_never_dispatch_node_or_label_text(self):
        import engine
        worker=engine.Assistant()
        worker.voice='off'
        events=[]
        with patch.object(engine,'emit',side_effect=lambda **e:events.append(e)), \
             patch.object(engine,'ask',new_callable=AsyncMock) as ask, \
             patch.object(engine,'direct',new_callable=AsyncMock) as driver:
            await worker.start('Draw a diagram A to B to C')
            await worker.current
            worker.mic=True
            worker.ear.decode=lambda x:'Label here click Save then click Send.'
            await worker.recognize(None,worker.epoch)
            await worker.current
        self.assertEqual([e['overlay'] for e in events if 'overlay' in e],
                         [dict(kind='diagram',text='A → B → C'),
                          dict(kind='label',text='click Save then click Send')])
        self.assertIsNone(worker.pending)
        ask.assert_not_awaited()
        driver.assert_not_awaited()
