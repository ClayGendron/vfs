"""What two calls on one delete set leave on Postgres: over the locks alone, and with the proof of every row a restore brings back.

    timeout 600 env PYTHONPATH=.. uv run python what_two_restores_out_of_one_set_leave.py

``serialize`` is a no-op in this process, and a restore locks its anchors and the deleted rows it names, as the part
decides. The second run adds the guards: the rows beneath a root are read ``FOR UPDATE`` and counted before they are
rewritten or noted, and a parent the call brings back itself is proved after the sets are cleared.
Prints states and counts, never seconds.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from uuid import uuid4

from sqlalchemy import event, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import create_async_engine
from two_locking_reads_plugin import _above, _bounded, _lock_reads, _nothing

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.storage.backends.database import backend, seams, topology, trash
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.database.segments import path_segments
from vfs.storage.backends.database.session_changes import NOTES_KEY
from vfs.storage.backends.postgres import PostgresStorage

event.remove(Engine, "connect", _bounded)  # the plugin bounds each lock wait; here a wait lasts until the release

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
SAVED = {name: getattr(trash, name) for name in (
    "_restore_moved_entry", "_set_members", "_restore_sets", "_claim_restores", "subtree_members_statement")}
RESTORE = backend.restore_rows
notes: list = []
attempts: Counter[str] = Counter()


async def restore_rows(session, tables, *args, judge, **kw):
    attempts["restores judged"] += 1
    refusals, plan = await judge(session)
    if not refusals:
        claims, entry = plan.judged.claims, tables.entry
        await _lock_reads(session, entry, _above(c.dest for c in claims), set())
        ids = [c.row["entry_id"] for c in claims]
        await session.execute(
            select(entry.c.id).where(entry.c.entry_id.in_(ids)).order_by(entry.c.path).with_for_update())
    return await RESTORE(session, tables, *args, judge=judge, **kw)


def guards() -> None:
    async def moved_entry(session, entry, profile, plan, *, now):
        ids = [brought.entry_id for brought in plan.descendants]
        if ids:
            gone = entry.c.deleted_at.is_not(None)
            held = select(entry.c.entry_id).where(entry.c.entry_id.in_(ids), gone).order_by(entry.c.path)
            if len((await session.execute(held.with_for_update())).all()) != len(ids):
                raise StaleSnapshot("a rival took a row out of the set")
        return await SAVED["_restore_moved_entry"](session, entry, profile, plan, now=now)

    async def set_members(session, entry, profile, budget, root_ids):
        held = select(entry.c.id).where(entry.c.trash_root_id.in_(root_ids)).order_by(entry.c.path)
        await session.execute(held.with_for_update())
        return await SAVED["_set_members"](session, entry, profile, budget, root_ids)

    async def claim_restores(call, live, judged, plan, now):
        answer = await SAVED["_claim_restores"](call, live, judged, plan, now)
        entry = call.tables.entry
        minted = {str(path) for path in judged.mint_ids}
        due = {(c.parent_id, str(c.dest.parent_dir)) for c in judged.claims}
        due = {(i, p) for i, p in due if p not in live and p not in minted}
        if due:
            rows = await call.session.execute(select(entry.c.entry_id, entry.c.path).where(
                entry.c.entry_id.in_([i for i, _ in due]), entry.c.deleted_at.is_(None)))
            if due - {tuple(row) for row in rows}:
                raise StaleSnapshot("a parent this call was to bring back is not there")
        return answer

    trash._restore_moved_entry, trash._set_members, trash._claim_restores = moved_entry, set_members, claim_restores


def said(result) -> str:
    result = result[0] if isinstance(result, tuple) else result
    return "ok" if result.success else str([(str(e.kind), str(e.path)) for e in result.errors])


async def damage(schema: str) -> dict[str, int]:
    engine = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            f"SELECT entry_id, parent_id, path, name, deleted_at IS NULL AS live FROM {schema}.vfs_entries"))).all()
        stored = (await conn.execute(text(f"SELECT entry_id, segment FROM {schema}.vfs_segments"))).all()
    await engine.dispose()
    live = {row.entry_id: row for row in rows if row.live}
    held: dict = {}
    for entry_id, segment in stored:
        held.setdefault(entry_id, set()).add(segment)
    orphans = [r for r in live.values() if r.path != "/" and (
        r.parent_id not in live or f"{live[r.parent_id].path.rstrip('/')}/{r.name}" != r.path)]
    return {
        "live rows with no live parent at their parent's path": len(orphans),
        "live rows whose postings are not those of their path": sum(
            held.get(i, set()) != path_segments(r.path) for i, r in live.items()),
        "postings of an entry that is not there": len(set(held) - {row.entry_id for row in rows}),
    }


async def case(title: str, seed: list[str], gone: list[str], verb, rival, *, window: str) -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    owner = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    async with owner.connect() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    storage = PostgresStorage(url=URL, schema=schema)
    fs = AsyncVirtualFileSystem(storage=storage)
    started: list[asyncio.Task] = []
    state: list[str] = []
    notes.clear()

    async def once() -> None:
        if not started:
            started.append(asyncio.create_task(rival(fs, storage)))
            await asyncio.wait(started, timeout=8)
            state.append("returned inside the window" if started[0].done() else "waited")

    async def sets_after(session, *args):
        await once()
        return await SAVED["_restore_sets"](session, *args)

    async def noted(session, *args, **kw):
        kept = session.info[NOTES_KEY] = []
        answer = await restore_rows(session, *args, **kw)
        if answer.success and any(note.path == "/a" for note in kept):
            notes.extend(kept)
        return answer

    try:
        assert (await fs.write(entries=[Entry(path=p, content="x") for p in seed], parents=True)).success
        for path in gone:
            assert (await fs.delete(path)).success
        attempts.clear()
        if window == "clear":
            trash._restore_sets, backend.restore_rows = sets_after, noted
            result = await verb(fs)
        else:
            with seams.installed(window, once):
                result = await verb(fs)
        answer = await started[0]
        print(f"\n### {title}\n\n- the call answered: {said(result)}; the rival {state[0]} and answered: {said(answer)}")
        print(f"- restores judged, both calls and their redrives: {attempts['restores judged']}")
        for what, count in (await damage(schema)).items():
            print(f"- {what}: {count}")
        if window == "clear":
            async with owner.connect() as conn:
                paths = {r.path for r in await conn.execute(text(
                    f"SELECT path FROM {schema}.vfs_entries WHERE deleted_at IS NULL"))}
            named = [note.path for note in notes if note.path.startswith("/a")]
            print(f"- rows the call's notes say it brought back: {len(named)}; of those not live at that path: "
                  f"{len([p for p in named if p not in paths])}")
    finally:
        trash._restore_sets, backend.restore_rows = SAVED["_restore_sets"], restore_rows
        await fs.close()
        async with owner.connect() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await owner.dispose()


async def cases() -> None:
    await case(
        "1. /a and /a/d/z come back in place, and /a/d is restored to /m/d inside the window",
        ["/a/d/y", "/a/d/z", "/a/e", "/m/k"], ["/a/d/z", "/a"],
        lambda fs: fs.restore(paths=["/a", "/a/d/z"]), lambda fs, st: fs.restore("/a/d", to="/m/d"),
        window="restore:post-resolve",
    )
    await case(
        "2. /a is restored to /k0/n, and /a/d/f is restored to /m/f inside the window",
        ["/a/d/f", "/a/d/g", "/m/k", "/k0/k"], ["/a"],
        lambda fs: fs.restore("/a", to="/k0/n"), lambda fs, st: fs.restore("/a/d/f", to="/m/f"),
        window="restore:post-resolve",
    )
    await case(
        "3. /a/d is restored to /k0/n/d, and a slice purges one deleted row beneath /a inside the window",
        ["/a/d/f", "/a/d/g", "/k0/n/k"], ["/a"],
        lambda fs: fs.restore("/a/d", to="/k0/n/d"), lambda fs, st: st.purge_session_folder("/a", limit=1),
        window="restore:post-resolve",
    )
    await case(
        "4. /a comes back in place, and /a/d is restored to /m/d between the notes and the clearing of the set",
        ["/a/d/f", "/a/d/g", "/a/e", "/m/k"], ["/a"],
        lambda fs: fs.restore("/a"), lambda fs, st: fs.restore("/a/d", to="/m/d"), window="clear",
    )


async def main() -> None:
    trash.serialize = topology.serialize = _nothing
    backend.restore_rows = restore_rows
    print("\n## The locks alone")
    await cases()
    guards()
    print("\n## The locks and the guards")
    await cases()


asyncio.run(main())
