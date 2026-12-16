"""Quartz global coordinates are points, including on Retina and left/upper displays."""
import Quartz as q


def all_bounds():
    # Don't cache across display changes, docking, or changes to mirroring.
    error, numbers, count = q.CGGetActiveDisplayList(64, None, None)
    if error:
        return ()
    bounds = []
    for number in numbers[:count]:
        r = q.CGDisplayBounds(number)
        if r.size.width > 0 and r.size.height > 0:
            bounds.append((r.origin.x, r.origin.y, r.size.width, r.size.height))
    return tuple(bounds)


def contains(rect, point):
    if not rect or point is None:
        return False
    x, y, w, h = rect
    return x <= point[0] < x + w and y <= point[1] < y + h


def intersection(a, b):
    if not a or not b:
        return None
    x, y = max(a[0], b[0]), max(a[1], b[1])
    w = min(a[0] + a[2], b[0] + b[2]) - x
    h = min(a[1] + a[3], b[1] + b[3]) - y
    return (x, y, w, h) if w > 0 and h > 0 else None


def current_bounds(rect=None, point=None):
    """An explicit target point wins, then the focused window. Never guess main."""
    displays = all_bounds()
    if point is None and rect is not None:
        def overlap(display):
            common = intersection(rect, display)
            return common[2] * common[3] if common else 0
        best = max(displays, key=overlap, default=None)
        return best if best and overlap(best) else None
    if point is None:
        pointer = q.CGEventGetLocation(q.CGEventCreate(None))
        point = (pointer.x, pointer.y)
    return next((d for d in displays if contains(d, point)), None)


def vision_rect(window_rect, normalized_box):
    """Map Vision's normalized lower-left box to a full-window Quartz capture."""
    x, y, w, h = window_rect
    p, s = normalized_box.origin, normalized_box.size
    return x + w * p.x, y + h * (1 - p.y - s.height), w * s.width, h * s.height
