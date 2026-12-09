"""A search of a tree on the vfs host runs from the index, scans under a bound, walks under a smaller
bound, or is refused in words: each counted in verb calls, with the bounds lowered through the module."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.result_errors import ErrorKind
from vfs.results import classified
from vfs.results.kinds import Severity
from vfs.shell import programs as programs_module
from vfs.shell import run_line
from vfs.shell import served as served_module
from vfs.shell.host import ENVIRONMENT
from vfs.storage.backends.memory import InMemoryStorage

from .test_host import AGENT, ok
from .test_programs import _hand_back

if TYPE_CHECKING:
    from collections.abc import Callable

SYSTEM = Authority.system()
VERBS = ("grep", "glob", "read", "ls", "stat")


async def _tree() -> AsyncVirtualFileSystem:
    """Six files and two directories beneath ``/t``, with a combining mark and a superscript beside a word."""
    fs = AsyncVirtualFileSystem()
    for path, body in (
        ("/t/a.txt", "alpha token\nbeta\n"),
        ("/t/b.txt", "token here\n"),
        ("/t/c.txt", "nothing\n"),
        ("/t/d/e.txt", "x́ y\n"),
        ("/t/d/f.txt", "x²\n"),
        ("/t/d/g.txt", "big token\n"),
    ):
        ok(await fs.write(path=path, content=body, parents=True, authority=SYSTEM))
    ok(await fs.grant("/", "agent", "read_write", authority=SYSTEM))
    return fs


def _spy(monkeypatch: pytest.MonkeyPatch, fs: AsyncVirtualFileSystem) -> list[str]:
    calls: list[str] = []
    for verb in VERBS:
        original: Callable[..., Any] = getattr(fs, verb)

        def spy(*args: Any, _verb: str = verb, _original: Callable[..., Any] = original, **kwargs: Any) -> Any:
            calls.append(_verb)
            return _original(*args, **kwargs)

        monkeypatch.setattr(fs, verb, spy)
    return calls


async def _ran(monkeypatch: pytest.MonkeyPatch, line: str, scan: int = 25_000, walk: int = 1_000) -> Any:
    monkeypatch.setattr(served_module, "SCAN_BOUND", scan)
    monkeypatch.setattr(served_module, "WALK_BOUND", walk)
    fs = await _tree()
    calls = _spy(monkeypatch, fs)
    result = await run_line(fs, line, AGENT, cwd="/", env=ENVIRONMENT)
    await fs.close()
    return result, [call for call in calls if call != "stat"]


# ---------------------------------------------------------------------------
# The index, and -w with its one difference
# ---------------------------------------------------------------------------


async def test_an_indexable_pattern_is_one_grep_call_and_no_count(monkeypatch: pytest.MonkeyPatch) -> None:
    result, calls = await _ran(monkeypatch, "grep -rn token /t", scan=1, walk=1)
    assert calls == ["grep"]
    assert result.stdout == "/t/a.txt:1:alpha token\n/t/b.txt:1:token here\n/t/d/g.txt:1:big token\n"


async def test_w_beside_a_combining_mark_or_a_superscript_digit_is_the_documented_difference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The verb's word character is Unicode's ``\\w``: a combining mark is one and ``²`` is not, where
    the library's is a letter, a number or ``_``. GNU grep 3.11 matches both lines."""
    result, calls = await _ran(monkeypatch, "grep -rlw x /t/d")
    assert calls == ["grep", "glob", "grep"]
    assert result.stdout == "/t/d/f.txt\n"
    library, _ = await _ran(monkeypatch, "grep -rlwo x /t/d")
    assert library.stdout == "/t/d/e.txt\n"


# ---------------------------------------------------------------------------
# A cut-short answer
# ---------------------------------------------------------------------------


