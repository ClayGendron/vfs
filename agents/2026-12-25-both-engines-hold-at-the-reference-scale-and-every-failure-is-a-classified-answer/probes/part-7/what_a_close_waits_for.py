"""What `close()` does with a late call that is still ending, and what a caller's own cancel leaves. States only.

Run from the repository root, on a copy of `src/` that carries the trial patch of this directory:
    PYTHONPATH=<copy>/src timeout 200 uv run python <this file>
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

sys.path.insert(0, os.getcwd())

from tests.support.base_doubles import BindableStorage  # noqa: E402
from vfs import AsyncVirtualFileSystem  # noqa: E402


class Unwinding(BindableStorage):
    """A mount whose `stat` never answers and whose cancelled call ends only when `ended` is set."""

    def __init__(self, fault: bool = False) -> None:
        super().__init__()
        self.ended, self.events, self.fault = asyncio.Event(), [], fault

    async def stat(self, **_kw: Any) -> Any:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.events.append("cancelled")
            while not self.ended.is_set():
                try:
                    await self.ended.wait()
                except asyncio.CancelledError:
                    self.events.append("cancelled again")
            self.events.append("unwound")
            if self.fault:
                raise RuntimeError("the driver broke") from None
            raise

    async def close(self) -> None:
        self.events.append("closed")


async def made(dead: Unwinding, **options: Any) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(storage=BindableStorage(), close_timeout=2.0, **options)
    await fs.add_mount(dead, "/dead")
    return fs


async def main() -> None:
    print("# What a close waits for, on the trial\n")
    loop = asyncio.get_running_loop()
    faults: list[str] = []
    loop.set_exception_handler(lambda _loop, context: faults.append(f"{context['message']}: {context['exception']!r}"))
    for name, after in (("ends during the close", 0.2), ("never ends", None)):
        dead = Unwinding(fault=after is not None)
        fs = await made(dead, mount_timeout=0.3)
        shown = await fs.ls("/")
        dead.events.append(f"answered with {[e.kind.value for e in shown.errors]}")
        if after is not None:
            loop.call_later(after, dead.ended.set)
        try:
            await fs.close()
            ended = "returned"
        except Exception as error:  # noqa: BLE001 - the probe prints it
            ended = type(error).__name__
        print(f"- a late call that {name}: {dead.events}, close {ended}, faults told to the loop={faults}")
        faults.clear()
        dead.ended.set()
        await asyncio.sleep(0.05)
    dead = Unwinding()
    fs = await made(dead, mount_timeout=60.0)
    call = asyncio.create_task(fs.ls("/"))
    await asyncio.sleep(0.5)
    call.cancel("why")
    await asyncio.sleep(0.1)
    dead.events.append(f"caller done={call.done()}")
    dead.ended.set()
    try:
        await call
    except asyncio.CancelledError as error:
        dead.events.append(f"caller raised {error.args}")
    print(f"- a caller cancelled before the timeout: {dead.events}, marks={len(fs._late.marks)}, kept={len(fs._late.tasks)}")
    await fs.close()


asyncio.run(main())
