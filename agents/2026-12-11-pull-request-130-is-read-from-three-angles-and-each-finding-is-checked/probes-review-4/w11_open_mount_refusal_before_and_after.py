"""S4: the open-mount refusal `http_app` gives, now read from `open_mounts()`, against the inline check of c27fc2c7.

Six mount tables (closed root, open root, nested open prefixes on three mounts, two SQLite database mounts, a mount whose
storage drops the "grants" capability but keeps the grant protocol, a closed kernel), each with and without `allow_open`. HOLDS when both trees print the same.
Run from the worktree: uv run --no-sync python <this file>
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _trees import AFTER, BEFORE, extract, run  # noqa: E402

CHECK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_open_check.py")
before, after = (run(extract(c), CHECK, tempfile.mkdtemp()).splitlines() for c in (BEFORE, AFTER))
broken = 0
for b, a in zip(before, after, strict=True):
    broken += b != a
    print(f"{'HOLDS ' if b == a else 'BROKEN'}: {a[:180]}" + ("" if b == a else f"  (before: {b[:120]})"))
print(f"total: {broken} broken")
