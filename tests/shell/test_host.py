"""The shell on its vfs host: the corpus runs through ``cli`` as it runs on the reference host, every
request the machine asks reaches a public verb with the caller's authority, and nothing runs as the
system actor."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy.exc import DBAPIError

from tests.support.base_doubles import RunnerStorage
from vfs import AsyncVirtualFileSystem, Decision, Line, ReadStep, Step, VirtualFileSystem, policy
from vfs.authority import Authority, Principal
from vfs.deadline import Deadline
from vfs.models.entry import Entry, EntryRow
from vfs.native import extension
from vfs.paths import Path as VfsPath
from vfs.results import ErrorKind, Run
from vfs.results.kinds import Severity
from vfs.shell import host as host_module
from vfs.shell import run_line
from vfs.shell.host_components import OpenFileCache, RefusalLog
from vfs.shell.terminal import TerminalCapture, active_capture, capture_terminal_file
from vfs.storage.backends.database import seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.turns import ShellState

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.models import Change
    from vfs.results import A, Ranking, Rows

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
GRACE = Authority.of(Principal("grace"))
SHELL = Path(__file__).parent
ENVIRONMENT = (
    ("HOME", "/home/agent"),
    ("PATH", "/usr/local/bin:/usr/bin:/bin"),
    ("LC_ALL", "C.UTF-8"),
    ("TZ", "UTC"),
    ("USER", "agent"),
    ("LOGNAME", "agent"),
    ("TERM", "dumb"),
)


def ok(result: A) -> A:
    assert result.success is True, result.error_message
    return result


# ---------------------------------------------------------------------------
# The corpus on the vfs host
# ---------------------------------------------------------------------------


def _cases() -> list[tuple[str, str, dict[str, Any], bool, bool]]:
    lines = (SHELL / "deltas.txt").read_text().splitlines()
    deltas = {line.split()[0] for line in lines if line and not line.startswith("#")}
    cases = []
    for script in sorted((SHELL / "cases").rglob("*.sh")):
        name = script.relative_to(SHELL / "cases").with_suffix("").as_posix()
        if name in deltas:
            continue
        source = script.read_text().rstrip("\n")
        header = [line.strip() for line in source.splitlines() if line.startswith("#")]
        record = json.loads(script.with_suffix(".json").read_text())
        cases.append((name, source, record, "# world: seed" in header, "# stderr: exact" in header))
    return cases


def _known_failures() -> set[str]:
    text = (SHELL / "known_failures.txt").read_text()
    return {line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")}


def _stream(record: dict[str, Any], name: str) -> bytes:
    if name in record:
        return record[name].encode()
    return base64.b64decode(record.get(f"{name}_base64", ""))


async def _seeded(seed: bool) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/work", authority=SYSTEM))
    ok(await fs.mkdir("/home/agent", parents=True, authority=SYSTEM))
    ok(await fs.mkdir("/tmp", authority=SYSTEM))
    if seed:
        world = SHELL / "world"
        # Git keeps no empty directory, so the files' parents are every directory of the world.
        files = [
            Entry(path="/work/" + path.relative_to(world).as_posix(), **_as_written(path.read_bytes()))
            for path in sorted(world.rglob("*"))
            if path.is_file()
        ]
        ok(await fs.write(files, parents=True, authority=SYSTEM))
    ok(await fs.grant("/", "agent", "read_write", authority=SYSTEM))
    return fs


def _as_written(body: bytes) -> dict[str, Any]:
    """A body as the shell writes it: text when it is UTF-8, bytes when not."""
    try:
        return {"content": body.decode()}
    except UnicodeDecodeError:
        return {"data": body}


AGENT = Authority.of(Principal("agent"))

SAMPLE: int = 10
"""One language-tier case in this many runs on the vfs host; all of them run on the reference host."""


def _sampled() -> list[tuple[str, str, dict[str, Any], bool, bool]]:
    known = _known_failures()
    chosen = [case for case in _cases() if case[0] not in known and "# tier: program" not in case[1]]
    # A line's answer is text: a case whose recorded output is not UTF-8 is held on the reference host alone.
    chosen = [case for case in chosen if "stdout_base64" not in case[2] and "stderr_base64" not in case[2]]
    # A caller with no session has no /tmp here, so a case that works there is held on the reference host alone.
    return [case for case in chosen[::SAMPLE] if "/tmp" not in case[1]]


@pytest.mark.slow
@pytest.mark.parametrize(
    ("name", "source", "record", "seed", "stderr_exact"), _sampled(), ids=[case[0] for case in _sampled()]
)
async def test_a_language_case_runs_on_the_vfs_host_as_on_the_reference_host(
    name: str, source: str, record: dict[str, Any], seed: bool, stderr_exact: bool
) -> None:
    fs = await _seeded(seed)
    result = await run_line(fs, source, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    want_err = _stream(record, "stderr")
    assert result.stdout.encode() == _stream(record, "stdout"), name
    assert result.exit_code == record["status"], result.stderr
    if stderr_exact:
        assert result.stderr.encode() == want_err
    else:
        assert bool(result.stderr) == bool(want_err), result.stderr


# ---------------------------------------------------------------------------
# Every request is a public verb with the caller's authority
# ---------------------------------------------------------------------------


async def test_every_request_reaches_a_public_verb_with_the_admitted_authority(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _seeded(seed=True)
    calls: list[tuple[str, Authority | None]] = []
    for verb in ("read", "stat", "ls", "write", "mkdir", "delete", "copy", "move"):
        original: Callable[..., Any] = getattr(fs, verb)

        def spy(*args: Any, _verb: str = verb, _original: Callable[..., Any] = original, **kwargs: Any) -> Any:
            calls.append((_verb, kwargs.get("authority")))
            return _original(*args, **kwargs)

        monkeypatch.setattr(fs, verb, spy)
    answered = 0
    real_answer = host_module._Host.answer

    async def counting(self: Any, op: str, args: dict[str, Any]) -> tuple[str, object]:
        nonlocal answered
        answered += op not in ("start", "feed")
        return await real_answer(self, op, args)

    monkeypatch.setattr(host_module._Host, "answer", counting)
    line = (
        "cat docs/a.md | wc -l; ls src; mkdir -p out/x; echo hi > out/x/f.txt; cp out/x/f.txt out/g.txt; "
        "mv out/g.txt out/h.txt; rm -r out; [ -d docs ] && echo dir; grep -c alpha docs/*.md"
    )
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    assert result.exit_code == 0, result.stderr
    assert answered > 10
    assert len(calls) == answered, "one public verb for each request that is no program's start or feed"
    assert {who for _, who in calls} == {AGENT}
    assert {verb for verb, _ in calls} >= {"read", "stat", "ls", "write", "mkdir", "delete", "copy", "move"}


async def test_a_command_that_only_prints_writes_its_file_once(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    writes: list[dict[str, Any]] = []
    real_write = fs.write

    async def spy(**kwargs: Any) -> Rows[Change]:
        writes.append(kwargs)
        return await real_write(**kwargs)

    monkeypatch.setattr(fs, "write", spy)
    result = await fs.cli("echo x > /f; echo y >> /f; { echo a; echo b; } >> /g; cat /f /g", authority=ADA)
    assert result.stdout == "x\ny\na\nb\n"
    assert [(w["path"], w["content"], w["append"]) for w in writes] == [
        ("/f", "x\n", False),
        ("/f", "y\n", True),
        ("/g", "", True),
        ("/g", "a\nb\n", True),
    ], "a group can act before it ends, so its file is opened with a write first"


async def _read_only_ro() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/w/keep.txt", content="kept", parents=True, authority=SYSTEM))
    ok(await fs.mkdir("/ro", authority=SYSTEM))
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    ok(await fs.set_posture("/bin", "read", authority=SYSTEM))
    ok(await fs.grant("/w", "ada", "read_write", authority=SYSTEM))
    ok(await fs.grant("/ro", "ada", "read", authority=SYSTEM))
    return fs


@pytest.mark.parametrize(
    ("line", "stdout"),
    [
        ('printf -v x hi > /ro/out.txt; echo "[$x] $?"', "[] 1\n"),
        ("{ cat > /ro/out.txt; cat; } <<< hi", "hi\n"),
        ("echo x > /ro/out.txt; echo $?", "1\n"),
        ("cat > /ro/out.txt <<< hi; echo $?", "1\n"),
        ("{ cat < /dev/stdin > /ro/out.txt; cat; } <<< hi", "hi\n"),
    ],
    ids=[
        "printf-v-sets-nothing",
        "cat-leaves-its-input",
        "echo-refused-at-the-end",
        "cat-of-its-own-input",
        "cat-of-dev-stdin-leaves-its-input",
    ],
)
async def test_a_refused_redirection_leaves_its_command_undone(line: str, stdout: str) -> None:
    fs = await _read_only_ro()
    result = await fs.cli(line, authority=ADA)
    assert result.stdout == stdout
    assert "/ro/out.txt" in result.stderr
    assert (await fs.stat("/ro/out.txt", authority=SYSTEM)).success is False


async def test_a_command_never_runs_before_its_refused_redirection() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/w/keep.txt", content="kept", parents=True, authority=SYSTEM))
    ok(await fs.mkdir("/ro", authority=SYSTEM))
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    ok(await fs.set_posture("/bin", "read", authority=SYSTEM))
    ok(await fs.grant("/w", "ada", "read_write", authority=SYSTEM))
    ok(await fs.grant("/ro", "ada", "read", authority=SYSTEM))
    result = await fs.cli("{ rm /w/keep.txt; echo done; } > /ro/out.txt; echo status=$?", authority=ADA)
    assert result.stdout == "status=1\n"
    assert "/ro/out.txt" in result.stderr
    assert (await fs.stat("/w/keep.txt", authority=SYSTEM)).success is True


async def test_a_folder_removed_is_made_again() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/d/f.txt", content="f", parents=True, authority=ADA))
    result = await fs.cli("rm -r /d && mkdir /d; echo status=$?; ls /d", authority=ADA)
    assert (result.stdout, result.exit_code) == ("status=0\n", 0), result.stderr


async def test_two_authorities_see_different_listings() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    ok(await fs.set_posture("/bin", "read", authority=SYSTEM))
    ok(await fs.write(path="/ada/notes.md", content="mine", parents=True, authority=SYSTEM))
    ok(await fs.write(path="/grace/plan.md", content="hers", parents=True, authority=SYSTEM))
    ok(await fs.grant("/ada", "ada", "read_write", authority=SYSTEM))
    ok(await fs.grant("/grace", "grace", "read_write", authority=SYSTEM))
    seen_by_ada = await fs.cli("ls /; cat /grace/plan.md", authority=ADA)
    seen_by_grace = await fs.cli("ls /; cat /grace/plan.md", authority=GRACE)
    assert seen_by_ada.stdout != seen_by_grace.stdout
    assert "hers" in seen_by_grace.stdout
    assert "hers" not in seen_by_ada.stdout
    assert seen_by_ada.exit_code == 1
    assert [e.severity for e in seen_by_ada.errors] == [Severity.warning]


async def test_the_system_actor_is_refused_named_or_by_default() -> None:
    named = await AsyncVirtualFileSystem().cli("echo hi", authority=SYSTEM)
    assert named.success is False
    assert named.errors[0].kind == ErrorKind.invalid
    by_default = await AsyncVirtualFileSystem(default_authority=SYSTEM).cli("echo hi")
    assert by_default.success is False


# ---------------------------------------------------------------------------
# Program names vfs resolves
# ---------------------------------------------------------------------------


async def test_a_name_vfs_resolves_runs_refuses_or_is_not_found() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/docs/a.md", content="alpha beta", parents=True, authority=SYSTEM))
    ok(await fs.write(path="/docs/b.md", content="gamma delta", parents=True, authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))
    line = "search alpha /docs; echo $?; cd /docs; search -n 1 gamma .; curl http://x; echo $?; git log; echo $?"
    line += "; nosuch; echo $?"
    result = await fs.cli(line, authority=ADA)
    assert result.stdout == "/docs/a.md\n0\n/docs/b.md\n126\n127\n127\n"
    assert "curl: network access is not available inside vfs" in result.stderr
    assert "git: command not found; vfs keeps versions itself" in result.stderr
    assert "nosuch: command not found" in result.stderr
    assert result.success is True


async def test_search_is_the_search_verb_called_as_the_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    calls: list[tuple[str, Authority | None]] = []
    real_search = fs.search

    async def spy(query: str, **kwargs: Any) -> Ranking:
        calls.append((query, kwargs.get("authority")))
        return await real_search(query, **kwargs)

    monkeypatch.setattr(fs, "search", spy)
    result = await fs.cli("search xyzzyplugh; echo $?; search", authority=ADA)
    assert calls == [("xyzzyplugh", ADA)]
    assert result.stdout == "1\n"
    assert "Usage: search" in result.stderr
    assert result.exit_code == 2


@pytest.mark.parametrize("program", ["glob '*.md' docs", "search alpha docs", "grep -rl alpha docs"])
async def test_a_host_program_in_a_loop_leaves_the_loops_input(program: str) -> None:
    fs = await _seeded(seed=True)
    line = f"printf 'a\\nb\\nc\\n' | while read f; do {program} >/dev/null; echo \"$f\"; done"
    result = await fs.cli(line, cwd="/work", authority=AGENT)
    await fs.close()
    assert result.stdout == "a\nb\nc\n"


async def test_a_host_program_takes_none_of_a_pipe_it_does_not_read() -> None:
    fs = await _seeded(seed=True)
    line = "printf 'a\\nb\\n' | { glob '*.md' docs >/dev/null; cat; }; seq 1 200000 | grep -rl alpha docs >/dev/null"
    result = await fs.cli(f"{line}; echo ${{PIPESTATUS[@]}}", cwd="/work", authority=AGENT)
    await fs.close()
    assert result.stdout == "a\nb\n141 0\n"


@pytest.mark.parametrize(
    ("line", "piped"),
    [
        ("echo x | grep -rl alpha docs", [True]),
        ("grep -rl alpha docs < docs/a.md", [True]),
        ("glob '*.md' docs", [False]),
        ("echo x | { glob '*.md' docs; }", [False]),
        ("glob '*.md' docs </dev/null; echo x | grep -rl alpha docs; glob '*.md' docs", [False, True, False]),
    ],
)
async def test_a_start_tells_the_host_whether_its_input_is_piped(
    monkeypatch: pytest.MonkeyPatch, line: str, piped: list[bool]
) -> None:
    fs = await _seeded(seed=True)
    seen: list[object] = []
    start = host_module._Host._start

    async def spy(self: Any, args: dict[str, Any]) -> tuple[str, object]:
        seen.append(args["piped"])
        return await start(self, args)

    monkeypatch.setattr(host_module._Host, "_start", spy)
    result = await fs.cli(line, cwd="/work", authority=AGENT)
    await fs.close()
    assert result.exit_code == 0
    assert seen == piped


async def test_a_limit_that_is_no_ascii_number_is_a_misuse() -> None:
    result = await AsyncVirtualFileSystem().cli("search -n \u00b2 alpha; echo $?", authority=ADA)
    assert result.stdout == "2\n"
    assert result.stderr.startswith("search: invalid limit: \u2018\u00b2\u2019\n")


def _counted_reads(monkeypatch: pytest.MonkeyPatch, fs: AsyncVirtualFileSystem, after: Any = None) -> list[str]:
    """Count the router reads ``fs`` serves, calling ``after(n)`` once the ``n``-th returns."""
    reads: list[str] = []
    real_read = fs.read

    async def counted(*args: Any, **kwargs: Any) -> Rows[EntryRow]:
        result = await real_read(*args, **kwargs)
        reads.append(args[0] if args else kwargs.get("path", ""))
        if after is not None:
            await after(len(reads))
        return result

    monkeypatch.setattr(fs, "read", counted)
    return reads


async def test_each_open_of_a_file_is_a_fresh_read_that_sees_an_edit(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/w", authority=SYSTEM))
    ok(await fs.write(path="/w/f", content="v1\n", authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))

    async def edit(n: int) -> None:
        if n == 1:
            ok(await fs.write(path="/w/f", content="v2\n", authority=SYSTEM))

    reads = _counted_reads(monkeypatch, fs, edit)
    result = await fs.cli("cat /w/f; cat /w/f", authority=ADA)
    assert result.stdout == "v1\nv2\n"
    assert reads == ["/w/f", "/w/f"]


async def test_an_open_after_a_revoke_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/w", authority=SYSTEM))
    ok(await fs.write(path="/w/f", content="secret\n", authority=SYSTEM))
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    ok(await fs.set_posture("/bin", "read", authority=SYSTEM))
    ok(await fs.grant("/w", "ada", "read", authority=SYSTEM))

    async def revoke(n: int) -> None:
        if n == 1:
            ok(await fs.revoke("/w", "ada", authority=SYSTEM))

    _counted_reads(monkeypatch, fs, revoke)
    result = await fs.cli("cat /w/f; echo st=$?; cat /w/f; echo st=$?", authority=ADA)
    assert result.stdout == "secret\nst=0\nst=1\n"


async def test_one_open_reads_one_version_across_its_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/w", authority=SYSTEM))
    lines = 30_000
    ok(await fs.write(path="/w/a", content="".join(f"A{n:07}\n" for n in range(lines)), authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))

    async def rewrite(n: int) -> None:
        if n == 1:
            ok(await fs.write(path="/w/a", content="".join(f"B{n:07}\n" for n in range(lines)), authority=SYSTEM))

    reads = _counted_reads(monkeypatch, fs, rewrite)
    result = await fs.cli("{ read -r x; echo $x; touch /w/z; grep -c ^A; } < /w/a", authority=ADA)
    assert result.stdout == f"A0000000\n{lines - 1}\n"
    assert reads == ["/w/a"], "a body of five chunks is one read, and a write elsewhere in the line forgets nothing"


async def test_two_opens_of_one_file_are_two_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/big.txt", content="x" * 100, authority=SYSTEM))
    ok(await fs.write(path="/a.txt", content="a" * 300_000, authority=SYSTEM))
    ok(await fs.write(path="/b.txt", content="b" * 300_000, authority=SYSTEM))
    reads = _counted_reads(monkeypatch, fs)
    result = await fs.cli("cat /big.txt /big.txt | wc -c; cat /a.txt | cat /b.txt - | wc -c", authority=ADA)
    assert result.stdout == "200\n600000\n"
    assert reads[:2] == ["/big.txt", "/big.txt"]
    assert sorted(reads[2:]) == ["/a.txt", "/b.txt"]


async def test_a_body_given_way_is_read_again_only_at_the_version_its_open_saw(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host_module, "READING_BYTES", 150_000)
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/a.txt", content="a" * 100_000, authority=SYSTEM))
    ok(await fs.write(path="/b.txt", content="b" * 100_000, authority=SYSTEM))
    line = "{ read -r -n 1 x <&3; read -r -n 1 y <&4; cat <&3 | wc -c; } 3</a.txt 4</b.txt"

    reads = _counted_reads(monkeypatch, fs)
    result = await fs.cli(line, authority=ADA)
    assert result.stdout == "99999\n"
    assert reads == ["/a.txt", "/b.txt", "/a.txt"], "b's body made a's give way, and a is read again"
    assert result.errors == []

    async def rewrite(n: int) -> None:
        if n == 2:
            ok(await fs.write(path="/a.txt", content="c" * 100_000, authority=SYSTEM))

    _counted_reads(monkeypatch, fs, rewrite)
    result = await fs.cli(line, authority=ADA)
    assert "c" not in result.stdout
    assert [str(error.kind) for error in result.errors] == ["vfs.conflict"]


async def test_two_opens_of_one_file_each_keep_the_version_they_saw(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/w", authority=SYSTEM))
    lines = 30_000
    ok(await fs.write(path="/w/a", content="".join(f"A{n:07}\n" for n in range(lines)), authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))

    async def rewrite(n: int) -> None:
        if n == 1:
            ok(await fs.write(path="/w/a", content="".join(f"B{n:07}\n" for n in range(lines)), authority=SYSTEM))

    reads = _counted_reads(monkeypatch, fs, rewrite)
    line = "{ read -r x <&3; read -r y <&4; echo $y; grep -c ^A <&3; } 3</w/a 4</w/a"
    result = await fs.cli(line, authority=ADA)
    assert result.stdout == f"B0000000\n{lines - 1}\n"
    assert reads == ["/w/a", "/w/a"]


async def test_an_open_never_reads_on_in_another_file_at_its_version() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/w", authority=SYSTEM))
    ok(await fs.write(path="/w/p", content="P\n" * 100_000, authority=SYSTEM))
    ok(await fs.write(path="/w/q", content="Q\n" * 100_000, authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))
    line = "{ read -r x; mv /w/p /w/old; cp /w/q /w/p; cat /w/p > /dev/null; grep -c Q; } < /w/p"
    result = await fs.cli(line, authority=ADA)
    assert result.stdout == "0\n", "the open of p reads on in p's body, though q now stands at p at p's version"


async def test_a_body_given_way_is_not_read_again_from_another_file_at_its_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(host_module, "READING_BYTES", 150_000)
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/w", authority=SYSTEM))
    ok(await fs.write(path="/w/p", content="P\n" * 50_000, authority=SYSTEM))
    ok(await fs.write(path="/w/q", content="Q\n" * 50_000, authority=SYSTEM))
    ok(await fs.write(path="/w/b", content="b" * 100_000, authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))
    line = "{ read -r x <&3; read -r -n 1 y <&4; mv /w/p /w/old; cp /w/q /w/p; grep -c Q <&3; } 3</w/p 4</w/b"
    result = await fs.cli(line, authority=ADA)
    assert "Q" not in result.stdout
    assert result.stdout in ("0\n", "")
    assert [str(error.kind) for error in result.errors] == ["vfs.conflict"]


async def test_two_opens_of_one_version_share_one_body_past_the_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host_module, "READING_BYTES", 150_000)
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/a.txt", content=("a" * 999 + "\n") * 200, authority=SYSTEM))
    reads = _counted_reads(monkeypatch, fs)
    line = "while read -r x <&3 && read -r y <&4; do :; done 3</a.txt 4</a.txt; echo done"
    result = await fs.cli(line, authority=ADA)
    assert result.stdout == "done\n"
    assert reads == ["/a.txt", "/a.txt"], "readers in step of one file read it once each, never again"


async def test_a_body_larger_than_the_budget_is_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host_module, "READING_BYTES", 1000)
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/big.bin", content="y" * 300_000, authority=SYSTEM))
    reads = _counted_reads(monkeypatch, fs)
    result = await fs.cli("wc -c < /big.bin", authority=ADA)
    assert result.stdout == "300000\n"
    assert reads == ["/big.bin"], "the body being read never gives way to itself"


async def test_a_body_read_to_its_end_is_let_go(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/big.bin", content="y" * 300_000, authority=SYSTEM))
    held: list[int] = []
    real_read = host_module._Host._read

    async def counted(self: Any, *args: Any, **kwargs: Any) -> tuple[str, object]:
        reply = await real_read(self, *args, **kwargs)
        held.append(self._held)
        return reply

    monkeypatch.setattr(host_module._Host, "_read", counted)
    result = await fs.cli("cat /big.bin | wc -c", authority=ADA)
    assert result.stdout == "300000\n"
    assert held[0] == 300_000
    assert held[-1] == 0


async def test_rm_ri_keeps_a_directory_a_child_arrived_in(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/w/d/x.txt", content="x\n", parents=True, authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))
    real_ls = fs.ls

    async def arriving(*args: Any, **kwargs: Any) -> Rows[EntryRow]:
        result = await real_ls(*args, **kwargs)
        if (args[0] if args else kwargs.get("path")) == "/w/d":
            ok(await fs.write(path="/w/d/new.txt", content="new\n", authority=SYSTEM))
        return result

    monkeypatch.setattr(fs, "ls", arriving)
    result = await fs.cli("rm -ri /w/d; echo st=$?", stdin=b"y\ny\ny\n", authority=ADA)
    assert result.stdout == "st=1\n"
    assert result.stderr.endswith("rm: cannot remove '/w/d': Directory not empty\n")
    assert (await fs.read("/w/d/new.txt", authority=SYSTEM)).success
    assert not (await fs.read("/w/d/x.txt", authority=SYSTEM)).success


async def test_bodies_whose_readers_stopped_early_are_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host_module, "READING_BYTES", 250_000)
    fs = AsyncVirtualFileSystem()
    for n in range(20):
        ok(await fs.write(path=f"/t/{n:02}.txt", content="first\n" + "z" * 100_000, parents=True, authority=SYSTEM))
    held: list[int] = []
    real_read = host_module._Host._read

    async def counted(self: Any, *args: Any, **kwargs: Any) -> tuple[str, object]:
        reply = await real_read(self, *args, **kwargs)
        held.append(self._held)
        return reply

    monkeypatch.setattr(host_module._Host, "_read", counted)
    result = await fs.cli("for f in /t/*; do read -r x < $f; echo $x; done | uniq -c", authority=ADA)
    assert result.stdout == "     20 first\n"
    assert len(held) == 20
    assert max(held) <= 250_000 + 100_006, "a reader that stopped early leaves a body that gives way in time"


async def test_a_refused_search_reads_as_its_message_and_is_kept_as_a_warning() -> None:
    fs = AsyncVirtualFileSystem()
    result = await fs.cli("search alpha /no/such/root; echo $?", authority=ADA)
    assert result.stdout.endswith("2\n")
    assert result.stderr.startswith("search: /no")
    assert [e.severity for e in result.errors] == [Severity.warning]


async def test_a_line_whose_write_is_in_doubt_keeps_the_fact() -> None:
    """Guards a line that drops the in-doubt fact, the one thing that tells an agent not to resend it unread."""
    fs = AsyncVirtualFileSystem()
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))

    async def lost() -> None:
        raise DBAPIError("COMMIT", None, Exception("lost"), connection_invalidated=True)

    with seams.installed("mutate:after-commit", lost):
        result = await fs.cli("echo x > /f.md; echo $?", authority=ADA)
    assert result.stdout == "1\n"
    assert "/f.md: Input/output error" in result.stderr
    assert [(e.kind, e.severity, e.retryable) for e in result.errors] == [(ErrorKind.in_doubt, Severity.warning, False)]
    assert (await fs.cli("cat /f.md", authority=ADA)).stdout == "x\n"


# ---------------------------------------------------------------------------
# Lines that cannot run, and lines a budget ends
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        ("if then", ErrorKind.syntax),
        ("eval echo hi", ErrorKind.unsupported),
        ("echo " + "x " * 200_000, ErrorKind.budget_exhausted),
    ],
)
async def test_a_line_that_cannot_run_fails_and_changes_nothing(line: str, kind: ErrorKind) -> None:
    fs = AsyncVirtualFileSystem()
    result = await fs.cli(f"echo made > /made.txt; {line}", authority=ADA)
    assert result.success is False
    assert result.errors[0].kind == kind
    assert result.exit_code == 2
    assert (await fs.stat("/made.txt", authority=SYSTEM)).success is False


async def test_a_budget_that_ends_a_line_is_its_failure() -> None:
    fs = AsyncVirtualFileSystem()
    result = await run_line(fs, "while :; do :; done", ADA, limits={"loop_iterations": 50})
    assert result.success is False
    assert result.errors[-1].kind == ErrorKind.budget_exhausted
    assert result.exit_code == 137


# ---------------------------------------------------------------------------
# The runtime is the wall: fuel, the deadline, output, nesting and cancel
# ---------------------------------------------------------------------------

UNBOUNDED_LOOP = {"loop_iterations": 10**12}


@pytest.mark.parametrize(
    ("line", "limits", "fuel", "seconds", "kind", "status", "named"),
    [
        ("while :; do :; done", UNBOUNDED_LOOP, 10**8, None, ErrorKind.budget_exhausted, 137, "fuel"),
        ("while :; do :; done", UNBOUNDED_LOOP, 10**15, 0.05, ErrorKind.timeout, 124, "deadline"),
        (
            "while :; do echo 123456789; done",
            {**UNBOUNDED_LOOP, "output_bytes": 1000},
            None,
            30.0,
            ErrorKind.budget_exhausted,
            137,
            "output",
        ),
        ("f(){ if :; then { ( f ); }; fi; }; f", None, None, 30.0, ErrorKind.budget_exhausted, 137, "nesting"),
        ("f(){ echo $( f ); }; f", None, None, 30.0, ErrorKind.budget_exhausted, 137, "function_depth"),
    ],
    ids=["fuel", "deadline", "output", "nesting", "function-depth"],
)
async def test_each_wall_ends_a_line_and_the_process_goes_on(
    line: str,
    limits: dict[str, int] | None,
    fuel: int | None,
    seconds: float | None,
    kind: ErrorKind,
    status: int,
    named: str,
) -> None:
    fs = AsyncVirtualFileSystem()
    deadline = Deadline.after(seconds) if seconds is not None else None
    result = await run_line(fs, line, ADA, limits=limits, fuel=fuel, deadline=deadline)
    assert result.success is False
    assert result.errors[-1].kind == kind
    assert named in result.errors[-1].message
    assert result.exit_code == status
    if named == "output":
        assert len(result.stdout) == 1000
    assert (await fs.cli("echo after", authority=ADA)).stdout == "after\n"


async def test_a_chain_past_the_depth_budget_is_an_error_not_a_crash() -> None:
    fs = AsyncVirtualFileSystem()
    result = await fs.cli("e=$(printf '1+%.0s' {1..70000})1; echo $((e))", authority=ADA)
    assert result.exit_code == 1, "an expansion error ends the line, as it ends bash"
    assert "recursion level exceeded" in result.stderr
    assert (await fs.cli("echo after", authority=ADA)).stdout == "after\n"


async def test_the_event_loop_runs_while_a_line_computes() -> None:
    beats = 0

    async def heart() -> None:
        nonlocal beats
        while True:
            await asyncio.sleep(0)
            beats += 1

    task = asyncio.create_task(heart())
    result = await run_line(AsyncVirtualFileSystem(), "while :; do :; done", ADA, limits=UNBOUNDED_LOOP, fuel=10**8)
    task.cancel()
    assert result.exit_code == 137
    assert beats > 5, "each slice runs on the pool, so the loop runs between them"


async def test_a_cancelled_call_cancels_its_line(monkeypatch: pytest.MonkeyPatch) -> None:
    hops = 0
    real_hop = host_module.call_offloaded

    async def counted(executor: Any, work: Callable[[], Any]) -> Any:
        nonlocal hops
        hops += 1
        return await real_hop(executor, work)

    monkeypatch.setattr(host_module, "call_offloaded", counted)
    fs = AsyncVirtualFileSystem()
    line = run_line(fs, "while :; do :; done", ADA, limits=UNBOUNDED_LOOP, fuel=10**15)
    task = asyncio.create_task(line)
    for _ in range(100_000):
        if hops >= 3:
            break
        await asyncio.sleep(0.001)
    assert hops >= 3, "the line is running its slices"
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await fs.cli("echo after", authority=ADA)).stdout == "after\n"


def _machine(line: str, **options: Any) -> Any:
    return extension().ShellMachine(
        line, env=[], cwd="/", name="bash", args=[], stdin=b"", programs=[], pid=1000, **options
    )


def test_a_deep_line_ends_on_its_budget_on_a_thread_with_a_small_stack() -> None:
    ended: list[tuple[str, int, dict[str, Any] | None]] = []

    def run() -> None:
        machine = _machine("f(){ if :; then { ( f ); }; fi; }; f")
        while (status := machine.step([])[2])[0] == "running":
            pass
        ended.append(status)

    previous = threading.stack_size(1 << 20)
    try:
        worker = threading.Thread(target=run)
        worker.start()
        worker.join()
    finally:
        threading.stack_size(previous)
    assert ended == [("ended", 137, {"kind": "budget", "budget": "nesting", "limit": 1000})]


@pytest.mark.parametrize("fuel", [0, 1000])
def test_a_start_that_spends_its_fuel_is_a_budget_and_a_far_deadline_is_none(fuel: int) -> None:
    # The fuel may run out while the instance is made or while the line parses; either is the budget.
    with pytest.raises(ValueError, match="fuel") as raised:
        _machine("echo hi", fuel=fuel)
    assert raised.value.args[0] == "budget"
    machine = _machine("echo hi", deadline=1e300)
    assert machine.step([])[2] == ("done", 0, None)


@pytest.mark.skipif(not hasattr(os, "fork"), reason="the process forks")
@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded")
def test_a_forked_child_ends_a_line_at_its_deadline() -> None:
    _machine("echo warm").step([])
    child = os.fork()
    if child == 0:  # pragma: no cover - runs in the forked child, which reports by its exit code
        # Whatever happens here, the child ends here: it must never go on as a second test run.
        code = 2
        try:
            signal.alarm(30)
            endless = _machine(
                "while :; do :; done",
                limits={**UNBOUNDED_LOOP, "fuel_slice": 10**15, "slice": 10**15},
                fuel=10**15,
                deadline=0.2,
            )
            code = 0 if endless.step([])[2][1] == 124 else 1
        finally:
            os._exit(code)
    _, status = os.waitpid(child, 0)
    assert os.waitstatus_to_exitcode(status) == 0, "the child has an epoch thread of its own"


_FORK_DURING_START = """
import os, signal, sys, threading
from vfs.native import extension

