"""Shared seeding helpers for the matscale138 probes."""
from __future__ import annotations
from datetime import UTC, datetime
from sqlalchemy import insert, select, func
from vfs import Entry, Path
from vfs.authority import Authority, Principal
SYSTEM = Authority.system()
from vfs.storage.backends.database.revision import bump_revision


def grant_paths(n: int) -> list[str]:
    # depth-7 files spread over 10 x 100 dirs so roads are realistic
    return [f"/org/a{i % 10}/b{i % 100}/c{i}/d/e/doc{i}.txt" for i in range(n)]


async def seed_files(storage, n: int, filler: int = 0) -> None:
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    paths = grant_paths(n)
    for s in range(0, n, 2000):
        r = await storage.write(entries=[Entry(path=Path(p), content="x") for p in paths[s:s+2000]], parents=True, authority=SYSTEM)
        assert r.success, r.errors
    for s in range(0, filler, 5000):
        r = await storage.write(entries=[Entry(path=Path(f"/fill/f{s//5000}/x{i}.txt"), content="y") for i in range(s, min(filler, s+5000))], parents=True, authority=SYSTEM)
        assert r.success, r.errors


async def grant_direct(storage, principal: str, paths: list[str], level: str = "read") -> None:
    host = storage._host
    async with host.session_factory() as session, session.begin():
        now = datetime.now(UTC)
        rev = await bump_revision(session, host.tables)
        rows = [dict(principal_id=principal, path_prefix=p, level=level, granted_by="system", granted_at=now, revision=rev) for p in paths]
        for s in range(0, len(rows), 1000):
            await session.execute(insert(host.tables.grants), rows[s:s+1000])
        revs = host.tables.principal_revisions
        await session.execute(revs.delete().where(revs.c.principal_id == principal))
        await session.execute(insert(revs).values(principal_id=principal, revision=rev))


async def counts(storage) -> dict[str, int]:
    t = storage._host.tables
    out = {}
    async with storage._host.session_factory() as s:
        for name, tab in (("state", t.caller_span_state), ("spans", t.caller_spans), ("roads", t.caller_roads), ("closure", t.principal_closure)):
            out[name] = (await s.execute(select(func.count()).select_from(tab))).scalar_one()
    return out


def who(name: str) -> Authority:
    return Authority.of(Principal(name))
