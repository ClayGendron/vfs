"""Edges at a tool's path: what a tool end needs, the anchor the kernel writes, and the answer at the face."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import select

from tests.support.server_schemas import server_storage
from tests.support.statements import recorded as recorded_statements
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Change,
    Decision,
    Edge,
    Entry,
    InMemoryStorage,
    Principal,
    SQLiteStorage,
    policy,
    tool,
)
from vfs.models import EdgeRow, Node
from vfs.ops import GRANT_OPS
from vfs.paths import Path
from vfs.results import ErrorKind, Graph, Outcome, Rows, classified
from vfs.steps import MkedgeStep
from vfs.tool_edges import TOOL_END_DETAIL, ToolEnd, at_face, shown_walk

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from pathlib import Path as FsPath

    from pytest import MonkeyPatch

    from vfs.models import EdgeChange
    from vfs.ops import Op
    from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
ANON = Authority.anonymous()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
ANCHOR = "/.vfs/bin/publish"
ENGINES = [pytest.param("sqlite", id="sqlite"), pytest.param("postgres", marks=pytest.mark.postgres, id="postgres")]


@tool
def publish(target: str) -> str:
    """Publish a report."""
    return target


@tool
def deploy(target: str) -> str:
    """Deploy a build."""
    return target


async def _closed(storage: InMemoryStorage | None = None) -> tuple[AsyncVirtualFileSystem, InMemoryStorage]:
    """A closed root with a host's tool, two files and ann granted ``contribute`` at ``/docs``."""
    storage = storage or InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    fs.add_tool(publish)
    for path in ("/docs/a.md", "/docs/b.md"):
        assert (await fs.write(path=path, content=path, parents=True, authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/docs", "ann", "contribute", authority=SYSTEM)).success
    return fs, storage


async def _anchors(storage: InMemoryStorage) -> list[dict[str, Any]]:
    """Every stored row beneath ``/.vfs/bin``, read straight from the table."""
    entry = storage._host.tables.entry
    async with storage._host.engine.connect() as conn:
        found = await conn.execute(
            select(entry.c.path, entry.c.owner_id, entry.c.kind).where(entry.c.path.like("/.vfs/bin/%"))
        )
        return [dict(row._mapping) for row in found]


@asynccontextmanager
async def engine_fs(engine: str, tmp_path: FsPath) -> AsyncGenerator[tuple[AsyncVirtualFileSystem, DatabaseStorage]]:
    """A file system on a SQLite file or on a fresh Postgres schema, closed after."""
    if engine == "sqlite":
        storage: DatabaseStorage = SQLiteStorage(path=tmp_path / "edges.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        try:
            yield fs, storage
        finally:
            await fs.close()
        return
    async with server_storage("VFS_TEST_POSTGRES_URL") as server:
        fs = AsyncVirtualFileSystem(storage=server)
        try:
            yield fs, server
        finally:
            await fs.close()


def _spy(storage: object, name: str) -> list[dict[str, Any]]:
    """The keywords of every call of the storage's *name*, which still runs."""
    calls: list[dict[str, Any]] = []
    method = getattr(storage, name)

    async def spied(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return await method(**kwargs)

    setattr(storage, name, spied)
    return calls


def _failure(result: Outcome) -> tuple[ErrorKind | str, str | None]:
    assert result.success is False, result
    return result.errors[0].kind, None if result.errors[0].path is None else str(result.errors[0].path)


# ---------------------------------------------------------------------------
# Making and removing an edge at a tool
# ---------------------------------------------------------------------------


async def test_the_table_of_a_tool_end() -> None:
    fs, storage = await _closed()
    made = _spy(storage, "mkedge")
    to_tool: dict[str, Any] = {"source": "/docs/a.md", "target": "/bin/publish", "edge_type": "uses"}
    from_tool: dict[str, Any] = {"source": "/bin/publish", "target": "/docs/a.md", "edge_type": "uses"}
    # none at the tool: absent in either place, the storage never called and no anchor written.
    assert _failure(await fs.mkedge(**to_tool, authority=ANN)) == (ErrorKind.not_found, "/bin/publish")
    assert _failure(await fs.mkedge(**from_tool, authority=ANN)) == (ErrorKind.not_found, "/bin/publish")
    assert made == [] and await _anchors(storage) == []
    # list: a target as at a file, never a source.
    assert (await fs.grant("/bin/publish", "ann", "list", authority=SYSTEM)).success
    assert _failure(await fs.mkedge(**from_tool, authority=ANN)) == (ErrorKind.permission_denied, "/bin/publish")
    assert made == []
    linked = await fs.mkedge(**to_tool, authority=ANN)
    assert linked.success, linked.errors
    assert [(str(row.path), str(row.target), row.status) for row in linked.rows] == [
        ("/docs/a.md", "/bin/publish", "created")
    ]
    # contribute: a source too, and removed again by rmedge.
    assert (await fs.grant("/bin/publish", "ann", "contribute", authority=SYSTEM)).success
    assert (await fs.mkedge(**from_tool, authority=ANN)).success
    removed = await fs.rmedge(**from_tool, authority=ANN)
    assert [row.status for row in removed.rows] == ["deleted"] and str(removed.rows[0].path) == "/bin/publish"
    # A name no tool has: absent for mkedge whatever is held; rmedge from it goes on at contribute.
    assert (await fs.grant("/bin", "ben", "contribute", authority=SYSTEM)).success
    gone: dict[str, Any] = {"source": "/bin/nope", "target": "/docs/a.md", "edge_type": "uses"}
    assert _failure(await fs.mkedge(**gone, authority=BEN)) == (ErrorKind.not_found, "/bin/nope")
    assert _failure(await fs.rmedge(**gone, authority=BEN)) == (ErrorKind.not_found, "/bin/nope")
    # A name a tool had: its anchor and its edge stay, and rmedge from it goes on at contribute.
    fs.add_tool(deploy)
    left: dict[str, Any] = {"source": "/bin/deploy", "target": "/docs/a.md", "edge_type": "uses"}
    assert (await fs.mkedge(**left, authority=SYSTEM)).success
    await fs.remove_tool("deploy")
    assert _failure(await fs.mkedge(**left, authority=BEN)) == (ErrorKind.not_found, "/bin/deploy")
    assert (await fs.grant("/docs", "ben", "list", authority=SYSTEM)).success
    assert [row.status for row in (await fs.rmedge(**left, authority=BEN)).rows] == ["deleted"]
    # A caller with no name below the rung is unauthenticated.
    assert (await fs.set_posture("/docs", "contribute", authority=SYSTEM)).success
    assert _failure(await fs.mkedge(**to_tool, authority=ANON)) == (ErrorKind.unauthenticated, "/bin/publish")


async def test_rmedge_to_a_tool_the_caller_cannot_list_is_an_absent_edge() -> None:
    fs, _storage = await _closed()
    assert (await fs.grant("/bin/publish", "ann", "list", authority=SYSTEM)).success
    assert (await fs.grant("/docs", "ben", "contribute", authority=SYSTEM)).success
    edge: dict[str, Any] = {"source": "/docs/a.md", "target": "/bin/publish", "edge_type": "uses"}
    assert (await fs.mkedge(**edge, authority=ANN)).success
    stored = await fs.rmedge(**edge, authority=BEN)
    never = await fs.rmedge(source="/docs/b.md", target="/bin/publish", edge_type="uses", authority=BEN)
    for answer in (stored, never):
        assert answer.success and answer.rows == ()
        assert [(e.kind, e.severity) for e in answer.errors] == [(ErrorKind.not_found, "warning")]
    assert (await fs.rmedge(**edge, authority=ANN)).rows[0].status == "deleted"


async def test_an_edge_at_a_word_is_judged_by_the_callers_rung() -> None:
    fs, storage = await _closed()
    made = _spy(storage, "mkedge")
    edge: dict[str, Any] = {"source": "/docs/a.md", "target": "/bin/grep", "edge_type": "uses"}
    # Under none at the root a named caller holds no word: the word is absent and the storage never called.
    assert _failure(await fs.mkedge(**edge, authority=ANN)) == (ErrorKind.not_found, "/bin/grep")
    assert made == [] and await _anchors(storage) == []
    assert (await fs.grant("/bin/grep", "ann", "read", authority=SYSTEM)).success
    linked = await fs.mkedge(**edge, authority=ANN)
    assert linked.success, linked.errors
    assert str(linked.rows[0].target) == "/bin/grep"
    assert all("held" not in call for call in made)
    # A source needs contribute at the word, as at a host's tool.
    from_word: dict[str, Any] = {"source": "/bin/grep", "target": "/docs/b.md", "edge_type": "uses"}
    assert _failure(await fs.mkedge(**from_word, authority=ANN)) == (ErrorKind.permission_denied, "/bin/grep")
    assert (await fs.grant("/bin/grep", "ann", "contribute", authority=SYSTEM)).success
    assert (await fs.mkedge(**from_word, authority=ANN)).success
    home = await fs.write(path="/home/ann/x.md", content="x", parents=True, authority=ANN)
    assert home.success, home.errors
    assert (await fs.mkedge(source="/home/ann/x.md", target="/bin/grep", edge_type="uses", authority=ANN)).success
    # Her walk from either file reaches the word, dressed as its manual's row.
    for start in ("/docs/a.md", "/home/ann/x.md"):
        reached = await fs.traverse("outbound", start, authority=ANN)
        word = next(node for node in reached.nodes if node.path == "/bin/grep")
        assert word.depth == 1 and word.mime_type == "text/plain" and word.executable is True
    back = await fs.traverse("inbound", "/bin/grep", authority=ANN)
    assert _walked(back)[0] == {"/bin/grep": 0, "/docs/a.md": 1, "/home/ann/x.md": 1}
    assert (await fs.rmedge(**edge, authority=ANN)).rows[0].status == "deleted"
    # A grant at the word gives no other tool.
    assert _failure(await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=ANN)) == (
        ErrorKind.not_found,
        "/bin/publish",
    )
    assert _failure(await fs.mkedge(**edge, authority=ANON)) == (ErrorKind.unauthenticated, "/bin/grep")


async def test_a_short_spelling_is_its_own_end() -> None:
    fs, storage = await _closed()
    assert (await fs.grant("/bin/trav", "ann", "list", authority=SYSTEM)).success
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/trav", edge_type="uses", authority=ANN)).success
    assert {row["path"] for row in await _anchors(storage)} == {"/.vfs/bin/trav"}


async def test_only_a_tool_is_an_end_beneath_the_meta_root() -> None:
    fs, _storage = await _closed()
    for end in ("/bin", "/bin/publish/x", "/dev/null", "/proc/self"):
        for source, target in (("/docs/a.md", end), (end, "/docs/a.md")):
            refused = await fs.mkedge(source=source, target=target, edge_type="uses", authority=SYSTEM)
            assert _failure(refused) == (ErrorKind.invalid, end)
            assert refused.errors[0].message.endswith(TOOL_END_DETAIL)
    meta = await fs.mkedge(source="/docs/a.md", target="/.vfs/bin/publish", edge_type="uses", authority=SYSTEM)
    assert _failure(meta) == (ErrorKind.invalid, "/.vfs/bin/publish")


async def test_a_tool_and_a_file_of_another_mount_are_cross_mount() -> None:
    fs, _storage = await _closed()
    data = InMemoryStorage()
    await fs.add_mount(data, "/data", authority=SYSTEM)
    assert (await fs.write(path="/data/x.md", content="x", authority=SYSTEM)).success
    crossed = await fs.mkedge(source="/data/x.md", target="/bin/publish", edge_type="uses", authority=SYSTEM)
    assert _failure(crossed)[0] == ErrorKind.cross_mount
    await data.close()


async def test_two_tools_are_linked() -> None:
    fs, storage = await _closed()
    fs.add_tool(deploy)
    linked = await fs.mkedge(source="/bin/deploy", target="/bin/publish", edge_type="calls", authority=SYSTEM)
    assert linked.success, linked.errors
    assert {row["path"] for row in await _anchors(storage)} == {"/.vfs/bin/deploy", "/.vfs/bin/publish"}


# ---------------------------------------------------------------------------
# The anchor
# ---------------------------------------------------------------------------


async def test_an_anchor_is_made_once_and_owned_by_nobody() -> None:
    fs, storage = await _closed()
    assert (await fs.grant("/bin/publish", "ann", "list", authority=SYSTEM)).success
    assert (await fs.grant("/bin/grep", "ann", "list", authority=SYSTEM)).success
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=ANN)).success
    assert (await fs.mkedge(source="/docs/b.md", target="/bin/publish", edge_type="uses", authority=ANN)).success
    together = await asyncio.gather(
        *(fs.mkedge(source="/docs/a.md", target="/bin/grep", edge_type=f"t{n}", authority=ANN) for n in range(2))
    )
    assert all(answer.success for answer in together), [answer.errors for answer in together]
    rows = await _anchors(storage)
    assert sorted(row["path"] for row in rows) == ["/.vfs/bin/grep", ANCHOR]
    assert all(row["owner_id"] is None and row["kind"] == "file" for row in rows)
    # Making the first edge gave ann no right at the anchor: she still may not link from the tool.
    assert _failure(await fs.mkedge(source="/bin/publish", target="/docs/a.md", edge_type="uses", authority=ANN))[
        0
    ] == (ErrorKind.permission_denied)


async def test_an_anchor_written_before_a_storage_refusal_stays() -> None:
    fs, storage = await _closed()
    batch = [
        Edge(source=Path("/docs/a.md"), target=Path("/bin/publish"), edge_type="uses"),
        Edge(source=Path("/docs/nope.md"), target=Path("/docs/a.md"), edge_type="uses"),
    ]
    assert _failure(await fs.mkedge(batch, authority=SYSTEM))[0] == ErrorKind.not_found
    assert [row["path"] for row in await _anchors(storage)] == [ANCHOR]
    writes = _spy(storage, "write")
    assert (await fs.mkedge(batch[:1], authority=SYSTEM)).success
    assert writes == []


def test_a_refusal_at_an_anchor_names_the_tool_and_not_the_meta_root() -> None:
    ends = [ToolEnd(Path("/bin/publish"), Path(ANCHOR), "target")]
    answer: Rows[EdgeChange] = Rows(
        ops=("mkedge",),
        errors=[
            classified(ErrorKind.not_found, Path("/.vfs"), target=Path(ANCHOR)),
            classified(ErrorKind.not_found, Path("/.vfs/bin")),
            classified(ErrorKind.permission_denied, Path(ANCHOR)),
            classified(ErrorKind.not_found, Path("/docs")),
            classified(ErrorKind.not_found, Path("/.vfs/bin/other")),
        ],
    )
    faced = at_face(answer, ends)
    assert [str(error.path) for error in faced.errors] == [
        "/bin/publish",
        "/bin/publish",
        "/bin/publish",
        "/docs",
        "/bin/other",
    ]
    assert faced.errors[0].data is not None and faced.errors[0].data["vfs.target"] == "/bin/publish"


# ---------------------------------------------------------------------------
# The other gates of the root mount
# ---------------------------------------------------------------------------


async def test_a_policy_is_shown_the_tools_path_as_an_end() -> None:
    seen: list[tuple[str, str]] = []

    @policy
    async def watch(step: MkedgeStep) -> Decision:
        seen.append((str(step.source), str(step.target)))
        return Decision.allow()

    fs, _storage = await _closed()
    assert (await fs.grant("/bin/grep", "ann", "list", authority=SYSTEM)).success
    fs.add_policy(watch)
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/grep", edge_type="uses", authority=ANN)).success
    assert seen == [("/docs/a.md", "/bin/grep")]


async def test_a_root_that_masks_mkedge_makes_no_edge_at_a_tool() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, deny_ops=frozenset({"mkedge"}))
    fs.add_tool(publish)
    assert (await fs.write(path="/docs/a.md", content="a", parents=True, authority=SYSTEM)).success
    masked = await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=SYSTEM)
    assert _failure(masked)[0] == ErrorKind.unsupported
    assert (await storage.stat(path=Path(ANCHOR), authority=SYSTEM)).rows == ()


