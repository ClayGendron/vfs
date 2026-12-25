"""The roads by which outside words leave a pass today beyond a refused text, and how a deleted file is judged."""

from __future__ import annotations

import asyncio
import gc
import sqlite3
import tempfile
import warnings
from datetime import UTC, datetime, timedelta

from sqlalchemy import text, update
from sqlalchemy.exc import OperationalError

from vfs import Authority, Entry, Principal, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider
from vfs.paths import Path, address_of
from vfs.storage.backends.database import backend
from vfs.storage.backends.database.commits import CommitInDoubt

SYSTEM, ANN = Authority.system(), Authority.of(Principal("ann"))
LOST = OperationalError("COMMIT", None, sqlite3.OperationalError("driver text"))


class Tokenizer(HashEmbeddingProvider):
    """Counts tokens with a tokenizer that will not take one text, and quotes it."""

    def estimate_tokens(self, text: str) -> int:
        if "ZEBRA" in text:
            raise ValueError(f"disallowed special token in {text.strip()!r}")
        return super().estimate_tokens(text)


class SmallBatches(Tokenizer):
    """The same, taking 100 texts a request."""

    max_batch_inputs = 100


async def tried(title, storage) -> None:  # noqa: ANN001
    print(f"\n## {title}\n")
    try:
        built = await storage.rebuild()
        print(f"- answered, success={built.success}")
        for e in built.errors:
            print(f"- {e.kind.value} {e.severity.value} message={e.message!r} data={e.data}")
    except Exception as exc:  # noqa: BLE001
        print(f"- RAISED {type(exc).__name__}: {exc}")


async def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        with open(f"{d}/bad.db", "wb") as handle:
            handle.write(b"no database at all" * 400)
        bad = SQLiteStorage(path=f"{d}/bad.db")
        await tried("A first touch that fails inside the pass", bad)
        await bad.close()

        real = backend.commit
        doubt = SQLiteStorage(path=f"{d}/doubt.db")
        await doubt.write(entries=[Entry(path="/a.md", content="plain\n")], authority=SYSTEM)

        async def in_doubt(session, profile, dialect) -> None:  # noqa: ANN001
            raise CommitInDoubt(str(LOST.orig)) from LOST

        backend.commit = in_doubt
        await tried("A commit in doubt", doubt)
        backend.commit = real
        await doubt.close()

        kept = SQLiteStorage(path=f"{d}/kept.db")
        await kept.write(entries=[Entry(path="/a.md", content="x\n")], request_key="k-expired-1", authority=SYSTEM)
        t = kept._host.tables
        async with kept._host.engine.begin() as conn:
            await conn.execute(update(t.replays).values(expires_at=datetime.now(UTC) - timedelta(hours=48)))
        statement = kept._replays._expired_heads

        def failing(cutoff):  # noqa: ANN001, ANN202
            return text("DELETE FROM no_such_table")

        kept._replays._expired_heads = failing
        await tried("The reclaim of kept answers, its statement refused by the driver", kept)
        kept._replays._expired_heads = statement
        await kept.close()

        counted = SQLiteStorage(path=f"{d}/counted.db", embedder=Tokenizer())
        await counted.write(entries=[Entry(path="/pay.md", content="ZEBRA salary 90000\n")], authority=SYSTEM)
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            await tried("A provider whose estimate_tokens raises", counted)
            gc.collect()
        print(f"- coroutines never awaited: {sum('never awaited' in str(w.message) for w in seen)}")
        await counted.close()

        many = SQLiteStorage(path=f"{d}/many.db", embedder=SmallBatches())
        bodies = [Entry(path=f"/f{i:04}.md", content=f"plain words {i}\n") for i in range(300)]
        await many.write(entries=[*bodies, Entry(path="/z.md", content="ZEBRA salary 90000\n")], authority=SYSTEM)
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            await tried("The same after 300 other texts, in requests of 100", many)
            gc.collect()
        print(f"- coroutines never awaited: {sum('never awaited' in str(w.message) for w in seen)}")
        await many.close()

        print("\n## A deleted file under a hidden folder\n")
        gone = SQLiteStorage(path=f"{d}/gone.db")
        await gone.write(entries=[Entry(path="/hr/pay.md", content="x\n")], parents=True, authority=SYSTEM)
        await gone.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)
        await gone.set_posture(path=Path("/hr"), posture="none", authority=SYSTEM)
        await gone.delete(path=Path("/hr/pay.md"), authority=SYSTEM)
        asked = [Path("/hr/pay.md"), Path("/.vfs/trash/hr/pay.md")]
        print(f"- rungs_at as written: {(await gone.rungs_at(paths=asked, authority=ANN)).rungs}")
        at = [Path(address_of(path).stored) for path in asked]
        print(f"- address_of(path).stored: {[str(path) for path in at]}")
        print(f"- rungs_at there: {(await gone.rungs_at(paths=at, authority=ANN)).rungs}")
        await gone.close()


print("# Where outside words still leave a pass\n\nOutput of this probe at `0b0dbfda`, on SQLite files.")
asyncio.run(main())
