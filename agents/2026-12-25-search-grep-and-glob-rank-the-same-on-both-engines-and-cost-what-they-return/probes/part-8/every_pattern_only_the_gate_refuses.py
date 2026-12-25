"""Every pattern of one or two pieces and a draw of longer ones, read by today's gate and by the matcher: what only one of the two refuses.

Counts and states only. A pattern that only the gate refuses is put down to the construct that the refusal stands for. One
whose refusal stands for none of them is printed, since the list of refused constructs would not cover it.
"""

from __future__ import annotations

import random
import re
import sys
import warnings
from collections import Counter, defaultdict
from itertools import product

from vfs.native import extension
from vfs.pattern_matching.glob import PatternError
from vfs.pattern_matching.grep import _gate

PIECES = (
    "a", "b", "é", "-", " ", "]", "{", "}", ",", "#", "&&", r"\n", "\n", r"\.", r"\-", r"\ ", r"\x41", r"\u0041", r"\U00000041",
    r"\d", r"\W", r"\s", ".", "^", "$", r"\b", r"\B", r"\<", r"\>", r"\b{start}", r"\b{end-half}",
    "*", "+", "?", "{2}", "{0}", "{2,}", "{1,3}", "{,2}", "{2, 3}", "{3,1}", "|",
    "(", ")", "(?:", "(?i:", "(?-i:", "(?i-s:", "(?s:", "(?x:", "(?P<n>", "(?P<n.x>", "(?P<n[0]>", "(?<n>", "(?P=n)",
    "(?i)", "(?-i)", "(?i-s)", "(?x)", "(?u)", "(?-u)", "(?-u:", "(?U)", "(?U:", "(?-U)", "(?R)", "(?R:", "(?a)", "(?L)", "(?#c)", "(?>", "(?=", "(?<!",
    r"\A", r"\z", r"\Z", r"\1", r"\0", r"\141", r"\p{L}", r"\PN", r"\x{41}", r"\u{41}", r"\U{41}", r"\N{BULLET}", r"\h", r"\e", r"\_", r"\é", "\\",
    "[ab]", "[^ab]", "[a-c]", r"[\n]", r"[^\s\S]", r"[\d]", r"[\p{L}]", r"[\pL]", r"[\x{41}]", r"[\b]", r"[\A]", r"[\<]", "[[:alpha:]]", "[[:^alpha:]]", "[[a]b]",
    "[a-f--c]", "[a--b]", r"[\w--_]", r"[\w--\d]", "[a-z--[b]]", "[--a]", "[+--]", "[a&&b]", "[a&&[ab]]", "[a~~b]", "[]a]", "[^]a]", "[]", "[a-]", "[-a]", "[b-a]", "[",
)  # fmt: skip

# Patterns drawn at each of the sizes three to six; one and two pieces are tried whole.
DRAWN = 150_000

QUANTIFIER = r"(?:[*+?]|\{ *\d+ *(?:, *\d*)? *\})"
ANCHOR = r"(?:\^|\$|\\[bB](?:\{[a-z-]+\})?|\\[<>Az])"
COUNTED = r"\{ *\d+ *(?:, *\d*)? *\}"
FLAG_GROUP = r"\(\?[a-zA-Z]*(?:-[a-zA-Z]*)?\)"

# The words of the gate's refusal, the construct they stand for, and the text that must then be in the pattern.
NAMED = (
    ("bad escape \\p", r"\p or \P", r"\\p"),
    ("bad escape \\P", r"\p or \P", r"\\P"),
    ("incomplete escape", r"\x{...}, \u{...} or \U{...}", r"\\[xuU]\{"),
    ("the text anchor", r"\A", r"\\A"),
    ("bad escape \\z", r"\z", r"\\z"),
    ("unknown extension ?<n", "(?<name>...)", r"\(\?<n"),
    ("bad character in group name", "a . or a [ in a group's name", r"\(\?P<n[.\[]"),
    ("unknown extension ?U", "the flag U", r"\(\?U"),
    ("unknown extension ?R", "the flag R", r"\(\?R"),
    ("unknown flag", "the flag U", r"\(\?-U"),
    ("bad inline flags: cannot turn off", "u turned off", r"\(\?-u"),
    ("bad character range", "-- in a class", r"\[[^\]]+--"),
    ("pattern matches a line terminator", "a newline that the parse drops", "\n|" + r"\\n"),
    ("multiple repeat", "a quantifier on a quantifier", QUANTIFIER + " *" + QUANTIFIER),
    ("possessive quantifiers", "a quantifier on a quantifier", QUANTIFIER + " *" + QUANTIFIER),
    ("nothing to repeat", "a quantifier on an anchor", ANCHOR + " *" + QUANTIFIER),
    ("global flags not at the start", "a flag group past the start", r"(?s:.)" + FLAG_GROUP),
    ("missing :", "a flag turned off with no group", r"\(\?[a-z]*-[a-zA-Z]+\)"),
)


