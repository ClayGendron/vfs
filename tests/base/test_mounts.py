"""The mount table lifecycle, covering add_mount and remove_mount, the private
attach and detach steps beneath them, close, the busy guard, shadow
filtering, decoration, and terminal resolution."""

from __future__ import annotations

import asyncio
import math
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.base_doubles import (
    BadCloseStorage,
    BindableEchoStorage,
    BindableStorage,
    CannedStorage,
    DictStorage,
    GatedCloseStorage,
    MeetsAtCloseStorage,
    ReadFamilyStorage,
    RecorderFS,
    RecorderStorage,
    ScopeSpyStorage,
    SpyCloseStorage,
    TransportFailStorage,
)
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import MountError
from vfs.models import Change, EdgeRow, Entry, EntryRow, Node
from vfs.mounts import Mount, normalize_mount_path
from vfs.paths import Path
from vfs.permissions import read_only
from vfs.results import ErrorKind, Grant, Grants, Graph, Membership, ResultError, Rows, Run, Severity, refused
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.sync import VirtualFileSystem

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Awaitable, Callable, Iterator

# ----------------------------------------------------------------------
# file-local doubles
# ----------------------------------------------------------------------


class GhostStorage(BindableStorage):
    """Answers the mount-site probe honestly (empty directory at *mount_path*)
    but a general ``ls``/``tree`` also leaks a phantom row beneath the site —
    isolates shadow filtering as the guard, not the probe."""

    def __init__(self, *, mount_path: str, ghost_path: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._mount = Path(mount_path)
        self._ghost = EntryRow(path=Path(ghost_path), kind="file")

    async def ls(
        self, *, path: Path | None = None, authority: Authority | None = None, **kwargs: Any
    ) -> Rows[EntryRow]:
        self.calls.append(("ls", {"path": path, **kwargs}))
        if path == self._mount:
            return Rows[EntryRow](ops=("ls",), rows=[])
        rows = [EntryRow(path=self._mount, kind="directory"), self._ghost]
        return Rows[EntryRow](ops=("ls",), rows=rows)

    async def tree(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[EntryRow]:
        self.calls.append(("tree", kwargs))
        rows = [EntryRow(path=self._mount, kind="directory"), self._ghost]
        return Rows[EntryRow](ops=("tree",), rows=rows)


class GhostWalkStorage(BindableStorage):
    """A storage whose walk answers a node beneath ``/a`` beside two of its own, and the three edges among them."""

    async def traverse(self, *, authority: Authority | None = None, **kwargs: Any) -> Graph:
        self.calls.append(("traverse", kwargs))
        own, ghost, far = Path("/x.md"), Path("/a/ghost.md"), Path("/y.md")
        nodes = (Node(path=own, depth=0), Node(path=ghost, depth=1), Node(path=far, depth=1))
        edges = (
            EdgeRow(source=own, type="ref", target=ghost),
            EdgeRow(source=ghost, type="ref", target=far),
            EdgeRow(source=own, type="ref", target=far),
        )
        return Graph(ops=("traverse",), nodes=nodes, edges=edges)


class RunningStorage(BindableStorage):
    """A storage whose ``exec`` prints one line and exits 3."""

    async def exec(self, *, authority: Authority | None = None, **kwargs: Any) -> Run:
        self.calls.append(("exec", kwargs))
        return Run(ops=("exec",), stdout="ran\n", exit_code=3)


# ----------------------------------------------------------------------
# __init__
# ----------------------------------------------------------------------


def test_init_defaults_to_inmemory_storage_and_root_mount() -> None:
    fs = AsyncVirtualFileSystem()
    assert isinstance(fs._mounts[Path("/")].storage, InMemoryStorage)
    assert fs._sorted_mount_paths == [Path("/")]
    assert fs.name is None
    assert fs.title is None
    assert fs.description is None


def test_init_holds_the_given_backend() -> None:
    backend = RecorderStorage()
    fs = AsyncVirtualFileSystem(name="root", storage=backend)
    assert fs.name == "root"
    assert fs._mounts[Path("/")].storage is backend


def test_init_rejects_backend_missing_the_read_family() -> None:
    class StatOnly:
        async def stat(self, **kwargs: Any) -> Rows[EntryRow]:
            return Rows[EntryRow](ops=("stat",), rows=[])

    with pytest.raises(TypeError, match="read family"):
        AsyncVirtualFileSystem(storage=StatOnly())  # ty: ignore[invalid-argument-type]


def test_init_root_permissions_and_no_overlay_wire_into_the_root_mount() -> None:
    fs = AsyncVirtualFileSystem(permissions="read", no_overlay=True)
    root = fs._mounts[Path("/")]
    assert root.permissions is not None
    assert root.permissions.default == "read"
    assert root.no_overlay is True
    assert root.owned is True


def test_init_root_capability_snapshot_matches_backend() -> None:
    fs = AsyncVirtualFileSystem(storage=ReadFamilyStorage())
    assert fs._mounts[Path("/")].caps == frozenset({"read", "stat", "ls", "tree"})


# ----------------------------------------------------------------------
# normalize_mount_path
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("data", "/data"), ("/data", "/data"), ("/data/", "/data"), ("data/archive", "/data/archive")],
)
def test_normalize_mount_path_valid(raw: str, expected: str) -> None:
    assert normalize_mount_path(raw) == expected


