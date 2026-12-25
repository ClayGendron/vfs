"""Which Postgres race tests pass, fail or never end over the prototype of the plugin beside this file.

    timeout 580 uv run python which_race_tests_wait_for_themselves.py 0-10 20-30

Each node runs in a process of its own. A test that commits a rival inside a verb's window, and awaits it there, waits
for itself once the verb holds the row the rival wants: the plugin's lock timeout ends that wait, and it is named here.
The words are ranges of node numbers.
"""

from __future__ import annotations

import asyncio
import os
import pathlib
import subprocess
import sys
import tempfile

import asyncpg

HERE = pathlib.Path(__file__).parent
SCHEMAS = pathlib.Path(tempfile.mkstemp()[1])
FILE = "tests/storage/database/test_races.py"
WANTED = (
    "TestReverseOrdering", "copy_child_collision", "replacing_move_and_copy", "replacing_transfer_destination",
    "refuses_a_required_delete_or_move", "refuses_a_required_covered_target", "a_cascade_leaves_no_row",
    "inside_a_restores_window", "mid_retention_pass", "mid_purge", "beneath_a_topology_root", "transfer_is_refused_where",
    "a_revoke_committed", "membership_removal_committed", "posture_tightening_committed", "moved_or_copied_across",
    "restored_row_carries", "only_a_create_waits", "landed_before_an_in_place_refusal", "TestRetentionSliceRaces",
    "locked_resolve", "mkedge_bursts",
)
ENV = {**os.environ, "PYTHONPATH": str(HERE), "PART_8_SCHEMAS": str(SCHEMAS), "VFS_TEST_POSTGRES_URL": "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"}
BASE = [sys.executable, "-m", "pytest", "-n", "0", "-q", "-p", "no:cacheprovider", "-p", "two_locking_reads_plugin"]


def run(node: str) -> str:
    env = {**ENV, "PART_8_PROTOTYPE": "1"}
    try:
        done = subprocess.run([*BASE, node], env=env, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "met the deadline"
    if done.returncode == 0:
        return "passes"
    if "lock timeout" in done.stdout or "vfs.unavailable" in done.stdout:
        return "waits for its own test"
    cause = [line for line in done.stdout.splitlines() if line.startswith("E  ")]
    return "fails: " + (cause[0][4:].strip()[:110] if cause else done.stdout[-110:])


def main() -> None:
    listed = subprocess.run([*BASE, "--collect-only", "-k", " or ".join(WANTED), FILE], env=ENV, capture_output=True, text=True, timeout=90)
    nodes = [line for line in listed.stdout.splitlines() if "::" in line and "postgres" in line]
    for number in (n for word in sys.argv[1:] for n in range(*map(int, word.split("-")))):
        if number < len(nodes):
            print(f"- {run(nodes[number])} | `{nodes[number].partition('::')[2]}`", flush=True)
    names = [line.split() for line in SCHEMAS.read_text().splitlines()]
    asyncio.run(drop({n for what, n in names if what == "made"} - {n for what, n in names if what == "dropped"}))


async def drop(schemas: set[str]) -> None:
    conn = await asyncpg.connect(ENV["VFS_TEST_POSTGRES_URL"].replace("+asyncpg", ""))
    for schema in schemas:
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    await conn.close()


main()
