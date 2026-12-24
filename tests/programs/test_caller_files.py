"""The caller's files as a program reads them: which verb each file call is, what is kept, and each errno.

Every test calls the provider's methods directly, with no program, over a file system in memory. It counts the
verb calls a router was asked for and the charges made before them, and reads no clock.
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import inspect
from collections import Counter
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest
import wasiverse
from sqlalchemy import select
from wasiverse import Errno, Stat

from tests.lint.shapes import REPO
from tests.support.caller_files import ANN, CAROL, CHUNK, NOBODY, SYSTEM, Provider, Recorded, granted, put
from vfs import AsyncToolContext, AsyncVirtualFileSystem, Decision, Entry, Step, policy, tool
from vfs.call_ids import current_call
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.programs.caller_files import (
    DATA_COLUMNS,
    ERRNO_OF,
    HELD_WINDOWS,
    LIST_COLUMNS,
    READ_COLUMNS,
    STAT_COLUMNS,
    WINDOW_BYTES,
    CallerFiles,
    caller_mount,
    errno_of,
    mtime_ns,
)
from vfs.result_errors import ErrorKind, ResultError, Severity, classified
from vfs.results import Rows
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from sqlalchemy import Table

    from vfs import Authority


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    yield kernel
    await kernel.close()


def _changing(verb: str, count: int = 0, **update: Any) -> Callable[[str, str, Any], Any]:
    """Each row of the answers to *verb* after the first *count* of them, with *update* in its fields."""
    seen = Counter[str]()

    def alter(asked: str, _path: str, answer: Any) -> Any:
        seen[asked] += 1
        if asked != verb or seen[asked] <= count:
            return answer
        return answer.model_copy(update={"rows": tuple(row.model_copy(update=update) for row in answer.rows)})

    return alter


# ---------------------------------------------------------------------------
# Opening and reading a file
# ---------------------------------------------------------------------------


async def test_an_open_is_one_read_of_the_first_window(fs: AsyncVirtualFileSystem) -> None:
    row = await put(fs, "/work/a.txt", "héllo\n")
    made = Provider(fs)
    handle, stat = await made.open("/work/a.txt")
    assert row.updated_at is not None
    assert (handle, stat) == (1, Stat("file", 7, mtime_ns(row.updated_at)))
    assert abs(stat.mtime_ns / 1e9 - row.updated_at.replace(tzinfo=UTC).timestamp()) < 1e-3
    assert made.router.asked == [
        ("read", "/work/a.txt", {"columns": READ_COLUMNS, "range": (0, WINDOW_BYTES), "authority": SYSTEM})
    ]


async def test_a_small_file_read_to_its_end_is_one_verb_call_and_one_charge(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt", "héllo\n")
    made = Provider(fs)
    handle, stat = await made.open("/work/a.txt")
    assert made.files.stat_handle(handle) == stat
    assert await made.files.read_at(handle, 0, CHUNK) == "héllo\n".encode()
    assert await made.files.read_at(handle, 7, CHUNK) == b""
    assert made.files.close(handle) is None
    assert (made.router.verbs, made.charge.count) == ({"read": 1}, 1)


@pytest.mark.slow
@pytest.mark.parametrize("step", [CHUNK, 1024])
async def test_a_large_file_is_read_one_window_at_a_time(fs: AsyncVirtualFileSystem, step: int) -> None:
    body = "a" * (WINDOW_BYTES - 1) + "é" + "b" * (2 * WINDOW_BYTES)
    await put(fs, "/work/big.txt", body)
    made = Provider(fs)
    handle, stat = await made.open("/work/big.txt")
    assert stat.size == 3 * WINDOW_BYTES + 1
    read = await made.whole(handle, stat.size, step)
    assert hashlib.sha256(read).digest() == hashlib.sha256(body.encode()).digest()
    assert await made.files.read_at(handle, stat.size, step) == b""
    assert (made.router.verbs, made.charge.count) == ({"read": 4}, 4)


async def test_a_seek_reads_the_one_window_that_holds_it(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/big.txt", "a" * (2 * WINDOW_BYTES) + "bcd")
    made = Provider(fs)
    handle = await made.opened("/work/big.txt")
    assert await made.files.read_at(handle, 2 * WINDOW_BYTES + 1, 1) == b"c"
    assert await made.files.read_at(handle, 2 * WINDOW_BYTES, CHUNK) == b"bcd"
    assert made.router.ranges == [(0, WINDOW_BYTES), (2 * WINDOW_BYTES, WINDOW_BYTES)]


async def test_a_bytes_file_is_read_from_its_data_column(fs: AsyncVirtualFileSystem) -> None:
    body = bytes([255, 0, 254, 65])
    await put(fs, "/work/b.bin", body)
    made = Provider(fs)
    handle, stat = await made.open("/work/b.bin")
    assert stat.size == 4
    assert await made.files.read_at(handle, 1, CHUNK) == body[1:]
    assert [asked["columns"] for _, _, asked in made.router.asked] == [READ_COLUMNS, DATA_COLUMNS]
    assert made.charge.count == 2


async def test_a_file_read_backward_reads_each_window_a_bounded_number_of_times(fs: AsyncVirtualFileSystem) -> None:
    """Guards a window that starts at the offset asked, which fetches 1 MiB for each step back."""
    size = 3 * WINDOW_BYTES
    await put(fs, "/work/big.txt", "x" * size)
    made = Provider(fs)
    handle = await made.opened("/work/big.txt")
    for start in range(size - CHUNK, -1, -CHUNK):
        assert await made.files.read_at(handle, start, CHUNK) == b"x" * CHUNK
    assert max(Counter(made.router.ranges).values()) <= 2
    assert made.router.verbs == {"read": 4}


async def test_a_later_window_is_asked_of_windows(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/big.txt", "x" * (WINDOW_BYTES + 1))
    await put(fs, "/work/b.bin", b"\xff\x00")
    later = Recorded(fs)
    made = Provider(fs, windows=later)
    text, binary = await made.opened("/work/big.txt"), await made.opened("/work/b.bin")
    assert await made.files.read_at(text, WINDOW_BYTES, 9) == b"x"
    assert await made.files.read_at(binary, 0, 9) == b"\xff\x00"
    assert [path for _, path, _ in made.router.asked] == ["/work/big.txt", "/work/b.bin"]
    assert [path for _, path, _ in later.asked] == ["/work/big.txt", "/work/b.bin"]
    alone = Provider(fs)
    handle = await alone.opened("/work/big.txt")
    assert await alone.files.read_at(handle, WINDOW_BYTES, 9) == b"x"
    assert alone.router.verbs == {"read": 2}


@pytest.mark.parametrize("change", ["rewritten", "written again at one version", "deleted", "a directory", "revoked"])
async def test_a_file_changed_between_windows_answers_estale(fs: AsyncVirtualFileSystem, change: str) -> None:
    """Guards a program handed the start of one body and the end of another."""
    body = "x" * (WINDOW_BYTES + 9)
    await put(fs, "/work/big.txt", body)
    await granted(fs, work="read")
    made = Provider(fs, ANN)
    handle = await made.opened("/work/big.txt")
    if change == "rewritten":
        await put(fs, "/work/big.txt", "y" * (WINDOW_BYTES + 9))
    elif change == "revoked":
        assert (await fs.revoke("/work", "ann", authority=SYSTEM)).success
    else:
        assert (await fs.delete("/work/big.txt", authority=SYSTEM)).success
        if change == "a directory":
            assert (await fs.mkdir("/work/big.txt", authority=SYSTEM)).success
        elif change == "written again at one version":
            assert (await put(fs, "/work/big.txt", "z" * (WINDOW_BYTES + 9))).version == 1
    for _ in range(2):
        assert await made.files.read_at(handle, WINDOW_BYTES, 9) is Errno.ESTALE
    assert await made.files.read_at(handle, 0, 9) == b"x" * 9
    assert [(fact.kind, str(fact.path), fact.severity) for fact in made.files.evidence] == [
        (ErrorKind.conflict, "/work/big.txt", Severity.warning)
    ]


async def test_a_file_put_back_as_it_was_is_another_version(fs: AsyncVirtualFileSystem) -> None:
    """Guards a pin held by the hash alone, and a handle that forgets which version it saw."""
    body = "x" * (WINDOW_BYTES + 9)
    row = await put(fs, "/work/big.txt", body)
    made = Provider(fs)
    handle = await made.opened("/work/big.txt")
    assert made.files._handles[handle].vid == row.vid is not None
    await put(fs, "/work/big.txt", "y")
    await put(fs, "/work/big.txt", body)
    assert await made.files.read_at(handle, WINDOW_BYTES, 9) is Errno.ESTALE


async def test_a_file_with_no_version_and_no_hash_is_held_to_its_size_and_time(fs: AsyncVirtualFileSystem) -> None:
    """Guards a pin of nothing against nothing, which holds for any two bodies."""
    size = WINDOW_BYTES + 9
    await put(fs, "/work/big.txt", "x" * size)
    made = Provider(fs, alter=_changing("read", version=None, content_hash=None))
    handle = await made.opened("/work/big.txt")
    assert await made.files.read_at(handle, WINDOW_BYTES, 9) == b"x" * 9
    await put(fs, "/work/big.txt", "y" * size)
    assert await made.files.read_at(handle, 0, 1) is Errno.ESTALE
    unsized = Provider(fs, alter=_changing("read", 1, version=None, content_hash=None))
    handle = await unsized.opened("/work/big.txt")
    assert await unsized.files.read_at(handle, WINDOW_BYTES, 9) is Errno.ESTALE


async def test_a_file_with_no_version_is_held_to_what_its_storage_gives(fs: AsyncVirtualFileSystem) -> None:
    """Guards a file with no size taken as changed, and one with no time read on at another size."""
    await put(fs, "/work/a.txt", "abc")
    unsized = Provider(fs, alter=_changing("read", version=None, content_hash=None, size_bytes=None))
    handle = await unsized.opened("/work/a.txt")
    for _ in range(HELD_WINDOWS):
        await unsized.opened("/work/a.txt")
    assert await unsized.files.read_at(handle, 0, 9) == b"abc"
    await put(fs, "/work/big.txt", "x" * (WINDOW_BYTES + 9))
    untimed = Provider(fs, alter=_changing("read", version=None, content_hash=None, updated_at=None))
    handle = await untimed.opened("/work/big.txt")
    await put(fs, "/work/big.txt", "y" * (WINDOW_BYTES + 10))
    assert await untimed.files.read_at(handle, WINDOW_BYTES, 9) is Errno.ESTALE


async def test_another_refusal_of_a_later_window_is_its_own_errno(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/big.txt", "x" * (WINDOW_BYTES + 1))
    away = Recorded(fs, lambda *_: _refused("read", ErrorKind.timeout, "/work/big.txt"))
    made = Provider(fs, windows=away)
    handle = await made.opened("/work/big.txt")
    assert await made.files.read_at(handle, WINDOW_BYTES, 1) is Errno.ETIMEDOUT
    assert [fact.kind for fact in made.files.evidence] == [ErrorKind.timeout]


@pytest.mark.parametrize("update", [{"content": None}, {"content": ""}, {"content": "x", "range_start": 0}])
async def test_a_window_without_the_byte_asked_for_answers_eio(
    fs: AsyncVirtualFileSystem, update: dict[str, Any]
) -> None:
    """Guards an empty answer before a file's end, which a program reads as the end."""
    await put(fs, "/work/big.txt", "x" * (WINDOW_BYTES + 1))
    made = Provider(fs, alter=_changing("read", 1, **update))
    handle = await made.opened("/work/big.txt")
    assert await made.files.read_at(handle, WINDOW_BYTES, 1) is Errno.EIO
    assert await made.files.read_at(handle, 0, 1) == b"x"


