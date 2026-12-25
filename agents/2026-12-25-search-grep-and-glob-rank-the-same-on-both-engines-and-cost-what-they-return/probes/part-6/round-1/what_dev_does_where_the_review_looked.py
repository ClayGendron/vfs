"""Four things `dev` does that the review of part 6 turned on. SQLite; counts, never a clock.

1. A listed file beside a narrower glob of its own folder: how many rows `glob`, `grep` and `search` answer.
2. A `grep` whose clock passes a moment while its candidates are fetched: how many rows it still answers.
3. Which globs of one folder's children are given the lookup of their folder.
4. The statements a paged and an unpaged `glob` sends over 40 literal paths, hidden and absent.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as DiskPath
from time import monotonic
from unittest.mock import patch

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal, SQLiteStorage
from vfs.pattern_matching import compile_filter
from vfs.storage.backends.database import grep as grep_module
from vfs.storage.backends.database.reads import _direct_child_parent

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
BODY = "refund words in a row here\n"


async def main() -> None:
    print("# What dev does where the review looked\n")
    with tempfile.TemporaryDirectory() as home:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        made = [Entry(path=f"/src/f{i}.py", content=BODY) for i in range(30)]
        made += [Entry(path="/src/readme.md", content=BODY), Entry(path="/src/other.md", content=BODY)]
        made += [Entry(path=f"/hid/h{i:02}.txt", content=BODY) for i in range(40)]
        assert (await fs.write(made, parents=True, authority=SYSTEM)).success
        globs = ("/src/*.py", "/src/readme.md")
        for state in ("pending", "indexed"):
            if state == "indexed":
                await storage.rebuild()
            found = [
                len((await fs.glob("/src/{*.py,readme.md}", authority=SYSTEM)).rows),
                len((await fs.grep("refund", globs=globs, authority=SYSTEM)).rows),
                len((await fs.grep("refund", globs=globs, allow_scan=True, authority=SYSTEM)).rows),
                len((await fs.search("refund", globs=globs, limit=100, authority=SYSTEM)).rows),
            ]
            print(
                f"- 30 `.py` files and one listed file, {state}: glob, grep, grep with allow_scan, search answer {found}"
            )

        fetch = grep_module._entries_for_docs
        for late in (0.0, 6.0, 11.0):
            shift = [0.0]
            held = [0]

            async def slow(
                *args: object, shift: list[float] = shift, held: list[int] = held, late: float = late, **kw: object
            ):  # noqa: ANN202
                rows = await fetch(*args, **kw)  # type: ignore[arg-type]
                held[0], shift[0] = len(rows), late
                return rows

            with (
                patch.object(grep_module, "_entries_for_docs", slow),
                patch("vfs.deadline.monotonic", lambda shift=shift: monotonic() + shift[0]),
            ):
                result = await fs.grep("refund", paths=["/src"], authority=SYSTEM)
            kinds = [error.kind.value for error in result.errors]
            print(
                f"- the clock moves {late:g} s of a 10 s wall during the fetch of {held[0]} candidates: "
                f"{len(result.rows)} rows, records {kinds}"
            )

        for pattern in ("/src/comp*", "/src/comp?.py", "/src/*.py", "/src/main.py", "/src/[ab]*", "/comp*", "/*"):
            print(
                f"- the folder looked up for `{pattern}`: {_direct_child_parent(compile_filter(pattern), fold=False, trashed=False)}"
            )

        await fs.set_posture("/", "read", authority=SYSTEM)
        await fs.set_posture("/hid", "none", authority=SYSTEM)
        sent: list[str] = []

        def before(conn: object, cursor: object, sql: str, *_: object) -> None:
            if not sql.lstrip().upper().startswith(("PRAGMA", "BEGIN", "SAVEPOINT", "RELEASE", "SET")):
                sent.append(sql)

        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", before)
        hidden = "/hid/{" + ",".join(f"h{i:02}.txt" for i in range(40)) + "}"
        absent = "/hid/{" + ",".join(f"a{i:02}.txt" for i in range(40)) + "}"
        await fs.glob(hidden, authority=BOB)
        for name, extra in (
            ("no page", {}),
            ("limit 1", {"limit": 1}),
            ("limit 20", {"limit": 20}),
            ("max_count 1", {"max_count": 1}),
        ):
            counts = []
            for pattern in (hidden, absent):
                sent.clear()
                result = await fs.glob(pattern, authority=BOB, **extra)
                assert result.success and not result.rows
                counts.append(len(sent))
            print(
                f"- glob of 40 literal paths, {name}: {counts[0]} statements where all are hidden, "
                f"{counts[1]} where none exists"
            )
        await fs.close()


asyncio.run(main())
