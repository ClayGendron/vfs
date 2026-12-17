"""Edges at a tool's path: what a tool end needs, the anchor the kernel writes, and the answer at the face."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from vfs import AsyncVirtualFileSystem, Authority, Change, Decision, Edge, InMemoryStorage, Principal, policy, tool
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, classified
from vfs.steps import MkedgeStep
from vfs.tool_edges import TOOL_END_DETAIL, ToolEnd, at_face

if TYPE_CHECKING:
    from pytest import MonkeyPatch

    from vfs.models import EdgeChange
    from vfs.ops import Op

SYSTEM = Authority.system()
ANON = Authority.anonymous()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
ANCHOR = "/.vfs/bin/publish"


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


def _spy(storage: InMemoryStorage, name: str) -> list[dict[str, Any]]:
    """The keywords of every call of the storage's *name*, which still runs."""
    calls: list[dict[str, Any]] = []
    method = getattr(storage, name)

    async def spied(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return await method(**kwargs)

    setattr(storage, name, spied)
    return calls


def _failure(result: Rows[Any]) -> tuple[ErrorKind | str, str | None]:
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
    fs.remove_tool("deploy")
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


async def test_a_named_caller_links_a_shipped_word_on_a_closed_root() -> None:
    fs, storage = await _closed()
    made = _spy(storage, "mkedge")
    edge: dict[str, Any] = {"source": "/docs/a.md", "target": "/bin/grep", "edge_type": "uses"}
    linked = await fs.mkedge(**edge, authority=ANN)
    assert linked.success, linked.errors
    assert str(linked.rows[0].target) == "/bin/grep"
    assert made[-1]["held"] == frozenset({Path("/.vfs/bin/grep")})
    from_word = await fs.mkedge(source="/bin/grep", target="/docs/b.md", edge_type="uses", authority=ANN)
    assert from_word.success, from_word.errors
    assert (await fs.rmedge(**edge, authority=ANN)).rows[0].status == "deleted"
    # The word is held by the catalogue, and a host's tool beside it is not.
    assert _failure(await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=ANN)) == (
        ErrorKind.not_found,
        "/bin/publish",
    )
    assert _failure(await fs.mkedge(**edge, authority=ANON)) == (ErrorKind.unauthenticated, "/bin/grep")


async def test_a_short_spelling_is_its_own_end() -> None:
    fs, storage = await _closed()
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
    made = _spy(storage, "mkedge")

    async def unwritable(**kwargs: Any) -> Rows[Change]:
        del kwargs
        return Rows[Change](ops=("write",), errors=[classified(ErrorKind.unavailable, Path("/"))])

    monkeypatch.setattr(storage, "write", unwritable)
    refused = await fs.mkedge(source="/docs/a.md", target="/bin/grep", edge_type="uses", authority=ANN)
    assert _failure(refused)[0] == ErrorKind.unavailable and made == []
