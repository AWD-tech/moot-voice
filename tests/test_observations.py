"""Simulated macOS windows and displays. Never read or control the user's apps."""
import unittest
from unittest.mock import MagicMock, patch

import capture
import displays
import screen_reader as sr


MAIN = (0, 0, 1440, 900)
LEFT = (-1920, -900, 1920, 1080)
WINDOW = (-740, -640, 800, 720)


def cgwindow(number, rect=WINDOW, title="Notes", pid=42):
    return dict(kCGWindowOwnerPID=pid, kCGWindowLayer=0, kCGWindowNumber=number,
                kCGWindowName=title, kCGWindowBounds=dict(zip(("X", "Y", "Width", "Height"), rect)))


class Displays(unittest.TestCase):
    def test_target_display_respects_origins_and_overlap(self):
        with patch.object(sr.q, 'CGGetActiveDisplayList', return_value=(0, (1, 2), 2)), \
             patch.object(sr.q, 'CGDisplayBounds', side_effect=lambda n: sr.q.CGRectMake(*(MAIN, LEFT)[n-1])):
            self.assertEqual(displays.current_bounds(WINDOW), LEFT)
            self.assertEqual(displays.current_bounds(WINDOW, point=(20, 5)), MAIN)
            self.assertEqual(displays.current_bounds(point=(-1, -900)), LEFT)
            self.assertIsNone(displays.current_bounds(point=(0, -900)))
            self.assertIsNone(displays.current_bounds((-2400, -400, 20, 20)))

    def test_vision_maps_full_window_before_clipping(self):
        box = sr.q.CGRectMake(.25, .5, .125, .25)
        self.assertEqual(displays.vision_rect(WINDOW, box), (-540, -460, 100, 180))
        self.assertEqual(displays.intersection(WINDOW, LEFT), (-740, -640, 740, 720))

    def test_capture_rechecks_owner_frame_and_pixel_scale(self):
        content, win, kit = MagicMock(), MagicMock(), MagicMock()
        content.windows.return_value = [win]
        win.windowID.return_value = 30
        win.owningApplication.return_value.processID.return_value = 42
        win.frame.return_value = sr.q.CGRectMake(*WINDOW)
        filt = kit.SCContentFilter.alloc.return_value.initWithDesktopIndependentWindow_.return_value
        config = kit.SCStreamConfiguration.alloc.return_value.init.return_value
        with patch.object(capture, 'sc', kit), patch.object(capture.Quartz, 'CGPreflightScreenCaptureAccess', return_value=True), \
             patch.object(capture, '_request', side_effect=[content, content, content, 'image', content, 'image']):
            self.assertIsNone(capture.window_image(30, 800, 720, pid=13, bounds=WINDOW))
            self.assertIsNone(capture.window_image(30, 800, 720, pid=42, bounds=MAIN))
            filt.pointPixelScale.return_value = 2
            self.assertEqual(capture.window_image(30, 800, 720, pid=42, bounds=WINDOW), 'image')
            config.setWidth_.assert_called_once_with(1600)
            config.setHeight_.assert_called_once_with(1440)
            filt.pointPixelScale.return_value = 1
            self.assertEqual(capture.window_image(30, 800, 720, pid=42, bounds=WINDOW), 'image')
            config.setWidth_.assert_called_with(800)
            config.setHeight_.assert_called_with(720)


