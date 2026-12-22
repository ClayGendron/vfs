"""Collaborators of the shell host: refusal logging, open-file caching, lookup, and program/exec dispatch.

Each collaborator owns one stateful concern of a single shell line:

- :class:`RefusalLog` deduplicates router refusals as line warnings and rolls up any past its limit.
- :class:`OpenFileCache` caches whole-file bodies across chunked reads of an open and evicts LRU
  bodies past its byte budget while pinning each open to the version it first saw.
- :class:`ProgramRunner` resolves host-served programs, gathers standard input up to the program's
  declared bound, and streams program writes back across ``feed`` replies, until the last or a ``drop``.
- :class:`CommandLookup` resolves command-word candidates in one batched ``stat`` (or metered per-candidate
  ``stat`` calls for anonymous callers) and maps misses to ``UNKNOWN_PROGRAMS`` hints.
- :class:`ExecRunner` dispatches ``Execute`` requests through ``exec_streams`` (or ``bash``/``sh``),
  gathers directly connected standard input up to :data:`DEFAULT_STDIN_BYTES`, and streams replies
  until the last or a ``drop``.
"""

from __future__ import annotations

import asyncio
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple, Protocol

from vfs.offload import call_offloaded, offload_pool
from vfs.paths import MAX_STORED_PATH_LENGTH, Path, byte_length, is_meta_path, resolve_path, strip_face_trash_head
from vfs.results import ErrorKind, ResultError, Severity, classified
from vfs.results.kinds import KIND_CONTRACTS
from vfs.session_folders import TEMP_PATH_KEY, folder_hint
from vfs.shell.invocation import (
    LIST_OFFLOAD_BYTES,
    Invocation,
    Ran,
    Reads,
    host_error_code,
    reason,
)
from vfs.shell.manuals import SPELLINGS as SPELLINGS
from vfs.shell.programs import PROGRAMS
from vfs.shell.terminal import _TERMINAL_COLUMNS, TerminalCapture
from vfs.shell.unavailable import REFUSED_PROGRAMS, UNKNOWN_PROGRAMS

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence

    from vfs.authority import Authority
    from vfs.models import EntryRow
    from vfs.results import Outcome
    from vfs.results.execution import ExecStreams, SavedBlock
    from vfs.shell.invocation import Caller, Router

READING_BYTES: Final = 128 << 20
"""Bytes of the bodies open files hold at once. Each open of a file is one ``read`` of its whole body,
held until the open reads its end; past this, the body read least recently gives way, since a reader
may stop early, and its open reads it again only at the version it first saw."""

DEFAULT_STDIN_BYTES: Final = 16 << 20
"""Default byte cap for a host program or executed script that requests standard input without declaring its own."""

LINE_FACTS: Final = 100
"""Distinct refusals a line's result keeps; a refusal seen before is kept once, and past this count
the rest are counted in one rollup, so a loop of refusals leaves a bounded result."""

LOOKUP_COLUMNS: Final = frozenset({"path", "kind", "executable", "can_read"})
"""What a ``Lookup`` request reads of each candidate row: its path, kind, executable bit, and readability."""

_BODY: Final = frozenset({"content", "data", "content_hash"})
"""The columns a read asks for: a bytes body comes back only when ``data`` is named, and the hash
tells two files at one version apart."""

_LOOKUP_KIND: Final[dict[str, str]] = {"directory": "directory"}
# Module-level timeout seam so tests can trigger exec expiry deterministically without racing a wall clock.
_exec_timeout = asyncio.timeout


class InterpreterRunner(Protocol):
    """Typed callback invoked by :class:`ExecRunner` for ``bash FILE`` / ``sh FILE``."""

    async def __call__(
        self,
        *,
        path: str,
        words: tuple[str, ...],
        cwd: str,
        env: Mapping[str, str],
        stdin: bytes | None,
        arg0: str | None,
    ) -> ExecStreams: ...


