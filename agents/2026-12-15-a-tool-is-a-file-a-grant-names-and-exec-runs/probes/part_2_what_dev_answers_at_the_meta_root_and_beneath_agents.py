"""What ``dev`` answers at ``/.vfs`` and beneath ``/.agents``, and what a WebAssembly header is sniffed as.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_2_what_dev_answers_at_the_meta_root_and_beneath_agents.py

It drives the public API of ``dev`` as it is, on the default in-memory file system with a second
database storage mounted at ``/data``, and prints one section a question. Nothing is asserted: the
output is the finding. The questions are the ones part 2's section "What the code does today"
answers: what ``stat``, ``ls``, ``tree`` and a scoped ``glob`` answer at a meta root, whole and a page
at a time, and to whom; whether a row can still be stored beneath it; what the two WebAssembly
headers are sniffed as; what ``/.agents`` still reserves; and where a skill's entries are projected.
"""

from __future__ import annotations

import asyncio
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal
from vfs.exceptions import ValidationError
from vfs.models.media import sniff_mime
from vfs.paths import Path, is_reserved_directory, parse_kind
from vfs.session_ids import check_session_id
from vfs.skills import Skill

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
ANONYMOUS = Authority.anonymous()
CORE_MODULE = b"\0asm\x01\x00\x00\x00"
COMPONENT = b"\0asm\x0d\x00\x01\x00"


def answer(result: Any) -> str:
    """One line for any answer: success, the kinds and paths of its failures, its rows and its next key."""
    failures = [(str(failure.kind), str(failure.path)) for failure in getattr(result, "failures", ())]
    parts = [f"success={result.success}"]
    if failures:
        parts.append(f"failures={failures}")
    rows = getattr(result, "rows", None)
    if rows is not None:
        parts.append(f"rows={[(str(row.path), row.kind) for row in rows]}")
    if getattr(result, "next_after", None) is not None:
        parts.append(f"next_after={result.next_after!r}")
    return ", ".join(parts)


async def reads(fs: AsyncVirtualFileSystem, who: Authority, name: str) -> None:
    for path in ("/.vfs", "/data/.vfs", "/.vfs/trash", "/.vfs/sessions"):
        stat = await fs.stat(path, authority=who)
        print(f"- stat {path} as {name}: {answer(stat)}")
    for path in ("/.vfs", "/data/.vfs"):
        listed = await fs.ls(path, authority=who)
        print(f"- ls {path} as {name}: {answer(listed)}")
        tree = await fs.tree(path, authority=who)
        print(f"- tree {path} as {name}: {answer(tree)}")
    paged = await fs.ls("/.vfs", limit=1, authority=who)
    print(f"- ls /.vfs limit=1 as {name}: {answer(paged)}")
    read = await fs.read("/.vfs", authority=who)
    print(f"- read /.vfs as {name}: {answer(read)}")
    globbed = await fs.glob("*", paths=("/.vfs",), authority=who)
    print(f"- glob * scoped to /.vfs as {name}: {answer(globbed)}")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    mounted = InMemoryStorage()
    try:
        await fs.add_mount(mounted, "/data", authority=SYSTEM)
        print("## What the read verbs answer at a meta root that stores nothing\n")
        await reads(fs, SYSTEM, "the system")
        await reads(fs, ANN, "ann")

        print(
            "\n## The same under a root posture of `none`, for a caller who holds nothing and a caller with no name\n"
        )
        posture = await fs.set_posture("/", "none", authority=SYSTEM)
        print(f"- set_posture / none: {answer(posture)}")
        for who, name in ((ANN, "ann"), (ANONYMOUS, "no name")):
            for path in ("/.vfs", "/.vfs/trash"):
                stat = await fs.stat(path, authority=who)
                print(f"- stat {path} as {name}: {answer(stat)}")
                listed = await fs.ls(path, authority=who)
                print(f"- ls {path} as {name}: {answer(listed)}")
        await fs.set_posture("/", "read_write", authority=SYSTEM)

        print("\n## Whether a face still stores a row beneath a meta root, and whether the storage itself does\n")
        for path in ("/.vfs/bin/x", "/data/.vfs/bin/x"):
            wrote = await fs.write(path=path, content="x", parents=True, authority=SYSTEM)
            print(f"- write {path} through the face: {answer(wrote)}")
        made = await fs.mkdir("/.vfs/other", authority=SYSTEM)
        print(f"- mkdir /.vfs/other through the face: {answer(made)}")
        entries = [Entry(path=Path("/.vfs/bin/x"), content="x")]
        direct = await mounted.write(entries=entries, parents=True, authority=SYSTEM)
        print(f"- write /.vfs/bin/x on the mounted storage itself: {answer(direct)}")
        for call in ("stat", "ls", "tree"):
            result = await getattr(fs, call)("/data/.vfs", authority=SYSTEM)
            print(f"- {call} /data/.vfs once a row is stored beneath it: {answer(result)}")
        paged = await fs.ls("/data/.vfs", limit=1, authority=SYSTEM)
        print(f"- ls /data/.vfs limit=1: {answer(paged)}")
        root = await fs.ls("/data", authority=SYSTEM)
        print(f"- ls /data: {answer(root)}")

        print("\n## What a WebAssembly header is sniffed as\n")
        print(f"- sniff_mime of a core module's eight bytes: {sniff_mime(CORE_MODULE)!r}")
        print(f"- sniff_mime of a component's eight bytes: {sniff_mime(COMPONENT)!r}")
        module = await fs.write(path="/m.wasm", data=CORE_MODULE + b"\x00" * 8, authority=SYSTEM)
        print(f"- write a core module as bytes at /m.wasm: {answer(module)}")
        row = await fs.stat("/m.wasm", columns=frozenset({"mime_type"}), authority=SYSTEM)
        print(f"- /m.wasm reads back the media type: {[r.mime_type for r in row.rows]}")

        print("\n## What `/.agents` still reserves\n")
        for path in ("/.agents", "/.agents/tools", "/.agents/tools/word_count", "/.agents/skills/pdf", "/.agents/x"):
            print(
                f"- {path}: is_reserved_directory={is_reserved_directory(Path(path))}, parse_kind={parse_kind(Path(path))!r}"
            )
        note = await fs.write(path="/.agents/tools/word_count/TOOL.md", content="x", parents=True, authority=SYSTEM)
        print(f"- write /.agents/tools/word_count/TOOL.md with parents: {answer(note)}")
        plain = await fs.write(path="/.agents/tools", content="x", authority=SYSTEM)
        print(f"- write a file at /.agents/tools: {answer(plain)}")
        for id in (".agents", ".vfs", ".git"):
            try:
                check_session_id(id)
                print(f"- check_session_id({id!r}): lawful")
            except ValidationError as refusal:
                print(f"- check_session_id({id!r}): refused, {refusal}")

        print("\n## Where a skill's entries are projected\n")
        skill = Skill(name="pdf-processing", description="Read a PDF.", instructions="Open the file.")
        for entry in skill.to_entries():
            print(f"- {entry.path} ({entry.kind})")
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
