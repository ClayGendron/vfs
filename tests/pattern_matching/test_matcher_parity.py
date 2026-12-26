"""Engine/oracle matcher parity and the shared language gate.

The shared Rust core is the match authority; the ``re``-based oracle in
``tests/support/oracles/matcher.py`` is its readable twin. These rows
pin two facts: both return identical hits over a case battery
(parity), and the gate refuses each out-of-language pattern with its
message.
"""

from __future__ import annotations

import random

import pytest

from tests.support.oracles.matcher import _PureMatcher, pure_verifier
from vfs.pattern_matching import ContentMatcher, PatternError, compile_verifier, split_lines


def rust_verifier(pattern: str, **kwargs) -> ContentMatcher:
    """Compile on the engine."""
    return compile_verifier(pattern, **kwargs)


# (pattern, kwargs) cases; every one must behave identically on the
# engine and the oracle over every corpus body.
CASES: tuple[tuple[str, dict], ...] = (
    ("needle", {}),
    ("needle", {"case_mode": "insensitive"}),
    ("Needle", {"case_mode": "smart"}),
    ("needle", {"case_mode": "smart"}),
    ("a.b", {"fixed_strings": True}),
    ("if (x < 0)", {"fixed_strings": True}),
    ("cat", {"word_regexp": True}),
    ("TODO|FIXME", {}),
    ("ext[234]", {}),
    ("[^x]y", {}),
    ("^inc", {}),
    ("end$", {}),
    (".*needle.*", {}),
    (r"static\s+int", {}),
    (r"\bword\b", {}),
    (r"x*", {}),
    ("^$", {}),
    (r"mutex_lock\(&", {}),
    (r"\w+_probe", {}),
    ("café", {}),
    ("καλημέρα", {"case_mode": "insensitive"}),
    ("[a-z]+_probe", {}),
    (r"a[\x00-\x20]b", {}),
    ("$", {}),
)

BODIES: tuple[str, ...] = (
    "",
    "needle",
    "one\nneedle\nthree\n",
    "no hit here\n",
    "NEEDLE\nNeedle\nneedle",
    "a.b axb a-b\n",
    "if (x < 0) {\n",
    "cat concatenate cats\n",
    "TODO: fix\nnothing\nFIXME later\n",
    "ext2 ext3 ext4 ext5 context\n",
    "xy yy\nxx\n",
    "inc a\n#inc b\ninc c",
    "the end\nend of it\n",
    "static  int x;\nstatic\nint y;\n",
    "word\nwords\nsword\n",
    "\n\n\n",
    "a\r\nb\r\n",
    "mutex_lock(&lock);\n",
    "usb_probe helper_probe2\n",
    "café au lait\nΚΑΛΗΜΈΡΑ κόσμε\n",  # noqa: RUF001
    "x" * 5000 + "\nneedle at end",
    "abc",  # unterminated: `$` matches only zero-width at end-of-text
    "hé\nwörld🚀\nplain é\n",
    # Longer bodies, whose anchors and empty lines hit the first line, the last and some between.
    "\n".join(f"line{i}" for i in range(1, 41)) + "\n",
    "\n".join("inc word end" if i in (1, 17, 33, 36) else f"filler {i}" for i in range(1, 37)) + "\n",
    "\n".join("" if i in (17, 33) else f"l{i}" for i in range(1, 37)) + "\n",
)

MODES: tuple[dict, ...] = (
    {"before": 0, "after": 0, "cap": None, "invert": False},
    {"before": 1, "after": 2, "cap": None, "invert": False},
    {"before": 0, "after": 0, "cap": 2, "invert": False},
    {"before": 0, "after": 0, "cap": None, "invert": True},
)


