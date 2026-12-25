"""How often a stopped append is carried out by resumes that race, or that follow one that died, on both engines.

Run with: uv run python <this file>. The table and the claim are part 3's prototype. The claim is taken after the real
``_admit`` and before the dispatch. An append is used because a second one shows in the file. Prints counts, never a time.
"""

import asyncio
import collections
import contextlib
import pathlib
import secrets
import sys
import tempfile
from contextvars import ContextVar

import sqlalchemy as sa

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "part-3"))
from job_store_prototype import LEASE, POSTGRES, PSYCOPG, Clock, Jobs  # noqa: E402

from vfs import AsyncVirtualFileSystem, Authority, Principal, policy  # noqa: E402
from vfs.decisions import Decision  # noqa: E402
from vfs.kernel_store.store import KernelStore  # noqa: E402
from vfs.steps import Mutation  # noqa: E402
from vfs.storage.backends.postgres import PostgresStorage  # noqa: E402
from vfs.storage.backends.sqlite import SQLiteStorage  # noqa: E402
from vfs.storage.request_keys import digest  # noqa: E402

ANN = Authority.of(Principal("ann"))
RUN: ContextVar = ContextVar("run", default=None)


@policy
async def allows(step: Mutation) -> Decision:
    return Decision.allow()


class LostError(BaseException):
    pass


class DiedError(BaseException):
    pass


def claiming(fs):
    real = fs._admit

    async def admit(op, answer, call, **kw):
        got = await real(op, answer, call, **kw)
        run = RUN.get()
        if run is not None and not run["held"]:
            run["held"] = await run["jobs"].claim(run["job"], run["revision"], run["state"])
            if not run["held"]:
                raise LostError
            if run["dies"] == "after the claim":
                raise DiedError
        return got

    fs._admit = admit


async def resume(fs, jobs, job, revision, state="interrupted", dies=None, keyed=True, path="/a.md"):
    run = {"jobs": jobs, "job": job, "revision": revision, "state": state, "dies": dies, "held": False}
    token = RUN.set(run)
    try:
        key = {"request_key": digest(["vfs.resume.1", job])} if keyed else {}
        got = await fs.write(path=path, content="+\n", append=True, authority=ANN, **key)
    except LostError:
        return "lost"
    except DiedError:
        return "died"
    finally:
        RUN.reset(token)
    word = "replayed" if any("replayed" in str(e.kind) for e in got.errors) else "ran" if got.success else str(got.errors[0].kind)
    if dies != "before the finish":
        await jobs.finish(job, revision + 1)
    return word


async def walk(make) -> None:
    clock = Clock()
    stores = [make(), make()]
    faces = [AsyncVirtualFileSystem(storage=s, default_authority=Authority.system()) for s in stores]
    kept = [KernelStore(s.record_place, clock=clock) for s in stores]
    jobs = [Jobs(store) for store in kept]
    await jobs[0].make()
    await kept[1].ensure_ready()
    for fs in faces:
        fs.add_policy(allows)
        claiming(fs)

    async def lines(path):
        return len((await faces[0].read(path, authority=ANN)).one().content.splitlines())

    async def fresh(name):
        await faces[0].write(path=f"/{name}.md", content="", authority=ANN)
        return (await jobs[0].store_job(name))[1], f"/{name}.md"

    async def race(job, path, revision, state, keyed=True):
        got = await asyncio.gather(
            *(resume(faces[n % 2], jobs[n % 2], job, revision, state, keyed=keyed, path=path) for n in range(12)))
        return dict(sorted(collections.Counter(got).items()))

    job, path = await fresh("raced")
    print("  12 resumes at once:", await race(job, path, 1, "interrupted"), "; lines:", await lines(path))
    for dies, keyed in (("after the claim", True), ("before the finish", True), ("before the finish", False)):
        job, path = await fresh(f"died-{secrets.token_hex(2)}")
        first = await resume(faces[0], jobs[0], job, 1, dies=dies, keyed=keyed, path=path)
        clock.now += LEASE
        got = await race(job, path, 2, "running", keyed)
        print(f"  the first {first} and its process ended {dies}, key {keyed}; 12 second claims: {got}; lines:", await lines(path))
    for fs in faces:
        await fs.close()
    for store in kept:
        with contextlib.suppress(Exception):
            await store.close()


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        print("== sqlite")
        await walk(lambda: SQLiteStorage(path=str(pathlib.Path(folder) / "root.db")))
    print("== postgres")
    schema = f"vfs_p_{secrets.token_hex(4)}"
    try:
        await walk(lambda: PostgresStorage(url=POSTGRES, schema=schema))
    finally:
        engine = sa.create_engine(PSYCOPG)
        with engine.begin() as connection:
            connection.execute(sa.text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        engine.dispose()


asyncio.run(main())
