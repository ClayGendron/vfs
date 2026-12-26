"""Edges at a connected server's tool: the end proven against the server's list, its anchor, and the walk."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, cast

from sqlalchemy import select

from tests.mcp_servers.test_directory import FakeOwner
from tests.support.mcp_http import RecordingServer
from tests.support.per_caller import CountingStore, HeldServer, list_by_caller
from vfs import AsyncVirtualFileSystem, Authority, Decision, Entry, InMemoryStorage, MkedgeStep, Principal, policy
from vfs.mcp_servers import owner as owner_module
from vfs.mcp_servers import transport as transport_module
from vfs.mcp_servers.snapshot import build_snapshot
from vfs.models import Change, Edge
from vfs.paths import Path
from vfs.results import ErrorKind, Graph, Outcome, Rows, Rungs, Severity, classified
from vfs.tool_edges import TOOL_END_DETAIL

if TYPE_CHECKING:
    from collections.abc import Sequence

    import pytest

    from vfs.mcp_servers.snapshot import ServerSnapshot

SYSTEM = Authority.system()
ANON = Authority.anonymous()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
TOOL = "/mcp/maps/tools/geocode"
ANNS = "/mcp/mail/tools/t-ann"


def _snapshot(*tools: str) -> ServerSnapshot:
    """A server ``maps`` that lists *tools*, one prompt and one resource."""
    return build_snapshot(
        server="maps",
        tools=tuple(
            {"name": name, "description": f"{name} a place.", "inputSchema": {"type": "object"}} for name in tools
        ),
        resources=({"uri": "maps://legend", "name": "legend", "mimeType": "text/plain"},),
        templates=(),
        prompts=({"name": "route", "description": "Plan a route."},),
        taken_at=100.0,
        min_ttl_ms=0,
    )


async def _closed() -> tuple[AsyncVirtualFileSystem, InMemoryStorage, FakeOwner]:
    """A closed root with a static server ``maps``, two files, and ann granted ``contribute`` at ``/docs``."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    owner = FakeOwner(_snapshot("geocode", "distance"))
    cast("Any", fs._mcp.servers)[owner.name] = owner
    for path in ("/docs/a.md", "/docs/b.md"):
        assert (await fs.write(path=path, content=path, parents=True, authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/docs", "ann", "contribute", authority=SYSTEM)).success
    return fs, storage, owner


async def _anchors(storage: InMemoryStorage) -> list[str]:
    """Every stored file beneath ``/.vfs/mcp``, read straight from the table."""
    entry = storage._host.tables.entry
    # The store has one connection: a statistics pass still open on it refuses this one its transaction.
    await storage._host.settle_statistics()
    async with storage._host.engine.connect() as conn:
        found = await conn.execute(select(entry.c.path).where(entry.c.path.like("/.vfs/mcp/%"), entry.c.kind == "file"))
        return [str(row.path) for row in found]


def _failure(result: Outcome) -> tuple[ErrorKind | str, str | None]:
    assert result.success is False, result
    return result.errors[0].kind, None if result.errors[0].path is None else str(result.errors[0].path)


def _walked(graph: Graph) -> tuple[dict[str, int], list[tuple[str, str, str]]]:
    assert graph.success, graph.errors
    nodes = {str(node.path): node.depth for node in graph.nodes}
    return nodes, sorted((str(edge.source), edge.type, str(edge.target)) for edge in graph.edges)


async def test_a_servers_tool_is_an_end() -> None:
    fs, storage, owner = await _closed()
    edge: dict[str, Any] = {"source": "/docs/a.md", "target": TOOL, "edge_type": "uses"}
    # A tool the caller may not list is one no tool has; nothing is stored.
    assert _failure(await fs.mkedge(**edge, authority=ANN)) == (ErrorKind.not_found, TOOL)
    assert await _anchors(storage) == []
    assert (await fs.grant("/mcp/maps", "ann", "list", authority=SYSTEM)).success
    made = await fs.mkedge(**edge, authority=ANN)
    assert made.success, made.errors
    assert [(str(row.source), str(row.target)) for row in made.rows] == [("/docs/a.md", TOOL)]
    assert await _anchors(storage) == ["/.vfs/mcp/maps/tools/geocode"]
    # list is a target and never a source.
    from_tool: dict[str, Any] = {"source": TOOL, "target": "/docs/b.md", "edge_type": "uses"}
    assert _failure(await fs.mkedge(**from_tool, authority=ANN)) == (ErrorKind.permission_denied, TOOL)
    # Every other path of /mcp is no end, and a name the server does not list is absent.
    for other in (
        "/mcp",
        "/mcp/maps",
        "/mcp/maps/tools",
        "/mcp/maps/prompts/route",
        "/mcp/maps/resources/index",
        f"{TOOL}/deeper",
    ):
        refused = await fs.mkedge(source="/docs/a.md", target=other, edge_type="uses", authority=ANN)
        assert _failure(refused) == (ErrorKind.invalid, other)
        assert refused.errors[0].message.endswith(TOOL_END_DETAIL)
    for absent in ("/mcp/maps/tools/nope", "/mcp/ghost/tools/geocode"):
        refused = await fs.mkedge(source="/docs/a.md", target=absent, edge_type="uses", authority=SYSTEM)
        assert _failure(refused) == (ErrorKind.not_found, absent)
    assert _failure(await fs.mkedge(**edge, authority=ANON)) == (ErrorKind.unauthenticated, TOOL)
    # The walk each way, the tool shown as a bare row at list and as its manual's row at read.
    uses = [("/docs/a.md", "uses", TOOL)]
    outbound = await fs.traverse("outbound", "/docs/a.md", authority=ANN)
    assert _walked(outbound) == ({"/docs/a.md": 0, TOOL: 1}, uses)
    bare = next(node for node in outbound.nodes if node.path == TOOL)
    assert bare.populated == frozenset({"path", "kind", "depth"})
    assert _walked(await fs.traverse("inbound", TOOL, authority=ANN)) == ({TOOL: 0, "/docs/a.md": 1}, uses)
    assert (await fs.grant(TOOL, "ann", "read", authority=SYSTEM)).success
    columns = frozenset({"size_bytes", "mime_type", "executable"})
    dressed = await fs.traverse("outbound", "/docs/a.md", columns=columns, authority=ANN)
    node = next(node for node in dressed.nodes if node.path == TOOL)
    stat = (await fs.stat(TOOL, columns=columns, authority=ANN)).rows[0]
    assert node.populated == stat.populated | {"depth"}
    assert {name: getattr(node, name) for name in stat.populated} == {
        name: getattr(stat, name) for name in stat.populated
    }
    # A caller who may not list the tool is shown nothing of it, as a seed or as a node.
    assert (await fs.grant("/docs", "ben", "read", authority=SYSTEM)).success
    assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=BEN)) == ({"/docs/a.md": 0}, [])
    assert _failure(await fs.traverse("outbound", TOOL, authority=BEN)) == (ErrorKind.not_found, TOOL)
    # A tool the snapshot no longer lists is in no walk, and the edge returns with the name.
    owner._snapshot = _snapshot("distance")
    assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=ANN)) == ({"/docs/a.md": 0}, [])
    assert _failure(await fs.traverse("outbound", TOOL, authority=ANN)) == (ErrorKind.not_found, TOOL)
    assert _failure(await fs.mkedge(**edge, authority=ANN)) == (ErrorKind.not_found, TOOL)
    owner._snapshot = _snapshot("geocode", "distance")
    assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=ANN)) == ({"/docs/a.md": 0, TOOL: 1}, uses)
    assert [row.status for row in (await fs.rmedge(**edge, authority=ANN)).rows] == ["deleted"]
    await fs.close()


