"""Parse direct speech only. Never use a provider's suggestion as a voice command."""
import re


_PREFIX = re.compile(
    r"^(?:(?:(?:hey )?moot|please|can you|could you|would you|will you|"
    r"would you mind|i want you to|i need you to|go ahead and|now|and then|and|then)[, ]+)+", re.I)
_WINDOW = re.compile(
    r'(minimi[sz]e|hide|restore|unminimi[sz]e|bring back|bring|open|switch to|show|focus)'
    r'(?: +(.+))?', re.I)
_CHATGPT = r'chat[ .-]*g[ .-]*p[ .-]*t'


def request_text(text):
    """Strip spoken politeness without altering text to type or send to chat."""
    # A standalone time reference is a request for a fresh observation.
    if re.fullmatch(r'(?:what about (?:right )?|and )?now[ .?!]*',text.strip(),re.I):
        return 'what about now'
    value = _PREFIX.sub('', text.strip())
    if re.match(r'^(?:type |(?:save|write|create) (?:a |my )?(?:text )?draft )',value,re.I):
        return value
    value = value.rstrip(' .?!')
    value = re.sub(r'(?:,? (?:please|for me|right now|now))+$', '', value, flags=re.I)
    # Whisper sometimes joins the verb to the app name.
    return re.sub(r'^open(?=' + _CHATGPT + r'\b)', 'open ', value, flags=re.I)


def app_name(target):
    target = re.sub(r" on (?:my |the )?(?:screen|desktop|display)$", '', target, flags=re.I)
    target = re.sub(r" (?:that(?: is|[’']s)|which is) (?:currently )?open$", '', target, flags=re.I)
    target = re.sub(r'^(?:the |my )?(?:currently )?(?:open |running |current |active )?', '', target, flags=re.I)
    target = re.sub(r' (?:app|application|window)$', '', target, flags=re.I).strip()
    if re.fullmatch(r'(?:open)?' + _CHATGPT, target, re.I):
        return 'ChatGPT'
    return target


def app_question(text):
    """Route named app status questions locally and never launch an app."""
    match = re.fullmatch(
        r'(?:is |do i have |(?:tell me |check )(?:if |whether ))'
        r"([\w][\w .&+’'#()\-]{0,79}?) (?:is )?(?:currently )?(installed|running|open)"
        r'(?: on (?:my|this) (?:mac|macbook|computer))?', text, re.I)
    if not match:
        return
    name=app_name(match[1])
    if name and name.casefold() not in ('it','this','that','what','window','app'):
        return name,match[2].casefold()


def window_command(text):
    match = _WINDOW.fullmatch(text)
    if not match:
        return
    verb, target = match[1].lower().replace('minimise', 'minimize'), match[2] or ''
    if verb == 'bring':
        if not target.lower().endswith(' back'):
            return
        target = target[:-5]
    if verb in ('bring', 'bring back', 'unminimize', 'unminimise'):
        verb = 'restore'
    if re.fullmatch(r'(?:it|that|that one|(?:that|the same) (?:app|window|application))(?: again| back)?',target,re.I):
        if verb in ('minimize','hide','restore','show','focus','open','switch to'):
            return (verb if verb in ('hide','minimize') else 'restore'), None
        return
    if verb in ('minimize','hide') and (not target or re.fullmatch(
            r'(?:(?:the|my) )?(?:(?:current|active|focused|front|open|this) )?'
            r'(?:window|app|application)|this', target, re.I)):
        return verb, ''
    if verb == 'show' and target.lower().startswith('me '):
        return
    name = app_name(target)
    if name and re.fullmatch(r"[\w][\w .&+’'#()\-]{0,79}", name):
        return verb, name
