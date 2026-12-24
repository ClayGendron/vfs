"""The shell's WebAssembly engine and wasiverse's in one process: a line and a program run in any order, each ends
its own trap, and a worker forked after its file system is made runs both.

Each test runs in a fresh interpreter, since which engine started first is a fact of the process.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Final

import pytest

pytestmark = pytest.mark.programs("jq", "awk")

CHILD_BACKSTOP_SECONDS: Final = 300
"""Ends a child interpreter that hangs: a liveness bound, never a measure."""

PRELUDE: Final = """
import asyncio, os, signal, traceback
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.native import extension
from vfs.programs.store import shared_wasiverse

ADA = Authority.of(Principal("ada"))
RECURSES = {"function_depth": 10**6, "nesting": 10**6, "depth": 10**6}
ROOM = {"memory_bytes": 2**31, "module_memory_bytes": 2**31}

def catalogue():
    print("catalogue", len(shared_wasiverse().catalog()))

async def line(fs):
    ran = await fs.cli("printf 'x\\ny\\n' | wc -l", authority=ADA)
    print("line", ran.exit_code, ran.stdout.strip(), *([ran.stderr.strip()] if ran.exit_code else []))

async def program():
    ran = await shared_wasiverse().run_async("jq", ["-n", "1+1"])
    print("program", ran.exit_code, ran.stdout.decode().strip())

async def program_trap():
    ran = await shared_wasiverse().run_async("awk", ["function f(n){return f(n+1)} BEGIN{f(1)}"])
    print("program trap", ran.exit_code, ran.stopped)

def shell_trap():
    machine = extension().ShellMachine(
        "f() { f; }; f", env=[], cwd="/", name="bash", args=[], stdin=b"", programs=[], pid=1000,
        limits={**RECURSES, **ROOM},
    )
    while (status := machine.step([])[2])[0] == "running":
        pass
    print("shell trap", status[1], status[2]["budget"])
"""

IN_ORDER: Final = """
async def main():
    fs = AsyncVirtualFileSystem()
    {steps}
    await fs.close()

asyncio.run(main())
"""

FORKED: Final = """
fs = AsyncVirtualFileSystem()
shared_wasiverse()

async def main():
    assert (await fs.ls("/bin", authority=ADA)).success
    await line(fs)
    await program()
    print("found", sorted(fs._downloaded_programs & {"awk", "jq"}), flush=True)

child = os.fork()
if child == 0:
    code = 3
    try:
        signal.alarm(120)
        asyncio.run(main())
        code = 0
    except BaseException:
        traceback.print_exc()
    finally:
        os._exit(code)
_, status = os.waitpid(child, 0)
print("worker", os.waitstatus_to_exitcode(status))
"""


def test_a_program_runs_after_the_catalogue_and_a_line() -> None:
    """Guards the shell's engine taking the process's fault handler: every later program was then refused."""
    assert _printed("catalogue()", "await line(fs)", "await program()") == ["catalogue 9", "line 0 2", "program 0 2"]


def test_a_program_runs_after_a_program_and_a_line() -> None:
    printed = _printed("await program()", "await line(fs)", "await program()")
    assert printed == ["program 0 2", "line 0 2", "program 0 2"]


def test_each_engine_catches_its_own_trap_and_the_other_goes_on() -> None:
    """The shell's trap is a stack overflow made on the machine itself, since no line may raise its own depth."""
    steps = ("await program()", "await line(fs)")
    printed = _printed(*steps, "await program_trap()", *steps, "shell_trap()", *steps)
    assert printed == [
        *("program 0 2", "line 0 2"),
        "program trap None out of bounds memory access",
        *("program 0 2", "line 0 2"),
        "shell trap 137 stack",
        *("program 0 2", "line 0 2"),
    ]


@pytest.mark.skipif(not hasattr(os, "fork"), reason="the platform has no fork")
def test_a_worker_forked_after_the_file_system_is_made_runs_a_program() -> None:
    """Guards an engine started as the file system is made: a forked child of that process could run no program."""
    assert _run(PRELUDE + FORKED) == ["line 0 2", "program 0 2", "found ['awk', 'jq']", "worker 0"]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _printed(*steps: str) -> list[str]:
    """What a fresh interpreter prints as it takes *steps* in order over one file system."""
    return _run(PRELUDE + IN_ORDER.format(steps="\n    ".join(steps)))


def _run(source: str) -> list[str]:
    ran = subprocess.run(
        [sys.executable, "-c", source], capture_output=True, text=True, timeout=CHILD_BACKSTOP_SECONDS, check=False
    )
    assert ran.returncode == 0, ran.stderr
    # What the child said on its error stream is shown beside a failure, never compared.
    sys.stderr.write(ran.stderr)
    return ran.stdout.splitlines()