async def test_a_servers_tool_and_a_file_of_another_mount_are_cross_mount() -> None:
    fs, storage, _owner = await _closed()
    await fs.add_mount(InMemoryStorage(), "/data", authority=SYSTEM)
    assert (await fs.write(path="/data/x.md", content="x", authority=SYSTEM)).success
    for source, target in (("/data/x.md", TOOL), (TOOL, "/data/x.md")):
        crossed = await fs.mkedge(source=source, target=target, edge_type="uses", authority=SYSTEM)
        assert _failure(crossed) == (ErrorKind.cross_mount, source)
    assert await _anchors(storage) == []
    await fs.close()


async def test_a_batch_of_edges_to_a_servers_tools_asks_one_rights_question() -> None:
    fs, storage, _owner = await _closed()
    files = [Entry(path=Path(f"/docs/{n}.md"), content="x") for n in range(300)]
    assert (await fs.write(entries=files, authority=SYSTEM)).success
    assert (await fs.grant("/mcp/maps", "ann", "list", authority=SYSTEM)).success
    asked: list[int] = []
    ask = storage.rungs_at

    async def counted(*, paths: Sequence[Path], authority: Authority | None = None) -> Any:
        asked.append(len(paths))
        return await ask(paths=paths, authority=authority)

    cast("Any", storage).rungs_at = counted
    ends = (Path(TOOL), Path("/mcp/maps/tools/distance"))
    batch = [Edge(source=file.path, target=ends[n % 2], edge_type="uses") for n, file in enumerate(files)]
    made = await fs.mkedge(batch, authority=ANN)
    assert made.success and len(made.rows) == 300, made.errors[:3]
    assert len(asked) == 1
    await fs.close()


