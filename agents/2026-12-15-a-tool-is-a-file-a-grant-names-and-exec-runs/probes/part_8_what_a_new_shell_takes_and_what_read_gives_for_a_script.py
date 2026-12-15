"""What `dev` gives the pieces a stored script is run from: the machine's words, a line's budgets, and `read`.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_8_what_a_new_shell_takes_and_what_read_gives_for_a_script.py

Written for part 8. It runs no script as a file, since nothing on `dev` does. It shows what a machine
started with a name and words does with a script's text, and what the public verbs answer about the file.
"""

from __future__ import annotations

import asyncio
import functools

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Principal, base
from vfs.native import extension
from vfs.shell import host

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
SCRIPT = """#!/bin/bash
echo "name=$0 count=$# first=$1 all=$*"
echo "pwd=$(pwd) GREETING=${GREETING-unset} HOME=$HOME"
echo to-stderr >&2
read line && echo "read=$line"
exit 3
"""
LINES = (
    "f() { echo hi; }; export -f f; env | grep -c BASH_FUNC; declare -F",
    "export A=1; B=2; env | grep -c '^[AB]='",
    "return 4; echo after",
    "echo a >&3",
    "exec 3>/out.txt; echo a >&3; cat /out.txt",
    "source /work/s.sh x y; echo after=$?",
    "bash -c 'echo hi'",
)
READS: tuple[dict[str, object], ...] = (
    {"columns": {"content", "executable", "source", "size_bytes"}},
    {"columns": {"content", "executable", "source", "size_bytes"}, "range": (0, 12)},
    {"columns": {"data", "executable", "source"}, "range": (0, 8)},
)


