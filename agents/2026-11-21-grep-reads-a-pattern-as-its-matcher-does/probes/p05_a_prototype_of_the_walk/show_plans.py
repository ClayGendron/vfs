"""Prints the prototype's plan for the patterns the spec's unit tests name, each branch as its 3-byte grams.

    python3 show_plans.py <p05 build dir>
"""

from __future__ import annotations

import subprocess
import sys

BINARY = f"{sys.argv[1]}/release/walkproto"
ARMS = [f"a{i:02d}" for i in range(65)]
ROWS = [
    (r"\<kmalloc", False),
    (r"i_count\>", False),
    (r"\b{start}i_count", False),
    ("[[:alpha:]]_count", False),
    ("x[a[bc]]y", False),
    ("(?i)kelvin", False),
    ("kelvin", True),
    ("(?i-u)kelvin", False),
    ("xa{0}bcd", False),
    ("foo(bar)*baz", False),
    ("(abc)+def", False),
    ("abc(?:de){2}fgh", False),
    ("abc[0-7]def", False),
    ("abc[0-9a-w]def", False),
    ("abc[a-h]def", True),
    ("abc[a-i]def", True),
    ("needle(" + "|".join(ARMS[:64]) + ")", False),
    ("needle(" + "|".join(ARMS) + ")", False),
    ("[0-7][0-7][01]abcd", False),
    ("min|max", False),
    ("foobar|ab", False),
    (r"ab\rcd", False),
    ("abc()def", False),
    (r"\b(?:lantern)\b", False),
    ("", False),
]


def ask(mode: str, lines: list[str]) -> list[str]:
    done = subprocess.run([BINARY, mode], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True, timeout=30)
    return done.stdout.splitlines()


def shown(gram: int) -> str:
    return repr(bytes(((gram >> 16) & 255, (gram >> 8) & 255, gram & 255)).decode("utf-8", "backslashreplace"))[1:-1]


lines = [f"{int(insensitive)} {pattern.encode().hex()}" for pattern, insensitive in ROWS]
print(subprocess.run([BINARY, "digest"], capture_output=True, text=True, check=True, timeout=30).stdout.strip())
for (pattern, insensitive), plan, parsed in zip(ROWS, ask("plan", lines), ask("hir", lines), strict=True):
    if plan not in ("NONE", "REFUSED"):
        branches = plan.split(";")
        texts = [" ".join(shown(int(gram)) for gram in branch.split(",")) for branch in branches[:4]]
        plan = f"{len(branches)} branch(es): " + " | ".join(texts) + (" | ..." if len(branches) > 4 else "")
    name = pattern if len(pattern) < 40 else pattern[:22] + f"... ({pattern.count('|') + 1} arms)"
    print(f"{name!r} case-insensitive={insensitive}: {plan}")
    if len(pattern) < 40:
        print(f"    parsed: {parsed[:200]}")
