"""What `_admit` holds of a public call, what a policy's own BaseException does, and how a keyed resend meets a policy.

Run with: uv run python <this file>. In-memory SQLite; prints names and kinds, never a time.
"""

import asyncio
import inspect

from vfs import AsyncVirtualFileSystem, Authority, Principal, policy
from vfs.decisions import Decision
from vfs.steps import STEPS, Step

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))


class Stop(BaseException):
    pass


async def main() -> None:
    seen: dict[str, frozenset[str]] = {}
    mode = {"say": "allow"}
    asked: list[str] = []

    @policy
    async def watch(step: Step) -> Decision:
        asked.append(type(step).__name__)
        if mode["say"] == "stop":
            raise Stop
        return Decision.deny("no") if mode["say"] == "deny" else Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[watch], default_authority=Authority.system())
    real = fs._admit

    async def spy(op, answer, call, **kw):
        seen[op] = frozenset(call)
        return await real(op, answer, call, **kw)

    fs._admit = spy
    a = ANN
    calls = {
        "mkdir": lambda: fs.mkdir("/w", authority=a),
        "write": lambda: fs.write(path="/w/a.txt", content="one two", authority=a),
        "edit": lambda: fs.edit("/w/a.txt", "one", "1", authority=a),
        "read": lambda: fs.read("/w/a.txt", authority=a),
        "stat": lambda: fs.stat("/w/a.txt", authority=a),
        "ls": lambda: fs.ls("/w", authority=a),
        "tree": lambda: fs.tree("/w", authority=a),
        "glob": lambda: fs.glob("**/*.txt", authority=a),
        "grep": lambda: fs.grep("two", authority=a),
        "search": lambda: fs.search("two", authority=a),
        "versions": lambda: fs.versions("/w/a.txt", authority=a),
        "chmod": lambda: fs.chmod("/w/a.txt", executable=True, authority=a),
        "copy": lambda: fs.copy("/w/a.txt", "/w/b.txt", authority=a),
        "move": lambda: fs.move("/w/b.txt", "/w/c.txt", authority=a),
        "delete": lambda: fs.delete("/w/c.txt", authority=a),
        "grant": lambda: fs.grant("/w", "bob", "read", authority=a),
        "revoke": lambda: fs.revoke("/w", "bob", authority=a),
        "exec": lambda: fs.exec("/bin/true", authority=a),
    }
    print("== arguments of the public verb that the mapping handed to _admit does not hold")
    for op, call in calls.items():
        try:
            got = await call()
            told = "ok" if got.success else got.failures[0].kind
        except Exception as error:
            told = f"raised {type(error).__name__}: {error}"
        names = set(inspect.signature(getattr(AsyncVirtualFileSystem, op)).parameters) - {"self"}
        held = seen.get(op)
        print(f"{op}: {told}; not held: {'never admitted' if held is None else sorted(names - held)}")
    print("steps without a call above:", sorted(set(STEPS) - set(calls)))

    print("== a policy that raises a BaseException of its own")
    mode["say"] = "stop"
    try:
        got = await fs.write(path="/w/d.txt", content="x", authority=a)
        print("answered", got.success, [e.kind for e in got.errors])
    except BaseException as error:
        print("propagated", type(error).__name__)
    mode["say"] = "allow"
    print("file made:", (await fs.stat("/w/d.txt", authority=a)).success)

    print("== a keyed call made again once the policy denies")
    first = await fs.write(path="/w/k.txt", content="k", request_key="k1", authority=a)
    mode["say"] = "deny"
    asked.clear()
    again = await fs.write(path="/w/k.txt", content="k", request_key="k1", authority=a)
    print("first", first.success, "again", again.success, "policies asked", len(asked))
    await fs.close()


asyncio.run(main())
