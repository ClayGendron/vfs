"""The wasiverse words a file system serves in ``/bin``, and the one function that runs one.

A word is an entry of ``/bin`` like a shell's word or a tool, listed where its program was downloaded when the file
system started. ``exec`` judges its caller, asks the policies and answers ``--help`` before it calls
:func:`run_program`, so what is left here is the run:

    answer = await run_program(word, ("names.txt",), router=fs, windows=None, who=alice, lines=lines, ...)

**A program is handed its caller's files and nothing of the host's**: its words as they were given, its input, its
directory, the variables a shell word would begin with, and one mount at ``/`` whose every call is a verb called as
the caller (:mod:`vfs.programs.caller_files`). It has no folder, network, process or variable of the host.
A run whose caller asks may also call eight verbs by name, as the caller again (:mod:`vfs.programs.door`).

**It is stepped on a thread of its file system's own** (:class:`~vfs.offload.ProgramThreads`). Wasiverse's own pool is
one for the process and as wide as the cores, so a run there could wait behind another's step long past its deadline.

**What it answers is a ``Run``** of the bytes it wrote and its status, whatever that is, or the budget that ended it
(:mod:`vfs.programs.limits`). Each save, rename and delete refused to it is a warning, since a program can
lose a save and exit 0; a file it could not open to write is told to the program alone.
"""

from __future__ import annotations

import logging
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Protocol

from wasiverse import NotDownloaded

from vfs.programs.caller_files import CallerFiles, caller_mount
from vfs.programs.door import Door, door_keywords
from vfs.programs.image import python_image as shared_image
from vfs.programs.limits import End, RunMeter, RunRefused, answer_of, budget_for, stdin_refusal, within
from vfs.programs.store import PROGRAM_WORDS, files_gone, shared_wasiverse
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import Run, refused
from vfs.results.execution import ExecStreams, run_of
from vfs.shell.host import NOT_UNICODE

if TYPE_CHECKING:
    from collections.abc import Awaitable, Mapping, Sequence

    from wasiverse import Completed

    from vfs.authority import Authority
    from vfs.catalogue import LeftToolTasks, ShippedWord
    from vfs.paths import Path
    from vfs.programs.door import DoorRouter
    from vfs.programs.limits import Ended, RunBudget, RunEnd
    from vfs.result_errors import ResultError
    from vfs.shell.budgets import RouterLines

logger = logging.getLogger(__name__)

UNSERVED_PROGRAMS: Final = frozenset({"sed"})
"""The programs vfs does not run yet, whose words are listed nowhere."""

WITHHELD_WORDS: Final = frozenset({"utils"})
"""The word that is never served: it runs the other words of its program by name, with none of them judged."""

RESERVED_VARIABLES: Final = "_PYTHON_"
"""How the names of the variables begin that wasiverse keeps for itself."""

PYTHON_LIBRARY: Final = "/usr/local/lib"
"""Where wasiverse serves Python's own library in the program's view, over any file of the caller's there."""

HOST_FLAGS: Final = "-Xhost"
"""How the flags of ``python`` begin that wasiverse keeps for the application that embeds it."""


# ---------------------------------------------------------------------------
# Which words are served
# ---------------------------------------------------------------------------


def served_words(downloaded: frozenset[str]) -> Mapping[str, str]:
    """Each word served where the programs *downloaded* are present, and the program that runs it."""
    served = downloaded - UNSERVED_PROGRAMS
    return {
        word: program for word, program in PROGRAM_WORDS.items() if program in served and word not in WITHHELD_WORDS
    }


# ---------------------------------------------------------------------------
# Running a word
# ---------------------------------------------------------------------------


