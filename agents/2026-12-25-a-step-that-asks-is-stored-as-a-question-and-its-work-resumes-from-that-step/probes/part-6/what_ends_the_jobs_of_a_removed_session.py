"""The cancel of the jobs of many sessions in the commit that frees their names, and a stop that races a removal.

Run with: uv run python <this file>. SQLite and Postgres 16, through part 3's prototype of the tables. It prints
statements and rows, never a time.
"""

import asyncio
import re
import sys
from datetime import timedelta
from pathlib import Path

import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).parent.parent / "part-3"))
from job_store_prototype import WEEK, Clock, Jobs, places, sent_by  # noqa: E402

from vfs import Authority, Principal  # noqa: E402
from vfs.kernel_store.sessions import _free, open_session  # noqa: E402

ANN = Authority.of(Principal("ann"))
HOUR = timedelta(hours=1)


async def cancel_lives(jobs: Jobs, t, lives) -> int:
    """Two statements for each chunk of lives, the first one's rows counted."""
    store, j, s = jobs.store, jobs.jobs, jobs.subjects
    now, changed = store.now(), 0
    for chunk in store.key_chunks(lives):
        done = sa.update(j).where(j.c.session_life.in_(chunk), j.c.state == "interrupted", j.c.lapses_at > now)
        done = done.values(state="cancelled", revision=j.c.revision + 1, lapses_at=now + WEEK)
        changed += (await t.execute(done.execution_options(preserve_rowcount=True))).rowcount
        chosen = sa.select(j.c.job_id).where(j.c.session_life.in_(chunk), j.c.state == "cancelled",
                                             j.c.lapses_at == now + WEEK)
        await t.execute(sa.update(s).where(s.c.job_id.in_(chosen)).values(lapses_at=now + WEEK))
    return changed


async def walk(make) -> None:
    jobs = Jobs(make(Clock()))
    store, j, s = jobs.store, jobs.jobs, jobs.subjects
    await jobs.make()
    sessions = store.tables.sessions
    for n in range(40):
        await open_session(store, ANN, f"many{n}", window=HOUR)
    rows = await store.query(lambda t: _all(t, sa.select(sessions.c.session_key, sessions.c.life)))
    now = store.now()
    # 256 lives, the chunk of an expiry: 40 of sessions that stand, the others of none; each has 3 waiting jobs.
    lives = [row.life for row in rows] + [f"{n:026d}" for n in range(216)]
    made = [dict(job_id=f"{n:032x}", join_digest=f"{n:064x}", session_life=lives[n % 256], turn_number=0,
                 state="interrupted", revision=1, claims=0, claims_at_stop=0, lapses_at=now + HOUR, pages="{}")
            for n in range(768)]

    async def fill(t):
        await store.insert_rows(t, j, made)
        await store.insert_rows(t, s, [dict(job_id=r["job_id"], principal_id="ann", lapses_at=r["lapses_at"])
                                       for r in made])
    await store.commit(fill)
    sent = sent_by(store)
    changed = await store.commit(lambda t: cancel_lives(jobs, t, lives))
    moved = await store.query(lambda t: _one(t, sa.select(sa.func.count()).select_from(s).where(
        s.c.lapses_at == now + WEEK)))
    print(f"  the cancel for 256 lives with 768 waiting jobs: {[re.sub(r'vfs_p_.{8}[.]', '', x) for x in sent[:2]]};"
          f" {changed} jobs cancelled, {moved} rows of people moved")

    for where in ("close", "free"):
        words, left = set(), 0
        for n in range(24):
            id = "s"
            opened = await open_session(store, ANN, id, window=HOUR)
            key = await store.query(lambda t, life=opened.life: _one(
                t, sa.select(sessions.c.session_key).where(sessions.c.life == life)))

            async def remove(key=key, life=opened.life):
                async def close(t):
                    await t.execute(sa.update(sessions).where(sessions.c.session_key == key).values(
                        removed_at=store.now()))
                    return await cancel_lives(jobs, t, [life]) if where == "close" else 0

                async def free(t):
                    await _free(store, t, [key], store.now())
                    return await cancel_lives(jobs, t, [life]) if where == "free" else 0
                return await store.commit(close) + await store.commit(free)
            calls = [jobs.store_job(f"{where}{n}", session=(opened.life, 0)), remove()]
            if n % 2:
                calls.reverse()
            got = await asyncio.gather(*calls)
            (word, _), _ = got if n % 2 == 0 else reversed(got)
            words.add(word)
            left += await store.query(lambda t, life=opened.life: _one(t, sa.select(sa.func.count()).select_from(j)
                                      .where(j.c.session_life == life, j.c.state == "interrupted")))
        print(f"  24 stops against a removal that cancels in its {where}: answers {sorted(words)}; "
              f"left waiting under a removed session: {left}")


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