class TestEngineParity:
    """Identical hits and counts from the engine and the oracle across the battery."""

    @pytest.mark.parametrize(("pattern", "kwargs"), CASES, ids=[c[0] for c in CASES])
    def test_hits_and_counts_identical(self, pattern: str, kwargs: dict) -> None:
        options = {"fixed_strings": False, "word_regexp": False, "case_mode": "sensitive", **kwargs}
        rust = rust_verifier(pattern, **options)
        pure = pure_verifier(pattern, **options)
        for mode in MODES:
            rust_rows, rust_done = rust.hit_lines(BODIES, budget=None, **mode)
            pure_rows, pure_done = pure.hit_lines(BODIES, budget=None, **mode)
            assert (rust_rows, rust_done) == (pure_rows, pure_done), (pattern, mode)
            counts = {"cap": mode["cap"], "invert": mode["invert"]}
            assert rust.count_lines(BODIES, budget=None, **counts) == pure.count_lines(BODIES, budget=None, **counts)

    def test_bytes_bodies_match_text_bodies_on_both_engines(self) -> None:
        encoded = [body.encode("utf-8") for body in BODIES]
        for pattern, kwargs in CASES:
            options = {"fixed_strings": False, "word_regexp": False, "case_mode": "sensitive", **kwargs}
            rust = rust_verifier(pattern, **options)
            pure = pure_verifier(pattern, **options)
            for mode in MODES:
                truth, done = rust.hit_lines(BODIES, budget=None, **mode)
                assert done is True, (pattern, mode)
                for engine in (rust, pure):
                    assert engine.hit_lines(encoded, budget=None, **mode) == (truth, True), (pattern, mode)
                counts = {"cap": mode["cap"], "invert": mode["invert"]}
                count_truth = rust.count_lines(BODIES, budget=None, **counts)
                for engine in (rust, pure):
                    assert engine.count_lines(encoded, budget=None, **counts) == count_truth, (pattern, mode)

    def test_mixed_batches_verify_each_body_by_its_own_spelling(self) -> None:
        rust = rust_verifier("é", fixed_strings=False, word_regexp=False, case_mode="sensitive")
        pure = pure_verifier("é", fixed_strings=False, word_regexp=False, case_mode="sensitive")
        mixed = ["hé one\nmiss\n", "hé two\n".encode(), b"miss\n", "hé three"]
        for engine in (rust, pure):
            rows, done = engine.hit_lines(mixed, before=0, after=0, cap=None, invert=False, budget=None)
            assert done is True
            assert [[span[2] for span in row] for row in rows] == [[1], [1], [], [1]]
            assert [span[3] for row in rows for span in row] == ["hé one", "hé two", "hé three"]

    def test_pure_per_line_and_whole_text_paths_agree(self) -> None:
        # `[^x]y` walks as newline-capable (per-line path), `xy` does not
        # (whole-text path); both must equal the authority on shared cases.
        for pattern in ("[^x]y", "xy"):
            rust = rust_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
            pure = pure_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
            assert isinstance(pure, _PureMatcher)
            rows_r, _ = rust.hit_lines(BODIES, before=0, after=0, cap=None, invert=False, budget=None)
            rows_p, _ = pure.hit_lines(BODIES, before=0, after=0, cap=None, invert=False, budget=None)
            assert rows_r == rows_p, pattern

    def test_exhausted_budget_reports_incomplete(self) -> None:
        bodies = ["needle\n"] * 64
        verifier = rust_verifier("needle", fixed_strings=False, word_regexp=False, case_mode="sensitive")
        counts, completed = verifier.count_lines(bodies, cap=None, invert=False, budget=0.0)
        assert completed is False
        assert len(counts) == len(bodies)
        rows, completed = verifier.hit_lines(bodies, before=0, after=0, cap=None, invert=False, budget=0.0)
        assert completed is False
        assert len(rows) == len(bodies)

    def test_the_authority_finishes_the_backtracking_shape_within_budget(self) -> None:
        # The linear engine needs no rescue: same shape, same budget,
        # complete answer.
        body = "\n".join("a" * 20 for _ in range(64))
        verifier = rust_verifier("(a+)+bcd", fixed_strings=False, word_regexp=False, case_mode="sensitive")
        counts, completed = verifier.count_lines([body], cap=None, invert=False, budget=0.05)
        assert counts == [0]
        assert completed is True