def line():
    machine = extension().ShellMachine(
        "echo hi", env=[], cwd="/", name="bash", args=[], stdin=b"", programs=[], pid=1000
    )
    return machine.step([])[2]

maker = threading.Thread(target=line)
maker.start()
child = os.fork()
if child == 0:
    code = 3
    try:
        signal.alarm(int(sys.argv[1]))
        code = 0 if line() == ("done", 0, None) else 1
    finally:
        os._exit(code)
maker.join()
_, status = os.waitpid(child, 0)
parent = line() == ("done", 0, None)
sys.exit(os.waitstatus_to_exitcode(status) if parent else 4)
"""


@pytest.mark.skipif(not hasattr(os, "fork"), reason="the process forks")
@pytest.mark.slow
def test_a_child_forked_while_the_runtime_starts_makes_its_own() -> None:
    # A fresh interpreter, so the runtime is cold when the fork lands; the alarm bounds a hung child.
    done = subprocess.run(
        [sys.executable, "-c", _FORK_DURING_START, "60"], capture_output=True, timeout=180, check=False
    )
    assert done.returncode == 0, done.stderr.decode()


_TIGHT_FIRST_LINE = """
import asyncio, os
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.deadline import Deadline
from vfs.shell import run_line

ADA = Authority.of(Principal("ada"))

