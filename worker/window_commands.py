"""Parse direct speech only. Never use a provider's suggestion as a voice command."""
import re

# This specific refusal happens before any launch, activation or input.
ACCESS_REQUIRED = 'Allow Moot in System Settings → Privacy & Security → Accessibility, then try again.'

_PREFIX = re.compile(
    r"^(?:(?:(?:hey )?moot|please|can you|could you|would you|will you|"
    r"would you mind|i want you to|i need you to|go ahead and|now|and then|and|then)[, ]+)+", re.I)
_ACK = re.compile(r"^(?:ok(?:ay)?|all ?right|alright)[ ,.!]+", re.I)
_LITERAL = re.compile(r'^(?:type |(?:save|write|create) (?:a |my )?(?:text )?draft )', re.I)
_APP_NAME = re.compile(r"[\w][\w .&+’'#()\-]{0,79}")
_CLAUSE = re.compile(
    r"\b(?:and|then|also|but|except|instead|not|never|don['’]t|unless|if|when|after|before|or)\b|[.!?]\s", re.I)
_WINDOW = re.compile(
    r'(minimi[sz]e|hide|restore|unminimi[sz]e|bring back|bring up|pull up|bring|open up|open|launch|switch to|show|focus)'
    r'(?: +(.+))?', re.I)
_CHATGPT = r'chat[ .-]*g[ .-]*p[ .-]*t'
_CORRECTION = re.compile(r'^(?:actually|(?:no[, ]+)?i meant)[, ]+(?:please )?(.+)$', re.I)


def spoken_correction(text):
    """Only unwrap a direct, named window request from final speech."""
    match = _CORRECTION.fullmatch(text)
    if not match or '?' in text or _CLAUSE.search(text):
        return text
    request = match[1].rstrip(' .!')
    command = window_command(request)
    if command and named_app(command[1]):
        return request
    return text


def missing_app(text):
    verb = request_text(text).casefold().replace('minimise', 'minimize')
    if verb in ('hide','minimize','restore','open','launch','show','focus','switch to'):
        return 'open' if verb == 'launch' else verb


def app_reply(verb, text):
    """Require the whole reply to survive parsing as the same named target."""
    name = text.rstrip(' .!')
    if (len(name.split()) <= 4 and named_app(name)
            and window_command(request_text(verb+' '+name)) == (verb, name)):
        return name


def named_app(name):
    """Only expand new conversational forms for one explicit, ordinary app name."""
    from steps import _sensitive
    return (name and _APP_NAME.fullmatch(name) and not _sensitive(name) and not _CLAUSE.search(name)
            and not re.search(
                r'^(?:app|application|current|active|the|my|a|(?:all |visible |selected )?(?:text|contents?|words|icons|changes|time))$|'
                r'\b(?:it|this|that|me|windows?|apps|'
                r'where|what|when|how|why|which|screen|display|desktop|cursor|'
                r'button|field|tab|switch|checkbox|control|link|menu|sequence|'
                r'click|tap|press|type|scroll|drag|launch|hide|minimi[sz]e|show|open|focus|restore)\b', name, re.I))


def request_text(text):
    """Strip spoken politeness without altering text to type or send to chat."""
    # A standalone time reference is a request for a fresh observation.
    if re.fullmatch(r'(?:what about (?:right )?|and )?now[ .?!]*',text.strip(),re.I):
        return 'what about now'
    value = _PREFIX.sub('', text.strip())
    if _LITERAL.match(value):
        return value
    value = value.rstrip(' .?!')
    value = re.sub(r'(?:,? (?:please|for me|right now|now))+$', '', value, flags=re.I)
    # Conversational lead-ins are common in dictation. Limit normalization
    # to a single app request. Don't turn agreement into confirmation.
    if match := _ACK.match(value):
        rest = value[match.end():]
        candidate = _PREFIX.sub('',rest)
        command = window_command(candidate)
        if command and named_app(command[1]) and not _CLAUSE.search(rest):
            value = candidate
    # Whisper sometimes joins the verb to the app name.
    return re.sub(r'^open(?=' + _CHATGPT + r'\b)', 'open ', value, flags=re.I)


def app_name(target):
    target = re.sub(r" on (?:(?:my |the )?(?:screen|desktop|display)|(?:this|my|the) (?:mac|macbook|computer))$", '', target, flags=re.I)
    target = re.sub(r" (?:that(?: is|[’']s)|which is|(?:that |which )?i have) (?:currently )?open$", '', target, flags=re.I)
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
    if verb == 'bring' and re.search(r' to (?:the )?front$', target, re.I):
        verb = 'bring up'
        target = re.sub(r' to (?:the )?front$', '', target, flags=re.I)
    if verb == 'show' and re.search(r' to me$', target, re.I):
        verb, target = 'bring up', target[:-6]
    if verb in ('launch','open up','bring up','pull up') or (verb == 'show' and re.match(r'me(?: |$)', target, re.I)):
        name = app_name(target[3:] if verb == 'show' else target)
        if named_app(name):
            return ('open' if verb in ('launch','open up') else 'show'), name
        return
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
    name = app_name(target)
    if _APP_NAME.fullmatch(name):
        return verb, name


