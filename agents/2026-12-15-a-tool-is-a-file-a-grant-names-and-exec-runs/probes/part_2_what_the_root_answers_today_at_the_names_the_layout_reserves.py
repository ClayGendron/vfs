"""What the root answers on this branch at ``/bin``, ``/mcp``, ``/trash``, ``/dev``, ``/tmp``, ``/home`` and ``/proc``.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_2_what_the_root_answers_today_at_the_names_the_layout_reserves.py

It drives the public API as it is, on the default in-memory file system with a second storage mounted at
``/data``. Nothing is asserted: the output is the finding. The questions are the ones a root laid out with
Unix names has to answer first: whether each name is ordinary today, how a deleted file of each mount is
addressed, whether a path's length is counted inside its mount or from the root, what a mutation does at a
directory that holds a mount, and what a line of the shell knows of ``/dev``, ``HOME`` and ``PATH``.
"""

from __future__ import annotations

import asyncio
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal
from vfs.paths import MAX_PATH_LENGTH, MAX_STORED_PATH_LENGTH, Path

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
NAMES = ("bin", "mcp", "trash", "dev", "tmp", "home", "proc")


def answer(result: Any) -> str:
    """One line for any answer: success, its failures and warnings, and the paths of its rows."""
    errors = [(str(error.kind), str(error.path), error.message) for error in getattr(result, "errors", ())]
    parts = [f"success={result.success}"]
    if errors:
        parts.append(f"errors={errors}")
    if getattr(result, "rows", None) is not None:
        parts.append(f"paths={[str(getattr(row, 'path', row)) for row in result.rows]}")
    return ", ".join(parts)


def ran(run: Any) -> str:
    """One line for a line of the shell: its status and its two streams."""
    return f"status={run.exit_code}, stdout={run.stdout!r}, stderr={run.stderr!r}"


async def the_names_today(fs: AsyncVirtualFileSystem) -> None:
    print("## Each reserved name, before anything is stored there\n")
    listed = await fs.ls("/", authority=SYSTEM)
    print(f"- ls / as the system: {answer(listed)}")
    for name in NAMES:
        found = await fs.stat(f"/{name}", authority=SYSTEM)
        print(f"- stat /{name}: {answer(found)}")
    print("\n## Each reserved name, as a place to write\n")
    for name in NAMES:
        wrote = await fs.write(entries=[Entry(path=Path(f"/{name}/x.md"), content="x\n")], parents=True, authority=SYSTEM)
        print(f"- write /{name}/x.md with parents: {answer(wrote)}")
    listed = await fs.ls("/", authority=SYSTEM)
    print(f"- ls / afterwards: {answer(listed)}")
    for path in ("/data/bin/x.md", "/data/trash/x.md"):
        wrote = await fs.write(entries=[Entry(path=Path(path), content="x\n")], parents=True, authority=SYSTEM)
        print(f"- write {path} with parents: {answer(wrote)}")
    for path in ("/.vfs/x.md", "/data/.vfs/x.md", "/docs/.vfs/x.md"):
        wrote = await fs.write(path=path, content="x\n", parents=True, authority=SYSTEM)
        print(f"- write {path} with parents: {answer(wrote)}")


async def the_trash_of_two_mounts(fs: AsyncVirtualFileSystem) -> None:
    print("\n## How a deleted file of each mount is addressed\n")
    for path in ("/docs/a.md", "/data/c.md", "/data/deep/d.md"):
        gone = await fs.delete(path, authority=SYSTEM)
        print(f"- delete {path}: {answer(gone)}")
    for path in ("/.vfs/trash", "/data/.vfs/trash", "/.vfs/trash/data", "/.vfs", "/data/.vfs"):
        listed = await fs.ls(path, authority=SYSTEM)
        print(f"- ls {path}: {answer(listed)}")
    for path in ("/.vfs/trash/docs/a.md", "/data/.vfs/trash/c.md", "/.vfs/trash/data/c.md"):
        found = await fs.stat(path, authority=SYSTEM)
        print(f"- stat {path}: {answer(found)}")
    for scope in (None, ("/.vfs/trash",), ("/data/.vfs/trash",), ("/.vfs/trash", "/data/.vfs/trash")):
        matched = await fs.glob("**/*.md", paths=scope, authority=SYSTEM)
        print(f"- glob **/*.md scoped to {scope}: {answer(matched)}")
    back = await fs.restore("/data/.vfs/trash/c.md", authority=SYSTEM)
    print(f"- restore /data/.vfs/trash/c.md: {answer(back)}")
    emptied = await fs.destroy(authority=SYSTEM)
    print(f"- destroy with no path: {answer(emptied)}")
    for path in ("/.vfs/trash", "/data/.vfs/trash"):
        listed = await fs.ls(path, authority=SYSTEM)
        print(f"- ls {path} after it: {answer(listed)}")


