"""Many file systems that start at once on one database leave one row and one version for each tool's entry."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from tests.support.server_schemas import ENGINE_LEGS, server_storage, sibling
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.catalogue import shipped_catalogue
from vfs.paths import Path
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    from pathlib import Path as FilePath

    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()


async def _start_at_once(storages: list[DatabaseStorage]) -> None:
    """Start a file system on each storage at the same moment, then check what stands."""
    file_systems = []
    for storage in storages:
        storage.keep_tools()
        file_systems.append(AsyncVirtualFileSystem(storage=storage))
    try:
        await asyncio.gather(*(fs._tools_ready() for fs in file_systems))
        await asyncio.gather(*(fs._tools_start[1] for fs in file_systems if fs._tools_start is not None))
        assert all(fs._tools_stored is fs._catalogue for fs in file_systems), [
            (fs._tools_stored is fs._catalogue, fs._tools_failed) for fs in file_systems
        ]
        paths = [str(path) for path in shipped_catalogue().paths]
        stored = await storages[0].stored_tools(paths)
        assert isinstance(stored, dict)
        assert len(stored) == len(paths) == 112
        assert all(entry.tool and entry.executable for entry in stored.values())
        versions = await storages[0].versions(paths=[Path(path) for path in paths], authority=SYSTEM)
        assert len(versions.rows) == 112, versions
    finally:
        for fs in file_systems:
            await fs.close()


async def test_many_starts_at_once_leave_one_row_and_one_version_on_a_sqlite_file(tmp_path: FilePath) -> None:
    await _start_at_once([SQLiteStorage(path=tmp_path / "tools.db") for _ in range(4)])


@pytest.mark.parametrize("env_var", ENGINE_LEGS)
async def test_many_starts_at_once_leave_one_row_and_one_version(env_var: str) -> None:
    async with server_storage(env_var) as first:
        await _start_at_once([first, *(sibling(env_var, first) for _ in range(3))])