async def main():
    fs = AsyncVirtualFileSystem()
    first = await run_line(fs, "echo first", ADA, deadline=Deadline.after(0.001))
    later = [await run_line(fs, f"echo {i}", ADA) for i in range(10)]
    tickers = 0
    for task in os.listdir("/proc/self/task"):
        try:
            with open(f"/proc/self/task/{task}/comm") as comm:
                tickers += comm.read().strip() == "vfs-shell-epoch"
        except (FileNotFoundError, ProcessLookupError):
            continue  # a thread that ended between the listing and the read is no ticker
    print(first.exit_code, [line.stdout for line in later] == [f"{i}\\n" for i in range(10)], tickers)

asyncio.run(main())
"""


@pytest.mark.skipif(not Path("/proc/self/task").is_dir(), reason="threads are counted through /proc")
@pytest.mark.slow
def test_a_first_line_ended_by_its_deadline_leaves_one_runtime_for_the_process() -> None:
    # A fresh interpreter, so the 1 ms line lands on the cold compile; each made runtime starts one epoch thread.
    done = subprocess.run([sys.executable, "-c", _TIGHT_FIRST_LINE], capture_output=True, timeout=180, check=False)
    assert done.returncode == 0, done.stderr.decode()
    first_status, later_ran, runtimes = done.stdout.decode().split()
    assert (first_status, later_ran, runtimes) == ("124", "True", "1")


@pytest.mark.skipif(not hasattr(os, "fork"), reason="the process forks")
@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded")
def test_a_forked_child_never_steps_its_parents_line() -> None:
    machine = _machine("echo hi")
    child = os.fork()
    if child == 0:  # pragma: no cover - runs in the forked child, which reports by its exit code
        code = 2
        try:
            signal.alarm(30)
            code = 0 if machine.step([])[2][:2] == ("ended", 1) else 1
        finally:
            os._exit(code)
    _, status = os.waitpid(child, 0)
    assert os.waitstatus_to_exitcode(status) == 0, "the child is refused the parent's instance"
    assert machine.step([])[2] == ("done", 0, None), "the parent's line is untouched"


def test_cancel_ends_a_running_slice_from_another_thread() -> None:
    machine = _machine(
        "while :; do :; done", limits={**UNBOUNDED_LOOP, "fuel_slice": 10**15, "slice": 10**15}, fuel=10**15
    )
    ended: list[tuple[str, int, dict[str, Any] | None]] = []
    worker = threading.Thread(target=lambda: ended.append(machine.step([])[2]))
    worker.start()
    machine.cancel()
    worker.join()
    assert ended == [("ended", 130, {"kind": "cancelled"})]
    assert machine.step([])[2][0] == "ended"


def test_one_line_spends_the_same_fuel_twice() -> None:
    def spend() -> int:
        machine = _machine("x=0; for i in {1..2000}; do x=$((x + i)); done; echo $x")
        while machine.step([])[2][0] == "running":
            pass
        return machine.fuel_used

    first = spend()
    assert first > 0
    assert spend() == first


def test_a_step_already_running_refuses_a_second() -> None:
    machine = _machine(
        "while :; do :; done", limits={**UNBOUNDED_LOOP, "fuel_slice": 10**15, "slice": 10**15}, fuel=10**15
    )
    together = threading.Barrier(2)
    refused: list[str] = []
    ended: list[str] = []

    def step() -> None:
        together.wait()
        try:
            ended.append(machine.step([])[2][0])
        except RuntimeError as error:
            refused.append(str(error))

    workers = [threading.Thread(target=step) for _ in range(2)]
    for worker in workers:
        worker.start()
    for _ in range(100_000):
        if refused:
            break
        threading.Event().wait(0.001)
    machine.cancel()
    for worker in workers:
        worker.join()
    assert refused == ["a step of this line is already running"]
    assert ended == ["ended"]


@pytest.mark.parametrize(
    ("ended", "kind"),
    [
        ({"kind": "timeout"}, ErrorKind.timeout),
        ({"kind": "cancelled"}, ErrorKind.cancelled),
        ({"kind": "internal", "message": "x"}, ErrorKind.internal),
        ({"kind": "budget", "budget": "memory_bytes", "limit": 1}, ErrorKind.budget_exhausted),
        (None, ErrorKind.internal),
    ],
)
def test_an_ended_line_names_why(ended: dict[str, Any] | None, kind: ErrorKind) -> None:
    assert host_module.ended_fact(ended).kind == kind


# ---------------------------------------------------------------------------
# The deadline bounds the whole call: the queue, each step and each verb
# ---------------------------------------------------------------------------


class _Clock:
    """The monotonic clock every deadline reads, moved only by the test."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 0.0
        monkeypatch.setattr("vfs.deadline.monotonic", lambda: self.now)


