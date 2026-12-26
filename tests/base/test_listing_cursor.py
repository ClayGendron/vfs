"""The listing cursor at the kernel: ``after=`` and ``limit=`` on ``ls``, ``tree`` and ``glob``, across mounts.

A drained listing is checked against the same listing asked whole: the same rows, in path order, none
repeated and none lost. Counts are calls on a storage, never clocks.
"""

from __future__ import annotations

import functools
import inspect
from typing import TYPE_CHECKING, Any, TypeVar

import pytest

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs import cursor as cursor_module
from vfs.authority import Authority, Principal
from vfs.deadline import Deadline
from vfs.models import Entry, EntryRow
from vfs.offload import wall_truncation
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import ErrorKind, Outcome, Rows
from vfs.session import AsyncSession
from vfs.storage import TransportError
from vfs.sync import Session, VirtualFileSystem

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
ANONYMOUS = Authority.anonymous()
LISTING_OPS = ("ls", "tree", "glob")

A = TypeVar("A", bound=Outcome)


def ok(result: A) -> A:
    assert result.success is True, result.error_message
    return result


class Spied(InMemoryStorage):
    """An in-memory storage that records the keywords of every listing call it receives."""

    def __init__(self) -> None:
        super().__init__()
        self.listings: list[tuple[str, dict[str, Any]]] = []

    async def ls(self, **kwargs: Any) -> Rows[EntryRow]:
        self.listings.append(("ls", kwargs))
        return await super().ls(**kwargs)

    async def tree(self, **kwargs: Any) -> Rows[EntryRow]:
        self.listings.append(("tree", kwargs))
        return await super().tree(**kwargs)

    async def glob(self, **kwargs: Any) -> Rows[EntryRow]:
        self.listings.append(("glob", kwargs))
        return await super().glob(**kwargs)


class Plain(Spied):
    """A storage that cannot page by itself: it declares no ``listing_cursor``, so the kernel derives its pages."""

    def traits(self) -> Mapping[str, str]:
        return {key: value for key, value in super().traits().items() if key != "listing_cursor"}


class FailingGlob(InMemoryStorage):
    """A storage whose ``glob`` finds its far side dead."""

    async def glob(self, **kwargs: Any) -> Rows[EntryRow]:
        raise TransportError("gone")


async def drain(
    call: Callable[..., Awaitable[Rows[EntryRow]]], limit: int, **kwargs: Any
) -> tuple[list[str], list[Rows[EntryRow]]]:
    """Every row of a listing read ``limit`` at a time, and every page."""
    pages: list[Rows[EntryRow]] = []
    after: Path | None = None
    while True:
        page = ok(await call(after=after, limit=limit, **kwargs))
        pages.append(page)
        assert len(page) <= limit
        if page.next_after is None:
            return [str(path) for path in (p for page in pages for p in page.paths)], pages
        assert after is None or page.next_after > after
        after = page.next_after
        assert len(pages) < 1_000


def files(root: str, count: int, ext: str = "txt") -> list[Entry]:
    return [Entry(path=Path(f"{root}/f{index:05d}.{ext}"), content="x") for index in range(count)]


async def layout() -> tuple[AsyncVirtualFileSystem, Spied]:
    """A root storage and a storage mounted at ``/d/m``, beside files and a deeper directory in ``/d``."""
    fs = AsyncVirtualFileSystem(storage=Spied())
    ok(await fs.write(files("/d", 23), parents=True, authority=SYSTEM))
    ok(await fs.write(files("/d/sub", 7), parents=True, authority=SYSTEM))
    ok(await fs.write(files("/d/n", 4), parents=True, authority=SYSTEM))
    ok(await fs.mkdir("/d/m", authority=SYSTEM))
    mounted = Spied()
    await fs.add_mount(mounted, "/d/m", authority=SYSTEM)
    ok(await fs.write(files("/d/m", 11), authority=SYSTEM))
    ok(await fs.write(files("/d/m/inner", 5), parents=True, authority=SYSTEM))
    return fs, mounted


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------


