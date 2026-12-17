"""The shell's own words and bash's builtins in ``/bin``: listed, read as their manuals, run by ``exec``, and held.

Every caller but the system, named or not, holds a word vfs ships by the rung the posture and the
grants give it at the word's path, as it holds a host's tool, and runs it at ``read``.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any, cast

import pytest

from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Decision,
    InMemoryStorage,
    Principal,
    VirtualFileSystem,
    policy,
    tool,
)
from vfs.deadline import Deadline, exec_depth
from vfs.native import extension
from vfs.paths import Path
from vfs.results import ErrorKind, Outcome, Rows, Rungs, SavedStream
from vfs.results.execution import REPLY_CHARACTERS
from vfs.shell import run_line
from vfs.shell.budgets import DEADLINE_STATUS
from vfs.shell.host import _word_tables, library_programs
from vfs.shell.manuals import SPELLINGS
from vfs.shell.programs import PROGRAMS
from vfs.steps import ExecStep
from vfs.storage import TransportError
from vfs.storage.grants import Posture
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Sequence

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
ANON = Authority.anonymous()

WORDS = sorted({*library_programs(), *PROGRAMS, *SPELLINGS})
BUILTINS = sorted(set(extension().SHELL_BUILTINS) - {"."})
LISTED = sorted({*WORDS, *BUILTINS})


def _shout() -> Any:
    @tool(name="shout")
    def shout(text: str) -> str:
        """Shout the text back."""
        return text.upper()

    return shout


def _between() -> Any:
    @tool(name="grepx")
    def grepx(text: str) -> str:
        """A hidden tool whose name sorts between two words."""
        return text

    return grepx


@pytest.fixture
async def fs() -> AsyncGenerator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        yield kernel
    finally:
        await kernel.close()


class _Counted:
    """Counts the ``rungs_at`` questions a root storage is asked, and the paths of each."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, storage: Any) -> None:
        self.asked: list[tuple[Path, ...]] = []
        real = storage.rungs_at

        async def counted(*args: Any, **kwargs: Any) -> Rungs:
            self.asked.append(tuple(kwargs["paths"]))
            return await real(*args, **kwargs)

        monkeypatch.setattr(storage, "rungs_at", counted)


class _GrantsWithoutRungs:
    """A root storage that keeps grants and cannot answer ``rungs_at``."""

    name = "grants-without-rungs"
    description = "Declares grant verbs and answers no rights question."

    def capabilities(self) -> frozenset[str]:
        return frozenset({"read", "stat", "ls", "tree", "glob", "grep", "grant", "grants"})

    async def read(self, **_kwargs: Any) -> Rows[Any]:
        return Rows(ops=("read",))

    async def stat(self, **_kwargs: Any) -> Rows[Any]:
        return Rows(ops=("stat",))

    async def ls(self, **_kwargs: Any) -> Rows[Any]:
        return Rows(ops=("ls",))

    async def tree(self, **_kwargs: Any) -> Rows[Any]:
        return Rows(ops=("tree",))

    async def glob(self, **_kwargs: Any) -> Rows[Any]:
        return Rows(ops=("glob",))

    async def grep(self, **_kwargs: Any) -> Rows[Any]:
        return Rows(ops=("grep",))

    async def grant(self, **_kwargs: Any) -> Outcome:
        return Outcome(ops=("grant",))


def _names(rows: Sequence[Any]) -> list[str]:
    return [str(row.path).rsplit("/", 1)[-1] for row in rows]


# ---------------------------------------------------------------------------
# What is listed, and what it reads as
# ---------------------------------------------------------------------------


async def test_every_builtin_of_bash_is_listed_with_its_help(fs: AsyncVirtualFileSystem) -> None:
    builtins, listing = BUILTINS, LISTED
    assert "trav" in WORDS and "cd" in builtins and len(listing) == len(WORDS) + len(builtins)
    listed = await fs.ls("/bin", authority=ANN)
    assert listed.success, listed.errors
    assert _names(listed.rows) == listing and "." not in _names(listed.rows)
    line = await fs.cli("ls /bin", authority=ANN)
    assert line.stdout.split() == listing

    def _sync_listing() -> list[str]:
        with VirtualFileSystem() as sync_fs:
            return _names(sync_fs.ls("/bin", authority=ANN).rows)

    assert await asyncio.to_thread(_sync_listing) == listing
    for name in builtins:
        printed = await fs.cli(f"help {name}", authority=ANN)
        read = await fs.read(f"/bin/{name}", authority=ANN)
        assert read.success, (name, read.errors)
        assert read.rows[0].content == printed.stdout != "", name


