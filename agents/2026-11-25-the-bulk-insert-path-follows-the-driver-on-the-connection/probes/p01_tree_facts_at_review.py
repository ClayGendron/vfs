"""The facts of the tree the spec cites, read at the commit under review and on the three branches in flight.

Prints line numbers and counts only; reads git and files, writes nothing.

    uv run --no-sync python <this file>
"""

from __future__ import annotations

import pathlib
import re
import subprocess

REPO = pathlib.Path(__file__).resolve().parents[3]
DIALECTS = "src/vfs/storage/backends/database/dialects.py"
BRANCHES = (
    "origin/first-touch-creates-the-mounts-schema-and-names-a-privilege-refusal",
    "origin/a-commit-whose-connection-drops-answers-in-doubt",
    "origin/the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings",
)


def git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=REPO, capture_output=True, text=True, check=True).stdout


def lines_matching(path: str, pattern: str) -> list[int]:
    return [n for n, line in enumerate((REPO / path).read_text().splitlines(), 1) if re.search(pattern, line)]


def main() -> None:
    print("HEAD", git("rev-parse", "--short", "HEAD").strip())
    print("dialects.py lines:", len((REPO / DIALECTS).read_text().splitlines()))
    print(
        "  mode read from the profile:", lines_matching(DIALECTS, r"mode = profile_for\(dialect\.name\)\.bulk_insert")
    )
    print("  assert driver is not None:", lines_matching(DIALECTS, r"assert driver is not None"))
    print("  copy_records_to_table call:", lines_matching(DIALECTS, r"await driver\.copy_records_to_table"))
    print("  supports_values_update:", lines_matching(DIALECTS, r"^def supports_values_update"))
    print("  _COPY_PROLOGUE:", lines_matching(DIALECTS, r"^_COPY_PROLOGUE"))
    print(
        "  Bulk inserts banner, upsert_constructor:",
        lines_matching(DIALECTS, r"^# Bulk inserts|^def upsert_constructor"),
    )
    print(
        "  bulk helpers:", lines_matching(DIALECTS, r"^def _bulk_statement|^def _wrap_driver_error|^def _bulk_values")
    )
    engine = "src/vfs/storage/backends/database/engine.py"
    print(
        "engine.py lines:",
        len((REPO / engine).read_text().splitlines()),
        "allowlist entry:",
        lines_matching("tests/lint/allowlist.py", r"engine\.py"),
    )
    print(
        "core.py present:",
        (REPO / "src/vfs/storage/backends/database/core.py").exists(),
        "EngineCore:",
        lines_matching("src/vfs/storage/backends/database/core.py", r"^class EngineCore"),
    )
    print("kernel store insert_rows:", lines_matching("src/vfs/kernel_store/store.py", r"async def insert_rows"))
    print("kernel store copy spy:", lines_matching("tests/kernel_store/test_store.py", r"copy_records_to_table"))
    print(
        "conformance classes:",
        [
            l.strip()
            for l in (REPO / "tests/storage/test_conformance.py").read_text().splitlines()
            if l.startswith("class Test") and "Conformance(" in l
        ],
    )
    print(
        "Get Started lint:",
        lines_matching("tests/lint/test_code_shape.py", r"def test_get_started_names_the_postgres_extra"),
    )
    print(
        "plan_store skip message:",
        lines_matching("tests/support/storage_contract.py", r"the in-memory backend runs the SQLite engine"),
    )
    print("module line ceiling:", lines_matching("tests/lint/test_code_shape.py", r"^MODULE_LINE_CEILING"))
    base = len((REPO / DIALECTS).read_text().splitlines())
    added = 0
    for branch in BRANCHES:
        count = len(git("show", f"{branch}:{DIALECTS}").splitlines())
        added += count - base
        print(f"{branch}: dialects.py {count} lines ({count - base:+d})")
    print(f"dialects.py with all three branches, before this spec: {base + added}")


if __name__ == "__main__":
    main()
