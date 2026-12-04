"""What the kernel store raises today for a lost connection staged at ``kernel-store:before-try``: the cut of test 30.

Run from the repository root:

    uv run python agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/probes/kernel_store_lost_try_today.py

A store on a SQLite file commits once, so first touch is done. A handler on ``kernel-store:before-try``
then raises ``DBAPIError("SELECT 1", None, Exception("lost"), connection_invalidated=True)``, and the
store's ``commit`` is called with a function that counts its calls. The probe prints the class raised, the
carried error's kind, ``retryable`` and message, how many times the handler and the function ran, and the
pool's checked-out count after the raise. ``dev`` is expected to answer ``vfs.unavailable``; test 30 asks
``vfs.unavailable.backend`` after the unit.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from typing import Any

from sqlalchemy.exc import DBAPIError

from vfs import RecordPlace
from vfs.kernel_store import KernelStore, KernelStoreUnavailable
from vfs.storage.backends.database import seams


async def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        path = f"{tmp}/k.db"
        store = KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{path}", label=path))
        handled: list[str] = []
        called: list[str] = []

        async def nothing(_transaction: Any) -> None:
            called.append("fn")

        try:
            await store.commit(nothing)
            called.clear()

            async def lost() -> None:
                handled.append("x")
                raise DBAPIError("SELECT 1", None, Exception("lost"), connection_invalidated=True)

            with seams.installed("kernel-store:before-try", lost):
                try:
                    await store.commit(nothing)
                    print("commit returned")
                except KernelStoreUnavailable as failure:
                    error = failure.error
                    print(
                        f"raised KernelStoreUnavailable: kind={error.kind} retryable={error.retryable} message={error.message!r}"
                    )
            print(f"handler called {len(handled)}, function called {len(called)}")
            print("pool checked out:", store._engine_core().engine.pool.checkedout())
        finally:
            await store.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
