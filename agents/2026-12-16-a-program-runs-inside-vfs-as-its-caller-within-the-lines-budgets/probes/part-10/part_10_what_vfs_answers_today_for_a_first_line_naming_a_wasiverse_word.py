"""What vfs answers today, on this branch, for a stored script whose #! line names a wasiverse word.

Run in the vfs project environment, which has no wasiverse:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

Each first line is stored at /work/s with and without the executable bit, and run four ways: a direct
exec, and a line typing ./s, /work/s and s found on PATH. It prints each answer; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal

LINES = (
    "#!/usr/bin/env python3",
    "#!/bin/python3",
    "#!/usr/bin/python3 -u",
    "#!/usr/bin/perl -w",
    "#!/usr/bin/awk -f",
    "#!/usr/bin/env node",
    "#!/usr/bin/env -S python3 -u",
    "#!/usr/bin/python3.15",
    "#!/usr/bin/jq -f",
    "#!/bin/sed -f",
    "#!/usr/bin/python3\r",
    "#!/bin/bash",
)


def show(run) -> str:
    errs = [(e.kind.value, e.message) for e in run.errors]
    return f"{run.exit_code} errors={errs} stdout={run.stdout.strip()!r} stderr={run.stderr.strip()!r}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    alice = Authority.of(Principal("alice"))
    bob = Authority.of(Principal("bob"))
    system = Authority.system()
    await fs.write(path="/work/keep", content="x\n", parents=True, authority=system)
    assert (await fs.set_posture("/", "none", authority=system)).success
    assert (await fs.grant("/work", "alice", "read_write", authority=system)).success
    for first in LINES:
        print(f"== {first!r}")
        for bit in (True, False):
            wrote = await fs.write(path="/work/s", content=f"{first}\necho shell-ran\n", executable=bit, authority=alice)
            assert wrote.success, wrote
            run = await fs.exec("/work/s", ["a"], cwd="/work", authority=alice)
            print(f"  bit={bit} exec:", show(run))
            if bit:
                for line in ("./s a", "/work/s a", "PATH=/work:/bin; s a"):
                    run = await fs.cli(f"cd /work; {line}", authority=alice)
                    print(f"  bit={bit} line {line!r}:", run.exit_code, repr(run.stderr.strip()), repr(run.stdout.strip()))
    print("== a caller who holds list and not read at a script with the bit, '#!/usr/bin/env python3'")
    await fs.write(path="/work/s", content="#!/usr/bin/env python3\nprint(1)\n", executable=True, authority=alice)
    assert (await fs.grant("/work/s", "bob", "list", authority=system)).success
    print("  bob exec:", show(await fs.exec("/work/s", cwd="/work", authority=bob)))
    print("  bob read:", [(e.kind.value, e.message) for e in (await fs.read("/work/s", authority=bob)).errors])
    print("== a body written as bytes, '#!/usr/bin/perl -w'")
    await fs.write(path="/work/s", data=b"#!/usr/bin/perl -w\nprint 1;\n", executable=True, authority=alice)
    print("  exec:", show(await fs.exec("/work/s", cwd="/work", authority=alice)))
    print("== a body over source_bytes, '#!/usr/bin/python3' and 1,100,000 bytes")
    await fs.write(path="/work/s", content="#!/usr/bin/python3\n" + "#" * 1_100_000 + "\n", executable=True, authority=alice)
    print("  exec:", show(await fs.exec("/work/s", cwd="/work", authority=alice)))
    await fs.close()


asyncio.run(main())
