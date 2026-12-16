"""Routing for first-person desktop questions. The provider gets no Mac observations."""
import re


def intent(text):
    words = ' '.join(re.findall(r'[a-z0-9]+', text.casefold().replace('’', '').replace("'", '')))
    # Never treat the contents of a command, dictation or skill as a question.
    if re.match(r'^(?:click|type|drag|scroll|hide|minimi[sz]e|open|focus|switch|use|run|write|note|save|create|find|point|draw|highlight|circle)\b', words):
        return
    if re.fullmatch(r'(?:what did you (?:just )?do|did you (?:check|verify) (?:it|that|the result|the change)|was (?:the |your )?last (?:change|action|step) verified)',words):
        return 'result'
    if re.fullmatch(r'(?:can you|are you able to|do you) (?:actually )?(?:verify|check) (?:your )?(?:actions|results|changes|outcomes)(?: on screen)?',words):
        return 'capabilities'
    if re.fullmatch(r'(?:please )?(?:verify|check|confirm|did you verify) (?:the |your )?(?:typed (?:text|words)|text (?:you |i )?(?:typed|dictated)|last change)',words):
        return 'result'
    if re.fullmatch(
        r'(?:(?:please |can you |could you |tell me |check |verify |confirm )+)?'
        r'(?:(?:if |whether )?(?:did (?:it|that|this|you|the (?:last )?(?:action|step|command)) '
        r'(?:actually |really )?(?:work|succeed|finish|go through|happen|minimi[sz]e|restore|hide|type|click|scroll)(?: it| that| the text)?(?: correctly)?'
        r'|(?:is|was) (?:it|that|the window) (?:still |now )?(?:minimi[sz]ed|restored|hidden|done|successful|verified))'
        r'|(?:verify|check|confirm)(?: the)? (?:it|that|results?|outcome|last (?:action|step|command)))', words):
        return 'result'
    if re.fullmatch(r'(?:what (?:can|cant) you do(?: on (?:my|this) mac)?|what are your (?:capabilities|limitations)|'
                    r'(?:can you |how do you |are you able to )?verify (?:your |the )?(?:actions|results|changes|outcomes))', words):
        return 'capabilities'
    if re.search(r'\b(?:screen|desktop|display|monitors?|apps?|applications?|windows?|results?|actions?)\b',words):
        if (re.search(r'\b(?:can you|cant you|you (?:can|cant|cannot|said|able|unable)|are you able|do you have|your (?:access|permissions)|why (?:cant|cannot)|do you support)\b', words)
            and re.search(r'\b(?:see|access|read|view|watch|verify|identify|control|permissions?|detect)\b',words)
            and not re.search(r'\b(?:what|which|where|focused|active|frontmost|foreground)\b', words)):
            return 'capabilities'
    if (re.search(r'\b(?:focus|focused|frontmost|foreground|active|in front|current|using|looking at)\b',words)
            and re.search(r'\b(?:app|application|window|program|whats focused|what is (?:currently )?focused|what has focus|whats in focus)\b',words)
            and re.match(r'^(?:what|whats|which|identify|name|tell|show|check|detect|look|give|read|can|could|the|focused|active|current|frontmost|foreground)\b',words)
            and not re.search(r'\b(?:read|text|contents|inside|summari[sz]e|describe|pdf|says?|title|how many|list|button|field|does|explain|how to)\b',words)):
        return 'focus'
    if re.fullmatch(r'(?:identify|name|tell me) (?:the |this )?(?:app|application|program)(?: on (?:my |the )?(?:screen|display))?', words):
        return 'focus'


def unsupported_claim(text):
    """Catch stray first-person claims even if the original wording missed routing."""
    return bool(re.search(
        r"\b(?:i|moot|we|this (?:chat|session|model))\b[^.!?\n]{0,85}\b"
        r"(?:your (?:screen|desktop|display|window)|screen (?:access|recording|text)|"
        r"(?:see|access|read|control) (?:the |your )?(?:screen|desktop|display|windows?)|"
        r"(?:verify|verified|checked) (?:the |that |your )?(?:results?|actions?|changes?|window)|"
        r"(?:clicked|typed|minimi[sz]ed|restored|opened|scrolled|submitted|deleted|sent)\b)|"
        r"\b(?:your |the )?(?:focused|frontmost|active|foreground) (?:app|application|window) is\b",
        text, re.I))
