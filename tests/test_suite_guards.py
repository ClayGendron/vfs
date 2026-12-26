"""The suite's own guards: a failed shared assertion shows both sides, a leak fails, and a hang ends.

A pin or a contract that asserts in a helper module prints a bare
``AssertionError`` unless pytest rewrote that module, and a pin that
failed once in CI printed neither list. A connection or a thread a test
leaves behind is reported by the collector in whatever test runs next,
or only in the summary, unless the suite makes it an error. A test that
hangs under parallel workers is ended alone, and every thread's stack
is left in a file, because pytest-xdist drops a worker's stderr. A
thread a failed test leaves on a gate is freed, and every budget a test
does not name is unbounded. A test that runs a program is deselected only
where the program's files are absent, and never where the run says that
every program must be there. What collection made is set aside from the
garbage collector, and what a test makes never is.
"""

from __future__ import annotations

import ast
import gc
import importlib
import inspect
import math
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from typing import Final, cast

import pytest
import yaml

from tests.conftest import (
    ENGINE_URLS,
    FULL_PASS_EVERY,
    HANG_DIR_VAR,
    HANG_GRACE_VAR,
    HELPER_PACKAGES,
    PROGRAM_NAMES,
    PROGRAMS_REQUIRED_VAR,
    UNBOUNDED_ARGUMENTS,
    _engine_leg_without_url,
    hang_grace,
)
from tests.support.programs import binary_in
from vfs import Authority
from vfs import base as base_module
from vfs import fanout as fanout_module
from vfs import listing as listing_module
from vfs.base import AsyncVirtualFileSystem
from vfs.rendering import RenderLimits
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.sync import VirtualFileSystem

