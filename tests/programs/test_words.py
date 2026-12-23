"""The words of wasiverse's programs in ``/bin``: which are listed, what a run is handed, and what its end answers.

A double stands for wasiverse's runs, so nothing here needs a program. ``test_word_runs`` runs the real ones.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final

import pytest
from sqlalchemy import select
from wasiverse import Errno, FileFault, FileRecord, NotDownloaded, OutputChunk

from tests.lint.shapes import REPO
from tests.support.caller_files import ANN, CAROL, NOBODY, SYSTEM, Provider, put
from tests.support.programs import SHARED_WORKERS, Handed, ProgramDouble, answering, completed
from vfs import AsyncVirtualFileSystem, Decision, ExecStep, Step, policy, tool
from vfs.call_ids import current_call
from vfs.catalogue import ShippedWord
from vfs.deadline import Deadline, exec_depth
from vfs.paths import Path
from vfs.programs import PROGRAMS_LOGGER, words
from vfs.programs.caller_files import CallerFiles
from vfs.programs.limits import RunRefused
from vfs.programs.store import PROGRAM_WORDS, shared_wasiverse
from vfs.programs.words import RESERVED_VARIABLES, UNSERVED_PROGRAMS, WITHHELD_WORDS, served_words
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.session_guard import SessionGuard
from vfs.shell import host as host_module
from vfs.shell.host_components import DEFAULT_STDIN_BYTES
from vfs.storage.backends.memory import InMemoryStorage
from vfs.tool_input import TOOL_INPUT_BYTES

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

    from wasiverse import Completed

    from vfs import Authority
    from vfs.results import Run

EVERY: Final = frozenset(PROGRAM_WORDS.values())
SERVED: Final = tuple(served_words(EVERY))
SHELL_ENTRIES: Final = 112
"""What ``/bin`` holds with no program downloaded: the shell's own words."""
EMPTY_MODULE: Final = b"".join(
    (
        b"\0asm\x01\0\0\0",
        b"\x01\x04\x01\x60\x00\x00",
        b"\x03\x02\x01\x00",
        b"\x05\x03\x01\x00\x01",
        b"\x07\x13\x02\x06memory\x02\x00\x06_start\x00\x00",
        b"\x0a\x04\x01\x02\x00\x0b",
    )
)
"""A WebAssembly program whose ``_start`` does nothing, so the engine runs with no program downloaded."""


@pytest.fixture
async def fs(double: ProgramDouble) -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    yield kernel
    await kernel.close()


async def _listed(fs: AsyncVirtualFileSystem, who: Authority = ANN) -> list[str]:
    return [str(row.path).rpartition("/")[2] for row in (await fs.ls("/bin", authority=who)).rows]


def _kinds(run: Run) -> list[Any]:
    return [error.kind for error in run.errors]


# ---------------------------------------------------------------------------
# Which words are entries
# ---------------------------------------------------------------------------


async def test_the_served_words_are_29_and_the_words_of_unserved_programs_are_not_listed(
    fs: AsyncVirtualFileSystem,
) -> None:
    listed = await _listed(fs)
    assert (len(SERVED), len(listed)) == (29, SHELL_ENTRIES + 29)
    assert set(SERVED) <= set(listed)
    assert {"python", "python3", "js", "node", "bun", "qjs"} <= set(listed)
    assert {"sed"} == UNSERVED_PROGRAMS
    assert (await fs.exec("/bin/sed", ["-n", "1p"], stdin=b"a\nb\n", authority=ANN)).stdout == "a\n"


async def test_the_javascript_words_are_served(fs: AsyncVirtualFileSystem) -> None:
    own = {word for word, program in served_words(EVERY).items() if program == "js"}
    assert own == {"node", "bun", "js", "qjs"} <= set(await _listed(fs))
    for word in own:
        entry = fs._catalogue.entries[word]
        assert isinstance(entry, ShippedWord)
        assert (entry.name, entry.program, entry.manual) == (word, "js", shared_wasiverse().manual(word))


async def test_utils_is_never_a_word(fs: AsyncVirtualFileSystem, double: ProgramDouble) -> None:
    """Guards a word closed at its own path and still run by the one word that runs any other of its program."""
    assert {"utils"} == WITHHELD_WORDS
    assert "utils" not in await _listed(fs)
    assert (await fs.cli("utils rev x", authority=ANN)).exit_code == 127
    assert (await fs.exec("/bin/utils", ["rev"], authority=ANN)).exit_code == 127
    assert double.runs == []


@pytest.mark.parametrize("program", sorted(EVERY - UNSERVED_PROGRAMS))
async def test_a_program_with_every_word_closed_runs_by_no_word(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, program: str
) -> None:
    own = [word for word in SERVED if PROGRAM_WORDS[word] == program]
    for word in own:
        assert (await fs.set_posture(f"/bin/{word}", "none", authority=SYSTEM)).success
    line = "; ".join(f"{word} x; echo $?; utils {word} x; echo $?" for word in own)
    assert (await fs.cli(line, authority=ANN)).stdout == "127\n127\n" * len(own)
    assert double.runs == []
    assert (await fs.set_posture(f"/bin/{own[-1]}", "read", authority=SYSTEM)).success
    await fs.cli(line, authority=ANN)
    assert [run.word for run in double.runs] == [own[-1]]


