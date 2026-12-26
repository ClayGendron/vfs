"""The entries of ``/bin`` a process stores in its root storage: what its start writes and what it names."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import select

import vfs.base as base_module
import vfs.catalogue as catalogue_module
from tests.support.base_doubles import RecorderStorage
from tests.support.database_helpers import _waits_out_every_lock
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Decision,
    InMemoryStorage,
    Step,
    StoredTool,
    ToolText,
    VirtualFileSystem,
    policy,
    tool,
)
from vfs.authority import Principal
from vfs.base import TOOLS_RETRY_SECONDS
from vfs.base import TOOLS_START_WAIT_MS as SHIPPED_START_WAIT_MS
from vfs.catalogue import differing, shipped_catalogue
from vfs.deadline import (
    Deadline,
    current_read_budget,
    current_row_ceiling,
    current_stored_path_budget,
    read_budget,
    row_ceiling,
    stored_path_budget,
)
from vfs.models import Entry
from vfs.models.version import measure_text
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Run, Severity, classified, refused
from vfs.shell import run_line
from vfs.storage import SupportsToolEntries, TransportError
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.tools import TOOLS_LOGGER

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable

BIN = Path("/bin")


@tool
def shout(text: str) -> str:
    """Shout a text back in capitals."""
    return text.upper()


def _marked(text: str) -> StoredTool:
    return StoredTool(kind="file", content_hash=measure_text(text).content_hash, executable=True, tool=True)


def _stored_as_written(catalogue) -> dict[str, StoredTool]:
    return {str(catalogue.entries[name].face): _marked(catalogue.entries[name].manual) for name in catalogue.names}


def test_an_entrys_hash_is_the_hash_its_manual_measures() -> None:
    catalogue = shipped_catalogue().with_added(shout)
    for name in ("grep", "shout"):
        entry = catalogue.entries[name]
        assert entry.content_hash == measure_text(entry.manual).content_hash


def test_a_fresh_storage_differs_at_every_entry() -> None:
    catalogue = shipped_catalogue().with_added(shout)
    plan = differing(catalogue, {})
    assert [text.path for text in plan.texts] == [str(path) for path in catalogue.paths]
    assert plan.texts[catalogue.names.index("shout")] == ToolText("/bin/shout", catalogue.entries["shout"].manual)
    assert plan.over_scripts == ()
    assert plan.directories == ()


def test_a_storage_as_written_differs_nowhere() -> None:
    catalogue = shipped_catalogue().with_added(shout)
    assert differing(catalogue, _stored_as_written(catalogue)) == ((), (), ())


def test_only_the_entries_that_differ_are_planned() -> None:
    catalogue = shipped_catalogue().with_added(shout)
    stored = _stored_as_written(catalogue)
    stored["/bin/grep"] = stored["/bin/grep"]._replace(content_hash="0" * 64)
    stored["/bin/wc"] = stored["/bin/wc"]._replace(executable=False)
    stored["/bin/cat"] = stored["/bin/cat"]._replace(tool=False)
    del stored["/bin/ls"]
    stored["/bin/shout"] = StoredTool(kind="directory", content_hash=None, executable=False, tool=False)
    plan = differing(catalogue, stored)
    assert sorted(text.path for text in plan.texts) == ["/bin/cat", "/bin/grep", "/bin/ls", "/bin/wc"]
    assert plan.over_scripts == ("/bin/cat",)
    assert plan.directories == ("/bin/shout",)


def test_a_stored_path_the_catalogue_does_not_hold_is_left() -> None:
    catalogue = shipped_catalogue()
    stored = _stored_as_written(catalogue)
    stored["/bin/gone"] = _marked("an old tool")
    assert differing(catalogue, stored) == ((), (), ())


# ---------------------------------------------------------------------------
# The start: once a catalogue, before the first call that can see /bin
# ---------------------------------------------------------------------------


class _Spied:
    """Counts the root storage's reads and writes of tool entries, and can hold or fail the write."""

    def __init__(self, storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch) -> None:
        self.storage = storage
        self.reads = 0
        self.writes = 0
        self.hold: asyncio.Event | None = None
        self.fail: ResultError | None = None
        self.read_tools = storage.stored_tools
        self.write_tools = storage.write_tools
        monkeypatch.setattr(storage, "stored_tools", self._stored_tools)
        monkeypatch.setattr(storage, "write_tools", self._write_tools)

    async def _stored_tools(self, paths):
        self.reads += 1
        return await self.read_tools(paths)

    async def _write_tools(self, texts):
        self.writes += 1
        if self.hold is not None:
            await self.hold.wait()
        if self.fail is not None:
            return refused("write", self.fail)
        return await self.write_tools(texts)


def _file_system(monkeypatch: pytest.MonkeyPatch, **kwargs) -> tuple[AsyncVirtualFileSystem, _Spied]:
    storage = InMemoryStorage()
    spied = _Spied(storage, monkeypatch)
    fs = AsyncVirtualFileSystem(storage=storage, **kwargs)
    fs.add_tool(shout)
    return fs, spied


async def test_the_constructor_keeps_tools_on_a_root_that_can() -> None:
    storage = InMemoryStorage()
    refused_before = await storage.write_tools([ToolText("/bin/shout", "Shout.")])
    assert [error.kind for error in refused_before.errors] == [ErrorKind.invalid]
    fs = AsyncVirtualFileSystem(storage=storage)
    written = await storage.write_tools([ToolText("/bin/shout", "Shout.")])
    assert written.success
    await fs.close()


