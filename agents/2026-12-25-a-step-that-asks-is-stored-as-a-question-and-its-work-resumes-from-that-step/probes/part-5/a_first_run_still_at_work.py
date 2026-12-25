"""What a second send under a job's key answers while the first send's transaction is still open, on Postgres.

Run with: uv run python <this file>. The first is held at the storage's own seam after its claim of the key. Prints
answers and states, never a time.
"""

import asyncio
import contextlib
import secrets

import sqlalchemy as sa

from vfs import AsyncVirtualFileSystem, Authority, Principal, policy
from vfs.decisions import Decision
from vfs.steps import Mutation
from vfs.storage.backends.database import replays
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.request_keys import digest

ANN = Authority.of(Principal("ann"))
SYS = Authority.system()
KEY = digest(["vfs.resume.1", "0" * 32])
URL = "postgresql+{}://vfs:vfs@localhost:15416/vfs"


@policy
async def allows(step: Mutation) -> Decision:
    return Decision.allow()


@policy
async def denies(step: Mutation) -> Decision:
    return Decision.deny("frozen")


def said(got) -> str:
    return f"{got.success} {[(str(e.kind), e.message, 'retryable', e.retryable) for e in got.errors]}"


async def main() -> None:
    schema = f"vfs_p_{secrets.token_hex(4)}"
    faces = [AsyncVirtualFileSystem(storage=PostgresStorage(url=URL.format("asyncpg"), schema=schema), default_authority=SYS)
             for _ in range(2)]
    held, go, count = asyncio.Event(), asyncio.Event(), 0
    real = replays.seam

    async def seam(name: str) -> None:
        nonlocal count
        if name == "replay:after-claim":
            count += 1
            if count == 1:
                held.set()
                await go.wait()
        await real(name)

    try:
        await faces[0].write(path="/a.md", content="")
        await faces[1].stat("/a.md")
        faces[0].add_policy(allows)
        faces[1].add_policy(allows)

        async def send(fs):
            return await fs.write(path="/a.md", content="+\n", append=True, request_key=KEY, authority=ANN)

        async def lines():
            return (await faces[1].read("/a.md")).one().content.count("+")

        replays.seam = seam
        first = asyncio.create_task(send(faces[0]))
        await asyncio.wait_for(held.wait(), 60)
        print("the first is held after its claim of the key; lines:", await lines())
        print("a second send:", said(await asyncio.wait_for(send(faces[1]), 60)))
        faces[1].add_policy(denies)
        print("a second send that a policy now denies:", said(await asyncio.wait_for(send(faces[1]), 60)))
        faces[1].remove_policy(denies)
        go.set()
        print("the first ends:", said(await asyncio.wait_for(first, 60)), "; lines:", await lines())
        print("a third send:", said(await send(faces[1])), "; lines:", await lines())
    finally:
        replays.seam = real
        go.set()
        for fs in faces:
            with contextlib.suppress(Exception):
                await fs.close()
        engine = sa.create_engine(URL.format("psycopg"))
        with engine.begin() as connection:
            connection.execute(sa.text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        engine.dispose()


asyncio.run(main())
