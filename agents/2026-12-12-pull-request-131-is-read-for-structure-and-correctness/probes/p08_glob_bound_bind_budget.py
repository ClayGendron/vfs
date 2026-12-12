"""P8: does a glob with max_count stay inside the bind budget when its patterns fill a statement?

The bounded branch reads through the paging streams, which put the page key in every arm, while the
arms were packed with no bind charged for a key (paged is false there). The probe sends one glob of
many patterns with and without max_count, first with plain patterns and then with an ext list, whose
values ride in every arm and make each arm wide. It prints the most binds any one statement carried.
In every case tried the count stayed under the budget: the suspicion was not reproduced.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import event

from vfs import InMemoryStorage
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path

SYSTEM = Authority.system()


async def run(patterns: int, max_count: int | None, extensions: int = 0) -> None:
    storage = InMemoryStorage()
    try:
        entries = [Entry(path=Path(f"/data/f{i:02d}.txt"), content="x") for i in range(20)]
        assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
        most = [0]

        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def record(conn, cursor, statement, parameters, context, executemany) -> None:  # noqa: ANN001, ARG001
            most[0] = max(most[0], len(parameters) if hasattr(parameters, "__len__") else 0)

        wanted = tuple(f"/data/*zz{i}*.txt" for i in range(patterns))
        budget = storage._host.parameter_budget
        try:
            ext = ("txt", *(f"e{i}" for i in range(extensions - 1)))[:extensions]
            found = await storage.glob(patterns=wanted, ext=ext, max_count=max_count, authority=SYSTEM)
            answer = f"success={found.success} rows={len(found.rows)} errors={[e.kind.value for e in found.errors]}"
        except Exception as exc:  # noqa: BLE001
            answer = f"raised {type(exc).__name__}: {str(exc).splitlines()[0][:110]}"
        print(f"{patterns} patterns, {extensions} extensions, max_count={max_count}: most binds in one statement {most[0]} (budget {budget}); {answer}")
    finally:
        await storage.close()


async def main() -> None:
    await run(5000, None)
    await run(5000, 2)
    for extensions in (150, 182, 200, 400):
        await run(400, None, extensions)
        await run(400, 2, extensions)


asyncio.run(main())