async def a_mutation_over_a_mount(fs: AsyncVirtualFileSystem) -> None:
    print("\n## A mutation at a directory that holds a mount\n")
    inner = InMemoryStorage()
    await fs.write(entries=[Entry(path=Path("/top/e.md"), content="e\n")], parents=True, authority=SYSTEM)
    added = await fs.add_mount(inner, "/top/inner", authority=SYSTEM)
    print(f"- add_mount at /top/inner: {answer(added) if hasattr(added, 'success') else added}")
    await fs.write(entries=[Entry(path=Path("/top/inner/f.md"), content="f\n")], authority=SYSTEM)
    listed = await fs.ls("/top", authority=SYSTEM)
    print(f"- ls /top: {answer(listed)}")
    gone = await fs.delete("/top", authority=SYSTEM)
    print(f"- delete /top, cascade: {answer(gone)}")
    for path in ("/top/inner/f.md", "/top/e.md"):
        found = await fs.stat(path, authority=SYSTEM)
        print(f"- stat {path} afterwards: {answer(found)}")


async def the_length_of_a_path(fs: AsyncVirtualFileSystem) -> None:
    print("\n## Whether a path's length is counted inside its mount or from the root\n")
    print(f"- MAX_PATH_LENGTH={MAX_PATH_LENGTH}, MAX_STORED_PATH_LENGTH={MAX_STORED_PATH_LENGTH}")
    for total in (MAX_STORED_PATH_LENGTH, MAX_STORED_PATH_LENGTH + 1, MAX_STORED_PATH_LENGTH + len("/data")):
        segments = "/data"
        while len(segments) + 201 < total:
            segments += "/" + "s" * 200
        path = segments + "/" + "f" * (total - len(segments) - 1)
        wrote = await fs.write(entries=[Entry(path=Path(path), content="x\n")], parents=True, authority=SYSTEM)
        errors = [(str(error.kind), error.message) for error in wrote.errors]
        print(f"- write of a path of {len(path)} bytes beneath /data, {len(path) - len('/data')} inside the mount: success={wrote.success}, errors={errors}")


async def a_line_of_the_shell(fs: AsyncVirtualFileSystem) -> None:
    print("\n## What a line knows of /dev, HOME and PATH\n")
    lines = (
        "echo $HOME; echo $PATH; pwd",
        "cd ~ && pwd",
        "echo hidden > /dev/null; echo $?",
        "cat < /dev/stdin",
        "cat /dev/null; echo $?",
        "ls /dev",
        "echo out > /dev/stdout; echo err > /dev/stderr",
        "ls /",
    )
    for line in lines:
        run = await fs.cli(line, stdin=b"given\n", authority=ANN)
        print(f"- `{line}` as ann: {ran(run)}")
    found = await fs.stat("/dev/null", authority=SYSTEM)
    print(f"- stat /dev/null through the face: {answer(found)}")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    mounted = InMemoryStorage()
    try:
        await fs.add_mount(mounted, "/data", authority=SYSTEM)
        await the_names_today(fs)
        entries = [
            Entry(path=Path("/docs/a.md"), content="# A\n"),
            Entry(path=Path("/data/c.md"), content="# C\n"),
            Entry(path=Path("/data/deep/d.md"), content="# D\n"),
        ]
        wrote = await fs.write(entries=entries, parents=True, authority=SYSTEM)
        print(f"\nwrote three files: success={wrote.success}")
        await the_trash_of_two_mounts(fs)
        await a_mutation_over_a_mount(fs)
        await the_length_of_a_path(fs)
        await a_line_of_the_shell(fs)
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
