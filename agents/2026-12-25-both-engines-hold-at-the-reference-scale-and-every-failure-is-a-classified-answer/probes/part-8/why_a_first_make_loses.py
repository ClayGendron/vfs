"""How many attempts eight first makes at once use on Postgres, and what makes each attempt run again.

    timeout 500 uv run python why_a_first_make_loses.py [trials]

Three runs over fresh stores: the tree as it is, a seal that reads the posture once it holds the admin lock, and
a seal that reads it before it asks for that lock. A pause of random length after each mint's labels are read stands for a slow runner. Prints counts, never seconds.
"""

from __future__ import annotations

import asyncio
import random
import re
import sys
from collections import Counter
from contextvars import ContextVar
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.authority import Authority
from vfs.ops import VERB_RUNGS
from vfs.paths import TMP_ROOT, Path
from vfs.results import Grants
from vfs.storage.backends.database import labels, seams
from vfs.storage.backends.database.dialects import StaleSnapshot
from vfs.storage.backends.database.labels import posture_rows
from vfs.storage.backends.database.revision import bump_revision
from vfs.storage.backends.database.rights import set_posture
from vfs.storage.backends.postgres import PostgresStorage

URL = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"
TRIALS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
CALLS = 8
WHO: ContextVar[int] = ContextVar("who", default=-1)


async def seal_if_absent(self) -> object:
    system, tmp, host = Authority.system(), Path(TMP_ROOT), self._host
    made = await self.mkdir(path=tmp, exist_ok=True, authority=system)
    if not made.success:
        return made.errors[0]

    async def body(session, gate, who, revision):
        if await posture_rows(session, host.tables, host.profile, host.membership_budget, [TMP_ROOT]):
            return Grants(ops=("set_posture",))
        return await set_posture(
            session, host.tables, host.profile, host.membership_budget, gate,
            path=tmp, posture="none", authority=who, revision=revision,
        )

    written = await self._grant_write("set_posture", system, body)
    if written.success and written.grants:
        written = await self._settled(written)
    return None if written.success else written.errors[0]


async def seal_read_first(self) -> object:
    system, tmp, host = Authority.system(), Path(TMP_ROOT), self._host
    made = await self.mkdir(path=tmp, exist_ok=True, authority=system)
    if not made.success:
        return made.errors[0]

    async def run(session):
        if await posture_rows(session, host.tables, host.profile, host.membership_budget, [TMP_ROOT]):
            return Grants(ops=("set_posture",))
        revision = await bump_revision(session, host.tables)
        gate = await self._gate(session, system, VERB_RUNGS["set_posture"], cached=False)
        return await set_posture(
            session, host.tables, host.profile, host.membership_budget, gate,
            path=tmp, posture="none", authority=system, revision=revision,
        )

    written = await self._execute_write("set_posture", run)
    if written.success and written.grants:
        written = await self._settled(written)
    return None if written.success else written.errors[0]


async def run(label: str, seal=None) -> None:
    refused, most, reasons, writes = 0, Counter(), Counter(), Counter()
    owner = create_async_engine(URL, isolation_level="AUTOCOMMIT")
    for _ in range(TRIALS):
        schema = f"vfs_p_{uuid4().hex[:8]}"
        async with owner.connect() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        storage = PostgresStorage(url=URL, schema=schema)
        storage.keep_session_folders()
        used: Counter = Counter()
        stamped = 0
        retry = storage._host.with_retry

        async def with_retry(fn, _retry=retry, _used=used):
            tries = 0

            async def attempt():
                nonlocal tries
                tries += 1
                try:
                    return await fn()
                except StaleSnapshot as exc:
                    reasons[str(exc)] += 1
                    raise
                except Exception as exc:
                    state = getattr(getattr(exc, "orig", None), "sqlstate", type(exc).__name__)
                    sent = " ".join(re.sub(r"vfs_p_\w+\.", "", getattr(exc, "statement", "") or "").split()[:3])
                    reasons[f"the engine's {state} at {sent}"] += 1
                    raise

            try:
                return await _retry(attempt)
            finally:
                _used[WHO.get()] = max(_used[WHO.get()], tries)

        async def stamp() -> None:
            nonlocal stamped
            stamped += 1

        async def jitter() -> None:
            await asyncio.sleep(random.uniform(0, 0.03))

        async def make(n: int):
            WHO.set(n)
            return await storage.make_session_folder(f"/tmp/ann/s{n}", life=chr(ord("c") + n) * 26)

        try:
            await storage.first_touch()
            storage._host.with_retry = with_retry
            if seal:
                storage._seal_tmp = seal.__get__(storage)
            with seams.installed("posture:after-stamp", stamp), seams.installed("write:after-labels", jitter):
                answers = await asyncio.gather(*(make(n) for n in range(CALLS)))
        finally:
            await storage.close()
            async with owner.connect() as conn:
                await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        for n, answer in enumerate(answers):
            if not isinstance(answer, str):
                refused += 1
            most[used[n]] += 1
        writes[stamped] += 1
    await owner.dispose()
    print(f"\n## {label}: {TRIALS} trials of {CALLS} calls\n")
    print(f"- calls refused: {refused} of {TRIALS * CALLS}")
    print(f"- most attempts one transaction of a call used, by calls: {dict(sorted(most.items()))}")
    print(f"- posture writes stamped in one trial, by trials: {dict(sorted(writes.items()))}")
    print(f"- why an attempt ran again: {dict(reasons.most_common())}")


async def main() -> None:
    assert labels.POSTURE_MOVED
    await run("the tree as it is")
    await run("a seal that reads the posture under the admin lock", seal_if_absent)
    await run("a seal that reads the posture before the admin lock", seal_read_first)


asyncio.run(main())
