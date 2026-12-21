"""The synchronous twin of :class:`~vfs.session.AsyncSession`: a session's verbs as plain calls.

A :class:`~vfs.sync.VirtualFileSystem` returns it from ``session``, and each verb goes through
the facade's own loop thread, as the facade's own verbs do. The twin has the session's exact
parameters, without the identity argument the session already holds.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, NoReturn

from vfs.models import Change, EdgeChange, EntryRow, GrepHit
from vfs.ops import TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT
from vfs.results import Grants, Graph, Ranking, Rows, Versions
from vfs.session import AsyncSession

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from vfs.authority import Authority
    from vfs.models import Edge, Entry
    from vfs.ops import AuthoredProvenance, ByteRange, CaseMode, GrepOutputMode, Op, TwoPathOperation
    from vfs.paths import ObjectKind
    from vfs.results import A, Run
    from vfs.session_records import AsyncSessionAudience, AudienceChange, Rewind, SessionParent, SessionRef
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.sync import VirtualFileSystem
    from vfs.turns import Turn, TurnPage

# ---------------------------------------------------------------------------
# The audience twin
# ---------------------------------------------------------------------------


class SessionAudience:
    """The synchronous twin of :class:`~vfs.session_records.AsyncSessionAudience`: its three calls as plain calls.

    ``id`` and ``members`` are the handle's own and do not change. Each call goes through the
    facade's loop, and raises what the asynchronous call raises.
    """

    __slots__ = ("_audience", "_facade")

    def __init__(self, fs: VirtualFileSystem, audience: AsyncSessionAudience) -> None:
        self._facade = fs
        self._audience = audience

    @property
    def id(self) -> str:
        """The audience's id, which is the session's owner id."""
        return self._audience.id

    @property
    def members(self) -> tuple[str, ...]:
        """The people the handle was made for, sorted; empty for the system authority."""
        return self._audience.members

    def add_member(self, principal: str) -> AudienceChange:
        """Add ``principal`` to the audience; a member already there changes nothing."""
        return self._facade._await("add_member", self._audience.add_member, principal)

    def remove_member(self, principal: str) -> AudienceChange:
        """Remove ``principal`` from the audience; a principal that is no member changes nothing."""
        return self._facade._await("remove_member", self._audience.remove_member, principal)

    def set_members(self, principals: Sequence[str]) -> AudienceChange:
        """Make the audience's members exactly ``principals``, writing only the adds and removes that differ."""
        return self._facade._await("set_members", self._audience.set_members, principals)


# ---------------------------------------------------------------------------
# The session twin
# ---------------------------------------------------------------------------


