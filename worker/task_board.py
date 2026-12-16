"""Short-lived, local desktop tasks. Holds drafts and progress, never approvals."""
import re
from dataclasses import dataclass, field

import plan_session
import steps

LIMIT = 8
_NUMBERS = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split()
_QUEUE = re.compile(r'(?:queue|add) (?:a |another |new )?task(?:\s*[:,]\s*|\s+)(.+)', re.I)
_SELECT = re.compile(r'(start|review|resume|continue|switch to|pause|finish|cancel|stop|discard|remove) (?:the |my |this |current |active )?task(?: (?:number )?(\w+))?')


@dataclass
class Task:
    state: str
    plan: plan_session.PlanSession = field(default_factory=plan_session.PlanSession)


class TaskBoard:
    def __init__(self):
        self.tasks = {}
        self.selected = None
        self.serial = 0

    @property
    def current(self):
        return self.tasks.get(self.selected)

    @property
    def done(self):
        return self.current.plan.done if self.current else 0

    @property
    def remaining(self):
        return self.current.plan.remaining if self.current else ()

    def active(self):
        return bool(self.current and self.current.plan.active())

    def clear(self):
        for item in self.tasks.values():
            item.plan.clear()
        self.tasks.clear()
        self.selected = None

    def _prune(self):
        for number,item in list(self.tasks.items()):
            item.plan.active()  # Expire even if the event loop's timer ran late.
            if not item.plan.total:
                del self.tasks[number]
        if not self.current:self.selected = None

    def _insert(self,state):
        self._prune()
        if len(self.tasks) >= LIMIT:
            oldest = next((n for n,t in self.tasks.items() if t.state=='finished'),None)
            if oldest is None:return None
            del self.tasks[oldest]
        self.serial += 1
        self.tasks[self.serial] = Task(state)
        return self.serial

    def _pause(self):
        if self.current and self.current.state == 'active':
            self.current.state = 'paused'

    def new(self):
        number = self._insert('active')
        if not number:return False
        self._pause()
        self.selected = number
        return True

    def review(self,actions,done=0):
        self.current.plan.review(actions,done)
        self.current.state = 'active'

    def begin(self,actions):
        if self.current and self.current.state == 'active':
            return self.current.plan.begin(actions)

    def finish(self,run):
        # Stop/cancel may have removed this task or selected another one.
        item = self.current
        if item and item.plan.run is run:
            item.plan.finish(run)
            if item.plan.blocked:item.state = 'blocked'
            elif item.plan.remaining:item.state = 'paused'
            else:item.state = 'finished'

    def revise(self,index,text):
        return self.current.plan.revise(index,text) if self.active() else []

    def status(self):
        if not self.current:return 'No recent plan.'
        return self.current.plan.status()

    def _summary(self,number):
        item = self.tasks[number]
        # Say only step counts. Neither dictation nor control labels enter summaries.
        return f'Task {number} {item.state}, {item.plan.done} of {item.plan.total} verified.'

    def command(self,text):
        """Return an answer, a draft needing fresh review, or None for ordinary speech."""
        self._prune()
        phrase = text.casefold().strip(' .?!')
        queue = _QUEUE.fullmatch(text)
        if queue:
            actions = steps.normalize(steps._parts(queue[1]))
            if not actions:return 'Queue one to eight safe desktop steps. Review sensitive actions separately.'
            number = self._insert('queued')
            if not number:return 'Task board full. Cancel a task first.'
            self._pause()
            self.tasks[number].plan.review(actions)
            return f'Task {number} queued. Say “start next task” to review it.'
        if phrase in ('queue task','add task'):
            return 'Say “queue task” followed by the commands.'
        if re.fullmatch(r'(?:list|show|read|what are)(?: me)? (?:all |my |the )*(?:tasks|task board|task queue)|task board|tasks|task list|task queue|tasks status',phrase):
            return ' '.join(self._summary(n) for n in self.tasks) or 'No recent tasks.'
        if phrase in ('next task','start next task','start the next task','review next task','run next task'):
            number = next((n for n,item in self.tasks.items() if item.state=='queued'),None)
            if not number:return 'No queued tasks.'
            verb = 'start'
        elif phrase in ('pause','hold on','pause plan','hold task') and self.active():
            verb,number = 'pause',self.selected
        else:
            match = _SELECT.fullmatch(phrase)
            if not match:return None
            verb,key = match.groups()
            if key is None:number = self.selected
            elif key in _NUMBERS:number = _NUMBERS.index(key)
            elif re.fullmatch(r'[0-9]{1,8}',key):number = int(key)
            else:return 'Name the task number.'
        item = self.tasks.get(number)
        if not item:return 'No recent plan. Say “list tasks” to hear the board.'
        if verb in ('cancel','stop','remove','discard'):
            item.plan.clear()
            del self.tasks[number]
            if self.selected == number:self.selected = None
            return f'Task {number} removed.'
        if item.state in ('blocked','finished'):
            return self._summary(number)+' '+item.plan.status()
        if verb=='finish':
            return f'Task {number} still has unverified actions. Resume or cancel it.'
        if verb=='pause':
            item.state = 'paused'
            return 'Paused. '+item.plan.status()
        draft = steps.normalize(item.plan.remaining)
        if not draft:return item.plan.status()
        self._pause()
        self.selected = number
        item.state = 'paused'  # Only a successful fresh review can activate it.
        return draft