class RefusalLog:
    """Bounded, deduplicated log of router refusals recorded during a shell line."""

    def __init__(self, *, limit: int = LINE_FACTS) -> None:
        self._limit = limit
        self._facts: dict[tuple[str, str | None, str], ResultError] = {}
        self._unkept = 0
        self._owed_hint: str | None = None

    @property
    def evidence(self) -> list[ResultError]:
        """Each distinct refusal of the line once, as a warning, and a rollup of those past the count."""
        facts = list(self._facts.values())
        if self._unkept:
            message = f"{self._unkept} more refusals inside the line are not kept"
            rollup = {"vfs.rollup": {"count": self._unkept, "sources": []}}
            facts.append(classified(ErrorKind.truncated, detail=message, data=rollup, severity=Severity.warning))
        return facts

    def keep(self, fact: ResultError, *, hint: bool = True) -> None:
        """Keep ``fact`` as a warning of the line, once, while fewer than the limit are kept."""
        if hint:
            self._owe_hint(fact)
        key = (str(fact.kind), fact.path, fact.message)
        if key in self._facts:
            return
        if len(self._facts) >= self._limit:
            self._unkept += 1
            return
        self._facts[key] = fact.model_copy(update={"severity": Severity.warning})

    def take_hint(self) -> str | None:
        """The folder sentence owed since the last take, once: a verb was refused beneath ``/tmp``, kept or not."""
        owed, self._owed_hint = self._owed_hint, None
        return owed

    def _owe_hint(self, fact: ResultError) -> None:
        if TEMP_PATH_KEY in (fact.data or {}):
            self._owed_hint = folder_hint((fact.data or {})[TEMP_PATH_KEY])

    def refusal(self, result: Outcome, *, keep: bool = True) -> tuple[str, object] | None:
        """The host error for a refused verb, kept as evidence; ``None`` when the verb succeeded."""
        if result.success:
            return None
        fact = result.failures[0]
        self._owe_hint(fact)
        if keep:
            self.keep(fact)
        if fact.kind == ErrorKind.wrong_kind:
            named = (fact.data or {}).get("kind")
            return "error", "is_a_directory" if named == "directory" else "not_a_directory"
        return "error", host_error_code(fact.kind)


class _Seen(NamedTuple):
    """The body an open saw at its first read: its path, its version and the hash of its bytes.
    A version alone does not name a file, since a file moved in, copied in or written new can
    stand at a path at the version another had."""

    path: str
    version: int | None
    content_hash: str | None


