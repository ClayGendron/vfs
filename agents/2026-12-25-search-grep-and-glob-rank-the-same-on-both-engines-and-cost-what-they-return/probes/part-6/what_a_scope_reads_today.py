"""What `glob`, `grep` and `search` read today for a folder, a list and a literal prefix, on SQLite.

Each call is counted twice, over a store of 2,000 files outside the scope and one of 20,000. The
number beside each is the statements sent and the hundreds of virtual-machine steps SQLite took: an
operation count, never a clock.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as DiskPath

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal, SQLiteStorage

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))


class Meter:
    """Statements and hundreds of virtual-machine steps, from the engine's own connections."""

    def __init__(self, storage: SQLiteStorage) -> None:
        self.sent: list[tuple[str, int, int]] = []
        self.ticks = 0
        engine = storage._host.engine.sync_engine
        event.listen(engine, "before_cursor_execute", self._before)
        event.listen(engine, "after_cursor_execute", self._after)

    def _before(self, conn: object, cursor: object, sql: str, parameters: object, *_: object) -> None:
        raw = conn.connection.driver_connection
        raw = getattr(raw, "_conn", raw)
        raw.set_progress_handler(self._tick, 100)
        self.start = self.ticks

    def _tick(self) -> int:
        self.ticks += 1
        return 0

    def _after(self, conn: object, cursor: object, sql: str, parameters: object, *_: object) -> None:
        if sql.lstrip().upper().startswith(("PRAGMA", "BEGIN", "ANALYZE", "SAVEPOINT", "RELEASE")):
            return
        self.sent.append((sql, len(parameters or ()), self.ticks - self.start))

    def reset(self) -> None:
        self.sent, self.ticks = [], 0

    def reading(self) -> tuple[int, int]:
        return len(self.sent), sum(steps for _, _, steps in self.sent)


def corpus(outside: int) -> list[Entry]:
    body = "refund words in a row here\n"
    made = [Entry(path=f"/other/d{i % 50}/f{i}.txt", content=body) for i in range(outside)]
    made += [Entry(path=f"/pkg{i}/top/g{i}.txt", content=body) for i in range(outside // 10)]
    made += [Entry(path=f"/top/t{i}.txt", content=body) for i in range(20)]
    made += [Entry(path=f"/app/[slug]/s{i}.txt", content=body) for i in range(5)]
    made += [Entry(path=f"/app/b{i}/x.txt", content=body) for i in range(outside // 10)]
    made += [Entry(path=f"/src/comp{i}.txt", content=body) for i in range(10)]
    made += [Entry(path=f"/src/zed{i}.txt", content=body) for i in range(outside // 10)]
    return made


def words(result: object) -> str:
    kept = [str(e.kind).rsplit(".", 1)[-1] for e in result.errors if str(e.severity) != "info"]
    return f"{len(result.rows)} rows" + (f", {kept}" if kept else "")


async def run(outside: int) -> dict[str, str]:
    out: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as home:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        written = await fs.write(corpus(outside), parents=True, authority=SYSTEM)
        assert written.success
        await fs.write([Entry(path="/hid/only.txt", content="refund kept from bob\n")], parents=True, authority=SYSTEM)
        await fs.set_posture("/", "read", authority=SYSTEM)
        await fs.set_posture("/hid", "none", authority=SYSTEM)
        await storage.rebuild()
        meter = Meter(storage)
        listed = [f"/other/d{i % 50}/f{i}.txt" for i in range(1_000)]
        scopes = {
            "top-level folder /top": {"paths": ["/top"]},
            "folder /app/[slug]": {"paths": ["/app/[slug]"]},
            "1,000 listed files": {"paths": listed},
        }
        for name, scope in scopes.items():
            for verb, call in (
                ("glob", fs.glob("*.txt", authority=SYSTEM, **scope)),
                ("grep", fs.grep("refund", output_mode="files", authority=SYSTEM, **scope)),
                ("search", fs.search("refund", authority=SYSTEM, **scope)),
            ):
                meter.reset()
                result = await call
                out[f"{verb}, {name}"] = f"{meter.reading()} {words(result)}"
        for name, call in (
            ("glob('/src/comp*')", fs.glob("/src/comp*", authority=SYSTEM)),
            ("glob('comp*')", fs.glob("comp*", authority=SYSTEM)),
            (
                "grep globs=('/src/comp*',)",
                fs.grep("refund", globs=("/src/comp*",), output_mode="files", authority=SYSTEM),
            ),
        ):
            meter.reset()
            result = await call
            out[name] = f"{meter.reading()} {words(result)}"
        # One page of rows waits on the index, so the pending scan runs.
        waiting = [Entry(path=f"/wait/w{i}.txt", content="refund waits for the index\n") for i in range(outside)]
        await fs.write(waiting, parents=True, authority=SYSTEM)
        for verb, call in (
            ("grep", fs.grep("refund", paths=listed, output_mode="files", authority=SYSTEM)),
            ("search", fs.search("refund", paths=listed, authority=SYSTEM)),
        ):
            meter.reset()
            result = await call
            out[f"{verb}, 1,000 listed files, as many rows pending as outside"] = f"{meter.reading()} {words(result)}"
        for path in ("/hid/only.txt", "/hid/absent.txt", "/other/absent.txt", "/hid"):
            for verb, call in (
                ("glob", fs.glob("*", paths=[path], authority=BOB)),
                ("grep", fs.grep("refund", paths=[path], output_mode="files", authority=BOB)),
                ("search", fs.search("refund", paths=[path], authority=BOB)),
            ):
                meter.reset()
                result = await call
                out[f"bob, {verb} at {path} (statements)"] = f"{meter.reading()[0]} {words(result)}"
        await fs.close()
    return out


async def main() -> None:
    small, large = await run(2_000), await run(20_000)
    print("| Call | 2,000 files outside: (statements, steps/100) | 20,000 files outside |")
    print("|---|---|---|")
    for name in small:
        print(f"| {name} | {small[name]} | {large[name]} |")


asyncio.run(main())
