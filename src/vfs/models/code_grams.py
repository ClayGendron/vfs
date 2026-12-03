"""Code-oriented byte-trigram tokenizer, and the gram query a matcher's plan becomes.

This module is the database-agnostic primitive behind the portable code
search candidate index. It deliberately does NOT use ``pg_trgm``
semantics: punctuation, whitespace, operators, path separators, and bytes
inside non-ASCII UTF-8 code points all participate in candidate generation.

The output is a safe candidate generator. It may admit false positives but
must never introduce false negatives — the authoritative match is always run
afterward by the caller, through the matcher: the regex crate behind
:func:`vfs.pattern_matching.compile_verifier`.

Layers:

1. ``iter_code_grams`` / ``unique_code_grams``
   Raw byte trigram extraction from newline-normalized UTF-8 content.

2. ``GramQuery`` + ``gram_query``
   A small boolean algebra over required gram sets. The plan is the
   matcher's own: the engine reads it off the parse the matcher compiles,
   as a bounded set of guaranteed-literal *variants* — small character
   classes fork one variant per member once folded, alternations at any
   depth fork one variant per arm composed with their surrounding context,
   groups and zero-width assertions are adjacency-transparent — and
   :func:`gram_query` turns it into this algebra. Expansion is bounded by
   two declared caps (``MAX_CLASS_MEMBERS``, ``MAX_VARIANT_WIDTH``); an
   over-cap expansion degrades that node to a plain adjacency break — a
   weaker predicate, never a refusal. No second parser reads a pattern
   here: a plan read off another parse can require grams the matcher's
   reading does not.

The stored index is a **single folded stream**: index maintenance always
extracts with ``folded=True``, and case sensitivity is enforced by the final
verify, never by the index. **The plan is always folded** — there is no raw
query path, because raw-pattern grams do not exist in a folded stream (a
silent false negative); the tokenizer's ``folded`` parameter exists for the
content-indexing side.

The stream is **raw codepoints, folded** — newline-normalized, then folded
by :func:`folded_bytes`, UTF-8 encoded. There is deliberately **no Unicode
normalization** (NFC/NFD): the matcher runs over raw content, is
codepoint-exact and never unifies canonically-equivalent forms — while NFC
is not substring-stable, so a normalized index stream can lack the grams of
a span the matcher finds in raw content (a false negative). zoekt,
codesearch, and pg_trgm all index un-normalized streams for the same reason.

The fold exists to satisfy one invariant: **every codepoint pair the matcher
treats as equal when it ignores case folds to identical bytes**, so
case-insensitive matches are never pruned before the verify. The fold is
the matcher's own simple case orbits: a table the engine generates from the
case tables of the regex-syntax the matcher is built on, each orbit folding
to one image. It merges nothing the matcher keeps apart (no full
casefolding: ``ß`` stays ``ß``), and it does not move with the interpreter.
The table's digest enters the index's fingerprint
(:func:`gram_fold_digest`), so an index built under another table is never
read as this one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Final

from vfs.native import extension

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

GRAM_SIZE: Final = 3

# A character class forks at most this many members once folded; larger
# classes keep their adjacency break (degrade, never refuse). The engine's walk holds it.
MAX_CLASS_MEMBERS: Final[int] = extension().GRAM_MAX_CLASS_MEMBERS

# Ceiling on the variant product at every step, equal to the glob compiler's
# MAX_PATTERN_ARMS so both surfaces degrade alike. The engine's walk holds it.
MAX_VARIANT_WIDTH: Final[int] = extension().GRAM_MAX_VARIANT_WIDTH

GramKey = Annotated[int, "packed 24-bit byte trigram: (b0 << 16) | (b1 << 8) | b2"]


def normalize_content(content: str) -> bytes:
    """Return UTF-8 bytes after newline normalization — nothing else.

    Deliberately no Unicode normalization: the index stream must contain
    the same codepoints the raw-content regex verify sees (module docstring).
    ``surrogatepass`` keeps that law total: a lone surrogate — a pattern
    literal, a body decoded with ``surrogatepass`` — meters and grams as
    the same WTF-8 bytes the verify spelling produces, instead of raising.
    """
    if "\r" in content:
        content = content.replace("\r\n", "\n").replace("\r", "\n")
    return content.encode("utf-8", "surrogatepass")


def pack_gram(b0: int, b1: int, b2: int) -> GramKey:
    """Pack three bytes into a 24-bit integer key."""
    return (b0 << 16) | (b1 << 8) | b2


def unpack_gram(gram: GramKey) -> bytes:
    """Inverse of :func:`pack_gram`."""
    return bytes(((gram >> 16) & 0xFF, (gram >> 8) & 0xFF, gram & 0xFF))


def iter_byte_trigrams(data: bytes) -> Iterator[GramKey]:
    """Yield every sliding 3-byte trigram of raw *data*, duplicates kept.

    The byte-level primitive under :func:`iter_code_grams`; callers that
    already hold the folded, normalized byte stream start here.
    """
    if len(data) < GRAM_SIZE:
        return
    for i in range(len(data) - GRAM_SIZE + 1):
        yield pack_gram(data[i], data[i + 1], data[i + 2])


def iter_code_grams(content: str, *, folded: bool = False) -> Iterator[GramKey]:
    """Yield every sliding 3-byte UTF-8 trigram in *content*, in order.

    Duplicates are NOT collapsed; callers that want a set should use
    :func:`unique_code_grams`. Punctuation, whitespace, and operator bytes are
    intentionally preserved.
    """
    yield from iter_byte_trigrams(folded_bytes(content) if folded else normalize_content(content))


def unique_code_grams(content: str, *, folded: bool = False) -> set[GramKey]:
    """Return the deduplicated set of byte trigrams in *content*."""
    return set(iter_code_grams(content, folded=folded))


def folded_bytes(content: str) -> bytes:
    """The folded, newline-normalized UTF-8 stream both engines consume.

    The one composition of this module's normalization and the gram fold —
    index maintenance and the parity suite feed engines nothing else, and
    the engine's walk folds a pattern's text through the same table. Served
    by the engine: every code point becomes its case orbit's image, and a
    lone surrogate's bytes pass through unchanged.
    """
    return extension().gram_fold(normalize_content(content))


def gram_fold_digest() -> str:
    """The fold table's digest, 16 hexadecimal digits: it changes exactly when the table does."""
    return extension().gram_fold_digest()


