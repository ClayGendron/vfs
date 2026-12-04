"""A pytest plugin that runs tests/models/test_code_grams.py as each landing would leave the code beneath it.

Landing 1: the gram stream folds through the matcher's orbits. Landing 2: also, the plan is the walk's over the
matcher's parse (the prototype of p05), a pattern the verb refuses raises, and the soundness helper asks the matcher
and not Python re whether a body matches. A test that fails under a landing is one the landing changes or deletes.

    PYTHONPATH=<this directory> P06_LANDING=1 P06_WALK=<p05 build dir> uv run --no-sync pytest \
        -p p06_the_gram_tests_under_each_landing -p no:cacheprovider -n 0 -q --no-cov tests/models/test_code_grams.py
"""

from __future__ import annotations

import os
import subprocess

import vfs.models.code_grams as code_grams
from vfs.pattern_matching.grep import PatternError, _escape_fixed, compile_verifier

BINARY = os.path.join(os.environ["P06_WALK"], "release", "walkproto")
TABLE = subprocess.run([BINARY, "table"], capture_output=True, text=True, check=True, timeout=30).stdout
FOLD = {int(source, 16): int(image, 16) for source, image in (line.split() for line in TABLE.splitlines())}
LANDING = int(os.environ["P06_LANDING"])


class Refused(Exception):
    """The verb refuses the pattern, so no plan is ever asked for."""


def fold_content(content: str) -> str:
    return content.translate(FOLD)


code_grams.fold_content = fold_content

if LANDING == 2:
    WALK = subprocess.Popen([BINARY, "plan"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def build_code_gram_query(pattern: str, *, fixed_strings: bool = False) -> code_grams.GramQuery:
        try:
            compile_verifier(pattern, fixed_strings=fixed_strings, word_regexp=False, case_mode="sensitive")
        except PatternError as exc:
            raise Refused(f"{pattern!r}: {exc}") from exc
        assert WALK.stdin is not None and WALK.stdout is not None
        text = _escape_fixed(pattern) if fixed_strings else pattern
        WALK.stdin.write(f"0 {text.encode().hex()}\n")
        WALK.stdin.flush()
        answer = WALK.stdout.readline().strip()
        if answer == "NONE":
            return code_grams.GramAny()
        branches = [code_grams.GramAnd(frozenset(int(g) for g in b.split(","))) for b in answer.split(";")]
        return branches[0] if len(branches) == 1 else code_grams.GramOr(tuple(branches))

    code_grams.build_code_gram_query = build_code_gram_query

    def pytest_collection_finish(session: object) -> None:
        import tests.models.test_code_grams as tests  # noqa: PLC0415  (the module exists only once collected)

        def assert_no_false_negative(pattern: str, content: str, *, fixed_strings: bool = False) -> None:
            verifier = compile_verifier(pattern, fixed_strings=fixed_strings, word_regexp=False, case_mode="sensitive")
            counts, _ = verifier.count_lines([content], cap=1, invert=False, budget=None)
            assert counts[0], f"test setup: the matcher must match {pattern!r} in {content!r}"
            query = code_grams.build_code_gram_query(pattern, fixed_strings=fixed_strings)
            assert tests.plan_satisfied(query, tests.index_grams(content)), f"false negative: {pattern!r}"

        tests.assert_no_false_negative = assert_no_false_negative