class OpenFileCache:
    """Version-pinned, byte-bounded cache of bodies held for open file descriptors in one line."""

    def __init__(
        self,
        fs: Router,
        authority: Authority,
        log: RefusalLog,
        *,
        max_bytes: int = READING_BYTES,
        capture: TerminalCapture | None = None,
    ) -> None:
        self._fs = fs
        self._authority = authority
        self._log = log
        self._max_bytes = max_bytes
        self._capture = capture
        self._bodies: dict[_Seen, bytes] = {}
        self._held = 0
        self._opens: dict[str, _Seen] = {}
        self._sharers: dict[_Seen, int] = {}

    @property
    def held(self) -> int:
        """Bytes currently held across all cached file bodies."""
        return self._held

    async def read(
        self,
        path: str,
        opened: str,
        offset: int,
        length: int,
        *,
        terminal: bool = False,
    ) -> tuple[str, object]:
        """A slice of the body the open named ``opened`` saw. Its first read is a ``read`` of the
        whole body, judged as the caller; a later one reads it again only if it gave way, and
        refuses it if the file has moved to another version since. Opens that saw one version of
        one file share its body."""
        seen = self._opens.get(opened)
        body = None if seen is None else self._bodies.pop(seen, None)
        if body is None:
            columns = _TERMINAL_COLUMNS if (terminal and self._capture is not None and seen is None) else _BODY
            result = await self._fs.read(path, columns=columns, authority=self._authority)
            refusal = self._log.refusal(result)
            if refusal is not None:
                self.close(opened)
                if self._capture is not None:
                    self._capture.discard_open(opened)
                return refusal
            row = result.rows[0]
            if seen is not None and (seen.version, seen.content_hash) != (row.version, row.content_hash):
                self.close(opened)
                if self._capture is not None:
                    self._capture.discard_open(opened)
                self._log.keep(classified(ErrorKind.conflict, Path(path), detail="the file changed while it was open"))
                return "error", "invalid"
            if seen is None:
                seen = _Seen(path, row.version, row.content_hash)
                self._opens[opened] = seen
                self._sharers[seen] = self._sharers.get(seen, 0) + 1
                if terminal and self._capture is not None and row.source == "bytes":
                    self._capture.record(opened, row)
            self._held -= len(self._bodies.pop(seen, b""))
            body = row.data if row.data is not None else (row.content or "").encode()
        else:
            self._held -= len(body)
        end = offset + length
        if end >= len(body):
            self.close(opened)
        if seen in self._sharers:
            self._hold(seen, body)
        return "data", (body[offset:end], end >= len(body))

    def close(self, opened: str) -> None:
        """Forget the open named ``opened``, and the body it saw once no other open shares it."""
        seen = self._opens.pop(opened, None)
        if seen is None:
            return
        self._sharers[seen] -= 1
        if not self._sharers[seen]:
            del self._sharers[seen]
            self._held -= len(self._bodies.pop(seen, b""))

    def _hold(self, seen: _Seen, body: bytes) -> None:
        """Keep ``body`` for the opens that saw it, last in line. Past ``max_bytes`` the bodies
        read least recently give way, never this one; their opens keep the version they saw."""
        self._bodies[seen] = body
        self._held += len(body)
        while self._held > self._max_bytes and len(self._bodies) > 1:
            self._held -= len(self._bodies.pop(next(iter(self._bodies))))


class _Reading(NamedTuple):
    """A program that asked for its standard input: the program, its start, its byte cap, and bytes gathered."""

    program: Callable[[Caller, Invocation], Awaitable[Ran | Reads | None]]
    asked: Invocation
    max_bytes: int
    gathered: bytearray


class ProgramRunner:
    """Resolves host-served programs, gathers requested stdin, and streams output replies."""

    def __init__(self, log: RefusalLog, *, words: frozenset[str] | None = None) -> None:
        self._log = log
        self._words = words
        self._running: dict[str, list[tuple[bytes, bytes, int | None]]] = {}
        self._reading: dict[str, _Reading] = {}

    async def start(self, caller: Caller, args: dict[str, Any]) -> tuple[str, object]:
        """Resolve a program name: vfs's own program, run now, the library's, a refusal, or not found.

        Where the line holds only some of the words vfs ships, the name typed is judged before a short
        spelling is mapped, and a word it does not hold is not found, so the machine looks it up on ``PATH``.
        """
        name = SPELLINGS.get(args["name"], args["name"])
        if name in REFUSED_PROGRAMS:
            self._log.keep(classified(ErrorKind.unsupported, detail=f"{name}: {REFUSED_PROGRAMS[name]}"))
            return "refused", (126, REFUSED_PROGRAMS[name])
        if self._words is not None and args["name"] not in self._words:
            return "error", "not_found"
        program = PROGRAMS.get(name)
        if program is None:
            return "error", "not_found"
        asked = Invocation(list(args["args"]), args["cwd"], bool(args["piped"]), None)
        ran = await program(caller, asked)
        if ran is None:
            return "library", None
        if isinstance(ran, Reads):
            # The program asked for its input: the machine feeds it, and the feeds are gathered.
            bound = DEFAULT_STDIN_BYTES if ran.max_bytes is None else ran.max_bytes
            self._reading[args["key"]] = _Reading(program, asked, bound, bytearray())
            return "started", True
        self._running[args["key"]] = _replies_from_writes(ran.writes, ran.status)
        # A program that did not ask reads nothing: its input stays for the line's next reader.
        return "started", False

    async def feed(self, caller: Caller, args: dict[str, Any]) -> tuple[str, object]:
        """The next of a program's writes, in the order it made them, its status on the last.

        A program that asked for its input is fed first: each feed's bytes are gathered, up to the
        program's declared bound plus one byte, and the program is called again with them at the
        input's end or past the bound. Its first write then ends the feeding.
        """
        key = args["program"]
        reading = self._reading.get(key)
        if reading is not None:
            room = reading.max_bytes + 1 - len(reading.gathered)
            reading.gathered.extend(args["data"][:room])
            if not args["eof"] and len(reading.gathered) <= reading.max_bytes:
                return "output", (b"", b"", None)
            del self._reading[key]
            ran = await reading.program(caller, reading.asked._replace(stdin=bytes(reading.gathered)))
            # A program handed its input has what it asked for, and answers with what it ran.
            assert isinstance(ran, Ran)
            self._running[key] = _replies_from_writes(ran.writes, ran.status)
        replies = self._running[key]
        reply = replies.pop(0)
        if not replies:
            del self._running[key]
        return "output", reply

    def drop(self, key: str) -> None:
        """Let go of a program the machine left: one still gathering its input never runs."""
        self._reading.pop(key, None)
        self._running.pop(key, None)


