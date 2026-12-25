"""What a session's next write meets after a delete is replayed, with the stamps of the replay left and not left.

Run with: uv run python <this file>. In-memory SQLite. The delete is sent past the guard with the vid it was stored
with, as `send` would, and the guard's own `_left` leaves the stamps. It prints kinds and bodies, never a time.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.call_ids import SessionLabel, session_scope
from vfs.result_errors import ErrorKind
from vfs.session_guard import _Pair

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
OTHER = Authority.of(Principal("ann"))
SYS = Authority.system()


async def run(verb: str, *, leaves: bool) -> str:
    fs = AsyncVirtualFileSystem(default_authority=SYS)
    await fs.write(path="/f", content="one\n", authority=ANN)
    session = await fs.session("s", authority=ANN)
    vid = (await session.read("/f")).rows[0].vid
    guard = fs._guarded(session._ref, write_guard=True, turn_number=0)
    label = SessionLabel("ann", "s", None, 0)

    async def send(*, stamps: bool) -> tuple[bool, bool]:
        with session_scope(label, kernel=fs):
            if verb == "delete":
                result = await fs.delete("/f", if_vid=vid, request_key="k" * 8, authority=ANN)
            else:
                result = await fs.move("/f", "/g", if_vid=vid, request_key="k" * 8, authority=ANN)
        replayed = any(error.kind is ErrorKind.replayed for error in result.errors)
        if stamps:
            pairs = [_Pair("/f", "/g")] if verb == "move" else ()
            await guard._left(result, None, {"/f": vid} if verb == "delete" else {}, moved=pairs)
        return result.success, replayed

    first = await send(stamps=True)
    await fs.write(path="/f", content="two, by another\n", authority=OTHER)
    await session.read("/f")
    second = await send(stamps=leaves)
    await fs.write(path="/f", content="three, never shown\n", authority=OTHER)
    got = await session.write(path="/f", content="the session's own")
    kinds = [error.kind.value for error in got.errors]
    body = (await fs.read("/f", authority=ANN)).rows[0].content
    return f"first (made, replayed) {first}; second {second}; the next write succeeds: {got.success} {kinds}; the file: {body!r}"


async def lost() -> str:
    """The first run's stamps never reached the store: the session holds the vid from before the delete."""
    fs = AsyncVirtualFileSystem(default_authority=SYS)
    await fs.write(path="/f", content="one\n", authority=ANN)
    session = await fs.session("s", authority=ANN)
    vid = (await session.read("/f")).rows[0].vid
    await fs.delete("/f", if_vid=vid, authority=ANN)
    before = await session.write(path="/f", content="again")
    await session.read("/f")
    after = await session.write(path="/f", content="again")
    return f"{[e.kind.value for e in before.errors]}, and after one read of the path the write succeeds: {after.success}"


async def main() -> None:
    for verb in ("delete", "move"):
        for leaves in (True, False):
            print(f"{verb}, the replay leaves its stamps: {leaves}")
            print("  ", await run(verb, leaves=leaves))
    print("a delete whose stamps were lost, then a write by the session")
    print("  ", await lost())


asyncio.run(main())
