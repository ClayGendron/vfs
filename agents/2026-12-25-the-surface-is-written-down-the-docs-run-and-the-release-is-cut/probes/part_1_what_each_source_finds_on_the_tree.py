"""Ask the product, on an in-memory store, the question each source of this work asks. Prints states and counts."""

from __future__ import annotations

import asyncio
import inspect
from collections import UserList, deque

import vfs
import vfs.storage as storage_module
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.models.entry import Entry, EntryRow
from vfs.ops import ALL_OPS, AGENT_OPS, FRONT_METHODS, MANAGEMENT_METHODS


def said(label: str, value: object) -> None:
    print(f"- {label}: {value}")


async def asked(label: str, call: object) -> None:
    try:
        answer = await call  # type: ignore[misc]
    except BaseException as fault:
        said(label, f"RAISED {type(fault).__name__}: {str(fault)[:160]}")
        return
    said(label, f"success={answer.success} errors={[(e.kind, e.message[:110]) for e in answer.errors]}")


class Thin:
    """A backend with only the three point reads and its name."""

    name = "thin"
    description = None

    def capabilities(self) -> frozenset[str]:
        return frozenset({"read", "stat", "ls"})

    async def read(self, *a: object, **k: object) -> None: ...
    async def stat(self, *a: object, **k: object) -> None: ...
    async def ls(self, *a: object, **k: object) -> None: ...


async def main() -> None:
    said("vfs.__all__ names", len(vfs.__all__))
    said("vfs.storage.__all__", sorted(storage_module.__all__))
    said("ops, agent ops, management, front", (len(ALL_OPS), len(AGENT_OPS), len(MANAGEMENT_METHODS), sorted(FRONT_METHODS)))
    said("EntryRow fields", sorted(EntryRow.model_fields))
    said("Principal", inspect.signature(Principal))

    fs = AsyncVirtualFileSystem()
    ann = Authority.of(Principal("ann"))
    await fs.write(path="/a.md", content="one\none two\n")
    counted = await fs.grep("one", paths=("/a.md",), output_mode="count")
    said("str() of a grep count", repr(str(counted)))
    said("counts in the rows", [(str(row.path), row.count) for row in counted.rows])

    await asked("cli(authority='nobody')", fs.cli("ls /", authority="nobody"))  # type: ignore[arg-type]
    await asked("cli(3)", fs.cli(3))  # type: ignore[arg-type]
    await asked("cli(None)", fs.cli(None))  # type: ignore[arg-type]
    await asked("ls(authority='nobody')", fs.ls("/", authority="nobody"))  # type: ignore[arg-type]
    await asked("glob(paths=list)", fs.glob("*.md", paths=["/"]))
    await asked("glob(paths=UserList)", fs.glob("*.md", paths=UserList(["/"])))
    await asked("glob(paths=deque)", fs.glob("*.md", paths=deque(["/"])))
    await asked("glob(ext=UserList)", fs.glob("*", ext=UserList([".md"])))

    try:
        row = EntryRow(path="/a.md", flavour="ref")  # type: ignore[call-arg]
        said("EntryRow with an unknown keyword", f"built; holds it: {hasattr(row, 'flavour')}")
    except Exception as fault:
        said("EntryRow with an unknown keyword", type(fault).__name__)
    try:
        answer = vfs.Rows(ops=("ls",), row=[])  # type: ignore[call-arg]
        said("Rows with an unknown keyword", f"built; extra={answer.model_extra}")
    except Exception as fault:
        said("Rows with an unknown keyword", type(fault).__name__)
    try:
        Entry(path="/b.md", content="", entry_id="x")  # type: ignore[call-arg]
        said("Entry that names entry_id", "built")
    except Exception as fault:
        said("Entry that names entry_id", type(fault).__name__)
    try:
        said("Principal with a name", Principal("x", name="X"))  # type: ignore[call-arg]
    except Exception as fault:
        said("Principal with a name", f"{type(fault).__name__}: {fault}")

    await fs.grant("/", "ann", "read_write")
    await fs.write(path="/owned.md", content="x", authority=ann)
    row = (await fs.stat("/owned.md")).one()
    said("stat of an owned file, its mask", sorted(row.populated))
    said("ls -l prints", repr((await fs.cli("ls -l /owned.md")).stdout))
    said("stat prints", repr((await fs.cli("stat /owned.md")).stdout))
    try:
        await fs.add_mount(Thin(), "/thin")  # type: ignore[arg-type]
        said("a backend without tree", "mounts")
    except Exception as fault:
        said("a backend without tree", f"{type(fault).__name__}: {fault}")
    await fs.close()


asyncio.run(main())