class Observations(unittest.TestCase):
    def setUp(self):
        self.reader = sr.Reader()
        self.attributes = {('app', 'FocusedWindow'): 'win', ('win', 'Title'): 'Notes',
                           ('app', 'FocusedUIElement'): 'field'}
        self.windows = [cgwindow(17, MAIN), cgwindow(22, pid=77), cgwindow(30)]
        self.labels = [('Today', (-600, -240, 60, 20)), ('Tomorrow', (-500, -100, 80, 20)),
                       ('Status', (-100, -200, 60, 20)), ('Other display', (10, 20, 20, 20))]
        self.enterContext(patch.object(sr.quick, 'front', return_value=42))
        self.enterContext(patch.object(sr.quick, 'ready', return_value=True))
        api = self.enterContext(patch.object(sr, 'kit'))
        owner = api.NSRunningApplication.runningApplicationWithProcessIdentifier_.return_value
        owner.localizedName.return_value = 'Editor'
        self.enterContext(patch.object(sr.ax, 'AXUIElementCreateApplication', return_value='app'))
        self.enterContext(patch.object(sr.ax, 'AXUIElementSetMessagingTimeout'))
        self.enterContext(patch.object(sr, 'attr', side_effect=lambda o,k:self.attributes.get((o,k))))
        self.enterContext(patch.object(sr.ax, 'AXUIElementCopyAttributeValue',
            side_effect=lambda o,k,_:(0,self.attributes.get((o,k[2:])))))
        self.enterContext(patch.object(sr, 'frame', return_value=WINDOW))
        self.enterContext(patch.object(sr, 'accessible', return_value=self.labels))
        self.enterContext(patch.object(sr.q, 'CGPreflightScreenCaptureAccess', return_value=False))
        self.enterContext(patch.object(sr.q, 'CGWindowListCopyWindowInfo', return_value=self.windows))
        self.enterContext(patch.object(displays, 'all_bounds', return_value=(MAIN, LEFT)))

    def test_focused_window_over_z_order_and_ambiguous_frames(self):
        self.assertEqual(sr.visible(42,'win'), (30, WINDOW))
        self.windows.insert(0, cgwindow(32, title='Other'))
        self.assertEqual(sr.visible(42,'win'), (30, WINDOW))
        self.windows.append(cgwindow(33))
        self.assertIsNone(sr.visible(42,'win'))
        self.assertIsNone(sr.visible(42))
        self.assertIn("Today", self.reader.handle('read')['answer'])
        self.assertIsNone(self.reader.window[0])

    def test_ax_works_when_window_list_unavailable(self):
        self.windows.clear()
        response = self.reader.handle('summary')['answer']
        self.assertIn('Editor shows Notes, Today', response)
        self.assertNotIn('Other display', response)
        point = self.reader.handle('find', 'Today', 'point')['overlay']
        self.assertEqual((point['x'], point['y']), (-570, -240))

    def test_no_window_keeps_foreground_name_without_guessing(self):
        del self.attributes['app', 'FocusedWindow']
        self.attributes['app','Windows'] = ['first','second']
        self.assertIn('Editor is in front', self.reader.handle('summary')['answer'])

    def test_immediate_find_uses_fresh_labels_and_context(self):
        self.reader.handle('watch')
        self.assertIn('overlay', self.reader.handle('find', 'Today', 'circle'))
        self.labels[0] = ('Later', (-650, -240, 60, 20))
        self.assertNotIn('overlay', self.reader.handle('find', 'Today', 'circle'))
        self.assertEqual(self.reader.handle('find', 'that', 'point')['overlay']['x'], -620)
        self.attributes['app','FocusedWindow'] = 'another'
        self.assertNotIn('overlay', self.reader.handle('find', 'that', 'point'))
        self.assertNotIn('Later', self.reader.handle('changes')['answer'])

    def test_watch_timeout_stops_before_reading(self):
        self.reader.handle('watch')
        with patch.object(sr.ax,'AXUIElementCopyAttributeValue',return_value=(sr.ax.kAXErrorCannotComplete,None)), \
             patch.object(self.reader,'ocr') as capture:
            result=self.reader.handle('read')
            self.assertEqual(result['answer'],sr.WATCH_FOCUS)
            self.assertFalse(self.reader.live)
            self.assertFalse(self.reader.items or self.reader.last)
            capture.assert_not_called()

    def test_secure_focus_during_late_ocr_discards_watch(self):
        self.reader.handle('watch')
        self.reader.handle('find', 'Today', 'circle')
        def secure():
            self.attributes['field','Subrole'] = 'AXSecureTextField'
            return [('Sensitive', (-650, -240, 60, 20))]
        self.reader.ocr = secure
        response = self.reader.handle('find', 'Sensitive', 'circle')
        self.assertEqual(response, dict(answer=sr.SECURE))
        self.assertFalse(self.reader.items or self.reader.vision or self.reader.title or
                         self.reader.last or self.reader.referent or self.reader.scope)
        del self.attributes['field','Subrole']
        self.assertFalse(self.reader.live)
        self.assertEqual(self.reader.handle('changes')['answer'], sr.SECURE)

    def test_watch_stops_instead_of_falling_back_to_unprotected_ocr(self):
        self.reader.handle('watch')
        self.windows[:] = [cgwindow(30)]
        self.reader.ocr = MagicMock(return_value=[('Visible', (-500, -400, 100, 20))])
        with patch.object(sr.quick, 'ready', return_value=False), \
             patch.object(sr.q, 'CGPreflightScreenCaptureAccess', return_value=True):
            self.reader.refresh()
            self.assertFalse(self.reader.live)
            self.assertEqual(self.reader.handle('changes')['answer'], sr.WATCH_ACCESS)
            self.reader.ocr.assert_not_called()
            self.assertEqual(self.reader.handle('read')['answer'],sr.WATCH_ACCESS)
            self.reader.ocr.assert_not_called()

    def test_single_read_also_blocks_if_focus_cannot_be_checked(self):
        del self.attributes['app','FocusedUIElement']
        with patch.object(self.reader,'ocr') as capture:
            self.assertEqual(self.reader.handle('read')['answer'],sr.WATCH_FOCUS)
            capture.assert_not_called()

    def test_ordinary_focus_change_rejects_inflight_read(self):
        def move_focus():
            self.attributes['app', 'FocusedUIElement'] = 'other'
            return [('Stale result', (-500, -400, 100, 20))]
        self.reader.ocr = move_focus
        self.assertEqual(self.reader.handle('read'), dict(answer=sr.CHANGED))

    def test_ocr_rejects_tab_change_even_with_same_pid_and_window_id(self):
        def switch_tab():
            self.attributes['win','Document'] = 'different'
            return [('Stale result', (-500, -400, 100, 20))]
        self.reader.ocr = switch_tab
        self.assertEqual(self.reader.handle('read'), dict(answer=sr.CHANGED))
        self.assertFalse(self.reader.vision or self.reader.items)

    def test_late_ink_refinement_rejects_window_move(self):
        self.labels[0] = ('Wide', (-600, -240, 260, 20))
        def move():
            self.windows.clear()
            return []
        self.reader.ocr = move
        self.assertEqual(self.reader.handle('find', 'Wide', 'point'), dict(answer=sr.CHANGED))

    def test_cursor_gets_fresh_content_during_watch(self):
        self.reader.handle('watch')
        self.labels[0] = ('Updated', (-600, -240, 60, 20))
        with patch.object(sr.q, 'CGEventCreate'), patch.object(sr.q, 'CGEventGetLocation',
                                                              return_value=sr.q.CGPointMake(-575,-235)):
            self.assertEqual(self.reader.handle('cursor')['answer'], 'Updated')


class LocalQuestions(unittest.TestCase):
    def test_exact_visible_value_only(self):
        import visual_questions as v
        self.assertEqual(v.parse('What is the invoice total on this document'),('extract','invoice total'))
        self.assertEqual(v.extract(['Subtotal: $31','Invoice total: $42.30'],'invoice total'),'$42.30')
        self.assertIn('Several',v.extract(['Due date: May','Due date: June'],'due date'))
        self.assertNotIn('Plum',v.extract(['Project name','Plum'],'project name'))
        self.assertIsNone(v.parse('Send the invoice total to a customer'))
        self.assertEqual(v.parse('sample the center color'),('center_color',''))