async def test_an_anchor_made_through_a_session_is_no_change_of_the_session() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, log=False)
    fs.add_tool(publish)
    assert (await fs.write(path="/a.md", content="a", authority=SYSTEM)).success
    session = await fs.session("thread-7", authority=SYSTEM)
    await session.start_turn("msg_1")
    writes, edges = _spy(storage, "write"), _spy(storage, "mkedge")
    assert (await session.mkedge(source="/a.md", target="/bin/publish", edge_type="uses")).success
    assert [call.get("filing") for call in writes] == [None]
    assert [call["entries"][0].path for call in writes] == [ANCHOR]
    assert len(edges) == 1 and edges[0]["filing"] is not None
    table = storage._host.tables.session_changes
    async with storage._host.session_factory() as reader:
        noted = (await reader.execute(select(table.c.path))).scalars().all()
    assert ANCHOR not in noted and "/.vfs/bin" not in noted
    # A rewind of the turn is not blocked by the anchor, and leaves the anchor and the edge.
    rewound = await session.rewind(before_turn="msg_1", files=True)
    assert rewound.edges == 1 and rewound.files is not None and rewound.files.success, rewound.files
    assert (await storage.stat(path=Path(ANCHOR), authority=SYSTEM)).rows != ()
    walked = await fs.traverse("outbound", "/a.md", authority=SYSTEM)
    assert _walked(walked)[0] == {"/a.md": 0, "/bin/publish": 1}
    await fs.close()


