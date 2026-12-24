"""Whether every entry a walk from `/` meets answers a listing and a `stat`, as `bun test` with no files at `cwd` `/` needs.

`walkFiles` lists a folder, then `lstat`s every entry, and recurses; one throw ends the walk before any test file
runs (READ, wasiverse `guests/js/c/bootstrap.js:919-929`, `:1139-1150`). The program has never run here, so this
probe walks the same way with vfs's own verbs, `ls` and `stat`, as `alice` under the posture `none` at `/`, and
prints each refusal it meets. A program's provider answers a reserved path as the caller's verb does (part 3
decision 25), so a refusal here is the errno the walk would meet there.

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It prints what each call answers; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal


async def walk(fs: AsyncVirtualFileSystem, who: Authority, folder: str, seen: list[str], refused: list[str]) -> None:
    listed = await fs.ls(folder, authority=who)
    if listed.errors:
        refused.append(f"ls {folder}: {[e.kind.value for e in listed.errors]}")
        return
    for row in listed.rows:
        st = await fs.stat(row.path, authority=who)
        if st.errors:
            refused.append(f"stat {row.path}: {[e.kind.value for e in st.errors]}")
            continue
        seen.append(f"{row.path} {row.kind}")
        if str(row.kind).endswith("directory") and len(seen) < 400:
            await walk(fs, who, row.path, seen, refused)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    alice = Authority.of(Principal("alice"))
    bob = Authority.of(Principal("bob"))
    system = Authority.system()
    await fs.write(path="/shared/readme.md", content="x\n", parents=True, authority=system)
    await fs.write(path="/private/secret.txt", content="s\n", parents=True, authority=system)
    assert (await fs.set_posture("/", "none", authority=system)).success
    for who in ("alice", "bob"):
        assert (await fs.grant("/shared", who, "read_write", authority=system)).success
    await fs.write(path="/shared/gone.spec.js", content="console.log('gone')\n", authority=bob)
    await fs.delete("/shared/gone.spec.js", authority=bob)
    seen: list[str] = []
    refused: list[str] = []
    await walk(fs, alice, "/", seen, refused)
    print("A. entries the walk from / met:", len(seen))
    for line in seen:
        print("   ", line)
    print("B. refusals the walk met:", len(refused))
    for line in refused:
        print("   ", line)
    await fs.close()


asyncio.run(main())