# Spoken punctuation and polite lead-ins are common. Keep the entire
# utterance anchored, including the one named app and any trailing context.
_SETTINGS_CLOSE = re.compile(
    r"(?:(?:i request (?:the|this) action directly[., ]+)?"
    r"(?:i (?:ask|am asking|would like) you to|i['’]m asking you to)[, ]+)?"
    r"(?:please )?close[,. ]+(?:the |my )?(?:open )?system[., ]+settings"
    r"(?: (?:app|application|window))?"
    r"(?: (?:(?:that|which) (?:is|was)|that['’]s|(?:that |which )?i have) (?:currently )?open)?"
    r"(?: (?:on|to|in) (?:my |this |the )?(?:mac|macbook|screen|desktop|display|computer))?",
    re.I)


def incomplete_close(text):
    return bool(re.fullmatch(r'close(?: (?:the|my|a|(?:the )?system))?',text,re.I))


def names_settings_close(text):
    return bool(_SETTINGS_CLOSE.fullmatch(text))


def requested_window_change(text):
    """Keep both halves of a spoken screen question plus a window request.

    Accept one named window and an explicit follow-up referring to it. Never
    turn a question alone, a truncated action or a quoted instruction into a
    close. Closing always needs fresh authorization in the assistant.
    """
    if not text.isprintable() or len(text) > 240:
        return
    name = r"[\w][\w &+’'#\-]{0,64}"
    if names_settings_close(text):
        return 'close', 'System Settings'
    combined = re.fullmatch(
        r"(?:do (?:you see|i have)|is) (?:the )?(" + name + r") (?:currently )?open"
        r"(?: on (?:my |the )?(?:screen|display|desktop))?[.?!, ]+"
        r"(?:(?:and|then|if so|can you|could you|would you|please)[, ]+)*"
        r"(close|minimi[sz]e|hide) (?:it|that|(?:the|that|this) (?:app|window))",
        text, re.I)
    if combined:
        target = app_name(combined[1])
        if not target or re.search(r'\b(?:and|or|then|not|if|except)\b', target, re.I):
            return
        return combined[2].lower().replace('minimise', 'minimize'), target
    direct = re.fullmatch(r'close (' + name + r')', text, re.I)
    if not direct:
        return
    value = direct[1]
    if re.fullmatch(r'it|that|that one|that (?:app|window)',value,re.I):
        return 'close', None
    if re.fullmatch(r'this|(?:(?:the|this|my) )?(?:(?:active|current|focused) )?window',value,re.I):
        return 'close', ''
    if not re.search(r'\b(?:all|every|other|and|or|then|not|if|except|tab|tabs|windows)\b',value,re.I):
        target = app_name(value)
        if target:
            return 'close', target


def app_request_feedback(text):
    """Handle non-commands locally so a provider can't turn a report into a click."""
    if _LITERAL.match(text) or re.match(r'^(?:draft|say|note|use|run|write|save|create)\b', text, re.I):
        return
    if not re.search(r'\b(?:open|show|launch|focus|switch to|hide|restore|bring|pull up|(?:un)?minimi[sz]e|'
                     r'close|click|press|tap|confirm|approve|send|pay)\b', text, re.I):
        return
    # A direct, single app request has already lost its acknowledgment.
    ack = _ACK.match(text)
    rest = _PREFIX.sub('', text[ack.end():]) if ack else text
    if re.match(r"""^(?:["'“‘]|(?:i )?(?:do not|did not|don['’]?t|didn['’]?t|never|not|quote)\b)""", rest, re.I):
        return 'I haven’t taken any action.'
    if not re.search(r'\b(?:said|(?:asked|told)(?: you)?(?: not)? to|(?:when|if|did) i say)\b', text, re.I):
        if ack:
            return 'Please say one command directly and name its target.'
        return
    complaint = re.search(
        r'\bi (?:said|asked you to|told you to)[, :]+["“]?(open|show|launch|switch to) '
        r"""([\w][\w .&+'’#()\-]{0,62}?)[,.”" ]+(?:and|but) you (?:said|told|asked)\b""", text, re.I)
    if (complaint and named_app(complaint[2])
            and re.search(r'\bwindows?\b', text[complaint.end():], re.I)):
        return f'Sorry, I misunderstood. You asked me to {complaint[1].lower()} {complaint[2]}. No window choice needed.'
    return 'I haven’t taken any action.'
