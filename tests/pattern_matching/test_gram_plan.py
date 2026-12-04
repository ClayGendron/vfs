"""The gram plan never rules out a body its matcher matches.

Random patterns, each compiled in every case mode with and without the word wrap, are checked against bodies
built to match them: wherever the matcher finds a line in a body, the body's folded grams hold every gram of some
branch of the plan the matcher keeps. Floors on what was tried keep the test from passing by trying nothing.
"""

from __future__ import annotations

import random
import warnings
from collections import Counter

import pytest

from tests.support.grep_patterns import (
    BODIES,
    CASE_MODES,
    ORBITS,
    SEED,
    body_round,
    drawn_patterns,
)
from tests.support.oracles.grams import index_grams
from vfs.models.code_grams import gram_fold_entries
from vfs.pattern_matching import PatternError, compile_verifier

# Each floor is the count printed under Python 3.13.18 lowered by about a tenth, and the per-kind
# floors by about a third, since another interpreter's sre may read a few patterns otherwise.
FLOORS = {
    "regex patterns admitted in some mode": 570,
    "fixed strings admitted in some mode": 114,
    "regex patterns with a matched body in some mode": 470,
    "pairs admitted": 3_700,
    "pairs with a matched body": 3_000,
    "pairs with a matched body, sensitive": 1_000,
    "pairs with a matched body, insensitive": 1_000,
    "pairs with a matched body, smart": 1_000,
    "pairs with a matched body, word wrap on": 1_300,
    "pairs with a matched body, word wrap off": 1_700,
    "bodies matched": 13_500,
    "pairs with a matched body whose plan requires a gram": 1_800,
    "matched bodies checked against a plan that requires a gram": 8_000,
}
KINDS = 33
KIND_MATCHED_FLOOR = 100
KIND_PLANNED_FLOOR = 40


@pytest.mark.slow
def test_no_plan_rules_out_a_body_its_matcher_matches() -> None:
    """Every matched body holds every gram of some branch of its plan, or the plan requires no gram.

    Guards a walk that requires text the matcher's reading does not guarantee: a literal left unfolded, a class
    read as fewer members, text under an optional repetition, adjacency kept across a repetition or an
    alternation's arms, a run that keeps its carriage returns.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)  # the gate's sre parse of a nested set
        tally, matched_kinds, planned_kinds, violations = _run()
    assert violations == []
    assert {name: tally[name] for name in FLOORS if tally[name] < FLOORS[name]} == {}, dict(tally)
    assert len(matched_kinds) == KINDS
    assert {kind: n for kind, n in matched_kinds.items() if n < KIND_MATCHED_FLOOR} == {}
    assert {kind: planned_kinds[kind] for kind in matched_kinds if planned_kinds[kind] < KIND_PLANNED_FLOOR} == {}


def test_the_hand_listed_orbits_are_the_matchers() -> None:
    """Each hand-listed orbit is one letter to the matcher ignoring case, and one key to the gram fold."""
    fold = dict(gram_fold_entries())
    for orbit in ORBITS:
        assert len({fold.get(ord(member), ord(member)) for member in orbit}) == 1, orbit
        for member in orbit:
            verifier = compile_verifier(member, fixed_strings=False, word_regexp=False, case_mode="insensitive")
            counts, _ = verifier.count_lines(list(orbit), cap=None, invert=False, budget=None)
            assert counts == [1] * len(orbit), (orbit, member)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _run() -> tuple[Counter[str], Counter[str], Counter[str], list[tuple[str, str, bool, str]]]:
    """Draw every pattern and its bodies, in the generator's order, and check each matched body against its plan."""
    rng = random.Random(SEED)
    tally: Counter[str] = Counter()
    matched_kinds: Counter[str] = Counter()
    planned_kinds: Counter[str] = Counter()
    violations: list[tuple[str, str, bool, str]] = []
    for node, fixed in drawn_patterns(rng):
        admitted_once = matched_once = False
        for case_mode in CASE_MODES:
            for word in (False, True):
                try:
                    verifier = compile_verifier(node.text, fixed_strings=fixed, word_regexp=word, case_mode=case_mode)
                except PatternError:
                    continue
                admitted_once = True
                tally["pairs admitted"] += 1
                insensitive = case_mode == "insensitive" or (
                    case_mode == "smart" and not any(ch.isupper() for ch in node.text)
                )
                bodies = [body_round(node.emit(rng, insensitive), rng) for _ in range(BODIES)]
                counts, _ = verifier.count_lines(bodies, cap=1, invert=False, budget=None)
                hits = [body for body, count in zip(bodies, counts, strict=True) if count]
                tally["bodies matched"] += len(hits)
                if not hits:
                    continue
                matched_once = True
                tally["pairs with a matched body"] += 1
                tally[f"pairs with a matched body, {case_mode}"] += 1
                tally[f"pairs with a matched body, word wrap {'on' if word else 'off'}"] += 1
                matched_kinds.update(node.kinds)
                plan = verifier.gram_plan()
                if plan is None:
                    continue
                tally["pairs with a matched body whose plan requires a gram"] += 1
                tally["matched bodies checked against a plan that requires a gram"] += len(hits)
                planned_kinds.update(node.kinds)
                for body in hits:
                    grams = index_grams(body)
                    if not any(set(branch) <= grams for branch in plan):
                        violations.append((node.text, case_mode, word, body))
        form = "fixed strings" if fixed else "regex patterns"
        tally[f"{form} admitted in some mode"] += admitted_once
        tally[f"{form} with a matched body in some mode"] += matched_once
    return tally, matched_kinds, planned_kinds, violations
