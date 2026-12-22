"""Programs call vfs verbs through wasiverse's tools, each run inside a real `exec` over a sketch of the door.

Asks: which programs can call a tool, and what one without the door does when it is handed tools; what the program
gets for an answer and for a refusal; whose rows, policy steps and session a call leaves; what a session's guard and
a rewind make of a change; and whether two callers' runs at once each reach their own files.

Run from the repository root, with a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> PYTHON_IMAGE=<image file> \
      timeout 120 uv run --no-sync --with wasiverse==0.1.0 python <this file>

`Door` is a throwaway sketch: eight coroutine methods, each made a tool by `wasiverse.tools.tool` from its hints and
its docstring. The probe counts and prints, and asserts nothing.
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from types import MappingProxyType
from typing import Any, Literal

import wasiverse
from sqlalchemy import select
from wasiverse import Errno, Mount, Snapshot, Stat
from wasiverse.tools import stubs, tool

import vfs.base
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.catalogue import Catalogue, ShippedWord, shipped_catalogue
from vfs.models.version import measure_text
from vfs.paths import Path
from vfs import Decision, Step, policy
from vfs.results import Run
from vfs.results.execution import ExecStreams
from vfs.shell.invocation import absolute

SYSTEM, ANN, BOB = Authority.system(), Authority.of(Principal("ann")), Authority.of(Principal("bob"))
WORDS = {"python3": "python", "node": "js", "bun": "js", "perl": "perl", "jq": "jq"}
IMAGE = Snapshot.load(os.environ["PYTHON_IMAGE"])
SHELL = vfs.base.run_script_streams
NOTES: dict[str, Any] = {}


class Door:
    """The verbs one run may call, as the run's caller."""

    def __init__(self, router: Any, who: Authority, cwd: str) -> None:
        self.router, self.who, self.cwd, self.calls = router, who, cwd, []

    def _at(self, path: str) -> str:
        return absolute(self.cwd, path)

    async def _ask(self, verb: str, **kw: Any) -> dict[str, Any]:
        self.calls.append((verb, threading.current_thread().name))
        answer = await getattr(self.router, verb)(**kw, authority=self.who)
        return answer.to_payload(max_errors=100)

    async def search(self, query: str, limit: int = 10, paths: list[str] | None = None) -> dict:
        """Rank the caller's files against a query.

        Args:
            query: What to look for, in words.
            limit: The most rows to answer.
            paths: Folders to search beneath; the run's directory where none is given.
        """
        return await self._ask("search", query=query, limit=limit, paths=[self._at(p) for p in paths or [self.cwd]])

    async def glob(self, pattern: str, paths: list[str] | None = None) -> dict:
        """List the files whose path matches a pattern."""
        return await self._ask("glob", pattern=pattern, paths=[self._at(p) for p in paths or [self.cwd]])

    async def grep(self, pattern: str, output_mode: Literal["files", "count"] = "files") -> dict:
        """Name the files that hold a line matching a pattern."""
        return await self._ask("grep", pattern=pattern, paths=[self.cwd], output_mode=output_mode)

    async def stat(self, path: str) -> dict:
        """Say what stands at a path."""
        return await self._ask("stat", path=self._at(path))

    async def read(self, paths: list[str]) -> dict:
        """Read files whole."""
        return await self._ask("read", paths=[self._at(p) for p in paths], range=(0, 8 << 20))

    async def write(self, path: str, content: str, if_vid: str | None = None) -> dict:
        """Write one file."""
        guard = {} if if_vid is None else {"if_vid": if_vid}
        return await self._ask("write", path=self._at(path), content=content, **guard)

    async def edit(self, path: str, old: str, new: str) -> dict:
        """Replace text in one file."""
        return await self._ask("edit", path=self._at(path), old=old, new=new)

    async def delete(self, path: str) -> dict:
        """Delete one file."""
        return await self._ask("delete", path=self._at(path), cascade=False)

    def tools(self) -> list[Any]:
        return [
            tool(getattr(self, name)) for name in ("search", "glob", "grep", "stat", "read", "write", "edit", "delete")
        ]


class Files:
    """The caller's files, read alone: a path provider that lets Python open its script and find its siblings."""

    def __init__(self, router: Any, who: Authority) -> None:
        self.router, self.who = router, who

    async def stat(self, path: str) -> Any:
        if path == "/":
            return Stat("dir")
        rows = (await self.router.stat(path, authority=self.who)).rows
        return (
            Stat("dir" if rows[0].kind == "directory" else "file", size=rows[0].size_bytes or 0)
            if rows
            else Errno.ENOENT
        )

    async def list(self, path: str) -> list[tuple[str, str]]:
        rows = (await self.router.ls(path, authority=self.who)).rows
        return [(str(r.path).rsplit("/", 1)[-1], "dir" if r.kind == "directory" else "file") for r in rows]

    async def read(self, path: str) -> Any:
        rows = (await self.router.read(path, authority=self.who)).rows
        return rows[0].content.encode() if rows else Errno.ENOENT


