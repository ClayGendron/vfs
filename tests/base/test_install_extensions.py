"""The file system runs one mount's extension install: the mount at the path, its outcome, and the two engines."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import event

from tests.support.base_doubles import BindableStorage, InstallingStorage
from tests.support.server_schemas import server_storage
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.results import ErrorKind, ResultError, refused
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    from pathlib import Path as FsPath

SYSTEM = Authority.system()


async def two_mounts() -> tuple[AsyncVirtualFileSystem, InstallingStorage, InstallingStorage]:
    """A file system whose root and ``/data`` each hold an ``InstallingStorage``."""
    root, data = InstallingStorage(name="root"), InstallingStorage(name="data")
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(data, "/data")
    return fs, root, data


async def test_the_install_runs_on_the_mount_at_the_path_and_on_no_other() -> None:
    fs, root, data = await two_mounts()
    result = await fs.install_extensions("/data")
    assert result.success is True and result.ops == ("install_extensions",)
    assert (root.installs, data.installs) == (0, 1)
    assert (await fs.install_extensions("/")).success is True
    assert (root.installs, data.installs) == (1, 1)


async def test_a_storage_without_the_install_succeeds_with_nothing_done() -> None:
    fs = AsyncVirtualFileSystem(storage=InstallingStorage(name="root"))
    plain = BindableStorage(name="plain")
    await fs.add_mount(plain, "/m")
    plain.calls.clear()
    result = await fs.install_extensions("/m")
    assert (result.success, result.errors, result.ops) == (True, [], ("install_extensions",))
    assert plain.calls == []


async def test_the_storages_refusal_comes_back_in_the_result_with_its_mount() -> None:
    fs, _, data = await two_mounts()
    refusal = ResultError(kind=ErrorKind.permission_denied, message="this role may not install the extension")
    data.answer = refused("install_extensions", refusal)
    result = await fs.install_extensions("/data")
    assert result.success is False
    [error] = result.errors
    assert (error.kind, str(error.source)) == (ErrorKind.permission_denied, "/data")


async def test_a_path_that_is_not_a_mount_point_raises_and_installs_nothing() -> None:
    fs, root, data = await two_mounts()
    for path in ("/data/sub", "/nope", "/.vfs", "/data/.vfs"):
        with pytest.raises(ValueError):
            await fs.install_extensions(path)
            pytest.fail(f"no error for {path!r}")
        assert (root.installs, data.installs) == (0, 0), path


async def test_a_closed_kernel_raises_and_installs_nothing() -> None:
    fs, root, data = await two_mounts()
    await fs.close()
    with pytest.raises(ValueError, match="No mount"):
        await fs.install_extensions("/data")
    assert (root.installs, data.installs) == (0, 0)


async def test_on_sqlite_the_install_issues_no_create_statement(tmp_path: FsPath) -> None:
    storage = SQLiteStorage(path=str(tmp_path / "data.db"))
    statements: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        # The schema is made first, so what is recorded is the install alone.
        assert (await fs.write(path="/a.txt", content="x", authority=SYSTEM)).success is True
        event.listen(storage.engine.sync_engine, "before_cursor_execute", record)
        assert (await fs.install_extensions("/")).success is True
        assert any("vec_version" in s for s in statements)
        assert not any(s.lstrip().upper().startswith("CREATE") for s in statements)
        assert storage._host.vector_version is not None
    finally:
        await fs.close()


@pytest.mark.postgres
async def test_on_postgres_the_install_through_the_router_succeeds_and_first_touch_follows() -> None:
    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            assert (await fs.install_extensions("/")).success is True
            assert storage._host.vector_version is not None and storage._host.vector_version >= (0, 5)
            assert (await fs.write(path="/a.txt", content="x", authority=SYSTEM)).success is True
        finally:
            await fs.close()
