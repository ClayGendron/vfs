"""What the built tree answers for each thing the rulings of 2026-12-17 reverse.

Run from the repository root:

    uv run --no-sync python agents/2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/probes/what_the_built_tree_answers_for_a_tool_that_the_rulings_reverse.py

It makes file systems in memory with one tool of a host and prints what each verb and line answers,
and it counts the statements the root storage sends for a ``rungs_at`` of every path a line would ask
once every builtin of bash is an entry, for a named caller and for a caller with no name. Nothing is
asserted: the output is the finding.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Principal, tool
from vfs.native import extension
from vfs.paths import Path
from vfs.tools import shipped_words

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
NO_NAME = Authority.anonymous()
CONTROL = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")


@tool
def shout(text: str = "hi") -> str:
    """Print a word in capitals."""
    return text.upper()


def recorded(storage: Any) -> list[str]:
    statements: list[str] = []

    @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        statements.append(" ".join(statement.split()))

    return statements


def work(statements: list[str]) -> int:
    return sum(1 for sql in statements if not sql.startswith(CONTROL))


def said(answer: Any) -> str:
    if getattr(answer, "success", True) and not getattr(answer, "errors", ()):
        return "ok"
    return f"{answer.errors[0].kind.value}: {answer.errors[0].message[:80]}"


async def rights_and_exec() -> None:
    print("## Who runs a host's tool, and where a grant at /bin is kept\n")
    fs = AsyncVirtualFileSystem()
    try:
        fs.add_tool(shout)
        await fs.write(path="/a.md", content="hello\n", authority=SYSTEM)
        await fs.set_posture("/", "read", authority=SYSTEM)
        ran = await fs.exec("/bin/shout", args=("--text", "x"), authority=ANN)
        print(f"- posture read at /, a named caller, `exec /bin/shout`: status {ran.exit_code}, {said(ran)}")
        line = await fs.cli("shout --text x", authority=ANN)
        print(f"- the same typed in a line: status {line.exit_code}, stderr {line.stderr.strip()!r}")
        granted = await fs.grant("/bin/shout", "ann", "contribute", authority=SYSTEM)
        print(f"- grant contribute at /bin/shout: {said(granted)}")
        ran = await fs.exec("/bin/shout", args=("--text", "x"), authority=ANN)
        print(f"- after it, `exec /bin/shout`: status {ran.exit_code}, stdout {ran.stdout!r}")
        listed = await fs.grants("/bin/shout", authority=SYSTEM)
        print(f"- grants at /bin/shout: {said(listed)}; rows {[g.model_dump() for g in getattr(listed, 'grants', ())][:3]}")
        seam = await fs.grants("/.vfs/bin/shout", authority=SYSTEM)
        print(f"- grants asked at the seam address /.vfs/bin/shout: {said(seam)}")
        refused = await fs.grant("/bin/grep", "ann", "read", authority=SYSTEM)
        print(f"- grant at a shipped word's path /bin/grep: {said(refused)}")
        wrote = await fs.write(path="/bin/mine", content="echo hi\n", authority=SYSTEM)
        print(f"- the system writes /bin/mine: {said(wrote)}")
        await fs.set_posture("/", "none", authority=SYSTEM)
        line = await fs.cli("echo a b | wc -w", authority=ANN)
        print(f"- posture none at /, a named caller's line `echo a b | wc -w`: status {line.exit_code}, stdout {line.stdout!r}")
        line = await fs.cli("echo a b | wc -w", authority=NO_NAME)
        print(f"- the same line by a caller with no name: status {line.exit_code}, stderr {line.stderr.strip()!r}")
        ls = await fs.ls("/bin", authority=ANN)
        print(f"- `ls /bin` by the named caller: {said(ls)}, {len(ls.rows)} rows")
    finally:
        await fs.close()


async def search_before_a_pass() -> None:
    print("\n## A file written and searched with no index pass between\n")
    fs = AsyncVirtualFileSystem()
    try:
        await fs.write(path="/notes/zebra.md", content="the quantum zebra counts lines\n", parents=True, authority=SYSTEM)
        found = await fs.search("quantum zebra", authority=SYSTEM)
        rows = [str(row.path) for row in found.rows]
        print(f"- `search \"quantum zebra\"` right after the write: {said(found)}, paths {rows[:5]}")
        found = await fs.search("count the lines of a file", authority=SYSTEM)
        rows = [str(row.path) for row in found.rows]
        print(f"- `search \"count the lines of a file\"`: paths {rows[:6]}")
    finally:
        await fs.close()


async def a_lines_question() -> None:
    print("\n## What one `rungs_at` of every path a line would ask costs\n")
    native = extension()
    names = sorted({*shipped_words(), *(n for n in native.SHELL_BUILTINS if n != ".")})
    paths = [Path(f"/.vfs/bin/{name}") for name in names]
    print(f"- paths asked: {len(paths)}\n")
    print("| Root | Caller | Call | Statements not transaction control |")
    print("|---|---|---|---|")
    for label, postures in (("no posture set", ()), ("posture none at /, grants beside", (("/", "none"),))):
        fs = AsyncVirtualFileSystem()
        try:
            root = fs.mounts()[0].storage
            await fs.write(path="/a.md", content="x\n", authority=SYSTEM)
            for where, rung in postures:
                await fs.set_posture(where, rung, authority=SYSTEM)
                await fs.grant("/a.md", "ann", "read", authority=SYSTEM)
            statements = recorded(root)
            for who_label, who in (("named", ANN), ("no name", NO_NAME)):
                for attempt in ("cold", "warm"):
                    statements.clear()
                    answer = await root.rungs_at(paths=paths, authority=who)
                    held = sorted({answer.rungs[p] for p in paths}) if answer.rungs else answer.errors
                    print(f"| {label} | {who_label} | {attempt} | {work(statements)} (rungs {held}) |")
        finally:
            await fs.close()


async def main() -> None:
    await rights_and_exec()
    await search_before_a_pass()
    await a_lines_question()


asyncio.run(main())