@pytest.mark.parametrize("raw", ["", "/", "//"])
def test_normalize_mount_path_rejects_empty_or_root(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_mount_path(raw)


@pytest.mark.parametrize("raw", [".vfs", "/.vfs", "/.vfs/"])
def test_normalize_mount_path_rejects_reserved_metadata_root(raw: str) -> None:
    with pytest.raises(ValueError, match="reserved"):
        normalize_mount_path(raw)


@pytest.mark.parametrize(("raw", "expected"), [(" /data", "/data"), ("/data/ ", "/data"), ("/x /y", "/x/y")])
def test_normalize_mount_path_canonicalizes_stray_whitespace(raw: str, expected: str) -> None:
    # Leading/trailing per-segment whitespace is canonicalized, not rejected.
    assert normalize_mount_path(raw) == expected


# ----------------------------------------------------------------------
# the private attach step — it commits onto a directory that already exists
# ----------------------------------------------------------------------


async def test_attach_mount_step_commits_onto_an_existing_empty_directory() -> None:
    # The private attach step makes no directory; the double answers the site probe.
    root = AsyncVirtualFileSystem(storage=BindableStorage())
    child = RecorderStorage()
    await root._attach_mount(child, "/data")
    assert root._mounts[Path("/data")].storage is child


async def test_attach_mount_step_beneath_a_dead_backend_reports_the_transport_failure() -> None:
    # The private attach step's probe dispatches on the error kind: a dead backend
    # surfaces its transport failure, never the mkdir advice, which cannot help.
    root = AsyncVirtualFileSystem()
    await root.add_mount(TransportFailStorage(), "/dead")
    with pytest.raises(ValueError, match="unavailable") as exc:
        await root._attach_mount(InMemoryStorage(), "/dead/sub")
    assert "mkdir" not in str(exc.value)


@pytest.mark.parametrize("held", ["stat", "ls"])
async def test_attach_mount_step_racing_close_refuses_cleanly(held: str) -> None:
    # close() may empty the table while the private attach step's site probe is
    # suspended; the step must refuse as "closed", never escape a KeyError.
    class GateStatStorage(BindableStorage):
        def __init__(self) -> None:
            super().__init__()
            self.entered = asyncio.Event()
            self.release = asyncio.Event()

        async def _gate(self, op: str) -> None:
            if op == held:
                self.entered.set()
                await self.release.wait()

        async def stat(self, **kwargs: Any) -> Rows[EntryRow]:
            await self._gate("stat")
            return await super().stat(**kwargs)

        async def ls(self, **kwargs: Any) -> Rows[EntryRow]:
            await self._gate("ls")
            return await super().ls(**kwargs)

    backend = GateStatStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    attach_task = asyncio.create_task(root._attach_mount(InMemoryStorage(), "/site"))
    await backend.entered.wait()
    await root.close()
    backend.release.set()
    with pytest.raises(ValueError, match="closed"):
        await attach_task


class GateDeleteStorage(InMemoryStorage):
    """An in-memory storage whose ``delete`` waits until the test releases it."""

    def __init__(self) -> None:
        super().__init__()
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def delete(self, **kwargs: Any) -> Rows[Change]:
        self.entered.set()
        await self.release.wait()
        return await super().delete(**kwargs)


async def test_a_mount_added_while_a_removal_deletes_its_directory_is_refused() -> None:
    # The removal deletes the directory after the table changed; a mount added in between would sit on nothing.
    backend = GateDeleteStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    await root.add_mount(InMemoryStorage(name="old"), "/data")
    removal = asyncio.create_task(root.remove_mount("/data"))
    await backend.entered.wait()
    with pytest.raises(ValueError, match="was being removed while this one was checked, so retry"):
        await root.add_mount(InMemoryStorage(name="new"), "/data")
    backend.release.set()
    await removal
    assert Path("/data") not in root._mounts
    await root.add_mount(InMemoryStorage(name="new"), "/data")
    assert (await root.stat("/data")).success is True


class GateListStorage(GateDeleteStorage):
    """A gated-delete storage whose next ``ls``, once armed, reads and then waits."""

    def __init__(self) -> None:
        super().__init__()
        self.armed = False
        self.listed = asyncio.Event()
        self.resume = asyncio.Event()

    async def ls(self, **kwargs: Any) -> Rows[EntryRow]:
        answer = await super().ls(**kwargs)
        if self.armed:
            self.armed = False
            self.listed.set()
            await self.resume.wait()
        return answer


async def test_a_mount_whose_site_was_read_before_a_removal_deleted_it_is_refused() -> None:
    # The site check reads the live directory, the removal then deletes it and ends, and only then the mount commits.
    backend = GateListStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    await root.add_mount(InMemoryStorage(name="old"), "/data")
    removal = asyncio.create_task(root.remove_mount("/data"))
    await backend.entered.wait()
    backend.armed = True
    adding = asyncio.create_task(root.add_mount(InMemoryStorage(name="new"), "/data"))
    await backend.listed.wait()
    backend.release.set()
    await removal
    backend.resume.set()
    with pytest.raises(ValueError, match="was being removed while this one was checked, so retry"):
        await adding
    assert Path("/data") not in root._mounts


async def test_a_storage_whose_removal_is_in_flight_cannot_be_mounted_again_elsewhere() -> None:
    # Else close() would close it as the owned storage of the removal, under its new unowned mount.
    backend = GateDeleteStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    child = ClosingStorage("child")
    await root.add_mount(child, "/a")
    removal = asyncio.create_task(root.remove_mount("/a"))
    await backend.entered.wait()
    with pytest.raises(ValueError, match="still being removed from /a, so retry"):
        await root.add_mount(child, "/b", owned=False)
    backend.release.set()
    await removal
    await root.add_mount(child, "/b", owned=False)
    await root.close()
    assert child.closes == 0


async def test_a_mount_whose_posture_write_outlasts_a_removal_at_its_path_is_refused() -> None:
    class GatePostureStorage(InMemoryStorage):
        def __init__(self) -> None:
            super().__init__(name="slow")
            self.entered = asyncio.Event()
            self.release = asyncio.Event()

        async def set_posture(self, **kwargs: Any) -> Grants:
            self.entered.set()
            await self.release.wait()
            return await super().set_posture(**kwargs)

    root = AsyncVirtualFileSystem(storage=InMemoryStorage())
    slow = GatePostureStorage()
    adding = asyncio.create_task(root.add_mount(slow, "/data", posture="read"))
    await slow.entered.wait()
    await root.add_mount(InMemoryStorage(name="quick"), "/data")
    await root.remove_mount("/data")
    slow.release.set()
    with pytest.raises(ValueError, match="was being removed while this one was checked, so retry"):
        await adding
    assert Path("/data") not in root._mounts


async def test_a_second_close_during_a_removal_closes_its_storage_once() -> None:
    backend = GateDeleteStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    child = ClosingStorage("child")
    await root.add_mount(child, "/data")
    removal = asyncio.create_task(root.remove_mount("/data"))
    await backend.entered.wait()
    await root.close()
    await root.close()
    backend.release.set()
    with pytest.raises(MountError):
        await removal
    assert child.closes == 1


class ClosingStorage(InMemoryStorage):
    """An in-memory storage that counts its closes."""

    def __init__(self, name: str) -> None:
        super().__init__(name=name)
        self.closes = 0

    async def close(self) -> None:
        self.closes += 1
        await super().close()


@pytest.mark.parametrize("owned", [True, False])
async def test_close_during_a_removal_closes_the_owned_storage_being_removed(owned: bool) -> None:
    backend = GateDeleteStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    child = ClosingStorage("child")
    await root.add_mount(child, "/data", owned=owned)
    removal = asyncio.create_task(root.remove_mount("/data"))
    await backend.entered.wait()
    await root.close()
    backend.release.set()
    with pytest.raises(MountError, match="removing its directory failed"):
        await removal
    assert child.closes == (1 if owned else 0)


async def test_a_removal_that_fails_to_delete_its_directory_leaves_the_path_free() -> None:
    backend = GateDeleteStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    await root.add_mount(InMemoryStorage(name="old"), "/data")
    backend.release.set()

    async def refuse(**kwargs: Any) -> Rows[Change]:
        raise RuntimeError("the storage failed")

    backend.delete = refuse
    with pytest.raises(RuntimeError):
        await root.remove_mount("/data")
    await root.add_mount(InMemoryStorage(name="new"), "/data")
    assert Path("/data") in root._mounts


async def test_attach_mount_step_rejects_missing_site() -> None:
    # add_mount would make the directory; only the private attach step refuses it.
    root = AsyncVirtualFileSystem()
    with pytest.raises(ValueError, match="no directory stored"):
        await root._attach_mount(RecorderStorage(), "/nope")


async def test_attach_mount_step_rejects_a_file_at_the_site() -> None:
    # Through add_mount the mkdir refuses first; this pins the site probe's own answer.
    root = AsyncVirtualFileSystem(storage=DictStorage({"/f": "file"}))
    with pytest.raises(ValueError, match="stored as 'file'"):
        await root._attach_mount(RecorderStorage(), "/f")


# ----------------------------------------------------------------------
# add_mount and remove_mount — what a mount change is refused
# ----------------------------------------------------------------------


async def test_add_mount_mkdir_failure_raises_mount_error_with_evidence() -> None:
    # The prose stays a ValueError match for string-matching callers; the
    # structured ResultError list rides on the typed exception.
    root = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await root.write(entries=[Entry(path="/site", content="x")])
    with pytest.raises(MountError, match="Cannot mount at /site") as exc:
        await root.add_mount(InMemoryStorage(), "/site")
    assert isinstance(exc.value, ValueError)
    assert exc.value.errors[0].kind is ErrorKind.exists


async def test_remove_mount_rmdir_failure_raises_mount_error_with_evidence() -> None:
    backend = InMemoryStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    await root.add_mount(InMemoryStorage(name="child"), "/m")
    await backend.write(entries=[Entry(path=Path("/m/foreign.txt"), content="secret")])  # bypasses the router
    with pytest.raises(MountError, match="removing its directory failed") as exc:
        await root.remove_mount("/m")
    assert exc.value.errors[0].kind is ErrorKind.not_empty


async def test_add_mount_rejects_non_storage_backend() -> None:
    root = AsyncVirtualFileSystem()
    with pytest.raises(TypeError, match="read family"):
        await root.add_mount(object(), "/x")  # ty: ignore[invalid-argument-type]
    # Refused before anything changed: no directory was made for the mount.
    assert (await root.stat("/x")).errors[0].kind is ErrorKind.not_found


KERNEL_REFUSAL = "is a kernel, not a storage"


@pytest.fixture(params=["async", "sync", "subclass"])
def kernel_argument(request: pytest.FixtureRequest) -> Iterator[object]:
    """Either face of the kernel, or a subclass of one, handed over where a storage belongs."""
    if request.param == "sync":
        facade = VirtualFileSystem()
        try:
            yield facade
        finally:
            facade.close()
    else:
        yield AsyncVirtualFileSystem() if request.param == "async" else RecorderFS()


def test_init_refuses_a_kernel_as_storage(kernel_argument: object) -> None:
    """Kills: the kernel branch deleted from require_storage, or moved after the structural branch."""
    with pytest.raises(TypeError, match=KERNEL_REFUSAL):
        AsyncVirtualFileSystem(storage=kernel_argument)  # ty: ignore[invalid-argument-type]


async def test_add_mount_refuses_a_kernel_and_asks_no_storage(kernel_argument: object) -> None:
    """Kills: the kernel branch deleted, which binds the kernel after four calls on the root."""
    root_storage = BindableStorage()
    root = AsyncVirtualFileSystem(storage=root_storage)
    root_storage.calls.clear()
    with pytest.raises(TypeError, match=KERNEL_REFUSAL):
        await root.add_mount(kernel_argument, "/n")  # ty: ignore[invalid-argument-type]
    assert [m.path for m in root.mounts()] == ["/"]
    assert root_storage.calls == []


async def test_add_mount_refuses_a_kernel_before_it_reads_a_name(kernel_argument: object) -> None:
    """Kills: the kernel branch moved after the name is read, which answers ValueError for a nameless kernel."""
    with pytest.raises(TypeError, match=KERNEL_REFUSAL):
        await AsyncVirtualFileSystem().add_mount(kernel_argument)  # ty: ignore[invalid-argument-type]


async def test_the_kernel_refusal_names_the_arguments_class() -> None:
    """Kills: the message built from a fixed class name rather than the argument's own."""
    with pytest.raises(TypeError) as refused:
        await AsyncVirtualFileSystem().add_mount(RecorderFS(), "/n")  # ty: ignore[invalid-argument-type]
    assert str(refused.value) == "RecorderFS is a kernel, not a storage; mount its storages instead (see vfs.storage)"


async def test_attach_mount_step_refuses_a_kernel() -> None:
    root_storage = BindableStorage()
    root = AsyncVirtualFileSystem(storage=root_storage)
    root_storage.calls.clear()
    with pytest.raises(TypeError, match=KERNEL_REFUSAL):
        await root._attach_mount(AsyncVirtualFileSystem(), "/data")  # ty: ignore[invalid-argument-type]
    assert root_storage.calls == []


async def test_a_session_keeps_the_read_family_refusal() -> None:
    """Kills: a kernel test that refuses any object with a mount table; a session holds none."""
    fs = AsyncVirtualFileSystem()
    session = await fs.session(authority=Authority.system())
    with pytest.raises(TypeError, match="read family"):
        await fs.add_mount(session, "/s")  # ty: ignore[invalid-argument-type]


async def test_add_mount_rejects_a_non_empty_directory() -> None:
    root = AsyncVirtualFileSystem(storage=DictStorage({"/data": "directory", "/data/kept.txt": "file"}))
    with pytest.raises(ValueError, match="not empty"):
        await root.add_mount(RecorderStorage(), "/data")


async def test_add_mount_rejects_duplicate_path() -> None:
    root = AsyncVirtualFileSystem(storage=BindableStorage())
    await root.add_mount(BindableStorage(), "/data")
    with pytest.raises(ValueError, match="already exists"):
        await root.add_mount(RecorderStorage(), "/data")


async def test_add_mount_rejects_shallower_when_deeper_already_mounted() -> None:
    root = AsyncVirtualFileSystem(storage=BindableStorage())
    await root.add_mount(BindableStorage(), "/a/b")
    with pytest.raises(ValueError, match="deeper mount already sits"):
        await root.add_mount(RecorderStorage(), "/a")


async def test_add_mount_rejects_the_same_storage_object_twice() -> None:
    root = AsyncVirtualFileSystem(storage=BindableStorage())
    shared = BindableStorage()
    await root.add_mount(shared, "/a")
    with pytest.raises(ValueError, match="already mounted"):
        await root.add_mount(shared, "/b")
    assert set(root._mounts) == {Path("/"), Path("/a")}


async def test_root_no_overlay_refuses_every_mount() -> None:
    root = AsyncVirtualFileSystem(storage=BindableStorage(), no_overlay=True)
    with pytest.raises(ValueError, match="does not allow child mounts"):
        await root.add_mount(RecorderStorage(), "/m")


async def test_per_entry_no_overlay_refuses_mounts_beneath_it() -> None:
    root = AsyncVirtualFileSystem(storage=BindableStorage())
    await root.add_mount(BindableStorage(), "/locked", no_overlay=True)
    with pytest.raises(ValueError, match="does not allow mounts beneath"):
        await root.add_mount(RecorderStorage(), "/locked/inner")


# ----------------------------------------------------------------------
# the private detach step — table surgery only
# ----------------------------------------------------------------------


async def test_detach_mount_step_is_pure_table_surgery() -> None:
    # remove_mount also deletes the directory; the private detach step alone does no I/O.
    root = AsyncVirtualFileSystem(storage=BindableStorage())
    child = RecorderStorage()
    await root.add_mount(child, "/data")
    removed = await root._detach_mount("/data")
    assert removed.storage is child
    assert Path("/data") not in root._mounts
    assert child.calls == []  # no storage I/O on detach


async def test_detach_mount_step_rejects_missing() -> None:
    # The private detach step refuses on its own; remove_mount's case is below.
    root = AsyncVirtualFileSystem()
    with pytest.raises(ValueError, match="No mount at"):
        await root._detach_mount("/nope")


async def test_detach_mount_step_refuses_while_deeper_mounts_exist() -> None:
    # The private detach step refuses on its own; remove_mount's case is below.
    root = AsyncVirtualFileSystem(storage=BindableStorage())
    await root.add_mount(BindableStorage(), "/a")
    await root.add_mount(RecorderStorage(), "/a/b")
    with pytest.raises(ValueError, match="deeper mounts exist"):
        await root._detach_mount("/a")
    assert Path("/a") in root._mounts


# ----------------------------------------------------------------------
# add_mount — mkdir-if-absent, then attach
# ----------------------------------------------------------------------


async def test_add_mount_path_defaults_to_storage_name() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(InMemoryStorage(name="data"))
    assert Path("/data") in root._mounts


async def test_add_mount_requires_path_or_named_storage() -> None:
    root = AsyncVirtualFileSystem()
    with pytest.raises(ValueError, match="path or a named storage"):
        await root.add_mount(RecorderStorage(name=""))


async def test_add_mount_creates_missing_parents_when_asked() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/a/b/c", parents=True)
    assert Path("/a/b/c") in root._mounts


async def test_add_mount_without_parents_raises_on_missing_ancestor() -> None:
    root = AsyncVirtualFileSystem()
    with pytest.raises(ValueError):
        await root.add_mount(RecorderStorage(), "/a/b/c")
    assert Path("/a/b/c") not in root._mounts


async def test_add_mount_onto_preexisting_empty_dir_succeeds() -> None:
    root = AsyncVirtualFileSystem()
    await root.mkdir("/data")
    await root.add_mount(RecorderStorage(), "/data")
    assert Path("/data") in root._mounts


async def test_add_mount_after_restart_mounts_again_onto_existing_empty_dir() -> None:
    # A fresh router over the same persistent backend can mount again at the
    # same site: mkdir(exist_ok=True) then an empty-directory attach, not a
    # fused create that would fail every process restart.
    backend = InMemoryStorage()
    first = AsyncVirtualFileSystem(storage=backend)
    await first.add_mount(InMemoryStorage(name="child"), "/data")
    second = AsyncVirtualFileSystem(storage=backend)
    await second.add_mount(InMemoryStorage(name="child2"), "/data")
    assert Path("/data") in second._mounts


async def test_add_mount_restores_a_deleted_empty_mount_point_and_mounts_there() -> None:
    root = AsyncVirtualFileSystem()
    await root.mkdir("/data")
    assert (await root.delete("/data")).success is True
    await root.add_mount(RecorderStorage(), "/data")
    assert Path("/data") in root._mounts


async def test_add_mount_failed_attach_leaves_the_directory() -> None:
    # No rollback: a plain empty directory is a valid future mount site.
    root = AsyncVirtualFileSystem()
    shared = RecorderStorage()
    await root.add_mount(shared, "/first")
    with pytest.raises(ValueError, match="already mounted"):
        await root.add_mount(shared, "/second")  # aliasing fails the attach half
    stat = await root.stat("/second")
    assert stat.success is True
    assert stat.one().kind == "directory"


async def test_add_remove_readd_mount_cycle_is_clean() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/data")
    await root.remove_mount("/data")
    assert Path("/data") not in root._mounts
    await root.add_mount(RecorderStorage(), "/data")
    assert Path("/data") in root._mounts


# ----------------------------------------------------------------------
# remove_mount — detach, then a strict rmdir
# ----------------------------------------------------------------------


async def test_remove_mount_detaches_and_rmdirs() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/data")
    await root.remove_mount("/data")
    assert Path("/data") not in root._mounts
    stat = await root.stat("/data")
    assert stat.success is False
    assert stat.errors[0].kind is ErrorKind.not_found


async def test_remove_mount_parks_the_directory_in_trash_restorable() -> None:
    # Unmount never destroys: the empty mount directory is deleted where
    # it sits, and restore brings it back as a plain directory.
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/data")
    await root.remove_mount("/data")
    assert (await root.stat("/data")).success is False
    restored = await root.restore("/data")
    assert restored.success is True
    assert (await root.stat("/data")).one().kind == "directory"


async def test_a_destroy_reclaims_the_deleted_mount_directory() -> None:
    root = AsyncVirtualFileSystem(storage=InMemoryStorage(trash_days=0))
    await root.add_mount(RecorderStorage(), "/data")
    await root.remove_mount("/data")
    deleted = (await root.ls("/trash")).rows
    assert [str(o.path) for o in deleted] == ["/trash/data"]
    reclaimed = await root.destroy()
    assert reclaimed.success is True
    assert [str(o.path) for o in reclaimed.rows] == ["/trash/data"]
    assert (await root.stat("/data")).success is False
    assert (await root.ls("/trash")).rows == ()


async def test_every_mutation_at_a_mounted_trash_view_address_is_invalid() -> None:
    # Every mutating verb but restore and destroy answers invalid at the path the caller sent,
    # before any storage is asked — never not_found at a path it never sent.
    storage = InMemoryStorage()
    root = AsyncVirtualFileSystem()
    await root.add_mount(storage, "/m")
    assert (await root.write(path="/m/d/f.md", content="one", parents=True)).success is True
    assert (await root.write(path="/m/live.md", content="live")).success is True
    assert (await root.delete(path="/m/d")).success is True
    view = "/trash/m"
    attempts = {
        "write": root.write(path=f"{view}/x.md", content="x"),
        "write entries": root.write(entries=[Entry(path=f"{view}/x.md", content="x")]),
        "mkdir": root.mkdir(path=f"{view}/nd"),
        "edit": root.edit(path=f"{view}/d/f.md", old="one", new="two"),
        "delete": root.delete(path=f"{view}/d"),
        "move into": root.move(src="/m/live.md", dest=f"{view}/live.md"),
        "copy into": root.copy(src="/m/live.md", dest=f"{view}/c.md"),
        "move out": root.move(src=f"{view}/d/f.md", dest="/m/h.md"),
        "copy out": root.copy(src=f"{view}/d/f.md", dest="/m/h.md"),
        "write at the head": root.write(path=view, content="x"),
        "mkdir at the head": root.mkdir(path=view),
        "delete the head": root.delete(path=view),
        "restore the head": root.restore(path=view),
        "move onto the head": root.move(src="/m/live.md", dest=view),
    }
    for label, attempt in attempts.items():
        result = await attempt
        assert result.success is False, label
        [error] = result.errors
        assert error.kind is ErrorKind.invalid, (label, error)
        assert error.path is not None and error.path.startswith(view), (label, error)
    # Only restore names a deleted row by its trash path, and it brings the directory back.
    restored = await root.restore(path=f"{view}/d")
    assert restored.success is True and (await root.read(path="/m/d/f.md")).one().content == "one"
    # Destroy names a deleted row by its trash path too, and only destroy addresses the head itself.
    assert (await root.delete(path="/m/d")).success is True
    destroyed = await root.destroy(path=f"{view}/d")
    assert [(str(o.path), o.status) for o in destroyed.rows] == [
        (f"{view}/d", "destroyed"),
        (f"{view}/d/f.md", "destroyed"),
    ]
    assert (await root.destroy(path=view)).success is True
    # An edge endpoint in the view is refused invalid before storage dispatch.
    edged = await root.mkedge(source=f"{view}/d/f.md", target="/m/live.md", edge_type="cites")
    assert edged.success is False and edged.errors[0].kind is ErrorKind.invalid
    # The mount-local meta root is reserved too, and the live row is untouched.
    assert (await root.write(path="/m/.vfs", content="x")).errors[0].kind is ErrorKind.invalid
    assert (await root.read(path="/m/live.md")).one().content == "live"
    assert (await root.ls(path=view)).rows == ()


async def test_remove_mount_rejects_missing() -> None:
    root = AsyncVirtualFileSystem()
    with pytest.raises(ValueError, match="No mount at"):
        await root.remove_mount("/nope")


async def test_remove_mount_refuses_while_deeper_mounts_exist() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(BindableStorage(), "/a", parents=True)
    await root.add_mount(RecorderStorage(), "/a/b", parents=True)
    with pytest.raises(ValueError, match="deeper mounts exist"):
        await root.remove_mount("/a")
    assert Path("/a") in root._mounts


async def test_remove_mount_of_a_non_empty_directory_fails_loud_and_leaves_it() -> None:
    backend = InMemoryStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    await root.add_mount(InMemoryStorage(name="child"), "/m")
    await backend.write(entries=[Entry(path=Path("/m/foreign.txt"), content="secret")])  # bypasses the router entirely
    with pytest.raises(ValueError, match="removing its directory failed"):
        await root.remove_mount("/m")
    assert Path("/m") not in root._mounts  # the detach half stands
    stat = await backend.stat(path=Path("/m"))
    assert stat.success is True
    assert stat.one().kind == "directory"
    foreign = await backend.stat(path=Path("/m/foreign.txt"))
    assert foreign.success is True  # the foreign row survives untouched


# ----------------------------------------------------------------------
# the gate — a mount change is a write at its mount point
# ----------------------------------------------------------------------


async def test_a_read_only_parent_refuses_a_new_mount_even_onto_an_existing_directory() -> None:
    # The directory is already there, so nothing would be written: the mount itself
    # is the change. Both add_mount and the private attach step ask the gate.
    backend = InMemoryStorage()
    await backend.mkdir(path=Path("/data"))
    root = AsyncVirtualFileSystem(storage=backend, permissions="read")
    for attach in (root.add_mount, root._attach_mount):
        with pytest.raises(MountError, match="Cannot mount at /data") as exc:
            await attach(InMemoryStorage(), "/data")
        assert exc.value.errors[0].kind is ErrorKind.read_only
    assert set(root._mounts) == {Path("/")}


async def test_a_read_only_parent_refuses_to_lose_a_mount_and_keeps_it() -> None:
    root = AsyncVirtualFileSystem()
    child = InMemoryStorage()
    await root.add_mount(child, "/data")
    await root.update_mount("/", permissions="read")
    # Both remove_mount and the private detach step ask the gate.
    for detach in (root.remove_mount, root._detach_mount):
        with pytest.raises(MountError, match="Cannot unmount /data") as exc:
            await detach("/data")
        assert exc.value.errors[0].kind is ErrorKind.read_only
    assert root._mounts[Path("/data")].storage is child  # refused before the mount was dropped
    await root.update_mount("/", permissions="read_write")
    assert (await root.remove_mount("/data")).storage is child


async def test_a_parent_that_masks_the_write_refuses_the_mount_change() -> None:
    # add_mount's mkdir meets the mask first; the private attach step asks the gate itself.
    no_mkdir = AsyncVirtualFileSystem(storage=BindableStorage(), deny_ops={"mkdir"})
    for attach in (no_mkdir.add_mount, no_mkdir._attach_mount):
        with pytest.raises(MountError, match="Cannot mount at /n") as exc:
            await attach(RecorderStorage(), "/n")
        assert exc.value.errors[0].kind is ErrorKind.unsupported
    assert set(no_mkdir._mounts) == {Path("/")}

    no_delete = AsyncVirtualFileSystem(storage=BindableStorage(), deny_ops={"delete"})
    await no_delete.add_mount(RecorderStorage(), "/n")
    with pytest.raises(MountError, match="Cannot unmount /n") as exc:
        await no_delete.remove_mount("/n")
    assert exc.value.errors[0].kind is ErrorKind.unsupported
    assert Path("/n") in no_delete._mounts


async def test_every_map_above_a_mount_point_gates_it_and_the_mounts_own_map_does_not() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(InMemoryStorage(), "/a", permissions=read_only(write=["/inbox"]))
    with pytest.raises(MountError, match="Cannot mount at /a/b"):
        await root.add_mount(InMemoryStorage(), "/a/b")
    await root.add_mount(InMemoryStorage(), "/a/inbox", permissions="read")
    # The mount at /a/inbox is read-only beneath itself; its own site is /a's to judge.
    await root.remove_mount("/a/inbox")
    assert set(root._mounts) == {Path("/"), Path("/a")}


# ----------------------------------------------------------------------
# close — snapshot-and-clear under the lock, dispose outside it
# ----------------------------------------------------------------------


async def test_close_disposes_owned_backends_and_clears_the_table() -> None:
    root = AsyncVirtualFileSystem()
    a, b = SpyCloseStorage(), SpyCloseStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    await root.close()
    assert a.close_count == 1
    assert b.close_count == 1
    assert root._mounts == {}
    assert root._sorted_mount_paths == []


async def test_close_disposes_the_root_backend_too() -> None:
    backend = SpyCloseStorage()
    root = AsyncVirtualFileSystem(storage=backend)
    await root.close()
    assert backend.close_count == 1


async def test_close_never_disposes_an_unowned_backend() -> None:
    owned, shared = SpyCloseStorage(), SpyCloseStorage()
    root = AsyncVirtualFileSystem()
    await root.add_mount(owned, "/owned", owned=True)
    await root.add_mount(shared, "/shared", owned=False)
    await root.close()
    assert owned.close_count == 1
    assert shared.close_count == 0


async def test_close_dedupes_the_same_storage_mounted_twice_via_direct_table_edit() -> None:
    # add_mount() forbids aliasing; reach the malformed shape directly to
    # prove close()'s identity-dedup holds even then.
    shared = SpyCloseStorage()
    root = AsyncVirtualFileSystem(storage=shared)
    root._mounts[Path("/x")] = Mount(path=Path("/x"), storage=shared, declared_caps=shared.capabilities())
    root._sorted_mount_paths = sorted(root._mounts, reverse=True)
    await root.close()
    assert shared.close_count == 1


async def test_close_collects_a_single_failure_and_raises_it_directly() -> None:
    root = AsyncVirtualFileSystem()
    good = SpyCloseStorage()
    await root.add_mount(BadCloseStorage(), "/bad")
    await root.add_mount(good, "/good")
    with pytest.raises(RuntimeError, match="boom"):
        await root.close()
    assert good.close_count == 1  # the sibling was not stranded
    assert root._mounts == {}


async def test_close_groups_multiple_failures() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(BadCloseStorage(), "/a")
    await root.add_mount(BadCloseStorage(), "/b")
    with pytest.raises(ExceptionGroup):
        await root.close()
    assert root._mounts == {}


@pytest.mark.timeout(60)
async def test_close_disposes_concurrently_not_sequentially() -> None:
    # Each close waits for the other's to begin: closed in turn, the first waits for ever and the deadline fails it.
    first, second = asyncio.Event(), asyncio.Event()
    a, b = MeetsAtCloseStorage(first, second), MeetsAtCloseStorage(second, first)
    root = AsyncVirtualFileSystem(close_timeout=math.inf)
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    await root.close()
    assert (a.close_count, b.close_count) == (1, 1)


async def test_close_cancellation_parks_disposal_for_a_retry() -> None:
    gate = asyncio.Event()
    storage = GatedCloseStorage(gate)
    root = AsyncVirtualFileSystem()
    await root.add_mount(storage, "/a")
    task = asyncio.ensure_future(root.close())
    await asyncio.sleep(0)  # let close() snapshot-clear and reach the gate
    assert root._mounts == {}
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert root._mounts == {}
    assert storage.close_count == 0  # disposal parked, not lost
    gate.set()
    await root.close()  # the retry drains the parked snapshot
    assert storage.close_count == 1


@pytest.mark.parametrize(
    "call",
    [
        lambda fs: fs.read("/f.txt"),
        lambda fs: fs.ls("/"),
        lambda fs: fs.write(entries=[Entry(path="/f.txt", content="x")]),
        lambda fs: fs.glob("*.py"),
        lambda fs: fs.mkedge(source="/a.py", target="/b.py", edge_type="imports"),
        lambda fs: fs.rmedge(source="/a.py", target="/b.py", edge_type="imports"),
        lambda fs: fs.move(src="/a", dest="/b"),
    ],
)
async def test_closed_router_answers_backend_unavailable_for_every_verb(call: Any) -> None:
    root = AsyncVirtualFileSystem()
    await root.close()
    result = await call(root)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.backend_unavailable
    assert result.errors[0].message == "Backend unavailable: the filesystem is closed"


@pytest.mark.parametrize(
    "call",
    [
        lambda fs: fs.read("/a.txt"),
        lambda fs: fs.stat("/a.txt"),
        lambda fs: fs.glob("*.txt"),
        lambda fs: fs.write(path="/b.txt", content="late"),
    ],
    ids=["read", "stat", "glob", "write"],
)
async def test_a_call_a_close_overtakes_in_its_storage_leaves_no_file_beside_the_database(
    call: Any, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a storage that a call still running opens again, once the file system that owns it has closed it."""
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/vfs.sqlite")
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/a.txt", content="x")).success is True
    ready, past, closed = storage._host.ensure_ready, asyncio.Event(), asyncio.Event()

    async def overtaken() -> ResultError | None:
        refusal = await ready()
        past.set()
        await closed.wait()
        return refusal

    monkeypatch.setattr(storage._host, "ensure_ready", overtaken)
    running = asyncio.ensure_future(call(fs))
    await past.wait()
    await fs.close()
    closed.set()
    result = await running
    assert [error.message for error in result.errors] == ["Backend unavailable: the filesystem is closed"]
    assert [entry.name for entry in tmp_path.iterdir()] == ["vfs.sqlite"]


async def test_a_close_whose_timeout_a_transaction_outlasts_raises_and_leaves_nothing_open(
    tmp_path: pathlib.Path,
) -> None:
    """Guards a close that returns beside a running write as if all were closed, or one that waits with no bound."""
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/vfs.sqlite")
    fs = AsyncVirtualFileSystem(storage=storage, close_timeout=0.01)
    inside, release = asyncio.Event(), asyncio.Event()

    async def hold() -> None:
        inside.set()
        await release.wait()

    with seams.installed("mutate:before-commit", hold):
        running = asyncio.ensure_future(storage.write(entries=[Entry(path=Path("/a.txt"), content="x")]))
        await inside.wait()
        with pytest.raises(TimeoutError):
            await fs.close()
        release.set()
        assert (await running).success is True
    assert [entry.name for entry in tmp_path.iterdir()] == ["vfs.sqlite"]


# ----------------------------------------------------------------------
# the busy guard — EBUSY on a live mount point
# ----------------------------------------------------------------------


async def test_busy_guard_blocks_delete_at_a_mount_point() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/m", parents=True)
    result = await root.delete("/m")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy


async def test_busy_guard_blocks_delete_of_a_region_containing_a_mount() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/a/m", parents=True)
    result = await root.delete("/a", cascade=True)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy


async def test_busy_guard_blocks_move_dest_onto_a_mount_point() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/m", parents=True)
    result = await root.move(src="/x.txt", dest="/m")
    assert result.errors[0].kind is ErrorKind.busy


async def test_busy_guard_blocks_move_src_subtree_containing_a_mount() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/a/m", parents=True)
    result = await root.move(src="/a", dest="/b")
    assert result.errors[0].kind is ErrorKind.busy


async def test_busy_guard_blocks_copy_onto_a_mount_point() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/m", parents=True)
    result = await root.copy(src="/x.txt", dest="/m")
    assert result.errors[0].kind is ErrorKind.busy


async def test_copy_from_a_subtree_containing_a_mount_is_not_busy() -> None:
    # copy only busy-gates the destination region — the source side is fine.
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/a/m", parents=True)
    result = await root.copy(src="/a", dest="/b")
    assert result.success is True


# ----------------------------------------------------------------------
# shadow filtering — a deeper mount fully shadows the shallower storage
# ----------------------------------------------------------------------


async def test_shadow_filter_drops_ls_rows_beneath_a_deeper_mount() -> None:
    ghost = GhostStorage(mount_path="/a", ghost_path="/a/ghost.txt")
    root = AsyncVirtualFileSystem(storage=ghost)
    await root.add_mount(RecorderStorage(), "/a")
    result = await root.ls("/")
    assert "/a/ghost.txt" not in result.paths
    assert result.paths == ("/a", "/dev", "/mcp", "/trash")


async def test_shadow_filter_drops_tree_rows_beneath_a_deeper_mount() -> None:
    ghost = GhostStorage(mount_path="/a", ghost_path="/a/deep/ghost.txt")
    root = AsyncVirtualFileSystem(storage=ghost)
    await root.add_mount(RecorderStorage(), "/a")
    result = await root.tree("/")
    assert "/a/deep/ghost.txt" not in result.paths
    assert "/a" in result.paths


async def above_a_deeper_mount(outer: BindableStorage) -> AsyncVirtualFileSystem:
    """A file system with ``outer`` mounted at ``/m`` and a deeper mount at ``/m/a``."""
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(outer, "/m")
    await fs.add_mount(RecorderStorage(), "/m/a")
    return fs


async def test_shadow_filter_drops_a_walks_nodes_beneath_a_deeper_mount_and_the_edges_that_leave_them() -> None:
    """Breaks if such a walk raises, keeps a node there or an edge that leaves one, or drops an edge that ends there."""
    fs = await above_a_deeper_mount(GhostWalkStorage())
    walked = await fs.traverse("outbound", path="/m/x.md")
    assert type(walked) is Graph and walked.success is True
    assert [(node.path, node.depth) for node in walked.nodes] == [("/m/x.md", 0), ("/m/y.md", 1)]
    assert walked.paths == ("/m/x.md", "/m/y.md")
    edges = [(edge.source, edge.type, edge.target) for edge in walked.edges]
    assert edges == [("/m/x.md", "ref", "/m/a/ghost.md"), ("/m/x.md", "ref", "/m/y.md")]


# Each rights verb, sent to the mount at /m; the two member verbs name the mount by ``path`` alone.
RIGHTS_ABOVE: dict[str, Callable[[AsyncVirtualFileSystem], Awaitable[Grants]]] = {
    "grant": lambda fs: fs.grant("/m/eng", "bob", "read"),
    "revoke": lambda fs: fs.revoke("/m/eng", "bob"),
    "grants": lambda fs: fs.grants("/m/eng"),
    "set_posture": lambda fs: fs.set_posture("/m/eng", "read"),
    "add_member": lambda fs: fs.add_member("group:eng", "bob", path="/m"),
    "remove_member": lambda fs: fs.remove_member("group:eng", "bob", path="/m"),
}


@pytest.mark.parametrize("op", sorted(RIGHTS_ABOVE))
async def test_a_rights_verb_on_a_mount_above_a_deeper_mount_answers_its_grants_under_the_mount_once(op: str) -> None:
    """Breaks if a rights verb sent to a mount above a deeper mount raises, or its prefix carries the mount twice."""
    outer = BindableEchoStorage()
    fs = await above_a_deeper_mount(outer)
    answer = await RIGHTS_ABOVE[op](fs)
    assert type(answer) is Grants and answer.success is True and answer.ops == (op,)
    assert outer.calls[-1][0] == op
    if op in ("add_member", "remove_member"):
        assert answer.members == (Membership(principal_id="echo", group_id="group:echo"),)
        assert answer.grants is None
    else:
        assert answer.grants == (Grant(principal_id="echo", path_prefix="/m/hit.md"),)
        assert answer.members is None


async def test_exec_on_a_mount_above_a_deeper_mount_answers_what_the_storage_ran() -> None:
    """Breaks if an ``exec`` sent to a mount above a deeper mount raises, or loses what the storage printed."""
    fs = await above_a_deeper_mount(RunningStorage())
    ran = await fs.exec("/m/tool")
    assert type(ran) is Run
    assert (ran.success, ran.ops, ran.stdout, ran.exit_code) == (True, ("exec",), "ran\n", 3)


# ----------------------------------------------------------------------
# capabilities — union of mount snapshots, taken when each is attached
# ----------------------------------------------------------------------


def test_capabilities_reflects_backend_declared_set() -> None:
    root = AsyncVirtualFileSystem(storage=ReadFamilyStorage())
    assert root.capabilities() == frozenset({"read", "stat", "ls", "tree", "exec"})


async def test_capabilities_is_the_union_across_mounts() -> None:
    root = AsyncVirtualFileSystem(deny_ops={"exec"})
    narrow = RecorderStorage(caps=frozenset({"read", "stat", "ls", "tree", "exec"}))
    await root.add_mount(narrow, "/tools", parents=True)
    assert "exec" in root.capabilities()


async def test_capability_snapshot_is_taken_at_mount_time_not_live() -> None:
    storage = RecorderStorage(caps=frozenset({"read", "stat", "ls", "tree"}))
    root = AsyncVirtualFileSystem(storage=BindableStorage(caps=frozenset({"read", "stat", "ls", "tree", "mkdir"})))
    await root.add_mount(storage, "/m", parents=True)
    storage._caps = frozenset({"read", "stat", "ls", "tree", "search"})  # backend grows live
    assert "search" not in root.capabilities()  # router still sees the mount-time snapshot


# ----------------------------------------------------------------------
# permission composition — most restrictive layer from / down wins
# ----------------------------------------------------------------------


async def test_readonly_root_makes_a_writable_mount_readonly() -> None:
    root = AsyncVirtualFileSystem(storage=InMemoryStorage())
    child = RecorderStorage()
    await root.add_mount(child, "/scratch", permissions="read_write")
    await root.update_mount("/", permissions="read")
    result = await root.write(entries=[Entry(path="/scratch/f.txt", content="x")])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.read_only
    assert child.calls == []


# ----------------------------------------------------------------------
# resolution — _match_mount / _resolve_terminal, one table, longest prefix
# ----------------------------------------------------------------------


async def test_match_mount_longest_prefix() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/a", parents=True)
    await root.add_mount(RecorderStorage(), "/ab", parents=True)
    long_match = root._match_mount(Path("/ab/x"))
    short_match = root._match_mount(Path("/a/x"))
    assert long_match is not None and long_match.path == "/ab"
    assert short_match is not None and short_match.path == "/a"


async def test_resolve_terminal_root_fallback() -> None:
    root = AsyncVirtualFileSystem()
    terminal = root._resolve_terminal(Path("/nope/file.txt"))
    assert terminal.mount.path == "/"
    assert terminal.rel == "/nope/file.txt"


async def test_resolve_terminal_at_a_mount_point() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/data", parents=True)
    terminal = root._resolve_terminal(Path("/data"))
    assert terminal.mount.storage is child
    assert terminal.rel == "/"


# ----------------------------------------------------------------------
# tree — depth budget across mounted regions
# ----------------------------------------------------------------------


async def test_tree_budgets_depth_across_mounted_regions() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/data/a", parents=True)

    # A mount deeper than the listing goes is not asked at all.
    depth1 = await root.tree("/", max_depth=1)
    assert set(depth1.paths) == {"/bin", "/data", "/dev", "/mcp", "/trash"}
    assert child.calls == []

    # A mount exactly at the depth shows its own row, which one stat gives, and is not listed.
    head = ("stat", {"path": "/", "columns": None})
    depth2 = await root.tree("/", max_depth=2)
    assert {path for path in depth2.paths if not path.startswith("/bin/")} == {
        "/bin",
        "/data",
        "/data/a",
        "/dev",
        "/mcp",
        "/trash",
    }
    assert child.calls == [head]

    child.calls.clear()
    await root.tree("/", max_depth=3)
    assert sorted(child.calls, key=str) == [head, ("tree", {"path": "/", "max_depth": 1, "columns": None})]

    child.calls.clear()
    await root.tree("/")
    assert sorted(child.calls, key=str) == [head, ("tree", {"path": "/", "max_depth": None, "columns": None})]


async def test_tree_skips_incapable_mount_with_info_record() -> None:
    root = AsyncVirtualFileSystem()
    capable = RecorderStorage()
    dim = RecorderStorage(caps=frozenset({"read", "stat", "ls"}))  # no "tree"
    await root.add_mount(capable, "/data/a", parents=True)
    await root.add_mount(dim, "/data/b", parents=True)
    result = await root.tree("/")
    assert result.success is True
    assert {"/data", "/data/a", "/data/b"} <= set(result.paths)
    assert dim.calls == [("stat", {"path": "/", "columns": None})]  # its row is shown, and it is asked no tree
    [skip] = result.errors
    assert skip.kind is ErrorKind.unsupported
    assert skip.severity is Severity.info
    assert skip.path == "/data/b"


async def test_tree_budgets_depth_from_a_non_root_target() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/data/a/b", parents=True)

    # The mount sits two segments beneath the target: depth 2 exhausts the
    # budget at the mount point, whose row is the mounted root and is not listed.
    head = ("stat", {"path": "/", "columns": None})
    depth2 = await root.tree("/data", max_depth=2)
    assert set(depth2.paths) == {"/data/a", "/data/a/b"}
    assert child.calls == [head]

    child.calls.clear()
    await root.tree("/data", max_depth=3)
    assert sorted(child.calls, key=str) == [head, ("tree", {"path": "/", "max_depth": 1, "columns": None})]


async def test_tree_dead_descent_demotes_beside_live_rows() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(TransportFailStorage(), "/data/dead", parents=True)
    result = await root.tree("/")
    assert result.success is True
    assert {"/data", "/data/dead"} <= set(result.paths)
    [warning] = result.errors
    assert warning.severity is Severity.warning
    assert warning.kind is ErrorKind.backend_unavailable


# ----------------------------------------------------------------------
# fan-out — a scope with mounts beneath it expands into a region
# ----------------------------------------------------------------------


async def test_scoped_fanout_expands_into_mounts_beneath_the_scope() -> None:
    root = AsyncVirtualFileSystem(storage=DictStorage({"/data": "directory"}))
    inside = ScopeSpyStorage(echo_path="/inside.txt")
    await root.add_mount(inside, "/data/a")
    result = await root.grep("g", paths=("/data",))
    assert result.success is True
    assert result.paths == ("/data/a/inside.txt",)
    # The covered mount sees the scope as its whole-subtree residual.
    assert inside.scopes == [("/**",)]


async def test_scope_at_exact_mount_point_dispatches_scoped_not_expanded() -> None:
    root = AsyncVirtualFileSystem()
    spy = ScopeSpyStorage()
    await root.add_mount(spy, "/data/a", parents=True)
    result = await root.grep("g", paths=("/data/a",))
    assert result.paths == ("/data/a/hit.md",)
    # A scope at the exact mount point residuates to the same whole-subtree
    # glob — the seam payload is invariant to how the scope was named.
    assert spy.scopes == [("/**",)]


# ----------------------------------------------------------------------
# grouped-vs-single classification equivalence against stored directories
# ----------------------------------------------------------------------


async def test_grouped_and_single_delete_agree_on_a_stored_directory() -> None:
    # No synthesized spine rows anymore: a plain stored directory classifies
    # identically whichever input shape addresses it — storage truth, not a
    # router-side special case.
    root = AsyncVirtualFileSystem()
    await root.mkdir("/data/sub", parents=True)
    single = await root.delete("/data", cascade=False)
    grouped = await root.delete(paths=["/data"], cascade=False)
    assert single.success is False
    assert grouped.success is False
    assert single.errors[0].kind is grouped.errors[0].kind is ErrorKind.not_empty


# ----------------------------------------------------------------------
# probe and lifecycle edges — closed tables, odd stat answers, dead ls
# ----------------------------------------------------------------------


class _CancelledCloseStorage(RecorderStorage):
    """Owned storage whose disposal is cancelled mid-flight."""

    async def close(self) -> None:
        raise asyncio.CancelledError


async def test_attach_mount_step_on_a_closed_filesystem_is_refused() -> None:
    # add_mount's mkdir would answer first; this pins the private probe's own closed check.
    fs = AsyncVirtualFileSystem()
    await fs.close()
    with pytest.raises(ValueError, match="filesystem is closed"):
        await fs._attach_mount(RecorderStorage(), "/m")


async def test_match_mount_is_none_only_when_closed() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.close()
    assert fs._match_mount(Path("/anything")) is None


async def test_attach_mount_step_advises_mkdir_when_stat_answers_without_the_row() -> None:
    # The private attach step's probe reads a stat that omits the site row as "nothing stored".
    root = AsyncVirtualFileSystem(storage=CannedStorage({"stat": Rows[EntryRow](ops=("stat",), rows=[])}))
    with pytest.raises(ValueError, match="no directory stored"):
        await root._attach_mount(RecorderStorage(), "/m")


async def test_attach_mount_step_surfaces_a_failed_mount_point_listing() -> None:
    # The private attach step's probe passes a failed ls on as the refusal.
    answers = {
        "stat": Rows[EntryRow](ops=("stat",), rows=[EntryRow(path=Path("/m"), kind="directory")]),
        "ls": refused("ls", ResultError(kind=ErrorKind.internal, message="listing broke")),
    }
    root = AsyncVirtualFileSystem(storage=CannedStorage(answers))
    with pytest.raises(ValueError, match="listing broke"):
        await root._attach_mount(RecorderStorage(), "/m")


async def test_close_reraises_cancellation_from_a_storage_close() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(_CancelledCloseStorage(), "/m")
    with pytest.raises(asyncio.CancelledError):
        await fs.close()
    assert fs._match_mount(Path("/m")) is None


# ----------------------------------------------------------------------
# Root layout: reserved root names and views listed at /
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "reserved"),
    [
        ("/bin", "bin"),
        ("/bin/x", "bin"),
        ("/dev", "dev"),
        ("/home", "home"),
        ("/mcp", "mcp"),
        ("/proc", "proc"),
        ("/trash", "trash"),
    ],
)
async def test_add_mount_refuses_every_reserved_root_name_with_zero_statements(path: str, reserved: str) -> None:
    """Mutant: drop the reserved-name check in add_mount, and a mount lands under a reserved root name."""
    storage = RecorderStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    with pytest.raises(MountError) as refused_mount:
        await fs.add_mount(InMemoryStorage(name="child"), path, parents=True, authority=Authority.system())
    assert refused_mount.value.result is not None
    [error] = refused_mount.value.result.errors
    assert error.kind is ErrorKind.invalid
    assert error.path == Path(path)
    assert reserved in str(refused_mount.value)
    assert storage.calls == []
    assert [mount.path for mount in fs.mounts()] == [Path("/")]
    await fs.close()


async def test_add_mount_admits_reserved_name_inside_a_mount() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/data", authority=Authority.system())
    await fs.add_mount(InMemoryStorage(), "/data/bin", parents=True, authority=Authority.system())
    assert Path("/data/bin") in [mount.path for mount in fs.mounts()]
    await fs.close()


async def test_ls_root_lists_views_mounts_and_session_tmp() -> None:
    """Mutant: omit views from ls / or show /tmp outside a session, and the root listing drifts."""
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    ann = Authority.of(Principal("ann"))
    await fs.add_mount(InMemoryStorage(), "/data", authority=system)

    listed = await fs.ls("/", authority=system)
    assert listed.success
    assert listed.paths == ("/bin", "/data", "/dev", "/home", "/mcp", "/trash")
    assert all(row.kind == "directory" for row in listed.rows)
    assert (await fs.stat("/proc", authority=system)).errors[0].kind is ErrorKind.not_found

    session = await fs.session("s1", principal="ann")
    assert (await fs.ls("/", authority=system)).paths == ("/bin", "/data", "/dev", "/home", "/mcp", "/tmp", "/trash")
    assert (await fs.ls("/", authority=ann)).paths == ("/bin", "/data", "/dev", "/home", "/mcp", "/trash")
    assert (await session.ls("/")).paths == ("/bin", "/data", "/dev", "/home", "/mcp", "/tmp", "/trash")
    await fs.close()


@pytest.mark.parametrize("path", ["/bin", "/bin/x"])
async def test_no_storage_is_mounted_at_bin(path: str) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    with pytest.raises(MountError, match="bin"):
        await fs.add_mount(InMemoryStorage(name="child"), path, parents=True, authority=Authority.system())
    assert [mount.path for mount in fs.mounts()] == [Path("/")]
    await fs.close()
