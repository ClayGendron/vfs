"""Where a relative path lands inside a tool, by a string and by an Entry or an Edge.

Prints, for a tool run at a working directory: where a string path and an Entry
of the same spelling land for ``write``, where a relative Edge's ends land for
``mkedge``, what a spelling that climbs above the root answers, what a marker
alone would lose, the statements each spelling costs, and four facts about the
value types the design of the rejoin rests on. Nothing is asserted.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from pydantic import BaseModel, PrivateAttr
from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, AsyncToolContext, Entry, InMemoryStorage, tool
from vfs.authority import Authority
from vfs.models import Edge
from vfs.paths import Path, absolute_from_cwd, resolve_path

SEEN: list[str] = []
SYSTEM = Authority.system()


def _record(storage: InMemoryStorage) -> None:
    @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
    def _hook(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        SEEN.append(statement.split(None, 1)[0].upper())


@tool
async def two_spellings(ctx: AsyncToolContext) -> dict[str, Any]:
    by_string = await ctx.write(path="x.md", content="s")
    by_entry = await ctx.write([Entry(path="y.md", content="e")])
    by_cwd_entry = await ctx.write([Entry(path=ctx.cwd / "z.md", content="c")])
    edge_by_string = await ctx.mkedge(source="x.md", target="z.md", edge_type="links")
    edge_by_model = await ctx.mkedge([Edge(source="x.md", target="z.md", edge_type="links")])
    climb_string = await ctx.write(path="../../../c1.md", content="s")
    climb_entry = await ctx.write([Entry(path="../../../c2.md", content="e")])
    keyed = await ctx.write([Entry(path="k.md", content="k")], if_vids={"k.md": "absent"})
    return {
        "string": [str(r.path) for r in by_string.rows],
        "entry": [str(r.path) for r in by_entry.rows],
        "cwd_entry": [str(r.path) for r in by_cwd_entry.rows],
        "edge_by_string": [(str(r.path), r.status) for r in edge_by_string.rows],
        "edge_by_model": [str(e.kind) + " " + str(e.path) for e in edge_by_model.errors],
        "climb_string": [str(r.path) for r in climb_string.rows],
        "climb_entry": [str(r.path) for r in climb_entry.rows],
        "entry_with_if_vids_key": [(str(e.kind), e.message) for e in keyed.errors] or [str(r.path) for r in keyed.rows],
    }


@tool
async def one_by_string(ctx: AsyncToolContext) -> str:
    rows = await ctx.write(path="s.md", content="s")
    return str(rows.success)


@tool
async def one_by_cwd_entry(ctx: AsyncToolContext) -> str:
    rows = await ctx.write([Entry(path=ctx.cwd / "e.md", content="e")])
    return str(rows.success)


def _construct(label: str, build: Any) -> None:
    try:
        value = build()
    except ValueError as exc:
        print(f"- {label}: ValueError, {str(exc).splitlines()[1].strip() if chr(10) in str(exc) else exc}")
        return
    fields = {k: str(getattr(value, k)) for k in ("path", "source", "target", "kind", "name") if hasattr(value, k)}
    print(f"- {label}: built, {fields}")


async def main() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    for t in (two_spellings, one_by_string, one_by_cwd_entry):
        fs.add_tool(t)
    for d in ("/work", "/work/a", "/work/a/b"):
        assert (await fs.mkdir(d, authority=SYSTEM)).success
    _record(storage)

    print("## Two spellings inside a tool run at /work/a/b\n")
    run = await fs.exec("/bin/two_spellings", cwd="/work/a/b", authority=SYSTEM)
    print(f"exec success={run.success} stderr={run.stderr!r}")
    for key, value in json.loads(run.stdout).items():
        print(f"- {key}: {value}")

    print("\n## Outside a tool\n")
    out_string = await fs.write(path="o1.md", content="s", authority=SYSTEM)
    out_entry = await fs.write([Entry(path="o2.md", content="e")], authority=SYSTEM)
    print(f"- fs.write(path='o1.md'): {[str(r.path) for r in out_string.rows]} {[str(e.kind) for e in out_string.errors]}")
    print(f"- fs.write([Entry(path='o2.md')]): {[str(r.path) for r in out_entry.rows]}")

    print("\n## Statements of one exec whose tool writes one new file at /work\n")
    for name in ("one_by_cwd_entry", "one_by_string") * 3:
        SEEN.clear()
        ran = await fs.exec(f"/bin/{name}", cwd="/work", authority=SYSTEM)
        counted = len(SEEN)
        written = "/work/s.md" if name == "one_by_string" else "/work/e.md"
        await fs.delete(written, authority=SYSTEM)
        gone = await fs.destroy(f"/trash{written}", authority=SYSTEM)
        print(f"- {name}: wrote={ran.stdout} statements={counted} destroyed={gone.success}")
    await fs.close()

    print("\n## What the string join answers, and what a marker alone would rebuild\n")
    for cwd, raw in (("/work/a/b", "../x.md"), ("/work", "../../x.md"), ("/work/a", "x/../.."), ("/work", " ../x.md")):
        joined = absolute_from_cwd(cwd, raw)
        gated = resolve_path(joined).path
        as_if_root = str(Path(raw))
        marker = absolute_from_cwd(cwd, as_if_root.lstrip("/"))
        print(f"- cwd {cwd}, spelling {raw!r}: string join {joined!r} gated {gated!r}; built value {as_if_root!r}; cwd + built value {marker!r}")

    print("\n## What construction answers for a relative spelling today\n")
    _construct("Entry(path='')", lambda: Entry(path=""))
    _construct("Entry(path='', content='x')", lambda: Entry(path="", content="x"))
    _construct("Entry(path='..')", lambda: Entry(path=".."))
    _construct("Entry(path='..', content='x')", lambda: Entry(path="..", content="x"))
    _construct("Entry(path='.vfs', content='x')", lambda: Entry(path=".vfs", content="x"))
    _construct("Entry(path='.vfs/n.md', content='x')", lambda: Entry(path=".vfs/n.md", content="x"))
    _construct("Entry(path='bin/n.md', content='x')", lambda: Entry(path="bin/n.md", content="x"))
    _construct("Entry(path=Path('x.md'))", lambda: Entry(path=Path("x.md"), content="x"))
    _construct("Edge(source='..', target='b.md')", lambda: Edge(source="..", target="b.md", edge_type="t"))
    _construct("Edge(source='.vfs', target='b.md')", lambda: Edge(source=".vfs", target="b.md", edge_type="t"))
    _construct(
        "Edge(source='.vfs/trash/a.md', target='b.md')",
        lambda: Edge(source=".vfs/trash/a.md", target="b.md", edge_type="t"),
    )

    print("\n## Facts the design rests on\n")
    try:
        type("Spelled", (str,), {"__slots__": ("_spelled",)})
        print("- a str subclass with a non-empty __slots__: allowed")
    except TypeError as exc:
        print(f"- a str subclass with a non-empty __slots__: TypeError, {exc}")
    print(f"- Path('x') has a __dict__: {hasattr(Path('/x'), '__dict__')}")

    class Kept(BaseModel):
        path: str
        _spelled: str | None = PrivateAttr(default=None)

    a, b = Kept(path="/x"), Kept(path="/x")
    b._spelled = "x"
    copied = b.model_copy(update={"path": "/w/x"})
    print(f"- two models equal but for a private attribute compare equal: {a == b}")
    print(f"- model_copy(update=...) keeps the private attribute: {copied._spelled!r}")
    print(f"- model_dump shows the private attribute: {'_spelled' in b.model_dump()}")


if __name__ == "__main__":
    asyncio.run(main())
