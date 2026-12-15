"""What ``traverse`` answers with: the nodes a walk reached and the edges among them, apart.

A :class:`Graph` holds two tuples and no rows. A node is an entry row
with its depth; an edge is named by its source, its type and its target:

    walked = fs.traverse("outbound", path="/docs/a.md")
    walked.paths                      # each node's path, once
    [edge.target for edge in walked.edges]
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, Self

from pydantic import model_validator

from vfs.models import EdgeRow, Node
from vfs.paths import ROOT, Path, rebase_overflows
from vfs.results.envelope import Outcome, _unaddressable, _validated_each, _validated_indexed
from vfs.results.projection import validate_projection
from vfs.results.render import render_graph

if TYPE_CHECKING:
    from collections.abc import Iterable

    from vfs.results.envelope import ResultError

_OLD_WALK: Final = "a walk of the old shape: it holds its nodes and edges under `rows`, and a Graph holds them apart"
"""Why a graph that holds the key ``rows`` is refused: unread, its nodes and edges would be lost as an extra."""

# ---------------------------------------------------------------------------
# The answer of a walk
# ---------------------------------------------------------------------------


class Graph(Outcome):
    """The answer of ``traverse``: the nodes a walk reached, and the edges among them.

    ``nodes`` are entry rows with their ``depth``, the hops from the
    nearest start. ``edges`` are the edges among those nodes, each named
    by its ``source``, ``type`` and ``target``. The two are apart, so a
    node is never mistaken for an edge that leaves it, and :attr:`paths`
    names each node once.

    A graph has no rows and no length, and no ``&``, ``|`` or ``-``:
    two walks are joined by :meth:`merge`, which joins nodes by path and
    edges by their three names. A graph built or read with the key
    ``rows``, where a walk once held both, is refused.
    """

    nodes: tuple[Node, ...] = ()
    edges: tuple[EdgeRow, ...] = ()

    @model_validator(mode="before")
    @classmethod
    def _refuse_rows(cls, data: Any) -> Any:
        """Refuse a graph built with ``rows``: the model is open, so they would be kept as an extra and lost."""
        if isinstance(data, dict) and "rows" in data:
            raise ValueError(_OLD_WALK)
        return data

    @property
    def paths(self) -> tuple[Path, ...]:
        """Each node's path, once, in the nodes' order: what a next step is handed."""
        return tuple(dict.fromkeys(node.path for node in self.nodes))

    # -------------------------------------------------------------------
    # Merge policy
    # -------------------------------------------------------------------

    @classmethod
    def merge(cls, results: Iterable[Self], *, op: str | None = None) -> Self:
        """Join *results* into one graph: nodes by path, edges by source, type and target.

        Two nodes of one path fuse by the mask, the first winning every
        field it fetched. An edge two walks both saw is kept once, as the
        first saw it. The envelope joins as every answer's does.
        """
        branches = list(results)
        nodes: dict[str, Node] = {}
        edges: dict[tuple[str, str, str], EdgeRow] = {}
        for branch in branches:
            for node in branch.nodes:
                held = nodes.get(node.path)
                nodes[node.path] = node if held is None else held.fused_with(node)
            for edge in branch.edges:
                edges.setdefault((edge.source, edge.type, edge.target), edge)
        merged = super().merge(branches, op=op)
        return merged.model_copy(update={"nodes": tuple(nodes.values()), "edges": tuple(edges.values())})

    def _produced(self) -> bool:
        """A branch that holds a node or an edge has produced something."""
        return bool(self.nodes or self.edges)

    # -------------------------------------------------------------------
    # Mount rebasing
    # -------------------------------------------------------------------

    def with_mount(self, mount: str) -> Self:
        """New graph re-rooted under *mount*: every node, both ends of every edge, and every error.

        An empty *mount* is the identity, and a root *mount* stamps the
        errors' provenance while still guarding against already-overlong
        nodes or edges. A node or an edge whose path under the mount
        would be longer than a path may be is dropped and recorded as a
        ``vfs.unaddressable`` warning, as a row is.
        """
        if not mount:
            return self
        return self._rebase(Path(mount))

    def _drop_overlong(self) -> Self:
        return self._rebase(None)

    def _rebase(self, mount: Path | None) -> Self:
        errors = list(self.errors) if mount is None else [e.with_mount(mount) for e in self.errors]
        check_mount = ROOT if mount is None else mount
        if (
            (mount is None or mount == "/")
            and not any(rebase_overflows(check_mount, node.path) for node in self.nodes)
            and not any(
                rebase_overflows(check_mount, edge.source) or rebase_overflows(check_mount, edge.target)
                for edge in self.edges
            )
        ):
            return self if mount is None else self.model_copy(update={"errors": errors})
        nodes: list[Node] = []
        for node in self.nodes:
            if rebase_overflows(check_mount, node.path):
                errors.append(_unaddressable(mount, {"local_path": str(node.path)}))
                continue
            nodes.append(node if mount is None else node.with_mount(mount))
        edges: list[EdgeRow] = []
        for edge in self.edges:
            if rebase_overflows(check_mount, edge.source) or rebase_overflows(check_mount, edge.target):
                errors.append(_unaddressable(mount, {"local_path": str(edge.source), "target": str(edge.target)}))
                continue
            edges.append(edge if mount is None else edge.with_mount(mount))
        return self.model_copy(update={"nodes": tuple(nodes), "edges": tuple(edges), "errors": errors})

    def without_mount(self, mount: str) -> Self:
        """New graph with the *mount* prefix stripped from every node, both ends of every edge, and every error."""
        stripped = super().without_mount(mount)
        if not mount or mount == "/":
            return stripped
        return stripped.model_copy(
            update={
                "nodes": tuple(node.without_mount(mount) for node in self.nodes),
                "edges": tuple(edge.without_mount(mount) for edge in self.edges),
            }
        )

    # -------------------------------------------------------------------
    # Serialization
    # -------------------------------------------------------------------

    def to_str(
        self,
        *,
        projection: tuple[str, ...] | list[str] | None = None,
        budget: int | None = None,
        max_errors: int | None = None,
    ) -> str:
        """The walk as a hierarchy of its edges under each start, then its errors.

        The hierarchy has one arrangement, so a *projection* changes nothing; one that names an unknown
        field raises ``ValueError``, as it does on every answer.

        *budget* cuts the hierarchy's lines at the end of a line and adds one marker line that names the
        characters removed, the nodes and edges remaining, and ``depth`` and ``limit`` to narrow the walk.
        The errors section is never cut, and it grows with the distinct failures. When *max_errors* is
        given and the errors outnumber it, they print rolled up as :meth:`to_payload` rolls them, at most
        two lines for each kind. The walk's own nodes, edges and errors are unchanged.
        """
        validate_projection(projection)
        return render_graph(self._errors_rolled_beyond(max_errors), budget=budget)

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _without_bytes(self) -> Self:
        """A copy whose nodes carry no bytes; ``self`` when none does."""
        nodes = tuple(node.without_bytes() for node in self.nodes)
        if all(bare is node for bare, node in zip(nodes, self.nodes, strict=True)):
            return self
        return self.model_copy(update={"nodes": nodes})

    @classmethod
    def _validated_items_indexed(cls, data: dict[str, Any]) -> tuple[dict[str, Any], list[ResultError], dict[int, int]]:
        """The nodes and edges of *data* one at a time, a bad one quarantined as a warning, then the errors.

        A payload that holds ``rows`` raises: a walk held its nodes and
        edges there once, and read as an extra they would be lost unseen.
        """
        if "rows" in data:
            raise ValueError(_OLD_WALK)
        nodes, bad_nodes, node_map = _validated_indexed(data.pop("nodes", None) or [], Node, "node")
        edges, bad_edges = _validated_each(data.pop("edges", None) or [], EdgeRow, "edge")
        _, errors = super()._validated_items(data)
        return {"nodes": nodes, "edges": edges}, bad_nodes + bad_edges + errors, node_map