async def test_bin_holds_112_entries_with_no_program(double: ProgramDouble) -> None:
    double.downloaded = frozenset()
    fs = AsyncVirtualFileSystem()
    assert len(await _listed(fs)) == SHELL_ENTRIES
    typed = await fs.cli("jq .", authority=ANN)
    assert (typed.exit_code, typed.stderr) == (127, "bash: line 1: jq: command not found\n")


@pytest.mark.parametrize("closed", [{"permissions": "read"}, {"deny_ops": ("write",)}], ids=["read-only", "masked"])
async def test_a_root_that_is_not_written_lists_no_program(double: ProgramDouble, closed: dict[str, Any]) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), **closed)
    assert await _listed(fs) == []
    ran = await fs.cli("jq . ; echo $?; echo a | tr a b", authority=ANN)
    assert ran.stdout == "127\nb\n"
    assert double.runs == []


async def test_a_root_that_masks_exec_lists_a_program_and_runs_none(double: ProgramDouble) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), deny_ops=("exec",))
    assert "jq" in await _listed(fs)
    ran = await fs.exec("/bin/jq", authority=ANN)
    assert (ran.exit_code, _kinds(ran), double.runs) == (126, [ErrorKind.unsupported], [])


async def test_the_start_adds_the_words_once(monkeypatch: pytest.MonkeyPatch, fs: AsyncVirtualFileSystem) -> None:
    asked: list[object] = []
    monkeypatch.setattr("vfs.base.served_words", lambda found: asked.append(found) or served_words(found))
    both = await asyncio.gather(_listed(fs), _listed(fs))
    assert [len(names) for names in both] == [SHELL_ENTRIES + 29] * 2
    kept = fs._catalogue
    await fs.exec("/bin/true", authority=ANN)
    assert (asked, fs._catalogue is kept) == ([EVERY], True)


async def test_a_start_is_no_change_of_the_tools_a_caller_may_call(
    monkeypatch: pytest.MonkeyPatch, fs: AsyncVirtualFileSystem
) -> None:
    """Guards a server's check of its open tools that fails because a first call added the programs meanwhile."""

    async def meanwhile(*args: Any, **kwargs: Any) -> tuple[()]:
        fs._programs_ready()
        return ()

    monkeypatch.setattr("vfs.base.callable_by", meanwhile)
    assert await fs._callable_tools(ANN) == ()
    assert "jq" in fs._catalogue.entries


async def test_a_word_is_an_entry_as_any_other_is(fs: AsyncVirtualFileSystem) -> None:
    row = (await fs.stat("/bin/jq", authority=ANN)).one()
    assert (row.kind, row.executable) == ("file", True)
    faces = await fs.cli("which jq; type jq; cat /bin/jq | head -1", authority=ANN)
    assert faces.stdout == "/bin/jq\njq is /bin/jq\nNAME\n"
    with pytest.raises(ValueError, match="'jq' is shipped with vfs"):
        await fs.remove_tool("jq")


# ---------------------------------------------------------------------------
# What a run is handed
# ---------------------------------------------------------------------------


async def test_the_call_is_handed_the_word_its_words_and_the_callers_files_alone(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SECRET_OF_THE_HOST", "s3cret")
    await fs.exec("/bin/jaq", ["a b", "*", ";", "--help", ""], cwd="/gone", stdin=b"in", authority=ANN)
    (run,) = double.runs
    assert (run.word, run.args) == ("jaq", ["a b", "*", ";", "--help", ""])
    of_part = {"root", "mounts", "env", "cwd", "stdin", "executor"}
    of_limits = {
        "max_fuel",
        "timeout_s",
        "max_memory_bytes",
        "max_output_bytes",
        "max_file_calls",
        "max_open_files",
        "on_output",
    }
    assert run.keywords.keys() == of_part | of_limits
    assert (run.keywords["root"], run.keywords["cwd"], run.keywords["stdin"]) == (False, "/gone", b"in")
    (mount,) = run.keywords["mounts"]
    assert (mount.sandbox_path, mount.writable, type(mount.source)) == ("/", True, CallerFiles)
    assert run.keywords["env"] == {**dict(host_module.ENVIRONMENT), "HOME": "/home/ann"}
    assert "s3cret" not in str(run)

    for word in ("perl", "jaq"):
        await fs.exec(f"/bin/{word}", env={"VFS_DOOR": "1"}, authority=ANN)
    asks, has_no_door = double.runs[1:]
    of_door = {"tools", "max_tool_requests", "max_tool_request_bytes"}
    assert asks.keywords.keys() == of_part | of_limits | of_door
    assert asks.keywords["env"]["VFS_DOOR"] == "1"
    assert has_no_door.keywords.keys() == of_part | of_limits


def test_no_module_of_the_programs_reads_the_hosts_environment_for_a_run() -> None:
    """Every read of it is the store's, of its own two variables; a run's comes from its caller alone."""
    named = {
        path.name
        for path in (REPO / "src/vfs/programs").glob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if (isinstance(node, ast.Attribute) and node.attr in {"environ", "environb", "getenv", "getenvb"})
        or (isinstance(node, ast.ImportFrom) and node.module == "os")
    }
    assert named == {"store.py"}


async def test_a_run_holds_no_more_unsaved_bytes_than_its_budget(double: ProgramDouble) -> None:
    """Guards a program that fills the host's memory with files it never closes."""
    fs = AsyncVirtualFileSystem(shell_budgets={"memory_bytes": 8 << 20})
    await fs.exec("/bin/perl", authority=ANN)
    assert double.runs[0].files._hold_bytes == 8 << 20


async def test_a_program_row_adds_its_keywords_inside_the_deadline(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[int, dict[str, Any]]] = []

    async def row(**given: Any) -> dict[str, Any]:
        asked.append((fs._lines.run_places.held_count, given))
        return {"local_imports": True}

    async def never(**given: Any) -> dict[str, Any]:
        await asyncio.Event().wait()
        return {}

    monkeypatch.setattr(words, "PROGRAM_KEYWORDS", MappingProxyType({"jq": row, "awk": never}))
    await fs.exec("/bin/jaq", authority=ANN)
    await fs.exec("/bin/rev", authority=ANN)
    given = {"path": "/bin/jaq", "python_image": None, "memory_bytes": 512 << 20}
    assert ([run.keywords.get("local_imports") for run in double.runs], asked) == ([True, None], [(1, given)])
    quick = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 30})
    late = await quick.exec("/bin/awk", authority=ANN)
    assert (late.exit_code, _kinds(late), len(double.runs)) == (124, [ErrorKind.timeout], 2)


