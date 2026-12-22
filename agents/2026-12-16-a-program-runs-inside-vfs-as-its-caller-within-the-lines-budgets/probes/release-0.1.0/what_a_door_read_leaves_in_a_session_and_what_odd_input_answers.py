"""What a door's read leaves in a session when the door hands over less than it read, and what odd input answers.

Asks: whether a write lands over a change nobody was shown after a read whose body the door takes out, with the read
made on the guard and with it made on the file system and only what is handed over remembered; what a batch answers
where one file is past the ceiling; what an empty path, an empty `paths` and a bad entry answer; where the parts of a
file join; whether a policy can refuse the ask however it is set; and what the largest request count is.

`Door.read` is a sketch. The guard is a session's own, taken inside a real `exec`. A word that prints one line stands for
a program there. The one clock read is research: it is of the time an answer holds the loop.

Run from the repository root: uv run --no-sync --with wasiverse==0.1.0 python <this file>. It needs `perl` in
the program store. It prints, and asserts nothing.
"""

from __future__ import annotations

import asyncio
import json
import time
from types import MappingProxyType
from typing import Any

import wasiverse
from wasiverse.tools import tool

import vfs.base
from vfs import AsyncVirtualFileSystem, Authority, Decision, Entry, Principal, Step, policy
from vfs.catalogue import Catalogue, ShippedWord, shipped_catalogue
from vfs.deadline import verb_ceilings
from vfs.models.version import measure_text
from vfs.paths import Path
from vfs.results import Run
from vfs.results.execution import ExecStreams
from vfs.shell.invocation import absolute

SYSTEM, ANN = Authority.system(), Authority.of(Principal("ann"))
BODY = 4 << 20
SHELL = vfs.base.run_script_streams
JOB: Any = None


