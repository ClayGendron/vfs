"""The router lowers ``can_write`` where its own gate refuses a write, and stamps the directories it supplies.

A storage judges a row by the caller's grants alone. The router refuses a write before any storage is
called on a read-only mount, a mount that masks ``write``, a path a permission map keeps read-only, and the
reserved space under ``/trash``; a row there is shown no ``w`` whatever the storage said. A directory the
router supplies between mounts carries no rights of its own, and is shown as listed and not writable.
"""

from __future__ import annotations

from typing import Any

from tests.support.base_doubles import EchoStorage
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.paths import TRASH_VIEW, Path
from vfs.permissions import PermissionMap
from vfs.results import Rows
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
CALLER = frozenset({"path", "kind", "can_read", "can_write"})


async def _filled() -> InMemoryStorage:
    storage = InMemoryStorage()
    entries = [Entry(path=Path("/f"), content="x"), Entry(path=Path("/d/kept"), content="x")]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    return storage


async def _mounted(**options: Any) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(await _filled(), "/m", **options)
    return fs


def _rights(result: Rows[Any]) -> dict[str, tuple[bool | None, bool | None]]:
    assert result.success is True, result.errors
    return {str(row.path): (row.can_read, row.can_write) for row in result.rows}


async def test_a_writable_mount_keeps_what_the_storage_judged() -> None:
    fs = await _mounted()
    assert _rights(await fs.ls("/m", columns=CALLER, authority=SYSTEM)) == {
        "/m/d": (True, True),
        "/m/f": (True, True),
    }
    assert _rights(await fs.stat("/m/f", columns=CALLER, authority=SYSTEM)) == {"/m/f": (True, True)}


async def test_a_read_only_mount_shows_no_w_on_a_file_or_a_directory() -> None:
    fs = await _mounted(permissions="read")
    assert _rights(await fs.ls("/m", columns=CALLER, authority=SYSTEM)) == {
        "/m/d": (True, False),
        "/m/f": (True, False),
    }
    assert _rights(await fs.stat("/m/d", columns=CALLER, authority=SYSTEM)) == {"/m/d": (True, False)}


async def test_a_mount_that_masks_write_shows_no_w_even_where_it_serves_mkdir() -> None:
    fs = await _mounted(deny_ops={"write"})
    assert _rights(await fs.ls("/m", columns=CALLER, authority=SYSTEM)) == {
        "/m/d": (True, False),
        "/m/f": (True, False),
    }


async def test_a_permission_map_rule_lowers_the_rows_it_keeps_read_only() -> None:
    fs = await _mounted(permissions=PermissionMap(default="read_write", overrides=(("/d", "read"),)))
    assert _rights(await fs.ls("/m", columns=CALLER, authority=SYSTEM)) == {
        "/m/d": (True, False),
        "/m/f": (True, True),
    }
    assert _rights(await fs.ls("/m/d", columns=CALLER, authority=SYSTEM)) == {"/m/d/kept": (True, False)}


async def test_the_trash_view_shows_no_w() -> None:
    fs = AsyncVirtualFileSystem(storage=await _filled())
    assert (await fs.delete("/f", authority=SYSTEM)).success is True
    trash = _rights(await fs.ls(TRASH_VIEW, columns=CALLER, authority=SYSTEM))
    assert trash and set(trash.values()) == {(True, False)}, trash


async def test_a_directory_the_router_supplies_between_mounts_is_listed_and_not_writable() -> None:
    root = InMemoryStorage()
    assert (await root.mkdir(path=Path("/a/b"), parents=True, authority=SYSTEM)).success is True
    assert (await root.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(await _filled(), "/a/b", authority=SYSTEM)
    # ann holds nothing in the root mount: the router shows her the way to the mount, bare.
    shown = await fs.ls("/", columns=CALLER, authority=ANN)
    assert _rights(shown) == {
        "/a": (True, False),
        "/bin": (True, False),
        "/dev": (True, False),
        "/home": (True, False),
        "/mcp": (True, False),
        "/trash": (True, False),
    }


async def test_a_call_that_does_not_name_the_fields_is_left_as_the_storage_answered() -> None:
    fs = await _mounted(permissions="read")
    for result in (await fs.ls("/m", authority=SYSTEM), await fs.ls("/", authority=SYSTEM)):
        for row in result.rows:
            assert not {"can_read", "can_write"} & row.populated


async def test_a_file_row_from_a_storage_that_judges_no_rights_carries_neither_field() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(EchoStorage(), "/e")
    listed = await fs.ls("/e", columns=CALLER, authority=SYSTEM)
    assert listed.success is True and listed.rows, listed.errors
    for row in listed.rows:
        assert row.kind != "directory"
        assert not {"can_read", "can_write"} & row.populated


async def test_a_row_the_storage_shows_without_w_stays_without_it() -> None:
    storage = await _filled()
    assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(storage, "/m")
    assert _rights(await fs.ls("/m", columns=CALLER, authority=ANN)) == {"/m/d": (True, False), "/m/f": (True, False)}


async def test_a_submount_row_over_the_stored_path_ceiling_shows_no_w() -> None:
    storage = InMemoryStorage()
    local = Path("/" + "/".join(["a" * 200] * 5) + "/" + "b" * 6)  # 1,012 bytes local
    assert (await storage.write(entries=[Entry(path=local, content="x")], parents=True, authority=SYSTEM)).success
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(storage, "/m")  # global path = 1,014 bytes (> 1,013 stored ceiling)
    shown = await fs.stat(f"/m{local}", columns=CALLER, authority=SYSTEM)
    assert _rights(shown) == {f"/m{local}": (True, False)}
