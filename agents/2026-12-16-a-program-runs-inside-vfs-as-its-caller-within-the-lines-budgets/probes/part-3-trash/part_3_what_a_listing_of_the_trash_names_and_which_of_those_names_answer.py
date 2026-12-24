"""What a listing of `/trash` names, and which of those names answer a `stat` and a `read`.

A program's `readdir` hands the last name of each row of one `ls` (part 3 decision 14), and the program joins
that name to the folder it listed. This probe deletes a file at the root, a file below a folder and a folder
with a tree, then lists `/trash` and each folder under it, and asks for each row by its own path and by the
path a program would join.

    cd /home/user/vfs && timeout 60 uv run --no-sync python <this file>

It prints what each call answers; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    alice = Authority.of(Principal("alice"))
    system = Authority.system()
    await fs.write(path="/top.spec.js", content="t\n", authority=system)
    await fs.write(path="/shared/gone.spec.js", content="g\n", parents=True, authority=system)
    await fs.write(path="/shared/deep/a/one.txt", content="1\n", parents=True, authority=system)
    assert (await fs.grant("/", "alice", "read_write", authority=system)).success
    await fs.delete("/top.spec.js", authority=alice)
    await fs.delete("/shared/gone.spec.js", authority=alice)
    await fs.delete("/shared/deep", authority=alice, cascade=True)
    print("A. listings")
    for folder in ("/trash", "/trash/shared", "/trash/shared/deep", "/trash/shared/deep/a"):
        listed = await fs.ls(folder, authority=alice)
        rows = [(row.path, str(row.kind)) for row in listed.rows]
        print("    ls", folder, "->", rows, [e.kind.value for e in listed.errors])
    print("B. a row by its own path, and by the listed folder joined to its last name")
    for path in (
        "/trash/top.spec.js",
        "/trash/shared/gone.spec.js",
        "/trash/gone.spec.js",
        "/trash/shared/deep",
        "/trash/deep",
        "/trash/shared",
        "/trash/shared/deep/a/one.txt",
    ):
        st = await fs.stat(path, authority=alice)
        rd = await fs.read(path, authority=alice)
        print(
            "   ",
            path,
            "stat ->",
            [str(row.kind) for row in st.rows] or [e.kind.value for e in st.errors],
            "read ->",
            [row.content for row in rd.rows] or [e.kind.value for e in rd.errors],
        )
    await fs.close()


asyncio.run(main())
