"""What a walk of the tree under a working directory finds that the caller never named, as `bun test` with no files walks it.

`bun test` with no files lists every folder under `cwd` and runs each `*.test.*` and `*.spec.*` file it finds
(READ, wasiverse `guests/js/c/bootstrap.js:919-929`, `:1139-1150`). The JavaScript program has never run here,
so this probe asks vfs alone what such a walk sees: through `find`, as `alice`, files another caller stored
in a folder they share, a deleted one under `/trash`, and a name holding `node:` that a bare import reads at
`b79f2eb` (READ, `bootstrap.js:1059-1065`, `:1079`).

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It prints what each call answers; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    alice = Authority.of(Principal("alice"))
    bob = Authority.of(Principal("bob"))
    system = Authority.system()
    await fs.write(path="/shared/readme.md", content="x\n", parents=True, authority=system)
    assert (await fs.set_posture("/", "none", authority=system)).success
    for who in ("alice", "bob"):
        assert (await fs.grant("/shared", who, "read_write", authority=system)).success
    wrote = await fs.write(path="/shared/lib/planted.test.js", content="console.log('bob')\n", parents=True, authority=bob)
    print("A. bob stores /shared/lib/planted.test.js:", wrote.success)
    wrote = await fs.write(path="/shared/gone.spec.js", content="console.log('gone')\n", authority=bob)
    gone = await fs.delete("/shared/gone.spec.js", authority=bob)
    print("B. bob stores and deletes /shared/gone.spec.js:", wrote.success, gone.success)
    wrote = await fs.write(path="/shared/node:stream", content="console.log('as code')\n", authority=bob)
    print("C. bob stores /shared/node:stream:", wrote.success, [e.kind.value for e in wrote.errors])
    for line in ("cd /shared; find . -type f", "find / -name '*.test.*' -o -name '*.spec.*'", "ls -R /trash 2>&1 | head -20"):
        run = await fs.cli(line, authority=alice)
        print(f"D. alice: {line!r} ->", run.exit_code, repr(run.stdout.strip()), repr(run.stderr.strip()[:200]))
    await fs.close()


asyncio.run(main())
