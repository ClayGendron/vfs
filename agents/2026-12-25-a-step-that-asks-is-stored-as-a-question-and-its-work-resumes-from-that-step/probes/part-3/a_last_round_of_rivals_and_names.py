"""What round 2 of the review asks: a list paged while a job ends, a lapsed row replaced or destroyed while its holder
finishes, a person named twice, and the names of a session's policies over three stops.

Run with: uv run python <this file>. It runs the claim and the finish of the probe on the lapse, through the real
``KernelStore``. The rivals are put in order by hand on Postgres: the holder's finish has sent its statements and not
committed when the other transaction meets its row. It prints states and counts, never a time.
"""

import asyncio
from datetime import timedelta

import sqlalchemy as sa
from a_claim_near_the_lapse_and_a_pass_that_is_half_done import Amended, one
from job_store_prototype import LEASE, WEEK, Clock, _count, places

from vfs import Authority, Principal

SHORT = timedelta(seconds=10)


async def page(jobs, after=None):
    async def fn(t):
        return (await t.execute(jobs.person_page("ann", after, 1).add_columns(jobs.subjects.c.lapses_at))).all()[:1]
    return await jobs.store.query(fn)


async def paged_while_one_ends(jobs, clock) -> None:
    first = (await jobs.store_job("page-a"))[1]
    second = (await jobs.store_job("page-b"))[1]
    third = (await jobs.store_job("page-c", lifetime=WEEK + timedelta(seconds=305)))[1]
    names = {first: "first", second: "second", third: "third, which only waits"}
    await jobs.claim(first, 1, lifetime=WEEK)
    clock.now += timedelta(seconds=10)
    await jobs.claim(second, 1, lifetime=WEEK)
    rows = await page(jobs)
    given = [names[rows[0].job_id]]
    after = (rows[0].lapses_at, rows[0].job_id)
    await jobs.finish(second, 2)
    while rows := await page(jobs, after):
        given.append(names[rows[0].job_id])
        after = (rows[0].lapses_at, rows[0].job_id)
    print("  a list is paged by one, and the second job finishes after the first page; the walk gives:", given)


async def named_twice(jobs) -> None:
    two = Authority.on_behalf_of({Principal("ann"), Principal("ann", scopes=frozenset({"read"}))},
                                 actor=Principal("bot", kind="service"))
    ids = sorted(p.sub for p in two.subjects if p.kind == "user")
    for label, people in (("as they stand", ids), ("each once", sorted(set(ids)))):
        try:
            word, job = await jobs.store_job(f"twice {label}", people)
            print(f"  one person twice in an authority, ids {label}: {word}; claimed:",
                  await jobs.claim(job, 1, people=people))
        except Exception as failure:
            print(f"  one person twice in an authority, ids {label}: {type(failure).__name__}")
    job = (await jobs.store_job("twice at a claim"))[1]
    try:
        await jobs.claim(job, 1, people=ids)
    except ValueError as failure:
        print("  the upsert of a claim with the id twice:", type(failure).__name__)


async def lapsed(jobs, clock, name) -> str:
    job = (await jobs.store_job(name, lifetime=SHORT))[1]
    assert await jobs.claim(job, 1)
    clock.now += LEASE + SHORT + timedelta(seconds=1)
    return job


async def state_of(jobs, job) -> str:
    async def fn(t):
        found = (await t.execute(sa.select(jobs.jobs.c.state).where(jobs.jobs.c.job_id == job))).scalar_one_or_none()
        people = await t.execute(sa.select(sa.func.count()).where(jobs.subjects.c.job_id == job))
        return f"{found or 'no row'}, with {people.scalar_one()} row(s) of people"
    return await jobs.store.query(fn)


async def replaced(jobs, clock, guarded) -> None:
    j = jobs.jobs
    job = await lapsed(jobs, clock, f"replaced {guarded}")
    revision = await one(jobs, sa.select(j.c.revision).where(j.c.job_id == job))
    stored = await jobs.finish(job, 2)
    where = [j.c.job_id == job] + ([j.c.revision == revision] if guarded else [])
    gone = await jobs.store.commit(lambda t: _count(t, sa.delete(j).where(*where)))
    print(f"  a finish between the read of a lapsed row and its delete, guarded by the revision: {guarded};",
          f"finish stored: {stored}; rows deleted: {gone}; the job: {await state_of(jobs, job)}")


def chunk_of(jobs):
    destroy = jobs.destroyers()[0]
    return lambda t: destroy(jobs.store, t, jobs.store.now(), 256, None)


async def destroyed(jobs, clock, half) -> None:
    """The finish has sent its statements and holds them until the chunk waits for one of its rows."""
    j, store = jobs.jobs, jobs.store
    await store.commit(chunk_of(jobs), repeatable=True)
    job = await lapsed(jobs, clock, f"destroyed {half}")
    if half:
        await store.commit(lambda t: _count(t, sa.delete(jobs.subjects).where(jobs.subjects.c.job_id == job)))
    sent, go = asyncio.Event(), asyncio.Event()
    now = store.now()

    async def finish(t):
        won = await _count(t, sa.update(j).where(j.c.job_id == job, j.c.revision == 2).values(
            state="finished", revision=3, lease_ends_at=None, lapses_at=now + WEEK))
        await jobs.move_people(t, job, ("ann",), now + WEEK)
        sent.set()
        await go.wait()
        return bool(won)
    holder = asyncio.create_task(store.commit(finish))
    await sent.wait()
    chunk = asyncio.create_task(store.commit(chunk_of(jobs), repeatable=True))
    waiting = sa.text("SELECT count(*) FROM pg_locks l JOIN pg_class c ON c.oid = l.relation "
                      "JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_locks w ON w.pid = l.pid "
                      "WHERE n.nspname = :schema AND NOT w.granted").bindparams(schema=j.schema)
    seen = 0
    for _ in range(200):
        if chunk.done() or (seen := await one(jobs, waiting)):
            break
        await asyncio.sleep(0.05)
    go.set()
    stored, removed = await holder, await chunk
    print(f"  a finish not yet committed meets a chunk of the pass, its people {'gone already' if half else 'standing'};",
          f"the chunk waited: {bool(seen)}; finish stored: {stored};",
          f"the chunk removed {removed}; the job: {await state_of(jobs, job)}")


def three_stops() -> None:
    held: tuple[str, ...] = ()
    shown = []
    for given in ((), ("review",), ("spend", "review"), ()):
        held = tuple(dict.fromkeys((*held, *given)))
        shown.append(held)
    print("  names after stops that give none, review, spend and review, none:", shown)


async def main() -> None:
    three_stops()
    async with places() as made:
        for label, make in made:
            print(f"== {label}")
            clock = Clock()
            jobs = Amended(make(clock))
            await jobs.make()
            await paged_while_one_ends(jobs, clock)
            await named_twice(jobs)
            for guarded in (False, True):
                await replaced(jobs, clock, guarded)
            if label == "postgres":
                for half in (False, True):
                    await destroyed(jobs, clock, half)


if __name__ == "__main__":
    asyncio.run(main())