async def test_a_cut_short_grep_prints_its_rows_says_so_once_and_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _tree()
    original = fs.grep

    async def cut(*args: Any, **kwargs: Any) -> Any:
        answer = await original(*args, **kwargs)
        record = classified(ErrorKind.truncated, detail="at the wall; narrow the pattern", severity=Severity.warning)
        return answer.model_copy(update={"errors": [record]})

    monkeypatch.setattr(fs, "grep", cut)
    calls = _spy(monkeypatch, fs)
    result = await run_line(fs, "grep -rl token /t", AGENT, cwd="/", env=ENVIRONMENT)
    await fs.close()
    assert result.stdout == "/t/a.txt\n/t/b.txt\n/t/d/g.txt\n"
    assert result.stderr == "grep: the answer is incomplete: at the wall; narrow the pattern\n"
    assert result.exit_code == 2
    assert calls == ["stat", "grep"]


# ---------------------------------------------------------------------------
# The scan, under SCAN_BOUND
# ---------------------------------------------------------------------------


async def test_an_unindexable_pattern_under_the_bound_is_one_count_and_one_scan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, calls = await _ran(monkeypatch, "grep -rl be /t", scan=6)
    assert calls == ["grep", "glob", "grep"]
    assert (result.stdout, result.exit_code) == ("/t/a.txt\n", 0)


async def test_an_unindexable_pattern_over_the_bound_is_refused_in_words(monkeypatch: pytest.MonkeyPatch) -> None:
    result, calls = await _ran(monkeypatch, "grep -rl be /t", scan=5)
    assert calls == ["grep", "glob"]
    assert (result.stdout, result.exit_code) == ("", 2)
    assert result.stderr == (
        "grep: 'be' has no run of 3 characters the index can look up, and /t holds more than 5 files; "
        "add a literal of 3 or more characters, or name a smaller directory\n"
    )


async def test_an_unindexable_pattern_over_files_alone_is_never_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    result, calls = await _ran(monkeypatch, "grep -r be /t/a.txt /t/c.txt", scan=1)
    assert calls == ["grep", "grep"]
    assert result.stdout == "/t/a.txt:beta\n"


async def test_v_under_the_bound_is_one_count_and_one_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    result, calls = await _ran(monkeypatch, "grep -rvl token /t", scan=6)
    assert calls == ["glob", "grep"]
    assert result.stdout == "/t/a.txt\n/t/c.txt\n/t/d/e.txt\n/t/d/f.txt\n"


async def test_v_over_the_bound_is_refused_in_words(monkeypatch: pytest.MonkeyPatch) -> None:
    result, calls = await _ran(monkeypatch, "grep -rv token /t /t/d", scan=5)
    assert calls == ["glob"]
    assert (result.stderr, result.exit_code) == (
        "grep: -v reads every file beneath /t and /t/d, which hold more than 5; name a smaller directory\n",
        2,
    )


# ---------------------------------------------------------------------------
# The listing behind -c and -L
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("flag", "scan", "status"), [("-c", 6, 0), ("-c", 5, 2), ("-L", 6, 0), ("-L", 5, 2)])
async def test_the_listing_behind_c_and_l_is_capped(
    monkeypatch: pytest.MonkeyPatch, flag: str, scan: int, status: int
) -> None:
    result, calls = await _ran(monkeypatch, f"grep -r{flag[1]} token /t", scan=scan)
    assert calls == ["grep", "glob"]
    assert result.exit_code == status
    if status == 2:
        assert result.stderr == (
            f"grep: {flag} prints a line for every file beneath /t, which holds more than 5; "
            "use -l for the files that match, or name a smaller directory\n"
        )


# ---------------------------------------------------------------------------
# The walk, under WALK_BOUND
# ---------------------------------------------------------------------------