async def run_word(router: Any, line: Any, who: Authority, lines: Any, **kw: Any) -> ExecStreams:
    """The shell's own run, but for a word of wasiverse's, which is handed the door."""
    word, *words = kw["args"]
    if word not in WORDS:
        return await SHELL(router, line, who, lines, **kw)
    door = Door(router, who, kw["cwd"])
    NOTES.update(router=type(router).__name__, door=door, loop=threading.current_thread().name)
    extra = {"snapshot": IMAGE, "local_imports": True} if word == "python3" else {}
    try:
        done = await wasiverse.run_async(
            word,
            words,
            stdin=kw["stdin"],
            cwd=kw["cwd"],
            mounts=[Mount(Files(router, who), "/")],
            tools=door.tools(),
            max_tool_requests=40,
            max_memory_bytes=512 << 20,
            **extra,
        )
    except Exception as exc:
        NOTES["raised"] = f"{type(exc).__name__}: {exc}"
        return ExecStreams((), Run(ops=("exec",), stdout="", stderr=f"{exc}\n", exit_code=126))
    NOTES["record"] = [(o.op, o.tool, o.outcome) for o in done.tools.outcomes] if done.tools else None
    run = Run(ops=("exec",), stdout=done.stdout.decode(), stderr=done.stderr.decode(), exit_code=done.exit_code)
    return ExecStreams(((1, done.stdout), (2, done.stderr)), run)


def with_programs() -> Catalogue:
    base = shipped_catalogue()
    entries = dict(base.entries)
    for name in WORDS:
        text = wasiverse.manual(name)
        entries[name] = ShippedWord(name, Path(f"/bin/{name}"), text, measure_text(text).content_hash)
    names = tuple(sorted(entries))
    return Catalogue(MappingProxyType(entries), names, tuple(entries[n].face for n in names))


PYTHON = """
from host import ToolError, tools
hits = tools.search("quarterly budget", limit=5)
print("search", hits["success"], [(r["path"], round(r["score"], 2)) for r in hits["rows"]])
row = tools.read(["plan.md"])["rows"][0]
print("read", sorted(row))
print("guarded write", tools.write("plan.md", row["content"] + "done\\n", row["vid"])["rows"][0]["status"])
print("stale write", [(e["kind"], e.get("path")) for e in tools.write("plan.md", "x", row["vid"])["errors"]])
for path in ("/private/secret.txt", "/private/none.txt", "denied.txt"):
    print(path, tools.read([path])["success"], [(e["kind"], e["message"]) for e in tools.read([path])["errors"]])
print("mixed", [r["path"] for r in tools.read(["notes.md", "/private/secret.txt"])["rows"]])
for call in (lambda: tools.search(), lambda: tools.search("a", "ten"), lambda: tools.move("a", "b"), lambda: tools.grep("a", "lines"), lambda: tools.search("a", authority="bob")):
    try:
        call()
    except (ToolError, AttributeError) as e:
        print(type(e).__name__, "-", e)
"""
NODE = """
const { tools, ToolError } = require("wasiverse:host");
console.log(tools.search({ query: "quarterly budget", limit: 5 }).rows.map(r => r.path).join(" "));
console.log(tools.grep({ pattern: "budget" }).rows.map(r => r.path).join(" "));
try { tools.search({ query: "a", authority: "bob" }) } catch (e) { console.log(e instanceof ToolError, e.kind, e.message) }
"""
PERL = """
use Host::Tools;
print join(" ", map { $_->{path} } @{ Host::Tools->search(query => "quarterly budget", limit => 5)->{rows} }), "\\n";
print Host::Tools->read(paths => ["/private/secret.txt"])->{errors}[0]{kind}, "\\n";
eval { Host::Tools->search(query => "a", authority => "bob") }; print $@->kind, " ", $@->message, "\\n";
"""