MADE_AS_THIS_FILE_IS_COLLECTED: Final = ["a list the collector tracks"]
TESTS: Final = Path(__file__).parent
REPO: Final = TESTS.parent
LEAKS_ARE_ERRORS: Final = (
    "error::ResourceWarning",
    "error::pytest.PytestUnraisableExceptionWarning",
    "error::pytest.PytestUnhandledThreadExceptionWarning",
)
HANGING: Final = """
import asyncio
import threading

import pytest


@pytest.fixture
def teardown_that_waits_forever():
    yield
    threading.Event().wait()


def test_a_loop_that_waits_forever():
    asyncio.run(asyncio.Event().wait())


async def test_an_async_test_that_waits_forever():
    await asyncio.Event().wait()


def test_a_thread_that_waits_forever():
    threading.Event().wait()


def test_a_failure_whose_teardown_waits_forever(teardown_that_waits_forever):
    assert False


def test_the_worker_runs_on():
    pass
"""
SWALLOWING: Final = """
import threading


def test_a_test_that_swallows_its_deadline():
    while True:
        try:
            threading.Event().wait()
        except BaseException:
            pass


def test_the_run_goes_on():
    pass
"""
LEAKS_IN_CYCLES: Final = """
import asyncio
import gc
import socket


class Holder:
    pass


def test_a_socket_left_open_in_a_cycle():
    holder = Holder()
    holder.itself, holder.held = holder, socket.socket()
    del holder
    gc.collect()


async def test_a_task_whose_failure_nobody_read():
    said = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(lambda _loop, context: said.append(context["message"]))
    holder = Holder()
    holder.itself, holder.held = holder, loop.create_future()
    holder.held.set_exception(ValueError("unread"))
    del holder
    gc.collect()
    assert said == []


def test_nothing_left():
    gc.collect()
"""
IMPLICIT_LOOP: Final = """
import asyncio
import gc


async def test_an_async_test_first():
    pass


def test_then_no_loop_is_left_open_but_the_one_in_use():
    in_use = asyncio.get_event_loop()
    stray = [o for o in gc.get_objects() if isinstance(o, asyncio.BaseEventLoop) and not o.is_closed()]
    assert stray == [in_use]
"""
STOPPED_MID_WORK: Final = """
import asyncio
import threading

import aiosqlite

LONG_COUNT = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c LIMIT 3000000) SELECT count(*) FROM c"


async def test_a_connection_stopped_with_its_thread_still_busy():
    connection = await aiosqlite.connect(":memory:")
    asyncio.ensure_future(connection.execute(LONG_COUNT))
    await asyncio.sleep(0)
    connection.stop()


def test_the_next_test_inherits_nothing():
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and not thread.daemon:
            thread.join()
"""
READS_THEN_WRITES: Final = """
from sqlalchemy import text

from tests.support.database_helpers import _fresh_url, begin_as_writer
from vfs.storage.backends.database import DatabaseStorage

READ = text("SELECT grant_revision FROM vfs_meta")
WRITE = text("UPDATE vfs_meta SET grant_revision = grant_revision")


async def test_a_plain_session_that_reads_then_writes(tmp_path):
    storage = DatabaseStorage(url=_fresh_url(tmp_path))
    assert (await storage.first_touch()).success
    async with storage._host.session_factory() as session:
        await session.execute(READ)
        await session.execute(WRITE)
        await session.commit()


async def test_a_writer_session_that_reads_then_writes(tmp_path):
    storage = DatabaseStorage(url=_fresh_url(tmp_path))
    assert (await storage.first_touch()).success
    async with storage._host.session_factory() as session:
        await begin_as_writer(session)
        await session.execute(READ)
        await session.execute(WRITE)
        await session.commit()


async def test_a_plain_session_whose_first_statement_writes(tmp_path):
    storage = DatabaseStorage(url=_fresh_url(tmp_path))
    assert (await storage.first_touch()).success
    async with storage._host.session_factory() as session:
        await session.execute(WRITE)
        await session.execute(READ)
        await session.execute(WRITE)
        await session.commit()
"""
GATED: Final = """
from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture
def pool():
    with ThreadPoolExecutor(max_workers=1) as executor:
        yield executor


def test_a_failure_while_a_thread_waits_on_its_gate(pool, thread_gate):
    gate = thread_gate()
    pool.submit(gate.wait)
    assert False
"""
RUNS_PROGRAMS: Final = """
import pytest


@pytest.mark.programs("jq")
def test_a_program_that_is_there():
    pass


@pytest.mark.programs("jq", "awk")
def test_two_programs_and_one_is_absent():
    pass


def test_no_program():
    pass
"""
MISNAMES_PROGRAMS: Final = """
import pytest


@pytest.mark.programs("jq", "python3")
def test_an_alias():
    pass


@pytest.mark.postgres
@pytest.mark.programs("jq")
def test_an_engine_and_a_program():
    pass


@pytest.mark.programs(["jq", "awk"])
def test_a_list():
    pass


@pytest.mark.programs()
def test_no_name():
    pass


@pytest.mark.programs(names="jq")
def test_a_keyword():
    pass


def test_no_program():
    pass
"""
UV_STAND_IN: Final = """#!/bin/sh
if [ "$1" = build ]; then
    mkdir -p "$4" && cp vfs_py.whl "$4"
else
    shift 3
    exec {python} "$@"
fi
"""
"""A ``uv`` for ``uv build --wheel -o <folder>`` and for ``uv run --no-project python ...``."""
FILL_STEP: Final = ("wasiverse", "download", "--all")
"""The command that puts every program and its compiled form on the machine a run tests on."""
CHILD_INI: Final = """[pytest]
asyncio_mode = auto
timeout = {deadline}
timeout_method = signal
filterwarnings =
    error::ResourceWarning
    error::pytest.PytestUnraisableExceptionWarning
    error::pytest.PytestUnhandledThreadExceptionWarning
"""
HANG_DEADLINE_SECONDS: Final = 2
"""The deadline of a child test that hangs on purpose."""
QUIET_DEADLINE_SECONDS: Final = 120
"""The deadline of a child test that hangs on nothing: a liveness bound past any machine's load."""
QUIET_GRACE_SECONDS: Final = 60
"""From deadline to backstop where the backstop must not fire: four such hung tests still end inside the run's own."""
SWALLOW_GRACE_SECONDS: Final = 2
"""From deadline to backstop in the child whose backstop must fire; with the deadline, four seconds."""
RUN_BACKSTOP_SECONDS: Final = 300
"""Ends the child run should the guard under test fail to: a liveness bound, never a measure."""


