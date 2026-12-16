"""Local, opt-in matching for short isolated sounds. No audio leaves this process."""
from collections import deque
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class SnapEvent:
    progress: int = 0
    triggered: bool = False


_CENTERS = np.array([100,220,375,550,780,1050,1400,1900,2600,3600,5000,7000])
_FIELDS = {'version','mode','bands','level','duration','decay'}
_MIN_SNAP = .0005


def _valid(profile):
    if not isinstance(profile,dict) or set(profile)!=_FIELDS:return None
    if type(profile['version']) is not int or profile['version']!=1:return None
    if type(profile['mode']) is not str or profile['mode'] not in ('snap','custom'):return None
    bands=profile['bands']
    if not isinstance(bands,list) or len(bands)!=len(_CENTERS):return None
    def within(value,lo,hi):
        return type(value) in (int,float) and lo<=value<=hi and math.isfinite(value)
    if not all(within(v,0,1) for v in bands) or abs(sum(bands)-1)>.0001:return None
    floor=.004 if profile['mode']=='custom' else _MIN_SNAP
    if not (within(profile['level'],floor,1) and within(profile['duration'],.004,1)
            and within(profile['decay'],0,1)):return None
    return dict(profile,bands=list(bands))


def _features(x,rate,peak,custom,noise=0.):
    # Crop to the central 98% of the energy so frame boundaries and
    # reverberation do not dominate the duration or the spectrum.
    y=x.astype(np.float64)
    y-=y.mean()
    energy=y*y
    if not custom:
        # Estimate excess energy in 2 ms bins. At low levels the pre-roll
        # and room noise would otherwise set the duration of a short click.
        block=round(.002*rate)
        means=np.add.reduceat(energy,np.arange(0,len(y),block))/block
        weight=np.maximum(0.,1.-noise**2/np.maximum(means,1.e-15))
        energy*=np.repeat(weight,block)[:len(y)]
    cumulative=np.cumsum(energy)
    if cumulative[-1]<=0:return None
    a,b=np.searchsorted(cumulative,cumulative[-1]*np.array([.01,.99]))
    y=y[a:b+1]
    if len(y)<rate*.001 or len(y)>rate:return None
    duration=max(.004,len(y)/rate)
    energy=energy[a:b+1]
    decay=float(energy[len(y)//2:].sum()/energy.sum())
    if not custom:
        # A snap's energy is front-loaded. Reject sustained fricatives and
        # longer claps before the spectral test, even on a quiet microphone.
        if (duration>.085 or decay>.36 or
                energy[:round(rate*.024)].sum()<.83*energy.sum()):return None
    # Split power between adjacent frequency centers. This works at native
    # sample rates, including a change of input device between sessions.
    n=max(len(y),round(rate*.04))
    power=np.abs(np.fft.rfft(y,n))**2
    freq=np.fft.rfftfreq(n,1/rate)
    power=power[freq<=8000]
    if not power.sum():return None
    pos=np.interp(freq[:len(power)],_CENTERS,np.arange(len(_CENTERS)))
    i=pos.astype(int)
    bands=np.bincount(i,power*(1-(pos-i)),minlength=12)
    bands+=np.bincount(np.minimum(11,i+1),power*(pos-i),minlength=12)
    bands/=bands.sum()
    if not custom:
        # Snaps are short, bright and diffuse. Reject pitched ringing,
        # bass-heavy knocks, voiced speech and long noise bursts.
        # A keyboard can have a bright attack but a strong tonal resonance
        # between two band centers. Check sliding 300 Hz bands directly.
        width=max(1,round(300*n/rate))
        total=np.concatenate(([0.],np.cumsum(power)))
        narrow=(total[width:]-total[:-width])/total[-1]
        # Speech-band input can concentrate most of the snap near 2-3 kHz.
        if (peak<_MIN_SNAP or bands.max()>.63 or bands[:4].sum()>.30
                or bands[8:].sum()<.22 or narrow.max()>.65
                or narrow[:round(1830*n/rate)].max()>.39):
            return None
    return dict(version=1,mode='custom' if custom else 'snap',bands=bands.tolist(),
                level=float(peak),duration=duration,decay=decay)


def _matches(a,b):
    custom=a['mode']=='custom'
    distance=np.linalg.norm(np.sqrt(a['bands'])-np.sqrt(b['bands']))
    scale=4 if custom else 8
    return (distance<(.30 if custom else .45) and
            1/scale<=a['level']/b['level']<=scale and
            abs(a['decay']-b['decay'])<(.17 if custom else .23) and
            abs(math.log(a['duration']/b['duration']))<(.58 if custom else 1.05))


class SnapDetector:
    def __init__(self,profile=None):
        self.profile=_valid(profile)
        self.reset()

    def _clear(self):
        self._rate=None
        self._tail=np.empty(0,np.float32)
        self._frames=[]
        self._previous=None
        self._ambient=deque(maxlen=16)
        self._peak=0.
        self._noise=.0007
        self._quiet=self._hold=0

    def discard_sample(self):
        if self._rate is not None:self._clear()

    def reset(self):
        self.calibrating=False
        self.custom=bool(self.profile and self.profile['mode']=='custom')
        self._examples=[]
        self._clear()

    def calibrate(self,custom=False):
        self.profile=None
        self.reset()
        self.custom=bool(custom)
        self.calibrating=True

    def _accept(self,sample):
        if self.calibrating:
            if not all(_matches(ex,sample) for ex in self._examples):
                if self.custom:return None
                # A stray first click must not veto every subsequent snap.
                # Keep only compatible examples. Three are still required.
                self._examples=[ex for ex in self._examples if _matches(ex,sample)]
            self._examples.append(sample)
            count=len(self._examples)
            if count==3:
                self.profile=dict(sample)
                for key in ('bands','level','duration','decay'):
                    self.profile[key]=np.mean([ex[key] for ex in self._examples],axis=0).tolist()
                self._examples.clear()
                self.calibrating=False
            return SnapEvent(progress=count)
        if self.profile and _matches(self.profile,sample):
            return SnapEvent(triggered=True)

    def feed(self,samples,rate):
        if not self.calibrating and self.profile is None:return None
        x=np.asarray(samples,dtype=np.float32)
        if (x.ndim!=1 or not 16000<=rate<=192000 or not np.isfinite(x).all()
                or (len(x) and np.max(np.abs(x))>1)):
            self._clear()
            return None
        if self._rate!=rate:
            self._clear()
            self._rate=rate
        size=round(rate*.008)
        data=np.concatenate((self._tail,x))
        end=len(data)//size*size
        self._tail=data[end:].copy()
        result=None
        for frame in data[:end].reshape(-1,size):
            level=float(np.sqrt(np.mean(frame*frame)))
            if not self.custom:
                # A processed mic can turn up the whole room at once. A
                # sustained floor above onset would otherwise keep one
                # unfinished sample open for the entire calibration.
                self._ambient.append(level)
                if len(self._ambient)==self._ambient.maxlen:
                    self._noise=max(self._noise,min(self._ambient))
            onset=max(.004,6*self._noise) if self.custom else max(_MIN_SNAP,2.2*self._noise)
            if self._hold:
                self._hold-=1
                if level<self._noise:self._noise=.92*self._noise+.08*level
                if not self._hold and level>(.004 if self.custom else onset):self._hold=10
                continue
            if not self._frames and level<onset:
                # Do not learn a rising whistle as the ambient noise floor.
                if self.custom:alpha=.004 if level>self._noise else .08
                else:alpha=.04 if level>self._noise else .16
                self._noise+=alpha*(level-self._noise)
                if not self.custom:self._previous=frame.copy()
                continue
            if self._previous is not None:
                self._frames.append(self._previous)
                self._previous=None
            self._frames.append(frame.copy())
            self._peak=max(level,self._peak)
            floor=max(.002,3*self._noise) if self.custom else max(.00032,1.65*self._noise)
            self._quiet=self._quiet+1 if level<max(floor,self._peak*.08) else 0
            if self._quiet<10 and len(self._frames)<136:continue
            sample=None
            if self._quiet>=10:
                sample=_features(np.concatenate(self._frames[:-10]),rate,self._peak,
                                 self.custom,self._noise)
            self._frames.clear()
            self._peak=self._quiet=0
            self._hold=12
            if sample:
                event=self._accept(sample)
                if event:
                    self._hold=38
                    result=event
        return result
