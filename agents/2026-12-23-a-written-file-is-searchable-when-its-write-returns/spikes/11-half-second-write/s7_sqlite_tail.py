"""Where a SQLite write's long tail comes from, in the load run's mix with no vectors stored: which phase holds the time.

    uv run python s7_sqlite_tail.py sqlite|postgres
"""

from __future__ import annotations

import asyncio
import os
import sys

import kit
import s1_where_time_goes as timed  # its import wraps the phases
import s4_prototype as load


async def main(engine: str) -> None:
    storage, fs, provider = await load.opened(engine, "middle")
    wal = kit.SCRATCH / "s11.db-wal"
    sizes: list[int] = []

    async def watch() -> None:
        while True:
            sizes.append(wal.stat().st_size if wal.exists() else 0)
            await asyncio.sleep(0.5)

    out: dict = {"engine": engine, "runs": {}}
    for turn in (1, 2):
        assert (await storage.refresh()).success
        timed.PHASES.clear()
        sizes.clear()
        beat = asyncio.create_task(watch())
        row = await load.run(storage, fs, provider, law="middle", weather="clear", settled=False, turn=turn)
        beat.cancel()
        count = row["writes"]["n"]
        out["runs"][turn] = {
            "writes": row["writes"], "reads": row["reads"], "phase mean ms": {k: round(v / count * 1e3, 1) for k, v in sorted(timed.PHASES.items())},
            "log MB, median and most": [round(sorted(sizes)[len(sizes) // 2] / 1e6, 1), round(max(sizes) / 1e6, 1)], "load": os.getloadavg()[0],
        }  # fmt: skip
        print(out["runs"][turn], flush=True)
    await fs.close()
    kit.save(f"s7_{engine}", out)
    await kit.drop(engine)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
