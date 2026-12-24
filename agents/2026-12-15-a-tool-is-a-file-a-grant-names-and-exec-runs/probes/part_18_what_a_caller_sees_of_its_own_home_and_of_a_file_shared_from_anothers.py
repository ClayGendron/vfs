"""What two callers see beneath ``/home`` on this branch, where a posture closes it and grants stand in for a home rule.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_18_what_a_caller_sees_of_its_own_home_and_of_a_file_shared_from_anothers.py

Nothing of part 18 is built, so the rule it adds is put in place by hand: the system closes ``/home`` to
everyone and grants each caller ``read_write`` at a home of its own. Nothing is asserted: the output is the
finding. The questions are whether the rights that are built already give the behaviour of a shared drive:
whether a caller may write in its home and share one file from it, whether the other caller is shown that
file and nothing else, by a listing and by a search that names no path, and what a third caller is shown.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, Principal
from vfs.paths import Path

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BEN = Authority.of(Principal("ben"))
CAT = Authority.of(Principal("cat"))
PAIR = Authority.on_behalf_of({Principal("ann"), Principal("ben")}, actor=Principal("bot", kind="service"))
SHARED = "/home/ann/q3/plan.md"


def answer(result: Any) -> str:
    """One line for any answer: success, its failures, and the paths of its rows."""
    errors = [(str(error.kind), str(error.path), error.message) for error in getattr(result, "errors", ())]
    parts = [f"success={result.success}"]
    if errors:
        parts.append(f"errors={errors}")
    if getattr(result, "rows", None) is not None:
        parts.append(f"paths={[str(getattr(row, 'path', row)) for row in result.rows]}")
    return ", ".join(parts)


def counted(storage: Any) -> list[str]:
    """Record the first word of every statement *storage* sends from now on."""
    seen: list[str] = []

    @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
    def _record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        seen.append(statement.split(None, 1)[0].upper())

    return seen


async def the_rule_by_hand(fs: AsyncVirtualFileSystem) -> None:
    print("## The rule of part 18, put in place by hand\n")
    made = await fs.mkdir("/home", authority=SYSTEM)
    print(f"- mkdir /home as the system: {answer(made)}")
    closed = await fs.set_posture("/home", "none", authority=SYSTEM)
    print(f"- set_posture /home none: success={closed.success}")
    for name in ("ann", "ben", "cat"):
        granted = await fs.grant(f"/home/{name}", name, "read_write", authority=SYSTEM)
        print(f"- grant read_write at /home/{name} to {name}, where no row is stored: success={granted.success}")


async def before_a_home_is_stored(fs: AsyncVirtualFileSystem) -> None:
    print("\n## Before a home's directory is stored\n")
    bare = await fs.write(path="/home/ann/notes.md", content="ann's notes\n", authority=ANN)
    print(f"- ann writes /home/ann/notes.md with no parents: {answer(bare)}")
    made = await fs.write(path="/home/ann/notes.md", content="ann's notes\n", parents=True, authority=ANN)
    print(f"- ann writes it with parents: {answer(made)}")
    direct = await fs.mkdir("/home/ann", authority=ANN)
    print(f"- ann makes /home/ann herself: {answer(direct)}")
    for path in ("/home", "/home/ann"):
        found = await fs.stat(path, authority=ANN)
        print(f"- ann's stat of {path}: {answer(found)}")
    homes = [Entry(path=Path(f"/home/{name}"), kind="directory", owner_id=name) for name in ("ann", "ben", "cat")]
    stored = await fs.write(entries=homes, authority=SYSTEM)
    print(f"- the system makes the three homes, each owned by its caller: {answer(stored)}")


async def a_caller_in_its_own_home(fs: AsyncVirtualFileSystem) -> None:
    print("\n## A caller in its own home, once its directory is stored\n")
    bare = await fs.write(path="/home/ann/notes.md", content="ann's notes\n", authority=ANN)
    print(f"- ann writes /home/ann/notes.md with no parents: {answer(bare)}")
    entries = [
        Entry(path=Path("/home/ann/notes.md"), content="ann's notes\n"),
        Entry(path=Path(SHARED), content="# Q3 plan\nthe launch moves to october\n"),
        Entry(path=Path("/home/ann/q3/budget.md"), content="# Q3 budget\nthe launch costs more\n"),
        Entry(path=Path("/home/ann/private.md"), content="the launch is a secret\n"),
    ]
    wrote = await fs.write(entries=entries, parents=True, authority=ANN)
    print(f"- ann writes four files with parents: {answer(wrote)}")
    found = await fs.stat(SHARED, authority=SYSTEM)
    owners = [{key: str(value) for key, value in vars(row).items() if "owner" in key} for row in found.rows]
    print(f"- what the system's stat of {SHARED} says of its owner: {owners}")
    elsewhere = await fs.write(path="/home/ben/planted.md", content="x\n", parents=True, authority=ANN)
    print(f"- ann writes into /home/ben: {answer(elsewhere)}")
    above = await fs.write(path="/home/planted.md", content="x\n", authority=ANN)
    print(f"- ann writes /home/planted.md: {answer(above)}")
    shared = await fs.grant(SHARED, "ben", "read", authority=ANN)
    errors = [(str(error.kind), error.message) for error in shared.errors]
    print(f"- ann grants ben read at {SHARED}: success={shared.success}, errors={errors}")
    beyond = await fs.grant("/home/ben", "ann", "read", authority=ANN)
    errors = [(str(error.kind), error.message) for error in beyond.errors]
    print(f"- ann grants herself read at /home/ben: success={beyond.success}, errors={errors}")


async def what_each_is_shown(fs: AsyncVirtualFileSystem) -> None:
    print("\n## What each caller is shown\n")
    for name, who in (("ann", ANN), ("ben", BEN), ("cat", CAT), ("ann and ben as one set", PAIR)):
        print(f"### {name}\n")
        for path in ("/", "/home", "/home/ann", "/home/ann/q3"):
            listed = await fs.ls(path, authority=who)
            print(f"- ls {path}: {answer(listed)}")
        read = await fs.read(SHARED, authority=who)
        print(f"- read {SHARED}: success={read.success}, errors={[str(error.kind) for error in read.errors]}")
        other = await fs.read("/home/ann/q3/budget.md", authority=who)
        print(f"- read /home/ann/q3/budget.md: success={other.success}, errors={[(str(error.kind), str(error.path)) for error in other.errors]}")
        globbed = await fs.glob("**/*.md", authority=who)
        print(f"- glob **/*.md with no scope: {answer(globbed)}")
        scoped = await fs.glob("/home/*/**", authority=who)
        print(f"- glob /home/*/**: {answer(scoped)}")
        grepped = await fs.grep("launch", authority=who)
        print(f"- grep launch with no scope: {answer(grepped)}")
        searched = await fs.search("launch", authority=who)
        print(f"- search launch with no scope: {answer(searched)}")
        print()


async def what_it_costs(fs: AsyncVirtualFileSystem) -> None:
    print("## What a listing costs the caller who was shared one file\n")
    root = fs.mounts()[0].storage
    await fs.ls("/home", authority=BEN)
    seen = counted(root)
    for path in ("/home", "/home/ann", "/home/ann/q3"):
        before = len(seen)
        await fs.ls(path, authority=BEN)
        words = seen[before:]
        print(f"- ls {path} as ben, warm: {len(words)} statements, transaction control counted: {sorted(set(words))}")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        await the_rule_by_hand(fs)
        await before_a_home_is_stored(fs)
        await a_caller_in_its_own_home(fs)
        await what_each_is_shown(fs)
        await what_it_costs(fs)
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