class _GrantsNoRungs:
    """A root that keeps grants and cannot answer ``rungs_at``; it records each verb it is sent."""

    name = "grants-no-rungs"
    description = "Storage keeping grants it cannot read back."

    def __init__(self) -> None:
        self.sent: list[str] = []

    def capabilities(self) -> frozenset[Op]:
        return frozenset({"read", "stat", "ls", "tree", "glob", "grep", "write", "mkedge", "grant"})

    async def read(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("read")
        return Rows(ops=("read",))

    async def stat(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("stat")
        return Rows(ops=("stat",))

    async def ls(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("ls")
        return Rows(ops=("ls",))

    async def tree(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("tree")
        return Rows(ops=("tree",))

    async def glob(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("glob")
        return Rows(ops=("glob",))

    async def grep(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("grep")
        return Rows(ops=("grep",))

    async def write(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("write")
        return Rows(ops=("write",))

    async def mkedge(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("mkedge")
        return Rows(ops=("mkedge",))

    async def grant(self, **_kwargs: Any) -> Rows[Any]:
        self.sent.append("grant")
        return Rows(ops=("grant",))


async def test_a_root_whose_grants_cannot_be_read_refuses_a_tool_end() -> None:
    opaque = _GrantsNoRungs()
    fs = AsyncVirtualFileSystem(storage=opaque)
    fs.add_tool(publish)
    refused = await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=ANN)
    assert _failure(refused) == (ErrorKind.unsupported, "/")
    assert "write" not in opaque.sent and "mkedge" not in opaque.sent
    await fs.close()


async def test_an_anchor_the_root_cannot_write_refuses_the_batch(monkeypatch: MonkeyPatch) -> None:
    fs, storage = await _closed()
    assert (await fs.grant("/bin/grep", "ann", "list", authority=SYSTEM)).success
    made = _spy(storage, "mkedge")

    async def unwritable(**kwargs: Any) -> Rows[Change]:
        del kwargs
        return Rows[Change](ops=("write",), errors=[classified(ErrorKind.unavailable, Path("/"))])

    monkeypatch.setattr(storage, "write", unwritable)
    refused = await fs.mkedge(source="/docs/a.md", target="/bin/grep", edge_type="uses", authority=ANN)
    assert _failure(refused)[0] == ErrorKind.unavailable and made == []


# ---------------------------------------------------------------------------
# The walk
# ---------------------------------------------------------------------------


def _walked(graph: Graph) -> tuple[dict[str, int], list[tuple[str, str, str]]]:
    """A walk's nodes by path with their depth, and its edges by source, type and target."""
    assert graph.success, graph.errors
    nodes = {str(node.path): node.depth for node in graph.nodes}
    return nodes, sorted((str(edge.source), edge.type, str(edge.target)) for edge in graph.edges)


async def test_an_edge_links_a_file_and_a_tool_and_a_walk_finds_each() -> None:
    fs, _storage = await _closed()
    assert (await fs.grant("/bin/publish", "ann", "read", authority=SYSTEM)).success
    edge: dict[str, Any] = {"source": "/docs/a.md", "target": "/bin/publish", "edge_type": "uses"}
    assert (await fs.mkedge(**edge, authority=ANN)).success
    uses = [("/docs/a.md", "uses", "/bin/publish")]
    outbound = await fs.traverse("outbound", "/docs/a.md", authority=ANN)
    assert _walked(outbound) == ({"/docs/a.md": 0, "/bin/publish": 1}, uses)
    inbound = await fs.traverse("inbound", "/bin/publish", authority=ANN)
    assert _walked(inbound) == ({"/bin/publish": 0, "/docs/a.md": 1}, uses)
    assert (await fs.rmedge(**edge, authority=ANN)).rows[0].status == "deleted"
    assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=ANN)) == ({"/docs/a.md": 0}, [])
    assert _walked(await fs.traverse("inbound", "/bin/publish", authority=ANN)) == ({"/bin/publish": 0}, [])


def _delegated(name: str) -> Any:
    """A method that sends its keywords to the same method of the wrapped storage."""

    async def call(self: _NoGrants, **kwargs: Any) -> Any:
        if name in ("mkedge", "traverse"):
            self.edges.append(kwargs)
        return await getattr(self.inner, name)(**kwargs)

    return call


class _NoGrants:
    """A root that keeps no grants: an in-memory storage with no grant verb and no rights question."""

    name = "no-grants"
    description = "Storage that keeps no grants."

    def __init__(self) -> None:
        self.inner = InMemoryStorage()
        self.edges: list[dict[str, Any]] = []

    def capabilities(self) -> frozenset[str]:
        return self.inner.capabilities() - GRANT_OPS

    read = _delegated("read")
    stat = _delegated("stat")
    ls = _delegated("ls")
    tree = _delegated("tree")
    glob = _delegated("glob")
    grep = _delegated("grep")
    write = _delegated("write")
    edit = _delegated("edit")
    delete = _delegated("delete")
    restore = _delegated("restore")
    destroy = _delegated("destroy")
    mkdir = _delegated("mkdir")
    move = _delegated("move")
    copy = _delegated("copy")
    mkedge = _delegated("mkedge")
    rmedge = _delegated("rmedge")
    traverse = _delegated("traverse")

    async def close(self) -> None:
        await self.inner.close()


async def test_a_root_that_keeps_no_grants_links_and_walks_a_tool_with_nothing_held() -> None:
    plain = _NoGrants()
    fs = AsyncVirtualFileSystem(storage=cast("Any", plain))
    fs.add_tool(publish)
    assert (await fs.write(path="/docs/a.md", content="a", parents=True, authority=SYSTEM)).success
    for tool_path in ("/bin/grep", "/bin/publish"):
        linked = await fs.mkedge(source="/docs/a.md", target=tool_path, edge_type="uses", authority=ANN)
        assert linked.success, linked.errors
    walked = await fs.traverse("outbound", "/docs/a.md", authority=ANN)
    assert _walked(walked)[0] == {"/docs/a.md": 0, "/bin/grep": 1, "/bin/publish": 1}
    assert plain.edges and all("held" not in call for call in plain.edges)
    await fs.close()
    # A root that keeps grants it cannot read refuses the tool end and writes no anchor.
    opaque = _GrantsNoRungs()
    closed = AsyncVirtualFileSystem(storage=opaque)
    refused = await closed.mkedge(source="/docs/a.md", target="/bin/grep", edge_type="uses", authority=ANN)
    assert _failure(refused) == (ErrorKind.unsupported, "/")
    assert "write" not in opaque.sent
    await closed.close()


async def test_a_dressed_node_carries_the_columns_named() -> None:
    fs, _storage = await _closed()
    assert (await fs.grant("/bin/publish", "ann", "read", authority=SYSTEM)).success
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=ANN)).success
    columns = frozenset({"size_bytes", "mime_type"})
    walked = await fs.traverse("outbound", "/docs/a.md", columns=columns, authority=ANN)
    node = next(node for node in walked.nodes if node.path == "/bin/publish")
    stat = (await fs.stat("/bin/publish", columns=columns, authority=ANN)).rows[0]
    assert node.populated == stat.populated | {"depth"}
    assert {name: getattr(node, name) for name in stat.populated} == {
        name: getattr(stat, name) for name in stat.populated
    }
    assert node.depth == 1 and node.version is None


async def test_a_hidden_tool_leaves_no_trace_in_a_walk() -> None:
    async def world(with_tool: bool) -> tuple[AsyncVirtualFileSystem, SQLiteStorage]:
        storage = SQLiteStorage(path=":memory:")
        fs = AsyncVirtualFileSystem(storage=storage)
        for path in ("/docs/a.md", "/docs/c.md"):
            assert (await fs.write(path=path, content=path, parents=True, authority=SYSTEM)).success
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.grant("/docs", "ann", "contribute", authority=SYSTEM)).success
        if with_tool:
            fs.add_tool(publish)
            assert (await fs.grant("/docs", "ben", "contribute", authority=SYSTEM)).success
            assert (await fs.grant("/bin/publish", "ben", "contribute", authority=SYSTEM)).success
            for source, target in (("/docs/a.md", "/bin/publish"), ("/bin/publish", "/docs/c.md")):
                assert (await fs.mkedge(source=source, target=target, edge_type="uses", authority=BEN)).success
        return fs, storage

    shown, hidden = await world(False), await world(True)
    for method in ("outbound", "inbound", "neighborhood", "meet"):
        for depth in (1, 2):
            seeds = ("/docs/a.md", "/docs/c.md") if method == "meet" else ("/docs/a.md",)
            answers = []
            for fs, storage in (shown, hidden):
                statements = recorded_statements(storage)
                walked = await fs.traverse(method, paths=seeds, depth=depth, authority=ANN)
                answers.append((_walked(walked), [(e.kind, e.path) for e in walked.errors], len(statements)))
            assert answers[0] == answers[1], (method, depth)
    for fs, _storage in (shown, hidden):
        await fs.close()


async def test_a_node_reached_only_through_a_removed_tool_is_removed() -> None:
    fs, _storage = await _closed()
    fs.add_tool(deploy)
    assert (await fs.write(path="/docs/c.md", content="c", authority=SYSTEM)).success
    assert (await fs.grant("/bin", "ann", "list", authority=SYSTEM)).success
    for source, target in (("/docs/a.md", "/bin/deploy"), ("/bin/deploy", "/docs/c.md")):
        assert (await fs.mkedge(source=source, target=target, edge_type="uses", authority=SYSTEM)).success
    through = await fs.traverse("outbound", "/docs/a.md", depth=3, authority=ANN)
    assert _walked(through)[0] == {"/docs/a.md": 0, "/bin/deploy": 1, "/docs/c.md": 2}
    await fs.remove_tool("deploy")
    assert _walked(await fs.traverse("outbound", "/docs/a.md", depth=3, authority=ANN)) == ({"/docs/a.md": 0}, [])
    assert _walked(await fs.traverse("meet", paths=("/docs/a.md", "/docs/c.md"), authority=ANN)) == ({}, [])
    # A second route that passes no tool keeps the far file, at that route's distance.
    for source, target in (("/docs/a.md", "/docs/b.md"), ("/docs/b.md", "/docs/c.md")):
        assert (await fs.mkedge(source=source, target=target, edge_type="cites", authority=SYSTEM)).success
    around = await fs.traverse("outbound", "/docs/a.md", depth=3, authority=ANN)
    assert _walked(around) == (
        {"/docs/a.md": 0, "/docs/b.md": 1, "/docs/c.md": 2},
        [("/docs/a.md", "cites", "/docs/b.md"), ("/docs/b.md", "cites", "/docs/c.md")],
    )
    back = await fs.traverse("inbound", "/docs/c.md", depth=3, authority=ANN)
    assert _walked(back)[0] == {"/docs/c.md": 0, "/docs/b.md": 1, "/docs/a.md": 2}
    fs.add_tool(deploy)
    rejoined = await fs.traverse("meet", paths=("/docs/a.md", "/docs/c.md"), depth=3, authority=ANN)
    assert "/bin/deploy" in _walked(rejoined)[0]


async def test_a_meeting_only_through_a_removed_tool_is_none() -> None:
    fs, _storage = await _closed()
    fs.add_tool(deploy)
    assert (await fs.grant("/bin", "ann", "list", authority=SYSTEM)).success
    for path in ("/docs/c.md", "/docs/e.md"):
        assert (await fs.write(path=path, content=path, authority=SYSTEM)).success
    links = (("/docs/a.md", "/docs/b.md"), ("/docs/b.md", "/docs/c.md"), ("/docs/c.md", "/bin/deploy"))
    for source, target in (*links, ("/bin/deploy", "/docs/e.md")):
        assert (await fs.mkedge(source=source, target=target, edge_type="uses", authority=SYSTEM)).success
    seeds = ("/docs/a.md", "/docs/c.md", "/docs/e.md")
    assert "/docs/e.md" in _walked(await fs.traverse("meet", paths=seeds, depth=3, authority=ANN))[0]
    await fs.remove_tool("deploy")
    met = await fs.traverse("meet", paths=seeds, depth=3, authority=ANN)
    assert _walked(met) == (
        {"/docs/a.md": 0, "/docs/b.md": 1, "/docs/c.md": 0},
        [("/docs/a.md", "uses", "/docs/b.md"), ("/docs/b.md", "uses", "/docs/c.md")],
    )


async def test_a_tools_node_is_its_row_by_rung() -> None:
    fs, _storage = await _closed()
    measured = Edge(source=Path("/docs/a.md"), target=Path("/bin/publish"), edge_type="uses", weight=0.5, distance=2.0)
    assert (await fs.mkedge([measured], authority=SYSTEM)).success
    assert (await fs.grant("/bin/publish", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/docs", "ben", "read", authority=SYSTEM)).success
    assert (await fs.grant("/bin/publish", "ben", "list", authority=SYSTEM)).success
    read = await fs.traverse("outbound", "/docs/a.md", authority=ANN)
    manual = next(node for node in read.nodes if node.path == "/bin/publish")
    assert manual.depth == 1 and manual.mime_type == "text/plain" and manual.size_bytes
    assert [(edge.weight, edge.distance) for edge in read.edges] == [(0.5, 2.0)]
    listed = await fs.traverse("outbound", "/docs/a.md", authority=BEN)
    bare = next(node for node in listed.nodes if node.path == "/bin/publish")
    assert bare.depth == 1 and bare.populated == frozenset({"path", "kind", "depth"})
    assert [(edge.type, edge.weight, edge.distance) for edge in listed.edges] == [("uses", None, None)]


async def test_an_edge_to_a_bare_tool_loses_a_measure_the_storage_answered() -> None:
    # A posture changed between the storage's judgement and the kernel's can leave a measure the rung withholds.
    fs, _storage = await _closed()
    assert (await fs.grant("/bin/publish", "ben", "list", authority=SYSTEM)).success
    answered = Graph(
        ops=("traverse",),
        nodes=(Node(path=Path("/docs/a.md"), kind="file", depth=0), Node(path=Path(ANCHOR), kind="file", depth=1)),
        edges=(EdgeRow(source=Path("/docs/a.md"), type="uses", target=Path(ANCHOR), weight=0.5, distance=2.0),),
    )
    with fs._tools(BEN) as tools:
        root = fs._mounts[Path("/")]
        shown = await shown_walk(tools, root, answered, seeds=(), proven={}, method="outbound", columns=None, who=BEN)
    assert [(str(edge.target), edge.weight, edge.distance) for edge in shown.edges] == [("/bin/publish", None, None)]


async def test_a_seed_at_a_tool() -> None:
    fs, _storage = await _closed()
    assert (await fs.grant("/bin/publish", "ann", "list", authority=SYSTEM)).success
    assert (await fs.grant("/bin/grep", "ann", "list", authority=SYSTEM)).success
    lone = await fs.traverse("outbound", "/bin/publish", authority=ANN)
    assert _walked(lone) == ({"/bin/publish": 0}, [])
    nowhere = await fs.traverse("outbound", "/bin/nope", authority=ANN)
    hidden = await fs.traverse("outbound", "/bin/publish", authority=BEN)
    assert _failure(nowhere) == (ErrorKind.not_found, "/bin/nope")
    assert _failure(hidden) == (ErrorKind.not_found, "/bin/publish")
    assert nowhere.nodes == hidden.nodes == ()
    assert _failure(await fs.traverse("outbound", "/bin/publish", authority=ANON)) == (
        ErrorKind.unauthenticated,
        "/bin/publish",
    )
    malformed = await fs.traverse("outbound", paths=("/bin/grep", "/docs/a\x00.md"), authority=ANN)
    assert _failure(malformed)[0] == ErrorKind.invalid
    word = await fs.traverse("inbound", paths=("/bin/grep", "/docs/a.md"), authority=ANN)
    assert _walked(word)[0] == {"/bin/grep": 0, "/docs/a.md": 0}


async def test_a_seed_beneath_the_meta_root_is_refused_at_the_path_sent() -> None:
    fs, _storage = await _closed()
    assert (await fs.grant("/bin/publish", "ann", "list", authority=SYSTEM)).success
    for seed in ("/.vfs/bin/publish", "/.vfs/mcp/s/tools/t", "/.vfs/bin"):
        for who in (SYSTEM, ANN):
            walked = await fs.traverse("outbound", seed, authority=who)
            assert _failure(walked) == (ErrorKind.invalid, seed), (seed, who)
    beside = await fs.traverse("outbound", paths=("/bin/publish", "/.vfs/bin/publish"), authority=ANN)
    assert _failure(beside) == (ErrorKind.invalid, "/.vfs/bin/publish")


async def test_a_seed_at_a_tool_on_a_root_whose_grants_cannot_be_read_is_refused() -> None:
    opaque = _GrantsNoRungs()
    fs = AsyncVirtualFileSystem(storage=opaque)
    walked = await fs.traverse("outbound", "/bin/grep", authority=ANN)
    assert _failure(walked) == (ErrorKind.unsupported, "/")
    await fs.close()
    assert _failure(await fs.traverse("outbound", "/bin/grep", authority=ANN))[0] == ErrorKind.backend_unavailable


async def test_a_walk_with_no_tool_asks_no_rights_question() -> None:
    fs, storage = await _closed()
    assert (await fs.mkedge(source="/docs/a.md", target="/docs/b.md", edge_type="cites", authority=SYSTEM)).success
    asked = _spy(storage, "rungs_at")
    assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=ANN))[0] == {"/docs/a.md": 0, "/docs/b.md": 1}
    assert asked == []
    assert (await fs.grant("/bin/publish", "ann", "list", authority=SYSTEM)).success
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=SYSTEM)).success
    asked.clear()
    walked = await fs.traverse("outbound", "/docs/a.md", authority=ANN)
    assert "/bin/publish" in _walked(walked)[0] and len(asked) == 1


