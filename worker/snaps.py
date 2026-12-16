"""Local, opt-in matching for short isolated sounds. No audio leaves this process."""
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class SnapEvent:
    progress: int = 0
    triggered: bool = False


_CENTERS = np.array([100,220,375,550,780,1050,1400,1900,2600,3600,5000,7000])
_FIELDS = {'version','mode','bands','level','duration','decay'}


def _valid(profile):
    if not isinstance(profile,dict) or set(profile)!=_FIELDS:return None
    if type(profile['version']) is not int or profile['version']!=1:return None
    if type(profile['mode']) is not str or profile['mode']!='custom':return None
    bands=profile['bands']
    if not isinstance(bands,list) or len(bands)!=len(_CENTERS):return None
    def within(value,lo,hi):
        return type(value) in (int,float) and lo<=value<=hi and math.isfinite(value)
    if not all(within(v,0,1) for v in bands) or abs(sum(bands)-1)>.0001:return None
    if not (within(profile['level'],.004,1) and within(profile['duration'],.004,1)
            and within(profile['decay'],0,1)):return None
    return dict(profile,bands=list(bands))


def _features(x,rate,peak):
    # Crop to the central 98% of the energy so frame boundaries and
    # reverberation do not dominate the duration or the spectrum.
    y=x.astype(np.float64)
    y-=y.mean()
    energy=y*y
    cumulative=np.cumsum(energy)
    if cumulative[-1]<=0:return None
    a,b=np.searchsorted(cumulative,cumulative[-1]*np.array([.01,.99]))
    y=y[a:b+1]
    if len(y)<rate*.001 or len(y)>rate:return None
    duration=max(.004,len(y)/rate)
    energy=energy[a:b+1]
    decay=float(energy[len(y)//2:].sum()/energy.sum())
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
    return dict(version=1,mode='custom',bands=bands.tolist(),
                level=float(peak),duration=duration,decay=decay)


def _matches(a,b):
    distance=np.linalg.norm(np.sqrt(a['bands'])-np.sqrt(b['bands']))
    return (distance<.30 and .25<=a['level']/b['level']<=4 and
            abs(a['decay']-b['decay'])<.17 and
            abs(math.log(a['duration']/b['duration']))<.58)


class SnapDetector:
    def __init__(self,profile=None):
        self.profile=_valid(profile)
        self.reset()

    def _clear(self):
        self._rate=None
        self._tail=np.empty(0,np.float32)
        self._frames=[]
        self._peak=0.
        self._noise=.0007
        self._quiet=self._hold=0

    def discard_sample(self):
        if self._rate is not None:self._clear()

    def reset(self):
        self.calibrating=False
        self._examples=[]
        self._clear()

    def calibrate(self,custom=False):
        self.profile=None
        self.reset()
        self.calibrating=custom is True

    def _accept(self,sample):
        if self.calibrating:
            if not all(_matches(ex,sample) for ex in self._examples):return None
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
            onset=max(.004,6*self._noise)
            if self._hold:
                self._hold-=1
                if level<self._noise:self._noise=.92*self._noise+.08*level
                if not self._hold and level>.004:self._hold=10
                continue
            if not self._frames and level<onset:
                # Do not learn a rising whistle as the ambient noise floor.
                alpha=.004 if level>self._noise else .08
                self._noise+=alpha*(level-self._noise)
                continue
            self._frames.append(frame.copy())
            self._peak=max(level,self._peak)
            floor=max(.002,3*self._noise)
            self._quiet=self._quiet+1 if level<max(floor,self._peak*.08) else 0
            if self._quiet<10 and len(self._frames)<136:continue
            sample=None
            if self._quiet>=10:
                sample=_features(np.concatenate(self._frames[:-10]),rate,self._peak)
            self._frames.clear()
            self._peak=self._quiet=0
            self._hold=12
            if sample:
                event=self._accept(sample)
                if event:
                    self._hold=38
                    result=event
        return result
