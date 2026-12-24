"""The caller's files as a program changes them: which verb each change is, what holds it, and each errno.

Every test calls the provider's methods directly, with no program, over a file system in memory. It counts the
verb calls a router was asked for and the charges made before them, and reads no clock.
"""

from __future__ import annotations

import inspect
from collections import Counter
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import select
from wasiverse import Errno, Stat

from tests.support.caller_files import ANN, SYSTEM, Provider, Recorded, body_of, granted, put
from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Decision, Principal, Step, policy, tool
from vfs.call_ids import current_call
from vfs.exceptions import VFSError
from vfs.models import Change
from vfs.paths import Path
from vfs.programs.caller_files import KIND_COLUMNS, READ_COLUMNS, WINDOW_BYTES, WRITE_STAT_COLUMNS, mtime_ns
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Rows
from vfs.shell.host_components import LINE_FACTS
from vfs.storage.backends.memory import InMemoryStorage
from vfs.turns import NO_TURN
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from sqlalchemy import Table

    from vfs.programs.caller_files import CallerFiles, ProgramRouter
    from vfs.session import AsyncSession

A = "/work/a.txt"
B = "/work/b.txt"
FREE = "/work/none.txt"
BOB = Authority.of(Principal("bob"))
FAR = 2 * WINDOW_BYTES
"""An offset two windows into a file."""


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    yield kernel
    await kernel.close()


async def gone(fs: AsyncVirtualFileSystem, path: str) -> None:
    """Another caller deletes *path*."""
    assert (await fs.delete(path, authority=SYSTEM)).success


async def added(fs: AsyncVirtualFileSystem, path: str, text: str) -> None:
    """Another caller appends *text* to *path*."""
    assert (await fs.write(path=path, content=text, append=True, authority=SYSTEM)).success


async def vid_of(fs: AsyncVirtualFileSystem, path: str) -> str | None:
    """The vid of what now stands at *path*."""
    return (await fs.stat(path, authority=SYSTEM)).one().vid


def kept(files: CallerFiles) -> list[tuple[str, str]]:
    """The kind and the path of each fact the provider kept, every one of them a warning."""
    assert all(fact.severity is Severity.warning for fact in files.evidence)
    return [(str(fact.kind), str(fact.path)) for fact in files.evidence]


def altering(verb: str, **update: Any) -> Callable[[str, str, Any], Any]:
    """Each row of the answers to *verb* with *update* in its fields."""

    def alter(asked: str, _path: str, answer: Any) -> Any:
        if asked != verb:
            return answer
        return answer.model_copy(update={"rows": tuple(row.model_copy(update=update) for row in answer.rows)})

    return alter


def answering(verb: str, kind: ErrorKind, times: int = 1) -> Callable[[str, str, Any], Any]:
    """The first *times* answers to *verb* that did not refuse it given as refused for *kind*, though it was done."""
    left = times

    def alter(asked: str, path: str, answer: Any) -> Any:
        nonlocal left
        if asked != verb or left == 0 or not answer.success:
            return answer
        left -= 1
        return Rows[Change](ops=("write",), errors=[classified(kind, Path(path), detail="the test says so")])

    return alter


# ---------------------------------------------------------------------------
# Opening to write
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("mode", "size"), [("w", 0), ("a", 3), ("r+", 3)])
async def test_an_open_to_write_is_one_stat_and_writes_nothing(
    fs: AsyncVirtualFileSystem, mode: str, size: int
) -> None:
    row = await put(fs, A, "abc")
    made = Provider(fs)
    handle, stat = await made.open(A, mode)
    assert (stat.kind, stat.size, made.files.stat_handle(handle)) == ("file", size, stat)
    assert (stat.mtime_ns == mtime_ns(row.updated_at)) == (mode != "w")
    assert made.router.asked == [("stat", A, {"columns": WRITE_STAT_COLUMNS, "authority": SYSTEM})]
    assert (made.charge.count, made.files._seen, await body_of(fs, A)) == (1, {}, "abc")


@pytest.mark.parametrize("access", ["wo", "rw"])
async def test_an_access_to_write_alone_is_an_open_to_write(fs: AsyncVirtualFileSystem, access: str) -> None:
    await put(fs, A)
    made = Provider(fs)
    assert isinstance(await made.open(A, access=access), tuple)
    assert made.router.verbs == {"stat": 1}


async def test_an_open_to_write_refuses_what_the_stat_can_tell(fs: AsyncVirtualFileSystem) -> None:
    for path in (A, "/shown/a.txt", "/adds/log", "/hidden/a.txt"):
        await put(fs, path)
    await granted(fs, work="read_write", shown="read", adds="add")
    for path, mode, errno in (
        ("/work", "w", Errno.EISDIR),
        ("/work", "x", Errno.EISDIR),
        ("/shown/a.txt", "x", Errno.EEXIST),
        ("/shown/a.txt", "w", Errno.EACCES),
        ("/shown/a.txt", "r+", Errno.EACCES),
        ("/adds/log", "w", Errno.EACCES),
        (FREE, "r+", Errno.ENOENT),
        ("/hidden/a.txt", "r+", Errno.ENOENT),
        ("/hidden/a.txt", "w", Errno.ENOENT),
        ("/work/a\x01", "w", Errno.EINVAL),
    ):
        made = Provider(fs, ANN)
        assert await made.open(path, mode) is errno, (path, mode)
        assert set(made.router.verbs) == {"stat"} and made.files._bodies == {}
    appends = Provider(fs, ANN)
    assert await appends.open("/adds/log", "a", truncate=True) is Errno.EACCES
    assert await appends.save("/adds/log", b"mine\n", "a") is None
    assert await body_of(fs, "/adds/log") == "x\nmine\n"


@pytest.mark.parametrize("mode", ["w", "r+", "a"])
async def test_a_file_whose_storage_names_no_version_is_only_added_to(fs: AsyncVirtualFileSystem, mode: str) -> None:
    await put(fs, A, "abc\n")
    made = Provider(fs, alter=altering("stat", vid=None))
    if mode != "a":
        assert await made.open(A, mode) is Errno.ENOTSUP
        return
    assert await made.save(A, b"mine\n", "a") is None
    assert made.router.of("write") == [{"content": "mine\n", "append": True, "if_vid": None}]
    assert await body_of(fs, A) == "abc\nmine\n"


async def test_dev_null_takes_any_write(fs: AsyncVirtualFileSystem) -> None:
    made = Provider(fs, ANN)
    for mode in ("w", "a", "r+"):
        handle, stat = await made.open("/dev/null", mode)
        assert stat == Stat("file", 0) == made.files.stat_handle(handle)
        assert await made.files.write(handle, b"x" * 100, offset=0) == 100
        assert await made.files.set_size(handle, 9) is None
        assert await made.files.read_at(handle, 0, 9) == b""
        assert await made.files.sync(handle) is None
        assert await made.closed(handle) is None
    assert await made.open("/dev/null", "x") is Errno.EEXIST
    assert (made.router.asked, made.charge.count, made.files._handles) == ([], 0, {})
    for path in ("/dev/zero", "/bin/ls", "/bin/mine"):
        assert await made.open(path, "w") is Errno.EACCES, path


