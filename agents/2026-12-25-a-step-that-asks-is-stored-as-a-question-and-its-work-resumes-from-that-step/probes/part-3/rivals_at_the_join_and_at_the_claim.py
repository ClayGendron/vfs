"""What rivals do at the join and at the claim, on SQLite and on Postgres, from two stores at once.

Run with: uv run python <this file>. It prints counts of rows, answers and statements, never a time.
"""

import asyncio
import collections
from datetime import timedelta

import sqlalchemy as sa
from job_store_prototype import LEASE, WEEK, Clock, Jobs, places, sent_by


def tally(answers) -> dict:
    return dict(sorted(collections.Counter(map(str, answers)).items()))


async def rows(jobs: Jobs, table) -> int:
    return await jobs.store.query(lambda t: _scalar(t, sa.select(sa.func.count()).select_from(table)))


async def _scalar(t, statement):
    return (await t.execute(statement)).scalar_one()


async def walk(make) -> None:
    clock = Clock()
    one, two = Jobs(make(clock)), Jobs(make(clock))
    await one.make()
    await two.store.ensure_ready()

    sent = sent_by(one.store)
    print("  a stop, alone:", (await one.store_job("alone"))[0], sent)
    sent.clear()
    print("  the same stop again:", (await one.store_job("alone"))[0], sent)

    async def race(digest, look):
        got = await asyncio.gather(*(j.store_job(digest, look=look) for _ in range(10) for j in (one, two)))
        return tally(word for word, _ in got), len({job for _, job in got}), got[0][1]
    words, ids, job = await race("raced", False)
    print("  20 equal stops at the insert:", words, "; ids answered:", ids)

    got = await asyncio.gather(*(j.claim(job, 1) for _ in range(10) for j in (one, two)))
    print("  20 claims of it at one revision:", tally(got))
    print("  the stop made while it is carried on:", (await one.store_job("raced"))[0])
    print("  a second claim inside the lease:", await two.claim(job, 2, "running"))
    clock.now += LEASE
    got = await asyncio.gather(*(j.claim(job, 2, "running") for _ in range(10) for j in (one, two)))
    print("  20 second claims once the lease has ended:", tally(got))
    print("  the first claimer finishes at the revision it held:", await one.finish(job, 2))
    print("  the second finishes:", await two.finish(job, 3))
    print("  the same stop after that:", (await one.store_job("raced"))[0])

    clock.now += WEEK + timedelta(seconds=1)
    words, ids, _ = await race("raced", False)
    print("  20 equal stops where a lapsed row holds the digest:", words, "; ids answered:", ids)
    print("  rows of that digest that wait:", await one.store.query(
        lambda t: _scalar(t, sa.select(sa.func.count()).select_from(one.jobs).where(
            one.jobs.c.join_digest == "raced", one.jobs.c.state == "interrupted"))))
    left = await one.store.query(lambda t: _scalar(t, sa.select(sa.func.count()).select_from(one.subjects).where(
        one.subjects.c.job_id.not_in(sa.select(one.jobs.c.job_id)))))
    print("  subjects of no job:", left)


async def main() -> None:
    for psycopg in (False, True):
        async with places(psycopg) as made:
            for label, make in made:
                if psycopg and label == "sqlite":
                    continue
                print(f"== {label}{' on psycopg' if psycopg else ''}")
                await walk(make)


asyncio.run(main())
