"""How often a close leaves SQLite's side files, and how many connections are open when it returns.

    timeout 900 uv run python what_a_close_leaves_beside_a_sqlite_file.py

First plain ``sqlite3``: two connections of one file, closed one after the other and at the same moment. Then
``fs.close()``, whose storage and kernel store each close an engine on the one file: today, today with two driver closes
held until both are asked for, and with the two disposals taking turns. Prints counts only.
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

import aiosqlite.core
from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, SQLiteStorage
from vfs.storage.backends.database.core import EngineCore


def two_plain(together: bool) -> tuple[str, ...]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "one.db"
        made = [sqlite3.connect(path, isolation_level=None, check_same_thread=False) for _ in range(2)]
        made[0].execute("PRAGMA journal_mode=WAL")
        made[0].execute("CREATE TABLE t (n)")
        made[1].execute("INSERT INTO t VALUES (1)")
        gate = threading.Barrier(2)

        def close(connection):
            if together:
                gate.wait()
            connection.close()

        threads = [threading.Thread(target=close, args=(one,)) for one in made]
        for thread in threads:
            thread.start()
            if not together:
                thread.join()
        for thread in threads:
            thread.join()
        return tuple(sorted(item.suffix for item in Path(folder).iterdir()))


async def through_vfs() -> tuple[tuple[str, ...], int]:
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=str(Path(folder) / "one.db"))
        fs = AsyncVirtualFileSystem(storage=storage)
        store, still_open = fs._kernel_store, 0

        def count(engine):
            def opened(*_):
                nonlocal still_open
                still_open += 1

            def closed(*_):
                nonlocal still_open
                still_open -= 1

            event.listen(engine.sync_engine, "connect", opened)
            event.listen(engine.sync_engine, "close", closed)
            event.listen(engine.sync_engine, "close_detached", closed)

        count(storage.engine)
        count(store.engine)
        await fs.write(path="/a.txt", content="kept")
        await store.drain()
        await fs.close()
        return tuple(sorted(item.suffix for item in Path(folder).iterdir())), still_open


class Pairs:
    """Holds a driver's connection close until another is asked for on another thread, or a moment has passed."""

    def __init__(self) -> None:
        self.met, self._waiting, self._lock = 0, None, threading.Lock()
        queue_it = aiosqlite.core.Connection._execute

        async def _execute(connection, function, *args, **kwargs):
            if function.__name__ == "close" and isinstance(getattr(function, "__self__", None), sqlite3.Connection):
                close = function

                def function() -> None:
                    self.pair()
                    close()

            return await queue_it(connection, function, *args, **kwargs)

        aiosqlite.core.Connection._execute = _execute

    def pair(self) -> None:
        with self._lock:
            other, self._waiting = self._waiting, None
            if other is None:
                mine = self._waiting = threading.Event()
        if other is not None:
            self.met += 1
            other.set()
            return
        # Spun and not waited on, so that both closes start as near one moment as two threads can.
        until = time.monotonic() + 0.1
        while not mine.is_set() and time.monotonic() < until:
            pass
        if not mine.is_set():
            with self._lock:
                self._waiting = None if self._waiting is mine else self._waiting


async def main() -> None:
    for together in (False, True):
        print("two plain connections", "at one moment:" if together else "one after another:",
              dict(Counter(two_plain(together) for _ in range(600))))
    runs = 200
    print("fs.close() today, 60 runs, (files, connections open):",
          dict(Counter([await through_vfs() for _ in range(60)])))
    pairs = Pairs()
    print(f"the same, with two driver closes let go at one moment, {runs} runs:",
          dict(Counter([await through_vfs() for _ in range(runs)])), "pairs met:", pairs.met)
    pairs.met = 0
    turn, dispose = asyncio.Lock(), EngineCore.close

    async def in_turn(self):
        async with turn:
            await dispose(self)

    EngineCore.close = in_turn
    print(f"fs.close() with the disposals in turn, 60 runs:",
          dict(Counter([await through_vfs() for _ in range(60)])), "pairs met:", pairs.met)


asyncio.run(main())
