"""Close one reviewed foreground window. Never quit an app or resolve a save dialog."""
import time
import steps


def perform(q, owner, app, window, identity, stop):
    changed = 'The focused window changed. Nothing closed.'
    unavailable = 'I couldn’t verify a safe window close.'
    pid = owner.processIdentifier()

    def still_focused():
        return (not stop.is_set() and not owner.isTerminated() and q.front() == pid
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
        if owner.isTerminated():
            break
        if q.attr(window,'Sheets'):
            return 'Review the dialog in the app. I left it untouched.'
        current = q.attr(app,'Windows')
        if current is not None and window not in current:
            gone += 1
            if gone >= 2:
                return 'Window closed.'
        else:
            gone = 0
        time.sleep(.04)
    return 'I couldn’t verify the close. Check the window.'
