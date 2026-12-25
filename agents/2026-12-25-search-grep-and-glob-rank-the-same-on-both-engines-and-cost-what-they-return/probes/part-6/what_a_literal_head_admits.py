"""Whether the literal head of a glob, and the code point after it, bound every path the glob admits.

The head is read off the pattern text: characters up to the first wildcard, with a class that holds one
member and no negation read as that member, which is how `escape_glob` spells a root's own characters.
Every admitted path must start with the head, and must sit in [head, successor) in code-point order.
"""

from __future__ import annotations

import itertools
import sys

from vfs.paths import Path
from vfs.pattern_matching import canonical_pattern, compile_glob, escape_glob, expand_pattern, glob_defect


def literal_head(canonical: str) -> str:
    out, at = [], 0
    while at < len(canonical):
        char = canonical[at]
        if char == "[" and canonical[at + 2 : at + 3] == "]" and canonical[at + 1] not in "!^":
            out.append(canonical[at + 1])
            at += 3
        elif char in "*?[":
            break
        else:
            out.append(char)
            at += 1
    return "".join(out)


def successor(head: str) -> str | None:
    kept = head
    while kept:
        last = ord(kept[-1])
        if last < sys.maxunicode:
            after = 0xE000 if last == 0xD7FF else last + 1
            return kept[:-1] + chr(after)
        kept = kept[:-1]
    return None


NAMES = ["a", "ab", "b", "[slug]", "a*b", "q?", "{x}", "x{y", "]z", "[", "\u00e9", "\ud7ff", "\U0010ffff", "a-b", "a b"]
PATHS = [f"/{'/'.join(parts)}" for n in (1, 2, 3) for parts in itertools.product(NAMES, repeat=n)]
TAILS = ["", "/**", "/*", "/a*", "/?b", "/[ab]*", "/[[]*", "/**/b", "*", "[!a]*", "/[a]/b*", "/[]]*", "/[a"]


def main() -> None:
    tried = refused = missed = outside = admitted = 0
    for root in ["", *(p for p in PATHS if p.count("/") <= 2)]:
        for tail in TAILS:
            pattern = (escape_glob(root) + tail) if root else (tail if tail.startswith("/") else "")
            if not pattern or glob_defect(pattern) is not None:
                refused += 1
                continue
            tried += 1
            for arm in expand_pattern(pattern):
                canonical = canonical_pattern(arm)
                head, program = literal_head(canonical), compile_glob(canonical)
                end = successor(head)
                for path in PATHS[: 15 + 225] + [root + "/a/b", root + "/[slug]", root + "/ab"]:
                    if program.is_match(path):
                        admitted += 1
                        missed += not path.startswith(head)
                        outside += not (path >= head and (end is None or path < end))
    print("# What a literal head admits\n")
    print(f"{tried} patterns, {refused} refused by the gate, {admitted} admitted paths, {missed} not under the head, ")
    print(f"{outside} outside the range of the head and its successor.\n")
    for pattern in ("/src/comp*", "/app/[[]slug]/**", "/app/[[]slug[]]/x*", "/a[!b]c", "/a[bc]d", "/a[b]c*"):
        head = literal_head(pattern)
        print(f"- `{pattern}`: head `{head}`, successor `{successor(head)}`")
    print(f"- `escape_glob('/app/[slug]')` is `{escape_glob('/app/[slug]')}`; `Path` keeps it as {Path('/app/[slug]')}")


main()
