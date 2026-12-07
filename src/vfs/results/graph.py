"""What ``traverse`` answers with: the nodes a walk reached and the edges among them, apart.

A :class:`Graph` holds two tuples and no rows. A node is an entry row
with its depth; an edge is named by its source, its type and its target:

    walked = fs.traverse("outbound", path="/docs/a.md")
    walked.paths                      # each node's path, once
    [edge.target for edge in walked.edges]
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self

from vfs.models import EdgeRow, Node
from vfs.paths import Path, rebase_overflows
from vfs.results.envelope import Outcome, _quarantine, _unaddressable
from vfs.results.kinds import Severity
from vfs.results.projection import validate_projection
from vfs.results.render import render_graph

if TYPE_CHECKING:
    from collections.abc import Iterable

    from vfs.results.envelope import ResultError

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
    edges by their three names.
    """

    nodes: tuple[Node, ...] = ()
    edges: tuple[EdgeRow, ...] = ()

    @property
    def paths(self) -> tuple[Path, ...]:
        """Each node's path, once, in the nodes' order: what a next step is handed."""
        return tuple(dict.fromkeys(node.path for node in self.nodes))

    # -------------------------------------------------------------------
    # Merge policy
    # -------------------------------------------------------------------

    @classmethod
    def merge(  # ty: ignore[invalid-method-override]
        cls, results: Iterable[Self], *, op: str | None = None
    ) -> Self:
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
        errors' provenance alone. A node or an edge whose path under the
        mount would be longer than a path may be is dropped and recorded
        as a ``vfs.unaddressable`` warning, as a row is.
        """
        rebased = super().with_mount(mount)
        if not mount or mount == "/":
            return rebased
        prefix = Path(mount)
        errors = list(rebased.errors)
        nodes: list[Node] = []
        for node in self.nodes:
            if rebase_overflows(prefix, node.path):
                errors.append(_unaddressable(prefix, {"local_path": str(node.path)}))
                continue
            nodes.append(node.with_mount(prefix))
        edges: list[EdgeRow] = []
        for edge in self.edges:
            if rebase_overflows(prefix, edge.source) or rebase_overflows(prefix, edge.target):
                errors.append(_unaddressable(prefix, {"local_path": str(edge.source), "target": str(edge.target)}))
                continue
            edges.append(edge.with_mount(prefix))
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

    def to_str(self, *, projection: tuple[str, ...] | list[str] | None = None) -> str:
        """The walk as a hierarchy of its edges under each start, then its errors.

        The hierarchy has one arrangement, so a *projection* changes nothing; one that names an unknown
        field raises ``ValueError``, as it does on every answer.
        """
        validate_projection(projection)
        return render_graph(self)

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
    def _validated_items(cls, data: dict[str, Any]) -> tuple[dict[str, Any], list[ResultError]]:
        """The nodes and edges of *data* one at a time, a bad one quarantined as a warning, then the errors."""
        kept: dict[str, Any] = {}
        bad: list[ResultError] = []
        for name, row_type in (("nodes", Node), ("edges", EdgeRow)):
            raw = data.pop(name, None) or []
            rows: list[Node | EdgeRow] = []
            for item in raw if isinstance(raw, list | tuple) else [raw]:
                try:
                    rows.append(row_type.model_validate(item))
                except Exception as exc:  # quarantine, never poison siblings
                    bad.append(_quarantine(item, exc, Severity.warning, name.removesuffix("s")))
            kept[name] = tuple(rows)
        _, errors = super()._validated_items(data)
        return kept, bad + errors