def test_every_helper_module_that_asserts_is_rewritten() -> None:
    asserting = [name for name in _helper_modules() if _asserts(name)]
    assert asserting, "the walk found no helper module, so it proves nothing"
    unrewritten = [name for name in asserting if "@pytest_ar" not in vars(importlib.import_module(name))]
    assert unrewritten == []


def test_a_leak_is_an_error(pytestconfig: pytest.Config) -> None:
    filters = pytestconfig.getini("filterwarnings")
    assert [rule for rule in LEAKS_ARE_ERRORS if rule not in filters] == []


@pytest.mark.slow
def test_a_hung_test_fails_alone_and_leaves_every_stack_in_a_file(tmp_path: Path) -> None:
    hangs = _run_child(tmp_path, HANGING, "-n", "1")
    assert hangs.returncode == 1, hangs.stdout
    assert _outcomes(hangs) == {"failed": 4, "passed": 1, "error": 1}, hangs.stdout
    [log] = sorted((tmp_path / "hangs").iterdir())
    dumped = log.read_text(encoding="utf-8")
    for test, frame in (
        ("test_a_loop_that_waits_forever", "test_a_loop_that_waits_forever"),
        ("test_a_thread_that_waits_forever", "test_a_thread_that_waits_forever"),
        ("test_an_async_test_that_waits_forever", "test_an_async_test_that_waits_forever"),
        ("test_a_failure_whose_teardown_waits_forever", "teardown_that_waits_forever"),
    ):
        assert f"test_hanging.py::{test}" in dumped, dumped
        assert f" in {frame}" in dumped, dumped
    assert "test_the_worker_runs_on" not in dumped, dumped


@pytest.mark.slow
def test_a_test_that_swallows_its_deadline_is_ended_with_its_worker(tmp_path: Path) -> None:
    ended = _run_child(tmp_path, SWALLOWING, "-n", "1", grace=SWALLOW_GRACE_SECONDS)
    assert ended.returncode == 1, ended.stdout
    assert "crashed while running 'test_hanging.py::test_a_test_that_swallows_its_deadline'" in ended.stdout, (
        ended.stdout
    )
    assert _outcomes(ended) == {"failed": 1, "passed": 1}, ended.stdout
    dumped = "".join(log.read_text(encoding="utf-8") for log in sorted((tmp_path / "hangs").iterdir()))
    assert "Timeout (0:00:04)!" in dumped, dumped
    assert " in test_a_test_that_swallows_its_deadline" in dumped, dumped


def test_the_backstop_follows_the_deadline_by_half_of_it_unless_the_run_names_a_grace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(HANG_GRACE_VAR, raising=False)
    assert hang_grace(600) == 300
    monkeypatch.setenv(HANG_GRACE_VAR, "7")
    assert hang_grace(600) == 7
    monkeypatch.setenv(HANG_GRACE_VAR, "")
    assert hang_grace(600) == 300


@pytest.mark.parametrize("named", ["0", "-1", "inf", "nan", "soon"])
def test_a_grace_that_is_not_a_number_of_seconds_above_zero_is_a_usage_error(
    monkeypatch: pytest.MonkeyPatch, named: str
) -> None:
    monkeypatch.setenv(HANG_GRACE_VAR, named)
    with pytest.raises(pytest.UsageError, match=HANG_GRACE_VAR):
        hang_grace(600)


@pytest.mark.slow
def test_a_run_with_no_hang_leaves_no_file(tmp_path: Path) -> None:
    ran = _run_child(tmp_path, HANGING, "-n", "1", "-k", "runs_on")
    assert ran.returncode == 0, ran.stdout
    assert not (tmp_path / "hangs").exists() or list((tmp_path / "hangs").iterdir()) == []


@pytest.mark.slow
def test_no_test_leaves_a_loop_that_pytest_asyncio_made_unasked(tmp_path: Path) -> None:
    ran = _run_child(tmp_path, IMPLICIT_LOOP, "-n", "0", deadline=QUIET_DEADLINE_SECONDS)
    assert ran.returncode == 0, ran.stdout


@pytest.mark.slow
def test_a_driver_thread_stopped_unawaited_ends_on_its_tests_loop(tmp_path: Path) -> None:
    ran = _run_child(tmp_path, STOPPED_MID_WORK, "-n", "0", deadline=QUIET_DEADLINE_SECONDS)
    assert ran.returncode == 0, ran.stdout


