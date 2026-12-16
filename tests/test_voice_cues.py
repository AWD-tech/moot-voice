"""Exercise the native button tones against the production voice gate, offline.

Runs only as a standalone test. No speaker, microphone or desktop action.
"""
import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

import numpy as np
from voice_mic_trial import OUTPUT, ROOT, VOICES, latency, pcm, synthesize, trial
import engine


def clips():
    OUTPUT.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT) as tmp:
        source=Path(tmp)/'Export.swift'
        source.write_text('''
        import Foundation
        @main struct Export {
            static func main() throws {
                for cue in InteractionSounds.Cue.allCases {
                    try InteractionSounds.clip(cue).write(to:
                        URL(fileURLWithPath:String(describing:cue)+".wav"))
                }
            }
        }''')
        subprocess.run(['swiftc',ROOT/'app/InteractionSounds.swift',source,'-o','Export'],
                       cwd=tmp,check=True)
        subprocess.run([Path(tmp)/'Export'],cwd=tmp,check=True)
        return {file.stem:(pcm(file),file.read_bytes()) for file in Path(tmp).glob('*.wav')}


async def packets(samples,size,clocked=False):
    start=time.monotonic()
    for pos in range(0,len(samples),size):
        if clocked:await asyncio.sleep(max(0,start+pos/16000-time.monotonic()))
        yield dict(op='audio',rate=16000,data=base64.b64encode(samples[pos:pos+size].astype('<f4')))


async def run():
    engine.V=Path(os.environ.get('MOOT_TEST_RUNTIME',Path.home()/'Library/Application Support/MootVoice'))
    listener=engine.Listener()
    listener.warm()
    cues=clips()
    assert {'tap','muted','listening','stop','send','confirm'}<=set(cues)
    stop=pcm(synthesize((VOICES[0],'Stop.')))
    start=np.flatnonzero(np.abs(stop)>.035)[0]
    stop=stop[max(0,start-320):]
    false_activations=[]
    failures=[]
    latencies=[]
    count=0
    for name,(clip,cue) in sorted(cues.items()):
        for gain in (.25,1.,2.):
            for size in (342,372,640):
                for offset in (0,150,620,940):
                    samples=np.pad(clip*gain,(6400+offset,9600))
                    result=await trial(engine,listener,packets(samples,size),'',False,cue)
                    count+=1
                    if result['trigger'] or result['preview'] or result['interrupted']:
                        false_activations.append((name,gain,size,offset))
            samples=np.pad(stop,(0,max(0,len(clip)-len(stop))))
            samples[:len(clip)]+=clip*gain
            result=await trial(engine,listener,packets(np.pad(samples,(3200,9600)),342,True),'Stop.',False,cue)
            if not (result['exact'] and result['interrupted'] and result['signal'] is not None):
                failures.append((name,gain,result))
            else:latencies.append(result['signal'])
    print(json.dumps(dict(cue_trials=count,false_activations=false_activations,
                          incorrect_stops=failures,stop_signal=latency(latencies)),indent=2))
    assert not false_activations and not failures


if __name__=='__main__':
    asyncio.run(run())
