"""AsyncSession, a handle to one session of an ``AsyncVirtualFileSystem``.

A session is vfs's side of one conversation. It is stored under its owner id and its id, and
``await fs.session(...)`` finds it or makes it. The handle holds the one
:class:`~vfs.authority.Authority` every call through it is made as, and the people the session is
for as of that call. Every verb delegates into the kernel's ordinary funnel with ``authority=``
filled in, and there is no second dispatch path. The handle's authority carries the session's
folder, which no authority built elsewhere does. So a ``cli`` or an ``exec`` through a handle is
cut to its reply and its cut streams are saved in that folder, where the direct call is returned
whole.

A host asks for a handle at the top of every request, and there is nothing to open or close. Two
processes that ask for one id for the same people each hold a handle to the same session.

```python
s = await fs.session("conv_123", principal="alice", actor="assistant")
result = await s.read("/reports/q2.md")  # no identity argument
```
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any, Final, NoReturn, TypeVar

from vfs.authority import Authority
from vfs.call_ids import SessionLabel, current_session, session_scope
from vfs.ops import ALL_OPS, FRONT_METHODS, TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT
from vfs.session_ids import session_refusal
from vfs.session_records import ANONYMOUS_OWNER_DETAIL, AsyncSessionAudience, SessionRef
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from vfs.base import AsyncVirtualFileSystem
    from vfs.models import Change, Edge, EdgeChange, Entry, EntryRow, GrepHit
    from vfs.ops import AuthoredProvenance, ByteRange, CaseMode, GrepOutputMode, TwoPathOperation
    from vfs.paths import ObjectKind
    from vfs.results import Grants, Graph, Ranking, Rows, Run, Versions
    from vfs.session_guard import SessionGuard
    from vfs.session_records import Rewind, SessionParent
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.turns import Turn, TurnPage

# What crosses a process boundary in place of a handle.
_UNPICKLABLE_DETAIL: Final = (
    "a session handle cannot be pickled; pass its people and its id, and ask for the handle again with fs.session"
)

_Cls = TypeVar("_Cls", bound=type[Any])
_SESSION_METHODS: Final[frozenset[str]] = frozenset(ALL_OPS) | FRONT_METHODS


def _wrap_session_method(method: Callable[..., Any]) -> Callable[..., Any]:
    """Bind the session and the handle's turn, read once as the call begins, around one forwarded handle call."""

    @functools.wraps(method)
    async def scoped(self: AsyncSession, *args: Any, **kwargs: Any) -> Any:
        turn = self._turn
        turn_id, number = (None, NO_TURN) if turn is None else (turn.id, turn.number)
        with session_scope(SessionLabel(self._ref.owner_id, self._id, turn_id, number), kernel=self._fs):
            return await method(self, *args, **kwargs)

    return scoped


def _scope_session_calls(cls: _Cls) -> _Cls:
    """Wrap every forwarded op and front method of :class:`AsyncSession` in :func:`~vfs.call_ids.session_scope`."""
    for name in sorted(_SESSION_METHODS):
        setattr(cls, name, _wrap_session_method(cls.__dict__[name]))
    return cls


# ---------------------------------------------------------------------------
# The handle
# ---------------------------------------------------------------------------


