"""What the stored-script arm reads and asks today: a text body holding a NUL or a long first line, and the policy steps.

Run in the vfs project environment:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

A. Whether a body written as text may hold a NUL byte, and what the arm answers for one on the #! line.
B. A #! line of 200,000 bytes: what the arm answers and how many bytes of the line its words echo.
C. Every step a recording policy is shown for one exec of a stored shell script, in order.
It counts and prints; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, Step, policy


def show(run) -> str:
    errs = [(e.kind.value, e.message[:160], len(e.message)) for e in run.errors]
    return f"{run.exit_code} errors={errs} stdout={run.stdout.strip()[:80]!r}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    alice = Authority.of(Principal("alice"))
    system = Authority.system()
    await fs.write(path="/work/keep", content="x\n", parents=True, authority=system)
    assert (await fs.set_posture("/", "none", authority=system)).success
    assert (await fs.grant("/work", "alice", "read_write", authority=system)).success

    print("A. a text body with a NUL on the #! line")
    wrote = await fs.write(path="/work/n", content="#!/usr/bin/perl -w\x00x\necho ran\n", executable=True, authority=alice)
    print("  write success:", wrote.success, [(e.kind.value, e.message) for e in wrote.errors])
    if wrote.success:
        got = await fs.read("/work/n", authority=alice)
        row = got.rows[0]
        print("  stored source:", row.source, "NUL kept:", "\x00" in (row.content or ""))
        print("  exec:", show(await fs.exec("/work/n", cwd="/work", authority=alice)))
    wrote = await fs.write(path="/work/n2", content="#!/bin/bash\x00\necho ran\n", executable=True, authority=alice)
    print("  '#!/bin/bash<NUL>' write:", wrote.success)
    if wrote.success:
        print("  exec:", show(await fs.exec("/work/n2", cwd="/work", authority=alice)))

    print("B. a #! line of 200,000 bytes")
    long_line = "#!/usr/bin/perl " + "-" + "w" * 200_000
    await fs.write(path="/work/l", content=long_line + "\necho ran\n", executable=True, authority=alice)
    print("  exec:", show(await fs.exec("/work/l", cwd="/work", authority=alice)))
    long_interp = "#!/usr/bin/" + "p" * 200_000
    await fs.write(path="/work/l2", content=long_interp + "\necho ran\n", executable=True, authority=alice)
    print("  long interpreter exec:", show(await fs.exec("/work/l2", cwd="/work", authority=alice)))

    print("C. the steps a recording policy is shown for one exec of a stored shell script")
    seen: list[str] = []

    @policy
    async def record(step: Step) -> Decision:
        seen.append(f"{type(step).__name__} {getattr(step, 'path', '')} args={getattr(step, 'args', None)!r}")
        return Decision.allow()

    fs.add_policy(record)
    await fs.write(path="/work/sh", content="#!/bin/bash\necho hi\n", executable=True, authority=alice)
    seen.clear()
    print("  exec:", show(await fs.exec("/work/sh", cwd="/work", authority=alice)))
    print("  steps:", seen)

    await fs.close()


asyncio.run(main())