def _hops(monkeypatch: pytest.MonkeyPatch, before: Callable[[int], None] = lambda _: None) -> list[int]:
    """Count the line's hops to the pool; ``before`` runs ahead of each, given its number."""
    hops: list[int] = []
    real_hop = host_module.call_offloaded

    async def counted(executor: Any, work: Callable[[], Any]) -> Any:
        hops.append(len(hops))
        before(len(hops))
        return await real_hop(executor, work)

    monkeypatch.setattr(host_module, "call_offloaded", counted)
    return hops


def _answered(monkeypatch: pytest.MonkeyPatch, after: Callable[[str], None]) -> list[str]:
    """Every request the line's host answered, by op; ``after`` runs once each is answered."""
    seen: list[str] = []
    original = host_module._Host.answer

    async def counting(self: Any, op: str, args: dict[str, Any]) -> tuple[str, object]:
        seen.append(op)
        answer = await original(self, op, args)
        after(op)
        return answer

    monkeypatch.setattr(host_module._Host, "answer", counting)
    return seen


def timed_out(result: Run) -> None:
    assert result.success is False
    assert result.exit_code == 124
    assert result.errors[-1].kind == ErrorKind.timeout


async def test_a_deadline_already_past_starts_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    hops = _hops(monkeypatch)
    fs = AsyncVirtualFileSystem()
    result = await run_line(fs, "echo made > /made.txt", ADA, deadline=Deadline(at=-1.0))
    timed_out(result)
    assert (hops, result.statuses, result.stdout) == ([], (), "")
    assert (await fs.stat("/made.txt", authority=SYSTEM)).success is False


async def test_a_deadline_that_passes_in_the_queue_is_cut_when_the_worker_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = _Clock(monkeypatch)

    def queued(hop: int) -> None:
        clock.now = 200.0

    hops = _hops(monkeypatch, queued)
    fs = AsyncVirtualFileSystem()
    result = await run_line(fs, "echo made > /made.txt", ADA, deadline=Deadline(at=100.0))
    timed_out(result)
    assert (hops, result.statuses, result.stderr) == ([0], (), "")
    assert (await fs.stat("/made.txt", authority=SYSTEM)).success is False


def test_a_start_past_its_deadline_is_a_timeout_not_a_fault() -> None:
    with pytest.raises(ValueError, match="deadline") as raised:
        _machine("echo hi", deadline=0.0)
    assert raised.value.args[0] == "timeout"


async def test_no_request_is_dispatched_after_the_deadline_and_a_committed_write_stays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = _Clock(monkeypatch)

    def passed(op: str) -> None:
        if op == "write":
            clock.now = 200.0

    seen = _answered(monkeypatch, passed)
    fs = AsyncVirtualFileSystem()
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))
    line = "echo one > /one; echo two > /two & echo three > /three & wait; echo four > /four"
    result = await run_line(fs, line, ADA, deadline=Deadline(at=100.0))
    timed_out(result)
    assert seen[-1] == "write", "the write that passed the deadline is the last request answered"
    assert seen.count("write") == 1
    made = [(await fs.stat(f"/{name}", authority=SYSTEM)).success for name in ("one", "two", "three", "four")]
    assert made == [True, False, False, False], "the write committed before the stop stays"