class CommandLookup:
    """Resolves command-word candidates in one batched ``stat`` (or metered per-candidate ``stat`` for anonymous)."""

    def __init__(
        self,
        fs: Router,
        authority: Authority,
        log: RefusalLog,
        *,
        draw: Callable[[], None],
    ) -> None:
        self._fs = fs
        self._authority = authority
        self._log = log
        self._draw = draw

    async def lookup(self, candidates: Sequence[str], command: str | None) -> tuple[str, object]:
        """Resolve *candidates* in order, returning ``found`` entries or a 126/127 ``refused`` reply.

        A ``found`` reply keeps no warning, even with no runnable entry: the ``stat``
        answered, so the machine's 126 or 127 and bash's line are the whole answer. A
        ``stat`` refused whole is kept as a warning before the 126 ``refused`` reply, and
        a miss of a hinted name keeps one ``vfs.unrecognized`` warning before its 127. A word
        with a slash whose path goes through a file answers ``not_a_directory``. Candidates of
        :data:`LIST_OFFLOAD_BYTES` or more in all are judged in one hop to the process pool, since
        a word too long to be stored costs the event loop its whole length and is asked of nobody.
        """
        judge = partial(_valid_candidates, candidates)
        short = sum(map(len, candidates)) < LIST_OFFLOAD_BYTES
        by_path = judge() if short else await call_offloaded(offload_pool(), judge)
        if not by_path:
            return self._miss(command)
        if self._authority.is_anonymous:
            return await self._lookup_anonymous(by_path, command)
        return await self._lookup_named(by_path, command)

    async def _lookup_anonymous(self, by_path: dict[str, int], command: str | None) -> tuple[str, object]:
        entries: list[tuple[int, str, bool, bool]] = []
        for step, (path, index) in enumerate(by_path.items()):
            if step > 0:
                self._draw()
            result = await self._fs.stat(path, columns=LOOKUP_COLUMNS, authority=self._authority)
            fatal = [fact for fact in result.failures if not _is_lookup_miss(fact, anonymous=True)]
            if fatal:
                for fact in fatal:
                    self._log.keep(fact)
                return "refused", (126, lookup_refusal_message(fatal[0]))
            if result.rows:
                entry = _lookup_entry(index, result.rows[0])
                entries.append(entry)
                _, kind, executable, readable = entry
                if command is not None and kind == "file" and executable and readable:
                    return "found", entries
            elif command is None and len(by_path) == 1 and _goes_through_a_file(result.failures):
                return "error", "not_a_directory"
        if not any(kind == "file" for _, kind, _, _ in entries):
            return self._miss(command, entries)
        return "found", entries

    async def _lookup_named(self, by_path: dict[str, int], command: str | None) -> tuple[str, object]:
        retried = False
        while by_path:
            if retried:
                self._draw()
            result = await self._fs.stat(paths=list(by_path), columns=LOOKUP_COLUMNS, authority=self._authority)
            if not result.rows:
                rejected = {
                    str(fact.path)
                    for fact in result.failures
                    if fact.kind == ErrorKind.invalid and fact.path is not None and str(fact.path) in by_path
                }
                if rejected:
                    for bad in rejected:
                        del by_path[bad]
                    retried = True
                    continue
            fatal = [fact for fact in result.failures if not _is_lookup_miss(fact, anonymous=False)]
            if fatal:
                for fact in fatal:
                    self._log.keep(fact)
                return "refused", (126, lookup_refusal_message(fatal[0]))
            if command is None and len(by_path) == 1 and _goes_through_a_file(result.failures):
                return "error", "not_a_directory"
            rows_by_path = {str(row.path): row for row in result.rows}
            entries = [
                _lookup_entry(index, row)
                for path, index in by_path.items()
                if (row := rows_by_path.get(path)) is not None
            ]
            if not any(kind == "file" for _, kind, _, _ in entries):
                return self._miss(command, entries)
            return "found", entries
        return self._miss(command)

    def _miss(
        self, command: str | None, entries: list[tuple[int, str, bool, bool]] | None = None
    ) -> tuple[str, object]:
        """Answer a lookup miss with a host hint when *command* is in ``UNKNOWN_PROGRAMS``, else ``found``."""
        if command is not None and (hint := UNKNOWN_PROGRAMS.get(command)) is not None:
            self._log.keep(classified(ErrorKind.unrecognized, detail=f"{command}: {hint}"))
            return "refused", (127, hint)
        return "found", [] if entries is None else entries


