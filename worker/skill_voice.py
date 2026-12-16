"""Session-scoped skill discovery. A manual is reference material, never executable."""
from dataclasses import dataclass
import re
import time

import skill_catalog as catalog

_SOURCE = r'(?:skills?\s*(?:dot|\.)?\s*s\s*h|skill\s*boy|local|installed)'
_TOPIC = r'[\w .+#-]{1,80}'
_ORDINAL = {'first':0,'one':0,'1':0,'second':1,'two':1,'2':1,
            'third':2,'three':2,'3':2,'fourth':3,'four':3,'4':3}
# Public topic words only for implicit lookup. Never forward a dictated prompt,
# a filename, screen content or a model-generated query to a skill directory.
_TOPICS = {
    'presentation':'presentations', 'slide deck':'presentations', 'pitch deck':'presentations',
    'spreadsheet':'xlsx', 'excel workbook':'xlsx', 'pdf':'pdf', 'word document':'docx',
    'website':'frontend design', 'landing page':'frontend design',
    'react component':'react', 'app icon':'app icon', 'logo':'logo design',
    'design system':'design system', 'résumé':'resume', 'resume':'resume',
}


@dataclass(frozen=True)
class SkillRequest:
    skill: catalog.Skill
    task: str
    provider: str

    @property
    def label(self):
        s = self.skill
        return f'Use {s.name} from {s.source} with {self.provider}\n{s.repo}\n{self.task}'

    async def manual(self):
        try:
            guide = await catalog.load(self.skill)
        except (ValueError,OSError):
            return None
        return guide[:24000]


def _source(value):
    if not value:return 'all'
    word = value.lower().replace(' ','')
    if word in ('local','installed'):return 'local'
    return 'skillboy' if word=='skillboy' else 'skills.sh'


def _topic(name):
    clean = ' '.join(name.split()).strip(' .')
    if re.fullmatch(r'p[ .]*d[ .]*f',clean,re.I):return 'pdf'
    return clean


class SkillSession:
    def __init__(self):
        self.clear()

    def clear(self):
        self.matches = []
        self.time = 0
        self.task = ''

    def choose(self,index,task,provider):
        if time.monotonic()-self.time>120 or index>=len(self.matches):
            return 'Find the skill again first.'
        skill = self.matches[index]
        if not task:
            return f'{skill.name} from {skill.repo}. What should I use it for?'
        if provider=='Local':
            return 'Choose a chat provider in Settings to apply a skill.'
        return SkillRequest(skill,task,provider)

    async def propose(self,text,provider):
        s = text.strip().rstrip('.!?')
        if re.fullmatch(r'(?:list|show|what are)(?: available| my)? skills',s,re.I):
            return 'Say “Find skills for spreadsheets” or “Use the PDF skill to explain forms.”'
        choose = re.fullmatch(r'(?:use|apply|try) (?:the )?(?:skill )?'
            r'(first|second|third|fourth|one|two|three|four|[1-4])(?: one| skill)?(?: to (.+))?',s,re.I)
        if choose and self.matches:
            return self.choose(_ORDINAL[choose[1].lower()],choose[2] or self.task,provider)
        find = re.fullmatch(rf'(?:search|find|look up|list|show)(?: me)?(?: for)?(?: a)?'
            rf'(?: ({_SOURCE}))? skills?(?: for| about| called| named| on)? (.+)',s,re.I)
        source_search = re.fullmatch(rf'(?:search|check|browse|find on) ({_SOURCE}) for (.+)',s,re.I)
        use = re.fullmatch(rf'(?:use|apply|run|try) (?:the )?(?:({_SOURCE}) )?({_TOPIC}?) skill'
                           rf'(?: (?:from|on) ({_SOURCE}))? to (.+)',s,re.I)
        by_name = re.fullmatch(rf'(?:use|apply|run|try) (?:the )?(?:({_SOURCE}) )?skill (?:called )?'
                               rf'({_TOPIC}?)(?: (?:from|on) ({_SOURCE}))? to (.+)',s,re.I)
        task = ''
        implicit = False
        if use or by_name:
            m = use or by_name
            source,topic,task = _source(m[3] or m[1]),m[2],m[4]
        elif find or source_search:
            m = find or source_search
            source,topic = _source(m[1]),m[2]
            suffix = re.fullmatch(rf'(.+?) (?:from|on|in) ({_SOURCE})',topic,re.I)
            if suffix:topic,source=suffix[1],_source(suffix[2])
        elif provider!='Local' and re.match(r'^(?:create|build|design|generate|make|draft) ',s,re.I):
            topic=next((value for name,value in _TOPICS.items()
                        if re.search(r'\b'+re.escape(name)+r'\b',s,re.I)),None)
            if not topic:return
            source,task,implicit='all',s,True
        else:return
        topic=_topic(topic)
        self.clear()
        if not re.fullmatch(_TOPIC,topic):
            return 'Use a short skill name or topic.'
        results=await catalog.search(topic,source)
        if not results:
            return None if implicit else 'No matching skill was available.'
        self.matches,self.time,self.task=results,time.monotonic(),task
        if task:
            return self.choose(0,task,provider)
        def describe(item):
            repeated=sum(other.name==item.name for other in results)>1
            origin=item.repo if repeated else item.source
            return f'{item.name} from {origin}'
        return '. '.join(f'{n}. {describe(item)}' for n,item in enumerate(results,1))+'.'