@pytest.mark.slow
def test_a_plain_transaction_that_reads_then_writes_fails_its_test(tmp_path: Path) -> None:
    ran = _run_child(tmp_path, READS_THEN_WRITES, "-n", "0", deadline=QUIET_DEADLINE_SECONDS)
    assert ran.returncode == 1, ran.stdout
    assert _outcomes(ran) == {"passed": 3, "error": 1}, ran.stdout
    assert "ERROR at teardown of test_a_plain_session_that_reads_then_writes" in ran.stdout, ran.stdout
    assert "a plain SQLite transaction read and then wrote" in ran.stdout, ran.stdout
    assert "'UPDATE vfs_meta SET grant_revision = grant_revision'" in ran.stdout, ran.stdout
    assert "test_hanging.py:16 in test_a_plain_session_that_reads_then_writes" in ran.stdout, ran.stdout


@pytest.mark.slow
def test_a_test_that_fails_before_it_opens_a_gate_frees_the_thread_waiting_there(tmp_path: Path) -> None:
    ran = _run_child(tmp_path, GATED, "-n", "0", deadline=QUIET_DEADLINE_SECONDS)
    assert ran.returncode == 1, ran.stdout
    assert _outcomes(ran) == {"failed": 1}, ran.stdout


def test_the_collector_visits_what_a_test_makes_and_not_what_collection_made() -> None:
    """Guards the million objects of a collected suite visited again by every full pass of the run."""
    made_here = ["a list the collector tracks"]
    visited = {id(tracked) for tracked in gc.get_objects()}
    assert id(MADE_AS_THIS_FILE_IS_COLLECTED) not in visited
    assert id(made_here) in visited
    # An interpreter whose collector makes no full pass of its own answers zero, whatever it was told.
    assert gc.get_threshold()[2] in (FULL_PASS_EVERY, 0)


@pytest.mark.slow
def test_a_leak_held_in_a_cycle_still_fails_the_test_that_leaked_it(tmp_path: Path) -> None:
    """Guards the collector turned off, or a leak set aside with what collection made and so never reported."""
    ran = _run_child(tmp_path, LEAKS_IN_CYCLES, "-n", "0", deadline=QUIET_DEADLINE_SECONDS)
    assert ran.returncode == 1, ran.stdout
    assert _outcomes(ran) == {"failed": 2, "passed": 1}, ran.stdout
    assert "ResourceWarning: unclosed <socket.socket" in ran.stdout, ran.stdout
    assert "Future exception was never retrieved" in ran.stdout, ran.stdout


@pytest.fixture(scope="module")
def module_budgets() -> tuple[AsyncVirtualFileSystem, InMemoryStorage]:
    """A router and a storage built before any function-scoped fixture of a test runs."""
    return AsyncVirtualFileSystem(), InMemoryStorage()


def test_every_budget_a_test_does_not_name_is_unbounded(
    module_budgets: tuple[AsyncVirtualFileSystem, InMemoryStorage],
) -> None:
    router, storage = module_budgets
    assert router._close_timeout == math.inf
    walls = (storage._grep_wall_seconds, storage._search_wall_seconds, storage._glob_wall_seconds)
    assert walls == (math.inf,) * 3 and storage._embed_timeout == math.inf
    for kind in (
        DatabaseStorage,
        SQLiteStorage,
        PostgresStorage,
        InMemoryStorage,
        AsyncVirtualFileSystem,
        VirtualFileSystem,
    ):
        defaults = inspect.unwrap(vars(kind)["__init__"]).__kwdefaults__
        assert {name: defaults[name] for name in UNBOUNDED_ARGUMENTS & defaults.keys()} == dict.fromkeys(
            UNBOUNDED_ARGUMENTS & defaults.keys(), math.inf
        )
    assert [module.WALL_TIME_BUDGET for module in (base_module, fanout_module, listing_module)] == [math.inf] * 3
    assert RenderLimits().seconds == math.inf


def test_every_engine_marker_is_registered() -> None:
    """Guards an engine leg whose marker the collection hook keys on but pytest was never told of."""
    markers = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    registered = {line.split(":", 1)[0].split("(", 1)[0] for line in markers["markers"]}
    assert set(ENGINE_URLS) <= registered


