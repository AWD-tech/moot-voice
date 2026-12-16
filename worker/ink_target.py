"""Local annotation geometry only. Never pass these pixels or points to an actuator."""
import math

import Quartz as cg


def _sample(image, mark, bounds):
    """Draw just the label and a four-point margin into a known sRGB byte layout."""
    import numpy as np
    wx, wy, ww, wh = bounds
    pw, ph = cg.CGImageGetWidth(image), cg.CGImageGetHeight(image)
    sx, sy = pw/ww, ph/wh
    left, top = mark['x']-mark['width']/2-wx, mark['y']-mark['height']/2-wy
    right, bottom = left+mark['width'], top+mark['height']
    x = max(0, math.floor((left-4)*sx))
    y = max(0, math.floor((top-4)*sy))
    w = min(pw, math.ceil((right+4)*sx))-x
    h = min(ph, math.ceil((bottom+4)*sy))-y
    if w < 3 or h < 3 or w*h > 550000:
        return
    crop = cg.CGImageCreateWithImageInRect(image, cg.CGRectMake(x,y,w,h))
    data = bytearray(w*h*4)
    cs = cg.CGColorSpaceCreateWithName(cg.kCGColorSpaceSRGB)
    canvas = cg.CGBitmapContextCreate(data, w, h, 8, 4*w, cs,
                                     cg.kCGImageAlphaPremultipliedLast | cg.kCGBitmapByteOrder32Big)
    if not crop or not canvas:
        return
    cg.CGContextDrawImage(canvas, cg.CGRectMake(0,0,w,h), crop)
    pixels = np.frombuffer(data, dtype=np.uint8).reshape((h,w,4))
    return pixels, (wx+x/sx, wy+y/sy), (sx,sy)


def _measure(mark, pixels, origin, scale, role='', label=''):
    import numpy as np
    sx, sy = scale
    h, w = pixels.shape[:2]
    mx, my = mark['x']-origin[0], mark['y']-origin[1]
    x0 = max(0,round((mx-mark['width']/2)*sx))
    x1 = min(w,round((mx+mark['width']/2)*sx))
    y0 = max(0,round((my-mark['height']/2)*sy))
    y1 = min(h,round((my+mark['height']/2)*sy))
    if x1-x0 < 3 or y1-y0 < 3:
        return mark
    # The area just outside the target is where the stroke will land.
    rim = pixels[:,:,3] > 210
    rim[y0:y1,x0:x1] = False
    if rim.sum() < 12:
        return mark
    bg = np.median(pixels[rim,:3],axis=0)
    def tint(color):
        srgb = color/255
        linear = np.where(srgb<=.04045, srgb/12.92, ((srgb+.055)/1.055)**2.4)
        # Prefer the higher contrast of a light and a dark stroke.
        return 'dark' if linear @ np.array([.2126,.7152,.0722]) > .179 else 'light'
    result = dict(mark,ink=tint(bg))
    if mark['height'] > 120 or mark['width'] < 1.45*mark['height']:
        return result
    body = pixels[y0:y1,x0:x1]
    opaque = body[:,:,3] > 210
    if opaque.mean() < .65:
        return result
    # Use the dominant interior color for a filled row or a highlighted button.
    base = np.median(body[opaque,:3],axis=0)
    contrast = np.abs(body[:,:,:3].astype(float)-base).max(axis=2)
    threshold = max(8 if role in ('AXCheckBox','AXRadioButton') else 13,
                    2.5*float(np.median(contrast[opaque])))
    visible = opaque & (contrast >= threshold)
    visible[visible.mean(axis=1) > .85] = False  # row dividers
    if visible.sum() < max(4,4*sx*sy) or visible.mean() > .48:
        return result
    cols = np.flatnonzero(visible.any(axis=0))
    if not len(cols):
        return result
    a,b = int(cols[0]),int(cols[-1])+1
    # A checkbox or radio button normally occupies an isolated square run
    # beside the caption. Use measured edges, never a fixed inset or hit point.
    if role in ('AXCheckBox','AXRadioButton','AXSwitch','AXButton'):
        runs = np.split(cols,np.flatnonzero(np.diff(cols)>max(1,1.35*sx))+1)
        choices = []
        for i in set((0,len(runs)-1)):
            run = runs[i]
            l,r = int(run[0]),int(run[-1])+1
            rows = np.flatnonzero(visible[:,l:r].any(axis=1))
            cw,ch = (r-l)/sx, (rows[-1]+1-rows[0])/sy
            gap = (runs[1][0]-r if i==0 else l-runs[i-1][-1]-1)/sx if len(runs)>1 else 99
            wide = role=='AXSwitch'
            if role=='AXButton' and label.strip() and len(label.split()[0 if i==0 else -1])==1:
                continue  # a one-letter word can resemble a compact icon
            if (8<=ch<=32 and 8<=cw<=(54 if wide else 32)
                    and .74<=cw/ch<=(2.65 if wide else 1.32)
                    and gap >= (5 if role=='AXButton' else 1.5)
                    and min(l,visible.shape[1]-r)/sx<=24):
                choices.append((l,r))
        if len(choices)==1:
            a,b=choices[0]
    rows = np.flatnonzero(visible[:,a:b].any(axis=1))
    top,bottom = int(rows[0]), int(rows[-1])+1
    if b-a < 3*sx or bottom-top < 3*sy:
        return result
    # Local background for a small mark inside a selected (tinted) row.
    if b-a < .7*(x1-x0):
        result['ink']=tint(base)
    result.update(x=origin[0]+(x0+(a+b)/2)/sx,y=origin[1]+(y0+(top+bottom)/2)/sy,
                  width=(b-a)/sx,height=(bottom-top)/sy)
    return result


def refine(mark, *, pid, window, role='', label='', validate=None):
    """No capture without caller validation, permission, window ID, PID and bounds."""
    if not validate or not window or not window[0] or not pid or pid<=0:
        return mark
    if not validate():
        return None
    if not cg.CGPreflightScreenCaptureAccess():
        return mark
    number, bounds = window
    from capture import window_image
    result = mark
    try:
        image = window_image(number,*bounds[2:],timeout=1.35,pid=pid,bounds=bounds)
        if not validate():
            return None
        if image is not None and cg.CGPreflightScreenCaptureAccess():
            sample = _sample(image,mark,bounds)
            if sample:
                result = _measure(mark,*sample,role,label)
    except (ValueError,RuntimeError,TypeError,AttributeError,OverflowError):
        result = mark
    if not validate():
        return None
    return result if cg.CGPreflightScreenCaptureAccess() else mark
