"""Which plan Postgres picks for the two range deletes as more of the table lies below the bound.

Run from the repository root, with a Postgres server at part 5's URL:
``uv run python agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/probes/part_8_which_plan_postgres_picks_when_its_statistics_are_stale.py``

The tables are part 5's chosen layout with 1,000,000 calls, analyzed once. The probe asks for the plan of
``DELETE ... WHERE call_id <= :bound`` on each table with the bound at 0.5% to 30% of the table. It then really
removes the rows below 20%, leaves the statistics as they were, and runs the next chunk's two deletes under
``EXPLAIN ANALYZE``, once as planned and once with sequential scans turned off. Last it removes the rows below 40% and plans the\nnext chunk's deletes twice: as a range below the bound, and as a range from the oldest standing id to the bound.
"""

import asyncio
import os
import random
import sys
from datetime import timedelta

sys.path.insert(0, ".")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import part_5_what_the_subjects_and_the_lookups_cost as p5
import part_8_what_removing_a_days_expired_calls_costs as p8
from sqlalchemy import MetaData, delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from ulid import ULID
from vfs.storage.backends.database.bulk import bulk_insert


async def main():
    schema = f"probe_{ULID()!s}".lower()
    engine = create_async_engine(p5.POSTGRES_URL)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        metadata = MetaData(schema=schema)
        calls, subjects = p5.tables(metadata, p8.LAYOUT)
        async with engine.begin() as conn:
            await conn.run_sync(metadata.create_all)
        rng = random.Random(5)
        span = timedelta(days=7) / 20
        for part in range(20):
            rows, srows = p5.make_rows(50_000, p5.START + span * part, span, rng, p8.LAYOUT)
            async with AsyncSession(engine) as s, s.begin():
                await bulk_insert(s, calls, rows)
                await bulk_insert(s, subjects, srows)
        async with engine.connect() as conn:
            await conn.execute(text("ANALYZE"))
            await conn.commit()
            for share in (0.005, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30):
                bound = p8.floor_id(p5.START + timedelta(days=7) * share)
                for table in (subjects, calls):
                    plan = (
                        await conn.execute(p8.Explain(delete(table).where(table.c.call_id <= bound), "EXPLAIN "))
                    ).all()
                    print(f"{share:>6.1%} {table.name:<20} {str(plan[1][0]).strip()[:95]}")
            # the same bounds after the rows below 20% are really gone and the statistics are not refreshed
            await conn.execute(
                delete(subjects).where(subjects.c.call_id <= p8.floor_id(p5.START + timedelta(days=7) * 0.20))
            )
            await conn.execute(delete(calls).where(calls.c.call_id <= p8.floor_id(p5.START + timedelta(days=7) * 0.20)))
            await conn.commit()
            bound = p8.floor_id(p5.START + timedelta(days=7) * 0.205)
            for table in (subjects, calls):
                plan = (
                    await conn.execute(p8.Explain(delete(table).where(table.c.call_id <= bound), "EXPLAIN ANALYZE "))
                ).all()
                print(
                    "stale 20%",
                    table.name,
                    " / ".join(str(r[0]).strip()[:110] for r in plan[:3]),
                    "/",
                    str(plan[-1][0]).strip(),
                )
            await conn.rollback()
            bound = p8.floor_id(p5.START + timedelta(days=7) * 0.205)
            await conn.execute(text("SET LOCAL enable_seqscan = off"))
            for table in (subjects, calls):
                plan = (
                    await conn.execute(p8.Explain(delete(table).where(table.c.call_id <= bound), "EXPLAIN ANALYZE "))
                ).all()
                print(
                    "no seqscan",
                    table.name,
                    " / ".join(str(r[0]).strip()[:110] for r in plan[:3]),
                    "/",
                    str(plan[-1][0]).strip(),
                )
            await conn.rollback()
            # 40% really gone, statistics as they were: the one-sided range, then the range from the oldest standing id
            gone = p8.floor_id(p5.START + timedelta(days=7) * 0.40)
            await conn.execute(delete(subjects).where(subjects.c.call_id <= gone))
            await conn.execute(delete(calls).where(calls.c.call_id <= gone))
            await conn.commit()
            first = (await conn.execute(select(calls.c.call_id).order_by(calls.c.call_id).limit(1))).scalar_one()
            bound = p8.floor_id(p5.START + timedelta(days=7) * 0.405)
            for table in (subjects, calls):
                one_sided = delete(table).where(table.c.call_id <= bound)
                two_sided = delete(table).where(table.c.call_id >= first, table.c.call_id <= bound)
                for name, statement in (("stale 40%, one-sided", one_sided), ("stale 40%, from the oldest", two_sided)):
                    plan = (await conn.execute(p8.Explain(statement, "EXPLAIN ANALYZE "))).all()
                    print(
                        name,
                        table.name,
                        " / ".join(str(r[0]).strip()[:110] for r in plan[:2]),
                        "/",
                        str(plan[-1][0]).strip(),
                    )
                    await conn.rollback()
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


asyncio.run(main())
