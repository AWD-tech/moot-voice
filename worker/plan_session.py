"""One in-memory plan. A checkpoint is evidence of progress, never authorization."""
import asyncio
import re
import time

import steps

TTL = 120
_NUMBERS = 'one two three four five six seven eight'.split()
_EDIT = re.compile(r'(?:change|replace|edit|correct) step (\w+) (?:to|with) (.+)', re.I)
_INSTEAD = re.compile(r'(?:actually[, ]+|instead[, ]+)(.+?)(?: instead)?', re.I)
_PLAN = r'(?:(?:the|my|this|that) )?(?:plan|task|sequence|steps)'


def command(text, active):
    """Recognize explicit local requests. Leave unrelated chat and media controls alone."""
    phrase = text.casefold().strip(' .?!')
    if re.fullmatch(rf'(?:pause|hold) {_PLAN}', phrase) or (active and phrase in ('pause','hold on')):
        return 'pause', None
    if re.fullmatch(rf'(?:resume|continue|review) {_PLAN}', phrase) or (active and phrase == 'resume'):
        return 'resume', None
    if re.fullmatch(rf'{_PLAN} status|(?:what is|what[’\']s) (?:the )?status of {_PLAN}|what steps (?:are left|remain)', phrase):
        return 'status', None
    edit = _EDIT.fullmatch(text)
    if edit:
        key = edit[1].casefold()
        index = _NUMBERS.index(key)+1 if key in _NUMBERS else int(key) if re.fullmatch('[1-8]',key) else 0
        return 'change', (index,edit[2])
    if active:
        match = _INSTEAD.fullmatch(text)
        if match and (steps._command(match[1]) or re.match(steps._VERB+r'\b',match[1],re.I)):
            return 'change', (None,match[1])


class Progress:
    """Accept ordered checkpoints only. A missing final fence is ambiguous."""
    def __init__(self, count):
        self.count = count
        self.started = self.verified = 0
        self.sealed = self.invalid = False

    def checkpoint(self, stage, count):
        if self.sealed or type(count) is not int or not 0 <= count <= self.count:
            self.invalid = True
        elif stage == 'started' and self.started == self.verified == count-1:
            self.started = count
        elif stage == 'verified' and count == self.started == self.verified+1:
            self.verified = count
        elif stage == 'sealed' and count == self.verified:
            self.sealed = True
        else:
            self.invalid = True

    @property
    def complete(self):
        return self.sealed and not self.invalid and self.started == self.verified


class PlanSession:
    def __init__(self):
        self.timer = None
        self.clear()

    def clear(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        self.deadline = 0
        self.remaining = ()
        self.done = self.total = 0
        self.run = None
        self.blocked = False

    def _expire(self):
        if self.timer:
            self.timer.cancel()
        self.deadline = time.monotonic()+TTL
        self.timer = asyncio.get_running_loop().call_later(TTL,self.clear)

    def review(self, actions, done=0):
        self.clear()
        self.remaining = tuple(actions)
        self.total = done+len(actions)
        self.done = done
        self._expire()

    def active(self):
        if self.deadline and self.deadline <= time.monotonic():
            self.clear()
        return bool(self.remaining)

    def begin(self, actions):
        if not self.active() or self.run or tuple(actions) != self.remaining:
            return None
        self.run = Progress(len(actions))
        self._expire()
        return self.run

    def finish(self, run):
        # A newer review or explicit Stop always wins, even over a late reply.
        if self.run is not run:
            return
        self.run = None
        self.done += run.verified
        self.blocked = not run.complete
        self.remaining = self.remaining[run.verified:] if run.complete else ()
        self._expire()

    def status(self):
        self.active()
        if self.blocked:
            return 'The last action may have run. Check it before giving a new command.'
        if not self.total:
            return 'No recent plan.'
        if self.remaining and not steps.normalize(self.remaining):
            return 'The original window reference expired. Ask to restore the named app separately.'
        return f'{self.done} of {self.total} steps verified.' + (
            ' Say “resume task” to review the rest.' if self.remaining else '')

    def revise(self, index, text):
        index = 0 if index is None else index-self.done-1
        if not 0 <= index < len(self.remaining) or len(steps._parts(text)) != 1:
            return []
        updated = list(self.remaining)
        updated[index] = text
        return steps.normalize(updated)
