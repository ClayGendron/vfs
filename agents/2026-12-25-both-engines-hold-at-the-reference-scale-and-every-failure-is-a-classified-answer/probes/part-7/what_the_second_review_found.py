"""The cases of the second review of part 7, on the trial amended after it. Counts and states only.

Run from the repository root, on a copy of `src/` that carries the patches named in `a_trial_of_the_decisions_output.md`:
    PYTHONPATH=<copy>/src timeout 400 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import secrets
import sys
from typing import Any

sys.path.insert(0, os.getcwd())

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from vfs import AsyncVirtualFileSystem, InMemoryStorage  # noqa: E402
from vfs.authority import Authority  # noqa: E402
from vfs.deadline import Deadline, line_deadline  # noqa: E402
from vfs.models import EntryRow  # noqa: E402
from vfs.results import ErrorKind, Rows, classified, refused  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402

SYSTEM = Authority.system()
SERVER = ("localhost", 15416)


class Proxy:
    """A road to the server that can go silent: it then takes connections and bytes, and passes nothing on."""

    def __init__(self) -> None:
        self.silent, self.taken, self.writers = False, 0, set()

    async def __aenter__(self) -> Proxy:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_exc: object) -> None:
        self.server.close()
        for writer in self.writers:
            writer.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.taken += 1
        far_reader, far_writer = await asyncio.open_connection(*SERVER)
        self.writers |= {writer, far_writer}
        await asyncio.gather(self._pass(reader, far_writer), self._pass(far_reader, writer))

    async def _pass(self, source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError):
            while data := await source.read(65536):
                if not self.silent:
                    sink.write(data)
                    await sink.drain()
        sink.close()


def kinds(found: Any) -> list[str]:
    return [error.kind.value for error in found.errors if str(error.source) == "/m"]


def marked(fs: AsyncVirtualFileSystem) -> bool:
    return any(str(path) == "/m" for path in fs._late.marks)


async def checked(fs: AsyncVirtualFileSystem) -> None:
    if fs._late.checks:
        await asyncio.wait(tuple(fs._late.checks.values()), timeout=60)


async def a_silent_peer(driver: str, connect: dict[str, Any]) -> None:
    print(f"\n## M3: a Postgres mount over {driver} whose peer goes silent; it gives up on a connect after 3 s")
    print("\nThe mount's timeout is 6 s and each line has 4 s. Each grep is sent after the check of the one before has ended.\n")
    schema = f"vfs_p_{secrets.token_hex(4)}"
    admin = create_async_engine(f"postgresql+asyncpg://vfs:vfs@{SERVER[0]}:{SERVER[1]}/vfs")
    async with admin.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        async with Proxy() as proxy:
            url = f"postgresql+{driver}://vfs:vfs@127.0.0.1:{proxy.port}/vfs"
            mount = DatabaseStorage(url=url, schema=schema, engine_arguments={"connect_args": connect})
            fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), mount_timeout=6.0)
            await fs.add_mount(mount, "/m", authority=SYSTEM)
            assert (await fs.write(path="/m/a.md", content="hay\n", authority=SYSTEM)).success
            assert len((await fs.grep("hay", authority=SYSTEM)).rows) == 1
            await mount._host.engine.dispose()  # the connections in hand go, so the next call has to connect
            proxy.silent, proxy.taken = True, 0
            for turn in range(5):
                before = proxy.taken
                with line_deadline(Deadline.after(4.0)):
                    found = await fs.grep("hay", authority=SYSTEM)
                late = proxy.taken - before
                await checked(fs)
                print(f"- grep {turn + 1}: {kinds(found)}, connects before its answer={late}, marked after the check={marked(fs)}")
            await fs.update_mount("/m", timeout=6.0, authority=SYSTEM)
            before = proxy.taken
            first = await fs.ls("/", authority=SYSTEM)
            after = marked(fs)
            second = await fs.ls("/", authority=SYSTEM)
            print(f"- the mark taken away, then two `ls`: {kinds(first)}, marked={after}; {kinds(second)}, connects={proxy.taken - before}")
            proxy.silent = False
            for writer in tuple(proxy.writers):
                writer.close()
            if fs._late.tasks:
                await asyncio.wait(tuple(fs._late.tasks), timeout=30)
            await fs.update_mount("/m", timeout=6.0, authority=SYSTEM)
            back = await fs.grep("hay", authority=SYSTEM)
            print(f"- the peer is back: rows={len(back.rows)}, {kinds(back)}, late calls left={len(fs._late.tasks)}")
            await asyncio.wait_for(fs.close(), 30)
    finally:
        async with admin.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await admin.dispose()


class Failing(InMemoryStorage):
    """A store whose `stat` of its root, and `grep`, fail with `kind` after `takes` seconds, or raise it."""

    def __init__(self, kind: ErrorKind | None = None, takes: float = 0.0, grep_fails: bool = True) -> None:
        super().__init__()
        self.kind, self.takes, self.grep_fails, self.sent = kind, takes, grep_fails, {"stat": 0, "grep": 0, "tree": 0}

    async def _failed(self, op: Any, answer: Any) -> Any:
        self.sent[op] += 1
        await asyncio.sleep(self.takes)
        if self.kind is None:
            raise RuntimeError("a fault")
        return refused(op, classified(self.kind, "/"), answer=answer)

    async def stat(self, **kw: Any) -> Any:
        return await (self._failed("stat", Rows[EntryRow]) if str(kw.get("path")) == "/" else super().stat(**kw))

    async def tree(self, **kw: Any) -> Any:
        return await self._failed("tree", Rows[EntryRow])

    async def grep(self, **kw: Any) -> Any:
        if self.grep_fails:
            return await self._failed("grep", type(await super().grep(**kw)))
        self.sent["grep"] += 1
        await asyncio.Event().wait()


async def over(mount: Failing, timeout: float = 10.0) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), mount_timeout=timeout)
    takes, mount.takes = mount.takes, 0.0
    await fs.add_mount(mount, "/m", authority=SYSTEM)
    mount.takes, mount.sent = takes, dict.fromkeys(mount.sent, 0)
    return fs


async def slow_and_prompt_failures() -> None:
    print("\n## M3: which failures mark, with a timeout of 10 s\n")
    cases = [(kind, takes) for kind in (ErrorKind.backend_unavailable, ErrorKind.unavailable, ErrorKind.timeout) for takes in (2.0, 0.0)]
    for kind, takes in (*cases, (ErrorKind.permission_denied, 2.0), (None, 2.0)):
        name = "an exception" if kind is None else kind.value
        states = []
        for verb, args in (("ls", ("/",)), ("grep", ("hay",))):
            mount = Failing(kind, takes)
            fs = await over(mount)
            with contextlib.suppress(RuntimeError):
                await getattr(fs, verb)(*args, authority=SYSTEM)
            await checked(fs)
            sent, mount.takes = dict(mount.sent), 0.0
            with contextlib.suppress(RuntimeError):
                await getattr(fs, verb)(*args, authority=SYSTEM)
            states.append(f"`{verb}` marked={marked(fs)}, checks={sent['stat'] - (verb == 'ls')}, the next one sent={mount.sent != sent}")
            await asyncio.wait_for(fs.close(), 20)
        print(f"- {name} after {takes:g} s: {'; '.join(states)}")
    mount = Failing(ErrorKind.backend_unavailable, 2.0, grep_fails=False)
    fs = await over(mount)
    with line_deadline(Deadline.after(2.0)):
        found = await fs.grep("hay", authority=SYSTEM)
    await checked(fs)
    print(f"- a `grep` cut by a line, whose check then fails after 2 s: {kinds(found)}, marked={marked(fs)}")
    await asyncio.wait_for(fs.close(), 20)
    mount = Failing(ErrorKind.backend_unavailable, 2.0)
    fs = await over(mount)
    found = await fs.tree("/", authority=SYSTEM)
    first = dict(mount.sent)
    again = await fs.tree("/", authority=SYSTEM)
    print(f"- `tree` over a root that fails after 2 s: {kinds(found)}, sent={first}; the next: {kinds(again)}, sent={mount.sent}")
    await asyncio.wait_for(fs.close(), 20)


async def a_mount_replaced_during_a_call() -> None:
    print("\n## L5: `/m` is removed and another storage mounted there while a `grep` is out; both are dead, timeout 2 s\n")

    class Dead(Failing):
        async def _failed(self, op: Any, answer: Any) -> Any:
            self.sent[op] += 1
            await asyncio.Event().wait()

    old, new = Dead(), Dead()
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), mount_timeout=2.0)
    await fs.add_mount(old, "/m", authority=SYSTEM, owned=False)
    call = asyncio.create_task(fs.grep("hay", authority=SYSTEM))
    await asyncio.sleep(1.0)
    await fs.remove_mount("/m", authority=SYSTEM)
    await fs.add_mount(new, "/m", authority=SYSTEM)
    old_before, new.sent = dict(old.sent), dict.fromkeys(new.sent, 0)
    found = await call
    await asyncio.sleep(0.1)
    print(f"- the old call: {kinds(found)}; since then the old storage was asked {sum(old.sent.values()) - sum(old_before.values())} times, checks out={len(fs._late.checks)}, marks={len(fs._late.marks)}")
    listed = await fs.ls("/", authority=SYSTEM)
    print(f"- `ls` over the new one: {kinds(listed)}, marked for the new storage={any(m.storage is new for m in fs._late.marks.values())}")
    await asyncio.wait_for(fs.close(), 20)
    await old.close()


async def a_drain_beneath_a_late_mount() -> None:
    print("\n## L6: `/late` never answers, `/late/r/n` is well; a drain at `limit=1` beside the whole listing\n")
    for verb, args in (("tree", ("/",)), ("glob", ("**",))):

        async def listed(**page: Any) -> tuple[list[str], list[tuple[str, str]], int]:
            fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), mount_timeout=1.0)
            late = Late()
            await fs.add_mount(late, "/late", authority=SYSTEM)
            await fs.add_mount(InMemoryStorage(), "/late/r/n", parents=True, authority=SYSTEM)
            await fs.add_mount(InMemoryStorage(), "/late/s", authority=SYSTEM)
            for name in ("a.md", "b.md"):
                assert (await fs.write(path=f"/late/r/n/{name}", content="hay\n", authority=SYSTEM)).success
            late.held = True
            rows, records, pages, after = [], [], 0, None
            while True:
                found = await getattr(fs, verb)(*args, authority=SYSTEM, **page, **({"after": after} if after else {}))
                assert found.success, found.errors
                pages += 1
                rows += [str(row.path) for row in found.rows if str(row.path).startswith("/late")]
                records += [(e.kind.value, str(e.source)) for e in found.errors]
                after = found.next_after
                if after is None:
                    await asyncio.wait_for(fs.close(), 20)
                    return rows, records, pages

        whole, drained = await listed(), await listed(limit=1)
        print(f"- `{verb}` whole: {sorted(whole[0])}, records={whole[1]}")
        print(f"  - drained in {drained[2]} pages: the same rows, each once: {sorted(whole[0]) == sorted(drained[0])}, sources named={sorted({s for _k, s in drained[1]})}")


class Late(InMemoryStorage):
    """A store that stops answering every listing verb once `held` is set."""

    held = False

    async def _maybe(self, call: Any) -> Any:
        if self.held:
            call.close()
            await asyncio.Event().wait()
        return await call

    async def stat(self, **kw: Any) -> Any:
        return await self._maybe(super().stat(**kw))

    async def tree(self, **kw: Any) -> Any:
        return await self._maybe(super().tree(**kw))

    async def glob(self, **kw: Any) -> Any:
        return await self._maybe(super().glob(**kw))


async def main() -> None:
    print("# What the second review found, on the trial")
    await slow_and_prompt_failures()
    await a_mount_replaced_during_a_call()
    await a_drain_beneath_a_late_mount()
    await a_silent_peer("asyncpg", {"timeout": 3})
    await a_silent_peer("psycopg", {"connect_timeout": 3})


asyncio.run(main())
