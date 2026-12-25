"""For each spec, plan and part whose head says it is not built, print what the tree and the history say.

One line a file: of the tests it names, how many are in ``tests/`` today and how many of those were not there
when the file was first committed; the same for the files of the code it names; and the pull requests that
changed its directory, or named it, after that commit. The counts are evidence for a reader and decide
nothing by themselves. The history of this checkout begins at 2026-12-05, so an older file counts as first
committed there.
"""

from __future__ import annotations

import re
import subprocess
from functools import cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
AGENTS = REPO / "agents"
UNBUILT = re.compile(r"nothing (?:in it |of this unit |here )?is built|is not built|not yet built|unbuilt", re.IGNORECASE)
TODAY = "2026-12-25"
BASE = "0b0dbfda"
TEST = re.compile(r"\btest_[a-z0-9_]{6,}")
PLACE = re.compile(r"\b(?:src|tests|scripts|crates|documentation)/[\w./-]+\.(?:py|rs|md|toml|sh)\b")


def git(*words: str) -> str:
    return subprocess.run(["git", *words], cwd=REPO, capture_output=True, text=True, check=False).stdout


@cache
def tests_at(commit: str) -> frozenset[str]:
    found = git("grep", "-hoE", r"def test_[a-z0-9_]+", commit, "--", "tests", "crates")
    return frozenset(line.removeprefix("def ") for line in found.splitlines())


@cache
def files_at(commit: str) -> frozenset[str]:
    return frozenset(git("ls-tree", "-r", "--name-only", commit).splitlines())


def pulls(text: str) -> str:
    return " ".join(f"#{number}" for number in sorted(set(re.findall(r"\(#(\d+)\)", text)), key=int)) or "none"


def main() -> None:
    for directory in sorted(AGENTS.iterdir()):
        if not directory.is_dir() or directory.name[:10] >= TODAY:
            continue
        for page in sorted([*directory.glob("spec.md"), *directory.glob("plan.md"), *directory.glob("part-*.md")]):
            text = page.read_text(encoding="utf-8")
            if not UNBUILT.search("\n".join(text.splitlines()[:6])):
                continue
            first = git("log", "--diff-filter=A", "--format=%H", BASE, "--", str(page.relative_to(REPO))).split()[-1]
            tests = {name for name in TEST.findall(text) if not name.endswith("_") and f"{name}.py" not in text}
            places = set(PLACE.findall(text))
            here, there = tests & tests_at(BASE), places & files_at(BASE)
            touched = pulls(git("log", "--format=%s", f"{first}..{BASE}", "--", str(directory.relative_to(REPO))))
            named = pulls(git("log", "--format=%s", "-F", f"--grep={directory.name}", f"{first}..{BASE}"))
            print(
                f"- `{page.relative_to(AGENTS)}`: tests {len(tests)} named, {len(here)} here,"
                f" {len(here - tests_at(first))} new; files {len(places)} named, {len(there)} here,"
                f" {len(there - files_at(first))} new; directory changed by {touched}; named by {named}"
            )


main()
