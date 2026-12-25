"""Whether two runs of the same reads give the same digest while nothing changed, and which changes move it, on both engines.

Run with: uv run --no-sync python <this file>. Two digests are compared for each answer: one over the whole payload, one
over what names the content: each row's path and vid, a run's status and streams, and each error's kind and path. A
bound call is then made again with the arguments a policy is shown. Prints which digests moved, never a time.
"""

import asyncio
import datetime
import secrets
from typing import Annotated

import sqlalchemy as sa
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import AsyncToolContext, AsyncVirtualFileSystem, Authority, Decision, Edge, ExecStep, Principal, policy, tool
from vfs.results import Rows, Run
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.request_keys import digest

ANN = Authority.of(Principal("ann"))
SYS = Authority.system()
PG = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"


def whole(op, answer) -> str:
    return digest([op, answer.to_payload(include_bytes=True)])


def named(op, answer) -> str:
    errors = sorted([str(e.kind), str(e.path or "")] for e in answer.errors)
    if isinstance(answer, Run):
        return digest([op, errors, answer.exit_code, answer.stdout, answer.stderr])
    if isinstance(answer, Rows) and all(hasattr(r, "path") for r in answer.rows):
        rows = sorted([str(r.path), str(getattr(r, "vid", None) or ""), str(getattr(r, "version", None) or "")] for r in answer.rows)
        return digest([op, errors, rows])
    return digest([op, errors, answer.to_payload(include_bytes=True)])


READS = {
    "read": lambda fs: fs.read("/w/a.txt", authority=ANN),
    "read of a missing file": lambda fs: fs.read("/w/none.txt", authority=ANN),
    "stat": lambda fs: fs.stat("/w/a.txt", authority=ANN),
    "stat of a folder": lambda fs: fs.stat("/w", authority=ANN),
    "ls": lambda fs: fs.ls("/w", authority=ANN),
    "tree": lambda fs: fs.tree("/w", authority=ANN),
    "glob": lambda fs: fs.glob("/w/*.txt", authority=ANN),
    "grep": lambda fs: fs.grep("one", paths=["/w"], authority=ANN),
    "versions": lambda fs: fs.versions("/w/a.txt", authority=ANN),
    "traverse": lambda fs: fs.traverse("outbound", "/w/a.txt", authority=ANN),
    "grants": lambda fs: fs.grants("/w", authority=ANN),
    "cli of a read": lambda fs: fs.cli("cat /w/a.txt | wc -w", authority=ANN),
}


async def take(fs) -> dict[str, tuple[str, str]]:
    out = {}
    for name, call in READS.items():
        answer = await call(fs)
        out[name] = (whole(name, answer), named(name, answer))
    return out


def moved(before, after, which: int) -> str:
    return ", ".join(n for n in before if before[n][which] != after[n][which]) or "none"


async def walk(title, storage) -> None:
    fs = AsyncVirtualFileSystem(storage=storage, default_authority=SYS)
    print(f"== {title}")
    await fs.mkdir("/w", authority=ANN)
    await fs.write(path="/w/a.txt", content="one two", authority=ANN)
    await fs.write(path="/w/b.txt", content="one", authority=ANN)
    await fs.mkedge([Edge(source="/w/a.txt", target="/w/b.txt", edge_type="cites")], authority=ANN)
    base = await take(fs)
    again = await take(fs)
    print("  nothing changed: whole payload moved:", moved(base, again, 0), "| named moved:", moved(base, again, 1))
    steps = {
        "the same text written again": fs.write(path="/w/b.txt", content="one", authority=ANN),
        "a file beside it made": fs.write(path="/w/c.txt", content="z", authority=ANN),
        "the file changed": fs.write(path="/w/a.txt", content="one two three", authority=ANN),
        "the file put back as it was": fs.write(path="/w/a.txt", content="one two", authority=ANN),
    }
    for name, change in steps.items():
        await change
        now = await take(fs)
        print(f"  {name}: whole: {moved(again, now, 0)}\n    named: {moved(again, now, 1)}")
        again = now
    await fs.close()


class Point(BaseModel):
    x: int
    y: float = 1.5


async def bound() -> None:
    shown, got = [], []

    @policy
    async def watch(step: ExecStep) -> Decision:
        shown.append(step.arguments)
        return Decision.allow()

    @tool
    async def many(
        text: str,
        when: datetime.date,
        body: bytes,
        point: Point,
        tags: set[str],
        ratio: float = 0.1,
        limit: Annotated[int, Field(5)] = 5,
        *,
        ctx: AsyncToolContext,
    ) -> str:
        """Many types."""
        got.append((text, when, body, point, tags, ratio, limit))
        return "ok"

    fs = AsyncVirtualFileSystem(policies=[watch], default_authority=SYS)
    fs.add_tool(many)
    words = ["--text", "é", "--when", "2026-12-25", "--body", "aGk=", "--point", '{"x": 3}', "--tags", '["b", "a"]']
    first = await fs.exec("/bin/many", words, authority=ANN)
    second = await fs.exec("/bin/many", arguments=dict(shown[0]), authority=ANN)
    third = await fs.exec("/bin/many", arguments=dict(shown[1]), authority=ANN)
    print("== a call made again with the arguments the policy was shown")
    print("  statuses", first.exit_code, second.exit_code, third.exit_code, first.stderr[:200])
    print("  the body was handed equal values each time:", len(got) == 3 and got[0] == got[1] == got[2])
    print("  the policy was shown equal arguments each time:", shown[0] == shown[1] == shown[2])
    print("  a default left out stays left out:", "limit" not in shown[0] and "ratio" not in shown[0])
    await fs.close()


async def main() -> None:
    await bound()
    await walk("SQLite in memory", SQLiteStorage(path=":memory:"))
    schema = f"vfs_p_{secrets.token_hex(4)}"
    engine = create_async_engine(PG)
    async with engine.begin() as c:
        await c.execute(sa.text(f"CREATE SCHEMA {schema}"))
    try:
        await walk("Postgres 16", PostgresStorage(url=PG, schema=schema))
    finally:
        async with engine.begin() as c:
            await c.execute(sa.text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
