"""Collaborators of the shell host: refusal logging, open-file caching, and program dispatch.

Each collaborator owns one stateful concern of a single shell line:

- :class:`RefusalLog` deduplicates router refusals as line warnings and rolls up any past its limit.
- :class:`OpenFileCache` caches whole-file bodies across chunked reads of an open and evicts LRU
  bodies past its byte budget while pinning each open to the version it first saw.
- :class:`ProgramRunner` resolves host-served programs, gathers standard input up to the program's
  declared bound, and streams program writes back across ``feed`` replies.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Severity, classified
from vfs.session_folders import TEMP_PATH_KEY, folder_hint
from vfs.shell.invocation import (
    Invocation,
    Ran,
    Reads,
    host_error_code,
)
from vfs.shell.manuals import SPELLINGS as SPELLINGS
from vfs.shell.programs import PROGRAMS
from vfs.shell.terminal import _TERMINAL_COLUMNS, TerminalCapture
from vfs.shell.unavailable import REFUSED_PROGRAMS, UNKNOWN_PROGRAMS

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.authority import Authority
    from vfs.results import Outcome
    from vfs.shell.invocation import Caller, Router

READING_BYTES: Final = 128 << 20
"""Bytes of the bodies open files hold at once. Each open of a file is one ``read`` of its whole body,
held until the open reads its end; past this, the body read least recently gives way, since a reader
may stop early, and its open reads it again only at the version it first saw."""

DEFAULT_STDIN_BYTES: Final = 16 << 20
"""Default byte cap for a host program that requests standard input without declaring its own bound."""

LINE_FACTS: Final = 100
"""Distinct refusals a line's result keeps; a refusal seen before is kept once, and past this count
the rest are counted in one rollup, so a loop of refusals leaves a bounded result."""

_BODY: Final = frozenset({"content", "data", "content_hash"})
"""The columns a read asks for: a bytes body comes back only when ``data`` is named, and the hash
tells two files at one version apart."""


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

    def keep(self, fact: ResultError) -> None:
        """Keep ``fact`` as a warning of the line, once, while fewer than the limit are kept."""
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

    def __init__(self, log: RefusalLog) -> None:
        self._log = log
        self._running: dict[str, list[tuple[bytes, bytes, int | None]]] = {}
        self._reading: dict[str, _Reading] = {}

    async def start(self, caller: Caller, args: dict[str, Any]) -> tuple[str, object]:
        """Resolve a program name: vfs's own program, run now, the library's, a refusal, or not found."""
        name = SPELLINGS.get(args["name"], args["name"])
        if name in REFUSED_PROGRAMS:
            self._log.keep(classified(ErrorKind.unsupported, detail=f"{name}: {REFUSED_PROGRAMS[name]}"))
            return "refused", (126, REFUSED_PROGRAMS[name])
        if name in UNKNOWN_PROGRAMS:
            self._log.keep(classified(ErrorKind.unrecognized, detail=f"{name}: {UNKNOWN_PROGRAMS[name]}"))
            return "refused", (127, UNKNOWN_PROGRAMS[name])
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
        self._running[args["key"]] = _replies(ran)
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
            self._running[key] = _replies(ran)
        replies = self._running[key]
        reply = replies.pop(0)
        if not replies:
            del self._running[key]
        return "output", reply


def _replies(ran: Ran) -> list[tuple[bytes, bytes, int | None]]:
    """A program's writes as the replies to its feeds, in order, its status on the last."""
    replies: list[tuple[bytes, bytes, int | None]] = [
        (chunk, b"", None) if stream == 1 else (b"", chunk, None) for stream, chunk in ran.writes
    ]
    if replies:
        replies[-1] = (*replies[-1][:2], ran.status)
    else:
        replies.append((b"", b"", ran.status))
    return replies
