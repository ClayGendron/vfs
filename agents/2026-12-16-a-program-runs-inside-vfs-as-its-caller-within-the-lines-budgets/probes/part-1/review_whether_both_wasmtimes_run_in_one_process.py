"""Whether vfs's extension and wasiverse's, each linking its own wasmtime 51, run and trap in one process.

Nothing is installed. The built wasiverse package is put on the path through a scratch directory that holds
one symbolic link to it, and the probe runs in vfs's environment:

    mkdir -p <scratch>/wv && ln -sfn /home/user/wasi-python/.venv/lib/python3.13/site-packages/wasiverse <scratch>/wv/
    cd /home/user/vfs && PYTHONPATH=<scratch>/wv \
      WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 300 uv run --no-sync python <this file>

Written for the review of part 1. It also runs one program over an async provider that answers by vfs verbs
as a named caller, to show the shape parts 3 and 6 build on. It asserts nothing.
"""

from __future__ import annotations

import asyncio

import wasiverse
from wasiverse import Mount, Stat

from vfs import AsyncVirtualFileSystem, Authority, Principal

ANN = Authority.of(Principal("ann"))


class VerbProvider:
    """A read-only async path provider mounted at `at`, whose every call is one vfs verb as `ann`."""

    def __init__(self, fs: AsyncVirtualFileSystem, at: str) -> None:
        self.fs = fs
        self.at = at
        self.calls: list[str] = []

    async def stat(self, path: str) -> Stat:
        self.calls.append(f"stat {path}")
        result = await self.fs.stat(self.at + path, authority=ANN)
        if not result.rows:
            raise FileNotFoundError(path)
        row = result.rows[0]
        return Stat("dir" if row.kind == "directory" else "file", row.size_bytes or 0)

    async def list(self, path: str) -> list[str]:
        self.calls.append(f"list {path}")
        result = await self.fs.ls(self.at + path, authority=ANN)
        return [str(row.path).rsplit("/", 1)[-1] for row in result.rows]

    async def read(self, path: str) -> bytes:
        self.calls.append(f"read {path}")
        result = await self.fs.read(self.at + path, authority=ANN)
        if not result.rows:
            raise FileNotFoundError(path)
        return result.rows[0].content.encode()


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/work/d.csv", content="a,b\n1,2\n3,4\n", parents=True, authority=Authority.system())
    line = await fs.cli("printf 'x\\ny\\n' | wc -l", authority=ANN)
    print(f"vfs line before: exit {line.exit_code} stdout {line.stdout!r}")
    trapped = await wasiverse.run_async(["-c", "while True: pass"], program="python3", fuel=2_000_000_000)
    print(f"wasiverse fuel trap: exit {trapped.exit_code} trapped {trapped.trapped}")
    line = await fs.cli("printf 'x\\ny\\n' | wc -l", authority=ANN)
    print(f"vfs line after the trap: exit {line.exit_code} stdout {line.stdout!r}")
    provider = VerbProvider(fs, "/work")
    code = "import pandas as pd; print(int(pd.read_csv('/work/d.csv')['b'].sum()))"
    done = await wasiverse.run_async(["-c", code], program="python3", mounts=[Mount(provider, "/work")])
    print(f"pandas over vfs verbs: exit {done.exit_code} stdout {done.stdout!r} stderr {done.stderr[-300:]!r}")
    print(f"provider calls: {provider.calls}")
    print(f"wasiverse stats: {wasiverse.stats()}")


asyncio.run(main())
