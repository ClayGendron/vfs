"""What a session's next write meets after a change of a file it made is replayed, under three rules for the stamps.

Run with: uv run python <this file>. In-memory SQLite. The first run's stamps are lost with its process: they are
never left. The second send is answered as kept, and leaves none, all, or only the stamps that hold a vid. The last
rule is made by dropping the null rows that the guard's own `_left` hands to `_leave`. It prints kinds and bodies.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.call_ids import SessionLabel, session_scope
from vfs.result_errors import ErrorKind
from vfs.session_guard import SessionGuard, _Pair

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
OTHER = Authority.of(Principal("ann"))
RULES = ("none", "all", "only those with a vid")


class OnlyVids(SessionGuard):
    """The guard, leaving only the stamps that hold a vid."""

    __slots__ = ()

    def _leave(self, rows):
        super()._leave([row for row in rows if row["vid"] is not None])


async def run(verb: str, rule: str, *, shown_absent: bool = False) -> str:
    fs = AsyncVirtualFileSystem(default_authority=Authority.system())
    session = await fs.session("s", authority=ANN)
    target = {"write": "/new", "copy": "/copied", "move": "/moved", "delete": "/f"}[verb]
    vid = None
    if verb != "write":
        await fs.write(path="/f", content="one\n", authority=ANN)
        vid = (await session.read("/f")).rows[0].vid
    if shown_absent:
        await session.read(target)
    guard = fs._guarded(session._ref, write_guard=True, turn_number=0)
    if rule == "only those with a vid":
        guard.__class__ = OnlyVids

    async def send():
        with session_scope(SessionLabel("ann", "s", None, 0), kernel=fs):
            key = {"request_key": "k" * 8, "authority": ANN}
            if verb == "write":
                return await fs.write(path=target, content="made\n", **key)
            if verb == "delete":
                return await fs.delete(target, if_vid=vid, **key)
            return await getattr(fs, verb)("/f", target, if_vid=vid, **key)

    first = await send()
    if verb == "delete":
        await fs.write(path=target, content="two, by another\n", authority=OTHER)
        await session.read(target)
    second = await send()
    kept = any(error.kind is ErrorKind.replayed for error in second.errors)
    if rule != "none":
        pairs = [_Pair("/f", target)] if verb == "move" else ()
        await guard._left(second, None, moved=pairs)
    # An overwrite, so that what refuses the session is the stamp alone.
    await fs.write(path=target, content="by another, never shown\n", authority=OTHER)
    got = await session.write(path=target, content="the session's own")
    body = (await fs.read(target, authority=ANN)).rows[0].content
    kinds = [error.kind.value for error in got.errors]
    return f"made {first.success}, kept {kept}; the next write succeeds: {got.success} {kinds}; the file: {body!r}"


async def main() -> None:
    for verb, absent in (("write", False), ("write", True), ("copy", False), ("move", False), ("delete", False)):
        print(verb + (", the session was shown that nothing was there" if absent else ""))
        for rule in RULES:
            print(f"   stamps left: {rule}: {await run(verb, rule, shown_absent=absent)}")


asyncio.run(main())