async def test_a_start_writes_every_entry_once_and_marks_it(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    await fs._tools_ready()
    stored = await spied.read_tools(["/bin/shout", "/bin/grep"])
    assert isinstance(stored, dict)
    assert stored["/bin/shout"].tool and stored["/bin/shout"].executable
    assert stored["/bin/grep"].content_hash == shipped_catalogue().entries["grep"].content_hash
    await fs._tools_ready()
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


async def test_the_first_calls_share_one_start(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    await asyncio.gather(*(fs._tools_ready() for _ in range(20)))
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


async def test_the_start_is_no_part_of_the_call_that_makes_it() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    fs.add_tool(shout)
    session = await fs.session("thread-7", principal="ann")
    assert (await session.ls("/")).success
    versions = storage._host.tables.versions
    async with storage._host.engine.connect() as conn:
        written_by = set((await conn.execute(select(versions.c.call_id))).scalars())
    # The versions of /bin are the file system's own: no call of the log is theirs.
    assert written_by == {None}
    await fs.close()


async def test_a_callers_budgets_do_not_reach_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    held: list[tuple[object, ...]] = []
    read_tools = spied.read_tools

    async def stored_tools(paths):
        held.append((current_read_budget(), current_row_ceiling(), current_stored_path_budget()))
        return await read_tools(paths)

    monkeypatch.setattr(spied, "read_tools", stored_tools)
    # Eight bytes hold /bin/cat and refuse /bin/shout, so a start under the caller's ceiling stores nothing.
    with read_budget(1), row_ceiling(1), stored_path_budget(8):
        await fs._tools_ready()
    assert held == [(None, None, None)]
    stored = await spied.storage.stored_tools(["/bin/shout"])
    assert isinstance(stored, dict) and stored["/bin/shout"].tool
    await fs.close()


async def test_a_warm_start_writes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    await fs._tools_ready()
    second = AsyncVirtualFileSystem(storage=spied.storage)
    second.add_tool(shout)
    await second._tools_ready()
    assert (spied.reads, spied.writes) == (2, 1)
    await fs.close()


async def test_a_failed_start_warns_once_and_is_tried_again_after_a_minute_or_a_new_catalogue(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs, spied = _file_system(monkeypatch)
    now = [100_000]
    fs._tools_clock = lambda: now[0]
    spied.fail = classified(ErrorKind.backend_unavailable, BIN, detail="the disk is gone")
    with caplog.at_level(logging.WARNING, logger=TOOLS_LOGGER.name):
        await fs._tools_ready()
    warnings_logged = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings_logged) == 1
    assert "the disk is gone" in warnings_logged[0].getMessage()
    assert f"{len(shipped_catalogue().names) + 1} entries" in warnings_logged[0].getMessage()
    now[0] += TOOLS_RETRY_SECONDS * 1000 - 1
    await fs._tools_ready()
    assert spied.reads == 1
    now[0] += 1
    spied.fail = None
    await fs._tools_ready()
    assert (spied.reads, spied.writes) == (2, 2)
    spied.fail = classified(ErrorKind.backend_unavailable, BIN, detail="gone again")

    @tool
    def whisper(text: str) -> str:
        """Whisper a text back in small letters."""
        return text.lower()

    fs.add_tool(whisper)
    await fs._tools_ready()
    assert spied.reads == 3
    spied.fail = None
    fs.add_tool(_echo_tool())
    await fs._tools_ready()
    assert (spied.reads, spied.writes) == (4, 4)
    await fs.close()


def _echo_tool():
    @tool
    def echo_back(text: str) -> str:
        """Echo a text back as it came."""
        return text

    return echo_back


async def test_a_start_that_raises_is_a_failed_start(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs, spied = _file_system(monkeypatch)

    async def broken(paths):
        raise OSError("the socket closed")

    monkeypatch.setattr(spied.storage, "stored_tools", broken)
    with caplog.at_level(logging.WARNING, logger=TOOLS_LOGGER.name):
        await fs._tools_ready()
    assert any("the socket closed" in record.getMessage() for record in caplog.records)
    await fs.close()


async def test_a_read_the_storage_refuses_is_a_failed_start(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs, spied = _file_system(monkeypatch)

    async def refusing(paths):
        return classified(ErrorKind.backend_unavailable, BIN, detail="no read today")

    monkeypatch.setattr(spied.storage, "stored_tools", refusing)
    with caplog.at_level(logging.WARNING, logger=TOOLS_LOGGER.name):
        await fs._tools_ready()
    assert any("no read today" in record.getMessage() for record in caplog.records)
    await fs.close()


async def test_a_call_waits_on_a_slow_start_at_most_its_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 10)
    fs, spied = _file_system(monkeypatch)
    spied.hold = asyncio.Event()
    await fs._tools_ready()
    while spied.writes == 0:
        await asyncio.sleep(0)
    stored = await spied.read_tools(["/bin/shout"])
    assert stored == {}
    spied.hold.set()
    await asyncio.gather(*fs._tools_running)
    await fs._tools_ready()
    stored = await spied.read_tools(["/bin/shout"])
    assert isinstance(stored, dict)
    assert "/bin/shout" in stored
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


def _starts_waited_on(fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch) -> list[asyncio.Task[None]]:
    """The start each wait of a call was on, one item a wait, from now on."""
    waited: list[asyncio.Task[None]] = []
    real = asyncio.wait

    async def wait(tasks, **kwargs):
        waited.extend(task for task in tasks if fs._tools_start is not None and task is fs._tools_start[1])
        return await real(tasks, **kwargs)

    monkeypatch.setattr(asyncio, "wait", wait)
    return waited


@pytest.mark.parametrize("ending", ["stored", "failed"])
async def test_a_start_that_outlasts_a_calls_wait_is_waited_on_by_no_later_call(
    monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    fs, spied = _file_system(monkeypatch)
    now = [100_000]
    fs._tools_clock = lambda: now[0]
    waited = _starts_waited_on(fs, monkeypatch)
    spied.hold = asyncio.Event()
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 10)
    for _ in range(3):
        assert (await fs.ls("/", authority=SYSTEM)).success
    assert len(waited) == 1
    if ending == "failed":
        spied.fail = classified(ErrorKind.backend_unavailable, BIN, detail="the disk is gone")
    spied.hold.set()
    await asyncio.gather(*fs._tools_running)
    spied.fail = None
    # The next start is a new one, so a call waits on it: after a new tool, or a minute after a failure.
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 600_000)
    if ending == "failed":
        now[0] += TOOLS_RETRY_SECONDS * 1000
    else:
        fs.add_tool(other)
    assert (await fs.stat(f"/bin/{'shout' if ending == 'failed' else 'other'}", authority=SYSTEM)).success
    assert len(waited) == 2
    assert waited[0] is not waited[1]
    await fs.close()


@pytest.mark.parametrize("first", ["ls", "grep"])
async def test_beside_a_held_writer_the_first_listing_waits_the_shipped_bound_and_no_other_read_waits(
    first: str, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Guards how long a read may wait on a writer: a second, once a start, and never for a plain ``read``.

    A rival holds SQLite's writer, so the start that stores ``/bin`` cannot end, however long the machine
    takes. The bound is read off the timers the reads set on the event loop, whatever call sets them, and each
    timer fires at once, so each read then answers from what is stored. The bound is the shipped one, taken
    as this module is imported, before the run lifts it for every other test.
    """
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", SHIPPED_START_WAIT_MS)
    storage = SQLiteStorage(path=tmp_path / "held.db")
    _waits_out_every_lock(storage)
    assert (await storage.write(entries=[Entry(path=Path("/f.txt"), content="lantern")], authority=SYSTEM)).success
    fs = AsyncVirtualFileSystem(storage=storage, log=False)
    waits: list[float] = []
    loop, reader = asyncio.get_running_loop(), asyncio.current_task()
    call_at, clock, held = loop.call_at, loop.time, loop.time()

    def lapse(when: float, callback: Callable[..., object], *args: object, **kwargs: Any) -> asyncio.TimerHandle:
        # Only a timer of the reader's own task: the start it waits on sets some of its own.
        if asyncio.current_task() is reader:
            waits.append(round(when - held, 6))
            when = clock()
        return call_at(when, callback, *args, **kwargs)

    unstored = ("/dev", "/f.txt", "/home", "/mcp", "/trash")
    reads = {
        "ls": (lambda: fs.ls("/", authority=SYSTEM), unstored),
        "grep": (lambda: fs.grep("lantern", allow_scan=True, authority=SYSTEM), ("/f.txt",)),
        "tree": (lambda: fs.tree("/", authority=SYSTEM), unstored),
        "glob": (lambda: fs.glob("*.txt", authority=SYSTEM), ("/f.txt",)),
        "search": (lambda: fs.search("lantern", authority=SYSTEM), ("/f.txt",)),
        "stat": (lambda: fs.stat("/bin", authority=SYSTEM), ()),
        "read": (lambda: fs.read("/f.txt", authority=SYSTEM), ("/f.txt",)),
    }
    rival = sqlite3.connect(tmp_path / "held.db", isolation_level=None)
    try:
        # A read that waited with no bound would hang here: this ends it, so the rival is let go.
        async with asyncio.timeout(60):
            monkeypatch.setattr(loop, "call_at", lapse)
            # The reader's clock stands still, so a delay read off a timer is the bound and no time that passed.
            monkeypatch.setattr(loop, "time", lambda: held if asyncio.current_task() is reader else clock())
            rival.execute("BEGIN IMMEDIATE")
            assert (await fs.read("/f.txt", authority=SYSTEM)).one().content == "lantern"
            assert (waits, fs._tools_start) == ([], None)
            for verb in (first, *reads):
                call, stored = reads[verb]
                answer = await call()
                assert (answer.success, answer.paths) == (verb != "stat", stored), verb
                assert waits == [1.0], verb
            assert len(fs._tools_running) == 1
            rival.execute("ROLLBACK")
            await asyncio.gather(*fs._tools_running)
            assert (await fs.ls("/", authority=SYSTEM)).paths == ("/bin", *unstored)
    finally:
        rival.close()
        await fs.close()


async def test_each_call_that_waits_beside_another_waits_the_bound_and_the_next_does_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, spied = _file_system(monkeypatch)
    waited = _starts_waited_on(fs, monkeypatch)
    spied.hold = asyncio.Event()
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 10)
    await asyncio.gather(fs._tools_ready(), fs._tools_ready())
    assert len(waited) == 2
    await fs._tools_ready()
    assert len(waited) == 2
    spied.hold.set()
    await fs.close()


async def test_a_call_cancelled_in_its_wait_leaves_the_next_call_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    waited = _starts_waited_on(fs, monkeypatch)
    spied.hold = asyncio.Event()
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 600_000)
    leaving = asyncio.create_task(fs._tools_ready())
    while spied.writes == 0:
        await asyncio.sleep(0)
    leaving.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leaving
    staying = asyncio.create_task(fs._tools_ready())
    while len(waited) == 1 and not staying.done():
        await asyncio.sleep(0)
    assert len(waited) == 2
    spied.hold.set()
    await staying
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).success
    await fs.close()


async def test_a_cancelled_caller_leaves_the_start_running(monkeypatch: pytest.MonkeyPatch) -> None:
    # The wait is made long, so a slow first touch of the schema cannot end it before the cancel.
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 600_000)
    fs, spied = _file_system(monkeypatch)
    spied.hold = asyncio.Event()
    waiter = asyncio.create_task(fs._tools_ready())
    while spied.writes == 0:
        await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    spied.hold.set()
    await fs._tools_ready()
    stored = await spied.read_tools(["/bin/shout"])
    assert isinstance(stored, dict)
    assert "/bin/shout" in stored
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


async def test_a_start_names_a_directory_and_a_script_at_a_tools_path(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs, spied = _file_system(monkeypatch)

    async def standing(paths):
        stored = await spied.read_tools(paths)
        assert isinstance(stored, dict)
        stored["/bin/shout"] = StoredTool(kind="directory", content_hash=None, executable=False, tool=False)
        stored["/bin/wc"] = StoredTool(kind="file", content_hash="0" * 64, executable=True, tool=False)
        return stored

    monkeypatch.setattr(spied.storage, "stored_tools", standing)
    with caplog.at_level(logging.WARNING, logger=TOOLS_LOGGER.name):
        await fs._tools_ready()
    messages = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert len(messages) == 1
    assert "/bin/shout" in messages[0]
    assert "/bin/wc" in messages[0]
    stored = await spied.read_tools(["/bin/shout", "/bin/wc"])
    assert isinstance(stored, dict)
    assert list(stored) == ["/bin/wc"]
    await fs.close()


async def test_a_read_only_root_is_not_written_and_warns_once(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs, spied = _file_system(monkeypatch, permissions="read")
    with caplog.at_level(logging.WARNING, logger=TOOLS_LOGGER.name):
        await fs._tools_ready()
        await fs._tools_ready()
    messages = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert len(messages) == 1
    assert f"{len(shipped_catalogue().names) + 1} entries" in messages[0]
    assert spied.writes == 0
    await fs.close()


async def test_a_masked_write_is_a_root_not_written(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch, deny_ops=["write"])
    await fs._tools_ready()
    assert spied.writes == 0
    await fs.close()


async def test_a_root_that_keeps_no_tools_starts_nothing() -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs._tools_ready()
    assert not isinstance(storage, SupportsToolEntries)
    assert fs._tools_start is None
    await fs.close()


async def test_a_closed_file_system_starts_nothing_and_ends_a_start_running(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    spied.hold = asyncio.Event()
    waiter = asyncio.create_task(fs._tools_ready())
    while spied.writes == 0:
        await asyncio.sleep(0)
    await fs.close()
    await waiter
    assert fs._tools_start is not None
    assert fs._tools_start[1].cancelled()
    await fs._tools_ready()
    assert spied.reads == 1


# ---------------------------------------------------------------------------
# remove_tool: awaited, and the entry goes to the trash first
# ---------------------------------------------------------------------------


def _counting_deletes(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch, answer: ResultError | None = None
) -> list[Path]:
    deleted: list[Path] = []
    real = storage.delete

    async def delete(**kwargs):
        deleted.append(kwargs["path"])
        if answer is not None:
            return refused("delete", answer)
        return await real(**kwargs)

    monkeypatch.setattr(storage, "delete", delete)
    return deleted


async def test_remove_tool_moves_the_entry_to_the_trash(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    await fs._tools_ready()
    await fs.remove_tool("shout")
    assert "shout" not in fs._catalogue.entries
    assert await spied.read_tools(["/bin/shout"]) == {}
    restored = await spied.storage.restore(path=Path("/bin/shout"), authority=Authority.system())
    assert restored.success
    await fs.close()


async def test_remove_tool_of_an_entry_never_written_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    deleted = _counting_deletes(spied.storage, monkeypatch)
    await fs.remove_tool("shout")
    assert deleted == [Path("/bin/shout")]
    assert "shout" not in fs._catalogue.entries
    await fs.close()


async def test_remove_tool_on_a_read_only_root_swaps_the_catalogue_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch, permissions="read")
    deleted = _counting_deletes(spied.storage, monkeypatch)
    await fs.remove_tool("shout")
    assert deleted == []
    assert "shout" not in fs._catalogue.entries
    await fs.close()


async def test_a_root_that_keeps_no_tools_takes_no_tool_and_removes_none() -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    with pytest.raises(ValueError, match="no tool is kept by this file system's root storage, RecorderStorage"):
        fs.add_tool(shout)
    assert fs.tools() == ()
    with pytest.raises(ValueError):
        await fs.remove_tool("shout")
    assert [call for call in storage.calls if call[0] == "delete"] == []
    await fs.close()


async def test_remove_tool_raises_by_what_the_storage_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    refusal = classified(ErrorKind.permission_denied, Path("/bin/shout"), detail="not yours to remove")
    _counting_deletes(spied.storage, monkeypatch, refusal)
    with pytest.raises(ValueError, match="not yours to remove"):
        await fs.remove_tool("shout")
    assert "shout" in fs._catalogue.entries
    failure = classified(ErrorKind.unavailable, Path("/bin/shout"), detail="the disk is gone")
    _counting_deletes(spied.storage, monkeypatch, failure)
    with pytest.raises(ConnectionError, match="the disk is gone"):
        await fs.remove_tool("shout")
    assert "shout" in fs._catalogue.entries

    async def broken(**kwargs):
        raise TransportError("the socket closed")

    monkeypatch.setattr(spied.storage, "delete", broken)
    with pytest.raises(ConnectionError, match="the socket closed"):
        await fs.remove_tool("shout")
    assert "shout" in fs._catalogue.entries
    await fs.close()


async def test_remove_tool_refuses_a_shipped_name_before_anything_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    deleted = _counting_deletes(spied.storage, monkeypatch)
    with pytest.raises(ValueError, match="shipped"):
        await fs.remove_tool("grep")
    assert deleted == []
    await fs.close()
    with pytest.raises(ValueError, match="closed"):
        await fs.remove_tool("shout")


def test_the_sync_class_removes_a_tool_on_its_loop() -> None:
    with VirtualFileSystem() as fs:
        fs.add_tool(shout)
        fs.remove_tool("shout")
        assert fs.tools() == ()


async def test_remove_tool_during_a_start_leaves_no_entry_live(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 10)
    fs, spied = _file_system(monkeypatch)
    spied.hold = asyncio.Event()
    assert (await fs.stat("/bin", authority=SYSTEM)).errors[0].kind is ErrorKind.not_found
    removing = asyncio.create_task(fs.remove_tool("shout"))
    await asyncio.sleep(0)
    assert not removing.done()
    spied.hold.set()
    await removing
    assert "shout" not in fs._catalogue.entries
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).errors[0].kind is ErrorKind.not_found
    assert (await fs.stat("/bin/grep", authority=SYSTEM)).success
    await fs.close()


@tool
def other(text: str) -> str:
    """Another tool."""
    return text


async def test_a_start_begun_during_a_removals_delete_writes_no_removed_entry_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    fs.add_tool(shout)
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).success
    fs.add_tool(other)
    delete_held, read_held = asyncio.Event(), asyncio.Event()
    real_delete, real_read = storage.delete, storage.stored_tools

    async def delete(**kwargs):
        await delete_held.wait()
        return await real_delete(**kwargs)

    async def stored_tools(paths):
        await read_held.wait()
        return await real_read(paths)

    monkeypatch.setattr(storage, "delete", delete)
    monkeypatch.setattr(storage, "stored_tools", stored_tools)
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 10)
    removing = asyncio.create_task(fs.remove_tool("shout"))
    await asyncio.sleep(0)
    looking = asyncio.create_task(fs.stat("/bin/other", authority=SYSTEM))
    await asyncio.sleep(0)
    delete_held.set()
    await removing
    assert "shout" not in fs._catalogue.entries
    read_held.set()
    await looking
    await asyncio.gather(*fs._tools_running)
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).errors[0].kind is ErrorKind.not_found
    assert (await fs.stat("/bin/other", authority=SYSTEM)).success
    await fs.close()


async def test_a_removal_cancelled_after_its_delete_leaves_the_tool_listed_and_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).success
    deleted = asyncio.Event()
    real = spied.storage.delete

    async def delete(**kwargs):
        await real(**kwargs)
        deleted.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(spied.storage, "delete", delete)
    removing = asyncio.create_task(fs.remove_tool("shout"))
    await deleted.wait()
    assert await spied.read_tools(["/bin/shout"]) == {}
    removing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await removing
    assert [descriptor.name for descriptor in fs.tools()] == ["shout"]
    ran = await fs.exec("/bin/shout", ["--text", "x"], authority=SYSTEM)
    assert ran.success, ran.errors
    assert ran.stdout.strip() == "X"
    await fs.close()


async def test_a_start_that_read_an_entry_before_a_cancelled_removals_delete_is_compared_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).success
    fs.add_tool(other)
    delete_held, deleted, read, read_held = (asyncio.Event() for _ in range(4))
    real_delete, real_read = spied.storage.delete, spied.storage.stored_tools

    async def delete(**kwargs):
        await delete_held.wait()
        await real_delete(**kwargs)
        deleted.set()
        await asyncio.Event().wait()

    async def stored_tools(paths):
        found = await real_read(paths)
        read.set()
        await read_held.wait()
        return found

    monkeypatch.setattr(spied.storage, "delete", delete)
    monkeypatch.setattr(spied.storage, "stored_tools", stored_tools)
    removing = asyncio.create_task(fs.remove_tool("shout"))
    await asyncio.sleep(0)
    looking = asyncio.create_task(fs.stat("/bin/other", authority=SYSTEM))
    await read.wait()
    delete_held.set()
    await deleted.wait()
    removing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await removing
    read_held.set()
    await looking
    assert (await fs.exec("/bin/shout", ["--text", "x"], authority=SYSTEM)).success
    await fs.close()


async def test_a_removal_cancelled_beside_another_of_its_name_leaves_no_entry_live(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).success
    deleted: asyncio.Queue[None] = asyncio.Queue()
    answered = asyncio.Event()
    real = spied.storage.delete

    async def delete(**kwargs):
        found = await real(**kwargs)
        deleted.put_nowait(None)
        await answered.wait()
        return found

    monkeypatch.setattr(spied.storage, "delete", delete)
    leaving = asyncio.create_task(fs.remove_tool("shout"))
    await deleted.get()
    staying = asyncio.create_task(fs.remove_tool("shout"))
    await deleted.get()
    leaving.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leaving
    assert (await fs.stat("/bin/grep", authority=SYSTEM)).success
    answered.set()
    await staying
    assert fs.tools() == ()
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).errors[0].kind is ErrorKind.not_found
    await fs.close()


# ---------------------------------------------------------------------------
# The routing: which calls await the start
# ---------------------------------------------------------------------------

SYSTEM = Authority.system()


async def test_a_call_that_cannot_see_bin_starts_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.write(path="/docs/a", content="a", parents=True, authority=SYSTEM)).success
    assert (await fs.read("/docs/a", authority=SYSTEM)).success
    assert (await fs.ls("/docs", authority=SYSTEM)).success
    assert (spied.reads, spied.writes) == (0, 0)
    assert fs._tools_start is None
    await fs.close()


async def test_the_first_call_that_can_see_bin_waits_on_one_start(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    answers = await asyncio.gather(*(fs.stat("/bin/shout", authority=SYSTEM) for _ in range(20)))
    assert all(answer.success and answer.rows[0].path == "/bin/shout" for answer in answers)
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(lambda fs: fs.ls("/", authority=SYSTEM), id="ls-root"),
        pytest.param(lambda fs: fs.glob("/**/sh*", authority=SYSTEM), id="glob-unscoped"),
        pytest.param(lambda fs: fs.grep("Shout", authority=SYSTEM), id="grep-unscoped"),
        pytest.param(lambda fs: fs.search("shout a text", authority=SYSTEM), id="search-unscoped"),
        pytest.param(lambda fs: fs.write(path="/bin/hi", content="echo hi", authority=SYSTEM), id="write"),
        pytest.param(lambda fs: fs.edit("/bin/shout", "Shout", "Yell", authority=SYSTEM), id="edit"),
        pytest.param(lambda fs: fs.chmod("/bin/shout", executable=False, authority=SYSTEM), id="chmod"),
        pytest.param(lambda fs: fs.copy("/bin/shout", "/docs/shout", authority=SYSTEM), id="copy"),
        pytest.param(lambda fs: fs.move("/bin/shout", "/docs/shout", authority=SYSTEM), id="move"),
        pytest.param(lambda fs: fs.grant("/bin/shout", "bob", "read", authority=SYSTEM), id="grant"),
    ],
)
async def test_every_verb_that_can_see_bin_awaits_the_start(monkeypatch: pytest.MonkeyPatch, call) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.mkdir("/docs", authority=SYSTEM)).success
    answer = await call(fs)
    assert answer.success, answer.errors
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


async def test_exec_runs_a_marked_entry_by_its_function(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    ran = await fs.exec("/bin/shout", ["--text", "x"], authority=SYSTEM)
    assert ran.success, ran.errors
    assert ran.stdout.strip() == "X"
    assert (spied.reads, spied.writes) == (2, 1)
    await fs.close()


async def test_a_restore_to_beneath_bin_awaits_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.write(path="/docs/r", content="echo r", parents=True, authority=SYSTEM)).success
    assert (await fs.delete("/docs/r", authority=SYSTEM)).success
    assert (spied.reads, spied.writes) == (0, 0)
    restored = await fs.restore("/trash/docs/r", to="/bin/r", authority=SYSTEM)
    assert restored.success, restored.errors
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


async def test_a_system_write_before_any_read_is_not_written_over(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.write(path="/bin/hi", content="echo hi", authority=SYSTEM)).success
    await fs._tools_ready()
    assert (await fs.read("/bin/hi", authority=SYSTEM)).rows[0].content == "echo hi"
    assert spied.writes == 1
    await fs.close()


async def test_a_read_verb_writes_nothing_in_its_own_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    order: list[str] = []
    real_ls = spied.storage.ls

    async def ls(**kwargs):
        order.append(f"ls after {spied.writes} writes")
        return await real_ls(**kwargs)

    monkeypatch.setattr(spied.storage, "ls", ls)
    assert (await fs.ls("/", authority=SYSTEM)).success
    assert order == ["ls after 1 writes"]
    await fs.close()


async def test_only_the_entries_that_differ_are_written(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin", authority=SYSTEM)).success
    changed = await spied.write_tools([ToolText("/bin/shout", "An older manual of shout.")])
    assert changed.success
    second = AsyncVirtualFileSystem(storage=spied.storage)
    second.add_tool(shout)
    assert (await second.stat("/bin", authority=SYSTEM)).success
    assert (spied.reads, spied.writes) == (2, 2)
    versions = await second.versions("/bin/shout", authority=SYSTEM)
    assert len(versions.rows) == 3
    await fs.close()
    await second.close()


async def test_no_start_removes_an_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin", authority=SYSTEM)).success
    second = AsyncVirtualFileSystem(storage=spied.storage)
    assert (await second.stat("/bin/shout", authority=SYSTEM)).success
    assert spied.writes == 1
    await fs.close()
    await second.close()


async def test_a_failed_start_answers_its_waiters_from_what_is_stored(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin", authority=SYSTEM)).success
    second = AsyncVirtualFileSystem(storage=spied.storage)
    second.add_tool(shout)
    second.add_tool(_echo_tool())
    spied.fail = classified(ErrorKind.backend_unavailable, BIN, detail="the disk is gone")
    with caplog.at_level(logging.WARNING, logger=TOOLS_LOGGER.name):
        listed, grep = await asyncio.gather(
            second.ls("/", authority=SYSTEM), second.stat("/bin/grep", authority=SYSTEM)
        )
    assert listed.success and "/bin" in [row.path for row in listed.rows]
    assert grep.success
    messages = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert len(messages) == 1
    assert "the disk is gone" in messages[0] and "1 entries not written" in messages[0]
    await fs.close()
    await second.close()


async def test_a_caller_whose_deadline_passes_leaves_the_start_running(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    spied.hold = asyncio.Event()
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.01):
            await fs.stat("/bin/shout", authority=SYSTEM)
    assert fs._tools_start is not None and not fs._tools_start[1].done()
    spied.hold.set()
    assert (await fs.stat("/bin/shout", authority=SYSTEM)).success
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


async def test_add_tool_is_written_by_the_next_call_that_can_see_bin(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin", authority=SYSTEM)).success
    fs.add_tool(_echo_tool())
    assert (spied.reads, spied.writes) == (1, 1)
    assert (await fs.stat("/bin/echo_back", authority=SYSTEM)).success
    assert (spied.reads, spied.writes) == (2, 2)
    await fs.close()


# ---------------------------------------------------------------------------
# What exec runs, and what a line runs
# ---------------------------------------------------------------------------

BOB = Authority.of(Principal("bob"))
NOT_HERE = "the tool is not available in this process"


async def _two_processes(tmp_path) -> tuple[AsyncVirtualFileSystem, AsyncVirtualFileSystem]:
    first = AsyncVirtualFileSystem(storage=SQLiteStorage(path=tmp_path / "a.db"), permissions="read_write")
    first.add_tool(shout)
    assert (await first.stat("/bin/shout", authority=SYSTEM)).success
    second = AsyncVirtualFileSystem(storage=SQLiteStorage(path=tmp_path / "a.db"), permissions="read_write")
    return first, second


async def test_exec_of_a_marked_entry_this_process_does_not_hold_answers_126(tmp_path) -> None:
    first, second = await _two_processes(tmp_path)
    for words in (["--text", "x"], ["--help"]):
        ran = await second.exec("/bin/shout", words, authority=SYSTEM)
        assert ran.exit_code == 126
        assert [error.kind for error in ran.errors] == [ErrorKind.unsupported]
        assert ran.stderr == f"shout: {NOT_HERE}\n"
        assert ran.stdout == ""
    await first.close()
    await second.close()


async def _logged_verbs(fs: AsyncVirtualFileSystem) -> list[str]:
    store = fs._kernel_store
    await store.drain()

    async def _verbs(tx, calls=store.tables.calls) -> list[str]:
        return [row.verb for row in (await tx.execute(select(calls.c.verb).order_by(calls.c.call_id))).all()]

    return await store.query(_verbs)


async def test_exec_beneath_bin_asks_no_policy_of_its_judgement_and_logs_no_call_of_it() -> None:
    storage = InMemoryStorage()
    first = AsyncVirtualFileSystem(storage=storage)
    first.add_tool(shout)
    assert (await first.stat("/bin/shout", authority=SYSTEM)).success
    seen: list[tuple[str, str | None]] = []

    @policy
    async def no_stats(step: Step) -> Decision:
        seen.append((step.verb, str(getattr(step, "path", None))))
        return Decision.deny("no stats") if step.verb == "stat" else Decision.allow()

    first.add_policy(no_stats)
    before = await _logged_verbs(first)
    ran = await first.exec("/bin/shout", ["--text", "x"])
    assert (ran.exit_code, ran.stdout) == (0, "X")
    assert seen == [("exec", "/bin/shout")]
    assert await _logged_verbs(first) == [*before, "exec"]
    second = AsyncVirtualFileSystem(storage=storage)
    second.add_policy(no_stats)
    seen.clear()
    before = await _logged_verbs(second)
    missing = await second.exec("/bin/shout", ["--text", "x"])
    assert missing.exit_code == 126
    assert seen == []
    assert await _logged_verbs(second) == [*before, "exec"]
    await first.close()
    await second.close()


async def test_exec_beneath_bin_on_a_root_that_answers_no_stat_is_refused_by_the_gate() -> None:
    class _NoStat(InMemoryStorage):
        def capabilities(self):
            return super().capabilities() - {"stat"}

    fs = AsyncVirtualFileSystem(storage=_NoStat())
    ran = await fs.exec("/bin/echo", ["hi"], authority=SYSTEM)
    assert (ran.exit_code, [error.kind for error in ran.errors]) == (126, [ErrorKind.unsupported])
    assert ran.stdout == ""
    await fs.close()


async def test_a_line_meets_the_same_refusal_and_goes_on(tmp_path) -> None:
    first, second = await _two_processes(tmp_path)
    out = await run_line(second, "shout --text x; echo after", BOB)
    assert out is not None
    assert "after" in str(out)
    assert f"shout: {NOT_HERE}" in str(out)
    await first.close()
    await second.close()


async def test_a_line_and_exec_differ_where_the_tables_hold_the_word(tmp_path) -> None:
    first, second = await _two_processes(tmp_path)
    second.add_tool(shout)
    assert (await second.stat("/bin", authority=SYSTEM)).success
    await first.remove_tool("shout")
    ran = await second.exec("/bin/shout", ["--text", "x"], authority=SYSTEM)
    assert ran.exit_code == 127
    # A host's tool is no word of the tables: the line finds it on PATH, and so meets the same removal.
    assert "shout: command not found" in str(await run_line(second, "shout --text x", BOB))
    bare = AsyncVirtualFileSystem(storage=RecorderStorage(), permissions="read_write")
    assert str(await run_line(bare, "echo a | wc -c", BOB)).strip() == "2"
    grep = await bare.exec("/bin/grep", ["a"], stdin=b"a\n", authority=SYSTEM)
    assert grep.exit_code == 126
    await first.close()
    await second.close()
    await bare.close()


async def test_exec_takes_input_follows_the_mark(tmp_path) -> None:
    first, second = await _two_processes(tmp_path)

    @tool
    def count(text: str) -> int:
        """Count the letters of a text."""
        return len(text)

    first.add_tool(count)
    assert (await first.write(path="/bin/hi", content="cat", authority=SYSTEM)).success
    assert await first.exec_takes_input("/bin/grep", (), authority=SYSTEM)
    assert await first.exec_takes_input("/bin/hi", (), authority=SYSTEM)
    assert await first.exec_takes_input("/bin/count", (), authority=SYSTEM)
    assert not await first.exec_takes_input("/bin/count", ("--text", "abc"), authority=SYSTEM)
    assert not await second.exec_takes_input("/bin/shout", (), authority=SYSTEM)
    assert not await first.exec_takes_input("/bin", (), authority=SYSTEM)
    assert not await first.exec_takes_input("/bin/absent", (), authority=SYSTEM)
    assert (await first.set_posture("/bin/grep", "none", authority=SYSTEM)).success
    assert not await first.exec_takes_input("/bin/grep", (), authority=BOB)
    await first.close()
    await second.close()


async def test_an_unmarked_entry_beneath_bin_is_a_stored_script(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _spied = _file_system(monkeypatch, permissions="read_write")
    assert (await fs.write(path="/bin/hi", content="echo hi-script", executable=True, authority=SYSTEM)).success
    ran = await fs.exec("/bin/hi", [], authority=BOB)
    assert ran.exit_code == 0, ran.errors
    assert ran.stdout == "hi-script\n"
    await fs.close()


# ---------------------------------------------------------------------------
# What a caller sees: /bin is a directory of the root storage
# ---------------------------------------------------------------------------


async def test_a_caller_cannot_write_beneath_bin_and_the_system_can(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _spied = _file_system(monkeypatch, permissions="read_write")
    assert (await fs.mkdir("/docs", authority=SYSTEM)).success
    refused_calls = (
        fs.write(path="/bin/grep", content="x", authority=BOB),
        fs.delete("/bin/grep", authority=BOB),
        fs.move("/bin/grep", "/docs/grep", authority=BOB),
        fs.chmod("/bin/grep", executable=False, authority=BOB),
    )
    for answer in [await call for call in refused_calls]:
        assert [error.kind for error in answer.errors] == [ErrorKind.permission_denied], answer.errors
    assert (await fs.write(path="/bin/hi", content="echo hi", authority=SYSTEM)).success
    await fs.close()


async def test_a_manual_is_a_files_row(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _spied = _file_system(monkeypatch)
    row = (await fs.stat("/bin/grep", authority=SYSTEM)).rows[0]
    assert row.kind == "file"
    assert row.version == 1
    assert row.content_hash == shipped_catalogue().entries["grep"].content_hash
    assert row.created_at is not None and row.updated_at is not None
    assert row.executable is True
    assert (await fs.read("/bin/grep", authority=SYSTEM)).rows[0].content == shipped_catalogue().entries["grep"].manual
    await fs.close()


async def test_ls_tree_glob_grep_and_search_reach_bin_as_the_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _spied = _file_system(monkeypatch)
    assert (await fs.write(path="/notes/zebra.md", content="quantum zebra giraffe", parents=True)).success
    listed = await fs.ls("/", authority=SYSTEM)
    [bin_row] = [row for row in listed.rows if row.path == "/bin"]
    assert bin_row.kind == "directory" and bin_row.created_at is not None
    entries = {f"/bin/{name}" for name in shipped_catalogue().names} | {"/bin/shout"}
    walked = await fs.tree("/", authority=SYSTEM)
    assert entries <= {row.path for row in walked.rows}
    globbed = await fs.glob("/**", authority=SYSTEM)
    assert entries <= {row.path for row in globbed.rows}
    grepped = await fs.grep("Usage", authority=SYSTEM)
    assert any(hit.path.startswith("/bin/") for hit in grepped.rows)
    ranked = await fs.search("count the lines of a file", authority=SYSTEM)
    paths = [hit.path for hit in ranked.rows]
    assert paths[0] == "/bin/wc"
    assert "/notes/zebra.md" not in paths
    await fs.close()


async def test_a_grant_at_a_tool_is_stored_at_its_path(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.grant("/bin/shout", "bob", "read", authority=SYSTEM)).success
    shown = await fs.grants("/bin/shout", authority=SYSTEM)
    assert [row.path_prefix for row in shown.grants or () if row.principal_id == "bob"] == ["/bin/shout"]
    stored = await spied.storage.grants(path=Path("/.vfs/bin"), authority=SYSTEM)
    assert [row.path_prefix for row in stored.grants or () if row.principal_id == "bob"] == []
    await fs.close()


async def test_a_root_that_keeps_no_tools_has_no_bin() -> None:
    fs = AsyncVirtualFileSystem(storage=RecorderStorage(), permissions="read_write")
    listed = await fs.ls("/", authority=SYSTEM)
    assert [row.path for row in listed.rows] == ["/dev", "/mcp", "/trash"]
    ran = await fs.exec("/bin/grep", ["a"], authority=SYSTEM)
    assert ran.exit_code == 126
    assert [error.kind for error in ran.errors] == [ErrorKind.unsupported]
    written = await fs.write(path="/bin/x", content="a", authority=SYSTEM)
    assert [error.kind for error in written.errors] == [ErrorKind.invalid]
    with pytest.raises(ValueError, match="RecorderStorage"):
        fs.add_tool(shout)
    assert str(await run_line(fs, "echo a | wc -c", BOB)).strip() == "2"
    assert not await fs.exec_takes_input("/bin/grep", (), authority=SYSTEM)
    await fs.close()


async def test_exec_of_a_directory_beneath_bin_is_the_wrong_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, _spied = _file_system(monkeypatch)
    assert (await fs.mkdir("/bin/kit", authority=SYSTEM)).success
    ran = await fs.exec("/bin/kit", [], authority=SYSTEM)
    assert [error.kind for error in ran.errors] == [ErrorKind.wrong_kind]
    await fs.close()


async def test_exec_answers_a_failed_read_of_the_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin", authority=SYSTEM)).success

    async def refusing(paths):
        return classified(ErrorKind.backend_unavailable, BIN, detail="no read today")

    monkeypatch.setattr(spied.storage, "stored_tools", refusing)
    ran = await fs.exec("/bin/shout", ["--text", "x"], authority=SYSTEM)
    assert [error.kind for error in ran.errors] == [ErrorKind.backend_unavailable]
    await fs.close()


async def test_a_move_or_copy_to_bin_on_a_root_that_keeps_no_tools_is_refused() -> None:
    fs = AsyncVirtualFileSystem(storage=RecorderStorage(), permissions="read_write")
    for answer in (
        await fs.move("/a", "/bin/a", authority=SYSTEM),
        await fs.copy("/a", "/bin/a", authority=SYSTEM),
    ):
        assert [error.kind for error in answer.errors] == [ErrorKind.invalid]
        assert "no tool is kept" in answer.errors[0].message
    await fs.close()


# ---------------------------------------------------------------------------
# A close that overtakes exec, and a transport that fails under it
# ---------------------------------------------------------------------------


class _ClosesUnder(InMemoryStorage):
    """A root whose method named by ``closes_at`` closes its file system once it has its answer."""

    def __init__(self) -> None:
        super().__init__()
        self.fs: AsyncVirtualFileSystem | None = None
        self.closes_at: str | None = None
        self.late_reads = 0

    async def _close_after(self, method: str) -> None:
        if self.fs is not None and self.closes_at == method:
            await self.fs.close()

    async def stat(self, **kwargs):
        answer = await super().stat(**kwargs)
        await self._close_after("stat")
        return answer

    async def stored_tools(self, paths):
        if self.fs is not None and not self.fs.mounts():
            self.late_reads += 1
        answer = await super().stored_tools(paths)
        await self._close_after("stored_tools")
        return answer


async def _closing_file_system() -> tuple[AsyncVirtualFileSystem, _ClosesUnder, list[str]]:
    """A started file system that holds a plain tool, an async tool and a stored script, and the bodies entered."""
    storage, entered = _ClosesUnder(), []

    @tool
    def plain() -> str:
        """A plain tool."""
        entered.append("plain")
        return "ran"

    @tool
    async def awaited(text: str = "") -> str:
        """An async tool."""
        entered.append("awaited")
        return "ran"

    fs = AsyncVirtualFileSystem(storage=storage, permissions="read_write")
    fs.add_tool(plain)
    fs.add_tool(awaited)
    assert (await fs.write(path="/bin/hi", content="echo hi", executable=True, authority=SYSTEM)).success
    storage.fs = fs
    return fs, storage, entered


def _closed(ran: Run) -> bool:
    """Whether *ran* is the refusal of a closed file system, and nothing of the call was printed."""
    kinds = [error.kind for error in ran.errors]
    return (ran.exit_code, ran.stdout, kinds) == (126, "", [ErrorKind.backend_unavailable]) and (
        "the filesystem is closed" in ran.errors[0].message
    )


@pytest.mark.parametrize("name", ["plain", "awaited", "echo", "hi"])
@pytest.mark.parametrize("closes_at", ["stat", "stored_tools"])
async def test_a_close_while_exec_reads_the_entry_is_refused_as_closed(closes_at: str, name: str) -> None:
    fs, storage, entered = await _closing_file_system()
    storage.closes_at = closes_at
    assert _closed(await fs.exec(f"/bin/{name}", []))
    assert entered == []
    assert storage.late_reads == 0


@pytest.mark.parametrize("words", [["plain"], ["awaited"], ["echo", "x"], ["plain", "--help"], ["echo", "--help"]])
async def test_a_close_while_a_policy_is_asked_is_refused_as_closed(words: list[str]) -> None:
    fs, _storage, entered = await _closing_file_system()

    @policy
    async def closes(step: Step) -> Decision:
        await fs.close()
        return Decision.allow()

    fs.add_policy(closes)
    assert _closed(await fs.exec(f"/bin/{words[0]}", words[1:]))
    assert entered == []


@pytest.mark.parametrize("name", ["plain", "awaited"])
async def test_a_close_while_a_call_waits_for_a_tool_place_enters_no_body(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    if name == "awaited":  # an async body takes no place, so its call waits for the place of its check
        monkeypatch.setattr(catalogue_module, "TOOL_CHECK_OFFLOAD_VALUES", 1)
    fs, _storage, entered = await _closing_file_system()
    places = fs._tool_places
    monkeypatch.setattr(places, "limit", 1)
    assert await places.acquire(Deadline.never())
    running = asyncio.create_task(fs.exec(f"/bin/{name}", []))
    while not places.waiting_count and not running.done():
        await asyncio.sleep(0)
    await fs.close()
    places.release()
    assert _closed(await running)
    assert entered == []


async def test_a_transport_that_fails_under_the_read_of_the_mark_is_backend_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, spied = _file_system(monkeypatch)
    assert (await fs.stat("/bin", authority=SYSTEM)).success

    async def dead(paths):
        raise TransportError("down")

    monkeypatch.setattr(spied.storage, "stored_tools", dead)
    ran = await fs.exec("/bin/shout", ["--text", "x"], authority=SYSTEM)
    assert (ran.exit_code, [error.kind for error in ran.errors]) == (126, [ErrorKind.backend_unavailable])
    assert "the transport failed: down" in ran.errors[0].message
    line = await fs.cli("shout --text x; echo after")
    assert line.stdout == "after\n"
    assert line.stderr == "bash: line 1: shout: Input/output error\n"
    assert [(error.kind, error.severity) for error in line.errors] == [
        (ErrorKind.backend_unavailable, Severity.warning)
    ]
    await fs.close()