WALKS = (
    (
        "grep -ro token /t",
        "grep: -o is not served from the index, and /t holds more than 6 entries; "
        "name a smaller directory, or use -n to print the matching lines\n",
        2,
    ),
    (
        "grep -r '\\<tok' /t",
        "grep: a word edge such as \\< is not served from the index, and /t holds more than 6 entries; "
        "name a smaller directory, or use -w\n",
        2,
    ),
    (
        "grep -r '[[:digit:]]' /t",
        "grep: a class such as [[:digit:]] is not served from the index, and /t holds more than 6 entries; "
        "name a smaller directory, or write a bracket range such as [0-9]\n",
        2,
    ),
    (
        "grep -rm0 token /t",
        "grep: -m 0 is not served from the index, and /t holds more than 6 entries; name a smaller directory\n",
        2,
    ),
    (
        "grep -rw 'to.en' /t",
        "grep: -w with the pattern 'to.en' is not served from the index, and /t holds more than 6 entries; "
        "name a smaller directory, or use -w with a plain word\n",
        2,
    ),
    (
        "find /t -size +1",
        "find: -size is not served from the index, and /t holds more than 6 entries; "
        "name a smaller directory, or select by -name first\n",
        1,
    ),
    (
        "find /t ! -name '*.txt'",
        "find: ! is not served from the index, and /t holds more than 6 entries; "
        "name a smaller directory, or select by -name first\n",
        1,
    ),
)


@pytest.mark.parametrize(("line", "stderr", "status"), WALKS)
async def test_a_walk_over_the_bound_is_refused_in_words_after_one_count(
    monkeypatch: pytest.MonkeyPatch, line: str, stderr: str, status: int
) -> None:
    result, calls = await _ran(monkeypatch, line, walk=6)
    assert calls == ["glob"]
    assert (result.stdout, result.stderr, result.exit_code) == ("", stderr, status)


