"""Hold the shell reference page's corpus counts to the corpus.

`documentation/reference/shell.md` says how many recorded scripts the shell's
corpus holds, how many of them a differential fuzzer found, and how many pass.
Each count is read here from `tests/shell/cases` and
`tests/shell/known_failures.txt`, which the corpus test keeps exact, and
`tests/shell/test_page_counts.py` fails when the page says otherwise.

    uv run python scripts/shell_page_counts.py          # print the counts; exit 1 when the page differs
    uv run python scripts/shell_page_counts.py --fix    # write the counts into the page
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parent.parent
CASES = REPO / "tests" / "shell" / "cases"
KNOWN_FAILURES = REPO / "tests" / "shell" / "known_failures.txt"
PAGE = REPO / "documentation" / "reference" / "shell.md"

# The sentences of "How Closely It Follows Bash" that carry the counts, one group per number.
COUNTS_RE = re.compile(
    r"a corpus of (?P<total>[\d,]+) scripts,"
    r".*?(?P<found>[\d,]+) of them found by a differential fuzzer"
    r".*?(?P<passing>[\d,]+) of the (?P<total_again>[\d,]+) pass; the other (?P<failing>[\d,]+) are listed",
    re.S,
)


class Counts(NamedTuple):
    """What the corpus holds, as the page states it."""

    total: int
    found: int
    passing: int
    failing: int


# ---------------------------------------------------------------------------
# Counting and rendering
# ---------------------------------------------------------------------------


def corpus_counts() -> Counts:
    """The corpus's counts: every case script, those under `found/`, and those listed as failing."""
    total = sum(1 for _ in CASES.rglob("*.sh"))
    found = sum(1 for _ in (CASES / "found").glob("*.sh"))
    failing = sum(1 for line in KNOWN_FAILURES.read_text().splitlines() if line.strip() and not line.startswith("#"))
    return Counts(total=total, found=found, passing=total - failing, failing=failing)


def with_counts(page: str, counts: Counts) -> str:
    """`page` with its corpus counts set to `counts`; a page without the sentences is refused."""
    match = COUNTS_RE.search(page)
    if match is None:
        raise ValueError(f"{PAGE.name} no longer states the corpus counts in the form this script reads")
    values = {
        "total": counts.total,
        "found": counts.found,
        "passing": counts.passing,
        "total_again": counts.total,
        "failing": counts.failing,
    }
    out = page[: match.start()]
    cursor = match.start()
    for group in ("total", "found", "passing", "total_again", "failing"):
        out += page[cursor : match.start(group)] + f"{values[group]:,}"
        cursor = match.end(group)
    return out + page[cursor:]


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fix", action="store_true", help="write the corpus's counts into the page")
    args = parser.parse_args()
    counts = corpus_counts()
    page = PAGE.read_text()
    wanted = with_counts(page, counts)
    summary = f"{counts.total:,} scripts, {counts.found:,} found, {counts.passing:,} pass, {counts.failing:,} listed"
    sys.stdout.write(f"{summary}\n")
    if wanted == page:
        return 0
    if args.fix:
        PAGE.write_text(wanted)
        sys.stdout.write(f"wrote {PAGE.relative_to(REPO)}\n")
        return 0
    sys.stdout.write(f"{PAGE.relative_to(REPO)} states other counts; run with --fix\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
