"""What one line of a session's shell leaves for the next line today, and what a line starts with.

Run from the repository root:

    uv run --no-sync python agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/probes/part_6_what_a_line_keeps_of_the_shell_today.py

It makes a file system in memory, makes one session handle the way ``dev`` makes one, and runs
lines through it. It is not a test: it asserts nothing beyond its set-up and is in no gate.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.native import extension

LINES = (
    "pwd",
    "cd /notes && pwd",
    "pwd",
    "export X=1; Y=2; f() { echo in f; }; echo \"[$X] [$Y]\"; f",
    'echo "[$X] [$Y]"; f',
    "export -p",
    "cd /notes; declare -p PWD OLDPWD",
    "cd /notes; cd /; cd - ",
    "cd -",
    "history",
    "(cd /notes; pwd); pwd",
    "cd /notes; exit 3",
    "cd /nowhere; pwd",
)


def say(what: str, value: object) -> None:
    print(f"- **{what}:** {value}")


def shown(run: object) -> str:
    out = getattr(run, "stdout", "").rstrip("\n").replace("\n", " ; ")
    err = getattr(run, "stderr", "").rstrip("\n").replace("\n", " ; ")
    return f"stdout `{out}` stderr `{err}` status {getattr(run, 'exit_code', None)}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    system = Authority.system()
    assert (await fs.write(path="/notes/budget.md", content="a budget\n", parents=True, authority=system)).success
    session = fs.session(Authority.of(Principal("ann")), "conv_123")
    for line in LINES:
        say(f"the line `{line}`", shown(await session.cli(line)))
    say("the same line `pwd` with `cwd='/notes'` given", shown(await session.cli("pwd", cwd="/notes")))
    say("the line `pwd` with `cwd='/nowhere'` given, a directory that is not there", shown(await session.cli("pwd", cwd="/nowhere")))
    say("the line `ls` with `cwd='/nowhere'` given", shown(await session.cli("ls", cwd="/nowhere")))
    say("the line `cd /notes && pwd` with `cwd='/nowhere'` given", shown(await session.cli("cd /notes && pwd", cwd="/nowhere")))
    machine = extension().ShellMachine
    names = sorted(name for name in dir(machine) if not name.startswith("_"))
    say("the public members of the machine a line runs in", ", ".join(names))
    say("the names of the shell's budgets", ", ".join(sorted(dict(extension().SHELL_BUDGETS))))
    budgets = dict(extension().SHELL_BUDGETS)
    say("the bytes of memory and of output a line may use by default", f"{budgets['memory_bytes']:,} and {budgets['output_bytes']:,}")
    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
