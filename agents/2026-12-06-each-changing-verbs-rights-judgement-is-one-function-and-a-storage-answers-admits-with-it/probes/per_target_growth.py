"""Measure pre-write statement counts across batch sizes 1, 10, 100 (and 1,000 / 10,000 for write) on SQLite at 4cfbc4a.

Tests both open posture (named caller with no grant of its own, so subtrees/admit_destinations run)
and private posture with a covering read_write grant on /work (so covers_subtree short-circuits).

Run: timeout 90 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import tempfile
from contextlib import contextmanager
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any

from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.replace import EditOperation

if TYPE_CHECKING:
    from collections.abc import Iterator

_QUIET = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA")
_WRITES = ("INSERT", "UPDATE", "DELETE")


@contextmanager
def counted(storage: SQLiteStorage) -> Iterator[list[str]]:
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


def pre_write_count(seen: list[str]) -> int:
    return next((i for i, v in enumerate(seen) if v in _WRITES), len(seen))


async def probe_write_scale() -> None:
    print("=== Write gate scaling (named caller with cached read_write grant on /work) ===")
    system = Authority.system()
    writer = Authority.of(Principal("writer"))
    for size in (1, 10, 100, 1000, 10000):
        with tempfile.TemporaryDirectory() as folder:
            s = SQLiteStorage(path=FilePath(folder) / "db.sqlite", posture="none")
            assert (await s.mkdir(path=Path("/work"), authority=system)).success
            assert (await s.grant(path=Path("/work"), principal="writer", level="read_write", authority=system)).success
            await s.stat(path=Path("/work"), authority=writer)
            entries = [Entry(path=Path(f"/work/f{i}.md"), content="x") for i in range(size)]
            # Simulate unfenced read-session gate directly (as admits will run it)
            with counted(s) as proof_seen:
                async with s._host.session_factory() as session:
                    gate = await s._gate(session, writer, s._host.tables and __import__("vfs.ops", fromlist=["VERB_RUNGS"]).VERB_RUNGS["write"])
                    assert not hasattr(gate, "kind")
                    refusals = await gate.targets(session, [e.path for e in entries], "upsert", parents=False)
                    assert refusals == []
            # Also run full write for size <= 100
            if size <= 100:
                with counted(s) as verb_seen:
                    res = await s.write(entries=entries, authority=writer)
                assert res.success
                print(f"write {size:>5} files: proof={len(proof_seen):>2} SELECTs, verb_total={len(verb_seen):>2}, verb_pre_write={pre_write_count(verb_seen):>2}")
            else:
                print(f"write {size:>5} files: proof={len(proof_seen):>2} SELECTs")
            await s.close()
    print()


async def probe_batch_verbs(mode: str) -> None:
    """mode='open_no_grant' (default read_write posture, caller has no grant) or 'granted' (private posture, read_write on /work)."""
    print(f"=== Per-target statement counts before first write: {mode} ===")
    system = Authority.system()
    caller = Authority.of(Principal("caller"))

    for verb in ("edit", "chmod", "delete_dir_cascade", "delete_file_nocascade", "restore_dir", "restore_file", "move", "copy", "mkedge", "rmedge"):
        counts: list[tuple[int, int, int]] = []
        for size in (1, 10, 100):
            with tempfile.TemporaryDirectory() as folder:
                posture = "read_write" if mode == "open_no_grant" else "none"
                s = SQLiteStorage(path=FilePath(folder) / "db.sqlite", posture=posture)
                assert (await s.mkdir(path=Path("/work"), authority=system)).success
                if mode == "granted":
                    assert (await s.grant(path=Path("/work"), principal="caller", level="read_write", authority=system)).success

                if verb in ("edit", "chmod", "delete_file_nocascade", "restore_file"):
                    entries = [Entry(path=Path(f"/work/f{i}.md"), content="hello\n") for i in range(size)]
                    assert (await s.write(entries=entries, authority=system)).success
                    targets = [Path(f"/work/f{i}.md") for i in range(size)]
                    if verb == "restore_file":
                        assert (await s.delete(paths=targets, authority=system)).success
                elif verb in ("delete_dir_cascade", "restore_dir"):
                    entries = [Entry(path=Path(f"/work/d{i}/x.md"), content="x") for i in range(size)]
                    assert (await s.write(entries=entries, parents=True, authority=system)).success
                    targets = [Path(f"/work/d{i}") for i in range(size)]
                    if verb == "restore_dir":
                        assert (await s.delete(paths=targets, authority=system)).success
                elif verb in ("move", "copy"):
                    entries = [Entry(path=Path(f"/work/d{i}/x.md"), content="x") for i in range(size)]
                    assert (await s.write(entries=entries, parents=True, authority=system)).success
                    pairs = [ResolvedPair(Path(f"/work/d{i}"), Path(f"/work/t{i}")) for i in range(size)]
                elif verb in ("mkedge", "rmedge"):
                    entries = [Entry(path=Path(f"/work/a{i}.md"), content="a") for i in range(size)] + [
                        Entry(path=Path(f"/work/b{i}.md"), content="b") for i in range(size)
                    ]
                    assert (await s.write(entries=entries, authority=system)).success
                    edges = [Edge(source=Path(f"/work/a{i}.md"), target=Path(f"/work/b{i}.md"), edge_type="rel") for i in range(size)]
                    if verb == "rmedge":
                        assert (await s.mkedge(edges=edges, authority=system)).success

                await s.stat(path=Path("/work"), authority=caller)

                with counted(s) as seen:
                    if verb == "edit":
                        res = await s.edit(paths=targets, edits=[EditOperation("hello", "world")], authority=caller)
                    elif verb == "chmod":
                        res = await s.chmod(paths=targets, executable=True, authority=caller)
                    elif verb == "delete_dir_cascade":
                        res = await s.delete(paths=targets, cascade=True, authority=caller)
                    elif verb == "delete_file_nocascade":
                        res = await s.delete(paths=targets, cascade=False, authority=caller)
                    elif verb in ("restore_dir", "restore_file"):
                        res = await s.restore(paths=targets, authority=caller)
                    elif verb == "move":
                        res = await s.move(operations=pairs, authority=caller)
                    elif verb == "copy":
                        res = await s.copy(operations=pairs, authority=caller)
                    elif verb == "mkedge":
                        res = await s.mkedge(edges=edges, authority=caller)
                    elif verb == "rmedge":
                        res = await s.rmedge(edges=edges, authority=caller)
                assert res.success, (verb, mode, size, res.errors)
                counts.append((size, pre_write_count(seen), len(seen)))
                await s.close()
        summary = ", ".join(f"N={n}: pre_write={pw} (total={tot})" for n, pw, tot in counts)
        print(f"  {verb:<24} {summary}")
    print()


async def main() -> None:
    await probe_write_scale()
    await probe_batch_verbs("open_no_grant")
    await probe_batch_verbs("granted")


asyncio.run(main())
