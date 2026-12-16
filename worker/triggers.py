"""Session authorization for one local accessibility shortcut.

A detector can emit only a match. It cannot propose actions, supply text or
approve a pending request. Only the reviewed rule selects the local action.
"""
from dataclasses import dataclass
import secrets
import time

from snaps import SnapDetector
from snap_rules import SnapRule, parse


@dataclass(frozen=True)
class Review:
    kind: str
    value: dict | None


class Triggers:
    def __init__(self, emit, path=None):
        self.emit=emit
        self.rule=SnapRule(path)
        self.sound=SnapDetector()
        self.session=None
        self.camera=False
        self.training=False
        self.listening=False
        self.deadline=self.after=0

    def off(self):
        if self.session:
            self.emit(triggerState='',cameraStop=self.session)
        self.session=None
        self.camera=self.training=self.listening=False
        self.deadline=self.after=0
        self.sound.reset()

    def status(self):
        r=self.rule
        if not r.command:return 'No trigger saved. Say “When I snap, minimize Google Chrome” to set one up.'
        state=('paused' if r.mode!='motion' and not self.listening else
               'learning' if self.training else 'active' if self.camera or
               (self.session and r.mode!='motion' and self.sound.profile) else
               'waiting for camera' if self.session else 'paused')
        return f'{r.trigger.capitalize()} {state}. Action is {r.command}.'

    async def request(self,host,text):
        intent=parse(text)
        if not intent:return False
        kind,value=intent
        r=self.rule
        if kind=='status':
            await host.tell(self.status())
        elif kind in ('forget','disable','invalid') or (kind!='set' and not r.command):
            if kind!='invalid':self.off()
            await host.tell(r.apply(kind,value))
        else:
            self.off()
            mode,trigger,command=((value['mode'],value['trigger'],value['command'])
                                  if value else (r.mode,r.trigger,r.command))
            sensor='camera' if mode=='motion' else 'microphone'
            replace='Replace saved rule. ' if kind=='set' and r.command else ''
            label=f'{replace}Use {sensor} for {trigger} → {command}'
            if mode=='snap':
                label=f'{replace}Snap → {command}. Say confirm to '+(
                    'learn your snap' if kind=='calibrate' or not r.profile else 'enable')
            host.publish_review(Review(kind,value),label)
            await host.read(label+(' or cancel.' if mode=='snap' else '. Say confirm or cancel.'))
        return True

    async def activate(self,host,review):
        r=self.rule
        kind=review.kind
        self.off()
        result=r.apply('enable' if kind=='calibrate' else kind,review.value)
        if not r.enabled or 'couldn’t' in result or not r.command:
            await host.tell(result)
            return
        self.session=secrets.token_hex(16)
        if r.mode=='motion':
            self.emit(cameraStart=r.trigger,triggerID=self.session,answer='Waiting for camera permission.')
            return
        if host.ear.detector is None:
            self.off()
            await host.tell('Sound trigger paused. Restore the speech detector with setup, then say enable trigger.')
            return
        self.training=kind=='calibrate' or not r.profile
        self.sound=SnapDetector(r.profile)
        if not host.mic:
            await host.tell('Rule saved. Turn on the mic to start.')
        else:
            if self.training and r.mode=='snap':
                session=self.session
                await host.read('After I finish, snap three times, one second apart. The fourth snap runs the action.')
                if not host.mic or self.session!=session:return
            self.listen()

    def listen(self):
        if not self.session or self.rule.mode=='motion':return
        self.listening=True
        self.after=time.monotonic()+.55
        if self.training:
            self.sound.calibrate(custom=self.rule.mode=='sound')
            self.deadline=self.after+45
            self.emit(triggerState='Learning',answer=(
                'Snap 3 times, one second apart. The next snap runs the action.'
                if self.rule.mode=='snap' else f'Repeat the {self.rule.trigger} three times, one second apart.'))
        else:self.emit(triggerState=self.rule.trigger,answer=self.status())

    def busy(self,host):
        return (host.pending or host.controlling or host.playing or host.diagnostic
                or host.current and not host.current.done()
                or host.hearing and not host.hearing.done()
                or time.monotonic()<self.after)

    async def fire(self,host):
        if not self.session or not self.rule.ready or self.busy(host) or host.ear.voiced:return
        # No stored window references, no provider-generated commands.
        self.after=time.monotonic()+1.8
        host.subject=host.receipt=host.observation=None
        host.drop_control()
        host.spoken_overlap=False
        await host.start(self.rule.command)

    async def frame(self,host,message):
        if (not self.session or self.rule.mode!='motion'
                or self.session!=message.get('triggerID')):return
        event=message.get('event','')
        if event=='started':
            self.camera=True
            self.after=time.monotonic()+.8
            self.emit(triggerState='Camera',answer=self.status())
        elif event=='trigger' and self.camera:await self.fire(host)
        elif event.startswith('progress:') and self.camera and not host.pending:
            self.emit(answer=event[9:][:150])
        elif event.startswith('error:'):
            self.off()
            if not host.pending:self.emit(answer=event[6:][:160])

    async def audio(self,host,pcm):
        # Approval reserves a session before speaking the instructions. Mic
        # packets continue during synthesis, before listen() starts the timer.
        if not self.listening or not self.session or self.rule.mode=='motion' or not host.mic:return False
        if self.training and time.monotonic()>self.deadline:
            snap=self.rule.mode=='snap'
            self.off()
            self.emit(answer=('Snap calibration timed out. Move closer to the mic in a quiet room. '
                              if snap else 'Calibration timed out. ')+'Say “calibrate trigger” to retry.')
            return False
        # feed() can commit a calibration example, so exclude speech and
        # residual speaker or button audio before handing it any samples.
        if (self.busy(host) or host.ear.voiced or host.ear.discarding
                or host.gate.echo_present or host.gate.text or host.gate.reference is not None
                or host.cue_gate.reference is not None or host.cue_gate.previous):
            self.sound.discard_sample()
            return False
        event=self.sound.feed(pcm,16000)
        if not event:return False
        if event.progress:
            if event.progress==3:
                if not self.rule.save_profile(self.sound.profile):
                    self.off()
                    self.emit(answer='Couldn’t save the sound. Trigger paused.')
                else:
                    self.training=False
                    self.after=time.monotonic()+.75
                    self.emit(triggerState=self.rule.trigger,answer=self.status())
            else:self.emit(answer=f'{event.progress} of 3. Repeat the {self.rule.trigger}.')
        elif event.triggered:
            if host.ear.voiced:return False
            await self.fire(host)
        if not host.ear.voiced:
            host.ear.clear()
            return True
        return False
