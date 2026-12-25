"""How many repeats of one piece the matcher compiles before its size limit, so what one piece costs. Counts only."""

from __future__ import annotations

import random

from vfs.native import extension

LIMIT = 10_485_760  # the regex crate's own limit on a compiled program, in bytes
PIECES = (r"\w", r"\W", r"\d", r"\s", r"\S", ".", "[ab]", "[^a]", "[a-z]", "a", r"\b\w", r"(?i:k)", r"(?i:\w)")


def compiles(pattern: str) -> bool:
    try:
        extension().ContentMatcher(pattern, False)
    except ValueError:
        return False
    return True


print("| piece | most repeats, as `(?:piece){n}` | bytes a repeat, at the least |\n|---|---|---|")
for piece in PIECES:
    low, high = 1, 2
    while high < 200_000 and compiles(f"(?:{piece}){{{high}}}"):
        low, high = high, high * 2
    while high - low > max(1, low // 100):
        mid = (low + high) // 2
        low, high = (mid, high) if compiles(f"(?:{piece}){{{mid}}}") else (low, mid)
    print(f"| `{piece}` | about {low:,} | {LIMIT // low:,} |")
print()
rng = random.Random(8)
for letters in (200, 2_000, 40_000):
    text = "".join(rng.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=letters))
    for head in ("", "[0-7][0-7]"):
        plan = extension().ContentMatcher(head + text, False).gram_plan()
        assert plan is not None
        grams, distinct = sum(map(len, plan)), len(set().union(*plan))
        print(f"- `{head}` and {letters:,} random letters and digits: {len(plan)} branches, {grams:,} grams, {distinct:,} distinct")
