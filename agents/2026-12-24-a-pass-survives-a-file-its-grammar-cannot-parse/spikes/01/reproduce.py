"""The reported facts and the two aborts read out of the scanners, each in its own child. ``reproduce.py PROBE [options]``."""

from __future__ import annotations

import json
import sys

from child import GIB, parse
from hostile import REPORTED, TARGETED

if __name__ == "__main__":
    probe, *options = sys.argv[1:]
    for name, (grammar, body) in {**TARGETED, **REPORTED}.items():
        print(name, json.dumps(parse(probe, grammar, body, *options, memory=6 * GIB, deadline=90)), flush=True)