def gram_fold_entries() -> list[tuple[int, int]]:
    """The fold table as ``(source, image)`` code points, ascending by source; a code point absent folds to itself."""
    return extension().gram_fold_entries()


def distinct_gram_count(data: bytes, cap: int) -> int:
    """Distinct trigrams of *data*, early-exiting past *cap*.

    Any return value greater than *cap* means "over cap" — the exact count
    is not computed beyond that point. Served by the engine; this module
    owns the dispatch, per the seam's ownership rule.
    """
    return extension().distinct_gram_count(data, cap)


# ---------------------------------------------------------------------------
# GramQuery — boolean algebra over required gram sets
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GramAny:
    """Sentinel: no useful gram predicate. Caller must scan or use other filters."""

    def required_grams(self) -> set[GramKey]:
        return set()

    def is_any(self) -> bool:
        return True


@dataclass(frozen=True)
class GramAnd:
    """Conjunction: candidate chunks must contain ALL of these grams."""

    grams: frozenset[GramKey]

    def required_grams(self) -> set[GramKey]:
        return set(self.grams)

    def is_any(self) -> bool:
        return False


@dataclass(frozen=True)
class GramOr:
    """Disjunction: candidate chunks must satisfy at least one branch.

    Each branch is itself a :class:`GramQuery`. ``GramOr`` is only sound when
    every branch is a real predicate (no ``GramAny`` branches) — the walk
    collapses to ``GramAny`` if any branch would otherwise be unconstrained.
    """

    branches: tuple[GramQuery, ...]

    def required_grams(self) -> set[GramKey]:
        out: set[GramKey] = set()
        for branch in self.branches:
            out |= branch.required_grams()
        return out

    def is_any(self) -> bool:
        return False


GramQuery = GramAny | GramAnd | GramOr


# ---------------------------------------------------------------------------
# The matcher's plan as a query
# ---------------------------------------------------------------------------


def gram_query(plan: Sequence[Sequence[int]] | None) -> GramQuery:
    """The query the index ladder reads for a matcher's gram plan.

    A plan is what a compiled matcher's ``gram_plan()`` returns: ``None``
    when a body need hold no gram, which asks the index for nothing, or
    branches of packed grams, every gram of at least one branch required.
    One branch is a :class:`GramAnd`, more are a :class:`GramOr` of them.
    """
    if not plan:
        return GramAny()
    branches = tuple(GramAnd(frozenset(branch)) for branch in plan)
    return branches[0] if len(branches) == 1 else GramOr(branches)


__all__ = [
    "GRAM_SIZE",
    "MAX_CLASS_MEMBERS",
    "MAX_VARIANT_WIDTH",
    "GramAnd",
    "GramAny",
    "GramKey",
    "GramOr",
    "GramQuery",
    "distinct_gram_count",
    "folded_bytes",
    "gram_fold_digest",
    "gram_fold_entries",
    "gram_query",
    "iter_byte_trigrams",
    "iter_code_grams",
    "normalize_content",
    "pack_gram",
    "unique_code_grams",
    "unpack_gram",
]
