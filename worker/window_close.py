"""Close one verified foreground window. Never quit an app or resolve a save dialog."""
import os
import time
import steps


def system_settings(owner):
    url = owner.bundleURL()
    return bool(owner.bundleIdentifier() == 'com.apple.systempreferences'
                and url and url.isFileURL()
                and url.path() == '/System/Applications/System Settings.app')


def perform(q, owner, app, window, identity, stop, *, settings_only=False):
    changed = 'The focused window changed. Nothing closed.'
    unavailable = 'I couldn’t verify a safe window close.'
    pid = owner.processIdentifier()

    def safe_settings_window():
        return (not stop.is_set() and not owner.isTerminated() and system_settings(owner)
                and not owner.isHidden() and list(q.attr(app,'Windows') or []) == [window]
                and q.context(window)[1:] == identity
                and q.attr(window,'Subrole') == 'AXStandardWindow'
                and q.attr(window,'Modal') == False and q.attr(window,'Minimized') == False
                and not q.attr(window,'FullScreen') and not q.attr(window,'Edited')
                and not q.attr(window,'Document')
                and not steps.protected_context(q,window,q.attr(app,'FocusedUIElement')))

    if settings_only:
        previous = q.front()
        if not safe_settings_window() or q.front() != previous:
            return changed
        if previous != pid:
            if (stop.is_set() or not owner.activateWithOptions_(q.kit.NSApplicationActivateIgnoringOtherApps)):
                return 'I couldn’t focus System Settings.'
            for _ in range(24):
                active = q.front()
                if stop.is_set() or active not in (previous,pid):
                    return changed
                if active == pid and q.attr(app,'FocusedWindow') == window:
                    break
                time.sleep(.03)
            else:
                return changed

    def still_focused():
        return ((not settings_only or safe_settings_window())
                and not stop.is_set() and not owner.isTerminated() and q.front() == pid
                and q.attr(app, 'FocusedWindow') == window
                and q.context(window)[1:] == identity
                and q.attr(window, 'Subrole') == 'AXStandardWindow'
                and not q.attr(window, 'Minimized')
                and not steps.protected_context(q, window, q.attr(app, 'FocusedUIElement')))

    if not still_focused():
        return changed
    button = q.attr(window, 'CloseButton')
    if (not button or q.attr(button, 'Enabled') != True
            or q.attr(button, 'Subrole') != 'AXCloseButton'
            or q.attr(button, 'Window') != window):
        return unavailable
    if (not still_focused() or q.attr(window, 'CloseButton') != button
            or stop.is_set()):
        return changed
    if q.ax.AXUIElementPerformAction(button, 'AXPress'):
        return 'I couldn’t verify the close. Check the window.'
    gone = 0
    for _ in range(30):
        if stop.is_set():
            return 'Stopped.'
        if q.attr(window,'Sheets'):
            return 'Review the dialog in the app. I left it untouched.'
        current = q.attr(app,'Windows')
        # System Settings exits with its last window. Its AX server
        # disappears before Cocoa necessarily delivers isTerminated.
        # An AX timeout alone is never proof. Signal 0 checks existence
        # without signalling or terminating the process.
        absent = current is not None and window not in current
        if current is None:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                absent = True
            except OSError:
                pass
        if absent:
            gone += 1
            if gone >= 2:
                return 'Window closed.'
        else:
            gone = 0
        time.sleep(.04)
    return 'I couldn’t verify the close. Check the window.'