REFUSED = [
    ("a batch ls", lambda fs: fs.ls(paths=["/d"], limit=10)),
    ("a glob with max_count", lambda fs: fs.glob("*", max_count=5, limit=5)),
    ("a zero limit", lambda fs: fs.ls("/d", limit=0)),
    ("a limit that is not an int", lambda fs: fs.tree("/d", limit="5")),
    ("a key that is no path", lambda fs: fs.ls("/d", after="/d/a\x00b")),
    ("an ls key outside the directory", lambda fs: fs.ls("/d", after="/e/x")),
    ("an ls key below a child", lambda fs: fs.ls("/d", after="/d/sub/f00000.txt")),
    ("an ls key at the directory", lambda fs: fs.ls("/d", after="/d")),
    ("a tree key outside the subtree", lambda fs: fs.tree("/d", after="/e/x")),
    ("a tree key at its root", lambda fs: fs.tree("/d", after="/d")),
]


@pytest.mark.parametrize(("label", "call"), REFUSED, ids=[label for label, _call in REFUSED])
async def test_a_bad_cursor_is_invalid_before_any_storage_call(label: str, call: Any) -> None:
    fs, mounted = await layout()
    root = fs._mounts[Path("/")].storage
    assert isinstance(root, Spied)
    root.listings.clear()
    result = await call(fs)
    assert not result.success, label
    assert result.errors[0].kind == ErrorKind.invalid
    assert root.listings == mounted.listings == []


@pytest.mark.parametrize("after", ["/a/x", "/z/x", "/d"])
async def test_a_key_outside_a_mount_point_target_is_invalid(after: str) -> None:
    fs, mounted = await layout()
    mounted.listings.clear()
    for call in (fs.ls, fs.tree):
        refused = await call("/d/m", after=after)
        assert [error.kind for error in refused.errors] == [ErrorKind.invalid]
    assert mounted.listings == []


async def test_a_key_in_a_mount_beneath_an_ls_target_is_a_child_there() -> None:
    fs, _mounted = await layout()
    assert ok(await fs.ls("/d/m", after="/d/m/f00003.txt", limit=2)).paths == ("/d/m/f00004.txt", "/d/m/f00005.txt")


