"""Real programs that call a verb through the door, each run by ``exec`` or in a line as its caller."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Final

import pytest

from tests.support.caller_files import ANN, CAROL, SYSTEM, body_of, granted, put
from vfs import AsyncVirtualFileSystem, Decision, ExecStep, Step, policy
from vfs.programs.door import DOOR_ASK
from vfs.result_errors import ErrorKind
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.results import Run

FILES: Final = {
    "/work/plan.md": "the quarterly budget plan\n",
    "/work/notes.md": "notes on the budget\n",
    "/private/secret.md": "the quarterly budget, in secret\n",
}
"""What stands before each run: ``ann`` holds ``read_write`` at ``/work`` and ``read`` at ``/bin``."""

PYTHON: Final = """
from host import ToolError, tools
for row in tools.search("quarterly budget", ext=["md"])["rows"]:
    print(row["path"])
plan = tools.read(path="plan.md")["rows"][0]
print(tools.write(path="plan.md", content=plan["content"] + "done\\n", if_vid=plan["vid"])["success"])
print(tools.write(path="plan.md", content="late", if_vid=plan["vid"])["errors"][0]["kind"])
print(tools.read(path="/private/secret.md")["errors"][0]["kind"])
try:
    tools.search("a", authority="bob")
except ToolError as refused:
    print(type(refused).__name__)
