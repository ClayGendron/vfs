"""The builtins vfs runs itself: ``grep -r`` and ``find`` print what the shell's library prints for the
same line at one indexed verb call, a form the verbs cannot serve exactly is the library's, and each
verb with no Unix name is a builtin that is one call of its verb as the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import GrepHit
from vfs.offload import wall_truncation
from vfs.results import ErrorKind, Outcome, Rows, Run, classified, refused
from vfs.results.kinds import Severity
from vfs.shell import host as host_module
from vfs.shell import invocation as invocation_module
from vfs.shell import manuals as shell_manuals
from vfs.shell import programs as programs_module
from vfs.shell import run_line
from vfs.shell.host import ENVIRONMENT

from .test_host import AGENT, _cases, _known_failures, _seeded, _stream, ok

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.models import EntryRow
    from vfs.results import Ranking, ResultError

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))


async def _hand_back(caller: Any, asked: invocation_module.Invocation) -> None:
    return None


async def _world() -> AsyncVirtualFileSystem:
    fs = await _seeded(seed=True)
    for path in (
        "/work/tree/a/x.txt",
        "/work/tree/a.md",
        "/work/tree/a-b.txt",
        "/work/tree/B.txt",
        "/work/tree/_u",
        "/work/tree/\u0130.md",
    ):
        ok(await fs.write(path=path, content="x marks\nno\n", parents=True, authority=SYSTEM))
    ok(await fs.mkdir("/work/tree/z/empty", parents=True, authority=SYSTEM))
    return fs


def _spy(monkeypatch: pytest.MonkeyPatch, fs: AsyncVirtualFileSystem, verbs: tuple[str, ...]) -> list[str]:
    calls: list[str] = []
    for verb in verbs:
        original: Callable[..., Any] = getattr(fs, verb)

        def spy(*args: Any, _verb: str = verb, _original: Callable[..., Any] = original, **kwargs: Any) -> Any:
            calls.append(_verb)
            assert kwargs.get("authority") == AGENT
            return _original(*args, **kwargs)

        monkeypatch.setattr(fs, verb, spy)
    return calls


async def _lines_world() -> AsyncVirtualFileSystem:
    """A tree whose files test context, ``-m``, ``-v`` and ``-x``: a match on the first and the last
    line, groups that touch and groups that do not, an empty file and a body with no final newline."""
    fs = await _seeded(seed=False)
    for path, body in (
        ("/work/ctx/one.txt", "m1\nx\nx\nm2\nm3\nx\nx\nx\nx\nm4"),
        ("/work/ctx/two.txt", "x\nm\nx\n"),
        ("/work/ctx/empty.txt", ""),
        ("/work/ctx/sub/all.txt", "m\nm\n"),
        ("/work/ctx/sub/uni.txt", "é m\nx\n\nm\n"),
    ):
        ok(await fs.write(path=path, content=body, parents=True, authority=SYSTEM))
    return fs


async def _library(
    monkeypatch: pytest.MonkeyPatch,
    line: str,
    name: str,
    world: Callable[[], Awaitable[AsyncVirtualFileSystem]] = _world,
) -> tuple[str, str, int]:
    fs = await world()
    with monkeypatch.context() as patched:
        patched.setitem(programs_module.PROGRAMS, name, _hand_back)
        result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    return result.stdout, result.stderr, result.exit_code


# ---------------------------------------------------------------------------
# grep -r from the grep verb
# ---------------------------------------------------------------------------


SERVED_GREP = (
    "grep -r TODO .",
    "grep -rn 'def ' src",
    "grep -rl alpha .",
    "grep -rnealpha docs",
    "grep -rc alpha docs",
    "grep -rc alpha docs/a.md docs",
    "grep -r return src/lib",
    "grep -rh alpha docs",
    "grep -rH alpha docs/a.md",
    "grep -rn -y BETA docs",
    "grep -rc -i TODO .",
    "grep -rF 'a, b' src",
    "grep -rE 'al(pha|so)' docs",
    "grep -r -e alpha -e beta docs",
    "grep -rq alpha docs; echo $?",
    "grep -rq zzz docs; echo $?",
    "grep -rs alpha nope docs; echo $?",
    "grep -r alpha nope docs; echo $?",
    "grep -r alpha nope docs 2>&1",
    "grep -r zzz docs; echo $?",
    "grep -rn alpha /work/docs/",
    "grep -r alpha docs docs/a.md",
    "grep -rl alpha docs src",
    "grep -R alpha docs",
    "grep --recursive --line-number --ignore-case BETA docs",
    "grep -rn '^$' .",
    "grep -r '' data",
    "cd docs && grep -r alpha",
    "grep -r alpha ./docs",
    "grep -rn x tree",
    "grep -rc x tree",
    "grep -r 'a\\.' src",
    "grep -rG 'in\\(it\\|t\\)' src",
    "grep -r '[0-9][0-9]*' data/numbers.txt",
    "grep -rl alpha docs | head -1",
    "grep -r --color=never alpha docs",
    "grep -r --regexp=alpha docs",
    "grep -r --regexp alpha docs",
    "grep -rL alpha docs",
    "grep -rL alpha docs/a.md src",
    "grep -rw add src",
    "grep -rwi alpha docs",
    "grep -ri INTRO docs",
    "grep -ri KEY src",
    "grep -ri '[a-c]lpha' docs",
    "grep -rni 'LINE OF' docs",
)


@pytest.mark.parametrize("line", SERVED_GREP)
async def test_a_served_grep_prints_what_the_library_prints_at_one_grep_call(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    want = await _library(monkeypatch, line, "grep")
    fs = await _world()
    calls = _spy(monkeypatch, fs, ("grep", "glob", "read", "ls"))
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == want
    assert "read" not in calls
    assert "ls" not in calls
    listed = 1 if " -rc " in line or " -rL " in line else 0
    # A pattern the index cannot look up is refused once, counted beneath its directories, then scanned.
    assert calls in (
        ["grep", *["glob"] * listed],
        ["grep", "grep", *["glob"] * listed],
        ["grep", "glob", "grep", *["glob"] * listed],
    )


_SERVED_CALLS = (["grep"], ["grep", "grep"], ["grep", "glob", "grep"], ["glob", "grep"])
"""The calls of a served line: the index alone; an unindexable pattern refused, counted where it has a
directory, and scanned; or ``-v``, counted and scanned."""

SERVED_LINES = (
    ("grep -rn -C1 m ctx", False),
    ("grep -r -A1 m ctx", False),
    ("grep -rn -B2 m ctx", False),
    ("grep -rnA2 m ctx", False),
    ("grep -r -C0 m ctx", False),
    ("grep -r -A0 m ctx", False),
    ("grep -rh -C1 m ctx", False),
    ("grep -rH -B1 m ctx/two.txt", False),
    ("grep -rn -C1 m ctx/two.txt ctx/sub", False),
    ("grep -rn -C1 m ctx/sub ctx/one.txt", False),
    ("grep -rc -C1 m ctx", True),
    ("grep -rl -C2 m ctx", False),
    ("grep -rL -A1 m ctx", True),
    ("grep -rq -C1 m ctx; echo $?", False),
    ("grep -rn3 m ctx", False),
    ("grep -rn -2 m ctx", False),
    ("grep -r -1 -2 m ctx", False),
    ("grep -r -1n2 m ctx", False),
    ("grep -r -1 --color=never -2 m ctx", False),
    ("grep -r -A1 -C2 m ctx", False),
    ("grep -r -C2 -A1 m ctx", False),
    ("grep -r --context=1 m ctx", False),
    ("grep -r --context 1 m ctx", False),
    ("grep -r --after-context=1 --before-context 2 m ctx", False),
    ("grep -r -C 1 m ctx", False),
    ("grep -rv m ctx", False),
    ("grep -rvn -C1 m ctx", False),
    ("grep -rvc m ctx", True),
    ("grep -rvl m ctx", False),
    ("grep -rvL m ctx", True),
    ("grep -rvq m ctx/sub/all.txt; echo $?", False),
    ("grep -r --invert-match x ctx", False),
    ("grep -rm1 m ctx", False),
    ("grep -rm 2 -n m ctx", False),
    ("grep -r --max-count=1 m ctx", False),
    ("grep -r --max-count 2 m ctx", False),
    ("grep -rm1 -c m ctx", True),
    ("grep -rm2 -c m ctx", True),
    ("grep -rvm1 m ctx", False),
    ("grep -rvm2 -c m ctx", True),
    ("grep -rm1 -A3 m ctx", False),
    ("grep -rnm2 -B1 -A2 m ctx", False),
    ("grep -rm1 -l m ctx", False),
    ("grep -rm1 -L m ctx", True),
    ("grep -rx m ctx", False),
    ("grep -rxn 'm[0-9]' ctx", False),
    ("grep -rxv m ctx", False),
    ("grep -rxc m ctx", True),
    ("grep -rx -e m -e x ctx", False),
    ("grep -rxF m ctx", False),
    ("grep -rx '' ctx", False),
    ("grep -r --line-regexp -C1 m2 ctx", False),
    ("grep -rni -C1 M ctx", False),
    ("grep -rw m ctx", False),
    ("grep -rm 99999999999 m ctx", False),
    ("grep -rB 4294967295 m ctx", False),
    ("grep -r99999999999 m ctx", False),
    ("grep -r --word-regexp -n m ctx", False),
    ("grep -rwF m ctx", False),
)


async def test_a_served_grep_with_invert_and_include_prints_what_the_library_prints_for_every_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every file of the tree ends in ``.txt``, and the library knows no ``--include``."""
    want = await _library(monkeypatch, "grep -rvn -C1 m ctx", "grep", _lines_world)
    fs = await _lines_world()
    calls = _spy(monkeypatch, fs, ("grep", "glob", "read", "ls"))
    result = await run_line(fs, "grep -rvn -C1 --include='*.txt' m ctx", AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == want
    assert calls == ["glob", "grep"]


async def test_a_served_grep_with_context_over_a_list_prints_what_the_library_prints_for_its_operands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    want = await _library(monkeypatch, "grep -rvn -C1 m ctx/two.txt ctx/sub", "grep", _lines_world)
    fs = await _lines_world()
    calls = _spy(monkeypatch, fs, ("grep", "glob", "read", "ls"))
    line = "printf 'ctx/two.txt\\nctx/sub\\n' | grep -vn -C1 m --files-from=-"
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == want
    assert calls == ["glob", "grep"]


@pytest.mark.parametrize(("line", "beneath"), SERVED_LINES)
async def test_a_served_grep_with_context_count_invert_or_line_prints_what_the_library_prints(
    monkeypatch: pytest.MonkeyPatch, line: str, beneath: bool
) -> None:
    want = await _library(monkeypatch, line, "grep", _lines_world)
    fs = await _lines_world()
    calls = _spy(monkeypatch, fs, ("grep", "glob", "read", "ls"))
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == want
    assert calls in [[*first, *(["glob"] if beneath else [])] for first in _SERVED_CALLS]


LIBRARY_LINES = (
    "grep -rxw m ctx",
    "grep -rm0 m ctx",
    "grep -rm0 -c m ctx",
    "grep -rm x m ctx",
    "grep -rm +1 m ctx",
    "grep -rA x m ctx",
    "grep -rB 4294967296 m ctx",
    "grep -rC +1 m ctx",
    "grep -r -A m",
    "grep -r --context m ctx",
    "grep -r --max-count",
    "grep -ro -C1 m ctx",
)


@pytest.mark.parametrize("line", LIBRARY_LINES)
async def test_a_context_count_or_word_form_the_verb_cannot_serve_is_the_librarys(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    want = await _library(monkeypatch, line, "grep", _lines_world)
    fs = await _lines_world()
    calls = _spy(monkeypatch, fs, ("grep", "glob"))
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == want
    assert calls in ([], ["glob"])


LIBRARY_GREP = (
    "grep alpha docs/a.md",
    "grep -ro alpha docs",
    "grep -r '\\<alpha' docs",
    "grep -r '[[:digit:]]' data",
    "grep -rw 'a.b' src",
    "grep -ri 'été' docs",
    "grep -r alpha - < docs/a.md",
    "grep -rf docs/a.md docs",
    "echo alpha | grep alpha",
    "grep -r --include='*.md' alpha docs/a.md",
    "grep -r --null alpha docs",
    "grep -r alpha docs -e",
    "grep -r",
    "grep -r --include='*.{md}' alpha docs",
    "grep -rc --include='*.md' alpha docs",
)


@pytest.mark.parametrize("line", LIBRARY_GREP)
async def test_a_grep_form_the_verb_cannot_serve_is_the_librarys(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    want = await _library(monkeypatch, line, "grep")
    fs = await _world()
    calls = _spy(monkeypatch, fs, ("grep", "glob"))
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == want
    assert calls in ([], ["glob"])


@pytest.mark.parametrize(
    ("line", "stdout"),
    [
        (
            "grep -r --include='*.md' alpha . | sort",
            "./docs/a.md:# alpha\n./docs/a.md:first line of alpha\n./docs/b.md:beta mentions alpha once\n",
        ),
        (
            "grep -rn --include='*.md' --include='*.txt' --exclude='b*' alpha . | sort",
            "./docs/a.md:1:# alpha\n./docs/a.md:2:first line of alpha\n",
        ),
        ("grep -rl --exclude='*.md' alpha . | sort", ""),
        (
            "grep -rE 'al{,1}pha' docs",
            "docs/a.md:# alpha\ndocs/a.md:first line of alpha\ndocs/b.md:beta mentions alpha once\n",
        ),
    ],
)
async def test_a_served_grep_prints_what_gnu_grep_prints_where_the_library_departs(line: str, stdout: str) -> None:
    """Each answer is GNU grep 3.11's over a copy of the seed world, in ``C.UTF-8``."""
    fs = await _world()
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr) == (stdout, "")


async def test_an_include_after_an_exclude_is_the_librarys() -> None:
    fs = await _world()
    result = await run_line(
        fs, "grep -r --exclude='a*' --include='*.md' alpha docs", AGENT, cwd="/work", env=ENVIRONMENT
    )
    await fs.close()
    assert result.stderr == "grep: option '--exclude=a*' is not supported\n"


async def test_a_recursive_grep_over_two_hundred_files_is_one_grep_call(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    for n in range(200):
        body = "needle here\n" if n % 7 == 0 else "hay\n"
        ok(await fs.write(path=f"/docs/d{n % 10}/f{n:03}.md", content=body, parents=True, authority=SYSTEM))
    ok(await fs.grant("/", "agent", "read_write", authority=SYSTEM))
    calls = _spy(monkeypatch, fs, ("grep", "read", "ls", "stat", "glob"))
    result = await run_line(fs, "grep -rn needle /docs", AGENT, cwd="/", env=ENVIRONMENT)
    assert calls == ["stat", "grep"]
    with monkeypatch.context() as patched:
        patched.setitem(programs_module.PROGRAMS, "grep", _hand_back)
        library = await run_line(fs, "grep -rn needle /docs", AGENT, cwd="/", env=ENVIRONMENT)
    await fs.close()
    assert calls.count("read") == 200
    assert result.stdout == library.stdout
    assert result.stdout.count("\n") == 29


async def test_grep_and_find_are_builtins_to_type_on_the_vfs_host() -> None:
    fs = await _world()
    result = await run_line(fs, "type grep find search; command -v glob", AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert result.stdout == ("grep is a shell builtin\nfind is a shell builtin\nsearch is a shell builtin\nglob\n")


# With no recursive flag grep is the shell's own library, which the reference host runs over every case.
# One case each: a named file, a missing file, standard input, a dash operand and a count over several files.
_LIBRARY_GREPS: frozenset[str] = frozenset(
    {
        "programs/grep/matching-lines-from-a-file",
        "programs/grep/missing-file-is-status-two",
        "programs/grep/reads-stdin-from-pipe",
        "programs/grep/dash-operand-is-standard-input",
        "programs/grep/count-with-multiple-files",
    }
)


def _grep_and_find_cases() -> list[tuple[str, str, dict[str, Any], bool, bool]]:
    """Every find case, every recursive grep case, and the few greps that stand for the library."""
    known = _known_failures()
    return [
        case
        for case in _cases()
        if case[0] not in known
        and (
            case[0].startswith("programs/find/")
            or (case[0].startswith("programs/grep/") and "recursive" in case[0])
            or case[0] in _LIBRARY_GREPS
        )
    ]


@pytest.mark.parametrize(
    ("name", "source", "record", "seed", "stderr_exact"),
    _grep_and_find_cases(),
    ids=[case[0] for case in _grep_and_find_cases()],
)
async def test_a_grep_or_find_case_runs_on_the_vfs_host_as_bash_recorded_it(
    name: str, source: str, record: dict[str, Any], seed: bool, stderr_exact: bool
) -> None:
    fs = await _seeded(seed)
    result = await run_line(fs, source, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert result.stdout.encode() == _stream(record, "stdout")
    assert result.exit_code == record["status"]
    want_err = _stream(record, "stderr")
    if stderr_exact:
        assert result.stderr.encode() == want_err
    else:
        assert bool(result.stderr) == bool(want_err)


# ---------------------------------------------------------------------------
# find from the glob verb
# ---------------------------------------------------------------------------


SERVED_FIND = (
    "find .",
    "find docs -name '*.md'",
    "find . -type f",
    "find . -type d",
    "find . -name '[ab].md'",
    "find . -name '????.txt'",
    "find . -iname 'A*'",
    "find tree -iname '?.md'",
    "find tree -ipath 'TREE/?.MD'",
    "find src -path '*lib*'",
    "find . -wholename './src/*.py'",
    "find . -ipath './DOCS/*'",
    "find . -maxdepth 1",
    "find . -maxdepth 0",
    "find . -mindepth 2 -type f",
    "find . -maxdepth 2 -mindepth 2",
    "find docs/a.md",
    "find docs/a.md -type d; echo $?",
    "find nope docs; echo $?",
    "find docs nope 2>&1; echo $?",
    "find /work -name helpers.py",
    "find docs/ -name 'a*'",
    "find . -name '*.md' -print",
    "find . -name '*.md' -a -type f",
    "find . -name '*.txt' -and -name 'n*'",
    "find tree",
    "find tree -type d -name '*'",
    "find . -name '{a,b}.md'",
    "find . -name 'a**'",
    "find . -name '.*'",
    "cd docs && find",
    "find / -name 'a.md'",
    "find . -true",
    "find . -name '*.md' | head -1",
)


@pytest.mark.parametrize("line", SERVED_FIND)
async def test_a_served_find_prints_what_the_library_prints_at_one_glob_call(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    want = await _library(monkeypatch, line, "find")
    fs = await _world()
    calls = _spy(monkeypatch, fs, ("glob", "ls", "stat"))
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == want
    assert "ls" not in calls
    assert calls.count("glob") >= 1 or "-maxdepth 0" in line or "docs/a.md" in line
    starts = _find_starts(line)
    assert calls.count("stat") == starts + line.count("cd ")
    assert calls.count("glob") <= starts


def _find_starts(line: str) -> int:
    """How many starting points the ``find`` of ``line`` names, at least the one it defaults to."""
    words = line.split("find", 1)[1].split("|")[0].split(";")[0].split("2>")[0].split()
    named = 0
    for word in words:
        if word.startswith("-") or word in ("!", "("):
            break
        named += 1
    return max(1, named)


LIBRARY_FIND = (
    "find . -name '*.md' -o -name '*.py'",
    "find . -not -name '*.md'",
    "find . ! -type d",
    "find . -empty",
    "find . -name docs -prune",
    "find . -name '[^a]*'",
    "find . -name '[[:digit:]]*'",
    "find . -name 'a\\*'",
    "find . -type l",
    "find . -print -name '*.md'",
    "find . -name '*.md' -maxdepth 1",
    "find . -print0",
    "find . -bogus",
    "find . -maxdepth x",
    "find . -a -name '*.md'",
    "find . -name '*.md' -a",
    "find . -name",
)


@pytest.mark.parametrize("line", LIBRARY_FIND)
async def test_a_find_form_the_verb_cannot_serve_is_the_librarys(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    want = await _library(monkeypatch, line, "find")
    fs = await _world()
    calls = _spy(monkeypatch, fs, ("glob",))
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == want
    assert calls in ([], ["glob"])


async def test_find_over_two_hundred_files_is_one_glob_call(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    for n in range(200):
        ok(
            await fs.write(
                path=f"/docs/d{n % 10}/f{n:03}.{'md' if n % 2 else 'txt'}", content="x", parents=True, authority=SYSTEM
            )
        )
    ok(await fs.grant("/", "agent", "read_write", authority=SYSTEM))
    calls = _spy(monkeypatch, fs, ("glob", "read", "ls", "stat"))
    result = await run_line(fs, "find /docs -name '*.md'", AGENT, cwd="/", env=ENVIRONMENT)
    await fs.close()
    assert calls == ["stat", "glob"]
    assert result.stdout.count("\n") == 100
    assert result.stdout.splitlines()[:2] == ["/docs/d1/f001.md", "/docs/d1/f011.md"]


# ---------------------------------------------------------------------------
# The verbs with no Unix name
# ---------------------------------------------------------------------------


async def _graph() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    for path in ("/g/a.md", "/g/b.md", "/g/c.md", "/g/sub/d.md"):
        ok(await fs.write(path=path, content="alpha beta gamma\n", parents=True, authority=SYSTEM))
    ok(await fs.mkedge(source="/g/a.md", target="/g/b.md", edge_type="links", authority=SYSTEM))
    ok(await fs.mkedge(source="/g/b.md", target="/g/c.md", edge_type="cites", authority=SYSTEM))
    ok(await fs.grant("/", "ada", "read_write", authority=SYSTEM))
    return fs


@pytest.mark.parametrize(
    ("line", "verb", "stdout", "status"),
    [
        ("glob '*.md' /g", "glob", "/g/a.md\n/g/b.md\n/g/c.md\n/g/sub/d.md\n", 0),
        ("cd /g && glob -t d '*' .", "glob", "/g\n/g/sub\n", 0),
        ("glob -n 1 'a.*' /g", "glob", "/g/a.md\n", 0),
        ("glob -n 0002147483647 'a.*' /g", "glob", "/g/a.md\n", 0),
        ("glob --type=f -- '*' /g/sub", "glob", "/g/sub/d.md\n", 0),
        ("glob --type f '*' /g/sub", "glob", "/g/sub/d.md\n", 0),
        ("traverse -d all outbound /g/a.md", "traverse", "/g/a.md\n/g/b.md\n/g/c.md\n", 0),
        ("traverse meet /g/a.md /g/c.md", "traverse", "/g/a.md\n/g/c.md\n/g/b.md\n", 0),
        ("glob '*.py' /g", "glob", "", 1),
        ("traverse outbound /g/a.md", "traverse", "/g/a.md\n/g/b.md\n", 0),
        ("trav outbound /g/a.md", "traverse", "/g/a.md\n/g/b.md\n", 0),
        ("traverse -d 2 outbound /g/a.md", "traverse", "/g/a.md\n/g/b.md\n/g/c.md\n", 0),
        ("traverse -d 2 -t links outbound /g/a.md", "traverse", "/g/a.md\n/g/b.md\n", 0),
        ("traverse -e -d 2 outbound /g/a.md", "traverse", "/g/a.md\tlinks\t/g/b.md\n/g/b.md\tcites\t/g/c.md\n", 0),
        ("traverse inbound /g/c.md", "traverse", "/g/c.md\n/g/b.md\n", 0),
        ("traverse outbound /g/none.md", "traverse", "", 2),
        ("cd /g && grant sub bob read", "grant", "", 0),
        ("revoke /g bob", "revoke", "", 0),
        ("cd /g && grants a.md", "grants", "/\t*\tread_write\n/\tada\tread_write\n", 0),
        ("edit /g/a.md beta BETA && cat /g/a.md", "edit", "alpha BETA gamma\n", 0),
        ("edit -a /g/a.md a A && cat /g/a.md", "edit", "AlphA betA gAmmA\n", 0),
        ("mkedge -t links /g/c.md /g/a.md && traverse outbound /g/c.md", "mkedge", "/g/c.md\n/g/a.md\n", 0),
        ("rmedge -t links /g/a.md /g/b.md && traverse outbound /g/a.md", "rmedge", "/g/a.md\n", 0),
    ],
)
async def test_a_verb_with_no_unix_name_is_one_call_of_its_verb_as_the_caller(
    monkeypatch: pytest.MonkeyPatch, line: str, verb: str, stdout: str, status: int
) -> None:
    fs = await _graph()
    calls: list[tuple[str, Authority | None]] = []
    original: Callable[..., Any] = getattr(fs, verb)

    def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append((verb, kwargs.get("authority")))
        return original(*args, **kwargs)

    monkeypatch.setattr(fs, verb, spy)
    result = await fs.cli(line + "; echo status=$?", authority=ADA)
    await fs.close()
    assert result.stdout == stdout + f"status={status}\n", result.stderr
    assert calls == [(verb, ADA)]


TROUBLE = frozenset({"glob '*.md' /nope /g", "glob 'a**' /g"})
"""Lines a program could not finish, which print their reason alone, as against a misuse."""


@pytest.mark.parametrize(
    ("line", "stderr", "status"),
    [
        ("glob", "glob: missing pattern\n", 2),
        ("glob -t x '*'", "glob: invalid type: \u2018x\u2019\n", 2),
        ("glob -n 0 '*'", "glob: invalid count: \u20180\u2019\n", 2),
        ("glob '*' -t", "glob: option requires an argument -- 't'\n", 2),
        ("glob '*' --type", "glob: option '--type' requires an argument\n", 2),
        ("glob --bogus '*'", "glob: unrecognized option '--bogus'\n", 2),
        ("edit --all=x /g/a.md a b", "edit: option '--all' doesn't allow an argument\n", 2),
        ("edit /g a b", "edit: /g: Is a directory\n", 1),
        ("traverse outbound", "traverse: missing start\n", 2),
        ("traverse -n x outbound /g/a.md", "traverse: invalid limit: \u2018x\u2019\n", 2),
        ("revoke /g bob extra", "revoke: extra operand \u2018extra\u2019\n", 2),
        ("glob -q '*'", "glob: invalid option -- 'q'\n", 2),
        ("glob '*.md' /nope /g", "glob: /nope: No such file or directory\n", 2),
        (
            "glob 'a**' /g",
            "glob: glob pattern 'a**': '**' inside a component ('a**') — use '**' as a whole path segment\n",
            2,
        ),
        ("search -n x alpha", "search: invalid limit: \u2018x\u2019\n", 2),
        ("search -n 2147483648 alpha", "search: invalid limit: \u20182147483648\u2019\n", 2),
        ("search -n 000 alpha", "search: invalid limit: \u2018000\u2019\n", 2),
        (f"search -n {'9' * 5000} alpha", f"search: invalid limit: \u2018{'9' * 5000}\u2019\n", 2),
        ("glob -n 2147483648 '*'", "glob: invalid count: \u20182147483648\u2019\n", 2),
        ("traverse -d 99999999999 outbound /g/a.md", "traverse: invalid depth: \u201899999999999\u2019\n", 2),
        ("search", "search: missing query\n", 2),
        ("traverse", "traverse: missing method\n", 2),
        ("traverse sideways /g/a.md", "traverse: invalid method: \u2018sideways\u2019\n", 2),
        ("traverse -d x outbound /g/a.md", "traverse: invalid depth: \u2018x\u2019\n", 2),
        ("grant /g bob", "grant: missing level\n", 2),
        ("grant /g bob reed", "grant: invalid level: \u2018reed\u2019\n", 2),
        ("revoke /g", "revoke: missing principal\n", 2),
        ("grants", "grants: missing path\n", 2),
        ("edit /g/a.md zzz y", "edit: /g/a.md: old_string not found in file content.\n", 1),
        ("edit /g/nope.md a b", "edit: /g/nope.md: No such file or directory\n", 1),
        ("edit /g/a.md x", "edit: missing replacement\n", 2),
        ("mkedge /g/a.md /g/b.md", "mkedge: missing edge type; name it with -t\n", 2),
        ("mkedge -t links /g/a.md /g/zz.md", "mkedge: /g/zz.md: No such file or directory\n", 1),
        ("rmedge -t links /g/a.md", "rmedge: missing target\n", 2),
    ],
)
async def test_a_program_misused_says_why_as_gnu_tools_do(line: str, stderr: str, status: int) -> None:
    fs = await _graph()
    result = await fs.cli(line, authority=ADA)
    await fs.close()
    name = line.split()[0]
    misuse = status == 2 and line not in TROUBLE
    help_hint = f"{programs_module.USAGE[name]}Try '{name} --help' for more information.\n" if misuse else ""
    assert result.stderr == stderr + help_hint
    assert result.exit_code == status


async def test_every_host_builtin_prints_one_manual_three_ways() -> None:
    fs = await _steps()
    for name in [*programs_module.PROGRAMS, "sort"]:
        ways = [await _ran(fs, f"{name} --help"), await _ran(fs, f"help {name}"), await _ran(fs, f"man {name}")]
        text = shell_manuals.manual(name)
        assert text
        assert ways == [(text, "", 0)] * 3, name
        if name in programs_module.USAGE:
            assert text.splitlines(keepends=True)[0] == programs_module.USAGE[name]
    assert await _ran(fs, "help trav") == (shell_manuals.manual("traverse"), "", 0)
    assert await _ran(fs, "man trav") == (shell_manuals.manual("traverse"), "", 0)
    assert "On vfs," in (shell_manuals.manual("grep") or "")
    await fs.close()


async def test_grep_on_vfs_serves_the_forms_its_manual_marks() -> None:
    fs = await _steps()
    for line in ("grep -r --include='*.md' refund /d", "grep -r --exclude='*.txt' refund /e"):
        out, err, status = await _ran(fs, line)
        assert (bool(out), err, status) == (True, "", 0), line
    for line in (
        "grep -rc --include='*.md' refund /d",
        "grep -r --include '*.md' refund /d",
        "grep -r --exclude='*.txt' --include='*.md' refund /d",
        "grep -r --include='*.md' refund /d/a.md",
        "grep -ro --include='*.md' zzz /d",
        "grep -rb --include='*.md' refund /d",
        "grep -r --include='a{b,c}' refund /d",
    ):
        _, err, status = await _ran(fs, line)
        assert "is not supported" in err and status == 2, line
    await fs.close()


VERBS = ("read", "write", "edit", "ls", "glob", "grep", "search", "traverse", "stat", "grants", "mkedge")


async def test_a_manual_on_the_vfs_host_calls_no_verb(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _steps()
    calls = _spy(monkeypatch, fs, VERBS)
    started: list[str] = []
    for name, program in list(programs_module.PROGRAMS.items()):

        async def counted(caller: Any, asked: Any, _name: str = name, _program: Any = program) -> Any:
            started.append(_name)
            return await _program(caller, asked)

        monkeypatch.setitem(programs_module.PROGRAMS, name, counted)
    for line in ("help search", "man grep", "help", "sort --version"):
        result = await run_line(fs, line, AGENT, cwd="/", env=ENVIRONMENT)
        assert result.exit_code == 0 and result.stdout, line
    assert (calls, started) == ([], [])
    result = await run_line(fs, "search --help", AGENT, cwd="/", env=ENVIRONMENT)
    assert result.stdout == shell_manuals.manual("search")
    assert (calls, started) == ([], ["search"])
    await fs.close()


async def test_version_on_the_vfs_host() -> None:
    fs = await _steps()
    out, err, status = await _ran(fs, "search --version")
    assert (out, err, status) == (shell_manuals.version("search"), "", 0)
    assert out.startswith("search (vfs shell) ") and out.count("\n") == 1
    assert (await _ran(fs, "sed --version"))[0] == shell_manuals.version("sed")
    await fs.close()


async def test_a_read_after_a_program_that_changes_a_body_sees_the_change() -> None:
    fs = await _graph()
    line = "cat /g/a.md; edit /g/a.md alpha omega; cat /g/a.md; grant /g/b.md ada read; cat /g/a.md"
    result = await fs.cli(line, authority=ADA)
    await fs.close()
    assert result.stdout == "alpha beta gamma\nomega beta gamma\nomega beta gamma\n"


async def test_a_refusal_inside_a_program_is_kept_as_a_warning() -> None:
    fs = await _graph()
    result = await fs.cli("edit /g/nope.md a b; echo $?", authority=ADA)
    await fs.close()
    assert result.stdout == "1\n"
    assert [str(error.kind) for error in result.errors] == ["vfs.not_found"]


async def test_each_program_resolved_by_the_host_is_listed_for_the_machine() -> None:
    assert set(programs_module.PROGRAMS) == {
        "grep",
        "find",
        "glob",
        "search",
        "traverse",
        "grant",
        "revoke",
        "grants",
        "edit",
        "mkedge",
        "rmedge",
        "versions",
        "skills",
    }
    assert not set(programs_module.PROGRAMS) & set(host_module.library_programs())


async def test_the_answer_of_a_line_with_a_served_program_is_a_run() -> None:
    fs = await _world()
    result: Run = await run_line(fs, "grep -rl alpha docs", AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert result.success is True


async def test_a_served_grep_leaves_out_a_body_stored_as_bytes() -> None:
    """A departure from GNU: the grep verb matches text and renderings, never raw bytes, so GNU's
    ``Binary file ... matches`` and a match in UTF-8 written as bytes are not printed."""
    fs = await _world()
    ok(await fs.write(path="/work/bin/raw.dat", data=b"alpha\x00\xff\n", parents=True, authority=SYSTEM))
    ok(await fs.write(path="/work/bin/text.md", data=b"alpha as bytes\n", authority=SYSTEM))
    served = await run_line(fs, "grep -r alpha bin; echo $?", AGENT, cwd="/work", env=ENVIRONMENT)
    library = await run_line(fs, "grep alpha bin/raw.dat bin/text.md", AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert served.stdout == "1\n"
    assert library.stdout == "Binary file bin/raw.dat matches\nbin/text.md:alpha as bytes\n"


async def test_a_served_grep_leaves_out_a_file_the_caller_may_list_but_not_read() -> None:
    """A departure from GNU: no verb tells an unreadable file from one that does not match without
    reading every file, so a served grep is silent where GNU prints ``Permission denied`` and exits 2."""
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/s/open.txt", content="alpha open\n", parents=True, authority=SYSTEM))
    ok(await fs.write(path="/s/secret.txt", content="alpha secret\n", authority=SYSTEM))
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    ok(await fs.set_posture("/bin", "read", authority=SYSTEM))
    ok(await fs.grant("/s", "agent", "list", authority=SYSTEM))
    ok(await fs.grant("/s/open.txt", "agent", "read", authority=SYSTEM))
    served = await run_line(fs, "grep -r alpha /s", AGENT, cwd="/", env=ENVIRONMENT)
    library = await run_line(fs, "grep alpha /s/open.txt /s/secret.txt", AGENT, cwd="/", env=ENVIRONMENT)
    await fs.close()
    assert (served.stdout, served.stderr, served.exit_code) == ("/s/open.txt:alpha open\n", "", 0)
    assert (library.stderr, library.exit_code) == ("grep: /s/secret.txt: Permission denied\n", 2)


def _truncating(fs: AsyncVirtualFileSystem, verb: str, monkeypatch: pytest.MonkeyPatch) -> None:
    original: Callable[..., Any] = getattr(fs, verb)

    async def truncated(*args: Any, **kwargs: Any) -> Rows[EntryRow] | Rows[GrepHit]:
        answer = await original(*args, **kwargs)
        cut = classified(ErrorKind.truncated, detail="the stage's time budget", severity=Severity.warning)
        return answer.model_copy(update={"rows": answer.rows[:1], "errors": [*answer.errors, cut]})

    monkeypatch.setattr(fs, verb, truncated)


@pytest.mark.parametrize(
    ("line", "verb", "stdout", "status"),
    [
        ("grep -rn alpha docs", "grep", "docs/a.md:1:# alpha\ndocs/a.md:2:first line of alpha\n", 2),
        ("grep -rl alpha docs", "grep", "docs/a.md\n", 2),
        ("grep -rc alpha docs", "glob", "docs/a.md:2\n", 2),
        ("find docs -name '*.md'", "glob", "docs/a.md\n", 1),
    ],
)
async def test_a_verb_answer_cut_short_prints_what_it_holds_and_says_so(
    monkeypatch: pytest.MonkeyPatch, line: str, verb: str, stdout: str, status: int
) -> None:
    fs = await _world()
    _truncating(fs, verb, monkeypatch)
    calls = _spy(monkeypatch, fs, ("read", "ls"))
    kept: list[Any] = []
    result = await run_line(fs, line, AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    name = line.split()[0]
    assert (result.stdout, result.exit_code) == (stdout, status)
    assert result.stderr == f"{name}: the answer is incomplete: the stage's time budget\n"
    assert calls == []
    assert kept == []


async def test_grants_of_a_path_the_caller_cannot_see_reads_as_its_unix_error() -> None:
    fs = await _graph()
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    ok(await fs.set_posture("/bin", "read", authority=SYSTEM))
    result = await fs.cli("grants /g/a.md; echo $?", authority=Authority.of(Principal("grace")))
    await fs.close()
    assert (result.stdout, result.stderr) == ("1\n", "grants: /g/a.md: No such file or directory\n")


async def test_grants_prints_one_line_for_each_grant() -> None:
    """Lawful names holding inner spaces, pipes, and non-Latin scripts each print on one line."""
    fs = AsyncVirtualFileSystem()
    names = ("alice smith", "a|b", "\u5c71\u7530\u592a\u90ce", "\u0645\u0631\u064a\u0645")
    for name in names:
        ok(await fs.grant("/w", name, "read", authority=SYSTEM))
    result = await fs.cli("grants /w", authority=ADA)
    listed = ok(await fs.grants("/w", authority=SYSTEM))
    await fs.close()
    assert result.exit_code == 0 and result.stderr == ""
    lines = result.stdout.splitlines()
    assert len(lines) == len(listed.grants or ()) == len(names) + 1
    assert all(len(line.split("\t")) == 3 for line in lines)
    assert {line.split("\t")[1] for line in lines} == {"*", *names}


@pytest.mark.parametrize(
    ("pattern", "names"),
    [
        ("s.md", ["S.md", "s.md"]),
        ("i.md", ["I.md", "i.md", "\u0130.md"]),
        ("k.md", ["k.md"]),
        ("S.MD", ["S.md", "s.md"]),
        ("?.md", ["I.md", "S.md", "i.md", "k.md", "s.md", "\u0130.md", "\u0131.md", "\u017f.md"]),
        ("[a-z].md", ["I.md", "S.md", "i.md", "k.md", "s.md", "\u0130.md"]),
    ],
)
async def test_a_served_find_iname_folds_each_character_as_gnu_find_does(pattern: str, names: list[str]) -> None:
    """Each answer is GNU findutils' in ``C.UTF-8``: the dotted capital I lowers to ``i``, and the long s
    and the dotless i lower to themselves. The Kelvin sign is left out, as a path's NFC fold makes it ``K``."""
    fs = await _world()
    for name in ("\u017f", "\u0131", "\u0130", "s", "i", "k", "S", "I"):
        ok(await fs.write(path=f"/work/fold/{name}.md", content="x", parents=True, authority=SYSTEM))
    result = await run_line(fs, f"find fold -iname '{pattern}'", AGENT, cwd="/work", env=ENVIRONMENT)
    await fs.close()
    assert sorted(result.stdout.splitlines()) == sorted(f"fold/{name}" for name in names)


# ---------------------------------------------------------------------------
# Steps: a finding program reads a list of paths when told to
# ---------------------------------------------------------------------------


async def _steps() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    bodies = {
        "/d/a.md": "refund policy\n30 days\n",
        "/d/b.md": "refund token\n",
        "/d/sub/c.md": "token expiry\nrefund\n",
        "/e/z.md": "refund zeta\n",
        "/e/y.txt": "nothing here\n",
    }
    for path, body in bodies.items():
        ok(await fs.write(path=path, content=body, parents=True, authority=SYSTEM))
    ok(await fs.mkedge(source="/d/a.md", target="/d/b.md", edge_type="cites", authority=SYSTEM))
    ok(await fs.mkedge(source="/d/sub/c.md", target="/d/b.md", edge_type="cites", authority=SYSTEM))
    ok(await fs.grant("/", "agent", "read_write", authority=SYSTEM))
    return fs


async def _ran(fs: AsyncVirtualFileSystem, line: str, cwd: str = "/") -> tuple[str, str, int]:
    result = await fs.cli(line, cwd=cwd, authority=AGENT)
    return result.stdout, result.stderr, result.exit_code


FINDING = ("glob", "grep", "search", "traverse")
UNREAD = "standard input was not read; add --files-from=- to read paths from it\n"


@pytest.mark.parametrize(
    ("line", "stdout"),
    [
        ("grep -rlF refund /d | search token --files-from=-", "/d/b.md\n/d/sub/c.md\n"),
        ("search -n 5 token /d | traverse inbound --files-from=-", "/d/b.md\n/d/sub/c.md\n/d/a.md\n"),
        ("search refund /d | grep -n '30 days' --files-from=-", "/d/a.md:2:30 days\n"),
        (
            "{ search -n 3 policy /d; search -n 3 expiry /d; } | traverse meet --files-from=-",
            "/d/a.md\n/d/sub/c.md\n/d/b.md\n",
        ),
        ("glob -t d sub | grep -l refund --files-from=-", "/d/sub/c.md\n"),
        ('grep -rl refund /d | while read f; do search token "$f"; done', "/d/b.md\n/d/sub/c.md\n"),
    ],
)
async def test_the_steps_of_the_outcome_wanted(line: str, stdout: str) -> None:
    fs = await _steps()
    assert await _ran(fs, line) == (stdout, "", 0)
    await fs.close()


@pytest.mark.parametrize(
    ("listed", "typed"),
    [
        ("glob '*.md' --files-from=-", "glob '*.md' /d/sub /e/z.md /d/a.md"),
        ("glob '*.md' /e --files-from=-", "glob '*.md' /e /d/sub /e/z.md /d/a.md"),
        ("search refund --files-from=-", "search refund /d/sub /e/z.md /d/a.md"),
        ("search -n 2 refund --files-from -", "search -n 2 refund /d/sub /e/z.md /d/a.md"),
        ("grep -n refund --files-from=-", "grep -rn refund /d/sub /e/z.md /d/a.md"),
        ("grep -c refund /d/b.md --files-from=-", "grep -rc refund /d/b.md /d/sub /e/z.md /d/a.md"),
        ("grep -l zzz --files-from=-", "grep -rl zzz /d/sub /e/z.md /d/a.md"),
        ("grep -q refund --files-from=-", "grep -rq refund /d/sub /e/z.md /d/a.md"),
        ("traverse outbound --files-from=-", "traverse outbound /d/sub /e/z.md /d/a.md"),
        ("traverse -e outbound /d/sub/c.md --files-from=-", "traverse -e outbound /d/sub/c.md /d/sub /e/z.md /d/a.md"),
        ("cd /d && glob '*.md' --files-from=list", "glob '*.md' /d/sub /d/a.md"),
        ("cd /d && search refund --files-from=list", "search refund /d/sub /d/a.md"),
        ("cd /d && grep -n refund --files-from=list", "cd /d && grep -rn refund sub a.md"),
        ("cd /d && traverse outbound --files-from=list", "traverse outbound /d/sub /d/a.md"),
    ],
)
async def test_a_list_is_read_as_operands(listed: str, typed: str) -> None:
    fs = await _steps()
    ok(await fs.write(path="/d/list", content="sub\na.md\n", authority=SYSTEM))
    want = await _ran(fs, typed)
    got = await _ran(fs, f"printf '/d/sub\\n/e/z.md\\n/d/a.md\\n' | {listed}" if "=list" not in listed else listed)
    await fs.close()
    assert got == want
    assert want[1:] in (("", 0), ("", 1)), typed
    assert want[0] or "zzz" in typed or "-rq" in typed, typed


def test_a_list_is_lines_and_a_tab_ends_a_path() -> None:
    data = b"\n/d/a.md\n\nsub/c.md\tcites\t/d/b.md\n/d/a.md\n./x/../a.md\n\t/skipped\n/d/\xff.md\n/last"
    assert invocation_module.listed(data, "/d") == [
        ("/d/a.md", "/d/a.md"),
        ("/d/sub/c.md", "sub/c.md"),
        ("/d/�.md", "/d/�.md"),
        ("/last", "/last"),
    ]
    assert invocation_module.listed(b"", "/") == []


async def test_the_option_is_read_by_the_programs_own_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _steps()
    ok(await fs.write(path="/d/opt.md", content="x --files-from=- y\n", authority=SYSTEM))
    ok(await fs.write(path="/--files-from=-", content="refund\n", authority=SYSTEM))
    assert await _ran(fs, "echo /e | grep -rl -e --files-from=- /d") == ("/d/opt.md\n", "", 0)
    assert await _ran(fs, "glob '*' -- --files-from=-") == ("/--files-from=-\n", "", 0)
    assert await _ran(fs, "echo /e | search refund --files-from -") == ("/e/z.md\n", "", 0)
    out, err, status = await _ran(fs, "echo /e | grep refund --files-from -")
    assert (out, status) == ("", 2)
    assert "write it as --files-from=FILE" in err
    assert await _ran(fs, "echo /e | glob -n --files-from=- '*' /d/sub") == (
        "",
        "glob: invalid count: \N{LEFT SINGLE QUOTATION MARK}--files-from=-\N{RIGHT SINGLE QUOTATION MARK}\n"
        + programs_module.USAGE["glob"]
        + "Try 'glob --help' for more information.\n",
        2,
    )
    for line in (
        "glob '*' --files-from=- --files-from=-",
        "search q --files-from=- --files-from /d/list",
        "traverse inbound --files-from=- --files-from=-",
        "grep x --files-from=- --files-from=-",
    ):
        calls = _spy(monkeypatch, fs, FINDING)
        out, err, status = await _ran(fs, f"echo /e | {line}")
        assert (out, status, calls) == ("", 2, []), line
        assert "option '--files-from' given more than once" in err, line
    await fs.close()


@pytest.mark.parametrize(
    "line",
    [
        "glob '*' --files-from=-",
        "search refund --files-from=-",
        "traverse inbound --files-from=-",
        "grep refund --files-from=-",
        "grep -c refund --files-from=-",
        "grep -L refund --files-from=-",
    ],
)
async def test_an_empty_list_finds_nothing_and_calls_no_verb(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    fs = await _steps()
    calls = _spy(monkeypatch, fs, (*FINDING, "stat"))
    for feed in ("true", "printf '\\n\\t/d\\n'"):
        assert await _ran(fs, f"{feed} | {line}") == ("", "", 1)
    assert await _ran(fs, f"{line}") == ("", "", 1)
    await fs.close()
    assert calls == []


@pytest.mark.parametrize(
    ("line", "stdout"),
    [
        ("glob '*.md' --files-from=-", "/d/a.md\n"),
        ("search refund --files-from=-", "/d/a.md\n"),
        ("grep -l refund --files-from=-", "/d/a.md\n"),
        ("traverse inbound --files-from=-", "/d/a.md\n"),
        ("traverse inbound /d/a.md nope", "/d/a.md\n"),
    ],
)
async def test_a_path_that_is_not_there_is_reported_and_the_rest_answer(line: str, stdout: str) -> None:
    fs = await _steps()
    name = line.split()[0]
    out, err, status = await _ran(fs, f"printf '/d/a.md\\nnope\\n' | {line}" if "from" in line else line, cwd="/d")
    await fs.close()
    assert (out, err, status) == (stdout, f"{name}: nope: No such file or directory\n", 2)


GATED = "$'/d/\\x01x'"
"""A path the path gate refuses, as a line spells it: a control character in a segment."""


@pytest.mark.parametrize(
    ("line", "stdout", "verbs"),
    [
        (f"glob '*.md' /d/sub {GATED}", "/d/sub/c.md\n", ["glob"]),
        (f"search zeta /e {GATED}", "/e/z.md\n", ["search"]),
        (f"traverse inbound /d/a.md {GATED}", "/d/a.md\n", ["traverse"]),
        (f"grep -rl zeta /e {GATED}", "/e/z.md\n", ["stat", "grep"]),
        (f"glob '*.md' {GATED}", "", []),
        (f"search zeta {GATED}", "", []),
        (f"traverse inbound {GATED}", "", []),
        (f"grep -rl zeta {GATED}", "", []),
    ],
)
async def test_a_path_the_path_gate_refuses_is_reported_and_reaches_no_verb(
    monkeypatch: pytest.MonkeyPatch, line: str, stdout: str, verbs: list[str]
) -> None:
    fs = await _steps()
    calls = _spy(monkeypatch, fs, (*FINDING, "stat"))
    out, err, status = await _ran(fs, line)
    await fs.close()
    assert (out, status) == (stdout, 2)
    assert err.startswith(f"{line.split()[0]}: /d/\x01x: ")
    assert err.count("\n") == 1
    assert calls == verbs


async def test_a_grep_whose_paths_are_all_absent_calls_no_grep(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _steps()
    calls = _spy(monkeypatch, fs, ("grep", "stat"))
    assert await _ran(fs, "grep -rl refund nope", cwd="/d") == ("", "grep: nope: No such file or directory\n", 2)
    assert await _ran(fs, "grep -rsl refund nope", cwd="/d") == ("", "", 2)
    await fs.close()
    assert calls == ["stat", "stat"]


async def test_a_traverse_whose_starts_are_all_there_makes_no_stat(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _steps()
    calls = _spy(monkeypatch, fs, ("traverse", "stat"))
    assert await _ran(fs, "printf '/d/b.md\\n' | traverse inbound --files-from=-") == (
        "/d/b.md\n/d/a.md\n/d/sub/c.md\n",
        "",
        0,
    )
    assert calls == ["traverse"]
    assert (await _ran(fs, "traverse inbound /d/b.md /nope"))[2] == 2
    assert calls == ["traverse", "traverse", "stat"]
    # A walk the verb refuses found no node, and its starts are not asked after.
    assert (await _ran(fs, "traverse -d 0 inbound /d/b.md"))[2] == 2
    await fs.close()
    assert calls == ["traverse", "traverse", "stat", "traverse"]


@pytest.mark.parametrize(
    ("line", "verbs"),
    [
        ("glob 'f*' --files-from=/many/list", ["read", "glob"]),
        ("search refund --files-from=/many/list", ["read", "search"]),
        ("traverse -n 5000 outbound --files-from=/many/list", ["read", "traverse"]),
        ("traverse outbound --files-from=/many/list", ["read", "traverse", "stat"]),
        ("grep -l refund --files-from=/many/list", ["read", "stat", "grep"]),
        ("grep -L refund --files-from=/many/list", ["read", "stat", "grep"]),
        ("grep -c refund --files-from=- < /many/list", ["read", "stat", "grep"]),
    ],
)
async def test_a_step_with_a_list_is_one_call_of_its_verb(
    monkeypatch: pytest.MonkeyPatch, line: str, verbs: list[str]
) -> None:
    fs = await _steps()
    count = 2000
    for at in range(count):
        ok(
            await fs.write(
                path=f"/many/f{at}", content="refund\n" if at % 2 else "none\n", parents=True, authority=SYSTEM
            )
        )
    ok(await fs.write(path="/many/list", content="".join(f"/many/f{at}\n" for at in range(count)), authority=SYSTEM))
    calls = _spy(monkeypatch, fs, (*FINDING, "stat", "read"))
    out, err, status = await _ran(fs, line)
    await fs.close()
    assert (err, status) == ("", 0)
    assert out
    assert calls == verbs


@pytest.mark.parametrize(
    ("line", "verb"),
    [
        ("echo /d/a.md | search refund", "search"),
        ("echo /d/a.md | glob '*'", "glob"),
        ("echo /d/a.md | traverse inbound /d/b.md", "traverse"),
        ("search refund < /d/a.md", "search"),
        ("glob '*' /d <<< /d/a.md", "glob"),
        ("echo /d | search refund --files-from=/d/list", "search"),
    ],
)
async def test_an_unread_pipe_is_refused(monkeypatch: pytest.MonkeyPatch, line: str, verb: str) -> None:
    fs = await _steps()
    ok(await fs.write(path="/d/list", content="/d\n", authority=SYSTEM))
    calls = _spy(monkeypatch, fs, (*FINDING, "read"))
    assert await _ran(fs, line) == ("", f"{verb}: {UNREAD}", 2)
    await fs.close()
    assert [call for call in calls if call != "read" or "<" not in line] == []


@pytest.mark.parametrize(
    ("line", "stdout"),
    [
        ("search zeta /e </dev/null", "/e/z.md\n"),
        ("echo x | { search zeta /e; }", "/e/z.md\n"),
        ("echo x | while read l; do glob 'z*' /e; done", "/e/z.md\n"),
        ("echo x | grep -rl zeta /e", "/e/z.md\n"),
        ("echo /e | search --help | head -1", programs_module.USAGE["search"]),
    ],
)
async def test_a_pipe_a_program_was_not_handed_is_not_refused(line: str, stdout: str) -> None:
    fs = await _steps()
    assert await _ran(fs, line) == (stdout, "", 0)
    await fs.close()


async def test_grep_keeps_the_order_of_its_list() -> None:
    fs = await _steps()
    out, err, status = await _ran(fs, "printf '/e/z.md\\n/d/sub\\n/d/a.md\\n' | grep -n refund --files-from=-")
    assert (out, err, status) == ("/e/z.md:1:refund zeta\n/d/sub/c.md:2:refund\n/d/a.md:1:refund policy\n", "", 0)
    out, _, _ = await _ran(fs, "search refund /d | grep -l refund --files-from=-")
    await fs.close()
    assert out == "/d/b.md\n/d/sub/c.md\n/d/a.md\n"


async def test_a_list_implies_r_for_grep(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _steps()
    want = await _ran(fs, "grep -rn refund /e/z.md /d")
    calls = _spy(monkeypatch, fs, ("grep", "read", "ls"))
    assert await _ran(fs, "printf '/d\\n' | grep -n refund /e/z.md --files-from=-") == want
    await fs.close()
    assert calls == ["grep"]


@pytest.mark.parametrize(
    "line",
    [
        "grep -rL token /d; echo $?",
        "grep -rL token /d/a.md /d/b.md; echo $?",
        "grep -rL refund /d; echo $?",
        "grep -rL zzz /d /e/y.txt; echo $?",
        "grep -rLq token /d; echo $?",
        "grep -rLc token /d",
        "grep -rlL token /d",
        "grep -r --files-without-match token /d",
        "cd /d && grep -rL token",
    ],
)
async def test_grep_with_capital_l_prints_the_files_that_do_not_match(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    fs = await _steps()
    with monkeypatch.context() as patched:
        patched.setitem(programs_module.PROGRAMS, "grep", _hand_back)
        want = await _ran(fs, line)
    calls = _spy(monkeypatch, fs, ("grep", "glob", "read", "ls"))
    got = await _ran(fs, line)
    await fs.close()
    assert got == want
    assert "read" not in calls
    assert calls.count("grep") == 1


async def test_grep_with_capital_l_over_a_list_prints_the_listed_files_that_do_not_match() -> None:
    fs = await _steps()
    listed = "glob -t f '*' /d /e | grep -L token --files-from=-"
    assert await _ran(fs, listed) == ("/d/a.md\n/e/y.txt\n/e/z.md\n", "", 0)
    assert await _ran(fs, "echo /e/y.txt | grep -L token --files-from=-") == ("/e/y.txt\n", "", 1)
    await fs.close()


@pytest.mark.parametrize(
    "line",
    ["grep -b refund --files-from=-", "grep -o refund --files-from=/d/list /d", "grep -w 'r.fund' --files-from=-"],
)
async def test_a_form_grep_does_not_serve_names_the_forms_that_take_a_list(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    fs = await _steps()
    calls = _spy(monkeypatch, fs, (*FINDING, "read", "stat"))
    out, err, status = await _ran(fs, f"echo /d | {{ {line}; cat; }}")
    await fs.close()
    assert (out, status) == ("/d\n", 0)
    assert err == (
        "grep: --files-from is read only by the forms the index serves "
        "(-E -F -G -n -l -L -c -h -H -s -q -e -i -v -w -x -m -A -B -C -NUM --include --exclude); "
        "write it as --files-from=FILE, and give other forms their files as operands\n"
    )
    assert calls == []


@pytest.mark.parametrize("source", ["printf '/d\\n' | grep -n refund --files-from=-", "grep -n refund --files-from=/l"])
async def test_a_served_grep_that_cannot_answer_a_list_ends_with_its_reason(
    monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    fs = await _steps()
    ok(await fs.write(path="/l", content="/d\n", authority=SYSTEM))
    real = fs.grep

    async def refused(*args: Any, **kwargs: Any) -> Rows[GrepHit]:
        stale = classified(ErrorKind.unavailable, detail="the index is stale")
        return Rows[GrepHit](ops=("grep",), errors=[stale])

    async def cut(*args: Any, **kwargs: Any) -> Rows[GrepHit]:
        answer = await real(*args, **kwargs)
        short = classified(ErrorKind.truncated, detail="the stage's time budget", severity=Severity.warning)
        return answer.model_copy(update={"rows": answer.rows[:2], "errors": [short]})

    async def noted(*args: Any, **kwargs: Any) -> Rows[GrepHit]:
        answer = await real(*args, **kwargs)
        note = classified(ErrorKind.truncated, detail="the rendering was cut short", severity=Severity.info)
        return answer.model_copy(update={"errors": [note]})

    real_glob = fs.glob

    async def noted_beneath(*args: Any, **kwargs: Any) -> Rows[EntryRow]:
        answer = await real_glob(*args, **kwargs)
        note = classified(ErrorKind.unavailable, detail="a mount was skipped", severity=Severity.info)
        return answer.model_copy(update={"errors": [note]})

    with monkeypatch.context() as patched:
        patched.setattr(fs, "grep", refused)
        out, err, status = await _ran(fs, source)
        assert (out, status) == ("", 2)
        assert err.startswith("grep: ") and "the index is stale" in err
    with monkeypatch.context() as patched:
        patched.setattr(fs, "grep", cut)
        result = await fs.cli(source, authority=AGENT)
        assert result.stdout.count("\n") == 2 and result.stdout.startswith("/d/a.md:1:refund policy\n")
        assert (result.stderr, result.exit_code) == ("grep: the answer is incomplete: the stage's time budget\n", 2)
        assert [error.kind for error in result.errors] == [ErrorKind.truncated]
        quiet = source.replace("-n refund", "-q refund")
        assert await _ran(fs, quiet) == ("", "", 0)
    with monkeypatch.context() as patched:
        patched.setattr(fs, "grep", noted)
        out, err, status = await _ran(fs, source)
        assert out.count("\n") == 3 and (err, status) == ("", 0)
        # The glob beneath a listed directory, which -c runs, is read by the same rule.
        patched.setattr(fs, "glob", noted_beneath)
        counted = source.replace("-n refund", "-c refund")
        assert await _ran(fs, counted) == ("/d/a.md:1\n/d/b.md:1\n/d/sub/c.md:1\n", "", 0)
    filtered = source.replace("/d\\n", "/d/a.md\\n").replace("-n refund", "--include='*.md' refund")
    ok(await fs.write(path="/l", content="/d/a.md\n", authority=SYSTEM))
    calls = _spy(monkeypatch, fs, ("grep",))
    assert await _ran(fs, filtered) == (
        "",
        "grep: --include and --exclude need every listed path to be a directory\n",
        2,
    )
    await fs.close()
    assert calls == []


WALL = wall_truncation("narrow it")
BUDGET = classified(ErrorKind.truncated, detail="at the overlay budget; scope with paths", severity=Severity.warning)


@pytest.mark.parametrize(
    ("line", "verb", "cut", "words"),
    [
        ("search refund /d", "search", WALL, "at the wall-time budget; narrow it"),
        ("printf '/d\\n/e\\n' | search refund --files-from=-", "search", WALL, "at the wall-time budget; narrow it"),
        ("glob '*.md' /d", "glob", WALL, "at the wall-time budget; narrow it"),
        ("printf '/d\\n/e\\n' | glob '*.md' --files-from=-", "glob", BUDGET, "at the overlay budget; scope with paths"),
    ],
)
async def test_a_step_whose_answer_was_cut_short_says_so_and_exits_2(
    monkeypatch: pytest.MonkeyPatch, line: str, verb: str, cut: ResultError, words: str
) -> None:
    fs = await _steps()
    whole = await _ran(fs, line)
    assert whole[0].count("\n") > 1 and whole[1:] == ("", 0)
    said = f"{verb}: the answer is incomplete: {words}\n"
    real = getattr(fs, verb)

    async def some(*args: Any, **kwargs: Any) -> Rows[EntryRow] | Ranking:
        answer = await real(*args, **kwargs)
        return answer.model_copy(update={"rows": answer.rows[:1], "errors": [cut]})

    async def nothing(*args: Any, **kwargs: Any) -> Outcome:
        return refused(verb, cut)

    with monkeypatch.context() as patched:
        patched.setattr(fs, verb, some)
        out, err, status = await _ran(fs, line)
        assert out.count("\n") == 1 and out in whole[0]
        assert (err, status) == (said, 2)
    with monkeypatch.context() as patched:
        patched.setattr(fs, verb, nothing)
        result = await fs.cli(line, authority=AGENT)
    await fs.close()
    assert (result.stdout, result.stderr, result.exit_code) == ("", said, 2)
    assert [error.kind for error in result.errors] == [ErrorKind.truncated]


@pytest.mark.parametrize("line", ["search -n 1 zeta /e", "printf '/e\\n' | search -n 1 zeta --files-from=-"])
async def test_a_search_at_a_recall_budget_says_so_and_exits_by_what_it_printed(
    monkeypatch: pytest.MonkeyPatch, line: str
) -> None:
    fs = await _steps()
    real = fs.search
    said = "search: the answer is incomplete: at the overlay budget; scope with paths\n"

    async def lagging(*args: Any, **kwargs: Any) -> Ranking:
        answer = await real(*args, **kwargs)
        return answer.model_copy(update={"errors": [BUDGET]})

    monkeypatch.setattr(fs, "search", lagging)
    found = await fs.cli(line, authority=AGENT)
    assert (found.stdout, found.stderr, found.exit_code) == ("/e/z.md\n", said, 0)
    assert [error.kind for error in found.errors] == [ErrorKind.truncated]
    # A cut search that prints no path cannot say that nothing is there, so it does not exit 1.
    assert await _ran(fs, line.replace("zeta", "nothinglikethis")) == ("", said, 2)
    await fs.close()


async def test_a_long_list_is_split_and_gated_in_one_hop_off_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _steps()
    hops: list[str] = []
    real = invocation_module.call_offloaded

    async def counted(executor: Any, work: Any) -> Any:
        hops.append(work.func.__name__)
        return await real(executor, work)

    monkeypatch.setattr(invocation_module, "call_offloaded", counted)
    lines = [
        "printf '/d\\n/e\\n' | search refund --files-from=-",
        "printf '/d\\n/e\\n' | glob '*.md' --files-from=-",
        "printf '/d\\n/e\\n' | grep -l refund --files-from=-",
        "printf '/d\\n/e\\n' | traverse outbound --files-from=-",
    ]
    inline = [await _ran(fs, line) for line in lines]
    assert hops == []
    monkeypatch.setattr(invocation_module, "LIST_OFFLOAD_BYTES", 7)
    assert [await _ran(fs, line) for line in lines] == inline
    assert hops == []
    monkeypatch.setattr(invocation_module, "LIST_OFFLOAD_BYTES", 6)
    assert [await _ran(fs, line) for line in lines] == inline
    await fs.close()
    assert hops == ["gathered"] * 4


async def test_a_refusal_names_the_list_as_the_line_wrote_it_and_a_hidden_directory_once() -> None:
    fs = AsyncVirtualFileSystem()
    ok(await fs.write(path="/d/a.md", content="refund\n", parents=True, authority=SYSTEM))
    ok(await fs.write(path="/secret/list", content="/d\n", parents=True, authority=SYSTEM))
    ok(await fs.write(path="/secret/s.md", content="refund\n", authority=SYSTEM))
    ok(await fs.set_posture("/", "none", authority=SYSTEM))
    ok(await fs.set_posture("/bin", "read", authority=SYSTEM))
    ok(await fs.grant("/d", "agent", "read", authority=SYSTEM))
    absent = "No such file or directory\n"
    for name, words in (("glob", "'*'"), ("search", "refund"), ("traverse", "inbound"), ("grep", "-l refund")):
        assert await _ran(fs, f"{name} {words} --files-from=/secret/list") == ("", f"{name}: /secret/list: {absent}", 2)
        assert await _ran(fs, f"{name} {words} --files-from=secret/list") == ("", f"{name}: secret/list: {absent}", 2)
    for name, words in (("glob", "'*'"), ("search", "refund"), ("traverse", "inbound")):
        got = await _ran(fs, f"{name} {words} /secret/s.md /secret/nothing")
        assert got == ("", f"{name}: /secret: {absent}", 2)
    await fs.close()


async def test_a_listed_path_that_repeats_a_typed_one_is_read_once() -> None:
    fs = await _steps()
    want = await _ran(fs, "grep -rc refund /d/a.md")
    assert want == ("/d/a.md:1\n", "", 0)
    assert await _ran(fs, "printf '/d/a.md\\n./d//a.md\\n' | grep -c refund /d/a.md --files-from=-") == want
    assert await _ran(fs, "printf '/d/a.md\\n' | search -n 5 policy /d/a.md --files-from=-") == ("/d/a.md\n", "", 0)
    await fs.close()


async def test_a_walk_its_own_limit_cut_is_not_trouble() -> None:
    fs = await _steps()
    assert await _ran(fs, "traverse -n 2 inbound /d/b.md") == ("/d/b.md\n/d/a.md\n", "", 0)
    await fs.close()


async def test_a_note_that_is_not_a_warning_is_not_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _steps()
    real = fs.search

    async def noted(*args: Any, **kwargs: Any) -> Ranking:
        answer = await real(*args, **kwargs)
        note = classified(ErrorKind.truncated, detail="the rendering was cut short", severity=Severity.info)
        return answer.model_copy(update={"errors": [note]})

    monkeypatch.setattr(fs, "search", noted)
    assert await _ran(fs, "search -n 1 zeta /e") == ("/e/z.md\n", "", 0)
    await fs.close()


async def test_a_list_from_a_file_is_one_read_of_the_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _steps()
    ok(await fs.write(path="/l/list", content="/e\n", parents=True, authority=SYSTEM))
    ok(await fs.write(path="/l/bytes", data=b"/e\n\xff\n", authority=SYSTEM))
    reads: list[dict[str, Any]] = []
    real = fs.read

    async def spy(*args: Any, **kwargs: Any) -> Rows[EntryRow]:
        reads.append({"path": args[0], **kwargs})
        return await real(*args, **kwargs)

    monkeypatch.setattr(fs, "read", spy)
    assert await _ran(fs, "cd /l && search zeta --files-from=list") == ("/e/z.md\n", "", 0)
    assert [(read["path"], read["range"], read["authority"]) for read in reads] == [
        ("/l/list", (0, invocation_module.FILES_FROM_BYTES + 1), AGENT)
    ]
    calls = _spy(monkeypatch, fs, FINDING)
    for name in FINDING:
        line = {"glob": "glob '*'", "grep": "grep x", "search": "search x", "traverse": "traverse inbound"}[name]
        assert await _ran(fs, f"{line} --files-from=/l/nope") == (
            "",
            f"{name}: /l/nope: No such file or directory\n",
            2,
        )
        assert await _ran(fs, f"cd /l && {line} --files-from=.") == ("", f"{name}: .: Is a directory\n", 2)
        assert await _ran(fs, f"{line} --files-from=/l/bytes") == ("", f"{name}: /l/bytes: not a text file\n", 2)
    await fs.close()
    assert calls == []


@pytest.mark.parametrize("name", FINDING)
async def test_a_list_past_its_bound_ends_the_program(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    fs = await _steps()
    monkeypatch.setattr(invocation_module, "FILES_FROM_BYTES", 64)
    ok(await fs.write(path="/long", content="/d/a.md\n" * 9, authority=SYSTEM))
    ok(await fs.write(path="/fits", content="/d/a.md\n" * 8, authority=SYSTEM))
    line = {"glob": "glob '*'", "grep": "grep -l refund", "search": "search refund", "traverse": "traverse inbound"}[
        name
    ]
    calls = _spy(monkeypatch, fs, FINDING)
    gathered: list[int] = []
    program = programs_module.PROGRAMS[name]

    async def seen(caller: Any, asked: invocation_module.Invocation) -> Any:
        if asked.stdin is not None:
            gathered.append(len(asked.stdin))
        return await program(caller, asked)

    monkeypatch.setitem(programs_module.PROGRAMS, name, seen)
    want = f"{name}: the list of paths is larger than 16 MiB; narrow the step before it\n"
    assert await _ran(fs, f"{line} --files-from=/long") == ("", want, 2)
    assert await _ran(fs, f"seq 1 300000 | {line} --files-from=-; echo ${{PIPESTATUS[@]}}") == ("141 2\n", want, 0)
    assert calls == []
    assert gathered == [65]
    assert (await _ran(fs, f"{line} --files-from=/fits"))[1:] == ("", 0)
    assert (await _ran(fs, f"cat /fits | {line} --files-from=-"))[1:] == ("", 0)
    await fs.close()


@pytest.mark.parametrize("name", ["glob", "search", "traverse"])
async def test_usage_and_help_name_the_option(name: str) -> None:
    fs = await _steps()
    out, _, status = await _ran(fs, f"{name} --help")
    _, err, _ = await _ran(fs, name)
    await fs.close()
    assert status == 0
    assert "[--files-from=FILE]" in out.splitlines()[0]
    assert "[--files-from=FILE]" in err
    operand = "START" if name == "traverse" else "PATH"
    assert "      --files-from=FILE  " in out
    assert f"  read more {operand}s from FILE, one a line; - is\n" in out


@pytest.mark.parametrize(
    ("authority", "expected"),
    [
        (ADA, "user"),
        (Authority.on_behalf_of({Principal("ada")}, actor=Principal("service:mcp", kind="service")), "agent"),
        (Authority.anonymous(), "user"),
    ],
    ids=["user", "service", "anonymous"],
)
async def test_cli_mkedge_stamps_provenance_from_caller_authority(
    monkeypatch: pytest.MonkeyPatch, authority: Authority, expected: str
) -> None:
    fs = await _graph()
    seen: list[str | None] = []
    original = fs.mkedge

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs.get("provenance"))
        return original(*args, **kwargs)

    monkeypatch.setattr(fs, "mkedge", spy)
    try:
        res = await fs.cli("mkedge -t cites /g/c.md /g/a.md", authority=authority)
        assert res.exit_code == 0, res.stderr
        assert seen == [expected]
        mount: Any = fs.mounts()[0].storage
        async with mount._host.session_factory() as session:
            edges = mount._host.tables.edges
            rows = (await session.execute(edges.select().where(edges.c.edge_type == "cites"))).mappings().all()
        assert any(row["provenance"] == expected for row in rows)
    finally:
        await fs.close()


async def test_a_lines_search_prints_a_tool() -> None:
    fs = AsyncVirtualFileSystem(tool_vectors=False)
    result = await run_line(fs, 'search -n 3 "count words lines bytes"', AGENT, cwd="/", env=ENVIRONMENT)
    assert result.exit_code == 0
    assert "/bin/wc" in result.stdout.splitlines()
    await fs.close()
