"""``open_mounts`` answers which mounts may let anyone write, and which cannot be checked, without a caller."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem, InMemoryStorage, OpenMount, VirtualFileSystem
from vfs.authority import Authority
from vfs.models import EntryRow
from vfs.results import ErrorKind, Rows, classified, refused

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.paths import Path

SYSTEM = Authority.system()


class _GrantlessStorage:
    name = "grantless"
    description = "A read-only storage that keeps no grants"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree"})

    async def read(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("read", classified(ErrorKind.not_found))

    async def stat(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("stat", classified(ErrorKind.not_found))

    async def ls(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=[])

    async def tree(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=[])


class _UncheckableGrantsStorage(_GrantlessStorage):
    name = "uncheckable"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree", "grants", "grant", "revoke", "set_posture"})


class _FailingStorage(_UncheckableGrantsStorage):
    async def open_postures(self) -> list[tuple[Path, Any]]:
        raise OSError("db connection lost")


class _RemountingStorage(_UncheckableGrantsStorage):
    def __init__(self, fs: AsyncVirtualFileSystem) -> None:
        self._fs = fs

    async def open_postures(self) -> list[tuple[Path, Any]]:
        await self._fs.add_mount(_GrantlessStorage(), "/race", authority=SYSTEM)
        return []


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await kernel.set_posture("/", "read", authority=SYSTEM)).success
    try:
        yield kernel
    finally:
        await kernel.close()


async def test_a_closed_tree_has_no_open_mount(fs: AsyncVirtualFileSystem) -> None:
    await fs.add_mount(InMemoryStorage(), "/closed", posture="none", authority=SYSTEM)
    assert await fs.open_mounts() == ()


async def test_each_open_prefix_is_named_by_its_full_path_under_its_mount(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.set_posture("/rw", "read_write", authority=SYSTEM)).success
    assert (await fs.set_posture("/nested", "add", authority=SYSTEM)).success
    assert (await fs.grant("/named", "alice", "read_write", authority=SYSTEM)).success
    await fs.add_mount(InMemoryStorage(), "/sub", posture="read", authority=SYSTEM)
    assert (await fs.set_posture("/sub/drop", "contribute", authority=SYSTEM)).success
    assert await fs.open_mounts() == (
        OpenMount(mount="/", postures=(("/nested", "add"), ("/rw", "read_write")), unverified=None),
        OpenMount(mount="/sub", postures=(("/sub/drop", "contribute"),), unverified=None),
    )


async def test_a_mount_that_cannot_be_checked_is_named_with_the_reason(fs: AsyncVirtualFileSystem) -> None:
    await fs.add_mount(_UncheckableGrantsStorage(), "/unverified", authority=SYSTEM)
    await fs.add_mount(_GrantlessStorage(), "/grantless", authority=SYSTEM)
    assert await fs.open_mounts() == (
        OpenMount(mount="/grantless", postures=(), unverified="no grant enforcement"),
        OpenMount(
            mount="/unverified", postures=(), unverified="grants storage is unverified (no SupportsOpenPostures)"
        ),
    )


async def test_a_storage_that_fails_its_inspection_raises_naming_the_mount(fs: AsyncVirtualFileSystem) -> None:
    await fs.add_mount(_FailingStorage(), "/broken", authority=SYSTEM)
    with pytest.raises(RuntimeError, match=r"^failed to inspect open postures on mount /broken: db connection lost$"):
        await fs.open_mounts()


async def test_a_mount_added_during_the_inspection_raises(fs: AsyncVirtualFileSystem) -> None:
    await fs.add_mount(_RemountingStorage(fs), "/mut", authority=SYSTEM)
    with pytest.raises(RuntimeError, match=r"^mount topology changed while inspecting open postures$"):
        await fs.open_mounts()


def test_the_synchronous_face_answers_the_same() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        assert fs.set_posture("/", "read", authority=SYSTEM).success
        assert fs.set_posture("/drop", "add", authority=SYSTEM).success
        assert fs.open_mounts() == (OpenMount(mount="/", postures=(("/drop", "add"),), unverified=None),)
