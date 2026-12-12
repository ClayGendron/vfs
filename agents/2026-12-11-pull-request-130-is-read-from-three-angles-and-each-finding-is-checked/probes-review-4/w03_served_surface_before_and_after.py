"""Point 1: tools/list on every revision and both endpoints, and 23 tool answers each, at c27fc2c7 and at 98800d18.

`_surface_dump.py` is run on both trees; timestamps, vids, keys and session ids are normalised. HOLDS when the two
dumps differ only in lines the contract names: the `more: <path> after=<key>` lines a `versions` page now draws.
Run from the worktree: uv run --no-sync python <this file>      (about one minute)
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _trees import AFTER, BEFORE, extract, run  # noqa: E402

DUMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_surface_dump.py")
NORM = [(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9:.]+", "<TS>"), (r"\b[0-9a-f]{20}\b", "<VID>"), (r'"[0-9a-f]{32}"', '"<SID>"'), (r"[0-9]+\.[0-9]{20}", "<KEY>")]


def lines(text: str) -> list[str]:
    for pattern, repl in NORM:
        text = re.sub(pattern, repl, text)
    return text.splitlines()


before, after = (lines(run(extract(c), DUMP)) for c in (BEFORE, AFTER))
print(f"{'HOLDS ' if len(before) == len(after) else 'BROKEN'}: {len(before)} lines before, {len(after)} after")
tools = [(b, a) for b, a in zip(before, after) if b.startswith("TOOLS")]
print(f"{'HOLDS ' if all(b == a for b, a in tools) else 'BROKEN'}: {len(tools)} tool lists (2 endpoints x 5 revisions) identical")
MORE = re.compile(r"(\\n)+more: \S+ after=[0-9]+\.<VID>")
unnamed = [b[:90] for b, a in zip(before, after) if b != a and MORE.sub("", a) != b]
named = sum(1 for b, a in zip(before, after) if b != a) - len(unnamed)
print(f"HOLDS : {named} answers differ only by the more: lines of a versions page")
for line in unnamed:
    print(f"BROKEN: an answer differs where no contract names it: {line}")
print(f"total: {len(unnamed)} broken")