async def test_a_verb_awaited_past_the_deadline_is_cancelled_and_ends_the_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settled: list[str] = []

    async def stalled(self: Any, op: str, args: dict[str, Any]) -> tuple[str, object]:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            settled.append(op)
            raise
        return "done", None  # pragma: no cover - the event is never set

    monkeypatch.setattr(host_module._Host, "answer", stalled)
    clock = _Clock(monkeypatch)
    # The start and the slices run with an hour left; from the first step on, a hundredth of a second.
    _hops(monkeypatch, before=lambda hop: setattr(clock, "now", 3599.99) if hop > 1 else None)
    fs = AsyncVirtualFileSystem()
    # The verb never returns, so only the deadline can end this line, however slow its start was.
    result = await run_line(fs, "echo hi; cat /nowhere; echo after", ADA, deadline=Deadline.after(3600.0))
    timed_out(result)
    assert result.stdout == "hi\n", "what the line printed before the stop is kept"
    assert len(settled) == 1, "the verb was cancelled and settled before the line answered"


async def test_a_timeout_a_verb_raises_itself_is_not_the_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    async def failing(self: Any, op: str, args: dict[str, Any]) -> tuple[str, object]:
        raise TimeoutError("the storage's own")

    monkeypatch.setattr(host_module._Host, "answer", failing)
    with pytest.raises(TimeoutError, match="the storage's own"):
        await run_line(AsyncVirtualFileSystem(), "cat /x", ADA)


async def test_a_program_the_host_runs_calls_no_verb_after_the_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _Clock(monkeypatch)
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/d/a.md", content="alpha", parents=True, authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))
    called: list[str] = []
    stat, glob = fs.stat, fs.glob

    async def stat_then_pass(*args: Any, **kwargs: Any) -> Any:
        called.append("stat")
        clock.now = 200.0
        return await stat(*args, **kwargs)

    async def glob_counted(*args: Any, **kwargs: Any) -> Any:
        called.append("glob")  # pragma: no cover - asked only if the deadline is missed
        return await glob(*args, **kwargs)  # pragma: no cover

    monkeypatch.setattr(fs, "stat", stat_then_pass)
    monkeypatch.setattr(fs, "glob", glob_counted)
    result = await run_line(fs, "find /d -name '*.md'", ADA, deadline=Deadline(at=100.0))
    timed_out(result)
    assert called == ["stat"], "find stats its start, and the deadline passed before its glob"


async def test_the_slice_limit_sets_how_often_a_line_hands_back(monkeypatch: pytest.MonkeyPatch) -> None:
    hops = _hops(monkeypatch)
    line = "for i in {1..200}; do :; done; echo done"
    fine = await run_line(AsyncVirtualFileSystem(), line, ADA, limits={"slice": 10})
    small, hops[:] = len(hops), []
    coarse = await run_line(AsyncVirtualFileSystem(), line, ADA, limits={"slice": 10**9})
    assert (fine.stdout, coarse.stdout) == ("done\n", "done\n")
    assert small > len(hops), "a smaller slice hands control back more often"


@pytest.mark.parametrize("fuel", [-1, 1 << 64, 10**30, True, 1.5, "10"])
async def test_a_fuel_that_is_no_count_is_refused_before_anything_starts(
    monkeypatch: pytest.MonkeyPatch, fuel: Any
) -> None:
    hops = _hops(monkeypatch)
    result = await run_line(AsyncVirtualFileSystem(), "echo hi", ADA, fuel=fuel)
    assert (result.success, result.exit_code, hops) == (False, 2, [])
    assert [error.kind for error in result.errors] == [ErrorKind.invalid]
    assert "fuel" in (result.errors[0].message or "")


async def test_the_largest_fuel_is_a_count() -> None:
    result = await run_line(AsyncVirtualFileSystem(), "echo hi", ADA, fuel=(1 << 64) - 1)
    assert (result.stdout, result.exit_code) == ("hi\n", 0)


# ---------------------------------------------------------------------------
# A refused verb reads as the error a Unix tool sees
# ---------------------------------------------------------------------------


async def test_refusals_read_as_unix_errors() -> None:
    fs = await _seeded(seed=True)
    line = (
        "cat docs; cat docs/a.md/x; touch docs/a.md && echo touched; set -C; echo x > docs/a.md; "
        "mkdir docs; rm nope; cp nope x; mv nope x; ls nope; printf '\\377\\376' > bin.dat; wc -c < bin.dat"
    )
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    assert "cat: docs: Is a directory" in result.stderr
    assert "cat: docs/a.md/x: Not a directory" in result.stderr
    assert "touched" in result.stdout
    assert "cannot overwrite existing file" in result.stderr
    assert "mkdir: cannot create directory \u2018docs\u2019: File exists" in result.stderr
    assert result.stdout.endswith("2\n")
    body = frozenset({"content", "data"})
    data = (await fs.read("/work/bin.dat", columns=body, authority=SYSTEM)).rows[0].data
    assert data == b"\xff\xfe"


async def test_a_closed_storage_reads_as_permission_denied() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    ok(await fs.set_posture("/bin", "read", authority=SYSTEM))
    ok(await fs.write(path="/f.txt", content="x", authority=SYSTEM))
    result = await fs.cli("echo y > /g.txt", authority=ADA)
    assert result.exit_code == 1
    assert "Permission denied" in result.stderr or "No such file" in result.stderr


async def test_a_refused_listing_reads_as_its_unix_error() -> None:
    fs = AsyncVirtualFileSystem()
    host = host_module._Host(fs, ADA, 10)
    assert await host.answer("list", {"path": "/missing"}) == ("error", "not_found")
    assert [e.severity for e in host.evidence] == [Severity.warning]


async def test_an_unknown_request_is_unsupported() -> None:
    host = host_module._Host(AsyncVirtualFileSystem(), ADA, 10)
    assert await host.answer("chown", {"path": "/x"}) == ("error", "unsupported")


# ---------------------------------------------------------------------------
# The executable bit: chmod, stat and list
# ---------------------------------------------------------------------------


async def test_chmod_is_one_verb_call_as_the_caller_for_each_operand(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    for name in ("a.sh", "b.sh"):
        ok(await fs.write(path=f"/{name}", content="echo hi\n", authority=ADA))
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    chmod = fs.chmod

    async def spied(*args: Any, **kwargs: Any) -> Rows[Change]:
        calls.append((args, kwargs))
        return await chmod(*args, **kwargs)

    monkeypatch.setattr(fs, "chmod", spied)
    result = await fs.cli("chmod +x /a.sh /b.sh && test -x /a.sh && echo yes", authority=ADA)
    assert (result.stdout, result.stderr) == ("yes\n", "")
    assert calls == [
        (("/a.sh",), {"executable": True, "authority": ADA}),
        (("/b.sh",), {"executable": True, "authority": ADA}),
    ]
    assert (await fs.stat("/b.sh", authority=SYSTEM)).one().executable is True


async def test_a_chmod_of_a_directory_is_done() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/d", authority=ADA))
    host = host_module._Host(fs, ADA, 10)
    assert await host.answer("chmod", {"path": "/d", "executable": True}) == ("done", None)
    assert host.evidence == []


async def test_rmdir_removes_an_empty_directory_and_keeps_a_full_one_as_a_named_caller() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/w/empty", parents=True, authority=ADA))
    ok(await fs.write(path="/w/full/kept.txt", content="x", parents=True, authority=ADA))
    line = await fs.cli("rmdir /w/empty /w/full; echo st=$?; ls /w /w/full", authority=ADA)
    assert line.stdout == "st=1\n/w:\nfull\n\n/w/full:\nkept.txt\n"
    assert line.stderr == "rmdir: failed to remove '/w/full': Directory not empty\n"
    assert (await fs.read("/w/full/kept.txt", authority=ADA)).one().content == "x"


async def test_a_refused_chmod_reads_as_its_unix_error() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/theirs.sh", content="x", authority=SYSTEM))
    ok(await fs.set_posture("/", "read", authority=SYSTEM))
    host = host_module._Host(fs, ADA, 10)
    assert await host.answer("chmod", {"path": "/missing", "executable": True}) == ("error", "not_found")
    assert await host.answer("chmod", {"path": "/theirs.sh", "executable": True}) == ("error", "permission_denied")
    line = await fs.cli("chmod +x /theirs.sh /missing", authority=ADA)
    assert line.stderr == (
        "chmod: changing permissions of '/theirs.sh': Operation not permitted\n"
        "chmod: cannot access '/missing': No such file or directory\n"
    )
    assert line.exit_code == 1


async def test_a_chmod_where_the_storage_keeps_no_bit_is_unsupported() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.mkdir("/m", authority=SYSTEM))
    await fs.add_mount(InMemoryStorage(), "/m", deny_ops=("chmod",))
    ok(await fs.write(path="/m/f.sh", content="x", authority=SYSTEM))
    host = host_module._Host(fs, ADA, 10)
    assert await host.answer("chmod", {"path": "/m/f.sh", "executable": True}) == ("error", "unsupported")
    line = await fs.cli("chmod +x /m/f.sh; test -x /m/f.sh || echo no", authority=ADA)
    assert (line.stdout, line.stderr) == ("no\n", "chmod: changing permissions of '/m/f.sh': Operation not supported\n")


async def test_stat_and_list_replies_carry_the_bit() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/d/s.sh", content="echo hi\n", executable=True, parents=True, authority=SYSTEM))
    ok(await fs.write(path="/d/p.txt", content="x", authority=SYSTEM))
    host = host_module._Host(fs, SYSTEM, 10)
    assert (await _stat_reply(host, "/d/s.sh"))[:3] == ("file", 8, True)
    assert (await _stat_reply(host, "/d/s.sh"))[4:] == (True, True)
    assert (await _stat_reply(host, "/d/p.txt"))[:3] == ("file", 1, False)
    assert (await _stat_reply(host, "/d"))[:3] == ("directory", 0, False)
    assert await host.answer("list", {"path": "/d"}) == (
        "entries",
        ([("p.txt", "file", False, True, True), ("s.sh", "file", True, True, True)], None),
    )
    ok(await fs.set_posture("/", "list", authority=SYSTEM))
    bare = host_module._Host(fs, ADA, 10)
    assert (await _stat_reply(bare, "/d/s.sh"))[:3] == ("file", 0, False)
    assert (await _stat_reply(bare, "/d/s.sh"))[4:] == (False, False), "a list-only caller may neither read nor write"
    assert await bare.answer("list", {"path": "/d"}) == (
        "entries",
        ([("p.txt", "file", False, False, False), ("s.sh", "file", False, False, False)], None),
    )


async def _stat_reply(host: Any, path: str) -> tuple[Any, ...]:
    """The fields of a ``stat`` reply; the last is the time, which no test fixes."""
    kind, reply = await host.answer("stat", {"path": path})
    assert kind == "stat"
    assert isinstance(reply, tuple)
    return reply


@pytest.mark.parametrize(
    "limits", [{"memory_byte": 10}, {"memory_bytes": -1}, {"memory_bytes": 2**70}, {"memory_bytes": "10"}]
)
async def test_an_unknown_or_negative_budget_fails_the_call(limits: dict[str, int]) -> None:
    result = await run_line(AsyncVirtualFileSystem(), "echo hi", ADA, limits=limits)
    assert result.errors[0].kind == ErrorKind.invalid
    assert result.exit_code == 2


