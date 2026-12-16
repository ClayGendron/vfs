"""Part 9's facts about ``dev``: what each changing verb reports of the entries it changed, and which changes keep a version row.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_9_what_each_changing_verb_reports_and_keeps_on_dev.py

It builds a file system in memory and calls its public verbs as the system authority. After each
change it prints the rows the verb answered with, then, for each path it names, the entry's version
as ``stat`` shows it and the number of version rows ``versions`` lists. It is not a test: it asserts
only its own set-up and is in no gate.
"""

from __future__ import annotations

import asyncio
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority

SYSTEM = Authority.system()


def say(what: str, value: object) -> None:
    print(f"- **{what}:** {value}")


def told(outcome: Any) -> str:
    """The rows a verb answered with, as ``path status vVERSION``, or its errors' kinds."""
    if not outcome.success:
        return "refused: " + "; ".join(f"{error.kind.value} at {error.path}" for error in outcome.errors)
    rows = []
    for row in outcome.rows:
        version = getattr(row, "version", None)
        where = getattr(row, "path", None) or f"{getattr(row, 'source', '?')} -> {getattr(row, 'target', '?')}"
        rows.append(f"`{where}` {getattr(row, 'status', None)}" + (f" v{version}" if version is not None else ""))
    return f"{len(rows)} rows: " + ", ".join(rows) if rows else "0 rows"


async def kept(fs: AsyncVirtualFileSystem, *paths: str) -> str:
    """For each path: the entry's version as ``stat`` shows it, and the number of version rows ``versions`` lists."""
    parts = []
    for path in paths:
        stat = await fs.stat(path, authority=SYSTEM)
        if not stat.success or not stat.rows:
            parts.append(f"`{path}` holds nothing")
            continue
        listed = await fs.versions(path, authority=SYSTEM)
        if listed.success:
            count = f"{len(listed.rows)} version rows"
        else:
            count = "no version rows, `versions` answers " + "; ".join(error.kind.value for error in listed.errors)
        parts.append(f"`{path}` {stat.rows[0].kind} at v{stat.rows[0].version}, {count}")
    return "; ".join(parts)


async def files(fs: AsyncVirtualFileSystem) -> None:
    print("\n## A file\n")
    made = await fs.write(path="/w/a.md", content="one\n", parents=True, authority=SYSTEM)
    say("a first write, with `parents=True`, answers", told(made))
    say("afterwards", await kept(fs, "/w", "/w/a.md"))
    say("a write over it answers", told(await fs.write(path="/w/a.md", content="two\n", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w", "/w/a.md"))
    say("a write of the body it already holds answers", told(await fs.write(path="/w/a.md", content="two\n", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/a.md"))
    say("an edit answers", told(await fs.edit("/w/a.md", "two", "three", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/a.md"))
    say("an append answers", told(await fs.write(path="/w/a.md", content="four\n", append=True, authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/a.md"))
    say("a chmod that sets the bit answers", told(await fs.chmod("/w/a.md", executable=True, authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/a.md"))
    say("a chmod to the bit it already has answers", told(await fs.chmod("/w/a.md", executable=True, authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/a.md"))
    say("a move answers", told(await fs.move("/w/a.md", "/w/b.md", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w", "/w/a.md", "/w/b.md"))
    say("a copy answers", told(await fs.copy("/w/b.md", "/w/c.md", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/b.md", "/w/c.md"))
    assert (await fs.write(path="/w/c.md", content="other\n", authority=SYSTEM)).success
    say("after a write over the copy", await kept(fs, "/w/c.md"))
    say("a copy over a file, `replace=True`, answers", told(await fs.copy("/w/b.md", "/w/c.md", replace=True, authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/b.md", "/w/c.md"))
    say("a move over a file, `replace=True`, answers", told(await fs.move("/w/b.md", "/w/c.md", replace=True, authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/b.md", "/w/c.md"))
    say("a delete answers", told(await fs.delete("/w/c.md", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/c.md"))
    say("a write at the path a delete left answers", told(await fs.write(path="/w/c.md", content="new\n", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/c.md"))
    say("a delete of that file, then a restore of the newest deleted row there, answers", told(await fs.delete("/w/c.md", authority=SYSTEM)) + " | " + told(await fs.restore("/w/c.md", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/w/c.md"))


async def directories(fs: AsyncVirtualFileSystem) -> None:
    print("\n## A directory\n")
    say("a mkdir with `parents=True` answers", told(await fs.mkdir("/d/e/f", parents=True, authority=SYSTEM)))
    say("afterwards", await kept(fs, "/d", "/d/e", "/d/e/f"))
    for name in ("x.md", "y.md", "z.md"):
        assert (await fs.write(path=f"/d/e/f/{name}", content=name, authority=SYSTEM)).success
    say("after three files are written into it", await kept(fs, "/d/e", "/d/e/f", "/d/e/f/x.md"))
    say("a move of the directory answers", told(await fs.move("/d/e/f", "/d/g", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/d", "/d/e", "/d/g", "/d/g/x.md"))
    say("a copy of the directory answers", told(await fs.copy("/d/g", "/d/h", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/d/h", "/d/h/x.md"))
    say("a chmod of the directory answers", told(await fs.chmod("/d/h", executable=True, authority=SYSTEM)))
    say("a delete of the directory answers", told(await fs.delete("/d/g", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/d", "/d/g", "/d/g/x.md"))
    say("a restore of it answers", told(await fs.restore("/d/g", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/d/g", "/d/g/x.md"))
    assert (await fs.delete("/d/h", authority=SYSTEM)).success
    say("a destroy at the trash path of a deleted directory answers", told(await fs.destroy("/.vfs/trash/d/h", authority=SYSTEM)))


async def edges(fs: AsyncVirtualFileSystem) -> None:
    print("\n## An edge\n")
    assert (await fs.write(path="/n/from.md", content="from\n", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/n/to.md", content="to\n", authority=SYSTEM)).success
    say("before", await kept(fs, "/n/from.md", "/n/to.md"))
    say("a mkedge answers", told(await fs.mkedge(source="/n/from.md", target="/n/to.md", edge_type="cites", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/n/from.md", "/n/to.md"))
    say("the same mkedge again answers", told(await fs.mkedge(source="/n/from.md", target="/n/to.md", edge_type="cites", authority=SYSTEM)))
    say("an rmedge answers", told(await fs.rmedge(source="/n/from.md", target="/n/to.md", edge_type="cites", authority=SYSTEM)))
    say("afterwards", await kept(fs, "/n/from.md", "/n/to.md"))
    say("an rmedge of an edge that is not there answers", told(await fs.rmedge(source="/n/from.md", target="/n/to.md", edge_type="cites", authority=SYSTEM)))


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.set_posture("/", "read_write", authority=SYSTEM)).success
    print("# Part 9: what each changing verb reports and keeps on `dev`")
    await files(fs)
    await directories(fs)
    await edges(fs)
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
