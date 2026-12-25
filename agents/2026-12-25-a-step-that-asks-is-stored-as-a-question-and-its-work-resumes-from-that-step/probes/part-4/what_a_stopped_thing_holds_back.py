"""What still runs beneath a thing that has stopped, with the check of `stopped` made first, and made first and last.

Run with: uv run python <this file>. SQLite in a temporary file; prints statements, admissions and states, never a time.
The seam is a stand-in patched over the tree: `stopped`, `let_through` and `refusal` as decisions 6 and 12 state them.
"""

import asyncio
import sqlite3
import tempfile
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path as OsPath

from mcp.server.lowlevel import Server
from tests.support.statements import recorded

from mcp import Client, types
from vfs import AsyncVirtualFileSystem, Authority, Decision, Edge, Principal, base, policy, tool
from vfs.mcp_servers import owner as owner_module
from vfs.results import ErrorKind, classified, refused
from vfs.results.execution import run_of
from vfs.steps import MkedgeStep, Mutation, WriteStep
from vfs.storage.backends.database import DatabaseStorage

ANN = Authority.on_behalf_of({Principal("ann")}, actor=Principal("bot", kind="service"))
SYS = Authority.system()
WAITS = classified(ErrorKind.unavailable, detail="stands for: waits for an answer")


class Stop(BaseException):
    """Stands for the signal of `interrupt`."""


class Thing:
    def __init__(self) -> None:
        self.stopped = False
        self.changes: list[str] = []


THING: ContextVar[Thing | None] = ContextVar("thing", default=None)
LAST = {"look": True, "second_refusal": True}


def patch(
    fs: AsyncVirtualFileSystem, admissions: list[str], preview_waits: list[tuple[asyncio.Event, asyncio.Event]]
) -> None:
    admit, core, cli, walk, closed = fs._admit, fs._exec_core, fs._run_cli_call, fs._walk, fs._closed_run
    edges = fs._route_edge_batch

    async def _admit(op, answer, call, **kw):
        thing = THING.get()
        if thing is not None and thing.stopped:
            return base._Admitted(answer=refused(op, WAITS, answer=answer))
        admissions.append(op)
        try:
            got = await admit(op, answer, call, **kw)
        except Stop:
            assert thing is not None
            if thing.changes:
                return base._Admitted(
                    answer=refused(op, classified(ErrorKind.policy_denied, detail="it changed a file"), answer=answer)
                )
            for reached, go in preview_waits:
                reached.set()
                await go.wait()
            if thing.changes and LAST["second_refusal"]:
                return base._Admitted(
                    answer=refused(op, classified(ErrorKind.policy_denied, detail="it changed a file"), answer=answer)
                )
            thing.stopped = True
            return base._Admitted(answer=refused(op, WAITS, answer=answer))
        if thing is not None:
            if thing.stopped and LAST["look"]:
                return base._Admitted(answer=refused(op, WAITS, answer=answer))
            if got.answer is None and issubclass(base.STEPS[op], Mutation):
                thing.changes.append(op)
        return got

    def _stopped_run():
        thing = THING.get()
        return run_of(refused("exec", WAITS)) if thing is not None and thing.stopped else None

    async def _exec_core(path, *a, **kw):
        if (run := _stopped_run()) is not None:
            return base.ExecStreams((), run)
        return await core(path, *a, **kw)

    async def _run_cli_call(line, **kw):
        if _stopped_run() is not None:
            return base.refused_line(WAITS)
        return await cli(line, **kw)

    async def _walk(*a, **kw):
        if _stopped_run() is not None:
            return refused("traverse", WAITS, answer=base.Graph)
        return await walk(*a, **kw)

    async def _route_edge_batch(op, *a, **kw):
        if _stopped_run() is not None:
            return refused(op, WAITS)
        return await edges(op, *a, **kw)

    def _closed_run():
        return closed() or (_stopped_run() if LAST["look"] else None)

    fs._route_edge_batch = _route_edge_batch
    fs._admit, fs._exec_core, fs._run_cli_call, fs._walk, fs._closed_run = (
        _admit,
        _exec_core,
        _run_cli_call,
        _walk,
        _closed_run,
    )


async def on_list_tools(_ctx, _params):
    return types.ListToolsResult(tools=[types.Tool(name="pic", input_schema={"type": "object"})])


async def on_call_tool(_ctx, _params):
    return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])


SERVER = Server("s", on_list_tools=on_list_tools, on_call_tool=on_call_tool)


@asynccontextmanager
async def opened(_target, *, frame_bytes):
    async with Client(SERVER, cache=None, input_required_max_rounds=0) as client:
        yield client