print(len(tools.read(path="cyrillic")["rows"][0]["content"]))
"""

NODE: Final = """
const { tools, ToolError } = require("wasiverse:host");
console.log(tools.search({ query: "quarterly", ext: ["md"] }).rows.map((row) => row.path).join(" "));
console.log(tools.read({ path: "/private/secret.md" }).errors[0].kind);
try { tools.search({ query: "a", authority: "bob" }) } catch (error) {
  console.log(error instanceof ToolError, error.kind);
}
"""

PERL: Final = """
use Host::Tools;
print join(" ", map { $_->{path} } @{ Host::Tools->search(query => "quarterly", ext => ["md"])->{rows} }), "\\n";
print Host::Tools->read(path => "/private/secret.md")->{errors}[0]{kind}, "\\n";
eval { Host::Tools->search(query => "a", authority => "bob") }; print $@->kind, "\\n";
"""

OPEN: Final = {DOOR_ASK: "1"}


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    for path, body in FILES.items():
        await put(kernel, path, body)
    await granted(kernel, work="read_write", bin="read")
    yield kernel
    await kernel.close()


def _counted(fs: AsyncVirtualFileSystem) -> list[str]:
    """Every verb asked for from now on but an ``exec``, in order."""
    asked: list[str] = []

    @policy
    async def seen(step: Step) -> Decision:
        if step.verb != "exec":
            asked.append(step.verb)
        return Decision.allow()

    fs.add_policy(seen)
    return asked


async def _run(fs: AsyncVirtualFileSystem, word: str, code: str, **asked: Any) -> Run:
    asked.setdefault("env", OPEN)
    return await fs.exec(f"/bin/{word}", ["-e", code], cwd="/work", authority=ANN, **asked)


# ---------------------------------------------------------------------------
# The three programs
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.programs("python")
async def test_python_reads_searches_and_writes_through_the_door(python_image: str) -> None:
    fs = AsyncVirtualFileSystem(python_image=python_image)
    beside = {"find.py": PYTHON, "host.py": "raise SystemExit('the stored one')", "cyrillic": "ж" * (2 << 20)}
    for path, body in {**FILES, **{f"/work/{name}": body for name, body in beside.items()}}.items():
        await put(fs, path, body)
    await granted(fs, work="read_write", bin="read")
    ran = await fs.cli(f"cd /work; {DOOR_ASK}=1 python3 find.py", authority=ANN)
    assert ran.stderr == ""
    first, second, *rest = ran.stdout.splitlines()
    assert {first, second} == {"/work/plan.md", "/work/notes.md"}
    assert rest == ["True", "vfs.conflict", "vfs.not_found", "ToolArgumentError", str(2 << 20)]
    assert await body_of(fs, "/work/plan.md") == "the quarterly budget plan\ndone\n"
    shut = await fs.exec("/bin/python3", ["find.py"], cwd="/work", authority=ANN)
    assert (shut.exit_code, "ImportError: this run has no tools" in shut.stderr) == (1, True), shut
    assert await body_of(fs, "/work/plan.md") == "the quarterly budget plan\ndone\n"
    await fs.close()


@pytest.mark.programs("js")
async def test_node_calls_the_door(fs: AsyncVirtualFileSystem) -> None:
    asked = _counted(fs)
    ran = await _run(fs, "node", NODE)
    assert ran.stdout == "/work/plan.md\nvfs.not_found\ntrue invalid_arguments\n", ran
    assert [verb for verb in asked if verb in ("search", "read")] == ["search", "read"]
    assert (await _run(fs, "bun", "print = console.log; " + NODE)).stdout == ran.stdout
    assert (await _run(fs, "node", NODE, env={DOOR_ASK: "yes"})).exit_code == 1


@pytest.mark.programs("perl")
async def test_perl_calls_the_door(fs: AsyncVirtualFileSystem) -> None:
    asked = _counted(fs)
    ran = await _run(fs, "perl", PERL)
    assert ran.stdout == "/work/plan.md\nvfs.not_found\ninvalid_arguments\n", ran
    assert [verb for verb in asked if verb in ("search", "read")] == ["search", "read"]
    assert [(str(fact.path), fact.kind) for fact in ran.errors] == [("/private", ErrorKind.not_found)]


@pytest.mark.programs("perl")
async def test_a_script_run_by_its_first_line_has_the_door(fs: AsyncVirtualFileSystem) -> None:
    await fs.write(path="/work/s.pl", content=f"#!/usr/bin/perl\n{PERL}", executable=True, authority=ANN)
    assert (await fs.cli(f"cd /work; {DOOR_ASK}=1 ./s.pl", authority=ANN)).stdout == (
        "/work/plan.md\nvfs.not_found\ninvalid_arguments\n"
    )


@pytest.mark.programs("perl")
async def test_two_callers_at_once_each_reach_their_own_files(fs: AsyncVirtualFileSystem) -> None:
    code = (
        'use Host::Tools; print map { "$_->{path} " } @{ Host::Tools->glob(pattern => "*.md", paths => ["/"])->{rows} }'
    )
    for path in ("/private", "/bin"):
        assert (await fs.grant(path, "carol", "read", authority=SYSTEM)).success
    ann, carol = await asyncio.gather(_run(fs, "perl", code), fs.cli(f"{DOOR_ASK}=1 perl -e '{code}'", authority=CAROL))
    assert ann.stdout == "/work/notes.md /work/plan.md "
    assert carol.stdout == "/private/secret.md "


@pytest.mark.programs("jq")
async def test_a_program_without_the_door_runs_with_the_ask(fs: AsyncVirtualFileSystem) -> None:
    ran = await fs.exec("/bin/jq", ["-n", "1+1"], env=OPEN, authority=ANN)
    assert (ran.exit_code, ran.stdout, ran.errors) == (0, "2\n", [])


# ---------------------------------------------------------------------------
# The budgets of the run, and a stop
# ---------------------------------------------------------------------------

LOOP: Final = 'use Host::Tools; $| = 1; for (1 .. 50) { Host::Tools->stat(path => "plan.md"); print "$_ " }'


@pytest.mark.programs("perl")
async def test_the_call_past_verb_calls_ends_the_run() -> None:
    """The program's own file calls are among the five, and it sends a ``list`` first, which wasiverse counts."""
    fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 5})
    await put(fs, "/work/plan.md")
    asked = _counted(fs)
    ran = await _run(fs, "perl", LOOP)
    assert (ran.exit_code, len(asked)) == (137, 5), ran
    assert ran.errors[0].data == {"budget": "verb_calls", "limit": 5}
    assert "stat" in asked and "50" not in ran.stdout
    await fs.close()


class LateStorage(InMemoryStorage):
    """A storage whose ``write``, once armed, lands when the test lets it, even where its caller was cancelled."""

    def __init__(self) -> None:
        super().__init__()
        self.armed = False
        self.begun, self.cancelled, self.held = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def write(self, *args: Any, **kwargs: Any) -> Any:
        if not self.armed:
            return await super().write(*args, **kwargs)
        self.begun.set()
        landing = asyncio.create_task(self._lands(super().write(*args, **kwargs)))
        while not landing.done():
            try:
                await asyncio.wait({landing})
            except asyncio.CancelledError:
                self.cancelled.set()
        landing.result()
        raise asyncio.CancelledError

    async def _lands(self, write: Any) -> Any:
        await self.held.wait()
        return await write


async def _in_flight(deadline_ms: int) -> tuple[AsyncVirtualFileSystem, LateStorage, asyncio.Task[Run]]:
    """A run under *deadline_ms* that has got as far as the first of its two door writes, or has ended sooner."""
    storage = LateStorage()
    fs = AsyncVirtualFileSystem(storage=storage, shell_budgets={"deadline_ms": deadline_ms})
    await put(fs, "/work/plan.md")
    storage.armed = True
    code = """use Host::Tools; for my $name ("new", "two") {
        eval { Host::Tools->write(path => $name, content => "x") } }"""
    running = asyncio.create_task(_run(fs, "perl", code))
    begun = asyncio.create_task(storage.begun.wait())
    await asyncio.wait({running, begun}, return_when=asyncio.FIRST_COMPLETED)
    begun.cancel()
    return fs, storage, running


