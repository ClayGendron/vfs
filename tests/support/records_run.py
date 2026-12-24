"""Build the single shared scripted run that feeds every SQL example on the three record pages."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, NamedTuple

import pytest
from sqlalchemy import BigInteger, DateTime, func, select, update

from tests.support.database_helpers import writer_engine
from tests.support.kernel_store import SteppedClock
from tests.support.pages import BindValue
from vfs import AsyncVirtualFileSystem, Entry, PostgresStorage, SQLiteStorage
from vfs.authority import Authority, Principal
from vfs.call_ids import floor_ulid
from vfs.kernel_store import KernelStoreUnavailable
from vfs.models.rows import ULIDKey

if TYPE_CHECKING:
    from collections.abc import Mapping

DAY_1: Final = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
DAY_2: Final = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)

ALICE: Final = Authority.of(Principal("alice@example.com"))
BOB: Final = Authority.of(Principal("bob@example.com"))
CAROL: Final = Authority.of(Principal("carol@example.com"))
AGENT_FOR_ALICE: Final = Authority.on_behalf_of(
    {Principal("alice@example.com")},
    actor=Principal("agent-7", kind="service"),
)
SYSTEM: Final = Authority.system()


class BuiltRun(NamedTuple):
    """Connection metadata, typed SQL bind values, and expected counts for the shared run."""

    url: str
    schema: str | None
    engine: str
    binds: Mapping[str, BindValue]
    primary_writer: str
    crashed_writer: str
    primary_call_count: int
    primary_subject_count: int
    logged_verbs: frozenset[str]


def _set_clock(clock: SteppedClock, target: datetime) -> None:
    """Advance *clock* to *target* (strictly non-decreasing)."""
    delta = (target - clock()).total_seconds()
    assert delta >= 0
    if delta > 0:
        clock.step(delta)


async def build_records_run(
    url: str,
    *,
    sqlite_path: str | None = None,
    schema: str | None = None,
) -> BuiltRun:
    """Execute the shared scripted run once against a SQLite file or live Postgres schema."""
    if sqlite_path is not None:
        storage: SQLiteStorage | PostgresStorage = SQLiteStorage(path=sqlite_path)
        engine_name = "SQLite"
    else:
        storage = PostgresStorage(url=url, schema=schema)
        engine_name = "Postgres"

    clock = SteppedClock(DAY_1)
    fs = AsyncVirtualFileSystem(storage=storage, log_lifetime=timedelta(days=365))
    fs._kernel_store.clock = clock
    try:
        # Day 1: posture, grants, membership, batch write, read, edit, search, shell line, refusals, dropped write.
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success

        # A closed root closes /bin with it: the host gives its callers the words of a line back.
        _set_clock(clock, datetime(2026, 12, 1, 9, 0, 30, tzinfo=UTC))
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 1, tzinfo=UTC))
        assert (await fs.grant("/reports", "alice@example.com", "read_write", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 2, tzinfo=UTC))
        assert (await fs.grant("/drafts", "alice@example.com", "read_write", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 2, 10, tzinfo=UTC))
        assert (await fs.grant("/scratch", "bob@example.com", "read_write", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 2, 20, tzinfo=UTC))
        assert (await fs.write(path="/scratch/bob.md", content="Temporary.\n", parents=True, authority=BOB)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 2, 30, tzinfo=UTC))
        assert (await fs.delete("/scratch/bob.md", authority=BOB)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 2, 40, tzinfo=UTC))
        assert (await fs.revoke("/scratch", "bob@example.com", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 3, tzinfo=UTC))
        assert (await fs.add_member("group:eng", "alice@example.com", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 3, 10, tzinfo=UTC))
        assert (await fs.add_member("group:reviewers", "carol@example.com", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 3, 20, tzinfo=UTC))
        assert (await fs.remove_member("group:reviewers", "carol@example.com", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 4, tzinfo=UTC))
        assert (await fs.grant("/reports", "bob@example.com", "read", authority=ALICE)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 5, tzinfo=UTC))
        batch_written = await fs.write(
            entries=[
                Entry(path="/reports/q3.md", content="Q3 revenue rose 12%.\n"),
                Entry(path="/reports/overview.md", content="Quarterly overview.\n"),
                Entry(path="/reports/summary.md", content="Summary of Q3.\n"),
                Entry(path="/drafts/notes.md", content="Initial draft notes.\n"),
                Entry(path="/drafts/old.md", content="Expired draft.\n"),
            ],
            parents=True,
            authority=ALICE,
        )
        assert batch_written.success

        # Direct storage rebuild populates lexical postings without logging a call or writing trash history.
        await storage.rebuild()

        _set_clock(clock, datetime(2026, 12, 1, 9, 6, tzinfo=UTC))
        assert (await fs.read("/reports/q3.md", authority=ALICE)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 7, tzinfo=UTC))
        assert (
            await fs.write(
                path="/reports/q3.md",
                content="Q3 revenue rose 12%.\nUpdated by agent-7.\n",
                authority=AGENT_FOR_ALICE,
            )
        ).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 8, tzinfo=UTC))
        assert (await fs.search("revenue", paths=["/reports"], authority=AGENT_FOR_ALICE)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 9, tzinfo=UTC))
        shell_run = await fs.cli("cat /reports/q3.md && ls /reports", authority=AGENT_FOR_ALICE)
        assert shell_run.success

        _set_clock(clock, datetime(2026, 12, 1, 9, 10, tzinfo=UTC))
        delegated_grant = await fs.grant("/reports/notes", "bob@example.com", "read", authority=AGENT_FOR_ALICE)
        assert delegated_grant.success
        assert delegated_grant.grants is not None and delegated_grant.grants[0].revision is not None
        past_revision = int(delegated_grant.grants[0].revision)

        # Leave a trashed draft at /reports/q3.md stamped at the newer grant_revision while keeping the original live.
        _set_clock(clock, datetime(2026, 12, 1, 9, 10, 10, tzinfo=UTC))
        assert (await fs.move("/reports/q3.md", "/reports/q3-keep.md", authority=SYSTEM)).success
        _set_clock(clock, datetime(2026, 12, 1, 9, 10, 20, tzinfo=UTC))
        assert (await fs.write(path="/reports/q3.md", content="Superseded draft.\n", authority=SYSTEM)).success
        _set_clock(clock, datetime(2026, 12, 1, 9, 10, 30, tzinfo=UTC))
        assert (await fs.move("/reports/q3-keep.md", "/reports/q3.md", replace=True, authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 11, tzinfo=UTC))
        assert (await fs.read("/reports/q3.md", authority=BOB)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 12, tzinfo=UTC))
        bob_write = await fs.write(path="/reports/q3.md", content="unauthorized\n", authority=BOB)
        assert not bob_write.success

        _set_clock(clock, datetime(2026, 12, 1, 9, 13, tzinfo=UTC))
        assert (await fs.revoke("/reports", "bob@example.com", authority=ALICE)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 14, tzinfo=UTC))
        assert (await fs.remove_member("group:eng", "alice@example.com", authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 1, 9, 15, tzinfo=UTC))
        carol_read = await fs.read("/reports/q3.md", authority=CAROL)
        assert not carol_read.success

        _set_clock(clock, datetime(2026, 12, 1, 9, 16, tzinfo=UTC))
        bob_after_revoke = await fs.read("/reports/q3.md", authority=BOB)
        assert not bob_after_revoke.success

        # Drain prior calls cleanly, then inject a permanent per-kind write failure on /drafts/scratch.md.
        await fs._kernel_store.drain()
        _set_clock(clock, datetime(2026, 12, 1, 9, 20, tzinfo=UTC))
        original_write_kind = fs._kernel_store._write_kind

        async def fail_scratch(kind: Any, transaction: Any, rows: Any) -> None:
            if any(row.get("path") == "/drafts/scratch.md" for row in rows):
                raise RuntimeError("injected never_lands for /drafts/scratch.md")
            await original_write_kind(kind, transaction, rows)

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(fs._kernel_store, "_write_kind", fail_scratch)
            assert (await fs.write(path="/drafts/scratch.md", content="Scratch note.\n", authority=ALICE)).success
            with contextlib.suppress(KernelStoreUnavailable):
                await fs._kernel_store.drain()

        # Day 2: multi-file delete, moved restore, delegated delete, explicit destroy, and retention expiry.
        _set_clock(clock, DAY_2)
        assert (await fs.delete(paths=["/reports/summary.md", "/drafts/notes.md"], authority=ALICE)).success

        _set_clock(clock, datetime(2026, 12, 2, 9, 1, tzinfo=UTC))
        assert (await fs.restore("/reports/summary.md", to="/reports/summary-restored.md", authority=ALICE)).success

        _set_clock(clock, datetime(2026, 12, 2, 9, 2, tzinfo=UTC))
        assert (await fs.delete("/drafts/old.md", authority=AGENT_FOR_ALICE)).success

        _set_clock(clock, datetime(2026, 12, 2, 9, 4, tzinfo=UTC))
        assert (await fs.destroy("/trash/drafts/notes.md", authority=SYSTEM)).success

        # Backdate /drafts/old.md past trash_days so the root trash destroy expires it cleanly.
        expired_at = datetime.now(UTC) - timedelta(days=91)
        entry_table = storage._host.tables.entry
        async with writer_engine(storage._host.engine).begin() as conn:
            await conn.execute(
                update(entry_table)
                .where(entry_table.c.path == "/drafts/old.md", entry_table.c.deleted_at.is_not(None))
                .values(deleted_at=expired_at)
            )

        _set_clock(clock, datetime(2026, 12, 2, 9, 5, tzinfo=UTC))
        assert (await fs.destroy(authority=SYSTEM)).success

        _set_clock(clock, datetime(2026, 12, 2, 9, 6, tzinfo=UTC))
        await fs._kernel_store.drain()
        primary_writer = fs._call_log.writer

        # Read exact ids and counts from the committed run before closing.
        async with storage._host.session_factory() as session:
            tables = storage._host.tables
            write_call_id = str(
                (
                    await session.execute(
                        select(tables.versions.c.call_id)
                        .join(tables.entry, tables.entry.c.entry_id == tables.versions.c.entry_id)
                        .where(
                            tables.entry.c.path == "/reports/q3.md",
                            tables.entry.c.deleted_at.is_(None),
                            tables.versions.c.version_number == 1,
                        )
                    )
                ).scalar_one()
            )
            summary_entry_id = str(
                (
                    await session.execute(
                        select(tables.entry.c.entry_id).where(
                            tables.entry.c.path == "/reports/summary-restored.md",
                            tables.entry.c.deleted_at.is_(None),
                        )
                    )
                ).scalar_one()
            )
            batch_delete_change_id = str(
                (
                    await session.execute(
                        select(tables.trash_history.c.change_id)
                        .join(
                            tables.trash_history_entries,
                            tables.trash_history_entries.c.change_id == tables.trash_history.c.change_id,
                        )
                        .where(
                            tables.trash_history.c.verb == "delete",
                            tables.trash_history_entries.c.path == "/reports/summary.md",
                        )
                    )
                ).scalar_one()
            )

        async def read_primary_stats(tx: Any) -> tuple[str, int, int]:
            kt = fs._kernel_store.tables
            cli_id = str((await tx.execute(select(kt.calls.c.call_id).where(kt.calls.c.verb == "cli"))).scalar_one())
            call_count = int((await tx.execute(select(func.count()).select_from(kt.calls))).scalar_one())
            subject_count = int((await tx.execute(select(func.count()).select_from(kt.call_subjects))).scalar_one())
            return (cli_id, call_count, subject_count)

        cli_call_id, primary_call_count, primary_subject_count = await fs._kernel_store.query(read_primary_stats)
    finally:
        await fs.close()

    # Open a second writer, land one succeeding call, then cut short to leave an unclosed writer row.
    crashed_storage: SQLiteStorage | PostgresStorage = (
        SQLiteStorage(path=sqlite_path) if sqlite_path is not None else PostgresStorage(url=url, schema=schema)
    )
    crashed_clock = SteppedClock(datetime(2026, 12, 2, 10, 0, tzinfo=UTC))
    fs_crashed = AsyncVirtualFileSystem(storage=crashed_storage, log_lifetime=timedelta(days=365))
    fs_crashed._kernel_store.clock = crashed_clock
    try:
        assert (await fs_crashed.ls("/reports", authority=ALICE)).success
        await fs_crashed._kernel_store.drain()
        crashed_writer = fs_crashed._call_log.writer

        async def read_verbs(tx: Any) -> frozenset[str]:
            kt = fs_crashed._kernel_store.tables
            rows = (await tx.execute(select(kt.calls.c.verb).distinct())).scalars().all()
            return frozenset(str(verb) for verb in rows)

        logged_verbs = await fs_crashed._kernel_store.query(read_verbs)
        fs_crashed._kernel_store._cut_short = True
        fs_crashed._kernel_store._writer.cut_short()
    finally:
        await fs_crashed.close()

    cutoff = datetime(2026, 12, 2, 9, 30, tzinfo=UTC)
    binds: dict[str, BindValue] = {
        "cli_call_id": BindValue(cli_call_id, ULIDKey()),
        "write_call_id": BindValue(write_call_id, ULIDKey()),
        "crashed_writer": BindValue(crashed_writer, ULIDKey()),
        "since": BindValue(DAY_1, DateTime(timezone=True)),
        "until": BindValue(datetime(2026, 12, 2, 11, 0, tzinfo=UTC), DateTime(timezone=True)),
        "gone": BindValue(datetime(2026, 12, 2, 10, 5, tzinfo=UTC), DateTime(timezone=True)),
        "cutoff": BindValue(cutoff, DateTime(timezone=True)),
        "floor": BindValue(floor_ulid(cutoff), ULIDKey()),
        "revision": BindValue(past_revision, BigInteger()),
        "entry_id": BindValue(summary_entry_id, ULIDKey()),
        "change_id": BindValue(batch_delete_change_id, ULIDKey()),
    }
    return BuiltRun(
        url=url,
        schema=schema,
        engine=engine_name,
        binds=binds,
        primary_writer=primary_writer,
        crashed_writer=crashed_writer,
        primary_call_count=primary_call_count,
        primary_subject_count=primary_subject_count,
        logged_verbs=logged_verbs,
    )
