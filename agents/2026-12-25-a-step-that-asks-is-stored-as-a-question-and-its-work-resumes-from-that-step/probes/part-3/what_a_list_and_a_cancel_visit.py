"""What a person's list, a session's cancel and the two destroyers visit, and a stop against a rewind.

Run with: uv run python <this file>. 3,000 lapsed jobs of ann stand undestroyed before 5 that wait, and 300 jobs of
one session. It prints plans, rows and answers, never a time.
"""

import asyncio
import re
from datetime import timedelta

import sqlalchemy as sa
from job_store_prototype import GROUP, WEEK, Clock, Jobs, places

from vfs import Authority, Principal
from vfs.kernel_store.rewinds import rewind_turns
from vfs.kernel_store.sessions import open_session
from vfs.kernel_store.turns import start_turn


async def plan(jobs: Jobs, statement) -> list[str]:
    server = jobs.store.dialect_name == "postgresql"
    text = str(statement.compile(jobs.store.engine.sync_engine, compile_kwargs={"literal_binds": True}))
    text = ("EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY OFF) " if server else "EXPLAIN QUERY PLAN ") + text

    async def fn(t):
        found = (await (await t.connection()).exec_driver_sql(text)).all()
        return [re.sub(r"vfs_p_\w{8}\.", "", str(row[-1])).strip() for row in found]
    return await jobs.store.query(fn)


async def walk(make) -> None:
    clock = Clock()
    jobs = Jobs(make(clock))
    store, j, s = jobs.store, jobs.jobs, jobs.subjects
    await jobs.make()

    async def many(first, count, life=None, person="ann", turns=1):
        now = store.now()
        rows = [dict(job_id=f"{n:032x}", join_digest=f"{n:064x}", session_life=life, turn_number=n % turns + 1,
                     state="interrupted", revision=1, claims=0, claims_at_stop=0, lapses_at=now + WEEK, pages="{}")
                for n in range(first, first + count)]
        people = [dict(job_id=r["job_id"], principal_id=person, lapses_at=r["lapses_at"]) for r in rows]

        async def fn(t):
            await store.insert_rows(t, j, rows)
            await store.insert_rows(t, s, people)
        await store.commit(fn)
    await many(0, 3000)
    clock.now += WEEK + timedelta(seconds=1)
    await many(3000, 5)
    await many(4000, 300, life="life-a", person="bob", turns=3)

    async def analyze(t):
        await (await t.connection()).exec_driver_sql("ANALYZE")
    await store.commit(analyze)

    found = await store.query(lambda t: _all(t, jobs.person_page("ann")))
    print("  ann is shown", len(found), "jobs; the plan:")
    for line in await plan(jobs, jobs.person_page("ann")):
        print("     ", line)
    cancel = sa.update(j).where(j.c.session_life == "life-a", j.c.state == "interrupted", j.c.turn_number >= 2).values(
        state="cancelled")
    if store.dialect_name == "sqlite":
        print("  a cancel from a turn:", await plan(jobs, cancel))
        print("  the read of the orphaned pages:", await plan(jobs, jobs.orphans(store.now(), None, GROUP)))
    print("  a cancel from turn 2 of 3 changes",
          await store.commit(lambda t: jobs.cancel_session(t, "life-a", 2)), "of 300, and from the first",
          await store.commit(lambda t: jobs.cancel_session(t, "life-a")))

    ann = Authority.of(Principal("ann"))
    opened = await open_session(store, ann, "s", window=timedelta(hours=1))
    ref = opened.ref
    life = await store.query(lambda t: _one(t, sa.select(store.tables.sessions.c.life)))
    print("  a stop in turn 0 of a live session:", (await jobs.store_job("t0", session=(life, 0)))[0])
    print("  a stop in a turn it does not hold:", (await jobs.store_job("t9", session=(life, 9)))[0])
    waiting = sa.select(sa.func.count()).select_from(j).where(j.c.session_life == life, j.c.state == "interrupted",
                                                              j.c.turn_number > 0)
    for split in (False, True):
        jobs.split = split
        await store.commit(lambda t: t.execute(sa.delete(j).where(j.c.session_life == life)))
        outcomes = set()
        for n in range(12):
            name = f"m{split}{n}"
            turn = await start_turn(store, ref, name)

            async def rewind(name=name, number=turn.number):
                async def fn(t):
                    await rewind_turns(store, t, ref, name)
                    return await jobs.cancel_session(t, life, number)
                return await store.commit(fn)
            calls = [jobs.store_job(f"race{name}", session=(life, turn.number)), rewind()]
            if n % 2:
                calls.reverse()
            got = await asyncio.gather(*calls)
            (word, _), cancelled = got if n % 2 == 0 else reversed(got)
            outcomes.add((word, cancelled))
        how = "after the session is held" if split else "in the statement that holds the session"
        print(f"  12 stops against the rewind of their turn, the turn read {how}:")
        print("     (answer, jobs the rewind cancelled):", sorted(outcomes), "; left waiting under a removed turn:",
              await store.query(lambda t: _one(t, waiting)))


async def _all(t, statement):
    return (await t.execute(statement)).all()


async def _one(t, statement):
    return (await t.execute(statement)).scalar_one()


async def main() -> None:
    async with places() as made:
        for label, make in made:
            print(f"== {label}")
            await walk(make)


asyncio.run(main())
