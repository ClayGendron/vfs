"""Which failures of the kernel's store, and which refusals of a server that acts as its caller, "may pass" by part 5's rule.

Run with: uv run --no-sync python <this file>, from the root of the repository. `may_pass` is part 5's rule written out:
`retryable`, or a retry class of `transient`. It prints kinds and answers, never a time.
"""

import asyncio
import logging
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from sqlalchemy import text

from tests.support.mcp_http import RecordingServer
from tests.support.per_caller import CountingStore
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.kernel_store.store import KernelStore, KernelStoreUnavailable
from vfs.mcp_servers import transport
from vfs.result_errors import RetryClass
from vfs.storage.protocol import RecordPlace

logging.disable(logging.CRITICAL)


def show(what, error):
    may = error.retryable or error.retry_class is RetryClass.transient
    print(f"  {what}: {error.kind}, retryable {error.retryable}, class {error.retry_class}, may pass {may}")


async def touch(transaction):
    await transaction.execute(text("SELECT 1"))


async def fails(what, store, fn=touch):
    try:
        await store.commit(fn)
        print(f"  {what}: no failure")
    except KernelStoreUnavailable as failure:
        show(what, failure.error)


async def stores():
    print("== a commit of the kernel's store that fails")
    with tempfile.TemporaryDirectory() as folder:
        def at(name, **more):
            return KernelStore(RecordPlace(url=f"sqlite+aiosqlite:///{folder}/{name}", label=name, **more), retry_attempts=2)

        store = at("missing/k.db")
        await fails("SQLite, the folder is gone", store)
        await store.close()

        store = at("busy.db", engine_arguments={"connect_args": {"timeout": 0.2}})
        await store.commit(touch)
        holder = sqlite3.connect(f"{folder}/busy.db", isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        await fails("SQLite, another writer holds the file", store)
        holder.execute("ROLLBACK")
        holder.close()
        table = store.tables.meta.fullname
        async def another(transaction):
            await transaction.execute(text(f"DROP TABLE {store.tables.call_claims.fullname}"))
        await store.commit(another)
        async def gone(transaction):
            await transaction.execute(store.tables.call_claims.select())
        await fails("SQLite, a table is gone", store, gone)
        await store.close()
        await fails("the store is closed", store)
        raw = sqlite3.connect(f"{folder}/busy.db")
        raw.execute(f"UPDATE {table} SET format_version = 99")
        raw.commit()
        raw.close()
        store = at("busy.db")
        await fails("another release of vfs made the tables", store)
        await store.close()

    store = KernelStore(RecordPlace(url="postgresql+asyncpg://vfs:vfs@localhost:1/vfs", label="pg"), retry_attempts=2)
    await fails("Postgres, nothing listens", store)
    await store.close()


async def callers():
    print("== an exec of a tool of a server that acts as its caller")
    server = RecordingServer()
    transport.build_http_transport = lambda: server
    credentials = CountingStore()
    fs = AsyncVirtualFileSystem()
    await fs.add_mcp("mail", "https://mail.example/mcp", credentials=credentials)
    await fs.grant("/mcp/mail", "anyone", "contribute", authority=Authority.system())
    credentials.answers = None
    credentials.none_for = {"ann"}
    run = await fs.exec("/mcp/mail/tools/act", [], authority=Authority.of(Principal("ann")))
    show(f"the host holds no credential (requests sent {len(server.seen)})", run.errors[0])
    await fs.close()


async def main():
    await stores()
    await callers()


asyncio.run(main())
