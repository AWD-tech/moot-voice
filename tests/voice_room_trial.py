"""Opt-in acoustic test. Prompts and replies pass through real speakers and mic.

Use Moot's runtime Python. Only allow the listed test questions to enter the
assistant. No transcripts, audio, or unapproved inputs get saved or uploaded.
"""
import argparse
import asyncio
import base64
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get("MOOT_TEST_RUNTIME", Path.home()/"Library/Application Support/MootVoice"))
HELP = ("What can I say?", "Tell me about screens.", "Repeat that.", "What about tasks?")
CHAT = ("What is the capital of France?", "What about Italy?", "What about Spain?")
CLOCK = time.monotonic


def words(value):
    return re.findall(r"[a-z0-9]+", value.casefold())


def compile_bridge(folder):
    binary = folder / "RoomSource"
    plist = folder / "RoomSource.plist"
    plist.write_bytes(plistlib.dumps({
        'CFBundleIdentifier': 'local.moot.voice.roomtest',
        'NSMicrophoneUsageDescription': 'Run a timed local speaker and microphone test.',
    }))
    linker = [arg for value in ('-sectcreate','__TEXT','__info_plist',str(plist)) for arg in ('-Xlinker',value)]
    subprocess.run(['swiftc','-swift-version','5',ROOT/'app/VoiceAudio.swift',
                    ROOT/'tests/voice_room_source.swift',*linker,'-o',binary],check=True)
    return binary


def render(folder, index, text, voice):
    wav = folder / f'prompt-{index}.wav'
    subprocess.run(['/usr/bin/say', '-v',voice, '--file-format=WAVE',
                    '--data-format=LEI16@22050', '-o',wav,text],check=True)
    return wav


def alignment(mic, clip):
    # Search for actual acoustic energy matching the emitted WAV. A completed
    # player callback alone is insufficient when the system is muted.
    n = 1 << (len(mic)+len(clip)-1).bit_length()
    if not len(mic) or len(mic)<len(clip):
        return 0.
    corr = np.fft.irfft(np.fft.rfft(mic,n)*np.fft.rfft(clip[::-1],n),n)[len(clip)-1:len(mic)]
    offset = int(np.argmax(np.abs(corr)))
    return round(float(abs(corr[offset])/(np.linalg.norm(mic[offset:offset+len(clip)])*np.linalg.norm(clip)+1e-10)),3)