class ExecRunner:
    """Dispatches ``Execute`` requests via ``exec_streams`` (or ``bash``/``sh`` interpreter) and streams replies."""

    def __init__(
        self,
        fs: Router,
        authority: Authority,
        log: RefusalLog,
        *,
        run_interpreter: InterpreterRunner,
    ) -> None:
        self._fs = fs
        self._authority = authority
        self._log = log
        self._run_interpreter = run_interpreter
        self._running: dict[str, list[tuple[bytes, bytes, int | None]]] = {}
        self._reading: dict[str, _PendingExec] = {}
        self._saved_blocks: list[SavedBlock] = []

    @property
    def saved_blocks(self) -> tuple[SavedBlock, ...]:
        """Binary blocks saved by commands run during this line, in execution order."""
        return tuple(self._saved_blocks)

    def owns(self, key: str) -> bool:
        """Whether *key* belongs to an in-flight ``Execute`` call."""
        return key in self._running or key in self._reading

    async def execute(self, args: dict[str, Any]) -> tuple[str, object]:
        """Start one ``Execute`` request, gathering directly connected stdin only when the target accepts it."""
        key: str = args["key"]
        path: str = args["path"]
        words = tuple(args["args"])
        cwd: str = args["cwd"]
        piped = bool(args["piped"])
        env = dict(args["env"])
        interpreter = bool(args["interpreter"])
        arg0: str | None = args.get("arg0")
        timeout_ms: int | None = args.get("timeout_ms")
        if interpreter and resolve_path(path).path is None:
            self._log.keep(classified(ErrorKind.not_found, detail="No such file or directory"))
            return "refused", (127, "No such file or directory")
        stdin: bytes | None = None
        if piped:
            wants_input = (
                True if interpreter else await self._fs.exec_takes_input(path, words, authority=self._authority)
            )
            if wants_input:
                self._reading[key] = _PendingExec(path, words, cwd, env, interpreter, arg0, timeout_ms, bytearray())
                return "started", True
            stdin = b""
        outcome = await self._invoke(path, words, cwd, env, stdin, interpreter, arg0, timeout_ms)
        if isinstance(outcome, _ExecTimedOut):
            return "timed_out", None
        if isinstance(outcome, _ExecRefused):
            return "refused", (outcome.status, outcome.message)
        self._running[key] = outcome.replies
        return "started", False

    async def feed(self, args: dict[str, Any]) -> tuple[str, object]:
        """Gather directly connected stdin up to ``DEFAULT_STDIN_BYTES`` and stream the target's ordered writes."""
        key: str = args["program"]
        pending = self._reading.get(key)
        if pending is not None:
            room = DEFAULT_STDIN_BYTES + 1 - len(pending.gathered)
            pending.gathered.extend(args["data"][:room])
            if len(pending.gathered) > DEFAULT_STDIN_BYTES:
                del self._reading[key]
                detail = f"standard input exceeded {DEFAULT_STDIN_BYTES} bytes"
                target_path = resolve_path(pending.path).path
                self._log.keep(classified(ErrorKind.budget_exhausted, target_path, detail=detail))
                return "refused", (137, detail)
            if not args["eof"]:
                return "output", (b"", b"", None)
            del self._reading[key]
            outcome = await self._invoke(
                pending.path,
                pending.words,
                pending.cwd,
                pending.env,
                bytes(pending.gathered),
                pending.interpreter,
                pending.arg0,
                pending.timeout_ms,
            )
            if isinstance(outcome, _ExecTimedOut):
                return "timed_out", None
            if isinstance(outcome, _ExecRefused):
                return "refused", (outcome.status, outcome.message)
            self._running[key] = outcome.replies
        replies = self._running[key]
        reply = replies.pop(0)
        if not replies:
            del self._running[key]
        return "output", reply

    def drop(self, key: str) -> None:
        """Let go of a command the machine left: one still gathering its input never runs."""
        self._reading.pop(key, None)
        self._running.pop(key, None)

    async def _invoke(
        self,
        path: str,
        words: tuple[str, ...],
        cwd: str,
        env: dict[str, str],
        stdin: bytes | None,
        interpreter: bool,
        arg0: str | None,
        timeout_ms: int | None,
    ) -> _ExecOutput | _ExecRefused | _ExecTimedOut:
        """Call ``exec_streams`` or the interpreter runner, enforcing *timeout_ms* and mapping refusals."""
        coro = (
            self._run_interpreter(
                path=path,
                words=words,
                cwd=cwd,
                env=env,
                stdin=stdin,
                arg0=arg0,
            )
            if interpreter
            else self._fs.exec_streams(
                path,
                words,
                stdin=stdin,
                cwd=cwd,
                env=env,
                authority=self._authority,
            )
        )
        if timeout_ms is not None:
            scope = _exec_timeout(timeout_ms / 1000.0)
            try:
                async with scope:
                    streams = await coro
            except TimeoutError:
                if scope.expired():
                    return _ExecTimedOut()
                raise
        else:
            streams = await coro
        if streams.saved:
            self._saved_blocks.extend(streams.saved)
        run = streams.run
        emit_hint = not streams.writes
        for fact in run.errors:
            self._log.keep(fact, hint=emit_hint)
        if not run.success and not streams.writes:
            fatal = run.failures[0] if run.failures else None
            target_name = path.rsplit("/", 1)[-1]
            message = (
                _exec_refusal_message(fatal, interpreter=interpreter, target_name=target_name)
                if fatal is not None
                else "Permission denied"
            )
            return _ExecRefused(run.exit_code, message)
        return _ExecOutput(_replies_from_writes(streams.writes, run.exit_code))