async def test_a_fifth_window_drops_the_one_used_least_recently(fs: AsyncVirtualFileSystem) -> None:
    made, handles = Provider(fs), []
    for index in range(HELD_WINDOWS):
        await put(fs, f"/work/{index}", f"body {index}")
        handles.append(await made.opened(f"/work/{index}"))
    await put(fs, "/work/last", "last")
    assert await made.files.read_at(handles[0], 0, 9) == b"body 0"
    last = await made.opened("/work/last")
    assert made.charge.count == HELD_WINDOWS + 1
    for handle, body in ((handles[0], b"body 0"), (handles[2], b"body 2"), (last, b"last")):
        assert await made.files.read_at(handle, 0, 9) == body
    assert made.charge.count == HELD_WINDOWS + 1
    assert await made.files.read_at(handles[1], 0, 9) == b"body 1"
    assert made.charge.count == HELD_WINDOWS + 2


async def test_a_closed_window_makes_room(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt", "a")
    made = Provider(fs)
    first = await made.opened("/work/a.txt")
    for _ in range(3 * HELD_WINDOWS):
        made.files.close(await made.opened("/work/a.txt"))
    count = made.charge.count
    assert await made.files.read_at(first, 0, 1) == b"a"
    assert made.charge.count == count


async def test_nothing_but_windows_is_remembered(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt")
    made = Provider(fs)
    folder = await made.opened("/work", folder_only=True)
    made.router.asked.clear()
    for _ in range(2):
        await made.opened("/work/a.txt")
        await made.files.stat_path("/work/a.txt")
        await made.files.readdir_page(folder)
    assert made.router.verbs == {"read": 2, "stat": 2, "ls": 2}
    made.router.asked.clear()
    for _ in range(2):
        assert await made.open("/work/none.txt") is Errno.ENOENT
    assert made.router.verbs == {"read": 2}


@pytest.mark.parametrize(
    ("body", "update", "size"),
    [
        ("héllo", {}, 6),
        ("x" * WINDOW_BYTES, {}, None),
        (b"\xff\x00", {}, None),
        ("x", {"content": None}, 0),
    ],
    ids=["a short body", "a full window", "bytes", "no body"],
)
async def test_a_file_with_no_size(
    fs: AsyncVirtualFileSystem, body: str | bytes, update: dict[str, Any], size: int | None
) -> None:
    """Guards a size of 0 shown for a body that is there."""
    await put(fs, "/work/a", body)
    made = Provider(fs, alter=_changing("read", size_bytes=None, **update))
    answer = await made.open("/work/a")
    assert (answer if size is None else answer[1].size) == (Errno.EIO if size is None else size)


# ---------------------------------------------------------------------------
# Directories
# ---------------------------------------------------------------------------


async def test_opening_a_directory(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt")
    stamp = mtime_ns((await fs.stat("/work", authority=SYSTEM)).one().updated_at)
    made = Provider(fs)
    handle, stat = await made.open("/work", folder_only=True)
    assert (stat, made.files.stat_handle(handle), stamp > 0) == (Stat("dir", 0, stamp), stat, True)
    assert await made.files.read_at(handle, 0, 1) is Errno.EISDIR
    assert made.router.asked == [("stat", "/work", {"columns": STAT_COLUMNS, "authority": SYSTEM})]
    for path, folder_only, answer, verbs in (
        ("/work", False, Stat("dir"), ["read"]),
        ("/dev", False, Stat("dir"), ["read", "stat"]),
        ("/dev/null/x", False, Errno.ENOTDIR, ["read", "stat"]),
        ("/work/a.txt", True, Errno.ENOTDIR, ["stat"]),
        ("/work/none", True, Errno.ENOENT, ["stat"]),
    ):
        made.router.asked.clear()
        found = await made.open(path, folder_only=folder_only)
        assert (found[1] if isinstance(found, tuple) else found) == answer, path
        assert [verb for verb, _, _ in made.router.asked] == verbs, path


async def test_a_second_ask_of_an_open_is_charged(fs: AsyncVirtualFileSystem) -> None:
    made = Provider(fs)
    await made.opened("/dev")
    assert made.charge.count == 2


@pytest.mark.slow
async def test_a_listing_is_one_ls_a_page(fs: AsyncVirtualFileSystem) -> None:
    names = [f"f{index:05d}.txt" for index in range(10_000)]
    entries = [Entry(path=f"/work/many/{name}", content="x\n") for name in names]
    assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
    made = Provider(fs)
    pages = await made.pages("/work/many")
    assert [name for page in pages for name in page] == [(name, "file") for name in names]
    assert (made.router.verbs, made.charge.count) == ({"stat": 1, "ls": 40}, 41)
    assert made.router.asked[1][2] == {"after": None, "limit": 256, "columns": LIST_COLUMNS, "authority": SYSTEM}


async def test_a_listing_names_each_child_and_its_kind(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/sub/deep.txt")
    await put(fs, "/work/a.txt")
    made = Provider(fs)
    assert await made.pages("/work") == [[("a.txt", "file"), ("sub", "dir")]]
    assert await made.pages("/work", 1) == [[("a.txt", "file")], [("sub", "dir")]]
    assert ("work", "dir") in (await made.pages("/"))[0]
    handle = await made.opened("/work/a.txt")
    assert await made.files.readdir_page(handle) is Errno.ENOTDIR


async def test_a_folder_named_in_another_spelling_lists_its_children(fs: AsyncVirtualFileSystem) -> None:
    """Guards names cut from a row by the path as sent, where the row's path is the canonical one."""
    await put(fs, "/work/caf\u00e9/a.txt")
    assert await Provider(fs).pages("/work/cafe\u0301") == [[("a.txt", "file")]]


async def test_a_folder_replaced_by_a_file_lists_nothing(fs: AsyncVirtualFileSystem) -> None:
    """Guards a file's own row, which ``ls`` of a file answers, given as a child with no name."""
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    made = Provider(fs)
    handle = await made.opened("/work", folder_only=True)
    assert (await fs.delete("/work", authority=SYSTEM)).success
    assert await made.files.readdir_page(handle) is Errno.ENOENT
    await put(fs, "/work")
    assert await made.files.readdir_page(handle) is Errno.ENOTDIR


async def test_a_listing_cut_short_answers_eio(fs: AsyncVirtualFileSystem) -> None:
    """Guards a part of a listing taken as the whole, since a program sees no warning."""
    await put(fs, "/work/a.txt")
    cut = classified(ErrorKind.truncated, detail="the time budget was spent", severity=Severity.warning)

    def alter(verb: str, _path: str, answer: Any) -> Any:
        return answer.model_copy(update={"errors": [cut], "next_after": key}) if verb == "ls" else answer

    made, key = Provider(fs, alter=alter), None
    handle = await made.opened("/work", folder_only=True)
    assert await made.files.readdir_page(handle) is Errno.EIO
    assert made.files.evidence == [cut]
    key = "/work/a.txt"
    assert await made.files.readdir_page(handle) == ([("a.txt", "file")], "/work/a.txt")


async def test_a_page_with_no_name_and_a_cursor_is_passed_over(fs: AsyncVirtualFileSystem) -> None:
    """Guards a listing that a program takes as ended at a page with no names."""
    for name in ("a", "b"):
        await put(fs, f"/work/{name}")

    def alter(verb: str, _path: str, answer: Any) -> Any:
        first = verb == "ls" and answer.next_after is not None
        return answer.model_copy(update={"rows": ()}) if first else answer

    made = Provider(fs, alter=alter)
    assert await made.pages("/work", 1) == [[("b", "file")]]
    assert (made.router.verbs, made.charge.count) == ({"stat": 1, "ls": 2}, 3)


@pytest.mark.parametrize(("most", "listings"), [(1, 7), (2, 4), (256, 2)])
async def test_a_listing_of_the_trash_is_a_tree(fs: AsyncVirtualFileSystem, most: int, listings: int) -> None:
    """Guards a name given twice, and a name no ``stat`` answers, in a listing whose rows lie at every depth."""
    deep = [f"/deep/d/f{index:05d}.txt" for index in range(600)]
    assert (await fs.write([Entry(path=path, content="x\n") for path in deep], parents=True, authority=SYSTEM)).success
    assert (await fs.delete(paths=deep, authority=SYSTEM)).success
    for path in ("/top.txt", "/other/top.txt", "/src/old.py", "/src-old/a.py", "/src.txt"):
        await put(fs, path)
        assert (await fs.delete(path, authority=SYSTEM)).success
    await put(fs, "/src/new.py")
    assert (await fs.delete("/src", cascade=True, authority=SYSTEM)).success
    made = Provider(fs)
    pages = await made.pages("/trash", most)
    found = [name for page in pages for name in page]
    kinds = {"deep": "dir", "other": "dir", "src": "dir", "src-old": "dir", "src.txt": "file", "top.txt": "file"}
    assert (sorted(found), len(found)) == (sorted(kinds.items()), len(kinds))
    assert all(pages), pages
    assert (made.router.verbs, made.charge.count) == ({"stat": 1, "ls": listings}, listings + 1)
    for name, kind in kinds.items():
        stat = await made.files.stat_path(f"/trash/{name}")
        assert isinstance(stat, Stat) and stat.kind == kind
    handle = await made.opened("/trash", folder_only=True)
    page = await made.files.readdir_page(handle, None, 2)
    assert isinstance(page, tuple)
    cursor = page[1]
    assert await made.files.readdir_page(handle, cursor, 2) == await made.files.readdir_page(handle, cursor, 2)


@pytest.mark.parametrize("most", [1, 2, 256])
async def test_a_listing_of_a_mounts_trash_is_a_tree(fs: AsyncVirtualFileSystem, most: int) -> None:
    """Guards a name given once for each file deleted below it, which a walk then visits as often."""
    await fs.add_mount(InMemoryStorage(), "/data", parents=True, authority=SYSTEM)
    for path in ("/data/src/old.py", "/data/src/older.py", "/data/src-old/a.py", "/data/src.txt"):
        await put(fs, path)
        assert (await fs.delete(path, authority=SYSTEM)).success
    assert (await fs.delete("/data/src", authority=SYSTEM)).success
    pages = await Provider(fs).pages("/trash/data", most)
    assert sorted(name for page in pages for name in page) == [("src", "dir"), ("src-old", "dir"), ("src.txt", "file")]


async def test_a_cursor_of_the_trash_carries_only_the_names_that_can_come_again(fs: AsyncVirtualFileSystem) -> None:
    """Guards a cursor that grows by each name the listing gave."""
    for path in ("/other.txt", "/src/old.py", "/src-old/a.py", "/src.txt"):
        await put(fs, path)
        assert (await fs.delete(path, authority=SYSTEM)).success
    assert (await fs.delete("/src", authority=SYSTEM)).success
    made = Provider(fs)
    handle = await made.opened("/trash", folder_only=True)
    page = await made.files.readdir_page(handle, None, 4)
    names = [("other.txt", "file"), ("src", "dir"), ("src-old", "dir"), ("src.txt", "file")]
    assert page == (names, "/trash/src.txt\0src\0src.txt")


# ---------------------------------------------------------------------------
# Facts, and calls that ask nothing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("follow", [True, False])
async def test_stat_path_is_one_stat(fs: AsyncVirtualFileSystem, follow: bool) -> None:
    row = await put(fs, "/work/a.txt", "héllo")
    folder = (await fs.stat("/work", authority=SYSTEM)).one()
    await put(fs, "/private/listed.txt", "hidden")
    await granted(fs, work="read", private="list")
    made = Provider(fs, ANN)
    for path, stat in (
        ("/work", Stat("dir", 0, mtime_ns(folder.updated_at))),
        ("/work/a.txt", Stat("file", 6, mtime_ns(row.updated_at))),
        ("/private/listed.txt", Stat("file", 0, 0)),
    ):
        made.router.asked.clear()
        assert await made.files.stat_path(path, follow_symlinks=follow) == stat
        assert made.router.asked == [("stat", path, {"columns": STAT_COLUMNS, "authority": ANN})]


def test_a_time_is_nanoseconds_and_never_before_1970() -> None:
    """Guards a negative time, which wasiverse takes as a fault of the provider."""
    stamp = datetime(2026, 12, 22, 1, 2, 3, 456_789, tzinfo=UTC)
    assert mtime_ns(stamp) == 1_797_901_323_456_789_000
    assert mtime_ns(stamp.replace(tzinfo=None)) == mtime_ns(stamp)
    assert (mtime_ns(None), mtime_ns(datetime(1969, 12, 31, tzinfo=UTC))) == (0, 0)


async def test_calls_answered_from_memory_make_no_verb_call_and_no_charge(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt", "abc")
    made = Provider(fs)
    handle, stat = await made.open("/work/a.txt")
    made.router.asked.clear()
    made.charge.count = 0
    assert made.files.stat_handle(handle) == stat
    assert await made.files.read_at(handle, 3, 9) == b""
    assert made.files.set_flags(handle, append=False, nonblock=True) is None
    assert await made.files.sync(handle, data_only=True) is None
    assert made.files.readlink({"path": "work/a.txt"}) is Errno.EINVAL
    assert made.files.readlink({"path": "work/none"}) is Errno.EINVAL
    assert made.files.close(handle, commit=False) is None
    assert (made.router.asked, made.charge.count) == ([], 0)


async def test_an_unknown_handle_answers_ebadf(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt")
    made = Provider(fs)
    handle = await made.opened("/work/a.txt")
    made.files.close(handle)
    files = made.files
    assert await files.read_at(handle, 0, 1) is Errno.EBADF
    assert await files.readdir_page(handle) is Errno.EBADF
    for call in (files.stat_handle, files.set_flags, files.close):
        assert call(handle) is Errno.EBADF
    for answer in (files.sync(handle), files.write(handle, b"x", offset=0), files.set_size(handle, 0)):
        assert await answer is Errno.EBADF
    assert await made.opened("/work/a.txt") == handle + 1


async def test_a_refused_charge_is_the_answer_and_calls_no_verb(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/big.txt", "x" * (WINDOW_BYTES + 1))
    made = Provider(fs)
    text, folder = await made.opened("/work/big.txt"), await made.opened("/work", folder_only=True)
    made.router.asked.clear()
    made.charge.count, made.charge.spent = 0, Errno.EDQUOT
    for answer in (
        await made.open("/work/big.txt"),
        await made.open("/work", folder_only=True),
        await made.files.read_at(text, WINDOW_BYTES, 1),
        await made.files.readdir_page(folder),
        await made.files.stat_path("/work"),
    ):
        assert answer is Errno.EDQUOT
    assert (made.router.asked, made.charge.count, made.files.evidence) == ([], 5, [])


async def test_a_handle_open_to_read_writes_nothing(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt")
    made = Provider(fs)
    handle = await made.opened("/work/a.txt")
    assert await made.files.write(handle, b"x", offset=0) is Errno.EBADF
    assert await made.files.set_size(handle, 0) is Errno.EBADF
    assert not {"symlink", "link"} & set(dir(made.files))
    assert made.router.verbs == {"read": 1}


# ---------------------------------------------------------------------------
# The errno a program sees
# ---------------------------------------------------------------------------


def test_every_error_kind_is_in_the_errno_table() -> None:
    """Guards a new kind that no one gave an errno."""
    assert (len(ERRNO_OF), len(ErrorKind)) == (31, 31)
    assert set(ERRNO_OF) == set(ErrorKind)
    for kind, errno in (
        ("vfs.not_found.child", Errno.ENOENT),
        ("vfs.permission_denied.child", Errno.EACCES),
        ("x.vendor.kind", Errno.EIO),
    ):
        assert errno_of(ResultError(kind=kind, message="refused"), "/work/a") is errno


@pytest.mark.parametrize(
    ("kind", "errno"),
    [
        (ErrorKind.not_found, Errno.ENOENT),
        (ErrorKind.wrong_kind, Errno.ENOTDIR),
        (ErrorKind.unauthenticated, Errno.EACCES),
        (ErrorKind.permission_denied, Errno.EACCES),
        (ErrorKind.policy_denied, Errno.EACCES),
        (ErrorKind.invalid, Errno.EINVAL),
        (ErrorKind.unindexable_pattern, Errno.EINVAL),
        (ErrorKind.syntax, Errno.EINVAL),
        (ErrorKind.unaddressable, Errno.ENAMETOOLONG),
        (ErrorKind.unsupported, Errno.ENOTSUP),
        (ErrorKind.unrecognized, Errno.ENOSYS),
        (ErrorKind.conflict, Errno.ESTALE),
        (ErrorKind.changed, Errno.ESTALE),
        (ErrorKind.timeout, Errno.ETIMEDOUT),
        (ErrorKind.cancelled, Errno.ECANCELED),
        (ErrorKind.budget_exhausted, Errno.EIO),
        (ErrorKind.truncated, Errno.EIO),
        (ErrorKind.authority_budget, Errno.EIO),
        (ErrorKind.unavailable, Errno.EIO),
        (ErrorKind.backend_unavailable, Errno.EIO),
        (ErrorKind.schema_mismatch, Errno.EIO),
        (ErrorKind.integrity, Errno.EIO),
        (ErrorKind.program_unavailable, Errno.EIO),
        (ErrorKind.internal, Errno.EIO),
        (ErrorKind.replayed, Errno.EIO),
        (ErrorKind.exists, Errno.EEXIST),
        (ErrorKind.not_empty, Errno.ENOTEMPTY),
        (ErrorKind.read_only, Errno.EROFS),
        (ErrorKind.busy, Errno.EBUSY),
        (ErrorKind.cross_mount, Errno.EXDEV),
        (ErrorKind.in_doubt, Errno.EIO),
    ],
)
def test_each_kind_answers_its_errno(kind: ErrorKind, errno: Errno) -> None:
    assert errno_of(classified(kind, detail="refused"), "/work/a") is errno


def test_a_directory_refused_for_its_kind_is_eisdir() -> None:
    fact = classified(ErrorKind.wrong_kind, Path("/work"), data={"kind": "directory"})
    assert errno_of(fact, "/work") is Errno.EISDIR


@pytest.mark.parametrize(
    ("who", "answers"),
    [
        (ANN, [None, Errno.EISDIR, Errno.EACCES, Errno.ENOENT, Errno.ENOENT]),
        (CAROL, [Errno.ENOENT] * 5),
        (NOBODY, [Errno.EACCES] * 5),
    ],
    ids=["with grants", "with none", "with no name"],
)
async def test_a_file_the_caller_cannot_see_answers_as_an_absent_one(
    fs: AsyncVirtualFileSystem, who: Authority, answers: list[Errno | None]
) -> None:
    """Guards a program told that a file is there and closed, where its caller's own verbs say nothing is there."""
    for path in ("/work/a.txt", "/private/listed.txt", "/hidden/a.txt"):
        await put(fs, path)
    await granted(fs, work="read", private="list")
    made = Provider(fs, who)
    found: list[Any] = []
    for path in ("/work/a.txt", "/work", "/private/listed.txt", "/hidden/a.txt", "/work/none.txt"):
        answer = await made.open(path)
        if isinstance(answer, tuple):
            handle, stat = answer
            answer = await made.files.read_at(handle, 0, 1) if stat.kind == "dir" else None
        found.append(answer)
    assert found == answers


async def test_a_policys_denial_is_eacces(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt")

    @policy
    async def closed(step: Step) -> Decision:
        return Decision.deny("no") if step.touches("/work/a.txt") else Decision.allow()

    fs.add_policy(closed)
    made = Provider(fs, ANN)
    assert await made.open("/work/a.txt") is Errno.EACCES
    assert await made.files.stat_path("/work/a.txt") is Errno.EACCES
    assert [fact.kind for fact in made.files.evidence] == [ErrorKind.policy_denied]


@pytest.mark.parametrize(
    ("path", "errno"),
    [
        ("/work/a\x01.txt", Errno.EINVAL),
        ("/work/" + "é" * 127, Errno.ENOENT),
        ("/work/" + "é" * 128, Errno.ENAMETOOLONG),
        ("/work/" + "y/" * 550, Errno.ENAMETOOLONG),
        ("/work/" + "./" * 600 + "a\x01", Errno.EINVAL),
    ],
    ids=["a control character", "a name of 254 bytes", "a name of 256 bytes", "a long path", "a long spelling"],
)
async def test_a_path_vfs_refuses_answers_einval_or_enametoolong(
    fs: AsyncVirtualFileSystem, path: str, errno: Errno
) -> None:
    made = Provider(fs)
    assert await made.open(path) is errno
    assert await made.files.stat_path(path) is errno


async def test_the_roots_reserved_names_answer_as_the_verbs_do(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/gone/below.txt", "below\n")
    assert (await fs.delete("/gone/below.txt", authority=SYSTEM)).success
    made = Provider(fs, ANN)
    for path in ("/", "/dev", "/bin", "/mcp", "/trash", "/trash/gone"):
        handle = await made.opened(path)
        stat = made.files.stat_handle(handle)
        assert isinstance(stat, Stat) and stat.kind == "dir", path
    manual = (await fs.read("/bin/ls", authority=ANN)).one().content
    handle, stat = await made.open("/bin/ls")
    assert manual and await made.whole(handle, stat.size) == manual.encode()
    assert (await made.open("/dev/null"))[1].size == 0
    assert await made.whole(await made.opened("/trash/gone/below.txt"), 6) == b"below\n"
    assert await made.open("/dev/stdin") is Errno.EINVAL
    assert await made.open("/proc") is Errno.ENOENT
    assert await made.open("/trash/below.txt") is Errno.ENOENT


# ---------------------------------------------------------------------------
# As whom, and what is left
# ---------------------------------------------------------------------------


async def _logged(fs: AsyncVirtualFileSystem, table: Table) -> list[dict[str, Any]]:
    """The rows of one of the kernel's own tables, once all that waits is written."""
    await fs._kernel_store.drain()

    async def ask(transaction: Any) -> list[dict[str, Any]]:
        return [dict(row) for row in (await transaction.execute(select(table))).mappings().all()]

    return await fs._kernel_store.query(ask)


@pytest.mark.parametrize("by", ["exec", "a line", "a session"])
async def test_each_file_call_is_a_step_and_a_row_beneath_its_exec(fs: AsyncVirtualFileSystem, by: str) -> None:
    """Guards a file call no policy is asked about, or one the call log cannot place."""
    await put(fs, "/work/a.txt", "abc")
    session = await fs.session("s1", principal="ann")
    await session.start_turn("t1")
    parent: list[str] = []
    steps: list[tuple[str, bool, str | None]] = []

    @policy
    async def seen(step: Step) -> Decision:
        call = current_call()
        steps.append(
            (step.verb, bool(call and [call.parent_call_id] == parent), None if step.via is None else step.via.text)
        )
        return Decision.allow()

    @tool
    async def peek(ctx: AsyncToolContext) -> str:
        """Open, stat and list as a program does."""
        call = current_call()
        assert call is not None
        parent.append(call.call_id)
        steps.clear()
        made = Provider(session._guard() if by == "a session" else fs, ANN, windows=Recorded(fs))
        await made.opened("/work/a.txt")
        await made.files.stat_path("/work")
        await made.files.readdir_page(await made.opened("/work", folder_only=True))
        assert made.charge.count == len(made.router.asked) == 4
        return "done"

    fs.add_policy(seen)
    fs.add_tool(peek)
    if by == "a session":
        ran = await session.exec("/bin/peek")
    else:
        ran = await (fs.cli("peek", authority=ANN) if by == "a line" else fs.exec("/bin/peek", authority=ANN))
    assert (ran.exit_code, ran.stdout.strip()) == (0, "done")
    verbs = ["read", "stat", "stat", "ls"]
    via = "peek" if by == "a line" else None
    assert steps == [(verb, True, via) for verb in verbs]
    tables = fs._kernel_store.tables
    named = ("s1", "t1") if by == "a session" else (None, None)
    rows = [row for row in await _logged(fs, tables.calls) if row["parent_call_id"] == parent[0]]
    assert Counter((row["verb"], row["session_id"], row["turn_id"]) for row in rows) == Counter(
        (verb, *named) for verb in verbs
    )
    stamps = [row["path"] for row in await _logged(fs, tables.stamps)]
    assert stamps == (["/work/a.txt"] if by == "a session" else [])


async def test_a_later_window_leaves_no_stamp(fs: AsyncVirtualFileSystem) -> None:
    """Guards a stamp of a version the program was refused, which lets its session overwrite that version."""
    opened = await put(fs, "/work/big.txt", "x" * (WINDOW_BYTES + 1))
    session = await fs.session("s1", principal="ann")

    @tool
    async def peek(ctx: AsyncToolContext) -> str:
        """Open a file through the session, let another caller change it, and read a second window."""
        made = Provider(session._guard(), ANN, windows=Recorded(fs))
        handle = await made.opened("/work/big.txt")
        await put(fs, "/work/big.txt", "z" * (WINDOW_BYTES + 1))
        return repr(await made.files.read_at(handle, WINDOW_BYTES, 1))

    fs.add_tool(peek)
    assert "ESTALE" in (await session.exec("/bin/peek")).stdout
    stamps = [(row["path"], row["vid"]) for row in await _logged(fs, fs._kernel_store.tables.stamps)]
    assert stamps == [("/work/big.txt", opened.vid)]
    wrote = await session.write(path="/work/big.txt", content="mine\n")
    assert [fact.kind for fact in wrote.failures] == [ErrorKind.changed]


async def test_evidence_keeps_refused_reads_and_listings_and_not_stat_misses(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/a.txt")
    made = Provider(fs)
    folder = await made.opened("/work", folder_only=True)
    for path in ("/work", "/dev"):
        await made.opened(path)
    assert await made.files.stat_path("/work/none") is Errno.ENOENT
    assert await made.open("/work/none", folder_only=True) is Errno.ENOENT
    assert made.files.evidence == []
    for _ in range(2):
        assert await made.open("/work/none") is Errno.ENOENT
    assert await made.open("/dev/null/x") is Errno.ENOTDIR
    assert (await fs.delete("/work", cascade=True, authority=SYSTEM)).success
    assert await made.files.readdir_page(folder) is Errno.ENOENT
    kept = [(fact.kind, str(fact.path), fact.severity) for fact in made.files.evidence]
    assert kept == [
        (ErrorKind.not_found, "/work/none", Severity.warning),
        (ErrorKind.wrong_kind, "/dev/null", Severity.warning),
        (ErrorKind.not_found, "/work", Severity.warning),
    ]


async def test_evidence_keeps_a_stat_refused_for_more_than_a_miss(fs: AsyncVirtualFileSystem) -> None:
    made = Provider(fs, NOBODY)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert await made.files.stat_path("/work") is Errno.EACCES
    assert [fact.kind for fact in made.files.evidence] == [ErrorKind.unauthenticated]


@pytest.mark.parametrize("raised", [RuntimeError, asyncio.CancelledError])
async def test_a_verbs_exception_passes_through(fs: AsyncVirtualFileSystem, raised: type[BaseException]) -> None:
    """Guards a fault of vfs answered as a plain errno, which no log would then hold."""

    def alter(*_: Any) -> Any:
        raise raised

    made = Provider(fs, alter=alter)
    with pytest.raises(raised):
        await made.open("/work/a.txt")


# ---------------------------------------------------------------------------
# The shape wasiverse is handed
# ---------------------------------------------------------------------------


def test_only_the_calls_that_may_ask_the_store_are_coroutines() -> None:
    """Guards a ``close`` that is a coroutine, which wasiverse drops unawaited when a run is cancelled."""
    methods = {name: member for name, member in vars(CallerFiles).items() if inspect.isfunction(member)}
    public = {name: inspect.iscoroutinefunction(member) for name, member in methods.items() if name[0] != "_"}
    reads = {"open", "read_at", "readdir_page", "stat_path"}
    changes = {"write", "set_size", "sync", "mkdir", "remove", "rmdir", "rename", "set_times"}
    assert {name for name, waits in public.items() if waits} == reads | changes
    assert {name for name, waits in public.items() if not waits} == {"close", "stat_handle", "set_flags", "readlink"}


async def test_the_mount_is_writable_at_the_root(fs: AsyncVirtualFileSystem) -> None:
    files = Provider(fs).files
    mount = caller_mount(files)
    assert isinstance(mount, wasiverse.Mount)
    assert (mount.source, mount.sandbox_path, mount.writable, mount.kind) == (files, "/", True, "handles")


def test_no_module_imports_the_bare_name_mount_from_wasiverse() -> None:
    """Guards two classes called ``Mount`` in one module: vfs has a public one of its own."""
    modules = sorted((REPO / "src" / "vfs").rglob("*.py"))
    assert _bare_mounts(ast.parse("from wasiverse import Errno, Mount")) and modules
    assert [str(module) for module in modules if _bare_mounts(ast.parse(module.read_text()))] == []


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _bare_mounts(module: ast.Module) -> list[str]:
    """Each import of the name ``Mount`` from wasiverse in *module*."""
    return [
        alias.name
        for node in ast.walk(module)
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "wasiverse"
        for alias in node.names
        if alias.name == "Mount"
    ]


def _refused(op: Any, kind: ErrorKind, path: str) -> Rows[EntryRow]:
    """An answer to *op* refused for *kind* at *path*."""
    return Rows[EntryRow](ops=(op,), errors=[classified(kind, Path(path))])
