"""The answer of a walk: nodes and edges apart, joined by their names, rebased at both ends."""

from __future__ import annotations

import pytest

from vfs import AsyncVirtualFileSystem, EdgeRow, Graph, InMemoryStorage, Node, Path
from vfs.results import ANSWERS, ErrorKind, Outcome, Rows, Severity, classified, refused

# A path that fits a storage and is too long to name once this mount is in front of it.
_DEEP = "/" + "/".join(["a" * 250] * 4)
_LONG_MOUNT = "/" + "m" * 30


def _node(path: str, depth: int, **facts: object) -> Node:
    return Node(path=Path(path), depth=depth, **facts)  # ty: ignore[invalid-argument-type]


def _edge(source: str, target: str, kind: str = "ref", **measures: float) -> EdgeRow:
    return EdgeRow(source=Path(source), type=kind, target=Path(target), **measures)


# ---------------------------------------------------------------------------
# What a graph holds
# ---------------------------------------------------------------------------


async def test_nodes_and_edges_are_apart_and_paths_names_each_node_once() -> None:
    """Breaks if a walk answers its edges among its nodes again, or names a node once for each edge it leaves."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for name in ("a", "b", "c"):
        assert (await fs.write(path=f"/d/{name}.md", content=name, parents=True)).success
    assert (await fs.mkedge(source="/d/a.md", target="/d/b.md", edge_type="ref")).success
    assert (await fs.mkedge(source="/d/a.md", target="/d/c.md", edge_type="cites")).success
    walked = await fs.traverse("outbound", path="/d/a.md")
    assert type(walked) is Graph and ANSWERS["traverse"] is Graph
    assert walked.success and walked.model_extra == {}
    assert [(node.path, node.depth) for node in walked.nodes] == [("/d/a.md", 0), ("/d/b.md", 1), ("/d/c.md", 1)]
    assert {type(node) for node in walked.nodes} == {Node}
    assert [(edge.source, edge.type, edge.target) for edge in walked.edges] == [
        ("/d/a.md", "cites", "/d/c.md"),
        ("/d/a.md", "ref", "/d/b.md"),
    ]
    assert {type(edge) for edge in walked.edges} == {EdgeRow}
    assert all(edge.path == edge.source for edge in walked.edges)
    assert walked.paths == (Path("/d/a.md"), Path("/d/b.md"), Path("/d/c.md"))
    # A step hands the next the nodes' paths.
    assert (await fs.stat(paths=list(walked.paths))).paths == walked.paths


def test_a_graph_is_no_answer_of_rows() -> None:
    """Breaks if a graph is given rows, a length or the algebra: it holds two kinds of thing."""
    graph = Graph(ops=("traverse",), nodes=(_node("/a.md", 0),), edges=(_edge("/a.md", "/b.md"),))
    assert not isinstance(graph, Rows) and isinstance(graph, Outcome)
    assert set(Graph.model_fields) == {"ops", "errors", "nodes", "edges"}
    for name in ("rows", "next_after", "filter", "one", "first"):
        assert not hasattr(graph, name), name
    with pytest.raises(TypeError):
        len(graph)  # ty: ignore[invalid-argument-type]
    for sign in ("&", "|", "-"):
        with pytest.raises(TypeError):
            eval(f"graph {sign} graph", {"graph": graph})
    with pytest.raises(TypeError, match="ambiguous"):
        bool(graph)
    empty = refused("traverse", classified(ErrorKind.invalid, detail="no start"))
    assert type(empty) is Graph and (empty.nodes, empty.edges, empty.success) == ((), (), False)


# ---------------------------------------------------------------------------
# Joining and moving a graph
# ---------------------------------------------------------------------------


def test_a_merge_joins_nodes_by_path_and_edges_by_their_names() -> None:
    """Breaks if a merge keeps a node or an edge twice, drops one, or lets the second walk replace the first's."""
    first = Graph(
        ops=("traverse",),
        nodes=(_node("/a.md", 0), _node("/b.md", 1)),
        edges=(_edge("/a.md", "/b.md", weight=2.0),),
    )
    second = Graph(
        ops=("traverse",),
        nodes=(_node("/b.md", 0, kind="file"), _node("/c.md", 1)),
        edges=(_edge("/a.md", "/b.md", weight=9.0), _edge("/a.md", "/b.md", "cites"), _edge("/b.md", "/c.md")),
    )
    merged = Graph.merge([first, second])
    assert type(merged) is Graph and merged.ops == ("traverse",)
    assert [(node.path, node.depth, node.kind) for node in merged.nodes] == [
        ("/a.md", 0, None),
        ("/b.md", 1, "file"),
        ("/c.md", 1, None),
    ]
    assert [(edge.source, edge.type, edge.target, edge.weight) for edge in merged.edges] == [
        ("/a.md", "ref", "/b.md", 2.0),
        ("/a.md", "cites", "/b.md", None),
        ("/b.md", "ref", "/c.md", None),
    ]
    assert Graph.merge([], op="traverse") == Graph(ops=("traverse",))


