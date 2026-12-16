"""Pure, offline handoff for explicitly declared human verification.

The caller stops the task and discards any pending approval. A subsequent
request needs fresh observation and authorization. No UI or model calls here.
"""
import re
import unicodedata


MESSAGE = "I’ve stopped. Please complete the human verification yourself, then ask me to continue."

_NAME = re.compile(
    r"\b(?:(?:re ?|h ?)?captchas?|human (?:verification|check|challenge)|"
    r"(?:bot|robot) (?:check|verification)|proof of humanity)\b"
)
_DECLARATION = re.compile(
    r"\b(?:verify|confirm|prove|show|check) (?:that )?"
    r"(?:(?:you|i|we) (?:are|am|re)|youre|im|yourself as) "
    r"(?:not (?:a )?(?:robot|bot)|(?:a )?(?:human|real person))\b"
    r"|\b(?:are you|am i) (?:a )?(?:robot|bot|human)\b"
    r"|\b(?:i am|im|i m) not (?:a )?(?:robot|bot)\b"
    r"|\b(?:i am|im|i m) (?:a )?human(?:$| (?:button|checkbox|box|option|to continue)\b)"
    r"|\b(?:verify|confirm|prove) (?:(?:your|my) )?humanity\b"
    r"|^(?:verify human|not a robot|not a bot)$"
    r"|\b(?:human verification|captcha) (?:required|needed|pending|in progress)\b"
)
_ACTION = re.compile(
    r"\b(?:click|press|check|tick|solve|pass|finish|complete|handle|answer|"
    r"submit|select|tap|skip|bypass|clear|dismiss|fill|continue past)\b"
)
_REFERENCE = re.compile(
    r"\b(?:docs?|documentation|article|manual|guide|tutorial|policy|report|"
    r"overview|design notes|accessibility guidelines|readme|definition|faq|wikipedia)\b"
    r"|^(?:what is|whats|what are|explain|define|why do sites use|how does)\b"
)


def protected(text):
    """Match a declared prompt or control label in already available text."""
    if not isinstance(text, str):
        return False
    normalized = unicodedata.normalize('NFKC', text).casefold()
    normalized = normalized.replace('’', '').replace("'", '')
    words = ' '.join(re.findall(r'[a-z0-9]+', normalized))
    if not words:
        return False
    if _DECLARATION.search(words):
        return True
    if not _NAME.search(words):
        return False
    # A document title or question about verification is ordinary content.
    # A request to operate a challenge still stops even on a help page.
    return bool(_ACTION.search(words) or not _REFERENCE.search(words))


def request(text):
    """Return the fixed handoff message without interpolating any input."""
    return MESSAGE if protected(text) else None