async def main() -> None:
    vfs.base.run_script_streams = run_word
    fs = AsyncVirtualFileSystem()
    fs._catalogue = with_programs()
    files = {
        "/work/find.py": PYTHON, "/work/find.js": NODE, "/work/find.pl": PERL,
        "/work/plan.md": "the quarterly budget plan\n", "/work/notes.md": "notes on the budget\n",
        "/work/denied.txt": "no\n", "/work/host.py": "raise SystemExit('the stored host.py ran')\n",
        "/private/secret.txt": "the quarterly budget, in secret\n", "/bob/own.md": "the quarterly budget of bob\n",
    }  # fmt: skip
    for path, content in files.items():
        assert (await fs.write(path=path, content=content, parents=True, authority=SYSTEM)).success
    await fs.set_posture("/", "none", authority=SYSTEM)
    for path, who in (("/work", "ann"), ("/bin", "ann"), ("/bob", "bob"), ("/bin", "bob")):
        await fs.grant(path, who, "read_write" if path != "/bin" else "read", authority=SYSTEM)
    steps: list[tuple[str, bool]] = []

    @policy
    async def watch(step: Step) -> Decision:
        steps.append((step.verb, step.via is not None))
        return (
            Decision.deny("not today") if step.verb == "read" and step.touches("/work/denied.txt") else Decision.allow()
        )

    fs.add_policy(watch)

    async def rows(statement: Any) -> list[Any]:
        store = fs._kernel_store
        await store.drain()

        async def ask(tx: Any) -> list[Any]:
            return [dict(r) for r in (await tx.execute(statement)).mappings().all()]

        return await store.query(ask)

    calls = fs._kernel_store.tables.calls

    door = Door(fs, ANN, "/work")
    started = time.perf_counter()
    offered = door.tools()
    print(f"eight tools made from their hints and docstrings in {1000 * (time.perf_counter() - started):.1f} ms")
    print(stubs(offered[:1]))

    async def show(line: str, call: Any) -> Run:
        steps.clear()
        NOTES.clear()
        before = {r["call_id"] for r in await rows(select(calls))}
        run = await call
        print(f"$ {line}\n{run.stdout}{run.stderr}[exit {run.exit_code}]")
        fresh = [r for r in await rows(select(calls)) if r["call_id"] not in before]
        execs = {r["call_id"] for r in fresh if r["verb"] == "exec"}
        beneath = [r["verb"] for r in fresh if r["parent_call_id"] in execs]
        door = NOTES["door"]
        print(f"  door calls {[v for v, _ in door.calls]}")
        print(f"  rows beneath the exec {beneath}")
        print(f"  steps {[v for v, _ in steps]}; via a line {sorted({via for _, via in steps})}")
        print(
            f"  router {NOTES['router']}; tool thread {sorted({t for _, t in door.calls})}, the exec's {NOTES['loop']}"
        )
        print(
            f"  frames {len(NOTES.get('record') or ())}: {(NOTES.get('record') or [])[:2]}; raised {NOTES.get('raised')}"
        )
        return run

    await show("cd /work && python3 find.py", fs.cli("cd /work && python3 find.py", authority=ANN))
    await show("exec /bin/node", fs.exec("/bin/node", ["-e", NODE], cwd="/work", authority=ANN))
    await show("exec /bin/perl", fs.exec("/bin/perl", ["-e", PERL], cwd="/work", authority=ANN))
    await show("exec /bin/jq, handed tools", fs.exec("/bin/jq", ["-n", "1+1"], cwd="/work", authority=ANN))

    print("## two callers at once")
    ask = 'console.log(require("wasiverse:host").tools.search({ query: "quarterly budget", paths: ["/"] }).rows.map(r => r.path).join(" "))'
    pair = await asyncio.gather(*(fs.exec("/bin/node", ["-e", ask], authority=who) for who in (ANN, BOB)))
    print([run.stdout for run in pair])

    print("## a session")
    session = await fs.session("s1", principal="ann")
    await session.start_turn("t1")
    one = 'const { tools: t } = require("wasiverse:host"); const show = a => console.log(a.success, a.errors.map(e => e.kind).join());'
    await show(
        "node reads notes.md",
        session.exec("/bin/node", ["-e", one + 'show(t.read({ paths: ["notes.md"] }))'], cwd="/work"),
    )
    await fs.write(path="/work/notes.md", content="another caller's text\n", authority=SYSTEM)
    await fs._kernel_store.drain()
    await show(
        "node writes notes.md, which moved on",
        session.exec("/bin/node", ["-e", one + 'show(t.write({ path: "notes.md", content: "mine" }))'], cwd="/work"),
    )
    await session.start_turn("t2")
    change = (
        'show(t.write({ path: "new.md", content: "n" })); show(t.edit({ path: "plan.md", old: "plan", new: "PLAN" }))'
    )
    await show("node writes and edits", session.exec("/bin/node", ["-e", one + change], cwd="/work"))
    print(
        "  rows of the turn",
        [(r["verb"], r["session_id"], r["turn_id"]) for r in await rows(select(calls)) if r["turn_id"] == "t2"],
    )
    print("  before the rewind", (await fs.read("/work/plan.md", authority=SYSTEM)).rows[0].content)
    done = await session.rewind(before_turn="t2", files=True)
    print("  rewind", [(str(r.path), r.status) for r in done.files.rows], [str(e.kind) for e in done.files.errors])
    print(
        "  after it",
        (await fs.read("/work/plan.md", authority=SYSTEM)).rows[0].content,
        (await fs.stat("/work/new.md", authority=SYSTEM)).success,
    )
    await fs.close()


asyncio.run(main())