# ---------------------------------------------------------------------------
# Drained listings equal whole ones
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("limit", [1, 3, 10, 100])
async def test_ls_pages_one_directory_with_its_mount_point(limit: int) -> None:
    fs, _mounted = await layout()
    whole = sorted(ok(await fs.ls("/d")).paths)
    assert "/d/m" in whole
    rows, pages = await drain(fs.ls, limit, path="/d")
    assert rows == whole
    assert len(pages) == max(1, -(-len(whole) // limit))


@pytest.mark.parametrize("limit", [1, 4, 25, 1000])
async def test_tree_pages_across_the_mount_beneath_it(limit: int) -> None:
    fs, _mounted = await layout()
    whole = sorted(ok(await fs.tree("/")).paths)
    assert "/d/m/inner/f00004.txt" in whole
    rows, _pages = await drain(fs.tree, limit, path="/")
    assert rows == whole


async def test_tree_under_max_depth_pages_too() -> None:
    fs, _mounted = await layout()
    whole = sorted(ok(await fs.tree("/d", max_depth=2)).paths)
    rows, _pages = await drain(fs.tree, 6, path="/d", max_depth=2)
    assert rows == whole


@pytest.mark.parametrize("pattern", ["**/*.txt", "/d/*", "f0000*", "/d/**"])
async def test_glob_pages_across_mounts(pattern: str) -> None:
    fs, _mounted = await layout()
    whole = sorted(ok(await fs.glob(pattern)).paths)
    assert whole
    rows, _pages = await drain(fs.glob, 4, pattern=pattern)
    assert rows == whole


async def test_glob_under_scope_roots_pages_too() -> None:
    fs, _mounted = await layout()
    whole = sorted(ok(await fs.glob("*.txt", paths=("/d/sub", "/d/m"))).paths)
    rows, _pages = await drain(fs.glob, 3, pattern="*.txt", paths=("/d/sub", "/d/m"))
    assert rows == whole


async def test_the_trash_head_pages_on_any_key() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(files("/t", 9), parents=True, authority=SYSTEM))
    for index in range(0, 9, 2):
        ok(await fs.delete(f"/t/f{index:05d}.txt", authority=SYSTEM))
    whole = sorted(ok(await fs.ls("/trash")).paths)
    assert len(whole) == 5
    rows, _pages = await drain(fs.ls, 2, path="/trash")
    assert rows == whole


async def test_limit_alone_lists_in_path_order_and_after_alone_lists_the_rest() -> None:
    fs, _mounted = await layout()
    whole = sorted(ok(await fs.ls("/d")).paths)
    assert ok(await fs.ls("/d", limit=len(whole))).next_after is None
    rest = ok(await fs.ls("/d", after=Path(whole[4])))
    assert list(rest.paths) == whole[5:]
    assert rest.next_after is None


async def test_the_page_text_says_how_to_go_on() -> None:
    fs, _mounted = await layout()
    page = ok(await fs.ls("/d", limit=2))
    assert page.to_str().splitlines()[-1] == f"more: after={page.next_after}"


# ---------------------------------------------------------------------------
# Two mounts, each holding 1,500 files
# ---------------------------------------------------------------------------


async def two_mounts() -> tuple[AsyncVirtualFileSystem, Spied, Spied]:
    root, mounted = Spied(), Spied()
    fs = AsyncVirtualFileSystem(storage=root)
    ok(await fs.mkdir("/m", authority=SYSTEM))
    await fs.add_mount(mounted, "/m", authority=SYSTEM)
    ok(await fs.write(files("/m/a", 1_500), parents=True, authority=SYSTEM))
    ok(await fs.write(files("/z", 1_500), parents=True, authority=SYSTEM))
    return fs, root, mounted


@pytest.mark.slow
async def test_a_glob_over_two_mounts_drains_in_three_pages() -> None:
    fs, root, mounted = await two_mounts()
    root.listings.clear()
    mounted.listings.clear()
    rows, pages = await drain(fs.glob, 1_000, pattern="**/*.txt")
    assert len(pages) == 3
    assert rows == sorted(rows) and len(rows) == len(set(rows)) == 3_000
    assert [op for op, _kwargs in mounted.listings] == ["glob", "glob"]
    assert [op for op, _kwargs in root.listings] == ["glob", "glob", "glob"]


@pytest.mark.slow
async def test_a_tree_over_two_mounts_drains_whole() -> None:
    fs, _root, mounted = await two_mounts()
    whole = sorted(ok(await fs.tree("/")).paths)
    mounted.listings.clear()
    rows, pages = await drain(fs.tree, 1_000, path="/")
    assert rows == whole
    assert len(pages) == 4
    assert len(mounted.listings) == 2


async def test_a_mount_that_fails_mid_listing_is_a_warning_and_the_listing_ends() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(files("/a", 7), parents=True, authority=SYSTEM))
    ok(await fs.mkdir("/b", authority=SYSTEM))
    await fs.add_mount(FailingGlob(), "/b", authority=SYSTEM)
    rows, pages = await drain(fs.glob, 3, pattern="**/*.txt")
    assert rows == [f"/a/f{index:05d}.txt" for index in range(7)]
    assert all(any(error.kind == ErrorKind.backend_unavailable for error in page.warnings) for page in pages)


# ---------------------------------------------------------------------------
# A storage that cannot page
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "kwargs"),
    [("ls", {"path": "/p/d"}), ("tree", {"path": "/p"}), ("glob", {"pattern": "**/*.txt"})],
)
async def test_a_storage_without_the_trait_gets_no_cursor_and_the_kernel_pages_it(
    op: str, kwargs: dict[str, Any]
) -> None:
    native, plain = Spied(), Plain()
    fs = AsyncVirtualFileSystem()
    for name, storage in (("q", native), ("p", plain)):
        ok(await fs.mkdir(f"/{name}", authority=SYSTEM))
        await fs.add_mount(storage, f"/{name}", authority=SYSTEM)
        ok(await fs.write(files(f"/{name}/d", 17), parents=True, authority=SYSTEM))
    whole = sorted(ok(await getattr(fs, op)(**kwargs)).paths)
    plain_rows, _pages = await drain(getattr(fs, op), 5, **kwargs)
    assert plain_rows == whole
    assert any(row.startswith("/p/") for row in plain_rows)
    if op != "glob":
        native = {key: value.replace("/p", "/q", 1) if key == "path" else value for key, value in kwargs.items()}
        native_rows, _pages = await drain(getattr(fs, op), 5, **native)
        assert [row.replace("/q", "/p", 1) for row in native_rows] == plain_rows
    assert all("after" not in seen and "limit" not in seen for _op, seen in plain.listings)


