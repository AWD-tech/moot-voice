"""Local help, device toggles, and the short-lived numbered control page."""
import asyncio
import time
import handsfree


class Navigation:
    def __init__(self,emit,driver):
        self.emit,self.driver=emit,driver
        self.token=self.category=self.last=None
        self.until=0

    def clear(self):
        self.category=self.last=None
        self.hide()

    def hide(self):
        if self.token:self.emit(overlay={'kind':'numbers','marks':[]})
        self.token=None

    async def watch(self,token):
        # Never cancel a shared driver call while it drains. Old timers cannot
        # clear a newer page or allow use of a superseded control number.
        try:
            while token==self.token:
                await asyncio.sleep(.7)
                if token!=self.token:return
                result=await self.driver(dict(op='validate',token=token),asyncio.Event(),'numbers')
                if not isinstance(result,dict) or result.get('token')!=token:break
        except (RuntimeError, OSError, asyncio.TimeoutError):
            return
        finally:
            if self.token==token:self.hide()

    async def numbers(self,host,request):
        if request['op']=='discover':request=dict(op='show',describe=True)
        if request['op']!='show' and (not self.token or request.get('token')!=self.token):
            await host.tell('Say “show numbers” first.')
            return
        host.drop_control()
        host.observation=host.subject=host.receipt=None
        try:
            result=await host.window_request(request,'numbers')
        except BaseException:
            self.hide()
            raise
        if host.stop.is_set() or not isinstance(result,dict):
            self.hide()
            if not host.stop.is_set():await host.tell('Could not verify the numbered controls.')
            return
        answer=result.get('answer','Numbers changed. Say “show numbers” again.')
        if request['op']=='describe' and self.token and self.token==result.get('token'):
            # A question does not consume, approve or extend a click.
            await host.tell(answer)
            return
        if result.get('review') and self.token and result.get('token')==self.token:
            payload=dict(op='click',token=self.token,number=request['number'],review=result['review'])
            host.publish_review(dict(numbers=payload),answer)
            await host.read(answer+' Say confirm or cancel.')
            return
        if result.get('marks') and result.get('token'):
            self.token=result['token']
            self.emit(overlay=dict(kind='numbers',marks=result['marks']))
            self.watcher=asyncio.create_task(self.watch(self.token))
        else:self.hide()
        await host.tell(answer)

    async def handle(self,host,text):
        if time.monotonic()>self.until:self.last=self.category=None
        parsed=handsfree.parse(text,category=self.category,last=self.last,numbered=bool(self.token))
        if not parsed:
            self.clear()
            return False
        kind,value=parsed
        if kind=='describe':
            await self.numbers(host,dict(op='describe',token=self.token,number=value))
            return True
        if kind in ('numbers','number'):
            request=(dict(op='click',token=self.token,number=value,preview=not host.auto or host.spoken_overlap)
                     if kind=='number' else dict(op=value,token=self.token))
            await self.numbers(host,request)
            return True
        if kind in ('help','repeat'):
            if kind=='help':self.category=handsfree.category(text)
            self.last,self.until=value,time.monotonic()+90
            await host.tell(value)
        elif kind=='preview':
            voice=value or host.voice
            if voice=='off':await host.tell('Choose a voice first, or say “Preview Juno”.')
            else:
                self.emit(answer='Voice preview · '+voice.title())
                await host.read('Your draft is ready for review.',voice=voice)
        elif kind=='triggerStatus':await host.tell(host.triggers.status())
        elif kind=='pauseTrigger':
            host.triggers.off()
            self.emit(answer='Shortcut stopped.',cameraOff=True)
        elif kind in ('typing','mute'):
            host.triggers.off()
            self.emit(inputMode=kind)
        return True