def test_a_graph_rebases_nodes_and_both_ends_of_an_edge() -> None:
    """Breaks if a mount's prefix reaches a node and not an edge's target, or the path of an edge leaves its source."""
    graph = Graph(
        ops=("traverse",),
        nodes=(_node("/a.md", 0), _node("/b.md", 1)),
        edges=(_edge("/a.md", "/b.md", distance=0.5),),
        errors=[classified(ErrorKind.not_found, Path("/c.md"))],
    )
    mounted = graph.with_mount("/m")
    assert type(mounted) is Graph
    assert mounted.paths == (Path("/m/a.md"), Path("/m/b.md"))
    edge = mounted.edges[0]
    assert (edge.path, edge.source, edge.target, edge.distance) == ("/m/a.md", "/m/a.md", "/m/b.md", 0.5)
    assert [(error.path, error.source) for error in mounted.errors] == [("/m/c.md", "/m")]
    assert mounted.without_mount("/m").model_copy(update={"errors": graph.errors}) == graph
    assert graph.with_mount("") is graph and graph.without_mount("/") is graph
    back = Graph.from_payload(mounted.to_payload(), strict=True)
    assert back == mounted and back.model_extra == {}


def test_a_graph_drops_what_a_mount_cannot_address() -> None:
    """Breaks if a node or an edge too deep to name under a mount is kept, or is dropped without a warning."""
    graph = Graph(
        ops=("traverse",),
        nodes=(_node("/a.md", 0), _node(_DEEP, 1), _node("/b.md", 1)),
        edges=(_edge("/a.md", _DEEP), _edge(_DEEP, "/a.md"), _edge("/a.md", "/b.md")),
    )
    mounted = graph.with_mount(_LONG_MOUNT)
    assert mounted.success is True
    assert mounted.paths == (Path(f"{_LONG_MOUNT}/a.md"), Path(f"{_LONG_MOUNT}/b.md"))
    assert [(edge.source, edge.target) for edge in mounted.edges] == [(f"{_LONG_MOUNT}/a.md", f"{_LONG_MOUNT}/b.md")]
    assert [(e.kind, e.severity, e.source) for e in mounted.errors] == [
        (ErrorKind.unaddressable, Severity.warning, _LONG_MOUNT)
    ] * 3
    assert [(e.data or {})["vfs.overflow"] for e in mounted.errors] == [
        {"local_path": _DEEP},
        {"local_path": "/a.md", "target": _DEEP},
        {"local_path": _DEEP, "target": "/a.md"},
    ]
    # The graph it was built from is left as it was.
    assert (len(graph.nodes), len(graph.edges), graph.errors) == (3, 3, [])