async def test_a_policy_is_shown_a_servers_tool_at_its_own_path() -> None:
    seen: list[tuple[str, str]] = []

    @policy
    async def watch(step: MkedgeStep) -> Decision:
        seen.append((str(step.source), str(step.target)))
        return Decision.allow()

    fs, _storage, _owner = await _closed()
    assert (await fs.grant(TOOL, "ann", "list", authority=SYSTEM)).success
    fs.add_policy(watch)
    assert (await fs.mkedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=ANN)).success
    assert seen == [("/docs/a.md", TOOL)]
    await fs.close()


async def test_a_servers_anchor_is_shown_by_no_verb() -> None:
    fs, storage, _owner = await _closed()
    assert (await fs.mkedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=SYSTEM)).success
    assert await _anchors(storage) == ["/.vfs/mcp/maps/tools/geocode"]
    answers: list[Rows[Any]] = [
        await fs.ls("/", authority=SYSTEM),
        await fs.tree("/", authority=SYSTEM),
        await fs.glob("**", authority=SYSTEM),
        await fs.glob("**/geocode", authority=SYSTEM),
        await fs.grep("geocode", authority=SYSTEM),
        await fs.search("geocode", authority=SYSTEM),
    ]
    for answer in answers:
        assert answer.success, answer.errors
        assert not [row for row in answer.rows if str(row.path).startswith("/.vfs")], answer.ops
    assert _failure(await fs.stat("/.vfs/mcp/maps/tools/geocode", authority=SYSTEM))[0] == ErrorKind.invalid
    await fs.close()


async def test_a_servers_tool_whose_right_is_revoked_during_a_walk_is_not_shown() -> None:
    fs, storage, _owner = await _closed()
    assert (await fs.grant("/mcp/maps", "ann", "list", authority=SYSTEM)).success
    assert (await fs.mkedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=ANN)).success
    walk = storage.traverse

    async def revoked_after(**kwargs: Any) -> Graph:
        answered = await walk(**kwargs)
        assert TOOL in {str(node.path).replace("/.vfs", "", 1) for node in answered.nodes}
        assert (await fs.revoke("/mcp/maps", "ann", authority=SYSTEM)).success
        return answered

    cast("Any", storage).traverse = revoked_after
    # The storage reached the anchor; the kernel's question, asked after the revoke, shows the lower rung.
    assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=ANN)) == ({"/docs/a.md": 0}, [])
    await fs.close()


async def test_a_walk_whose_rights_question_fails_says_so_beside_the_files_it_reached() -> None:
    """Mutant: treat every tool as hidden when no rung was answered, and answer the files as the whole walk."""
    fs, storage, _owner = await _closed()
    assert (await fs.grant("/mcp/maps", "ann", "list", authority=SYSTEM)).success
    for source, target in (("/docs/a.md", TOOL), (TOOL, "/docs/b.md")):
        assert (await fs.mkedge(source=source, target=target, edge_type="uses", authority=SYSTEM)).success
    whole = await fs.traverse("outbound", "/docs/a.md", depth=2, authority=ANN)
    assert (_walked(whole)[0], whole.errors) == ({"/docs/a.md": 0, TOOL: 1, "/docs/b.md": 2}, [])

    async def refused(**_kwargs: Any) -> Rungs:
        away = classified(ErrorKind.backend_unavailable, Path("/"), detail="the grants cannot be read")
        return Rungs(ops=("rungs_at",), errors=[away])

    cast("Any", storage).rungs_at = refused
    cut = await fs.traverse("outbound", "/docs/a.md", depth=2, authority=ANN)
    assert _walked(cut) == ({"/docs/a.md": 0}, [])
    [warning] = cut.errors
    assert (warning.kind, warning.severity, str(warning.path)) == (
        ErrorKind.backend_unavailable,
        Severity.warning,
        "/",
    )
    # No walk that reached no tool asks the question, so none carries its failure.
    assert (await fs.traverse("outbound", "/docs/b.md", authority=ANN)).errors == []
    await fs.close()