async def test_a_words_manual_is_what_help_prints(fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch) -> None:
    for word in WORDS:
        printed = await fs.cli(f"{word} --help", authority=ANN)
        read = await fs.read(f"/bin/{word}", authority=ANN)
        assert read.success, (word, read.errors)
        assert read.rows[0].content == printed.stdout, word
    traverse = await fs.read("/bin/traverse", authority=ANN)
    trav = await fs.read("/bin/trav", authority=ANN)
    assert trav.rows[0].content == traverse.rows[0].content
    sliced = await fs.read("/bin/grep", range=(0, 6), authority=ANN)
    assert sliced.rows[0].content == "Usage:"
    pinned = await fs.read("/bin/grep", version=1, authority=ANN)
    assert [error.kind for error in pinned.errors] == [ErrorKind.not_found]
    called: list[str] = []
    for verb in ("stat", "ls", "glob", "grep", "search", "write", "edit", "exec", "cli"):
        real = getattr(fs, verb)

        async def spied(*args: Any, _verb: str = verb, _real: Any = real, **kwargs: Any) -> Any:
            called.append(_verb)
            return await _real(*args, **kwargs)

        monkeypatch.setattr(fs, verb, spied)
    assert (await fs.read("/bin/wc", authority=ANN)).success
    assert called == []


async def test_a_shipped_row_has_a_tools_shape(fs: AsyncVirtualFileSystem) -> None:
    fs.add_tool(_shout())
    word = (await fs.stat("/bin/grep", authority=ANN)).rows[0]
    host = (await fs.stat("/bin/shout", authority=SYSTEM)).rows[0]
    left = word.model_dump(exclude={"path", "size_bytes"})
    right = host.model_dump(exclude={"path", "size_bytes"})
    assert left == right
    assert word.executable is True
    assert word.version is None and word.updated_at is None
    assert word.populated == host.populated


