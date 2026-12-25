"""Call every verb at the paths of a storage of three methods, and print the refusal and what the storage was asked.

Run with PYTHONPATH at a regrouped copy's `src`: the checkout refuses to mount the storage.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, EntryRow, InMemoryStorage, MountError, Path, Principal
from vfs.ops import ALL_OPS
from vfs.results import ErrorKind, Rows, classified

FILES = {
    "/guide/start.md": "Start here.\n",
    "/notes.md": "One note.\n",
    "/hello.sh": "echo hello\n",
    "/plain.sh": "echo plain\n",
}
FOLDERS = {"/", "/guide"}
SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
THREE = frozenset({"stat", "ls", "read"})


class SnapshotStorage:
    """Four files in memory, read and listed and nothing more. It records each call by name."""

    name = "snapshot"
    description = "Four files in memory"

    def __init__(self, declared: frozenset[str] = THREE) -> None:
        self.declared = declared
        self.calls: list[str] = []

    def capabilities(self) -> frozenset[str]:
        return self.declared

    def _row(self, path: str, *, body: bool = False) -> EntryRow:
        if path in FOLDERS:
            return EntryRow(path=Path(path), kind="directory")
        text = FILES[path]
        return EntryRow(
            path=Path(path),
            kind="file",
            size_bytes=len(text),
            content=text if body else None,
            executable=path == "/hello.sh",
        )

    def _answer(self, op: str, path: Path | None, paths: Any) -> Rows[EntryRow]:
        self.calls.append(op)
        asked = [str(p) for p in ([path] if path is not None else paths or ["/"])]
        known = [p for p in asked if p in FILES or p in FOLDERS]
        errors = [classified(ErrorKind.not_found, Path(p)) for p in asked if p not in known]
        if op == "ls":
            everything = sorted({*FILES, *FOLDERS} - {"/"})
            known = [p for p in everything for parent in known if (p.rpartition("/")[0] or "/") == parent]
        return Rows[EntryRow](ops=(op,), rows=[self._row(p, body=op == "read") for p in known], errors=errors)

    async def stat(self, *, path=None, paths=None, columns=None, authority=None) -> Rows[EntryRow]:
        return self._answer("stat", path, paths)

    async def ls(self, *, path=None, paths=None, columns=None, authority=None) -> Rows[EntryRow]:
        return self._answer("ls", path, paths)

    async def read(self, *, path=None, paths=None, columns=None, authority=None) -> Rows[EntryRow]:
        return self._answer("read", path, paths)


class WritesAndDoesNotCopy(InMemoryStorage):
    """A whole storage that declares every verb it has but `copy`."""

    def capabilities(self) -> frozenset[Any]:
        return super().capabilities() - {"copy"}


class WritesAndHasNoTree(InMemoryStorage):
    """A whole storage that declares every verb it has but `tree`."""

    def capabilities(self) -> frozenset[Any]:
        return super().capabilities() - {"tree"}


def said(answer: Any) -> str:
    errors = [(e.kind.value, str(e.path), e.severity.value, e.message) for e in answer.errors]
    rows = [str(row.path) for row in getattr(answer, "rows", ()) if not str(row.path).startswith("/bin/")]
    return f"success={answer.success} rows={rows} errors={errors}"


async def main() -> None:
    thin, other = SnapshotStorage(), WritesAndDoesNotCopy()
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(thin, "/docs", authority=SYSTEM)
    await fs.add_mount(other, "/other", authority=SYSTEM)
    note, new = "/docs/notes.md", "/docs/new.md"
    calls: dict[str, Any] = {
        "write": lambda a: fs.write(path=new, content="x", authority=a),
        "mkdir": lambda a: fs.mkdir("/docs/d", authority=a),
        "delete": lambda a: fs.delete(note, authority=a),
        "move": lambda a: fs.move(note, new, authority=a),
        "copy": lambda a: fs.copy(note, new, authority=a),
        "chmod": lambda a: fs.chmod(note, executable=True, authority=a),
        "glob": lambda a: fs.glob("**/*.md", paths=["/docs"], authority=a),
        "grep": lambda a: fs.grep("note", paths=["/docs"], authority=a),
        "search": lambda a: fs.search("note", paths=["/docs"], authority=a),
        "traverse": lambda a: fs.traverse("outbound", note, authority=a),
        "mkedge": lambda a: fs.mkedge(source=note, target="/docs/guide/start.md", edge_type="cites", authority=a),
        "rmedge": lambda a: fs.rmedge(source=note, target="/docs/guide/start.md", edge_type="cites", authority=a),
        "versions": lambda a: fs.versions(note, authority=a),
        "accept_body": lambda a: fs.accept_body(note, authority=a),
        "restore": lambda a: fs.restore(note, authority=a),
        "destroy": lambda a: fs.destroy("/trash/docs", authority=a),
        "grant": lambda a: fs.grant(note, "bob", "read", authority=a),
        "revoke": lambda a: fs.revoke(note, "bob", authority=a),
        "grants": lambda a: fs.grants(note, authority=a),
        "set_posture": lambda a: fs.set_posture(note, "read", authority=a),
        "add_member": lambda a: fs.add_member("group:g", "bob", path="/docs", authority=a),
        "remove_member": lambda a: fs.remove_member("group:g", "bob", path="/docs", authority=a),
        "tree": lambda a: fs.tree("/docs", authority=a),
        "edit": lambda a: fs.edit(note, "One", "Two", authority=a),
    }
    assert set(calls) == ALL_OPS - THREE - {"exec"}
    print("# Which verbs reach a storage that lacks them, on the regrouped copy\n")
    for who, authority in (("the system", SYSTEM), ("a named caller", ADA)):
        print(f"## Every verb but `exec`, called at the paths of a storage of three methods, by {who}\n")
        for op, call in calls.items():
            thin.calls.clear()
            answer = await call(authority)
            kinds = [e.kind.value for e in answer.errors]
            print(f"- {op}: success={answer.success} {kinds}; storage calls {thin.calls}")
        print()

    print("## The two verbs made of a read, and what stands beside them\n")
    for label, call in (
        ("exec /docs/hello.sh by a named caller", lambda: fs.exec("/docs/hello.sh", authority=ADA)),
        ("exec /docs/plain.sh, whose row has no executable bit", lambda: fs.exec("/docs/plain.sh", authority=ADA)),
        ("copy of a file from /docs to /", lambda: fs.copy(note, "/copied.md", authority=SYSTEM)),
        (
            "copy of a file from / into /other, which declares no copy",
            lambda: fs.copy("/copied.md", "/other/c.md", authority=SYSTEM),
        ),
        ("copy of a file within /other", lambda: fs.copy("/other/c.md", "/other/d.md", authority=SYSTEM)),
        ("copy of a file from / into /docs", lambda: fs.copy("/copied.md", new, authority=SYSTEM)),
        ("copy of a directory from /docs to /", lambda: fs.copy("/docs/guide", "/guide", authority=SYSTEM)),
        ("move of a file from /docs to /", lambda: fs.move(note, "/moved.md", authority=SYSTEM)),
    ):
        thin.calls.clear()
        answer = await call()
        ended = f"exit={answer.exit_code} stdout={answer.stdout!r} " if hasattr(answer, "exit_code") else ""
        print(f"- {label}: {ended}{said(answer)}; calls of the thin storage {dict(Counter(thin.calls))}")

    print("\n## `tree` where a mount lacks it\n")
    lying = SnapshotStorage(ALL_OPS)
    await fs.add_mount(lying, "/lying", authority=SYSTEM)
    await fs.mkdir("/other/deep", authority=SYSTEM)
    await fs.add_mount(WritesAndHasNoTree(), "/flat", authority=SYSTEM)
    await fs.write(path="/flat/a.md", content="a", authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(), "/flat/inner", authority=SYSTEM)
    await fs.write(path="/flat/inner/b.md", content="b", authority=SYSTEM)
    try:
        await fs.add_mount(InMemoryStorage(), "/docs/guide", authority=SYSTEM)
    except MountError as exc:
        print(f"- a mount beneath the storage of three methods: {exc}")
    for label, call in (
        ("tree / at a depth of 1", lambda: fs.tree("/", max_depth=1, authority=SYSTEM)),
        ("tree /", lambda: fs.tree("/", authority=SYSTEM)),
        ("tree /flat", lambda: fs.tree("/flat", authority=SYSTEM)),
        ("tree /trash", lambda: fs.tree("/trash", authority=SYSTEM)),
        ("tree /lying", lambda: fs.tree("/lying", authority=SYSTEM)),
    ):
        thin.calls.clear()
        lying.calls.clear()
        print(f"- {label}: {said(await call())}; thin {thin.calls}; declares it and lacks it {lying.calls}")
    await fs.close()


asyncio.run(main())
