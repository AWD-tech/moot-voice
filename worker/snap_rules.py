"""One private, local trigger. No arbitrary command strings, audio or images."""
import json
import os
from pathlib import Path
import re
import stat
import tempfile

_PATH=Path.home()/'Library/Application Support/MootVoice/snap-rule.json'
_ACTIONS={
    'minimize this window':r'minimi[sz]e(?: (?:(?:this|the|my) )?(?:(?:current|active|focused|front) )?(?:app|window)| it)?',
    'scroll up':r'scroll up(?: a little)?',
    'scroll down':r'scroll down(?: a little)?',
    'identify the focused app':r'(?:identify|name|tell me|say|read)(?: the)? (?:(?:focused|active|current|frontmost) app(?:lication)?(?: name)?|what app (?:is active|is focused|i am using))',
    'clear marks':r'(?:erase|clear|remove)(?: the| my)? (?:marks|drawings|annotations)',
}
# Keep the stored commands closed. A sound must never introduce arbitrary
# text into chat or silently substitute the front window for a named app.
_NAMED = {
    'Google Chrome':r'(?:google )?chrome(?: (?:web )?browser)?',
    'Safari':r'safari(?: (?:web )?browser)?',
    'Firefox':r'(?:mozilla )?firefox(?: (?:web )?browser)?',
    'Microsoft Edge':r'(?:microsoft )?edge(?: (?:web )?browser)?',
    'ChatGPT':r'chat ?g ?p ?t',
    'Codex':r'codex',
    'Finder':r'finder',
    'Notes':r'notes',
    'System Settings':r'system settings',
}
for _name,_alias in _NAMED.items():
    _ACTIONS['minimize '+_name]=(
        rf'minimi[sz]e (?:(?:the|my) )?(?:open )?(?:{_alias})'
        r'(?: (?:app|application|window))?(?: on (?:my|this) mac)?')
_TRIGGERS={
    'snap':('snap',r'(?:i|you hear me) snap(?: my fingers?)?|you hear (?:a |my )?(?:finger )?snap'),
    'clap':('sound',r'i clap(?: my hands)?|you hear (?:a |my )?clap'),
    'whistle':('sound',r'i whistle|you hear (?:a |my )?whistle'),
    'sound':('sound',r'(?:i make|you hear) (?:a |this |that |my )?(?:sound|noise)'),
    'wave':('motion',r'(?:i|you see me) wave(?: my hands?)?|you see (?:a |my )?(?:hand )?wave'),
    'nod':('motion',r'(?:i|you see me) nod(?: my head)?|you see (?:a |my )?(?:head )?nod'),
    'motion':('motion',r'(?:i (?:make|do)|you see) (?:a |this |that |my )?(?:gesture|motion|movement)'),
}
_SUBJECT=r'(?:(?:my|the|this) )?(?:(?:finger )?snap|clap|whistle|wave|nod|sound|gesture|motion|trigger)(?: (?:command|rule|shortcut|detection|trigger))?'
_CONTROL={
    'forget':r'(?:forget|delete|remove|clear)',
    'disable':r'(?:disable|pause|turn off|stop)',
    'enable':r'(?:enable|re[ -]?enable|resume|turn on)',
    'calibrate':r'(?:re[ -]?)?(?:calibrate|train)',
}


def parse(text):
    if not isinstance(text,str):return
    phrase=' '.join(text.casefold().replace('’',"'").strip(' .?!').split())
    phrase=re.sub(r'^(?:(?:ok(?:ay)?|(?:hey )?moot|please|can you|could you|would you|i want you to|i need you to)[, ]+)+','',phrase)
    for kind,verb in _CONTROL.items():
        if re.fullmatch(verb+' '+_SUBJECT,phrase):return kind,None
    if re.fullmatch(rf'(?:what is|what[’\']s|show|check|status of) {_SUBJECT}(?: status)?|{_SUBJECT} status|what happens when i snap(?: my fingers?)?',phrase):
        return 'status',None
    if re.fullmatch(r'(?:i (?:just )?snapped(?: my fingers?)?|why didn\'t (?:you|it) (?:work|do anything) when i snapped)',phrase):
        return 'status',None
    if re.match(r'^(?:type|draft|write|say|(?:create|save) (?:a |my )?(?:text )?draft) ',phrase):return
    # Parse the entire condition before any normal imperative, including
    # dictation that puts the condition last. Never dispatch the first clause.
    condition=r'(?:if|when(?:ever)?|every ?time|once|as soon as)'
    for trigger,(mode,pattern) in _TRIGGERS.items():
        prefix=rf'{condition} (?:{pattern})'
        subject=r'(?:finger )?snap' if trigger=='snap' else trigger
        lead=re.match(rf'^(?:{prefix}(?:$|[ ,:.]+)|(?:use|set up) (?:a |my )?{subject} to )',phrase)
        tail=re.search(rf'[ ,]+{prefix}$',phrase) if not lead else None
        if not lead and not tail:continue
        action=phrase[lead.end():] if lead else phrase[:tail.start()]
        action=re.sub(r"^(?:(?:please|then|do|can you|could you|would you|i want you to|i need you to|i'd like you to)[, ]+)+",'',action)
        action=re.sub(r'(?:,? (?:please|for me))+$','',action)
        if text.isprintable():
            for command,allowed in _ACTIONS.items():
                if re.fullmatch(allowed,action):
                    return 'set',dict(command=command,mode=mode,trigger=trigger)
        return 'invalid',None
    # Keep unsupported trigger dictation out of chat or action planning.
    if re.match(rf'{condition} (?:i (?:snap|clap|whistle|wave|nod|make|do)|you (?:hear|see))\b',phrase):
        return 'invalid',None
    if re.search(
            rf'\b(?:{condition} (?:i snap|you hear (?:me snap|a (?:finger )?snap))|(?:use|set up) (?:a |my )?(?:finger )?snap)\b',phrase):
        return 'invalid',None