# ---------------------------------------------------------------------------
# Who pages
# ---------------------------------------------------------------------------


async def test_an_anonymous_caller_pages_under_a_list_posture_and_is_refused_under_none() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(files("/d", 9), parents=True, authority=SYSTEM))
    ok(await fs.set_posture("/", "list", authority=SYSTEM))
    rows, pages = await drain(fs.ls, 4, path="/d", authority=ANONYMOUS)
    assert rows == [f"/d/f{index:05d}.txt" for index in range(9)]
    assert len(pages) == 3
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    refused = await fs.ls("/d", limit=4, authority=ANONYMOUS)
    assert [error.kind for error in refused.errors] == [ErrorKind.unauthenticated]


async def test_a_named_caller_with_a_grant_on_some_files_pages_only_what_it_may_see() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(files("/d", 40), parents=True, authority=SYSTEM))
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    for index in range(0, 40, 7):
        ok(await fs.grant(f"/d/f{index:05d}.txt", "ada", "read", authority=SYSTEM))
    whole = sorted(ok(await fs.ls("/d", authority=ADA)).paths)
    assert len(whole) == 6
    rows, pages = await drain(fs.ls, 2, path="/d", authority=ADA)
    assert rows == whole
    assert all(page.next_after is None or page.next_after in page.paths for page in pages)


# ---------------------------------------------------------------------------
# Rows and rights that change between pages
# ---------------------------------------------------------------------------

STORAGES = [Spied, Plain]


def listing_of(fs: AsyncVirtualFileSystem, op: str) -> Callable[..., Awaitable[Rows[EntryRow]]]:
    """The paged call of ``op`` over the files of ``/d``, taking ``after``, ``limit`` and ``authority``."""
    if op == "ls":
        return functools.partial(fs.ls, "/d")
    if op == "tree":
        return functools.partial(fs.tree, "/d")
    return functools.partial(fs.glob, "/d/*.txt")


async def rest_of(
    call: Callable[..., Awaitable[Rows[EntryRow]]], after: Path | None, limit: int, **kwargs: Any
) -> list[str]:
    """Every row of a listing after ``after``, read ``limit`` at a time."""
    rows: list[str] = []
    while after is not None:
        page = ok(await call(after=after, limit=limit, **kwargs))
        rows += [str(path) for path in page.paths]
        after = page.next_after
    return rows


async def closed_with_grants(storage: type[InMemoryStorage], count: int, granted: range) -> AsyncVirtualFileSystem:
    """``count`` files in ``/d`` under posture ``none``, with ``ada`` granted ``read`` on the indexes ``granted``."""
    fs = AsyncVirtualFileSystem(storage=storage())
    ok(await fs.write(files("/d", count), parents=True, authority=SYSTEM))
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    for index in granted:
        ok(await fs.grant(f"/d/f{index:05d}.txt", "ada", "read", authority=SYSTEM))
    return fs


@pytest.mark.parametrize("storage", STORAGES)
@pytest.mark.parametrize("op", LISTING_OPS)
async def test_deleting_the_key_and_a_row_after_it_between_pages_loses_no_other_row(
    op: str, storage: type[InMemoryStorage]
) -> None:
    fs = AsyncVirtualFileSystem(storage=storage())
    ok(await fs.write(files("/d", 10), parents=True, authority=SYSTEM))
    call = listing_of(fs, op)
    first = ok(await call(limit=3, authority=SYSTEM))
    assert first.next_after == "/d/f00002.txt"
    ok(await fs.delete("/d/f00002.txt", authority=SYSTEM))
    ok(await fs.delete("/d/f00005.txt", authority=SYSTEM))
    rows = [*first.paths, *await rest_of(call, first.next_after, 3, authority=SYSTEM)]
    assert rows == [f"/d/f{index:05d}.txt" for index in range(10) if index != 5]


