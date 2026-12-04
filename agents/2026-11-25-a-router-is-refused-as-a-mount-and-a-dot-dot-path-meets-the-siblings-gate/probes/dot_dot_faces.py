"""Probe: what a `..` path into a sibling mount answers on every face that takes a path.

Run from the repository root: uv run python agents/<this dir>/probes/dot_dot_faces.py
"""

from __future__ import annotations

import asyncio
import sys

sys.path.insert(0, ".")

from tests.support.base_doubles import RecorderStorage, _mutate  # noqa: E402
from vfs import InMemoryStorage, VirtualFileSystem  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.base import AsyncVirtualFileSystem  # noqa: E402
from vfs.models import Entry  # noqa: E402
from vfs.ops import MUTATING_OPS  # noqa: E402

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))


def brief(result: object) -> str:
    errors = [(str(e.kind), e.path) for e in getattr(result, "errors", ())]
    return f"success={getattr(result, 'success', None)} errors={errors} paths={getattr(result, 'paths', None)}"


async def read_only_sibling() -> None:
    print("== read-only sibling, RecorderStorage at /mine and /course (permissions=read)")
    for op in sorted(MUTATING_OPS):
        fs = AsyncVirtualFileSystem()
        mine, course = RecorderStorage(name="mine"), RecorderStorage(name="course")
        await fs.add_mount(mine, "/mine")
        await fs.add_mount(course, "/course", permissions="read")
        result = await _mutate(fs, op, "/mine/../course")
        print(f"{op:8} into: {brief(result)} mine={len(mine.calls)} course={len(course.calls)}")
        fs2 = AsyncVirtualFileSystem()
        mine2, course2 = RecorderStorage(name="mine"), RecorderStorage(name="course")
        await fs2.add_mount(mine2, "/mine")
        await fs2.add_mount(course2, "/course", permissions="read")
        out = await _mutate(fs2, op, "/course/../mine")
        print(f"{op:8} out:  {brief(out)} mine={[c[0] for c in mine2.calls]} course={len(course2.calls)}")
    fs = AsyncVirtualFileSystem()
    mine, course = RecorderStorage(name="mine"), RecorderStorage(name="course")
    await fs.add_mount(mine, "/mine")
    await fs.add_mount(course, "/course", permissions="read")
    batch = await fs.write(entries=[Entry(path="/mine/../course/y.md", content="y")])
    print(f"batch    into: {brief(batch)} mine={len(mine.calls)} course={len(course.calls)}")
    for verb, call in {
        "grant": lambda: fs.grant("/mine/../course/x", "ada", "read", authority=SYSTEM),
        "revoke": lambda: fs.revoke("/mine/../course/x", "ada", authority=SYSTEM),
        "set_posture": lambda: fs.set_posture("/mine/../course/x", "none", authority=SYSTEM),
        "cross move": lambda: fs.move(src="/course/../mine/a.txt", dest="/mine/../course/b.txt"),
    }.items():
        course.calls.clear()
        mine.calls.clear()
        print(f"{verb:8} into: {brief(await call())} mine={len(mine.calls)} course={len(course.calls)}")


async def no_grant_sibling() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(name="mine"), "/mine", posture="none", authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(name="course"), "/course", posture="none", authority=SYSTEM)
    await fs.write(path="/course/secret.md", content="secret", authority=SYSTEM)
    await fs.write(path="/mine/note.md", content="note", authority=SYSTEM)
    await fs.grant("/", "ada", "read_write", authority=SYSTEM)
    await fs.grant("/mine", "ada", "read_write", authority=SYSTEM)
    return fs


async def no_grant() -> None:
    print("== sibling with no grant: InMemoryStorage at /mine (ada read_write) and /course (posture none)")
    fs = await no_grant_sibling()
    calls = {
        "read": lambda: fs.read("/mine/../course/secret.md", authority=ADA),
        "stat": lambda: fs.stat("/mine/../course/secret.md", authority=ADA),
        "ls": lambda: fs.ls("/mine/../course", authority=ADA),
        "tree": lambda: fs.tree("/mine/../course", authority=ADA),
        "glob paths": lambda: fs.glob("*.md", paths=("/mine/../course",), authority=ADA),
        "glob pattern": lambda: fs.glob("/mine/../course/*.md", authority=ADA),
        "grep paths": lambda: fs.grep("secret", paths=("/mine/../course",), authority=ADA),
        "write": lambda: fs.write(path="/mine/../course/x.md", content="x", authority=ADA),
        "edit": lambda: fs.edit(path="/mine/../course/secret.md", old="secret", new="leak", authority=ADA),
        "delete": lambda: fs.delete(path="/mine/../course/secret.md", authority=ADA),
        "mkdir": lambda: fs.mkdir("/mine/../course/d", authority=ADA),
        "copy": lambda: fs.copy(src="/mine/note.md", dest="/mine/../course/c.md", authority=ADA),
        "move": lambda: fs.move(src="/mine/../course/secret.md", dest="/mine/s.md", authority=ADA),
        "grant": lambda: fs.grant("/mine/../course", "ada", "read_write", authority=ADA),
    }
    for verb, call in calls.items():
        print(f"{verb:12}: {brief(await call())}")
    print("secret after:", brief(await fs.read("/course/secret.md", authority=SYSTEM)))
    print("x.md after:", brief(await fs.stat("/course/x.md", authority=SYSTEM)))
    session = fs.open_session(ADA)
    print("session write:", brief(await session.write(path="/mine/../course/x.md", content="x")))
    print("session read:", brief(await session.read("/mine/../course/secret.md")))
    await session.close()
    shell = await fs.cli(
        "cd /mine; cat ../course/secret.md; echo s=$?; echo x > ../course/x.md; echo w=$?; ls ..; cat ../mine/note.md",
        authority=ADA,
    )
    print("shell stdout:", repr(shell.stdout))
    print("shell stderr:", repr(shell.stderr))


def sync_face() -> None:
    print("== sync face")
    fs = VirtualFileSystem()
    try:
        mine, course = RecorderStorage(name="mine"), RecorderStorage(name="course")
        fs.add_mount(mine, "/mine")
        fs.add_mount(course, "/course", permissions="read")
        print("sync write into:", brief(fs.write(path="/mine/../course/x.md", content="x")), len(course.calls))
    finally:
        fs.close()


if __name__ == "__main__":
    asyncio.run(read_only_sibling())
    asyncio.run(no_grant())
    sync_face()
