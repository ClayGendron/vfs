"""The call-log behind kind writing ``vfs_calls``, ``vfs_call_subjects``, writer rows, and loss episodes."""

from __future__ import annotations

import functools
import re
from typing import TYPE_CHECKING, Final, NamedTuple, Protocol, cast

from vfs.kernel_store.behind import BehindAccount, BehindKind

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.kernel_store.store import KernelStore, Transaction

SUBJECTS_FIELD: Final = "subjects"
"""Buffered record key carrying subject principal names alongside the call row columns."""

_UNSTORABLE: Final = re.compile("[\x00\ud800-\udfff]")


def storable(text: str) -> str:
    """Replace each NUL character and unpaired UTF-16 surrogate in *text* with U+FFFD."""
    return _UNSTORABLE.sub("\ufffd", str.__str__(text))


_WRITER_UPDATE_COLUMNS: Final = (
    "written_at",
    "complete_through",
    "ended_at",
    "rows_put",
    "rows_written",
    "rows_dropped",
)
_LOSS_UPDATE_COLUMNS: Final = (
    "reason",
    "rows",
    "first_started_at",
    "last_started_at",
    "recorded_at",
)


class CallFlushSnapshot(NamedTuple):
    """Absolute writer and open-episode rows to upsert in one call-log flush transaction."""

    writer_row: Mapping[str, object]
    episode_rows: Sequence[Mapping[str, object]]


class CallFlushAccount(BehindAccount, Protocol):
    """Behind account supplying absolute writer and loss-episode snapshots for each flush."""

    def prepare_flush(self, records: Sequence[Mapping[str, object]]) -> CallFlushSnapshot | None:
        """Build the writer and open-episode rows to upsert alongside *records*, or ``None``."""


async def write_calls(
    store: KernelStore,
    transaction: Transaction,
    records: Sequence[Mapping[str, object]],
    *,
    account: CallFlushAccount | None = None,
) -> None:
    """Write a flush of call records, then upsert the writer row and any open loss episodes.

    When *records* is non-empty, sends one single-row ``ON CONFLICT DO NOTHING``
    statement for ``vfs_calls`` and, when any call carries subjects, a second
    statement for ``vfs_call_subjects``. When *records* is empty, neither insert
    is sent. When *account* supplies a snapshot, upserts ``vfs_call_writers``
    and any open ``vfs_call_losses`` rows in the same transaction.
    """
    if records:
        call_rows: list[dict[str, object]] = []
        subject_rows: list[dict[str, object]] = []
        for record in records:
            row = dict(record)
            subjects = cast("Sequence[str]", row.pop(SUBJECTS_FIELD, ()))
            call_rows.append(row)
            call_id = row["call_id"]
            started_at = row["started_at"]
            subject_rows.extend(
                {"call_id": call_id, "principal_id": principal_id, "started_at": started_at}
                for principal_id in subjects
            )
        await store.insert_new_rows(transaction, store.tables.calls, call_rows, key=("call_id",))
        if subject_rows:
            await store.insert_new_rows(
                transaction,
                store.tables.call_subjects,
                subject_rows,
                key=("call_id", "principal_id"),
            )
    if account is not None:
        snapshot = account.prepare_flush(records)
        if snapshot is not None:
            await store.upsert_rows(
                transaction,
                store.tables.call_writers,
                (snapshot.writer_row,),
                key=("writer",),
                update=_WRITER_UPDATE_COLUMNS,
            )
            if snapshot.episode_rows:
                await store.upsert_rows(
                    transaction,
                    store.tables.call_losses,
                    snapshot.episode_rows,
                    key=("writer", "episode"),
                    update=_LOSS_UPDATE_COLUMNS,
                )


def calls_kind(account: CallFlushAccount | None = None) -> BehindKind:
    """Build the ``calls`` behind kind wired to *account*, or stateless when *account* is ``None``."""
    writer = write_calls if account is None else functools.partial(write_calls, account=account)
    return BehindKind(name="calls", write=writer, key=("call_id",), account=account)


CALLS: Final = calls_kind()
"""Stateless behind kind for call-log rows and their companion subject rows."""
