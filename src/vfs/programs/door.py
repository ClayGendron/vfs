"""The door: the way a program calls a verb by name, such as ``search``, as its caller.

A file call answers what a file can. A ranking, the index, many rows in one call, and a change held to a version
the program names are a verb's, so a run whose caller asks with :data:`DOOR_ASK` is handed eight tools:

    from host import tools
    for row in tools.search("quarterly budget", limit=2)["rows"]:
        print(row["path"])

:class:`Door` is one run's, made beside its :class:`~vfs.programs.caller_files.CallerFiles`, and the verbs of both
are counted by one charge. Each call is one verb, awaited in the tool's own task on the file system's loop, so its
policy step and its row of the call log are beneath the ``exec``, as a file call's are.

**The answer is the verb's own**, as JSON, and a refusal is an answer: nothing is raised in the program for one. It
is told an exception for an argument no tool takes, which wasiverse refuses before any code here runs, and for a
verb that broke inside vfs, with none of its text.

**A body is handed over whole with its ``vid``, or in part without one**, so what a program writes back over the
version it read is never a file cut short.

**The ask is no permission.** It guards a program that did not mean to, and adds no right: every call is judged as
the caller, whom no argument names. What closes the door is a policy that denies an ``exec`` whose ``env`` holds it.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol

from pydantic import ValidationError
from wasiverse.tools import ToolError, tool

from vfs.deadline import verb_ceilings
from vfs.models import Entry
from vfs.ops import CaseMode  # noqa: TC001 - a tool's schema is read from its hints as it is made
from vfs.paths import ObjectKind, Path
from vfs.programs.caller_files import ProgramRouter, is_a_start_miss
from vfs.result_errors import ErrorKind, classified
from vfs.results import Outcome, refused, validation_message
from vfs.session_guard import SessionGuard
from vfs.shell.host_components import LINE_FACTS, RefusalLog
from vfs.shell.invocation import absolute, is_stat_miss

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence

    from wasiverse import Errno
    from wasiverse.tools import Tool

    from vfs.authority import Authority
    from vfs.models import Change, EntryRow, GrepHit
    from vfs.ops import GrepOutputMode
    from vfs.result_errors import ResultError
    from vfs.results import Ranking, Rows
    from vfs.vid import VidOrAbsent

DOOR_ASK: Final = "VFS_DOOR"
"""The variable that asks for the door: with the value ``1`` in a run's environment it is open, and with no other."""

DOOR_PROGRAMS: Final = frozenset({"js", "perl", "python"})
"""The programs that can call a tool. The ask is ignored for any other, so an exported one stops no word of a line."""

DOOR_BODY_BYTES: Final = 4 << 20
"""The bytes of the bodies of one ``read``, and of the result of one ``edit``."""

DOOR_ROWS: Final = 10_000
"""The rows of one ``glob``, and the items of ``paths`` and of ``entries``."""

DOOR_SEARCH_ROWS: Final = 1_000
"""The rows of one ``search``."""

DOOR_REQUESTS_PER_VERB_CALL: Final = 4
"""The requests a run may send for each verb call it may make, so that its verb calls, which end it, run out first."""

DOOR_REQUEST_BYTES: Final = 16 << 20
"""The bytes of all the requests of one run together."""

FAULT_CHARACTERS: Final = 1_000
"""The characters kept of a refusal, and of the text of a verb that broke. Either may hold what the program sent."""

_NAMED_CHARACTERS: Final = 200
_CHANGES: Final = frozenset({"write", "edit", "delete"})
_LARGEST_COUNT: Final = (1 << 64) - 1
_LARGEST_OFFSET: Final = (1 << 31) - 1


# ---------------------------------------------------------------------------
# What the door calls its verbs on
# ---------------------------------------------------------------------------


