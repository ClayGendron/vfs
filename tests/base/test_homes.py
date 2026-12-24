"""A caller's home: one place beneath ``/home`` it may always write, and its part of everyone else's.

Every count is of rows standing, statements a storage sent, or calls made,
and none reads a clock. The shared drive is the world of the part's probe:
ann writes four files in her home, shares one with ben by a grant, and cat
is shared nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy import func, select

from tests.support.base_doubles import NO_TOOLS, RecorderStorage
from tests.support.statements import recorded
from vfs import Decision, MkdirStep, WriteStep, policy
from vfs.authority import EVERYONE_NAME, Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.paths import TRASH_ROOT, Path
from vfs.results import ErrorKind
from vfs.storage import DestroyCall
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.results import Outcome

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
CAT = Authority.of(Principal("cat"))
PAIR = Authority.on_behalf_of({Principal("ann"), Principal("ben")}, actor=Principal("bot", kind="service"))
VIEWS = ["/dev", "/mcp", "/trash"]
ANNS_FILES = {
    "/home/ann/notes.md": "a launch note",
    "/home/ann/q3/plan.md": "the launch plan",
    "/home/ann/q3/budget.md": "the launch budget",
    "/home/ann/private/diary.md": "dear diary",
}


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(), log=False)
    assert (await kernel.set_posture("/", "none", authority=SYSTEM)).success
    yield kernel
    await kernel.close()


@pytest.fixture
async def drive(fs: AsyncVirtualFileSystem) -> AsyncVirtualFileSystem:
    """Ann's four files, the plan shared with ben, and a home each for ben and cat."""
    for path, content in ANNS_FILES.items():
        assert (await fs.write(path=path, content=content, parents=True, authority=ANN)).success
    for who in (BEN, CAT):
        assert (await fs.write(path=f"/home/{who.owner_subject}/mine.md", content="mine", authority=who)).success
    assert (await fs.grant("/home/ann/q3/plan.md", "ben", "read", authority=ANN)).success
    return fs


def root_of(fs: AsyncVirtualFileSystem) -> InMemoryStorage:
    storage = fs.mounts()[0].storage
    assert isinstance(storage, InMemoryStorage)
    return storage


def paths(result: Outcome) -> list[str]:
    assert result.success, result.errors
    return [str(row.path) for row in getattr(result, "rows", getattr(result, "hits", ()))]


def kind(result: Outcome) -> ErrorKind | str:
    assert not result.success, result
    return result.errors[0].kind


async def posture_rows(fs: AsyncVirtualFileSystem, beneath: str = "/home") -> int:
    """How many posture rows stand at or beneath *beneath*."""
    host = root_of(fs)._host
    grants = host.tables.grants
    within = (grants.c.path_prefix == beneath) | (
        func.substr(grants.c.path_prefix, 1, len(beneath) + 1) == beneath + "/"
    )
    read = select(func.count()).select_from(grants).where(within, grants.c.principal_id == EVERYONE_NAME)
    async with host.session_factory() as session:
        return int((await session.execute(read)).scalar_one())


async def stored(fs: AsyncVirtualFileSystem, path: str) -> bool:
    """Whether a live row stands at *path* in the root storage."""
    host = root_of(fs)._host
    entry = host.tables.entry
    read = select(entry.c.path).where(entry.c.path == path, entry.c.deleted_at.is_(None))
    async with host.session_factory() as session:
        return (await session.execute(read)).first() is not None


# ---------------------------------------------------------------------------
# The shared drive
# ---------------------------------------------------------------------------


async def test_an_owner_sees_its_home_whole_and_no_one_elses(drive: AsyncVirtualFileSystem) -> None:
    assert paths(await drive.ls("/home", authority=ANN)) == ["/home/ann"]
    assert paths(await drive.ls("/home/ann", authority=ANN)) == [
        "/home/ann/notes.md",
        "/home/ann/private",
        "/home/ann/q3",
    ]
    assert sorted(paths(await drive.glob("/home/**", kind="file", authority=ANN))) == sorted(ANNS_FILES)


