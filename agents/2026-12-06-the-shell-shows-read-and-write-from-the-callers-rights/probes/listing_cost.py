"""What one 1,000-row `ls` page costs on SQLite today, for each kind of caller the rights derivation meets.

Run: uv run python agents/2026-12-06-the-shell-shows-read-and-write-from-the-callers-rights/probes/listing_cost.py

Counts the statements issued and the rows the verb returns for one page, as the system actor, as a caller
whose rights are partial (a view judges each row), and as a caller who reads the whole mount but may write
only part of it (no view is built today). Each statement is printed with its first words and its bind
count, marked where it fetches the rights columns.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
ROWS = 1_000


async def main() -> None:
    storage = InMemoryStorage()
    entries = [Entry(path=Path(f"/d/f{i:04d}.txt"), content=f"{i}") for i in range(ROWS)]
    assert (await storage.mkdir(path=Path("/d"), authority=SYSTEM)).success
    written = await storage.write(entries=entries, authority=SYSTEM)
    assert written.success, written.errors[:1]
    # ann: list on /d and read on every tenth file. bob: read on /, contribute on every tenth file.
    grants = [("/d", "ann", "list"), ("/", "bob", "read")]
    grants += [
        (f"/d/f{i:04d}.txt", who, level)
        for i in range(0, ROWS, 10)
        for who, level in [("ann", "read"), ("bob", "contribute")]
    ]
    for path, who, level in grants:
        assert (await storage.grant(path=Path(path), principal=who, level=level, authority=SYSTEM)).success
    sent: list[tuple[str, int]] = []

    def record(_conn, _cursor, statement, parameters, _context, executemany) -> None:  # noqa: ANN001
        binds = len(parameters) if isinstance(parameters, (list, tuple, dict)) else 0
        rights = "owner_id" in statement and "everyone_level" in statement
        sent.append((("[rights columns] " if rights else "") + " ".join(statement.split())[:80], binds))

    event.listen(storage.engine.sync_engine, "before_cursor_execute", record)
    for name, who in [("system", SYSTEM), ("partial (ann)", ANN), ("reads whole, writes part (bob)", BOB)]:
        for _ in range(2):  # the first call warms the rights cache; the second is the steady state
            sent.clear()
            result = await storage.ls(path=Path("/d"), limit=ROWS, authority=who)
        assert result.success, result.errors
        print(f"{name}: {len(sent)} statements, {len(result.rows)} rows returned")
        for statement, binds in sent:
            print(f"    {binds:>5} binds  {statement}")
    await storage.close()


asyncio.run(main())
