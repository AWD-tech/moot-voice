"""Resolve spoken sequence requests locally. Only explicit run requests return plans."""
import re

from sequences import COUNT, catalog, sequence
from window_commands import request_text


_SMALL = {word: n for n, word in enumerate(
    'zero one two three four five six seven eight nine ten eleven twelve '
    'thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split())}
_TENS = {word: n * 10 for n, word in enumerate(
    'twenty thirty forty fifty sixty seventy eighty ninety'.split(), 2)}
_DIGITS = {k: str(v) for k, v in _SMALL.items() if v < 10}
_DIGITS['oh'] = '0'


def _below_hundred(words):
    if len(words) == 1:
        word = words[0]
        return int(word) if re.fullmatch(r'[0-9]{1,2}', word) else _SMALL.get(word, _TENS.get(word))
    if len(words) == 2 and words[0] in _TENS:
        unit = _below_hundred(words[1:])
        if unit and unit < 10:
            return _TENS[words[0]] + unit


def _group(words):
    """One nonempty group of one to three places in an English cardinal."""
    if len(words) == 1 and re.fullmatch(r'[0-9]{1,3}', words[0]):
        return int(words[0])
    if len(words) > 1 and words[1] == 'hundred':
        leading = _below_hundred(words[:1])
        if not leading or leading > 9:
            return None
        if len(words) == 2:
            return leading * 100
        rest = _below_hundred(words[3:] if words[2] == 'and' else words[2:])
        return leading * 100 + rest if rest else None
    return _below_hundred(words)


def _number(value):
    if re.fullmatch(r'[0-9]{1,2}, *[0-9]{3}', value):
        return int(value.replace(',', '').replace(' ', ''))
    value = re.sub(r'(?<=thousand),|(?<=hundred),', '', value)
    value = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', value)
    words = value.split()
    digits = ''.join(_DIGITS.get(w, w) for w in words)
    if re.fullmatch(r'[0-9]{1,5}', digits):
        return int(digits)
    if 'thousand' not in words:
        return _group(words)
    i = words.index('thousand')
    thousands = _below_hundred(words[:i])
    if not thousands:
        return None
    if i + 1 == len(words):
        return thousands * 1000
    rest = _group(words[i+2:] if words[i+1] == 'and' else words[i+1:])
    return thousands * 1000 + rest if rest else None


def _terms(phrase):
    phrase = re.sub(r'\bchat[ .-]*g[ .-]*p[ .-]*t\b', 'chatgpt', phrase.casefold())
    phrase = phrase.replace('quick time', 'quicktime').replace('text edit', 'textedit')
    phrase = phrase.replace('minimise', 'minimize').replace('vs code', 'visual studio code')
    return set(re.findall(r'[a-z0-9]+', phrase)) - {'a', 'an', 'the', 'in', 'and', 'for', 'on', 'to'}


def _search(query):
    terms = _terms(query)
    if not terms:
        return 'Name an app or task.'
    matches = []
    for n, (category, command) in enumerate(catalog(), 1):
        words = _terms(category + ' ' + command)
        if all(t in words or t + 's' in words for t in terms):
            matches.append(f'{n}. {command}.')
            if len(matches) == 2:
                break
    return ' '.join(matches) or 'No matching sequences.'


def interpret(text: str) -> tuple[str, str] | None:
    """Return an answer, an explicit plan for review, or None for other requests."""
    if not re.search(r'\bsequences?\b', text, re.I):
        return None
    phrase = request_text(' '.join(text.split())).casefold().replace('’', "'")
    if re.fullmatch(r'(?:how many (?:linked )?sequences(?: (?:are there|do you have|are available))?|count sequences)', phrase):
        return 'answer', f'{COUNT:,} sequences.'
    find = re.fullmatch(r'(?:find|list|show(?: me)?|search(?: for)?) (?:linked )?sequences?(?: for| about| with)?(?: (.*))?', phrase)
    if find:
        return 'answer', _search(find[1] or '')
    match = re.fullmatch(
        r'(?:(run|start|execute|play|launch) |(?:what is|what\'s|describe|read|preview|what does) )?'
        r'(?:the )?(?:linked )?sequence\b *(?:number |# *)?(.*)', phrase)
    if not match:
        return None
    value = match[2]
    if phrase.startswith('what does ') and value.endswith(' do'):
        value = value[:-3]
    n = _number(value)
    if not n or n > COUNT:
        return 'answer', f'Choose a sequence from 1 to {COUNT:,}.'
    return ('run' if match[1] else 'answer'), sequence(n)
