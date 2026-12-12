"""Audit WRITE_GATED_OPS, statement counts, and refusal ordering for all 16 mutating verbs at 4cfbc4a.

Run: timeout 60 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any

from sqlalchemy import event, update

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.ops import GRANT_WRITE_OPS, MODE_OPS, MUTATING_OPS, WRITE_GATED_OPS
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Iterator

_QUIET = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA")
_WRITES = ("INSERT", "UPDATE", "DELETE")


@contextmanager
def trace_sql(storage: SQLiteStorage) -> Iterator[list[tuple[str, str]]]:
    seen: list[tuple[str, str]] = []

    def record(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        head = statement.lstrip().upper()
        if not head.startswith(_QUIET) and not head.startswith("ANALYZE") and "sqlite_stat" not in statement:
            verb = head.split()[0]
            compact = " ".join(statement.split())
            seen.append((verb, compact))

    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


def fmt_errors(res: Any) -> str:
    if res.success and not res.errors:
        return "OK"
    parts = []
    for e in res.errors:
        target = e.data.get("vfs.target") if e.data else None
        parts.append(
            f"{e.severity.value}:{e.kind.value}(path={e.path}, target={target}, data_keys={sorted(e.data) if e.data else []}, message={e.message!r})"
        )
    return "; ".join(parts)


async def probe_surface() -> None:
    print("=== 1. WRITE_GATED_OPS surface at 4cfbc4a ===")
    print(f"MUTATING_OPS ({len(MUTATING_OPS)}): {sorted(MUTATING_OPS)}")
    print(f"MODE_OPS ({len(MODE_OPS)}): {sorted(MODE_OPS)}")
    print(f"GRANT_WRITE_OPS ({len(GRANT_WRITE_OPS)}): {sorted(GRANT_WRITE_OPS)}")
    print(f"WRITE_GATED_OPS ({len(WRITE_GATED_OPS)}): {sorted(WRITE_GATED_OPS)}")
    print()


async def probe_all_16_verbs() -> None:
    print("=== 2. All 16 mutating verbs: passing vs refused statements & refusal shapes ===")
    system = Authority.system()
    writer = Authority.of(Principal("writer"))
    scout = Authority.of(Principal("scout"))
    anon = Authority.anonymous()

    async def fresh_world(folder: str, posture: str = "none") -> SQLiteStorage:
        s = SQLiteStorage(path=FilePath(folder) / "db.sqlite", posture=posture)
        assert (await s.mkdir(path=Path("/work"), authority=system)).success
        assert (await s.write(entries=[Entry(path=Path("/work/a.md"), content="alpha\n")], authority=system)).success
        assert (await s.write(entries=[Entry(path=Path("/work/b.md"), content="beta\n")], authority=system)).success
        assert (await s.write(entries=[Entry(path=Path("/work/del.md"), content="gone\n")], authority=system)).success
        assert (await s.delete(path=Path("/work/del.md"), authority=system)).success
        assert (await s.write(entries=[Entry(path=Path("/work/des.md"), content="bye\n")], authority=system)).success
        assert (await s.set_posture(path=Path("/work/des.md"), posture="read_write", authority=system)).success
        assert (await s.delete(path=Path("/work/des.md"), authority=system)).success
        assert (await s.mkedge(edges=[Edge(source=Path("/work/a.md"), target=Path("/work/b.md"), edge_type="rel")], authority=system)).success
        assert (await s.grant(path=Path("/work"), principal="writer", level="read_write", authority=system)).success
        assert (await s.grant(path=Path("/work/a.md"), principal="scout", level="read", authority=system)).success
        # Warm caches for writer and scout
        await s.stat(path=Path("/work"), authority=writer)
        await s.stat(path=Path("/work"), authority=scout)
        return s

    cases: list[tuple[str, Any, Any]] = [
        ("write(ok)", writer, lambda s: s.write(entries=[Entry(path=Path("/work/new.md"), content="hi")], authority=writer)),
        ("write(denied)", scout, lambda s: s.write(entries=[Entry(path=Path("/work/a.md"), content="hi")], authority=scout)),
        ("write(bodiless+denied)", scout, lambda s: s.write(entries=[Entry(path=Path("/work/a.md"), source="bytes")], authority=scout)),
        ("write(append 2 files)", scout, lambda s: s.write(entries=[Entry(path=Path("/work/a.md"), content="x"), Entry(path=Path("/work/b.md"), content="y")], append=True, authority=scout)),
        ("write(append+executable)", scout, lambda s: s.write(entries=[Entry(path=Path("/work/a.md"), content="x", executable=True)], append=True, authority=scout)),
        ("write(append+ABSENT)", scout, lambda s: s.write(entries=[Entry(path=Path("/work/a.md"), content="x")], append=True, if_vids={Path("/work/a.md"): ABSENT}, authority=scout)),
        ("edit(ok)", writer, lambda s: s.edit(path=Path("/work/a.md"), edits=[EditOperation("alpha", "gamma")], authority=writer)),
        ("edit(denied)", scout, lambda s: s.edit(path=Path("/work/a.md"), edits=[EditOperation("alpha", "gamma")], authority=scout)),
        ("chmod(ok)", writer, lambda s: s.chmod(path=Path("/work/a.md"), executable=True, authority=writer)),
        ("chmod(denied)", scout, lambda s: s.chmod(path=Path("/work/a.md"), executable=True, authority=scout)),
        ("delete(ok)", writer, lambda s: s.delete(path=Path("/work/b.md"), authority=writer)),
        ("delete(denied)", scout, lambda s: s.delete(path=Path("/work/a.md"), authority=scout)),
        ("restore(ok)", writer, lambda s: s.restore(path=Path("/work/del.md"), authority=writer)),
        ("restore(hidden)", scout, lambda s: s.restore(path=Path("/work/del.md"), authority=scout)),
        ("destroy(trash ok)", writer, lambda s: s.destroy(path=Path("/.vfs/trash/work/des.md"), authority=writer)),
        ("destroy(trash hidden)", scout, lambda s: s.destroy(path=Path("/.vfs/trash/work/del.md"), authority=scout)),
        ("destroy(bad addr)", scout, lambda s: s.destroy(path=Path("/work/a.md"), authority=scout)),
        ("mkdir(ok)", writer, lambda s: s.mkdir(path=Path("/work/sub"), authority=writer)),
        ("mkdir(denied)", scout, lambda s: s.mkdir(path=Path("/work/sub"), authority=scout)),
        ("move(ok)", writer, lambda s: s.move(operations=[ResolvedPair(Path("/work/b.md"), Path("/work/b2.md"))], authority=writer)),
        ("move(denied)", scout, lambda s: s.move(operations=[ResolvedPair(Path("/work/a.md"), Path("/work/a2.md"))], authority=scout)),
        ("copy(ok)", writer, lambda s: s.copy(operations=[ResolvedPair(Path("/work/a.md"), Path("/work/a2.md"))], authority=writer)),
        ("copy(denied)", scout, lambda s: s.copy(operations=[ResolvedPair(Path("/work/a.md"), Path("/work/a2.md"))], authority=scout)),
        ("mkedge(ok)", writer, lambda s: s.mkedge(edges=[Edge(source=Path("/work/b.md"), target=Path("/work/a.md"), edge_type="see")], authority=writer)),
        ("mkedge(denied)", scout, lambda s: s.mkedge(edges=[Edge(source=Path("/work/a.md"), target=Path("/work/b.md"), edge_type="see")], authority=scout)),
        ("rmedge(ok)", writer, lambda s: s.rmedge(edges=[Edge(source=Path("/work/a.md"), target=Path("/work/b.md"), edge_type="rel")], authority=writer)),
        ("rmedge(denied)", scout, lambda s: s.rmedge(edges=[Edge(source=Path("/work/a.md"), target=Path("/work/b.md"), edge_type="rel")], authority=scout)),
        ("grant(ok)", writer, lambda s: s.grant(path=Path("/work/a.md"), principal="bob", level="read", authority=writer)),
        ("grant(denied)", scout, lambda s: s.grant(path=Path("/work/a.md"), principal="bob", level="read", authority=scout)),
        ("grant(bad principal)", scout, lambda s: s.grant(path=Path("/work/a.md"), principal="*", level="read", authority=scout)),
        ("revoke(ok)", writer, lambda s: s.revoke(path=Path("/work/a.md"), principal="scout", authority=writer)),
        ("revoke(denied)", scout, lambda s: s.revoke(path=Path("/work/a.md"), principal="writer", authority=scout)),
        ("set_posture(ok)", writer, lambda s: s.set_posture(path=Path("/work/a.md"), posture="read", authority=writer)),
        ("set_posture(denied)", scout, lambda s: s.set_posture(path=Path("/work/a.md"), posture="read", authority=scout)),
        ("add_member(denied)", writer, lambda s: s.add_member(group="group:g", member="bob", authority=writer)),
        ("remove_member(denied)", writer, lambda s: s.remove_member(group="group:g", member="bob", authority=writer)),
        ("add_member(anon)", anon, lambda s: s.add_member(group="group:g", member="bob", authority=anon)),
    ]

    for label, _who, call in cases:
        with tempfile.TemporaryDirectory() as folder:
            s = await fresh_world(folder)
            with trace_sql(s) as sql:
                res = await call(s)
            await s.close()
        heads = [v for v, _ in sql]
        first_w = next((i for i, v in enumerate(heads) if v in _WRITES), len(heads))
        print(f"{label:<26} total={len(heads):>2} pre_write={first_w:>2} verbs={heads} -> {fmt_errors(res)}")
    print()


async def probe_chmod_and_restore_and_destroy_details() -> None:
    print("=== 3. Detailed SQL sequences: chmod, refused restore (1 target), mixed restore, destroy head ===")
    system = Authority.system()
    writer = Authority.of(Principal("writer"))
    scout = Authority.of(Principal("scout"))

    with tempfile.TemporaryDirectory() as folder:
        s = SQLiteStorage(path=FilePath(folder) / "db.sqlite", posture="none")
        assert (await s.mkdir(path=Path("/work"), authority=system)).success
        assert (await s.write(entries=[Entry(path=Path("/work/a.md"), content="alpha\n")], authority=system)).success
        assert (await s.write(entries=[Entry(path=Path("/work/b.md"), content="beta\n")], authority=system)).success
        assert (await s.grant(path=Path("/work"), principal="writer", level="read_write", authority=system)).success
        assert (await s.grant(path=Path("/work/a.md"), principal="scout", level="read", authority=system)).success
        await s.stat(path=Path("/work"), authority=writer)
        await s.stat(path=Path("/work"), authority=scout)

        # chmod(ok) exact SQL sequence
        with trace_sql(s) as sql:
            res = await s.chmod(path=Path("/work/a.md"), executable=True, authority=writer)
        print(f"chmod(ok) ({len(sql)} stmts, success={res.success}):")
        for i, (v, stmt) in enumerate(sql, 1):
            print(f"  {i:>2}. [{v}] {stmt[:110]}")

        # chmod(denied) exact SQL sequence
        with trace_sql(s) as sql:
            res = await s.chmod(path=Path("/work/a.md"), executable=False, authority=scout)
        print(f"chmod(denied) ({len(sql)} stmts, {fmt_errors(res)}):")
        for i, (v, stmt) in enumerate(sql, 1):
            print(f"  {i:>2}. [{v}] {stmt[:110]}")

        # delete /work/a.md and /work/b.md for restore probes
        assert (await s.delete(path=Path("/work/a.md"), authority=system)).success
        assert (await s.delete(path=Path("/work/b.md"), authority=system)).success

        # Refused restore of 1 hidden target by scout
        with trace_sql(s) as sql:
            res = await s.restore(path=Path("/work/b.md"), authority=scout)
        print(f"restore(1 hidden target) ({len(sql)} stmts, {fmt_errors(res)}):")
        for i, (v, stmt) in enumerate(sql, 1):
            print(f"  {i:>2}. [{v}] {stmt[:110]}")

        # Mixed restore: one row scout may not restore (/work/a.md, read only) and one owned by scout with stale vid
        assert (await s.write(entries=[Entry(path=Path("/work/mine.md"), content="m")], authority=system)).success
        assert (await s.grant(path=Path("/work/mine.md"), principal="scout", level="read_write", authority=system)).success
        del_mine = await s.delete(path=Path("/work/mine.md"), authority=system)
        assert del_mine.success
        # Use wrong vid for /work/mine.md (e.g. from /work/a.md or fabricated valid vid shape)
        bad_vid = del_mine.rows[0].vid
        # Bump mine by restoring and re-deleting so bad_vid is genuinely stale
        assert (await s.restore(path=Path("/work/mine.md"), authority=system)).success
        assert (await s.delete(path=Path("/work/mine.md"), authority=system)).success
        for order_name, pair in [
            ("denied-then-stale", [Path("/work/a.md"), Path("/work/mine.md")]),
            ("stale-then-denied", [Path("/work/mine.md"), Path("/work/a.md")]),
        ]:
            res = await s.restore(paths=pair, if_vids={Path("/work/mine.md"): bad_vid}, authority=scout)
            print(f"mixed restore ({order_name}): {fmt_errors(res)}")

        await s.close()

    # Destroy at TRASH_ROOT with open posture at root, but an expired deleted row stamped with read label
    with tempfile.TemporaryDirectory() as folder:
        s = SQLiteStorage(path=FilePath(folder) / "db.sqlite", posture="read_write", trash_days=1)
        assert (await s.mkdir(path=Path("/work"), authority=system)).success
        assert (await s.set_posture(path=Path("/work"), posture="read", authority=system)).success
        assert (await s.write(entries=[Entry(path=Path("/work/old.md"), content="old")], authority=system)).success
        assert (await s.delete(path=Path("/work/old.md"), authority=system)).success
        # Re-open posture at /work to read_write, then manually stamp /work/old.md as expired and everyone_level=2 (read)
        # to simulate a deleted row whose label is below read_write while postures are open
        assert (await s.set_posture(path=Path("/work"), posture="read_write", authority=system)).success
        old_time = datetime.now(UTC) - timedelta(days=5)
        async with s._host.session_factory() as session:
            entry = s._host.tables.entry
            await session.execute(
                update(entry)
                .where(entry.c.path == "/work/old.md")
                .values(deleted_at=old_time, everyone_level=2)
            )
            await session.commit()
        await s.stat(path=Path("/work"), authority=scout)
        with trace_sql(s) as sql:
            res = await s.destroy(path=Path("/.vfs/trash"), authority=scout)
        print(f"destroy(TRASH_ROOT, expired row label<read_write) ({len(sql)} stmts, {fmt_errors(res)}):")
        for i, (v, stmt) in enumerate(sql, 1):
            print(f"  {i:>2}. [{v}] {stmt[:110]}")
        await s.close()


async def main() -> None:
    await probe_surface()
    await probe_all_16_verbs()
    await probe_chmod_and_restore_and_destroy_details()


asyncio.run(main())