async def test_a_named_caller_holds_a_word_by_the_posture_and_the_grants(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    fs.add_tool(_shout())
    assert (await fs.write(path="/a.md", content="one two\n", authority=SYSTEM)).success
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert _names((await fs.ls("/bin", authority=ANN)).rows) == []
    assert [error.kind for error in (await fs.stat("/bin/wc", authority=ANN)).errors] == [ErrorKind.not_found]
    assert (await fs.cli("echo a b | wc -w", authority=ANN)).exit_code == 127
    assert (await fs.grant("/bin/wc", "ann", "read", authority=SYSTEM)).success
    assert (await fs.grant("/bin/echo", "ann", "read", authority=SYSTEM)).success
    assert _names((await fs.ls("/bin", authority=ANN)).rows) == ["echo", "wc"]
    ran = await fs.exec("/bin/wc", ["-w"], stdin=b"one two three\n", authority=ANN)
    assert (ran.exit_code, ran.stdout.strip()) == (0, "3"), ran
    assert (await fs.cli("echo a b | wc -w", authority=ANN)).stdout.strip() == "2"
    assert (await fs.cli("grep a", authority=ANN)).exit_code == 127
    assert (await fs.cli("echo a b | wc -w", authority=BOB)).exit_code == 127
    assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
    for who in (ANN, BOB, ANON):
        assert _names((await fs.ls("/bin", authority=who)).rows) == sorted([*LISTED, "shout"])
        assert (await fs.cli("echo a b | wc -w", authority=who)).stdout.strip() == "2"
    counted = _Counted(monkeypatch, fs.mounts()[0].storage)
    assert _names((await fs.ls("/bin", authority=BOB)).rows) == sorted([*LISTED, "shout"])
    assert 1 <= len(counted.asked) <= 2


async def test_a_named_callers_listing_asks_at_most_two_questions(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = _Counted(monkeypatch, fs.mounts()[0].storage)
    assert _names((await fs.ls("/bin", authority=ANN)).rows) == LISTED
    assert 1 <= len(counted.asked) <= 2
    asked = {str(path) for paths in counted.asked for path in paths}
    assert {f"/.vfs/bin/{name}" for name in LISTED} <= asked


async def test_a_named_callers_line_asks_one_question(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.set_posture("/docs", "none", authority=SYSTEM)).success
    counted = _Counted(monkeypatch, fs.mounts()[0].storage)
    twenty = " | ".join(["wc -c"] * 20)
    assert (await fs.cli(f"echo x | {twenty}", authority=ANN)).exit_code == 0
    assert len(counted.asked) == 1 and len(counted.asked[0]) == len(LISTED)
    counted.asked.clear()
    refused = await fs.cli("echo x", authority=SYSTEM)
    assert refused.exit_code != 0 and counted.asked == []


async def test_a_hidden_tool_leaves_no_trace_among_the_words() -> None:
    async def answers(with_tool: bool, limit: int) -> list[Any]:
        kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
        try:
            if with_tool:
                kernel.add_tool(_between())
            assert (await kernel.set_posture("/bin/grepx", "none", authority=SYSTEM)).success
            assert (await kernel.set_posture("/bin", "read", authority=SYSTEM)).success
            seen: list[Any] = []
            for who in (ANN, ANON):
                after: str | None = None
                while True:
                    page = await kernel.ls("/bin", after=after, limit=limit, authority=who)
                    seen.append((_names(page.rows), page.next_after, [e.kind for e in page.errors]))
                    if page.next_after is None:
                        break
                    after = str(page.next_after)
                tree = await kernel.tree("/bin", authority=who)
                seen.append((_names(tree.rows), [e.kind for e in tree.errors]))
                after = None
                while True:
                    glob = await kernel.glob("gr*", paths=["/bin"], after=after, limit=limit, authority=who)
                    seen.append((_names(glob.rows), glob.next_after, [e.kind for e in glob.errors]))
                    if glob.next_after is None:
                        break
                    after = str(glob.next_after)
                grep = await kernel.grep("hidden tool", paths=["/bin"], authority=who)
                seen.append(([str(hit.path) for hit in grep.rows], [e.kind for e in grep.errors]))
                point = await kernel.stat("/bin/grepx", authority=who)
                seen.append(([e.kind for e in point.errors],))
            return seen
        finally:
            await kernel.close()

    index = LISTED.index("grep")
    for limit in (1, 2, 3, index, index + 1):
        assert await answers(True, limit) == await answers(False, limit)


async def test_a_shipped_name_is_neither_added_nor_removed(fs: AsyncVirtualFileSystem) -> None:
    @tool(name="grep")
    def grep(text: str) -> str:
        """Not the shell's grep."""
        return text

    with pytest.raises(ValueError, match="clashes with"):
        fs.add_tool(grep)
    with pytest.raises(ValueError, match="'grep' is shipped with vfs"):
        await fs.remove_tool("grep")
    with pytest.raises(ValueError, match="'trav' is shipped with vfs"):
        await fs.remove_tool("trav")
    assert fs.tools() == ()
    fs.add_tool(_shout())
    assert [t.name for t in fs.tools()] == ["shout"]
    await fs.remove_tool("shout")
    assert fs.tools() == ()


# ---------------------------------------------------------------------------
# Running one
# ---------------------------------------------------------------------------


async def test_exec_of_a_word_runs_it_as_the_caller(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.write(path="/a.md", content="hello\nworld\nhello again\n", authority=ANN)).success
    ran = await fs.exec("/bin/grep", ["hello", "/a.md"], authority=ANN)
    line = await fs.cli("grep hello /a.md", authority=ANN)
    assert (ran.stdout, ran.exit_code) == (line.stdout, line.exit_code) == ("hello\nhello again\n", 0)
    assert ran.ops == ("exec",)
    for word in (";", "$HOME", "*", "a b"):
        named = await fs.exec("/bin/basename", [word], authority=ANN)
        assert named.stdout == f"{word}\n", named
    counted = await fs.exec("/bin/wc", ["-l"], stdin=b"1\n2\n3\n", authority=ANN)
    assert counted.stdout.strip() == "3"
    spelled = await fs.exec("/bin/trav", ["--help"], authority=ANN)
    assert spelled.exit_code == 0 and spelled.stdout == (await fs.read("/bin/traverse", authority=ANN)).rows[0].content
    ignored = await fs.exec("/bin/wc", ["--help", "-l"], stdin=b"1\n", authority=ANN)
    assert ignored.exit_code == 0 and ignored.stdout == (await fs.read("/bin/wc", authority=ANN)).rows[0].content
    schema = await fs.exec("/bin/grep", arguments={"pattern": "x"}, authority=ANN)
    assert schema.exit_code == 2
    assert [error.kind for error in schema.errors] == [ErrorKind.invalid]
    assert schema.stderr == "grep: a shell word takes words\n"
    assert (await fs.write(path="/secret.md", content="hello\n", authority=SYSTEM)).success
    assert (await fs.set_posture("/secret.md", "none", authority=SYSTEM)).success
    hidden = await fs.exec("/bin/cat", ["/secret.md"], authority=BOB)
    assert hidden.exit_code == 1 and "No such file or directory" in hidden.stderr
    absent = await fs.exec("/bin/nosuchword", authority=ANN)
    assert [error.kind for error in absent.errors] == [ErrorKind.not_found]
    deeper = await fs.exec("/bin/grep/x", authority=ANN)
    assert [error.kind for error in deeper.errors] == [ErrorKind.wrong_kind]
    system = await fs.exec("/bin/grep", ["x"], authority=SYSTEM)
    assert [error.kind for error in system.errors] == [ErrorKind.invalid]
    masked = AsyncVirtualFileSystem(storage=InMemoryStorage(), deny_ops=("exec",))
    try:
        refused = await masked.exec("/bin/grep", ["x"], authority=ANN)
        assert refused.exit_code == 126
        assert [error.kind for error in refused.errors] == [ErrorKind.unsupported]
    finally:
        await masked.close()


async def test_exec_of_a_builtins_path_runs_it(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.mkdir("/x", authority=ANN)).success
    echoed = await fs.exec("/bin/echo", ["a"], authority=ANN)
    assert (echoed.stdout, echoed.exit_code) == ("a\n", 0)
    assert (await fs.exec("/bin/exit", ["3"], authority=ANN)).exit_code == 3
    moved = await fs.exec("/bin/cd", ["/x"], authority=ANN)
    assert (moved.exit_code, moved.errors) == (0, [])
    assert (await fs.exec("/bin/pwd", authority=ANN)).stdout == "/\n"


async def test_exec_of_a_word_counts_in_the_depth_of_exec(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.write(path="/a.md", content="x\n", authority=ANN)).success
    nested = await fs.exec("/bin/xargs", ["/bin/cat", "/a.md"], stdin=b"", authority=ANN)
    assert nested.exit_code == 0 and nested.stdout == "x\n", nested
    with contextlib.ExitStack() as stack:
        for _ in range(fs.hop_budget()):
            stack.enter_context(exec_depth())
        deep = await fs.exec("/bin/cat", ["/a.md"], authority=ANN)
    assert [error.kind for error in deep.errors] == [ErrorKind.budget_exhausted]


async def test_exec_of_a_word_through_a_session(fs: AsyncVirtualFileSystem) -> None:
    long = "x" * 40_000 + "\n"
    assert (await fs.write(path="/long.md", content=long, authority=SYSTEM)).success
    assert (await fs.mkdir("/docs", authority=SYSTEM)).success
    assert (await fs.write(path="/docs/f.md", content="v1\n", authority=SYSTEM)).success
    session = await fs.session("words", principal="ann", write_guard=True)
    cut = await session.exec("/bin/cat", ["/long.md"])
    assert cut.exit_code == 0
    assert len(cut.stdout) + len(cut.stderr) <= REPLY_CHARACTERS
    assert len(cut.saved) == 1 and isinstance(cut.saved[0], SavedStream)
    assert session.temp_path is not None and cut.saved[0].path.startswith(session.temp_path)
    environment = await session.exec("/bin/env")
    assert f"TMPDIR={session.temp_path}\n" in environment.stdout
    moved = await session.cli("cd /docs && export KEPT=yes")
    assert moved.exit_code == 0
    fresh = await session.exec("/bin/env", cwd="/")
    assert "PWD=/\n" in fresh.stdout and "KEPT=" not in fresh.stdout
    kept = await session.cli('pwd; echo "$KEPT"')
    assert kept.stdout == "/docs\nyes\n"
    # tee writes what it was shown no version of, so the session's guard holds it; sed -i reads first.
    assert (await fs.write(path="/docs/g.md", content="v1\n", authority=SYSTEM)).success
    for name in ("f", "g"):
        assert (await session.read(path=f"/docs/{name}.md")).success
        assert (await fs.write(path=f"/docs/{name}.md", content="v2\n", authority=BOB)).success
    edited = await session.exec("/bin/tee", ["/docs/f.md"], stdin=b"new\n")
    in_line = await session.cli("echo new | tee /docs/g.md")
    assert edited.exit_code == in_line.exit_code == 1
    assert [error.kind for error in edited.warnings] == [error.kind for error in in_line.warnings]
    assert [error.kind for error in edited.warnings] == [ErrorKind.changed]
    for name in ("f", "g"):
        assert (await fs.read(path=f"/docs/{name}.md", authority=SYSTEM)).rows[0].content == "v2\n"


async def test_a_policy_denies_exec_of_a_word_and_not_the_word_typed(fs: AsyncVirtualFileSystem) -> None:
    @policy
    async def no_grep(step: ExecStep) -> Decision:
        if step.path == "/bin/grep" and step.authority.actor.sub == "ann":
            return Decision.deny("grep is closed to ann")
        return Decision.allow()

    fs.add_policy(no_grep)
    assert (await fs.write(path="/a.md", content="hello\n", authority=SYSTEM)).success
    denied = await fs.exec("/bin/grep", ["hello", "/a.md"], authority=ANN)
    assert denied.exit_code != 0 and not denied.success
    allowed = await fs.exec("/bin/grep", ["hello", "/a.md"], authority=BOB)
    assert allowed.stdout == "hello\n"
    typed = await fs.cli("grep hello /a.md", authority=ANN)
    assert typed.stdout == "hello\n"
    slashed = await fs.cli("/bin/grep hello /a.md", authority=ANN)
    assert slashed.exit_code != 0 and slashed.stdout == ""


# ---------------------------------------------------------------------------
# Grants, postures and the host's own calls at a shipped path
# ---------------------------------------------------------------------------


async def test_a_grant_at_a_words_path_is_taken(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.set_posture("/bin/echo", "read", authority=SYSTEM)).success
    for path in ("/bin/grep", "/bin/grep/x", "/bin/trav"):
        granted = await fs.grant(path, "ann", "read", authority=SYSTEM)
        assert granted.success, granted.errors
    held = (await fs.grants("/bin/grep", authority=SYSTEM)).grants or ()
    assert [grant.principal_id for grant in held if grant.principal_id == "ann"] == ["ann"]
    assert _names((await fs.ls("/bin", authority=ANN)).rows) == ["echo", "grep", "trav"]
    assert (await fs.cli("echo a | grep a", authority=ANN)).stdout == "a\n"
    assert (await fs.cli("echo a | wc -l", authority=ANN)).exit_code == 127
    for path in ("/bin/grep", "/bin/grep/x", "/bin/trav"):
        revoked = await fs.revoke(path, "ann", authority=SYSTEM)
        assert revoked.success, revoked.errors
    assert _names((await fs.ls("/bin", authority=ANN)).rows) == ["echo"]
    assert (await fs.set_posture("/bin/grep", "read", authority=SYSTEM)).success
    assert (await fs.cli("echo a | grep a", authority=ANON)).stdout == "a\n"
    assert (await fs.cli("echo a | grep a", authority=ANN)).stdout == "a\n"


# ---------------------------------------------------------------------------
# A caller with no name
# ---------------------------------------------------------------------------


async def test_a_caller_with_no_name_holds_a_word_by_the_posture(monkeypatch: pytest.MonkeyPatch) -> None:
    async def kernel(*postures: tuple[str, Posture]) -> AsyncVirtualFileSystem:
        made = AsyncVirtualFileSystem(storage=InMemoryStorage())
        made.add_tool(_shout())
        assert (await made.write(path="/a.md", content="one two\n", authority=SYSTEM)).success
        for path, level in postures:
            assert (await made.set_posture(path, level, authority=SYSTEM)).success
        return made

    unset = await kernel()
    try:
        assert _names((await unset.ls("/bin", authority=ANON)).rows) == sorted([*LISTED, "shout"])
        assert (await unset.read("/bin/wc", authority=ANON)).success
        assert (await unset.exec("/bin/wc", ["-w"], stdin=b"a b\n", authority=ANON)).stdout.strip() == "2"
        assert (await unset.cli("wc -w /a.md", authority=ANON)).stdout.strip() == "2 /a.md"
        assert (await unset.cli("echo hi", authority=ANON)).stdout == "hi\n"
    finally:
        await unset.close()

    closed = await kernel(("/", "none"))
    try:
        assert [error.kind for error in (await closed.ls("/bin", authority=ANON)).errors] == [ErrorKind.unauthenticated]
        for verb in (closed.stat, closed.read):
            assert [error.kind for error in (await verb("/bin/wc", authority=ANON)).errors] == [
                ErrorKind.unauthenticated
            ]
        shut = await closed.exec("/bin/wc", authority=ANON)
        assert shut.exit_code == 126 and [error.kind for error in shut.errors] == [ErrorKind.unauthenticated]
        assert (await closed.cli("wc /a.md", authority=ANON)).exit_code == 127
        assert (await closed.cli("echo hi", authority=ANON)).exit_code == 127
    finally:
        await closed.close()

    public = await kernel(("/", "read"))
    try:
        assert _names((await public.ls("/bin", authority=ANON)).rows) == sorted([*LISTED, "shout"])
        manual = (await public.read("/bin/wc", authority=ANON)).rows[0].content
        assert manual is not None and manual.startswith("Usage: wc")
        helped = await public.exec("/bin/wc", ["--help"], authority=ANON)
        assert (helped.exit_code, helped.stdout) == (0, manual)
        ran = await public.exec("/bin/wc", ["-l"], stdin=b"a\n", authority=ANON)
        assert (ran.exit_code, ran.stdout.strip()) == (0, "1")
        typed = await public.cli("wc -w /a.md", authority=ANON)
        assert (typed.exit_code, typed.stdout.strip()) == (0, "2 /a.md")
        assert (await public.cli("echo hi", authority=ANON)).stdout == "hi\n"
    finally:
        await public.close()

    one = await kernel(("/", "none"), ("/bin/wc", "read"), ("/bin/echo", "read"))
    try:
        assert (await one.exec("/bin/wc", ["-w"], stdin=b"a b c\n", authority=ANON)).stdout.strip() == "3"
        assert (await one.cli("echo a b | wc -w", authority=ANON)).stdout.strip() == "2"
        assert (await one.cli("grep a", authority=ANON)).exit_code == 127
        assert [error.kind for error in (await one.stat("/bin/shout", authority=ANON)).errors] == [
            ErrorKind.unauthenticated
        ]
        assert (await one.cli("echo hi", authority=ANON)).stdout == "hi\n"
        counted = _Counted(monkeypatch, one.mounts()[0].storage)
        twenty = " | ".join(["wc -c"] * 20)
        assert (await one.cli(f"echo x | {twenty}", authority=ANON)).exit_code == 0
        assert len(counted.asked) == 1 and len(counted.asked[0]) == len(LISTED)
        counted.asked.clear()
        assert (await one.cli("echo alone", authority=ANON)).stdout == "alone\n"
        assert len(counted.asked) == 1
        counted.asked.clear()
        assert (await one.cli("echo a b | wc -w", authority=ANN)).exit_code == 0
        assert len(counted.asked) == 1
    finally:
        await one.close()


async def _routes(kernel: AsyncVirtualFileSystem, word: str) -> list[tuple[int, str, str]]:
    """What each route of a line answers a caller with no name for *word*, its name written as ``WORD``."""
    lines = (
        f"{word} /a.md",
        f"/bin/{word} /a.md",
        f"{word} --help",
        f"echo /a.md | xargs {word}",
        f"env {word} /a.md",
        f"timeout 5 {word} /a.md",
        f"type {word}",
        f"command -v {word}",
        f"which {word}",
        f"help {word}",
        f"man {word}",
    )
    answers = []
    for line in lines:
        ran = await kernel.cli(line, authority=ANON)
        answers.append((ran.exit_code, ran.stdout.replace(word, "WORD"), ran.stderr.replace(word, "WORD")))
    return answers


async def test_a_word_a_caller_with_no_name_does_not_hold_answers_as_a_hosts_tool_by_every_route() -> None:
    opened = tuple(
        f"/bin/{word}" for word in ("which", "man", "xargs", "env", "timeout", "echo", "type", "command", "help")
    )
    for base, status in (("list", 126), ("none", 127)):
        kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
        try:
            kernel.add_tool(_shout())
            assert (await kernel.write(path="/a.md", content="a\n", authority=SYSTEM)).success
            assert (await kernel.set_posture("/", base, authority=SYSTEM)).success
            for path in opened:
                assert (await kernel.set_posture(path, "read", authority=SYSTEM)).success
            words = await _routes(kernel, "grep")
            tools = await _routes(kernel, "shout")
            assert words == tools
            for code, _out, _err in words[:6]:
                assert code == status, words
            assert words[6][0] == 1 and "not found" in words[6][2]
            assert words[7][:2] == (1, "") and words[8][:2] == (1, "")
            assert "Usage" not in words[9][1] and "Usage" not in words[10][1]
            assert (await kernel.cli("echo x | grep x", authority=ANON)).exit_code == status
            assert (await kernel.set_posture("/bin/grep", "read", authority=SYSTEM)).success
            assert (await kernel.cli("echo x | grep x", authority=ANON)).stdout == "x\n"
        finally:
            await kernel.close()


async def test_a_line_of_a_caller_with_no_name_runs_nothing_when_the_question_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    real = storage.rungs_at

    async def broken(*_args: Any, **_kwargs: Any) -> Rungs:
        msg = "connection dropped"
        raise TransportError(msg)

    async def short(*args: Any, **kwargs: Any) -> Rungs:
        answered = await real(*args, **kwargs)
        assert answered.rungs is not None
        kept = dict(list(answered.rungs.items())[1:])
        return answered.model_copy(update={"rungs": kept})

    for answer, kind in ((broken, ErrorKind.backend_unavailable), (short, ErrorKind.unavailable)):
        monkeypatch.setattr(storage, "rungs_at", answer)
        for who in (ANON, ANN):
            ran = await fs.cli("echo hi", authority=who)
            assert (ran.exit_code, ran.stdout) == (2, "")
            assert [error.kind for error in ran.errors] == [kind]
    monkeypatch.setattr(storage, "rungs_at", real)
    await fs.close()

    opaque = AsyncVirtualFileSystem(storage=cast("Any", _GrantsWithoutRungs()))
    try:
        for who in (ANON, ANN):
            ran = await opaque.cli("echo hi", authority=who)
            assert (ran.exit_code, ran.stdout) == (2, "")
            assert [error.kind for error in ran.errors] == [ErrorKind.unsupported]
    finally:
        await opaque.close()


async def test_a_line_of_a_caller_with_no_name_is_stopped_by_its_deadline_while_the_question_waits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    asked = asyncio.Event()

    async def stalled(*_args: Any, **_kwargs: Any) -> Rungs:
        asked.set()
        await asyncio.Event().wait()
        raise AssertionError

    try:
        monkeypatch.setattr(storage, "rungs_at", stalled)
        for who in (ANON, ANN):
            asked.clear()
            ran = await run_line(fs, "echo hi", who, deadline=Deadline.after(0.05))
            assert asked.is_set()
            assert (ran.exit_code, ran.stdout) == (DEADLINE_STATUS, "")
    finally:
        await fs.close()


async def test_a_line_of_a_caller_with_no_name_on_a_closed_file_system_runs_nothing() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.close()
    ran = await run_line(fs, "echo hi", ANON)
    assert (ran.exit_code, ran.stdout) == (2, "")
    assert [error.kind for error in ran.errors] == [ErrorKind.backend_unavailable]


async def test_a_session_guard_answers_the_words_held_as_its_file_system(fs: AsyncVirtualFileSystem) -> None:
    session = await fs.session("words", principal="ann")
    guard = fs._guarded(session._ref, write_guard=True, turn_number=NO_TURN)
    assert (await fs.set_posture("/bin/grep", "none", authority=SYSTEM)).success
    held = await guard._shell_words_held(authority=ANON)
    assert held == await fs._shell_words_held(authority=ANON) == frozenset(LISTED) - {"grep"}


async def test_a_word_takes_what_it_is_handed_on_its_input(fs: AsyncVirtualFileSystem) -> None:
    assert await fs.exec_takes_input("/bin/grep", ["x"], authority=ANN)
    assert await fs.exec_takes_input("/bin/cat", [], authority=ANON)
    assert (await fs.set_posture("/bin/cat", "none", authority=SYSTEM)).success
    assert not await fs.exec_takes_input("/bin/cat", [], authority=ANON)


async def test_which_prints_a_words_path_and_type_still_names_it_a_builtin(fs: AsyncVirtualFileSystem) -> None:
    answers = {
        "which grep sort": (0, "/bin/grep\n/bin/sort\n"),
        "which cd": (0, "/bin/cd\n"),
        "type cd": (0, "cd is a shell builtin\n"),
        "type -a cd": (0, "cd is a shell builtin\ncd is /bin/cd\n"),
        "type -P cd": (0, "/bin/cd\n"),
        "which if": (1, ""),
        "type grep": (0, "grep is a shell builtin\n"),
        "type -t grep": (0, "builtin\n"),
        "type -a grep": (0, "grep is a shell builtin\ngrep is /bin/grep\n"),
        "type -P grep": (0, "/bin/grep\n"),
        "command -v grep": (0, "grep\n"),
        "PATH=/nowhere; which grep": (1, ""),
    }
    for line, answer in answers.items():
        ran = await fs.cli(line, authority=ANN)
        assert (ran.exit_code, ran.stdout) == answer, line


def test_dot_is_judged_at_source() -> None:
    every = frozenset(LISTED)
    assert _word_tables(every)["refused_builtins"] == []
    without_source = _word_tables(every - {"source"})["refused_builtins"]
    assert sorted(without_source) == [".", "source"]
    assert "." not in _word_tables(every - {"cd"})["refused_builtins"]


async def test_a_refused_special_builtin_stops_the_line(fs: AsyncVirtualFileSystem) -> None:
    line = "test -f /missing || exit 1; echo after"
    assert (await fs.set_posture("/bin/exit", "none", authority=SYSTEM)).success
    ran = await fs.cli(line, authority=ANN)
    assert (ran.exit_code, ran.stdout) == (126, "")
    assert "exit: command not found" in ran.stderr
    assert (await fs.set_posture("/bin/exit", "list", authority=SYSTEM)).success
    ran = await fs.cli(line, authority=ANN)
    assert (ran.exit_code, ran.stdout) == (126, "")
    assert "exit: Permission denied" in ran.stderr
    ran = await fs.cli('( exit 1 ); echo "after $?"', authority=ANN)
    assert (ran.exit_code, ran.stdout) == (0, "after 126\n")


async def test_a_refused_builtin_that_is_not_special_fails_and_the_line_goes_on(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.set_posture("/bin/cd", "list", authority=SYSTEM)).success
    ran = await fs.cli("cd /x; echo after", authority=ANN)
    assert (ran.exit_code, ran.stdout) == (0, "after\n")
    assert "cd: Permission denied" in ran.stderr
    assert (await fs.set_posture("/bin/cd", "none", authority=SYSTEM)).success
    ran = await fs.cli("cd /x; echo after", authority=ANN)
    assert (ran.exit_code, ran.stdout) == (0, "after\n")
    assert "cd: command not found" in ran.stderr


async def test_every_route_to_a_refused_builtin_meets_the_refusal(fs: AsyncVirtualFileSystem) -> None:
    for word in ("exit", "cd"):
        assert (await fs.set_posture(f"/bin/{word}", "none", authority=SYSTEM)).success
    for line in ("builtin exit; echo after", "command exit; echo after", "f() { exit 1; }; f; echo after"):
        ran = await fs.cli(line, authority=ANN)
        assert (ran.exit_code, ran.stdout) == (126, ""), line
    for line in ("builtin cd /; echo after", "command cd /; echo after"):
        ran = await fs.cli(line, authority=ANN)
        assert (ran.exit_code, ran.stdout) == (0, "after\n"), line
        assert "cd: command not found" in ran.stderr, line
    typed = await fs.cli("type cd", authority=ANN)
    assert (typed.exit_code, typed.stdout) == (1, "")
    assert "not found" in typed.stderr
    shadowed = await fs.cli("cd() { echo mine; }; cd; echo after", authority=ANN)
    assert (shadowed.exit_code, shadowed.stdout) == (0, "mine\nafter\n")


async def test_a_short_spelling_is_held_at_its_own_path_by_a_caller_with_no_name() -> None:
    for opened, shut in (("trav", "traverse"), ("traverse", "trav")):
        kernel = AsyncVirtualFileSystem(storage=InMemoryStorage())
        try:
            assert (await kernel.write(path="/a.md", content="a\n", authority=SYSTEM)).success
            assert (await kernel.set_posture("/", "list", authority=SYSTEM)).success
            assert (await kernel.set_posture(f"/bin/{opened}", "read", authority=SYSTEM)).success
            manual = (await kernel.read("/bin/traverse", authority=SYSTEM)).rows[0].content
            helped = await kernel.cli(f"{opened} --help", authority=ANON)
            assert (helped.exit_code, helped.stdout) == (0, manual)
            assert (await kernel.cli(f"{opened} outbound /a.md", authority=ANON)).exit_code == 0
            refused = await kernel.cli(f"{shut} outbound /a.md", authority=ANON)
            assert refused.exit_code == 126 and "Permission denied" in refused.stderr
        finally:
            await kernel.close()
