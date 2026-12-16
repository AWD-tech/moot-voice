"""No-provider tests for rapid interruption, stale confirmation and late output."""
import asyncio,base64
import engine
from test_speech import pcm
import numpy as np

async def exercise():
    events=[]
    engine.emit=lambda **data:events.append(data)
    asks=[]
    cancel=asyncio.Event()
    async def planning(name,text,history):
        asks.append(text)
        if len(asks)==1:
            try:await asyncio.sleep(5)
            finally:cancel.set()
            return 'Late answer',''
        return 'New answer',''
    engine.ask=planning
    a=engine.Assistant()
    a.voice='off'
    a.ear.decode=lambda x:'Please tell me another joke'
    await a.handle(dict(op='mic',on=True,duplex=True))
    await a.handle(dict(op='send',text='Tell me a story'))
    await asyncio.sleep(.01)
    assert asks
    for part in np.array_split(np.r_[pcm('input.wav'),np.zeros(9600)],48):
        await a.handle(dict(op='audio',rate=16000,data=base64.b64encode(part.astype('float32'))))
        await asyncio.sleep(.001)
    await asyncio.wait_for(cancel.wait(),1)
    await a.hearing
    await a.current
    assert asks==['Tell me a story','Please tell me another joke'],asks
    assert [e['answer'] for e in events if e.get('answer')]==['New answer']
    print('Speaking over planning replaced it with the next question')
    a.pending=('Click save',engine.time.monotonic())
    a.ear.decode=lambda x:'Confirm.'
    await a.recognize(None,a.epoch,'Ready to click save')
    assert a.pending and any('again after playback' in e.get('answer','') for e in events)
    print('Overlapping confirmation cannot execute an action')
    a.ear.decode=lambda x:'Click Save'
    await a.recognize(None,a.epoch,'Ready to click save')
    assert a.pending
    await a.handle(dict(op='stop'))
    assert not a.pending
    print('Duplicate transcript rejected')
    a.ear.decode=lambda x:'What is happening?'
    epoch=a.epoch
    await a.handle(dict(op='mic',on=False))
    await a.recognize(None,epoch)
    assert len(asks)==2
    print('Mic-off rejected late transcription')
if __name__=='__main__':asyncio.run(exercise())
