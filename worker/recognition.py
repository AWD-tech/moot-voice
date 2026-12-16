"""Local speech detection and caption cleanup. No audio leaves the process."""
import re

import numpy as np


def transcript(raw):
    # Whisper sometimes supplies closed captions for tapping, music or breathing.
    # Apply to tentative and final results before they reach the UI or a provider.
    text = re.sub(r'\[[^\]]*\]|\([^)]*\)|[♪♫♬🎵🎶]', ' ', raw)
    text = ' '.join(text.split())
    key = re.sub(r'[^a-z0-9]+', ' ', text.lower()).strip()
    # A decoder can loop on a short syllable in rhythmic noise. Discard
    # only standalone loops, never edit actual words out of a command.
    if re.fullmatch(r'([a-z]{1,3})(?: \1){5,}', key):
        return ''
    # Partial decodes can join hundreds of syllables into a single word,
    # sometimes cutting off halfway through the final repetition.
    compact=key.replace(' ','')
    if len(compact)>=12 and compact.isalpha():
        for period in (1,2,3):
            if len(compact)>=6*period and compact[period:]==compact[:-period]:
                return ''
    if not key or re.fullmatch(
        r'(?:(?:soft|upbeat|dramatic|background|piano|instrumental|gentle|loud|electronic) )*'
        r'(?:music(?: playing)?|keystrokes|(?:keyboard |mouse |keys? |clock )?(?:clicking|typing|tapping|ticking|clacking)|silence|applause|inaudible|static|thanks for watching|thank you for watching)',
        key
    ):
        return ''
    return text


class VoiceDetector:
    """Silero VAD, 32 ms frames at 16 kHz with a 64-sample context."""
    def __init__(self, path):
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        self.session = ort.InferenceSession(str(path), options, providers=['CPUExecutionProvider'])
        self.rate = np.array(16000, dtype=np.int64)
        self.reset()

    def reset(self):
        self.state = np.zeros((2,1,128), dtype=np.float32)
        self.tail = np.zeros(64, dtype=np.float32)
        self.score = 0.

    def update(self, samples):
        data = np.concatenate((self.tail, samples))
        while len(data) >= 576:
            result, self.state = self.session.run(None, {
                'input': data[None,:576], 'sr': self.rate, 'state': self.state,
            })
            self.score = float(result[0,0])
            data = data[512:]
        self.tail = data.copy()
        return self.score


def end_silence(partial):
    """Quiet samples at 16 kHz. A preview may delay, never dispatch, a turn."""
    words = re.findall(r"[a-z0-9]+", partial.casefold())
    if not words:
        return 4800
    if words[0] in ('type', 'dictate', 'write'):
        return 14400
    if (words[-1] in ('and','then','the','to','for','into','from','with','or')
            or words[-1] in ('close','open','click','press','drag','switch','focus','circle',
                             'hide','minimize','minimise','restore','show','launch')
            or words[-2:] in (['close','system'],['open','system'],['switch','to'])):
        return 12800
    return 4800
