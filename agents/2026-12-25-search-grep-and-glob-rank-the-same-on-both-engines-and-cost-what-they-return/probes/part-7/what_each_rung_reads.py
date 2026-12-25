"""What the exact rung and the wide rung read for one scope, by its share of the store and by how its files rank.

SQLite, 20,000 files of one chunk, each holding the word. `even`: the scope's files rank like the rest. `last`: every
file outside the scope ranks above every file inside it. The rule of part 7, patched in memory. Counts only.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path as DiskPath

sys.path.insert(0, os.path.dirname(__file__))
import the_rule_in_memory as rule

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage

SYSTEM = Authority.system()
COUNTS = rule.install()
FILES = 20_000


async def main() -> None:
    print("# What each rung reads\n\nOutput of [what_each_rung_reads.py](what_each_rung_reads.py) at `0b0dbfda`, run on 2026-12-25.\n")
    print("| Files in the scope | How they rank | Exact rung: chunk ids read, ranks resolved | Wide rung: last depth, ranks resolved, rounds | Same ten |")
    print("|---|---|---|---|---|")
    for how in ("even", "last"):
        with tempfile.TemporaryDirectory() as home:
            storage = SQLiteStorage(path=DiskPath(home) / "a.db")
            fs = AsyncVirtualFileSystem(storage=storage)
            shares = {"/s/half": 10_000, "/s/tenth": 2_000, "/s/hundredth": 200, "/s/thousandth": 20}
            made: list[Entry] = []
            at = 0
            for folder, count in {**shares, "/rest": FILES - sum(shares.values())}.items():
                for i in range(count):
                    at += 1
                    spread = (at * 7_919) % 97
                    pad = spread if how == "even" else (spread + 200 if folder != "/rest" else spread)
                    made.append(Entry(path=f"{folder}/f{i}.txt", content=f"refund {'pad ' * pad}{at}"))
            for start in range(0, FILES, 5_000):
                assert (await fs.write(made[start : start + 5_000], parents=True, authority=SYSTEM)).success
            assert (await storage.rebuild()).success
            for folder, count in shares.items():
                rule.Scope.folders = [folder]
                cells, tens = [], []
                for floor in (FILES, 0):
                    rule.FLOOR = floor
                    COUNTS.reset()
                    result = await fs.search("refund", paths=[folder], authority=SYSTEM)
                    assert not [e for e in result.errors if str(e.severity) != "info"], result.errors
                    tens.append([r.path for r in result.rows])
                    cells.append((COUNTS.chunk_ids, COUNTS.ranks, COUNTS.depths))
                exact, wide = cells
                print(
                    f"| {count:,} of {FILES:,} | {how} | {exact[0]:,}, {exact[1]:,} "
                    f"| {wide[2][-1]:,}, {wide[1]:,}, {len(wide[2])} | {tens[0] == tens[1]} |"
                )
            await fs.close()


asyncio.run(main())