async def run_program(
    word: ShippedWord,
    words: tuple[str, ...],
    *,
    router: DoorRouter,
    windows: DoorRouter | None,
    who: Authority,
    lines: RouterLines,
    left: LeftToolTasks,
    stdin: bytes | None,
    cwd: Path,
    env: Sequence[tuple[str, str]],
    python_image: str | None = None,
) -> ExecStreams:
    """Run *word* with *words* as *who*, over the files *router* serves that caller, within the budgets of *lines*.

    *windows* is what the later windows of a file are read from, and is *router* where it is ``None``
    (:class:`~vfs.programs.caller_files.CallerFiles`). *left* keeps a run that is let go at its deadline.
    *python_image* is the file of the image a run of Python starts from (:mod:`vfs.programs.image`). *env* holds no
    ``PWD``, as :func:`~vfs.shell.host.start_environment` makes it: wasiverse sets its own and refuses to be given one.

    The words are handed as they are, and none is read here but by :func:`python_refusal`. Nothing else checks
    *cwd*: a program started in a directory that is not there says so itself and exits 125.
    """
    program = word.program
    assert program is not None
    refusal = input_refusal(word.face, words, env, stdin)
    if refusal is None and program == "python":
        refusal = python_refusal(word.face, words, cwd)
    if refusal is not None:
        return ExecStreams((), run_of(refused("exec", refusal)))
    budget = budget_for(lines)
    meter = RunMeter(budget)
    variables = dict(env)
    files = CallerFiles(
        router, who, charge=meter.charge, hold_bytes=budget.hold_bytes, windows=windows, home=variables.get("HOME")
    )
    door = Door(router, who, cwd, charge=meter.charge, windows=windows)

    async def start(limits: dict[str, Any]) -> Completed:
        own = await program_keywords(
            program, path=word.face, python_image=python_image, memory_bytes=budget.program_memory_bytes
        )
        try:
            with lines.run_threads.lent() as threads:
                return await shared_wasiverse().run_async(
                    word.name,
                    list(words),
                    root=False,
                    mounts=[caller_mount(files)],
                    env=variables,
                    cwd=str(cwd),
                    stdin=stdin,
                    executor=threads,
                    **limits,
                    **own,
                    **door_keywords(program, variables, door, budget.verb_calls),
                )
        finally:
            await door.settled()

    ended = await within(start, budget, meter, places=lines.run_places, left=left, word=word.name)
    return streams_of(ended, word.face, word.name, files, door, budget)


def input_refusal(
    face: Path, words: Sequence[str], env: Sequence[tuple[str, str]], stdin: bytes | None
) -> ResultError | None:
    """Why the program at *face* cannot be handed *words*, *env* and *stdin*, or ``None`` where it can.

    Wasiverse raises for each of these but a long *stdin*, and a raise would read as a fault of vfs's.
    """
    if (refusal := stdin_refusal(face, stdin)) is not None:
        return refusal
    if not all(map(_is_unicode, (*words, *(text for named in env for text in named)))):
        return classified(ErrorKind.invalid, face, detail=NOT_UNICODE)
    if any(name.startswith(RESERVED_VARIABLES) for name, _ in env):
        detail = f"names beginning {RESERVED_VARIABLES} are reserved by the program runner"
        return classified(ErrorKind.invalid, face, detail=detail)
    return None


def python_refusal(face: Path, words: Sequence[str], cwd: Path) -> ResultError | None:
    """Why Python at *face* cannot be started with *words* in *cwd*, or ``None`` where it can.

    Wasiverse raises for each, which would read as a fault of vfs's. A flag of the host's is looked for where
    Python looks for flags, before the code is named, and to any other program it is a word like another.
    """
    if _names_a_host_flag(words):
        return classified(ErrorKind.invalid, face, detail=f"flags beginning {HOST_FLAGS} belong to the program runner")
    if cwd == PYTHON_LIBRARY or cwd.startswith(f"{PYTHON_LIBRARY}/"):
        detail = f"python cannot run in {PYTHON_LIBRARY}, where its own library is; start it from another directory"
        return classified(ErrorKind.invalid, face, detail=detail)
    return None


# ---------------------------------------------------------------------------
# What one program's runs are handed beside what every run is
# ---------------------------------------------------------------------------


class ProgramRow(Protocol):
    """A row of :data:`PROGRAM_KEYWORDS`: the keywords of a run of the word at *path*, which may hold *memory_bytes*.

    It is awaited inside the run's deadline, and raises :class:`~vfs.programs.limits.RunRefused` where it forbids
    the run.
    """

    def __call__(self, *, path: Path, python_image: str | None, memory_bytes: int) -> Awaitable[dict[str, Any]]: ...


async def python_keywords(*, path: Path, python_image: str | None, memory_bytes: int) -> dict[str, Any]:
    """The image a run of Python starts from, and leave to import the files beside its script."""
    try:
        image = await shared_image(python_image)
    except NotDownloaded:
        raise
    except Exception as exc:
        detail = "its image could not be made; the host's log holds the cause"
        raise RunRefused(classified(ErrorKind.unavailable, path, detail=detail, retryable=True)) from exc
    needs = image.origin.memory_bytes
    if needs > memory_bytes:
        budget = "program_memory_bytes"
        detail = f"its image needs {needs} bytes, more than its {budget} budget of {memory_bytes}"
        data = {"budget": budget, "limit": memory_bytes}
        raise RunRefused(classified(ErrorKind.budget_exhausted, path, detail=detail, data=data))
    return {"snapshot": image, "local_imports": True}


