"""What a reply does today when a line or an ``exec`` prints more than a reply holds.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_4_what_a_reply_does_today_when_a_line_prints_past_its_budget.py

It drives the public API of ``dev`` as it is, on the default in-memory file system, and prints
one section a case. Nothing is asserted: the output is the finding. For each answer it shows what
the ``Run`` holds, what ``str(run)`` and ``run.to_str(budget=32768)`` print at their end, and what
the ``cli`` tool served over MCP prints at its end, and whether anything was written beneath ``/tmp``.
"""

from __future__ import annotations

import asyncio
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.mcp.line_tool import call_cli
from vfs.mcp.reply import to_call_tool_result
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import Outcome, Rows, Run
from vfs.results.cut import RENDER_CHARACTER_BUDGET

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
REVISION = "2025-06-18"
BIG = 120_000


class Runner:
    """A storage that serves ``read`` and ``exec``, and answers ``exec`` with streams of a given size."""

    name = "runner"
    description = "answers exec with a long stdout and a short stderr"

    def capabilities(self) -> frozenset[str]:
        return frozenset({"read", "stat", "ls", "tree", "exec"})

    async def read(self, *, path: Path | None = None, **_: Any) -> Rows[Any]:
        return Rows[EntryRow](ops=("read",), rows=[EntryRow(path=path or Path("/"), kind="directory")])

    async def stat(self, *, path: Path | None = None, **_: Any) -> Rows[Any]:
        return await self.read(path=path)

    async def ls(self, **_: Any) -> Rows[Any]:
        return Rows[EntryRow](ops=("ls",), rows=[])

    async def tree(self, **_: Any) -> Rows[Any]:
        return Rows[EntryRow](ops=("tree",), rows=[])

    async def exec(self, **_: Any) -> Outcome:
        stdout = "".join(f"result row {n}\n" for n in range(1, 9_001))
        return Run(ops=("exec",), stdout=stdout, stderr="tool: 3 rows skipped\n", exit_code=0)


def last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else "(empty)"


def marker_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("[output truncated") or line.startswith("[exit")]


async def show(fs: AsyncVirtualFileSystem, title: str, run: Run, served: Any | None) -> None:
    print(f"## {title}\n")
    print(f"- the Run: success={run.success}, exit_code={run.exit_code}, statuses={list(run.statuses)}")
    print(f"- the Run holds {len(run.stdout):,} characters of stdout and {len(run.stderr):,} of stderr")
    print(f"- stderr ends: {run.stderr.splitlines()[-1] if run.stderr else '(empty)'!r}")
    plain = str(run)
    print(f"- str(run): {len(plain):,} characters; a marker in it: {'[output truncated' in plain}")
    fitted = run.to_str(budget=RENDER_CHARACTER_BUDGET)
    print(f"- run.to_str(budget={RENDER_CHARACTER_BUDGET}): {len(fitted):,} characters; its marker: {marker_lines(fitted)}")
    print(f"- is stderr's last line in that text: {bool(run.stderr) and run.stderr.splitlines()[-1] in fitted}")
    if served is not None:
        text = served.content[0].text
        print(f"- served over MCP: {len(text):,} characters of text; its marker lines: {marker_lines(text)}")
        structured = served.structured_content or {}
        warnings = [e for e in structured.get("errors", []) if "elided" in str(e)]
        print(f"- served over MCP: stdout in structuredContent {len(structured.get('stdout', '')):,} characters; elided warning: {warnings[0]['data'] if warnings else None}")
    beneath = await fs.ls("/tmp", authority=SYSTEM)
    print(f"- ls /tmp as the system afterwards: success={beneath.success}, rows={len(beneath.rows)}\n")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        await fs.grant("/", "ann", "read_write", authority=SYSTEM)
        session = fs.session(ANN, "thread-7")
        print(f"The render budget is {RENDER_CHARACTER_BUDGET:,} characters; a handle's cli is fs.cli with its authority.\n")

        line = "seq 1 20000"
        run = await session.cli(line)
        served = await call_cli(fs, {"line": line}, authority=ANN, revision=REVISION)
        await show(fs, f"one stream: `{line}` through a session's handle", run, served)

        line = "seq 1 9000; seq 1 9000 >&2"
        run = await session.cli(line)
        served = await call_cli(fs, {"line": line}, authority=ANN, revision=REVISION)
        await show(fs, f"both streams: `{line}`", run, served)

        line = "seq 1 30000 | sort -rn | grep 7"
        run = await session.cli(line)
        served = await call_cli(fs, {"line": line}, authority=ANN, revision=REVISION)
        await show(fs, f"a pipeline: `{line}`", run, served)

        line = "seq 1 50000"
        run = await session.cli(line, limits={"output_bytes": 100_000})
        await show(fs, f"past output_bytes: `{line}` with output_bytes lowered to 100,000", run, None)

        line = "for i in $(seq 1 3); do seq 1 9000; done | wc -l; seq 1 9000 >&2; exit 3"
        run = await session.cli(line)
        served = await call_cli(fs, {"line": line}, authority=ANN, revision=REVISION)
        await show(fs, f"a failing line whose stderr alone is long: `{line}`", run, served)

        await fs.add_mount(Runner(), "/tools")
        run = await session.exec("/tools/report", ["--all"])
        served = to_call_tool_result(run, revision=REVISION)
        await show(fs, "exec through a session's handle, a tool that prints 9,000 rows", run, served)
    finally:
        await fs.close()


asyncio.run(main())
