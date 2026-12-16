"""Exercise system speech, Whisper and Moot's JSON worker without mic, speakers or providers."""
import asyncio,base64,json,os,sys,tempfile,time,wave
from pathlib import Path
import numpy as np
from speech_gate import SpeechGate,resample

HOME=Path(os.environ.get('MOOT_TEST_RUNTIME',Path.home()/'Library/Application Support/MootVoice'))
def pcm(path):
    with wave.open(str(path),'rb') as f:
        raw=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype('float32')/32768
        return resample(raw,f.getframerate())

async def worker(folder):
    # Harden the harness: even unexpected transcriptions cannot reach providers
    # or perform UI actions. The real voice and turn-management code is used.
    proc=await asyncio.create_subprocess_exec(sys.executable,'-u','-c',"""
import engine as e,asyncio,sys
e.V=e.Path(sys.argv[1])
async def forbidden(*args,**kwargs):
    raise AssertionError('unexpected external action')
async def no_driver():pass
e.start_driver=no_driver
async def observe(action,stop,check):
    if check=='remember' and action=='Click the Save button':return {'app':'Fixture'}
    return await forbidden()
e.ask=e.desktop=forbidden
e.direct=observe
asyncio.run(e.main())
""",str(folder),stdin=-1,stdout=-1)
    def send(**m):
        proc.stdin.write(json.dumps(m).encode()+b'\n')
    async def event(key,expect=None,timeout=30):
        async with asyncio.timeout(timeout):
            while raw:=await proc.stdout.readline():
                e=json.loads(raw)
                if 'answer' in e and e['answer']:print(e['answer'])
                assert 'AssertionError' not in e.get('answer','')
                if key in e and (expect is None or e[key]==expect):return e
        raise AssertionError('worker exited')
    async def feed(samples):
        for i in range(0,len(samples)-639,640):
            send(op='audio',rate=16000,data=base64.b64encode(samples[i:i+640].astype('float32')).decode())
            await proc.stdin.drain()
            await asyncio.sleep(.04)
    try:
        await event('state','Ready')
        send(op='options',provider='Local',voice='system',auto=False)
        send(op='mic',on=True,duplex=True)
        send(op='send',text='Click the Save button')
        event_play=await event('voiceFile',timeout=80)
        ident=event_play['voiceID']
        send(op='playback',id=ident,status='began')
        speaker=pcm(event_play['voiceFile'])
        await feed(speaker[:19200]*.28)
        assert Path(event_play['voiceFile']).exists(), 'speaker echo triggered interruption'
        print('Echo gate passed')
        interrupt=pcm('input.wav')
        onset=np.flatnonzero(abs(interrupt)>.035)[0]
        interrupt=np.r_[interrupt[max(0,onset-320):],np.zeros(9600)]
        start=time.monotonic()
        audio=asyncio.create_task(feed(interrupt))
        stop=await event('voiceID',ident,timeout=2)
        assert 'voiceFile' not in stop
        delta=time.monotonic()-start
        print(f'Playback cut after {delta:.3f}s')
        assert delta<.5
        await audio
        await event('answer','Stopped.',timeout=20)
        send(op='send',text='confirm')
        await event('answer','No current action. Ask again.')
        print('Interruption, local Stop transcription and pending action cleanup passed')
    finally:
        proc.stdin.close()
        await proc.wait()

async def run():
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)
        (path/'empty').mkdir()
        for name in ('tiny.bin','base.bin','speech.onnx'):
            (path/name).symlink_to(HOME/name)
        await worker(path)

if __name__=='__main__': asyncio.run(run())
