"""What an open that had its first slice answers for its second when a new host is asked, as after a replay, and the file
has changed in between; and which fact a script answers whose storage cannot be read. SQLite in memory. Prints states only.

Three hosts are asked for the second slice: one told nothing of the open; one told the version and the hash of the row the
open saw; and one told those and, where the row had no hash, the SHA-256 of the body it saw.
"""

from __future__ import annotations

import asyncio
import hashlib

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.models import EntryRow
from vfs.result_errors import ErrorKind, classified
from vfs.results import Rows
from vfs.shell import host_components
from vfs.shell.host_components import OpenFileCache, RefusalLog
from vfs.storage.backends.database import DatabaseStorage

ALICE = Authority.of(Principal("alice"))
SLICE = 65_536
OLD, NEW = "o" * (3 * SLICE), "n" * (3 * SLICE)
MEMORY = "sqlite+aiosqlite:///:memory:"


class Plain(DatabaseStorage):
    """A storage that keeps no session record and names no vid; with `bare`, no version and no hash either."""

    bare = False

    def traits(self):
        return {k: v for k, v in super().traits().items() if k not in ("session_changes", "vid", "read_check")}

    async def read(self, **kwargs):
        got = await super().read(**kwargs)
        gone = {"vid": None, **({"version": None, "content_hash": None} if self.bare else {})}
        return got.model_copy(update={"rows": [row.model_copy(update=gone) for row in got.rows]})


class Bare(Plain):
    bare = True


async def slice_at(cache, path, offset):
    kind, got = await cache.read(path, "open", offset, SLICE)
    if kind != "data":
        return f"{kind} {got}"
    return {"o": "bytes of the body seen", "n": "BYTES OF ANOTHER BODY"}.get(chr(got[0][0]) if got[0] else "", "nothing")


async def cut(name, storage, path, make, change):
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        await fs.mkdir("/w", authority=ALICE)
        await make(fs)
        first = OpenFileCache(fs, ALICE, RefusalLog())
        await first.read(path, "open", 0, SLICE)
        seen = first._opens["open"]
        await change(fs)
        said = []
        for told in ("nothing", "row", "row and body"):
            log = RefusalLog()
            cache = OpenFileCache(fs, ALICE, log)
            if told != "nothing":
                cache._opens["open"], cache._sharers[seen] = seen, 1
            answer = None
            if told == "row and body" and seen.content_hash is None:
                row = (await fs.read(path, columns=host_components._BODY, authority=ALICE)).rows[0]
                body = row.data if row.data is not None else row.content.encode()
                if hashlib.sha256(body).digest() != hashlib.sha256(OLD.encode()).digest():
                    answer = "error invalid"
            said.append(answer or await slice_at(cache, path, SLICE))
        print(f"| {name} | {seen.version}, {'a hash' if seen.content_hash else 'no hash'} | {' | '.join(said)} |")
    finally:
        await fs.close()


async def plain(fs): await fs.write(path="/w/f", content=OLD, authority=ALICE)
async def over(fs): await fs.write(path="/w/f", content=NEW, authority=ALICE)
async def trashed(fs): await plain(fs); await fs.delete("/w/f", authority=ALICE)
async def trashed_again(fs): await over(fs); await fs.delete("/w/f", authority=ALICE)
async def nothing(fs): ...


async def outage(how):
    fs = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 120_000})
    await fs.mkdir("/w", authority=ALICE)
    await fs.write(path="/w/x.sh", content="echo ran\n", executable=True, authority=ALICE)
    storage = fs._mounts[next(iter(fs._mounts))].storage
    real_read, real_invoke = type(storage).read, host_components.ExecRunner._invoke
    said = []

    async def refused_read(self, **kwargs):
        return Rows[EntryRow](ops=("read",), rows=[], errors=[classified(kind, detail="the probe's own outage")])

    async def invoke(self, *args):
        got = await real_invoke(self, *args)
        said.append(f"{type(got).__name__.removeprefix('_Exec').lower()} {getattr(got, 'status', '')}")
        return got

    type(storage).read, host_components.ExecRunner._invoke = refused_read, invoke
    try:
        for kind in (ErrorKind.backend_unavailable, ErrorKind.timeout, ErrorKind.internal):
            said.clear()
            run = await fs.cli(f"{how}/w/x.sh || echo fell back", authority=ALICE)
            print(f"| {how.strip() or 'its path'} | {kind} | {'; '.join(said)} | {', '.join(str(e.kind) for e in run.errors)} | {'yes' if 'fell back' in run.stdout else 'no'} |")
    finally:
        type(storage).read, host_components.ExecRunner._invoke = real_read, real_invoke
        await fs.close()


async def main() -> None:
    print("| The file, and what happened to it after the first slice | The row the open saw | Told nothing | Told the row | Told the row, and the body's hash where the row had none |")
    print("|---|---|---|---|---|")
    for label, make_storage in (("no session record", Plain), ("no session record, no version, no hash", Bare)):
        await cut(f"{label}: unchanged", make_storage(url=MEMORY), "/w/f", plain, nothing)
        await cut(f"{label}: written over", make_storage(url=MEMORY), "/w/f", plain, over)
    await cut("in the trash: unchanged", DatabaseStorage(url=MEMORY), "/trash/w/f", trashed, nothing)
    await cut("in the trash: its path taken by another deleted file", DatabaseStorage(url=MEMORY), "/trash/w/f", trashed, trashed_again)
    print("\n| A script run by | Its read is refused with | The answer of the call | Facts of the line | The fallback ran |")
    print("|---|---|---|---|---|")
    for how in ("", "bash "):
        await outage(how)


asyncio.run(main())
