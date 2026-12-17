"""Shared test doubles for the base router test files.

Backend fakes satisfy the family protocols from ``vfs.storage`` (plus the
required identity members); the few FS doubles subclass
``vfs.base.AsyncVirtualFileSystem`` only to pre-wire a backend.  Mount-table
behavior is steered entirely through storage doubles — a mounted thing is
a storage, never a router.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, cast

from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Change, EdgeChange, EdgeRow, Entry, EntryRow, Node, Row, SearchHit
from vfs.paths import ObjectKind, Path
from vfs.results import (
    ANSWERS,
    ErrorKind,
    Grant,
    Grants,
    Graph,
    Membership,
    Outcome,
    ResultError,
    Rows,
    Run,
    Rungs,
    refused,
)
from vfs.storage import TransportError, storage_ops

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.ops import Op
    from vfs.pattern_matching import ScopeChannel
    from vfs.storage import ChangingCall, KeyedStorageCall

# The rights verbs that answer memberships, which name no path; the other four answer grants.
_MEMBER_OPS = frozenset({"add_member", "remove_member"})

# The globs a search passes to rank a storage's own rows alone, leaving the tools' manuals out.
NO_TOOLS = ("/bin/**", "/mcp/**")


def _failed(op: str, kind: ErrorKind, message: str, path: Path | None = None) -> Any:
    """A backend-composed failure — doubles have no router ``_error`` helper."""
    return refused(op, ResultError(kind=kind, message=message, path=path))


def answer_of(op: str, rows: Sequence[Row | Grant | Membership] = ()) -> Any:
    """An answer of the type *op* answers with, holding *rows*.

    A walk's answer holds the nodes and the edges among *rows* apart. A rights verb's holds the grants
    and the memberships among them, and leaves a field ``None`` when *rows* has none for it. Either
    refuses an item it has no place for. A program's answer and the bare ``Outcome`` hold nothing.
    """
    answer = ANSWERS[op]
    if issubclass(answer, Rows):
        return answer(ops=(op,), rows=rows)
    if answer is Graph:
        _refuse_strays(op, rows, (Node, EdgeRow))
        nodes = tuple(item for item in rows if isinstance(item, Node))
        return Graph(ops=(op,), nodes=nodes, edges=tuple(item for item in rows if isinstance(item, EdgeRow)))
    if answer is Grants:
        _refuse_strays(op, rows, (Grant, Membership))
        grants = tuple(item for item in rows if isinstance(item, Grant))
        members = tuple(item for item in rows if isinstance(item, Membership))
        return Grants(ops=(op,), grants=grants or None, members=members or None)
    return answer(ops=(op,))


def row_of(op: str, path: Path, **facts: Any) -> Any:
    """One item of the type *op* answers with, at *path*; an edge change runs from *path* to itself.

    A walk's item is a start, a node at depth ``0``. A rights verb's is a grant to ``echo`` whose prefix
    is *path*, or for the two member verbs a membership of ``echo``, which names no path.
    A program's answer holds no row, so for ``cli`` and ``exec`` this is the bare row :func:`answer_of` drops.
    A search hit's score is required, so one the caller does not give is ``0.0``.
    """
    answer = ANSWERS[op]
    if answer is Graph:
        node: dict[str, Any] = {"depth": 0, **facts}
        return Node(path=path, **node)
    if answer is Grants:
        if op in _MEMBER_OPS:
            member: dict[str, Any] = {"principal_id": "echo", "group_id": "group:echo", **facts}
            return Membership(**member)
        grant: dict[str, Any] = {"principal_id": "echo", "path_prefix": str(path), **facts}
        return Grant(**grant)
    if not issubclass(answer, Rows):
        return Row(path=path)
    row = cast("type[Rows[Any]]", answer).row_type()
    if row is EdgeChange:
        return EdgeChange(source=path, type="echo", target=path, status="created")
    if row is SearchHit:
        return SearchHit(path=path, **{"score": 0.0, **facts})
    return row(path=path, **facts)


def _refuse_strays(op: str, rows: Sequence[object], held: tuple[type, ...]) -> None:
    """Raise when *rows* holds an item the answer of *op* has no field for, which it would drop in silence."""
    strays = [type(item).__name__ for item in rows if not isinstance(item, held)]
    if strays:
        msg = f"the answer of {op} holds no {', '.join(sorted(set(strays)))}"
        raise TypeError(msg)


class RecorderStorage:
    """Full-family storage double: records every dispatch, answers success.

    The base backend double — one method per op, each two lines, so the
    object satisfies every family protocol. Each call's keywords are
    recorded whole, a pattern search's ``scope`` channel among them when
    the router sends one.  Subclasses override an op's
    behavior or ``_answer`` for a different canned reply.  *caps* narrows
    the declared capability set below the (full) derived one — the
    declared-policy knob for read-only-mount and skip tests.
    """

    def __init__(
        self,
        *,
        name: str = "recorder",
        description: str = "Recorder storage double",
        caps: frozenset[Op] | None = None,
        vid: bool = True,
        replay: bool = False,
        transfer_replace: str | None = None,
    ) -> None:
        self.name = name
        self.description = description
        self._caps = caps
        self._vid = vid
        self._replay = replay
        self._transfer_replace = transfer_replace
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.authorities: list[Authority | None] = []  # one per recorded call, in order
        self.trait_reads = 0
        self.replay_answer: Outcome | None = None
        # The filing each change through a session carried, kept apart so a call's keywords stay the caller's.
        self.filings: list[tuple[str, Any]] = []

    def capabilities(self) -> frozenset[Op]:
        return self._caps if self._caps is not None else storage_ops(self)

    def traits(self) -> dict[str, str]:
        """The ``vid`` trait unless *vid* was false, the record of changes, and optional ``replay`` and the rest."""
        self.trait_reads += 1
        declared = {"vid": "entry_version"} if self._vid else {}
        declared["session_changes"] = "recorded"
        if self._replay:
            declared["replay"] = "keyed"
        if self._transfer_replace is not None:
            declared["transfer_replace"] = self._transfer_replace
        return declared

    def _note(self, op: str, kwargs: dict[str, Any], authority: Authority | None) -> None:
        """Record one call: its keywords, its authority, and apart from them the filing a session's change carried."""
        if "filing" in kwargs:
            self.filings.append((op, kwargs.pop("filing")))
        self.calls.append((op, kwargs))
        self.authorities.append(authority)

    def _answer(self, op: str, kwargs: dict[str, Any], authority: Authority | None = None) -> Any:
        self._note(op, kwargs, authority)
        return answer_of(op)

    async def read(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("read", kwargs, authority)

    async def stat(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("stat", kwargs, authority)

    async def versions(self, *, authority: Authority | None = None, **kwargs: Any) -> Any:
        return self._answer("versions", kwargs, authority)

    async def ls(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("ls", kwargs, authority)

    async def tree(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("tree", kwargs, authority)

    async def glob(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("glob", kwargs, authority)

    async def grep(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("grep", kwargs, authority)

    async def search(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("search", kwargs, authority)

    async def write(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("write", kwargs, authority)

    async def edit(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("edit", kwargs, authority)

    async def delete(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("delete", kwargs, authority)

    async def restore(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("restore", kwargs, authority)

    async def destroy(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("destroy", kwargs, authority)

    async def mkdir(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("mkdir", kwargs, authority)

    async def move(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("move", kwargs, authority)

    async def copy(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("copy", kwargs, authority)

    async def chmod(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("chmod", kwargs, authority)

    async def traverse(self, *, authority: Authority | None = None, **kwargs: Any) -> Graph:
        return self._answer("traverse", kwargs, authority)

    async def mkedge(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("mkedge", kwargs, authority)

    async def rmedge(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("rmedge", kwargs, authority)

    async def exec(self, *, authority: Authority | None = None, **kwargs: Any) -> Outcome:
        return self._answer("exec", kwargs, authority)

    async def grant(self, *, authority: Authority | None = None, **kwargs: Any) -> Grants:
        return self._answer("grant", kwargs, authority)

    async def revoke(self, *, authority: Authority | None = None, **kwargs: Any) -> Grants:
        return self._answer("revoke", kwargs, authority)

    async def grants(self, *, authority: Authority | None = None, **kwargs: Any) -> Grants:
        return self._answer("grants", kwargs, authority)

    async def set_posture(self, *, authority: Authority | None = None, **kwargs: Any) -> Grants:
        return self._answer("set_posture", kwargs, authority)

    async def holds(self, *, authority: Authority | None = None, **kwargs: Any) -> Outcome:
        return self._answer("holds", kwargs, authority)

    async def rungs_at(self, *, paths: Sequence[Path], authority: Authority | None = None, **kwargs: Any) -> Rungs:
        self.calls.append(("rungs_at", {"paths": list(paths), **kwargs}))
        self.authorities.append(authority)
        return Rungs(ops=("rungs_at",), rungs={Path(p): "read_write" for p in dict.fromkeys(paths)})

    async def admits(self, call: ChangingCall, *, authority: Authority | None = None) -> Outcome:
        self._answer("admits", {"op": call.op, "call": call}, authority)
        return Outcome(ops=(call.op,))

    async def lookup_replay(
        self, call: KeyedStorageCall, *, request_key: str, authority: Authority | None = None
    ) -> Outcome | None:
        self.calls.append(("lookup_replay", {"op": call.op, "request_key": request_key, "call": call}))
        self.authorities.append(authority)
        return self.replay_answer

    async def add_member(self, *, authority: Authority | None = None, **kwargs: Any) -> Grants:
        return self._answer("add_member", kwargs, authority)

    async def remove_member(self, *, authority: Authority | None = None, **kwargs: Any) -> Grants:
        return self._answer("remove_member", kwargs, authority)

    async def accept_body(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        return self._answer("accept_body", kwargs, authority)


class ReadFamilyStorage:
    """The minimum viable backend — the read family plus the identity members."""

    name = "read-family"
    description = "Read-family-only storage double"

    def capabilities(self) -> frozenset[Op]:
        return storage_ops(self)

    async def read(self, **kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("read",), rows=[])

    async def stat(self, **kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("stat",), rows=[])

    async def ls(self, **kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=[])

    async def tree(self, **kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=[])


class BindableStorage(RecorderStorage):
    """Recorder whose stat/ls answer the bind-site probe: empty directory.

    ``bind`` proves the site is an existing empty directory before it
    commits; this double says yes for every path, so mount tests can bind
    without arranging stored rows first.
    """

    async def stat(self, *, path: Path | None = None, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        self.calls.append(("stat", {"path": path, **kwargs}))
        target = path if path is not None else Path("/")
        return Rows[EntryRow](ops=("stat",), rows=[EntryRow(path=target, kind="directory")])

    async def ls(self, *, path: Path | None = None, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        self.calls.append(("ls", {"path": path, **kwargs}))
        return Rows[EntryRow](ops=("ls",), rows=[])


class StrictWriteStorage(BindableStorage):
    """Bindable recorder whose ``write`` names its parameters and takes no other: a keyword it does not know raises."""

    async def write(  # ty: ignore[incompatible-method-override]
        self,
        *,
        entries: list[Entry],
        if_vids: Mapping[Path, str] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        authority: Authority | None = None,
    ) -> Rows[Any]:
        kwargs = {"entries": entries, "if_vids": if_vids, "if_absent": if_absent, "append": append, "parents": parents}
        return self._answer("write", kwargs, authority)


class CapCountingStorage(BindableStorage):
    """Bindable recorder counting ``capabilities()`` calls.

    ``.calls`` records op dispatches only, so the no-storage-I/O criteria
    need this separate spy to prove the snapshot is never re-taken.
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.capabilities_calls = 0

    def capabilities(self) -> frozenset[Op]:
        self.capabilities_calls += 1
        return super().capabilities()


class SuspendingProbeStorage(BindableStorage):
    """Bindable parent whose probe reads suspend once per call.

    The suspension is what opens the race window: ``bind``'s site probe
    yields to the loop mid-sequence, so a gathered read can land in the
    gap an unbind+bind pair leaves open — the contrast that proves
    ``update_mount`` has no such gap.
    """

    async def stat(self, **kwargs: Any) -> Rows[Any]:
        await asyncio.sleep(0)
        return await super().stat(**kwargs)

    async def ls(self, **kwargs: Any) -> Rows[Any]:
        await asyncio.sleep(0)
        return await super().ls(**kwargs)


class DictStorage(RecorderStorage):
    """Minimal storage backend: a path -> kind dict behind stat, ls, and mkdir.

    ``mkdir`` applies the POSIX site rule over the dict — the site must be
    free and every existing ancestor a directory — so mount-site tests can
    steer ``add_mount`` and ``bind`` through storage contents.  ``ls``
    answers the bind probe's emptiness check from the same dict.
    """

    def __init__(self, entries: dict[str, ObjectKind]) -> None:
        super().__init__(name="dict", description="Dict storage double")
        self._entries = entries

    async def mkdir(self, *, path: Path | None = None, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        assert path is not None
        self.calls.append(("mkdir", {"path": path, **kwargs}))
        if self._entries.get(str(path)) == "directory" and kwargs.get("exist_ok"):
            return Rows[Change](ops=("mkdir",), rows=[Change(path=path, kind="directory")])
        occupied = path in self._entries
        node = path.parent_dir
        while not occupied and node != "/":
            occupied = self._entries.get(node, "directory") != "directory"
            node = node.parent_dir
        if occupied:
            return _failed("mkdir", ErrorKind.exists, "storage contents conflict with that path", path=path)
        self._entries[str(path)] = "directory"
        return Rows[Change](ops=("mkdir",), rows=[Change(path=path, kind="directory", status="created")])

    async def ls(
        self,
        *,
        path: Path | None = None,
        authority: Authority | None = None,
        **kwargs: Any,
    ) -> Rows[Any]:
        self.calls.append(("ls", {"path": path, **kwargs}))
        base = str(path) if path is not None else "/"
        prefix = base.rstrip("/") + "/"
        rows = [
            EntryRow(path=Path(p), kind=kind)
            for p, kind in self._entries.items()
            if p.startswith(prefix) and "/" not in p[len(prefix) :]
        ]
        return Rows[EntryRow](ops=("ls",), rows=rows)

    async def stat(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        authority: Authority | None = None,
        **_: Any,
    ) -> Rows[Any]:
        wanted = [path] if path is not None else list(paths or ())
        rows = [EntryRow(path=Path(p), kind=self._entries[p]) for p in wanted if p in self._entries]
        if path is not None and not rows:
            return _failed("stat", ErrorKind.not_found, f"Not found: {path}", path=Path(path))
        return Rows[EntryRow](ops=("stat",), rows=rows)


class DictStorageFS(AsyncVirtualFileSystem):
    """Node holding a :class:`DictStorage` root entry."""

    def __init__(self, entries: dict[str, ObjectKind], **kwargs: Any) -> None:
        super().__init__(storage=DictStorage(entries), **kwargs)


class SpyCloseStorage(BindableStorage):
    """Backend counting how many times it was closed."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.close_count = 0

    async def close(self) -> None:
        self.close_count += 1


class BadCloseStorage(SpyCloseStorage):
    """Backend whose close always fails."""

    async def close(self) -> None:
        self.close_count += 1
        raise RuntimeError("boom")


class GatedCloseStorage(SpyCloseStorage):
    """Backend whose close parks on an event — a dispose the test can hold open."""

    def __init__(self, gate: asyncio.Event, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._gate = gate

    async def close(self) -> None:
        await self._gate.wait()
        await super().close()


class MeetsAtCloseStorage(SpyCloseStorage):
    """Backend whose close returns only once its partner's close has begun: two closed in turn never meet."""

    def __init__(self, here: asyncio.Event, there: asyncio.Event, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._here = here
        self._there = there

    async def close(self) -> None:
        self._here.set()
        await self._there.wait()
        await super().close()


class TransportFailStorage(RecorderStorage):
    """Wire-backend double whose every op raises ``TransportError`` — a dead peer."""

    def _answer(self, op: str, kwargs: dict[str, Any], authority: Authority | None = None) -> Any:
        self._note(op, kwargs, authority)
        msg = "peer is gone"
        raise TransportError(msg)


class SuspendingStorage(RecorderStorage):
    """Backend whose mkdir suspends, like a real DB round-trip.

    Every site accepts — the point is the suspension, which is what opens
    the race window the mount lock closes.  An optional *gate* holds the
    mkdir open until the test releases it.
    """

    def __init__(self, gate: asyncio.Event | None = None) -> None:
        super().__init__(name="suspending", description="Suspending storage double")
        self._gate = gate

    async def mkdir(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        if self._gate is not None:
            await self._gate.wait()
        else:
            await asyncio.sleep(0)
        return self._answer("mkdir", kwargs, authority)


class SuspendingStorageFS(AsyncVirtualFileSystem):
    """Node holding a :class:`SuspendingStorage` backend."""

    def __init__(self, *, gate: asyncio.Event | None = None, **kwargs: Any) -> None:
        super().__init__(storage=SuspendingStorage(gate), **kwargs)


class RunnerStorage(RecorderStorage):
    """Tool-catalog double: the read family plus ``exec``, recording calls.

    The generic-MCP-mount shape — declared capabilities pin the honest set
    (reads + exec) unless *caps* narrows it further. ``exec`` records the six
    keywords it is handed beside the authority, and answers *answer* when one
    is given, as it is, else an empty :class:`Run` of status 0.
    """

    def __init__(self, *, caps: frozenset[Op] | None = None, answer: Outcome | None = None, **kwargs: Any) -> None:
        wanted: frozenset[Op] = caps if caps is not None else frozenset({"read", "stat", "ls", "tree", "exec"})
        super().__init__(name=kwargs.pop("name", "runner"), caps=wanted, **kwargs)
        self._exec_answer = answer

    async def read(self, *, path: Path | None = None, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
        self.calls.append(("read", {"path": path, **kwargs}))
        target = path if path is not None else Path("/")
        return Rows[EntryRow](ops=("read",), rows=[EntryRow(path=target, kind="directory")])

    async def exec(
        self,
        *,
        path: Path | None = None,
        args: tuple[str, ...] = (),
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        authority: Authority | None = None,
        **kwargs: Any,
    ) -> Outcome:
        assert path is not None
        handed = {"path": path, "args": args, "arguments": arguments, "stdin": stdin, "cwd": cwd, "env": env}
        self.calls.append(("exec", handed))
        if self._exec_answer is not None:
            return self._exec_answer
        return Run(ops=("exec",))


class EchoStorage(RecorderStorage):
    """Recorder whose ops answer with one row, node or grant at a fixed local path; a program's answer holds none."""

    def __init__(self, echo_path: str = "/hit.md", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._echo_path = echo_path

    def _answer(self, op: str, kwargs: dict[str, Any], authority: Authority | None = None) -> Any:
        self._note(op, kwargs, authority)
        return answer_of(op, [row_of(op, Path(self._echo_path))])


class BindableEchoStorage(EchoStorage, BindableStorage):
    """Echo whose stat answers the bind probe — hosts nested mounts in tests."""


class ScopeSpyStorage(EchoStorage):
    """Echo backend recording the scope its grep receives: the composed globs, then any scope channel's roots."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.scopes: list[tuple[str, ...]] = []

    async def grep(
        self,
        *,
        globs: tuple[str, ...] = (),
        scope: ScopeChannel | None = None,
        authority: Authority | None = None,
        **kwargs: Any,
    ) -> Rows[Any]:
        roots = () if scope is None else tuple(str(root) for root in scope.roots)
        self.scopes.append((*globs, *roots))
        return self._answer("grep", {"globs": globs, "scope": scope, **kwargs})


class RecorderFS(AsyncVirtualFileSystem):
    """Node holding a recording backend; ``calls`` reads through to it."""

    def __init__(self, storage: RecorderStorage | None = None, **kwargs: Any) -> None:
        self.backend = storage if storage is not None else RecorderStorage()
        super().__init__(storage=self.backend, **kwargs)

    @property
    def calls(self) -> list[tuple[str, dict[str, Any]]]:
        return self.backend.calls


class EchoFS(RecorderFS):
    """Recorder node whose backend echoes one row per dispatch."""

    def __init__(self, echo_path: str = "/hit.md", storage: RecorderStorage | None = None, **kwargs: Any) -> None:
        super().__init__(storage=storage if storage is not None else EchoStorage(echo_path), **kwargs)


def _mutate(fs: AsyncVirtualFileSystem, op: str, base: str):
    """Invoke the mutating *op* against targets under *base* (no trailing slash)."""
    calls = {
        "write": lambda: fs.write(path=f"{base}/f.txt", content="x"),
        "edit": lambda: fs.edit(path=f"{base}/f.txt", old="a", new="b"),
        "delete": lambda: fs.delete(path=f"{base}/f.txt"),
        "restore": lambda: fs.restore(path=f"{base}/f.txt"),
        "destroy": lambda: fs.destroy(f"/trash{base}/f.txt"),
        "accept_body": lambda: fs.accept_body(f"{base}/f.txt", authority=Authority.system()),
        "mkdir": lambda: fs.mkdir(f"{base}/d"),
        "mkedge": lambda: fs.mkedge(source=f"{base}/a.py", target=f"{base}/b.py", edge_type="imports"),
        "rmedge": lambda: fs.rmedge(source=f"{base}/a.py", target=f"{base}/b.py", edge_type="imports"),
        "move": lambda: fs.move(src=f"{base}/a.txt", dest=f"{base}/b.txt"),
        "copy": lambda: fs.copy(src=f"{base}/a.txt", dest=f"{base}/b.txt"),
        "chmod": lambda: fs.chmod(f"{base}/f.txt", executable=True),
    }
    return calls[op]()


def _mutate_at_root(fs: AsyncVirtualFileSystem, op: str, target: str):
    """Invoke the mutating *op* with *target* (root or reserved) as its write target."""
    calls = {
        "write": lambda: fs.write(path=target, content="x"),
        "edit": lambda: fs.edit(path=target, old="a", new="b"),
        "delete": lambda: fs.delete(path=target),
        "restore": lambda: fs.restore(path=target),
        "destroy": lambda: fs.destroy(target),
        "accept_body": lambda: fs.accept_body(target, authority=Authority.system()),
        "mkdir": lambda: fs.mkdir(target),
        "mkedge": lambda: fs.mkedge(source=target, target="/b.py", edge_type="imports"),
        "rmedge": lambda: fs.rmedge(source=target, target="/b.py", edge_type="imports"),
        "move": lambda: fs.move(src="/a.txt", dest=target),
        "copy": lambda: fs.copy(src="/a.txt", dest=target),
        "chmod": lambda: fs.chmod(target, executable=True),
    }
    return calls[op]()


def _fan(fs: AsyncVirtualFileSystem, op: str, **kwargs: Any):
    """Invoke the fan-out verb *op* with its required query argument."""
    calls = {
        "glob": lambda: fs.glob("*.py", **kwargs),
        "grep": lambda: fs.grep("needle", **kwargs),
        "search": lambda: fs.search("how does auth work", **kwargs),
    }
    return calls[op]()


class DeepRowStorage(RecorderStorage):
    """Backend answering a deep row plus an ordinary sibling."""

    DEEP = "/" + "/".join(["a" * 250] * 4)  # 1004 chars — valid locally

    def _answer(self, op: str, kwargs: dict[str, Any], authority: Authority | None = None) -> Any:
        self._note(op, kwargs, authority)
        return answer_of(op, [row_of(op, Path(self.DEEP)), row_of(op, Path("/ok.py"))])


class SlowWriteStorage(RecorderStorage):
    """Backend whose write is slow and logged — for settle-order proof."""

    def __init__(self) -> None:
        super().__init__(name="slow-write")
        self.write_log: list[str] = []

    async def write(
        self, *, entries: list[Entry] | None = None, authority: Authority | None = None, **_: Any
    ) -> Rows[Change]:
        await asyncio.sleep(0.02)
        rows = []
        for entry in entries or []:
            self.write_log.append(entry.path)
            rows.append(Change(path=entry.path, kind="file", status="created"))
        return Rows[Change](ops=("write",), rows=rows)


class SlowWriteFS(AsyncVirtualFileSystem):
    """Node over a :class:`SlowWriteStorage`; ``write_log`` reads through."""

    def __init__(self, **kwargs: Any) -> None:
        backend = SlowWriteStorage()
        super().__init__(storage=backend, **kwargs)
        self.write_log = backend.write_log


class FailingWriteStorage(RecorderStorage):
    """Backend whose write fails fast with a classified answer."""

    async def write(self, **_: Any) -> Rows[Any]:
        return _failed("write", ErrorKind.unavailable, "boom")


class FailingWriteFS(AsyncVirtualFileSystem):
    """Node over a :class:`FailingWriteStorage`."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(storage=FailingWriteStorage(), **kwargs)


class BuggyWriteStorage(RecorderStorage):
    """Backend whose write raises a raw exception — a backend bug."""

    async def write(self, **_: Any) -> Rows[Any]:
        msg = "impl bug"
        raise RuntimeError(msg)


class BuggyWriteFS(AsyncVirtualFileSystem):
    """Node over a :class:`BuggyWriteStorage`."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(storage=BuggyWriteStorage(), **kwargs)


class CannedStorage(RecorderStorage):
    """Backend answering each op from a canned answer, recording calls."""

    def __init__(self, answers: dict[str, Rows[Any]] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.answers = answers or {}

    def _answer(self, op: str, kwargs: dict[str, Any], authority: Authority | None = None) -> Any:
        self._note(op, kwargs, authority)
        return self.answers[op] if op in self.answers else answer_of(op)


class CannedFS(RecorderFS):
    """Node over a :class:`CannedStorage` root entry."""

    def __init__(self, answers: dict[str, Rows[Any]] | None = None, **kwargs: Any) -> None:
        super().__init__(storage=CannedStorage(answers), **kwargs)


class InstallingStorage(BindableStorage):
    """Backend with an extension install that counts its calls and answers ``answer``."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.installs = 0
        self.answer: Outcome = answer_of("install_extensions")

    async def install_extensions(self) -> Outcome:
        self.installs += 1
        self.calls.append(("install_extensions", {}))
        return self.answer
