"""The property test's generator, run for its floors. Each body is a witness built from its pattern, with noise round it.

Run alone, it asks today's matcher which generated patterns are admitted and which bodies match, and prints the counts
the floors are set from. Given the directory of a built p05 (the prototype of the walk) as its second argument, it also
checks every matched body against the prototype's plan and prints the violations; a third argument names a mutant of
the prototype, a walk made unsound on purpose.

    uv run --no-sync python p04_the_property_generator_and_its_floors.py
    uv run --no-sync python p04_the_property_generator_and_its_floors.py <p05 build dir> [mutant]
"""

from __future__ import annotations

import random
import subprocess
import sys
import time
import warnings
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from vfs.models.code_grams import iter_byte_trigrams, normalize_content
from vfs.pattern_matching.grep import PatternError, _escape_fixed, compile_verifier

if TYPE_CHECKING:
    from collections.abc import Callable

SEED = 20261203
REGEX_PATTERNS = 600
FIXED_STRINGS = 120
BODIES = 6
CASE_MODES = ("sensitive", "insensitive", "smart")

# Letters the matcher treats as one when case is ignored, by hand; checked against the matcher before use.
ORBITS = [
    "kKK",
    "sSſ",
    "éÉ",
    "σΣς",
    "ǆǅǄ",
    "ßẞ",
    "ɤꟋ",
    "ͅΙιι",
    "\U00010d70\U00010d50",
    "ƛꟜ",
]
ORBIT_OF = {member: orbit for orbit in ORBITS for member in orbit}
PLAIN = "abcdefgtxyzABT0129_"
CASED = "kKsS" + "".join(ORBITS[2:]) + "Kſ"
UNCASED = "İı中"
PUNCTUATION = " -:=/#,<>!"
ESCAPED = ".()[*+?|\\{$^"
NOISE = ["", "", " ", "\n", "\r\n", "\r", "zz ", " q", "é", "K", "\ud800", "x", "-", "0 ", "\t", "ß ", "İ"]
SAFE_OUTSIDERS = "7_-"
LOOKS = ["^", "$", r"\b", r"\B", r"\<", r"\>", r"\b{start}", r"\b{end}", r"\b{start-half}", r"\b{end-half}"]
REPEATS = {"*": (0, 3), "+": (1, 3), "?": (0, 1), "{2}": (2, 2), "{0}": (0, 0), "{1,3}": (1, 3), "{2,}": (2, 4)}
REPEATS |= {"*?": (0, 2), "+?": (1, 2), "{0,1}": (0, 1)}
SHORTHANDS = {r"\d": "0129", r"\w": "ab9_", r"\s": " \t", r"\D": "q-", r"\W": "-:", r"\S": "q7", ".": "q7- é"}
POSIX = {"[:digit:]": "0123456789", "[:alpha:]": "abxyzABT", "[:upper:]": "ABT", "[:punct:]": "-:#"}


@dataclass(frozen=True)
class Node:
    """One piece of a pattern: its source text, a maker of strings it matches, and the kinds of atom it holds."""

    text: str
    emit: Callable[[random.Random, bool], str]
    kinds: frozenset[str]


# ---------------------------------------------------------------------------
# The generator
# ---------------------------------------------------------------------------


def swapped(char: str, rng: random.Random, insensitive: bool) -> str:
    """*char*, or under ignored case any member of its orbit."""
    if not insensitive or rng.random() < 0.4:
        return char
    if char in ORBIT_OF:
        return rng.choice(ORBIT_OF[char])
    if char.isascii() and char.isalpha():
        return rng.choice((char.lower(), char.upper()))
    return char


def literal(rng: random.Random) -> Node:
    pool = rng.choice((PLAIN, PLAIN, PLAIN, CASED, UNCASED, PUNCTUATION, ESCAPED))
    chars = [rng.choice(pool) for _ in range(rng.randint(1, 4))]
    text = "".join("\\" + ch if ch in ESCAPED else ch for ch in chars)
    kind = {PLAIN: "literal", CASED: "cased letter", UNCASED: "uncased letter", PUNCTUATION: "punctuation"}
    return Node(text, lambda r, ci: "".join(swapped(ch, r, ci) for ch in chars), frozenset({kind.get(pool, "escape")}))


def carriage_return(rng: random.Random) -> Node:
    head = rng.choice(PLAIN)
    return Node(head + r"\r", lambda _r, _ci: head + "\r", frozenset({"carriage return"}))


def char_class(rng: random.Random) -> Node:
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
    return Node(text, lambda r, ci: swapped(r.choice(members), r, ci), frozenset({f"{shape} class"}))


def shorthand(rng: random.Random) -> Node:
    text = rng.choice(sorted(SHORTHANDS))
    return Node(text, lambda r, _ci: r.choice(SHORTHANDS[text]), frozenset({"dot" if text == "." else "shorthand"}))


