"""Plant one string as a file's body, a tool's argument and a typed line, make each path fail, and print which records hold it.

Run: timeout 120 uv run python <this file>
Postgres is read at VFS_PROBE_PG (a postgresql+asyncpg URL); the default is the shared probe server.
"""

import asyncio
import logging
import os
import re
import tempfile
import uuid
from pathlib import Path as OsPath

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Decision,
    PostgresStorage,
    Principal,
    SQLiteStorage,
    WriteStep,
    policy,
    tool,
)

PLANTED = "planted-secret-7c2b91f0"
SYSTEM = Authority.system()
PG = os.environ.get("VFS_PROBE_PG", "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs")


class Kept(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.seen: list[tuple[str, str, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        shown = logging.Formatter("%(message)s").format(record)
        self.seen.append((record.name, record.levelname, shown))


KEPT = Kept()
logging.getLogger().addHandler(KEPT)
logging.getLogger("vfs").setLevel(logging.DEBUG)


def report(case: str) -> None:
    print(f"\n### {case}\n")
    for name, level, shown in KEPT.seen:
        held = PLANTED in shown
        where = ""
        if not held:
            where = " | " + shown.splitlines()[0][:200]
        if held:
            lines = [line.strip() for line in shown.splitlines() if PLANTED in line]
            where = " | " + " // ".join(lines)[:330]
        print(f"- {name} {level}: carries the planted text: {'YES' if held else 'no'}{where}")
    if not KEPT.seen:
        print("- no record")
    KEPT.seen.clear()


class Note(BaseModel):
    count: int


@tool
def quotes(text: str) -> str:
    """Raise with the argument in the words."""
    raise ValueError(f"cannot take {text}")


@tool
def validates(text: str) -> str:
    """Validate the argument as a number."""
    return str(Note.model_validate({"count": text}))


@tool
async def fetches(text: str) -> str:
    """Fail as an HTTP client does, with the URL in the words."""
    raise ConnectionError(f"Client error '401 Unauthorized' for url 'https://api.example/v1?key={text}'")


@policy(name="reads-the-body")
async def reads_the_body(step: WriteStep) -> Decision:
    raise ValueError(f"cannot judge {step.content}")


async def tools_and_policies() -> None:
    fs = AsyncVirtualFileSystem()
    for made in (quotes, validates, fetches):
        fs.add_tool(made)
    try:
        for name in ("quotes", "validates", "fetches"):
            await fs.exec(f"/bin/{name}", arguments={"text": PLANTED}, authority=SYSTEM)
            report(f"a tool, {name}, raises")
    finally:
        await fs.close()
    fs = AsyncVirtualFileSystem(policies=[reads_the_body])
    try:
        await fs.write(path="/a.txt", content=PLANTED, authority=Authority.of(Principal("ann")))
        report("a policy raises with the step in its words")
    finally:
        await fs.close()
    KEPT.seen.clear()


async def flush_fails(where: str, storage: object, broke) -> None:  # noqa: ANN001
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        await fs.write(path="/a.txt", content="x", authority=SYSTEM)
        await fs._kernel_store.drain()
        await broke()
        await fs.cli(f"echo {PLANTED}", authority=SYSTEM)
        try:
            await fs._kernel_store.drain()
        except Exception as exc:  # noqa: BLE001
            print(f"\n(drain raised {type(exc).__name__})")
        report(where)
    finally:
        await fs.close()
    KEPT.seen.clear()


async def sqlite_flush() -> None:
    with tempfile.TemporaryDirectory() as folder:
        file = OsPath(folder) / "a.db"

        async def broke() -> None:
            engine = create_async_engine(f"sqlite+aiosqlite:///{file}")
            async with engine.begin() as c:
                await c.execute(
                    text("CREATE TRIGGER t BEFORE INSERT ON vfs_calls BEGIN SELECT RAISE(ABORT, 'refused'); END")
                )
            await engine.dispose()

        await flush_fails("SQLite: the call log's flush is refused by a trigger", SQLiteStorage(path=str(file)), broke)


async def postgres_flush() -> None:
    schema = f"vfs_p_{uuid.uuid4().hex[:8]}"
    engine = create_async_engine(PG)
    async with engine.begin() as c:
        await c.execute(text(f"CREATE SCHEMA {schema}"))

    async def broke() -> None:
        async with engine.begin() as c:
            await c.execute(text(f"ALTER TABLE {schema}.vfs_calls ADD CONSTRAINT host_rule CHECK (verb <> 'cli')"))

    try:
        await flush_fails(
            "Postgres: the call log's flush breaks a CHECK constraint of the host's", PostgresStorage(url=PG, schema=schema), broke
        )
    finally:
        async with engine.begin() as c:
            await c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


async def libraries(*, hidden: bool) -> None:
    names = ("aiosqlite", "sqlalchemy.engine", "sqlalchemy.pool", "asyncio")
    for level in (logging.INFO, logging.DEBUG):
        for name in names:
            logging.getLogger(name).setLevel(level)
        KEPT.seen.clear()
        with tempfile.TemporaryDirectory() as folder:
            fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(OsPath(folder) / "a.db"), engine_arguments={"hide_parameters": hidden}))
            await fs.write(path="/a.txt", content=PLANTED, authority=SYSTEM)
            await fs.read("/a.txt", authority=SYSTEM)
            await fs.close()
        tally: dict[tuple[str, str], list[int]] = {}
        for name, lvl, shown in KEPT.seen:
            pair = tally.setdefault((name, lvl), [0, 0])
            pair[0] += 1
            pair[1] += PLANTED in shown
        print(f"\n### One write and one read, the libraries' loggers at {logging.getLevelName(level)}\n")
        for (name, lvl), (_all, held) in sorted(tally.items()):
            print(f"- {name} {lvl}: some records: yes; some hold the body: {'YES' if held else 'no'}")
        KEPT.seen.clear()


async def main() -> None:
    await tools_and_policies()
    await sqlite_flush()
    await postgres_flush()
    await libraries(hidden=False)
    await libraries(hidden=True)


asyncio.run(main())
