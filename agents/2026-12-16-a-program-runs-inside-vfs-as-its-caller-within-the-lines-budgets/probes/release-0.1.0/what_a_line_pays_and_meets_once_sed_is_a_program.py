"""What a line pays for a `sed` that is a program, and what it meets: rights, the session's guard, no program at all.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 150 uv run --no-sync python <this file>

The clock readings are medians on a small shared machine: they compare two figures and bind no test. The files of a
run are part 4's prototype, with no place and no budget of part 5's. It asserts nothing and prints what it saw.
"""

from __future__ import annotations

import asyncio
import statistics
import sys
import time
from collections import Counter

import wasiverse
from sed_moved_to_wasiverse_in_this_process import ANN, RUNS, SYSTEM, file_system, without_the_shells_sed

from vfs import AsyncVirtualFileSystem, Authority, Decision, InMemoryStorage, Principal, policy
from vfs.steps import ExecStep

BOB = Authority.of(Principal("bob"))
EDITS = ("sed -n 1p f", "sed -n 1p f g", "cd /; sed -n 1p /w/g", "cat g | sed p", "sed -i s/TODO/X/ f",
         "sed -i s/TODO/X/ f g", "sed -i.bak s/ab/AB/ g")
LINE = "ab TODO cd id=1234 the quick brown fox jumps over the lazy dogs\n"


async def world(fs: AsyncVirtualFileSystem) -> AsyncVirtualFileSystem:
    for name, times in (("f", 64), ("m", 16384), ("g", 1)):
        await fs.write(path=f"/w/{name}", content=LINE * times, parents=True, authority=SYSTEM)
    await fs.grant("/", "ann", "read_write", authority=SYSTEM)
    return fs


def counted(fs: AsyncVirtualFileSystem) -> list[str]:
    """Every public verb called on *fs* from here on, a line's own and a run's."""
    calls: list[str] = []
    for verb in ("stat", "read", "ls", "write", "copy", "move", "delete", "exec_streams"):
        real = getattr(fs, verb)

        def spy(*args: object, _verb: str = verb, _real: object = real, **kw: object) -> object:
            calls.append(_verb)
            return _real(*args, **kw)

        setattr(fs, verb, spy)
    return calls


async def median_ms(fs: AsyncVirtualFileSystem, line: str, times: int) -> float:
    took = []
    for _ in range(times):
        start = time.perf_counter()
        await fs.cli(line, authority=ANN, cwd="/w")
        took.append((time.perf_counter() - start) * 1000)
    return statistics.median(took)


async def told(label: str, fs: AsyncVirtualFileSystem, line: str, who: Authority = ANN) -> None:
    run = await fs.cli(line, authority=who, cwd="/w")
    print(f"   {label}: {run.exit_code} {run.stdout[-160:]!r} {run.stderr[:160]!r} {[str(e.kind) for e in run.errors]}")


