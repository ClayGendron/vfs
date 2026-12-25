"""What a claim made near a job's lapse keeps, a finish against a pass, and what waits for a stop's hold of a session.

Run with: uv run python <this file>. The claim and the finish here are those of the amended text: a claim keeps the job
for a lifetime past its lease, and the people's rows are moved by an upsert. It prints states and counts, never a time.
"""

import asyncio
import collections
from datetime import timedelta

import sqlalchemy as sa
from job_store_prototype import LEASE, Clock, Jobs, _count, places, sent_by
from sqlalchemy.exc import DBAPIError

from vfs import Authority, Principal
from vfs.kernel_store.sessions import locking, open_session


class Amended(Jobs):
    """The prototype with the claim and the finish of the amended text."""

    async def move_people(self, t, job, people, lapses_at) -> None:
        rows = [dict(job_id=job, principal_id=p, lapses_at=lapses_at) for p in people]
        await self.store.upsert_rows(t, self.subjects, rows, key=("job_id", "principal_id"), update=("lapses_at",))

    async def claim(self, job, revision, state="interrupted", lifetime=timedelta(seconds=10), people=("ann",)) -> bool:
        j, now = self.jobs, self.store.now()
        guard = [j.c.job_id == job, j.c.revision == revision, j.c.state == state, j.c.lapses_at > now]
        if state == "running":
            guard.append(j.c.lease_ends_at <= now)
        done = sa.update(j).where(*guard).values(state="running", revision=revision + 1, claims=j.c.claims + 1,
                                                 lease_ends_at=now + LEASE, lapses_at=now + LEASE + lifetime)

        async def fn(t):
            if won := bool(await _count(t, done)):
                await self.move_people(t, job, people, now + LEASE + lifetime)
            return won
        return await self.store.commit(fn)

    async def finish(self, job, revision, lifetime=timedelta(days=7), people=("ann",), tries=None) -> bool:
        j, now = self.jobs, self.store.now()
        done = sa.update(j).where(j.c.job_id == job, j.c.revision == revision, j.c.state == "running").values(
            state="finished", revision=revision + 1, lease_ends_at=None, lapses_at=now + lifetime)

        async def fn(t):
            if tries is not None:
                tries["finish"] += 1
            if won := bool(await _count(t, done)):
                await self.move_people(t, job, people, now + lifetime)
            return won
        return await self.store.commit(fn)


async def one(jobs, statement):
    async def fn(t):
        return (await t.execute(statement)).scalar_one()
    return await jobs.store.query(fn)


async def shown(jobs) -> int:
    async def fn(t):
        return len((await t.execute(jobs.person_page("ann"))).all())
    return await jobs.store.query(fn)


async def near_the_lapse(jobs, clock) -> None:
    short = timedelta(seconds=10)
    _, job = await jobs.store_job("near", lifetime=short)
    sent = sent_by(jobs.store)
    won = await jobs.claim(job, 1)
    count, _ = len(sent), sent.clear()
    lost = await jobs.claim(job, 1)
    print(f"  a job of 10 seconds is claimed: {won} in {count} statements; a rival: {lost} in {len(sent)}")
    clock.now += timedelta(seconds=305)
    print("  at 305 seconds the same call answers", (await jobs.store_job("near"))[0], "; ann is shown", await shown(jobs))
    rivals = await asyncio.gather(*(jobs.claim(job, 2, "running") for _ in range(20)))
    print("  20 second claims:", dict(collections.Counter(rivals)), "; the holder's finish:", await jobs.finish(job, 3),
          "; ann is shown", await shown(jobs))


