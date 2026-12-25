"""A prototype of the three tables and their statements, for the probes beside it. It is run by them, and is no probe.

It keeps the columns the statements read and leaves out the ones they only carry. Every statement goes through the
real ``KernelStore``, on a SQLite file or on a schema of its own on the shared Postgres.
"""

from __future__ import annotations

import re
import secrets
import tempfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy import and_, delete, event, exists, insert, select, tuple_, update

from vfs import PostgresStorage, SQLiteStorage
from vfs.kernel_store import KernelStore
from vfs.kernel_store.destroy import expiry_destroyer
from vfs.kernel_store.sessions import locking
from vfs.models.kernel_rows import _where
from vfs.models.rows import BytewiseString

POSTGRES = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
PSYCOPG = "postgresql+psycopg://vfs:vfs@localhost:15416/vfs"
PAGE, GROUP, LEASE, WEEK = 1 << 20, 16, timedelta(seconds=300), timedelta(days=7)
LIVE = "state IN ('interrupted', 'running')"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def tables(schema: str | None):
    meta = sa.MetaData()
    jobs = sa.Table(
        "vfs_jobs", meta,
        sa.Column("job_id", BytewiseString(32), primary_key=True),
        sa.Column("join_digest", BytewiseString(64), nullable=False),
        sa.Column("session_owner_id", BytewiseString(255)),
        sa.Column("session_id", BytewiseString(255)),
        sa.Column("session_life", BytewiseString(26)),
        sa.Column("turn_number", sa.BigInteger),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("claims", sa.Integer, nullable=False),
        sa.Column("claims_at_stop", sa.Integer, nullable=False),
        sa.Column("lease_ends_at", sa.DateTime(timezone=True)),
        sa.Column("lapses_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pages", sa.Text, nullable=False),
        sa.Column("saved", sa.LargeBinary),
        sa.Index("uq_vfs_jobs_join", "join_digest", unique=True, **_where(LIVE)),
        sa.Index("ix_vfs_jobs_session", "session_life", "state", "turn_number", **_where("session_life IS NOT NULL")),
        sa.Index("ix_vfs_jobs_lapses_at", "lapses_at"),
        schema=schema,
    )
    pages = sa.Table(
        "vfs_job_pages", meta,
        sa.Column("job_id", BytewiseString(32), primary_key=True),
        sa.Column("part", sa.String(8), primary_key=True),
        sa.Column("write_id", BytewiseString(32), primary_key=True),
        sa.Column("page_number", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("written_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("body", sa.LargeBinary, nullable=False),
        sa.Index("ix_vfs_job_pages_written_at", "written_at", "write_id", "page_number"),
        schema=schema,
    )
    subjects = sa.Table(
        "vfs_job_subjects", meta,
        sa.Column("job_id", BytewiseString(32), primary_key=True),
        sa.Column("principal_id", BytewiseString(255), primary_key=True),
        sa.Column("lapses_at", sa.DateTime(timezone=True), nullable=False),
        sa.Index("ix_vfs_job_subjects_principal", "principal_id", "lapses_at", "job_id"),
        schema=schema,
    )
    return jobs, pages, subjects


class Jobs:
    def __init__(self, store: KernelStore) -> None:
        self.store = store
        self.jobs, self.pages, self.subjects = tables(store.tables.meta.schema)

    async def make(self) -> None:
        async def fn(t):
            await (await t.connection()).run_sync(self.jobs.metadata.create_all)
        await self.store.commit(fn)

    def by_digest(self, digest):
        j = self.jobs
        return select(j.c.job_id, j.c.state, j.c.revision, j.c.lapses_at).where(
            j.c.join_digest == digest, sa.text(LIVE)
        )

    async def write_pages(self, job, part, data: bytes, first: int = 0, last: int | None = None, write_id=None, t=None):
        """The pages numbered from first to last of one write, a commit for each group, or in the transaction given."""
        now = self.store.now()

        def rows(low, high):
            return [
                {"job_id": job, "part": part, "write_id": write_id, "page_number": n, "written_at": now,
                 "body": data[n * PAGE:(n + 1) * PAGE]}
                for n in range(low, high)
            ]
        if t is not None:
            return await self.store.insert_rows(t, self.pages, rows(first, last))
        for low in range(first, last, GROUP):
            await self.store.commit(
                lambda tx, low=low: self.store.insert_rows(tx, self.pages, rows(low, min(low + GROUP, last)))
            )

    async def store_job(self, digest, people=("ann",), *, saved=b"{}", session=None, lifetime=WEEK, look=True):
        """One stop: the join's index, the pages, then the row with the last group of pages. (word, job id)."""
        store, j = self.store, self.jobs
        if look:
            row = (await store.query(lambda t: _first(t, self.by_digest(digest))))
            if row is not None and _aware(row.lapses_at) > store.now():
                return ("joined" if row.state == "interrupted" else "running"), row.job_id
        job, write_id = secrets.token_hex(16), secrets.token_hex(16)
        count = 0 if len(saved) <= 65536 else -(-len(saved) // PAGE)
        early = (max(count - 1, 0) // GROUP) * GROUP
        await self.write_pages(job, "saved", saved, 0, early, write_id)
        life, turn = session or (None, None)

        async def fn(t):
            now = store.now()
            if session and not await self.stands(t, life, turn):
                return "gone", None
            for _ in range(3):
                values = dict(job_id=job, join_digest=digest, session_life=life, turn_number=turn, state="interrupted",
                              revision=1, claims=0, claims_at_stop=0, lapses_at=now + lifetime,
                              pages=f'{{"saved":["{write_id}",{count}]}}' if count else "{}",
                              saved=None if count else saved)
                made = store.upsert(j).values(values).on_conflict_do_nothing(
                    index_elements=["join_digest"], index_where=sa.text(LIVE)).returning(j.c.job_id)
                if (await t.execute(made)).scalar_one_or_none() is not None:
                    rows = [{"job_id": job, "principal_id": p, "lapses_at": now + lifetime} for p in people]
                    await t.execute(insert(self.subjects).values(rows))
                    if count > early:
                        await self.write_pages(job, "saved", saved, early, count, write_id, t)
                    return "stored", job
                row = await _first(t, self.by_digest(digest))
                if row is None:
                    continue
                if _aware(row.lapses_at) > now:
                    return ("joined" if row.state == "interrupted" else "running"), row.job_id
                if await _count(t, delete(j).where(j.c.job_id == row.job_id, j.c.revision == row.revision)):
                    await t.execute(delete(self.subjects).where(self.subjects.c.job_id == row.job_id))
            return "busy", None
        return await store.commit(fn)

    split = True  # whether the turn is read by a second statement, after the session's row is held

    async def stands(self, t, life, turn) -> bool:
        s, turns = self.store.tables.sessions, self.store.tables.session_turns
        live = and_(s.c.life == life, s.c.owner_id == "ann", s.c.id == "s", s.c.removed_at.is_(None))
        if not self.split:
            held = exists().where(turns.c.session_key == s.c.session_key, turns.c.number == turn)
            row = await _first(t, locking(self.store, select(held.label("held")).select_from(s).where(live), shared=True))
            return row is not None and bool(row.held)
        key = (await t.execute(locking(self.store, select(s.c.session_key).where(live), shared=True))).scalar_one_or_none()
        if key is None or turn == 0:
            return key is not None
        stored = select(turns.c.number).where(turns.c.session_key == key, turns.c.number == turn)
        return await _first(t, stored) is not None

    async def claim(self, job, revision, state="interrupted") -> bool:
        j, now = self.jobs, self.store.now()
        guard = [j.c.job_id == job, j.c.revision == revision, j.c.state == state, j.c.lapses_at > now]
        if state == "running":
            guard.append(j.c.lease_ends_at <= now)
        done = update(j).where(*guard).values(state="running", revision=revision + 1, claims=j.c.claims + 1,
                                              lease_ends_at=now + LEASE)
        return bool(await self.store.commit(lambda t: _count(t, done)))

    async def finish(self, job, revision) -> bool:
        j, now = self.jobs, self.store.now()
        done = update(j).where(j.c.job_id == job, j.c.revision == revision, j.c.state == "running").values(
            state="finished", revision=revision + 1, saved=None, pages="{}", lease_ends_at=None, lapses_at=now + WEEK)
        moved = update(self.subjects).where(self.subjects.c.job_id == job).values(lapses_at=now + WEEK)

        async def fn(t):
            changed = await _count(t, done)
            if changed:
                await t.execute(moved)
            return bool(changed)
        return await self.store.commit(fn)

    async def cancel_session(self, t, life, from_turn=None) -> int:
        j, s, now = self.jobs, self.subjects, self.store.now()
        where = [j.c.session_life == life, j.c.state == "interrupted", j.c.lapses_at > now]
        if from_turn is not None:
            where.append(j.c.turn_number >= from_turn)
        changed = await _count(t, update(j).where(*where).values(state="cancelled", revision=j.c.revision + 1,
                                                                  lapses_at=now + WEEK))
        chosen = select(j.c.job_id).where(j.c.session_life == life, j.c.state == "cancelled",
                                          j.c.lapses_at == now + WEEK)
        await t.execute(update(s).where(s.c.job_id.in_(chosen)).values(lapses_at=now + WEEK))
        return changed

    def person_page(self, person, after=None, limit=100):
        j, s = self.jobs, self.subjects
        where = [s.c.principal_id == person, s.c.lapses_at > self.store.now()]
        if after is not None:
            where.append(tuple_(s.c.lapses_at, s.c.job_id) > tuple_(*after))
        return (select(j.c.job_id, j.c.state).select_from(s.join(j, j.c.job_id == s.c.job_id)).where(*where)
                .order_by(s.c.lapses_at, s.c.job_id).limit(limit + 1))

    def orphans(self, cutoff, after=None, limit=GROUP):
        j, p = self.jobs, self.pages
        named = exists().where(j.c.job_id == p.c.job_id, j.c.pages.contains(p.c.write_id))
        key = (p.c.written_at, p.c.write_id, p.c.page_number)
        where = [p.c.written_at <= cutoff, ~named]
        if after is not None:
            where.append(tuple_(*key) > tuple_(*after))
        return select(p.c.job_id, p.c.part, *key[1:], p.c.written_at).where(*where).order_by(*key).limit(limit)

    def destroyers(self):
        jobs = expiry_destroyer(self.jobs, key=self.jobs.c.job_id, expires=self.jobs.c.lapses_at,
                                dependents=(self.subjects.c.job_id,))

        async def orphaned(store, t, now, limit, cursor):
            after = None
            if cursor.after is not None:
                stamp, write_id, number = cursor.after.split(" ")
                after = (datetime.fromisoformat(stamp), write_id, int(number))
            rows = (await t.execute(self.orphans(now - timedelta(days=1), after))).all()
            if not rows:
                return 0
            p = self.pages
            keys = [(r.job_id, r.part, r.write_id, r.page_number) for r in rows]
            await t.execute(delete(p).where(tuple_(p.c.job_id, p.c.part, p.c.write_id, p.c.page_number).in_(keys)))
            cursor.stage(f"{_aware(rows[-1].written_at).isoformat()} {rows[-1].write_id} {rows[-1].page_number}")
            return len(rows)
        return jobs, orphaned


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def _first(t, statement):
    return (await t.execute(statement)).first()


async def _count(t, statement) -> int:
    return (await t.execute(statement.execution_options(preserve_rowcount=True))).rowcount


def sent_by(store: KernelStore) -> list[str]:
    """The statements the store's engine sends from now on, transaction words and settings left out."""
    sent: list[str] = []

    def record(_c, _cur, statement, _p, _ctx, _many):
        if not re.match(r"(BEGIN|COMMIT|ROLLBACK|PRAGMA|SAVEPOINT|RELEASE|SELECT 1$)", statement):
            sent.append(" ".join(statement.split()[:3]))
    event.listen(store.engine.sync_engine, "before_cursor_execute", record)
    return sent


@asynccontextmanager
async def places(psycopg: bool = False):
    """A maker of stores for each engine: (label, make), each on one place, cleaned up at the end."""
    with tempfile.TemporaryDirectory() as folder:
        schema = f"vfs_p_{secrets.token_hex(4)}"
        lite = SQLiteStorage(path=str(Path(folder) / "root.db"))
        server = PostgresStorage(url=PSYCOPG if psycopg else POSTGRES, schema=schema)
        made: list[KernelStore] = []

        def maker(storage):
            def make(clock) -> KernelStore:
                made.append(store := KernelStore(storage.record_place, clock=clock))
                return store
            return make
        try:
            yield [("sqlite", maker(lite)), ("postgres", maker(server))]
        finally:
            for store in made:
                await store.close()
            await lite.close()
            await server.close()
            engine = sa.create_engine(PSYCOPG)
            with engine.begin() as connection:
                connection.execute(sa.text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            engine.dispose()