@pytest.mark.parametrize("through", ["the file system", "a session"])
@pytest.mark.parametrize(
    "env",
    [None, {}, {"A": "1", "PWD": "/x", "HOME": "/theirs"}, {"TMPDIR": "/t"}],
    ids=["none", "empty", "PWD and HOME", "TMPDIR"],
)
async def test_a_program_starts_with_the_environment_a_shell_word_starts_with(
    double: ProgramDouble, through: str, env: dict[str, str] | None
) -> None:
    fs = AsyncVirtualFileSystem(homes=True)
    asked: dict[str, Any] = {"env": env, "cwd": "/bin"}
    if through == "a session":
        session = await fs.session("s1", principal="ann")
        await session.exec("/bin/jq", **asked)
        shell = await session.exec("/bin/env", **asked)
    else:
        await fs.exec("/bin/jq", authority=ANN, **asked)
        shell = await fs.exec("/bin/env", authority=ANN, **asked)
    printed = dict(line.split("=", 1) for line in shell.stdout.splitlines())
    assert printed.pop("PWD") == "/bin"
    kept = {name: value for name, value in printed.items() if name not in {"_", "SHLVL", "OLDPWD"}}
    assert double.runs[0].keywords["env"] == kept
    assert kept["HOME"] == "/home/ann"
    assert ("TMPDIR" in kept) is (through == "a session" or bool(env and "TMPDIR" in env))


async def _denied(step: ExecStep) -> Decision:
    return Decision.deny("closed") if str(step.path) == "/bin/jq" else Decision.allow()


REFUSED: Final[dict[str, tuple[dict[str, Any], ErrorKind, int]]] = {
    "the system actor": ({"authority": SYSTEM}, ErrorKind.invalid, 2),
    "schema arguments": ({"arguments": {"a": 1}}, ErrorKind.invalid, 2),
    "a surrogate in a word": ({"args": ["\ud800"]}, ErrorKind.invalid, 2),
    "a surrogate in a name": ({"env": {"A\ud800": "1"}}, ErrorKind.invalid, 2),
    "a surrogate in a value": ({"env": {"A": "\ud800"}}, ErrorKind.invalid, 2),
    "a reserved name": ({"env": {"_PYTHON_X": "1"}}, ErrorKind.invalid, 2),
    "a NUL in a word": ({"args": ["a\0b"]}, ErrorKind.invalid, 2),
    "a NUL in a value": ({"env": {"A": "a\0b"}}, ErrorKind.invalid, 2),
    "an empty name": ({"env": {"": "1"}}, ErrorKind.invalid, 2),
    "a name with =": ({"env": {"A=B": "1"}}, ErrorKind.invalid, 2),
    "words over the budget": ({"args": ["x" * (TOOL_INPUT_BYTES + 1)]}, ErrorKind.budget_exhausted, 137),
    "input over the bound": ({"stdin": bytes(DEFAULT_STDIN_BYTES + 1)}, ErrorKind.budget_exhausted, 137),
}


@pytest.mark.parametrize("asked", REFUSED)
async def test_each_refusal_runs_nothing_and_takes_no_place(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, asked: str
) -> None:
    given, kind, status = REFUSED[asked]
    call: dict[str, Any] = {"authority": ANN, **given}
    streams = await fs.exec_streams("/bin/jq", **call)
    assert (streams.run.exit_code, _kinds(streams.run), streams.run.success) == (status, [kind], False)
    if asked == "schema arguments":
        assert streams.writes == ((2, b"jq: a program takes words\n"),)
    else:
        assert streams.writes == ()
    assert (double.runs, fs._lines._run_places) == ([], None)