async def half_done(jobs, clock) -> None:
    j, s = jobs.jobs, jobs.subjects
    names = [(await jobs.store_job(f"half{n}", lifetime=timedelta(seconds=10)))[1] for n in range(4)]
    for job in names:
        assert await jobs.claim(job, 1)
    clock.now += timedelta(seconds=311)
    destroy = jobs.destroyers()[0]
    gone = await jobs.store.commit(lambda t: destroy(jobs.store, t, jobs.store.now(), 4, None), repeatable=True)
    left = await one(jobs, sa.select(sa.func.count()).select_from(j).where(j.c.job_id.in_(names)))
    none = ~sa.exists().where(s.c.job_id == j.c.job_id)
    print(f"  a chunk of 4 removes {gone} rows of people and leaves {left} jobs;",
          "finishes stored:", sum([await jobs.finish(job, 2) for job in names]), "; finished jobs with no row of people:",
          await one(jobs, sa.select(sa.func.count()).select_from(j).where(j.c.state == "finished", none)))


async def against_a_pass(jobs, clock) -> None:
    j, s = jobs.jobs, jobs.subjects
    destroy, tries, words = jobs.destroyers()[0], collections.Counter(), collections.Counter()
    chunks = collections.Counter()
    for round_ in range(6):
        names = [(await jobs.store_job(f"pass{round_}.{n}", lifetime=timedelta(seconds=10)))[1] for n in range(30)]
        for job in names:
            assert await jobs.claim(job, 1)
        clock.now += timedelta(seconds=311)

        async def chunk(t):
            tries["chunk"] += 1
            return await destroy(jobs.store, t, jobs.store.now(), 256, None)
        calls = [jobs.finish(job, 2, tries=tries) for job in names]
        calls.insert(round_ * 5, jobs.store.commit(chunk, repeatable=True))
        got = await asyncio.gather(*calls, return_exceptions=True)
        chunks[type(got.pop(round_ * 5)).__name__] += 1
        words.update("stored" if g is True else "lost" if g is False else type(g).__name__ for g in got)
    print("  180 finishes made after the lapse against 6 chunks:", dict(words), "; tries of a chunk", tries["chunk"],
          "; tries of a finish", tries["finish"])
    print("  what the chunks gave, an int where they committed:", dict(chunks))
    print("  finished jobs with no row of people:", await one(jobs, sa.select(sa.func.count()).select_from(j).where(
        j.c.state == "finished", ~sa.exists().where(s.c.job_id == j.c.job_id))), "; rows of people with no job:",
        await one(jobs, sa.select(sa.func.count()).select_from(s).where(~sa.exists().where(j.c.job_id == s.c.job_id))))


async def waits_for_a_stop(jobs) -> None:
    store, rows = jobs.store, jobs.store.tables.sessions
    await open_session(store, Authority.of(Principal("ann")), "s", window=timedelta(hours=1))
    key = await one(jobs, sa.select(rows.c.session_key))
    this = rows.c.session_key == key
    asked = {
        "the hold of a rewind, FOR UPDATE": locking(store, sa.select(rows.c.session_key).where(this)),
        "the close, which sets removed_at": sa.update(rows).where(this).values(removed_at=store.now()),
        "the freeing of the name, which sets id to null": sa.update(rows).where(this).values(id=None),
    }
    async with store.engine.connect() as holder:
        await holder.execute(locking(store, sa.select(rows.c.session_key).where(this), shared=True))
        for label, statement in asked.items():
            async with store.engine.connect() as other:
                await other.execute(sa.text("SET lock_timeout = '3s'"))
                try:
                    await other.execute(statement)
                    word = "does not wait"
                except DBAPIError as failure:
                    word = "waits" if "lock timeout" in str(failure) else repr(failure)
                await other.rollback()
            print(f"  while a stop holds the session's row, {label}: {word}")


async def main() -> None:
    async with places() as made:
        for label, make in made:
            print(f"== {label}")
            clock = Clock()
            jobs = Amended(make(clock))
            await jobs.make()
            await near_the_lapse(jobs, clock)
            await half_done(jobs, clock)
            await against_a_pass(jobs, clock)
            if label == "postgres":
                await waits_for_a_stop(jobs)


if __name__ == "__main__":
    asyncio.run(main())