async def trial(args, folder):
    sys.path.insert(0, str(ROOT/'worker' if args.source else RUNTIME))
    import engine
    from test_speech import pcm
    from speech_gate import resample
    engine.V = RUNTIME
    if (Path('/Applications/Moot.app/Contents/Resources/Woof')).is_dir():
        os.environ['MOOT_WOOF_BUNDLE'] = '/Applications/Moot.app/Contents/Resources/Woof'
    prompts = (CHAT if args.codex else HELP)[:args.turns]
    bridge = compile_bridge(folder)
    paths = [render(folder,i,t,args.speaker) for i,t in enumerate(prompts)]
    a = engine.Assistant()
    a.voice = args.voice
    a.name = 'Codex' if args.codex else 'Local'
    a.auto = False
    a.ear.warm()
    a.screen.process = None
    real_start, real_ask = a.start, engine.ask
    attempts, clips, answers, states, asks = [], [], [], [], []
    permitted = None
    ready = asyncio.Event()
    samples = []
    offset = 0
    async def skip_warm():
        return
    async def deny(*args,**kwargs):
        raise RuntimeError('Desktop and provider calls disabled')
    async def ask(name,text,history,**kwargs):
        if (not args.codex or permitted is None or name!='Codex' or kwargs or
            words(text)!=words(prompts[permitted]) or permitted in asks):
            raise RuntimeError('Unexpected provider request')
        asks.append(permitted)
        print('Provider request',permitted,'history items',len(history),flush=True)
        # Only static test text can cross the boundary. Keep the worker history.
        prior=iter(prompts[:permitted])
        safe_history=[{'role':'user','content':next(prior)} if item['role']=='user'
                      else item for item in history]
        answer,action = await real_ask(name,prompts[permitted],safe_history)
        if action: raise RuntimeError('Unexpected action')
        return answer,''
    async def audited_start(text,*extra,**kwargs):
        exact = (permitted is not None and words(text)==words(prompts[permitted]))
        attempts.append((permitted,exact))
        if exact and attempts.count((permitted,True))==1:
            await real_start(text,*extra,**kwargs)
    engine.direct = a.navigation.driver = deny
    a.screen.warm = skip_warm
    engine.ask = ask
    a.start = audited_start
    proc = await asyncio.create_subprocess_exec(bridge,'--live-room',stdin=-1,stdout=-1)
    started = CLOCK()
    def emit(**event):
        if 'voiceID' in event:
            if event.get('voiceFile'):
                clips.append(dict(id=event['voiceID'],pos=offset,ref=pcm(event['voiceFile']),states=[]))
            proc.stdin.write(json.dumps(event).encode()+b'\n')
        if event.get('answer'):
            answers.append(event['answer'])
        if 'state' in event:
            if event['state']!='Listening' or not states or states[-1]!='Listening':
                print(round(CLOCK()-started,2),event['state'],flush=True)
            states.append(event['state'])
            if event['state']=='Listening' and 'Speaking' in states:ready.set()
    engine.emit = emit
    async def receive():
        nonlocal offset
        while raw:=await proc.stdout.readline():
            msg=json.loads(raw)
            if msg['op']=='audio':
                x=resample(np.frombuffer(base64.b64decode(msg['data']),'<f4'),msg['rate'])
                samples.append(x)
                offset+=len(x)
            if msg['op']=='playback' and clips:
                clips[-1]['states'].append(msg['status'])
            await a.handle(msg)
        raise RuntimeError('Mic stopped or permission missing')
    reader=asyncio.create_task(receive())
    ok=True
    try:
        async with asyncio.timeout(78):
            await a.handle(dict(op='mic',on=True,duplex=True))
            while offset<10000:
                if reader.done():await reader
                await asyncio.sleep(.05)
            print('Live mic active. Automatic cutoff enabled.',flush=True)
            for i,(phrase,path) in enumerate(zip(prompts,paths)):
                ready.clear()
                states.clear()
                permitted=i
                pos=offset
                before=len(attempts)
                print('Speaker prompt', i+1, phrase,flush=True)
                player=await asyncio.create_subprocess_exec('/usr/bin/afplay',path)
                try:
                    if await player.wait():raise RuntimeError('Prompt player failed')
                finally:
                    if player.returncode is None:
                        player.terminate()
                        await player.wait()
                try:await asyncio.wait_for(ready.wait(),30 if args.codex else 16)
                except asyncio.TimeoutError:pass
                permitted=None
                await asyncio.sleep(2.5 if i==len(paths)-1 else 1.1)
                if reader.done():await reader
                mic=np.concatenate(samples)
                prompt_corr=alignment(mic[max(0,pos-1600):],pcm(path))
                clip=clips[i] if len(clips)>i else None
                reply_corr=alignment(mic[max(0,clip['pos']-1600):],clip['ref']) if clip else 0
                reply_status=clip['states'] if clip else []
                exact=attempts[before:]==[(i,True)]
                meaning=False
                if len(answers)==i+1:
                    expect=(('paris','rome','madrid') if args.codex else ('numbers','focused','focused','queue'))[i]
                    meaning=expect in words(answers[i]) and (args.codex or i!=2 or answers[1]==answers[2])
                passed=(prompt_corr>.025 and reply_corr>.025 and exact and meaning and
                        reply_status==['began','done'] and len(clips)==i+1 and states[-1:] == ['Listening'])
                print(json.dumps(dict(turn=i+1,exact=exact,answer_ok=meaning,playback=reply_status,
                        request_correlation=prompt_corr,reply_correlation=reply_corr,
                        reply_seconds=round(len(clip['ref'])/16000,2) if clip else 0,
                        mic_peak=round(float(np.max(abs(mic[pos:]))),4),states=list(dict.fromkeys(states)),
                        requests=len(attempts)-before,passed=passed)),flush=True)
                if not passed:
                    ok=False
                    break
            ok=ok and attempts==list(enumerate([True]*len(paths)))
    finally:
        proc.stdin.close()
        try:await asyncio.wait_for(proc.wait(),1.0)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
        reader.cancel()
        await asyncio.gather(reader,return_exceptions=True)
        print('Mic off. Duration',round(CLOCK()-started,1),'s. Total requests',len(attempts),
              'unexpected',sum(not good for _,good in attempts),flush=True)
        await a.handle(dict(op='mic',on=False))
        a.cancel()
    return ok


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-room',action='store_true',required=True)
    parser.add_argument('--source',action='store_true',help='Use checkout worker instead of installation')
    parser.add_argument('--speaker',default='Samantha')
    parser.add_argument('--voice',default='juno')
    parser.add_argument('--turns',type=int,choices=range(1,5),default=4)
    parser.add_argument('--codex',action='store_true',help='Send the three fixed geography questions to Codex')
    opts=parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        sys.exit(0 if asyncio.run(trial(opts,Path(folder))) else 1)