@pytest.mark.parametrize("storage", STORAGES)
@pytest.mark.parametrize("op", LISTING_OPS)
async def test_a_revoke_between_pages_hides_the_row_on_the_next_page(op: str, storage: type[InMemoryStorage]) -> None:
    fs = await closed_with_grants(storage, 6, range(6))
    call = listing_of(fs, op)
    first = ok(await call(limit=2, authority=ADA))
    assert first.paths == ("/d/f00000.txt", "/d/f00001.txt")
    ok(await fs.revoke("/d/f00004.txt", "ada", authority=SYSTEM))
    rest = await rest_of(call, first.next_after, 2, authority=ADA)
    assert rest == ["/d/f00002.txt", "/d/f00003.txt", "/d/f00005.txt"]


@pytest.mark.parametrize("storage", STORAGES)
@pytest.mark.parametrize("op", LISTING_OPS)
async def test_a_key_the_caller_was_never_shown_resumes_after_it(op: str, storage: type[InMemoryStorage]) -> None:
    fs = await closed_with_grants(storage, 40, range(0, 40, 7))
    page = ok(await listing_of(fs, op)(after="/d/f00003.txt", limit=2, authority=ADA))
    assert page.paths == ("/d/f00007.txt", "/d/f00014.txt")
    assert page.next_after == "/d/f00014.txt"


# ---------------------------------------------------------------------------
# Every face takes the two arguments
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("face", [AsyncVirtualFileSystem, AsyncSession, VirtualFileSystem, Session])
@pytest.mark.parametrize("op", LISTING_OPS)
def test_every_face_takes_after_and_limit(face: type, op: str) -> None:
    parameters = inspect.signature(getattr(face, op)).parameters
    assert parameters["after"].default is None
    assert parameters["limit"].default is None
    assert parameters["after"].kind is inspect.Parameter.KEYWORD_ONLY


async def test_a_session_and_the_synchronous_face_page_alike() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(files("/d", 5), parents=True, authority=SYSTEM))
    session = await fs.session(authority=SYSTEM)
    page = ok(await session.ls("/d", limit=2))
    assert page.paths == ("/d/f00000.txt", "/d/f00001.txt")
    rest = ok(await session.tree("/d", after=page.next_after))
    assert rest.paths == ("/d/f00002.txt", "/d/f00003.txt", "/d/f00004.txt")
    found = ok(await session.glob("*.txt", after=page.next_after, limit=1))
    assert found.paths == ("/d/f00002.txt",)


@pytest.mark.parametrize("op", LISTING_OPS)
def test_the_synchronous_faces_page_a_listing_by_its_key(op: str) -> None:
    """Guards a synchronous face that drops ``after`` or ``limit``: its pages repeat, or its first is the whole."""
    asked = "/d/*" if op == "glob" else "/d"
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        ok(fs.write(files("/d", 5), parents=True, authority=SYSTEM))
        for call in (
            functools.partial(getattr(fs, op), authority=SYSTEM),
            getattr(fs.session(authority=SYSTEM), op),
        ):
            first = ok(call(asked, limit=2))
            assert (first.paths, first.next_after) == (("/d/f00000.txt", "/d/f00001.txt"), "/d/f00001.txt")
            second = ok(call(asked, after=first.next_after, limit=2))
            assert second.paths == ("/d/f00002.txt", "/d/f00003.txt")
            last = ok(call(asked, after=second.next_after))
            assert (last.paths, last.next_after) == (("/d/f00004.txt",), None)


