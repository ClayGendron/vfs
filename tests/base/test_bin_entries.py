"""The entries of ``/bin`` a process stores in its root storage: what its start writes and what it names."""

from __future__ import annotations

import asyncio
import logging

import pytest

import vfs.base as base_module
from tests.support.base_doubles import RecorderStorage
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, StoredTool, ToolText, VirtualFileSystem, tool
from vfs.base import TOOLS_RETRY_SECONDS
from vfs.catalogue import differing, shipped_catalogue
from vfs.models.version import measure_text
from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, classified, refused
from vfs.storage import SupportsToolEntries, TransportError
from vfs.tools import TOOLS_LOGGER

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
    monkeypatch.setattr(base_module, "TOOLS_START_WAIT_MS", 60_000)
    await fs._tools_ready()
    stored = await spied.read_tools(["/bin/shout"])
    assert isinstance(stored, dict)
    assert "/bin/shout" in stored
    assert (spied.reads, spied.writes) == (1, 1)
    await fs.close()


async def test_a_cancelled_caller_leaves_the_start_running(monkeypatch: pytest.MonkeyPatch) -> None:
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
