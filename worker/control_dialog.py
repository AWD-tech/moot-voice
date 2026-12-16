"""Resolve short spoken follow-ups against one local AX reference, never provider history."""
import re

_OBJECT = r'(?:it|that|this|(?:that|this|the) (?:one|switch|checkbox|control|button))'


def mark_request(text,watching=False):
    match = re.fullmatch(
        r'(point (?:at|to|out)|show me where|where (?:is|can i find)|highlight|circle|'
        r'draw (?:a |an )?(?:circle (?:around|on)|arrow (?:to|at|pointing (?:at|to)))|show me)'
        r'\s+(?:the )?(.+?)(?: is)?', text, re.I)
    if not match:
        return
    verb, label = match[1].lower(), match[2]
    if (verb == 'show me' or (verb.startswith('where ') and not watching)) and not re.search(r'\b(button|field|tab|switch|checkbox|control|link)$', label, re.I):
        return
    if re.fullmatch(r'(?:here|there|what changed|the change|the new item)', label, re.I):
        return
    kind = 'circle' if 'circle' in verb or 'highlight' in verb else 'arrow' if 'arrow' in verb else 'point'
    return label, kind


def followup(text):
    phrase = re.sub(r'^(?:actually|instead)[, ]+', '', text.casefold())
    phrase = re.sub(r' (?:again|instead)$', '', phrase)
    if re.fullmatch(rf'(?:click|tap|press)(?: on)? {_OBJECT}', phrase):
        return 'click'
    if re.fullmatch(rf'(?:is {_OBJECT} (?:still |now )?(?:on|off|checked|enabled|disabled)|'
                    rf'what(?: is|[’\x27]s) (?:its|the switch|the checkbox) (?:current )?state)', phrase):
        return 'state'
    m = re.fullmatch(rf'(?:turn|switch) {_OBJECT} (?:back )?(on|off)', phrase)
    if m:
        return m[1]
    m = re.fullmatch(rf'(?:turn|switch) (on|off) {_OBJECT}', phrase)
    if m:
        return m[1]
    if re.fullmatch(rf'check {_OBJECT}', phrase):
        return 'state'
    m = re.fullmatch(rf'(uncheck|enable|disable) {_OBJECT}', phrase)
    if m:
        return 'on' if m[1] in ('check','enable') else 'off'