def test_the_module_memory_limit_ends_the_line_and_not_the_process() -> None:
    machine = _machine(
        "x=a; while :; do x=$x$x; done", limits={"memory_bytes": 1 << 30, "module_memory_bytes": 32 << 20}
    )
    while (status := machine.step([])[2])[0] == "running":
        pass
    assert status == ("ended", 137, {"kind": "budget", "budget": "module_memory_bytes", "limit": 33554432})


def test_shell_machine_rejects_short_or_unknown_reply_shapes() -> None:
    machine = _machine("test -e /a")
    _, requests, _, _ = machine.step([])
    key = requests[0][0]
    with pytest.raises((TypeError, ValueError)):
        machine.step([(key, "stat", ("file", 0))])
    with pytest.raises(ValueError, match="host error"):
        machine.step([(key, "error", "bogus_error")])
    with pytest.raises(ValueError, match="entry kind"):
        machine.step([(key, "stat", ("symlink", 0, False, None, True, True))])


def test_values_that_are_not_functions_of_the_line() -> None:
    assert host_module._value("time")[0] == "text"
    assert 0 <= int(str(host_module._value("random")[1])) < 32768
    assert host_module._value("other") == ("error", "unsupported")


# ---------------------------------------------------------------------------
# The result of a line
# ---------------------------------------------------------------------------

FUEL = 400_000_000
"""Instructions enough to start a line and run a few thousand steps of it, and no more."""


async def test_a_verb_refused_inside_a_line_is_a_warning_and_the_line_runs() -> None:
    result = await AsyncVirtualFileSystem().cli("cat /nope | wc -l", authority=ADA)
    assert result.success is True
    assert result.stdout == "0\n"
    assert result.exit_code == 0
    assert result.statuses == ((1, 0),)
    assert [(e.kind, e.severity) for e in result.errors] == [(ErrorKind.not_found, Severity.warning)]


async def test_each_top_level_pipeline_that_ran_is_one_entry_of_statuses() -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.cli("false; true | false; false && true", authority=ADA)).statuses == ((1,), (0, 1), (1,))
    looped = await fs.cli("for i in {1..1000}; do false | true; done", authority=ADA)
    assert looped.statuses == ((1, 0),)


async def test_a_line_a_wall_stopped_keeps_the_statuses_before_it() -> None:
    line = "true | false; while :; do :; done"
    stopped = await run_line(AsyncVirtualFileSystem(), line, ADA, limits={"loop_iterations": 1 << 40}, fuel=FUEL)
    assert stopped.success is False
    assert stopped.errors[-1].data == {"limit": "fuel"} or "fuel" in (stopped.errors[-1].message or "")
    assert stopped.statuses == ((0, 1),)


async def test_a_program_vfs_refuses_is_a_warning_and_its_own_exit_is_none() -> None:
    result = await AsyncVirtualFileSystem().cli("curl http://x; echo y | grep -q x; false", authority=ADA)
    assert result.success is True
    assert result.statuses == ((126,), (0, 1), (1,))
    assert [(e.kind, e.severity) for e in result.errors] == [(ErrorKind.unsupported, Severity.warning)]


async def test_a_refusal_repeated_in_a_loop_is_kept_once() -> None:
    line = "for i in {1..300}; do cat /nope; done 2>/dev/null"
    result = await run_line(AsyncVirtualFileSystem(), line, ADA, deadline=Deadline.never())
    assert [e.kind for e in result.errors] == [ErrorKind.not_found]


async def test_the_facts_a_line_keeps_are_bounded_and_the_rest_counted() -> None:
    refusals = 3 * host_module.LINE_FACTS
    line = f"for i in {{1..{refusals}}}; do cat /nope$i; done 2>/dev/null"
    result = await run_line(AsyncVirtualFileSystem(), line, ADA, deadline=Deadline.never())
    assert len(result.errors) == host_module.LINE_FACTS + 1
    rollup = result.errors[-1]
    assert (rollup.kind, rollup.severity) == (ErrorKind.truncated, Severity.warning)
    assert rollup.data == {"vfs.rollup": {"count": refusals - host_module.LINE_FACTS, "sources": []}}
    assert result.success is True


async def test_every_line_result_names_its_call() -> None:
    fs = AsyncVirtualFileSystem()
    results = [
        await fs.cli("echo hi", authority=ADA),
        await fs.cli("if", authority=ADA),
        await fs.cli("echo hi", authority=SYSTEM),
        await run_line(fs, "echo hi", ADA, limits={"nope": 1}),
        await (await fs.session(authority=ADA)).cli("if"),
    ]
    assert [r.ops for r in results] == [("cli",)] * 5
    assert [r.success for r in results] == [True, False, False, False, False]
    assert all(r.exit_code == 2 for r in results[1:])


async def test_a_line_result_crosses_the_wire_whole() -> None:
    result = await AsyncVirtualFileSystem().cli("echo out; echo err >&2; cat /nope; false | true", authority=ADA)
    back = Run.from_payload(result.to_payload(), strict=True)
    assert type(back) is Run
    assert back == result
    assert back.statuses == ((0,), (0,), (1,), (1, 0))


async def test_cli_and_exec_answer_with_one_type() -> None:
    """Breaks if either front answers with a type of its own, or ``exec`` fills what only a line has."""
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(RunnerStorage(answer=Run(ops=("exec",), stdout="ran\n", exit_code=3)), "/tools")
    line = await fs.cli("false | true; echo hi", authority=ADA)
    thing = await fs.exec("/tools/x", authority=ADA)
    assert type(line) is type(thing) is Run
    assert (line.ops, line.stdout, line.exit_code, line.statuses) == (("cli",), "hi\n", 0, ((1, 0), (0,)))
    assert line.fuel_used > 0
    assert (thing.ops, thing.stdout, thing.exit_code, thing.statuses, thing.fuel_used) == (("exec",), "ran\n", 3, (), 0)


async def test_a_line_result_rolled_up_at_the_wire_keeps_what_the_line_printed() -> None:
    result = await AsyncVirtualFileSystem().cli("echo out; cat /a /b /c; false | true", authority=ADA)
    payload = result.to_payload(max_errors=1)
    assert (payload["stdout"], payload["exit_code"], payload["statuses"]) == ("out\n", 0, [[0], [1], [1, 0]])
    assert len(payload["errors"]) == 2


async def test_a_line_result_prints_its_output_then_its_facts() -> None:
    result = await AsyncVirtualFileSystem().cli("echo out; echo err >&2; cat /nope", authority=ADA)
    text = str(result)
    assert text.startswith("out\nerr\ncat: /nope: No such file or directory\n")
    assert "WARNING" in text.split("\n\n")[-1] and "(no rows)" not in text
    assert str(await AsyncVirtualFileSystem().cli("echo hi", authority=ADA)) == "hi\n"
    with pytest.raises(TypeError):
        result.to_str(projection="path")  # ty: ignore[invalid-argument-type]


async def test_a_line_result_under_a_budget_cuts_its_output_by_lines_and_keeps_its_facts() -> None:
    """Breaks if a line's text is cut inside a printed line, or its facts are dropped to fit."""
    line = 'for ((i=1;i<=1000;i++)); do echo "line $i"; done; cat /nope'
    result = await AsyncVirtualFileSystem().cli(line, authority=ADA)
    text = result.to_str(budget=500)
    kept = "".join(f"line {i}\n" for i in range(1, 31))
    marker = (
        "[output truncated: 8662 characters removed, 970 rows remaining; "
        "nothing was saved: narrow the command or redirect it to a file]"
    )
    whole = str(result)
    facts = whole.split("\n\n")[-1]
    assert text == f"{kept}{marker}\ncat: /nope: No such file or directory\n\n{facts}"
    assert len(text) == 498
    assert result.stdout.count("\n") == 1_000
    assert whole == f"{result.stdout}cat: /nope: No such file or directory\n\n{facts}"
    assert facts.startswith("WARNING /nope: Not found") and len(whole) == 9_032


# ---------------------------------------------------------------------------
# The session and the sync facade
# ---------------------------------------------------------------------------


async def test_a_session_runs_a_line_as_its_authority() -> None:
    fs = AsyncVirtualFileSystem()
    session = await fs.session(authority=ADA)
    assert (await session.cli("echo $((6 * 7))")).stdout == "42\n"


def test_the_sync_facade_runs_a_line() -> None:
    with VirtualFileSystem() as fs:
        assert fs.cli("printf '%s\\n' a b | wc -l", authority=ADA).stdout == "2\n"
        session = fs.session(authority=ADA)
        assert session.cli("echo hi", stdin=b"").stdout == "hi\n"


def test_a_closed_facade_answers_a_line_with_a_classified_refusal() -> None:
    fs = VirtualFileSystem()
    session = fs.session(authority=ADA)
    fs.close()
    closed_facade = fs.cli("echo hi", authority=ADA)
    assert session.cli("echo hi") == closed_facade
    assert closed_facade.ops == ("cli",)
    assert closed_facade.errors[0].kind == ErrorKind.backend_unavailable
    assert closed_facade.success is False
    assert closed_facade.exit_code == 2


async def test_an_empty_or_dot_operand_removes_nothing_through_the_router() -> None:
    fs = await _seeded(seed=False)
    ok(await fs.write(path="/work/sub/a.txt", content="a\n", parents=True, authority=SYSTEM))
    line = 'X=; rm -rf "$X"; rm -rf .; rm -rf ..; rm -rf ../sub/.; echo st=$?'
    result = await fs.cli(line, cwd="/work/sub", authority=ADA)
    assert result.stdout == "st=1\n"
    assert (await fs.read("/work/sub/a.txt", authority=SYSTEM)).success


async def test_a_sandboxed_sed_writes_no_file_through_the_router() -> None:
    fs = await _seeded(seed=False)
    ok(await fs.write(path="/work/f.txt", content="a\n", authority=SYSTEM))
    result = await fs.cli("sed --sandbox 'w /work/out' /work/f.txt; echo st=$?", authority=ADA)
    assert result.stdout == "st=1\n"
    assert not (await fs.stat("/work/out", authority=SYSTEM)).rows


async def test_each_verb_of_a_line_is_a_step_with_via() -> None:
    seen: list[Step] = []

    @policy
    async def record(step: Step) -> Decision:
        seen.append(step)
        return Decision.allow()

    fs = await _seeded(seed=False)
    ok(await fs.write(path="/a", content="hello\n", authority=SYSTEM))
    ok(await fs.write(path="/c", content="bye\n", authority=SYSTEM))
    fs.add_policy(record)

    line = "cat /a; echo x > /b; rm /c"
    result = await fs.cli(line, authority=ADA)
    assert result.exit_code == 0
    assert [s.verb for s in seen] == ["stat", "read", "stat", "stat", "write", "stat", "delete"]
    assert all(s.via == Line(text=line, cwd="/") for s in seen)

    seen.clear()
    await fs.read("/a", authority=ADA)
    assert len(seen) == 1 and seen[0].via is None


