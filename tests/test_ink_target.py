"""Synthetic in-memory window rasters. Never inspect the host screen."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch

import Quartz as cg

import control_memory
import ink_target


WINDOW = (29,(-650,-240,300,120))
MARK = dict(kind='circle',x=-510,y=-205,width=250,height=30)


def image(scale=2, dark=False, rtl=False, box=True):
    w,h=300*scale,120*scale
    surface=cg.CGBitmapContextCreate(None,w,h,8,4*w,cg.CGColorSpaceCreateDeviceRGB(),
                                     cg.kCGImageAlphaPremultipliedLast)
    def fill(x,y,width,height,v):
        cg.CGContextSetRGBFillColor(surface,v,v,v,1)
        cg.CGContextFillRect(surface,cg.CGRectMake(x*scale,h-(y+height)*scale,width*scale,height*scale))
    fill(0,0,300,120,.1 if dark else .94)
    if box:
        fill(241 if rtl else 19,27,16,16,.84 if dark else .72)
    for n in range(7):
        fill(43+n*7,30,4,11,.95 if dark else .1)
    # Unrelated ink below the target must not affect geometry or luminance.
    fill(12,58,260,20,1 if dark else 0)
    return cg.CGBitmapContextCreateImage(surface)


class InkTarget(unittest.TestCase):
    def setUp(self):
        self.access=self.enterContext(patch.object(cg,'CGPreflightScreenCaptureAccess',return_value=True))
        self.capture=self.enterContext(patch('capture.window_image',return_value=image()))

    def refine(self,role='AXCheckBox',valid=lambda:True):
        return ink_target.refine(MARK,pid=812,window=WINDOW,role=role,label='Example',validate=valid)

    def test_retina_dark_and_light_indicator_in_negative_coordinates(self):
        for scale in (1,2):
            for dark in (True,False):
                for rtl in (True,False):
                    self.capture.return_value=image(scale,dark,rtl)
                    result=self.refine('AXRadioButton' if rtl else 'AXCheckBox')
                    self.assertEqual(result,dict(kind='circle',x=-401 if rtl else -623,y=-205,
                                                 width=16,height=16,ink='light' if dark else 'dark'))
        self.assertEqual(self.capture.call_args.kwargs['pid'],812)
        self.assertEqual(self.capture.call_args.kwargs['bounds'],WINDOW[1])

    def test_caption_bounds_exclude_blank_gutter(self):
        self.capture.return_value=image(box=False)
        result=self.refine('AXButton')
        self.assertEqual((result['x'],result['y'],result['width'],result['height']),(-584,-204.5,46,11))

    def test_permission_denial_missing_validation_and_stale_frame(self):
        self.access.return_value=False
        self.assertEqual(self.refine(),MARK)
        self.access.return_value=True
        self.assertEqual(self.refine(valid=None),MARK)
        self.assertIsNone(self.refine(valid=lambda:False))
        self.capture.assert_not_called()
        self.assertIsNone(self.refine(valid=Mock(side_effect=[True,False])))
        self.capture.return_value=None
        self.assertEqual(self.refine(),MARK)
        self.capture.return_value=image()
        self.access.side_effect=[True,True,False]
        self.assertEqual(self.refine(),MARK)

    def test_cache_follows_window_without_storing_images_and_rechecks_theme(self):
        api=Mock()
        api.ax.AXUIElementGetPid.return_value=(0,812)
        target=SimpleNamespace(pid=812,window='win',role='AXCheckBox',label='Label',ink_deadline=0,ink_mark=None,ink_rect=())
        rect=(-635,-220,250,30)
        with patch('screen_reader.watch_focus',return_value=('field',None)), \
             patch('screen_reader.visible',return_value=WINDOW), \
             patch.object(control_memory,'time') as clock:
            clock.monotonic.return_value=2
            def circle(bounds):
                return control_memory._circle(api,target,'app',bounds,MARK,lambda:True)
            before=circle(rect)
            self.capture.return_value=image(dark=True)
            moved=circle((-600,-220,250,30))
            self.assertEqual(moved['x'],before['x']+35)
            self.assertEqual(moved['ink'],'dark')
            self.capture.assert_called_once()
            # Move back, then resample once the original position settles.
            self.assertEqual(circle(rect)['ink'],'dark')
            clock.monotonic.return_value=4
            self.assertEqual(circle(rect)['ink'],'light')
            self.assertEqual(self.capture.call_count,2)
            self.assertEqual(set(target.ink_mark),{'kind','x','y','width','height','ink'})
