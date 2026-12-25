"""What today's gate and the matcher's own parser each say of one pattern a line. States only."""

from __future__ import annotations

import warnings

from vfs.native import extension
from vfs.pattern_matching.glob import PatternError
from vfs.pattern_matching.grep import _gate

PATTERNS = (
    r"\p{L}", r"\PN", r"\x{41}", r"\u{41}", r"\u0041", r"\x41", "(?x)a b", "(?x: a b)", "(?U)a+", "(?u)a", "(?s)a.b", "(?m)^a$",
    "(?i)a", "(?a)a", "a**", "a+*", "a++", "a?+", "a{2}{3}", "a{2}*", "(?>a)", "(?=a)", r"(a)\1", r"\Aa", r"a\z", r"a\Z",
    r"a\b{start}", r"\<a", r"[a&&b]", r"[a--b]", r"[a~~b]", "[[:alpha:]]", "[[a]b]", "(?<n>a)", "(?P<n>a)", "a{,2}", "a{,}", "a{2",
    r"\h", r"\-", r"\ ", r"\#", r"\N{DIGIT ONE}", "(?R)a", "(?#c)a", "[]a]", "()", "(?i-u)a", r"\141", r"\0", "a(?i)b", "a|", "*a",
)  # fmt: skip


def gate(pattern: str) -> str:
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        try:
            _gate(pattern)
        except PatternError as exc:
            return f"refused: {str(exc)[:55]}"
    return "admitted" + (" with a warning" if seen else "")


def matcher(pattern: str) -> str:
    try:
        extension().ContentMatcher(pattern, False)
    except ValueError as exc:
        return "refused: " + str(exc).strip().splitlines()[-1][:55]
    return "admitted"


for pattern in PATTERNS:
    ours, theirs = gate(pattern), matcher(pattern)
    side = (
        "same"
        if ours[:8] == theirs[:8]
        else ("ONLY THE GATE REFUSES" if theirs == "admitted" else "ONLY THE MATCHER REFUSES")
    )
    print(f"- `{pattern}`: {side}; gate {ours}; matcher {theirs}")
