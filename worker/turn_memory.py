"""One short-lived turn. Never keep desktop contents, dictation or approvals."""
import re
import time
import steps
from window_commands import window_command, names_settings_close, named_app

_RETRY = {'retry', 're-try', 're try', 'try again', 'retry that', 'retry it', 'try that again',
          'try that command again', 'try the last command again', 'retry that command',
          'try it again', 'retry the last request', 'retry my last request', 'retry my last command'}
_RECALL = {'what did i ask', 'what did i just ask', 'what did i ask you', 'what did i just ask you',
           'what was the last thing i asked you', 'what was the last thing i asked',
           'what is the last thing i asked you', "what's the last thing i asked you",
           'repeat my last request', 'what did i ask last', 'what did i previously ask', 'what was my last question',
           'what was my previous request', 'what was my previous question', 'what did i ask before',
           'what was my last request', 'what was my last command', 'what did i ask you to do'}
_REPEAT = {'repeat that','say that again','repeat your answer','repeat the last answer','repeat that again'}
_PRIVATE = re.compile(r'@|https?://|\d{4}|\b(password|passcode|secret|token|pin|api key|account|private|code)\b',re.I)


class LastTurn:
    def __init__(self):
        self.clear()

    def clear(self):
        self.request = self.answer = ''
        self.sent = False
        self.stamp = 0.

    def mark_sent(self):
        # Keep the wording for recall. Once the dispatch starts, we may
        # have changed something, even if the outcome cannot be observed.
        self.sent = True

    def remember_launch(self, original, target):
        # Called only once routing has ruled out "show numbers", menu commands,
        # screen questions, and other requests that happen to start with "show".
        self.clear()
        if (original.isprintable() and len(original)<=280 and not _PRIVATE.search(original)
                and named_app(target)):
            self.request = original
            self.stamp = time.monotonic()

    def resolve(self, simple):
        if time.monotonic()-self.stamp > 300:
            self.clear()
        key = ' '.join(simple.lower().replace('’',"'").split())
        if key in _RETRY:
            if self.request and self.sent:
                return 'say', 'I already tried that action. Please name the target again.'
            if self.request:
                return 'retry', self.request
            return 'say', 'No recent request I can safely repeat. Please say it again.'
        if key in _RECALL:
            return 'say', self.request or 'No recent request I can read back.'
        if key in _REPEAT and self.answer:
            return 'say', self.answer
        return None

    def remember(self, original, simple):
        self.clear()
        if not original.isprintable() or len(original)>280 or _PRIVATE.search(original):
            return
        command = window_command(simple)
        # Only the local parser can strip "OK" from a named window request.
        # It remains sensitive for confirmations and conversational text.
        if not names_settings_close(simple) and steps._sensitive(simple if command else original):
            return
        if command:
            if command[0] not in ('minimize','hide','restore') or not command[1]:
                return
        elif not names_settings_close(simple) and not re.match(r"^(?:who|what|when|where|why|how|which|tell me|explain|describe|is|are|do you)\b",simple,re.I):
            return
        self.stamp = time.monotonic()
        self.request = original

    def remember_reply(self, answer):
        if (self.request and len(answer)<=280 and answer.isprintable()
                and not _PRIVATE.search(answer) and not steps._sensitive(answer)):
            self.answer = answer
