"""Local speech navigation. No device access, execution or chat history."""
import re

_HELP = {
    'general': 'Try “Show numbers”, “Describe my screen” or “Stop listening”. Ask about controls, screens, tasks, triggers or voices.',
    'controls': 'Ask “What can I click?” or say “Show numbers”, then “Click number two”. Use “Next numbers” or “Hide numbers”. Say “Stop” to interrupt.',
    'screens': 'Try “Identify the focused app”, “Describe my screen”, then “What about now?”',
    'tasks': 'Try “Queue task scroll down”, “List tasks” or “Start next task”. Review each task before confirming.',
    'triggers': 'Try “When I clap, scroll down”. Say “Show trigger status” or “Stop camera”.',
    'voices': 'In Settings, choose a Woof Low voice for slower speech or Bright for faster speech, if installed. Say “Preview voice” to listen.',
    'typing': 'Say “Switch to typing” for the keyboard. For dictation, focus a text field and say “Type” followed by your words.',
}
_TOPICS = {'control':'controls','screen':'screens','numbers':'controls','navigation':'controls',
           'apps':'screens','task':'tasks','voice':'voices','trigger':'triggers','gestures':'triggers',
           'dictation':'typing','keyboard':'typing'}
_SMALL = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
_TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()


def _clean(text):
    phrase=' '.join(text.casefold().replace('’',"'").strip(' .?!').split())
    return re.sub(r'^(?:moot[, ]+|please |can you |could you )+', '', phrase).removesuffix(' please')


def _category(text):
    s=_clean(text)
    if s in ('what can i say','what else can i say','help with voice commands','voice command help',
             'show voice commands','list voice commands','help me use moot','voice help','help'):
        return 'general'
    topic=re.sub(r'^(?:help (?:with|for)|what about|tell me about|how about|show me) ', '', s)
    topic=topic.removesuffix(' commands')
    return _TOPICS.get(topic,topic if topic in _HELP else None)


def _number(word):
    if re.fullmatch('[1-9][0-9]?',word):return int(word)
    if word in _SMALL:return _SMALL.index(word)
    parts=word.replace('-',' ').split()
    if parts and parts[0] in _TENS:
        tens=(_TENS.index(parts[0])+2)*10
        if len(parts)==1:return tens
        if len(parts)==2 and parts[1] in _SMALL[1:10]:return tens+_SMALL.index(parts[1])


def parse(text, *, category=None, last=None, numbered=False):
    """last must be an approved short local answer. Never pass a provider or screen transcript."""
    if not isinstance(text,str) or len(text)>500 or not text.isprintable():return
    s=_clean(text)
    if s in ('stop camera','stop the camera','turn off camera','turn off the camera','turn camera off','pause camera'):
        return 'pauseTrigger',None
    if s in ('show trigger status','trigger status','check trigger status','what is my trigger'):
        return 'triggerStatus',None
    if re.fullmatch(r'(?:mute (?:the |my )?(?:mic|microphone)|stop listening|go quiet|turn off (?:the |my )?(?:mic|microphone))',s):
        return 'mute',None
    if s in ('switch to typing','type instead','show keyboard','switch to keyboard','use the keyboard'):
        return 'typing',None
    preview=re.fullmatch(r'(?:preview|test|sample|play)(?: the| my)? (?:voice|current voice|voice preview|(?:(?:the |woof )?voice )?((?:juno|mira)(?: low| bright)?)(?: voice)?)',s)
    if preview:return 'preview',preview[1]
    if s in ('repeat that','say that again','repeat your answer','repeat the last answer','repeat that again'):
        if (isinstance(last,str) and last.strip() and len(last)<=220 and last.isprintable()
                and not re.search(r'@|https?://|\d{4}|\b(?:password|passcode|secret|private|token|confirm|review)\b',last,re.I)):
            return 'repeat',last
        return 'repeat','No recent short local answer to repeat.'
    if re.fullmatch(r'(?:read|speak|talk)(?: a little)? (?:slower|faster|more slowly)',s):
        return 'help',_HELP['voices']
    if re.fullmatch(r"(?:what can i (?:click|press|tap|select)|what (?:buttons|controls) (?:are (?:there|available|visible)|can i use)|(?:list|read|name|describe|show)(?: me)?(?: the)?(?: visible| available)? (?:buttons|controls))(?: here| on (?:my |the )?screen| in this window)?",s):
        return 'numbers','discover'
    if match:=re.fullmatch(r"(?:what(?: is|'s)|describe|read) (?:number |# ?)(.+)",s):
        number=_number(match[1])
        if number:return 'describe',number
    if re.fullmatch(r'(?:show|display|label|turn on)(?: me)?(?: the| all)? (?:numbers|numbered controls|control numbers|number labels)',s):
        return 'numbers','show'
    if re.fullmatch(r'(?:hide|clear|remove|dismiss|turn off)(?: the)? (?:numbers|number labels|control numbers)',s):
        return 'numbers','hide'
    if s in ('next numbers','more numbers','show more numbers','next set of numbers','next group of numbers'):
        return 'numbers','next'
    if numbered:
        value=_number(s.removeprefix('number '))
        if value:return 'number',value
    match=re.fullmatch(r'(?:click|tap|press|choose|select|activate)(?: on)?(?: the)? (?:(number |# ?)(.+)|(.+))',s)
    if match and (match[1] or numbered):
        value=_number(match[2] or match[3])
        if value:return 'number',value
        if match[1] or re.match(r'(?:\d+|'+ '|'.join(_SMALL+_TENS) +r')\b',match[3]):
            return 'help','Say one visible number, such as “Click number two”.'
    topic=_category(s)
    if topic and (topic=='general' or category in _HELP or s.startswith(('help with ','help for '))):
        return 'help',_HELP[topic]
    if category in _HELP and s in ('tell me more','more examples','more help'):
        return 'help',_HELP[category]


category=_category
