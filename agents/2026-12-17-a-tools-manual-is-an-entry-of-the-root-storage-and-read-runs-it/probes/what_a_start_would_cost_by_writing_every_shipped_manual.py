"""What writing every shipped manual as an entry of the root storage would cost a file system that starts.

Run from the repository root:

    uv run --no-sync python agents/2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/probes/what_a_start_would_cost_by_writing_every_shipped_manual.py

Nothing of the rebuild is built, so the probe stands in for it with the verbs that exist: one batch
``write`` by the system of every shipped word's manual and every builtin of bash's manual at a path
beneath ``/shipped`` (``/bin`` is a view today and takes no write), then the same batch again, then one
``glob`` that reads back each path's ``content_hash``. It counts the statements the root storage sends
with a listener on its engine, and prints the wall time of each step once, as a research figure and not
a pin. Nothing is asserted: the output is the finding.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import time
from typing import Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.native import extension
from vfs.paths import resolve_path
from vfs.shell.manuals import HOST_MANUALS
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.tools import shipped_words

SYSTEM = Authority.system()
CONTROL = ("BEGIN", "COMMIT", "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK")
HEAD = "/shipped"


def recorded(storage: Any) -> list[str]:
    """A list that fills with every statement *storage* sends from now on."""
    statements: list[str] = []

    @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
    def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        statements.append(" ".join(statement.split()))

    return statements


def counted(statements: list[str]) -> tuple[int, int]:
    """(all statements, statements that are no transaction control)."""
    return len(statements), sum(1 for sql in statements if not sql.startswith(CONTROL))


def manuals() -> dict[str, str]:
    """The text each shipped word and each builtin of bash would be written with, by name."""
    native = extension()
    host = dict(HOST_MANUALS)
    texts: dict[str, str] = {}
    for name in shipped_words():
        text = host.get(name) or native.shell_manual(name)
        texts[name] = text if text is not None else ""
    for name in native.SHELL_BUILTINS:
        text = native.shell_manual(name)
        texts[name] = text if text is not None else ""
    return texts


def describe(answer: Any) -> str:
    """The kinds of change a write answered, counted, or its first error."""
    if not answer.success:
        return f"first error {answer.errors[0]!r}"
    kinds: dict[str, int] = {}
    for row in answer.rows:
        kind = str(getattr(row, "change", getattr(row, "kind", "?")))
        kinds[kind] = kinds.get(kind, 0) + 1
    return f"changes {kinds}"


async def step(statements: list[str], label: str, call: Any) -> Any:
    statements.clear()
    started = time.perf_counter()
    answer = await call()
    elapsed = (time.perf_counter() - started) * 1000
    every, work = counted(statements)
    print(f"| {label} | {every} | {work} | {elapsed:.1f} |")
    statements.clear()
    return answer


async def run_on(fs: AsyncVirtualFileSystem, texts: dict[str, str], title: str) -> None:
    root = fs.mounts()[0].storage
    statements = recorded(root)
    print(f"\n## {title}\n")
    print("| Step | Statements | Of them not transaction control | Wall ms, once |")
    print("|---|---|---|---|")
    entries = [Entry(path=f"{HEAD}/{name}", content=text, executable=True) for name, text in sorted(texts.items())]

    async def first_touch() -> Any:
        return await fs.stat("/", authority=SYSTEM)

    async def write_all() -> Any:
        return await fs.write(entries, parents=True, authority=SYSTEM)

    async def read_hashes() -> Any:
        return await fs.glob(f"{HEAD}/*", columns=frozenset({"content_hash"}), authority=SYSTEM)

    await step(statements, "first call of the file system (schema made where it is new)", first_touch)
    first = await step(statements, f"one batch write of {len(entries)} manuals", write_all)
    print(f"\nFirst write: success {first.success}, {len(first.rows)} rows, {describe(first)}.\n")
    again = await step(statements, "the same batch again", write_all)
    print(f"\nSecond write: success {again.success}, {len(again.rows)} rows, {describe(again)}.\n")
    found = await step(statements, "one glob of the head reading each content_hash", read_hashes)
    print(f"\nGlob: success {found.success}, {len(found.rows)} rows.")


async def main() -> None:
    texts = manuals()
    native = extension()
    print("## The texts\n")
    words = shipped_words()
    builtins = list(native.SHELL_BUILTINS)
    print(f"- shipped words: {len(words)}; builtins of bash: {len(builtins)}; overlap: {sorted(set(words) & set(builtins))}")
    print(f"- names in all: {len(texts)}; bytes of text: {sum(len(t.encode()) for t in texts.values())}")
    print(f"- builtins with no manual from shell_manual: {sorted(n for n in builtins if native.shell_manual(n) is None)}")
    bad = [name for name in texts if resolve_path(f"/bin/{name}").error is not None or resolve_path(f"/bin/{name}").path != f"/bin/{name}"]
    print(f"- names that are no lawful segment beneath /bin, or that the gate rewrites: {[(n, resolve_path(f'/bin/{n}').path, resolve_path(f'/bin/{n}').error) for n in bad]}")
    texts = {name: text for name, text in texts.items() if name not in bad}
    print(f"- special builtins of the crate as exported: not exported to Python; listed in crates/vfs-shell/src/machine/builtins/mod.rs SPECIAL")

    fs = AsyncVirtualFileSystem()
    try:
        await run_on(fs, texts, "A file system in memory, as the suite builds thousands of")
    finally:
        await fs.close()

    with tempfile.TemporaryDirectory() as scratch:
        db = os.path.join(scratch, "start.db")
        first = AsyncVirtualFileSystem(storage=SQLiteStorage(path=db))
        try:
            await run_on(first, texts, "A SQLite file, first process")
        finally:
            await first.close()
        second = AsyncVirtualFileSystem(storage=SQLiteStorage(path=db))
        try:
            await run_on(second, texts, "The same SQLite file, a second process starting warm")
        finally:
            await second.close()


asyncio.run(main())
