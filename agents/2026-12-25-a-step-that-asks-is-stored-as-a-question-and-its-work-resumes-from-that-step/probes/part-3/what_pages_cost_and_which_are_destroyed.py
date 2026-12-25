"""What a stopped batch of 40 MiB sends, and which pages the destroy pass removes, on SQLite and on Postgres.

Run with: uv run python <this file>. It prints counts of statements, commits, rows and bytes, never a time.
"""

import asyncio
import collections
import os
import secrets
from datetime import timedelta

import sqlalchemy as sa
from job_store_prototype import GROUP, PAGE, WEEK, Clock, Jobs, places, sent_by


async def walk(label, make) -> None:
    clock = Clock()
    jobs = Jobs(make(clock))
    store = jobs.store
    await jobs.make()
    commits = 0
    whole = store.commit

    async def counted(fn, **options):
        nonlocal commits
        commits += 1
        return await whole(fn, **options)
    store.commit = counted
    p = jobs.pages

    async def numbers(where):
        async def fn(t):
            return (await t.execute(sa.select(sa.func.count(), sa.func.sum(sa.func.length(p.c.body))).where(where))).one()
        return tuple(int(n or 0) for n in await store.query(fn))

    word, small = await jobs.store_job("small")
    print("  a small call:", word, "in", commits, "commit; pages", (await numbers(p.c.job_id == small))[0])
    commits = 0
    data = os.urandom(1 << 16) * 640
    word, big = await jobs.store_job("big", saved=data)
    print("  a call of 40 MiB:", word, "in", commits, "commits; pages and bytes", await numbers(p.c.job_id == big))

    async def back(t):
        read = sa.select(p.c.body).where(p.c.job_id == big, p.c.page_number >= sa.bindparam("low"),
                                         p.c.page_number < sa.bindparam("high")).order_by(p.c.page_number)
        parts = []
        for low in range(0, 40, GROUP):
            parts += (await t.execute(read, {"low": low, "high": low + GROUP})).scalars()
        return b"".join(parts)
    print("  read back equal, in 3 statements:", await store.query(back) == data)
    commits = 0
    word, _ = await jobs.store_job("big", saved=data)
    print("  the same call again:", word, "in", commits, "commits")

    # A stop that died before its row, and one still being written a day later.
    await jobs.write_pages(secrets.token_hex(16), "saved", data, 0, 20, secrets.token_hex(16))
    clock.now += timedelta(days=1, seconds=1)
    young = secrets.token_hex(16)
    await jobs.write_pages(young, "saved", data, 0, 2, secrets.token_hex(16))
    for name, destroyer in zip(("jobs", "job_pages"), jobs.destroyers(), strict=True):
        store.register_destroyer(name, destroyer)
    print("  plan: 40 pages a waiting job names, 20 orphaned a day ago, 2 written now")
    commits, sent = 0, sent_by(store)
    print("  a pass removes", await store.destroy_expired(), "in", commits, "commits;",
          dict(collections.Counter(s.split(" vfs_p_")[0].split(" vfs_")[0] for s in sent)))
    print("  left:", (await numbers(p.c.job_id == big))[0], "named,", (await numbers(p.c.job_id == young))[0], "young")
    assert await jobs.claim(big, 1) and await jobs.finish(big, 2)
    print("  the job is finished and names no page; a pass removes", await store.destroy_expired())
    clock.now += WEEK + timedelta(seconds=1)
    print("  a week later a pass removes", await store.destroy_expired(), "rows; pages left", (await numbers(sa.true()))[0])

    if label == "sqlite":
        # What a delete of pages costs the file: the bytes its write-ahead log takes.
        await jobs.write_pages(secrets.token_hex(16), "saved", data, 0, 32, "f" * 32)
        path = store.engine.url.database

        async def checkpoint():
            async with store.engine.connect() as connection:
                await connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        await checkpoint()
        await store.commit(lambda t: t.execute(sa.delete(p).where(p.c.page_number < GROUP)))
        print("  bytes the log takes for the delete of", GROUP, "pages of", PAGE, "bytes:", os.path.getsize(path + "-wal"))


async def main() -> None:
    async with places() as made:
        for label, make in made:
            print(f"== {label}")
            await walk(label, make)


asyncio.run(main())