async def main() -> None:
    asked = asyncio.Event()
    entered = asyncio.Event()
    ran: list[str] = []
    mode = {"on": False, "deny": False}
    owner_module.open_mcp_client = opened

    @policy
    async def no_edges(_step: MkedgeStep) -> Decision:
        return Decision.deny("no") if mode["deny"] else Decision.allow()

    @policy
    async def ask(step: WriteStep) -> Decision:
        if mode["on"] and step.touches("/w/asks"):
            await entered.wait()
            raise Stop
        if mode["on"] and step.touches("/w/waits"):
            entered.set()
            await asked.wait()
        return Decision.allow()

    @tool
    async def count(text: str) -> str:
        """Count the characters of a text."""
        ran.append("count")
        return str(len(text))

    @tool
    def plain(text: str) -> str:
        """Count the characters of a text in a thread."""
        ran.append("plain")
        return str(len(text))

    with tempfile.TemporaryDirectory() as folder:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{OsPath(folder) / 'p.db'}")
        fs = AsyncVirtualFileSystem(storage=storage, policies=[ask, no_edges])
        fs.add_tool(count)
        fs.add_tool(plain)
        await fs.mkdir("/w", authority=ANN)
        for name in ("a", "b"):
            await fs.write(path=f"/w/{name}", content=name, authority=ANN)
        await fs.write(path="/w/run.sh", content="echo hi\n", authority=ANN)
        await fs.chmod("/w/run.sh", executable=True, authority=ANN)
        await fs.exec("/bin/count", ["--text", "x"], authority=ANN)
        ran.clear()
        sent = recorded(storage)
        edge = Edge(source="/w/a", target="/w/b", edge_type="cites")
        await fs.add_mcp("s", "https://s.example/mcp")
        await fs.grant("/mcp/s/tools", "ann", "contribute", authority=SYS)

        def anchors() -> int:
            with sqlite3.connect(OsPath(folder) / "p.db") as db:
                named = [t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
                held = [
                    t
                    for t in named
                    if {"path", "kind", "entry_id"} <= {c[1] for c in db.execute(f"PRAGMA table_info({t})")}
                ]
                return sum(db.execute(f"SELECT count(*) FROM {t} WHERE path LIKE '%/pic'").fetchone()[0] for t in held)

        at_tool = Edge(source="/mcp/s/tools/pic", target="/w/b", edge_type="cites")
        calls = {
            "read": lambda: fs.read("/w/a", authority=ANN),
            "stat": lambda: fs.stat("/w/a", authority=ANN),
            "stat of a tool": lambda: fs.stat("/bin/count", authority=ANN),
            "versions": lambda: fs.versions("/w/a", authority=ANN),
            "ls": lambda: fs.ls("/w", authority=ANN),
            "ls of /bin": lambda: fs.ls("/bin", authority=ANN),
            "tree": lambda: fs.tree("/w", authority=ANN),
            "glob": lambda: fs.glob("/w/*", authority=ANN),
            "grep": lambda: fs.grep("a", authority=ANN),
            "search": lambda: fs.search("a", authority=ANN),
            "traverse": lambda: fs.traverse("outbound", "/w/a", authority=ANN),
            "write": lambda: fs.write(path="/w/c", content="c", authority=ANN),
            "edit": lambda: fs.edit("/w/a", "a", "b", authority=ANN),
            "delete": lambda: fs.delete("/w/a", authority=ANN),
            "restore": lambda: fs.restore("/w/c", authority=ANN),
            "restore to": lambda: fs.restore("/trash/w/c", to="/w/d", authority=ANN),
            "destroy": lambda: fs.destroy("/trash/w/c", authority=ANN),
            "mkdir": lambda: fs.mkdir("/w/d", authority=ANN),
            "mkedge": lambda: fs.mkedge([edge], authority=ANN),
            "rmedge": lambda: fs.rmedge(source="/w/a", target="/w/b", edge_type="cites", authority=ANN),
            "mkedge at a tool": lambda: fs.mkedge([at_tool], authority=ANN),
            "rmedge at a tool": lambda: fs.rmedge([at_tool], authority=ANN),
            "move": lambda: fs.move("/w/a", "/w/z", authority=ANN),
            "copy": lambda: fs.copy("/w/a", "/w/z", authority=ANN),
            "chmod": lambda: fs.chmod("/w/a", executable=True, authority=ANN),
            "grant": lambda: fs.grant("/w", "bob", "read", authority=ANN),
            "revoke": lambda: fs.revoke("/w", "bob", authority=ANN),
            "grants": lambda: fs.grants("/w", authority=ANN),
            "set_posture": lambda: fs.set_posture("/w", "read", authority=ANN),
            "add_member": lambda: fs.add_member("group:g", "bob", authority=ANN),
            "remove_member": lambda: fs.remove_member("group:g", "bob", authority=ANN),
            "traverse from a connected tool": lambda: fs.traverse("outbound", "/mcp/s/tools/pic", authority=ANN),
            "exec of a connected tool": lambda: fs.exec("/mcp/s/tools/pic", authority=ANN),
            "exec of a tool": lambda: fs.exec("/bin/count", ["--text", "x"], authority=ANN),
            "exec of a script": lambda: fs.exec("/w/run.sh", authority=ANN),
            "exec of a shipped word": lambda: fs.exec("/bin/true", authority=ANN),
            "cli of a builtin": lambda: fs.cli("echo hi", authority=ANN),
        }
        print("== today: an edge at a connected server's tool, which a policy denies")
        mode["deny"] = True
        before = anchors()
        got = await fs.mkedge([at_tool], authority=ANN)
        print(f"  {got.failures[0].kind}; rows of the tool's anchor before {before}, after {anchors()}")
        mode["deny"] = False
        admissions: list[str] = []

        waits: list[tuple[asyncio.Event, asyncio.Event]] = []
        patch(fs, admissions, waits)
        kept = fs._exec_core, fs._run_cli_call, fs._walk, fs._route_edge_batch

        async def every(title: str) -> None:
            print(f"== {title}")
            clean = 0
            for name, call in calls.items():
                sent.clear()
                admissions.clear()
                ran.clear()
                THING.set(thing := Thing())
                thing.stopped = True
                try:
                    got = await call()
                    told = "succeeded" if got.success else str(got.failures[0].kind)
                except TypeError as error:
                    told = f"TypeError {error}"
                statements = len(sent.verbs())
                THING.set(None)
                if statements or ran or admissions or told != "vfs.unavailable":
                    print(f"  {name}: {told}; statements {statements}; bodies run {ran}; admitted {admissions}")
                else:
                    clean += 1
            print(f"  clean: {clean} of {len(calls)}")

        del (
            fs.__dict__["_exec_core"],
            fs.__dict__["_run_cli_call"],
            fs.__dict__["_walk"],
            fs.__dict__["_route_edge_batch"],
        )
        await every("a stopped thing, the check in `_admit` alone")
        fs._exec_core = kept[0]
        await every("the check in `_admit` and `_exec_core`, as first written")
        fs._run_cli_call, fs._walk, fs._route_edge_batch = kept[1:]
        await every("the check in `cli`, in the walk and in the batch of edges too")

        async def race(title: str, look: bool, *others) -> None:
            LAST["look"] = look
            asked.clear()
            entered.clear()
            mode["on"] = True
            ran.clear()
            THING.set(thing := Thing())
            first = asyncio.create_task(fs.write(path="/w/asks", content="1", authority=ANN))
            second = asyncio.create_task(fs.write(path="/w/waits", content="2", authority=ANN))
            await first
            asked.set()
            got = await second
            mode["on"] = False
            THING.set(None)
            there = (await fs.stat("/w/waits", authority=ANN)).success
            print(
                f"  {title}: the thing stopped {thing.stopped}; the waiting write answered {'success' if got.success else got.failures[0].kind}; its file is there {there}"
            )
            await fs.delete("/w/waits", authority=ANN)

        print("== two writes at once beneath one thing; the second waits in its policy while the first stops")
        await race("the check made first only", False)
        await race("the check made first and last", True)

        async def body(title: str, name: str, look: bool) -> None:
            LAST["look"] = look
            ran.clear()
            THING.set(thing := Thing())
            hold = fs._tool_places
            real = fs._bin_entry

            async def slow(*a, **kw):
                found = await real(*a, **kw)
                thing.stopped = True
                return found

            fs._bin_entry = slow
            got = await fs.exec(f"/bin/{name}", ["--text", "x"], authority=ANN)
            fs._bin_entry = real
            assert hold is fs._tool_places
            THING.set(None)
            print(f"  {name}, {title}: bodies run {ran}; {'success' if got.success else got.failures[0].kind}")

        print("== a tool no policy is typed for, whose entry is being read when the thing stops")
        for name in ("count", "plain"):
            await body("the check made first only", name, False)
            await body("the check made just before the body too", name, True)

        async def meanwhile(title: str, second: bool) -> None:
            LAST["look"], LAST["second_refusal"] = True, second
            entered.set()
            mode["on"] = True
            reached, go = asyncio.Event(), asyncio.Event()
            waits.append((reached, go))
            THING.set(thing := Thing())
            first = asyncio.create_task(fs.write(path="/w/asks", content="1", authority=ANN))
            await reached.wait()
            changed = await fs.write(path="/w/other", content="3", authority=ANN)
            go.set()
            got = await first
            waits.clear()
            mode["on"] = False
            THING.set(None)
            print(
                f"  {title}: the other write {changed.success}; the thing stopped {thing.stopped}; the asking write answered {got.failures[0].kind}"
            )
            await fs.delete("/w/other", authority=ANN)

        print("== a change made beside the one that asks, while its preview is read")
        await meanwhile("refusal() read once", False)
        await meanwhile("refusal() read a second time", True)
        await fs.close()


asyncio.run(main())
