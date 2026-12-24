"""A prototype of a stored script run by the word its first line names, as one `exec` of that word's entry of `/bin`.

Run from the repository root against wasiverse 0.1.0, over a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 120 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The words, the run and the path provider are those of `what_a_word_is_handed_and_what_exec_answers.py`, read from the
file beside this one. `Prototype` replaces one method, the one that runs a stored script. Nothing in the tree is
changed. It prints what it saw and asserts nothing.
"""

from __future__ import annotations

import asyncio
from pathlib import Path as HostPath
from typing import Any

import vfs.catalogue
import vfs.shell.scripts as scripts
from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, policy
from vfs.call_ids import current_call
from vfs.catalogue import ExecStreams
from vfs.deadline import current_exec_depth
from vfs.results import ErrorKind, Run
from vfs.steps import ExecStep, ReadStep

SOURCE = HostPath(__file__).with_name("what_a_word_is_handed_and_what_exec_answers.py").read_text()
WORD: dict[str, Any] = {"__name__": "word_probe"}
exec(compile(SOURCE.partition("\nif __name__")[0], "word probe", "exec"), WORD)
CALLS, PROGRAMS = WORD["CALLS"], WORD["PROGRAMS"]
SYSTEM, ANN, BOB = Authority.system(), Authority.of(Principal("ann")), Authority.of(Principal("bob"))
DEPTHS: list[int] = []


class FirstLine(Exception):  # noqa: N818 - a probe's own way out of the reader
    """The word and the argument of a first line that does not name the shell, and today's refusal of it."""

    def __init__(self, word: str, argument: str | None, refusal: object) -> None:
        self.word, self.argument, self.refusal = word, argument, refusal


_check = scripts._check_shebang


def check(text: str, path: object) -> object:
    refusal = _check(text, path)
    if refusal is None or "No such file or directory" not in refusal.message:
        return refusal
    interpreter, _, rest = text[2:].partition("\n")[0].replace("\t", " ").strip(" ").partition(" ")
    word, argument = interpreter.rsplit("/", 1)[-1], rest.strip(" ") or None
    if word == "env" and argument is not None:
        word, argument = argument, None
    raise FirstLine(word, argument, refusal)


class Prototype(AsyncVirtualFileSystem):
    async def _exec_script_streams(self, terminal: Any, full: Any, **kw: Any) -> ExecStreams:
        try:
            return await super()._exec_script_streams(terminal, full, **kw)
        except FirstLine as line:
            await self._tools_ready()
            entry = self._catalogue.entries.get(line.word)
            refused = ExecStreams((), Run(ops=("exec",), success=False, errors=[line.refusal], exit_code=126))
            if entry is None or line.word not in PROGRAMS:
                return refused
            DEPTHS.append(current_exec_depth())
            streams = await self._exec_core(
                str(entry.face),
                (*([] if line.argument is None else [line.argument]), str(full), *kw["words"]),
                arguments=None,
                stdin=kw["stdin"],
                cwd=str(kw["cwd"]),
                env=kw["environment"],
                authority=kw["authority"],
                guard=kw["guard"],
            )
            hidden = any(e.kind == ErrorKind.not_found and e.path == entry.face for e in streams.run.failures)
            call = current_call()
            print(f"   [mounts of the call: {sorted(call.mounts) if call else None}]")
            return refused if hidden else streams


async def show(fs: Any, label: str, run: Run) -> None:
    errors = [(str(e.kind), str(e.path), e.message) for e in run.errors]
    print(f"{label}: exit {run.exit_code} success {run.success} {run.stdout[:60]!r} {run.stderr[:160]!r}")
    for error in errors:
        print(f"    {error}")
    if CALLS:
        print(f"    handed {[(c[0], c[1], c[2], c[3]) for c in CALLS]}")
    CALLS.clear()