async def test_an_edge_outlives_its_tool_and_returns_with_the_name() -> None:
    fs, _storage = await _closed()
    fs.add_tool(deploy)
    assert (await fs.grant("/bin/deploy", "ann", "contribute", authority=SYSTEM)).success
    edge: dict[str, Any] = {"source": "/bin/deploy", "target": "/docs/a.md", "edge_type": "uses"}
    assert (await fs.mkedge(**edge, authority=ANN)).success
    assert (await fs.mkedge(source="/docs/b.md", target="/bin/deploy", edge_type="uses", authority=ANN)).success
    await fs.remove_tool("deploy")
    assert _walked(await fs.traverse("inbound", "/docs/a.md", authority=ANN)) == ({"/docs/a.md": 0}, [])
    assert _failure(await fs.mkedge(**edge, authority=ANN)) == (ErrorKind.not_found, "/bin/deploy")
    assert [row.status for row in (await fs.rmedge(**edge, authority=ANN)).rows] == ["deleted"]
    fs.add_tool(deploy)
    left = await fs.traverse("outbound", "/docs/b.md", authority=ANN)
    assert _walked(left) == ({"/docs/b.md": 0, "/bin/deploy": 1}, [("/docs/b.md", "uses", "/bin/deploy")])


async def test_an_anchor_is_shown_by_no_verb() -> None:
    fs, _storage = await _closed()
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=SYSTEM)).success
    answers: list[Rows[Any]] = [
        await fs.stat("/bin/publish", authority=SYSTEM),
        await fs.ls("/bin", authority=SYSTEM),
        await fs.tree("/", authority=SYSTEM),
        await fs.read("/bin/publish", authority=SYSTEM),
        await fs.glob("**", paths=("/bin",), authority=SYSTEM),
        await fs.glob("**", authority=SYSTEM),
        await fs.grep("Publish", paths=("/bin",), authority=SYSTEM),
        await fs.search("publish", authority=SYSTEM),
    ]
    for answer in answers:
        for row in answer.rows:
            assert not str(row.path).startswith("/.vfs"), row
            if row.path == "/bin/publish":
                assert getattr(row, "version", None) is None, row