async def costs() -> None:
    without_the_shells_sed(False)
    shell = await world(AsyncVirtualFileSystem())
    timed = ("true", "sed -n 2,4p f", "cat f | sed s/TODO/X/", "sed -n 2,4p m", "sed s/TODO/X/ m > o", "sed -i s/a/a/ f",
             "for i in 1 2 3 4 5 6 7 8 9 10; do sed -n 1p g; done")
    before = [await median_ms(shell, line, 9) for line in timed]
    calls, was_called = counted(shell), {}
    for line in EDITS:
        calls.clear()
        await shell.cli(line, authority=ANN, cwd="/w")
        was_called[line] = dict(Counter(calls))
    await shell.close()
    moved = await world(file_system())
    await moved.cli("sed p g", authority=ANN, cwd="/w")
    print("A. a line's time, the shell's sed and then wasiverse's, medians of 9 in ms (f is 4 KiB, m is 1 MiB)")
    for line, was in zip(timed, before, strict=True):
        RUNS.clear()
        now = await median_ms(moved, line, 9)
        last = RUNS[-1] if RUNS else None
        tail = f"fuel {last['fuel']:,} memory {last['peak']:,} verbs {dict(Counter(v[0] for v in last['verbs']))}" if last else ""
        print(f"   {line!r}: {was:.1f} -> {now:.1f}   {tail}")
    start = time.perf_counter()
    await asyncio.gather(*(moved.cli("sed -n 2,4p f", authority=ANN, cwd="/w") for _ in range(40)))
    print(f"   40 lines of it at once: {(time.perf_counter() - start) * 1000:.0f} in all")
    await wasiverse.run_async("sed", ["p"], stdin=b"")
    alone = []
    for _ in range(25):
        start = time.perf_counter()
        done = await wasiverse.run_async("sed", ["-n", "1p"], stdin=b"a\n")
        alone.append((time.perf_counter() - start) * 1000)
    print(f"   wasiverse alone, `sed -n 1p` of 2 bytes: {statistics.median(alone):.1f}, fuel {done.fuel_used:,}")
    print("B. an edit in place, its verbs")
    calls = counted(moved)
    for line in EDITS:
        RUNS.clear()
        calls.clear()
        await moved.cli(line, authority=ANN, cwd="/w")
        print(f"   {line!r}: the shell's {was_called[line]}, the line's all {dict(Counter(calls))}")
        print(f"      the run's: {RUNS[-1]['verbs'] if RUNS else None}")
    trashed = await moved.ls("/trash/w", authority=SYSTEM)
    print(f"   /trash/w holds {[str(p).rsplit('/', 1)[-1] for p in trashed.paths]}")
    print("C. input past 16 MiB, and a stop")
    await moved.write(path="/w/big", content="x" * (16 << 20) + "\n", authority=SYSTEM)
    RUNS.clear()
    await told("cat big | sed -n 1p", moved, "cat big | sed -n '$='")
    print(f"   runs made: {len(RUNS)}")
    await moved.close()


async def shells_rights() -> None:
    without_the_shells_sed(False)
    fs = await world(AsyncVirtualFileSystem())
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.set_posture("/bin", "read", authority=SYSTEM)
    await fs.grant("/w", "bob", "read", authority=SYSTEM)
    await fs.grant("/w/f", "bob", "read_write", authority=SYSTEM)
    await told("with the shell's sed, bob may write the file and not its folder, sed -i", fs, "sed -i s/TODO/X/ f; echo $?", BOB)
    without_the_shells_sed()
    await fs.close()


async def rights() -> None:
    fs = await world(file_system())
    print("D. who may")
    await shells_rights()
    await fs.set_posture("/", "none", authority=SYSTEM)
    await fs.set_posture("/bin", "read", authority=SYSTEM)
    await fs.grant("/w", "bob", "read", authority=SYSTEM)
    await fs.grant("/w/f", "bob", "read_write", authority=SYSTEM)
    await told("bob may write the file and not its folder, echo >> f", fs, "echo more >> f; tail -n 1 f", BOB)
    await told("the same, sed -i", fs, "sed -i s/TODO/X/ f; echo $?", BOB)
    await fs.write(path="/c/h", content=LINE, parents=True, authority=SYSTEM)
    await fs.grant("/c", "bob", "contribute", authority=SYSTEM)
    for _ in range(2):
        await told("bob may write in the folder and not delete, sed -i", fs, "sed -i 's/fox/cat/;s/dogs/hens/' /c/h; echo $?; cat /c/h; ls -A /c", BOB)
        print(f"      refused {RUNS[-1]['refused']}")
    await told("bob may read alone, sed -i g", fs, "sed -i s/TODO/X/ g; echo $?", BOB)

    @policy
    async def no_sed(step: ExecStep) -> Decision:
        return Decision.deny("no sed") if str(step.path) == "/bin/sed" and step.authority == BOB else Decision.allow()

    fs.add_policy(no_sed)
    await told("a policy denies bob exec of /bin/sed", fs, "sed -n 1p g", BOB)
    await told("and not ann", fs, "sed -n 1p g")
    await fs.set_posture("/bin/sed", "none", authority=SYSTEM)
    await told("a posture of none at /bin/sed", fs, "sed -n 1p g", BOB)
    await fs.close()
    fs = await world(file_system())
    session = await fs.session("s", principal="ann")
    print("E. through a session's guard")
    await fs.write(path="/a.md", content="first\n", authority=SYSTEM)
    for line in ("cat /a.md", None, "sed -i s/first/mine/ /a.md; cat /a.md", None, "cat /a.md; sed -i s/first/x/ /a.md; sed -i s/x/y/ /a.md; cat /a.md"):
        if line is None:
            await fs.write(path="/a.md", content="theirs, first\n", authority=SYSTEM)
            continue
        run = await session.cli(line)
        print(f"   {line!r}: {run.exit_code} {run.stdout!r} {run.stderr!r} {[str(e.kind) for e in run.errors]}")
    print(f"   versions of /a.md: {len((await fs.versions('/a.md', authority=SYSTEM)).rows)}")
    await fs.close()


