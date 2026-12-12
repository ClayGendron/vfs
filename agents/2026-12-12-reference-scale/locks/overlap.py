"""Reveal which rows a 10k overwrite holds while archiving. Clock an independent unpaused write."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path as LocalPath
from time import perf_counter_ns
from typing import TYPE_CHECKING, Any

from fixture import NAMED, B, emit, ensure, fixture, run, sqlite_busy
from inventory import TUPLES
from sqlalchemy import event
from sqlalchemy.util.concurrency import await_only
from waits import LABEL, Tap

from vfs.models import Entry
from vfs.paths import Path

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

    from vfs.storage.backends.database import DatabaseStorage


POINTS = {"entries": "UPDATE vfs_entries SET", "history": "UPDATE vfs_versions SET"}


class BatchTap(Tap):
    def __init__(self, schema: str | None) -> None:
        super().__init__(schema, "")
        self.paused = False
        self.pause = {key: asyncio.Event() for key in POINTS}
        self.resume = {key: asyncio.Event() for key in POINTS}
        self.tails = {}
        self.pages = dict.fromkeys(POINTS, 0)

    def after(self, _conn: Any, _cursor: Any, _statement: str, *_: Any) -> None:
        if LABEL.get() != "holder":
            return
        for mark, prefix in POINTS.items():
            if self.last["holder"].startswith(prefix):
                self.pages[mark] += 1
                stamp = perf_counter_ns()
                self.tails.setdefault(f"first_{mark}", stamp)
                self.tails[f"last_{mark}"] = stamp
                if self.paused and not self.pause[mark].is_set():
                    self.pause[mark].set()
                    await_only(self.resume[mark].wait())

    def checkin(self, *_: Any) -> None:
        if LABEL.get() == "holder":
            self.tails.setdefault("checkin", perf_counter_ns())


async def competing(
    store: DatabaseStorage,
    observer: Any,
    schema: str | None,
    tap: BatchTap,
    push: Callable[[], Coroutine[Any, Any, Any]],
    paths: list[Path],
    previous: list[str],
) -> dict[str, Any]:
    async def unchanged(path: Path, label: str) -> None:
        LABEL.set(label)
        status = ensure(await store.chmod(path=path, executable=False, authority=NAMED))
        assert status.rows[0].status == "unchanged"

    async def boundary(call: Coroutine[Any, Any, Any], *watched: asyncio.Task[Any]) -> Any:
        checkpoint = asyncio.create_task(call)
        done, _ = await asyncio.wait([checkpoint, *watched], return_when=asyncio.FIRST_COMPLETED)
        if checkpoint not in done:
            checkpoint.cancel()
            raise ValueError("call ended before probe", [t.result() for t in done])
        return checkpoint.result()

    data = {}
    contenders = []
    tap.paused = True
    tap.pages = dict.fromkeys(POINTS, 0)
    holder = asyncio.create_task(push())
    try:
        for mark, target in zip(POINTS, (paths[0], paths[-1]), strict=True):
            await boundary(tap.pause[mark].wait(), holder, *contenders)
            sample = [paths[0], paths[-1]]
            read = ensure(await store.read(paths=sample, authority=NAMED))
            assert [(r.path, r.content) for r in read.rows] == list(zip(sample, previous, strict=True))
            record = {"old_bodies_returned": len(read.rows)}
            if schema:
                modes = await observer.fetch(TUPLES, f"{schema}.vfs_entries", tap.pid["holder"])
                record["entry_locks"] = dict(modes)
                locked = sum(record["entry_locks"].values())
                if mark == "entries" and not 0 < locked < len(paths):
                    raise ValueError("need an overwrite with multiple PostgreSQL update pages", locked)
                if mark == "history":
                    assert locked == len(paths)
                await asyncio.create_task(unchanged(paths[-1] if mark == "entries" else B, "other"))
                record["nonconflicting_chmod"] = 1
                if contenders:
                    await boundary(tap.pin(observer, "entries", "holder"), holder, *contenders)
                    record["earlier_chmod_still_waiting"] = 1
                contenders.append(asyncio.create_task(unchanged(target, mark)))
                record.update(await boundary(tap.pin(observer, mark, "holder"), holder, *contenders))
                record["held_chmod"] = sum(not t.done() for t in contenders)
            else:
                record["busy"] = sqlite_busy(observer)
            data[mark] = record
            tap.resume[mark].set()
    finally:
        for gate in tap.resume.values():
            gate.set()
        await asyncio.gather(holder, *contenders)
    assert len(holder.result().rows) == len(paths)
    return data


async def trial(engine: str, n: int, size: int) -> dict[str, Any]:
    async with fixture(engine) as (store, observer, schema):
        paths = [Path(f"/d/p{i:05d}") for i in range(n)]

        def body(revision: int, index: int) -> str:
            return (f"edition {revision} item {index}\n" + "easy text for measurement\n" * (size // 20 + 1))[:size]

        def batch(revision: int) -> list[Entry]:
            return [Entry(path=p, content=body(revision, i)) for i, p in enumerate(paths)]

        created = ensure(await store.write(entries=batch(1), authority=NAMED))
        assert all(r.status == "created" and r.version == 1 for r in created.rows)
        del created
        await store._host.settle_statistics()
        tap = BatchTap(schema)
        tap.listen([store])
        event.listen(store.engine.sync_engine, "checkin", tap.checkin)

        async def push(expected: int) -> Any:
            data = batch(expected)
            LABEL.set("holder")
            tap.tails["call"] = perf_counter_ns()
            result = ensure(await store.write(entries=data, authority=NAMED))
            assert len(result.rows) == n and all(r.status == "updated" and r.version == expected for r in result.rows)
            return result

        emit(engine, "unpaused")
        await asyncio.create_task(push(2))
        end = tap.tails.pop("checkin")
        emit(engine, "ms to checkin", {k: round((end - v) / 1e6, 3) for k, v in tap.tails.items()})
        measured = tap.pages.copy()
        await store._host.settle_statistics()
        emit(engine, "paused")
        previous = [body(2, i) for i in (0, n - 1)]
        record = await competing(store, observer, schema, tap, lambda: push(3), paths, previous)
        assert measured == tap.pages
        read = ensure(await store.read(paths=[paths[0], paths[-1]], authority=NAMED))
        assert [r.content for r in read.rows] == [body(3, i) for i in (0, n - 1)]
        return {"n": n, "bytes_per_file": size, "update_calls": measured, "committed": len(read.rows), **record}


async def main(target: LocalPath, n: int, size: int) -> None:
    data = {}
    for engine in ("postgres", "sqlite"):
        data[engine] = await trial(engine, n, size)
        emit(engine, data[engine])
    (target / "overlap.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    run(main(LocalPath(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), seconds=400)
