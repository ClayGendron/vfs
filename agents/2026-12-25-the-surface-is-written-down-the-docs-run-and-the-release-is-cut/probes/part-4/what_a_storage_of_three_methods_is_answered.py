"""Mount a storage that has `stat`, `ls` and `read` and nothing else, and print what each call is answered.

Run on the checkout it shows today's refusal. Run with PYTHONPATH at a regrouped copy's `src` it shows the design.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, EntryRow, Path, Principal
import vfs.storage
from vfs.ops import ALL_OPS
from vfs.results import ErrorKind, Rows, classified

FILES = {"/guide/start.md": "Start here.\n", "/notes.md": "One note.\n"}
FOLDERS = {"/", "/guide"}
SYSTEM = Authority.system()


class SnapshotStorage:
    """Two files in memory, read and listed and nothing more."""

    name = "snapshot"
    description = "Two files in memory"

    def __init__(self, declared: frozenset[str] = frozenset({"stat", "ls", "read"})) -> None:
        self.declared = declared
        self.calls: list[str] = []

    def capabilities(self) -> frozenset[str]:
        return self.declared

    def _row(self, path: str, *, body: bool = False) -> EntryRow:
        if path in FOLDERS:
            return EntryRow(path=Path(path), kind="directory")
        return EntryRow(path=Path(path), kind="file", content=FILES[path] if body else None)

    def _answer(self, op: str, path: Path | None, paths: Any, *, body: bool = False) -> Rows[EntryRow]:
        self.calls.append(op)
        asked = [str(p) for p in ([path] if path is not None else paths or ["/"])]
        known = [p for p in asked if p in FILES or p in FOLDERS]
        errors = [classified(ErrorKind.not_found, Path(p)) for p in asked if p not in known]
        if op == "ls":
            all_paths = sorted({*FILES, *FOLDERS} - {"/"})
            known = [p for p in all_paths for parent in known if (p.rpartition("/")[0] or "/") == parent]
        return Rows[EntryRow](ops=(op,), rows=[self._row(p, body=body) for p in known], errors=errors)

    async def stat(self, *, path=None, paths=None, columns=None, authority=None) -> Rows[EntryRow]:
        return self._answer("stat", path, paths)

    async def ls(self, *, path=None, paths=None, columns=None, authority=None) -> Rows[EntryRow]:
        return self._answer("ls", path, paths)

    async def read(self, *, path=None, paths=None, columns=None, authority=None) -> Rows[EntryRow]:
        return self._answer("read", path, paths, body=True)


def said(answer: Any) -> str:
    errors = [(e.kind, str(e.path), e.severity.value, e.message) for e in answer.errors]
    rows = [str(row.path) for row in getattr(answer, "rows", ()) if not str(row.path).startswith("/bin/")]
    return f"success={answer.success} rows={rows} errors={errors}"


async def main() -> None:
    regrouped = hasattr(vfs.storage, "SupportsFileRead")
    print(f"# What a storage of three methods is answered, on the {'regrouped copy' if regrouped else 'checkout'}\n")
    storage = SnapshotStorage()
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mount(storage, "/docs", authority=SYSTEM)
    except TypeError as exc:
        print(f"- add_mount raises TypeError: {exc}")
        await fs.close()
        return
    print("- add_mount: mounted; caps", sorted(next(m for m in fs.mounts() if str(m.path) == "/docs").caps))
    for label, call in (
        ("ls /docs", lambda: fs.ls("/docs", authority=SYSTEM)),
        ("read /docs/guide/start.md", lambda: fs.read("/docs/guide/start.md", authority=SYSTEM)),
        ("stat /docs/none", lambda: fs.stat("/docs/none", authority=SYSTEM)),
        ("tree /docs", lambda: fs.tree("/docs", authority=SYSTEM)),
        ("tree /", lambda: fs.tree("/", authority=SYSTEM)),
        ("glob **/*.md in /docs", lambda: fs.glob("**/*.md", paths=["/docs"], authority=SYSTEM)),
        ("write /docs/x.md", lambda: fs.write(path="/docs/x.md", content="x", authority=SYSTEM)),
    ):
        storage.calls.clear()
        answer = await call()
        print(f"- {label}: {said(answer)}; storage calls {storage.calls}")
    for line in ("cat /docs/notes.md", "find /docs -name '*.md'", "ls -R /docs", "tree /docs"):
        storage.calls.clear()
        run = await fs.cli(line, authority=Authority.of(Principal("ada")))
        print(
            f"- cli {line!r}: exit {run.exit_code} stdout {run.stdout!r} stderr {run.stderr!r} errors {[e.message for e in run.errors]}; {dict(Counter(storage.calls))}"
        )
    await fs.close()

    fs = AsyncVirtualFileSystem(storage=SnapshotStorage())
    print("- as the root storage: capabilities", sorted(fs.capabilities()))
    print("  ls /:", said(await fs.ls("/", authority=SYSTEM)))
    print("  tree /:", said(await fs.tree("/", authority=SYSTEM)))
    await fs.close()

    lying = SnapshotStorage(ALL_OPS)
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(lying, "/docs", authority=SYSTEM)
    lying.calls.clear()
    print("- declares every op and has three, tree /docs:", said(await fs.tree("/docs", authority=SYSTEM)), lying.calls)
    await fs.close()


asyncio.run(main())
