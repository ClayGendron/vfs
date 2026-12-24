"""What the tree answers today at a wasiverse word's path, and which wasiverse words the shell already names.

Run with ``uv run --no-sync python <this file>`` from the repository root. Written for the review of part 1.
It reads one file system in memory, prints what each call answered, and asserts nothing.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.shell.host import library_programs
from vfs.shell.programs import PROGRAMS
from vfs.shell.unavailable import UNKNOWN_PROGRAMS

WASIVERSE_WORDS = (
    "python python3 js node bun qjs perl jq jaq awk utils sqlite3 rg ripgrep sed "
    "base64 cmp column comm df diff du less ln md5sum paste readlink realpath rev sha256sum yes"
).split()


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    ann = Authority.of(Principal("ann"))
    system = Authority.system()
    library = set(library_programs())
    print(f"wasiverse words: {len(WASIVERSE_WORDS)}")
    print(f"library programs: {len(library)}; wasiverse words among them: {sorted(library & set(WASIVERSE_WORDS))}")
    print(f"host programs among them: {sorted(set(PROGRAMS) & set(WASIVERSE_WORDS))}")
    print(f"wasiverse words with a hint today: {sorted(set(UNKNOWN_PROGRAMS) & set(WASIVERSE_WORDS))}")
    for path in ("/bin/jq", "/bin/sed", "/work/x.py"):
        print(f"exec_takes_input({path}) as ann: {await fs.exec_takes_input(path, (), authority=ann)}")
    for who, name in ((ann, "ann"), (system, "system")):
        run = await fs.exec("/bin/jq", [".a"], stdin=b"{}", authority=who)
        print(f"exec /bin/jq as {name}: exit {run.exit_code} errors {[e.kind for e in run.errors]}")
        run = await fs.exec("/bin/sed", ["-n", "p"], stdin=b"x\n", authority=who)
        print(f"exec /bin/sed as {name}: exit {run.exit_code} errors {[e.kind for e in run.errors]}")
    run = await fs.cli("jq .a </dev/null; echo status=$?", authority=ann)
    print(f"line 'jq .a': stdout {run.stdout!r} stderr {run.stderr!r}")


asyncio.run(main())