@pytest.mark.parametrize("line", [line for line, _, _ in WALKS])
async def test_a_walk_under_the_bound_is_the_librarys_after_one_count(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    result, calls = await _ran(monkeypatch, line, walk=7)
    assert calls[0] == "glob"
    assert calls.count("glob") == 1
    assert "ls" in calls
    assert "is not served" not in result.stderr


@pytest.mark.parametrize("line", ["grep -ro", "grep -r --nope token /t", "find /t -exec ls {} ;", "grep -o x /t/a.txt"])
async def test_a_misuse_or_a_line_that_does_not_walk_is_never_counted(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    _, calls = await _ran(monkeypatch, line, walk=0)
    assert "glob" not in calls


# ---------------------------------------------------------------------------
# The same lines over an indexed tree
# ---------------------------------------------------------------------------


INDEXED_LINES = (
    "grep -rn token /t",
    "grep -rn -C1 token /t",
    "grep -r -A1 -B1 alpha /t",
    "grep -rv token /t",
    "grep -rvc token /t",
    "grep -rm1 -c token /t",
    "grep -rx 'token here' /t",
    "grep -rx -e 'big token' -e nothing /t",
    "grep -rn '^big' /t",
    "grep -rni ALPHA /t",
    "grep -rw token /t",
    "grep -rwl here /t",
    "grep -rL token /t",
    "grep -rl be /t",
)


async def _indexed() -> tuple[AsyncVirtualFileSystem, InMemoryStorage]:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    for path, body in (
        ("/t/a.txt", "alpha token\nbeta\n"),
        ("/t/b.txt", "token here\n"),
        ("/t/c.txt", "nothing\n"),
        ("/t/d/g.txt", "big token\nsmall\n\nbig token again\n"),
    ):
        ok(await fs.write(path=path, content=body, parents=True, authority=SYSTEM))
    ok(await fs.grant("/", "agent", "read_write", authority=SYSTEM))
    rebuilt = await storage.rebuild()
    assert rebuilt.success, rebuilt.errors
    return fs, storage


@pytest.mark.parametrize("line", INDEXED_LINES)
async def test_a_served_line_over_an_indexed_tree_prints_what_the_library_prints(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    fs, _ = await _indexed()
    with monkeypatch.context() as patched:
        patched.setitem(programs_module.PROGRAMS, "grep", _hand_back)
        library = await run_line(fs, line, AGENT, cwd="/", env=ENVIRONMENT)
    calls = _spy(monkeypatch, fs)
    served = await run_line(fs, line, AGENT, cwd="/", env=ENVIRONMENT)
    await fs.close()
    assert (served.stdout, served.stderr, served.exit_code) == (library.stdout, library.stderr, library.exit_code)
    assert "read" not in calls
    assert "ls" not in calls
    assert calls.count("grep") in (1, 2)


async def test_a_gramless_pattern_is_refused_by_the_index_alike_before_and_after_a_rebuild() -> None:
    fresh = await _tree()
    before = await fresh.grep("be", paths=["/t"], authority=AGENT)
    await fresh.close()
    fs, _ = await _indexed()
    after = await fs.grep("be", paths=["/t"], authority=AGENT)
    indexable = await fs.grep("token", paths=["/t"], authority=AGENT)
    await fs.close()
    assert [fact.kind for fact in before.errors] == [ErrorKind.unindexable_pattern]
    assert [fact.kind for fact in after.errors] == [ErrorKind.unindexable_pattern]
    assert indexable.success and len(indexable.rows) == 3


async def test_an_indexable_pattern_over_an_indexed_tree_makes_no_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(served_module, "SCAN_BOUND", 1)
    fs, _ = await _indexed()
    calls = _spy(monkeypatch, fs)
    result = await run_line(fs, "grep -rl token /t", AGENT, cwd="/", env=ENVIRONMENT)
    await fs.close()
    assert calls == ["stat", "grep"]
    assert result.stdout == "/t/a.txt\n/t/b.txt\n/t/d/g.txt\n"


# ---------------------------------------------------------------------------
# Standard input beside a directory, and a long option with its value as the next word
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "stderr"),
    [
        (
            "echo token | grep -r token - /t",
            "grep: - beside a directory is not served from the index, and - and /t hold more than 6 entries; "
            "name a smaller directory, or search the directory and the input apart\n",
        ),
        (
            "grep -r --file /t/b.txt /t",
            "grep: -f is not served from the index, and /t holds more than 6 entries; "
            "name a smaller directory, or give each pattern with -e\n",
        ),
        (
            "grep -r --file=/t/b.txt /t",
            "grep: -f is not served from the index, and /t holds more than 6 entries; "
            "name a smaller directory, or give each pattern with -e\n",
        ),
    ],
)
async def test_a_walk_of_input_beside_a_directory_or_a_pattern_file_is_gated(
    monkeypatch: pytest.MonkeyPatch, line: str, stderr: str
) -> None:
    result, calls = await _ran(monkeypatch, line, walk=6)
    assert calls == ["glob"]
    assert (result.stderr, result.exit_code) == (stderr, 2)
    under, calls = await _ran(monkeypatch, line, walk=7)
    assert calls[0] == "glob"
    assert "ls" in calls
    assert "is not served" not in under.stderr


@pytest.mark.parametrize(
    ("line", "same"),
    [
        ("grep -r --regexp token /t", "grep -r --regexp=token /t"),
        ("grep -r --fixed-regexp token /t", "grep -rF token /t"),
        ("grep --recur token /t", "grep -r token /t"),
        ("grep -r --max-count 1 token /t", "grep -r --max-count=1 token /t"),
        ("grep -r --context 1 token /t", "grep -r --context=1 token /t"),
        ("grep -r --after-context 1 token /t", "grep -r -A1 token /t"),
        ("grep -r --before-context 1 token /t", "grep -r -B1 token /t"),
    ],
)
async def test_a_long_option_with_its_value_as_the_next_word_or_a_prefix_is_served(
    monkeypatch: pytest.MonkeyPatch, line: str, same: str
) -> None:
    result, calls = await _ran(monkeypatch, line, scan=1, walk=0)
    want, _ = await _ran(monkeypatch, same, scan=1, walk=0)
    assert calls == ["grep"]
    assert (result.stdout, result.stderr, result.exit_code) == (want.stdout, want.stderr, want.exit_code)
    assert result.stdout


@pytest.mark.parametrize(
    "line", ["grep -r --include '*.txt' token /t", "grep -r --co token /t", "grep -r --regexp", "grep -r --nope=1 x /t"]
)
async def test_a_long_option_the_library_refuses_is_never_counted(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    result, calls = await _ran(monkeypatch, line, walk=0)
    assert calls == []
    assert result.exit_code == 2