PROGRAM_KEYWORDS: Final[Mapping[str, ProgramRow]] = MappingProxyType({"python": python_keywords})
"""What a program's runs are handed beside what every run is, by program."""


async def program_keywords(program: str, *, path: Path, python_image: str | None, memory_bytes: int) -> dict[str, Any]:
    """What a run of *program* is handed beside what every run is: its row of :data:`PROGRAM_KEYWORDS`, or nothing."""
    row = PROGRAM_KEYWORDS.get(program)
    return {} if row is None else await row(path=path, python_image=python_image, memory_bytes=memory_bytes)


# ---------------------------------------------------------------------------
# What a run answers
# ---------------------------------------------------------------------------


def streams_of(ended: RunEnd, face: Path, name: str, files: CallerFiles, door: Door, budget: RunBudget) -> ExecStreams:
    """The answer of ``exec`` for *ended*, a run of the program at *face* under *budget*, which its lines call *name*.

    A program that ended by itself succeeded whatever its status. The two streams are kept apart by wasiverse, so
    standard output stands whole before standard error, which ends with the reason where the run was stopped. What
    was refused to *files* and then to *door* are warnings, and a call that broke inside vfs is one more for the two
    together, its cause in the host's log alone.
    """
    answer = answer_of(ended, name, budget)
    error = _error_of(ended, answer, face, name)
    stderr = ended.stderr + answer.line.encode()
    faulted = _faulted(ended, door, face, name)
    run = Run(
        ops=("exec",),
        errors=[
            *([] if error is None else [error]),
            *files.evidence,
            *door.evidence,
            *([] if faulted is None else [faulted]),
        ],
        stdout=ended.stdout.decode(errors="replace"),
        stderr=stderr.decode(errors="replace"),
        exit_code=answer.status,
        fuel_used=0 if ended.completed is None else ended.completed.fuel_used or 0,
    )
    return ExecStreams(tuple((stream, body) for stream, body in ((1, ended.stdout), (2, stderr)) if body), run)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _is_unicode(text: str) -> bool:
    """Whether *text* can be written as UTF-8, which a lone surrogate cannot."""
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True


def _names_a_host_flag(words: Sequence[str]) -> bool:
    """Whether a word before the one that names Python's code begins with :data:`HOST_FLAGS`.

    The code is named by ``-c``, ``-m``, ``-`` or a word that is no flag. The word after a bare ``-X`` is its value.
    """
    read = iter(words)
    for word in read:
        if word in ("-c", "-m", "-") or not word.startswith("-"):
            return False
        if word == "-X":
            next(read, None)
        elif word.startswith(HOST_FLAGS):
            return True
    return False


def _error_of(ended: RunEnd, answer: Ended, face: Path, name: str) -> ResultError | None:
    """The error of a run that did not end by itself, or ``None`` for one that did, one that trapped among them."""
    if ended.end is End.files_gone:
        assert isinstance(ended.failure, NotDownloaded)
        return files_gone(name, ended.failure)
    if answer.error is not None or answer.kind is None:
        return answer.error
    assert isinstance(answer.kind, ErrorKind)
    detail = answer.line.removeprefix(f"{name}: ").rstrip("\n")
    return classified(answer.kind, face, detail=detail, data=answer.data)


def _faulted(ended: RunEnd, door: Door, face: Path, name: str) -> ResultError | None:
    """The warning of a run that a fault inside vfs met, logged with its first cause, or ``None`` where none did."""
    files = () if ended.completed is None else ended.completed.files.faults
    if not files and not door.faults:
        return None
    if files:
        broke, cause, what = f"the file call {files[0].method} of {files[0].path}", files[0].error, "a file call"
    else:
        broke, cause, what = f"the door's {door.faults[0].tool}", door.faults[0].error, "a call through the door"
    more = len(files) + len(door.faults) - 1
    logger.error("%s: %s failed inside vfs, and %d more: %s", name, broke, more, cause)
    detail = f"{what} failed inside vfs; the host's log holds the cause"
    return classified(ErrorKind.internal, face, detail=detail, severity=Severity.warning)
