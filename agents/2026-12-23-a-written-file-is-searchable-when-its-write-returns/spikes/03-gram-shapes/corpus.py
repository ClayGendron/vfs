"""Real files for the gram spikes: every distinct UTF-8 text file tracked by the checkouts beside this one.

`load()` returns `(names, bodies, grams)`, shuffled by a fixed seed; `grams` holds each body's distinct
folded trigrams, ascending, taken from vfs's own builder. The result is cached in the scratch directory.
A body over 1 MB, one holding NUL, and one over vfs's 20,000-gram cap are left out, as vfs leaves the last two out of its index.
"""

from __future__ import annotations

import pickle
import random
import subprocess
import sys
from array import array
from itertools import accumulate
from pathlib import Path

from vfs.models.postings import postings_builder

SCRATCH = Path("/tmp/claude-0/s/006390282487/scratchpad/03")
HOME = Path("/home/user")
LANE = 120
KEPT = 27_000
NEEDLE = "quokkaLedgerRow"
"""A literal no real file holds, planted in three files: the file just uploaded, looked for by name."""
NEEDLE_AT = (7, 50, 90)
MAX_BODY = 1_000_000
MAX_DISTINCT_GRAMS = 20_000


def all_grams(bodies: list[str]) -> list[array]:
    """Each body's distinct folded trigram keys, ascending, through the real builder, `LANE` bodies at a time.

    One builder allocates a table of 64 MB whatever it is fed, so a builder a body would cost tens of
    milliseconds. Under 128 ids every count and every delta is a one-byte varint, so a blob reads as its bytes.
    """
    out: list[array] = []
    for start in range(0, len(bodies), LANE):
        lane = bodies[start : start + LANE]
        builder = postings_builder()
        builder.add_raw_docs(list(enumerate(lane, 1)))
        held = [array("I") for _ in lane]
        add = [None, *(one.append for one in held)]
        while (batch := builder.next_batch(1 << 24)) is not None:
            for key, blob, _count in batch:
                for doc in accumulate(blob[1:]):
                    add[doc](key)
        out.extend(held)
    return out


def read_all(seed: int = 3) -> tuple[list[str], list[str], dict[str, int]]:
    names, bodies, seen = [], [], set()
    skipped = {"too_large": 0, "binary": 0, "duplicate_or_empty": 0}
    for repo in sorted(p for p in HOME.iterdir() if (p / ".git").exists()):
        listed = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True, check=True, timeout=60).stdout
        for name in listed.decode().split("\0"):
            path = repo / name
            if not name or not path.is_file() or path.is_symlink():
                continue
            if path.stat().st_size > MAX_BODY:
                skipped["too_large"] += 1
                continue
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = "\0"
            if "\0" in text:
                skipped["binary"] += 1
                continue
            if not raw or raw in seen:
                skipped["duplicate_or_empty"] += 1
                continue
            seen.add(raw)
            names.append(f"{repo.name}/{name}")
            bodies.append(text)
    order = list(range(len(names)))
    random.Random(seed).shuffle(order)
    return [names[i] for i in order], [bodies[i] for i in order], skipped


def load() -> tuple[list[str], list[str], list[array]]:
    cache = SCRATCH / "corpus.pickle"
    if cache.exists():
        with cache.open("rb") as handle:
            return pickle.load(handle)
    names, bodies, _ = read_all()
    names, bodies = names[:KEPT], bodies[:KEPT]
    for at in NEEDLE_AT:
        bodies[at] += f"\n{NEEDLE}\n"
    grams = all_grams(bodies)
    keep = [i for i, g in enumerate(grams) if len(g) <= MAX_DISTINCT_GRAMS]
    out = [names[i] for i in keep], [bodies[i] for i in keep], [grams[i] for i in keep]
    with cache.open("wb") as handle:
        pickle.dump(out, handle, protocol=5)
    return out


if __name__ == "__main__":
    print(len(load()[0]), "files", file=sys.stderr)
