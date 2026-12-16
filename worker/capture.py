"""In-memory capture of one specified window, with a bounded wait for macOS."""
import threading
import time

import AppKit
import Quartz
import ScreenCaptureKit as sc


def _request(start, deadline):
    item = []
    done = threading.Event()

    def complete(value, error):
        if value is not None and error is None:
            item.append(value)
        done.set()

    start(complete)
    loop = AppKit.NSRunLoop.currentRunLoop()
    while not done.is_set():
        if time.monotonic() >= deadline:
            return None
        loop.runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(.01))
    return item[0] if item else None


def window_image(number, width, height, timeout=1.2):
    if not Quartz.CGPreflightScreenCaptureAccess() or min(width, height) <= 0:
        return None
    deadline = time.monotonic() + timeout
    content = _request(lambda cb: sc.SCShareableContent.
        getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(
            True, True, cb), deadline)
    if not content:
        return None
    window = next((w for w in content.windows() if w.windowID() == number), None)
    if window is None:
        return None
    target = sc.SCContentFilter.alloc().initWithDesktopIndependentWindow_(window)
    config = sc.SCStreamConfiguration.alloc().init()
    scale = min(2., 2200. / max(width, height))
    config.setWidth_(max(1, round(width * scale)))
    config.setHeight_(max(1, round(height * scale)))
    config.setShowsCursor_(False)
    config.setIgnoreShadowsSingleWindow_(True)
    return _request(lambda cb: sc.SCScreenshotManager.
        captureImageWithFilter_configuration_completionHandler_(target, config, cb), deadline)
