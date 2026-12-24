"""A saved file is its session's alone: each way a file is found is asked by a caller who must not find it.

Each test saves a body with a secret word through a session's long line, asks as its case
says, and counts the answers that hold the word, the stem or the path: none.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, NamedTuple

import pytest

from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.embedding import HashEmbeddingProvider
from vfs.results import ErrorKind
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from vfs.session import AsyncSession

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ENGINES = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]
SECRET = "zanzibarword"
LONG = f"for n in $(seq 1 9000); do echo {SECRET} $n; done"


class World(NamedTuple):
    """A kernel, the session that saved, and the path and the stem of its saved file."""

    fs: AsyncVirtualFileSystem
    session: AsyncSession
    path: str
    stem: str

    def holds(self, answer: Any) -> bool:
        """Whether *answer* tells its reader the word, the stem or the path of the saved file."""
        text = answer if isinstance(answer, str) else answer.model_dump_json()
        return any(mark in text for mark in (SECRET, self.stem, self.path))

    def shows(self, answer: Any) -> bool:
        """Whether *answer*, to a caller who named the path itself, holds the word or any row."""
        text = answer if isinstance(answer, str) else answer.model_dump_json()
        return SECRET in text or bool(getattr(answer, "rows", ()))


@asynccontextmanager
async def saved_on(url_var: str | None) -> AsyncGenerator[World]:
    """A kernel whose session ``thread-7`` of ``ann`` saved a long output that holds the secret word."""
    if url_var is None:
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
        try:
            yield await _saved(fs)
        finally:
            await fs.close()
        return
    async with server_storage(url_var, embedder=HashEmbeddingProvider()) as storage:
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            yield await _saved(fs)
        finally:
            await fs.close()


async def _saved(fs: AsyncVirtualFileSystem) -> World:
    for holder in ("ann", "bob"):
        assert (await fs.grant("/", holder, "read_write", authority=SYSTEM)).success
    session = await fs.session("thread-7", principal="ann")
    run = await session.cli(LONG)
    assert len(run.saved) == 1, (run.exit_code, run.errors)
    (saved,) = run.saved
    stem = saved.path.rsplit("/", 1)[1].removesuffix(".stdout.txt")
    world = World(fs, session, saved.path, stem)
    assert world.holds(await session.read(saved.path))
    return world


async def leaked(world: World, who: Authority) -> list[Any]:
    """The answers that give *who* the file: asked by its path, they show a row; asked from above, they name it."""
    fs, path = world.fs, world.path
    folder = path.rsplit("/", 2)[0]
    by_path = [
        await fs.read(path, authority=who),
        await fs.stat(path, authority=who),
        await fs.versions(path, authority=who),
        await fs.ls(f"{folder}/output", authority=who),
        await fs.copy(path, "/copied.txt", authority=who),
        await fs.move(path, "/moved.txt", authority=who),
    ]
    from_above = [
        await fs.ls("/tmp/ann", authority=who),
        await fs.tree("/", authority=who),
        await fs.glob("/tmp/**", authority=who),
        await fs.glob("/**/*.stdout.txt", authority=who),
        await fs.grep(SECRET, allow_scan=True, authority=who),
        await fs.search(SECRET, authority=who),
        await fs.read("/copied.txt", authority=SYSTEM),
        await fs.read("/moved.txt", authority=SYSTEM),
    ]
    return [answer for answer in by_path if world.shows(answer)] + [a for a in from_above if world.holds(a)]


# ---------------------------------------------------------------------------
# Who must not find a saved file
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("url_var", ENGINES)
async def test_no_other_session_of_the_same_people_reaches_a_saved_file(url_var: str | None) -> None:
    async with saved_on(url_var) as world:
        other = await world.fs.session("thread-8", principal="ann")

        found = await leaked(world, other.authority)
        line = await other.cli(f"grep -r {SECRET} /; ls -R /tmp; find / -name '*.stdout.txt'; cat {world.path}")

        assert found == []
        assert not world.holds(line.stdout) and SECRET not in line.stderr
        assert world.holds(await world.session.read(world.path))


@pytest.mark.parametrize("url_var", ENGINES)
async def test_no_call_with_no_session_reaches_a_saved_file(url_var: str | None) -> None:
    async with saved_on(url_var) as world:
        for who in (ANN, Authority.of(Principal("bob")), Authority.anonymous()):
            assert await leaked(world, who) == []
        line = await world.fs.cli(f"grep -r {SECRET} /; ls -R /tmp; cat {world.path}", authority=ANN)

        assert not world.holds(line.stdout) and SECRET not in line.stderr


@pytest.mark.parametrize("url_var", ENGINES)
async def test_no_search_returns_a_saved_file_before_or_after_an_index_pass(url_var: str | None) -> None:
    async with saved_on(url_var) as world:
        callers = (SYSTEM, ANN, world.session.authority)
        before = [await world.fs.search(SECRET, authority=who) for who in callers]
        passed = await world.fs.mounts()[0].storage.rebuild()  # ty: ignore[missing-attribute]
        after = [await world.fs.search(SECRET, authority=who) for who in callers]

        assert passed.success, passed.errors
        assert [answer for answer in (*before, *after) if world.holds(answer)] == []


@pytest.mark.parametrize("url_var", ENGINES)
async def test_no_listing_of_another_session_names_a_saved_file(url_var: str | None) -> None:
    async with saved_on(url_var) as world:
        other = await world.fs.session("b1", principal="bob")

        listed = [
            await other.ls("/tmp"),
            await other.ls("/tmp/ann"),
            await other.tree("/"),
            await other.glob("/tmp/**"),
        ]

        assert [answer for answer in listed if world.holds(answer)] == []


@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_deleted_saved_file_is_reached_only_through_its_session_and_ends_with_it(url_var: str | None) -> None:
    async with saved_on(url_var) as world:
        fs, session = world.fs, world.session
        trash = f"/trash{world.path}"
        other = await fs.session("thread-8", principal="ann")
        assert (await session.delete(world.path)).success

        for who in (other.authority, ANN, Authority.anonymous()):
            reached = [
                await fs.read(trash, authority=who),
                await fs.ls(trash.rsplit("/", 1)[0], authority=who),
                await fs.restore(trash, authority=who),
            ]
            assert [answer for answer in reached if world.shows(answer)] == []
        assert (await session.restore(trash)).success
        assert world.holds(await session.read(world.path))
        assert await fs.remove_session("ann", "thread-7", authority=SYSTEM)
        gone = [await fs.read(world.path, authority=SYSTEM), await fs.read(trash, authority=SYSTEM)]
        assert [answer for answer in gone if world.shows(answer) or answer.success] == []


@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_save_leaves_no_kept_answer_and_a_keyed_copy_is_not_answered_to_another_session(
    url_var: str | None,
) -> None:
    async with saved_on(url_var) as world:
        other = await world.fs.session("thread-8", principal="ann")
        copy = f"{world.session.temp_path}/copy.txt"

        first = await world.session.copy(world.path, copy, request_key="k")
        crossed = await other.copy(world.path, copy, request_key="k")

        assert first.success, first.errors
        assert {error.kind for error in crossed.errors} == {ErrorKind.not_found}
        assert not world.shows(crossed)


@pytest.mark.parametrize("url_var", ENGINES)
async def test_a_session_made_again_under_a_removed_name_finds_no_saved_file_of_the_old(url_var: str | None) -> None:
    async with saved_on(url_var) as world:
        fs = world.fs
        assert await fs.remove_session("ann", "thread-7", authority=SYSTEM)

        again = await fs.session("thread-7", principal="ann")
        found = [
            await again.read(world.path),
            await again.ls(f"{again.temp_path}"),
            await again.glob(f"{again.temp_path}/**"),
            await again.read(f"/trash{world.path}"),
        ]

        assert again.temp_path == world.session.temp_path
        assert [answer for answer in found if world.shows(answer)] == []
