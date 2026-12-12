"""Probe intra-batch chained move/copy scenarios (review H1) on InMemoryStorage and SQLiteStorage at 4cfbc4a.

Case A: chained copy and move where pair 1 places rows under /work/x/sub and pair 2 transfers /work/x -> /work/c
        with a read posture at /work/c/sub (below add). Gate (admit_destinations) passes; body refuses via admit_created.
Case B: interleaved non-rights error (missing pair 2) beside intra-batch rights refusal (pair 3 hitting /work/c/sub).
Case C: chained move where pair 1 moves a system-owned row into an add-posture dir owned by caller, lowering its
        everyone_level to add, and pair 2 moves that dir -> hits admit() at topology.py:474 (StaleSnapshot -> conflict).

Run: timeout 60 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import tempfile
from contextlib import contextmanager
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.ops import VERB_RUNGS
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database.authorized import admit_destinations
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    from collections.abc import Iterator

_QUIET = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA")
_WRITES = ("INSERT", "UPDATE", "DELETE")


@contextmanager
def counted(storage: Any) -> Iterator[list[str]]:
    seen: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        head = statement.lstrip().upper()
        if not head.startswith(_QUIET) and not head.startswith("ANALYZE") and "sqlite_stat" not in statement:
            seen.append(head.split()[0])

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def run_gate_only(storage: Any, op: str, pairs: list[ResolvedPair], who: Authority) -> list[Any]:
    needs = VERB_RUNGS[op]
    passing = needs.primary if op == "move" else needs.passing or needs.primary
    async with storage._host.session_factory() as session:
        checks = await storage._gate(session, who, needs)
        if hasattr(checks, "kind"):
            return [checks]
        sources = [p.src for p in pairs]
        refusals = await checks.targets(session, sources, "modify" if op == "move" else "read")
        refusals += await checks.targets(session, [p.dest for p in pairs if p.dest != p.src], "create")
        refusals = refusals or await checks.subtrees(session, sources, passing)
        return refusals or await admit_destinations(session, storage._host, checks, op, pairs)


async def case_a(backend_name: str, op: str) -> None:
    system = Authority.system()
    caller = Authority.of(Principal("caller"))
    with tempfile.TemporaryDirectory() as folder:
        s = InMemoryStorage() if backend_name == "memory" else SQLiteStorage(path=FilePath(folder) / "db.sqlite", posture="read_write")
        assert (await s.write(entries=[Entry(path=Path("/work/a/sub/f.md"), content="hi")], parents=True, authority=system)).success
        assert (await s.mkdir(path=Path("/work/x"), parents=True, authority=system)).success
        assert (await s.set_posture(path=Path("/work/c/sub"), posture="read", authority=system)).success
        pairs = [
            ResolvedPair(Path("/work/a/sub"), Path("/work/x/sub")),
            ResolvedPair(Path("/work/x"), Path("/work/c")),
        ]
        gate_refusals = await run_gate_only(s, op, pairs, caller)
        with counted(s) as sql:
            res = await getattr(s, op)(operations=pairs, authority=caller)
        # Verify nothing committed (rollback)
        check_x = await s.stat(path=Path("/work/x/sub"), authority=system)
        check_c = await s.stat(path=Path("/work/c"), authority=system)
        await s.close()
    writes = sum(1 for v in sql if v in _WRITES)
    errs = [(e.kind.value, str(e.path), e.data.get("vfs.target") if e.data else None, e.message) for e in res.errors]
    print(
        f"Case A [{backend_name:<6} {op:<4}]: gate_only={gate_refusals}, verb_success={res.success}, "
        f"writes_before_rollback={writes}, total_stmts={len(sql)}, rolled_back={not check_x.success and not check_c.success}, errors={errs}"
    )


async def case_b() -> None:
    system = Authority.system()
    caller = Authority.of(Principal("caller"))
    s = InMemoryStorage()
    assert (await s.write(entries=[Entry(path=Path("/work/a/sub/f.md"), content="hi")], parents=True, authority=system)).success
    assert (await s.mkdir(path=Path("/work/x"), parents=True, authority=system)).success
    assert (await s.set_posture(path=Path("/work/c/sub"), posture="read", authority=system)).success
    assert (await s.write(entries=[Entry(path=Path("/work/occ"), content="occ")], parents=True, authority=system)).success
    pairs = [
        ResolvedPair(Path("/work/a/sub"), Path("/work/x/sub")),
        ResolvedPair(Path("/work/a/sub/f.md"), Path("/work/occ")),
        ResolvedPair(Path("/work/x"), Path("/work/c")),
    ]
    gate_refusals = await run_gate_only(s, "copy", pairs, caller)
    res = await s.copy(operations=pairs, authority=caller)
    await s.close()
    errs = [(e.kind.value, str(e.path), e.data.get("vfs.target") if e.data else None) for e in res.errors]
    print(f"Case B [interleaved exists + admit_created]: gate_only={gate_refusals}, verb_errors={errs}")


async def case_c() -> None:
    system = Authority.system()
    caller = Authority.of(Principal("caller"))
    s = InMemoryStorage()
    assert (await s.write(entries=[Entry(path=Path("/work/a/sub/f.md"), content="hi")], parents=True, authority=system)).success
    assert (await s.set_posture(path=Path("/work/x"), posture="add", authority=system)).success
    # /work/x itself is created by caller so caller owns it (passes owner floor at read_write)
    assert (await s.mkdir(path=Path("/work/x"), parents=False, authority=caller)).success
    pairs = [
        ResolvedPair(Path("/work/a/sub"), Path("/work/x/sub")),
        ResolvedPair(Path("/work/x"), Path("/work/c")),
    ]
    gate_refusals = await run_gate_only(s, "move", pairs, caller)
    res = await s.move(operations=pairs, authority=caller)
    await s.close()
    errs = [(e.kind.value, str(e.path), e.message) for e in res.errors]
    print(f"Case C [chained move lowering label -> admit()]: gate_only={gate_refusals}, verb_success={res.success}, verb_errors={errs}")


async def main() -> None:
    for backend in ("memory", "sqlite"):
        for op in ("copy", "move"):
            await case_a(backend, op)
    await case_b()
    await case_c()


asyncio.run(main())