class Session:
    """A handle to one session on the synchronous face, whose verbs are plain calls.

    ``fs.session(...)`` on the synchronous face makes it, from the authority and the
    :class:`~vfs.session_records.SessionRef` the kernel's own call read, so it is for the same
    session and raises the same errors. The twin forwards each verb through the facade's loop, and
    on a closed facade a verb answers as the facade's own verb does. There is nothing to close.
    Pickling or copying a handle raises ``TypeError``. A handle's keyed verbs take ``request_key``
    and send it with the handle's authority.

    A ``read`` through the handle is remembered, and a change is held to the version the session
    was shown, as on :class:`~vfs.session.AsyncSession`: a change to a file that changed since is
    refused as ``vfs.conflict.changed`` unless ``write_guard`` is false. The handle's turn is the
    one value on it that changes: ``start_turn`` sets it, and each call takes it as the call begins.
    """

    __slots__ = ("_facade", "_session")

    def __init__(
        self, fs: VirtualFileSystem, authority: Authority, ref: SessionRef, *, write_guard: bool = True
    ) -> None:
        self._facade = fs
        self._session = AsyncSession(fs._fs, authority, ref, write_guard=write_guard)

    @classmethod
    def _of(cls, fs: VirtualFileSystem, handle: AsyncSession) -> Session:
        """The sync handle of the session the kernel's own *handle* names, with its authority and its guard."""
        return cls(fs, handle.authority, handle._ref, write_guard=handle.write_guard)

    @property
    def authority(self) -> Authority:
        """The authority every call through the handle is made as."""
        return self._session.authority

    @property
    def id(self) -> str:
        """The session's id, exactly as given, or as vfs made it."""
        return self._session.id

    @property
    def owner_id(self) -> str:
        """What the session is stored under: its one principal's id, its audience's id, or ``system``."""
        return self._session.owner_id

    @property
    def temp_path(self) -> str | None:
        """The session's own temporary directory, ``/tmp/<owner's segment>/<id>``; reading it does no I/O.

        It is ``None`` where the root storage keeps no session folders.
        """
        return self._session.temp_path

    @property
    def parent(self) -> SessionParent | None:
        """The session this one was forked from and the cut, or ``None`` for a session that is no fork."""
        return self._session.parent

    @property
    def audience(self) -> SessionAudience:
        """The people the session acts for, and the calls that add or remove a member."""
        return SessionAudience(self._facade, self._session.audience)

    @property
    def write_guard(self) -> bool:
        """Whether a change through this handle to a file that changed since the session read it is refused."""
        return self._session.write_guard

    @property
    def turn(self) -> Turn | None:
        """The turn the last ``start_turn`` on this handle returned, or ``None``; reading it does no I/O."""
        return self._session.turn

    def __reduce__(self) -> NoReturn:
        self._session.__reduce__()

    # -------------------------------------------------------------------
    # turns
    # -------------------------------------------------------------------

    def start_turn(self, id: str) -> Turn:
        """Put the handle in the turn ``id``, storing the turn first when the session holds none of that id."""
        return self._facade._await("start_turn", self._session.start_turn, id)

    def turns(self, *, after: str | None = None, limit: int | None = None) -> TurnPage:
        """One page of the session's turns, oldest first; ``next_after`` of a page is the ``after`` of the next."""
        return self._facade._await("turns", self._session.turns, after=after, limit=limit)

    def rewind(self, *, before_turn: str, files: bool = False, preview: bool = False) -> Rewind:
        """Remove the turn ``before_turn`` and every later one, with what those turns were shown.

        Without ``files`` no file is changed. What was done outside every turn is kept, and it
        cannot be undone: fork the session first to keep the old line. A handle still in a
        removed turn reads as before, and each change through it is refused until it starts a
        turn. With ``files=True`` every entry the session changed in those turns is put back
        first, all or nothing, and ``preview=True`` beside it reports what would be put back and
        changes nothing, as :meth:`AsyncSession.rewind <vfs.AsyncSession.rewind>` says in full.
        """
        return self._facade._await(
            "rewind", self._session.rewind, before_turn=before_turn, files=files, preview=preview
        )

    def fork(
        self,
        id: str | None = None,
        *,
        before_turn: str | None = None,
        authority: Authority | None = None,
        principal: str | None = None,
        audience: Sequence[str] | None = None,
        actor: str | None = None,
    ) -> Session:
        """Make a new session that holds this one's turns before ``before_turn``, and return its handle.

        The people are named as ``fs.session`` takes them, and with none the fork is for the
        handle's own. Files are shared and none is copied; the fork has an empty folder of its
        own. People who were not all in this session are given the turns alone.
        """
        handle = self._facade._await(
            "fork",
            self._session.fork,
            id,
            before_turn=before_turn,
            authority=authority,
            principal=principal,
            audience=audience,
            actor=actor,
        )
        return Session._of(self._facade, handle)

    # -------------------------------------------------------------------
    # reads
    # -------------------------------------------------------------------

    def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        return self._result(
            "read",
            Rows[EntryRow],
            self._session.read,
            path,
            paths,
            columns=columns,
            verify=verify,
            range=range,
            version=version,
        )

    def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return self._result("stat", Rows[EntryRow], self._session.stat, path, paths, columns=columns)

    def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
    ) -> Versions:
        return self._result("versions", Versions, self._session.versions, path, paths, after=after, limit=limit)

    def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return self._result(
            "ls", Rows[EntryRow], self._session.ls, path, paths, after=after, limit=limit, columns=columns
        )

    def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return self._result(
            "tree", Rows[EntryRow], self._session.tree, path, max_depth, after=after, limit=limit, columns=columns
        )

    # -------------------------------------------------------------------
    # mutations
    # -------------------------------------------------------------------

    def write(
        self,
        entries: Iterable[Entry] | None = None,
        *,
        path: str | None = None,
        content: str | None = None,
        data: bytes | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        executable: bool | None = None,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return self._result(
            "write",
            Rows[Change],
            self._session.write,
            entries,
            path=path,
            content=content,
            data=data,
            if_absent=if_absent,
            append=append,
            parents=parents,
            executable=executable,
            request_key=request_key,
        )

    def edit(
        self,
        path: str | None = None,
        old: str | None = None,
        new: str | None = None,
        edits: list[EditOperation] | None = None,
        paths: Sequence[str] | None = None,
        replace_all: bool = False,
        *,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return self._result(
            "edit", Rows[Change], self._session.edit, path, old, new, edits, paths, replace_all, request_key=request_key
        )

    def delete(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        cascade: bool = True,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return self._result(
            "delete", Rows[Change], self._session.delete, path, paths, cascade=cascade, request_key=request_key
        )

    def restore(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        to: str | None = None,
        parents: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return self._result(
            "restore",
            Rows[Change],
            self._session.restore,
            path,
            paths,
            to=to,
            parents=parents,
            request_key=request_key,
        )

    def destroy(self, path: str = "/trash") -> Rows[Change]:
        return self._result("destroy", Rows[Change], self._session.destroy, path)

    def accept_body(self, path: str) -> Rows[Change]:
        return self._result("accept_body", Rows[Change], self._session.accept_body, path)

    def mkdir(
        self, path: str, *, parents: bool = False, exist_ok: bool = False, request_key: str | None = None
    ) -> Rows[Change]:
        return self._result(
            "mkdir",
            Rows[Change],
            self._session.mkdir,
            path,
            parents=parents,
            exist_ok=exist_ok,
            request_key=request_key,
        )

    def mkedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        provenance: AuthoredProvenance = "system",
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        return self._result(
            "mkedge",
            Rows[EdgeChange],
            self._session.mkedge,
            edges,
            source=source,
            target=target,
            edge_type=edge_type,
            provenance=provenance,
            request_key=request_key,
        )

    def rmedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        return self._result(
            "rmedge",
            Rows[EdgeChange],
            self._session.rmedge,
            edges,
            source=source,
            target=target,
            edge_type=edge_type,
            request_key=request_key,
        )

    def move(
        self,
        src: str | None = None,
        dest: str | None = None,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return self._result(
            "move", Rows[Change], self._session.move, src, dest, moves, replace=replace, request_key=request_key
        )

    def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return self._result(
            "copy", Rows[Change], self._session.copy, src, dest, copies, replace=replace, request_key=request_key
        )

    def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
    ) -> Rows[Change]:
        """Set or clear a file's executable bit as the session's caller, blocking until it is done.

        The session's own ``chmod``, run on the filesystem's loop: the rung of an edit or the file's owner,
        ``unchanged`` when the file already holds the bit, ``unsupported`` where the storage keeps none.
        """
        return self._result("chmod", Rows[Change], self._session.chmod, path, paths, executable=executable)

    # -------------------------------------------------------------------
    # find, execution
    # -------------------------------------------------------------------

    def glob(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return self._result(
            "glob",
            Rows[EntryRow],
            self._session.glob,
            pattern,
            paths=paths,
            ext=ext,
            ext_not=ext_not,
            globs_not=globs_not,
            case_mode=case_mode,
            kind=kind,
            max_count=max_count,
            after=after,
            limit=limit,
            columns=columns,
        )

    def grep(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        fixed_strings: bool = False,
        word_regexp: bool = False,
        invert_match: bool = False,
        before_context: int = 0,
        after_context: int = 0,
        output_mode: GrepOutputMode = "lines",
        max_count: int | None = None,
        allow_scan: bool = False,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[GrepHit]:
        return self._result(
            "grep",
            Rows[GrepHit],
            self._session.grep,
            pattern,
            paths=paths,
            ext=ext,
            ext_not=ext_not,
            globs=globs,
            globs_not=globs_not,
            case_mode=case_mode,
            fixed_strings=fixed_strings,
            word_regexp=word_regexp,
            invert_match=invert_match,
            before_context=before_context,
            after_context=after_context,
            output_mode=output_mode,
            max_count=max_count,
            allow_scan=allow_scan,
            columns=columns,
        )

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        paths: Sequence[str] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Ranking:
        return self._result(
            "search",
            Ranking,
            self._session.search,
            query,
            limit=limit,
            paths=paths,
            ext=ext,
            ext_not=ext_not,
            globs=globs,
            globs_not=globs_not,
            columns=columns,
        )

    def traverse(
        self,
        method: str,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Graph:
        return self._result(
            "traverse",
            Graph,
            self._session.traverse,
            method,
            path,
            paths,
            depth=depth,
            edge_types=edge_types,
            edge_types_not=edge_types_not,
            minimal=minimal,
            limit=limit,
            columns=columns,
        )

    def exec(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
    ) -> Run:
        """:meth:`AsyncSession.exec`, synchronous; a tool's words are bound by its schema.

        ``stdin`` is bound to one argument or refused, and the facade's own refusals are lifted as
        the facade lifts them.
        """
        asked = {"arguments": arguments, "stdin": stdin, "cwd": cwd, "env": env}
        return self._facade._run(self._session.exec, path, args, **asked)

    def cli(
        self, line: str, *, cwd: str | None = None, stdin: bytes = b"", limits: Mapping[str, int] | None = None
    ) -> Run:
        return self._facade._line(self._session.cli, line, cwd=cwd, stdin=stdin, limits=limits)

    # -------------------------------------------------------------------
    # grants
    # -------------------------------------------------------------------

    def grant(self, path: str, principal: str, level: GrantLevel, *, request_key: str | None = None) -> Grants:
        return self._result("grant", Grants, self._session.grant, path, principal, level, request_key=request_key)

    def revoke(self, path: str, principal: str, *, request_key: str | None = None) -> Grants:
        return self._result("revoke", Grants, self._session.revoke, path, principal, request_key=request_key)

    def grants(self, path: str) -> Grants:
        return self._result("grants", Grants, self._session.grants, path)

    def set_posture(self, path: str, posture: Posture) -> Grants:
        return self._result("set_posture", Grants, self._session.set_posture, path, posture)

    def add_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        return self._result("add_member", Grants, self._session.add_member, group, member, path=path)

    def remove_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        return self._result("remove_member", Grants, self._session.remove_member, group, member, path=path)

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _result(
        self, op: Op, answer: type[A], call: Callable[..., Coroutine[Any, Any, A]], *args: Any, **kwargs: Any
    ) -> A:
        """The facade's own hop, which holds the one closed fact and refuses as an empty *answer*."""
        return self._facade._result(op, answer, call, *args, **kwargs)