async def test_the_one_shared_a_file_sees_it_and_the_road_to_it(drive: AsyncVirtualFileSystem) -> None:
    assert paths(await drive.ls("/", authority=BEN)) == ["/dev", "/home", "/mcp", "/trash"]
    assert paths(await drive.ls("/home", authority=BEN)) == ["/home/ann", "/home/ben"]
    assert paths(await drive.ls("/home/ann", authority=BEN)) == ["/home/ann/q3"]
    assert paths(await drive.ls("/home/ann/q3", authority=BEN)) == ["/home/ann/q3/plan.md"]
    assert (await drive.read("/home/ann/q3/plan.md", authority=BEN)).one().content == "the launch plan"
    assert kind(await drive.read("/home/ann/q3/budget.md", authority=BEN)) == ErrorKind.not_found
    assert paths(await drive.glob("/home/ann/**", kind="file", authority=BEN)) == ["/home/ann/q3/plan.md"]
    assert paths(await drive.grep("launch", authority=BEN)) == ["/home/ann/q3/plan.md"]
    assert paths(await drive.search("launch", globs_not=NO_TOOLS, authority=BEN)) == ["/home/ann/q3/plan.md"]


async def test_a_caller_shared_nothing_sees_nothing_of_another_home(drive: AsyncVirtualFileSystem) -> None:
    assert paths(await drive.ls("/home", authority=CAT)) == ["/home/cat"]
    assert kind(await drive.ls("/home/ann", authority=CAT)) == ErrorKind.not_found
    assert paths(await drive.glob("/home/ann/**", authority=CAT)) == []
    assert paths(await drive.grep("launch", authority=CAT)) == []
    assert paths(await drive.search("launch", globs_not=NO_TOOLS, authority=CAT)) == []


async def test_a_set_of_subjects_sees_what_every_member_sees(drive: AsyncVirtualFileSystem) -> None:
    assert paths(await drive.ls("/home", authority=PAIR)) == ["/home/ann"]
    assert paths(await drive.ls("/home/ann/q3", authority=PAIR)) == ["/home/ann/q3/plan.md"]
    assert paths(await drive.grep("launch", authority=PAIR)) == ["/home/ann/q3/plan.md"]


async def test_a_share_to_a_group_is_shown_to_its_members_alone(drive: AsyncVirtualFileSystem) -> None:
    assert (await drive.add_member("group:eng", "cat", authority=SYSTEM)).success
    assert (await drive.grant("/home/ann/notes.md", "group:eng", "read", authority=ANN)).success
    assert (await drive.read("/home/ann/notes.md", authority=CAT)).one().content == "a launch note"
    assert kind(await drive.read("/home/ann/notes.md", authority=BEN)) == ErrorKind.not_found


# ---------------------------------------------------------------------------
# Sharing, and the refusals beneath /home
# ---------------------------------------------------------------------------


async def test_an_owner_shares_from_its_home_with_no_grant_of_its_own(drive: AsyncVirtualFileSystem) -> None:
    assert (await drive.grant("/home/ann/q3", "cat", "read", authority=ANN)).success
    assert (await drive.revoke("/home/ann/q3", "cat", authority=ANN)).success
    assert kind(await drive.grant("/home/ben", "ann", "read_write", authority=ANN)) == ErrorKind.not_found
    hidden = await drive.write(path="/home/ben/x.md", content="x", authority=ANN)
    assert kind(hidden) == ErrorKind.not_found, "another's home shows no sign that it is there"
    assert kind(await drive.write(path="/home/x.md", content="x", authority=ANN)) == ErrorKind.permission_denied


async def test_a_posture_beneath_home_is_the_systems_alone(drive: AsyncVirtualFileSystem) -> None:
    before = await posture_rows(drive)
    for path in ("/home/ann", "/home/ann/q3", "/home"):
        refused = await drive.set_posture(path, "read", authority=ANN)
        assert kind(refused) == ErrorKind.permission_denied, path
    assert await posture_rows(drive) == before
    assert (await drive.set_posture("/home/ann", "read", authority=SYSTEM)).success
    assert await posture_rows(drive) == before + 1


# ---------------------------------------------------------------------------
# A first write, and a named caller's retention pass
# ---------------------------------------------------------------------------