async def test_a_per_caller_servers_tool_is_proven_against_the_callers_own_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = RecordingServer()
    list_by_caller(server)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    store = CountingStore()
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mcp("mail", "https://mail.example/mcp", credentials=store)
    try:
        assert (await fs.write(path="/docs/a.md", content="a", parents=True, authority=SYSTEM)).success
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        for name in ("ann", "ben"):
            assert (await fs.grant("/docs", name, "contribute", authority=SYSTEM)).success
        assert (await fs.grant("/mcp/mail", "ann", "list", authority=SYSTEM)).success
        assert (await fs.grant(ANNS, "ben", "list", authority=SYSTEM)).success
        edge: dict[str, Any] = {"source": "/docs/a.md", "target": ANNS, "edge_type": "uses"}
        # Ann's seed at her tool is a read of its path: it opens her connection, and the tool stands alone.
        assert _walked(await fs.traverse("outbound", ANNS, authority=ANN)) == ({ANNS: 0}, [])
        assert len(server.rpc_seen("initialize")) == 1
        made = await fs.mkedge(**edge, authority=ANN)
        assert made.success, made.errors
        uses = [("/docs/a.md", "uses", ANNS)]
        assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=ANN)) == ({"/docs/a.md": 0, ANNS: 1}, uses)
        anns = fs._mcp.pools["mail"].live_owner(ANN)
        assert anns is not None
        read_by: list[object] = []
        real = vars(owner_module.ServerOwner)["snapshot"]

        def _spied(owner: owner_module.ServerOwner) -> object:
            read_by.append(owner)
            return real.__get__(owner, owner_module.ServerOwner)

        monkeypatch.setattr(owner_module.ServerOwner, "snapshot", property(_spied))
        asked = len(store.asked)
        # A walk opens nothing for a node it reaches: Ben, with no connection, is shown nothing of Ann's tool.
        assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=BEN)) == ({"/docs/a.md": 0}, [])
        assert len(store.asked) == asked and len(server.rpc_seen("initialize")) == 1
        # Ben's own end and seed open his connection, whose list holds no such tool.
        assert _failure(await fs.mkedge(**edge, authority=BEN)) == (ErrorKind.not_found, ANNS)
        assert len(server.rpc_seen("initialize")) == 2
        assert _failure(await fs.traverse("outbound", ANNS, authority=BEN)) == (ErrorKind.not_found, ANNS)
        for method in ("outbound", "neighborhood"):
            assert _walked(await fs.traverse(method, "/docs/a.md", authority=BEN)) == ({"/docs/a.md": 0}, [])
        assert anns not in read_by, "no answer to Ben read Ann's snapshot"
        # A seed or an end whose open is refused answers the refusal, at the path named.
        dave = Authority.of(Principal("dave"))
        store.none_for = {"dave"}
        assert (await fs.grant(ANNS, "dave", "list", authority=SYSTEM)).success
        assert _failure(await fs.traverse("outbound", ANNS, authority=dave)) == (ErrorKind.permission_denied, ANNS)
        assert _failure(await fs.mkedge(**edge, authority=dave)) == (ErrorKind.permission_denied, ANNS)
        # Below list at the path nothing opens, for a named caller and for one with no name.
        asked = len(store.asked)
        carol = Authority.of(Principal("carol"))
        assert (await fs.grant("/docs", "carol", "contribute", authority=SYSTEM)).success
        assert _failure(await fs.mkedge(**edge, authority=carol)) == (ErrorKind.not_found, ANNS)
        assert _failure(await fs.traverse("outbound", ANNS, authority=carol)) == (ErrorKind.not_found, ANNS)
        assert len(store.asked) == asked
        assert _failure(await fs.mkedge(**edge, authority=ANON)) == (ErrorKind.unauthenticated, ANNS)
        assert _failure(await fs.traverse("outbound", ANNS, authority=ANON)) == (ErrorKind.unauthenticated, ANNS)
        assert len(store.asked) == asked
        # Removing an edge asks the rung alone: a caller with no connection opens none and the store is not asked.
        erin = Authority.of(Principal("erin"))
        assert (await fs.grant("/docs", "erin", "contribute", authority=SYSTEM)).success
        assert (await fs.grant(ANNS, "erin", "contribute", authority=SYSTEM)).success
        opened = len(server.rpc_seen("initialize"))
        absent = await fs.rmedge(source=ANNS, target="/docs/a.md", edge_type="uses", authority=erin)
        assert absent.success and not absent.rows, absent.errors
        assert (len(store.asked), len(server.rpc_seen("initialize"))) == (asked, opened)
        assert [row.status for row in (await fs.rmedge(**edge, authority=ANN)).rows] == ["deleted"]
    finally:
        await fs.close()


