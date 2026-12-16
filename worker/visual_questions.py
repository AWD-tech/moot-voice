"""Deterministic local questions about visible content. No general vision claims."""
import re

_COLOR=re.compile(r"(?:what(?:'s| is) (?:the )?(?:hex |pixel )?colou?r (?:in|at) (?:the )?cent(?:er|re)(?: of (?:this|the|my) (?:window|image|picture|photo|canvas|app|document))?|(?:sample|identify|read) (?:the )?cent(?:er|re) colou?r)",re.I)
_FIELD=re.compile(r"(?:what(?:'s| is)|read|find) (?:the )?(invoice total|subtotal|amount due|due date|meeting time|departure time|arrival time|deadline|event date|order total|page count|line count|project name|flight number) (?:in|on|from) (?:this|the|my) (?:page|screen|window|image|picture|document|video|slide|invoice|ticket)",re.I)


def parse(text):
    if _COLOR.fullmatch(text):return 'center_color',''
    m=_FIELD.fullmatch(text)
    if m:return 'extract',m[1].casefold()


def extract(lines,field):
    # Use one unambiguous key/value line. Never look below the viewport or
    # infer a missing value from adjacent columns or saved conversations.
    matches=set()
    for line in lines:
        m=re.fullmatch(re.escape(field)+r'\s*[:–—-]\s*(.{1,64})',line,re.I)
        if m:matches.add(m[1].strip())
    if len(matches)==1:return matches.pop()
    return 'Several values are visible.' if matches else 'I couldn’t read a matching value.'


def center(reader):
    import Quartz as cg
    import displays,ink_target,numpy as np
    from capture import window_image
    if not reader.valid():return reader.error
    number,bounds=reader.window
    x,y,w,h=bounds
    p=x+w/2,y+h/2
    if not displays.contains(reader.display,p):return 'Move the window center onto the current display.'
    if not number or not cg.CGPreflightScreenCaptureAccess():return 'Allow Screen Recording to sample the window.'
    frame=window_image(number,w,h,pid=reader.pid,bounds=bounds)
    if not reader.valid():return reader.error
    if frame is not None and cg.CGPreflightScreenCaptureAccess():
        sample=ink_target._sample(frame,dict(x=p[0],y=p[1],width=3,height=3),bounds)
        if sample:
            pixels=sample[0]
            j,i=pixels.shape[0]//2,pixels.shape[1]//2
            region=pixels[j-1:j+2,i-1:i+2]
            if region.shape==(3,3,4) and region[:,:,3].min()>250 and reader.valid():
                rgb=np.median(region[:,:,:3].reshape((-1,3)),axis=0)
                return 'Center color is #'+''.join(f'{int(c):02X}' for c in rgb)+'.'
    return 'I couldn’t verify the window color.'
