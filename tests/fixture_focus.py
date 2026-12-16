"""Use a non-key panel in tests so the user's keystrokes stay in their application."""
def focused_attribute(q,target):
    original=q.attr
    app=q.ax.AXUIElementCreateApplication(target)
    def attr(o,key):
        if key=='FocusedWindow' and o==app:
            windows=original(o,'Windows')
            return windows[0] if windows else None
        return original(o,key)
    return attr
