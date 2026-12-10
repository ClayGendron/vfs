"""The shell reference page states the corpus's counts as the corpus holds them.

`scripts/shell_page_counts.py` reads the counts and writes them into the page;
this test borrows it, so the counting is written once.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "shell_page_counts.py"
_SPEC = importlib.util.spec_from_file_location("shell_page_counts", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
shell_page_counts = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(shell_page_counts)


def test_the_page_states_the_corpus_counts() -> None:
    counts = shell_page_counts.corpus_counts()
    page = shell_page_counts.PAGE.read_text()
    assert shell_page_counts.with_counts(page, counts) == page, (
        f"the page should say {counts.total:,} scripts, {counts.found:,} found by the fuzzer, "
        f"{counts.passing:,} passing and {counts.failing:,} listed; "
        "run `uv run python scripts/shell_page_counts.py --fix`"
    )


def test_the_counts_add_up() -> None:
    counts = shell_page_counts.corpus_counts()
    assert counts.passing + counts.failing == counts.total
    assert 0 < counts.found < counts.total


def test_a_page_without_the_counts_is_refused() -> None:
    counts = shell_page_counts.corpus_counts()
    with pytest.raises(ValueError, match="corpus counts"):
        shell_page_counts.with_counts("no counts here", counts)
