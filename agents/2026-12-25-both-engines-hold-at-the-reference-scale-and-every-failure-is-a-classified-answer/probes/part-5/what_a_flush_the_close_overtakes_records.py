"""The close test's race, made to happen: the close gives up by the real clock while its first flush is in hand.

    timeout 110 uv run python what_a_flush_the_close_overtakes_records.py   (from the repository's root, by its path)

The body is the test's, ``test_a_close_out_of_budget_reads_lost_or_unknown_and_never_complete``, with one change: the first
flush is held at the start of its try until the close has cut the writer short, as a slow server holds it. The steps are
recorded in order. Prints steps, rows and states.
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from places import place as made

from tests import test_call_log_losses as t
from tests.support.kernel_store import Gate, SteppedClock
from vfs import AsyncVirtualFileSystem
from vfs.kernel_store.behind import FLUSH_ROWS, BehindWriter
from vfs.storage.backends.database import seams


async def run(engine: str, overtaken: bool) -> None:
    async with made(engine) as make:
        place = make().record_place
        with pytest.MonkeyPatch.context() as patch:
            mono, steps, cut = t._SteppedMonotonic(start=100.0), [], asyncio.Event()
            patch.setattr(t.deadline_module, "monotonic", mono)
            clock = SteppedClock(t.START)
            fs = AsyncVirtualFileSystem(storage=t._storage_for(place), close_timeout=4.0)
            fs._kernel_store.clock = clock
            account, kind = fs._call_log._account, fs._call_log._kind
            await fs.write(path="/a.txt", content="ok", authority=t.SYSTEM)
            await fs._kernel_store.drain()
            clock.step(5)
            gate, cut_short = Gate(), BehindWriter.cut_short

            def recorded_cut(writer):
                steps.append(f"cut short with {len(writer._buffer)} rows waiting and {len(writer._flight)} in hand")
                cut_short(writer)
                cut.set()

            async def before_try():
                steps.append("a try begins")
                if overtaken:
                    await cut.wait()

            async def before_commit():
                steps.append("a commit")
                mono.now += 60.0

            patch.setattr(BehindWriter, "cut_short", recorded_cut)
            with (
                seams.installed("kernel-store:before-flush", gate),
                seams.installed("kernel-store:before-try", before_try),
                seams.installed("kernel-store:before-commit", before_commit),
            ):
                batch = []
                for index in range(FLUSH_ROWS + 3):
                    at = t.START + timedelta(seconds=5, milliseconds=index)
                    batch.append(record := t._synthetic_call(at))
                    account.put_record(str(record["call_id"]), at)
                fs._kernel_store.put_behind(kind, batch)
                clock.step(60)
                closing = asyncio.ensure_future(fs.close())
                await t.turns_of_the_loop()
                gate.open()
                await closing
                task = fs._kernel_store._writer._task
                if task is not None:
                    with contextlib.suppress(Exception):
                        await task
        print(f"{engine}, overtaken={overtaken}")
        print("   steps: ", steps)
        [writer] = await t._fetch_writers(place)
        print("   writer:", {name: str(writer[name]) for name in ("ended_at", "rows_put", "rows_written", "rows_dropped")})
        print("   losses:", [(row["reason"], row["rows"]) for row in await t._fetch_losses(place)])
        found = await t._reader_query(place, t.START, t.START + timedelta(hours=1))
        print("   reader:", [(row["state"], row["reason"], row["rows"]) for row in found])


async def main() -> None:
    for engine in ("sqlite", "asyncpg"):
        for overtaken in (False, True):
            await run(engine, overtaken)


asyncio.run(main())
