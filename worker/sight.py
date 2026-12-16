"""Local-only screen queries. No frame or extracted label enters provider history."""
import asyncio, json, re, sys
from pathlib import Path


def screen_intent(phrase):
    """Match explicit screen requests without capturing unrelated questions."""
    words = phrase.lower().replace("’", "'").replace("'", "")
    words = re.sub(r"\bon[- ]?screen\b", "on screen", words)
    words = re.sub(r"\b(?:currently|right now|now|at the moment|please)\b", " ", words)
    words = " ".join(re.findall("[a-z0-9]+", words))
    words = re.sub(r"^(?:(?:can|could|would) you |tell me |show me )+", "", words)
    words = re.sub(r"\bp d f\b", "pdf", words)
    if re.search(r"\bpdf\b", words):
        # Keep open-document questions on the Mac. Do not turn "open a PDF"
        # or unrelated questions about the file format into document reads.
        focused = re.search(
            r"\b(?:open|opened|on screen|on my screen|on the screen|in preview|viewing|looking at)\b"
            r"|\b(?:this|my|the|that|current|active|focused|visible) pdf\b", words)
        if re.match(r"^(?:read|transcribe|extract|summari[sz]e|describe)\b", words) and (
            focused or re.fullmatch(r"(?:read|transcribe) pdf(?: to me)?",words)):
            return "pdf_read"
        if focused and re.match(r"^(?:whats?|which|identify|name|is|do i have|give me|the name|the title)\b", words):
            if (re.search(r"\b(?:say|says|contain|contains|contents|about|written|text|inside)\b",words)
                    or re.match(r"^(?:whats|what is) in ", words)):
                return "pdf_read"
            if not re.search(r"\bpdf (?:editor|reader|format|tool|software|extension|standard)\b",words):
                return "pdf_title"
    target = r"(?:(?:my|the|this|your) )?(?:(?:active|current|front|focused) )?(?:screen|display|window|desktop)"
    if re.fullmatch(rf"(?:read|transcribe|extract)(?: (?:the )?text (?:on|in|from))? {target}", words):
        return "read"
    if re.fullmatch(rf"(?:describe|summarize|summarise) {target}", words):
        return "summary"
    if re.fullmatch(rf"what (?:does|is) {target} (?:show|showing|display|displaying|say|saying)", words):
        return "summary"
    question = (
        r"(?:whats|what is)(?: being)?(?: shown| showing| displayed| visible| open| happening)?"
        r"|what (?:do you|can you|can i) see|what am i (?:seeing|looking at)"
    )
    if re.fullmatch(rf"(?:(?:describe|summarize) )?(?:{question}) (?:on|in) {target}", words):
        return "summary"