@_scope_session_calls
class AsyncSession:
    """A handle to one session: its file system, the authority its calls are made as, and the session's name.

    A handle is made by ``await fs.session(...)``, which finds the session or makes it, and by
    nothing else: the constructor takes the :class:`~vfs.session_records.SessionRef` that call read.
    It raises ``TypeError`` when ``authority`` is not an :class:`~vfs.authority.Authority` or ``ref``
    is not a ``SessionRef``.

    A ``read`` through a handle is remembered: the session keeps the version of each file it
    showed, and of each file a change through the handle left. A change is held to that version.
    When the file changed since, the change is refused as ``vfs.conflict.changed``, nothing is
    changed, and one ``read`` of the file clears the refusal. A file the session holds no
    version of is changed as written, and so is every change while ``write_guard`` is false. A
    listing, a ``stat``, a glob, a grep and a search are not a read of a file, and an append is
    never held. What is remembered is written a moment after the call returns.

    A change through a handle is recorded on the mount it changed, under the session and the
    handle's turn, in the transaction of the change, so a change and its record cannot part.
    For that the session must still stand, so with ``write_guard`` true or false a change is
    refused as ``vfs.not_found`` once the session is no longer stored, including when it is
    removed while the change runs, and when a ``rewind`` removed the handle's turn. It is
    refused as ``vfs.unavailable``, and may be sent again, while the kernel's store cannot be
    reached or does not answer in time, and as ``vfs.unsupported`` on a mount whose storage
    keeps no such record. A read is refused for none of these.

    A handle holds its people as of the call that made it. Its turn is the one value on it that
    changes: ``start_turn`` sets it, and each call takes it once, as the call begins, so several
    calls may run through one handle at once and a ``start_turn`` part-way through a call does
    not move that call. Every record a call leaves names that turn, or no turn when the handle
    started none. Two handles of one session hold their own turns. A change of the audience's
    members shows on the next handle and not on this one. A handle stores no right. Every call is judged on
    the handle's authority at the time of the call, so a right taken away binds the next call
    through every handle. A verb through a handle does not renew its session: the session's last
    use is the last ``fs.session`` call, so a process that keeps one handle for longer than
    ``session_lifetime`` calls ``fs.session`` again. A handle compares by identity, and pickling or
    copying one raises ``TypeError``. A handle's keyed verbs take ``request_key`` and send it with
    the handle's authority.
    """

    __slots__ = ("_authority", "_fs", "_id", "_ref", "_turn", "_write_guard")

    def __init__(
        self, fs: AsyncVirtualFileSystem, authority: Authority, ref: SessionRef, *, write_guard: bool = True
    ) -> None:
        if not isinstance(authority, Authority):
            msg = f"authority must be an Authority, got {type(authority).__name__}"
            raise TypeError(msg)
        if not isinstance(ref, SessionRef):
            msg = f"ref must be a SessionRef, got {type(ref).__name__}; a handle is made by fs.session"
            raise TypeError(msg)
        if authority.is_anonymous:
            raise session_refusal(ANONYMOUS_OWNER_DETAIL)
        self._fs = fs
        self._authority = authority
        self._ref = ref
        self._id = ref.id
        self._write_guard = write_guard
        self._turn: Turn | None = None

    @property
    def authority(self) -> Authority:
        """The authority every call through the handle is made as."""
        return self._authority

    @property
    def id(self) -> str:
        """The session's id, exactly as given, or as vfs made it."""
        return self._id

    @property
    def owner_id(self) -> str:
        """What the session is stored under: its one principal's id, its audience's id, or ``system``."""
        return self._ref.owner_id

    @property
    def temp_path(self) -> str | None:
        """The session's own temporary directory, ``/tmp/<owner's segment>/<id>``; reading it does no I/O.

        Only calls through this session read or write there, and ``fs.session`` made it before
        it returned the handle. A line of the shell run through the session finds it in
        ``TMPDIR``. Nothing in it is returned by a search, and it is removed for good with the
        session. It is ``None`` where the root storage keeps no session folders.
        """
        return self._authority.session_folder

    @property
    def parent(self) -> SessionParent | None:
        """The session this one was forked from and the cut, or ``None`` for a session that is no fork.

        It is read with the session's row when the handle is made, so every handle of a fork has
        it. The name is the parent's as it was at the fork: a parent removed since may have left
        it to another session.
        """
        return self._ref.parent

    @property
    def audience(self) -> AsyncSessionAudience:
        """The people the session acts for, and the calls that add or remove a member."""
        return AsyncSessionAudience(self._fs._change_audience, self._ref)

    @property
    def write_guard(self) -> bool:
        """Whether a change through this handle to a file that changed since the session read it is refused."""
        return self._write_guard

    @property
    def turn(self) -> Turn | None:
        """The turn the last ``start_turn`` on this handle returned, or ``None``; reading it does no I/O.

        It is this handle's own: another handle of the same session holds its own turn, and a
        handle is not told when its turn is removed.
        """
        return self._turn

    def _guard(self) -> SessionGuard:
        """The guard of one call: what the session was shown, held against the change, filed under the call's turn."""
        label = current_session(self._fs)
        assert label is not None
        return self._fs._guarded(self._ref, write_guard=self._write_guard, turn_number=label.turn_number)

    # -------------------------------------------------------------------
    # turns
    # -------------------------------------------------------------------

    async def start_turn(self, id: str) -> Turn:
        """Put the handle in the turn ``id``, storing the turn first when the session holds none of that id.

        A turn is one message of the conversation and everything done to answer it. The host
        names it, by the id of the user's message being answered, and every request that
        belongs to that message starts it as the first thing done with its handle: any number
        of starts make one turn. Every call through the handle from then on is filed under the
        turn. Starting an earlier turn again carries it on, and removes nothing.

        The id is held to the rule of a session id. It raises ``TypeError`` for an id that is no
        ``str``, ``ValidationError`` for an unlawful one, and the error of ``vfs.not_found`` for a
        session that is no longer stored. It judges no right, is no use of the session, and
        leaves no row in the call log.
        """
        self._turn = turn = await self._fs._start_turn(self._ref, id)
        return turn

    async def turns(self, *, after: str | None = None, limit: int | None = None) -> TurnPage:
        """One page of the session's turns, oldest first; ``next_after`` of a page is the ``after`` of the next.

        A page holds 100 turns unless ``limit`` names another count. A session with no turn, and
        a session that is no longer stored, give an empty page. An ``after`` no page returned and
        a ``limit`` that is no ``int`` from 1 to 2147483647 raise ``ValidationError``. It judges
        no right and leaves no row in the call log.
        """
        return await self._fs._turns(self._ref, after=after, limit=limit)

    async def rewind(self, *, before_turn: str, files: bool = False, preview: bool = False) -> Rewind:
        """Remove the turn ``before_turn`` and every later one, with what those turns were shown.

        The session then remembers what it remembered before that turn. A file read in a kept
        turn is remembered as that turn read it, the next line of the shell starts where the last
        kept turn left it, and everything done outside every turn is kept. A cut before the first
        turn names the first turn. No file is changed: a file a removed turn changed stays as it
        is. The session's next change to such a file is refused until the file is read again when
        a kept turn, or a call outside every turn, read it; a file only removed turns read is
        changed as written, as a file the session holds no version of.

        A rewind cannot be undone. To keep the old line of the conversation, fork the session
        first. A removed turn's id may be started again, as a new turn with a new number.

        The handle's turn is left as it is. A handle still in a removed turn reads as before, and
        each change through it is refused as ``vfs.not_found`` until it starts a turn. Two calls
        through such a handle still reach a storage: an ``exec``, and a ``cli`` line whose long
        output is saved under the session's folder.

        With ``files=True`` the rewind first puts back every entry the session wrote, made,
        moved, deleted, restored or changed the mode of in those turns, and then removes the
        turns. It is all or nothing. An entry is put back only where nobody else changed it since
        the session's last change, where its earlier path is free and the directory above it
        stands, and where the handle's authority may change it. When any one entry cannot be put
        back, nothing is, no turn is removed, and the rewind raises the first reason's exception,
        whose ``result`` is a report with one error for each such entry. The reason is at
        ``data["vfs.rewind"]["reason"]``: ``changed``, ``not_there``, ``gone``, ``path_taken``,
        ``no_parent``, ``name_too_long`` or ``not_empty``; a missing right is the storage's own
        refusal. ``Rewind.files`` then holds a row for each entry put back, and ``Rewind.edges``
        counts the edge changes of those turns, which are left as they are, as are rights and
        changes made without a session. Each body put back is a new version of its file, and
        what the rewind takes away goes to the trash.

        Every step is an ordinary ``write``, ``delete``, ``restore`` or ``move`` as the handle's
        authority, held to the version the entry was left at. A policy is shown each batch of
        steps as that verb's step, every batch before the first change, and one denial stops the
        rewind with nothing changed; the system authority is asked nothing. A write is shown with
        the content it puts back, and content that cannot be read stops the rewind before any
        policy is asked.

        When another caller changes an entry between the plan and its step, the step is refused,
        the rewind undoes what it sent and raises, and the files stand as the session left them.
        An entry another caller changed again while it was being returned is named in the report
        with the reason ``left``, and stands as the rewind put it. A rewind stopped by a crash or
        a cancel is finished by the same call. Where that call meets a block instead, it changes
        nothing more, and its report names ``left`` each entry the stopped rewind had put back.
        Of two rewinds of one session at once, one finishes; the other, once a step of it is
        refused, undoes nothing and raises :class:`~vfs.exceptions.NotFoundError`.

        ``preview=True`` with ``files=True`` returns the same report and changes nothing: a row
        for each entry with the status it would end with, and an error for each one that blocks.
        It asks no policy, answers ``turns`` and ``stamps`` as 0, and raises only for a session
        or a turn that is not stored. ``preview=True`` alone raises ``ValidationError``.

        It raises ``TypeError`` for an id that is no ``str``, ``ValidationError`` for an unlawful
        one, and ``NotFoundError`` for a session that is no longer stored and for a turn the
        session does not have, in which case nothing is removed. Without ``files`` it judges no
        right, and either way it is no use of the session and leaves no row of its own in the
        call log; the steps of a rewind with files are logged as the calls they are.
        """
        return await self._fs._rewind(self._ref, before_turn, authority=self._authority, files=files, preview=preview)

    async def fork(
        self,
        id: str | None = None,
        *,
        before_turn: str | None = None,
        authority: Authority | None = None,
        principal: str | None = None,
        audience: Sequence[str] | None = None,
        actor: str | None = None,
    ) -> AsyncSession:
        """Make a new session that holds this one's turns, and return its handle.

        ```python
        branch = await session.fork("thread-8", before_turn="msg_5")
        wider = await session.fork(
            "thread-7", audience=["ann", "bob", "cy"], actor="room-bot"
        )
        ```

        A :term:`fork` is a session of its own: this one is left as it is, and a turn started in
        either is the other's no longer. ``id`` names the fork, and vfs makes one when it is
        ``None``. ``before_turn`` names a turn of this session: that turn and every later one are
        left out. With none, every turn is copied. A copied turn keeps its id and its number, and
        the fork's next turn takes the number after them.

        ``principal``, ``audience``, ``actor`` and ``authority`` name the fork's people as
        ``fs.session`` takes them. With none of them the fork is for the handle's own people and
        actor. The new people share at least one person with this session's, and a session of the
        system is forked only to the system. The fork may keep this session's id when its people
        differ, and is refused the same id for the same people.

        When every new person was in this session, the fork also remembers what the copied turns
        were shown and where their shell stood, so its changes are held as this session's would
        be. When any new person was not, the fork is given the turns alone: it remembers nothing
        it was not shown itself, and its shell starts as a new session's does.

        Files are shared and none is copied: a change through either session is seen by the other,
        whose next change to that file is refused until it reads the file again. The fork gets a
        :term:`session folder` of its own, empty, and reaches nothing in this session's folder.
        The handle is in no turn, and takes this handle's ``write_guard``.

        It raises ``TypeError`` for a value of the wrong type and
        :class:`~vfs.exceptions.ValidationError` for an unlawful id or turn id and for people a
        fork may not go to, each before anything is read. It raises
        :class:`~vfs.exceptions.NotFoundError` for a session that is no longer stored and for a
        turn it does not have, and :class:`~vfs.exceptions.WriteConflictError` when the new owner
        already holds a session of the id, when this session's people changed after the handle was
        made, and when this session was rewound while it was being forked. A name being made or
        removed by another call raises :class:`~vfs.exceptions.VFSError` with one retryable
        ``vfs.unavailable`` error. A refusal forks nothing. A fork whose last commit landed and whose
        answer was lost, or whose folder could not be made, stands all the same: a second call
        then raises ``vfs.exists`` and says it is the same fork, and ``fs.session`` opens it. It
        judges no right and leaves no row in the call log.
        """
        return await self._fs._fork(
            self,
            self._ref,
            id,
            before_turn=before_turn,
            authority=authority,
            principal=principal,
            audience=audience,
            actor=actor,
        )

    def __reduce__(self) -> NoReturn:
        raise TypeError(_UNPICKLABLE_DETAIL)

    # -------------------------------------------------------------------
    # reads
    # -------------------------------------------------------------------

    async def read(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
        verify: bool = True,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]:
        return await self._guard().read(
            path, paths, columns=columns, authority=self._authority, verify=verify, range=range, version=version
        )

    async def stat(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return await self._fs.stat(path, paths, columns=columns, authority=self._authority)

    async def versions(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
    ) -> Versions:
        return await self._fs.versions(path, paths, after=after, limit=limit, authority=self._authority)

    async def ls(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return await self._fs.ls(path, paths, after=after, limit=limit, columns=columns, authority=self._authority)

    async def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: AbstractSet[str] | Sequence[str] | None = None,
    ) -> Rows[EntryRow]:
        return await self._fs.tree(
            path, max_depth, after=after, limit=limit, columns=columns, authority=self._authority
        )

    # -------------------------------------------------------------------
    # mutations
    # -------------------------------------------------------------------

    async def write(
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
        return await self._guard().write(
            entries,
            path=path,
            content=content,
            data=data,
            if_absent=if_absent,
            append=append,
            parents=parents,
            executable=executable,
            request_key=request_key,
            authority=self._authority,
        )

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
    ) -> Rows[Change]:
        return await self._guard().edit(
            path, old, new, edits, paths, replace_all, request_key=request_key, authority=self._authority
        )

    async def delete(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        cascade: bool = True,
        request_key: str | None = None,
    ) -> Rows[Change]:
        guard = self._guard()
        return await guard.delete(path, paths, cascade=cascade, request_key=request_key, authority=self._authority)

    async def restore(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        to: str | None = None,
        parents: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return await self._guard().restore(
            path, paths, to=to, parents=parents, request_key=request_key, authority=self._authority
        )

    async def destroy(self, path: str = "/trash") -> Rows[Change]:
        return await self._guard().destroy(path, authority=self._authority)

    async def accept_body(self, path: str) -> Rows[Change]:
        return await self._guard().accept_body(path, authority=self._authority)

    async def mkdir(
        self, path: str, *, parents: bool = False, exist_ok: bool = False, request_key: str | None = None
    ) -> Rows[Change]:
        return await self._guard().mkdir(
            path, parents=parents, exist_ok=exist_ok, request_key=request_key, authority=self._authority
        )

    async def mkedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        provenance: AuthoredProvenance = "system",
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        return await self._guard().mkedge(
            edges,
            source=source,
            target=target,
            edge_type=edge_type,
            provenance=provenance,
            request_key=request_key,
            authority=self._authority,
        )

    async def rmedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        request_key: str | None = None,
    ) -> Rows[EdgeChange]:
        return await self._guard().rmedge(
            edges,
            source=source,
            target=target,
            edge_type=edge_type,
            request_key=request_key,
            authority=self._authority,
        )

    async def move(
        self,
        src: str | None = None,
        dest: str | None = None,
        moves: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return await self._guard().move(
            src, dest, moves, replace=replace, request_key=request_key, authority=self._authority
        )

    async def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        replace: bool = False,
        request_key: str | None = None,
    ) -> Rows[Change]:
        return await self._guard().copy(
            src, dest, copies, replace=replace, request_key=request_key, authority=self._authority
        )

    async def chmod(
        self,
        path: str | None = None,
        paths: Sequence[str] | None = None,
        *,
        executable: bool,
    ) -> Rows[Change]:
        """Set or clear the executable bit of a file, or of each file in ``paths``, as the session's caller.

        The same as the router's ``chmod``: the rung of an edit, or the file's owner; one more version when the
        bit changes, ``unchanged`` when it does not; ``unsupported`` where the storage keeps no bit.
        """
        return await self._guard().chmod(path, paths, executable=executable, authority=self._authority)

    # -------------------------------------------------------------------
    # find, execution
    # -------------------------------------------------------------------

    async def glob(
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
        return await self._fs.glob(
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
            authority=self._authority,
        )

    async def grep(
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
        return await self._fs.grep(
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
            authority=self._authority,
        )

    async def search(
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
        return await self._fs.search(
            query,
            limit=limit,
            paths=paths,
            ext=ext,
            ext_not=ext_not,
            globs=globs,
            globs_not=globs_not,
            columns=columns,
            authority=self._authority,
        )

    async def traverse(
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
        return await self._fs.traverse(
            method,
            path,
            paths,
            depth=depth,
            edge_types=edge_types,
            edge_types_not=edge_types_not,
            minimal=minimal,
            limit=limit,
            columns=columns,
            authority=self._authority,
        )

    async def cli(
        self, line: str, *, cwd: str | None = None, stdin: bytes = b"", limits: Mapping[str, int] | None = None
    ) -> Run:
        """Run a line of bash as one of the session's calls: what it shows is remembered, what it changes held.

        Each line is a new shell, started in the directory where the session's last line ended
        and with the variables that line had exported. ``cwd`` starts this one line elsewhere,
        and moves the session only when the line leaves it by a ``cd``. Nothing else of a shell
        is kept: no unexported variable, function, option, alias or history. A line that did not
        parse, or that a budget, the deadline or a cancel ended, keeps nothing. A line in a turn
        starts from the nearest turn at or below its own that kept a state, and a line outside
        any turn keeps a shell of its own. More than 32,768 bytes of exported variables are not
        kept: the directory is, and the result carries one warning of kind
        ``vfs.budget_exhausted.truncated``.

        A ``cat`` leaves the version it showed, and a redirect, an ``mv`` or an ``rm`` in the
        same line or a later one is held to it. A ``sed -i`` reads the file itself, so it is held
        to what that read showed. A ``>>`` is an append and is never held, and an ``ls`` and a
        ``grep -r`` read no file. A refused change prints the shell's words for it, and the result
        keeps one warning of kind ``vfs.conflict.changed``.
        """
        return await self._fs._session_cli(
            self._guard(), line, cwd=cwd, stdin=stdin, limits=limits, authority=self._authority
        )

    async def exec(
        self,
        path: str,
        args: tuple[str, ...] | list[str] = (),
        *,
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: str = "/",
        env: Mapping[str, str] | None = None,
    ) -> Run:
        """Run the thing at ``path`` as the session's authority, cutting and saving long streams.

        A stored script run through the handle is one of the session's calls, as a line is:
        what it reads is remembered, and what it changes is held to what the session was shown
        and filed under the handle's turn. A script never reads or updates the session's stored
        shell state. A tool's words are bound by its schema, and connected ``stdin`` is bound to
        one argument or the call is refused with status ``2``; any ``@path`` reads and tool body
        verbs run inside the session's scope without passing through the write guard.
        """
        return await self._fs._session_exec(
            self._guard(),
            path,
            args,
            arguments=arguments,
            stdin=stdin,
            cwd=cwd,
            env=env,
            authority=self._authority,
        )

    # -------------------------------------------------------------------
    # grants
    # -------------------------------------------------------------------

    async def grant(self, path: str, principal: str, level: GrantLevel, *, request_key: str | None = None) -> Grants:
        return await self._guard().grant(path, principal, level, request_key=request_key, authority=self._authority)

    async def revoke(self, path: str, principal: str, *, request_key: str | None = None) -> Grants:
        return await self._guard().revoke(path, principal, request_key=request_key, authority=self._authority)

    async def grants(self, path: str) -> Grants:
        return await self._fs.grants(path, authority=self._authority)

    async def set_posture(self, path: str, posture: Posture) -> Grants:
        return await self._guard().set_posture(path, posture, authority=self._authority)

    async def add_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        return await self._guard().add_member(group, member, path=path, authority=self._authority)

    async def remove_member(self, group: str, member: str, *, path: str = "/") -> Grants:
        return await self._guard().remove_member(group, member, path=path, authority=self._authority)