async def test_a_refusal_says_what_it_refused(fs: AsyncVirtualFileSystem) -> None:
    surrogate = await fs.exec("/bin/jq", ["\ud800"], authority=ANN)
    assert surrogate.errors[0].message.endswith("Unicode text, and one holds a lone surrogate")
    reserved = await fs.exec("/bin/jq", env={f"{RESERVED_VARIABLES}X": "1"}, authority=ANN)
    assert reserved.errors[0].message.endswith("names beginning _PYTHON_ are reserved by the program runner")


async def test_the_depth_and_a_policy_refuse_a_word_and_run_nothing(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    await _listed(fs)
    with contextlib.ExitStack() as stack:
        for _ in range(fs.hop_budget()):
            stack.enter_context(exec_depth())
        deep = await fs.exec_streams("/bin/jq", authority=ANN)
    assert (deep.writes, _kinds(deep.run), deep.run.exit_code) == ((), [ErrorKind.budget_exhausted], 137)
    fs.add_policy(policy(_denied))
    denied = await fs.exec_streams("/bin/jq", authority=ANN)
    assert (denied.writes, _kinds(denied.run), denied.run.exit_code) == ((), [ErrorKind.policy_denied], 126)
    assert (double.runs, fs._lines._run_places) == ([], None)


# ---------------------------------------------------------------------------
# Who runs a word
# ---------------------------------------------------------------------------


async def test_a_policy_that_denies_a_word_denies_it_typed_in_a_line_too(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    @policy
    async def no_awk_for_ann(step: ExecStep) -> Decision:
        denied = str(step.path) == "/bin/awk" and step.authority == ANN
        return Decision.deny("no awk") if denied else Decision.allow()

    fs.add_policy(no_awk_for_ann)
    assert (await fs.cli("awk 1", authority=ANN)).exit_code == 126
    assert (await fs.exec("/bin/awk", ["1"], authority=ANN)).exit_code == 126
    assert double.runs == []
    assert (await fs.cli("awk 1", authority=CAROL)).exit_code == 0
    assert [run.word for run in double.runs] == ["awk"]


async def test_a_posture_and_a_grant_decide_who_sees_and_runs_a_word(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    for who in (ANN, NOBODY):
        assert (await fs.cli("perl x", authority=who)).exit_code == 0
    double.runs.clear()
    assert (await fs.set_posture("/bin/perl", "none", authority=SYSTEM)).success
    assert (await fs.grant("/bin/perl", "carol", "read", authority=SYSTEM)).success
    for who, seen, status in ((ANN, False, 127), (NOBODY, False, 126), (CAROL, True, 0)):
        assert ("perl" in await _listed(fs, who)) is seen
        assert (await fs.exec("/bin/perl", authority=who)).exit_code == status
    assert (await fs.cli("perl x", authority=ANN)).exit_code == 127
    assert len(double.runs) == 1


async def test_through_a_session_the_router_is_the_guard_and_with_none_the_file_system(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    """Guards a program that saves over what its session never saw, and a later window that moves the stamp."""
    session = await fs.session("s1", principal="ann")
    await fs.exec("/bin/jq", authority=ANN)
    await session.exec("/bin/jq")
    await session.cli("jq .")
    alone, *guarded = (run.files for run in double.runs)
    assert (alone._router, alone._windows) == (fs, fs)
    assert len(guarded) == 2
    for files in guarded:
        assert (type(files._router), files._windows) == (SessionGuard, fs)
        assert files._authority == session.authority


async def test_the_call_is_one_exec_row_with_its_file_calls_beneath_it(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    await put(fs, "/work/a", "x")
    steps: list[tuple[str, bool]] = []

    @policy
    async def seen(step: Step) -> Decision:
        call = current_call()
        steps.append((step.verb, bool(call and call.parent_call_id)))
        return Decision.allow()

    async def reads(run: Handed) -> Completed:
        assert await run.files.stat_path("/work/a")
        assert not isinstance(await run.files.stat_path("/work"), Errno)
        return completed()

    double.act = reads
    fs.add_policy(seen)
    await fs.exec("/bin/jq", authority=ANN)
    assert steps == [("exec", False), ("stat", True), ("stat", True)]
    await fs._kernel_store.drain()
    calls = fs._kernel_store.tables.calls

    async def ask(transaction: Any) -> list[dict[str, Any]]:
        return [dict(row) for row in (await transaction.execute(select(calls))).mappings().all()]

    rows = await fs._kernel_store.query(ask)
    (ran,) = [row for row in rows if row["verb"] == "exec"]
    assert [row["verb"] for row in rows if row["parent_call_id"] == ran["call_id"]] == ["stat", "stat"]


# ---------------------------------------------------------------------------
# What a run answers
# ---------------------------------------------------------------------------


async def test_an_exit_is_a_run_of_its_bytes_and_status(fs: AsyncVirtualFileSystem, double: ProgramDouble) -> None:
    double.act = answering(completed(stdout=b"\xff\n", stderr=b"no\n", exit_code=3, fuel_used=41))
    streams = await fs.exec_streams("/bin/perl", authority=ANN)
    run = streams.run
    assert streams.writes == ((1, b"\xff\n"), (2, b"no\n"))
    assert (run.ops, run.stdout, run.stderr, run.exit_code, run.fuel_used) == (("exec",), "\ufffd\n", "no\n", 3, 41)
    assert (run.success, run.errors) == (True, [])
    assert (await fs.cli("perl 2>/dev/null | wc -c", authority=ANN)).stdout.strip() == "2"
    double.act = answering(completed(fuel_used=None))
    silent = await fs.exec_streams("/bin/perl", authority=ANN)
    assert (silent.writes, silent.run.exit_code, silent.run.fuel_used) == ((), 0, 0)


async def _asks_two_verbs(run: Handed) -> Completed:
    for _ in range(2):
        await run.files.stat_path("/")
    await asyncio.Event().wait()
    return completed()


async def _prints_too_much(run: Handed) -> Completed:
    run.keywords["on_output"](OutputChunk("stdout", b"abcdef"))
    await asyncio.Event().wait()
    return completed()


async def _waits(run: Handed) -> Completed:
    run.keywords["on_output"](OutputChunk("stderr", b"so far\n"))
    await asyncio.Event().wait()
    return completed()


def _stopped(why: Any) -> Callable[[Handed], Any]:
    return answering(completed(stopped=why, exit_code=None, stderr=b"so far\n"))


SPENT: Final = ErrorKind.budget_exhausted
ENDS: Final[dict[str, tuple[Any, dict[str, int], ErrorKind, int, str]]] = {
    "fuel": (_stopped("out of fuel"), {"fuel": 9}, SPENT, 137, "the run stopped at its fuel budget of 9"),
    "memory": (
        _stopped("memory limit exceeded"),
        {"program_memory_bytes": 65_536},
        SPENT,
        137,
        "the run stopped at its program_memory_bytes budget of 65536",
    ),
    "file calls": (
        _stopped("out of file calls"),
        {"verb_calls": 1},
        SPENT,
        137,
        "the run stopped at its file_calls budget of 2048",
    ),
    "verb calls": (
        _asks_two_verbs,
        {"verb_calls": 1},
        SPENT,
        137,
        "the run stopped at its verb_calls budget of 1",
    ),
    "output": (_prints_too_much, {"output_bytes": 4}, SPENT, 137, "the run stopped at its output_bytes budget of 4"),
    "deadline": (_waits, {"deadline_ms": 30}, ErrorKind.timeout, 124, "the run's deadline passed"),
    "failed": (
        answering(RuntimeError("a secret of the host")),
        {},
        ErrorKind.internal,
        126,
        "the run failed inside vfs; the host's log holds the cause",
    ),
}


@pytest.mark.parametrize("end", ENDS)
async def test_each_other_end_answers_its_kind_status_and_line(double: ProgramDouble, end: str) -> None:
    double.act, budgets, kind, status, detail = ENDS[end]
    fs = AsyncVirtualFileSystem(shell_budgets=budgets)
    streams = await fs.exec_streams("/bin/jq", authority=ANN)
    run = streams.run
    assert (run.success, _kinds(run), run.exit_code) == (False, [kind], status)
    assert (str(run.errors[0].path), run.errors[0].message.endswith(detail)) == ("/bin/jq", True)
    assert run.stderr.endswith(f"jq: {detail}\n")
    assert dict(streams.writes)[2].decode() == run.stderr
    assert "secret" not in str(run)
    if kind is SPENT:
        spent, limit = detail.removeprefix("the run stopped at its ").split(" budget of ")
        assert run.errors[0].data == {"budget": spent, "limit": int(limit)}
    if end == "output":
        assert streams.writes[0] == (1, b"abcd")
    if end in {"fuel", "deadline"}:
        assert run.stderr.startswith("so far\n")


async def test_no_place_before_the_deadline_answers_124(double: ProgramDouble) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"program_runs": 1, "deadline_ms": 30})
    await fs._lines.run_places.acquire(Deadline.after(600))
    ran = await fs.exec("/bin/jq", authority=ANN)
    assert (ran.exit_code, _kinds(ran), double.runs) == (124, [ErrorKind.timeout], [])
    assert ran.stderr == "jq: the run's deadline passed before it started\n"


# ---------------------------------------------------------------------------
# The threads a run is stepped on
# ---------------------------------------------------------------------------


class Stepping:
    """Runs that each stay inside one step until ``gate`` opens, and the threads those steps were on."""

    def __init__(self, double: ProgramDouble, gate: threading.Event) -> None:
        self.double, self.gate = double, gate
        self.threads: list[threading.Thread] = []

    async def __call__(self, run: Handed) -> Completed:
        await self.double.step(run, self._held)
        return completed(exit_code=3)

    def _held(self) -> None:
        self.threads.append(threading.current_thread())
        self.gate.wait()

    async def inside(self, count: int) -> None:
        """Wait until *count* runs are inside their step."""
        while len(self.threads) < count:
            await asyncio.sleep(0.001)


def _ended(threads: list[threading.Thread]) -> bool:
    """Whether every one of *threads* ends; the bound is for a failure alone."""
    for thread in threads:
        thread.join(30)
    return not any(thread.is_alive() for thread in threads)


async def test_a_run_is_stepped_while_another_file_systems_runs_hold_every_thread_of_theirs(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, thread_gate: Callable[[], threading.Event]
) -> None:
    """Guards one pool for the process: a run whose step is only queued there is answered long past its deadline."""
    busy = AsyncVirtualFileSystem(shell_budgets={"program_runs": SHARED_WORKERS})
    double.act = held = Stepping(double, gate := thread_gate())
    running = [asyncio.create_task(busy.exec("/bin/jq", authority=ANN)) for _ in range(SHARED_WORKERS)]
    await held.inside(SHARED_WORKERS)

    async def one_step(run: Handed) -> Completed:
        await double.step(run, lambda: None)
        return completed(exit_code=5)

    double.act = one_step
    other = asyncio.create_task(fs.exec("/bin/jq", authority=ANN))
    await asyncio.wait({other}, timeout=20)
    assert (other.done(), gate.is_set()) == (True, False)
    assert (await other).exit_code == 5
    gate.set()
    assert [(await run).exit_code for run in running] == [3] * SHARED_WORKERS
    await busy.close()


async def test_a_file_systems_program_threads_are_made_at_its_first_run_and_end_at_its_close(
    double: ProgramDouble, thread_gate: Callable[[], threading.Event]
) -> None:
    """Guards threads made for a file system that runs no program, a width of their own, and threads left behind."""
    fs = AsyncVirtualFileSystem(shell_budgets={"program_runs": 3})
    threads = fs._lines.run_threads
    assert (await fs.cli("echo hi", authority=ANN)).exit_code == 0
    assert (threads.limit, threads._pool) == (3, None)
    double.act = held = Stepping(double, gate := thread_gate())
    running = [asyncio.create_task(fs.exec("/bin/jq", authority=ANN)) for _ in range(3)]
    await held.inside(3)
    assert threads._pool is not None and threads._pool._max_workers == 3
    assert len(set(held.threads)) == 3
    assert all(thread.name.startswith("vfs-program") for thread in held.threads)
    gate.set()
    await asyncio.gather(*running)
    pool = threads._pool
    await fs.exec("/bin/jq", authority=ANN)
    assert threads._pool is pool
    await fs.close()
    assert threads._pool is None
    assert _ended(held.threads)
    await fs.close()
    assert threads._pool is None


async def test_a_run_that_outlives_the_close_takes_its_next_step_and_leaves_no_thread(
    double: ProgramDouble, thread_gate: Callable[[], threading.Event]
) -> None:
    """Guards a pool shut under a run, whose next step would raise and be told to its caller as a fault of vfs's.

    One run is inside a step at the close, and one more waits for its place and starts only after it.
    """
    fs = AsyncVirtualFileSystem(shell_budgets={"program_runs": 1})
    held = Stepping(double, gate := thread_gate())

    async def two_steps(run: Handed) -> Completed:
        await held(run)
        return await held(run)

    double.act = two_steps
    running = [asyncio.create_task(fs.exec("/bin/jq", authority=ANN)) for _ in range(2)]
    await held.inside(1)
    while not fs._lines.run_places.waiting_count:
        await asyncio.sleep(0.001)
    await fs.close()
    gate.set()
    assert [(await run).exit_code for run in running] == [3, 3]
    assert len(held.threads) == 4
    assert fs._lines.run_threads._pool is None
    assert _ended(held.threads)


class CountedThreads(ThreadPoolExecutor):
    """One thread, and how many pieces of work it was handed."""

    def __init__(self) -> None:
        super().__init__(max_workers=1)
        self.handed = 0

    def submit(self, fn: Any, /, *args: Any, **kwargs: Any) -> Any:
        self.handed += 1
        return super().submit(fn, *args, **kwargs)


async def test_wasiverse_steps_a_run_on_the_executor_it_is_handed() -> None:
    """Guards a release that takes ``executor`` and steps on its own pool, which no double would show.

    The two pieces of work are the start of the run and its one step.
    """
    with CountedThreads() as threads:
        ran = await shared_wasiverse().run_wasm_async(EMPTY_MODULE, root=False, executor=threads)
        assert (ran.exit_code, ran.stopped, threads.handed) == (0, None, 2)


# ---------------------------------------------------------------------------
# A run that never began, and one that broke
# ---------------------------------------------------------------------------


async def test_a_program_whose_files_have_gone_answers_126_and_names_no_folder(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    double.act = answering(NotDownloaded("/srv/private/jq.wasm has gone"))
    with caplog.at_level(logging.WARNING, PROGRAMS_LOGGER.name):
        ran = await fs.exec("/bin/jaq", authority=ANN)
    assert (ran.exit_code, _kinds(ran)) == (126, [ErrorKind.program_unavailable])
    assert ran.errors[0].message.endswith("jaq: the program jq is not in this application's program store")
    assert ran.stderr == "jaq: its program is not in this application's store\n"
    assert "private" not in str(ran)
    assert len(caplog.records) == 1 and "/srv/private/jq.wasm has gone" in caplog.messages[0]


async def test_a_run_its_row_refuses_answers_the_very_error_the_row_raised(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = classified(ErrorKind.wrong_kind, detail="not a script", data={"kind": "directory"})

    async def refuses(**given: Any) -> dict[str, Any]:
        raise RunRefused(error)

    monkeypatch.setattr(words, "PROGRAM_KEYWORDS", MappingProxyType({"jq": refuses}))
    ran = await fs.exec("/bin/jq", authority=ANN)
    assert (ran.errors, ran.exit_code, ran.stderr) == ([error], 126, f"jq: {error.message}\n")
    assert double.runs == []


async def test_a_program_that_traps_answers_134_with_no_error(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    double.act = _stopped("unreachable")
    ran = await fs.exec("/bin/jq", authority=ANN)
    assert (ran.success, ran.errors, ran.exit_code) == (True, [], 134)
    assert ran.stderr == "so far\njq: the program trapped: unreachable\n"


async def test_a_line_prints_why_its_program_ended_and_goes_on(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    double.act = _stopped("out of fuel")
    ran = await fs.cli("jq . ; echo $?", authority=ANN)
    assert ran.stdout == "137\n"
    assert ran.stderr.startswith("so far\njq: the run stopped at its fuel budget of ")
    assert [(error.kind, error.severity) for error in ran.errors] == [(SPENT, Severity.warning)]


async def test_a_word_in_a_forked_worker_answers_126_and_is_logged_once(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    await _listed(fs)
    assert fs._programs_pid == os.getpid()
    fs._programs_pid = os.getpid() + 1
    with caplog.at_level(logging.ERROR, "vfs.base"):
        for _ in range(2):
            ran = await fs.exec("/bin/jq", authority=ANN)
            assert (ran.exit_code, _kinds(ran)) == (126, [ErrorKind.unsupported])
            assert ran.stderr == "jq: the tool is not available in this process\n"
        typed = await fs.cli("jq .", authority=ANN)
    assert (typed.exit_code, typed.stderr) == (126, "jq: the tool is not available in this process\n")
    assert caplog.messages == [
        "programs cannot run in this process, which was forked after the file system's first call; "
        "make that call in the worker"
    ]
    assert double.runs == []
    assert (await fs.exec("/bin/echo", ["still"], authority=ANN)).stdout == "still\n"


async def test_a_runtime_error_of_a_run_is_internal(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    """In the process that made the start, so no text of wasiverse's is read as a fork's."""
    double.act = answering(RuntimeError("the engine belongs to another process"))
    with caplog.at_level(logging.ERROR):
        ran = await fs.exec("/bin/jq", authority=ANN)
    assert (ran.exit_code, _kinds(ran)) == (126, [ErrorKind.internal])
    assert [record.name for record in caplog.records] == ["vfs.programs.limits"]


# ---------------------------------------------------------------------------
# What a run was refused
# ---------------------------------------------------------------------------


async def test_refusals_are_warnings_and_faults_are_logged_once(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    await put(fs, "/work/closed", "x")
    assert (await fs.set_posture("/work", "list", authority=SYSTEM)).success

    async def refused(run: Handed) -> Completed:
        for path in ("/work/closed", "/work/gone"):
            opened = await run.files.open(
                path,
                folder_only=False,
                follow_symlinks=True,
                create=False,
                exclusive=False,
                truncate=False,
                access="ro",
                append=False,
            )
            assert isinstance(opened, Errno)
        assert isinstance(await run.files.mkdir("/work/new"), Errno)
        faults = (FileFault("open", "/a", "TypeError: a secret"), FileFault("open", "/b", "another"))
        return completed(files=FileRecord(faults=faults))

    double.act = refused
    with caplog.at_level(logging.ERROR, words.logger.name):
        ran = await fs.exec("/bin/awk", authority=ANN)
    assert (ran.exit_code, ran.success) == (0, True)
    assert {error.severity for error in ran.errors} == {Severity.warning}
    change, *reads, fault = ran.errors
    assert (change.kind, str(change.path)) == (ErrorKind.permission_denied, "/work/new")
    assert [str(error.path) for error in reads] == ["/work/closed", "/work/gone"]
    assert fault.kind is ErrorKind.internal and "secret" not in str(ran)
    assert fault.message.endswith("a file call failed inside vfs; the host's log holds the cause")
    assert caplog.messages == ["awk: the file call open of /a failed inside vfs, and 1 more: TypeError: a secret"]


@pytest.mark.parametrize(("who", "home"), [(ANN, "/home/ann"), (NOBODY, "")], ids=["a home", "no home"])
async def test_only_a_programs_settings_in_its_home_may_be_missing_in_silence(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, who: Authority, home: str
) -> None:
    """Guards a closed ``.env`` that a program exits 0 without, which ``not_found`` tells as it tells a missing one."""
    for path in ("/work/a", "/work/.env"):
        await put(fs, path, "x")
    assert (await fs.set_posture("/work/.env", "none", authority=SYSTEM)).success

    async def reads(run: Handed) -> Completed:
        for path in (f"{home}/.sqliterc", "/work/.env", "/work/.gone"):
            opened = await run.files.open(
                path,
                folder_only=False,
                follow_symlinks=True,
                create=False,
                exclusive=False,
                truncate=False,
                access="ro",
                append=False,
            )
            assert isinstance(opened, Errno)
        return completed()

    double.act = reads
    ran = await fs.exec("/bin/perl", authority=who)
    assert ran.exit_code == 0
    assert [str(error.path) for error in ran.errors] == ["/work/.env", "/work/.gone"]


@pytest.mark.parametrize("kind", [ErrorKind.not_found, ErrorKind.unauthenticated])
async def test_an_absent_host_folder_is_no_warning(fs: AsyncVirtualFileSystem, kind: ErrorKind) -> None:
    """Guards a warning on every run of ``rg`` and ``sqlite3``, and a lost save that no warning tells of."""
    await put(fs, "/etc/kept", "x")

    def refuse(verb: str, path: str, answer: Any) -> Any:
        if verb == "stat":
            return answer
        told = ErrorKind.permission_denied if path == "/etc/secret" else kind
        return answer.model_copy(update={"errors": [classified(told, Path(path))]})

    made = Provider(fs, ANN, alter=refuse)
    for path in (
        "/dev/urandom",
        "/etc/gitconfig",
        "/sys/fs/cgroup/cpu.max",
        "/proc/self/maps",
        "/etc",
        "/etc/x",
    ):
        assert isinstance(await made.open(path), Errno)
    folder = await made.opened("/etc", folder_only=True)
    assert isinstance(await made.files.readdir_page(folder), Errno)
    assert made.files.evidence == []
    for path in ("/etcetera", "/etc/secret"):
        assert isinstance(await made.open(path), Errno)
    for path in ("/etc/x", "/etc/.x"):
        assert isinstance(await made.save(path, b"mine"), Errno)
    kept = [(error.kind, str(error.path)) for error in made.files.evidence]
    changes = [(kind, "/etc/x"), (kind, "/etc/.x")]
    assert kept == [*changes, (kind, "/etcetera"), (ErrorKind.permission_denied, "/etc/secret")]


# ---------------------------------------------------------------------------
# In a line, and beside stored entries
# ---------------------------------------------------------------------------


async def test_a_line_hands_connected_input_whole_and_none_where_nothing_is_connected(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    await fs.cli("jq a; printf '1\\n2\\n' | jq b; printf '' | jq c", authority=ANN)
    assert [(run.args, run.keywords["stdin"]) for run in double.runs] == [
        (["a"], None),
        (["b"], b"1\n2\n"),
        (["c"], b""),
    ]


async def test_help_prints_the_manual_and_runs_nothing(fs: AsyncVirtualFileSystem, double: ProgramDouble) -> None:
    manual = shared_wasiverse().manual("jq")
    assert (await fs.cli("jq --help", authority=ANN)).stdout == manual
    assert (await fs.cli("jq --help | cat", authority=ANN)).stdout == manual
    assert (await fs.exec("/bin/jq", ["--help", "x"], authority=ANN)).stdout == manual
    assert double.runs == []
    await fs.cli("jq -h; jq . --help", authority=ANN)
    assert [run.args for run in double.runs] == [["-h"], [".", "--help"]]


async def test_an_entry_whose_program_is_gone_answers_126(double: ProgramDouble) -> None:
    storage = InMemoryStorage()
    first = AsyncVirtualFileSystem(storage=storage)
    assert "jq" in await _listed(first)
    double.downloaded = EVERY - {"jq"}
    second = AsyncVirtualFileSystem(storage=storage)
    assert "jq" in await _listed(second)
    ran = await second.exec("/bin/jq", authority=ANN)
    assert (ran.exit_code, _kinds(ran)) == (126, [ErrorKind.unsupported])
    assert ran.stderr == "jq: the tool is not available in this process\n"
    assert double.runs == []


async def test_a_tool_stored_under_a_words_name_is_written_over(
    double: ProgramDouble, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = InMemoryStorage()

    @tool(name="jq")
    def theirs(text: str) -> str:
        """An application's own jq, from before vfs ran one."""
        return text

    double.downloaded = frozenset()
    with monkeypatch.context() as older:
        older.setattr("vfs.tools.PROGRAM_WORDS", {})
        first = AsyncVirtualFileSystem(storage=storage)
        first.add_tool(theirs)
        assert (await first.exec("/bin/jq", ["hi"], authority=ANN)).stdout.strip() == "hi"
    double.downloaded = EVERY
    second = AsyncVirtualFileSystem(storage=storage)
    assert (await second.read("/bin/jq", authority=ANN)).one().content == shared_wasiverse().manual("jq")
    await second.exec("/bin/jq", authority=ANN)
    assert [run.word for run in double.runs] == ["jq"]