def lookup_refusal_message(fact: ResultError) -> str:
    """Format a lookup-ending ``stat`` refusal in bash's words."""
    if host_error_code(fact.kind) == "permission_denied":
        return "Permission denied"
    return reason(fact)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _PendingExec(NamedTuple):
    """An ``Execute`` request gathering directly connected stdin before invoking ``exec_streams`` or interpreter."""

    path: str
    words: tuple[str, ...]
    cwd: str
    env: dict[str, str]
    interpreter: bool
    arg0: str | None
    timeout_ms: int | None
    gathered: bytearray


class _ExecOutput(NamedTuple):
    """Streamed output replies from a completed ``Execute`` invocation."""

    replies: list[tuple[bytes, bytes, int | None]]


class _ExecRefused(NamedTuple):
    """A refused ``Execute`` invocation with no stream output."""

    status: int
    message: str


class _ExecTimedOut(NamedTuple):
    """An ``Execute`` invocation ended by its ``timeout_ms`` bound."""


def _valid_candidates(candidates: Sequence[str]) -> dict[str, int]:
    """Each distinct valid path of *candidates*, with its first place among them."""
    by_path: dict[str, int] = {}
    for index, raw in enumerate(candidates):
        valid = _lookup_candidate(raw)
        if valid is not None:
            by_path.setdefault(valid, index)
    return by_path