async def absent() -> None:
    print("F. a file system whose host downloaded no sed")
    fs = await world(file_system(downloaded=False))
    await told("ls /bin | grep -c .", fs, "ls /bin | grep -c .")
    await told("sed", fs, "sed -n 1p g")
    await told("in a pipe", fs, "cat g | sed s/ab/AB/ | wc -l; echo ${PIPESTATUS[@]}")
    await told("type, which", fs, "type -t sed; which sed; echo $?")
    print(f"   exec, stat: {(await fs.exec('/bin/sed', ['p'], authority=ANN)).exit_code} "
          f"{[str(e.kind) for e in (await fs.stat('/bin/sed', authority=ANN)).errors]}")
    await fs.close()
    print("G. one storage, started by the shell's sed, then by no sed, then by wasiverse's")
    storage = InMemoryStorage()
    without_the_shells_sed(False)
    first = await world(AsyncVirtualFileSystem(storage=storage))
    await told("the shell's", first, "head -n 1 /bin/sed; sed -n 1p g")
    for label, downloaded in (("none", False), ("wasiverse's", True)):
        fs = file_system(storage, downloaded=downloaded)
        await told(label, fs, "ls /bin | grep -c .; head -n 1 /bin/sed; sed -n 1p g; echo $?")


async def texts() -> None:
    print("H. text and patterns")
    for label, args, stdin in (
        ("i, its text ended by a newline", ["1i\\\ntop\n"], b"a\n"), ("i, its text ended by the script", ["1i\\\ntop"], b"a\n"),
        ("i in two -e", ["-e", "1i\\", "-e", "top"], b"a\n"), ("a on the last line", ["$a\\\nend"], b"a\n"),
        ("bytes that are not UTF-8", ["s/a/b/"], b"\xff a\n"), ("the same, p alone", ["-n", "p"], b"\xff a\n"),
        ("no script", [], b"a\n"), ("a NUL", ["s/a/b/"], b"a\0a\n"),
        ("(a|a)*$ over 4,000 a", ["-E", "s/(a|a)*$/-/"], b"a" * 4000 + b"\n"),
        ("(a*)*b over 200 a", ["-E", "s/(a*)*b/-/"], b"a" * 200 + b"\n"),
        ("\\(a*\\)*\\1b over 60 a", ["s/\\(a*\\)*\\1b/-/"], b"a" * 60 + b"\n"),
    ):
        start = time.perf_counter()
        done = await wasiverse.run_async("sed", args, stdin=stdin, max_fuel=20_000_000_000, timeout_s=10)
        spent = f"{done.fuel_used:,}" if done.fuel_used is not None else "None"
        print(f"   {label}: {done.exit_code} {done.stopped} {done.stdout[:40]!r} {done.stderr[:90]!r} fuel {spent}, "
              f"{(time.perf_counter() - start) * 1000:.0f} ms")


async def main() -> None:
    await costs()
    await rights()
    await absent()
    await texts()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