async def test_an_edge_batch_opens_each_per_caller_server_once_under_one_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = HeldServer()
    list_by_caller(server)
    monkeypatch.setattr(transport_module, "build_http_transport", lambda: server)
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mcp("mail", "https://mail.example/mcp", credentials=CountingStore())
    await fs.add_mcp("cal", "https://cal.example/mcp", credentials=CountingStore())
    monkeypatch.setattr(fs, "shell_deadline_ms", lambda: 100)
    try:
        assert (await fs.write(path="/docs/a.md", content="a", parents=True, authority=SYSTEM)).success
        ends = [ANNS, "/mcp/cal/tools/t-ann", "/mcp/cal/tools/t-ann2"]
        batch = [Edge(source=Path("/docs/a.md"), target=Path(end), edge_type="uses") for end in ends]
        timed = await fs.mkedge(batch, authority=ANN)
        assert [(error.kind, str(error.path)) for error in timed.errors] == [(ErrorKind.timeout, end) for end in ends]
        await asyncio.sleep(0.05)
        assert [seen.url for seen in server.seen if "mail.example" in seen.url] == [], "the later server waits"
        assert len([seen for seen in server.seen if "cal.example" in seen.url]) == 1, "one open for two ends"
    finally:
        server.release.set()
        await fs.close()


async def test_a_hidden_servers_tool_prunes_recomputed_walks_and_meetings() -> None:
    fs, _storage, owner = await _closed()
    try:
        for path in ("/docs/c.md", "/docs/x.md", "/docs/y.md"):
            assert (await fs.write(path=path, content=path, parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/mcp/maps", "ann", "list", authority=SYSTEM)).success
        # Multiple edges sharing TOOL reuse its existing anchor; files connect both directly and through TOOL.
        edges = [
            Edge(source=Path("/docs/a.md"), target=Path("/docs/b.md"), edge_type="cites"),
            Edge(source=Path("/docs/a.md"), target=Path(TOOL), edge_type="uses"),
            Edge(source=Path(TOOL), target=Path("/docs/c.md"), edge_type="uses"),
            Edge(source=Path(TOOL), target=Path("/docs/b.md"), edge_type="uses"),
            Edge(source=Path("/docs/x.md"), target=Path(TOOL), edge_type="uses"),
            Edge(source=Path("/docs/y.md"), target=Path(TOOL), edge_type="uses"),
        ]
        assert (await fs.mkedge(edges[:2], authority=SYSTEM)).success
        assert (await fs.mkedge(edges[2:], authority=SYSTEM)).success
        # Drop geocode from the server's snapshot: the storage still reaches the anchor, so shown_walk prunes it.
        owner._snapshot = _snapshot("distance")
        # Outbound and inbound walks keep live file edges while pruning everything reached only through hidden TOOL.
        assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=ANN)) == (
            {"/docs/a.md": 0, "/docs/b.md": 1},
            [("/docs/a.md", "cites", "/docs/b.md")],
        )
        assert _walked(await fs.traverse("inbound", "/docs/b.md", authority=ANN)) == (
            {"/docs/b.md": 0, "/docs/a.md": 1},
            [("/docs/a.md", "cites", "/docs/b.md")],
        )
        # Seeds connected only through hidden TOOL no longer meet; direct meetings survive while lone seeds drop.
        assert _walked(await fs.traverse("meet", paths=["/docs/x.md", "/docs/y.md"], authority=ANN)) == ({}, [])
        assert _walked(await fs.traverse("meet", paths=["/docs/a.md", "/docs/b.md", "/docs/x.md"], authority=ANN)) == (
            {"/docs/a.md": 0, "/docs/b.md": 0},
            [("/docs/a.md", "cites", "/docs/b.md")],
        )
    finally:
        await fs.close()


