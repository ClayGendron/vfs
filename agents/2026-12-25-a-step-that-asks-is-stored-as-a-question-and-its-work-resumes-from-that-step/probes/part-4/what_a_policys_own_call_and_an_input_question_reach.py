"""What the telling of `let_through` would hear, what `exec_takes_input` reaches, and what no read of a preview judges.

Run with: uv run python <this file>. SQLite in a temporary file; prints calls, statements and facts, never a time.
`told` stands for `let_through`: it is patched after `_admit`, with and without the rule for a call a policy makes.
"""

import asyncio
import tempfile
from pathlib import Path as OsPath

from tests.support.statements import recorded

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, decisions, policy, tool
from vfs.steps import STEPS, EditStep, Mutation
from vfs.storage.backends.database import DatabaseStorage

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
SYS = Authority.system()


class Stop(BaseException):
    """Stands for the signal of `interrupt`."""


async def main() -> None:
    asks = {"on": False, "log": False}
    holder: list[AsyncVirtualFileSystem] = []

    @policy
    async def keeps_a_log(step: EditStep) -> Decision:
        if asks["log"]:
            await holder[0].write(path="/log", content="asked\n", append=True, authority=SYS)
        if asks["on"]:
            raise Stop
        return Decision.allow()

    @tool
    async def count(text: str) -> str:
        """Count the characters of a text."""
        return str(len(text))

    @tool
    async def later(text: str) -> str:
        """Count the characters of a text again."""
        return str(len(text))

    with tempfile.TemporaryDirectory() as folder:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{OsPath(folder) / 'p.db'}")
        fs = AsyncVirtualFileSystem(storage=storage, policies=[keeps_a_log])
        holder.append(fs)
        fs.add_tool(count)
        await fs.mkdir("/w", authority=ANN)
        await fs.write(path="/w/a", content="one\n", authority=ANN)
        await fs.write(path="/w/big", content="x" * 70_000, authority=ANN)
        await fs.exec("/bin/count", ["--text", "x"], authority=ANN)

        told: list[str] = []
        admitted: list[str] = []
        rule = {"on": False}
        admit = fs._admit

        async def _admit(op, answer, call, **kw):
            admitted.append(op)
            got = await admit(op, answer, call, **kw)
            by_policy = fs in decisions.current_context().consulting
            if got.answer is None and issubclass(STEPS[op], Mutation) and not (rule["on"] and by_policy):
                told.append(op)
            return got

        fs._admit = _admit

        print("== an `edit` whose policy writes a log as the system, and then asks")
        for title, on in (("every step let through is told", False), ("but for those a policy makes", True)):
            rule["on"] = on
            asks.update(on=True, log=True)
            told.clear()
            try:
                await fs.edit("/w/a", "one", "two", authority=ANN)
                came = "answered"
            except Stop:
                came = "the stop came out"
            print(f"  {title}: {came}; told before the stop {told}")
        asks.update(on=False)
        told.clear()
        got = await fs.edit("/w/a", "one", "two", authority=ANN)
        print(f"  the same policy, which allows, with the rule: {got.success}; told {told}")

        asks.update(log=False)
        print("== an `edit` whose text is not there")
        told.clear()
        got = await fs.edit("/w/a", "absent text", "z", authority=ANN)
        text = (await fs.read("/w/a", authority=ANN)).rows[0].content
        print(f"  told {told}; {got.failures[0].kind}; the file holds {text!r}")

        print("== `exec_takes_input`")
        sent = recorded(storage)
        for path in ("/bin/count", "/w/a"):
            sent.clear()
            admitted.clear()
            wants = await fs.exec_takes_input(path, ["--text", "x"], authority=ANN)
            print(f"  {path}: {wants}; statements {len(sent.verbs())}; admitted {admitted}")

        print("== `ls /bin`, with a tool added since the last call, and again")
        fs.add_tool(later)
        for _ in range(2):
            sent.clear()
            admitted.clear()
            before: list[int] = []
            hooked = fs._admit

            async def first(op, answer, call, hooked=hooked, before=before, **kw):
                before.append(len(sent.verbs()))
                return await hooked(op, answer, call, **kw)

            fs._admit = first
            await fs.ls("/bin", authority=ANN)
            fs._admit = hooked
            print(f"  statements before `_admit` {before}; in all {len(sent.verbs())}")

        print("== changes that fail and that no read of a preview judges")
        calls = {
            "edit of 70,000 bytes whose text is not there": fs.edit("/w/big", "absent text", "z", authority=ANN),
            "chmod where nothing is": fs.chmod("/w/none", executable=True, authority=ANN),
            "copy where nothing is": fs.copy("/w/none", "/w/z", authority=ANN),
            "restore where nothing is": fs.restore("/w/none", authority=ANN),
            "mkdir of a folder that stands": fs.mkdir("/w", authority=ANN),
        }
        for name, call in calls.items():
            got = await call
            print(f"  {name}: {'succeeded' if got.success else got.failures[0].kind}")
        await fs.close()


asyncio.run(main())
