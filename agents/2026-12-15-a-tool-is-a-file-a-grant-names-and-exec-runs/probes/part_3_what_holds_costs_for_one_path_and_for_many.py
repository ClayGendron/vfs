"""What ``holds`` issues for one path today, and what asking it of many names costs.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_3_what_holds_costs_for_one_path_and_for_many.py

It drives the root storage of the default in-memory file system on ``dev`` as it is, and counts the
statements the storage sends with a listener on its engine. Nothing is asserted: the output is the
finding. The questions are the ones part 3's sections "What the code does today" and "Cost" answer:
which statements one ``holds`` issues for the system, a named caller and a caller with no name; how
that grows when the question is asked once a name for many names; how many distinct posture keys many
names beneath one directory have; what the budget of one membership statement is; and what the highest
rung read by repeated ``holds`` is, for names that hold a row and names that hold none.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.ops import RUNGS
from vfs.paths import Path
from vfs.storage.grants import ancestors_and_self

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ANONYMOUS = Authority.anonymous()
NAMES = 200
CONTROL = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")


def recorded(storage: Any) -> list[str]:
    """A list that fills with every statement *storage* sends from now on."""
    statements: list[str] = []

    @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        statements.append(" ".join(statement.split()))

    return statements


def reads(statements: list[str]) -> list[str]:
    """The statements that are no transaction control, each cut to its table."""
    shown = []
    for sql in statements:
        if sql.startswith(CONTROL):
            continue
        table = sql.split(" FROM ", 1)[1].split()[0] if " FROM " in sql else "?"
        shown.append(f"{sql.split()[0]} {table}")
    return shown


async def highest(storage: Any, path: Path, who: Authority) -> str:
    """The highest rung *who* holds at *path*, by asking ``holds`` at each rung from the top."""
    for rung in reversed(RUNGS):
        if rung == "none" or (await storage.holds(path=path, level=rung, authority=who)).success:
            return rung
    return "none"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        root = fs.mounts()[0].storage
        await fs.set_posture("/", "none", authority=SYSTEM)
        await fs.set_posture("/.vfs/bin", "list", authority=SYSTEM)
        await fs.grant("/.vfs/bin/publish", "ann", "contribute", authority=SYSTEM)
        await fs.grant("/.vfs/bin/report", "ann", "read", authority=SYSTEM)
        await fs.mkdir("/docs", authority=SYSTEM)
        await fs.write(path="/docs/a.md", content="x", authority=SYSTEM)
        await fs.grant("/docs/a.md", "ann", "read", authority=SYSTEM)
        tool = Path("/.vfs/bin/publish")
        await root.holds(path=tool, level="list", authority=ANN)
        statements = recorded(root)

        print("## What one `holds` issues, after one warm call\n")
        for who, name in ((SYSTEM, "the system"), (ANN, "ann"), (ANONYMOUS, "no name")):
            statements.clear()
            answer = await root.holds(path=tool, level="list", authority=who)
            print(f"- as {name}: success={answer.success}, {len(statements)} statements, reads={reads(statements)}")

        print("\n## What asking once a name costs\n")
        for count in (1, 10, NAMES):
            statements.clear()
            for index in range(count):
                await root.holds(path=Path(f"/.vfs/bin/tool_{index}"), level="list", authority=ANN)
            print(f"- {count} names as ann: {len(statements)} statements, {len(reads(statements))} of them reads")

        print("\n## The distinct posture keys of many names beneath one directory\n")
        for count in (3, 1_000, 10_000):
            keys = {key for index in range(count) for key in ancestors_and_self(f"/.vfs/bin/tool_{index}")}
            print(f"- {count} names beneath /.vfs/bin: {len(keys)} distinct keys")
        deep = {
            key
            for index in range(10_000)
            for key in ancestors_and_self(f"/.vfs/mcp/server_{index % 64}/tools/t{index}")
        }
        print(f"- 10000 tools of 64 servers beneath /.vfs/mcp/<server>/tools: {len(deep)} distinct keys")
        print(f"- the membership budget of this storage: {root._host.membership_budget}")

        print("\n## The highest rung read by repeated `holds`, for a name with a row and names with none\n")
        for path in (
            "/.vfs/bin/publish",
            "/.vfs/bin/report",
            "/.vfs/bin/other",
            "/.vfs/mcp/x/tools/t",
            "/docs/a.md",
            "/docs/b.md",
        ):
            held = [await highest(root, Path(path), who) for who in (SYSTEM, ANN, ANONYMOUS)]
            print(f"- {path}: the system={held[0]}, ann={held[1]}, no name={held[2]}")
        refused = await root.holds(path=Path("/.vfs/bin/other"), level="read", authority=ANN)
        print(f"- ann asked for read at /.vfs/bin/other, where ann holds list: {[str(e.kind) for e in refused.errors]}")
        hidden = await root.holds(path=Path("/docs/b.md"), level="read", authority=ANN)
        print(f"- ann asked for read at /docs/b.md, where ann holds none: {[str(e.kind) for e in hidden.errors]}")
        nameless = await root.holds(path=Path("/docs/b.md"), level="read", authority=ANONYMOUS)
        print(f"- no name asked for read at /docs/b.md: {[str(e.kind) for e in nameless.errors]}")
        print(f"- the storage has holds_all: {hasattr(root, 'holds_all')}; rungs_at: {hasattr(root, 'rungs_at')}")
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