class Sight:
    def __init__(self):
        self.live=False
        self.process=None

    async def warm(self):
        # Import the macOS frameworks early. The helper blocks on stdin until
        # a user asks a question or explicitly starts a watch session.
        if self.process is None or self.process.returncode is not None:
            try:
                self.process=await asyncio.create_subprocess_exec(
                    sys.executable,'-Esu',str(Path(__file__).with_name("screen_reader.py")),
                    stdin=-1,stdout=-1,stderr=asyncio.subprocess.DEVNULL)
            except OSError:
                self.process=None

    async def close(self):
        self.live=False
        child,self.process=self.process,None
        if child:
            if child.returncode is None:
                try:child.terminate()
                except ProcessLookupError:pass
            try:await asyncio.wait_for(child.wait(),.5)
            except asyncio.TimeoutError:
                child.kill()
                await child.wait()

    async def request(self,op,**args):
        try:
            await self.warm()
            p=self.process
            if p is None:raise OSError("Cannot launch screen reader")
            p.stdin.write((json.dumps(dict(op=op,**args))+'\n').encode())
            await p.stdin.drain()
            result=json.loads(await asyncio.wait_for(p.stdout.readline(),6))
            self.live=result['watching']
            if result.pop('restart',False):await self.close()
            return result
        except asyncio.CancelledError:
            await self.close()
            raise
        except (OSError,ValueError,asyncio.TimeoutError,KeyError):
            await self.close()
            return dict(answer="Screen reader stopped. Check Moot’s permissions and try again.",watching=False)

    async def command(self,text):
        text=re.sub(r'^(?:please |(?:can|could|would) you )+','',text.strip().rstrip('?!.'),flags=re.I)
        s=text.casefold().replace('’',"'")
        if self.live and s in ('show me','show me that','show me where','show me what changed'):
            return await self.request('find',target='that',kind='point')
        if re.fullmatch(r'(?:stop (?:watching|following|reading|sharing)(?: (?:my |the )?screen)?|(?:turn off|disable|pause|stop) (?:live )?screen (?:awareness|context|reading|watch|sharing))',s):
            await self.close()
            return dict(watching=False,answer="Screen watching off. Local context cleared.")
        if re.fullmatch(r'(?:(?:start )?(?:watch(?:ing)?|follow(?:ing)?|monitor(?:ing)?) (?:my |the )?screen|(?:turn on|enable|start) (?:live )?screen (?:awareness|context|reading|watch|sharing))',s):
            return await self.request('watch')
        if re.fullmatch(r"(?:what(?:'s| has| just)? changed|what'?s different|what happened|what changed since last time)(?: on (?:the |my )?screen)?",s):
            if not self.live:return dict(answer='Say “Watch my screen” first, then ask what changed.')
            return await self.request('changes')
        if s in ('what am i pointing at','what is under my cursor',"what's under my cursor",'what is under the pointer','what am i hovering over','what is this') and (s!='what is this' or self.live):
            return await self.request('cursor')
        intent=screen_intent(s)
        if intent:return await self.request(intent)
        if self.live and s in ('what do you see','what do you see now','what am i looking at','what about now','what about this','and now','what can you see'):
            return await self.request('summary')
        marks={'draw':('draw','draw on screen','draw on my screen','start drawing','let me draw','drawing mode','start drawing mode'),
               'finish':('stop drawing','finish drawing','done drawing','exit drawing mode'),
               'undo':('undo drawing','undo mark','undo last mark','undo annotation'),
               'clear':('clear marks','clear the marks','clear drawings','clear drawing','clear annotations','clear the annotations','clear pointers','clear notes','clear overlay','clear the screen','clear the drawing','clear the drawings','clear my notes','clear the note','clear the circle','remove the annotation','remove the note','clear my drawings','remove the pointer','clear the pointer','clear pointer')}
        for kind,phrases in marks.items():
            if s in phrases:
                return dict(overlay=dict(kind=kind),answer={'draw':'Draw with your mouse. Press Esc when done.','finish':'Drawing paused.','clear':'Annotations cleared.','undo':'Last mark removed.'}[kind])
        note=re.fullmatch(r'(?:add |place |put |leave |make |write )?(?:a )?(?:sticky )?note(?: (?:on (?:the |my )?screen|here))?(?: saying| that says| reading)?[: ,]+(.+)',text,re.I)
        if note:return dict(overlay=dict(kind='note',text=note[1][:300]),answer='Note added.')
        if s in ('point here','point there','circle here','draw a circle here','draw an arrow here'):
            return dict(overlay=dict(kind='circle' if 'circle' in s else 'arrow' if 'arrow' in s else 'point'),answer="Marked the pointer position.")
        m=re.fullmatch(r'(?:point (?:at|to|out)|show me where|where (?:is|can i find)|highlight|circle|draw (?:a |an )?(?:circle (?:around|on)|arrow (?:to|at|pointing (?:at|to))))\s+(?:the )?(.+?)(?: is)?',text,re.I)
        if m and (self.live or not s.startswith(("where is","where can")) or re.search(r"\b(button|field|menu|icon|tab|switch|checkbox|link)\b",s)):
            kind='circle' if s.startswith(('circle','highlight','draw a circle','draw circle')) else ('arrow' if 'arrow' in s else 'point')
            return await self.request('find',target=m[1],kind=kind)
