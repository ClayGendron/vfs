"""Probe: what mounting either face of the kernel as storage answers today.

Run from the repository root: uv run python agents/<this dir>/probes/kernel_as_storage.py
"""

from __future__ import annotations

import asyncio
import sys
import threading

sys.path.insert(0, ".")

from tests.support.base_doubles import BindableStorage, RecorderFS  # noqa: E402
from vfs import VirtualFileSystem  # noqa: E402
from vfs.authority import Authority  # noqa: E402
from vfs.base import AsyncVirtualFileSystem  # noqa: E402


def outcome(call) -> str:  # noqa: ANN001
    try:
        value = call()
    except Exception as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"
    return f"accepted ({type(value).__name__})"


async def aoutcome(call) -> str:  # noqa: ANN001
    try:
        await call()
    except Exception as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"
    return "accepted"


async def main() -> None:
    sync_arg = VirtualFileSystem()
    try:
        for label, factory in {
            "async": AsyncVirtualFileSystem,
            "subclass": RecorderFS,
            "sync": lambda: sync_arg,
        }.items():
            print(f"init storage={label}:", outcome(lambda: AsyncVirtualFileSystem(storage=factory())))
            root_store = BindableStorage()
            fs = AsyncVirtualFileSystem(storage=root_store)
            root_store.calls.clear()
            print(f"add_mount {label} /n:", await aoutcome(lambda: fs.add_mount(factory(), "/n")),
                  [c[0] for c in root_store.calls], [m.path for m in fs.mounts()])
            if label != "sync":
                print(f"glob after {label}:", await aoutcome(lambda: fs.glob("**/*.md")))
            fresh = AsyncVirtualFileSystem()
            print(f"add_mount {label} no path:", await aoutcome(lambda: fresh.add_mount(factory())))
            before = threading.active_count()
            print(f"VirtualFileSystem(storage={label}):", outcome(lambda: VirtualFileSystem(storage=factory())),
                  "threads", before, "->", threading.active_count())
        session = AsyncVirtualFileSystem().open_session(Authority.system())
        print("add_mount session:", await aoutcome(lambda: AsyncVirtualFileSystem().add_mount(session, "/s")))
    finally:
        sync_arg.close()


asyncio.run(main())
