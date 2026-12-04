"""Random grep patterns, each with a maker of strings it matches: the gram plan's property test draws from here.

A pattern is a tree of atoms. Each atom carries its source text, a maker of a string it matches, and the kinds
of atom it holds, so a test can count how often each construct was tried. A maker takes the generator and
whether the pair ignores case; where it does, a cased letter may come out as any member of its case orbit.

    rng = random.Random(SEED)
    patterns = drawn_patterns(rng)
    node, fixed = patterns[0]
    body = body_round(node.emit(rng, False), rng)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import random
    from collections.abc import Callable

SEED = 20261203
REGEX_PATTERNS = 600
FIXED_STRINGS = 120
BODIES = 6
CASE_MODES = ("sensitive", "insensitive", "smart")

# Letters the matcher treats as one when case is ignored, listed by hand; a test checks them before use.
ORBITS = [
    "kK\u212a",
    "sS\u017f",
    "\u00e9\u00c9",
    "\u03c3\u03a3\u03c2",
    "\u01c6\u01c5\u01c4",
    "\u00df\u1e9e",
    "\u0264\ua7cb",
    "\u0345\u0399\u03b9\u1fbe",
    "\U00010d70\U00010d50",
    "\u019b\ua7dc",
]
ORBIT_OF = {member: orbit for orbit in ORBITS for member in orbit}
PLAIN = "abcdefgtxyzABT0129_"
CASED = "kKsS" + "".join(ORBITS[2:]) + "\u212a\u017f"
UNCASED = "\u0130\u0131\u4e2d"
PUNCTUATION = " -:=/#,<>!"
ESCAPED = ".()[*+?|\\{$^"
NOISE = [
    "",
    "",
    " ",
    "\n",
    "\r\n",
    "\r",
    "zz ",
    " q",
    "\u00e9",
    "\u212a",
    "\ud800",
    "x",
    "-",
    "0 ",
    "\t",
    "\u00df ",
    "\u0130",
]
SAFE_OUTSIDERS = "7_-"
LOOKS = ["^", "$", r"\b", r"\B", r"\<", r"\>", r"\b{start}", r"\b{end}", r"\b{start-half}", r"\b{end-half}"]
REPEATS = {"*": (0, 3), "+": (1, 3), "?": (0, 1), "{2}": (2, 2), "{0}": (0, 0), "{1,3}": (1, 3), "{2,}": (2, 4)}
REPEATS |= {"*?": (0, 2), "+?": (1, 2), "{0,1}": (0, 1)}
SHORTHANDS = {r"\d": "0129", r"\w": "ab9_", r"\s": " \t", r"\D": "q-", r"\W": "-:", r"\S": "q7", ".": "q7- \u00e9"}
POSIX = {"[:digit:]": "0123456789", "[:alpha:]": "abxyzABT", "[:upper:]": "ABT", "[:punct:]": "-:#"}


@dataclass(frozen=True)
class Node:
    """One piece of a pattern: its source text, a maker of strings it matches, and the kinds of atom it holds."""

    text: str
    emit: Callable[[random.Random, bool], str]
    kinds: frozenset[str]


# ---------------------------------------------------------------------------
# The draw
# ---------------------------------------------------------------------------


def drawn_patterns(rng: random.Random) -> list[tuple[Node, bool]]:
    """The regex patterns, then the fixed strings, each with whether it is a fixed string."""
    patterns = [(regex_pattern(rng), False) for _ in range(REGEX_PATTERNS)]
    return patterns + [(fixed_string(rng), True) for _ in range(FIXED_STRINGS)]


def regex_pattern(rng: random.Random) -> Node:
    """A sequence or an alternation of atoms, one time in ten behind an inline ``(?i)``."""
    names: list[int] = []
    body = _alternation(rng, 0, names) if rng.random() < 0.2 else _sequence(rng, 0, names)
    if rng.random() < 0.1:
        return Node("(?i)" + body.text, lambda r, _ci: body.emit(r, True), body.kinds | {"inline flag"})
    return body


def fixed_string(rng: random.Random) -> Node:
    """One to eight characters, metacharacters and carriage returns among them."""
    pool = PLAIN + PLAIN + CASED + UNCASED + PUNCTUATION + ESCAPED + "\r"
    chars = [rng.choice(pool) for _ in range(rng.randint(1, 8))]
    return Node("".join(chars), lambda r, ci: "".join(_swapped(ch, r, ci) for ch in chars), frozenset({"fixed string"}))


def body_round(witness: str, rng: random.Random) -> str:
    """The witness with noise before and after; one time in three it sits at a line's edge."""
    before = "".join(rng.choice(NOISE) for _ in range(rng.randint(0, 3)))
    after = "".join(rng.choice(NOISE) for _ in range(rng.randint(0, 3)))
    if rng.random() < 0.33:
        before = rng.choice(("", before + "\n"))
        after = rng.choice(("", "\n" + after))
    return before + witness + after


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _swapped(char: str, rng: random.Random, insensitive: bool) -> str:
    """*char*, or under ignored case any member of its orbit."""
    if not insensitive or rng.random() < 0.4:
        return char
    if char in ORBIT_OF:
        return rng.choice(ORBIT_OF[char])
    if char.isascii() and char.isalpha():
        return rng.choice((char.lower(), char.upper()))
    return char


def _sequence(rng: random.Random, depth: int, names: list[int]) -> Node:
    parts = [_atom(rng, depth, names) for _ in range(rng.randint(1, 5 - depth))]
    kinds = frozenset().union(*(part.kinds for part in parts))
    return Node("".join(p.text for p in parts), lambda r, ci: "".join(p.emit(r, ci) for p in parts), kinds)


