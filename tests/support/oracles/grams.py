"""The gram gate's oracle, and the referee of the gram plan's soundness.

The gate's oracle counts distinct trigrams and stops past the cap. The plan's helpers state the one law the plan
owes: a body the matcher matches holds, in its folded index stream, every gram of some branch of the plan. They
read the plan the matcher keeps and ask the matcher whether a body matches; no second parser judges either.
"""

from __future__ import annotations

from vfs.models.code_grams import (
    GramAnd,
    GramAny,
    GramKey,
    GramOr,
    GramQuery,
    gram_query,
    iter_byte_trigrams,
    unique_code_grams,
)
from vfs.pattern_matching import compile_verifier


def distinct_gram_count(data: bytes, cap: int) -> int:
    """Distinct trigrams of *data*, early-exiting past *cap* (any value over cap means "over cap")."""
    seen: set[GramKey] = set()
    for gram in iter_byte_trigrams(data):
        seen.add(gram)
        if len(seen) > cap:
            break
    return len(seen)


# ---------------------------------------------------------------------------
# The gram plan
# ---------------------------------------------------------------------------


def index_grams(content: str) -> set[int]:
    """Grams as index maintenance stores them: the single folded stream."""
    return unique_code_grams(content, folded=True)


def plan_of(pattern: str, fixed_strings: bool = False) -> GramQuery:
    """The plan the matcher keeps for *pattern*, case-sensitive and unwrapped, as the index ladder reads it."""
    verifier = compile_verifier(pattern, fixed_strings=fixed_strings, word_regexp=False, case_mode="sensitive")
    return gram_query(verifier.gram_plan())


def plan_satisfied(query: GramQuery, grams: set[int]) -> bool:
    """The candidate predicate as grep evaluates it: AND needs every gram, OR takes any branch."""
    if isinstance(query, GramAny):
        return True
    if isinstance(query, GramAnd):
        return query.grams <= grams
    return any(plan_satisfied(branch, grams) for branch in query.branches)


def branch_gram_sets(query: GramQuery) -> set[frozenset[int]]:
    """The plan's variants as comparable gram sets (a lone AND is one variant)."""
    if isinstance(query, GramAnd):
        return {query.grams}
    assert isinstance(query, GramOr)
    sets: set[frozenset[int]] = set()
    for branch in query.branches:
        assert isinstance(branch, GramAnd)
        sets.add(branch.grams)
    return sets


def assert_no_false_negative(pattern: str, content: str, *, fixed_strings: bool = False) -> None:
    """The soundness law: content the matcher matches holds, folded, every gram of some branch of the plan."""
    verifier = compile_verifier(pattern, fixed_strings=fixed_strings, word_regexp=False, case_mode="sensitive")
    counts, _ = verifier.count_lines([content], cap=1, invert=False, budget=None)
    assert counts[0], f"test setup: the matcher must match {pattern!r} in {content!r}"
    assert plan_satisfied(gram_query(verifier.gram_plan()), index_grams(content)), (
        f"false negative: no variant of {pattern!r} satisfied by the index of {content!r}"
    )
