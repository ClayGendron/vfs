"""Whether a wasiverse word served as one more shipped word of spec 5's catalogue has every face, on one event loop.

Run against wasiverse 0.1.0 from the package index and vfs at spec 5's head, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> PYTHON_IMAGE=<image file> \
      timeout 120 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The probe changes nothing in the tree. It adds a word for each downloaded program to the shipped catalogue, sends
`exec` of such a word to `wasiverse.run_async` on the file system's own loop, and answers the program's file calls
with vfs verbs as the caller. It asserts nothing and prints what it saw.
"""

from __future__ import annotations

import asyncio
import errno
import os
import time
from types import MappingProxyType

import wasiverse
from wasiverse import Mount, Snapshot, Stat

import vfs.base
import vfs.catalogue
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.catalogue import Catalogue, ExecStreams, ShippedWord, shipped_catalogue
from vfs.models.version import measure_text
from vfs.paths import Path
from vfs.results import Run

ANN = Authority.of(Principal("ann"))
# The shell's engine is made first: wasiverse refuses to run once another engine takes its fault handlers.
asyncio.run(AsyncVirtualFileSystem().cli("true", authority=ANN))
PROGRAMS = {word: p.name for p in wasiverse.catalog() if p.downloaded for word in (p.name, *p.aliases)}
IMAGE = Snapshot.load(os.environ["PYTHON_IMAGE"])
SEEN: list[str] = []


def raise_for(result: object, path: str) -> None:
    """Raise the error a program should see for the first refusal of *result*."""
    kinds = [str(error.kind) for error in result.errors]
    if not kinds:
        return
    if "not_found" in kinds[0]:
        raise FileNotFoundError(path)
    if "denied" in kinds[0] or "permission" in kinds[0]:
        raise PermissionError(path)
    raise OSError(errno.EIO, kinds[0])


class Verbs:
    """An async path provider mounted at `/`, whose every call is one vfs verb as `ann`."""

    def __init__(self, fs: AsyncVirtualFileSystem) -> None:
        self.fs = fs

    async def stat(self, path: str) -> Stat:
        SEEN.append(f"stat {path}")
        if path == "/":
            return Stat("dir")
        result = await self.fs.stat(path, authority=ANN)
        raise_for(result, path)
        row = result.rows[0]
        return Stat("dir" if row.kind == "directory" else "file", size=row.size_bytes or 0)

    async def list(self, path: str) -> list[tuple[str, str]]:
        SEEN.append(f"ls {path}")
        result = await self.fs.ls(path, authority=ANN)
        raise_for(result, path)
        return [(str(r.path).rsplit("/", 1)[-1], "dir" if r.kind == "directory" else "file") for r in result.rows]

    async def read(self, path: str) -> bytes:
        SEEN.append(f"read {path}")
        result = await self.fs.read(path, authority=ANN)
        raise_for(result, path)
        row = result.rows[0]
        return row.data if row.content is None else row.content.encode()

    async def write(self, path: str, data: bytes) -> None:
        SEEN.append(f"write {path} {len(data)}")
        raise_for(await self.fs.write(path=path, content=data.decode(), authority=ANN), path)

    async def mkdir(self, path: str) -> None:
        raise_for(await self.fs.mkdir(path, authority=ANN), path)

    async def remove(self, path: str) -> None:
        raise_for(await self.fs.delete(path, authority=ANN), path)

    async def rmdir(self, path: str) -> None:
        raise_for(await self.fs.delete(path, authority=ANN), path)

    async def rename(self, old: str, new: str) -> None:
        raise_for(await self.fs.move(old, new, replace=True, authority=ANN), old)


_shipped = vfs.catalogue._exec_shipped


