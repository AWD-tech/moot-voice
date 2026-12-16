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
        with patch.object(asyncio, "create_subprocess_exec", new=AsyncMock(return_value=child)) as start:
            await sight.warm()
            await sight.warm()
            start.assert_awaited_once()
            child.stdin.write.assert_not_called()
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
        self.page = self.enterContext(patch.object(sr, 'preview_page', return_value='Workshop begins on Monday.'))

    def test_title_from_ax_document_only(self):
        self.assertEqual(self.reader.handle('pdf_title')['answer'], 'Field Notes.pdf is open.')
        self.ocr.assert_not_called()
        self.page.assert_not_called()
        self.assertEqual(sr.pdf_reference('', 'Budget.pdf — Page 1 of 2'), ('Budget.pdf',None))
        self.assertEqual(sr.pdf_reference('https://example.org/Report.pdf?token=1234',''), ('Report.pdf',None))

    def test_visible_text_and_fallback(self):
        self.ocr.return_value = [('Visible PDF text',(40,120,136,18))]
        self.assertIn('Workshop begins', self.reader.handle('pdf_read')['answer'])
        self.ocr.assert_not_called()
        self.page.return_value = ''
        self.assertIn('Visible PDF text', self.reader.handle('pdf_read')['answer'])

    def test_stale_tab_rejected(self):
        def switch_tab():
            self.values['win','Document']='file:///tmp/Other.pdf'
            return [('Stale document',(40,120,136,18))]
        self.page.return_value = ''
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
        self.page.assert_not_called()


class PDFKitTests(unittest.TestCase):
    def test_disposable_document(self):
        import CoreText
        import tempfile
        from pathlib import Path
        q, kit = sr.q, sr.kit
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"Test Pages.pdf"
            url = kit.NSURL.fileURLWithPath_(str(path))
            ctx = q.CGPDFContextCreateWithURL(url,None,None)
            for text in ("First page","A watermelon has seeds"):
                q.CGPDFContextBeginPage(ctx,None)
                attrs = {kit.NSFontAttributeName:kit.NSFont.systemFontOfSize_(14)}
                string = kit.NSAttributedString.alloc().initWithString_attributes_(text,attrs)
                line = CoreText.CTLineCreateWithAttributedString(string)
                q.CGContextSetTextPosition(ctx,30,70)
                CoreText.CTLineDraw(line,ctx)
                q.CGPDFContextEndPage(ctx)
            q.CGPDFContextClose(ctx)
            self.assertEqual(sr.preview_page(path,path.name),'')
            self.assertEqual(sr.preview_page(path,"Test Pages.pdf — Page 2 of 2"),'A watermelon has seeds')
