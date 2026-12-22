"""SessionGuard: the version of each file a session was shown, held against each change through it.

A ``read`` through a session leaves a stamp, the vid of each file it
returned. A change through the session is sent with that vid as its
precondition, so a file another caller changed in between is refused
as ``vfs.conflict.changed`` and nothing is changed. A file the session
holds no version of is changed exactly as the caller wrote it.

The kernel builds one guard for one call through a handle, from its
store, itself, the session's name and the meter of what sessions hold.
The guard is a line's router too, so a ``cat`` and a later ``sed -i``
through one session are a read and a held write.

A caller that names a vid itself is held to both: the change is refused
where the session holds another version of the file, and is otherwise
sent with the vid that was given.

```python
guard = fs._guarded(ref, write_guard=True, turn_number=0)
shown = await guard.read("/notes.md", authority=who)
refused = await guard.write(path="/notes.md", content="mine", authority=who)
```
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol

from vfs.kernel_store.stamps import forget_beneath, put_stamps, stamp_row, stamps_in_turn
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.kernel_store.turns import TURN_REMOVED
from vfs.models import Change, Entry
from vfs.pairs import coerce_pairs
from vfs.paths import Path, normalize_path
from vfs.result_errors import TARGET_KEY, ErrorKind
from vfs.results import Rows, changed_since_read, classified, refused
from vfs.shell.invocation import Router
from vfs.storage.request_keys import request_id_of, request_key_violation
from vfs.turns import NO_TURN
from vfs.vid import ABSENT, is_vid

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping
    from collections.abc import Set as AbstractSet

    from vfs.authority import Authority
    from vfs.kernel_store.stamps import StampMeter
    from vfs.kernel_store.store import KernelStore
    from vfs.models import EdgeChange, EntryRow, GrepHit
    from vfs.ops import ByteRange, TwoPathOperation
    from vfs.result_errors import ResultError
    from vfs.results import Grants, Graph, Ranking, Versions
    from vfs.results.execution import ExecStreams
    from vfs.session_records import SessionRef
    from vfs.storage.replace import EditOperation
    from vfs.vid import VidOrAbsent

# The answers of a read that showed the session that no file is at the path.
_NOTHING_THERE: Final = frozenset({ErrorKind.not_found, ErrorKind.wrong_kind})
# What a change left of a file that is still there, by the status of its row.
_STANDS: Final = frozenset({"created", "updated", "unchanged"})
_NO_VIDS: Final[Mapping[str, str]] = {}


# ---------------------------------------------------------------------------
# What a guard holds the file system as
# ---------------------------------------------------------------------------


class GuardedVerbs(Router, Protocol):
    """The file system as a guard holds it: a line's verbs, and in full the read and the changes a guard fills.

    :class:`~vfs.AsyncVirtualFileSystem` is its one implementation. The
    guard sits beneath the kernel and so names its verbs, not its class.
    """

    async def read(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = ...,
        authority: Authority | None = ...,
        verify: bool = ...,
        range: ByteRange | tuple[int, int] | list[int] | None = ...,
        version: int | None = ...,
    ) -> Rows[EntryRow]: ...

    async def write(
        self,
        entries: Iterable[Entry] | None = ...,
        *,
        path: str | None = ...,
        content: str | None = ...,
        data: bytes | None = ...,
        if_vid: VidOrAbsent | None = ...,
        if_vids: Mapping[str, VidOrAbsent] | None = ...,
        if_absent: bool = ...,
        append: bool = ...,
        parents: bool = ...,
        executable: bool | None = ...,
        request_key: str | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def edit(
        self,
        path: str | None = ...,
        old: str | None = ...,
        new: str | None = ...,
        edits: list[EditOperation] | None = ...,
        paths: Sequence[str] | None = ...,
        replace_all: bool = ...,
        *,
        if_vid: VidOrAbsent | None = ...,
        if_vids: Mapping[str, VidOrAbsent] | None = ...,
        request_key: str | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def delete(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        cascade: bool = ...,
        if_vid: VidOrAbsent | None = ...,
        if_vids: Mapping[str, VidOrAbsent] | None = ...,
        request_key: str | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def move(
        self,
        src: str | None = ...,
        dest: str | None = ...,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None = ...,
        *,
        replace: bool = ...,
        if_vid: VidOrAbsent | None = ...,
        if_vids: Mapping[str, VidOrAbsent] | None = ...,
        if_dest_vid: VidOrAbsent | None = ...,
        if_dest_vids: Mapping[str, VidOrAbsent] | None = ...,
        request_key: str | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def copy(
        self,
        src: str | None = ...,
        dest: str | None = ...,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = ...,
        *,
        replace: bool = ...,
        if_vid: VidOrAbsent | None = ...,
        if_vids: Mapping[str, VidOrAbsent] | None = ...,
        if_dest_vid: VidOrAbsent | None = ...,
        if_dest_vids: Mapping[str, VidOrAbsent] | None = ...,
        request_key: str | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def chmod(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        executable: bool,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def restore(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        to: str | None = ...,
        parents: bool = ...,
        if_vid: VidOrAbsent | None = ...,
        if_vids: Mapping[str, VidOrAbsent] | None = ...,
        request_key: str | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def accept_body(self, path: str, *, authority: Authority | None = ...) -> Rows[Change]: ...

    async def destroy(self, *args: Any, **kwargs: Any) -> Rows[Change]: ...

    async def set_posture(self, *args: Any, **kwargs: Any) -> Grants: ...

    async def add_member(self, *args: Any, **kwargs: Any) -> Grants: ...

    async def remove_member(self, *args: Any, **kwargs: Any) -> Grants: ...

    async def _session_exec_streams(
        self,
        router: SessionGuard,
        path: str,
        args: tuple[str, ...] | list[str] = ...,
        *,
        arguments: dict[str, Any] | None = ...,
        stdin: bytes | None = ...,
        cwd: str = ...,
        env: Mapping[str, str] | None = ...,
        authority: Authority | None = ...,
    ) -> ExecStreams: ...


# ---------------------------------------------------------------------------
# The guard of one call
# ---------------------------------------------------------------------------


class _Held(NamedTuple):
    """What one change is sent with: the vid each named path is held to, and a keyed change's request id."""

    vids: Mapping[str, str]
    request: str | None

    def among(self, paths: Iterable[str]) -> dict[str, str]:
        """The vids of those of *paths* that are held."""
        return {path: self.vids[path] for path in paths if path in self.vids}


