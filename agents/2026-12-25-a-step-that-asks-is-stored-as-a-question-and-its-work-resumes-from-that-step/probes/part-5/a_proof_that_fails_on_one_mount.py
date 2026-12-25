"""What a policy is shown of a write over two mounts when the proof of rights on one mount fails.

Run with: uv run python <this file>. In-memory SQLite. One failure passes (the mount is away as the rights are proved)
and one is a refusal for good (the caller's right there was taken away, then given back). Prints paths, kinds, vids and
whether two steps have one digest, never a time.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal, policy
from vfs.decisions import Decision
from vfs.steps import Mutation
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.protocol import TransportError
from vfs.storage.request_keys import digest

ANN = Authority.of(Principal("ann"))
SYS = Authority.system()


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), default_authority=SYS)
    other = InMemoryStorage()
    await fs.add_mount(other, "/other")
    await fs.write(entries=[Entry(path="/a.md", content="0\n"), Entry(path="/other/b.md", content="0\n")])
    shown = []

    @policy
    async def refuses(step: Mutation) -> Decision:
        shown.append([str(p) for p in step.reach])
        return Decision.deny("not now")

    fs.add_policy(refuses)
    batch = [Entry(path="/a.md", content="+\n"), Entry(path="/other/b.md", content="+\n")]

    async def send(title: str) -> tuple[str, str | None]:
        shown.clear()
        got = await fs.write(entries=batch, authority=ANN)
        vid = (await fs.stat("/a.md", authority=SYS)).one().vid
        print(f"== {title}")
        print("  shown to the policy:", shown)
        for e in got.errors:
            print("  ", str(e.kind), "|", e.path, "| retryable", e.retryable, "|", str(e.retry_class))
        return digest([shown[0] if shown else None]), vid

    first, vid_1 = await send("both mounts answer")

    real = other.admits

    async def away(*a, **kw):
        raise TransportError("gone")

    other.admits = away
    await send("the transport of /other fails while the rights are proved")
    other.admits = real

    await fs.set_posture("/other", "read", authority=SYS)
    await fs.write(path="/a.md", content="changed\n", authority=SYS)
    second, vid_2 = await send("ann may only read /other, and /a.md was changed by somebody else")
    await fs.set_posture("/other", "read_write", authority=SYS)
    third, vid_3 = await send("ann may write to /other again")
    print("== the three steps")
    print("  the second shows the first's paths:", second == first, "; the third does:", third == first)
    print("  /a.md at the third has the vid of the first:", vid_3 == vid_1, "; of the second:", vid_3 == vid_2)
    await fs.close()


asyncio.run(main())
