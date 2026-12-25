"""What `_admit` holds of a call made through a session, and what the session's guard does when it is handed that call again.

Run with: uv run python <this file>. In-memory SQLite; it prints arguments, answers and counts, never a time.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, policy, Decision
from vfs.call_ids import current_session, session_scope, SessionLabel
from vfs.models import Entry
from vfs.steps import Step
from vfs.kernel_store.sessions import life_of

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
CAT = Authority.of(Principal("ann"))
SYS = Authority.system()


@policy
async def looks(step: Step) -> Decision:
    return Decision.allow()


def why(error: Exception) -> str:
    return f"{type(error).__name__}: {error}".replace("SessionGuard.", "")


async def main() -> None:
    fs = AsyncVirtualFileSystem(policies=[looks], default_authority=SYS)
    held: list[tuple[str, dict]] = []
    real = fs._admit

    async def admit(op, answer, call, **kw):
        held.append((op, dict(call)))
        return await real(op, answer, call, **kw)

    await fs.mkdir("/w", authority=ANN)
    for name in "abcdefgh":
        await fs.write(path=f"/w/{name}", content="one\n", authority=ANN)
    await fs.write(path="/w/run.sh", content="echo hi\n", executable=True, authority=ANN)
    session = await fs.session("s", authority=ANN)
    await session.start_turn("m1")
    await session.read(paths=[f"/w/{name}" for name in "abcdefgh"])
    fs._admit = admit
    calls = {
        "edit of one": lambda: session.edit("/w/a", "one", "two"),
        "edit of several": lambda: session.edit(paths=["/w/b", "/w/c"], old="one", new="two"),
        "write of one": lambda: session.write(path="/w/d", content="x"),
        "write of several": lambda: session.write([Entry(path="/w/e", content="x")]),
        "delete of several": lambda: session.delete(paths=["/w/f"]),
        "move of several": lambda: session.move(moves=[("/w/g", "/w/g2")]),
        "restore": lambda: session.restore("/w/f"),
        "mkdir": lambda: session.mkdir("/w/new"),
        "read": lambda: session.read("/w/a"),
        "tree": lambda: session.tree("/w"),
        "exec": lambda: session.exec("/w/run.sh"),
    }
    print("== what _admit holds beside the arguments given, and the same call on a guard made anew")
    for title, call in calls.items():
        held.clear()
        await call()
        op, kept = held[0]
        vids = {k: type(v).__name__ for k, v in kept.items() if k.startswith("if_") and v}
        guard = fs._guarded(session._ref, write_guard=True, turn_number=1)
        kept = {k: v for k, v in kept.items()}
        try:
            coroutine = getattr(guard, op)(**kept)
            with session_scope(SessionLabel("ann", "s", "m1", 1), kernel=fs):
                await coroutine
            answer = "is taken"
        except (TypeError, AttributeError) as error:
            answer = why(error)
        print(f"  {title}: {vids or 'no vid'}; {answer}")

    print("== a session that read the file again before the answer came")
    await fs.write(path="/w/h", content="three\n", authority=CAT)
    held.clear()
    refused = await session.write(path="/w/h", content="mine")
    print("  the guard's own words where the vid it filled is old:", refused.errors[0].kind.value)
    stopped = next(k for op, k in held if op == "write")
    await session.read("/w/h")
    for guarded in (True, False):
        held.clear()
        guard = fs._guarded(session._ref, write_guard=guarded, turn_number=1)
        with session_scope(SessionLabel("ann", "s", "m1", 1), kernel=fs):
            got = await guard.write(path="/w/h", content="mine", if_vid=stopped["if_vid"], authority=ANN)
        print(f"  the stored call on a guard with write_guard={guarded}: {got.errors[0].kind.value};"
              f" {sum(op == 'write' for op, _ in held)} call reached _admit")

    print("== a session removed, and another made under its name")
    store = fs._kernel_store
    old = await store.query(lambda t: life_of(store, t, ("ann", "s")))
    await fs.remove_session("ann", "s", authority=SYS)
    again = await fs.session("s", authority=ANN)
    await again.start_turn("m1")
    new = await store.query(lambda t: life_of(store, t, ("ann", "s")))
    filed = []
    filing = fs._filing

    async def spy(mount, label):
        found = await filing(mount, label)
        filed.append(getattr(found, "life", found))
        return found
    fs._filing = spy
    got = await session.write(path="/w/late", content="x")
    print("  a change through the old handle succeeds:", got.success, "; the lives differ:", old != new,
          "; it is filed under the new one:", filed == [new])


asyncio.run(main())
