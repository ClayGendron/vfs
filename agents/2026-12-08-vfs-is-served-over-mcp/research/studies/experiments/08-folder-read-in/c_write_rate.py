"""Probe C: how fast vfs's own write path takes a folder on SQLite, in 10,000-file batches.

Run: uv run python c_write_rate.py <tree-root> <database-file> [limit]

It reads the tree in byte order, builds one Entry a file, writes 10,000
entries a call as the system actor, then runs the full index pass, then
writes every batch a second time to see what an unchanged batch costs.
Statements are counted with a listener on the storage's own engine.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from collections import Counter
from pathlib import Path

from sqlalchemy import event

from vfs import Authority, Entry
from vfs.storage.backends.sqlite import SQLiteStorage

sys.path.insert(0, str(Path(__file__).parent))
from b_walk import ordered  # noqa: E402

BATCH = 10_000


class Statements:
    def __init__(self, storage: SQLiteStorage) -> None:
        self.count = 0
        self.kinds: Counter[str] = Counter()
        event.listen(storage.engine.sync_engine, "before_cursor_execute", self._seen)

    def _seen(self, conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001
        self.count += 1
        self.kinds[statement.lstrip().split(None, 1)[0].upper()] += 1

    def take(self) -> tuple[int, dict[str, int]]:
        count, kinds = self.count, dict(self.kinds)
        self.count = 0
        self.kinds.clear()
        return count, kinds


def batches(root: str, limit: int | None):
    batch: list[tuple[str, os.stat_result | None]] = []
    seen = 0
    for path, found in ordered(root):
        if found is None:
            continue
        batch.append((path, found))
        seen += 1
        if len(batch) == BATCH:
            yield batch
            batch = []
        if limit is not None and seen >= limit:
            break
    if batch:
        yield batch


async def main(root: str, database: str, limit: int | None) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(database + suffix).unlink(missing_ok=True)
    storage = SQLiteStorage(path=database)
    statements = Statements(storage)
    system = Authority.system()
    touched = await storage.first_touch()
    print("first touch ok", touched.success, "statements", statements.take()[0])

    total_files = total_bytes = 0
    read_seconds = build_seconds = write_seconds = 0.0
    overall = time.perf_counter()
    for number, batch in enumerate(batches(root, limit)):
        began = time.perf_counter()
        bodies = []
        for path, _ in batch:
            with open(root + path, "rb") as handle:
                bodies.append(handle.read().decode("utf-8"))
        read_done = time.perf_counter()
        entries = [Entry(path=path, content=body) for (path, _), body in zip(batch, bodies, strict=True)]
        build_done = time.perf_counter()
        answer = await storage.write(entries=entries, parents=True, authority=system)
        write_done = time.perf_counter()
        count, kinds = statements.take()
        read_seconds += read_done - began
        build_seconds += build_done - read_done
        write_seconds += write_done - build_done
        total_files += len(batch)
        total_bytes += sum(len(body) for body in bodies)
        print(
            f"batch {number}: files {len(batch)} ok {answer.success} read {read_done - began:.2f}s "
            f"entries {build_done - read_done:.2f}s write {write_done - build_done:.2f}s "
            f"statements {count} {kinds}"
        )
        if not answer.success:
            print("  errors", [str(error)[:200] for error in answer.errors[:3]])
            break
    took = time.perf_counter() - overall
    print(
        f"first read: files {total_files} bytes {total_bytes} in {took:.1f}s = {total_files / took:.0f} files/s; "
        f"read {read_seconds:.1f}s entries {build_seconds:.1f}s write {write_seconds:.1f}s"
    )
    print("database bytes after the writes", sum(os.path.getsize(database + s) for s in ("", "-wal") if os.path.exists(database + s)))

    began = time.perf_counter()
    rebuilt = await storage.rebuild()
    took = time.perf_counter() - began
    count, kinds = statements.take()
    print(f"rebuild: ok {rebuilt.success} in {took:.1f}s = {total_files / took:.0f} files/s statements {count} {kinds}")
    if not rebuilt.success:
        print("  errors", [str(error)[:300] for error in rebuilt.errors[:3]])
    print("database bytes after the rebuild", sum(os.path.getsize(database + s) for s in ("", "-wal") if os.path.exists(database + s)))

    began = time.perf_counter()
    again = await storage.refresh()
    took = time.perf_counter() - began
    count, kinds = statements.take()
    print(f"refresh with nothing dirty: ok {again.success} in {took:.2f}s statements {count} {kinds}")

    # The same batches once more: what the write path's own unchanged test costs when every file is re-read.
    began = time.perf_counter()
    unchanged_statements = 0
    writes = Counter()
    for batch in batches(root, limit):
        entries = []
        for path, _ in batch:
            with open(root + path, "rb") as handle:
                entries.append(Entry(path=path, content=handle.read().decode("utf-8")))
        answer = await storage.write(entries=entries, parents=True, authority=system)
        count, kinds = statements.take()
        unchanged_statements += count
        writes.update({kind: n for kind, n in kinds.items() if kind in {"INSERT", "UPDATE", "DELETE"}})
    took = time.perf_counter() - began
    print(
        f"second write of every batch, nothing changed: {took:.1f}s = {total_files / took:.0f} files/s "
        f"statements {unchanged_statements} of which changing {dict(writes)}"
    )
    await storage.close()


if __name__ == "__main__":
    asyncio.run(main(os.path.abspath(sys.argv[1]), sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else None))
