"""The call-log behind kind writing ``vfs_calls`` and ``vfs_call_subjects`` in one transaction."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, cast

from vfs.kernel_store.behind import BehindKind

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.kernel_store.store import KernelStore, Transaction

SUBJECTS_FIELD: Final = "subjects"
"""Buffered record key carrying subject principal names alongside the call row columns."""


async def write_calls(
    store: KernelStore,
    transaction: Transaction,
    records: Sequence[Mapping[str, object]],
) -> None:
    """Write a flush of buffered call records into ``vfs_calls`` and ``vfs_call_subjects``.

    Sends one single-row ``ON CONFLICT DO NOTHING`` statement for ``vfs_calls``
    over the flush and, when any call carries subjects, a second statement for
    ``vfs_call_subjects``.
    """
    call_rows: list[dict[str, object]] = []
    subject_rows: list[dict[str, object]] = []
    for record in records:
        row = dict(record)
        subjects = cast("Sequence[str]", row.pop(SUBJECTS_FIELD, ()))
        call_rows.append(row)
        call_id = row["call_id"]
        started_at = row["started_at"]
        subject_rows.extend(
            {"call_id": call_id, "principal_id": principal_id, "started_at": started_at} for principal_id in subjects
        )
    await store.insert_new_rows(transaction, store.tables.calls, call_rows, key=("call_id",))
    if subject_rows:
        await store.insert_new_rows(
            transaction,
            store.tables.call_subjects,
            subject_rows,
            key=("call_id", "principal_id"),
        )


CALLS: Final = BehindKind(name="calls", write=write_calls, key=("call_id",))
"""Behind kind for call-log rows and their companion subject rows."""