async def test_a_first_write_through_a_session_files_one_change(fs: AsyncVirtualFileSystem) -> None:
    session = await fs.session("s1", principal="ann")
    assert (await session.write(path="/home/ann/notes.md", content="draft")).success
    host = root_of(fs)._host
    changes = host.tables.session_changes
    async with host.session_factory() as transaction:
        filed = (await transaction.execute(select(changes.c.entry_id))).all()
    assert len(filed) == 1, "the home's make is not the session's change, and the unsealed try filed nothing"
    assert await posture_rows(fs) == 1


async def test_a_first_write_under_a_write_policy_makes_the_home(fs: AsyncVirtualFileSystem) -> None:
    @policy
    async def allow_writes(step: WriteStep) -> Decision:
        return Decision.allow()

    @policy
    async def allow_mkdirs(step: MkdirStep) -> Decision:
        return Decision.allow()

    fs.add_policy(allow_writes)
    fs.add_policy(allow_mkdirs)
    written = await fs.write(path="/home/ann/notes.md", content="draft", authority=ANN)
    assert written.success, written.errors
    assert await stored(fs, "/home/ann")
    made = await fs.mkdir("/home/ben", authority=BEN)
    assert made.success, made.errors
    assert await stored(fs, "/home/ben")


async def deleted_file(fs: AsyncVirtualFileSystem, path: str, who: Authority = SYSTEM) -> None:
    assert (await fs.write(path=path, content="x", parents=who.is_system, authority=who)).success
    assert (await fs.delete(path, authority=who)).success


async def test_a_named_callers_retention_leaves_homes_and_the_systems_takes_them() -> None:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(trash_days=0), log=False)
    try:
        assert (await kernel.set_posture("/", "read_write", authority=SYSTEM)).success
        await deleted_file(kernel, "/docs/a.txt")
        before = await kernel.destroy(authority=ANN)
        assert paths(before) == ["/trash/docs/a.txt"]
        await deleted_file(kernel, "/home/ben/old.txt", BEN)
        assert await posture_rows(kernel) == 1, "the first home sealed /home"
        await deleted_file(kernel, "/docs/b.txt")
        proof = await root_of(kernel).admits(DestroyCall(path=Path(TRASH_ROOT)), authority=ANN)
        assert proof.success, "the proof of a named pass reads no expired row beneath /home"

        named = await kernel.destroy(authority=ANN)

        assert paths(named) == ["/trash/docs/b.txt"], "the seal refuses no named pass, which leaves ben's home"
        assert (await kernel.set_posture("/home/ben", "list", authority=SYSTEM)).success
        assert (await kernel.destroy(authority=ANN)).success, "a host's posture beneath /home refuses no pass"
        own = await kernel.destroy("/trash/home/ben/old.txt", authority=BEN)
        assert kind(own) == ErrorKind.permission_denied
        system = await kernel.destroy(authority=SYSTEM)
        assert paths(system) == ["/trash/home/ben/old.txt"]
    finally:
        await kernel.close()


@pytest.mark.parametrize("head", ["/bin", "/home"])
async def test_a_named_callers_retention_leaves_a_head_the_system_deleted_whole(head: str) -> None:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(trash_days=0), log=False)
    try:
        assert (await kernel.write(path="/home/ben/a.md", content="a", authority=BEN)).success
        assert (await kernel.set_posture("/home", "read_write", authority=SYSTEM)).success
        assert (await kernel.delete(head, authority=SYSTEM)).success
        await deleted_file(kernel, "/docs/a.txt")

        named = await kernel.destroy(authority=ANN)

        assert paths(named) == ["/trash/docs/a.txt"], named.errors
        assert (await kernel.stat(f"/trash{head}", authority=SYSTEM)).success
        assert f"/trash{head}" in paths(await kernel.destroy(authority=SYSTEM))
    finally:
        await kernel.close()


# ---------------------------------------------------------------------------
# A file system that keeps no homes
# ---------------------------------------------------------------------------


