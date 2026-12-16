"""Render one local reply with the optional Underdog Woof model or launcher."""
import argparse
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

if __name__ == '__main__':
    # The native app may be signed. Never write inside its resources.
    sys.dont_write_bytecode = True

from voice_profiles import PROFILES, process


def model_root():
    bundled = os.environ.get('MOOT_WOOF_BUNDLE')
    roots = [Path(bundled)] if bundled and Path(bundled).is_absolute() else []
    roots.append(Path(__file__).resolve().parent / 'woof')
    return next((root for root in roots if
                 (root / 'underdog_woof/__init__.py').is_file() and
                 (root / 'woof_int8.npz').is_file()), None)


def spoken_text(text):
    # Give each voice two distinct spoken syllables. The actual command, answer
    # and dictation text always keep their original spelling.
    return re.sub(r'\bre-?try\b', lambda m: 'Ree try' if m[0][0].isupper() else 'ree try',
                  text, flags=re.I)


def render(text, voice, output):
    text = spoken_text(text)
    profile = PROFILES[voice]
    model = model_root()
    cli = Path.home() / '.local/bin/woof-tts'
    # Never overwrite a finished clip with a partial rendering.
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        path = Path(directory) / 'reply.wav'
        if model is not None:
            sys.path.insert(0, str(model))
            from underdog_woof import Woof
            speaker = Woof(voice=profile.speaker)
            speaker.save(str(path), speaker(text, seed=0))
        elif cli.is_file():
            subprocess.run([str(cli), '--voice', profile.speaker, '-o', str(path)],
                           input=text.encode(), check=True, timeout=70,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            raise FileNotFoundError('Enable the optional Underdog Woof runtime.')
        process(path, profile)
        path.replace(output)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('voice', choices=PROFILES)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    text = sys.stdin.read().strip()
    if not text:
        parser.error('Expected text on standard input.')
    os.umask(0o077)
    for variable in ('OMP_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS', 'OPENBLAS_NUM_THREADS'):
        os.environ[variable] = '1'
    try:
        render(text, args.voice, args.output)
    except (OSError, EOFError, ValueError, wave.Error, ImportError, subprocess.SubprocessError):
        parser.error('Could not render audio. Check the optional Underdog Woof runtime.')


if __name__ == '__main__':
    main()
