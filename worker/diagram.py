"""Local annotations. The entire suffix is display text, never a second command."""
import re


_PREFIX = re.compile(
    r'^(?:(?:draw|make|show|create) (?:me )?(?:a )?(?:flow ?chart|diagram)\b'
    r'|(?:add (?:a )?)?label here\b)', re.I)
_SEPARATOR = re.compile(r'\s*(?:->|→)\s*|,?\s+(?:to|(?:and )?then)\s+', re.I)


def command(text):
    prefix = _PREFIX.match(text)
    if not prefix:
        return None
    label = prefix[0].lower().endswith('label here')
    body = text[prefix.end():].lstrip(' ,:').strip()
    if not body or not body.isprintable() or len(body) > 300:
        return dict(answer='Say “Label here” and a short label.' if label
                    else 'Try “Draw a diagram Draft to Review to Publish”.')
    if label:
        value = re.sub(r'^(?:saying|that says)\s+', '', body, flags=re.I)
        if len(value) > 56:
            return dict(answer='Use a shorter label, up to 56 characters.')
        return dict(answer='Label added.', overlay=dict(kind='label', text=value))
    body = re.sub(r'^(?:from|of)\s+', '', body, flags=re.I)
    nodes = [node.strip(' ,') for node in _SEPARATOR.split(body)]
    if not 2 <= len(nodes) <= 6 or any(not 1 <= len(node) <= 32 for node in nodes):
        return dict(answer='Use two to six short labels separated by “to”.')
    return dict(answer='Diagram added.', overlay=dict(kind='diagram', text=' → '.join(nodes)))