async def test_servers_tool_edges_and_walks_handle_unreadable_grants_anchor_errors_and_view_seeds() -> None:
    fs, storage, _owner = await _closed()
    try:
        # Mixed refused tool seed and router view seed combines both refusals at their face paths.
        mixed = await fs.traverse("outbound", paths=["/mcp/maps/tools/nope", "/dev/null"], authority=ANON)
        assert mixed.success is False
        assert [(e.kind, str(e.path)) for e in mixed.errors] == [
            (ErrorKind.unauthenticated, "/mcp/maps/tools/nope"),
            (ErrorKind.unauthenticated, "/dev/null"),
        ]
        # rmedge on an absent /mcp edge rewrites the storage's seam target back to the tool's face address.
        missing = await fs.rmedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=SYSTEM)
        assert missing.success and not missing.rows
        assert missing.errors and missing.errors[0].data is not None
        assert missing.errors[0].data["vfs.target"] == TOOL
        # A storage error at /.vfs during rmedge is rewritten by at_face to the matching tool end's face path.
        real_rmedge = storage.rmedge

        async def _err_meta(**kwargs: Any) -> Any:
            answered = await real_rmedge(**kwargs)
            meta_err = answered.errors[0].model_copy(update={"path": Path("/.vfs")})
            return answered.model_copy(update={"errors": [meta_err]})

        cast("Any", storage).rmedge = _err_meta
        meta_rm = await fs.rmedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=SYSTEM)
        assert meta_rm.errors and str(meta_rm.errors[0].path) == TOOL
        cast("Any", storage).rmedge = real_rmedge
        # A traverse warning naming /.vfs passes through _errors_at_face with no explicit tool ends.
        real_traverse = storage.traverse

        async def _warn_seam(**kwargs: Any) -> Graph:
            answered = await real_traverse(**kwargs)
            seam_warning = (
                Outcome.model_validate(missing.model_dump()).errors[0].model_copy(update={"path": Path("/.vfs")})
            )
            return answered.model_copy(update={"errors": [*answered.errors, seam_warning]})

        cast("Any", storage).traverse = _warn_seam
        warned = await fs.traverse("outbound", "/docs/a.md", authority=SYSTEM)
        assert warned.errors and str(warned.errors[0].path) == "/.vfs"
        cast("Any", storage).traverse = real_traverse
        # An anchor write failure refuses mkedge with that error.
        real_write = storage.write

        async def _fail_anchor(**kwargs: Any) -> Any:
            entries = kwargs.get("entries") or ()
            if any(str(entry.path).startswith("/.vfs/mcp/") for entry in entries):
                err = classified(ErrorKind.backend_unavailable, Path("/.vfs/mcp/maps/tools/geocode"), detail="anchor")
                return Rows[Change](ops=("write",), errors=[err])
            return await real_write(**kwargs)

        cast("Any", storage).write = _fail_anchor
        failed_anchor = await fs.mkedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=SYSTEM)
        assert failed_anchor.success is False
        cast("Any", storage).write = real_write
    finally:
        await fs.close()

    # A root storage that keeps grants without SupportsRungsAt refuses both mkedge and traverse on /mcp tools.
    class _OpaqueGrantsStorage:
        name = "opaque"
        description = "opaque grants"

        def __init__(self, inner: InMemoryStorage) -> None:
            self.stat = inner.stat
            self.read = inner.read
            self.ls = inner.ls
            self.tree = inner.tree
            self.glob = inner.glob
            self.grep = inner.grep
            self.capabilities = inner.capabilities
            self.close = inner.close

    opaque = AsyncVirtualFileSystem(storage=cast("Any", _OpaqueGrantsStorage(InMemoryStorage())), homes=False)
    try:
        cast("Any", opaque._mcp.servers)["maps"] = FakeOwner(_snapshot("geocode"))
        mk_refused = await opaque.mkedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=ANN)
        assert _failure(mk_refused) == (ErrorKind.unsupported, "/")
        walk_refused = await opaque.traverse("outbound", TOOL, authority=ANN)
        assert _failure(walk_refused) == (ErrorKind.unsupported, "/")
    finally:
        await opaque.close()