async def test_a_line_is_shown_to_no_policy_itself() -> None:
    calls = 0

    @policy
    async def count(step: Step) -> Decision:
        nonlocal calls
        calls += 1
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[count])
    result = await fs.cli("echo hi", authority=ADA)
    assert result.exit_code == 0 and result.stdout == "hi\n"
    assert calls == 0


async def test_a_denied_step_fails_as_a_command() -> None:
    @policy
    async def block_contracts(step: ReadStep) -> Decision:
        if step.touches("/contracts"):
            return Decision.deny("no peeking")
        return Decision.allow()

    fs = await _seeded(seed=False)
    ok(await fs.write(path="/contracts/a", content="secret\n", parents=True, authority=SYSTEM))
    fs.add_policy(block_contracts)

    result = await fs.cli("cat /contracts/a || echo fallback", authority=ADA)
    assert result.exit_code == 0
    assert result.stdout == "fallback\n"
    assert "Permission denied" in result.stderr
    assert any(e.kind is ErrorKind.policy_denied for e in result.errors)


@pytest.mark.parametrize("mount", ["/vault", "/vault/deep"])
@pytest.mark.parametrize("line", ["cat {address}", "head -c 6 {address}"])
async def test_a_trash_address_on_a_mount_is_denied_as_its_original_path(mount: str, line: str) -> None:
    @policy
    async def block_contracts(step: ReadStep) -> Decision:
        if step.touches(f"{mount}/contracts"):
            return Decision.deny("no peeking")
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[block_contracts])
    for point in ("/vault", "/vault/deep"):
        await fs.add_mount(InMemoryStorage(), point, authority=SYSTEM)
        ok(await fs.set_posture(point, "read_write", authority=SYSTEM))
    ok(await fs.write(path=f"{mount}/contracts/old.md", content="SECRET\n", parents=True, authority=SYSTEM))
    ok(await fs.delete(f"{mount}/contracts/old.md", authority=SYSTEM))

    result = await fs.cli(line.format(address=f"/trash{mount}/contracts/old.md"), authority=ADA)
    assert result.exit_code == 1 and result.stdout == ""
    assert "Permission denied" in result.stderr
    assert any(e.kind is ErrorKind.policy_denied for e in result.errors)


@pytest.mark.parametrize("mount", ["", "/vault"])
@pytest.mark.parametrize("line", ["ls {root}", "find {root}"])
async def test_a_listing_of_a_bare_trash_root_is_denied_as_the_same_listing_of_the_mounts_root(
    mount: str, line: str
) -> None:
    @policy
    async def block_contracts(step: Step) -> Decision:
        if step.touches(f"{mount}/contracts"):
            return Decision.deny("no peeking")
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[block_contracts])
    await fs.add_mount(InMemoryStorage(), "/vault", authority=SYSTEM)
    ok(await fs.set_posture("/vault", "read_write", authority=SYSTEM))
    ok(await fs.write(path=f"{mount}/contracts/old.md", content="SECRET\n", parents=True, authority=SYSTEM))
    ok(await fs.delete(f"{mount}/contracts/old.md", authority=SYSTEM))

    at_root = await fs.cli(line.format(root=mount or "/"), authority=ADA)
    at_trash = await fs.cli(line.format(root=f"/trash{mount}"), authority=ADA)
    for result in (at_root, at_trash):
        assert result.exit_code != 0 and result.stdout == ""
        assert [e.kind for e in result.errors] == [ErrorKind.policy_denied]
    assert at_trash.exit_code == at_root.exit_code


@pytest.mark.parametrize("mount", ["", "/vault"])
@pytest.mark.parametrize("line", ["ls {root}", "find {root}"])
async def test_a_listing_of_a_bare_trash_root_with_no_policy_names_the_deleted_file(mount: str, line: str) -> None:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/vault", authority=SYSTEM)
    ok(await fs.set_posture("/vault", "read_write", authority=SYSTEM))
    ok(await fs.write(path=f"{mount}/contracts/old.md", content="SECRET\n", parents=True, authority=SYSTEM))
    ok(await fs.delete(f"{mount}/contracts/old.md", authority=SYSTEM))

    result = await fs.cli(line.format(root=f"/trash{mount}"), authority=ADA)
    assert result.exit_code == 0
    assert "old.md" in result.stdout


_PIXEL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
_PIXEL_PNG_MODIFIED = _PIXEL_PNG + b"MODIFIED"


async def _terminal_capture_fs() -> AsyncVirtualFileSystem:
    fs = await _seeded(seed=False)
    ok(await fs.write(path="/notes/pixel.png", data=_PIXEL_PNG, parents=True, authority=SYSTEM))
    ok(await fs.write(path="/notes/text.txt", content="hello\n", authority=SYSTEM))
    return fs


async def test_terminal_capture_reuses_the_authorized_open(monkeypatch: pytest.MonkeyPatch) -> None:
    assert len(_PIXEL_PNG) == 68
    fs = await _terminal_capture_fs()
    try:
        read_calls = 0
        mutate_after_first = False
        orig_read = fs.read

        async def spy_read(*args: Any, **kwargs: Any) -> Any:
            nonlocal read_calls, mutate_after_first
            read_calls += 1
            res = await orig_read(*args, **kwargs)
            if mutate_after_first:
                mutate_after_first = False
                ok(await fs.write(path="/notes/pixel.png", data=_PIXEL_PNG_MODIFIED, authority=SYSTEM))
            return res

        monkeypatch.setattr(fs, "read", spy_read)
        plain = await fs.cli("cat /notes/pixel.png", authority=ADA)
        assert plain.exit_code == 0 and read_calls == 1

        read_calls = 0
        mutate_after_first = True
        with capture_terminal_file(max_bytes=68) as cap_exact:
            captured = await fs.cli("cat /notes/pixel.png", authority=ADA)
        assert captured.exit_code == 0
        assert read_calls == 1, "capture must reuse the single authorized open with zero extra reads"
        assert cap_exact.row is not None
        assert cap_exact.row.version == 1
        assert cap_exact.row.data == _PIXEL_PNG
        assert cap_exact.wire_stdout == "[binary /notes/pixel.png image/png 68B v1]\n"
        assert (await orig_read("/notes/pixel.png", authority=SYSTEM)).rows[0].version == 2
        assert active_capture() is None
    finally:
        await fs.close()


async def test_terminal_capture_over_budget_keeps_metadata_only() -> None:
    fs = await _terminal_capture_fs()
    try:
        with capture_terminal_file(max_bytes=67) as cap_meta:
            res_meta = await fs.cli("cat /notes/pixel.png", authority=ADA)
        assert res_meta.exit_code == 0
        assert cap_meta.row is not None
        assert cap_meta.row.data is None and "data" not in cap_meta.row.populated
        assert cap_meta.row.size_bytes == 68 and cap_meta.row.version == 1
        assert cap_meta.wire_stdout == "[binary /notes/pixel.png image/png 68B v1]\n"
    finally:
        await fs.close()


async def test_terminal_capture_ignores_text_files() -> None:
    fs = await _terminal_capture_fs()
    try:
        with capture_terminal_file(max_bytes=1024) as cap_text:
            res_text = await fs.cli("cat /notes/text.txt", authority=ADA)
        assert res_text.exit_code == 0 and res_text.stdout == "hello\n"
        assert cap_text.row is None and cap_text.wire_stdout is None
    finally:
        await fs.close()


async def test_terminal_capture_separates_prefix_without_newline() -> None:
    fs = await _terminal_capture_fs()
    try:
        with capture_terminal_file(max_bytes=1024) as cap_prefix:
            res_prefix = await fs.cli("printf hi; cat /notes/pixel.png", authority=ADA)
        assert res_prefix.exit_code == 0
        assert cap_prefix.row is not None
        assert cap_prefix.wire_stdout == "hi\n[binary /notes/pixel.png image/png 68B v1]\n"
    finally:
        await fs.close()


async def test_terminal_capture_isolates_nested_policy_cli() -> None:
    fs = await _terminal_capture_fs()
    try:
        nested_seen: list[Any] = []

        @policy
        async def nested_probe(step: Step) -> Decision:
            if step.verb == "read" and step.touches("/notes/pixel.png") and not nested_seen:
                nested_seen.append(active_capture())
                await fs.cli("cat /notes/text.txt", authority=ADA)
            return Decision.allow()

        fs.add_policy(nested_probe)
        with capture_terminal_file(max_bytes=1024) as cap_outer:
            await fs.cli("cat /notes/pixel.png", authority=ADA)
        assert nested_seen == [None]
        assert cap_outer.row is not None and cap_outer.row.data == _PIXEL_PNG
    finally:
        await fs.close()


async def test_terminal_capture_isolates_concurrent_tasks() -> None:
    fs = await _terminal_capture_fs()
    try:

        async def run_one(line: str, cap_limit: int) -> tuple[Any, Any]:
            with capture_terminal_file(max_bytes=cap_limit) as cap:
                await fs.cli(line, authority=ADA)
                return cap.row, cap.wire_stdout

        (row_a, wire_a), (row_b, wire_b) = await asyncio.gather(
            run_one("cat /notes/pixel.png", 68),
            run_one("cat /notes/text.txt", 68),
        )
        assert row_a is not None and row_a.data == _PIXEL_PNG and wire_a is not None
        assert row_b is None and wire_b is None
    finally:
        await fs.close()


async def test_terminal_capture_resets_context_on_cancellation() -> None:
    fs = await _terminal_capture_fs()
    try:

        async def run_cancelled() -> None:
            with capture_terminal_file(max_bytes=1024):
                await fs.cli("sleep 5", authority=ADA)

        cancel_task = asyncio.create_task(run_cancelled())
        await asyncio.sleep(0)
        cancel_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancel_task
        assert active_capture() is None
    finally:
        await fs.close()


async def test_terminal_capture_discards_when_output_budget_ends_line() -> None:
    fs = await _terminal_capture_fs()
    try:
        with capture_terminal_file(max_bytes=1024) as cap_ended:
            ended = await fs.cli("cat /notes/pixel.png", limits={"output_bytes": 10}, authority=ADA)
        assert not ended.success and cap_ended.row is None and cap_ended.wire_stdout is None
    finally:
        await fs.close()