@pytest.mark.parametrize("storage", STORAGES)
@pytest.mark.parametrize("limit", [1, 2])
async def test_shadowed_parent_rows_never_leak_in_next_after_or_lose_following_rows(
    storage: type[InMemoryStorage], limit: int
) -> None:
    """Guards: omitting ``covering_local`` filtering/skipping in ``Cursor._asked`` for keyset and plain storages."""
    parent_store = storage()
    fs = AsyncVirtualFileSystem(storage=parent_store)
    ok(await fs.write(path="/a.txt", content="a", authority=SYSTEM))
    ok(await fs.mkdir("/sub", authority=SYSTEM))
    ok(await fs.write(path="/sub0", content="boundary", authority=SYSTEM))
    ok(await fs.write(path="/sub0.txt", content="zero", authority=SYSTEM))
    ok(await fs.write(path="/z.txt", content="z", authority=SYSTEM))
    sub_store = storage()
    await fs.add_mount(sub_store, "/sub", authority=SYSTEM)
    ok(await fs.write(path="/sub/visible.txt", content="vis", authority=SYSTEM))
    # Plant live shadowed rows (including a high-Unicode U+10FFFF name) directly in parent storage.
    ok(
        await parent_store.write(
            entries=[
                Entry(path=Path("/sub/hidden1.txt"), content="h1"),
                Entry(path=Path("/sub/hidden2.txt"), content="h2"),
                Entry(path=Path("/sub/\U0010ffff/hidden3.txt"), content="h3"),
            ],
            parents=True,
            authority=SYSTEM,
        )
    )

    for label, call in (
        ("tree", functools.partial(fs.tree, path="/")),
        ("glob", functools.partial(fs.glob, pattern="**/*")),
    ):
        whole = sorted(ok(await call(authority=SYSTEM)).paths)
        assert "/sub/hidden1.txt" not in whole
        assert {"/a.txt", "/sub", "/sub/visible.txt", "/sub0", "/sub0.txt", "/z.txt"} <= set(whole)
        rows, pages = await drain(call, limit, authority=SYSTEM)
        assert rows == whole, (label, limit)
        for page in pages:
            assert page.next_after is None or not str(page.next_after).startswith("/sub/hidden"), (label, page)
            assert page.next_after is None or "\U0010ffff" not in str(page.next_after), (label, page)
    await fs.close()


@pytest.mark.parametrize("storage", STORAGES)
async def test_shadowed_overflowing_row_under_nested_mount_does_not_truncate_listing(
    storage: type[InMemoryStorage],
) -> None:
    """Guards: skipping rebase-overflowing local rows in ``_cover_of`` instead of checking ``covering_local``."""
    outer_path = "/" + "m" * 200
    outer_store = storage()
    fs = AsyncVirtualFileSystem(storage=storage())
    await fs.add_mount(outer_store, outer_path, authority=SYSTEM)
    ok(await fs.mkdir(f"{outer_path}/sub", authority=SYSTEM))
    ok(await fs.write(path=f"{outer_path}/z.txt", content="z", authority=SYSTEM))
    await fs.add_mount(storage(), f"{outer_path}/sub", authority=SYSTEM)
    # Valid local path (~900 B) in outer_store whose rebased global path exceeds MAX_PATH_LENGTH (1024 B).
    deep_local = "/sub/" + "/".join(["d" * 200] * 4) + "/" + "x" * 80 + ".txt"
    assert len(deep_local) <= MAX_PATH_LENGTH and len(outer_path) + len(deep_local) > MAX_PATH_LENGTH
    ok(
        await outer_store.write(
            entries=[Entry(path=Path(deep_local), content="shadow")], parents=True, authority=SYSTEM
        )
    )

    rows, _pages = await drain(functools.partial(fs.glob, pattern="*.txt", paths=(outer_path,)), 1, authority=SYSTEM)
    assert rows == [f"{outer_path}/z.txt"]
    await fs.close()