async def test_a_moved_file_keeps_its_edge_to_a_tool() -> None:
    fs, _storage = await _closed()
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=SYSTEM)).success
    assert (await fs.move("/docs/a.md", "/docs/z.md", authority=SYSTEM)).success
    walked = await fs.traverse("inbound", "/bin/publish", authority=SYSTEM)
    assert _walked(walked) == ({"/bin/publish": 0, "/docs/z.md": 1}, [("/docs/z.md", "uses", "/bin/publish")])


async def test_a_deleted_file_hides_its_edge_and_a_restore_returns_it() -> None:
    fs, _storage = await _closed()
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=SYSTEM)).success
    assert (await fs.delete("/docs/a.md", authority=SYSTEM)).success
    assert _walked(await fs.traverse("inbound", "/bin/publish", authority=SYSTEM)) == ({"/bin/publish": 0}, [])
    assert (await fs.restore("/docs/a.md", authority=SYSTEM)).success
    walked = await fs.traverse("inbound", "/bin/publish", authority=SYSTEM)
    assert _walked(walked)[0] == {"/bin/publish": 0, "/docs/a.md": 1}


@pytest.mark.slow
@pytest.mark.parametrize("engine", ENGINES)
async def test_a_batch_of_ten_thousand_edges_to_tools_asks_one_rights_question(engine: str, tmp_path: FsPath) -> None:
    async with engine_fs(engine, tmp_path) as (fs, storage):
        fs.add_tool(publish)
        files = [Entry(path=Path(f"/docs/{n}.md"), content="x") for n in range(10_000)]
        assert (await fs.write(entries=files, parents=True, authority=SYSTEM)).success
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.grant("/docs", "ann", "contribute", authority=SYSTEM)).success
        assert (await fs.grant("/bin", "ann", "list", authority=SYSTEM)).success
        asked, writes = _spy(storage, "rungs_at"), _spy(storage, "write")
        batch = [
            Edge(source=f.path, target=Path("/bin/publish" if n % 2 else "/bin/grep"), edge_type="uses")
            for n, f in enumerate(files)
        ]
        made = await fs.mkedge(batch, authority=ANN)
        assert made.success, made.errors[:3]
        assert len(made.rows) == 10_000
        assert len(asked) == 1 and len(writes) == 1


async def test_a_lone_seed_stands_where_an_anchored_one_would() -> None:
    # The storage orders a walk's nodes by depth and address; a seed with no anchor is placed by the same key.
    walks: list[list[list[str]]] = []
    for anchored in (False, True):
        fs, _storage = await _closed()
        assert (await fs.grant("/bin/publish", "ann", "list", authority=SYSTEM)).success
        if anchored:
            edge: dict[str, Any] = {"source": "/docs/b.md", "target": "/bin/publish", "edge_type": "uses"}
            assert (await fs.mkedge(**edge, authority=ANN)).success
            assert (await fs.rmedge(**edge, authority=ANN)).success
        orders = []
        for seeds in (["/bin/publish", "/docs/a.md"], ["/docs/a.md", "/bin/publish"]):
            walked = await fs.traverse("outbound", paths=seeds, authority=ANN)
            assert walked.success, walked.errors
            orders.append([str(node.path) for node in walked.nodes])
        walks.append(orders)
    assert walks[0] == walks[1] == [["/bin/publish", "/docs/a.md"]] * 2
