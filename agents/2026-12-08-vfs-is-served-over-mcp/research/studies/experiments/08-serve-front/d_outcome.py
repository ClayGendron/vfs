"""What a line that a caller may not run in full carries in its errors: the kinds the log record's outcome is read from.

Run from the repository root: uv run --no-sync python <this file>
"""

import asyncio
from vfs import AsyncVirtualFileSystem, Authority, Principal

async def main():
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    r = await fs.write(path="/a/secret.md", content="x\n", parents=True, authority=system)
    print("write", r.success)
    await fs.set_posture("/", "none", authority=system)
    grace = Authority.on_behalf_of({Principal("grace")}, actor=Principal("service:mcp", kind="service"))
    for who, name in ((grace, "grace"), (Authority.anonymous(), "anon")):
        for line in ("cat /a/secret.md", "echo hi > /a/new.md", "echo ok", "cat <", "false"):
            run = await fs.cli(line, authority=who)
            print(name, repr(line), "exit", run.exit_code, "success", run.success, [(str(e.kind), str(e.severity)) for e in run.errors], repr(run.stderr[:80]))
    print(grace.subject_names, grace.actor.sub)
    await fs.set_posture("/", "read", authority=system)
    run = await fs.cli("echo hi > /a/new.md", authority=grace)
    print("read posture write:", run.exit_code, run.success, [(str(e.kind), str(e.severity)) for e in run.errors], repr(run.stderr[:80]))
    await fs.close()

asyncio.run(main())