REFUSALS: tuple[tuple[str, str], ...] = (
    (r"(a)\1", "backreferences are not supported"),
    (r"a(?=b)", "look-around assertions are not supported"),
    (r"a(?<!b)c", "look-around assertions are not supported"),
    (r"(?>ab)", "atomic groups are not supported"),
    (r"a*+", "possessive quantifiers are not supported"),
    (r"(?P<g>a)(?(g)b|c)", "conditional groups are not supported"),
    ("\\Aroot", r"the text anchor \\A is not supported; use \^"),
    (r"end\Z", r"the text anchor \\Z is not supported; use \$"),
    ("(?a)x", r"the ASCII flag \(\?a\) is not supported"),
    ("(?a:x)", r"the ASCII flag \(\?a\) is not supported"),
    ("a\nb", "pattern matches a line terminator"),
    (r"x[\n]y", "pattern matches a line terminator"),
    ("x[\\n-\\n]y", "pattern matches a line terminator"),
    (r"[bad", "unterminated"),
)


class TestLanguageGate:
    """The gate refuses each pattern outside the language with its own message."""

    @pytest.mark.parametrize(("pattern", "message"), REFUSALS, ids=[repr(c[0]) for c in REFUSALS])
    def test_engine_side_refuses(self, pattern: str, message: str) -> None:
        with pytest.raises(PatternError, match=message):
            rust_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")

    def test_fixed_string_newline_is_refused_not_silent(self) -> None:
        with pytest.raises(PatternError, match="line terminator"):
            pure_verifier("a\nb", fixed_strings=True, word_regexp=False, case_mode="sensitive")

    def test_a_spelling_the_walk_cannot_see_is_refused_by_the_engine(self) -> None:
        # sre resolves \N{...} to its literal before the walk; the crate
        # has no such spelling, and its refusal surfaces as PatternError.
        with pytest.raises(PatternError, match="escape"):
            rust_verifier(r"\N{BULLET}", fixed_strings=False, word_regexp=False, case_mode="sensitive")

    def test_classes_that_merely_admit_a_newline_are_served(self) -> None:
        # A class admitting \n among other members is in-language on both
        # sides; only a class that matches nothing else is refused.
        for pattern in (r"[\nx]y", r"[^\nx]y", "[^ab]y"):
            rust_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")
            pure_verifier(pattern, fixed_strings=False, word_regexp=False, case_mode="sensitive")


def _today_windows(lines: int, hits: list[int], before: int, after: int) -> set[int]:
    """The lines today's overlapping windows cover, for the partition check."""
    return {n for hit in hits for n in range(max(1, hit - before), min(lines, hit + after) + 1)}


def test_overlapping_context_regions_partition_the_windows() -> None:
    rng = random.Random(20261107)
    engine = rust_verifier("x", fixed_strings=False, word_regexp=False, case_mode="sensitive")
    oracle = pure_verifier("x", fixed_strings=False, word_regexp=False, case_mode="sensitive")
    for _ in range(200):
        body = "\n".join("".join(rng.choice("xy") for _ in range(rng.randint(0, 3))) for _ in range(rng.randint(1, 40)))
        line_count = len(split_lines(body))
        for before in range(4):
            for after in range(4):
                for cap in (None, 1, 2):
                    for invert in (False, True):
                        kwargs = {"before": before, "after": after, "cap": cap, "invert": invert, "budget": None}
                        [ours], _ = engine.hit_lines([body], **kwargs)
                        [theirs], _ = oracle.hit_lines([body], **kwargs)
                        assert ours == theirs, (body, kwargs)
                        covered: list[int] = []
                        for start, end, hit, _content in ours:
                            assert start <= hit <= end
                            covered.extend(range(start, end + 1))
                        assert len(covered) == len(set(covered)), (body, kwargs)
                        windows = _today_windows(line_count, [hit for _, _, hit, _ in ours], before, after)
                        assert set(covered) == windows, (body, kwargs)