def look(rng: random.Random) -> Node:
    text = rng.choice(LOOKS)
    return Node(text, lambda _r, _ci: "", frozenset({f"look {text}"}))


def group(rng: random.Random, depth: int, names: list[int]) -> Node:
    body = alternation(rng, depth + 1, names) if rng.random() < 0.5 else sequence(rng, depth + 1, names)
    shape = rng.choice(("capture", "plain", "named", "insensitive", "sensitive"))
    if shape == "insensitive":
        return Node(f"(?i:{body.text})", lambda r, _ci: body.emit(r, True), body.kinds | {"scoped flag"})
    if shape == "sensitive":
        return Node(f"(?-i:{body.text})", lambda r, _ci: body.emit(r, False), body.kinds | {"scoped flag"})
    names.append(len(names))
    opener = {"capture": "(", "plain": "(?:", "named": f"(?P<g{len(names)}>"}[shape]
    return Node(f"{opener}{body.text})", body.emit, body.kinds | {"group"})


def repeat(rng: random.Random, depth: int, names: list[int]) -> Node:
    pick = rng.random()
    base = single(rng) if pick < 0.4 else char_class(rng) if pick < 0.7 or depth >= 2 else group(rng, depth, names)
    mark = rng.choice(sorted(REPEATS))
    low, high = REPEATS[mark]
    kind = "repeat from 0" if low == 0 else "repeat from 1"
    return Node(
        base.text + mark, lambda r, ci: "".join(base.emit(r, ci) for _ in range(r.randint(low, high))), base.kinds | {kind}
    )


def single(rng: random.Random) -> Node:
    char = rng.choice(PLAIN + CASED)
    return Node(char, lambda r, ci: swapped(char, r, ci), frozenset({"literal"}))


def atom(rng: random.Random, depth: int, names: list[int]) -> Node:
    pick = rng.random()
    if pick < 0.42:
        return literal(rng)
    if pick < 0.58:
        return char_class(rng)
    if pick < 0.64:
        return shorthand(rng)
    if pick < 0.74:
        return look(rng)
    if pick < 0.77:
        return carriage_return(rng)
    if pick < 0.88 or depth >= 2:
        return repeat(rng, depth, names)
    return group(rng, depth, names)


def sequence(rng: random.Random, depth: int, names: list[int]) -> Node:
    parts = [atom(rng, depth, names) for _ in range(rng.randint(1, 5 - depth))]
    kinds = frozenset().union(*(part.kinds for part in parts))
    return Node("".join(p.text for p in parts), lambda r, ci: "".join(p.emit(r, ci) for p in parts), kinds)


def alternation(rng: random.Random, depth: int, names: list[int]) -> Node:
    arms = [sequence(rng, depth, names) for _ in range(rng.randint(2, 4))]
    kinds = frozenset().union(*(arm.kinds for arm in arms)) | {"alternation"}
    return Node("|".join(arm.text for arm in arms), lambda r, ci: r.choice(arms).emit(r, ci), kinds)


def regex_pattern(rng: random.Random) -> Node:
    names: list[int] = []
    body = alternation(rng, 0, names) if rng.random() < 0.2 else sequence(rng, 0, names)
    if rng.random() < 0.1:
        return Node("(?i)" + body.text, lambda r, _ci: body.emit(r, True), body.kinds | {"inline flag"})
    return body


def fixed_string(rng: random.Random) -> Node:
    pool = PLAIN + PLAIN + CASED + UNCASED + PUNCTUATION + ESCAPED + "\r"
    chars = [rng.choice(pool) for _ in range(rng.randint(1, 8))]
    return Node("".join(chars), lambda r, ci: "".join(swapped(ch, r, ci) for ch in chars), frozenset({"fixed string"}))


def body_round(witness: str, rng: random.Random) -> str:
    """The witness with noise before and after; one time in three it sits at a line's edge."""
    before = "".join(rng.choice(NOISE) for _ in range(rng.randint(0, 3)))
    after = "".join(rng.choice(NOISE) for _ in range(rng.randint(0, 3)))
    if rng.random() < 0.33:
        before = rng.choice(("", before + "\n"))
        after = rng.choice(("", "\n" + after))
    return before + witness + after


# ---------------------------------------------------------------------------
# The prototype of the walk, when one is given
# ---------------------------------------------------------------------------


