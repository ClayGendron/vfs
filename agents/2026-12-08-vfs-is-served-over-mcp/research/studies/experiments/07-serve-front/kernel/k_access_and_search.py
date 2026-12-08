"""What a line of the shell does with grant, revoke and search, as three callers on a default file system.

Run from the repository root: uv run --no-sync python <this file>
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal

LOCAL = Principal("local_mcp", kind="service")


def caller(name: str) -> Authority:
    return Authority.on_behalf_of({Principal(name)}, actor=LOCAL)


async def show(fs: AsyncVirtualFileSystem, who: str, authority: Authority, line: str) -> None:
    run = await fs.cli(line, authority=authority)
    kinds = [f"{error.kind}/{error.severity}" for error in run.errors]
    print(f"{who:9} {line!r:34} exit {run.exit_code:3} kinds={kinds} stdout={run.stdout.strip()[:80]!r} stderr={run.stderr.strip()[:100]!r}")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    print("capabilities hold search:", "search" in fs.capabilities(), "| exec:", "exec" in fs.capabilities())
    await fs.write(path="/a/note.md", content="the quarterly budget is late\n", parents=True, authority=system)
    await fs.set_posture("/", "none", authority=system)
    await fs.grant("/a", "grace", "read_write", authority=system)
    await fs.grant("/a", "bob", "read", authority=system)
    grace, bob, anonymous = caller("grace"), caller("bob"), Authority.anonymous()

    print("-- a caller that holds read_write at /a")
    await show(fs, "grace", grace, "grant /a carol read")
    await show(fs, "grace", grace, "grants /a")
    await show(fs, "carol", caller("carol"), "cat /a/note.md")
    await show(fs, "grace", grace, "revoke /a carol")
    await show(fs, "carol", caller("carol"), "cat /a/note.md")
    print("-- a caller that holds read at /a")
    await show(fs, "bob", bob, "grant /a carol read")
    await show(fs, "bob", bob, "revoke /a grace")
    await show(fs, "grace", grace, "cat /a/note.md")
    print("-- the anonymous caller")
    await show(fs, "anonymous", anonymous, "grant /a carol read")
    print("-- search with no embedder")
    await show(fs, "grace", grace, "search budget")
    await show(fs, "grace", grace, "search --help | head -3")
    await fs.close()


asyncio.run(main())
