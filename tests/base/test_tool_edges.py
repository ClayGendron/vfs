"""Edges at a tool of ``/bin``: its entry is a file of the root storage, and an edge at it is an edge at a file."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal, tool
from vfs.results import ErrorKind, Graph, Outcome

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))


@tool
def publish(target: str) -> str:
    """Publish a report."""
    return target


@tool
def deploy(target: str) -> str:
    """Deploy a build."""
    return target


async def _closed() -> tuple[AsyncVirtualFileSystem, InMemoryStorage]:
    """A closed root with a host's tool, two files and ann granted ``contribute`` at ``/docs``."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    fs.add_tool(publish)
    for path in ("/docs/a.md", "/docs/b.md"):
        assert (await fs.write(path=path, content=path, parents=True, authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/docs", "ann", "contribute", authority=SYSTEM)).success
    return fs, storage


async def _meta_rows(storage: InMemoryStorage) -> list[str]:
    """Every stored path beneath ``/.vfs/bin``, read straight from the table."""
    entry = storage._host.tables.entry
    # The store has one connection: a statistics pass still open on it refuses this one its transaction.
    await storage._host.settle_statistics()
    async with storage._host.engine.connect() as conn:
        found = await conn.execute(select(entry.c.path).where(entry.c.path.like("/.vfs/bin%")))
        return [row.path for row in found]


def _walked(graph: Graph) -> tuple[dict[str, int], list[tuple[str, str, str]]]:
    assert graph.success, graph.errors
    nodes = {str(node.path): node.depth for node in graph.nodes}
    edges = sorted((str(edge.source), edge.type, str(edge.target)) for edge in graph.edges)
    return nodes, edges


def _failure(result: Outcome) -> tuple[ErrorKind | str, str | None]:
    assert result.success is False, result
    return result.errors[0].kind, None if result.errors[0].path is None else str(result.errors[0].path)


async def test_an_edge_to_a_tool_is_an_edge_to_a_file() -> None:
    fs, storage = await _closed()
    edge: dict[str, Any] = {"source": "/docs/a.md", "target": "/bin/grep", "edge_type": "uses"}
    # A word the caller may not list answers as a name no word has, and no edge is made at it.
    for target in ("/bin/grep", "/bin/nope"):
        refused = await fs.mkedge(source="/docs/a.md", target=target, edge_type="uses", authority=ANN)
        assert _failure(refused) == (ErrorKind.not_found, "/bin")
    assert _walked(await fs.traverse("outbound", "/docs/a.md", authority=SYSTEM)) == ({"/docs/a.md": 0}, [])
    assert (await fs.grant("/bin/grep", "ann", "read", authority=SYSTEM)).success
    assert (await fs.mkedge(**edge, authority=ANN)).success
    assert await _meta_rows(storage) == []
    walked = await fs.traverse("outbound", "/docs/a.md", authority=ANN)
    assert _walked(walked) == ({"/docs/a.md": 0, "/bin/grep": 1}, [("/docs/a.md", "uses", "/bin/grep")])
    stored = (await fs.stat("/bin/grep", authority=SYSTEM)).rows[0]
    reached = next(node for node in walked.nodes if node.path == "/bin/grep")
    assert reached.kind == stored.kind == "file"
    back = await fs.mkedge(source="/bin/grep", target="/docs/a.md", edge_type="uses", authority=ANN)
    assert _failure(back) == (ErrorKind.permission_denied, "/bin/grep")
    await fs.close()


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
    await fs.close()


async def test_an_edge_outlives_its_tool_and_returns_with_the_name() -> None:
    fs, _storage = await _closed()
    fs.add_tool(deploy)
    assert (await fs.grant("/bin/deploy", "ann", "read", authority=SYSTEM)).success
    assert (await fs.mkedge(source="/docs/b.md", target="/bin/deploy", edge_type="uses", authority=ANN)).success
    await fs.remove_tool("deploy")
    assert _walked(await fs.traverse("outbound", "/docs/b.md", authority=ANN)) == ({"/docs/b.md": 0}, [])
    assert _failure(await fs.stat("/bin/deploy", authority=ANN))[0] == ErrorKind.not_found
    assert (await fs.restore("/bin/deploy", authority=SYSTEM)).success
    left = await fs.traverse("outbound", "/docs/b.md", authority=ANN)
    assert _walked(left) == ({"/docs/b.md": 0, "/bin/deploy": 1}, [("/docs/b.md", "uses", "/bin/deploy")])
    await fs.close()


async def test_a_moved_file_keeps_its_edge_to_a_tool() -> None:
    fs, _storage = await _closed()
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=SYSTEM)).success
    assert (await fs.move("/docs/a.md", "/docs/z.md", authority=SYSTEM)).success
    walked = await fs.traverse("inbound", "/bin/publish", authority=SYSTEM)
    assert _walked(walked) == ({"/bin/publish": 0, "/docs/z.md": 1}, [("/docs/z.md", "uses", "/bin/publish")])
    await fs.close()


async def test_a_deleted_file_hides_its_edge_and_a_restore_returns_it() -> None:
    fs, _storage = await _closed()
    assert (await fs.mkedge(source="/docs/a.md", target="/bin/publish", edge_type="uses", authority=SYSTEM)).success
    assert (await fs.delete("/docs/a.md", authority=SYSTEM)).success
    assert _walked(await fs.traverse("inbound", "/bin/publish", authority=SYSTEM)) == ({"/bin/publish": 0}, [])
    assert (await fs.restore("/docs/a.md", authority=SYSTEM)).success
    walked = await fs.traverse("inbound", "/bin/publish", authority=SYSTEM)
    assert _walked(walked)[0] == {"/bin/publish": 0, "/docs/a.md": 1}
    await fs.close()


async def test_an_end_inside_a_view_with_no_tool_is_refused_in_that_views_name() -> None:
    fs, _storage = await _closed()
    for end, view in (("/dev", "/dev"), ("/dev/null", "/dev"), ("/proc", "/proc"), ("/proc/jobs", "/proc")):
        for source, target in ((end, "/docs/a.md"), ("/docs/a.md", end)):
            refused = await fs.mkedge(source=source, target=target, edge_type="uses", authority=SYSTEM)
            assert _failure(refused) == (ErrorKind.invalid, end)
            message = refused.errors[0].message
            assert view in message and "/mcp" not in message, message
    await fs.close()
