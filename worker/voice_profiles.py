"""Local processing of Woof output. Only Juno and Mira are model voices."""
from typing import NamedTuple
import wave


class Profile(NamedTuple):
    speaker: str
    rate: float
    presence: float


# Rate shifts speed and pitch together. Presence adjusts upper harmonics.
PROFILES = {
    name + suffix: Profile(name, rate, presence)
    for name in ('juno', 'mira')
    for suffix, rate, presence in (
        ('', 1.0, 0.0),
        (' low', 0.86, -0.40),
        (' bright', 1.14, 0.45),
    )
}


def process(path, profile):
    """Validate private PCM, keeping the original voices byte-for-byte intact."""
    with wave.open(str(path), 'rb') as clip:
        hz, count = clip.getframerate(), clip.getnframes()
        if (clip.getnchannels() != 1 or clip.getsampwidth() != 2 or
                not 8000 <= hz <= 96000 or not 0 < count <= 600*hz):
            raise ValueError('Expected mono 16-bit PCM speech.')
        raw = clip.readframes(count)
    if len(raw) != count * 2:
        raise ValueError('Incomplete Woof audio.')
    if profile.rate == 1:
        return

    import numpy as np

    x = np.frombuffer(raw, dtype='<i2').astype(np.float32)
    # Simple shelving EQ. Use symmetric filters to keep transients aligned.
    smooth = np.convolve(np.pad(x, 2, mode='edge'), np.array([1,4,6,4,1], np.float32)/16, 'valid')
    y = x + profile.presence*(x - smooth)
    if profile.rate > 1:
        # Attenuate frequencies above the new Nyquist limit before decimation.
        kernel = np.sinc(np.arange(-24,25) * .90/profile.rate) * np.hanning(49)
        y = np.convolve(np.pad(y, 24, mode='edge'), (kernel/kernel.sum()).astype(np.float32), 'valid')
    # Cubic interpolation preserves consonants. Bound scratch space per block.
    y = np.pad(y, (1,2), mode='edge')
    samples = np.empty(round(count/profile.rate), dtype=np.float32)
    for offset in range(0,len(samples),65536):
        out = samples[offset:offset+65536]
        pos = np.arange(offset,offset+len(out))*profile.rate
        i = pos.astype(np.intp)
        t = (pos-i).astype(np.float32)
        a,b,c,d = y[i],y[i+1],y[i+2],y[i+3]
        out[:] = b + .5*t*((c-a) + t*((2*a-5*b+4*c-d) + t*(3*(b-c)+d-a)))
    # Match perceived level approximately while reserving headroom at peaks.
    peak = float(np.max(np.abs(samples)))
    if peak:
        gain = float(np.sqrt(np.mean(x*x)/np.mean(samples*samples)))
        samples *= min(gain, 32000/peak)
    with wave.open(str(path),'wb') as clip:
        clip.setparams((1,2,hz,0,'NONE','not compressed'))
        clip.writeframes(np.rint(samples).astype('<i2').tobytes())
