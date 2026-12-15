"""The kernel's own records: one store for each file system, in the place its root storage names.

The store is private to the kernel and carries no compatibility promise.
Every statement about a record is written in this package, so the
kernel, its sessions and its synchronous face import no SQLAlchemy.
"""

from __future__ import annotations

from vfs.kernel_store.behind import BEHIND_CAPACITY, FLUSH_ROWS, BehindAccount, BehindKind, DropReason
from vfs.kernel_store.calls import CALLS, call_writers_destroyer, calls_destroyer, calls_kind
from vfs.kernel_store.destroy import DESTROY_CHUNK, Destroyer, PassCursor, expiry_destroyer
from vfs.kernel_store.store import KernelStore, KernelStoreUnavailable, Transaction
from vfs.models.kernel_rows import KERNEL_FORMAT_VERSION, KERNEL_TABLE_PREFIXES

__all__ = [
    "BEHIND_CAPACITY",
    "CALLS",
    "DESTROY_CHUNK",
    "FLUSH_ROWS",
    "KERNEL_FORMAT_VERSION",
    "KERNEL_TABLE_PREFIXES",
    "BehindAccount",
    "BehindKind",
    "Destroyer",
    "DropReason",
    "KernelStore",
    "KernelStoreUnavailable",
    "PassCursor",
    "Transaction",
    "call_writers_destroyer",
    "calls_destroyer",
    "calls_kind",
    "expiry_destroyer",
]
