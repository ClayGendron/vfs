"""A line run through a session is one of the session's calls: what it shows is remembered, what it changes held.

Every count is of stamps stored and of warnings kept, and none reads a clock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.session import AsyncSession

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
SED = "sed -i s/first/mine/ /a.md"


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(), log=False)
    written = await kernel.write(path="/a.md", content="first\n", authority=SYSTEM)
    assert written.success
    yield kernel
    await kernel.close()


@pytest.fixture
async def session(fs: AsyncVirtualFileSystem) -> AsyncSession:
    return await fs.session("thread-7", principal="ann")


async def rival(fs: AsyncVirtualFileSystem, content: str = "theirs, first\n") -> None:
    assert (await fs.write(path="/a.md", content=content, authority=SYSTEM)).success


async def body(fs: AsyncVirtualFileSystem, path: str = "/a.md") -> str | None:
    read = await fs.read(path, authority=SYSTEM)
    return read.rows[0].content if read.success else None


async def stamped(fs: AsyncVirtualFileSystem) -> list[str]:
    """The path of every stamp stored, once everything that waits is stored."""
    store = fs._kernel_store
    await store.drain()
    if not await store.keeps_records():
        return []
    stamps = store.tables.stamps
    rows = await store.query(lambda transaction: transaction.execute(stamps.select().order_by(stamps.c.path)))
    return [row.path for row in rows]


async def test_a_cat_in_one_line_and_a_redirect_in_the_next_are_one_guarded_write(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    shown = await session.cli("cat /a.md")
    await rival(fs)

    refused = await session.cli("echo mine > /a.md")

    assert (shown.stdout, shown.exit_code) == ("first\n", 0)
    assert refused.exit_code != 0 and "Invalid argument" in refused.stderr
    assert await body(fs) == "theirs, first\n"
    kept = [(error.kind, str(error.path), error.severity) for error in refused.errors]
    assert kept == [(ErrorKind.changed, "/a.md", Severity.warning)]
    assert "Read it again, then make the change." in str(refused)
    again = await session.cli("cat /a.md > /dev/null; echo mine > /a.md")
    assert (again.exit_code, again.errors) == (0, []) and await body(fs) == "mine\n"


async def test_a_sed_in_a_later_line_reads_the_file_itself_and_is_held_to_that_read(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """A ``sed -i`` asks for a read before its write, so it changes the file as that read showed it."""
    await session.cli("cat /a.md")
    await rival(fs)

    edited = await session.cli(SED)

    assert (edited.exit_code, edited.errors) == (0, [])
    assert await body(fs) == "theirs, mine\n"


async def test_a_line_of_cat_then_sed_is_not_refused_for_its_own_read(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    run = await session.cli(f"cat /a.md; {SED}; cat /a.md; sed -i s/mine/more/ /a.md")

    assert (run.exit_code, run.stdout, run.errors) == (0, "first\nmine\n", [])
    assert await body(fs) == "more\n"


async def test_an_mv_and_an_rm_in_a_line_are_held_to_what_a_cat_showed(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.cli("cat /a.md")
    await rival(fs)

    moved = await session.cli("mv /a.md /b.md")
    removed = await session.cli("rm /a.md")

    assert moved.exit_code != 0 and removed.exit_code != 0
    assert [[error.kind for error in run.errors] for run in (moved, removed)] == [[ErrorKind.changed]] * 2
    assert (await body(fs), await body(fs, "/b.md")) == ("theirs, first\n", None)


async def test_an_ls_and_a_grep_in_a_line_leave_no_stamp(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    run = await session.cli("ls /; grep -r first /; test -f /a.md; stat /a.md > /dev/null")
    await rival(fs)

    assert run.exit_code == 0 and "/a.md" in run.stdout
    assert await stamped(fs) == []
    assert (await session.cli(SED)).exit_code == 0
    assert await body(fs) == "theirs, mine\n"


async def test_a_redirect_then_an_append_then_a_redirect_is_never_refused(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    first = await session.cli("echo one > /g.md; echo two >> /g.md; cat /g.md; echo three > /g.md")
    assert (await fs.write(path="/g.md", content="theirs\n", append=True, authority=SYSTEM)).success

    second = await session.cli("echo four >> /g.md; echo five >> /g.md")

    assert (first.exit_code, first.stdout, first.errors) == (0, "one\ntwo\n", [])
    assert (second.exit_code, second.errors) == (0, [])
    assert await body(fs, "/g.md") == "three\ntheirs\nfour\nfive\n"


async def test_a_bare_line_leaves_no_stamp_and_is_not_held(fs: AsyncVirtualFileSystem) -> None:
    shown = await fs.cli("cat /a.md", authority=ANN)
    await rival(fs)

    landed = await fs.cli(SED, authority=ANN)

    assert (shown.stdout, landed.exit_code, landed.errors) == ("first\n", 0, [])
    assert await body(fs) == "theirs, mine\n"
    assert await stamped(fs) == []


async def test_a_line_through_a_handle_with_the_guard_off_is_not_held_and_still_leaves_stamps(
    fs: AsyncVirtualFileSystem,
) -> None:
    unheld = await fs.session("thread-7", principal="ann", write_guard=False)
    await unheld.cli("cat /a.md")
    await rival(fs)

    landed = await unheld.cli(SED)

    assert (landed.exit_code, landed.errors) == (0, [])
    assert await body(fs) == "theirs, mine\n" and await stamped(fs) == ["/a.md"]