# Constructs the new gate refuses wherever they stand, looked for in the patterns that both readers admit today.
NARROWED = {
    "-- in a class": r"\[(?:[^\]-][^\]]*)--",
    "a quantifier on an anchor": ANCHOR + "(?:[*+?]|" + COUNTED + ")",
    "a quantifier on a quantifier": QUANTIFIER + r"\??(?:[*+]|" + COUNTED + ")",
}


def gate(pattern: str) -> str | None:
    try:
        _gate(pattern)
    except PatternError as exc:
        return re.sub(r" at position .*|'[^']*'", "", str(exc))
    except ValueError as exc:
        return f"RAISES ValueError: {exc}"
    return None


def matcher(pattern: str) -> str | None:
    try:
        extension().ContentMatcher(pattern, False)
    except ValueError as exc:
        return str(exc).strip().splitlines()[-1].removeprefix("error: ")
    return None


def construct(pattern: str, refusal: str) -> str | None:
    """The construct that *refusal* stands for, where the pattern holds its text."""
    for words, name, text in NAMED:
        if refusal.startswith(words) and re.search(text, pattern):
            return name
    return None


warnings.simplefilter("ignore")
tally: Counter[str] = Counter()
only_gate: dict[str, Counter[str]] = defaultdict(Counter)
example: dict[tuple[str, str], str] = {}
only_matcher: Counter[str] = Counter()
bare: Counter[str] = Counter()
narrowed: Counter[str] = Counter()
rng = random.Random(20261225)
short = ("".join(pieces) for size in (1, 2) for pieces in product(PIECES, repeat=size))
drawn = ("".join(rng.choices(PIECES, k=size)) for size in (3, 4, 5, 6) for _ in range(DRAWN))
for source in (short, drawn):
    for pattern in source:
        ours, theirs = gate(pattern), matcher(pattern)
        tally["tried"] += 1
        if ours is None and theirs is None:
            tally["both admit"] += 1
            for name, text in NARROWED.items():
                if re.search(text, pattern):
                    narrowed[name] += 1
                    example.setdefault(("NARROWED", name), pattern)
        elif ours is not None and theirs is not None:
            tally["both refuse"] += 1
            if ours.startswith("RAISES"):
                tally["the gate raises and the matcher refuses"] += 1
        elif theirs is None:
            assert ours is not None
            tally["only the gate refuses"] += 1
            name = construct(pattern, ours)
            if name is None:
                bare[ours] += 1
                example.setdefault(("NONE", ours), pattern)
            else:
                only_gate[name][ours] += 1
                example.setdefault((name, ours), pattern)
        else:
            tally["only the matcher refuses"] += 1
            only_matcher[theirs] += 1
            example.setdefault(("", theirs), pattern)
print(f"Python {sys.version.split()[0]}\n")
for name, n in tally.items():
    print(f"- {name}: {n}")
print("\n## Only the gate refuses, by construct held\n")
for name, words in only_gate.items():
    print(f"- {name}: {sum(words.values())} patterns; " + "; ".join(f"{w} ({n}, `{example[name, w]!r}`)" for w, n in words.most_common(3)))
print(f"\n## Only the gate refuses, and none of the list is held: {sum(bare.values())}\n")
for words, n in bare.most_common():
    print(f"- {words}: {n}, `{example['NONE', words]!r}`")
print("\n## Both admit today, and the pattern holds a construct of the list\n")
for name, n in narrowed.most_common():
    print(f"- {name}: {n}, `{example['NARROWED', name]!r}`")
print("\n## Only the matcher refuses\n")
for words, n in only_matcher.most_common():
    print(f"- {words}: {n}, `{example['', words]!r}`")