async def exec_shipped(word: ShippedWord, **kw: object) -> ExecStreams:
    """Spec 5's own answer, but for a word of wasiverse's: the same checks, then one run of the program."""
    program = PROGRAMS.get(word.name)
    if program is None or kw["is_help"] or kw["arguments"] is not None:
        return await _shipped(word, **kw)
    extra = {"local_imports": True, "snapshot": IMAGE} if program == "python" else {}
    done = await wasiverse.run_async(
        word.name,
        list(kw["words"]),
        mounts=[Mount(Verbs(kw["runtime"].fs), "/", writable=True)],
        cwd=str(kw["cwd"]),
        stdin=kw["stdin"],
        **extra,
    )
    run = Run(ops=("exec",), stdout=done.stdout.decode(), stderr=done.stderr.decode(), exit_code=done.exit_code)
    return vfs.catalogue._streams_of(run)


def with_programs() -> Catalogue:
    """The shipped catalogue with one more shipped word for each word of a downloaded program."""
    base = shipped_catalogue()
    entries = dict(base.entries)
    for name in PROGRAMS:
        if name not in entries:
            text = wasiverse.manual(name)
            entries[name] = ShippedWord(name, Path(f"/bin/{name}"), text, measure_text(text).content_hash)
    names = tuple(sorted(entries))
    return Catalogue(MappingProxyType(entries), names, tuple(entries[n].face for n in names))


async def main() -> None:
    vfs.catalogue._exec_shipped = exec_shipped
    fs = AsyncVirtualFileSystem()
    fs._catalogue = with_programs()
    system = Authority.system()
    files = {
        "/work/report.py": "import pandas as pd\nfrom helpers import clean\n"
        'print(clean(pd.read_csv("sales.csv")).groupby("region")["total"].sum())\n',
        "/work/helpers.py": "def clean(d):\n    return d.dropna()\n",
        "/work/sales.csv": "region,total\neast,1200\nwest,950\nnorth,\n",
        "/work/s.mjs": 'import {n} from "./m.mjs"; console.log(n + 1);\n',
        "/work/m.mjs": "export const n = 41;\n",
    }
    for path, content in files.items():
        raise_for(await fs.write(path=path, content=content, parents=True, authority=system), path)
    listed = await fs.ls("/bin", authority=ANN)
    print(f"entries in /bin: {len(listed.rows)}, of them wasiverse's: {len(PROGRAMS)}")
    for line in (
        "ls /bin | grep -c .",
        "cat /bin/jq | head -3",
        "jq --help | head -1",
        "which jq python3 node",
        "echo '{\"a\": 41}' | jq '.a + 1'",
        "cd /work && python3 report.py",
        "cd /work && node s.mjs",
        "cd /work && awk -F, 'NR>1 {t += $2} END {print t}' sales.csv > total.txt && cat total.txt",
        'cd /work && python3 -c \'open("out.txt","w").write("hi\\n")\' && cat out.txt',
        'cd /work && python3 -c \'open("/bin/jq","w").write("x")\' 2>&1 | tail -1',
    ):
        SEEN.clear()
        run = await fs.cli(line, authority=ANN)
        print(f"$ {line}\n{run.stdout}{run.stderr}[exit {run.exit_code}; {len(SEEN)} file calls]")
    found = await fs.search("group a table of numbers by a column with a program", authority=ANN)
    print("search:", [str(r.path) for r in found.rows][:5], [str(e.kind) for e in found.errors])
    gaps, stop = [], False

    async def tick() -> None:
        last = time.perf_counter()
        while not stop:
            await asyncio.sleep(0.002)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    ticker = asyncio.create_task(tick())
    runs = [fs.exec("/bin/python3", ["report.py"], cwd="/work", authority=ANN) for _ in range(8)]
    started = time.perf_counter()
    codes = [run.exit_code for run in await asyncio.gather(*runs)]
    wall = time.perf_counter() - started
    stop = True
    await ticker
    print(f"8 at once: exits {codes}, {wall:.1f} s, longest gap of the file system's loop {max(gaps) * 1000:.0f} ms")
    denied = await AsyncVirtualFileSystem().exec("/bin/jq", ["."], authority=ANN)
    print("a file system whose process does not serve jq:", denied.exit_code, [str(e.kind) for e in denied.errors])


asyncio.run(main())
