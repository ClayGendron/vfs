"""The words of ``/bin`` run by the real programs, over the caller's files, by ``exec`` and in a line."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

import pytest

from tests.support.caller_files import ANN, body_of, put
from vfs import AsyncVirtualFileSystem
from vfs.programs.store import PROGRAM_WORDS
from vfs.programs.words import WITHHELD_WORDS

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.results import Run

FILES: Final = {
    "/work/names.txt": "alice\nbob\n",
    "/work/other.txt": "alice\ncarol\n",
    "/work/log": "one zz\ntwo\n",
    "/work/d.json": '{"a": 41}\n',
}
"""What stands before each run."""

UTILS: Final[dict[str, tuple[list[str], int, str]]] = {
    "base64": (["names.txt"], 0, "YWxpY2UKYm9iCg==\n"),
    "cmp": (["names.txt", "names.txt"], 0, ""),
    "column": (["names.txt"], 0, "alice"),
    "comm": (["-12", "names.txt", "other.txt"], 0, "alice\n"),
    "df": (["/work"], 0, "/work"),
    "diff": (["names.txt", "other.txt"], 1, "bob"),
    "du": (["-a", "/work"], 0, "/work"),
    "less": (["names.txt"], 0, "alice\nbob\n"),
    "ln": (["names.txt", "link"], 1, ""),
    "md5sum": (["names.txt"], 0, "5bbb24cc4ae90eab7f33a3b35a5d9f3c  names.txt\n"),
    "paste": (["names.txt", "other.txt"], 0, "alice\talice\nbob\tcarol\n"),
    "readlink": (["-f", "names.txt"], 0, "/work/names.txt\n"),
    "realpath": (["names.txt"], 0, "/work/names.txt\n"),
    "rev": (["names.txt"], 0, "ecila\nbob\n"),
    "sha256sum": (["names.txt"], 0, "464165db627e0547246fff8acfc08662c1aea3b98d9884434e4e7bee3d681b0e  names.txt\n"),
}
"""The words, what each exits with and prints; the one left out has no end of its own."""


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    for path, body in FILES.items():
        await put(kernel, path, body)
    yield kernel
    await kernel.close()


async def _line(fs: AsyncVirtualFileSystem, line: str) -> tuple[int, str, str]:
    ran = await fs.cli(f"cd /work; {line}", authority=ANN)
    return ran.exit_code, ran.stdout, ran.stderr


async def _exec(fs: AsyncVirtualFileSystem, word: str, *args: str, **asked: Any) -> Run:
    asked.setdefault("cwd", "/work")
    return await fs.exec(f"/bin/{word}", list(args), authority=ANN, **asked)


@pytest.mark.programs("utils")
@pytest.mark.parametrize("word", UTILS)
async def test_each_word_of_utils_runs_over_a_relative_name(fs: AsyncVirtualFileSystem, word: str) -> None:
    args, status, holds = UTILS[word]
    ran = await _exec(fs, word, *args)
    assert (ran.exit_code, ran.success) == (status, True), ran
    assert holds in ran.stdout


def test_every_served_word_of_utils_is_run_here() -> None:
    assert {*UTILS, "yes"} == {word for word, program in PROGRAM_WORDS.items() if program == "utils"} - WITHHELD_WORDS


@pytest.mark.programs("utils")
async def test_a_word_of_utils_in_a_line_and_in_a_directory_it_cannot_enter(fs: AsyncVirtualFileSystem) -> None:
    assert await _line(fs, "cat names.txt | rev | sort | head -1") == (0, "bob\n", "")
    assert await _line(fs, "echo names.txt other.txt | xargs -n 1 rev") == (0, "ecila\nbob\necila\nlorac\n", "")
    await put(fs, "/d:1/a")
    for directory, reason in (("/gone", "No such file or directory"), ("/d:1", "Invalid argument")):
        ran = await _exec(fs, "rev", cwd=directory)
        assert (ran.exit_code, ran.success, ran.errors) == (125, True, [])
        assert ran.stderr == f"wasiverse: cannot enter working directory {directory}: {reason}\n"


@pytest.mark.programs("utils")
async def test_a_program_without_an_end_runs_until_its_budget_whatever_reads_it() -> None:
    fs = AsyncVirtualFileSystem(shell_budgets={"output_bytes": 1 << 20})
    ran = await fs.cli('yes | head -2; echo "${PIPESTATUS[@]}"', authority=ANN)
    assert ran.stdout == "y\ny\n141 0\n"
    assert [error.message for error in ran.errors] == [
        "Budget exhausted: the run stopped at its output_bytes budget of 1048576"
    ]


@pytest.mark.programs("jq", "awk")
async def test_jq_and_awk_take_a_pipe_on_either_side_and_write_a_file(fs: AsyncVirtualFileSystem) -> None:
    assert await _line(fs, "cat d.json | jq '.a + 1' | cat") == (0, "42\n", "")
    assert await _line(fs, "jq .a d.json | awk '{print $1 * 2}' | jaq .") == (0, "82\n", "")
    assert await _line(fs, """awk 'BEGIN { print "x" > "out.txt" }'; cat out.txt""") == (0, "x\n", "")
    assert await body_of(fs, "/work/out.txt") == "x\n"
    assert await _line(fs, "jq --help | head -1") == (0, "NAME\n", "")


@pytest.mark.programs("jq")
async def test_a_jq_script_imports_the_file_beside_it(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/lib/add.jq", "def more: . + 1;\n")
    await put(fs, "/work/lib/main.jq", 'import "add" as add {search: "./"}; .a | add::more\n')
    ran = await _exec(fs, "jq", "-f", "/work/lib/main.jq", "d.json")
    assert (ran.exit_code, ran.stdout, ran.errors) == (0, "42\n", []), ran


@pytest.mark.programs("perl")
async def test_perl_is_handed_words_variables_and_a_module_beside_its_script(fs: AsyncVirtualFileSystem) -> None:
    script = 'print "@ARGV $ENV{A} $ENV{HOME}\\n"; print STDERR "told\\n"; exit 3'
    ran = await _exec(fs, "perl", "-e", script, "a b", "*", env={"A": "1"})
    assert (ran.stdout, ran.stderr, ran.exit_code, ran.success) == ("a b * 1 /home/ann\n", "told\n", 3, True)
    assert await _line(fs, "perl -e 'exit 3'; echo $?") == (0, "3\n", "")
    await put(fs, "/lib/Greet.pm", 'package Greet; sub hi { "hi\\n" } 1;\n')
    await put(fs, "/lib/main.pl", "use FindBin; use lib $FindBin::Bin; use Greet; print Greet::hi();\n")
    ran = await _exec(fs, "perl", "/lib/main.pl")
    assert (ran.stdout, ran.stderr, ran.exit_code) == ("hi\n", "", 0)


@pytest.mark.programs("sqlite3", "rg")
async def test_sqlite3_and_rg_run_over_the_callers_files_with_no_warning(fs: AsyncVirtualFileSystem) -> None:
    made = await _exec(fs, "sqlite3", "t.db", "create table t(a); insert into t values (1),(2); select sum(a) from t;")
    assert (made.stdout, made.stderr, made.exit_code, made.errors) == ("3\n", "", 0, [])
    again = await _exec(fs, "sqlite3", "t.db", "select count(*) from t;")
    assert (again.stdout, again.errors) == ("2\n", [])
    found = await _exec(fs, "rg", "--no-heading", "zz", "log")
    assert (found.stdout, found.exit_code, found.errors) == ("one zz\n", 0, [])


@pytest.mark.programs("rg")
async def test_rg_reads_its_input_only_where_its_path_is_a_dash(fs: AsyncVirtualFileSystem) -> None:
    assert await _line(fs, "echo zzz-piped | rg zz -") == (0, "zzz-piped\n", "")
    status, printed, _ = await _line(fs, "echo zzz-piped | rg zz")
    assert (status, "one zz" in printed, "zzz-piped" in printed) == (0, True, False)


@pytest.mark.programs("perl")
async def test_a_rewind_puts_back_what_a_word_changed(fs: AsyncVirtualFileSystem) -> None:
    session = await fs.session("s1", principal="ann")
    await session.start_turn("t1")
    await session.start_turn("t2")
    script = 'open F, ">names.txt"; print F "new\\n"; close F; open G, ">made"; print G "x"; close G; unlink "log"'
    ran = await session.exec("/bin/perl", ["-e", script], cwd="/work")
    assert (ran.exit_code, ran.stderr, ran.errors) == (0, "", []), ran
    after = {path: await body_of(fs, path) for path in ("/work/names.txt", "/work/made", "/work/log")}
    assert after == {"/work/names.txt": "new\n", "/work/made": "x", "/work/log": None}
    await session.rewind(before_turn="t2", files=True)
    assert await body_of(fs, "/work/made") is None
    assert {path: await body_of(fs, path) for path in FILES} == FILES
