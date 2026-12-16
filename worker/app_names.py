"""Local app discovery. Never apply these rules to buttons, typed text or paths."""
from functools import lru_cache
from pathlib import Path
import os
import re
import unicodedata

def literal(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).casefold().split()).removesuffix('.app')


_DIGITS = dict(zip('zero one two three four five six seven eight nine'.split(), '0123456789'))


def key(value):
    """Speech may split compound words and initials or omit punctuation."""
    value = unicodedata.normalize('NFKD', literal(value))
    value = re.sub(r'\b(?:zero|one|two|three|four|five|six|seven|eight|nine)\b',
                   lambda m:_DIGITS[m[0]],value)
    value = value.replace('&','and').replace('+','plus').replace('#','sharp')
    return ''.join(c for c in value if c.isalnum())


def _browser_names(labels, info):
    """Allow a spoken browser description only for declared web handlers."""
    schemes = set()
    for kind in info.get('CFBundleURLTypes') or ():
        if hasattr(kind, 'get'):
            schemes.update(str(s).casefold() for s in kind.get('CFBundleURLSchemes') or ())
    if not {'http', 'https'} <= schemes:
        return []
    aliases = []
    for label in labels:
        if not label:
            continue
        name = re.sub(r' (?:web )?browser$', '', str(label).strip(), flags=re.I)
        if literal(name) in ('', 'the', 'my', 'browser', 'web', 'web browser'):
            continue
        aliases.extend((name, name+' browser', name+' web browser'))
    return aliases


@lru_cache(maxsize=1024)
def _names(path, modified):
    import AppKit as kit
    labels = [path.stem]
    bundle = kit.NSBundle.bundleWithPath_(str(path))
    if bundle is not None:
        info = bundle.infoDictionary() or {}
        for field in ('CFBundleDisplayName','CFBundleName','CFBundleSpokenName'):
            labels.extend((bundle.objectForInfoDictionaryKey_(field),info.get(field)))
        # Preserve actual bundle names and never strip "browser" from
        # arbitrary commands or dictation. Aliases rank below visible names.
        labels.extend(_browser_names(labels, info))
        labels.append(bundle.bundleIdentifier())
        if bundle.bundleIdentifier()=='com.openai.codex':
            labels.append('Codex')
    return tuple(dict.fromkeys(str(label) for label in labels if label))


def bundle_labels(path):
    try:
        return _names(path, path.stat().st_mtime_ns)
    except (OSError,ValueError):
        return (path.stem,)


def running_labels(owner):
    labels = [str(owner.localizedName() or '')]
    url = owner.bundleURL()
    if url and url.isFileURL():
        labels.extend(bundle_labels(Path(str(url.path()))))
    return labels


def matches(name, entries, labels):
    """Prefer the visible name, then bundle aliases. Never pick the first tie."""
    wanted, spoken = literal(name), key(name)
    if not spoken:return []
    best, found = 4, []
    for entry in entries:
        for i, label in enumerate(labels(entry)):
            if key(label)!=spoken:continue
            rank = (2 if i else 0) + int(literal(label)!=wanted)
            if rank<best:
                best,found = rank,[entry]
            elif rank==best and entry not in found:
                found.append(entry)
    return found


def running(name):
    import AppKit as kit
    apps = [a for a in kit.NSWorkspace.sharedWorkspace().runningApplications()
            if a.activationPolicy()==0 and not a.isTerminated()]
    return matches(name,apps,running_labels)


def installed_paths(roots=None):
    """Scan standard application folders, pruning app contents and symlink loops."""
    if roots is None:
        roots = [Path('/Applications'), Path.home()/'Applications', Path('/System/Applications'),
                 Path('/System/Library/CoreServices/Applications'), Path('/System/Library/CoreServices/Finder.app')]
    for root in roots:
        if root.suffix.lower()=='.app' and root.is_dir():
            yield root
            continue
        for folder, subdirs, _ in os.walk(root):
            base=Path(folder)
            for item in subdirs[:]:
                child=base/item
                if item.startswith('.') or child.is_symlink():
                    subdirs.remove(item)
                elif child.suffix.lower()=='.app':
                    subdirs.remove(item)
                    yield child
                elif child.suffix.lower() in ('.bundle','.framework','.plugin','.pkg','.xpc'):
                    subdirs.remove(item)


def installed(name,roots=None):
    return matches(name,installed_paths(roots),bundle_labels)
