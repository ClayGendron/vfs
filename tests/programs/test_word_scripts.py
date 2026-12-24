"""A stored script whose first line names a word of a program: what the word is handed, and all that must be open first.

A double stands for wasiverse's runs, so nothing here needs a program. ``test_word_script_runs`` runs the real ones.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any, Final

import pytest
from sqlalchemy import select

from tests.support.caller_files import ANN, CAROL, NOBODY, SYSTEM
from tests.support.programs import Handed, ProgramDouble, answering, completed
from vfs import AsyncVirtualFileSystem, Decision, ExecStep, ReadStep, SavedStream, Step, policy, tool
from vfs.deadline import current_exec_depth, exec_depth
from vfs.programs.store import PROGRAM_WORDS, shared_wasiverse
from vfs.result_errors import ErrorKind
from vfs.session_guard import SessionGuard
from vfs.storage.backends.memory import InMemoryStorage
from vfs.tool_input import TOOL_INPUT_BYTES

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from wasiverse import Completed

    from vfs.results import Run

PERL: Final = "#!/usr/bin/perl\nprint 1;\n"
PYTHON: Final = "#!/usr/bin/python3\nprint(1)\n"
NAMES_NOTHING: Final = "bad interpreter: No such file or directory"


class _Reads(InMemoryStorage):
    """A storage that keeps the path of each read asked of it."""

    def __init__(self, **asked: Any) -> None:
        super().__init__(**asked)
        self.reads: list[str] = []

    async def read(self, *, path: Any = None, **asked: Any) -> Any:
        self.reads.append(str(path))
        return await super().read(path=path, **asked)


@pytest.fixture
def storage() -> _Reads:
    return _Reads()


@pytest.fixture
async def fs(double: ProgramDouble, storage: _Reads) -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=storage)
    yield kernel
    await kernel.close()


async def _script(fs: AsyncVirtualFileSystem, path: str, body: str, *, executable: bool = True) -> None:
    written = await fs.write(path=path, content=body, parents=True, executable=executable, authority=SYSTEM)
    assert written.success, written.errors


def _refusal(run: Run) -> tuple[int, Any, str]:
    """The status of a run that was refused, and the kind and path of the one error that says why."""
    (error,) = run.errors
    assert (run.success, run.stdout, run.stderr) == (False, "", "")
    return run.exit_code, error.kind, str(error.path)


def _bad(run: Run, path: str, shown: str) -> bool:
    """Whether *run* is the refusal of an interpreter that is not there, at the script and by the name it gave."""
    return _refusal(run) == (126, ErrorKind.wrong_kind, path) and run.errors[0].message.endswith(
        f": {shown}: {NAMES_NOTHING}"
    )


async def _calls(fs: AsyncVirtualFileSystem) -> list[dict[str, Any]]:
    await fs._kernel_store.drain()
    calls = fs._kernel_store.tables.calls

    async def ask(transaction: Any) -> list[dict[str, Any]]:
        asked = select(calls).order_by(calls.c.call_id)
        return [dict(row) for row in (await transaction.execute(asked)).mappings().all()]

    return await fs._kernel_store.query(ask)


# ---------------------------------------------------------------------------
# What the word is handed
# ---------------------------------------------------------------------------


async def test_a_word_script_hands_its_word_the_option_the_path_and_the_words(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    """Each way to run the script is one run of the word, equal to the word typed with the same words."""
    await _script(fs, "/work/s.pl", "#!/usr/bin/perl -w\nprint 'of the script';\n")
    asked: dict[str, Any] = {"cwd": "/work", "stdin": b"in", "env": {"A": "1"}, "authority": ANN}
    await fs.exec("/work/s.pl", ["a b", "*"], **asked)
    await fs.exec("/bin/perl", ["-w", "/work/s.pl", "a b", "*"], **asked)
    for script, word in (
        ("./s.pl 'a b' c", "perl -w /work/s.pl 'a b' c"),
        ("/work/s.pl --help", "perl -w /work/s.pl --help"),
        ("PATH=/work:$PATH; s.pl", "PATH=/work:$PATH; perl -w /work/s.pl"),
        ("printf x | ./s.pl | cat", "printf x | perl -w /work/s.pl | cat"),
    ):
        for line in (script, word):
            assert (await fs.cli(line, cwd="/work", authority=ANN)).exit_code == 0
    for command in ("./s.pl inner", "perl -w /work/s.pl inner"):
        await _script(fs, "/work/outer.sh", f"#!/bin/bash\nprintf x | {command}\n")
        await fs.exec("/work/outer.sh", cwd="/work", authority=ANN)

    def handed(run: Handed) -> tuple[Any, ...]:
        return run.word, run.args, *(run.keywords[name] for name in ("stdin", "cwd", "env", "root"))

    scripts, typed = double.runs[::2], double.runs[1::2]
    assert [handed(run) for run in scripts] == [handed(run) for run in typed]
    assert [run.args[2:] for run in scripts] == [["a b", "*"], ["a b", "c"], ["--help"], [], [], ["inner"]]
    assert [run.keywords["stdin"] for run in scripts] == [b"in", None, None, None, b"x", b"x"]
    assert "of the script" not in str(double.runs)


async def test_a_word_named_by_env_is_handed_the_path_alone(fs: AsyncVirtualFileSystem, double: ProgramDouble) -> None:
    await _script(fs, "/work/s", "#!/usr/bin/env python3\n")
    double.act = answering(completed(stdout=b"out\n", stderr=b"told\n", exit_code=3, fuel_used=7))
    ran = await fs.exec("/work/s", authority=ANN)
    assert [(run.word, run.args) for run in double.runs] == [("python3", ["/work/s"])]
    assert (ran.success, ran.exit_code, ran.stdout, ran.stderr, ran.fuel_used) == (True, 3, "out\n", "told\n", 7)


async def test_what_the_word_refuses_its_words_it_refuses_a_first_line(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    """Guards a second way to start Python, which would hand wasiverse a flag that is the application's own."""
    await _script(fs, "/work/s", "#!/usr/bin/python3 -Xhost=1\n")
    ran = await fs.exec("/work/s", authority=ANN)
    typed = await fs.exec("/bin/python3", ["-Xhost=1", "/work/s"], authority=ANN)
    assert _refusal(ran) == (2, ErrorKind.invalid, "/bin/python3")
    assert (ran.errors[0].message, double.runs) == (typed.errors[0].message, [])


