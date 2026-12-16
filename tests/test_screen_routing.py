"""Screen intents and helper lifetime. All windows and controls are simulated."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import screen_reader as sr
from sight import Sight


class Routing(unittest.IsolatedAsyncioTestCase):
    async def test_requests(self):
        sight = Sight()
        sight.request = AsyncMock()
        for line in (
            "What's currently shown on screen?",
            "What’s currently being shown on my screen?",
            "Could you tell me what is displayed in this window?",
            "What's on-screen right now?", "Describe what's on my screen.",
            "Can you describe my desktop?", "What is my screen showing?",
            "What do you see on my screen?", "What's on the screen?",
            "What can you see on my screen now?", "Whats showing on screen?",
            "What does my screen say?", "What's visible on the current display?",
        ):
            with self.subTest(line=line):
                sight.request.reset_mock()
                await sight.command(line)
                sight.request.assert_awaited_once_with("summary")
        for line in ("Read the screen", "Transcribe the window", "Read the text on my screen"):
            sight.request.reset_mock()
            await sight.command(line)
            sight.request.assert_awaited_once_with("read")

    async def test_unrelated(self):
        sight = Sight()
        sight.request = AsyncMock()
        for line in ("What is screen printing?", "What's on TV?", "How many windows are open?",
                     "Click on screen recording", "Type what's on screen", "Open Calculator",
                     "What permissions do you need?", "What is a desktop?", "Explain screen sharing"):
            with self.subTest(line=line):
                self.assertIsNone(await sight.command(line))
        sight.request.assert_not_awaited()

    async def test_warm_does_not_request_capture(self):
        sight = Sight()
        child = MagicMock(returncode=None)
        child.wait = AsyncMock()
        child.stdout.readline = AsyncMock(return_value=b'ready\n')
        with patch.object(asyncio, "create_subprocess_exec", new=AsyncMock(return_value=child)) as start:
            await sight.warm()
            await sight.warm()
            start.assert_awaited_once()
            child.stdin.write.assert_not_called()
            child.stdout.readline.assert_awaited_once()
            await sight.command("Stop watching")
            self.assertIsNone(sight.process)
            child.terminate.assert_called_once()


class ScreenState(unittest.TestCase):
    def setUp(self):
        self.reader = sr.Reader()
        self.reader.name = "Editor"
        self.reader.pid = 1
        self.reader.window = (1, (0, 0, 500, 500))
        self.label = "Today"
        self.reader.sample = self.sample
        self.reader.ocr = MagicMock(return_value=[])
        self.enterContext(patch.object(sr.quick, 'front', return_value=1))
        self.enterContext(patch.object(sr, "visible", return_value=self.reader.window))

    def sample(self, brief=False):
        self.reader.items = [(self.label, (20, 30, 50, 20))]

    def test_same_window_changes(self):
        self.reader.handle('watch')
        self.assertEqual(self.reader.handle('summary')['answer'], "Editor shows Today")
        self.label = "Tomorrow"
        self.assertEqual(self.reader.handle('summary')['answer'], "Editor shows Tomorrow")
        self.assertIn("Tomorrow", self.reader.handle('changes')['answer'])
        self.assertNotIn("Tomorrow", self.reader.handle('changes')['answer'])
        self.assertEqual(self.reader.referent, (1, "Tomorrow"))

    def test_private_content_discarded(self):
        with patch("builtins.print") as response:
            fresh = sr.dispatch(self.reader, '{"op":"summary"}')
            answer = json.loads(response.call_args.args[0])
            self.assertIn("Today", answer['answer'])
        self.reader.ocr.assert_not_called()
        self.assertFalse(fresh.live)
        self.assertFalse(fresh.items)
        self.assertFalse(fresh.title)
        self.assertIsNone(fresh.last)

    def test_secure_input(self):
        def secure(brief=False):
            self.reader.error = "Screen reading paused in a secure field."
        self.reader.sample = secure
        self.assertIn("secure field", self.reader.handle('summary')['answer'])
        self.reader.ocr.assert_not_called()


class PDFQuestions(unittest.IsolatedAsyncioTestCase):
    async def test_pdf_stays_in_screen_reader(self):
        sight = Sight()
        sight.request = AsyncMock()
        for operation, phrases in [
            ("pdf_title", ["What PDF is open?", "Tell me what the PDF open was.",
                           "What is the name of the PDF I have open?", "Which P.D.F. is on screen?",
                           "What's the PDF open on my screen?", "Can you identify this PDF?"]),
            ("pdf_read", ["Read the PDF open on my screen.", "What does this PDF say?",
                          "Read my PDF to me.", "What's in the PDF I have open?"])
        ]:
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    sight.request.reset_mock()
                    await sight.command(phrase)
                    sight.request.assert_awaited_once_with(operation)
        for phrase in ("What is a PDF?", "Open a PDF", "What is the PDF format?",
                       "How do I open a PDF?", "Type read the PDF open on screen"):
            self.assertIsNone(await sight.command(phrase), phrase)


class PDFReader(unittest.TestCase):
    def setUp(self):
        self.reader = sr.Reader()
        self.enterContext(patch.object(sr.quick, 'front', return_value=45))
        self.enterContext(patch.object(sr.quick, 'ready', return_value=True))
        self.enterContext(patch.object(sr.ax, 'AXUIElementCreateApplication', side_effect=lambda pid:pid))
        self.enterContext(patch.object(sr.ax, 'AXUIElementSetMessagingTimeout'))
        self.owner = MagicMock()
        self.owner.bundleIdentifier.return_value = 'com.apple.Preview'
        self.owner.isHidden.return_value = False
        self.owner.processIdentifier.return_value = 45
        api = self.enterContext(patch.object(sr, 'kit'))
        api.NSRunningApplication.runningApplicationWithProcessIdentifier_.return_value = self.owner
        api.NSRunningApplication.runningApplicationsWithBundleIdentifier_.return_value = [self.owner]
        self.values = {(45,'FocusedWindow'): 'win', ('win','Document'):'file:///tmp/Field%20Notes.pdf',
                       ('win','Title'): 'Field Notes — Page 2 of 3'}
        self.enterContext(patch.object(sr, 'attr', side_effect=lambda key,attr:self.values.get((key,attr))))
        self.enterContext(patch.object(sr, 'visible', return_value=(1,(10,20,600,500))))
        self.ocr = self.enterContext(patch.object(sr.Reader, 'ocr', return_value=[]))
        self.focus = self.enterContext(patch.object(sr, 'watch_focus', return_value=('field',None)))

    def test_title_from_ax_document_only(self):
        self.assertEqual(self.reader.handle('pdf_title')['answer'], 'Field Notes.pdf is open.')
        self.ocr.assert_not_called()
        self.assertEqual(sr.pdf_reference('', 'Budget.pdf — Page 1 of 2'), ('Budget.pdf',None))
        self.assertEqual(sr.pdf_reference('https://example.org/Report.pdf?token=1234',''), ('Report.pdf',None))

    def test_visible_text_and_fallback(self):
        self.ocr.return_value = [('Visible PDF text',(40,120,136,18))]
        self.assertIn('Visible PDF text', self.reader.handle('pdf_read')['answer'])

    def test_stale_tab_rejected(self):
        def switch_tab():
            self.values['win','Document']='file:///tmp/Other.pdf'
            return [('Stale document',(40,120,136,18))]
        self.ocr.side_effect=switch_tab
        self.assertIn('changed', self.reader.handle('pdf_read')['answer'])

    def test_background_name_only_and_disambiguation(self):
        self.values[45,'FocusedWindow'] = 'other'
        self.values[45,'Windows'] = ['win']
        self.values['other','Title'] = 'An unrelated window'
        self.enterContext(patch.object(sr, 'frame', return_value=(10,20,600,500)))
        self.enterContext(patch.object(sr.q,'CGWindowListCopyWindowInfo',return_value=[{
            'kCGWindowOwnerPID':45,'kCGWindowLayer':0,
            'kCGWindowBounds':dict(X=10,Y=20,Width=600,Height=500)}]))
        self.assertEqual(self.reader.handle('pdf_title')['answer'],'Preview has Field Notes.pdf open.')
        self.assertIn('front',self.reader.handle('pdf_read')['answer'])
        self.values[45,'Windows'].append('second')
        self.values['second','Title'] = 'Second.pdf'
        self.assertIn('Several',self.reader.handle('pdf_title')['answer'])
        self.values['second','Minimized'] = True
        self.assertIn('Field Notes', self.reader.handle('pdf_title')['answer'])
        self.ocr.assert_not_called()


    def test_filesystem_paths_are_never_opened(self):
        self.assertEqual(sr.pdf_reference('file:///tmp/File.pdf',''),('File.pdf',None))
        with patch.object(sr.q,'PDFDocument') as document:
            self.assertIn('couldn’t read', self.reader.handle('pdf_read')['answer'])
            document.alloc.assert_not_called()

    def test_focus_unavailable_or_changed(self):
        self.focus.return_value=(None,sr.WATCH_FOCUS)
        self.assertEqual(self.reader.handle('pdf_read')['answer'],sr.WATCH_FOCUS)
        self.ocr.assert_not_called()
        self.focus.side_effect=[('field',None),('other',None)]
        self.assertEqual(self.reader.handle('pdf_read')['answer'],sr.DOCUMENT_CHANGED)
        self.ocr.assert_not_called()


class WatchEvents(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.child=MagicMock(returncode=None)
        self.child.stdout=asyncio.StreamReader()
        self.child.wait=AsyncMock()
        self.child.stdin.drain=AsyncMock()
        self.stop=asyncio.Event()
        self.sight=Sight(on_watch_stop=self.stop.set)
        self.sight.process=self.child
        self.addAsyncCleanup(self.sight.close)

    def feed(self,packet):
        self.child.stdout.feed_data((json.dumps(packet)+'\n').encode())

    async def watch(self):
        self.feed(dict(requestID=1,watching=True,answer='Watching'))
        self.assertTrue((await self.sight.request('watch'))['watching'])

    async def test_idle_stop_without_a_new_question(self):
        await self.watch()
        self.feed(dict(event='watchStopped'))
        await asyncio.wait_for(self.stop.wait(),.5)
        self.assertFalse(self.sight.live)
        self.child.stdin.write.assert_called_once()

    async def test_stop_before_reply_and_serial_requests(self):
        await self.watch()
        def send(line):
            request=json.loads(line)
            self.feed(dict(event='watchStopped'))
            self.feed(dict(requestID=request['requestID'],watching=False,answer=request['op']))
        self.child.stdin.write.side_effect=send
        results=await asyncio.gather(self.sight.request('read'),self.sight.request('summary'))
        self.assertEqual(results,[dict(answer='read',watching=False),dict(answer='summary',watching=False)])
        self.assertTrue(self.stop.is_set())

    async def test_old_response_closes_helper(self):
        await self.watch()
        self.feed(dict(requestID=1,watching=True,answer='stale'))
        result=await self.sight.request('summary')
        self.assertFalse(result['watching'])
        self.assertNotIn('stale',result['answer'])
        self.assertTrue(self.stop.is_set())
        self.child.terminate.assert_called_once()

    async def test_secure_or_revoked_permission_notifies_once_and_forgets(self):
        for reason in (sr.SECURE,sr.WATCH_ACCESS):
            reader=sr.Reader()
            reader.live=True
            reader.window=(1,(0,0,500,500))
            reader.items=[('Private',(20,30,50,20))]
            reader.validate=MagicMock(return_value=reason)
            with patch('builtins.print') as notify:
                sr.poll_watch(reader,sr.time.monotonic())
                sr.poll_watch(reader,0)
                notify.assert_called_once_with('{"event":"watchStopped"}',flush=True)
            self.assertFalse(reader.items)
            self.assertFalse(reader.live)


class VisibleText(unittest.TestCase):
    def test_hidden_ancestor_strips_whole_subtree(self):
        nodes={'w':dict(Role='AXWindow',Children=['hidden','shown']),
               'hidden':dict(Role='AXGroup',Hidden=True,Children=['private']),
               'private':dict(Role='AXStaticText',Value='Private'),
               'shown':dict(Role='AXStaticText',Value='Visible')}
        with patch.object(sr,'attr',side_effect=lambda o,k:nodes[o].get(k)), \
                patch.object(sr,'frame',return_value=(10,15,20,32)):
            items=list(sr.accessible('w',float('inf')))
            self.assertEqual([item[0] for item in items],['Visible'])

    def test_focus_timeout_blocks_normal_review(self):
        with patch.object(sr.ax,'AXUIElementCopyAttributeValue',return_value=(sr.ax.kAXErrorCannotComplete,None)):
            with self.assertRaisesRegex(RuntimeError,'keyboard focus'):
                sr.quick.review_focus('app','window',consequential=False)