def named(name: str, words: list[str]):  # noqa: ANN201
    """A stand-in for `functools.partial` that starts the machine under a name with words."""

    def start(make, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003, ANN202
        if make is not extension().ShellMachine:
            return functools.partial(make, *args, **kwargs)
        return functools.partial(make, *args, **{**kwargs, "name": name, "args": words})

    return start


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/work", authority=SYSTEM)
    await fs.write(path="/work/s.sh", content=SCRIPT, executable=True, authority=SYSTEM)
    await fs.write(path="/work/plain.sh", content="echo plain\n", authority=SYSTEM)
    await fs.write(path="/work/m.wasm", data=b"\0asm\x01\x00\x00\x00rest", executable=True, authority=SYSTEM)
    await fs.write(path="/work/gone.sh", content="echo gone\n", executable=True, authority=SYSTEM)
    await fs.delete("/work/gone.sh", authority=SYSTEM)
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    for path in ("/work/s.sh", "/work/plain.sh", "/work/m.wasm"):
        assert (await fs.stat(path, authority=SYSTEM)).rows, path

    print("the machine's budgets, by name:")
    for name, value in extension().SHELL_BUDGETS:
        print(f"  {name} = {value}")

    print("\na machine started on the script's text, under a name, with words and input:")
    kept = host.partial
    host.partial = named("/work/s.sh", ["one", "two words"])  # type: ignore[assignment]
    try:
        run = await host.run_line(
            fs, SCRIPT, ANN, cwd="/work", stdin=b"from input\n", env=(*host.ENVIRONMENT, ("GREETING", "hello"))
        )
    finally:
        host.partial = kept
    print(f"  status {run.exit_code}, success {run.success}")
    print(f"  out {run.stdout!r}")
    print(f"  err {run.stderr!r}")

    print("\nwhat a line does with a function, a variable, a descriptor and a second shell:")
    for line in LINES:
        run = await fs.cli(line, authority=ANN)
        kinds = [error.kind.value for error in run.errors]
        print(f"  {line!r} -> status {run.exit_code}, out {run.stdout!r}, err {run.stderr[:70]!r}, {kinds}")

    print("\na line as the system actor:")
    run = await fs.cli("echo hi", authority=SYSTEM)
    print(f"  status {run.exit_code}, {[(e.kind.value, e.message) for e in run.errors]}")

    print("\nread of the file, in one call:")
    for path in ("/work/s.sh", "/work/m.wasm", "/work", "/work/nope.sh", "/.vfs/trash/work/gone.sh"):
        for asked in READS:
            shown = {key: sorted(value) if isinstance(value, set) else value for key, value in asked.items()}
            answer = await fs.read(path, authority=ANN, **asked)
            row = answer.rows[0] if answer.rows else None
            held = None if row is None else (row.executable, row.source, row.size_bytes, row.content, row.data)
            print(f"  read {path} {shown}: {[e.kind.value for e in answer.errors]} {held}")

    print("\nstat of the file:")
    for path in ("/work/s.sh", "/work/plain.sh", "/work/m.wasm"):
        row = (await fs.stat(path, columns={"kind", "executable", "size_bytes", "source"}, authority=ANN)).rows[0]
        print(f"  stat {path}: kind={row.kind} executable={row.executable} size={row.size_bytes} source={row.source}")

    print("\nthe source of a body, by how it was written:")
    await fs.write(path="/work/as_data.sh", data=b"echo hi\n", executable=True, authority=SYSTEM)
    await fs.cli("printf 'echo hi\\n' > /work/by_line.sh; printf '\\377\\000' > /work/by_line.bin", authority=ANN)
    for path in ("/work/as_data.sh", "/work/by_line.sh", "/work/by_line.bin"):
        row = (await fs.stat(path, columns={"source", "mime_type"}, authority=ANN)).rows[0]
        print(f"  {path}: source={row.source} mime_type={row.mime_type}")
    answer = await fs.read("/work/as_data.sh", columns={"data"}, range=(0, 1_048_577), authority=ANN)
    print(f"  read of the data of /work/as_data.sh, ranged past its end: {answer.rows[0].data!r}")

    print("\na text that does not parse, and one past the source budget, as a line:")
    for name, text in (("a syntax error on line 2", "echo one\nif then\n"), ("1,400,000 bytes", "echo x\n" * 200_000)):
        run = await fs.cli(text, authority=ANN)
        print(
            f"  {name}: status {run.exit_code}, success {run.success}, out {run.stdout!r}, {[e.kind.value for e in run.errors]}"
        )

    print("\nstatements one read of the script issues:")
    storage = fs.mounts()[0].storage
    for who, authority in (("the system", SYSTEM), ("a named caller", ANN)):
        seen: list[str] = []

        def note(conn, cursor, statement, parameters, context, executemany, seen=seen):  # noqa: ANN001, ANN202
            seen.append(statement.split()[0])

        engine = storage.engine.sync_engine
        event.listen(engine, "before_cursor_execute", note)
        try:
            await fs.read("/work/s.sh", authority=authority)
        finally:
            event.remove(engine, "before_cursor_execute", note)
        print(f"  {who}: {len(seen)} ({' '.join(seen)})")

    print("\nwhat the file system declares:")
    print(f"  exec in capabilities: {'exec' in fs.capabilities()}; read: {'read' in fs.capabilities()}")

    print("\nexec of the file today:")
    for path in ("/work/s.sh", "/work/plain.sh", "/work/m.wasm", "/work", "/work/nope.sh"):
        run = await fs.exec(path, authority=ANN)
        print(f"  exec {path}: status {run.exit_code}, {[e.kind.value for e in run.errors]}")

    await what_the_review_asked()


async def what_the_review_asked() -> None:
    """The runs the review of part 8 found missing here, added with the answers to it."""
    columns = frozenset({"content", "executable", "source", "size_bytes"})
    second = frozenset({"data", "executable", "source", "size_bytes"})
    fs = AsyncVirtualFileSystem()
    await fs.mkdir("/work", authority=SYSTEM)
    await fs.write(path="/work/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)
    await fs.write(path="/work/b.sh", data=b"echo hi\n", executable=True, authority=SYSTEM)
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.grant("/work/s.sh", "bob", "list", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ann", "read", authority=SYSTEM)).success

    print("\nthe read of decision 8, by what the caller holds:")
    callers = (
        ("a named caller below list", Authority.of(Principal("carol"))),
        ("a named caller at list", Authority.of(Principal("bob"))),
        ("a caller with no name", Authority.anonymous()),
    )
    for who, authority in callers:
        for path in ("/work/s.sh", "/work/nope.sh"):
            answer = await fs.read(path, columns=columns, range=(0, 1_048_577), authority=authority)
            print(f"  {who}, {path}: {[e.kind.value for e in answer.errors]}")

    print("\nthe second read, of a body of bytes and of a body of text:")
    for path in ("/work/b.sh", "/work/s.sh"):
        row = (await fs.read(path, columns=second, range=(0, 1_048_577), authority=ANN)).rows[0]
        print(f"  {path}: source={row.source} executable={row.executable} size={row.size_bytes} data={row.data!r}")

    print("\nstatements the read of decision 8 issues for a named caller, after one read to warm the storage:")
    engine = fs.mounts()[0].storage.engine.sync_engine
    await fs.read("/work/b.sh", columns=columns, range=(0, 1_048_577), authority=ANN)
    for name, asked in (("the first read", columns), ("the second read", second)):
        seen: list[str] = []

        def note(conn, cursor, statement, parameters, context, executemany, seen=seen):  # noqa: ANN001, ANN202
            seen.append(statement.split()[0])

        event.listen(engine, "before_cursor_execute", note)
        try:
            await fs.read("/work/s.sh", columns=asked, range=(0, 1_048_577), authority=ANN)
        finally:
            event.remove(engine, "before_cursor_execute", note)
        print(f"  {name}: {len(seen)} ({' '.join(seen)})")

    print("\na line on a file system built with hop_budget=1, and a line with no hop left:")
    one = AsyncVirtualFileSystem(hop_budget=1)
    await one.mkdir("/work", authority=SYSTEM)
    await one.write(path="/work/f.txt", content="text\n", authority=SYSTEM)
    run = await one.cli("ls /work", authority=ANN)
    print(f"  hop_budget=1, ls /work: status {run.exit_code}, out {run.stdout!r}")
    lines = (
        "cat /work/f.txt",
        "ls /work",
        "[ -f /work/f.txt ]; echo $?",
        "test -d /work; echo $?",
        "echo x > /work/o.txt",
        "echo /work/*.txt",
    )
    for line in lines:
        token = base._hop_budget.set(0)
        try:
            run = await one.cli(line, authority=ANN)
        finally:
            base._hop_budget.reset(token)
        kinds = [e.kind.value for e in run.errors]
        print(f"  no hop left, {line}: status {run.exit_code}, out {run.stdout!r}, err {run.stderr!r}, {kinds}")


asyncio.run(main())
