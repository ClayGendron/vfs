"""AsyncSession — an authority-scoped facade over one ``AsyncVirtualFileSystem``.

A session holds exactly one :class:`~vfs.authority.Authority` and its own
lifecycle, nothing more. Every verb delegates into the router's ordinary
funnel with ``authority=`` filled in, so a session-mediated call and the
direct call with the same authority return the same result — there is no
second dispatch path. The session is sugar; the funnel is the gate.

    async with vfs.open_session(Authority.of(Principal("alice"))) as s:
        result = await s.read("/reports/q2.md")      # no identity argument

Closed is final: a verb on a closed session refuses with a structured
error, and the session never reopens.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, Literal

from vfs.ops import TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT
from vfs.results import ErrorKind, Result, classified
from vfs.shell import LineResult, refused_line

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from types import TracebackType

    from vfs.authority import Authority
    from vfs.base import AsyncVirtualFileSystem
    from vfs.models import Edge, Entry, Observation
    from vfs.ops import ByteRange, CaseMode, GrepOutputMode, TwoPathOperation
    from vfs.paths import ObjectKind
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation


# ---------------------------------------------------------------------------
# The closed fact
# ---------------------------------------------------------------------------


CLOSED_SESSION_DETAIL: Final = "the session is closed and cannot reopen; open a new one"
"""The one sentence of the closed fact: the refusal's detail and the reopen error's message, in either shape."""


def closed_refusal(op: str) -> Result:
    """The one refusal a closed session answers every verb with, in either shape."""
    fact = classified(ErrorKind.invalid, detail=CLOSED_SESSION_DETAIL)
    return Result(ops=(op,), errors=[fact])


class AsyncSession:
    """One authority, one filesystem, one lifecycle.

    Open it as an async context manager or call :meth:`close` yourself;
    either way a closed session stays closed. The held authority is a
    value — rights are re-derived by the funnel on every call, never
    cached here. A session's keyed verbs take ``request_key`` and send it
    with the session's authority.
    """

    __slots__ = ("_authority", "_closed", "_fs")

    def __init__(self, fs: AsyncVirtualFileSystem, authority: Authority) -> None:
        self._fs = fs
        self._authority = authority
        self._closed = False

    @property
    def authority(self) -> Authority:
        return self._authority

    @property
    def closed(self) -> bool:
        return self._closed

    async def close(self) -> None:
        """Close the session — idempotent, and final."""
        self._close_now()

    async def __aenter__(self) -> AsyncSession:
        if self._closed:
            raise ValueError(CLOSED_SESSION_DETAIL)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    # -------------------------------------------------------------------
    # reads
    # -------------------------------------------------------------------

    async def read(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        columns: frozenset[str] | None = None,
        range: ByteRange | tuple[int, int] | list[int] | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("read")) is not None:
            return refusal
        return await self._fs.read(path, observations, columns=columns, authority=self._authority, range=range)

    async def stat(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        columns: frozenset[str] | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("stat")) is not None:
            return refusal
        return await self._fs.stat(path, observations, columns=columns, authority=self._authority)

    async def ls(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("ls")) is not None:
            return refusal
        return await self._fs.ls(
            path, observations, after=after, limit=limit, columns=columns, authority=self._authority
        )

    async def tree(
        self,
        path: str,
        max_depth: int | None = None,
        *,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("tree")) is not None:
            return refusal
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
        request_key: str | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("write")) is not None:
            return refusal
        return await self._fs.write(
            entries,
            path=path,
            content=content,
            data=data,
            if_absent=if_absent,
            append=append,
            parents=parents,
            request_key=request_key,
            authority=self._authority,
        )

    async def edit(
        self,
        path: str | None = None,
        old: str | None = None,
        new: str | None = None,
        edits: list[EditOperation] | None = None,
        observations: list[Observation] | None = None,
        replace_all: bool = False,
        *,
        request_key: str | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("edit")) is not None:
            return refusal
        return await self._fs.edit(
            path, old, new, edits, observations, replace_all, request_key=request_key, authority=self._authority
        )

    async def delete(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        cascade: bool = True,
        request_key: str | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("delete")) is not None:
            return refusal
        return await self._fs.delete(
            path, observations, cascade=cascade, request_key=request_key, authority=self._authority
        )

    async def restore(
        self,
        path: str | None = None,
        observations: list[Observation] | None = None,
        *,
        request_key: str | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("restore")) is not None:
            return refusal
        return await self._fs.restore(path, observations, request_key=request_key, authority=self._authority)

    async def destroy(self, path: str = "/.vfs/trash") -> Result:
        if (refusal := self._refuse_closed("destroy")) is not None:
            return refusal
        return await self._fs.destroy(path, authority=self._authority)

    async def mkdir(
        self, path: str, *, parents: bool = False, exist_ok: bool = False, request_key: str | None = None
    ) -> Result:
        if (refusal := self._refuse_closed("mkdir")) is not None:
            return refusal
        return await self._fs.mkdir(
            path, parents=parents, exist_ok=exist_ok, request_key=request_key, authority=self._authority
        )

    async def mkedge(
        self,
        edges: Sequence[Edge] | None = None,
        *,
        source: str | None = None,
        target: str | None = None,
        edge_type: str | None = None,
        provenance: Literal["user", "agent", "system"] = "system",
        request_key: str | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("mkedge")) is not None:
            return refusal
        return await self._fs.mkedge(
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
    ) -> Result:
        if (refusal := self._refuse_closed("rmedge")) is not None:
            return refusal
        return await self._fs.rmedge(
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
        request_key: str | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("move")) is not None:
            return refusal
        return await self._fs.move(src, dest, moves, request_key=request_key, authority=self._authority)

    async def copy(
        self,
        src: str | None = None,
        dest: str | None = None,
        copies: Sequence[TwoPathOperation | tuple[str, str]] | None = None,
        *,
        request_key: str | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("copy")) is not None:
            return refusal
        return await self._fs.copy(src, dest, copies, request_key=request_key, authority=self._authority)

    # -------------------------------------------------------------------
    # find, execution
    # -------------------------------------------------------------------

    async def glob(
        self,
        pattern: str,
        *,
        paths: tuple[str, ...] = (),
        observations: list[Observation] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: str | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("glob")) is not None:
            return refusal
        return await self._fs.glob(
            pattern,
            paths=paths,
            observations=observations,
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
        paths: tuple[str, ...] = (),
        observations: list[Observation] | None = None,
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
        columns: frozenset[str] | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("grep")) is not None:
            return refusal
        return await self._fs.grep(
            pattern,
            paths=paths,
            observations=observations,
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
        paths: tuple[str, ...] = (),
        observations: list[Observation] | None = None,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: frozenset[str] | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("search")) is not None:
            return refusal
        return await self._fs.search(
            query,
            limit=limit,
            paths=paths,
            observations=observations,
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
        observations: list[Observation] | None = None,
        *,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
    ) -> Result:
        if (refusal := self._refuse_closed("traverse")) is not None:
            return refusal
        return await self._fs.traverse(
            method,
            path,
            observations,
            depth=depth,
            edge_types=edge_types,
            edge_types_not=edge_types_not,
            minimal=minimal,
            limit=limit,
            columns=columns,
            authority=self._authority,
        )

    async def cli(
        self, line: str, *, cwd: str = "/", stdin: bytes = b"", limits: Mapping[str, int] | None = None
    ) -> LineResult:
        if (refusal := self._refuse_closed("cli")) is not None:
            return refused_line(refusal.errors[0])
        return await self._fs.cli(line, cwd=cwd, stdin=stdin, limits=limits, authority=self._authority)

    async def run(self, path: str, *, arguments: dict[str, Any] | None = None) -> Result:
        if (refusal := self._refuse_closed("run")) is not None:
            return refusal
        return await self._fs.run(path, arguments=arguments, authority=self._authority)

    # -------------------------------------------------------------------
    # grants
    # -------------------------------------------------------------------

    async def grant(self, path: str, principal: str, level: GrantLevel, *, request_key: str | None = None) -> Result:
        if (refusal := self._refuse_closed("grant")) is not None:
            return refusal
        return await self._fs.grant(path, principal, level, request_key=request_key, authority=self._authority)

    async def revoke(self, path: str, principal: str, *, request_key: str | None = None) -> Result:
        if (refusal := self._refuse_closed("revoke")) is not None:
            return refusal
        return await self._fs.revoke(path, principal, request_key=request_key, authority=self._authority)

    async def grants(self, path: str) -> Result:
        if (refusal := self._refuse_closed("grants")) is not None:
            return refusal
        return await self._fs.grants(path, authority=self._authority)

    async def set_posture(self, path: str, posture: Posture) -> Result:
        if (refusal := self._refuse_closed("set_posture")) is not None:
            return refusal
        return await self._fs.set_posture(path, posture, authority=self._authority)

    async def add_member(self, group: str, member: str, *, path: str = "/") -> Result:
        if (refusal := self._refuse_closed("add_member")) is not None:
            return refusal
        return await self._fs.add_member(group, member, path=path, authority=self._authority)

    async def remove_member(self, group: str, member: str, *, path: str = "/") -> Result:
        if (refusal := self._refuse_closed("remove_member")) is not None:
            return refusal
        return await self._fs.remove_member(group, member, path=path, authority=self._authority)

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _close_now(self) -> None:
        """The one line of closing, synchronous so the sync twin can close without a loop."""
        self._closed = True

    def _refuse_closed(self, op: str) -> Result | None:
        """The structured refusal a closed session answers every verb with."""
        return None if not self._closed else closed_refusal(op)