# ---------------------------------------------------------------------------
# The programs a test runs
# ---------------------------------------------------------------------------


def test_the_programs_marker_is_registered(pytestconfig: pytest.Config) -> None:
    registered = {line.split(":", 1)[0].split("(", 1)[0] for line in pytestconfig.getini("markers")}
    assert "programs" in registered
    assert len(PROGRAM_NAMES) == 9


@pytest.mark.slow
def test_a_test_whose_program_is_absent_is_deselected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(PROGRAMS_REQUIRED_VAR, raising=False)
    monkeypatch.setenv("WASIVERSE_STORE", str(_a_store_with_jq_alone(tmp_path / "store")))
    ran = _run_child(tmp_path, RUNS_PROGRAMS, "-n", "0", "-rA", deadline=QUIET_DEADLINE_SECONDS)
    assert ran.returncode == 0, ran.stdout
    assert _outcomes(ran) == {"passed": 2, "deselected": 1}, ran.stdout
    assert "::test_a_program_that_is_there" in ran.stdout, ran.stdout
    assert "test_two_programs_and_one_is_absent" not in ran.stdout, ran.stdout


@pytest.mark.slow
def test_a_marker_that_cannot_be_met_fails_its_test_with_the_reason_from_a_worker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Guards a misspelt program, and a program beside an engine, each of which would run on no machine at all.

    The store is empty and no engine's URL is set, so a test either rule deselected would not be counted.
    """
    monkeypatch.delenv(PROGRAMS_REQUIRED_VAR, raising=False)
    monkeypatch.setenv("WASIVERSE_STORE", str(tmp_path / "store"))
    for variables in ENGINE_URLS.values():
        for variable in variables:
            monkeypatch.delenv(variable, raising=False)
    ran = _run_child(tmp_path, MISNAMES_PROGRAMS, "-n", "2", deadline=QUIET_DEADLINE_SECONDS)
    assert ran.returncode == 1, ran.stdout
    assert _outcomes(ran) == {"passed": 1, "error": 5}, ran.stdout
    nine = "awk, jq, js, perl, python, rg, sed, sqlite3, utils"
    assert f"the programs marker names 'python3', and a program is one of {nine}" in ran.stdout, ran.stdout
    assert """the programs marker names "['jq', 'awk']", and a program is one of""" in ran.stdout, ran.stdout
    assert ran.stdout.count("the programs marker names 'no name', and a program is one of") >= 2, ran.stdout
    assert "a test marked postgres and programs runs nowhere" in ran.stdout, ran.stdout


@pytest.mark.slow
def test_an_absent_program_ends_a_run_that_requires_every_program_before_a_worker_starts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Guards a broken fill step that deselects every program's test and leaves the run green."""
    monkeypatch.setenv(PROGRAMS_REQUIRED_VAR, "1")
    monkeypatch.setenv("WASIVERSE_STORE", str(_a_store_with_jq_alone(tmp_path / "store")))
    ran = _run_child(tmp_path, RUNS_PROGRAMS, "-n", "2", deadline=QUIET_DEADLINE_SECONDS)
    assert ran.returncode == pytest.ExitCode.USAGE_ERROR, ran.stdout
    absent = "awk js perl python rg sed sqlite3 utils"
    assert f"run 'wasiverse download {absent}'" in ran.stderr, ran.stderr


async def test_a_test_with_no_marker_sees_no_program() -> None:
    """Guards ``/bin`` that holds what this machine has downloaded, in a test that states what it holds."""
    fs = AsyncVirtualFileSystem()
    assert len((await fs.ls("/bin", authority=Authority.system())).rows) == 112
    assert fs._downloaded_programs == frozenset()


@pytest.mark.programs("jq")
async def test_a_marked_test_sees_the_programs_it_names_alone() -> None:
    fs = AsyncVirtualFileSystem()
    assert len((await fs.ls("/bin", authority=Authority.system())).rows) == 114
    assert fs._downloaded_programs == frozenset({"jq"})