async def door_read(guard: Any, fs: Any, who: Authority, path: str, *, fixed: bool, **asked: int) -> str:
    """One door read; *fixed* sends it to the file system and lets the guard remember what is handed over."""
    span = (asked.get("start", 0), asked.get("length", BODY))
    with verb_ceilings(read_bytes=BODY, edit_bytes=BODY):
        answer = await (fs if fixed else guard).read(paths=[path], range=span, authority=who)
    kept, said = [], "not handed over"
    for row in answer.rows:
        whole = row.range_start == 0 and (row.range_length or 0) >= (row.size_bytes or 0)
        if row.source == "text" and (whole or asked):
            kept.append(row)
            said = "whole" if whole else "a part"
    if fixed:
        guard._leave(guard._shown(answer.model_copy(update={"rows": tuple(kept)})))
    return said


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    base, text = shipped_catalogue(), "jq - a word the shell does not hold"
    entries = dict(base.entries) | {"jq": ShippedWord("jq", Path("/bin/jq"), text, measure_text(text).content_hash)}
    names = tuple(sorted(entries))
    fs._catalogue = Catalogue(MappingProxyType(entries), names, tuple(entries[n].face for n in names))

    async def run(router: Any, line: Any, who: Authority, lines: Any, **kw: Any) -> ExecStreams:
        if kw["args"][0] == "jq":
            return ExecStreams(((1, b"ran"),), Run(ops=("exec",), stdout="ran", stderr="", exit_code=0))
        if JOB is None:
            return await SHELL(router, line, who, lines, **kw)
        text = str(await JOB(router, who))
        return ExecStreams(((1, text.encode()),), Run(ops=("exec",), stdout=text, stderr="", exit_code=0))

    vfs.base.run_script_streams = run

    global JOB
    print("## a session, a read through the door, and a write over a change of another caller")
    bodies = {"past 4 MiB": "a" * (BODY + 1), "bytes": b"\xff\x00\x01", "small": "small", "absent": None}
    turn = 0
    for fixed in (False, True):
        print("the read made on", "the file system, what was handed over remembered" if fixed else "the guard")
        for name, asked in (
            ("past 4 MiB", {}),
            ("bytes", {}),
            ("past 4 MiB", {"length": 100}),
            ("small", {}),
            ("absent", {}),
        ):
            turn += 1
            path, body = f"/w/{turn}", bodies[name]
            session = await fs.session(f"s{turn}", principal="ann")

            async def put(value: Any) -> None:
                kind = {"data": value} if isinstance(value, bytes) else {"content": value}
                assert (await fs.write(path=path, **kind, parents=True, authority=SYSTEM)).success

            async def in_session(work: Any) -> str:
                global JOB
                JOB = work
                done = await session.exec("/bin/cat")
                JOB = None
                await fs._kernel_store.drain()
                return done.stdout

            if body is not None:
                await put(body)
                await in_session(lambda guard, who: guard.read(path, authority=who))
                await put(body + (b"2" if isinstance(body, bytes) else "2"))
            said = await in_session(lambda guard, who: door_read(guard, fs, who, path, fixed=fixed, **asked))
            if name == "absent":
                await put("made by another")

            async def mine(guard: Any, who: Authority) -> str:
                answer = await guard.write(path=path, content="mine", authority=who)
                return "LANDED" if answer.success else str(answer.errors[0].kind)

            print(f"  {name} {asked or ''}: {said}; then the session's write: {await in_session(mine)}")

    print("## a batch inside the ceiling of 4 MiB")
    await fs.write(
        [Entry(path=f"/b/{n}", content=c) for n, c in (("one", "1"), ("two", "2"), ("big", "a" * (BODY + 1)))],
        parents=True,
        authority=SYSTEM,
    )
    with verb_ceilings(read_bytes=BODY, edit_bytes=BODY):
        for paths in (["/b/big"], ["/b/big", "/b/one"], ["/b/one", "/b/big", "/b/two"]):
            answer = await fs.read(paths=paths, range=(0, BODY), authority=SYSTEM)
            print(
                " ",
                paths,
                "->",
                [(str(r.path), r.range_length, r.size_bytes) for r in answer.rows],
                answer.success,
                [(str(e.kind), str(e.severity), e.path) for e in answer.errors],
            )

    print("## odd input")
    print(
        "absolute('/w', '') =",
        absolute("/w", ""),
        "; the verb's delete(''):",
        [str(e.kind) for e in (await fs.delete("", authority=SYSTEM)).errors],
    )
    print(
        "search with paths=[]:",
        len((await fs.search("small", paths=[], authority=SYSTEM)).rows),
        "rows; glob:",
        len((await fs.glob("**", paths=[], authority=SYSTEM)).rows),
    )
    for name, path, content in (
        ("a NUL", "/w/a", "a\0"),
        ("1,025 bytes", "/" + "a" * 1025, ""),
        ("the root", "/", "a"),
        ("a surrogate", "/w/a", "\ud800"),
    ):
        try:
            Entry(path=path, content=content)
            print(f"Entry of {name}: made")
        except ValueError as error:
            print(f"Entry of {name}: {type(error).__name__}, {error.errors()[0]['msg'][:90]!r}")  # ty: ignore

    print("## a file of two-byte letters, read 5 bytes at a time")
    await fs.write(path="/w/two", content="\u0436\u0437\u0438\u0439\u043a", authority=SYSTEM)
    by_length = by_row = ""
    for start in range(0, 10, 5):
        by_length += (await fs.read("/w/two", range=(start, 5), authority=SYSTEM)).rows[0].content
    start = 0
    while start < 10:
        row = (await fs.read("/w/two", range=(start, 5), authority=SYSTEM)).rows[0]
        by_row, start = by_row + row.content, row.range_start + row.range_length
    print("  next start by the length asked:", by_length, "; by the row:", by_row)

    print("## a policy that refuses the ask")

    @policy
    async def closed(step: Step) -> Decision:
        opened = step.verb == "exec" and dict(getattr(step, "env", None) or {}).get("VFS_DOOR") == "1"
        return Decision.deny("the door is closed") if opened else Decision.allow()

    fs.add_policy(closed)
    await fs.write(path="/w/s.sh", content="export VFS_DOOR=1\njq two\n", executable=True, authority=SYSTEM)

    async def direct() -> Any:
        return await fs.exec("/bin/jq", ["two"], env={"VFS_DOOR": "1"}, authority=ANN)

    for name, call in (
        ("no ask", fs.cli("jq two", authority=ANN)),
        ("a word in a line", fs.cli("VFS_DOOR=1 jq two", authority=ANN)),
        ("an export in a line", fs.cli("export VFS_DOOR=1; jq two", authority=ANN)),
        ("a stored script", fs.cli("/w/s.sh", authority=ANN)),
        ("a direct call", direct()),
    ):
        done = await call
        print(f"  {name}: exit {done.exit_code} {done.stdout!r} {done.stderr!r} {[str(e.kind) for e in done.errors]}")

    print("## the count of requests, and their bytes")

    async def ask(n: int, text: str = "") -> int:
        """Count."""
        return n

    code = 'use Host::Tools; for my $s (9000, 9000, 10) { my $r = eval { Host::Tools->ask(n => 1, text => "x" x $s) }; print $@ ? $@->kind : "ok", " " }'
    print(
        "  max_tool_request_bytes=10000, requests of 9,000, 9,000 and 10 letters:",
        (
            await wasiverse.run_async("perl", ["-e", code], tools=[tool(ask)], max_tool_request_bytes=10_000)
        ).stdout.decode(),
    )
    for count in (2**64 - 1, 2**64):
        try:
            await wasiverse.run_async("perl", ["-e", "1"], tools=[tool(ask)], max_tool_requests=count)
            print(f"  max_tool_requests={count}: runs")
        except (ValueError, OverflowError) as error:
            print(f"  max_tool_requests={count}: {type(error).__name__}")

    print("## how long an answer's payload and JSON hold the loop (research)")
    await fs.write([Entry(path=f"/m/f{i:05}", content="needle") for i in range(10_000)], parents=True, authority=SYSTEM)
    answer = await fs.glob("*", paths=["/m"], limit=10_000, authority=SYSTEM)
    began = time.perf_counter()
    size = len(json.dumps(answer.to_payload(max_errors=100)))
    print(f"  glob of 10,000 rows: {size:,} bytes in {1000 * (time.perf_counter() - began):.0f} ms")
    await fs.close()


asyncio.run(main())
