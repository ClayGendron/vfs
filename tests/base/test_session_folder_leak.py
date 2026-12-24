"""No op reaches another session's folder: every op of ``ALL_OPS`` is walked at one, for five callers.

Each case is run at a folder that stands and at one that never stood, and
the two answers are held equal once the folder's path is written out.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Final, NamedTuple

import pytest
from sqlalchemy import select

from tests.support.base_doubles import NO_TOOLS
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.embedding import HashEmbeddingProvider
from vfs.ops import ALL_OPS
from vfs.results import ErrorKind
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable

    from vfs.results import Outcome
    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
STANDS: Final = "/tmp/ann/s1"
NEVER: Final = "/tmp/ann/never"
HELD: Final = "<the folder>"
SECRETS: Final = {
    "/tmp/ann/s1": ("xyzzyword", "plughname"),
    "/tmp/ann/s2": ("frotzword", "blorbname"),
    "/tmp/cal/c1": ("gnustoword", "rezrovname"),
    "/tmp/bob/b1": ("ozmooword", "nitfolname"),
}

NOT_FOUND: Final = (ErrorKind.not_found,)
DENIED: Final = (ErrorKind.permission_denied,)
INVALID: Final = (ErrorKind.invalid,)
NO_ROW: Final = ()

ENGINES = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]
ANONYMOUS_KINDS: Final = frozenset({ErrorKind.unauthenticated, ErrorKind.not_found})


class Case(NamedTuple):
    """One call at the folder: the op it holds, and the kinds a named caller is refused with."""

    op: str
    name: str
    call: Callable[[AsyncVirtualFileSystem, Authority, str], Awaitable[Outcome]]
    kinds: tuple[str, ...]


CASES: Final = (
    Case("read", "read", lambda fs, who, at: fs.read(f"{at}/xyzzy.txt", authority=who), NOT_FOUND),
    Case("read", "read of the folder", lambda fs, who, at: fs.read(at, authority=who), NOT_FOUND),
    Case("stat", "stat", lambda fs, who, at: fs.stat(f"{at}/xyzzy.txt", authority=who), NOT_FOUND),
    Case("stat", "stat of the folder", lambda fs, who, at: fs.stat(at, authority=who), NOT_FOUND),
    Case("versions", "versions", lambda fs, who, at: fs.versions(f"{at}/xyzzy.txt", authority=who), NOT_FOUND),
    Case("ls", "ls", lambda fs, who, at: fs.ls(at, authority=who), NOT_FOUND),
    Case("tree", "tree", lambda fs, who, at: fs.tree(at, authority=who), NOT_FOUND),
    Case("grep", "grep there", lambda fs, who, at: fs.grep("word", paths=[at], authority=who), NOT_FOUND),
    Case("search", "search there", lambda fs, who, at: fs.search("word", paths=[at], authority=who), NOT_FOUND),
    Case("glob", "glob", lambda fs, who, at: fs.glob(f"{at}/**", authority=who), NO_ROW),
    Case("glob", "glob from above", lambda fs, who, at: fs.glob("/**/*name*", authority=who), NO_ROW),
    Case("grep", "grep from above", lambda fs, who, at: fs.grep("word", allow_scan=True, authority=who), NO_ROW),
    Case(
        "search",
        "search from above",
        lambda fs, who, at: fs.search("xyzzyword", globs_not=NO_TOOLS, authority=who),
        NO_ROW,
    ),
    Case("tree", "tree from above", lambda fs, who, at: fs.tree("/", authority=who), NO_ROW),
    Case(
        "traverse",
        "traverse",
        lambda fs, who, at: fs.traverse("outbound", "/docs/a.md", authority=who),
        NO_ROW,
    ),
    Case(
        "traverse",
        "traverse from the folder",
        lambda fs, who, at: fs.traverse("inbound", f"{at}/xyzzy.txt", authority=who),
        NO_ROW,
    ),
    Case(
        "write",
        "write over",
        lambda fs, who, at: fs.write(path=f"{at}/xyzzy.txt", content="x", authority=who),
        NOT_FOUND,
    ),
    Case(
        "write", "write new", lambda fs, who, at: fs.write(path=f"{at}/new.txt", content="x", authority=who), NOT_FOUND
    ),
    Case(
        "write",
        "append",
        lambda fs, who, at: fs.write(path=f"{at}/xyzzy.txt", content="x", append=True, authority=who),
        NOT_FOUND,
    ),
    Case(
        "write",
        "write with parents",
        lambda fs, who, at: fs.write(path=f"{at}/deep/new.txt", content="x", parents=True, authority=who),
        DENIED,
    ),
    Case(
        "edit",
        "edit",
        lambda fs, who, at: fs.edit(f"{at}/xyzzy.txt", "xyzzyword", "x", authority=who),
        NOT_FOUND,
    ),
    Case("chmod", "chmod", lambda fs, who, at: fs.chmod(f"{at}/xyzzy.txt", executable=True, authority=who), NOT_FOUND),
    Case("mkdir", "mkdir", lambda fs, who, at: fs.mkdir(f"{at}/made", authority=who), NOT_FOUND),
    Case("delete", "delete", lambda fs, who, at: fs.delete(f"{at}/xyzzy.txt", authority=who), NOT_FOUND),
    Case("delete", "delete of the folder", lambda fs, who, at: fs.delete(at, authority=who), NOT_FOUND),
    Case("move", "move out", lambda fs, who, at: fs.move(f"{at}/xyzzy.txt", "/docs/out.txt", authority=who), NOT_FOUND),
    Case("move", "move in", lambda fs, who, at: fs.move("/docs/b.md", f"{at}/in.md", authority=who), NOT_FOUND),
    Case("copy", "copy out", lambda fs, who, at: fs.copy(f"{at}/xyzzy.txt", "/docs/out.txt", authority=who), NOT_FOUND),
    Case("copy", "copy in", lambda fs, who, at: fs.copy("/docs/b.md", f"{at}/in.md", authority=who), NOT_FOUND),
    Case(
        "mkedge",
        "mkedge from the folder",
        lambda fs, who, at: fs.mkedge(source=f"{at}/xyzzy.txt", target="/docs/a.md", edge_type="cites", authority=who),
        NOT_FOUND,
    ),
    Case(
        "mkedge",
        "mkedge into the folder",
        lambda fs, who, at: fs.mkedge(source="/docs/a.md", target=f"{at}/xyzzy.txt", edge_type="cites", authority=who),
        NOT_FOUND,
    ),
    Case(
        "rmedge",
        "rmedge from the folder",
        lambda fs, who, at: fs.rmedge(source=f"{at}/xyzzy.txt", target="/docs/a.md", edge_type="cites", authority=who),
        NOT_FOUND,
    ),
    Case(
        "rmedge",
        "rmedge into the folder",
        lambda fs, who, at: fs.rmedge(source="/docs/a.md", target=f"{at}/xyzzy.txt", edge_type="cites", authority=who),
        NO_ROW,
    ),
    Case(
        "restore",
        "restore",
        lambda fs, who, at: fs.restore(f"/trash{at}/gone.txt", authority=who),
        NOT_FOUND,
    ),
    Case("read", "read of the trash", lambda fs, who, at: fs.read(f"/trash{at}/gone.txt", authority=who), NOT_FOUND),
    Case("ls", "ls of the trash", lambda fs, who, at: fs.ls(f"/trash{at}", authority=who), NOT_FOUND),
    Case(
        "glob", "glob of the trash", lambda fs, who, at: fs.glob("**", paths=[f"/trash{at}"], authority=who), NOT_FOUND
    ),
    Case("destroy", "destroy", lambda fs, who, at: fs.destroy(f"/trash{at}/gone.txt", authority=who), NOT_FOUND),
    Case("grant", "grant", lambda fs, who, at: fs.grant(at, "dee", "read", authority=who), INVALID),
    Case("revoke", "revoke", lambda fs, who, at: fs.revoke(at, "dee", authority=who), INVALID),
    Case("set_posture", "set_posture", lambda fs, who, at: fs.set_posture(at, "read", authority=who), INVALID),
    Case("grants", "grants", lambda fs, who, at: fs.grants(at, authority=who), INVALID),
    Case("exec", "exec", lambda fs, who, at: fs.exec(f"{at}/xyzzy.txt", authority=who), NOT_FOUND),
    Case("accept_body", "accept_body", lambda fs, who, at: fs.accept_body(f"{at}/xyzzy.txt", authority=who), DENIED),
    Case(
        "add_member", "add_member", lambda fs, who, at: fs.add_member("readers", "dee", path=at, authority=who), DENIED
    ),
    Case(
        "remove_member",
        "remove_member",
        lambda fs, who, at: fs.remove_member("readers", "dee", path=at, authority=who),
        DENIED,
    ),
)


@asynccontextmanager
async def world_on(url_var: str | None) -> AsyncGenerator[tuple[AsyncVirtualFileSystem, dict[str, Authority]]]:
    """A kernel with four folders that each hold a secret word and a secret name, and the five callers."""
    if url_var is None:
        fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
        try:
            yield fs, await _callers(fs)
        finally:
            await fs.close()
        return
    async with server_storage(url_var, embedder=HashEmbeddingProvider()) as storage:
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            yield fs, await _callers(fs)
        finally:
            await fs.close()


async def _callers(fs: AsyncVirtualFileSystem) -> dict[str, Authority]:
    for path in ("/docs/a.md", "/docs/b.md"):
        assert (await fs.write(path=path, content="a word", parents=True, authority=SYSTEM)).success
    for holder in ("ann", "bob"):
        assert (await fs.grant("/", holder, "read_write", authority=SYSTEM)).success
    through: dict[str, Authority] = {}
    for folder, (word, name) in SECRETS.items():
        _, _, owner, id = folder.split("/")
        session = await fs.session(id, principal=owner)
        assert session.temp_path == folder
        through[folder] = session.authority
        wrote = await session.write(path=f"{folder}/xyzzy.txt", content=f"the {word} here")
        assert wrote.success, wrote.errors
        wrote = await session.write(path=f"{folder}/{name}.txt", content="plain")
        assert wrote.success, wrote.errors
        wrote = await session.write(path=f"{folder}/gone.txt", content=f"gone {word}")
        assert wrote.success, wrote.errors
        deleted = await session.delete(f"{folder}/gone.txt")
        assert deleted.success, deleted.errors
    edge = await fs.mkedge(source="/docs/a.md", target=f"{STANDS}/xyzzy.txt", edge_type="cites", authority=SYSTEM)
    assert edge.success, edge.errors
    return {
        "another session of the same owner": through["/tmp/ann/s2"],
        "the same caller through no session": Authority.of(Principal("ann")),
        "a caller with no grant through its own session": through["/tmp/cal/c1"],
        "a session of another owner": through["/tmp/bob/b1"],
        "the anonymous caller": Authority.anonymous(),
    }


async def everything(fs: AsyncVirtualFileSystem) -> list[tuple[Any, ...]]:
    """Every row and every edge of the root storage, as the walk must leave them."""
    storage: DatabaseStorage = fs.mounts()[0].storage  # ty: ignore[invalid-assignment]
    entry, edges = storage._host.tables.entry, storage._host.tables.edges
    rows = select(entry.c.path, entry.c.deleted_at, entry.c.version, entry.c.external_id).order_by(
        entry.c.path, entry.c.entry_id
    )
    held = select(edges.c.source_id, edges.c.target_id, edges.c.edge_type).order_by(edges.c.source_id)
    async with storage._host.session_factory() as session:
        return [tuple(row) for row in await session.execute(rows)] + [tuple(row) for row in await session.execute(held)]


def others_secrets(who: Authority) -> list[str]:
    """Every secret word and name of a folder that is not *who*'s own."""
    return [secret for folder, secrets in SECRETS.items() if folder != who.session_folder for secret in secrets]