class Prototype:
    def __init__(self, build_dir: str, mutant: str) -> None:
        binary = f"{build_dir}/release/walkproto"
        table = subprocess.run([binary, "table"], capture_output=True, text=True, check=True, timeout=30).stdout
        self.fold = {int(source, 16): int(image, 16) for source, image in (line.split() for line in table.splitlines())}
        self.process = subprocess.Popen([binary, "plan", mutant], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def plan(self, text: str, insensitive: bool) -> list[frozenset[int]] | None:
        assert self.process.stdin is not None and self.process.stdout is not None
        self.process.stdin.write(f"{int(insensitive)} {text.encode().hex()}\n")
        self.process.stdin.flush()
        answer = self.process.stdout.readline().strip()
        assert answer != "REFUSED", text
        if answer == "NONE":
            return None
        return [frozenset(int(gram) for gram in branch.split(",")) for branch in answer.split(";")]

    def grams(self, body: str) -> set[int]:
        return set(iter_byte_trigrams(normalize_content(body.translate(self.fold))))

    def close(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()
        self.process.wait(timeout=10)


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------


def main() -> None:
    started = time.monotonic()
    warnings.simplefilter("ignore", FutureWarning)
    prototype = Prototype(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "") if len(sys.argv) > 1 else None
    for orbit in ORBITS:
        for one in orbit:
            verifier = compile_verifier(one, fixed_strings=False, word_regexp=False, case_mode="insensitive")
            counts, _ = verifier.count_lines(list(orbit), cap=None, invert=False, budget=None)
            assert counts == [1] * len(orbit), (orbit, one, counts)
    rng = random.Random(SEED)
    patterns = [(regex_pattern(rng), False) for _ in range(REGEX_PATTERNS)]
    patterns += [(fixed_string(rng), True) for _ in range(FIXED_STRINGS)]
    tally: Counter[str] = Counter()
    matched_kinds: Counter[str] = Counter()
    planned_kinds: Counter[str] = Counter()
    violations: list[tuple[str, str, bool, str]] = []
    for node, fixed in patterns:
        admitted_once = matched_once = False
        for case_mode in CASE_MODES:
            for word in (False, True):
                try:
                    verifier = compile_verifier(node.text, fixed_strings=fixed, word_regexp=word, case_mode=case_mode)
                except PatternError:
                    tally["pairs refused"] += 1
                    continue
                admitted_once = True
                tally["pairs admitted"] += 1
                smart = case_mode == "smart" and not any(ch.isupper() for ch in node.text)
                insensitive = case_mode == "insensitive" or smart
                bodies = [body_round(node.emit(rng, insensitive), rng) for _ in range(BODIES)]
                counts, _ = verifier.count_lines(bodies, cap=1, invert=False, budget=None)
                hits = [body for body, count in zip(bodies, counts, strict=True) if count]
                tally["bodies tried"] += len(bodies)
                tally["bodies matched"] += len(hits)
                if not hits:
                    continue
                matched_once = True
                tally["pairs with a matched body"] += 1
                tally[f"pairs with a matched body, {case_mode}"] += 1
                tally[f"pairs with a matched body, word wrap {'on' if word else 'off'}"] += 1
                matched_kinds.update(node.kinds)
                if prototype is None:
                    continue
                text = _escape_fixed(node.text) if fixed else node.text
                plan = prototype.plan(rf"\b(?:{text})\b" if word else text, insensitive)
                if plan is None:
                    tally["pairs with a matched body whose plan requires no gram"] += 1
                    continue
                tally["pairs with a matched body whose plan requires a gram"] += 1
                tally["matched bodies checked against a plan that requires a gram"] += len(hits)
                planned_kinds.update(node.kinds)
                for body in hits:
                    grams = prototype.grams(body)
                    if not any(branch <= grams for branch in plan):
                        violations.append((node.text, case_mode, word, body))
        form = "fixed strings" if fixed else "regex patterns"
        tally[f"{form} admitted in some mode"] += admitted_once
        tally[f"{form} with a matched body in some mode"] += matched_once
    if prototype is not None:
        prototype.close()
    print(f"seed {SEED}; {REGEX_PATTERNS} regex patterns and {FIXED_STRINGS} fixed strings, each in 3 case modes with and")
    print(f"without the word wrap, {BODIES} bodies a pair; Python {sys.version.split()[0]}")
    for key in sorted(tally):
        print(f"  {key}: {tally[key]}")
    planned = " (and of those, with a plan that requires a gram)" if prototype else ""
    print(f"  pairs with a matched body, by each of the {len(matched_kinds)} kinds of atom a pattern holds{planned}:")
    for kind in sorted(matched_kinds):
        print(f"    {kind}: {matched_kinds[kind]}" + (f" ({planned_kinds[kind]})" if prototype else ""))
    if prototype is not None:
        print(f"  walk: {'as decided' if len(sys.argv) < 3 else 'mutant ' + sys.argv[2]}; violations: {len(violations)}")
        for pattern, case_mode, word, body in violations[:3]:
            print(f"    {pattern!r} case={case_mode} word={word} body={body!r}")
    print(f"  seconds, for information: {time.monotonic() - started:.1f}")


main()
