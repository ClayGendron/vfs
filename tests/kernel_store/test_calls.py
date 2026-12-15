"""Kernel-store call log tests: single-row flush, idempotence, atomic drops, index plans, and reference queries."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import bindparam, select, text, update

from tests.support.kernel_store import (
    BOTH_ENGINES,
    START,
    count_rows,
    statements_of,
)
from vfs.authority import Authority, Principal, owner_key
from vfs.call_ids import ulid_at
from vfs.kernel_store import CALLS, KernelStore, KernelStoreUnavailable
from vfs.kernel_store import calls as calls_mod
from vfs.kernel_store.calls import SUBJECTS_FIELD, write_calls
from vfs.models.kernel_rows import KERNEL_FORMAT_VERSION, build_kernel_tables
from vfs.results import ErrorKind

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from vfs.kernel_store import Transaction


def _make_call_record(
    started_at: datetime,
    *,
    actor: str = "alice@example.com",
    subjects: tuple[str, ...] = ("alice@example.com",),
    verb: str = "read",
    path: str = "/reports/q3.md",
    session: tuple[str, str] | None = None,
    turn: tuple[str | None, int] = (None, 0),
) -> dict[str, object]:
    """Build one complete 38-column ``vfs_calls`` record plus its buffered subject list.

    *session* is the owner id and the id of the session the call was
    made through, and *turn* the id and the number of its turn.
    """
    session_owner_id, session_id = session or (None, None)
    turn_id, turn_number = turn if session is not None else (None, None)
    auth = (
        Authority.system()
        if not subjects
        else Authority.on_behalf_of(
            {Principal(sub) for sub in subjects},
            actor=Principal(actor, kind="service" if actor.startswith("agent") else "user"),
        )
    )
    return {
        "call_id": ulid_at(started_at),
        "parent_call_id": None,
        "started_at": started_at,
        "elapsed_ns": 1_250_000,
        "verb": verb,
        "status": "ok",
        "error_kind": None,
        "exit_code": None,
        "rows": 1,
        "rows_changed": None,
        "actor": actor,
        "actor_kind": auth.actor.kind,
        "provenance": auth.provenance,
        "owner_key": owner_key(auth),
        "source_identity": None,
        "mount": "/",
        "mounts": 1,
        "path": path,
        "target": None,
        "path_count": 1,
        "paths": None,
        "session_owner_id": session_owner_id,
        "session_id": session_id,
        "turn_id": turn_id,
        "turn_number": turn_number,
        "job_id": None,
        "request_key": None,
        "client": None,
        "arguments": None,
        "line": None,
        "stdout": None,
        "stderr": None,
        "error_message": None,
        "stdout_chars": None,
        "stderr_chars": None,
        "clipped": False,
        "version": None,
        "vid": None,
        SUBJECTS_FIELD: subjects,
    }


def _explain_lines(rows: list[Any]) -> str:
    return "\n".join(" ".join(str(cell) for cell in row) for row in rows)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_flush_of_1024_calls_sends_two_statements(stores: Callable[..., KernelStore]) -> None:
    """Flushing 1,024 calls with subjects sends 2 INSERT statements; zero subjects sends 1; empty sends 0."""
    store = stores()
    store.register_behind(CALLS)
    await store.ensure_ready()

    records = [
        _make_call_record(
            START + timedelta(milliseconds=i), actor=f"u{i % 10}@example.com", subjects=(f"u{i % 10}@example.com",)
        )
        for i in range(1_024)
    ]
    sent = statements_of(store)
    store.put_behind(CALLS, records)
    await store.drain()

    inserts = [s for s in sent if s.sql.lstrip().upper().startswith("INSERT")]
    assert len(inserts) == 2
    assert [s.rows for s in inserts] == [1_024, 1_024]
    assert all(s.many for s in inserts)
    assert await count_rows(store, store.tables.calls) == 1_024
    assert await count_rows(store, store.tables.call_subjects) == 1_024

    # A flush with zero subject rows sends the calls INSERT alone.
    sent.clear()
    sys_records = [
        _make_call_record(START + timedelta(seconds=10, milliseconds=i), actor="system", subjects=()) for i in range(5)
    ]
    store.put_behind(CALLS, sys_records)
    await store.drain()
    sys_inserts = [s for s in sent if s.sql.lstrip().upper().startswith("INSERT")]
    assert len(sys_inserts) == 1 and sys_inserts[0].rows == 5

    # Empty insert_new_rows sends zero statements.
    sent.clear()

    async def noop(transaction: Transaction) -> None:
        await store.insert_new_rows(transaction, store.tables.calls, [], key=("call_id",))

    await store.commit(noop)
    assert [s for s in sent if s.sql.lstrip().upper().startswith("INSERT")] == []


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_flush_is_one_statement_of_thirty_eight_binds_at_any_size(stores: Callable[..., KernelStore]) -> None:
    """Guards a row that grew a bind nobody counted, and a flush whose statement changes with its size."""
    store = stores()
    store.register_behind(CALLS)
    await store.ensure_ready()
    assert len(store.tables.calls.c) == 38
    sent = statements_of(store)
    flushes: list[tuple[str, int]] = []

    for size in (1, 2, 1_024):
        sent.clear()
        records = [
            _make_call_record(
                START + timedelta(minutes=size, milliseconds=i),
                actor="system",
                subjects=(),
                session=("ann", "thread-7"),
                turn=("msg_1", 1),
            )
            for i in range(size)
        ]
        store.put_behind(CALLS, records)
        await store.drain()
        [insert] = [s for s in sent if s.sql.lstrip().upper().startswith("INSERT")]
        assert insert.rows == size and insert.binds == 38 * size
        flushes.append((insert.sql, insert.binds // insert.rows))

    assert len({sql for sql, _ in flushes[1:]}) == 1
    assert [binds for _, binds in flushes] == [38, 38, 38]


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_flush_sent_twice_leaves_each_row_once(stores: Callable[..., KernelStore]) -> None:
    """Rolled-back retries preserve subjects without mutating records, and duplicate commits leave each row once."""
    store = stores()
    await store.ensure_ready()
    records = [
        _make_call_record(START + timedelta(seconds=i), subjects=("alice@example.com", "bob@example.com"))
        for i in range(10)
    ]

    class _AbortFlushError(Exception):
        pass

    async def write_and_abort(transaction: Transaction) -> None:
        await write_calls(store, transaction, records)
        raise _AbortFlushError

    async def write_once(transaction: Transaction) -> None:
        await write_calls(store, transaction, records)

    with pytest.raises(_AbortFlushError):
        await store.commit(write_and_abort)
    assert all(SUBJECTS_FIELD in record for record in records)
    assert await count_rows(store, store.tables.calls) == 0
    assert await count_rows(store, store.tables.call_subjects) == 0

    await store.commit(write_once)
    await store.commit(write_once)

    assert all(SUBJECTS_FIELD in record for record in records)
    assert await count_rows(store, store.tables.calls) == 10
    assert await count_rows(store, store.tables.call_subjects) == 20


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_call_and_its_subjects_are_dropped_together(stores: Callable[..., KernelStore]) -> None:
    """Buffer overflow drops a call and all of its subjects together, leaving zero orphan rows."""
    store = stores(behind_capacity=4)
    store.register_behind(CALLS)
    await store.ensure_ready()

    records = [
        _make_call_record(
            START + timedelta(seconds=i),
            actor=f"actor-{i}@example.com",
            subjects=(f"s1-{i}@example.com", f"s2-{i}@example.com"),
        )
        for i in range(7)
    ]
    store.put_behind(CALLS, records)
    await store.drain()

    assert store.dropped == 3
    calls = store.tables.calls
    subjects = store.tables.call_subjects

    async def read_ids(transaction: Transaction) -> tuple[set[str], set[str], int]:
        call_ids = {row[0] for row in (await transaction.execute(select(calls.c.call_id))).all()}
        sub_rows = (await transaction.execute(select(subjects.c.call_id))).all()
        return call_ids, {row[0] for row in sub_rows}, len(sub_rows)

    call_ids, sub_call_ids, sub_count = await store.query(read_ids)
    expected_kept = {str(r["call_id"]) for r in records[-4:]}
    assert call_ids == expected_kept
    assert sub_call_ids == expected_kept
    assert sub_count == 8


async def _seed_plan_corpus(store: KernelStore) -> None:
    """Seed 2,400 multi-day, multi-actor/multi-subject calls and run ANALYZE for realistic index plans."""
    await store.ensure_ready()
    records: list[dict[str, object]] = []
    # 2,400 calls across 10 days and 40 actors/subjects so a 1-day single-actor slice is ~0.25% selective.
    for i in range(2_400):
        day = i % 10
        who = f"user-{i % 40:02d}@example.com"
        started = START + timedelta(days=day, seconds=(i // 40) * 15)
        records.append(_make_call_record(started, actor=who, subjects=(who,)))

    async def seed(transaction: Transaction) -> None:
        await write_calls(store, transaction, records)

    await store.commit(seed)

    async def analyze(transaction: Transaction) -> None:
        is_pg = store.engine.dialect.name == "postgresql"
        if is_pg:
            schema = store.tables.calls.schema
            prefix = f'"{schema}".' if schema else ""
            await transaction.execute(text(f"ANALYZE {prefix}vfs_calls"))
            await transaction.execute(text(f"ANALYZE {prefix}vfs_call_subjects"))
        else:
            await transaction.execute(text("ANALYZE"))

    await store.commit(analyze)


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_days_calls_of_one_actor_read_the_actor_index(stores: Callable[..., KernelStore]) -> None:
    """One day of calls by one actor uses ix_vfs_calls_actor with no full table scan."""
    store = stores()
    await _seed_plan_corpus(store)
    is_pg = store.engine.dialect.name == "postgresql"
    day_start = START + timedelta(days=3)
    day_end = day_start + timedelta(days=1)

    async def explain(transaction: Transaction) -> str:
        if is_pg and store.tables.calls.schema is not None:
            await transaction.execute(text(f'SET LOCAL search_path TO "{store.tables.calls.schema}"'))
        prefix = "EXPLAIN " if is_pg else "EXPLAIN QUERY PLAN "
        stmt = text(
            prefix + "SELECT call_id, verb, status, path, elapsed_ns "
            "FROM vfs_calls "
            "WHERE actor = :actor AND started_at >= :since AND started_at < :until "
            "ORDER BY started_at"
        ).bindparams(
            bindparam("since", type_=store.tables.calls.c.started_at.type),
            bindparam("until", type_=store.tables.calls.c.started_at.type),
        )
        rows = (
            await transaction.execute(stmt, {"actor": "user-05@example.com", "since": day_start, "until": day_end})
        ).all()
        return _explain_lines(list(rows))

    plan = await store.query(explain)
    assert "ix_vfs_calls_actor" in plan
    assert "Seq Scan" not in plan and "SCAN vfs_calls" not in plan and "USE TEMP B-TREE" not in plan


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_days_calls_for_one_subject_read_the_subject_index(stores: Callable[..., KernelStore]) -> None:
    """One day of calls made for one subject uses ix_vfs_call_subjects_principal with no full scan."""
    store = stores()
    await _seed_plan_corpus(store)
    is_pg = store.engine.dialect.name == "postgresql"
    day_start = START + timedelta(days=3)
    day_end = day_start + timedelta(days=1)

    async def explain(transaction: Transaction) -> str:
        if is_pg and store.tables.calls.schema is not None:
            await transaction.execute(text(f'SET LOCAL search_path TO "{store.tables.calls.schema}"'))
        prefix = "EXPLAIN " if is_pg else "EXPLAIN QUERY PLAN "
        stmt = text(
            prefix + "SELECT c.call_id, c.verb, c.actor, c.status, c.path "
            "FROM vfs_call_subjects AS s "
            "JOIN vfs_calls AS c ON c.call_id = s.call_id "
            "WHERE s.principal_id = :principal AND s.started_at >= :since AND s.started_at < :until "
            "ORDER BY s.started_at"
        ).bindparams(
            bindparam("since", type_=store.tables.call_subjects.c.started_at.type),
            bindparam("until", type_=store.tables.call_subjects.c.started_at.type),
        )
        rows = (
            await transaction.execute(stmt, {"principal": "user-05@example.com", "since": day_start, "until": day_end})
        ).all()
        return _explain_lines(list(rows))

    plan = await store.query(explain)
    assert "ix_vfs_call_subjects_principal" in plan
    assert "Seq Scan" not in plan and "SCAN vfs_call_subjects" not in plan and "USE TEMP B-TREE" not in plan


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_the_calls_of_one_session_and_turn_are_read_through_the_session_index(
    stores: Callable[..., KernelStore],
) -> None:
    """Guards "what did this session do in this message" answered by a scan of every caller's day."""
    store = stores()
    await store.ensure_ready()
    # 2,400 calls of 40 sessions under 4 owners, 6 turns each; a fifth of them through no session.
    records = [
        _make_call_record(
            START + timedelta(seconds=i),
            session=None if i % 5 == 0 else (f"owner-{i % 4}", f"thread-{i % 40:02d}"),
            turn=(f"msg_{i % 6}", i % 6 + 1),
        )
        for i in range(2_400)
    ]
    await store.commit(lambda transaction: write_calls(store, transaction, records))
    is_pg = store.engine.dialect.name == "postgresql"

    async def explain(transaction: Transaction) -> str:
        if is_pg and store.tables.calls.schema is not None:
            await transaction.execute(text(f'SET LOCAL search_path TO "{store.tables.calls.schema}"'))
        await transaction.execute(text("ANALYZE vfs_calls" if is_pg else "ANALYZE"))
        asked = text(
            ("EXPLAIN " if is_pg else "EXPLAIN QUERY PLAN ") + "SELECT call_id, verb, status, path, turn_number "
            "FROM vfs_calls "
            "WHERE session_owner_id = :owner AND session_id = :id AND turn_id = :turn "
            "ORDER BY started_at"
        )
        rows = (await transaction.execute(asked, {"owner": "owner-1", "id": "thread-01", "turn": "msg_1"})).all()
        return _explain_lines(list(rows))

    async def found(transaction: Transaction) -> list[int]:
        calls = store.tables.calls
        named = (calls.c.session_owner_id == "owner-1", calls.c.session_id == "thread-01", calls.c.turn_id == "msg_1")
        return list((await transaction.execute(select(calls.c.turn_number).where(*named))).scalars())

    plan = await store.commit(explain)
    assert "ix_vfs_calls_session" in plan
    assert "Seq Scan" not in plan and "SCAN vfs_calls" not in plan
    assert await store.query(found) == [2] * 20