async def main() -> None:
    vfs.catalogue._exec_shipped = WORD["exec_shipped"]
    scripts._check_shebang = check
    fs = Prototype()
    fs._catalogue = WORD["with_programs"](fs._catalogue)
    for path, body in {
        "/work/s.pl": '#!/usr/bin/perl -w\nprint "$0|@ARGV|", <STDIN>; exit 3;\n',
        "/work/env.pl": "#!/usr/bin/env perl\nprint 1;\n",
        "/work/s.py": "#!/usr/bin/env python3\nprint(1)\n",
        "/work/help.jq": "#!/usr/bin/jq --help\n.\n",
        "/work/count.awk": "#!/usr/bin/awk -f\n{ n++ } END { print n }\n",
        "/work/three.txt": "a\nb\nc\n",
        "/work/outer.sh": "#!/bin/bash\nprintf x | ./s.pl from-a-script\n",
    }.items():
        await fs.write(path=path, content=body, parents=True, executable=True, authority=SYSTEM)
    print("== how it is run")
    await show(fs, "exec of a line that names env", await fs.exec("/work/env.pl", authority=ANN))
    given = {"cwd": "/work", "stdin": b"in", "authority": ANN}
    await show(fs, "exec", await fs.exec("/work/s.pl", ["a b", "*"], **given))
    for line in (
        "./s.pl 'a b' c",
        "PATH=/work:$PATH; s.pl",
        "printf x | ./s.pl | cat",
        "./count.awk three.txt",
        "./outer.sh",
    ):
        await show(fs, f"$ {line}", await fs.cli(f"cd /work; {line}", authority=ANN))
    await show(fs, "a word that is not served", await fs.exec("/work/s.py", authority=ANN))
    await show(fs, "--help on the line", await fs.exec("/work/help.jq", authority=ANN))
    print("depth of exec at which the word's own check is made:", sorted(set(DEPTHS)), "in calls by exec and by a line")
    print("== who may run the word")
    for path, level in (("/bin/perl", "none"), ("/bin/awk", "list")):
        await fs.set_posture(path, level, authority=SYSTEM)
    await fs.grant("/bin/perl", "bob", "read", authority=SYSTEM)
    for name, who in (("ann", ANN), ("bob", BOB), ("no name", Authority.anonymous())):
        await show(fs, f"{name}, perl closed", await fs.exec("/work/env.pl", authority=who))
        await show(
            fs, f"{name}, awk at list", await fs.exec("/work/count.awk", ["three.txt"], cwd="/work", authority=who)
        )
    await show(fs, "ann in a line, perl closed", await fs.cli("cd /work; ./env.pl; echo $?", authority=ANN))
    await show(
        fs, "ann in a line, awk at list", await fs.cli("cd /work; ./count.awk three.txt; echo $?", authority=ANN)
    )

    print("== what a policy is asked")

    @policy
    async def every_exec_and_read(step: ExecStep | ReadStep) -> Decision:
        """Print each step, and deny perl to bob."""
        words = getattr(step, "args", "")
        print(f"   [{type(step).__name__} {getattr(step, 'path', None) or getattr(step, 'paths', None)} {words}]")
        closed = isinstance(step, ExecStep) and str(step.path) == "/bin/perl"
        return Decision.deny("no perl today") if closed else Decision.allow()

    fs.add_policy(every_exec_and_read)
    await show(fs, "bob, perl denied by a policy", await fs.exec("/work/env.pl", ["x"], authority=BOB))
    await show(fs, "bob in a line", await fs.cli("cd /work; ./env.pl x; echo $?", authority=BOB))
    print("== an entry of the word's name that is a stored file and not the word")
    again = Prototype()
    again._catalogue = WORD["with_programs"](again._catalogue)
    await again.ls("/bin", authority=SYSTEM)
    body = "#!/usr/bin/awk -f\nBEGIN { print 1 }\n"
    gone = await again.delete("/bin/awk", authority=SYSTEM)
    wrote = await again.write(path="/bin/awk", content=body, executable=True, authority=SYSTEM)
    print("deleted and written again by the system at /bin/awk:", gone.success, wrote.success)
    DEPTHS.clear()
    task = asyncio.ensure_future(again.exec("/bin/awk", authority=ANN))
    while not task.done() and len(DEPTHS) < 40:
        await asyncio.sleep(0)
    print("the word looked for its own entry", len(DEPTHS), "times, still going:", not task.done())
    task.cancel()
    [ended] = await asyncio.gather(task, return_exceptions=True)
    print(
        "    ", type(ended).__name__, getattr(ended, "exit_code", ""), [e.message for e in getattr(ended, "errors", ())]
    )


asyncio.run(main())
