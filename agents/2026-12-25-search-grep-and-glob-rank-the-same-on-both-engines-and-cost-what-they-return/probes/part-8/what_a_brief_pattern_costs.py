"""Whether a pattern the brief rule keeps on the loop can cost as much as one it sends away. Ratios to `\\w{200}` only.

The cost is the constructor's processor time, the least of five, over that of `\\w{200}`, which holds the loop today and
must leave it. It is printed as the band it falls in, since a ratio near a band's middle does not turn on the machine.
"""

from __future__ import annotations

import random
import string
from time import process_time_ns

from vfs.native import extension

WIDE = "[ -\U0010ffff]"
PIECES = (
    *string.ascii_lowercase[:6], ".", ".*", ".+", ".?", ".*?", "|", "(", ")", "(?:", "(?i)", "(?i:", "^", "$", "*", "+", "?",
    "é", "ſ", "K", "\\.", "\\<", "[ -~]", "[^ -~]", "[^a]", "[a-z&&b-y]", "[a~~b]", "[^a&&b]", "[]a]", " ", "-",
)  # fmt: skip


def first_rule(pattern: str) -> bool:
    letter = any(a == "\\" and b in string.ascii_letters for a, b in zip(pattern, pattern[1:], strict=False))
    return len(pattern) <= 100 and "{" not in pattern and not letter


def second_rule(pattern: str) -> bool:
    return first_rule(pattern) and ("[" not in pattern or (pattern.isascii() and pattern.count("[") == 1))


def cost(pattern: str, insensitive: bool = True, tries: int = 5) -> int | None:
    best = None
    for _ in range(tries):
        started = process_time_ns()
        try:
            extension().ContentMatcher(pattern, insensitive)
        except ValueError:
            return None
        spent = process_time_ns() - started
        best = spent if best is None else min(best, spent)
    return best


def band(spent: int | None, base: int) -> str:
    if spent is None:
        return "refused"
    for share, words in ((0.5, "half or more"), (0.1, "a tenth to a half"), (0.02, "a fiftieth to a tenth")):
        if spent >= share * base:
            return words
    return "under a fiftieth"


base = cost(r"\w{200}")
assert base is not None
print("| pattern, with case folded | brief by the first rule | brief by the second | cost against `\\w{200}` |\n|---|---|---|---|")
nested = "[^a]"
while len(nested) + 3 <= 100:
    nested = f"[{nested}b]"
many = "".join(f"{chr(c)}-~" for c in range(32, 64))[:97]
ROWS = (
    ("a wide class, 20 times", WIDE * 20), ("one ASCII class nested in itself to 100 characters", nested), ("one wide class", WIDE),
    ("`.` 100 times", "." * 100), ("`.*` 50 times", ".*" * 50), ("`.+` 50 times", ".+" * 50), ("`(.*)` 25 times", "(.*)" * 25),
    ("one class of 32 overlapping ASCII ranges", f"[{many}]"), ("`[^a]` and 95 dots", "[^a]" + "." * 95),
    ("100 letters", "k" * 100), ("100 letters past ASCII", "ſ" * 100), ("ten letters as alternatives, 5 times over", "|".join("abcdefghij" * 5)),
    ("`[a&&b...]` to 100 characters", "[" + "&&".join(["a-z"] * 19) + "]"), ("12 nested groups of `.*a` or the next", "(?:.*a|" * 12 + "b" + ")" * 12),
)  # fmt: skip
for name, pattern in ROWS:
    print(f"| {name} | {first_rule(pattern)} | {second_rule(pattern)} | {band(cost(pattern), base)} |")
fixed = "".join("\\" + c if c in ".*[" else c for c in ("kernel.sk*[" * 91)[:1000])
print(f"| a fixed string of 1,000 characters, escaped | - | - | {band(cost(fixed), base)} |")
wrapped = r"\b(?:" + fixed + r")\b"
print(f"| the same, as a word search | - | - | {band(cost(wrapped), base)} |")
rng = random.Random(8)
bands: dict[str, int] = {}
worst: tuple[int, str] = (0, "")
while sum(bands.values()) < 4000:
    pattern = "".join(rng.choices(PIECES, k=rng.randint(5, 60)))
    if not second_rule(pattern):
        continue
    spent = cost(pattern, tries=2)
    if spent is None:
        continue
    if spent > 0.02 * base:
        spent = cost(pattern)
    worst = max(worst, (spent, pattern))
    bands[band(spent, base)] = bands.get(band(spent, base), 0) + 1
print(f"\n4,000 seeded patterns that the second rule calls brief and that compile: {bands}. The dearest: `{worst[1]}`.")