async def test_the_first_call_of_a_file_system_can_be_a_word_script(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, storage: _Reads
) -> None:
    await _script(fs, "/work/s", PERL)
    second = AsyncVirtualFileSystem(storage=storage)
    assert "perl" not in second._catalogue.entries
    assert (await second.exec("/work/s", authority=ANN)).exit_code == 0
    assert [run.word for run in double.runs] == ["perl"]


async def test_a_help_option_prints_the_manual_and_runs_nothing(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    await _script(fs, "/work/s", "#!/usr/bin/jq --help\n.\n")
    ran = await fs.exec("/work/s", ["x"], authority=ANN)
    assert (ran.stdout, ran.exit_code, double.runs) == (shared_wasiverse().manual("jq"), 0, [])


# ---------------------------------------------------------------------------
# What must be open first
# ---------------------------------------------------------------------------


async def test_each_check_before_the_first_line_is_kept_in_its_order(double: ProgramDouble, storage: _Reads) -> None:
    fs = AsyncVirtualFileSystem(storage=storage, shell_budgets={"source_bytes": 64})
    await _script(fs, "/work/s", PERL)
    await fs.ls("/bin", authority=ANN)
    big = "x" * (TOOL_INPUT_BYTES + 1)
    before: tuple[tuple[dict[str, Any], int, ErrorKind], ...] = (
        ({"authority": SYSTEM, "arguments": {"a": 1}}, 2, ErrorKind.invalid),
        ({"authority": ANN, "arguments": {"a": 1}, "args": [big]}, 2, ErrorKind.invalid),
        ({"authority": ANN, "args": [big]}, 137, ErrorKind.budget_exhausted),
    )
    for asked, status, kind in before:
        ran = await fs.exec("/work/s", **asked)
        assert (ran.exit_code, [error.kind for error in ran.errors]) == (status, [kind])

    @policy
    async def closed(step: ExecStep) -> Decision:
        return Decision.deny("closed") if str(step.path) == "/work/s" else Decision.allow()

    fs.add_policy(closed)
    with contextlib.ExitStack() as stack:
        for _ in range(fs.hop_budget()):
            stack.enter_context(exec_depth())
        assert _refusal(await fs.exec("/work/s", authority=ANN))[:2] == (137, ErrorKind.budget_exhausted)
    assert _refusal(await fs.exec("/work/s", authority=ANN))[:2] == (126, ErrorKind.policy_denied)
    assert storage.reads == []

    for path, body, asked, refusal in (
        ("/work/listed", PERL, {}, (126, ErrorKind.permission_denied, "/work/listed")),
        ("/work/plain", PERL + "#" * 99, {"executable": False}, (126, ErrorKind.permission_denied, "/work/plain")),
        ("/work/long", PERL + "#" * 99, {}, (137, ErrorKind.budget_exhausted, "/work/long")),
    ):
        await _script(fs, path, body, **asked)
        if path == "/work/listed":
            assert (await fs.set_posture(path, "list", authority=SYSTEM)).success
        assert _refusal(await fs.exec(path, authority=ANN)) == refusal
    assert double.runs == []


@pytest.mark.parametrize("closed", ["/bin/perl", "/bin", "/"])
async def test_a_script_needs_the_word_to_be_open_to_its_caller(
    double: ProgramDouble, storage: _Reads, closed: str
) -> None:
    """Guards a first line that runs a word its caller may not run, or tells a named caller that it is there."""
    double.downloaded = frozenset(PROGRAM_WORDS.values()) - {"python"}
    fs = AsyncVirtualFileSystem(storage=storage)
    await _script(fs, "/work/s", PERL)
    await _script(fs, "/work/gone", PYTHON)
    await fs.ls("/bin", authority=ANN)
    assert (await fs.set_posture(closed, "none", authority=SYSTEM)).success
    assert (await fs.set_posture("/work", "read", authority=SYSTEM)).success
    assert (await fs.grant("/bin/perl", "carol", "read", authority=SYSTEM)).success

    hidden, gone = [await fs.exec(path, authority=ANN) for path in ("/work/s", "/work/gone")]
    assert _bad(hidden, "/work/s", "/usr/bin/perl") and _bad(gone, "/work/gone", "/usr/bin/python3")
    unnamed = await fs.exec("/work/s", authority=NOBODY)
    assert _refusal(unnamed)[:2] == (126, ErrorKind.unauthenticated)
    printed = await fs.cli("/work/s", authority=NOBODY)
    assert (printed.exit_code, printed.stderr) == (126, "bash: line 1: /work/s: Permission denied\n")
    assert double.runs == []
    typed = await fs.cli("/work/s", authority=ANN)
    assert (typed.exit_code, typed.stdout, double.runs) == (126, "", [])
    assert typed.stderr.endswith(f"/usr/bin/perl: {NAMES_NOTHING}\n")
    for ran in (await fs.exec("/work/s", authority=CAROL), await fs.cli("/work/s", authority=CAROL)):
        assert (ran.success, ran.exit_code) == (True, 0)
    assert [run.files._authority for run in double.runs] == [CAROL, CAROL]


async def test_a_word_its_caller_may_only_list_is_refused_at_the_word(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    await _script(fs, "/work/s", PERL)
    await fs.ls("/bin", authority=ANN)
    assert (await fs.set_posture("/bin/perl", "list", authority=SYSTEM)).success
    assert _refusal(await fs.exec("/work/s", authority=ANN)) == (126, ErrorKind.permission_denied, "/bin/perl")
    typed = await fs.cli("/work/s; echo $?", authority=ANN)
    assert (typed.stdout, "Permission denied" in typed.stderr, double.runs) == ("126\n", True, [])


async def test_a_root_that_masks_exec_runs_no_word_script(double: ProgramDouble) -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage(), deny_ops=("exec",))
    await fs.add_mount(InMemoryStorage(name="m"), "/m", authority=SYSTEM)
    await _script(fs, "/m/s", PERL)
    await _script(fs, "/m/s.sh", "#!/bin/bash\nprintf ran\n")
    assert _refusal(await fs.exec("/m/s", authority=ANN)) == (126, ErrorKind.unsupported, "/bin/perl")
    assert ((await fs.exec("/m/s.sh", authority=ANN)).stdout, double.runs) == ("ran", [])


async def test_a_word_that_no_program_runs_is_a_bad_interpreter(double: ProgramDouble, storage: _Reads) -> None:
    @tool
    def deploy(target: str) -> str:
        """Deploy a target."""
        return target

    double.downloaded = frozenset(PROGRAM_WORDS.values()) - {"python"}
    fs = AsyncVirtualFileSystem(storage=storage)
    fs.add_tool(deploy)
    for name in ("python3", "utils", "grep", "sed", "deploy", "python3.13"):
        for line, shown in ((f"/usr/bin/{name}", f"/usr/bin/{name}"), (f"/usr/bin/env {name}", name)):
            await _script(fs, "/work/s", f"#!{line}\n")
            assert _bad(await fs.exec("/work/s", authority=ANN), "/work/s", shown), line
    unwritten = AsyncVirtualFileSystem(storage=InMemoryStorage(), deny_ops=("write",))
    await unwritten.add_mount(InMemoryStorage(name="m"), "/m", authority=SYSTEM)
    await _script(unwritten, "/m/s", PERL)
    assert _bad(await unwritten.exec("/m/s", authority=ANN), "/m/s", "/usr/bin/perl")
    assert double.runs == []


async def test_a_stored_file_at_the_words_entry_is_never_the_interpreter(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, storage: _Reads
) -> None:
    """Guards a file at ``/bin/perl`` whose own first line names ``perl``, which looked for itself without end."""
    await fs.ls("/bin", authority=ANN)
    assert (await fs.delete("/bin/perl", authority=SYSTEM)).success
    for path in ("/bin/perl", "/work/s"):
        await _script(fs, path, PERL)
    storage.reads.clear()
    for path in ("/work/s", "/bin/perl"):
        ran = await asyncio.wait_for(fs.exec(path, authority=ANN), 20)
        assert _bad(ran, path, "/usr/bin/perl")
    assert (len(storage.reads), double.runs) == (2, [])


async def test_a_misuse_runs_nothing(fs: AsyncVirtualFileSystem, double: ProgramDouble) -> None:
    """The word is looked for first, so a word that is not served answers as it does alone."""
    for line, detail in (
        ("/usr/bin/env -S awk -f", "write #!/usr/bin/awk <option>"),
        ("/usr/bin/awk -f\r", "carriage return; save the script with Unix line ends"),
        (f"/usr/bin/perl {'x' * 253}", "bad interpreter: the #! line is longer than 253 bytes"),
        ("/usr/bin/env -S grep -f", f"grep: {NAMES_NOTHING}"),
    ):
        await _script(fs, "/work/s", f"#!{line}\n")
        ran = await fs.exec("/work/s", authority=ANN)
        assert _refusal(ran) == (126, ErrorKind.wrong_kind, "/work/s")
        assert ran.errors[0].message.endswith(detail)
    assert double.runs == []


async def test_policies_are_asked_of_the_script_its_text_and_the_word(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    await fs.add_mount(InMemoryStorage(name="m"), "/m", authority=SYSTEM)
    await _script(fs, "/m/s", "#!/usr/bin/perl -w\n")
    asked: list[tuple[str, ...]] = []

    @policy
    async def no_perl_for_carol(step: ExecStep | ReadStep) -> Decision:
        if isinstance(step, ReadStep):
            asked.append((step.verb,))
            return Decision.allow()
        asked.append((step.verb, str(step.path), *step.args))
        denied = str(step.path) == "/bin/perl" and step.authority == CAROL
        return Decision.deny("no perl") if denied else Decision.allow()

    fs.add_policy(no_perl_for_carol)
    assert (await fs.exec("/m/s", ["x"], authority=ANN)).exit_code == 0
    assert asked == [("exec", "/m/s", "x"), ("read",), ("exec", "/bin/perl", "-w", "/m/s", "x")]
    rows = await _calls(fs)
    (ran,) = [row for row in rows if row["verb"] == "exec"]
    assert [(row["verb"], row["path"]) for row in rows if row["parent_call_id"] == ran["call_id"]] == [("read", "/m/s")]
    denied = await fs.exec("/m/s", ["x"], authority=CAROL)
    assert _refusal(denied)[:2] == (126, ErrorKind.policy_denied)
    assert (await fs.cli("/m/s; echo $?", authority=CAROL)).stdout == "126\n"
    assert len(double.runs) == 1


# ---------------------------------------------------------------------------
# What a run takes
# ---------------------------------------------------------------------------


async def test_a_word_script_counts_one_level_of_depth(fs: AsyncVirtualFileSystem, double: ProgramDouble) -> None:
    await _script(fs, "/work/s", PERL)
    depths: list[int] = []

    async def counts(run: Handed) -> Completed:
        depths.append(current_exec_depth())
        return completed()

    double.act = counts
    await fs.exec("/work/s", authority=ANN)
    with contextlib.ExitStack() as stack:
        for _ in range(fs.hop_budget() - 1):
            stack.enter_context(exec_depth())
        assert (await fs.exec("/work/s", authority=ANN)).exit_code == 0
    assert depths == [1, fs.hop_budget()]


async def test_a_word_script_takes_a_run_place_and_no_turn_of_the_shell(double: ProgramDouble) -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1})
    await _script(fs, "/work/s", PERL)
    held: list[tuple[int, bool]] = []

    async def counts(run: Handed) -> Completed:
        held.append((fs._lines.run_places.held_count, fs._lines.turns.locked()))
        return completed()

    double.act = counts
    assert (await fs.exec("/work/s", authority=ANN)).exit_code == 0
    assert (held, fs._lines.run_places.held_count) == ([(1, False)], 0)