class DoorRouter(ProgramRouter, Protocol):
    """The verbs a program reaches, by its file calls and by name, each called with the caller's authority.

    :class:`~vfs.AsyncVirtualFileSystem` is one, and a session's guard, :class:`~vfs.session_guard.SessionGuard`,
    is another.
    """

    async def search(
        self,
        query: str,
        *,
        limit: int = ...,
        paths: Sequence[str] | None = ...,
        ext: tuple[str, ...] = ...,
        ext_not: tuple[str, ...] = ...,
        globs: tuple[str, ...] = ...,
        globs_not: tuple[str, ...] = ...,
        authority: Authority | None = ...,
    ) -> Ranking: ...

    async def glob(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = ...,
        ext: tuple[str, ...] = ...,
        ext_not: tuple[str, ...] = ...,
        globs_not: tuple[str, ...] = ...,
        case_mode: CaseMode = ...,
        kind: ObjectKind | None = ...,
        after: str | None = ...,
        limit: int | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[EntryRow]: ...

    async def grep(
        self,
        pattern: str,
        *,
        paths: Sequence[str] | None = ...,
        ext: tuple[str, ...] = ...,
        ext_not: tuple[str, ...] = ...,
        globs: tuple[str, ...] = ...,
        globs_not: tuple[str, ...] = ...,
        case_mode: CaseMode = ...,
        fixed_strings: bool = ...,
        word_regexp: bool = ...,
        invert_match: bool = ...,
        output_mode: GrepOutputMode = ...,
        max_count: int | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[GrepHit]: ...

    async def stat(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        columns: frozenset[str] | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[EntryRow]: ...

    async def read(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        columns: frozenset[str] | None = ...,
        authority: Authority | None = ...,
        range: tuple[int, int] | None = ...,
    ) -> Rows[EntryRow]: ...

    async def write(
        self,
        entries: Iterable[Entry] | None = ...,
        *,
        path: str | None = ...,
        content: str | None = ...,
        data: bytes | None = ...,
        if_vid: VidOrAbsent | None = ...,
        if_absent: bool = ...,
        append: bool = ...,
        parents: bool = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def edit(
        self,
        path: str | None = ...,
        old: str | None = ...,
        new: str | None = ...,
        *,
        replace_all: bool = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...

    async def delete(
        self,
        path: str | None = ...,
        paths: Sequence[str] | None = ...,
        *,
        cascade: bool = ...,
        if_vid: VidOrAbsent | None = ...,
        authority: Authority | None = ...,
    ) -> Rows[Change]: ...


# ---------------------------------------------------------------------------
# The door of one run
# ---------------------------------------------------------------------------


class DoorFault(NamedTuple):
    """A call of the door that broke inside vfs: its tool, and the error, for the host's log alone."""

    tool: str
    error: str


class Door:
    """The verbs one run of a program may call by name, as *who*.

    *router* and *windows* are the two that the run's :class:`~vfs.programs.caller_files.CallerFiles` is handed: a
    session's guard and the file system itself, or the file system and ``None``. *cwd* is the run's directory,
    from which a relative path is read. *charge* is called once before each verb and never otherwise; an ``Errno``
    it returns refuses the call, and no verb is called.

    ``faults`` are the calls that broke inside vfs, and :attr:`evidence` the verbs that were refused.

    Each public coroutine is one tool. Its hints are the tool's schema and its docstring is the tool's help, so
    both are written for whoever writes the program.
    """

    def __init__(
        self,
        router: DoorRouter,
        who: Authority,
        cwd: Path,
        *,
        charge: Callable[[], Errno | None],
        windows: DoorRouter | None = None,
    ) -> None:
        self._router = router
        self._bodies = router if windows is None else windows
        self._who = who
        self._cwd = str(cwd)
        self._charge = charge
        self._tasks: set[asyncio.Task[Any]] = set()
        self._refused_changes = RefusalLog()
        self._refused_reads = RefusalLog()
        self.faults: list[DoorFault] = []

    @property
    def evidence(self) -> list[ResultError]:
        """The verbs that were refused, each once and as a warning: every change first, then the reads.

        A program that drops the answer of a ``write`` leaves no other sign that it was lost, so no number of
        refused reads hides one. A ``stat`` that found nothing is not kept, nor a path that is not there in one of
        a host's folders, nor an ask that was refused before its verb.
        """
        return [*self._refused_changes.evidence, *self._refused_reads.evidence]

    def tools(self) -> list[Tool]:
        """The eight tools, each named as its verb."""
        verbs = (self.search, self.glob, self.grep, self.stat, self.read, self.write, self.edit, self.delete)
        return [tool(verb) for verb in verbs]

    async def settled(self) -> None:
        """Wait until no verb of the door is at work, so that no change lands after the run has answered.

        wasiverse cancels a tool's task at a stop and does not wait for it. A cancel that arrives here meanwhile is
        raised once they have ended.
        """
        kept: asyncio.CancelledError | None = None
        while running := {task for task in self._tasks if not task.done()}:
            try:
                await asyncio.wait(running)
            except asyncio.CancelledError as cancel:
                kept = cancel
        if kept is not None:
            raise kept

    # -------------------------------------------------------------------
    # The tools that change nothing
    # -------------------------------------------------------------------

    async def search(
        self,
        query: str,
        limit: int = 10,
        paths: list[str] | None = None,
        globs: list[str] | None = None,
        globs_not: list[str] | None = None,
        ext: list[str] | None = None,
        ext_not: list[str] | None = None,
    ) -> dict[str, Any]:
        """Rank your files against a query. The rows come best first, each with its path and its score.

        Args:
            query: What to look for, in words.
            limit: The most rows to answer, at most 1,000.
            paths: The folders to search beneath. The directory the program runs in where none is given.
            globs: Search only files whose path matches one of these patterns.
            globs_not: Leave out files whose path matches one of these patterns.
            ext: Search only files with one of these extensions, such as md.
            ext_not: Leave out files with one of these extensions.
        """

        def asked() -> Callable[[], Awaitable[Outcome]]:
            _bounded("search", "limit", limit, DOOR_SEARCH_ROWS)
            roots = self._roots("search", paths)
            return lambda: self._router.search(
                query,
                limit=limit,
                paths=roots,
                globs=tuple(globs or ()),
                globs_not=tuple(globs_not or ()),
                ext=tuple(ext or ()),
                ext_not=tuple(ext_not or ()),
                authority=self._who,
            )

        return await self._call("search", asked)

    async def glob(
        self,
        pattern: str,
        paths: list[str] | None = None,
        kind: ObjectKind | None = None,
        globs_not: list[str] | None = None,
        ext: list[str] | None = None,
        ext_not: list[str] | None = None,
        case_mode: CaseMode = "sensitive",
        after: str | None = None,
        limit: int = 1_000,
    ) -> dict[str, Any]:
        """List the files and folders whose path matches a pattern, in path order.

        Args:
            pattern: The pattern, such as *.md or src/**/*.py.
            paths: The folders to look beneath. The directory the program runs in where none is given.
            kind: Answer only files, or only directories.
            globs_not: Leave out paths that match one of these patterns.
            ext: Answer only files with one of these extensions, such as md.
            ext_not: Leave out files with one of these extensions.
            case_mode: How the case of letters is treated.
            after: Go on after this path. Pass the next_after of an answer that was cut at its limit.
            limit: The most rows to answer, at most 10,000.
        """

        def asked() -> Callable[[], Awaitable[Outcome]]:
            _bounded("glob", "limit", limit, DOOR_ROWS)
            roots, past = self._roots("glob", paths), self._at("glob", after)
            return lambda: self._router.glob(
                pattern,
                paths=roots,
                kind=kind,
                globs_not=tuple(globs_not or ()),
                ext=tuple(ext or ()),
                ext_not=tuple(ext_not or ()),
                case_mode=case_mode,
                after=past,
                limit=limit,
                authority=self._who,
            )

        return await self._call("glob", asked)

    async def grep(
        self,
        pattern: str,
        paths: list[str] | None = None,
        globs: list[str] | None = None,
        globs_not: list[str] | None = None,
        ext: list[str] | None = None,
        ext_not: list[str] | None = None,
        case_mode: CaseMode = "sensitive",
        fixed_strings: bool = False,
        word_regexp: bool = False,
        invert_match: bool = False,
        max_count: int | None = None,
        output_mode: Literal["files", "count"] = "files",
    ) -> dict[str, Any]:
        """Name the files that hold a line matching a pattern, or count the lines of each. No line is answered.

        Args:
            pattern: A regular expression, or plain text with fixed_strings, that holds at least three plain characters
                in a row.
            paths: The files and folders to search. The directory the program runs in where none is given.
            globs: Search only files whose path matches one of these patterns.
            globs_not: Leave out files whose path matches one of these patterns.
            ext: Search only files with one of these extensions, such as md.
            ext_not: Leave out files with one of these extensions.
            case_mode: How the case of letters is treated.
            fixed_strings: Take the pattern as plain text.
            word_regexp: Match whole words only.
            invert_match: Match the lines that do not hold the pattern.
            max_count: Stop at this many matches in each file.
            output_mode: Name the files, or name each with its count of matching lines.
        """

        def asked() -> Callable[[], Awaitable[Outcome]]:
            roots = self._roots("grep", paths)
            return lambda: self._router.grep(
                pattern,
                paths=roots,
                globs=tuple(globs or ()),
                globs_not=tuple(globs_not or ()),
                ext=tuple(ext or ()),
                ext_not=tuple(ext_not or ()),
                case_mode=case_mode,
                fixed_strings=fixed_strings,
                word_regexp=word_regexp,
                invert_match=invert_match,
                max_count=max_count,
                output_mode=output_mode,
                authority=self._who,
            )

        return await self._call("grep", asked)

    async def stat(self, path: str | None = None, paths: list[str] | None = None) -> dict[str, Any]:
        """Say what stands at a path, or at each of many: its kind, its size, its times and its vid.

        Args:
            path: One path.
            paths: Many paths, at most 10,000, in place of path.
        """

        def asked() -> Callable[[], Awaitable[Outcome]]:
            one, many = self._at("stat", path), self._all("stat", paths)
            return lambda: self._router.stat(one, many, authority=self._who)

        return await self._call("stat", asked)

    async def read(
        self,
        path: str | None = None,
        paths: list[str] | None = None,
        start: int | None = None,
        length: int | None = None,
    ) -> dict[str, Any]:
        """Read a text file, or many, at most 4 MiB a call. The text of each is in its row's content.

        A row of a whole file has the vid of the version you read, for write's if_vid. A row of a part has none. A
        call that reaches 4 MiB stops there, so compare the rows with the paths you sent and ask again for the rest.

        Args:
            path: One path.
            paths: Many paths, at most 10,000, in place of path.
            start: The byte to start at. For the next part, add a row's range_start and its range_length.
            length: The most bytes to read of each file, at most 4,194,304.
        """

        def asked() -> Callable[[], Awaitable[Outcome]]:
            if start is not None:
                _bounded("read", "start", start, _LARGEST_OFFSET, least=0)
            if length is not None and not 0 < length <= DOOR_BODY_BYTES:
                raise _Refused(_invalid(f"read: ask for at most {DOOR_BODY_BYTES} bytes a call, and at least 1"))
            one, many = self._at("read", path), self._all("read", paths)
            span = (start or 0, DOOR_BODY_BYTES if length is None else length)
            in_part = start is not None or length is not None
            return lambda: self._read(one, many, span, in_part=in_part)

        return await self._call("read", asked)

    # -------------------------------------------------------------------
    # The tools that change a file
    # -------------------------------------------------------------------

    async def write(
        self,
        path: str | None = None,
        content: str | None = None,
        entries: dict[str, str] | None = None,
        if_vid: str | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
    ) -> dict[str, Any]:
        """Write one text file, or many in one call. A program can lose a write and go on, so look at success.

        Args:
            path: The file to write, with content.
            content: Its text.
            entries: Many files in place of path and content, at most 10,000, each path with its text.
            if_vid: Write only over this version of path, or with "absent" only where no file is.
            if_absent: Refuse the call where any of the files is there already.
            append: Add to the end of the file.
            parents: Make the folders that are missing.
        """

        def asked() -> Callable[[], Awaitable[Outcome]]:
            one = self._at("write", path)
            many = None if entries is None else self._entries(entries)
            return lambda: self._router.write(
                many,
                path=one,
                content=content,
                if_vid=if_vid,
                if_absent=if_absent,
                append=append,
                parents=parents,
                authority=self._who,
            )

        return await self._call("write", asked)

    async def edit(self, path: str, old: str, new: str, replace_all: bool = False) -> dict[str, Any]:
        """Replace text in one file, which is at most 4 MiB afterwards.

        Args:
            path: The file.
            old: The text to replace, which must be in the file once unless replace_all is set.
            new: The text to put there.
            replace_all: Replace every place that old is found.
        """

        def asked() -> Callable[[], Awaitable[Outcome]]:
            one = self._at("edit", path)
            return lambda: self._router.edit(one, old, new, replace_all=replace_all, authority=self._who)

        return await self._call("edit", asked)

    async def delete(
        self,
        path: str | None = None,
        paths: list[str] | None = None,
        cascade: bool = False,
        if_vid: str | None = None,
    ) -> dict[str, Any]:
        """Delete a file or an empty folder, or many. What is deleted goes to the trash.

        Args:
            path: One path.
            paths: Many paths, at most 10,000, in place of path.
            cascade: Delete a folder with everything beneath it.
            if_vid: Delete path only where this version of it stands.
        """

        def asked() -> Callable[[], Awaitable[Outcome]]:
            one, many = self._at("delete", path), self._all("delete", paths)
            return lambda: self._router.delete(one, many, cascade=cascade, if_vid=if_vid, authority=self._who)

        return await self._call("delete", asked)

    # -------------------------------------------------------------------
    # One call
    # -------------------------------------------------------------------

    async def _call(self, name: str, asked: Callable[[], Callable[[], Awaitable[Outcome]]]) -> dict[str, Any]:
        """The payload of one call of the tool *name*: the ask checked, the charge taken, and the verb awaited.

        *asked* checks what the program sent and answers the verb to await, or raises :class:`_Refused`, which
        costs no charge. Any other error is vfs's own fault, and the program is told no more than that.
        """
        task = asyncio.current_task()
        assert task is not None
        self._tasks.add(task)
        task.add_done_callback(self._ended)
        try:
            try:
                verb = asked()
            except _Refused as refusal:
                return _payload(refused(name, refusal.error))
            if self._charge() is not None:
                spent = classified(ErrorKind.budget_exhausted, detail="the run has stopped and calls no more verbs")
                return _payload(refused(name, spent))
            with verb_ceilings(read_bytes=DOOR_BODY_BYTES, edit_bytes=DOOR_BODY_BYTES):
                answer = await verb()
            self._keep(name, answer)
            return _payload(answer)
        except Exception as exc:
            self.faults.append(DoorFault(name, f"{type(exc).__name__}: {exc}"[:FAULT_CHARACTERS]))
            raise ToolError(f"{name} failed (internal error)") from exc

    def _ended(self, task: asyncio.Task[Any]) -> None:
        """Let go of a call that ended, its error read, since a stopped run asks for none."""
        self._tasks.discard(task)
        if not task.cancelled():
            task.exception()

    def _keep(self, name: str, answer: Outcome) -> None:
        """Keep the refusals of *answer* that the run's caller is shown, each cut to :data:`FAULT_CHARACTERS`.

        A verb may quote what it was sent, a pattern in its message and a path in ``raw``. The program has the
        whole answer; its caller did not ask for the text.
        """
        for whole in answer.failures:
            data = {key: value for key, value in (whole.data or {}).items() if key != "raw"}
            fact = whole.model_copy(update={"message": whole.message[:FAULT_CHARACTERS], "data": data or None})
            if name in _CHANGES:
                self._refused_changes.keep(fact)
            elif not (is_stat_miss(fact.kind) if name == "stat" else is_a_start_miss(fact, str(fact.path), None)):
                self._refused_reads.keep(fact)

    async def _read(
        self, path: str | None, paths: list[str] | None, span: tuple[int, int], *, in_part: bool
    ) -> Rows[EntryRow]:
        """One ``read`` of *span* of each file, its rows as the program is handed them.

        A session's guard would stamp every row, so the read is made on the file system and the guard is told of
        the bodies that were handed over alone.
        """
        answer = await self._bodies.read(path, paths, range=span, authority=self._who)
        rows: list[EntryRow] = []
        shown: list[EntryRow] = []
        cut: list[ResultError] = []
        for row in answer.rows:
            if row.source == "bytes":
                rows.append(row.model_copy(update={"content": None, "populated": row.populated - {"content"}}))
            elif _is_whole(row):
                rows.append(row)
                shown.append(row)
            elif in_part:
                rows.append(row.model_copy(update={"vid": None, "populated": row.populated - {"vid"}}))
                shown += [row] if row.range_length else []
            else:
                detail = f"read: {row.path} is {row.size_bytes} bytes; read it with start and length"
                cut.append(classified(ErrorKind.truncated, row.path, detail=detail))
        if isinstance(self._router, SessionGuard):
            self._router.remember(answer.model_copy(update={"rows": tuple(shown)}))
        return answer.model_copy(update={"rows": tuple(rows), "errors": [*answer.errors, *cut]})

    # -------------------------------------------------------------------
    # What a program names
    # -------------------------------------------------------------------

    def _at(self, name: str, path: str | None) -> str | None:
        """*path* read from the run's directory. An empty one is refused, which would be read as that directory."""
        if path == "":
            raise _Refused(_invalid(f"{name}: a path is empty"))
        return None if path is None else absolute(self._cwd, path)

    def _all(self, name: str, paths: list[str] | None) -> list[str] | None:
        """Each of *paths* read from the run's directory, where they are few enough for one call."""
        if paths is None:
            return None
        _bounded(name, "the count of paths", len(paths), DOOR_ROWS, least=0)
        return [named for path in paths if (named := self._at(name, path)) is not None]

    def _roots(self, name: str, paths: list[str] | None) -> list[str] | None:
        """The folders a tool looks beneath: *paths*, or the run's directory where none is given."""
        return [self._cwd] if paths is None else self._all(name, paths)

    def _entries(self, entries: Mapping[str, str]) -> list[Entry]:
        """An entry for each of *entries*, or the refusal of the first that can be none."""
        _bounded("write", "the count of entries", len(entries), DOOR_ROWS, least=0)
        made: dict[str, Entry] = {}
        for key, text in entries.items():
            path = self._at("write", key)
            assert path is not None
            try:
                entry = Entry(path=path, content=text)
            except ValidationError as exc:
                raise _Refused(_entry_refusal(key, path, validation_message(exc))) from exc
            if entry.path in made:
                raise _Refused(_entry_refusal(key, path, "the call names this path twice"))
            made[entry.path] = entry
        return list(made.values())


def door_keywords(program: str, env: Mapping[str, str], door: Door, verb_calls: int) -> dict[str, Any]:
    """What a run of *program* that starts with *env* is handed of *door*: its tools and two bounds, or nothing.

    wasiverse's own count of requests ends no run, so it is made large enough that a run's *verb_calls* are met
    first. A run that may make no verb call still reaches its first, and ends there.
    """
    if program not in DOOR_PROGRAMS or env.get(DOOR_ASK) != "1":
        return {}
    requests = DOOR_REQUESTS_PER_VERB_CALL * max(1, verb_calls)
    return {
        "tools": door.tools(),
        "max_tool_requests": min(requests, _LARGEST_COUNT),
        "max_tool_request_bytes": DOOR_REQUEST_BYTES,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _Refused(Exception):  # noqa: N818 - it carries a refusal, and nothing broke
    """Raised where a program's ask is refused before its verb, with what the program is told."""

    def __init__(self, error: ResultError) -> None:
        super().__init__(error.message)
        self.error = error


def _invalid(detail: str, path: Path | None = None) -> ResultError:
    return classified(ErrorKind.invalid, path, detail=detail)


def _bounded(name: str, what: str, value: int, most: int, *, least: int = 1) -> None:
    """Refuse *value*, which a program gave the tool *name* as its *what*, outside *least* to *most*."""
    if not least <= value <= most:
        raise _Refused(_invalid(f"{name}: {what} is from {least} to {most}"))


def _entry_refusal(key: str, path: str, reason: str) -> ResultError:
    """Why no file can be made of *key*, at its *path* where that is one."""
    try:
        at = Path(path)
    except ValueError:
        at = None
    return _invalid(f"write: {key[:_NAMED_CHARACTERS]}: {reason.removeprefix('Value error, ')}", at)


def _is_whole(row: EntryRow) -> bool:
    """Whether *row*, of a ranged read, holds its file from the first byte to the last."""
    return row.range_start == 0 and row.range_length is not None and row.range_length == row.size_bytes


def _payload(answer: Outcome) -> dict[str, Any]:
    """*answer* as the program is handed it, its errors rolled up past :data:`LINE_FACTS`."""
    return answer.to_payload(include_bytes=False, max_errors=LINE_FACTS)