async def test_long_mount_and_high_unicode_shadowed_rows_skip_in_bounded_queries() -> None:
    """Guards: ``_past_mount`` collapsing to ``key`` on long mounts or ``\\U0010ffff`` paths."""
    long_mount = "".join(["/" + "m" * 200] * 5) + "/mm"  # 1,008 bytes (children fit 1,013; 15 bytes left for jump)
    assert len(long_mount) == 1008
    parent_store = Spied()
    fs = AsyncVirtualFileSystem(storage=parent_store)
    await fs.add_mount(InMemoryStorage(), long_mount, parents=True, authority=SYSTEM)
    ok(await fs.write(path="/z.txt", content="z", authority=SYSTEM))
    shadow_entries = [Entry(path=Path(f"{long_mount}/f{i:02d}"), content="s") for i in range(15)]
    ok(await parent_store.write(entries=shadow_entries, parents=True, authority=SYSTEM))

    parent_store.listings.clear()
    page = ok(await fs.tree("/", after=long_mount, limit=2, authority=SYSTEM))
    assert page.paths == ("/trash", "/z.txt")
    assert page.next_after is None
    assert len(parent_store.listings) <= 2

    # Pre-advancing an already-covered ``after`` key skips shadowed rows in a single parent query.
    parent2 = Spied()
    fs2 = AsyncVirtualFileSystem(storage=parent2)
    await fs2.add_mount(InMemoryStorage(), "/sub", parents=True, authority=SYSTEM)
    ok(await fs2.write(path="/sub/a.txt", content="a", authority=SYSTEM))
    ok(await fs2.write(path="/z.txt", content="z", authority=SYSTEM))
    ok(
        await parent2.write(
            entries=[Entry(path=Path(f"/sub/\U0010ffff/h{i:02d}.txt"), content="s") for i in range(15)],
            parents=True,
            authority=SYSTEM,
        )
    )
    parent2.listings.clear()
    resumed = ok(await fs2.tree("/", after="/sub/a.txt", limit=2, authority=SYSTEM))
    assert resumed.paths == ("/trash", "/z.txt")
    assert len(parent2.listings) == 1
    await fs.close()
    await fs2.close()


async def test_mixed_live_and_trash_paged_glob_keeps_submount_trash_and_hides_shadowed_parent_trash() -> None:
    """Guards: jumping ``_past_mount`` during mixed live+trash globs while Decision 7 hides shadowed parent trash."""
    parent_store = InMemoryStorage()
    sub_store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=parent_store)
    ok(await fs.write(path="/sub/old.txt", content="trashed", parents=True, authority=SYSTEM))
    ok(await fs.delete("/sub/old.txt", authority=SYSTEM))
    ok(await fs.write(path="/z.txt", content="z", authority=SYSTEM))
    await fs.add_mount(sub_store, "/sub", authority=SYSTEM)
    ok(await parent_store.write(entries=[Entry(path=Path("/sub/h1.txt"), content="s")], parents=True, authority=SYSTEM))
    ok(await fs.write(path="/sub/live.txt", content="live", authority=SYSTEM))
    ok(await fs.write(path="/sub/own.txt", content="own", authority=SYSTEM))
    ok(await fs.delete("/sub/own.txt", authority=SYSTEM))
    ok(await fs.write(path="/sub/zdir/in_dir.txt", content="d", parents=True, authority=SYSTEM))
    ok(await fs.delete("/sub/zdir", cascade=True, authority=SYSTEM))

    # Mixed live + trash paged glob skips parent's shadowed /sub/h1.txt and /sub/old.txt and keeps /sub's trash.
    whole = sorted(ok(await fs.glob("*.txt", paths=("/", "/trash"), authority=SYSTEM)).paths)
    assert whole == ["/sub/live.txt", "/trash/sub/own.txt", "/trash/sub/zdir/in_dir.txt", "/z.txt"]
    rows, _pages = await drain(fs.glob, 1, pattern="*.txt", paths=("/", "/trash"))
    assert rows == whole
    # Scope-root form on /trash/sub/zdir pages cleanly.
    by_scope = ok(await fs.glob("*.txt", paths=("/trash/sub/zdir",), limit=1, authority=SYSTEM))
    assert by_scope.paths == ("/trash/sub/zdir/in_dir.txt",)
    # After unmounting /sub, parent's deleted /sub/old.txt is reachable again at /trash/sub/old.txt.
    ok(await parent_store.delete(path=Path("/sub/h1.txt"), authority=SYSTEM))
    await fs.remove_mount("/sub")
    restored_view, _ = await drain(fs.glob, 1, pattern="*.txt", paths=("/trash/sub",))
    assert restored_view == ["/trash/sub/h1.txt", "/trash/sub/old.txt"]
    await fs.close()


