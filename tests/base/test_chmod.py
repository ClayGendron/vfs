"""The router's ``chmod``, and a write that states the executable bit, at a mount whose storage keeps no bit.

A storage serves the bit only if it declares ``chmod``. One that does not
answers ``chmod`` with ``unsupported`` from the router's gate, has a write
that states the bit refused before any storage is called, and returns
rows with no ``executable`` at all.
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from tests.support.base_doubles import EchoStorage, RecorderStorage
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Entry, Observation
from vfs.ops import ALL_OPS, Op
from vfs.paths import Path
from vfs.results import ErrorKind, Result
from vfs.session import AsyncSession
from vfs.storage import SupportsModes, SupportsMutation
from vfs.storage.backends.memory import InMemoryStorage
from vfs.sync import Session, VirtualFileSystem

SYSTEM = Authority.system()

# The words a write that states the bit hears where the storage keeps none.
KEEPS_NO_BIT = "the storage mounted here keeps no executable bit"


class NoModeStorage(RecorderStorage):
    """A whole mutating storage that keeps no executable bit: a method set to ``None`` is one it lacks."""

    chmod = None


class NoModeEcho(EchoStorage):
    """A storage that keeps no bit and answers every read with one plain row, as it would hold it."""

    chmod = None


class OverclaimingNoModes(NoModeStorage):
    """Declares ``chmod`` it cannot serve: the dispatch backstop answers, never an ``AttributeError``."""

    def capabilities(self) -> frozenset[Op]:
        return ALL_OPS


async def _mounted(storage: Any, **options: Any) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(storage, "/m", **options)
    return fs


def test_the_doubles_are_mutating_storages_without_the_mode_family() -> None:
    storage = NoModeStorage()
    assert isinstance(storage, SupportsMutation) and not isinstance(storage, SupportsModes)
    assert "chmod" not in storage.capabilities() and "write" in storage.capabilities()


async def test_a_storage_without_the_mode_family_answers_chmod_unsupported() -> None:
    storage = NoModeStorage()
    fs = await _mounted(storage)
    result = await fs.chmod("/m/s.sh", executable=True)
    assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.unsupported, "/m")]
    assert storage.calls == []
    over = OverclaimingNoModes()
    backstop = await (await _mounted(over)).chmod("/m/s.sh", executable=True)
    assert [e.kind for e in backstop.errors] == [ErrorKind.unsupported]
    assert over.calls == []


@pytest.mark.parametrize("executable", [True, False])
async def test_a_write_that_states_the_bit_is_refused_where_chmod_is_not_declared_or_masked(executable: bool) -> None:
    bare = NoModeStorage()
    masked = RecorderStorage()
    fs = await _mounted(bare)
    await fs.add_mount(masked, "/k", deny_ops=("chmod",))
    for path in ("/m/s.sh", "/k/s.sh"):
        single = await fs.write(path=path, content="x", executable=executable)
        batch = await fs.write([Entry(path=Path(path), content="x", executable=executable)])
        for result in (single, batch):
            assert [(e.kind, e.message, str(e.path)) for e in result.errors] == [
                (ErrorKind.unsupported, f"Unsupported: {KEEPS_NO_BIT}", path[:2])
            ], path
            assert result.ops == ("write",)
    assert bare.calls == [] and masked.calls == []
    assert (await fs.write(path="/m/s.sh", content="x")).success is True
    assert [op for op, _ in bare.calls] == ["write"]


async def test_rows_from_such_a_storage_carry_no_bit() -> None:
    fs = await _mounted(NoModeEcho("/s.sh"))
    for result in (await fs.stat("/m/s.sh"), await fs.ls("/m"), await fs.read("/m/s.sh")):
        row = result.one()
        assert (row.executable, "executable" in row.populated) == (None, False)


@pytest.mark.parametrize("path", ["/.vfs/x.sh", "/.vfs/trash/s.sh"])
async def test_chmod_beneath_the_meta_root_or_in_the_trash_is_invalid(path: str) -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    result = await fs.chmod(path, executable=True)
    assert [e.kind for e in result.errors] == [ErrorKind.invalid]
    batch = await fs.chmod(observations=[Observation(path=Path(path))], executable=True)
    assert [e.kind for e in batch.errors] == [ErrorKind.invalid]
    assert storage.calls == []


async def test_chmod_with_no_target_or_two_or_a_bit_that_is_no_boolean_is_invalid_before_any_storage_call() -> None:
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    rows = [Observation(path=Path("/s.sh"))]
    calls = (
        fs.chmod(executable=True),
        fs.chmod("/s.sh", observations=rows, executable=True),
        fs.chmod("/s.sh", executable=cast("bool", "yes")),
    )
    for call in calls:
        result = await call
        assert [(e.kind, result.ops) for e in result.errors] == [(ErrorKind.invalid, ("chmod",))]
    assert storage.calls == []


async def test_chmod_on_a_read_only_mount_is_refused() -> None:
    storage = RecorderStorage()
    fs = await _mounted(storage, permissions="read")
    result = await fs.chmod("/m/s.sh", executable=True)
    assert [e.kind for e in result.errors] == [ErrorKind.read_only]
    assert storage.calls == []


async def test_the_async_session_serves_chmod() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.write(path="/s.sh", content="echo hi\n")).success is True
    async with fs.open_session(SYSTEM) as session:
        assert isinstance(session, AsyncSession)
        assert _bits(await session.chmod("/s.sh", executable=True)) == [("updated", True, 2)]
    await fs.close()


async def test_a_routed_batch_that_names_one_path_twice_keeps_the_stated_bit() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    entries = [Entry(path=Path("/r.sh"), content="one\n", executable=True), Entry(path=Path("/r.sh"), content="two\n")]
    assert (await fs.write(entries, authority=SYSTEM)).success is True
    assert (await fs.stat("/r.sh", authority=SYSTEM)).one().executable is True
    await fs.close()


def test_the_sync_facade_and_its_session_serve_chmod() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as sync:
        assert sync.write(path="/s.sh", content="echo hi\n", executable=True).success is True
        assert _bits(sync.chmod("/s.sh", executable=False)) == [("updated", False, 2)]
        with sync.open_session(SYSTEM) as blocking:
            assert isinstance(blocking, Session)
            assert _bits(blocking.chmod("/s.sh", executable=False)) == [("unchanged", False, 2)]


def _bits(result: Result) -> list[tuple[str | None, bool | None, int | None]]:
    assert result.success is True, result.errors
    return [(row.status, row.executable, row.version) for row in result.observations]