def test_the_tests_job_fills_the_store_and_requires_every_program() -> None:
    """Guards the fill step or the variable lost from the workflow: every program's test would then be deselected."""
    workflow = yaml.safe_load((REPO / ".github/workflows/test.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["test"]["steps"]
    fills = [at for at, step in enumerate(steps) if _runs(str(step.get("run", "")), *FILL_STEP)]
    (tests,) = [at for at, step in enumerate(steps) if step.get("name") == "Tests"]
    assert "pytest" in steps[tests]["run"]
    assert len(fills) == 1 and fills[0] < tests
    assert str(steps[tests].get("env", {}).get(PROGRAMS_REQUIRED_VAR)) == "1"


def test_the_local_gate_fills_the_store_and_requires_every_program() -> None:
    """Guards the same two lost from the gate, and an export or a fill step that stands after a run of the tests."""
    lines = (REPO / "scripts/ci.sh").read_text(encoding="utf-8").splitlines()
    exports = [at for at, line in enumerate(lines) if line == f"export {PROGRAMS_REQUIRED_VAR}=1"]
    installs = [at for at, line in enumerate(lines) if line.lstrip().startswith('step "install')]
    fills = [at for at, line in enumerate(lines) if _runs(line, *FILL_STEP)]
    runs = [at for at, line in enumerate(lines) if line.lstrip().startswith('step "tests') and _runs(line, "pytest")]
    assert (len(exports), len(installs), len(fills), len(runs)) == (1, 1, 1, 2)
    assert exports[0] < installs[0] < fills[0] < min(runs)


@pytest.mark.parametrize(
    ("held", "refused"), [("vfs/jq.wasm", True), ("vfs/jq.cwasm", True), ("vfs/wasm.py", False)], ids=str
)
@pytest.mark.parametrize("gate", ["scripts/ci.sh", ".github/workflows/publish.yml"])
def test_each_wheel_gate_refuses_a_wheel_that_holds_a_programs_file(
    tmp_path: Path, gate: str, held: str, refused: bool
) -> None:
    """Runs each gate's own shell over a made wheel, so a pattern that matches nothing fails here.

    ``uv`` is a stand-in that copies the wheel where a build would leave it, and runs Python for the rest.
    """
    with zipfile.ZipFile(tmp_path / "vfs_py.whl", "w") as wheel:
        wheel.writestr(held, "")
    uv = tmp_path / "bin" / "uv"
    uv.parent.mkdir()
    uv.write_text(UV_STAND_IN.format(python=shlex.quote(sys.executable)), encoding="utf-8")
    uv.chmod(0o755)
    (tmp_path / "dist").mkdir()
    shutil.copy(tmp_path / "vfs_py.whl", tmp_path / "dist")
    environment = {**os.environ, "PATH": f"{uv.parent}{os.pathsep}{os.environ['PATH']}"}
    ran = subprocess.run(
        ["bash", "-e", "-c", _wheel_gate(gate)],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=RUN_BACKSTOP_SECONDS,
        check=False,
    )
    assert ran.returncode == int(refused), ran.stdout + ran.stderr
    assert ("holds a program's file" in ran.stdout) is refused, ran.stdout + ran.stderr


@pytest.mark.parametrize(
    ("urls", "deselected"),
    [
        ({"VFS_TEST_POSTGRES_URL": "postgresql+asyncpg://x"}, {"postgres": False, "postgres_psycopg": True}),
        ({"VFS_TEST_POSTGRES_PSYCOPG_URL": "postgresql+psycopg://x"}, {"postgres": True, "postgres_psycopg": False}),
        ({"VFS_TEST_POSTGRES_PSYCOPG_URL": ""}, {"postgres": True, "postgres_psycopg": True}),
    ],
    ids=["asyncpg-only", "psycopg-only", "psycopg-empty"],
)
def test_a_leg_is_deselected_when_only_another_legs_url_is_set(
    monkeypatch: pytest.MonkeyPatch, urls: dict[str, str], deselected: dict[str, bool]
) -> None:
    """Guards one Postgres leg that runs, or is dropped, on the other driver's URL."""
    for variable in ("VFS_TEST_POSTGRES_URL", "VFS_TEST_POSTGRES_PSYCOPG_URL"):
        monkeypatch.delenv(variable, raising=False)
    for variable, url in urls.items():
        monkeypatch.setenv(variable, url)
    found = {leg: _engine_leg_without_url(cast("pytest.Item", _Marked(leg))) for leg in deselected}
    assert found == deselected


class _Marked:
    """A collected item marked for one engine leg and nothing else."""

    def __init__(self, leg: str) -> None:
        self._marker = getattr(pytest.mark, leg).mark

    def get_closest_marker(self, name: str) -> pytest.Mark | None:
        return self._marker if name == self._marker.name else None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _helper_modules() -> list[str]:
    """Every module of the helper packages that pytest would not rewrite on its own, as a dotted name."""
    names: list[str] = []
    for package in HELPER_PACKAGES:
        for file in sorted((REPO / package.replace(".", "/")).rglob("*.py")):
            if file.name.startswith("test_") or file.name in ("__init__.py", "conftest.py"):
                continue
            names.append(".".join(file.relative_to(REPO).with_suffix("").parts))
    return names


def _asserts(name: str) -> bool:
    tree = ast.parse((REPO / f"{name.replace('.', '/')}.py").read_text(encoding="utf-8"))
    return any(isinstance(node, ast.Assert) for node in ast.walk(tree))


def _a_store_with_jq_alone(folder: Path) -> Path:
    """A program store whose one file stands where jq's binary does: enough to be present, never enough to run."""
    binary = binary_in(folder, "jq")
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"")
    return folder


def _runs(command: str, *words: str) -> bool:
    """Whether *command*, a shell line, holds *words* in a row outside its comment."""
    split = shlex.split(command.removesuffix("\\"), comments=True)
    return any(tuple(split[at : at + len(words)]) == words for at in range(len(split)))


def _wheel_gate(file: str) -> str:
    """The shell of *file* that judges a wheel: the publish step's script, or the local gate's function and its call."""
    text = (REPO / file).read_text(encoding="utf-8")
    if file.endswith(".yml"):
        (step,) = [step for step in yaml.safe_load(text)["jobs"]["publish"]["steps"] if "Wheel" in step.get("name", "")]
        return step["run"]
    body = text.partition("\ncheck_wheel_size() {\n")[2].partition("\n}\n")[0]
    budget = next(line for line in text.splitlines() if line.startswith("WHEEL_BUDGET_MB="))
    return f"{budget}\ncheck_wheel_size() {{\n{body}\n}}\ncheck_wheel_size\n"


def _run_child(
    tmp_path: Path,
    source: str,
    *arguments: str,
    deadline: int = HANG_DEADLINE_SECONDS,
    grace: int = QUIET_GRACE_SECONDS,
) -> subprocess.CompletedProcess[str]:
    """Run *source* as a test file in a child pytest under this suite's hooks, each test under *deadline*.

    A child that tests a hang takes the short deadline; one that hangs on nothing takes the run's own bound,
    so no machine is slow enough to fire it. The backstop follows the deadline by *grace*: a bound of the
    same kind, so a slow machine's failed test is never taken for a swallowed one, and short only where it
    must fire.
    """
    (tmp_path / "test_hanging.py").write_text(source, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text(CHILD_INI.format(deadline=deadline), encoding="utf-8")
    command = [sys.executable, "-m", "pytest", "-c", str(tmp_path / "pytest.ini"), "--rootdir", str(tmp_path)]
    command += ["-p", "tests.conftest", "-p", "no:cacheprovider", "-q", *arguments, str(tmp_path / "test_hanging.py")]
    environment = dict(os.environ)
    environment.update({"PYTHONPATH": str(REPO), HANG_DIR_VAR: str(tmp_path / "hangs"), HANG_GRACE_VAR: str(grace)})
    environment.pop("PYTEST_XDIST_WORKER", None)
    return subprocess.run(
        command, capture_output=True, text=True, env=environment, timeout=RUN_BACKSTOP_SECONDS, check=False
    )


def _outcomes(child: subprocess.CompletedProcess[str]) -> dict[str, int]:
    """How many tests of *child* ended each way, read from the last line it printed.

    A warning is no outcome of a test, and how many a run counts moves with the interpreter and
    with pytest: one a plugin gives as it is imported is counted by some and not by others.
    """
    counts = child.stdout.rstrip().rpartition("\n")[2].partition(" in ")[0]
    found = (part.split(" ", 1) for part in counts.split(", "))
    return {name.removesuffix("s"): int(count) for count, name in found if not name.startswith("warning")}