def said(answer: Outcome, at: str) -> list[tuple[Any, ...]]:
    """What *answer* tells its caller, with the folder's own path written out."""
    told = [
        (error.kind, error.severity, error.message.replace(at, HELD), str(error.path).replace(at, HELD))
        for error in answer.errors
    ]
    return [*told, *((str(row.path),) for row in getattr(answer, "rows", ()) or ())]


# ---------------------------------------------------------------------------
# The walk
# ---------------------------------------------------------------------------


def test_every_op_has_a_case() -> None:
    """Breaks when a verb is added and no case walks it at another session's folder."""
    assert {case.op for case in CASES} == set(ALL_OPS)


@pytest.mark.parametrize("url_var", ENGINES)
async def test_no_op_reaches_another_sessions_folder(url_var: str | None) -> None:
    async with world_on(url_var) as (fs, callers):
        assert (await fs.stat("/bin", authority=SYSTEM)).success
        before = await everything(fs)
        for case in CASES:
            for caller, who in callers.items():
                stands = await case.call(fs, who, STANDS)
                never = await case.call(fs, who, NEVER)
                told = f"{case.name}, {caller}"
                refused = tuple(error.kind for error in stands.failures)
                if who.is_anonymous and refused != case.kinds:
                    assert refused and set(refused) <= ANONYMOUS_KINDS, told
                else:
                    assert refused == case.kinds, told
                text = stands.model_dump_json() + never.model_dump_json()
                assert [secret for secret in others_secrets(who) if secret in text] == [], told
                assert said(stands, STANDS) == said(never, NEVER), told
        assert await everything(fs) == before
        seen = (await fs.glob("/**/*name*", authority=SYSTEM)).model_dump_json()
        assert [name for _, name in SECRETS.values() if name not in seen] == []


@pytest.mark.parametrize("url_var", ENGINES)
async def test_locate_tells_no_caller_that_another_sessions_folder_stands(url_var: str | None) -> None:
    async with world_on(url_var) as (fs, callers):
        for caller, who in callers.items():
            stands = await fs.locate(f"{STANDS}/xyzzy.txt", exists=True, authority=who)
            never = await fs.locate(f"{NEVER}/xyzzy.txt", exists=True, authority=who)
            assert (stands.exists, stands.kind, stands.note) == (never.exists, never.kind, never.note), caller
            assert stands.exists is not True, caller
            edge = await fs.locate_edge("/docs/a.md", f"{STANDS}/xyzzy.txt", exists=True, authority=who)
            absent = await fs.locate_edge("/docs/a.md", f"{NEVER}/xyzzy.txt", exists=True, authority=who)
            assert str(edge).replace(STANDS, HELD) == str(absent).replace(NEVER, HELD), caller
        seen = await fs.locate(f"{STANDS}/xyzzy.txt", exists=True, authority=SYSTEM)
        assert seen.exists is True
