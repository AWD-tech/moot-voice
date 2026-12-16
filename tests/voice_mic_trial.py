"""Time the local voice path, with desktop actions and provider requests disabled.

--synthetic replays local system speech and noise at wall-clock speed.
--microphone requires an interactive terminal and explicit opt-in. Audio stays
in memory and only aggregate counts and timings are printed. No desktop actions.
"""
import argparse
import asyncio
import base64
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

import numpy as np
from voice_benchmark import ROOT, OUTPUT, VOICES, keyboard, latency, synthesize, words
sys.path.insert(0,str(ROOT/'worker'))
from test_speech import pcm

PHRASES=('Stop.', 'Cancel.', 'What is on my screen?', 'Minimize this window.')
SILENCE=('Stay quiet.', 'Tap the desk or a Shift key without speaking.')


def compile_probe(path):
    plist=path.with_suffix('.plist')
    plist.write_bytes(plistlib.dumps({
        'CFBundleIdentifier':'local.moot.voice.microphonetrial',
        'NSMicrophoneUsageDescription':'Test voice recognition locally for six seconds per trial.',
    }))
    linker=[arg for value in ('-sectcreate','__TEXT','__info_plist',str(plist)) for arg in ('-Xlinker',value)]
    subprocess.run(['swiftc','-swift-version','5',ROOT/'app/VoiceAudio.swift',
                    ROOT/'tests/voice_mic_source.swift',*linker,'-o',path],check=True)


async def live_packets(binary):
    child=await asyncio.create_subprocess_exec(binary,'--capture-once',stdout=-1)
    try:
        while line:=await child.stdout.readline():
            packet=json.loads(line)
            yield packet
        if await child.wait():
            raise RuntimeError('Microphone probe failed')
    finally:
        if child.returncode is None:
            child.terminate()
            await child.wait()


async def replay(samples):
    # 40 ms buffers sent in real time to include concurrent preview decoding.
    samples=np.pad(samples,(3200,16000)).astype('<f4')
    start=time.monotonic()
    for pos in range(0,len(samples),640):
        await asyncio.sleep(max(0,start+pos/16000-time.monotonic()))
        yield dict(op='audio',rate=16000,data=base64.b64encode(samples[pos:pos+640]))


async def trial(engine,listener,packets,expected,live,cue=None):
    assistant=engine.Assistant()
    listener.clear()
    assistant.ear=listener
    assistant.mic=True
    assistant.voice='off'
    first=last=stop_signal=endpoint=None
    submissions=[]
    previews=[]
    started=False

    def observe(**event):
        if event.get('heard','') not in ('','…'):
            previews.append(time.monotonic())
        if 'failed' in event.get('answer','').lower():
            raise RuntimeError('Voice recognition failed')

    async def intercept(text):
        nonlocal endpoint
        if last is not None and endpoint is None:
            endpoint=1000*(time.monotonic()-last)
        submissions.append(words(text))

    # Route recognition into a counter only. A sleeping task stands in for
    # ongoing work so the real speech interrupt guard has something to stop.
    assistant.start=intercept
    assistant.current=asyncio.create_task(asyncio.Event().wait())
    try:
        with patch.object(engine,'emit',observe):
            if cue is not None:
                await assistant.handle(dict(op='cue',wave=base64.b64encode(cue).decode()))
            async for packet in packets:
                if not started and live:
                    print('Listening for six seconds…',flush=True)
                started=True
                now=time.monotonic()
                samples=np.frombuffer(base64.b64decode(packet['data']),dtype='<f4')
                if np.mean(samples*samples)>.006**2:
                    if first is None:first=now
                    last=now
                await assistant.handle(packet)
                if assistant.stop.is_set() and stop_signal is None:
                    stop_signal=time.monotonic()
            if assistant.hearing:await assistant.hearing
            if assistant.preview:await assistant.preview
    finally:
        assistant.current.cancel()
        await asyncio.gather(assistant.current,return_exceptions=True)
        listener.clear()
    if not started:raise RuntimeError('No audio packets received')
    correct=bool(expected) and submissions==[words(expected)]
    return dict(exact=correct, trigger=bool(submissions), preview=bool(previews),
                interrupted=stop_signal is not None, endpoint=endpoint if correct else None,
                signal=(stop_signal-first)*1000 if first and stop_signal and stop_signal>=first else None)


async def run(args):
    import engine
    engine.V=args.models.resolve()
    if not (engine.V/'tiny.bin').exists():
        raise SystemExit('Missing local speech model. Set --models to the Moot runtime directory.')
    if args.microphone and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit('Live trials need an interactive terminal.')
    OUTPUT.mkdir(parents=True,exist_ok=True)
    listener=engine.Listener()
    listener.warm()
    speech=[]
    noise=[]
    with tempfile.TemporaryDirectory(dir=OUTPUT) as folder:
        source=Path(folder)/'MootMicTrial'
        if args.microphone:
            compile_probe(source)
            print('Six 6-second microphone trials. Audio stays in memory. No actions run.')
            print('Press Ctrl-C to stop. Wait for “Listening” before each phrase.')
        for index,label in enumerate(PHRASES+SILENCE):
            expected=label if index<len(PHRASES) else ''
            if args.microphone:
                input(f'Press Return when ready. During this trial: {label} ')
                packets=live_packets(source)
            else:
                if expected:samples=pcm(synthesize((VOICES[index%2],label)))
                else:samples=keyboard(index) if index%2 else np.zeros(32000)
                packets=replay(samples)
            result=await trial(engine,listener,packets,expected,args.microphone)
            (speech if expected else noise).append(result)
            if args.microphone:print('Microphone off.',flush=True)

    def metric(key):
        return latency([row[key] for row in speech if row[key] is not None])
    print(json.dumps(dict(source='microphone' if args.microphone else 'synthetic',
        speech_trials=len(speech),exact_requests=sum(row['exact'] for row in speech),
        missed_interruption_signals=sum(not row['interrupted'] for row in speech),
        onset_to_interrupt_signal=metric('signal'),end_to_correct_transcript=metric('endpoint'),
        noise_trials=len(noise),false_requests=sum(row['trigger'] for row in noise),
        false_previews=sum(row['preview'] for row in noise),
        false_interruptions=sum(row['interrupted'] for row in noise)),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--microphone',action='store_true')
    mode.add_argument('--synthetic',action='store_true')
    parser.add_argument('--models',type=Path,default=Path(os.environ.get('MOOT_TEST_RUNTIME',
        Path.home()/'Library/Application Support/MootVoice')))
    asyncio.run(run(parser.parse_args()))
