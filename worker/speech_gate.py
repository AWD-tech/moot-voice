"""Live mic echo rejection and speech onset detection, entirely in memory."""
import io
import re
import time
import wave

import numpy as np


def resample(x, rate):
    if rate == 16000:
        return x
    return np.interp(np.arange(0, len(x), rate / 16000), np.arange(len(x)), x).astype('float32')


class SpeechGate:
    """Reject copies of our WAV even on devices without Voice Processing I/O."""

    def __init__(self):
        self.reference = None
        self.text = ''
        self.previous = []
        self.echo_present = False
        self.started = self.until = 0.0
        self.reset()

    def reset(self):
        self.elapsed = self.gap = 0

    def prepare(self, path, text, duplex=False):
        with wave.open(str(path)) as f:
            if f.getnchannels() != 1 or f.getsampwidth() != 2:
                raise ValueError('Expected mono 16-bit PCM audio')
            rate = f.getframerate()
            samples = np.frombuffer(f.readframes(f.getnframes()), dtype='<i2')
        if duplex:
            # Leave 6 dB of headroom for a quiet interruption. Only change the
            # temporary reply clip, never the Mac volume or the microphone gain.
            samples = samples // 2
            with wave.open(str(path), 'wb') as clip:
                clip.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
                clip.writeframes(samples.tobytes())
        self.reference = resample(samples.astype('float32') / 32768, rate)
        self.text = text
        self.started = time.monotonic()
        self.until = self.started + len(self.reference) / 16000 + 1
        return len(self.reference) / 16000

    def playback_started(self):
        # Player setup can take longer than a short reply. Anchor the reference
        # and its expiry to the same actual playback acknowledgement.
        if self.reference is not None:
            self.started = time.monotonic()
            self.until = self.started + len(self.reference) / 16000 + 1

    def finish(self):
        # Keep matching delayed speaker audio. A new utterance after actual
        # playback ended is no longer an interruption of the spoken prompt.
        self.text = ''
        self.until = min(self.until, time.monotonic() + .5)

    def prepare_cue(self, data):
        """Use the actual native control sound, including partial edge frames."""
        if len(data)>48064:
            raise ValueError('Control sound is too long')
        with wave.open(io.BytesIO(data)) as clip:
            if (clip.getnchannels(),clip.getsampwidth(),clip.getframerate())!=(1,2,24000):
                raise ValueError('Expected a mono 24 kHz PCM cue')
            raw=np.frombuffer(clip.readframes(clip.getnframes()),dtype='<i2')
        samples=resample(raw.astype('float32')/32768,24000)
        if self.reference is not None and self.until>time.monotonic():
            # A second button can stop the player before the first sound
            # reaches the microphone. Retain two recent, bounded references.
            tail=SpeechGate()
            tail.reference,tail.started,tail.until=self.reference,self.started,self.until
            self.previous=[tail]+self.previous[:1]
        self.reference=np.pad(samples,(1024,1024))
        self.started=time.monotonic()
        self.until=self.started+len(samples)/16000+.5

    def filter(self, x):
        self.echo_present=False
        x=self._filter(x)
        if self.previous:
            self.previous=[old for old in self.previous if old.until>time.monotonic()]
            for old in self.previous:
                x=old._filter(x)
        return x

    def _filter(self, x):
        """Normalized cross-correlation over possible speaker-to-mic delays."""
        if self.reference is None:
            return x
        now = time.monotonic()
        if now >= self.until:
            self.reference = None
            self.text = ''
            return x
        n = len(x)
        power = float(x @ x)
        # Speaker tails quieter than the old cutoff still pass the detector's
        # bounded gain. Correlate them before any detection or local Stop probe.
        if n < 80 or power < n * .00009**2:
            return x
        end = int((now - self.started) * 16000)
        ref = self.reference[max(0, end - 12800 - n):end + 6400]
        if len(ref) < n:
            return x
        # FFT is bounded by the search window, independent of response length.
        size = 1 << (len(ref) + n - 2).bit_length()
        corr = np.fft.irfft(np.fft.rfft(ref, size) * np.fft.rfft(x[::-1], size), size)[n-1:len(ref)]
        cumulative = np.cumsum(np.r_[0., ref * ref], dtype=np.float64)
        energy = cumulative[n:] - cumulative[:-n]
        score = corr * corr / (power * np.maximum(energy, n * .002**2))
        lag = int(score.argmax())
        if score[lag] > .50**2:
            self.echo_present=True
            # Speech can overlap the speaker echo in the same 15–43 ms frame.
            # Remove just the aligned speaker component, preserving the caller.
            # A small regularized filter also catches the delayed copies from
            # nearby surfaces. Bound the fit to avoid removing unrelated speech.
            start = max(0, lag - 5)
            stop = min(len(ref), lag + n + 5)
            taps = np.lib.stride_tricks.sliding_window_view(ref[start:stop], n).copy()
            gram = taps @ taps.T
            gram.flat[::len(taps)+1] += max(energy[lag], n * .002**2) * .01
            weights = np.linalg.solve(gram, taps @ x)
            residual = x - weights @ taps
            # Prefer a single gain when extra taps explain little of the sound.
            # This protects brief consonants from being fitted as room echo.
            gain = float(corr[lag] / max(energy[lag], n * .002**2))
            direct = x - gain * ref[lag:lag+n]
            if residual @ residual >= .95 * (direct @ direct):
                residual = direct
            floor = .00014 if self.text else .0028
            if float(residual @ residual) < max(n * floor**2, power * .00025):
                return np.zeros_like(x)
            return residual.astype('float32', copy=False)
        return x

    def onset(self, x):
        # Allow a brief word with a quieter tail. Require sustained evidence
        # across buffers instead of promoting a single click or plosive.
        threshold=(.006 if not self.elapsed else .0035) if self.text else .012
        if np.mean(x * x) > threshold**2:
            self.elapsed += len(x)
            self.gap = 0
        else:
            self.gap += len(x)
            if self.gap > 1200:
                self.reset()
        return self.elapsed >= (1200 if self.text else 1850)

    @staticmethod
    def resembles_output(transcript, spoken):
        clean = lambda s: ' '.join(re.findall('[a-z0-9]+', s.lower()))
        line = clean(transcript)
        return bool(line and f' {line} ' in f' {clean(spoken)} ')


