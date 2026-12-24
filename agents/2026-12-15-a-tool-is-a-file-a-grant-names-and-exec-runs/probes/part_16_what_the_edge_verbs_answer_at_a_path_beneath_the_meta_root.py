"""What ``mkedge``, ``rmedge`` and ``traverse`` answer on ``dev`` at a path beneath ``/.vfs``, through a face and at the seam.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_16_what_the_edge_verbs_answer_at_a_path_beneath_the_meta_root.py

It drives the public API of ``dev`` as it is, on the default in-memory file system with a second storage
mounted at ``/data``, and then calls the root storage itself, which is the seam a caller of a face never
holds. Nothing is asserted: the output is the finding. The questions are the ones part 16's section "What
the code does today" answers: what an edge needs of its two ends, what a face refuses at a tool's path,
whether the storage can hold a row and an edge there, and whether a walk reaches it.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal
from vfs.models import Edge
from vfs.paths import Path

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
TOOL = "/.vfs/bin/publish"


def answer(result: Any) -> str:
    """One line for any answer: success, its failures and warnings, its rows or its nodes and edges."""
    errors = [(str(error.kind), str(error.severity), str(error.path), error.message) for error in getattr(result, "errors", ())]
    parts = [f"success={result.success}"]
    if errors:
        parts.append(f"errors={errors}")
    if getattr(result, "nodes", None) is not None:
        parts.append(f"nodes={[(str(node.path), node.kind, node.depth) for node in result.nodes]}")
        parts.append(f"edges={[(str(edge.source), edge.type, str(edge.target)) for edge in result.edges]}")
    elif getattr(result, "rows", None) is not None:
        parts.append(f"rows={[tuple(str(value) for value in vars(row).values() if value is not None) for row in result.rows]}")
    return ", ".join(parts)


def counted(storage: Any) -> list[str]:
    """Record the first word of every statement *storage* sends from now on."""
    seen: list[str] = []

    @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
    def _record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        seen.append(statement.split(None, 1)[0].upper())

    return seen


async def through_a_face(fs: AsyncVirtualFileSystem) -> None:
    print("## What a face answers\n")
    made = await fs.mkedge(source="/docs/a.md", target="/docs/b.md", edge_type="uses", authority=SYSTEM)
    print(f"- mkedge between two files of the root: {answer(made)}")
    missing = await fs.mkedge(source="/docs/a.md", target="/docs/absent.md", edge_type="uses", authority=SYSTEM)
    print(f"- mkedge to a file that is not there: {answer(missing)}")
    crossed = await fs.mkedge(source="/docs/a.md", target="/data/c.md", edge_type="uses", authority=SYSTEM)
    print(f"- mkedge from the root to a file of /data: {answer(crossed)}")
    tool = await fs.mkedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=SYSTEM)
    print(f"- mkedge to {TOOL}: {answer(tool)}")
    removed = await fs.rmedge(source="/docs/a.md", target=TOOL, edge_type="uses", authority=SYSTEM)
    print(f"- rmedge of the same: {answer(removed)}")
    for method, start in (("outbound", "/docs/a.md"), ("inbound", TOOL), ("outbound", "/.vfs/bin")):
        walked = await fs.traverse(method, start, authority=SYSTEM)
        print(f"- traverse {method} from {start}: {answer(walked)}")
    named = await fs.traverse("outbound", "/docs/a.md", edge_types=("fs", "uses"), authority=SYSTEM)
    print(f"- traverse outbound from /docs/a.md with the fs type named: {answer(named)}")
    up = await fs.traverse("inbound", "/docs/a.md", edge_types=("fs",), depth=3, authority=SYSTEM)
    print(f"- traverse inbound from /docs/a.md by fs alone, depth 3: {answer(up)}")


async def at_the_seam(fs: AsyncVirtualFileSystem) -> None:
    print("\n## What the root storage answers when it is called itself\n")
    root = fs.mounts()[0].storage
    anchor = await root.write(entries=[Entry(path=Path(TOOL), content="")], parents=True, authority=SYSTEM)
    print(f"- write of an empty file at {TOOL} on the storage itself: {answer(anchor)}")
    try:
        Edge(source="/docs/a.md", target=TOOL, edge_type="uses")
    except ValueError as exc:
        print(f"- the Edge model itself refuses the end: {str(exc).splitlines()[1].strip()}")
    # The model is built without its check, to learn what the storage does with such an end.
    edge = [Edge.model_construct(source=Path("/docs/a.md"), target=Path(TOOL), edge_type="uses", weight=None, distance=None)]
    made = await root.mkedge(edges=edge, authority=SYSTEM)
    print(f"- mkedge /docs/a.md -> {TOOL} on the storage itself, the model's check passed by: {answer(made)}")
    for method, start in (("outbound", "/docs/a.md"), ("inbound", TOOL)):
        direct = await root.traverse(method=method, path=Path(start), authority=SYSTEM)
        print(f"- the storage's own traverse {method} from {start}: {answer(direct)}")
        faced = await fs.traverse(method, start, authority=SYSTEM)
        print(f"- a face's traverse {method} from {start}: {answer(faced)}")
    for call, path in (("stat", TOOL), ("ls", "/.vfs"), ("ls", "/.vfs/bin")):
        shown = await getattr(fs, call)(path, authority=SYSTEM)
        print(f"- a face's {call} {path} once the row is stored: {answer(shown)}")
    everything = await fs.glob("*", authority=SYSTEM)
    print(f"- an unscoped glob of every name: {[str(row.path) for row in everything.rows]}")


async def rights_at_the_row(fs: AsyncVirtualFileSystem) -> None:
    print("\n## Who the storage admits to an edge at the stored row\n")
    root = fs.mounts()[0].storage
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.grant("/docs", "ann", "contribute", authority=SYSTEM)
    await fs.grant("/docs", "ben", "contribute", authority=SYSTEM)
    await fs.grant(TOOL, "ann", "contribute", authority=SYSTEM)
    edge = [Edge.model_construct(source=Path("/docs/b.md"), target=Path(TOOL), edge_type="uses", weight=None, distance=None)]
    for who, name in ((ANN, "ann, who holds contribute at both ends"), (BEN, "ben, who holds it at the file alone")):
        made = await root.mkedge(edges=edge, authority=who)
        print(f"- mkedge /docs/b.md -> {TOOL} as {name}: {answer(made)}")
    stat = await root.stat(paths=[Path(TOOL)], authority=ANN, columns=frozenset({"path", "owner_id", "can_read", "can_write"}))
    print(f"- the stored row as ann is shown it: {answer(stat)}")


async def what_it_costs(fs: AsyncVirtualFileSystem) -> None:
    print("\n## What one edge and one walk cost the root storage, as a named caller\n")
    root = fs.mounts()[0].storage
    await fs.traverse("outbound", "/docs/a.md", authority=ANN)
    seen = counted(root)
    await fs.mkedge(source="/docs/b.md", target="/docs/a.md", edge_type="cites", authority=ANN)
    print(f"- one mkedge between two files: {len(seen)} statements ({' '.join(seen)})")
    seen.clear()
    await fs.traverse("outbound", "/docs/a.md", authority=ANN)
    print(f"- one traverse outbound at the default depth: {len(seen)} statements ({' '.join(seen)})")
    seen.clear()
    await fs.stat(TOOL, authority=ANN)
    print(f"- one stat of one path: {len(seen)} statements ({' '.join(seen)})")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    mounted = InMemoryStorage()
    try:
        await fs.add_mount(mounted, "/data", authority=SYSTEM)
        entries = [
            Entry(path=Path("/docs/a.md"), content="# A\n"),
            Entry(path=Path("/docs/b.md"), content="# B\n"),
            Entry(path=Path("/data/c.md"), content="# C\n"),
        ]
        wrote = await fs.write(entries=entries, parents=True, authority=SYSTEM)
        print(f"wrote three files: success={wrote.success}\n")
        await through_a_face(fs)
        await at_the_seam(fs)
        await rights_at_the_row(fs)
        await what_it_costs(fs)
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