class _Pair(NamedTuple):
    """One source and destination of a ``move`` or a ``copy``, each as a row's path is written."""

    src: str
    dest: str


class SessionGuard:
    """One call's view of a session: its reads remembered, and its changes held to what they showed.

    A ``read`` with no ``version`` leaves a stamp for each file it
    returned, and a null stamp where it was shown that no file is
    there. A change is sent with the vid of each file the session holds
    one for, by the verb's own precondition, and a storage's answer that
    the file moved on is reworded as ``vfs.conflict.changed``. A change
    leaves the stamps of what it did, so a session's own change never
    refuses its next. Every stamp is written behind, after the call
    returns.

    With ``write_guard`` false a change is sent as written and no
    stamp is looked up; the stamps are still left. A keyed change sent
    again is filled with what its first send was filled with, so the
    storage replays it. Every verb of a line that changes nothing is
    the file system's own. ``turn_number`` is the number each stamp is
    filed under.

    A guard in a turn sends one read for every change, of whether its
    turn still has a row. When a rewind removed the turn the change is
    refused ``vfs.not_found`` and nothing is dispatched, whatever
    ``write_guard`` is; a read is served as before. A guard outside
    every turn sends no such read.

    ``write``, ``delete``, ``move`` and ``copy`` take ``if_vid`` for
    the one path the call names, and the last two ``if_dest_vid`` for
    the file they replace, as the file system's verbs do. A path the
    session holds another vid of is refused as
    ``vfs.conflict.changed`` and nothing is sent; so is a path given as
    absent that it holds a vid of. Otherwise the given vid is sent in
    place of the session's, and the stamps left are the same. With
    ``write_guard`` false the given vid is sent and no stamp is met.
    """

    __slots__ = ("_fs", "_meter", "_ref", "_store", "_turn", "_write_guard")

    def __init__(
        self,
        fs: GuardedVerbs,
        store: KernelStore,
        ref: SessionRef,
        meter: StampMeter,
        *,
        write_guard: bool,
        turn_number: int = NO_TURN,
    ) -> None:
        self._fs = fs
        self._store = store
        self._ref = ref
        self._meter = meter
        self._write_guard = write_guard
        self._turn = turn_number

    @property
    def ref(self) -> SessionRef:
        """The name of the session whose calls this guard holds."""
        return self._ref

    @property
    def turn_number(self) -> int:
        """The number everything this guard's call leaves is filed under."""
        return self._turn

    # -------------------------------------------------------------------
    # The read
    # -------------------------------------------------------------------

    async def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        authority: Authority | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        """The file system's ``read``, each file it showed remembered; a read of an earlier version leaves nothing."""
        result = await self._fs.read(
            path, paths, columns=columns, authority=authority, verify=verify, range=range, version=version
        )
        if version is None:
            self.remember(result)
        return result

    def remember(self, result: Rows[EntryRow]) -> None:
        """Leave the stamps that a ``read`` answering *result* leaves, for a caller that read past the guard.

        A caller that shows the session less than a ``read`` answered hands over the rows it showed alone, since a
        stamp says that the session was shown a version.
        """
        self._leave(self._shown(result))

    # -------------------------------------------------------------------
    # The changes
    # -------------------------------------------------------------------

    async def write(
        self,
        entries: Iterable[Entry] | None = None,
        *,
        path: str | None = None,
        content: str | None = None,
        data: bytes | None = None,
        if_vid: VidOrAbsent | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        executable: bool | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """The file system's ``write``, each file held to the vid the session holds.

        An append is held to nothing unless ``if_vid`` is given. A given ``if_vid`` that is not the vid the
        session holds is refused as changed.
        """
        batch = _kept(entries)
        files = _names([path]) if batch is None else _entry_files(batch)
        given = _given((path, if_vid))
        unheld = if_absent or (append and not given)
        held = await self._held("write", [] if unheld else files, request_key, authority, given)
        if not isinstance(held, _Held):
            return held
        vids = held.among(files)
        result = await self._fs.write(
            batch,
            path=path,
            content=content,
            data=data,
            if_vid=_sent(if_vid, vids, path) if batch is None else if_vid,
            if_vids=(vids or None) if batch is not None else None,
            if_absent=if_absent,
            append=append,
            parents=parents,
            executable=executable,
            request_key=request_key,
            authority=authority,
        )
        return await self._left(_worded(result, vids, gone=vids), held.request, vids, appended=bool(append))

    async def edit(
        self,
        path: str | None = None,
        old: str | None = None,
        new: str | None = None,
        edits: list[EditOperation] | None = None,
        paths: Sequence[str] | None = None,
        replace_all: bool = False,
        *,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """The file system's ``edit``, each file held to the vid the session holds."""
        files = _names([path]) if paths is None else _names(paths)
        held = await self._held("edit", files, request_key, authority)
        if not isinstance(held, _Held):
            return held
        vids = held.among(files)
        result = await self._fs.edit(
            path,
            old,
            new,
            edits,
            paths,
            replace_all,
            if_vid=_one(vids, path) if paths is None else None,
            if_vids=(vids or None) if paths is not None else None,
            request_key=request_key,
            authority=authority,
        )
        return await self._left(_worded(result, vids), held.request, vids)

    async def delete(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        cascade: bool = True,
        if_vid: VidOrAbsent | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """The file system's ``delete``, each file held; a directory's delete forgets what is beneath it.

        A given ``if_vid`` that is not the vid the session holds of ``path`` is refused as changed.
        """
        files = _names([path]) if paths is None else _names(paths)
        held = await self._held("delete", files, request_key, authority, _given((path, if_vid)))
        if not isinstance(held, _Held):
            return held
        vids = held.among(files)
        result = await self._fs.delete(
            path,
            paths,
            cascade=cascade,
            if_vid=_sent(if_vid, vids, path) if paths is None else if_vid,
            if_vids=(vids or None) if paths is not None else None,
            request_key=request_key,
            authority=authority,
        )
        return await self._left(_worded(result, vids), held.request, vids)

    async def move(
        self,
        src: str | None = None,
        dest: str | None = None,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: VidOrAbsent | None = None,
        if_dest_vid: VidOrAbsent | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """The file system's ``move``: each source held, and each destination that ``replace`` would overwrite.

        A given ``if_vid`` or ``if_dest_vid`` that is not the vid the session holds there is refused as changed.
        """
        pairs, moves = _pairs("move", src, dest, moves)
        sources = [pair.src for pair in pairs]
        dests = [pair.dest for pair in pairs] if replace else []
        given = _given((src, if_vid), (dest, if_dest_vid))
        held = await self._held("move", [*sources, *dests], request_key, authority, given)
        if not isinstance(held, _Held):
            return held
        from_vids, to_vids = held.among(sources), held.among(dests)
        result = await self._fs.move(
            src,
            dest,
            moves,
            replace=replace,
            if_vid=_sent(if_vid, from_vids, src) if moves is None else if_vid,
            if_vids=(from_vids or None) if moves is not None else None,
            if_dest_vid=_sent(if_dest_vid, to_vids, dest) if moves is None else if_dest_vid,
            if_dest_vids=(to_vids or None) if moves is not None else None,
            request_key=request_key,
            authority=authority,
        )
        result = _worded(result, {**from_vids, **to_vids}, gone=to_vids)
        return await self._left(result, held.request, to_vids, moved=pairs, sources=from_vids)

    async def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        if_vid: VidOrAbsent | None = None,
        if_dest_vid: VidOrAbsent | None = None,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """The file system's ``copy``: each destination that ``replace`` would overwrite held, and no source.

        A source is held where ``if_vid`` is given for it. A given ``if_vid`` or ``if_dest_vid`` that is not the
        vid the session holds there is refused as changed.
        """
        pairs, copies = _pairs("copy", src, dest, copies)
        dests = [pair.dest for pair in pairs] if replace else []
        source = _given((src, if_vid))
        given = {**source, **_given((dest, if_dest_vid))}
        held = await self._held("copy", [*source, *dests], request_key, authority, given)
        if not isinstance(held, _Held):
            return held
        vids = held.among(dests)
        result = await self._fs.copy(
            src,
            dest,
            copies,
            replace=replace,
            if_vid=if_vid,
            if_dest_vid=_sent(if_dest_vid, vids, dest) if copies is None else if_dest_vid,
            if_dest_vids=(vids or None) if copies is not None else None,
            request_key=request_key,
            authority=authority,
        )
        result = _worded(result, {**held.among(source), **vids}, gone=vids)
        return await self._left(result, held.request, vids)

    async def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """The file system's ``chmod``, which takes no precondition; the vid it left is remembered."""
        fact = await self._refusal()
        if fact is not None:
            return refused("chmod", fact)
        result = await self._fs.chmod(path, paths, executable=executable, authority=authority)
        return await self._left(result, None)

    async def restore(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        to: str | None = None,
        parents: bool = False,
        request_key: str | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]:
        """The file system's ``restore``, sent as written; the vid of each file it brought back is remembered."""
        fact = await self._refusal()
        if fact is not None:
            return refused("restore", fact)
        result = await self._fs.restore(
            path, paths, to=to, parents=parents, request_key=request_key, authority=authority
        )
        return await self._left(result, _request(request_key, authority))

    async def accept_body(self, path: str, *, authority: Authority | None = None) -> Rows[Change]:
        """The file system's ``accept_body``, sent as written; the vid it left is remembered."""
        fact = await self._refusal()
        if fact is not None:
            return refused("accept_body", fact)
        return await self._left(await self._fs.accept_body(path, authority=authority), None)

    # -------------------------------------------------------------------
    # Every other change: the file system's own, while the guard's turn stands
    # -------------------------------------------------------------------

    async def destroy(self, *args: Any, **kwargs: Any) -> Rows[Change]:
        fact = await self._refusal()
        return refused("destroy", fact) if fact is not None else await self._fs.destroy(*args, **kwargs)

    async def mkdir(self, *args: Any, **kwargs: Any) -> Rows[Change]:
        fact = await self._refusal()
        return refused("mkdir", fact) if fact is not None else await self._fs.mkdir(*args, **kwargs)

    async def mkedge(self, *args: Any, **kwargs: Any) -> Rows[EdgeChange]:
        fact = await self._refusal()
        return refused("mkedge", fact) if fact is not None else await self._fs.mkedge(*args, **kwargs)

    async def rmedge(self, *args: Any, **kwargs: Any) -> Rows[EdgeChange]:
        fact = await self._refusal()
        return refused("rmedge", fact) if fact is not None else await self._fs.rmedge(*args, **kwargs)

    async def grant(self, *args: Any, **kwargs: Any) -> Grants:
        fact = await self._refusal()
        return refused("grant", fact) if fact is not None else await self._fs.grant(*args, **kwargs)

    async def revoke(self, *args: Any, **kwargs: Any) -> Grants:
        fact = await self._refusal()
        return refused("revoke", fact) if fact is not None else await self._fs.revoke(*args, **kwargs)

    async def set_posture(self, *args: Any, **kwargs: Any) -> Grants:
        fact = await self._refusal()
        return refused("set_posture", fact) if fact is not None else await self._fs.set_posture(*args, **kwargs)

    async def add_member(self, *args: Any, **kwargs: Any) -> Grants:
        fact = await self._refusal()
        return refused("add_member", fact) if fact is not None else await self._fs.add_member(*args, **kwargs)

    async def remove_member(self, *args: Any, **kwargs: Any) -> Grants:
        fact = await self._refusal()
        return refused("remove_member", fact) if fact is not None else await self._fs.remove_member(*args, **kwargs)

    # -------------------------------------------------------------------
    # Every other verb of a line: the file system's own
    # -------------------------------------------------------------------

    async def stat(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
        return await self._fs.stat(*args, **kwargs)

    async def versions(self, *args: Any, **kwargs: Any) -> Versions:
        return await self._fs.versions(*args, **kwargs)

    async def ls(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
        return await self._fs.ls(*args, **kwargs)

    async def glob(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
        return await self._fs.glob(*args, **kwargs)

    async def grep(self, *args: Any, **kwargs: Any) -> Rows[GrepHit]:
        return await self._fs.grep(*args, **kwargs)

    async def search(self, *args: Any, **kwargs: Any) -> Ranking:
        return await self._fs.search(*args, **kwargs)

    async def traverse(self, *args: Any, **kwargs: Any) -> Graph:
        return await self._fs.traverse(*args, **kwargs)

    async def grants(self, *args: Any, **kwargs: Any) -> Grants:
        return await self._fs.grants(*args, **kwargs)

    def hop_budget(self) -> int:
        """The underlying file system's ``hop_budget``: a session's line nests scripts as deep as its file system."""
        return self._fs.hop_budget()

    async def _shell_words_held(self, *, authority: Authority) -> frozenset[str] | list[ResultError]:
        """The underlying file system's answer of which words vfs ships *authority* holds at ``read``."""
        return await self._fs._shell_words_held(authority=authority)

    def keeps_homes(self) -> bool:
        """The underlying file system's answer: a session's line has the home its caller has."""
        return self._fs.keeps_homes()

    async def exec_takes_input(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        /,
        *,
        authority: Authority | None = None,
    ) -> bool:
        """Delegate the connected-input probe to the underlying file system."""
        return await self._fs.exec_takes_input(path, args, authority=authority)

    async def exec_streams(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
        authority: Authority | None = None,
    ) -> ExecStreams:
        """Run ``exec`` from a session's line with this guard as the script's router."""
        return await self._fs._session_exec_streams(
            self,
            path,
            args,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            env=env,
            authority=authority,
        )

    # -------------------------------------------------------------------
    # The steps
    # -------------------------------------------------------------------

    async def _held(
        self,
        op: str,
        paths: Sequence[str],
        request_key: object,
        authority: Authority | None,
        given: Mapping[str, str] = _NO_VIDS,
    ) -> _Held | Rows[Change]:
        """What the session holds of *paths*, each vid of *given* in place of its own, or the refusal of *op*.

        A path whose current stamp holds this change's request id is held
        to what its first send was filled with, whatever the stamp's vid.
        Any other path is held to its stamp's vid, and one with a null
        stamp or none is left out. The change is refused when the store
        cannot be reached, when a rewind removed the guard's turn, which
        the same read finds, and when a path is held to another vid than
        *given* names there.
        """
        named = {path: vid for path, vid in given.items() if vid != ABSENT}
        request = _request(request_key, authority)
        asked = paths if self._write_guard else ()
        if not asked and self._turn == NO_TURN:
            return _Held(named, request)
        try:
            stamps, live = await stamps_in_turn(self._store, self._ref, asked, self._turn)
        except KernelStoreUnavailable as failure:
            return refused(op, failure.error, answer=Rows[Change])
        if not live:
            return refused(op, _turn_removed(), answer=Rows[Change])
        vids: dict[str, str] = {}
        for path, stamp in stamps.items():
            vid = stamp.held if request is not None and stamp.request_key == request else stamp.vid
            if vid is not None and given.get(path, vid) != vid:
                return refused(op, changed_since_read(Path(path)), answer=Rows[Change])
            if vid is not None:
                vids[path] = vid
        return _Held({**vids, **named}, request)

    async def _refusal(self) -> ResultError | None:
        """The fact a change that looks up no stamp is refused with: its turn was removed, or the store is away."""
        if self._turn == NO_TURN:
            return None
        try:
            live = (await stamps_in_turn(self._store, self._ref, (), self._turn)).live
        except KernelStoreUnavailable as failure:
            return failure.error
        return None if live else _turn_removed()

    def _shown(self, result: Rows[EntryRow]) -> list[dict[str, object]]:
        """The stamps of a read: the vid of each file it returned, and null where it showed nothing is there."""
        ref, turn = self._ref, self._turn
        rows = [stamp_row(ref, str(row.path), turn, row.vid) for row in result.rows if row.kind == "file" and row.vid]
        for error in result.errors:
            if error.kind in _NOTHING_THERE:
                named = (error.data or {}).get(TARGET_KEY) or error.path
                if named is not None:
                    rows.append(stamp_row(ref, str(named), turn, None))
        return rows

    async def _left(
        self,
        result: Rows[Change],
        request: str | None,
        filled: Mapping[str, str] = _NO_VIDS,
        *,
        appended: bool = False,
        moved: Sequence[_Pair] = (),
        sources: Mapping[str, str] = _NO_VIDS,
    ) -> Rows[Change]:
        """Leave the stamps of what a change did, and forget what is beneath a directory it removed or moved.

        A keyed change's stamps carry its request id and the vid the
        path was filled with, *filled* for a row's path and *sources*
        for the source of a moved file.
        """
        ref, turn = self._ref, self._turn
        rows: list[dict[str, object]] = []
        directories: list[str] = []
        landed = {str(row.path): row for row in result.rows}
        for pair in moved:
            row = landed.get(pair.dest)
            if row is not None and row.kind == "directory":
                directories.append(pair.src)
            elif row is not None and row.kind == "file":
                rows.append(_stamp(ref, pair.src, turn, None, request, sources))
        for path, row in landed.items():
            if row.kind == "directory" and row.status == "deleted":
                directories.append(path)
            elif row.kind == "file" and row.status == "deleted":
                rows.append(_stamp(ref, path, turn, None, request, filled))
            elif row.kind == "file" and row.status in _STANDS and row.vid:
                # An append to a file that was there reports a vid over bytes the session never saw.
                vid = None if appended and row.status == "updated" else row.vid
                rows.append(_stamp(ref, path, turn, vid, request, filled))
        self._leave(rows)
        if not directories:
            return result
        warning = await self._forget(directories)
        return result if warning is None else result.model_copy(update={"errors": [*result.errors, warning]})

    def _leave(self, rows: Sequence[Mapping[str, object]]) -> None:
        if rows:
            put_stamps(self._store, self._meter, self._ref, rows)

    async def _forget(self, directories: Sequence[str]) -> ResultError | None:
        """Null every stamp beneath *directories*, once none of the session's waits; the warning when it fails."""
        store, ref, turn = self._store, self._ref, self._turn
        with contextlib.suppress(KernelStoreUnavailable):
            await store.drain(ref.scope)
        return await store.record_after(lambda transaction: forget_beneath(store, transaction, ref, directories, turn))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _turn_removed() -> ResultError:
    """The refusal of a change through a turn a rewind removed; it names no path, since no entry is missing."""
    return classified(ErrorKind.not_found, None, detail=TURN_REMOVED)


def _request(request_key: object, authority: Authority | None) -> str | None:
    """The storage's own name for a keyed call of *authority*; ``None`` for a call with no lawful key."""
    if authority is None or not isinstance(request_key, str) or request_key_violation(request_key) is not None:
        return None
    return request_id_of(authority, request_key)


def _names(paths: object) -> list[str]:
    """Each path of *paths* as a row's path is written, once; whatever is no path is left to the gate."""
    if isinstance(paths, str) or not isinstance(paths, Sequence):
        return []
    return list(dict.fromkeys(normalize_path(path) for path in paths if isinstance(path, str)))


def _kept(entries: Iterable[Entry] | None) -> Iterable[Entry] | None:
    """*entries* as a sequence that can be read twice; whatever is no iterable of entries is left to the gate."""
    if entries is None or isinstance(entries, (list, tuple, str, bytes)) or not hasattr(entries, "__iter__"):
        return entries
    return list(entries)


def _entry_files(entries: Iterable[Entry]) -> list[str]:
    """The path of each file among *entries*, as a row's path is written."""
    if not isinstance(entries, (list, tuple)):
        return []
    return _names([str(entry.path) for entry in entries if isinstance(entry, Entry) and entry.kind == "file"])


def _pairs(op: Literal["move", "copy"], src: object, dest: object, batch: object) -> tuple[list[_Pair], Any]:
    """The pairs a ``move`` or a ``copy`` names, and its batch as one that can be read again.

    A batch is read by the file system's own reading of it, so every
    shape the gate takes is held, and what it refuses is left to it.
    """
    if batch is None:
        named = isinstance(src, str) and isinstance(dest, str)
        return ([_Pair(normalize_path(src), normalize_path(dest))] if named else []), None
    if isinstance(batch, (str, bytes)) or not isinstance(batch, Iterable):
        return [], batch
    kept = list(batch)
    read = coerce_pairs(op, None, None, kept)
    if not isinstance(read, list):
        return [], kept
    return [_Pair(normalize_path(pair.src), normalize_path(pair.dest)) for pair in read], kept


def _given(*pairs: tuple[object, object]) -> dict[str, str]:
    """Each path a caller gave a vid or :data:`ABSENT` for, as a row's path is written; the rest is the gate's."""
    return {
        normalize_path(path): vid
        for path, vid in pairs
        if isinstance(path, str) and isinstance(vid, str) and (vid == ABSENT or is_vid(vid))
    }


def _sent(given: VidOrAbsent | None, vids: Mapping[str, str], path: object) -> VidOrAbsent | None:
    """What the single form's *path* is sent to require: what the caller gave, or the vid the session holds."""
    return _one(vids, path) if given is None else given


def _one(vids: Mapping[str, str], path: object) -> str | None:
    """The vid the single form's *path* is held to, if any."""
    return vids.get(normalize_path(path)) if isinstance(path, str) else None


def _stamp(
    ref: SessionRef, path: str, turn: int, vid: str | None, request: str | None, filled: Mapping[str, str]
) -> dict[str, object]:
    """One stamp a change leaves: a keyed change's carries its request id and what the path was filled with."""
    held = filled.get(path) if request is not None else None
    return stamp_row(ref, path, turn, vid, request_key=request, held=held)


def _worded(result: Rows[Change], filled: Collection[str], *, gone: Collection[str] = ()) -> Rows[Change]:
    """*result* with each answer that a filled path moved on reworded as changed since it was read.

    At a path of *filled*, a conflict that is not retryable is the vid
    that no longer holds. At a path of *gone*, ``not_found`` is too: with
    no vid required the call would have made the file.
    """
    if not filled or not result.errors:
        return result
    errors: list[ResultError] = []
    for error in result.errors:
        path = error.path
        stale = error.kind == ErrorKind.conflict and not error.retryable
        made = error.kind == ErrorKind.not_found and str(path) in gone
        held = path is not None and str(path) in filled and (stale or made)
        errors.append(changed_since_read(path) if path is not None and held else error)
    return result.model_copy(update={"errors": errors})