def test_a_payload_quarantines_a_bad_node_or_edge_and_keeps_the_rest() -> None:
    """Breaks if one malformed node or edge from a peer destroys the walk's others, or passes without a warning."""
    payload = Graph(ops=("traverse",), nodes=(_node("/a.md", 0),), edges=(_edge("/a.md", "/b.md"),)).to_payload()
    no_depth, no_target = {"path": "/c.md"}, {"source": "/a.md", "type": "ref"}
    payload["nodes"] = [*payload["nodes"], no_depth]
    payload["edges"] = [no_target, *payload["edges"]]
    back = Graph.from_payload(payload)
    assert type(back) is Graph and back.success is True and back.model_extra == {}
    assert back.paths == (Path("/a.md"),)
    assert [(edge.source, edge.target) for edge in back.edges] == [("/a.md", "/b.md")]
    assert [(e.kind, e.severity, e.message) for e in back.errors] == [
        (ErrorKind.internal, Severity.warning, "Quarantined malformed node from peer payload"),
        (ErrorKind.internal, Severity.warning, "Quarantined malformed edge from peer payload"),
    ]
    assert [(e.data or {})["vfs.quarantine"]["item"] for e in back.errors] == [no_depth, no_target]
    # One node sent bare, with no list around it, is read as that node.
    lone = Graph.from_payload({"ops": ["traverse"], "nodes": {"path": "/a.md", "depth": 0}})
    assert lone.paths == (Path("/a.md"),) and lone.errors == []


def test_a_walk_of_the_old_shape_is_refused_by_name() -> None:
    """Breaks if a walk that holds its nodes and edges under ``rows`` reads as a walk that reached nothing."""
    old = {"ops": ["traverse"], "rows": [{"path": "/a.md", "depth": 0}, {"path": "/a.md", "edge_target": "/b.md"}]}
    back = Graph.from_payload(old)
    assert type(back) is Graph and back.success is False and (back.nodes, back.edges) == ((), ())
    [error] = back.errors
    assert error.kind is ErrorKind.internal
    assert "under `rows`" in (error.data or {})["vfs.quarantine"]["reason"]
    with pytest.raises(ValueError, match="under `rows`"):
        Graph.from_payload(old, strict=True)
    with pytest.raises(ValueError, match="under `rows`"):
        Graph(ops=("traverse",), rows=[_node("/a.md", 0)])


def test_a_graphs_payload_carries_no_bytes_unless_asked() -> None:
    """Breaks if a node's bytes cross a wire that did not ask for them, or a graph with none is copied to say so."""
    held = Graph(ops=("traverse",), nodes=(_node("/a.bin", 0, data=b"\x00\x01"), _node("/b.md", 1)))
    assert all("data" not in node for node in held.to_payload()["nodes"])
    assert [node.get("data") is not None for node in held.to_payload(include_bytes=True)["nodes"]] == [True, False]
    plain = Graph(ops=("traverse",), nodes=(_node("/b.md", 0),))
    assert plain._without_bytes() is plain and held._without_bytes() is not held


def test_a_walk_that_failed_and_reached_nothing_prints_its_errors_alone() -> None:
    """Breaks if a refused walk prints a word for its missing rows above its refusal."""
    fact = classified(ErrorKind.invalid, detail="no start")
    refusal = refused("traverse", fact)
    assert refusal.to_str() == str(refusal)
    assert refusal.to_str() == "ERROR: Invalid: no start — Fix the flagged parameter and retry. (retry: never)"
    empty = Graph(ops=("traverse",))
    assert empty.to_str() == "(no rows)"
    with pytest.raises(ValueError, match="unknown field"):
        empty.to_str(projection=("no_such_field",))


def test_a_branch_with_an_edge_alone_has_produced_something() -> None:
    """Breaks if a fan-out counts a branch that holds an edge, or a node, as having produced nothing."""
    failed = Graph(ops=("traverse",), errors=[classified(ErrorKind.unavailable, detail="down")])
    assert Graph.merge_branches([failed, failed]).success is False
    for held in (
        Graph(ops=("traverse",), edges=(_edge("/a.md", "/b.md"),), errors=failed.errors),
        Graph(ops=("traverse",), nodes=(_node("/a.md", 0),), errors=failed.errors),
    ):
        merged = Graph.merge_branches([failed, held])
        assert merged.success is True
        assert (len(merged.nodes), len(merged.edges)) == (len(held.nodes), len(held.edges))