async def test_homes_off_gives_no_home_and_judges_home_by_stored_grants() -> None:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(), log=False, homes=False)
    try:
        assert not kernel.keeps_homes()
        assert (await kernel.cli('echo "$HOME"', authority=ANN)).stdout == "/\n"
        assert (await kernel.set_posture("/", "none", authority=SYSTEM)).success
        statements = recorded(root_of(kernel))
        assert kind(await kernel.write(path="/home/ann/a.md", content="a", authority=ANN)) == ErrorKind.not_found
        assert not statements.mutations(), "no home is made and /home is not sealed"
        assert paths(await kernel.ls("/", authority=ANN)) == VIEWS
        assert (await kernel.mkdir("/home/ann", parents=True, authority=SYSTEM)).success
        assert (await kernel.grant("/home/ann", "ann", "read_write", authority=SYSTEM)).success
        assert (await kernel.write(path="/home/ann/a.md", content="a", authority=ANN)).success
        assert (await kernel.set_posture("/home/ann", "read", authority=ANN)).success
        assert await posture_rows(kernel) == 1
    finally:
        await kernel.close()


async def test_a_root_that_keeps_no_homes_behaves_as_homes_off() -> None:
    kernel = AsyncVirtualFileSystem(storage=RecorderStorage(), log=False)
    try:
        assert not kernel.keeps_homes()
        assert (await kernel.cli('echo "$HOME"', authority=ANN)).stdout == "/\n"
    finally:
        await kernel.close()


# ---------------------------------------------------------------------------
# Before a home is made
# ---------------------------------------------------------------------------


async def test_an_unmade_home_is_listed_bare_and_nothing_is_written(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.stat("/bin", authority=SYSTEM)).success
    statements = recorded(root_of(fs))
    stat = await fs.stat("/home/ann", authority=ANN)
    assert [(str(row.path), row.kind) for row in stat.rows] == [("/home/ann", "directory")]
    assert paths(await fs.ls("/home/ann", authority=ANN)) == []
    assert paths(await fs.ls("/home", authority=ANN)) == ["/home/ann"]
    assert paths(await fs.ls("/", authority=ANN)) == ["/dev", "/home", "/mcp", "/trash"]
    assert paths(await fs.tree("/", authority=ANN)) == ["/dev", "/home", "/home/ann", "/mcp", "/trash"]
    assert paths(await fs.tree("/home", authority=ANN)) == ["/home/ann"]
    assert paths(await fs.glob("/*", authority=ANN)) == ["/home"]
    assert paths(await fs.glob("/home/*", authority=ANN)) == ["/home/ann"]
    assert paths(await fs.glob("/**", authority=ANN)) == ["/home", "/home/ann"]
    assert paths(await fs.ls("/", authority=SYSTEM)) == ["/bin", "/dev", "/home", "/mcp", "/trash"]
    assert kind(await fs.ls("/", authority=Authority.anonymous())) == ErrorKind.unauthenticated
    assert paths(await fs.ls("/", authority=PAIR)) == VIEWS
    assert not statements.mutations()


async def test_a_page_of_the_root_keeps_the_bare_home_under_its_frontier(fs: AsyncVirtualFileSystem) -> None:
    first = await fs.ls("/", limit=2, authority=ANN)
    assert paths(first) == ["/dev", "/home"] and first.next_after is not None
    second = await fs.ls("/", after=first.next_after, limit=2, authority=ANN)
    assert paths(second) == ["/mcp", "/trash"]
    paged = await fs.glob("/**", limit=1, authority=ANN)
    assert paths(paged) == ["/home"]
    rest = await fs.glob("/**", after=paged.next_after, authority=ANN)
    assert paths(rest) == ["/home/ann"]


async def test_a_made_home_is_listed_by_its_stored_row(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.write(path="/home/ann/notes.md", content="draft", authority=ANN)).success
    listed = await fs.ls("/home", authority=ANN)
    assert paths(listed) == ["/home/ann"] and listed.rows[0].vid is not None, "the stored row, not a bare one"
    assert paths(await fs.ls("/home/ann", authority=ANN)) == ["/home/ann/notes.md"]
    assert paths(await fs.glob("/home/**", authority=ANN)) == ["/home/ann", "/home/ann/notes.md"]