def _unique(pairs):
    data=dict(pairs)
    if len(data)!=len(pairs):raise ValueError
    return data


def _action(data):
    return (isinstance(data,dict) and set(data)=={'command','mode','trigger'}
            and all(type(v) is str for v in data.values())
            and data['command'] in _ACTIONS and data['trigger'] in _TRIGGERS
            and data['mode']==_TRIGGERS[data['trigger']][0])


def _profile(mode,data):
    if mode=='motion' or not isinstance(data,dict):return None
    if data.get('mode')!=('custom' if mode=='sound' else 'snap'):return None
    from snaps import SnapDetector
    return SnapDetector(data).profile


class SnapRule:
    def __init__(self,path=None):
        self.path=Path(path) if path else _PATH
        self.command=self.mode=self.trigger=self.profile=None
        self.enabled=False
        try:
            self._check_dir()
            with os.fdopen(os.open(self.path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as stream:
                info=os.fstat(stream.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1
                        or stat.S_IMODE(info.st_mode)!=0o600 or info.st_size>4096):return
                data=json.loads(stream.read(4097),object_pairs_hook=_unique)
            if not isinstance(data,dict):return
            version=data.pop('version')
            enabled=data.pop('enabled')
            profile=data.pop('profile')
            if type(version)!=int or version!=1 or type(enabled)!=bool or not _action(data):return
            if profile is not None:
                profile=_profile(data['mode'],profile)
                if not profile:return
            self._assign(data,enabled,profile)
        except (ValueError,TypeError,KeyError,OSError,RecursionError,OverflowError):
            pass

    @property
    def ready(self):
        return bool(self.enabled and self.command and (self.profile or self.mode=='motion'))

    def _assign(self,data,enabled,profile):
        self.command=data.get('command')
        self.mode=data.get('mode')
        self.trigger=data.get('trigger')
        self.enabled=enabled
        self.profile=profile

    def _check_dir(self):
        info=self.path.parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o022:
            raise PermissionError

    def _save(self,data,enabled,profile):
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            self._check_dir()
            if self.path.is_symlink():return False
            if data:
                packet=dict(data,version=1,enabled=enabled,profile=profile)
                with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False,mode='w') as f:
                    try:
                        os.fchmod(f.fileno(),0o600)
                        json.dump(packet,f,allow_nan=False)
                        f.flush()
                        os.fsync(f.fileno())
                        os.replace(f.name,self.path)
                    finally:
                        Path(f.name).unlink(missing_ok=True)
            else:self.path.unlink(missing_ok=True)
        except (OSError,ValueError,TypeError):
            return False
        self._assign(data,enabled,profile)
        return True

    def _data(self):
        return dict(command=self.command,mode=self.mode,trigger=self.trigger)

    def save_profile(self,profile):
        if not self.command:return False
        try:valid=_profile(self.mode,profile)
        except (ValueError,TypeError,OverflowError,KeyError):return False
        return bool(valid and self._save(self._data(),self.enabled,valid))

    def apply(self,kind,value=None):
        error='I couldn’t update the local rule. Check file permissions.'
        if kind=='forget':
            return 'Trigger forgotten.' if self._save({},False,None) else error
        if kind=='set' and _action(value):
            profile=self.profile if value['trigger']==self.trigger and self.trigger not in ('sound','motion') else None
            if not self._save(value,True,profile):return error
        elif kind not in ('enable','disable','status','calibrate'):
            return 'No new rule set. Try “When I snap, minimize Google Chrome” or “When I snap, scroll down”.'
        elif not self.command:return 'No trigger saved.'
        elif kind in ('enable','disable'):
            if not self._save(self._data(),kind=='enable',self.profile):return error
        state='enabled' if self.ready else 'needs calibration' if self.enabled else 'paused'
        return f'{self.trigger.capitalize()} {state}. Action is {self.command}.'