def _lookup_candidate(raw: str) -> str | None:
    """Return the normalized candidate path when valid at a face, else ``None``."""
    resolved = resolve_path(raw)
    if resolved.path is None:
        return None
    live = strip_face_trash_head(resolved.path)
    checked = resolved.path if live is None else live
    if is_meta_path(checked):
        return None
    if live is not None and byte_length(live) > MAX_STORED_PATH_LENGTH:
        return None
    return str(resolved.path)


def _lookup_entry(index: int, row: EntryRow) -> tuple[int, str, bool, bool]:
    """A found candidate as the machine takes it: its place on ``PATH``, its kind, its bit, and whether it reads."""
    return index, _LOOKUP_KIND.get(row.kind or "", "file"), row.executable is True, row.can_read is True


def _is_lookup_miss(fact: ResultError, *, anonymous: bool) -> bool:
    """Whether a ``stat`` failure during command lookup counts as an absent candidate rather than a lookup failure."""
    if fact.kind == ErrorKind.not_found:
        return True
    if anonymous and fact.kind == ErrorKind.unauthenticated:
        return True
    return fact.kind in (ErrorKind.wrong_kind, ErrorKind.invalid) and fact.path is not None


def _goes_through_a_file(failures: Sequence[ResultError]) -> bool:
    """Whether a ``stat`` of one path failed because the path goes through a file."""
    return any(fact.kind == ErrorKind.wrong_kind for fact in failures)


def _exec_refusal_message(fact: ResultError, *, interpreter: bool, target_name: str = "") -> str:
    """Format a failed ``exec`` or ``bash`` refusal with no stream output in bash's words."""
    code = host_error_code(fact.kind)
    if code == "permission_denied":
        return "Permission denied"
    if code == "not_found":
        return "No such file or directory"
    if fact.kind == ErrorKind.wrong_kind:
        contract = KIND_CONTRACTS.get(fact.kind)
        detail = fact.message.removeprefix(f"{contract.phrase}: " if contract is not None else "")
        if (fact.data or {}).get("kind") == "directory" or detail == "directory":
            return "Is a directory"
        if detail in ("", "file"):
            return "Not a directory"
        if interpreter and detail.startswith("cannot execute binary file"):
            return "cannot execute binary file"
        return detail
    message = reason(fact)
    if not interpreter and target_name and message.startswith(f"{target_name}: "):
        return message.removeprefix(f"{target_name}: ")
    return message


def _replies_from_writes(writes: tuple[tuple[int, bytes], ...], status: int) -> list[tuple[bytes, bytes, int | None]]:
    """Ordered ``(stream, bytes)`` writes as feed replies, carrying *status* on the last."""
    replies: list[tuple[bytes, bytes, int | None]] = [
        (chunk, b"", None) if stream == 1 else (b"", chunk, None) for stream, chunk in writes
    ]
    if replies:
        replies[-1] = (*replies[-1][:2], status)
    else:
        replies.append((b"", b"", status))
    return replies