def _alternation(rng: random.Random, depth: int, names: list[int]) -> Node:
    arms = [_sequence(rng, depth, names) for _ in range(rng.randint(2, 4))]
    kinds = frozenset().union(*(arm.kinds for arm in arms)) | {"alternation"}
    return Node("|".join(arm.text for arm in arms), lambda r, ci: r.choice(arms).emit(r, ci), kinds)


def _atom(rng: random.Random, depth: int, names: list[int]) -> Node:
    pick = rng.random()
    if pick < 0.42:
        return _literal(rng)
    if pick < 0.58:
        return _char_class(rng)
    if pick < 0.64:
        return _shorthand(rng)
    if pick < 0.74:
        return _look(rng)
    if pick < 0.77:
        return _carriage_return(rng)
    if pick < 0.88 or depth >= 2:
        return _repeat(rng, depth, names)
    return _group(rng, depth, names)


def _literal(rng: random.Random) -> Node:
    pool = rng.choice((PLAIN, PLAIN, PLAIN, CASED, UNCASED, PUNCTUATION, ESCAPED))
    chars = [rng.choice(pool) for _ in range(rng.randint(1, 4))]
    text = "".join("\\" + ch if ch in ESCAPED else ch for ch in chars)
    kind = {PLAIN: "literal", CASED: "cased letter", UNCASED: "uncased letter", PUNCTUATION: "punctuation"}
    return Node(text, lambda r, ci: "".join(_swapped(ch, r, ci) for ch in chars), frozenset({kind.get(pool, "escape")}))


def _char_class(rng: random.Random) -> Node:
    shape = rng.choice(("plain", "plain", "range", "nested", "posix", "intersection", "difference", "negated", "cased"))
    if shape == "plain":
        members = rng.sample(PLAIN, rng.randint(1, 4))
        text = "[" + "".join(members) + "]"
    elif shape == "cased":
        members = rng.sample(CASED, rng.randint(1, 3))
        text = "[" + "".join(members) + "]"
    elif shape == "range":
        low, span = rng.choice("abcdx012"), rng.randint(1, 9)
        members = [chr(ord(low) + i) for i in range(span + 1) if chr(ord(low) + i).isalnum()]
        text = f"[{members[0]}-{members[-1]}]"
    elif shape == "nested":
        inner, outer = rng.sample("abcdefg", 2), rng.sample("txyz", 2)
        members, text = inner + outer, f"[{''.join(outer)}[{''.join(inner)}]]"
    elif shape == "posix":
        name = rng.choice(sorted(POSIX))
        members, text = list(POSIX[name]), f"[{name}]"
    elif shape == "intersection":
        members, text = list("cdef"), "[a-f&&[c-z]]"
    elif shape == "difference":
        members, text = list("abdef"), "[a-f--c]"
    else:
        banned = rng.sample(PLAIN, rng.randint(1, 3))
        members = [ch for ch in SAFE_OUTSIDERS if ch not in banned]
        text = "[^" + "".join(banned) + "]"
    return Node(text, lambda r, ci: _swapped(r.choice(members), r, ci), frozenset({f"{shape} class"}))


def _shorthand(rng: random.Random) -> Node:
    text = rng.choice(sorted(SHORTHANDS))
    return Node(text, lambda r, _ci: r.choice(SHORTHANDS[text]), frozenset({"dot" if text == "." else "shorthand"}))


def _look(rng: random.Random) -> Node:
    text = rng.choice(LOOKS)
    return Node(text, lambda _r, _ci: "", frozenset({f"look {text}"}))


def _carriage_return(rng: random.Random) -> Node:
    head = rng.choice(PLAIN)
    return Node(head + r"\r", lambda _r, _ci: head + "\r", frozenset({"carriage return"}))


def _repeat(rng: random.Random, depth: int, names: list[int]) -> Node:
    pick = rng.random()
    base = _single(rng) if pick < 0.4 else _char_class(rng) if pick < 0.7 or depth >= 2 else _group(rng, depth, names)
    mark = rng.choice(sorted(REPEATS))
    low, high = REPEATS[mark]
    kind = "repeat from 0" if low == 0 else "repeat from 1"
    return Node(
        base.text + mark,
        lambda r, ci: "".join(base.emit(r, ci) for _ in range(r.randint(low, high))),
        base.kinds | {kind},
    )


def _single(rng: random.Random) -> Node:
    char = rng.choice(PLAIN + CASED)
    return Node(char, lambda r, ci: _swapped(char, r, ci), frozenset({"literal"}))


def _group(rng: random.Random, depth: int, names: list[int]) -> Node:
    body = _alternation(rng, depth + 1, names) if rng.random() < 0.5 else _sequence(rng, depth + 1, names)
    shape = rng.choice(("capture", "plain", "named", "insensitive", "sensitive"))
    if shape == "insensitive":
        return Node(f"(?i:{body.text})", lambda r, _ci: body.emit(r, True), body.kinds | {"scoped flag"})
    if shape == "sensitive":
        return Node(f"(?-i:{body.text})", lambda r, _ci: body.emit(r, False), body.kinds | {"scoped flag"})
    names.append(len(names))
    opener = {"capture": "(", "plain": "(?:", "named": f"(?P<g{len(names)}>"}[shape]
    return Node(f"{opener}{body.text})", body.emit, body.kinds | {"group"})