class PlaybackGuard:
    """Speaker packets never become a new command, even with uncorrelated room echo.

    Keep a small, separate rolling buffer to recognize a local spoken stop. A
    generation binds each decode to exactly one playback. Never replay that
    buffer into the ordinary listener, command triggers or provider.
    """
    def __init__(self):
        self.generation = 0
        self.playing = False
        self.tail = 0.
        self.samples = np.empty(0, dtype=np.float32)
        self.since_probe = 0
        self.speech = ''

    def begin(self, speech):
        self.generation += 1
        self.playing = True
        self.speech = speech
        self.samples = np.empty(0, dtype=np.float32)
        self.since_probe = 0
        return self.generation

    def end(self, generation):
        if self.generation != generation:
            return
        self.playing = False
        self.speech = ''
        self.tail = time.monotonic() + .30
        self.samples = np.empty(0, dtype=np.float32)
        self.since_probe = 0

    def blocks(self):
        return self.playing or time.monotonic() < self.tail

    def probe(self, pcm, busy):
        if not self.playing:
            return
        self.samples = np.concatenate((self.samples, pcm))[-11200:]
        self.since_probe += len(pcm)
        if busy or self.since_probe < 2240 or len(self.samples) < 3200:
            return
        self.since_probe = 0
        # Quiet speech has distinct attacks. Do not run the decoder on
        # steady fan noise just because it reaches the lower energy floor.
        levels = np.mean(self.samples[-3200:].reshape(10, 320) ** 2, axis=1)
        power = float(levels.mean())
        if power < .0002**2 or (power < .0035**2 and levels.max() < 1.8*power):
            return
        return self.samples.copy()

    def stop_requested(self, raw, generation):
        if not self.playing or self.generation != generation:
            return False
        cmd = raw.strip(' .?!').casefold()
        if cmd in ('stop', 'stop moot', 'moot stop'):
            return not SpeechGate.resembles_output('stop', self.speech)
        if cmd in ('never mind', 'nevermind'):
            return not any(SpeechGate.resembles_output(form, self.speech)
                           for form in ('never mind', 'nevermind'))
        return cmd == 'cancel' and not SpeechGate.resembles_output(cmd, self.speech)
