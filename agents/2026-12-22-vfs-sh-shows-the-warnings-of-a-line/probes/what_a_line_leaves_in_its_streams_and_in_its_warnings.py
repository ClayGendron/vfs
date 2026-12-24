"""What `vfs sh` prints for a line today, beside the errors the line's `Run` holds, which it does not print.

Each line is run as `ann`, who may read `/ro` and write `/work`, and holds nothing at `/closed`. The output is written
by `_write_run_output` of `src/vfs/cli.py`, so the first two rows of each answer are what a terminal would show. Export
WASIVERSE_STORE and WASIVERSE_CACHE for a store that holds `perl` and `rg`, then:

    cd /home/user/vfs && timeout 180 uv run --no-sync python <this file>
"""

import asyncio
import io

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.cli import _write_run_output
from vfs.results.render import render_errors

LINES = [
    """perl -e 'unlink "/ro/f"; print "said\\n"'""",
    """perl -e 'unlink "/ro/f"; print "said\\n"' 2>/dev/null""",
    """perl -e 'unlink "/ro/f"' && echo saved""",
    "cat /absent",
    "cat /absent 2>/dev/null; echo on",
    "cat /closed/f 2>/dev/null; echo on",
    "echo x > /ro/f",
    "echo x > /ro/f 2>/dev/null; echo on",
    "rm /ro/f; echo on",
    "rm /ro/f 2>/dev/null || true",
    "test -f /absent || echo none",
    "grep -r x / >/dev/null 2>&1; echo on",
    "rg x / >/dev/null 2>&1; echo on",
]


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    system, ann = Authority.system(), Authority.of(Principal("ann"))
    for path in ("/ro/f", "/work/f", "/closed/f"):
        await fs.write(path=path, content="x\n", parents=True, authority=system)
    await fs.set_posture("/", "none", authority=system)
    await fs.set_posture("/bin", "read", authority=system)
    await fs.grant("/ro", "ann", "read", authority=system)
    await fs.grant("/work", "ann", "read_write", authority=system)
    for line in LINES:
        run = await fs.cli(line, cwd="/work", authority=ann)
        out, err = io.StringIO(), io.StringIO()
        _write_run_output(run, stdout=out, stderr=err)
        print(f"$ {line}\n  status {run.exit_code}, success {run.success}")
        print(f"  printed to stdout: {out.getvalue()!r}\n  printed to stderr: {err.getvalue()!r}")
        for text in render_errors(run.errors).splitlines():
            print(f"  held: {text}")
    await fs.close()


asyncio.run(main())
