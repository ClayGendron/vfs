"""When does the write a stopped run had in flight land: before its caller is answered, or after?

A program writes one file through vfs's own ``write``, over SQLite in a file whose commit is held for 1 s, and
the run is stopped 0.4 s after that commit began. Two orders are tried: the cancelled run is never awaited, and
it is awaited where it has made a verb call. The stop is a deadline, then a cancel of the caller, then a second
cancel that arrives during the wait. The last line says whether any file call came before wasiverse's start of
the run had returned.

Run from the repository: uv run --no-sync --with wasiverse==0.1.0 python <this file>
"""

from __future__ import annotations

import asyncio
import tempfile
import time

import aiosqlite
import wasiverse
import wasiverse._run as wasiverse_run
from sqlalchemy import Engine, event
from wasiverse import Errno, Mount, Stat

from vfs import AsyncVirtualFileSystem
from vfs.catalogue import LeftToolTasks
from vfs.storage.backends.database import DatabaseStorage

HOLD = BODY_SENT = False
BEGUN = asyncio.Event()
real_commit, real_start = aiosqlite.Connection.commit, wasiverse_run.start
order: list[str] = []


async def held_commit(self):
    global BODY_SENT
    if HOLD and BODY_SENT:
        BODY_SENT = False
        BEGUN.set()
        await asyncio.sleep(1)
    await real_commit(self)


@event.listens_for(Engine, "before_cursor_execute")
def note_the_body(connection, cursor, statement, *rest):
    """The commit held is the write's own: the next one after its body is sent, not the call log's."""
    global BODY_SENT
    BODY_SENT = BODY_SENT or statement.startswith("INSERT INTO vfs_content")


def noted_start(call):
    run = real_start(call)
    order.append("started")
    return run


aiosqlite.Connection.commit = held_commit
wasiverse_run.start = noted_start


class OneFolder:
    """A writable folder ``/work`` whose write is the file system's verb, counted as the meter counts it."""

    def __init__(self, fs):
        self.fs, self.charged = fs, 0

    async def stat(self, path):
        order.append("file call")
        return Stat("dir") if path in ("/", "/work") else Errno.ENOENT

    async def list(self, path):
        return []

    async def read(self, path):
        return Errno.ENOENT

    async def write(self, path, body):
        self.charged += 1
        await self.fs.write(path=path, content=body.decode())


async def refused(self, *args):
    return Errno.EACCES


for name in ("mkdir", "remove", "rmdir", "rename", "set_times"):
    setattr(OneFolder, name, refused)


async def settled(task):
    """Wait until *task* ends; a cancel that arrives meanwhile is kept and raised after."""
    kept = None
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError as exc:
            kept = exc
    if kept is not None:
        raise kept


async def within(start, folder, left, *, waits):
    task = asyncio.ensure_future(start())
    stop = asyncio.ensure_future(BEGUN.wait())

    async def let_go():
        task.cancel()
        if waits and folder.charged:
            await settled(task)
        else:
            left.track(task, "awk")

    try:
        await asyncio.wait({task, stop}, return_when=asyncio.FIRST_COMPLETED)
        await asyncio.wait({task}, timeout=0.4)
    except asyncio.CancelledError:
        await let_go()
        raise
    await let_go()
    return "deadline"


async def case(name, *, waits, cancels=0):
    global HOLD, BEGUN
    BEGUN, left = asyncio.Event(), LeftToolTasks()
    with tempfile.TemporaryDirectory() as folder:
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/a.db"))
        await fs.mkdir("/work")
        provider = OneFolder(fs)
        program = 'BEGIN{print "x" > "/work/new"; close("/work/new"); while (1) ;}'
        HOLD = True
        caller = asyncio.ensure_future(
            within(
                lambda: wasiverse.run_async("awk", [program], mounts=[Mount(provider, "/", writable=True)]),
                provider,
                left,
                waits=waits,
            )
        )
        await BEGUN.wait()
        begun = time.monotonic()
        for _ in range(cancels):
            await asyncio.sleep(0.2)
            caller.cancel()
        try:
            answer = await caller
        except asyncio.CancelledError:
            answer = "cancelled"
        waited = time.monotonic() - begun
        HOLD = False
        at_answer = (await fs.stat("/work/new")).success
        await asyncio.sleep(1.5)
        later = (await fs.stat("/work/new")).success
        verdict = "LANDED AFTER THE ANSWER" if later and not at_answer else "the answer was the last word"
        print(
            f"{name}: {answer} {waited:.1f} s after the commit began; the file is there {at_answer}, then {later}: {verdict}"
        )
        await fs.close()


async def main():
    await case("never awaited, a deadline          ", waits=False)
    await case("never awaited, a cancel            ", waits=False, cancels=1)
    await case("awaited once charged, a deadline   ", waits=True)
    await case("awaited once charged, a cancel     ", waits=True, cancels=1)
    await case("awaited once charged, two cancels  ", waits=True, cancels=2)
    runs = " ".join(order).split("started")
    print("file calls before wasiverse's start returned:", runs[0].count("file call"), "over", len(runs) - 1, "runs")


asyncio.run(main())