class _ExpiredSkipDeadline:
    """Stands in for ``Deadline`` in the cursor module: every skip deadline it builds has already passed."""

    @staticmethod
    def after(_seconds: float) -> Deadline:
        return Deadline(at=-1.0)


async def test_shadowed_cursor_skip_guards_failures_wall_cuts_deadlines_and_stuck_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards: failure propagation, wall-cut/deadline halt, and non-advancing key refusal in ``_skip_covered``."""

    class _FailSecondTree(InMemoryStorage):
        def __init__(self) -> None:
            super().__init__()
            self.tree_calls = 0

        async def tree(self, **kwargs: Any) -> Rows[EntryRow]:
            self.tree_calls += 1
            if self.tree_calls == 2:
                raise TransportError("dropped while skipping")
            return await super().tree(**kwargs)

    parent_store = _FailSecondTree()
    fs = AsyncVirtualFileSystem(storage=parent_store)
    ok(await fs.mkdir("/sub", authority=SYSTEM))
    await fs.add_mount(InMemoryStorage(), "/sub", authority=SYSTEM)
    ok(
        await parent_store.write(
            entries=[Entry(path=Path("/sub/h1.txt"), content="1"), Entry(path=Path("/sub/h2.txt"), content="2")],
            parents=True,
            authority=SYSTEM,
        )
    )
    failed = await fs.tree("/", after="/sub", limit=1, authority=SYSTEM)
    assert failed.success is False and failed.next_after is None
    assert any(e.kind == ErrorKind.backend_unavailable for e in failed.errors)
    await fs.close()

    # Wall-cut answer with shadowed key halts without spinning additional queries and never leaks the key.
    class _WallCutTree(InMemoryStorage):
        def __init__(self) -> None:
            super().__init__()
            self.tree_calls = 0

        async def tree(self, **kwargs: Any) -> Rows[EntryRow]:
            self.tree_calls += 1
            return Rows[EntryRow](ops=("tree",), errors=[wall_truncation("wall")], next_after=Path("/sub/h1.txt"))

    wall_store = _WallCutTree()
    fs_wall = AsyncVirtualFileSystem(storage=wall_store)
    await fs_wall.add_mount(InMemoryStorage(), "/sub", parents=True, authority=SYSTEM)
    cut = ok(await fs_wall.tree("/", after="/sub", limit=1, authority=SYSTEM))
    assert wall_store.tree_calls == 1 and cut.next_after is None
    assert any(e.kind == ErrorKind.truncated for e in cut.errors)
    await fs_wall.close()

    # Non-advancing key on a non-root mount fails backend_unavailable with a single-rebased mount path.
    class _StuckTree(InMemoryStorage):
        async def tree(self, **kwargs: Any) -> Rows[EntryRow]:
            return Rows[EntryRow](ops=("tree",), next_after=Path("/sub/h1.txt"))

    fs_stuck = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs_stuck.add_mount(_StuckTree(), "/m", parents=True, authority=SYSTEM)
    await fs_stuck.add_mount(InMemoryStorage(), "/m/sub", parents=True, authority=SYSTEM)
    stuck = await fs_stuck.tree("/m", after="/m/sub", limit=1, authority=SYSTEM)
    assert stuck.success is False and stuck.next_after is None
    assert [(e.kind, e.path) for e in stuck.errors] == [(ErrorKind.backend_unavailable, Path("/m"))]
    await fs_stuck.close()

    # Expired skip deadline halts with a wall-truncation warning and never leaks the covered key.
    fs_dl = AsyncVirtualFileSystem(storage=_StuckTree())
    await fs_dl.add_mount(InMemoryStorage(), "/sub", parents=True, authority=SYSTEM)
    # The skip's own deadline has already passed; the clock stays real for every other reader.
    monkeypatch.setattr(cursor_module, "Deadline", _ExpiredSkipDeadline)
    halted = ok(await fs_dl.tree("/", after="/sub", limit=1, authority=SYSTEM))
    assert halted.next_after is None
    assert any(e.kind == ErrorKind.truncated for e in halted.errors)
    await fs_dl.close()