@pytest.mark.programs("perl")
@pytest.mark.parametrize("by", ["a cancel", "the deadline"])
async def test_a_stopped_run_answers_after_its_door_write(by: str) -> None:
    """Guards a change that lands after its ``exec`` has answered.

    The deadline is made longer until the program has got as far as its first write, so no machine is too slow.
    """
    for deadline_ms in (600_000,) if by == "a cancel" else (2_000, 10_000, 50_000):
        fs, storage, running = await _in_flight(deadline_ms)
        if not running.done():
            break
        await fs.close()
    if by == "a cancel":
        running.cancel()
    await storage.cancelled.wait()
    for _ in range(20):
        await asyncio.sleep(0.005)
    assert (running.done(), await body_of(fs, "/work/new")) == (False, None)
    storage.held.set()
    if by == "a cancel":
        with pytest.raises(asyncio.CancelledError):
            await running
    else:
        assert (await running).exit_code == 124
    assert (await body_of(fs, "/work/new"), await body_of(fs, "/work/two")) == ("x", None)
    await fs.close()


@pytest.mark.programs("perl")
async def test_a_body_too_large_as_json_is_told_to_the_program(fs: AsyncVirtualFileSystem) -> None:
    """Each such character is six of JSON. Text in letters of two bytes always fits, which the test of Python holds."""
    await put(fs, "/work/one", "\x01" * (4 << 20))
    await put(fs, "/work/two", "é")
    code = """use Host::Tools; for my $name ("one", "two") {
        my $read = eval { Host::Tools->read(path => $name) };
        print $read ? length($read->{rows}[0]{content}) : $@->kind, "\\n" }"""
    assert (await _run(fs, "perl", code)).stdout == "too_large\n1\n"


# ---------------------------------------------------------------------------
# What the caller is shown, and a policy that keeps the door shut
# ---------------------------------------------------------------------------


@pytest.mark.programs("perl")
async def test_a_run_shows_what_the_door_refused_and_what_failed(
    fs: AsyncVirtualFileSystem, caplog: pytest.LogCaptureFixture
) -> None:
    real = fs.stat

    async def broken(path: Any = None, *args: Any, **kwargs: Any) -> Any:
        if str(path).startswith("/work/broken"):
            raise RuntimeError("a secret")
        return await real(path, *args, **kwargs)

    kernel: Any = fs
    kernel.stat = broken
    code = """use Host::Tools;
        Host::Tools->write(path => "/bin/x", content => "x");
        for (1, 2) { eval { Host::Tools->stat(path => "broken") }; print $@->message, "\\n" }
        -e "/work/broken"; print "went on\\n" """
    with caplog.at_level(logging.ERROR, "vfs.programs"):
        ran = await _run(fs, "perl", code)
    assert ran.stdout == "stat failed (internal error)\n" * 2 + "went on\n", ran
    assert [(str(fact.path), fact.kind) for fact in ran.errors] == [
        ("/bin/x", ErrorKind.permission_denied),
        ("/bin/perl", ErrorKind.internal),
    ]
    assert "secret" not in str(ran)
    (told,) = caplog.messages
    assert told.startswith("perl: the file call ") and "and 2 more: " in told and "a secret" in told


@pytest.mark.programs("perl")
async def test_a_policy_can_refuse_the_ask(fs: AsyncVirtualFileSystem) -> None:
    @policy
    async def shut(step: ExecStep) -> Decision:
        asks = (step.env or {}).get(DOOR_ASK) == "1"
        return Decision.deny("the door is shut") if asks else Decision.allow()

    fs.add_policy(shut)
    await fs.write(
        path="/work/s.sh", content=f"export {DOOR_ASK}=1\nperl -e 'print 1'\n", executable=True, authority=ANN
    )
    assert (await _run(fs, "perl", "print 1", env={})).stdout == "1"
    refused = await _run(fs, "perl", "print 1")
    assert (refused.exit_code, refused.stdout, refused.errors[0].kind) == (126, "", ErrorKind.policy_denied)
    for line in (f"{DOOR_ASK}=1 perl -e 'print 1'", f"export {DOOR_ASK}=1; perl -e 'print 1'", "/work/s.sh"):
        ran = await fs.cli(line, authority=ANN)
        assert (ran.exit_code, ran.stdout) == (126, ""), line