async def test_terminal_capture_eviction_reread_conflict_discards_open() -> None:
    fs = await _terminal_capture_fs()
    try:
        cap_evict = TerminalCapture(max_bytes=1024)
        cache = OpenFileCache(fs, ADA, RefusalLog(), max_bytes=10, capture=cap_evict)
        assert (await cache.read("/notes/pixel.png", "0#0", 0, 10, terminal=True))[0] == "data"
        assert cap_evict.get("0#0") is not None
        # Force eviction of /notes/pixel.png by reading another file, then overwrite it.
        assert (await cache.read("/notes/text.txt", "0#1", 0, 1, terminal=False))[0] == "data"
        ok(await fs.write(path="/notes/pixel.png", data=_PIXEL_PNG_MODIFIED, authority=SYSTEM))
        conflict = await cache.read("/notes/pixel.png", "0#0", 10, 10, terminal=True)
        assert conflict == ("error", "invalid")
        assert cap_evict.get("0#0") is None
    finally:
        await fs.close()


async def test_terminal_capture_missing_read_discards_safely() -> None:
    fs = await _terminal_capture_fs()
    try:
        cap_evict = TerminalCapture(max_bytes=1024)
        cache = OpenFileCache(fs, ADA, RefusalLog(), max_bytes=10, capture=cap_evict)
        assert (await cache.read("/notes/missing.bin", "0#2", 0, 10, terminal=True))[0] == "error"
        cap_evict.discard_open("0#missing")
    finally:
        await fs.close()


def test_finalize_terminal_capture_ignores_missing_span() -> None:
    cap = TerminalCapture(max_bytes=1024)
    host_module._finalize_terminal_capture(cap, None, bytearray(b"abc"))
    assert cap.row is None


def test_finalize_terminal_capture_ignores_text_row() -> None:
    cap = TerminalCapture(max_bytes=1024)
    text_row = EntryRow.model_validate(
        {"path": VfsPath("/a.txt"), "kind": "file", "source": "text", "content": "abc", "populated": {"source"}}
    )
    cap.record("k1", text_row)
    host_module._finalize_terminal_capture(cap, ("k1", 0, 3), bytearray(b"abc"))
    assert cap.row is None


@pytest.mark.parametrize(
    ("span", "stdout_bytes"),
    [
        ((0, 3), b"abcd"),
        ((1, 4), b"abcd"),
        ((0, 4), b"wxyz"),
    ],
    ids=["out_of_bounds", "length_mismatch", "byte_mismatch"],
)
def test_finalize_terminal_capture_rejects_mismatched_span(
    span: tuple[int, int],
    stdout_bytes: bytes,
) -> None:
    cap = TerminalCapture(max_bytes=1024)
    bin_row = EntryRow.model_validate(
        {
            "path": VfsPath("/a.png"),
            "kind": "file",
            "source": "bytes",
            "data": b"abcd",
            "size_bytes": 4,
            "version": 1,
            "populated": {"path", "kind", "source", "data", "size_bytes", "version"},
        }
    )
    cap.record("k", bin_row)
    host_module._finalize_terminal_capture(cap, ("k", span[0], span[1]), bytearray(stdout_bytes))
    assert cap.row is None


async def test_shell_cp_across_mounts_and_exdev_for_mv_and_cp_r() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(InMemoryStorage(), "/a", authority=SYSTEM)
    await fs.add_mount(InMemoryStorage(), "/b", authority=SYSTEM)
    ok(await fs.write(path="/a/run.sh", content="#!/bin/sh\necho hi\n", executable=True, authority=SYSTEM))
    ok(await fs.write(path="/a/dir/f.txt", content="inside\n", parents=True, authority=SYSTEM))

    # cp file across mounts succeeds and preserves +x on new file.
    cp_ok = await fs.cli("cp /a/run.sh /b/run.sh", authority=ADA)
    assert cp_ok.exit_code == 0, cp_ok.stderr
    assert (await fs.read("/b/run.sh", authority=SYSTEM)).rows[0].content == "#!/bin/sh\necho hi\n"
    assert (await fs.stat("/b/run.sh", authority=SYSTEM)).rows[0].executable is True

    # mv across mounts fails exit 1 with EXDEV ("Invalid cross-device link").
    mv_xdev = await fs.cli("mv /a/run.sh /b/moved.sh", authority=ADA)
    assert mv_xdev.exit_code == 1
    assert "Invalid cross-device link" in mv_xdev.stderr

    # cp -r directory across mounts fails exit 1 with EXDEV ("Invalid cross-device link").
    cp_dir = await fs.cli("cp -r /a/dir /b/dir", authority=ADA)
    assert cp_dir.exit_code == 1
    assert "Invalid cross-device link" in cp_dir.stderr
    await fs.close()


async def test_shell_mv_and_cp_overwrite_by_default_and_respect_n_and_f() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/src.txt", content="from-src\n", authority=SYSTEM))
    ok(await fs.write(path="/dst.txt", content="old-dst\n", authority=SYSTEM))

    # cp -n does not clobber existing destination.
    no_clobber_cp = await fs.cli("cp -n /src.txt /dst.txt", authority=ADA)
    assert no_clobber_cp.exit_code == 0, no_clobber_cp.stderr
    assert (await fs.read("/dst.txt", authority=SYSTEM)).rows[0].content == "old-dst\n"

    # cp overwrites existing destination by default, archiving old body in version history.
    cp_over = await fs.cli("cp /src.txt /dst.txt", authority=ADA)
    assert cp_over.exit_code == 0, cp_over.stderr
    assert (await fs.read("/dst.txt", authority=SYSTEM)).rows[0].content == "from-src\n"
    assert len((await fs.versions("/dst.txt", authority=SYSTEM)).rows) == 2

    # cp --force does not cancel -n in GNU coreutils (unlike mv -n -f below).
    ok(await fs.write(path="/src2.txt", content="forced\n", authority=SYSTEM))
    cp_force = await fs.cli("cp -n --force /src2.txt /dst.txt", authority=ADA)
    assert cp_force.exit_code == 0, cp_force.stderr
    assert (await fs.read("/dst.txt", authority=SYSTEM)).rows[0].content == "from-src\n"

    # mv -n does not clobber; mv -n -f and plain mv overwrite keeping displaced file in trash!
    ok(await fs.write(path="/m1.txt", content="moved1\n", authority=SYSTEM))
    ok(await fs.write(path="/m2.txt", content="moved2\n", authority=SYSTEM))
    ok(await fs.write(path="/target.txt", content="displaced\n", authority=SYSTEM))

    mv_n = await fs.cli("mv -n /m1.txt /target.txt", authority=ADA)
    assert mv_n.exit_code == 0, mv_n.stderr
    assert (await fs.read("/target.txt", authority=SYSTEM)).rows[0].content == "displaced\n"
    assert (await fs.stat("/m1.txt", authority=SYSTEM)).success is True

    mv_over = await fs.cli("mv /m1.txt /target.txt", authority=ADA)
    assert mv_over.exit_code == 0, mv_over.stderr
    assert (await fs.read("/target.txt", authority=SYSTEM)).rows[0].content == "moved1\n"
    assert (await fs.read("/trash/target.txt", authority=SYSTEM)).rows[0].content == "displaced\n"

    mv_nf = await fs.cli("mv -n -f /m2.txt /target.txt", authority=ADA)
    assert mv_nf.exit_code == 0, mv_nf.stderr
    assert (await fs.read("/target.txt", authority=SYSTEM)).rows[0].content == "moved2\n"
    await fs.close()


# ---------------------------------------------------------------------------
# A line run through a session is told its folder
# ---------------------------------------------------------------------------


async def test_a_line_through_a_session_finds_its_folder_in_tmpdir() -> None:
    fs = AsyncVirtualFileSystem()
    session = await fs.session("c", principal="ada")

    told = await session.cli('echo "$TMPDIR"; echo kept > "$TMPDIR/out.txt"; cat "$TMPDIR/out.txt"')
    own = await run_line(fs, 'echo "$TMPDIR"', session.authority, env=[("TMPDIR", "/elsewhere")])

    assert (told.stdout, told.exit_code) == ("/tmp/ada/c\nkept\n", 0), told.stderr
    assert own.stdout == "/elsewhere\n"


async def test_a_line_with_no_session_has_no_tmpdir() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.session("c", principal="ada")

    told = await fs.cli('echo "[$TMPDIR]"', authority=ADA)

    assert told.stdout == "[]\n"


# ---------------------------------------------------------------------------
# A line's HOME is its caller's home
# ---------------------------------------------------------------------------

PAIR = Authority.on_behalf_of({Principal("ann"), Principal("ben")}, actor=Principal("bot", kind="service"))


async def test_a_lines_home_is_its_callers_and_is_made_by_the_first_write_beneath_it() -> None:
    fs = AsyncVirtualFileSystem()

    told = await fs.cli('echo "$HOME"; cd ~ && pwd', authority=ADA)
    assert (told.stdout, told.exit_code) == ("/home/ada\n/home/ada\n", 0), told.stderr
    assert (await fs.stat("/home/ada", authority=SYSTEM)).success is False

    wrote = await fs.cli("echo x > ~/notes.md; cat ~/notes.md", authority=ADA)
    assert (wrote.stdout, wrote.exit_code) == ("x\n", 0), wrote.stderr
    assert ok(await fs.stat("/home/ada", authority=SYSTEM)).one().kind == "directory"


async def test_a_caller_with_no_home_and_a_file_system_that_keeps_none_have_home_at_the_root() -> None:
    fs, plain = AsyncVirtualFileSystem(), AsyncVirtualFileSystem(homes=False)

    assert (await fs.cli('echo "$HOME"', authority=PAIR)).stdout == "/\n"
    assert (await plain.cli('echo "$HOME"', authority=ADA)).stdout == "/\n"


async def test_a_home_an_env_names_is_replaced_by_the_callers() -> None:
    fs = AsyncVirtualFileSystem()

    handed = await run_line(fs, 'echo "$HOME"', ADA, env=[("HOME", "/x"), ("PATH", "/bin")])
    tool = await fs._tool_cli('echo "$HOME"', env={"HOME": "/x"}, authority=ADA)

    assert handed.stdout == "/home/ada\n"
    assert tool.stdout == "/home/ada\n"
    given = host_module._with_home([("HOME", "/x"), ("PATH", "/bin"), ("HOME", "/y")], fs, ADA)
    assert given == [("PATH", "/bin"), ("HOME", "/home/ada")], "the machine is handed one HOME, the caller's"


async def test_a_session_keeps_no_home_and_finds_the_callers_again_on_its_next_line() -> None:
    fs = AsyncVirtualFileSystem()
    session = await fs.session("c", principal="ada")

    moved = await session.cli('export HOME=/x; echo "$HOME"')
    again = await session.cli('echo "$HOME"')
    stored = ShellState("/", (("HOME", "/"), ("PATH", "/bin")))
    old, end = await host_module.run_session_cli(fs, 'echo "$HOME"', ADA, fs._lines, state=stored)

    assert (moved.stdout, again.stdout) == ("/x\n", "/home/ada\n")
    assert old.stdout == "/home/ada\n"
    assert end is not None and "HOME" not in dict(end.env)
