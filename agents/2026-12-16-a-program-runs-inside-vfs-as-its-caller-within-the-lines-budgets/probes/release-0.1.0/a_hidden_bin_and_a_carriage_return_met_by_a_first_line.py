"""What a script answers whose word, `/bin` or `/` is hidden, and what a carriage return does to a first line.

Run from the repository root against wasiverse 0.1.0, over a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 120 uv run --no-sync --with wasiverse==0.1.0 python <this file>

It takes the prototype of `a_first_line_runs_its_word_as_one_more_exec_of_its_entry.py`, read from the file beside
this one, and moves its rule for a hidden word: where the entry is judged for a script, `vfs.not_found` of any path,
or an unmarked file, ends the look with the script's own "bad interpreter". It prints and asserts nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
from contextvars import ContextVar
from pathlib import Path as HostPath
from typing import Any

import vfs.catalogue
import vfs.shell.scripts as scripts
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.catalogue import ExecStreams
from vfs.results import ErrorKind, Run

SOURCE = HostPath(__file__).with_name("a_first_line_runs_its_word_as_one_more_exec_of_its_entry.py").read_text()
FIRST: dict[str, Any] = {"__name__": "first_line_probe", "__file__": __file__}
exec(compile(SOURCE.rstrip().removesuffix("asyncio.run(main())"), "first line probe", "exec"), FIRST)
WORD, CALLS = FIRST["WORD"], FIRST["CALLS"]
SYSTEM, ANN, BOB = Authority.system(), Authority.of(Principal("ann")), Authority.of(Principal("bob"))
NO_NAME = Authority.anonymous()
FOR_A_SCRIPT: ContextVar[bool] = ContextVar("for_a_script", default=False)
LOOKS: list[str] = []


class Absent(Exception):  # noqa: N818 - a probe's own way out of the judgement
    """The entry is not there for this caller."""


class Moved(FIRST["Prototype"]):
    """The prototype, with the hidden word found where the entry is judged and not in the finished `Run`."""

    async def _exec_script_streams(self, terminal: Any, full: Any, **kw: Any) -> ExecStreams:
        token = FOR_A_SCRIPT.set(True)
        try:
            return await super()._exec_script_streams(terminal, full, **kw)
        except Absent as gone:
            line = gone.__context__
            assert isinstance(line, FIRST["FirstLine"])
            return ExecStreams((), Run(ops=("exec",), success=False, errors=[line.refusal], exit_code=126))
        finally:
            FOR_A_SCRIPT.reset(token)

    async def _bin_entry(self, root_mount: Any, full: Any, authority: Any) -> Any:
        found = await super()._bin_entry(root_mount, full, authority)
        if FOR_A_SCRIPT.get():
            LOOKS.append(str(full))
            hidden = isinstance(found, Run) and any(e.kind == ErrorKind.not_found for e in found.failures)
            if found is None or hidden:
                raise Absent
        return found


async def made(**root: Any) -> AsyncVirtualFileSystem:
    fs = Moved(**root)
    fs._catalogue = WORD["with_programs"](fs._catalogue)
    return fs


async def keep(fs: AsyncVirtualFileSystem, path: str, body: str) -> None:
    wrote = await fs.write(path=path, content=body, parents=True, executable=True, authority=SYSTEM)
    assert wrote.success, wrote.errors


async def show(label: str, run: Run) -> None:
    calls = [(call[0], call[1]) for call in CALLS]
    CALLS.clear()
    errors = [(str(error.kind), str(error.path), error.message) for error in run.errors]
    print(f"  {label}: exit {run.exit_code} {run.stdout[:40]!r} {run.stderr[:110]!r} {errors} handed {calls}")


async def quiet(call: Any) -> Run:
    with contextlib.redirect_stdout(io.StringIO()):
        return await call


async def main() -> None:
    vfs.catalogue._exec_shipped = WORD["exec_shipped"]
    scripts._check_shebang = FIRST["check"]
    for closed in ("/bin/perl", "/bin", "/"):
        print(f"== a posture of none at {closed}, of read at /work, and bob granted read at /bin/perl")
        fs = await made()
        await keep(fs, "/work/p", "#!/usr/bin/perl\nprint 1;\n")
        await keep(fs, "/work/q", "#!/usr/bin/python3\nprint(1)\n")
        await fs.ls("/bin", authority=SYSTEM)
        await fs.set_posture("/work", "read", authority=SYSTEM)
        await fs.set_posture(closed, "none", authority=SYSTEM)
        await fs.grant("/bin/perl", "bob", "read", authority=SYSTEM)
        for name, who in (("ann", ANN), ("bob", BOB), ("no name", NO_NAME)):
            for path in ("/work/p", "/work/q"):
                await show(f"{name}, {path}", await quiet(fs.exec(path, authority=who)))
        await show("ann in a line, /work/p", await quiet(fs.cli("/work/p", authority=ANN)))
        await show("ann types /bin/perl", await quiet(fs.exec("/bin/perl", ["-e", "1"], authority=ANN)))
    print("== a root that masks exec, with the scripts on another mount")
    fs = await made(deny_ops=frozenset({"exec"}))
    await fs.add_mount(InMemoryStorage(), "/other", authority=SYSTEM)
    await keep(fs, "/other/p", "#!/usr/bin/perl\nprint 1;\n")
    await keep(fs, "/other/s", "#!/bin/bash\necho shell\n")
    for path in ("/other/p", "/other/s"):
        await show(path, await quiet(fs.exec(path, authority=ANN)))
    print("== the ends of a first line, and env with a path")
    fs = await made()
    await keep(fs, "/work/three.txt", "a\nb\nc\n")
    for label, first in {
        "perl": "#!/usr/bin/perl\r",
        "perl -w": "#!/usr/bin/perl -w\r",
        "awk -f": "#!/usr/bin/awk -f\r",
        "env perl": "#!/usr/bin/env perl\r",
        "env and a path": "#!/usr/bin/env /usr/bin/perl",
    }.items():
        await keep(fs, "/work/c", first + "\n")
        await show(f"{label}, {first!r}", await quiet(fs.exec("/work/c", ["/work/three.txt"], authority=ANN)))
    print("== an unmarked file at the word's entry")
    await fs.delete("/bin/awk", authority=SYSTEM)
    await keep(fs, "/bin/awk", "#!/usr/bin/awk -f\nBEGIN { print 1 }\n")
    await keep(fs, "/work/a", "#!/usr/bin/awk -f\nBEGIN { print 1 }\n")
    for path in ("/work/a", "/bin/awk"):
        LOOKS.clear()
        await show(path, await asyncio.wait_for(quiet(fs.exec(path, authority=ANN)), 20))
        print(f"    looks at the entry for a script: {LOOKS}")


asyncio.run(main())