async def test_a_word_script_through_a_session_passes_the_guard(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _script(fs, "/work/s", PERL)
    guarded: list[str] = []
    plain = SessionGuard.read

    async def seen(self: SessionGuard, path: Any = None, *args: Any, **asked: Any) -> Any:
        guarded.append(str(path))
        return await plain(self, path, *args, **asked)

    monkeypatch.setattr(SessionGuard, "read", seen)
    double.act = answering(completed(stdout=b"line\n" * 20_000))
    session = await fs.session("s1", principal="ann")
    ran = await session.exec("/work/s")
    await session.cli("/work/s")
    assert guarded == ["/work/s"] * 2
    assert [type(run.files._router) for run in double.runs] == [SessionGuard] * 2
    (saved,) = ran.saved
    assert isinstance(saved, SavedStream) and len(ran.stdout) < 100_000
    kept = (await session.read(path=saved.path)).one()
    assert kept.content == "line\n" * 20_000


async def test_the_shells_scripts_ask_nothing_new(fs: AsyncVirtualFileSystem, double: ProgramDouble) -> None:
    """Guards a script of the shell that pays for the words: the same two steps, and no program."""
    await _script(fs, "/work/s", "#!/bin/bash\nprintf ran\n")
    asked: list[str] = []

    @policy
    async def seen(step: Step) -> Decision:
        asked.append(step.verb)
        return Decision.allow()

    fs.add_policy(seen)
    assert (await fs.exec("/work/s", authority=ANN)).stdout == "ran"
    assert (await fs.cli("bash /work/s", authority=ANN)).stdout == "ran"
    assert asked.count("exec") == 1 and double.runs == []
