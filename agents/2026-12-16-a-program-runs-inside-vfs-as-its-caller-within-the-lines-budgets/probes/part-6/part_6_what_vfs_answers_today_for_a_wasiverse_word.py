"""What vfs answers today, on this branch, for a wasiverse word: exec, stat, a line, input, add_tool, and the system actor at a stored script.

Run in the vfs project environment, which has no wasiverse:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It prints what each call answers; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, tool
from vfs.shell.unavailable import UNKNOWN_PROGRAMS

WORDS = (
    "python python3 js node bun qjs perl jq jaq awk utils comm paste readlink realpath ln du df yes "
    "md5sum sha256sum base64 diff cmp rev column less sqlite3 rg ripgrep sed"
).split()


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    alice = Authority.of(Principal("alice"))
    print("A. the 31 words:", len(WORDS), "of which in the hint table:", sorted(w for w in WORDS if w in UNKNOWN_PROGRAMS))

    run = await fs.exec("/bin/jq", [".a"], stdin=b'{"a": 1}', authority=alice)
    print("B. exec /bin/jq:", run.exit_code, [e.kind for e in run.errors])
    st = await fs.stat("/bin/jq", authority=alice)
    print("C. stat /bin/jq:", [e.kind for e in st.errors], len(st.rows))
    print("D. exec_takes_input /bin/jq:", await fs.exec_takes_input("/bin/jq", [".a"], authority=alice))

    for line in ("echo '{}' | jq .", "python3 -c 1", "rev /dev/null", "sed -n 1p /dev/null; echo sed=$?"):
        run = await fs.cli(line, authority=alice)
        print("E. line", repr(line), "->", run.exit_code, repr(run.stderr.strip()), repr(run.stdout.strip()))

    @tool
    def jq(text: str) -> str:
        """A host's tool named as a wasiverse word."""
        return text

    try:
        fs.add_tool(jq)
        print("F. add_tool named jq: taken; tools", [t.name for t in fs.tools()])
    except ValueError as exc:
        print("F. add_tool named jq:", exc)

    @tool
    def sed(text: str) -> str:
        """A host's tool named as the shell's sed."""
        return text

    try:
        fs.add_tool(sed)
        print("G. add_tool named sed: taken")
    except ValueError as exc:
        print("G. add_tool named sed:", exc)

    await fs.write("/work/s.sh", content="#!/bin/bash\necho hi\n", executable=True, parents=True, authority=Authority.system())
    run = await fs.exec("/work/s.sh", authority=Authority.system())
    print("H. exec of a stored script as the system actor:", run.exit_code, [str(e) for e in run.errors])
    await fs.close()


asyncio.run(main())
