"""Read text from stdin and render one reply with the optional Woof adapter."""
import argparse
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("voice", choices=["juno", "mira"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    text = sys.stdin.read().strip()
    if not text:
        parser.error("Expected text on standard input.")

    os.umask(0o077)
    for variable in ("OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ[variable] = "1"
    sys.path.insert(0, str(Path(__file__).resolve().parent / "woof"))
    from underdog_woof import Woof

    speaker = Woof(voice=args.voice)
    speaker.save(str(args.output), speaker(text, seed=0))


if __name__ == "__main__":
    main()