@pytest.mark.parametrize("place", BOTH_ENGINES, indirect=True)
async def test_a_kernel_store_of_the_earlier_format_is_refused(stores: Callable[..., KernelStore]) -> None:
    """A format-1 kernel store is refused with schema_mismatch and names all kernel tables to drop."""
    older = stores()
    await older.ensure_ready()
    meta = older.tables.meta

    async def downgrade(transaction: Transaction) -> None:
        await transaction.execute(update(meta).values(format_version=KERNEL_FORMAT_VERSION - 1))

    await older.commit(downgrade)

    fresh = stores()
    with pytest.raises(KernelStoreUnavailable) as exc_info:
        await fresh.ensure_ready()
    err = exc_info.value.error
    assert err.kind is ErrorKind.schema_mismatch
    assert err.data == {"found": KERNEL_FORMAT_VERSION - 1, "expected": KERNEL_FORMAT_VERSION}
    assert "no session, job or call is kept until it is made again" in err.message
    assert ", ".join(build_kernel_tables().names_to_drop()) in err.message


def test_storable_replaces_nul_and_lone_surrogates() -> None:
    """storable replaces every NUL and lone surrogate 1-for-1 with U+FFFD while keeping valid Unicode."""

    class _HostileStr(str):
        __slots__ = ()

        def __str__(self) -> str:
            raise AssertionError("custom __str__ must not be called")

    raw = "a\x00b\ud800c\udfffd\U0001f600e"
    cleaned = calls_mod.storable(_HostileStr(raw))
    assert type(cleaned) is str
    assert cleaned == "a\ufffdb\ufffdc\ufffdd\U0001f600e"
    assert len(cleaned) == len(raw)
    assert cleaned.encode("utf-8")
    assert calls_mod.storable("plain ascii") == "plain ascii"