async def test_a_create_asks_for_its_folder_once(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/file")
    await put(fs, "/shown/a.txt")
    await granted(fs, work="read_write", shown="read")
    made = Provider(fs, ANN)
    for index in range(100):
        await made.writing(f"/work/{index}")
    assert made.router.verbs == {"stat": 101}
    assert await made.open("/work/none/a", "w") is Errno.ENOENT
    assert await made.open("/work/file/a", "w") in (Errno.ENOENT, Errno.ENOTDIR)
    assert await made.open("/shown/new", "w") is Errno.EACCES
    assert await made.files.mkdir("/work/d") is None
    assert made.files.close(await made.writing("/work/d/a"), commit=False) is None
    assert "/work/d" in made.files._folders
    assert await made.files.rmdir("/work/d") is None
    assert await made.open("/work/d/a", "w") is Errno.ENOENT


async def test_a_file_where_the_folder_should_be_takes_no_name(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/file")
    missing = classified(ErrorKind.not_found, Path("/work/file/a"))

    def alter(_verb: str, path: str, answer: Any) -> Any:
        return Rows(ops=("stat",), errors=[missing]) if path == "/work/file/a" else answer

    assert await Provider(fs, alter=alter).open("/work/file/a", "w") is Errno.ENOTDIR


# ---------------------------------------------------------------------------
# When a body reaches the store
# ---------------------------------------------------------------------------


async def test_writes_reach_the_store_once_at_the_close(fs: AsyncVirtualFileSystem) -> None:
    vid = (await put(fs, A)).vid
    made = Provider(fs)
    handle = await made.writing(A)
    for index in range(1000):
        assert await made.files.write(handle, b"0123456789", offset=index * 10) == 10
    assert (made.router.verbs, made.charge.count) == ({"stat": 1}, 1)
    assert await made.closed(handle) is None
    assert (made.router.verbs, made.charge.count) == ({"stat": 1, "write": 1}, 2)
    assert made.router.of("write") == [{"content": "0123456789" * 1000, "if_vid": vid}]
    assert await body_of(fs, A) == "0123456789" * 1000
    assert (await fs.stat(A, authority=SYSTEM)).one().version == 2
    assert (made.files._handles, made.files._bodies, made.files._held_bytes) == ({}, {}, 0)


async def test_a_close_without_commit_writes_nothing_and_is_plain(fs: AsyncVirtualFileSystem) -> None:
    """Guards a run that is stopped and saves half a file, or keeps its handles."""
    await put(fs, A, "abc")
    made = Provider(fs)
    for path in (A, FREE):
        handle = await made.writing(path)
        assert await made.files.write(handle, b"half", offset=0) == 4
        assert made.files.close(handle, commit=False) is None
    unchanged = await made.writing(A, "r+")
    assert made.files.close(unchanged) is None
    assert (await body_of(fs, A), await body_of(fs, FREE)) == ("abc", None)
    assert (made.files._handles, made.files._bodies, made.files.evidence) == ({}, {}, [])


async def test_a_close_that_commits_lets_go_when_the_commit_raises(fs: AsyncVirtualFileSystem) -> None:
    def alter(verb: str, _path: str, answer: Any) -> Any:
        if verb == "write":
            raise RuntimeError
        return answer

    await put(fs, A)
    made = Provider(fs, alter=alter)
    handle = await made.writing(A)
    answer = made.files.close(handle)
    assert inspect.isawaitable(answer) and made.files._handles == {}
    with pytest.raises(RuntimeError):
        await answer
    assert (made.files._bodies, made.files._held_bytes) == ({}, 0)


async def test_an_empty_close_makes_an_empty_file(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "abc")
    made = Provider(fs)
    for path, mode in ((A, "w"), ("/work/w", "w"), ("/work/a", "a"), ("/work/x", "x")):
        handle = await made.writing(path, mode)
        assert await made.files.write(handle, b"", offset=5) == 0
        assert await made.closed(handle) is None
        assert await body_of(fs, path) == "", path


async def test_a_sync_commits_and_the_close_commits_again(fs: AsyncVirtualFileSystem) -> None:
    first = (await put(fs, A, "abc")).vid
    made = Provider(fs)
    handle = await made.writing(A)
    await made.files.write(handle, b"one", offset=0)
    assert await made.files.sync(handle) is None
    second = await vid_of(fs, A)
    assert (await body_of(fs, A), await made.files.sync(handle)) == ("one", None)
    await made.files.write(handle, b" two", offset=3)
    assert await made.closed(handle) is None
    assert [asked["if_vid"] for asked in made.router.of("write")] == [first, second]
    assert await body_of(fs, A) == "one two"
    again = await made.writing(A)
    assert await made.files.sync(again) is None
    count = made.charge.count
    assert await made.closed(again) is None and made.charge.count == count


async def test_a_refused_sync_refuses_the_close(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    handle = await made.writing(A)
    await made.files.write(handle, b"mine", offset=0)
    await put(fs, A, "theirs")
    assert await made.files.sync(handle) is Errno.ESTALE
    assert await made.closed(handle) is Errno.ESTALE
    assert (await body_of(fs, A), made.files._bodies) == ("theirs", {})


@pytest.mark.parametrize("change", ["a write", "shorter", "longer"])
async def test_a_partial_write_fetches_the_body_and_writes_it_whole(fs: AsyncVirtualFileSystem, change: str) -> None:
    size, at = 3 * WINDOW_BYTES, 2_000_000
    await put(fs, A, "x" * size)
    made = Provider(fs)
    handle = await made.writing(A, "r+")
    if change == "a write":
        assert await made.files.write(handle, b"yy", offset=at) == 2
        expected: str | bytes = "x" * at + "yy" + "x" * (size - at - 2)
    elif change == "shorter":
        assert await made.files.set_size(handle, size - 5) is None
        expected = "x" * (size - 5)
    else:
        assert await made.files.set_size(handle, size + 5) is None
        expected = b"x" * size + b"\0" * 5
    assert await made.closed(handle) is None
    assert (made.router.verbs, made.charge.count) == ({"stat": 1, "read": 3, "write": 1}, 5)
    assert await body_of(fs, A) == expected
    assert made.files._seen == {A: await vid_of(fs, A)}


async def test_a_change_between_two_windows_of_a_gather_is_estale(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "x" * (WINDOW_BYTES + 5))

    async def alter(verb: str, _path: str, answer: Any) -> Any:
        if verb == "read":
            await put(fs, A, "y" * (WINDOW_BYTES + 5))
        return answer

    made = Provider(fs, alter=alter)
    handle = await made.writing(A, "r+")
    assert await made.files.write(handle, b"mine", offset=1) is Errno.ESTALE
    assert await made.closed(handle) is Errno.ESTALE
    assert made.router.verbs == {"stat": 1, "read": 2}
    assert kept(made.files) == [(ErrorKind.changed, A)]


async def test_a_write_past_the_end_fills_with_zeros(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    handle = await made.writing(FREE)
    assert await made.files.write(handle, b"ab", offset=2) == 2
    assert await made.files.write(handle, b"c", append=True) == 1
    assert await made.files.read_at(handle, 0, 9) == b"\0\0abc"
    assert await made.closed(handle) is None
    assert await body_of(fs, FREE) == b"\0\0abc"


@pytest.mark.parametrize("update", [{"content": None}, {"content": "x", "range_start": 7}])
async def test_a_window_without_the_byte_asked_for_answers_eio(
    fs: AsyncVirtualFileSystem, update: dict[str, Any]
) -> None:
    """Guards a body saved with bytes missing, or in the wrong place."""
    await put(fs, A, "abc")
    made = Provider(fs, alter=altering("read", **update))
    handle = await made.writing(A, "r+")
    assert await made.files.read_at(handle, 0, 1) is Errno.EIO
    assert await made.files.write(handle, b"x", offset=1) is Errno.EIO
    assert await made.closed(handle) is Errno.EIO
    assert (await body_of(fs, A), kept(made.files)) == ("abc", [(ErrorKind.unavailable, A)])


# ---------------------------------------------------------------------------
# Reading through a handle that writes
# ---------------------------------------------------------------------------


async def test_a_writing_handle_that_only_reads_fetches_windows(fs: AsyncVirtualFileSystem) -> None:
    """Guards a database held whole to answer one question of it."""
    row = await put(fs, A, "x" * FAR + "y" * WINDOW_BYTES)
    later = Recorded(fs)
    made = Provider(fs, windows=later, hold_bytes=WINDOW_BYTES)
    handle = await made.writing(A, "r+")
    assert await made.files.read_at(handle, 0, 100) == b"x" * 100
    assert await made.files.read_at(handle, FAR, 100) == b"y" * 100
    assert await made.files.read_at(handle, 3 * WINDOW_BYTES, 100) == b""
    assert (made.router.verbs, later.verbs, made.files._held_bytes) == ({"stat": 1, "read": 1}, {"read": 1}, 0)
    assert made.router.asked[1][2]["columns"] == READ_COLUMNS
    assert (made.files._seen, made.files._bodies[A].data) == ({A: row.vid}, None)
    assert await made.closed(handle) is None
    assert "write" not in made.router.verbs


async def test_the_first_window_shown_is_the_version_a_body_is_held_to(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "old")
    made = Provider(fs)
    handle = await made.writing(A, "r+")
    now = await put(fs, A, "newer")
    assert await made.files.read_at(handle, 0, 9) == b"newer"
    stat = made.files.stat_handle(handle)
    assert isinstance(stat, Stat) and stat.size == 5 and made.files._seen == {A: now.vid}
    assert await made.files.write(handle, b"N", offset=0) == 1
    assert await made.closed(handle) is None
    assert (made.router.verbs, await body_of(fs, A)) == ({"stat": 1, "read": 1, "write": 1}, "Newer")


async def test_a_file_cut_before_its_first_window_ends_where_it_now_does(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "x" * (WINDOW_BYTES + 1))
    made = Provider(fs)
    handle = await made.writing(A, "r+")
    await put(fs, A, "abc")
    assert await made.files.read_at(handle, WINDOW_BYTES, 9) == b""
    assert await made.files.read_at(handle, 0, 9) == b"abc"


async def test_a_change_after_the_first_window_is_estale(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "x" * (FAR + 5))
    made = Provider(fs)
    handle = await made.writing(A, "r+")
    assert await made.files.read_at(handle, 0, 1) == b"x"
    await put(fs, A, "z" * (FAR + 5))
    assert await made.files.read_at(handle, FAR, 1) is Errno.ESTALE
    assert await made.files.read_at(handle, 0, 1) == b"x"


async def test_a_write_after_a_read_fetches_no_held_window_twice(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "x" * (FAR + 5))
    for offset in (0, FAR):
        made = Provider(fs)
        handle = await made.writing(A, "r+")
        assert await made.files.read_at(handle, offset, 1) == b"x"
        assert await made.files.write(handle, b"y", offset=0) == 1
        assert sorted(made.router.ranges) == [(start * WINDOW_BYTES, WINDOW_BYTES) for start in range(3)]
        assert await made.files.read_at(handle, 0, 2) == b"yx"


async def test_a_bytes_file_is_read_and_changed_in_its_bytes(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, b"\xff\x00abc")
    made = Provider(fs)
    handle = await made.writing(A, "r+")
    assert await made.files.read_at(handle, 0, 9) == b"\xff\x00abc"
    assert await made.files.write(handle, b"A", offset=2) == 1
    assert await made.closed(handle) is None
    assert (await body_of(fs, A), made.router.verbs) == (b"\xff\x00Abc", {"stat": 1, "read": 1, "write": 1})


@pytest.mark.parametrize("shown", [True, False])
async def test_a_file_that_became_bytes_is_asked_for_again(fs: AsyncVirtualFileSystem, shown: bool) -> None:
    """Guards a body read as empty because its bytes are in the other column."""
    await put(fs, A, b"\xff\x00")
    made = Provider(fs, alter=altering("stat", source="text"))
    handle = await made.writing(A, "r+")
    if not shown:
        assert await made.files.write(handle, b"z", offset=1) == 1
    assert await made.files.read_at(handle, 0, 9) == (b"\xff\x00" if shown else b"\xffz")
    assert made.router.verbs == {"stat": 1, "read": 2}


@pytest.mark.parametrize(("kind", "errno"), [(ErrorKind.not_found, Errno.ESTALE), (ErrorKind.timeout, Errno.ETIMEDOUT)])
async def test_a_refused_window_of_a_writing_handle(fs: AsyncVirtualFileSystem, kind: ErrorKind, errno: Errno) -> None:
    await put(fs, A, "abc")
    made = Provider(fs, alter=answering("read", kind, times=9))
    handle = await made.writing(A, "r+")
    assert await made.files.read_at(handle, 0, 1) is errno
    assert await made.files.write(handle, b"x", offset=1) is errno
    assert await made.closed(handle) is errno
    said = made.files.evidence[0]
    assert "was not saved" in said.message and said.kind == (ErrorKind.changed if errno is Errno.ESTALE else kind)
    assert await body_of(fs, A) == "abc"


# ---------------------------------------------------------------------------
# The version a change is held to
# ---------------------------------------------------------------------------


async def test_a_change_by_another_caller_is_estale(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "x" * (WINDOW_BYTES + 5))
    made = Provider(fs)
    reader = await made.opened(A)
    assert await made.files.read_at(reader, 0, 5) == b"x" * 5
    handle = await made.writing(A)
    await made.files.write(handle, b"mine", offset=0)
    await put(fs, A, "theirs")
    assert await made.closed(handle) is Errno.ESTALE
    assert kept(made.files) == [(ErrorKind.conflict, A)]
    for mode in ("w", "r+"):
        assert await made.open(A, mode) is Errno.ESTALE
    assert (await body_of(fs, A), len(made.files.evidence)) == ("theirs", 1)


async def test_a_file_never_read_is_held_to_the_open(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    handle = await made.writing(A)
    await put(fs, A, "theirs")
    assert await made.closed(handle) is Errno.ESTALE
    assert await body_of(fs, A) == "theirs"
    assert await made.save(A, b"mine") is None
    assert await body_of(fs, A) == "mine"


async def test_a_file_read_again_may_be_written(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    await made.opened(A)
    await put(fs, A, "theirs")
    assert await made.save(A, b"mine") is Errno.ESTALE
    await made.opened(A)
    assert await made.save(A, b"mine") is None
    assert await body_of(fs, A) == "mine"


@pytest.mark.parametrize(("mode", "errno"), [("w", Errno.ESTALE), ("x", Errno.EEXIST)])
async def test_a_created_file_is_guarded_by_absence(fs: AsyncVirtualFileSystem, mode: str, errno: Errno) -> None:
    await put(fs, A)
    made = Provider(fs)
    handle = await made.writing(FREE, mode)
    await put(fs, FREE, "theirs")
    assert await made.closed(handle) is errno
    assert made.router.of("write") == [{"content": "", "if_vid": ABSENT}]
    assert (await body_of(fs, FREE), kept(made.files)) == ("theirs", [(ErrorKind.exists, FREE)])


async def test_a_file_found_absent_and_made_since_is_estale(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    assert await made.open(FREE) is Errno.ENOENT
    await put(fs, FREE, "theirs")
    assert await made.open(FREE, "w") is Errno.ESTALE
    assert await made.files.remove(FREE) is Errno.ESTALE
    assert await body_of(fs, FREE) == "theirs"


@pytest.mark.parametrize("when", ["before the open", "after the open"])
async def test_a_file_removed_under_the_run_is_estale(fs: AsyncVirtualFileSystem, when: str) -> None:
    await put(fs, A)
    made = Provider(fs)
    await made.opened(A)
    if when == "after the open":
        handle = await made.writing(A)
        await gone(fs, A)
        assert await made.closed(handle) is Errno.ESTALE
    else:
        await gone(fs, A)
        assert await made.open(A, "w") is Errno.ESTALE
    assert await body_of(fs, A) is None


async def test_two_spellings_of_one_path_share_one_record(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/caf\u00e9", "abc")
    made = Provider(fs)
    await made.opened("/work/cafe\u0301")
    await put(fs, "/work/caf\u00e9", "theirs")
    assert await made.open("/work/caf\u00e9", "w") is Errno.ESTALE
    handle = await made.writing("/work/cafe\u0301", "a")
    assert await made.open("/work/caf\u00e9", "x") is Errno.EEXIST
    assert made.files.close(handle) is None


# ---------------------------------------------------------------------------
# Appending
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("step", ["cut", "remove", "rename"])
@pytest.mark.parametrize("rival", [False, True])
async def test_an_append_moves_the_record_only_when_nothing_came_between(
    fs: AsyncVirtualFileSystem, step: str, rival: bool
) -> None:
    row = await put(fs, A, "one\n")
    made = Provider(fs)
    await made.opened(A)
    handle = await made.writing(A, "a")
    if rival:
        await added(fs, A, "theirs\n")
    assert await made.files.write(handle, b"mine\n", append=True) == 5
    assert await made.closed(handle) is None
    writes: list[dict[str, Any]] = [{"content": "mine\n", "append": True, "if_vid": row.vid}]
    if rival:
        writes.append({"content": "mine\n", "append": True})
    assert (made.router.of("write"), made.files.evidence) == (writes, [])
    steps: dict[str, Callable[[], Any]] = {
        "cut": lambda: made.save(A, b"new\n"),
        "remove": lambda: made.files.remove(A),
        "rename": lambda: made.files.rename(A, B),
    }
    assert await steps[step]() is (Errno.ESTALE if rival else None)
    if rival:
        assert (await body_of(fs, A), made.files._seen) == ("one\ntheirs\nmine\n", {A: row.vid})


async def test_an_append_after_a_change_the_run_did_not_see_leaves_the_record(fs: AsyncVirtualFileSystem) -> None:
    """Guards a record moved past another caller's line because the run's own append landed at once."""
    row = await put(fs, A, "one\n")
    made = Provider(fs)
    await made.opened(A)
    await added(fs, A, "theirs\n")
    assert await made.save(A, b"mine\n", "a") is None
    assert (len(made.router.of("write")), made.files._seen) == (1, {A: row.vid})
    assert await made.save(A, b"new\n") is Errno.ESTALE


async def test_appends_after_a_refused_one_are_one_write_each(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one\n")
    made = Provider(fs)
    handle = await made.writing(A, "a")
    await added(fs, A, "theirs\n")
    for index in range(3):
        await made.files.write(handle, b"%d\n" % index, append=True)
        assert await made.files.sync(handle) is None
    held = [asked.get("if_vid") is not None for asked in made.router.of("write")]
    assert held == [True, False, False, False]
    assert (await body_of(fs, A), made.files.evidence) == ("one\ntheirs\n0\n1\n2\n", [])


async def test_a_first_read_after_a_refused_append_is_held_to_what_it_shows(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one\n")
    made = Provider(fs)
    handle = await made.writing(A, "a", access="rw")
    await added(fs, A, "theirs\n")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is None
    assert await made.files.read_at(handle, 0, 99) == b"one\ntheirs\nmine\n"
    assert await made.files.set_size(handle, 3) is None
    assert await made.closed(handle) is None
    assert await body_of(fs, A) == "one"


async def test_a_mixed_body_that_was_shown_is_read_no_further(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one\n")
    made = Provider(fs)
    handle = await made.writing(A, "a", access="rw")
    assert await made.files.read_at(handle, 0, 99) == b"one\n"
    await added(fs, A, "theirs\n")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is None
    assert await made.files.read_at(handle, 0, 99) is Errno.ESTALE
    assert await made.files.read_at(handle, 99, 99) == b""


async def test_an_append_is_read_back_before_it_is_saved(fs: AsyncVirtualFileSystem) -> None:
    row = await put(fs, A, "one\n")
    made = Provider(fs)
    handle = await made.writing(A, "a", access="rw")
    await made.files.write(handle, b"two\n", append=True)
    assert await made.files.read_at(handle, 0, 99) == b"one\ntwo\n"
    await made.files.write(handle, b"three\n", append=True)
    assert await made.files.read_at(handle, 4, 99) == b"two\nthree\n"
    assert (made.router.verbs, made.files._seen) == ({"stat": 1, "read": 1}, {A: row.vid})
    assert await made.closed(handle) is None
    assert made.router.of("write") == [{"content": "two\nthree\n", "append": True, "if_vid": row.vid}]
    assert await body_of(fs, A) == "one\ntwo\nthree\n"


async def test_a_file_made_by_an_append_may_be_rewritten(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    assert await made.open(FREE) is Errno.ENOENT
    assert await made.save(FREE, b"mine\n", "a") is None
    assert made.router.of("write") == [{"content": "mine\n", "append": True, "if_vid": None}]
    assert await made.save(FREE, b"again\n") is None
    assert (await body_of(fs, FREE), kept(made.files)) == ("again\n", [(ErrorKind.not_found, FREE)])


async def test_an_append_to_a_file_made_meanwhile_lands_beside_it(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    handle = await made.writing(FREE, "a")
    await put(fs, FREE, "theirs\n")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.closed(handle) is None
    assert (await body_of(fs, FREE), made.files._made, made.files._seen) == ("theirs\nmine\n", set(), {})


async def test_an_append_to_a_file_that_has_gone_makes_it_again(fs: AsyncVirtualFileSystem) -> None:
    """Guards an append refused for a change by others, which it erases nothing of."""
    await put(fs, A, "one\n")
    made = Provider(fs)
    await made.opened(A)
    handle = await made.writing(A, "a")
    await gone(fs, A)
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.closed(handle) is None
    await gone(fs, A)
    assert await made.save(A, b"more\n", "a") is None
    assert (await body_of(fs, A), made.files.evidence) == ("more\n", [])


@pytest.mark.parametrize("read", [False, True])
async def test_an_append_never_answered_is_not_added_twice(fs: AsyncVirtualFileSystem, read: bool) -> None:
    await put(fs, A, "one\n")
    made = Provider(fs, alter=answering("write", ErrorKind.in_doubt))
    handle = await made.writing(A, "a", access="rw")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is Errno.EIO
    if read:
        assert await made.files.read_at(handle, 0, 9) is Errno.ESTALE
    assert await made.closed(handle) is Errno.ESTALE
    assert await body_of(fs, A) == "one\nmine\n"
    assert kept(made.files)[:2] == [(ErrorKind.in_doubt, A), (ErrorKind.conflict, A)]


async def test_an_append_beside_another_never_answered_is_not_sent_again(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one\n")
    made = Provider(fs, alter=answering("write", ErrorKind.in_doubt, times=9))
    handle = await made.writing(A, "a")
    await added(fs, A, "theirs\n")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is Errno.EIO
    count = made.charge.count
    assert await made.files.write(handle, b"more\n", append=True) is Errno.EIO
    assert await made.closed(handle) is Errno.EIO
    assert (await body_of(fs, A), made.charge.count) == ("one\ntheirs\nmine\n", count)
    assert kept(made.files) == [(ErrorKind.in_doubt, A)]


@pytest.mark.parametrize("mode", ["a", "w"])
async def test_a_new_file_whose_save_was_never_answered_is_removed_from_the_store(
    fs: AsyncVirtualFileSystem, mode: str
) -> None:
    await put(fs, A)
    made = Provider(fs, alter=answering("write", ErrorKind.in_doubt))
    handle = await made.writing(FREE, mode)
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is Errno.EIO
    assert await made.files.remove(FREE) is None
    assert (await body_of(fs, FREE), made.router.verbs["delete"]) == (None, 1)
    assert await made.closed(handle) is None


@pytest.mark.parametrize("way", ["a second sync", "a cut append"])
async def test_a_new_file_in_doubt_and_then_refused_is_still_removed_from_the_store(
    fs: AsyncVirtualFileSystem, way: str
) -> None:
    """Guards a program told that a file is gone which still stands, since a later refusal ended the doubt."""
    await put(fs, A)
    made = Provider(fs, alter=answering("write", ErrorKind.in_doubt))
    handle = await made.writing(FREE, "w" if way == "a second sync" else "a")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is Errno.EIO
    if way == "a cut append":
        assert await made.files.set_size(handle, 0) is None
    assert await made.files.sync(handle) is Errno.ESTALE
    assert await made.files.remove(FREE) is None
    assert (await body_of(fs, FREE), made.router.verbs["delete"]) == (None, 1)


async def test_a_new_file_added_to_beside_another_callers_is_removed_from_the_store(
    fs: AsyncVirtualFileSystem,
) -> None:
    """Guards a removal answered from memory where the bytes stand in a file that another caller made."""
    await put(fs, A)
    made = Provider(fs)
    handle = await made.writing(FREE, "a")
    await put(fs, FREE, "theirs\n")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is None
    assert await made.files.remove(FREE) is None
    assert (await body_of(fs, FREE), made.router.verbs["delete"]) == (None, 1)


class _Losing:
    """A router whose first ``write`` never reaches the store and is never answered."""

    def __init__(self, router: AsyncVirtualFileSystem) -> None:
        self._router = router
        self._lost = False

    def __getattr__(self, verb: str) -> Any:
        return getattr(self._router, verb)

    async def write(self, *, path: str, **asked: Any) -> Rows[Change]:
        if self._lost:
            return await self._router.write(path=path, **asked)
        self._lost = True
        return Rows[Change](ops=("write",), errors=[classified(ErrorKind.in_doubt, Path(path))])


async def test_an_append_that_lands_after_a_doubt_is_in_doubt_no_more(fs: AsyncVirtualFileSystem) -> None:
    """Guards an append refused beside another caller's for a doubt that a landed one has ended."""
    await put(fs, A, "one\n")
    made = Provider(_Losing(fs))
    handle = await made.writing(A, "a")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is Errno.EIO
    assert await made.files.sync(handle) is None
    await added(fs, A, "theirs\n")
    await made.files.write(handle, b"more\n", append=True)
    assert await made.closed(handle) is None
    assert await body_of(fs, A) == "one\nmine\ntheirs\nmore\n"


async def test_an_append_refused_for_more_than_a_change_is_kept(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one\n")
    made = Provider(fs, alter=answering("write", ErrorKind.permission_denied))
    assert await made.save(A, b"mine\n", "a") is Errno.EACCES
    assert (made.router.verbs, kept(made.files)) == ({"stat": 1, "write": 1}, [(ErrorKind.permission_denied, A)])


async def test_a_second_append_refused_by_the_charge_is_its_answer(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one\n")

    def alter(verb: str, _path: str, answer: Any) -> Any:
        if verb == "write":
            made.charge.spent = Errno.EDQUOT
        return answer

    made = Provider(fs, alter=alter)
    handle = await made.writing(A, "a")
    await added(fs, A, "theirs\n")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.closed(handle) is Errno.EDQUOT
    assert (await body_of(fs, A), made.files.evidence) == ("one\ntheirs\n", [])


@pytest.mark.parametrize("way", ["cut to 0", "cut to 3", "a write in the middle", "an open that truncates"])
async def test_an_append_only_body_is_held_to_the_record_before_it_is_made_whole(
    fs: AsyncVirtualFileSystem, way: str
) -> None:
    """Guards a change made between the read and the open, erased by a program that began by adding."""

    async def whole(made: Provider, handle: int) -> Any:
        if way == "an open that truncates":
            return await made.open(A, "w")
        if way == "a write in the middle":
            return await made.files.write(handle, b"x", offset=1)
        return await made.files.set_size(handle, int(way[-1]))

    await put(fs, A, "mine to read")
    made = Provider(fs)
    await made.opened(A)
    await put(fs, A, "theirs")
    handle = await made.writing(A, "a")
    await made.files.write(handle, b"+", append=True)
    assert await whole(made, handle) is Errno.ESTALE
    told, opened = await made.closed(handle), way == "an open that truncates"
    assert (told, kept(made.files)) == ((None, []) if opened else (Errno.ESTALE, [(ErrorKind.changed, A)]))
    assert await body_of(fs, A) == ("theirs+" if opened else "theirs")

    unnamed = Provider(fs, alter=altering("stat", vid=None))
    handle = await unnamed.writing(A, "a", access="rw")
    assert await unnamed.files.read_at(handle, 0, 9) is Errno.ENOTSUP
    assert await whole(unnamed, handle) is Errno.ENOTSUP
    assert unnamed.router.verbs == {"stat": 1}

    alone = Provider(fs)
    handle = await alone.writing(A, "a")
    assert not isinstance(await whole(alone, handle), Errno)
    assert await alone.closed(handle) is None


async def test_a_truncating_open_beside_an_append_needs_the_right_to_overwrite(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/adds/log")
    await granted(fs, adds="add")
    made = Provider(fs, ANN)
    await made.writing("/adds/log", "a")
    assert await made.open("/adds/log", "w") is Errno.EACCES
    await made.writing("/adds/own", "a")
    assert isinstance(await made.open("/adds/own", "w"), tuple)


# ---------------------------------------------------------------------------
# Handles that share a body
# ---------------------------------------------------------------------------


async def test_two_handles_share_one_pending_body(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    first, second = await made.writing(FREE), await made.writing(FREE, "r+")
    assert made.router.verbs == {"stat": 2}
    assert await made.open(FREE, "x") is Errno.EEXIST
    await made.files.write(first, b"abc", offset=0)
    await made.files.write(second, b"B", offset=1)
    assert await made.files.read_at(first, 0, 9) == b"aBc"
    assert await made.closed(first) is None
    assert await body_of(fs, FREE) == "aBc" and FREE in made.files._bodies
    await made.files.write(second, b"C", offset=2)
    assert await made.closed(second) is None
    assert (await body_of(fs, FREE), made.files._bodies) == ("aBC", {})
    assert made.router.verbs == {"stat": 2, "write": 2}


async def test_a_pending_path_is_read_and_stated_from_memory(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    handle, opened = await made.open(FREE, "w")
    await made.files.write(handle, b"abc", offset=0)
    count = made.charge.count
    stat = await made.files.stat_path(FREE)
    reader, seen = await made.open(FREE)
    assert isinstance(stat, Stat) and (stat.size, stat) == (3, seen)
    assert stat.mtime_ns >= opened.mtime_ns > 0
    assert await made.files.read_at(reader, 1, 9) == b"bc"
    assert await made.open(FREE, folder_only=True) is Errno.ENOTDIR
    assert await made.files.write(reader, b"x", offset=0) is Errno.EBADF
    assert await made.files.sync(reader) is None
    assert made.files.close(reader) is None
    assert (made.charge.count, await body_of(fs, FREE)) == (count, None)


async def test_a_reader_joins_the_body_at_the_first_change(fs: AsyncVirtualFileSystem) -> None:
    row = await put(fs, A, "abc")
    made = Provider(fs)
    before = await made.opened(A)
    handle = await made.writing(A, "r+")
    unchanged = await made.opened(A)
    assert made.router.verbs == {"stat": 1, "read": 2}
    await made.files.write(handle, b"B", offset=1)
    after = await made.opened(A)
    for reader in (before, unchanged, after):
        assert await made.files.read_at(reader, 0, 9) == b"aBc"
    assert made.files._bodies[A].shown and made.files._seen == {A: row.vid}
    await put(fs, A, "theirs")
    assert await made.closed(handle) is Errno.ESTALE
    assert await made.files.read_at(before, 0, 9) == b"aBc"
    assert made.files._held_bytes == 3
    for reader in (before, unchanged, after):
        assert await made.closed(reader) is None
    assert (made.files._held_bytes, await body_of(fs, A)) == (0, "theirs")


async def test_a_reader_sees_a_file_cut(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "abc")
    made = Provider(fs)
    reader = await made.opened(A)
    handle = await made.writing(A)
    assert await made.files.read_at(reader, 0, 9) == b""
    assert made.files.stat_handle(reader) == made.files.stat_handle(handle)


async def test_a_reader_of_another_version_keeps_its_own(fs: AsyncVirtualFileSystem) -> None:
    """Guards one handle that gives the start of one body and the end of another."""
    await put(fs, A, "x" * (WINDOW_BYTES + 5))
    made = Provider(fs)
    reader = await made.opened(A)
    await put(fs, A, "theirs")
    handle = await made.writing(A, "a")
    await made.files.write(handle, b"+", append=True)
    assert await made.files.read_at(reader, 0, 2) == b"xx"
    assert await made.files.read_at(reader, WINDOW_BYTES, 2) is Errno.ESTALE


# ---------------------------------------------------------------------------
# What bodies may hold, and a body that is not saved
# ---------------------------------------------------------------------------


async def test_hold_bytes_answers_efbig(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "x" * 60)
    made = Provider(fs, hold_bytes=100)
    first = await made.writing(FREE)
    assert await made.files.write(first, b"y" * 40, offset=0) == 40
    old = await made.writing(A, "r+")
    assert await made.files.write(old, b"z", offset=60) is Errno.EFBIG
    assert await made.files.read_at(first, 0, 99) == b"y" * 40
    assert await made.files.read_at(old, 59, 9) == b"x"
    assert made.files._held_bytes == 100
    # A removed body counts still, and so does one whose last writer has closed while a reader reads it.
    assert await made.files.remove(FREE) is None
    reader = await made.opened(A)
    assert await made.files.read_at(reader, 0, 1) == b"x"
    assert made.files.close(old, commit=False) is None
    second = await made.writing(B)
    assert await made.files.write(second, b"y", offset=0) == 1
    assert await made.files.set_size(second, 61) is Errno.EFBIG
    assert await made.files.set_size(second, 0) is None
    assert await made.files.write(second, b"y", offset=10 << 30) is Errno.EFBIG
    assert made.files._held_bytes == 40
    assert await made.closed(first) is None
    assert await made.files.set_size(second, 0) is None
    assert await made.files.write(second, b"y" * 100, offset=0) == 100


async def test_a_joined_readers_body_counts_until_it_closes(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "x" * 60)
    made = Provider(fs, hold_bytes=100)
    reader, handle = await made.opened(A), await made.writing(A, "r+")
    assert await made.files.write(handle, b"y", offset=0) == 1
    assert await made.closed(handle) is None
    assert (made.files._held_bytes, made.files._bodies) == (60, {})
    other = await made.writing(B)
    assert await made.files.write(other, b"y" * 41, offset=0) is Errno.EFBIG
    assert made.files.close(reader) is None
    assert await made.files.set_size(other, 0) is None
    assert await made.files.write(other, b"y" * 41, offset=0) == 41


async def test_a_fetch_past_hold_bytes_answers_efbig(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "x" * 60)
    made = Provider(fs, hold_bytes=50)
    handle = await made.writing(A, "r+")
    assert await made.files.write(handle, b"y", offset=0) is Errno.EFBIG
    assert made.router.verbs == {"stat": 1}
    adding = await made.writing(FREE, "a")
    assert await made.files.write(adding, b"y" * 26, append=True) is Errno.EFBIG
    await put(fs, B, "x" * 40)
    grown = Provider(fs, hold_bytes=50)
    handle = await grown.writing(B, "a", access="rw")
    await grown.files.write(handle, b"y", append=True)
    await put(fs, B, "x" * 60)
    assert await grown.files.read_at(handle, 0, 9) is Errno.EFBIG
    assert (await grown.closed(handle), await body_of(fs, B)) == (None, "x" * 60 + "y")


@pytest.mark.parametrize("way", ["a write", "a new size"])
async def test_the_added_bytes_of_a_body_made_whole_are_counted_once(fs: AsyncVirtualFileSystem, way: str) -> None:
    """Guards a change that fits refused for its size, since what was added is held twice until then."""
    await put(fs, A, "abcde")
    made = Provider(fs, hold_bytes=20)
    handle = await made.writing(A, "a", access="rw")
    await made.files.write(handle, b"fghij", append=True)
    assert await made.files.read_at(handle, 0, 20) == b"abcdefghij"
    if way == "a write":
        assert await made.files.write(handle, b"z" * 8, offset=8) == 8
    else:
        assert await made.files.set_size(handle, 16) is None
    assert await made.closed(handle) is None
    assert await body_of(fs, A) == ("abcdefgh" + "z" * 8 if way == "a write" else b"abcdefghij" + b"\0" * 6)


@pytest.mark.parametrize("kind", ["efbig", "estale"])
async def test_a_body_with_a_refused_write_is_never_saved(fs: AsyncVirtualFileSystem, kind: str) -> None:
    """Guards half a file saved over a good one by a program that checks no write."""
    await put(fs, A, "good bytes")
    made = Provider(fs, hold_bytes=20)
    files, errno = made.files, Errno.EFBIG if kind == "efbig" else Errno.ESTALE
    if kind == "efbig":
        handle = await made.writing(A)
        assert await files.write(handle, b"half", offset=0) == 4
        assert await files.write(handle, b"x" * 20, offset=4) is errno
    else:
        handle = await made.writing(A, "r+")
        await gone(fs, A)
        await put(fs, A, "good bytes")
        assert await files.write(handle, b"half", offset=0) is errno
    assert await files.write(handle, b"y", offset=4) is errno
    assert await files.set_size(handle, 2) is errno
    assert files.evidence == []
    assert await files.sync(handle) is errno
    assert await made.closed(handle) is errno
    assert "write" not in made.router.verbs and await body_of(fs, A) == "good bytes"
    [fact] = files.evidence
    assert (str(fact.path), fact.severity, "was not saved" in fact.message) == (A, Severity.warning, True)
    if kind == "efbig":
        assert (fact.kind, fact.data) == (ErrorKind.budget_exhausted, {"budget": "hold_bytes", "limit": 20})
    else:
        assert fact.kind == ErrorKind.changed


@pytest.mark.parametrize("again", ["a cut", "an open"])
async def test_a_body_begun_again_is_saved(fs: AsyncVirtualFileSystem, again: str) -> None:
    await put(fs, A, "good bytes")
    made = Provider(fs, hold_bytes=20)
    handle = await made.writing(A)
    assert await made.files.write(handle, b"x" * 21, offset=0) is Errno.EFBIG
    if again == "a cut":
        assert await made.files.set_size(handle, 0) is None
    else:
        await made.writing(A)
    assert await made.files.write(handle, b"short", offset=0) == 5
    assert await made.closed(handle) is None
    assert (await body_of(fs, A), made.files.evidence) == ("short", [])


async def test_the_first_refused_write_is_the_answer_of_the_close(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "good bytes")
    made = Provider(fs, hold_bytes=20)
    handle = await made.writing(A, "r+")
    assert await made.files.write(handle, b"x" * 21, offset=0) is Errno.EFBIG
    await put(fs, A, "theirs")
    await made.opened(A)
    assert await made.files.set_size(handle, 0) is Errno.ESTALE
    assert await made.closed(handle) is Errno.EFBIG
    assert (await body_of(fs, A), kept(made.files)) == ("theirs", [(ErrorKind.budget_exhausted, A)])


async def test_a_body_begun_again_and_refused_again_is_named_again(fs: AsyncVirtualFileSystem) -> None:
    """Guards a second reason a file was not saved, hidden by the first, which a cut had cleared."""
    await put(fs, A)
    made = Provider(fs, hold_bytes=20, alter=answering("write", ErrorKind.in_doubt))
    handle = await made.writing(FREE, "a")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is Errno.EIO
    assert await made.files.set_size(handle, 0) is None
    assert await made.files.write(handle, b"x" * 21, offset=0) is Errno.EFBIG
    assert await made.closed(handle) is Errno.EFBIG
    assert kept(made.files) == [(ErrorKind.in_doubt, FREE), (ErrorKind.budget_exhausted, FREE)]


async def test_a_write_refused_by_the_charge_is_not_saved_and_says_nothing(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "abc")
    made = Provider(fs)
    handle = await made.writing(A, "r+")
    made.charge.spent = Errno.EDQUOT
    assert await made.files.write(handle, b"x", offset=0) is Errno.EDQUOT
    made.charge.spent = None
    assert await made.closed(handle) is Errno.EDQUOT
    assert (made.files.evidence, await body_of(fs, A)) == ([], "abc")


async def test_a_refused_charge_answers_each_change_and_calls_no_verb(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    await put(fs, B)
    made = Provider(fs)
    whole, adding, reading = await made.writing(A), await made.writing(B, "a"), await made.writing(B, "r+")
    removing = Provider(fs, alter=lambda verb, _path, answer: _spent_after(removing, "stat", verb, answer))
    assert await removing.files.remove(A) is Errno.EDQUOT
    copying = Provider(fs)
    assert await copying.save("/work/.tmp", b"x") is None
    await copying.opened(B)
    copying.charge.spent = Errno.EDQUOT
    assert await copying.files.rename("/work/.tmp", B) is Errno.EDQUOT
    made.router.asked.clear()
    made.charge.spent = Errno.EDQUOT
    assert await made.files.read_at(reading, 0, 1) is Errno.EDQUOT
    await made.files.write(adding, b"x", append=True)
    for answer in (
        await made.open("/work/c", "w"),
        await made.files.sync(whole),
        await made.files.sync(adding),
        await made.files.mkdir("/work/d"),
        await made.files.remove("/work/c"),
        await made.files.rmdir("/work"),
        await made.files.rename("/work/c", "/work/d"),
        await made.files.set_times({"path": "work/c", "handle": None}),
    ):
        assert answer is Errno.EDQUOT
    assert (made.router.asked, made.files.evidence) == ([], [])


def _spent_after(made: Provider, met: str, verb: str, answer: Any) -> Any:
    """*answer*, with the run's count of verb calls met once *verb* is *met*."""
    if verb == met:
        made.charge.spent = Errno.EDQUOT
    return answer


async def test_a_refused_save_is_named_after_a_hundred_refused_reads(fs: AsyncVirtualFileSystem) -> None:
    """Guards the one sign of a lost save, for a program that exits 0, hidden by the files it could not read."""
    await put(fs, A)
    made = Provider(fs)
    handle = await made.writing(A)
    for index in range(LINE_FACTS + 1):
        assert await made.open(f"/work/{index}") is Errno.ENOENT
    await put(fs, A, "theirs")
    assert await made.closed(handle) is Errno.ESTALE
    assert kept(made.files)[0] == (ErrorKind.conflict, A)
    assert len(made.files.evidence) == LINE_FACTS + 2


# ---------------------------------------------------------------------------
# Folders, removals and renames
# ---------------------------------------------------------------------------


async def test_mkdir_is_one_mkdir(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    for path, answer in (("/work/d", None), ("/work/d", Errno.EEXIST), (A, Errno.EEXIST), ("/no/d", Errno.ENOENT)):
        assert await made.files.mkdir(path) is answer, path
    assert made.router.of("mkdir") == [{"parents": False, "exist_ok": False}] * 4
    assert (made.router.verbs, made.charge.count, made.files._seen) == ({"mkdir": 4}, 4, {})
    assert kept(made.files) == [(ErrorKind.exists, "/work/d"), (ErrorKind.exists, A), (ErrorKind.not_found, "/no")]


async def test_remove_and_rmdir_read_the_kind(fs: AsyncVirtualFileSystem) -> None:
    row = await put(fs, A)
    made = Provider(fs)
    assert await made.files.remove("/work") is Errno.EISDIR
    assert await made.files.rmdir(A) is Errno.ENOTDIR
    assert await made.files.rmdir("/work") is Errno.ENOTEMPTY
    assert await made.files.remove(FREE) is Errno.ENOENT
    assert await made.files.rmdir(FREE) is Errno.ENOENT
    assert made.router.asked[0] == ("stat", "/work", {"columns": KIND_COLUMNS, "authority": SYSTEM})
    assert made.router.of("delete") == [{"cascade": False, "if_vid": None}]
    made.router.asked.clear()
    assert await made.files.remove(A) is None
    assert (made.router.of("delete"), made.files._seen) == ([{"cascade": False, "if_vid": row.vid}], {A: ABSENT})
    assert await body_of(fs, A) is None


async def test_a_folder_the_run_filled_and_emptied_is_removed(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    assert await made.files.mkdir("/work/d") is None
    for name in ("one", "two"):
        assert await made.save(f"/work/d/{name}", b"x") is None
    for name in ("one", "two"):
        assert await made.files.remove(f"/work/d/{name}") is None
    assert await made.files.rmdir("/work/d") is None
    assert (made.files._made, made.files.evidence) == (set(), [])


@pytest.mark.parametrize("change", ["before the stat", "after the stat"])
async def test_a_removal_of_a_changed_file_is_estale(fs: AsyncVirtualFileSystem, change: str) -> None:
    await put(fs, A)

    async def alter(verb: str, _path: str, answer: Any) -> Any:
        if verb == "stat" and change == "after the stat":
            await put(fs, A, "theirs")
        return answer

    made = Provider(fs, alter=alter)
    if change == "before the stat":
        await made.opened(A)
        await put(fs, A, "theirs")
    assert await made.files.remove(A) is Errno.ESTALE
    assert await body_of(fs, A) == "theirs"


async def test_remove_of_an_open_file_detaches_its_body(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "abc")
    made = Provider(fs)
    adding = await made.writing(B, "a")
    assert await made.files.remove(B) is None
    assert await made.files.write(adding, b"x", offset=0) == 1
    assert await made.closed(adding) is None
    new, stored, second = await made.writing(FREE), await made.writing(A), await made.writing(A, "r+")
    made.router.asked.clear()
    assert await made.files.remove(FREE) is None
    assert made.router.asked == []
    assert await made.files.remove(A) is None
    assert made.router.verbs == {"stat": 1, "delete": 1}
    for handle in (new, stored):
        assert await made.files.write(handle, b"on", offset=0) == 2
        assert await made.files.set_size(handle, 0) is None
        assert await made.files.write(handle, b"and", offset=0) == 3
        assert await made.files.read_at(handle, 0, 9) == b"and"
        assert await made.closed(handle) is None
    assert await made.closed(second) is None
    assert (await body_of(fs, FREE), await body_of(fs, A), made.files._held_bytes) == (None, None, 0)
    assert "write" not in made.router.verbs


async def test_the_close_of_a_removed_file_leaves_the_one_that_took_its_name(fs: AsyncVirtualFileSystem) -> None:
    """Guards a new file lost in silence, let go by the close of the removed one whose name it took."""
    await put(fs, A)
    made = Provider(fs)
    first = await made.writing(FREE)
    await made.files.write(first, b"old", offset=0)
    assert await made.files.remove(FREE) is None
    second = await made.writing(FREE)
    await made.files.write(second, b"new", offset=0)
    assert (await made.closed(first), await made.closed(second)) == (None, None)
    assert await body_of(fs, FREE) == "new"


async def test_a_removed_file_that_was_added_to_may_be_cut(fs: AsyncVirtualFileSystem) -> None:
    """Guards a handle held to a version of a file that the run itself removed."""
    await put(fs, A)
    made = Provider(fs)
    handle = await made.writing(FREE, "a")
    await made.files.write(handle, b"mine\n", append=True)
    assert await made.files.sync(handle) is None
    assert await made.files.remove(FREE) is None
    assert await made.files.set_size(handle, 2) is None
    assert await made.files.read_at(handle, 0, 9) == b"mi"
    assert (await made.closed(handle), await body_of(fs, FREE)) == (None, None)


async def test_a_removed_file_is_never_read_as_the_one_that_took_its_name(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "abc")
    made = Provider(fs)
    handle = await made.writing(A, "r+")
    assert await made.files.remove(A) is None
    await put(fs, A, "another file")
    assert await made.files.read_at(handle, 0, 9) is Errno.ESTALE
    assert made.files._seen == {A: ABSENT}


@pytest.mark.parametrize(
    ("mine", "there", "verbs"),
    [
        (False, "unread", ["move"]),
        (False, "read", ["move"]),
        (False, "absent", ["move"]),
        (True, "read", ["copy", "delete"]),
        (True, "absent", ["move"]),
        (True, "unread", ["move", "copy", "delete"]),
        (True, "nothing", ["move"]),
    ],
)
async def test_rename_makes_the_calls_of_its_table(
    fs: AsyncVirtualFileSystem, mine: bool, there: str, verbs: list[str]
) -> None:
    await put(fs, "/work/seed")
    made = Provider(fs)
    if mine:
        assert await made.save(A, b"new") is None
    else:
        await put(fs, A, "new")
        await made.opened(A)
    source = made.files._seen[A]
    dest = (await put(fs, B, "old")).vid if there in ("read", "unread") else None
    if there in ("read", "absent"):
        await made.open(B)
    made.router.asked.clear()

    assert await made.files.rename(A, B) is None

    replace, held = not mine and there != "absent", dest if there == "read" else None
    asked = [
        ("move", {"dest": B, "replace": replace, "if_vid": source, "if_dest_vid": held}),
        ("copy", {"dest": B, "replace": True, "if_vid": source, "if_dest_vid": held}),
        ("delete", {"cascade": False, "if_vid": source}),
    ]
    assert [(verb, made.router.of(verb)[0]) for verb, _, _ in made.router.asked] == [
        call for call in asked if call[0] in verbs
    ]
    assert (await body_of(fs, A), await body_of(fs, B)) == (None, "new")
    assert kept(made.files) == [(ErrorKind.not_found, B)] * (there == "absent")
    assert made.files._seen == {A: ABSENT, B: await vid_of(fs, B)}
    assert made.files._made == ({B} if mine and verbs == ["move"] else set())


async def test_a_callers_file_moved_over_one_the_run_made_is_not_the_runs(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "theirs")
    made = Provider(fs)
    assert await made.save(B, b"mine") is None
    assert await made.files.rename(A, B) is None
    assert made.files._made == set()
    made.router.asked.clear()
    assert await made.files.rename(B, "/work/c") is None
    assert made.router.verbs == {"move": 1}


@pytest.mark.parametrize("rung", ["read_write", "contribute"])
async def test_a_save_by_rename_keeps_the_files_entry(fs: AsyncVirtualFileSystem, rung: str) -> None:
    """Guards an edit in place that loses the file's history, its owner or its executable bit."""
    wrote = await fs.write(path=A, content="one", parents=True, executable=True, authority=BOB)
    assert wrote.success

    async def facts() -> dict[str, Any]:
        storage = fs.mounts()[0].storage
        assert isinstance(storage, InMemoryStorage)
        entry = storage._host.tables.entry
        columns = select(entry.c.owner_id, entry.c.executable, entry.c.version).where(entry.c.path == A)
        async with storage._host.session_factory() as session:
            return dict((await session.execute(columns)).mappings().one())

    before = await facts()
    await granted(fs, work=rung)
    made = Provider(fs, ANN)
    assert await made.save("/work/.tmp", b"two") is None
    assert await made.files.rename("/work/.tmp", A) is None
    assert before["owner_id"] == "bob"
    assert await facts() == {**before, "executable": True, "version": 2}
    assert len((await fs.versions(A, authority=SYSTEM)).rows) == 2
    trash = await fs.ls("/trash", authority=SYSTEM)
    assert [str(row.path) for row in trash.rows if row.kind == "file"] == ["/trash/work/.tmp"]
    assert (await body_of(fs, A), made.files.evidence) == ("two", [])


async def test_a_save_by_rename_over_a_changed_file_is_estale(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one")
    made = Provider(fs)
    await made.opened(A)
    assert await made.save("/work/.tmp", b"two") is None
    await put(fs, A, "theirs")
    assert await made.files.rename("/work/.tmp", A) is Errno.ESTALE
    assert (await body_of(fs, A), await body_of(fs, "/work/.tmp")) == ("theirs", "two")
    assert kept(made.files) == [(ErrorKind.conflict, A)]


@pytest.mark.parametrize("new", [B, "/work/c"])
async def test_a_rename_commits_a_pending_source_first(fs: AsyncVirtualFileSystem, new: str) -> None:
    await put(fs, B, "old")
    made = Provider(fs)
    handle = await made.writing(A)
    await made.files.write(handle, b"one", offset=0)
    assert await made.files.rename(A, new) is None
    assert (await body_of(fs, A), await body_of(fs, new)) == (None, "one")
    await made.files.write(handle, b" two", offset=3)
    assert await made.closed(handle) is None
    assert (await body_of(fs, A), await body_of(fs, new)) == (None, "one two")
    handle = await made.writing(A)
    await put(fs, A, "theirs")
    made.router.asked.clear()
    assert await made.files.rename(A, "/work/d") is Errno.ESTALE
    assert made.router.verbs == {"write": 1}


async def test_a_file_renamed_over_an_open_one_detaches_its_body(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "new")
    await put(fs, B, "old")
    made = Provider(fs)
    handle = await made.writing(B)
    await made.files.write(handle, b"lost", offset=0)
    assert await made.files.rename(A, B) is None
    assert await made.closed(handle) is None
    assert await body_of(fs, B) == "new"


async def test_a_rename_of_a_directory_carries_its_pending_bodies(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/d/read.txt")
    made = Provider(fs)
    await made.opened("/work/d/read.txt")
    assert await made.save("/work/d/made", b"x") is None
    handle = await made.writing("/work/d/open")
    await made.files.write(handle, b"before", offset=0)
    for name in ("open", "none"):
        assert await made.open(f"/work/e/{name}") is Errno.ENOENT
    seen = dict(made.files._seen)
    assert await made.files.rename("/work/d", "/work/e") is None
    assert made.files._seen == {
        "/work/e/read.txt": seen["/work/d/read.txt"],
        "/work/e/made": seen["/work/d/made"],
    }
    assert (made.files._made, made.files._folders) == ({"/work/e/made"}, set())
    assert set(made.files._bodies) == {"/work/e/open"}
    await made.files.write(handle, b" and after", offset=6)
    assert await made.closed(handle) is None
    assert await body_of(fs, "/work/e/open") == "before and after"
    for name in ("none", "made"):
        assert await made.save(f"/work/e/{name}", b"new") is None


async def test_a_delete_refused_after_the_copy_landed_leaves_the_rename_done(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one")
    refused = Provider(fs, alter=answering("delete", ErrorKind.permission_denied))
    spent = Provider(fs, alter=lambda verb, _path, answer: _spent_after(spent, "copy", verb, answer))
    for made, temporary in ((refused, "/work/.one"), (spent, "/work/.two")):
        assert await made.save(temporary, b"two") is None
        vid = made.files._seen[temporary]
        assert await made.files.rename(temporary, A) is None
        assert (await body_of(fs, A), made.files._seen[temporary], made.files._made) == ("two", vid, set())
    assert kept(refused.files) == [(ErrorKind.permission_denied, "/work/.one")]
    assert (spent.files.evidence, "delete" in spent.router.verbs) == ([], False)


async def test_a_copy_that_makes_the_file_is_the_runs(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A, "one")

    async def alter(verb: str, _path: str, answer: Any) -> Any:
        if verb == "move":
            await gone(fs, A)
        return answer

    made = Provider(fs, alter=alter)
    assert await made.save("/work/.tmp", b"two") is None
    assert await made.files.rename("/work/.tmp", A) is None
    assert made.files._made == {A}


async def test_other_answers_of_a_rename(fs: AsyncVirtualFileSystem) -> None:
    for path in (A, B, "/work/d/x"):
        await put(fs, path, path)
    await fs.add_mount(InMemoryStorage(), "/other", authority=SYSTEM)
    await granted(fs, work="read_write", other="read_write")
    made = Provider(fs, ANN)
    assert await made.save("/work/mine", b"m") is None
    for old, new, errno in (
        (A, "/work/d", Errno.EEXIST),
        ("/work/mine", "/work/d", Errno.EEXIST),
        ("/work/d", A, Errno.EEXIST),
        (A, "/other/a", Errno.EXDEV),
        (A, "/no/a", Errno.ENOENT),
        ("/work/mine", "/no/a", Errno.ENOENT),
        (FREE, "/work/c", Errno.ENOENT),
        (A, A, None),
        (FREE, FREE, Errno.ENOENT),
    ):
        assert await made.files.rename(old, new) is errno, (old, new)
    assert made.router.verbs["move"] == 7
    assert (await body_of(fs, A), [asked["dest"] for asked in made.router.of("copy")]) == (A, ["/work/d"])
    assert await made.open(FREE) is Errno.ENOENT
    await put(fs, FREE, "theirs")
    for old in (A, "/work/mine"):
        assert await made.files.rename(old, FREE) is Errno.ESTALE
    for path in (A, B):
        await made.opened(path)
    await gone(fs, B)
    for old in (A, "/work/mine"):
        assert await made.files.rename(old, B) is Errno.ESTALE
    await gone(fs, A)
    assert await made.files.rename(A, "/work/c") is Errno.ESTALE


async def test_a_rename_onto_a_hidden_file_is_eacces(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/hidden", "hidden")
    await put(fs, A)
    assert (await fs.set_posture("/work", "read_write", authority=SYSTEM)).success
    assert (await fs.set_posture("/work/hidden", "none", authority=SYSTEM)).success
    hidden = Provider(fs, ANN)
    assert await hidden.save("/work/mine", b"m") is None
    answers = [await hidden.files.rename(old, "/work/hidden") for old in (A, "/work/mine")]
    assert (answers, await body_of(fs, "/work/hidden")) == ([Errno.EACCES] * 2, "hidden")


async def test_set_times_succeeds_and_changes_nothing(fs: AsyncVirtualFileSystem) -> None:
    row = await put(fs, A)
    await put(fs, "/hidden/a")
    await granted(fs, work="read")
    made = Provider(fs, ANN)
    times = {"atim": (0, 0), "mtim": (0, 0), "follow_symlinks": True}
    assert await made.files.set_times({"path": None, "handle": 1, **times}) is None
    assert made.router.asked == []
    assert await made.files.set_times({"path": "work/a.txt", "handle": None, **times}) is None
    assert made.router.verbs == {"stat": 1}
    assert await made.files.set_times({"path": "hidden/a", "handle": None, **times}) is Errno.ENOENT
    assert (await fs.stat(A, authority=SYSTEM)).one().updated_at == row.updated_at


async def test_text_and_bytes(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/seed")
    made = Provider(fs)
    for name, body, argument, stored in (
        ("text", "héllo\r\n".encode(), "content", "héllo\r\n"),
        ("nul", b"a\0b", "data", b"a\0b"),
        ("other", b"\xff\xfe", "data", b"\xff\xfe"),
    ):
        path = f"/work/{name}"
        assert await made.save(path, body) is None
        assert set(made.router.of("write")[-1]) == {argument, "if_vid"}
        assert await body_of(fs, path) == stored
        assert await made.files.read_at(await made.opened(path), 0, 99) == body


async def test_no_change_carries_a_request_key_and_edit_is_never_called(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs)
    assert await made.save(A, b"x") is None
    assert await made.save(A, b"x", "a") is None
    assert await made.save(FREE, b"x") is None
    assert await made.files.mkdir("/work/d") is None
    assert await made.files.rename(FREE, A) is None
    assert await made.files.rename(A, B) is None
    assert await made.files.remove(B) is None
    assert await made.files.rmdir("/work/d") is None
    changes = [(verb, asked) for verb, _, asked in made.router.asked if verb not in ("read", "stat", "ls")]
    assert {verb for verb, _ in changes} == {"write", "mkdir", "copy", "move", "delete"}
    assert not any({"request_key", "executable"} & set(asked) for _, asked in changes)


# ---------------------------------------------------------------------------
# The errno of a change
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "errno"),
    [
        (ErrorKind.exists, Errno.ESTALE),
        (ErrorKind.not_found, Errno.ESTALE),
        (ErrorKind.changed, Errno.ESTALE),
        (ErrorKind.read_only, Errno.EROFS),
        (ErrorKind.busy, Errno.EBUSY),
        (ErrorKind.permission_denied, Errno.EACCES),
        (ErrorKind.in_doubt, Errno.EIO),
    ],
)
async def test_a_refused_save_answers_its_errno_and_is_kept(
    fs: AsyncVirtualFileSystem, kind: ErrorKind, errno: Errno
) -> None:
    await put(fs, A)
    made = Provider(fs, alter=answering("write", kind))
    handle = await made.writing(A)
    guard = made.files._bodies[A].guard
    assert await made.files.sync(handle) is errno
    assert (made.files._bodies[A].guard, made.files._seen) == (guard, {})
    assert kept(made.files) == [(kind, A)]


async def test_a_save_never_answered_that_landed_is_refused_the_second_time(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, A)
    made = Provider(fs, alter=answering("write", ErrorKind.in_doubt))
    handle = await made.writing(FREE)
    await made.files.write(handle, b"mine", offset=0)
    assert await made.files.sync(handle) is Errno.EIO
    assert await made.closed(handle) is Errno.ESTALE
    assert await body_of(fs, FREE) == "mine"


# ---------------------------------------------------------------------------
# As whom, and through a session
# ---------------------------------------------------------------------------


async def _logged(fs: AsyncVirtualFileSystem, table: Table) -> list[dict[str, Any]]:
    """The rows of one of the kernel's own tables, once all that waits is written."""
    await fs._kernel_store.drain()

    async def ask(transaction: Any) -> list[dict[str, Any]]:
        return [dict(row) for row in (await transaction.execute(select(table))).mappings().all()]

    return await fs._kernel_store.query(ask)


async def test_each_change_is_a_step_and_a_row_beneath_the_exec(fs: AsyncVirtualFileSystem) -> None:
    """Guards a change no policy is asked about, or one the call log cannot place."""
    await put(fs, A)
    parent: list[str] = []
    steps: list[tuple[str, bool]] = []

    @policy
    async def seen(step: Step) -> Decision:
        call = current_call()
        steps.append((step.verb, bool(call and [call.parent_call_id] == parent)))
        return Decision.allow()

    @tool
    async def change(ctx: AsyncToolContext) -> str:
        """Make, save, rename and remove as a program does."""
        call = current_call()
        assert call is not None
        parent.append(call.call_id)
        steps.clear()
        made = Provider(fs, ANN)
        assert await made.files.mkdir("/work/d") is None
        assert await made.save("/work/d/a", b"x") is None
        assert await made.files.rename("/work/d/a", A) is None
        assert await made.files.remove(A) is None
        assert made.charge.count == len(made.router.asked) == 9
        return "done"

    fs.add_policy(seen)
    fs.add_tool(change)
    ran = await fs.exec("/bin/change", authority=ANN)
    assert (ran.exit_code, ran.stdout.strip()) == (0, "done")
    verbs = ["mkdir", "stat", "stat", "write", "move", "copy", "delete", "stat", "delete"]
    assert steps == [(verb, True) for verb in verbs]
    rows = [row for row in await _logged(fs, fs._kernel_store.tables.calls) if row["parent_call_id"] == parent[0]]
    assert Counter(row["verb"] for row in rows) == Counter(verbs)


def _through(fs: AsyncVirtualFileSystem, session: AsyncSession) -> Provider:
    """The provider of one run called through *session*, as ``exec`` makes it."""
    guard: ProgramRouter = fs._guarded(session._ref, write_guard=session.write_guard, turn_number=NO_TURN)
    past: ProgramRouter = fs
    return Provider(guard, session.authority, windows=Recorded(past))


async def test_through_a_session_the_record_and_the_stamp_both_hold(fs: AsyncVirtualFileSystem) -> None:
    session = await fs.session("s1", principal="ann")

    await put(fs, A, "one")
    await session.read(A)
    await put(fs, A, "theirs")
    assert await _through(fs, session).save(A, b"blind") is Errno.ESTALE

    made = _through(fs, session)
    await made.opened(A)
    await put(fs, A, "theirs again")
    await session.read(A)
    assert await made.save(A, b"mine") is Errno.ESTALE

    await gone(fs, A)
    assert await _through(fs, session).save(A, b"blind") is Errno.ESTALE
    assert await body_of(fs, A) is None

    await put(fs, B, "one")
    unheld = _through(fs, await fs.session("s2", principal="ann", write_guard=False))
    handle = await unheld.writing(B)
    await put(fs, B, "theirs")
    assert await unheld.closed(handle) is Errno.ESTALE
    assert await body_of(fs, B) == "theirs"


@pytest.mark.parametrize("read", [True, False])
async def test_an_edit_in_place_through_a_session_of_a_file_changed_since_it_was_read(
    fs: AsyncVirtualFileSystem, read: bool
) -> None:
    session = await fs.session("s1", principal="ann")
    await put(fs, A, "one")
    await session.read(A)
    await put(fs, A, "two")
    made = _through(fs, session)
    handle = await made.writing(A, "r+")
    if read:
        assert await made.files.read_at(handle, 0, 9) == b"two"
    assert await made.files.write(handle, b"T", offset=0) == 1
    assert await made.closed(handle) is (None if read else Errno.ESTALE)
    assert await body_of(fs, A) == ("Two" if read else "two")
    assert made.router.verbs.get("read", 0) == int(read)
    assert [fact.kind for fact in made.files.evidence] == ([] if read else [ErrorKind.changed])


async def test_a_later_window_of_a_writing_handle_leaves_no_stamp(fs: AsyncVirtualFileSystem) -> None:
    """Guards a stamp of a version the program was refused, which lets its session overwrite that version."""
    session = await fs.session("s1", principal="ann")
    first = await put(fs, A, "x" * (WINDOW_BYTES + 5))
    made = _through(fs, session)
    handle = await made.writing(A, "r+")
    assert await made.files.read_at(handle, 0, 1) == b"x"
    await put(fs, A, "z" * (WINDOW_BYTES + 5))
    assert await made.files.read_at(handle, WINDOW_BYTES, 1) is Errno.ESTALE
    stamps = await _logged(fs, fs._kernel_store.tables.stamps)
    assert [(row["path"], row["vid"]) for row in stamps] == [(A, first.vid)]
    wrote = await session.write(path=A, content="mine")
    assert [fact.kind for fact in wrote.failures] == [ErrorKind.changed]


@pytest.mark.parametrize("rival", [False, True])
async def test_a_rewind_puts_back_what_a_program_changed(fs: AsyncVirtualFileSystem, rival: bool) -> None:
    before = {A: "one", B: "two", "/work/gone": "three", "/work/log": "four\n"}
    for path, text in before.items():
        await put(fs, path, text)
    session = await fs.session("s1", principal="ann")

    @tool
    async def change(ctx: AsyncToolContext) -> str:
        """Change files in each way a program can."""
        made = Provider(session._guard(), ANN, windows=Recorded(fs))
        assert await made.save(A, b"cut") is None
        assert await made.files.mkdir("/work/d") is None
        assert await made.save("/work/d/new", b"new") is None
        assert await made.save("/work/.tmp", b"renamed") is None
        assert await made.files.rename("/work/.tmp", B) is None
        assert await made.files.remove("/work/gone") is None
        assert await made.save("/work/log", b"five\n", "a") is None
        return "done"

    fs.add_tool(change)
    await session.start_turn("t1")
    await session.start_turn("t2")
    assert (await session.exec("/bin/change")).stdout.strip() == "done"
    after = {A: "cut", B: "renamed", "/work/gone": None, "/work/log": "four\nfive\n"}
    assert {path: await body_of(fs, path) for path in before} == after
    if rival:
        await put(fs, B, "theirs")
        with pytest.raises(VFSError):
            await session.rewind(before_turn="t2", files=True)
        assert (await body_of(fs, A), await body_of(fs, B)) == ("cut", "theirs")
        return
    await session.rewind(before_turn="t2", files=True)
    assert {path: await body_of(fs, path) for path in before} == before
    for path in ("/work/d", "/work/.tmp"):
        assert not (await fs.stat(path, authority=SYSTEM)).success
