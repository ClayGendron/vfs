"""A glob pattern's ``LIKE`` translations: the case-exact superset, and the folded residual with its terms.

A glob's SQL prefilter is a ``LIKE`` that every row the pattern admits
satisfies, so the engine nominates a superset and the native set
decides. :func:`glob_like` is the case-exact translation over the
bytewise key columns. :func:`folded_like` is the translation a folded
call reads over the engine's own ``lower()`` of a column, and
:func:`folded_terms` the facts no fold can falsify that a folded arm
carries in place of the case-exact ones.

    glob_like("/docs/**/*.txt")       # '/docs/%%.txt'
    folded_like("/Docs/**/Read*.md")  # '/doc%/%read%.md'
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from sqlalchemy import func

from vfs.paths import ROOT
from vfs.storage.backends.database.addressing import addressed_directory
from vfs.storage.backends.database.descent import LIKE_ESCAPE, descendant_filter

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement, Table

    from vfs.pattern_matching import GlobFilter
    from vfs.storage.backends.database.dialects import DialectProfile

# Glob character classes have no LIKE equivalent; those patterns fall
# back to a literal-prefix prefilter with the compiled glob as the filter.
_GLOB_TRANSLATED: Final[frozenset[str]] = frozenset("*?")

# ASCII letters whose fold orbit leaves ASCII. The long s can be stored; the Kelvin sign
# never is (paths are NFC), so k stays wide only to keep the filter a sound superset.
_WIDE_ORBIT_LETTERS: Final[frozenset[str]] = frozenset("kKsS")


# ---------------------------------------------------------------------------
# The case-exact translation
# ---------------------------------------------------------------------------


def glob_like(pattern: str) -> str | None:
    """Superset LIKE translation of the glob; ``None`` when inexpressible.

    A whole ``**`` component fuses with its trailing separator into one
    ``%`` (zero-or-more components — a separate ``/`` would demand a
    depth the glob does not); ``*`` -> ``%`` and ``?`` -> ``_`` stay
    deliberately loose (both cross ``/``). ``[`` classes and
    mid-component ``**`` are inexpressible: callers fall back to the
    escaped literal-prefix LIKE.
    """
    if "[" in pattern:
        return None
    segments = pattern.split("/")
    if any("**" in segment and segment != "**" for segment in segments):
        return None
    out: list[str] = []
    for index, segment in enumerate(segments):
        if segment == "**":
            out.append("%")
            continue  # fuse: the following separator lives inside the %
        for ch in segment:
            if ch in _GLOB_TRANSLATED:
                out.append("%" if ch == "*" else "_")
            elif ch in ("%", "_", LIKE_ESCAPE):
                out.append(LIKE_ESCAPE + ch)
            else:
                out.append(ch)
        if index < len(segments) - 1:
            out.append("/")
    return "".join(out)


# ---------------------------------------------------------------------------
# The folded translation and a folded arm's terms
# ---------------------------------------------------------------------------


def folded_like(pattern: str) -> str | None:
    """A LIKE over the engine's ASCII lowering that every row the folded pattern admits satisfies; ``None`` if vacuous.

    A position stays literal only where a character's whole orbit is its
    two ASCII cases or itself: an ASCII letter other than ``k`` and
    ``s`` becomes its lowercase, and any other ASCII character itself,
    escaped. Every other position accepts whatever the engine made of
    the subject's character, at any length, so ``k``, ``s``, a
    character outside ASCII, ``*`` and ``?`` are each ``%``, a whole
    ``**`` with the separator after it is one ``%``, and everything
    from the first ``[`` on is one ``%``. A translation that is ``%`` or
    ``/%`` would narrow nothing and answers ``None``.
    """
    head, bracket, _rest = pattern.partition("[")
    segments = head.split("/")
    out: list[str] = []
    for index, segment in enumerate(segments):
        last = index == len(segments) - 1
        if segment == "**" and not (last and bracket):
            out.append("%")
            continue  # fuse: the following separator lives inside the %
        out.extend(_folded_char(char) for char in segment)
        if not last:
            out.append("/")
    if bracket:
        out.append("%")
    like = _merged_wildcards(out)
    return None if like in ("%", "/%") else like


def folded_terms(entry: Table, glob: GlobFilter, profile: DialectProfile) -> list[ColumnElement[bool]]:
    """A folded arm's index and residual terms: its caseless directory, then its folded residual where declared.

    A path arm whose caseless directory lies deeper than the root reads
    that directory's strict descendants, which the path index serves;
    a pattern never matches the directory its literal prefix names. The
    residual rides only where the profile declares ``folded_residual``,
    as a filter on the rows read, never as the access path.
    """
    terms: list[ColumnElement[bool]] = []
    if glob.by_path and (directory := addressed_directory(glob.pattern, fold=True)) != str(ROOT):
        terms.append(descendant_filter(entry, directory, profile))
    like = folded_like(glob.pattern) if profile.folded_residual else None
    if like is not None:
        subject = entry.c.path if glob.by_path else entry.c.name
        terms.append(func.lower(subject).like(like, escape=LIKE_ESCAPE))
    return terms


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _folded_char(char: str) -> str:
    """One pattern character in the folded translation: kept, lowered, escaped, or ``%``."""
    if char in _GLOB_TRANSLATED or char in _WIDE_ORBIT_LETTERS or not char.isascii():
        return "%"
    if char in ("%", "_", LIKE_ESCAPE):
        return LIKE_ESCAPE + char
    return char.lower()


def _merged_wildcards(parts: list[str]) -> str:
    """*parts* joined, each run of unescaped ``%`` merged into one."""
    out: list[str] = []
    for part in parts:
        if part == "%" and out and out[-1] == "%":
            continue
        out.append(part)
    return "".join(out)
