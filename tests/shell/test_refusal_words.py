"""What a shell line prints and answers when something goes wrong: a store that failed reads as an
input/output error, a budget that ended a line says so on standard error, a read program prints the
warnings its verb returned, a line that does not parse names where, and a program the shell does not
run explains itself."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem, Decision, StatStep, base, policy
from vfs.authority import Authority, Principal
from vfs.exceptions import ValidationError, exception_for_kind
from vfs.models import EntryRow
from vfs.native import extension
from vfs.paths import Path
from vfs.result_errors import KIND_CONTRACTS, kind_family
from vfs.results import ErrorKind, Rows, Run, classified, refused
from vfs.results.kinds import Severity
from vfs.shell import host as host_module
from vfs.shell import invocation as invocation_module
from vfs.shell import run_line
from vfs.shell.unavailable import UNAVAILABLE_PROGRAMS
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from vfs.results import Ranking, ResultError

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
ANON = Authority.anonymous()

THE_FAMILY = [
    ErrorKind.unavailable,
    ErrorKind.backend_unavailable,
    ErrorKind.schema_mismatch,
    ErrorKind.integrity,
    ErrorKind.in_doubt,
    ErrorKind.program_unavailable,
    "vfs.unavailable.dns",
]


def _fact(kind: str, path: str) -> ResultError:
    """A refusal of ``kind`` at ``path``; a kind outside the vocabulary is built from its family's."""
    known = kind_family(kind) or ErrorKind.unavailable
    return classified(known, Path(path), detail="the store failed").model_copy(update={"kind": kind})


async def _granted() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    return fs


# ---------------------------------------------------------------------------
# A store that failed reads as an input/output error
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", THE_FAMILY)
async def test_a_write_the_store_could_not_make_prints_an_input_output_error(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    fs = await _granted()

    async def failed(**kwargs: Any) -> Any:
        return refused("write", _fact(kind, kwargs["path"]))

    monkeypatch.setattr(fs, "write", failed)
    result = await fs.cli("echo x > /f.md; echo $?", authority=ADA)
    assert result.stdout == "1\n"
    assert result.stderr == "bash: line 1: /f.md: Input/output error\n"
    assert [(str(e.kind), e.severity) for e in result.errors] == [(str(kind), Severity.warning)]


@pytest.mark.parametrize("kind", THE_FAMILY)
async def test_a_read_the_store_could_not_make_prints_an_input_output_error(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    fs = await _granted()

    async def failed(path: str, **kwargs: Any) -> Any:
        return refused("read", _fact(kind, path))

    monkeypatch.setattr(fs, "read", failed)
    result = await fs.cli("cat /f.md; echo status=$?", authority=ADA)
    assert result.stdout == "status=1\n"
    assert result.stderr == "cat: /f.md: Input/output error\n"
    assert [(str(e.kind), e.severity) for e in result.errors] == [(str(kind), Severity.warning)]


async def test_a_listing_the_store_could_not_make_prints_an_input_output_error(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _granted()
    assert (await fs.mkdir("/d", authority=SYSTEM)).success

    async def failed(path: str, **kwargs: Any) -> Any:
        return refused("ls", classified(ErrorKind.backend_unavailable, Path(path), detail="the store failed"))

    monkeypatch.setattr(fs, "ls", failed)
    result = await fs.cli("ls /d", authority=ADA)
    assert (result.stderr, result.exit_code) == ("ls: cannot open directory '/d': Input/output error\n", 2)
    assert [e.kind for e in result.errors] == [ErrorKind.backend_unavailable]


async def test_a_mount_point_removed_recursively_is_busy_and_keeps_its_files() -> None:
    fs = await _granted()
    await fs.add_mount(InMemoryStorage(), "/mnt")
    assert (await fs.write(path="/mnt/kept.md", content="kept", authority=SYSTEM)).success
    result = await fs.cli("rm -rf /mnt; echo status=$?", authority=ADA)
    assert result.stdout == "status=1\n"
    assert result.stderr == "rm: cannot remove '/mnt': Device or resource busy\n"
    assert [e.kind for e in result.errors] == [ErrorKind.busy]
    assert (await fs.read("/mnt/kept.md", authority=SYSTEM)).success


# ---------------------------------------------------------------------------
# A budget that ends a line says so on standard error
# ---------------------------------------------------------------------------


async def test_a_line_its_verb_budget_ended_says_so_on_standard_error() -> None:
    fs = await _granted()
    result = await fs.cli("echo a > /a.md; echo b > /b.md", authority=ADA, limits={"verb_calls": 1})
    assert result.exit_code == 137
    assert result.stderr == "bash: the line stopped at its verb_calls budget of 1\n"
    fact = result.errors[-1]
    assert (fact.kind, fact.data) == (ErrorKind.budget_exhausted, {"budget": "verb_calls", "limit": 1})
    assert "verb_calls budget of 1" in fact.message


async def test_a_line_a_machine_budget_ended_says_so_on_standard_error() -> None:
    fs = await _granted()
    result = await run_line(fs, "while :; do :; done", ADA, limits={"loop_iterations": 50})
    assert result.exit_code == 137
    assert result.stderr == "bash: the line stopped at its loop_iterations budget of 50\n"
    assert result.errors[-1].data == {"budget": "loop_iterations", "limit": 50}


MACHINE_BUDGETS = [
    "verb_calls",
    "loop_iterations",
    "output_bytes",
    "memory_bytes",
    "module_memory_bytes",
    "fuel",
    "nesting",
    "function_depth",
    "source_bytes",
    "tokens",
    "depth",
    "pipeline_stages",
    "stack",
    "brace_words",
    "glob_visits",
]
"""Every budget name the machine and its runtime report when a budget ends a line."""


@pytest.mark.parametrize("name", MACHINE_BUDGETS)
def test_a_budget_is_named_by_the_key_a_caller_passes_or_names_no_size(name: str) -> None:
    ended = {"kind": "budget", "budget": name, "limit": 7}
    fact = host_module.ended_fact(ended)
    data = fact.data or {}
    sentence = host_module.budget_sentence(ended)
    if data["budget"] in host_module.BUDGETS:
        assert data["limit"] == 7
        assert sentence == f"bash: the line stopped at its {data['budget']} budget of 7\n"
    else:
        assert data["budget"] in host_module.UNKEYED_BUDGETS
        assert "limit" not in data
        assert sentence == f"bash: the line stopped at its {data['budget']} budget\n"


async def test_an_output_budget_names_the_key_that_raises_it() -> None:
    fs = await _granted()
    line = "while :; do echo xxxxxxxxxx; done"
    result = await fs.cli(line, authority=ADA, limits={"output_bytes": 100})
    assert result.stderr.endswith("bash: the line stopped at its output_bytes budget of 100\n")
    assert result.errors[-1].data == {"budget": "output_bytes", "limit": 100}


@pytest.mark.parametrize(
    "ended",
    [
        {"kind": "timeout"},
        {"kind": "cancelled"},
        {"kind": "internal", "message": "x"},
        {"kind": "budget"},
    ],
)
def test_only_a_budget_has_a_sentence(ended: dict[str, Any]) -> None:
    assert host_module.budget_sentence(ended) == ""


def test_a_budget_reason_the_host_cannot_read_is_still_a_budget() -> None:
    fact = host_module.ended_fact({"kind": "budget", "message": "unknown"})
    assert (fact.kind, fact.data) == (ErrorKind.budget_exhausted, None)


# ---------------------------------------------------------------------------
# A read program prints the warnings its verb returned
# ---------------------------------------------------------------------------

PENDING = "1 binary in scope is still pending a rendering and not searched; run refresh"


async def test_search_prints_each_warning_of_its_answer_once_and_exits_as_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs = await _granted()
    assert (await fs.write(path="/a/note.md", content="note here", parents=True, authority=SYSTEM)).success
    real = fs.search

    async def warned(query: str, **kwargs: Any) -> Ranking:
        result = await real(query, **kwargs)
        warning = classified(ErrorKind.unavailable, severity=Severity.warning, retryable=True, detail=PENDING)
        return result.model_copy(update={"errors": [*result.errors, warning, warning]})

    monkeypatch.setattr(fs, "search", warned)
    result = await fs.cli("search note /a; echo status=$?", authority=ADA)
    assert result.stdout == "/a/note.md\nstatus=0\n"
    assert result.stderr == f"search: warning: {PENDING}\n"
    assert [e.kind for e in result.errors] == [ErrorKind.unavailable]


async def test_a_read_program_with_no_warning_prints_nothing_more() -> None:
    fs = await _granted()
    assert (await fs.write(path="/a/note.md", content="note here", parents=True, authority=SYSTEM)).success
    result = await fs.cli("search note; glob '*.md' /a", authority=ADA)
    assert result.stderr == ""
    assert result.errors == []


REPORTING = [
    ("glob", "glob", "glob '*.md' /g"),
    ("search", "search", "search alpha /g"),
    ("traverse", "traverse", "traverse outbound /g/a.md"),
    ("grants", "grants", "grants /g/a.md"),
    ("grant", "grant", "grant /g bob read"),
    ("revoke", "revoke", "revoke /g ada"),
    ("versions", "versions", "versions /g/a.md"),
    ("edit", "edit", "edit /g/a.md alpha ALPHA"),
    ("mkedge", "mkedge", "mkedge -t links /g/b.md /g/a.md"),
    ("rmedge", "rmedge", "rmedge -t links /g/a.md /g/b.md"),
    ("skills", "glob", "skills /g"),
]
"""Each program whose verb answer passes through ``report``, its verb, and a line that runs it."""

NOTICE = "the store noticed something"


async def _graph() -> AsyncVirtualFileSystem:
    fs = await _granted()
    for path in ("/g/a.md", "/g/b.md"):
        assert (await fs.write(path=path, content="alpha beta\n", parents=True, authority=SYSTEM)).success
    assert (await fs.mkedge(source="/g/a.md", target="/g/b.md", edge_type="links", authority=SYSTEM)).success
    return fs


_ISO_SECOND = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


@pytest.mark.parametrize(("program", "verb", "line"), REPORTING, ids=[row[0] for row in REPORTING])
async def test_each_reporting_program_prints_its_verbs_warning_and_exits_as_before(
    monkeypatch: pytest.MonkeyPatch, program: str, verb: str, line: str
) -> None:
    plain = await (await _graph()).cli(line + "; echo status=$?", authority=ADA)
    fs = await _graph()
    real = getattr(fs, verb)

    async def warned(*args: Any, **kwargs: Any) -> Any:
        answer = await real(*args, **kwargs)
        warning = classified(ErrorKind.unavailable, severity=Severity.warning, detail=NOTICE)
        return answer.model_copy(update={"errors": [*answer.errors, warning]})

    monkeypatch.setattr(fs, verb, warned)
    result = await fs.cli(line + "; echo status=$?", authority=ADA)
    assert _ISO_SECOND.sub("<ts>", result.stdout) == _ISO_SECOND.sub("<ts>", plain.stdout)
    assert result.stderr == plain.stderr + f"{program}: warning: {NOTICE}\n"
    assert ErrorKind.unavailable in [e.kind for e in result.errors]


def test_the_reporting_programs_are_every_program_but_the_served_two() -> None:
    assert {program for program, _, _ in REPORTING} | {"grep", "find"} == set(host_module.PROGRAMS)


# ---------------------------------------------------------------------------
# A line that does not parse names where, what was expected and whether it ended too soon
# ---------------------------------------------------------------------------

SYNTAX_TABLE = [
    ("echo hi\necho 'x", 2, 8, 15, ["'"], True),
    ("echo 'abc", 1, 10, 9, ["'"], True),
    ('echo "x', 1, 8, 7, ['"'], True),
    ("echo $(ls", 1, 10, 9, [")"], True),
    ("ls |", 1, 5, 4, ["<command>"], True),
    ("a && && b", 1, 6, 5, ["<command>"], False),
    ("echo )", 1, 6, 5, ["<end of command>"], False),
    ("if true; then echo", 1, 19, 18, ["fi"], True),
    ("while true; done", 1, 13, 12, ["do"], False),
]


@pytest.mark.parametrize(("line", "row", "column", "offset", "expected", "incomplete"), SYNTAX_TABLE)
async def test_a_syntax_error_names_its_place_and_what_was_expected(
    line: str, row: int, column: int, offset: int, expected: list[str], incomplete: bool
) -> None:
    result = await AsyncVirtualFileSystem().cli(line, authority=ADA)
    assert (result.success, result.exit_code, result.statuses, len(result.errors)) == (False, 2, (), 1)
    fact = result.errors[0]
    assert fact.kind == ErrorKind.syntax
    data = fact.data or {}
    assert set(data) == {"line", "column", "offset", "expected", "incomplete", "text", "caret"}
    assert (data["line"], data["column"], data["offset"]) == (row, column, offset)
    assert (data["expected"], data["incomplete"]) == (expected, incomplete)
    assert data["text"] == line.split("\n")[row - 1]


async def test_a_syntax_error_prints_as_bash_and_its_display_shows_a_caret() -> None:
    result = await AsyncVirtualFileSystem().cli("echo )", authority=ADA)
    assert result.stderr == "bash: line 1: syntax error near unexpected token `)'\n"
    assert str(result).endswith("\necho )\n     ^")
    assert (result.errors[0].data or {})["caret"] == 5


async def test_the_caret_sits_under_the_character_at_the_offset() -> None:
    result = await AsyncVirtualFileSystem().cli("\techo é )", authority=ADA)
    data = result.errors[0].data or {}
    assert data["text"][data["caret"]] == ")"
    assert str(result).endswith("\n\techo é )\n\t       ^")


async def test_a_control_character_in_the_text_is_escaped_in_the_display() -> None:
    result = await AsyncVirtualFileSystem().cli("echo \x1b )", authority=ADA)
    assert str(result).endswith("\necho \\x1b )\n          ^")


@pytest.mark.parametrize(("char", "escape"), [("\u202e", "\\u202e"), ("\U000e0001", "\\U000e0001")])
async def test_a_format_character_in_the_text_is_escaped_in_the_display(char: str, escape: str) -> None:
    result = await AsyncVirtualFileSystem().cli(f"echo {char} )", authority=ADA)
    assert str(result).splitlines()[-2:] == [f"echo {escape} )", " " * (6 + len(escape)) + "^"]


async def test_the_text_of_a_long_line_is_cut_to_the_window() -> None:
    result = await AsyncVirtualFileSystem().cli("echo " + "x" * 200_000 + " )", authority=ADA)
    data = result.errors[0].data or {}
    assert len(data["text"]) == host_module.CARET_WINDOW
    assert data["text"][data["caret"]] == ")"


async def test_a_place_at_the_end_of_the_line_puts_the_caret_past_its_text() -> None:
    result = await AsyncVirtualFileSystem().cli("ls |", authority=ADA)
    data = result.errors[0].data or {}
    assert (data["text"], data["caret"]) == ("ls |", 4)


async def test_a_refusal_names_its_construct_and_reason() -> None:
    result = await AsyncVirtualFileSystem().cli("eval ls", authority=ADA)
    fact = result.errors[0]
    data = fact.data or {}
    assert fact.kind == ErrorKind.unsupported
    assert (data["construct"], data["offset"], data["line"]) == ("eval", 0, 1)
    assert data["reason"].startswith("dynamic evaluation")
    assert result.stderr.startswith("bash: line 1: eval: ")


async def test_a_start_budget_names_no_place() -> None:
    result = await AsyncVirtualFileSystem().cli("echo " + "x " * 600_000, authority=ADA)
    fact = result.errors[0]
    assert fact.kind == ErrorKind.budget_exhausted
    assert "line" not in (fact.data or {})
    assert "column" not in (fact.data or {})
    assert fact.data == {"budget": "source_bytes", "limit": 1048576}
    assert result.stderr == "bash: source_bytes budget of 1048576 exceeded\n"
    assert result.exit_code == 2


async def test_a_start_fault_names_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("internal", "boom", {})

    monkeypatch.setattr(extension(), "ShellMachine", broken)
    result = await run_line(AsyncVirtualFileSystem(), "echo hi", ADA)
    assert [(e.kind, e.data) for e in result.errors] == [(ErrorKind.internal, None)]
    assert (result.stderr, result.exit_code) == ("bash: boom\n", 2)


async def test_a_syntax_error_crosses_the_wire_with_its_fields() -> None:
    result = await AsyncVirtualFileSystem().cli("echo )", authority=ADA)
    for payload in (result.to_payload(), result.to_payload(max_errors=1)):
        back = Run.from_payload(payload)
        assert back.errors[0].data == result.errors[0].data


async def test_a_budget_and_a_roll_keep_the_caret() -> None:
    failed = await AsyncVirtualFileSystem().cli("echo )", authority=ADA)
    warnings = [classified(ErrorKind.not_found, Path(f"/w{n}"), severity=Severity.warning) for n in range(5)]
    run = Run(
        ops=("cli",),
        stdout="".join(f"line {n}\n" for n in range(2_000)),
        errors=[*warnings, failed.errors[0]],
        exit_code=2,
    )
    for text in (run.to_str(budget=2_000), run.to_str(max_errors=1)):
        assert text.endswith("\necho )\n     ^")
    budgeted = run.to_str(budget=2_000)
    assert len(budgeted) <= 2_000
    assert sum(line.startswith("[output truncated: ") for line in budgeted.splitlines()) == 1
    assert len(run.errors) == 6


def test_the_syntax_kind_is_a_child_of_invalid() -> None:
    assert ErrorKind.syntax == "vfs.invalid.syntax"
    assert kind_family("vfs.invalid.syntax") == ErrorKind.syntax
    assert kind_family("vfs.invalid.syntax.later") == ErrorKind.syntax
    assert ErrorKind.syntax in KIND_CONTRACTS
    assert exception_for_kind(ErrorKind.syntax) is ValidationError


# ---------------------------------------------------------------------------
# A program the shell does not run explains itself; trav is traverse
# ---------------------------------------------------------------------------

# The fifteen of the scope, less `man`, which prints manuals.
THE_FIFTEEN = [
    "rev",
    "comm",
    "paste",
    "column",
    "readlink",
    "realpath",
    "ln",
    "du",
    "df",
    "yes",
    "md5sum",
    "sha256sum",
    "base64",
    "less",
]


async def test_awk_and_the_fifteen_answer_127_and_awk_names_its_substitutes() -> None:
    fs = AsyncVirtualFileSystem()
    names = ["awk", *THE_FIFTEEN]
    result = await fs.cli("; ".join(f"{name} x; echo $?" for name in names), authority=ADA)
    assert result.stdout == "127\n" * len(names)
    awk = result.stderr.splitlines()[0]
    assert awk.startswith("bash: line 1: awk: command not found; ")
    assert all(word in awk for word in ("cut", "sed", "while read"))
    assert len(result.stderr.splitlines()) == len(names)


def test_rg_is_not_found_and_names_grep_r_which_searches_through_the_index() -> None:
    assert UNAVAILABLE_PROGRAMS["rg"] == "command not found; use grep -r, which searches a tree through the index"
    assert host_module.UNKNOWN_PROGRAMS["rg"] == UNAVAILABLE_PROGRAMS["rg"]


async def test_each_unavailable_program_prints_its_hint_and_leaves_one_warning() -> None:
    fs = AsyncVirtualFileSystem()
    names = sorted(UNAVAILABLE_PROGRAMS)
    served = set(extension().SHELL_PROGRAMS) | set(host_module.PROGRAMS)
    assert not served & set(UNAVAILABLE_PROGRAMS), "a served program is never refused"
    for start in range(0, len(names), host_module.LINE_FACTS):
        batch = names[start : start + host_module.LINE_FACTS]
        result = await fs.cli("; ".join(f"{name} --version; echo $?" for name in batch), authority=ADA)
        assert result.stdout == "127\n" * len(batch)
        printed = result.stderr.splitlines()
        assert printed == [f"bash: line 1: {name}: {UNAVAILABLE_PROGRAMS[name]}" for name in batch]
        assert [(e.kind, e.severity) for e in result.errors] == [(ErrorKind.unrecognized, Severity.warning)] * len(
            batch
        )


async def test_a_typo_and_a_function_of_a_hinted_name_keep_their_meaning() -> None:
    fs = AsyncVirtualFileSystem()
    result = await fs.cli("nosuch; echo $?; uv() { echo mine; }; uv", authority=ADA)
    assert result.stdout == "127\nmine\n"
    assert result.stderr == "bash: line 1: nosuch: command not found\n"
    assert result.errors == []


async def test_trav_is_traverse_as_the_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _granted()
    for path in ("/g/a.md", "/g/b.md"):
        assert (await fs.write(path=path, content="x", parents=True, authority=SYSTEM)).success
    assert (await fs.mkedge(source="/g/a.md", target="/g/b.md", edge_type="links", authority=SYSTEM)).success
    calls: list[Authority | None] = []
    real = fs.traverse

    async def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(kwargs.get("authority"))
        return await real(*args, **kwargs)

    monkeypatch.setattr(fs, "traverse", spy)
    short = await fs.cli("trav outbound /g/a.md; echo $?", authority=ADA)
    full = await fs.cli("traverse outbound /g/a.md; echo $?", authority=ADA)
    assert (short.stdout, short.stderr) == (full.stdout, full.stderr) == ("/g/a.md\n/g/b.md\n0\n", "")
    assert calls == [ADA, ADA]
    assert short.ops == ("cli",)
    assert "trav" not in host_module.PROGRAMS


async def test_a_function_named_trav_wins() -> None:
    fs = await _granted()
    result = await fs.cli("trav() { echo mine; }; trav outbound /", authority=ADA)
    assert result.stdout == "mine\n"


# ---------------------------------------------------------------------------
# A refusal beneath /tmp names the caller's folder
# ---------------------------------------------------------------------------


async def test_a_line_that_names_another_folder_is_told_its_own() -> None:
    fs = AsyncVirtualFileSystem()
    session = await fs.session("c", principal="ada")
    other = await fs.session("d", principal="ada")
    assert (await other.write(path="/tmp/ada/d/notes.txt", content="hers")).success

    told = await session.cli("cat /tmp/ada/d/notes.txt; cat /tmp/ada/d/never.txt; echo done")
    through_none = await fs.cli("cat /tmp/ada/d/notes.txt", authority=ADA)
    inside = await session.cli("cat /tmp/ada/c/never.txt")

    words = "cat: /tmp/ada/d/notes.txt: No such file or directory\n"
    never = "cat: /tmp/ada/d/never.txt: No such file or directory\n"
    sentence = "bash: the temporary directory of this session is /tmp/ada/c\n"
    assert told.stderr == words + sentence + never + sentence
    assert told.stdout == "done\n"
    none = "bash: this call was made through no session, and a temporary directory is reached only through its session"
    assert through_none.stderr == words + none + "\n"
    assert inside.stderr == "cat: /tmp/ada/c/never.txt: No such file or directory\n"


@pytest.mark.parametrize(
    "line",
    [
        "cd /tmp/ada/d",
        "echo hi > /tmp/ada/d/new.txt",
        "cp /tmp/ada/d/notes.txt /tmp/ada/c/",
        "mv /tmp/ada/d/notes.txt /tmp/ada/c/",
        "rm -r /tmp/ada/d",
        "ls /tmp/ada/d",
    ],
)
async def test_every_program_that_fails_at_another_folder_prints_its_words_and_then_the_sentence(line: str) -> None:
    fs = AsyncVirtualFileSystem()
    session = await fs.session("c", principal="ada")
    other = await fs.session("d", principal="ada")
    assert (await other.write(path="/tmp/ada/d/notes.txt", content="hers")).success

    told = await session.cli(line)

    sentence = "bash: the temporary directory of this session is /tmp/ada/c\n"
    assert told.stderr.endswith("No such file or directory\n" + sentence) and told.stderr.count(sentence) == 1
    assert told.stderr.count("\n") == 2


async def test_a_program_that_says_nothing_of_another_folder_is_told_nothing() -> None:
    fs = AsyncVirtualFileSystem()
    session = await fs.session("c", principal="ada")
    await fs.session("d", principal="ada")

    asked = await session.cli("test -e /tmp/ada/d/notes.txt; echo $?")

    assert (asked.stdout, asked.stderr) == ("1\n", "")


# ---------------------------------------------------------------------------
# A refused stat is a warning of the line and is never read as absence
# ---------------------------------------------------------------------------


class _RefusingStatStorage(InMemoryStorage):
    """In-memory storage that refuses ``stat`` (and optionally ``ls``) on selected mount-relative paths."""

    def __init__(
        self,
        *,
        kind: ErrorKind,
        refuse_paths: frozenset[str] | None = None,
        with_path: bool = True,
        refuse_ls: bool = False,
    ) -> None:
        super().__init__()
        self.active = False
        self._kind = kind
        self._refuse_paths = refuse_paths
        self._with_path = with_path
        self._refuse_ls = refuse_ls

    async def stat(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
        if self.active:
            path = kwargs.get("path")
            paths = kwargs.get("paths")
            asked = [path] if path is not None else list(paths or ())
            if self._refuse_paths is None or any(str(p) in self._refuse_paths for p in asked):
                target = (asked[0] if asked else None) if self._with_path else None
                return refused(
                    "stat",
                    classified(self._kind, target, detail="storage refused stat"),
                    answer=Rows[EntryRow],
                )
        return await super().stat(*args, **kwargs)

    async def ls(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
        if self.active and self._refuse_ls:
            path = kwargs.get("path")
            target = path if self._with_path else None
            return refused(
                "ls",
                classified(self._kind, target, detail="storage refused ls"),
                answer=Rows[EntryRow],
            )
        return await super().ls(*args, **kwargs)


async def _work_fs_with_refused_stat(
    kind: ErrorKind,
    *,
    refuse_paths: frozenset[str] | None = frozenset({"/f.txt"}),
    with_path: bool = True,
    refuse_ls: bool = False,
) -> tuple[AsyncVirtualFileSystem, _RefusingStatStorage]:
    fs = await _granted()
    storage = _RefusingStatStorage(kind=kind, refuse_paths=refuse_paths, with_path=with_path, refuse_ls=refuse_ls)
    await fs.add_mount(storage, "/work", authority=SYSTEM)
    assert (await fs.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success
    assert (await fs.write(path="/work/sub/nested.txt", content="beta\n", parents=True, authority=SYSTEM)).success
    assert (await fs.mkdir("/other", authority=SYSTEM)).success
    assert (await fs.grant("/work", "ada", "read_write", authority=SYSTEM)).success
    storage.active = True
    return fs, storage


async def test_a_refused_stat_is_a_warning_of_the_line() -> None:
    line = "[ -e /work/f.txt ] || echo first-run"

    # Storage double refusing stat for unavailable, timeout, and budget_exhausted.
    for kind in (ErrorKind.unavailable, ErrorKind.timeout, ErrorKind.budget_exhausted):
        fs, _ = await _work_fs_with_refused_stat(kind)
        run = await fs.cli(line, authority=ADA)
        assert (run.exit_code, run.stdout, run.stderr) == (0, "first-run\n", ""), kind
        assert [(e.kind, e.severity) for e in run.errors] == [(kind, Severity.warning)], kind

    # Real zero-hop exhaustion carrying path=None.
    fs_hop = await _granted()
    assert (await fs_hop.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success
    token = base._hop_budget.set(0)
    try:
        run_hop = await fs_hop.cli(line, authority=ADA)
    finally:
        base._hop_budget.reset(token)
    assert (run_hop.exit_code, run_hop.stdout, run_hop.stderr) == (0, "first-run\n", "")
    assert [(e.kind, e.severity, e.path) for e in run_hop.errors] == [
        (ErrorKind.budget_exhausted, Severity.warning, None)
    ]

    # @policy denying stat -> vfs.permission_denied.policy warning.
    fs_pol = await _granted()
    assert (await fs_pol.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success

    @policy
    async def deny_stat(step: StatStep) -> Decision:
        if str(step.path) == "/work/f.txt":
            return Decision.deny("stat denied by policy")
        return Decision.allow()

    fs_pol.add_policy(deny_stat)
    run_pol = await fs_pol.cli(line, authority=ADA)
    assert (run_pol.exit_code, run_pol.stdout, run_pol.stderr) == (0, "first-run\n", "")
    assert [(e.kind, e.severity) for e in run_pol.errors] == [(ErrorKind.policy_denied, Severity.warning)]

    # Anonymous caller on a closed posture -> vfs.unauthenticated warning.
    fs_posture = AsyncVirtualFileSystem()
    assert (await fs_posture.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success
    assert (await fs_posture.set_posture("/work", "none", authority=SYSTEM)).success
    run_anon = await fs_posture.cli(line, authority=ANON)
    assert (run_anon.exit_code, run_anon.stdout, run_anon.stderr) == (0, "first-run\n", "")
    assert [(e.kind, e.severity) for e in run_anon.errors] == [(ErrorKind.unauthenticated, Severity.warning)]

    # Lookup misses stay silent with no warning in Run.errors:
    # named caller beneath a none posture (hidden -> not_found).
    run_hidden = await fs_posture.cli(line, authority=ADA)
    assert (run_hidden.exit_code, run_hidden.stdout, run_hidden.stderr) == (0, "first-run\n", "")
    assert run_hidden.errors == []

    # Absent path (vfs.not_found), through a non-directory (vfs.wrong_kind), meta path (vfs.invalid with path),
    # control character and overlong path (vfs.invalid with path=None).
    fs_miss = await _granted()
    assert (await fs_miss.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success
    long_path = "/" + "a" * 5000
    for miss_line in (
        "[ -e /work/absent.txt ] || echo first-run",
        "[ -e /work/f.txt/child ] || echo first-run",
        "[ -e /.vfs/x ] || echo first-run",
        "[ -e $'/work/\x01bad' ] || echo first-run",
        f"[ -e {long_path} ] || echo first-run",
    ):
        run_miss = await fs_miss.cli(miss_line, authority=ADA)
        assert (run_miss.exit_code, run_miss.stdout, run_miss.stderr) == (0, "first-run\n", ""), miss_line
        assert run_miss.errors == [], miss_line


async def test_test_builtins_stay_silent_status_1_on_refused_stat() -> None:
    forms = ("[ -e {target} ]", "test -e {target}", "[[ -e {target} ]]")

    for kind in (ErrorKind.unavailable, ErrorKind.timeout, ErrorKind.budget_exhausted):
        fs, _ = await _work_fs_with_refused_stat(kind)
        for form in forms:
            run = await fs.cli(form.format(target="/work/f.txt"), authority=ADA)
            assert (run.exit_code, run.stdout, run.stderr) == (1, "", ""), (kind, form)
            assert [(e.kind, e.severity) for e in run.errors] == [(kind, Severity.warning)], (kind, form)

    fs_pol = await _granted()
    assert (await fs_pol.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success

    @policy
    async def deny_stat(step: StatStep) -> Decision:
        if str(step.path) == "/work/f.txt":
            return Decision.deny("stat denied by policy")
        return Decision.allow()

    fs_pol.add_policy(deny_stat)
    for form in forms:
        run_pol = await fs_pol.cli(form.format(target="/work/f.txt"), authority=ADA)
        assert (run_pol.exit_code, run_pol.stdout, run_pol.stderr) == (1, "", ""), form
        assert [(e.kind, e.severity) for e in run_pol.errors] == [(ErrorKind.policy_denied, Severity.warning)], form

    fs_posture = AsyncVirtualFileSystem()
    assert (await fs_posture.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success
    assert (await fs_posture.set_posture("/work", "none", authority=SYSTEM)).success
    for form in forms:
        run_anon = await fs_posture.cli(form.format(target="/work/f.txt"), authority=ANON)
        assert (run_anon.exit_code, run_anon.stdout, run_anon.stderr) == (1, "", ""), form
        assert [(e.kind, e.severity) for e in run_anon.errors] == [(ErrorKind.unauthenticated, Severity.warning)], form

    fs_miss = await _granted()
    assert (await fs_miss.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success
    for target in ("/work/absent.txt", "/work/f.txt/child", "/.vfs/x", "/" + "a" * 5000):
        for form in forms:
            run_miss = await fs_miss.cli(form.format(target=target), authority=ADA)
            assert (run_miss.exit_code, run_miss.stdout, run_miss.stderr) == (1, "", ""), (target, form)
            assert run_miss.errors == [], (target, form)


async def test_commands_print_the_words_of_the_stat_refusal() -> None:
    cases = (
        (ErrorKind.unavailable, "Input/output error", ErrorKind.unavailable),
        (ErrorKind.permission_denied, "Permission denied", ErrorKind.policy_denied),
        (ErrorKind.timeout, "Connection timed out", ErrorKind.timeout),
        (ErrorKind.budget_exhausted, "Resource temporarily unavailable", ErrorKind.budget_exhausted),
    )
    commands = (
        "ls /work/f.txt",
        "cd /work/f.txt",
        "stat /work/f.txt",
        "date -r /work/f.txt",
        "chmod u+r /work/f.txt",
        "cp /work/f.txt /other/out.txt",
        "mv /work/f.txt /other/out.txt",
        "touch -c /work/f.txt",
        "grep alpha /work/f.txt",
        "find /other -newer /work/f.txt",
        "find /work -size +0c",
        "grep -r alpha /work/f.txt",
        "find /work/f.txt",
        "echo x > /work/f.txt",
    )

    for storage_kind, errno_text, expected_kind in cases:
        if storage_kind == ErrorKind.permission_denied:
            fs = await _granted()
            assert (await fs.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success
            assert (await fs.mkdir("/other", authority=SYSTEM)).success

            @policy
            async def deny_f(step: StatStep) -> Decision:
                targets = (step.path,) if step.path is not None else (step.paths or ())
                if any(str(p) == "/work/f.txt" for p in targets):
                    return Decision.deny("stat blocked")
                return Decision.allow()

            fs.add_policy(deny_f)
        else:
            fs, _ = await _work_fs_with_refused_stat(storage_kind)

        for command in commands:
            run = await fs.cli(command, authority=ADA)
            expected_phrase = (
                "Operation not permitted"
                if command.startswith("chmod ") and storage_kind == ErrorKind.permission_denied
                else errno_text
            )
            assert run.exit_code != 0, (storage_kind, command, run.stderr)
            assert expected_phrase in run.stderr, (storage_kind, command, run.stderr)
            assert "No such file or directory" not in run.stderr, (storage_kind, command, run.stderr)
            assert "Invalid argument" not in run.stderr, (storage_kind, command, run.stderr)
            assert [(e.kind, e.severity) for e in run.errors] == [(expected_kind, Severity.warning)], (
                storage_kind,
                command,
                run.errors,
            )

        # file prints cannot open with the refusal wording on stdout, exits 0, and keeps the warning.
        run_file = await fs.cli("file /work/f.txt", authority=ADA)
        assert (run_file.exit_code, run_file.stderr) == (0, ""), (storage_kind, run_file)
        assert f"cannot open `/work/f.txt' ({errno_text})" in run_file.stdout, (storage_kind, run_file.stdout)
        assert [(e.kind, e.severity) for e in run_file.errors] == [(expected_kind, Severity.warning)]

        # tree prints [error opening dir] and exits 2 with the warning kept.
        run_tree = await fs.cli("tree /work/f.txt", authority=ADA)
        assert run_tree.exit_code == 2 and "[error opening dir]" in run_tree.stdout, (storage_kind, run_tree)
        assert [(e.kind, e.severity) for e in run_tree.errors] == [(expected_kind, Severity.warning)]

    # Host-served grep -r with path=None batch stat refusal reports the refusal wording and keeps the warning.
    fs_batch, _ = await _work_fs_with_refused_stat(ErrorKind.budget_exhausted, with_path=False)
    run_grep_batch = await fs_batch.cli("grep -r alpha /work/f.txt", authority=ADA)
    assert run_grep_batch.exit_code == 2
    assert "Resource temporarily unavailable" in run_grep_batch.stderr
    assert [(e.kind, e.severity) for e in run_grep_batch.errors] == [(ErrorKind.budget_exhausted, Severity.warning)]

    # Host-served grep -r and find report Not a directory on vfs.wrong_kind without recording a warning.
    fs_plain = await _granted()
    assert (await fs_plain.write(path="/work/f.txt", content="alpha\n", parents=True, authority=SYSTEM)).success
    for line in ("grep -r alpha /work/f.txt/child", "find /work/f.txt/child"):
        run_notdir = await fs_plain.cli(line, authority=ADA)
        assert run_notdir.exit_code != 0 and "Not a directory" in run_notdir.stderr, (line, run_notdir)
        assert run_notdir.errors == [], (line, run_notdir.errors)

    # ls -la with a refused parent stat falls back to unshown (d--x--x--x, no r/w) on .. and records the warning.
    fs_parent, _ = await _work_fs_with_refused_stat(ErrorKind.unavailable, refuse_paths=frozenset({"/"}))
    run_ls = await fs_parent.cli("ls -la /work/sub", authority=ADA)
    assert run_ls.exit_code == 0 and run_ls.stderr == "", run_ls
    assert "d--x--x--x directory .." in run_ls.stdout, run_ls.stdout
    assert "drwxrwxrwx directory .." not in run_ls.stdout, run_ls.stdout
    assert [(e.kind, e.severity) for e in run_ls.errors] == [(ErrorKind.unavailable, Severity.warning)]

    # cat and sed fall through to read when stat fails, keeping the stat warning.
    fs_read, _ = await _work_fs_with_refused_stat(ErrorKind.unavailable)
    run_cat = await fs_read.cli("cat /work/f.txt", authority=ADA)
    assert (run_cat.exit_code, run_cat.stdout, run_cat.stderr) == (0, "alpha\n", "")
    assert [(e.kind, e.severity) for e in run_cat.errors] == [(ErrorKind.unavailable, Severity.warning)]
    run_sed = await fs_read.cli("sed 's/alpha/ALPHA/' /work/f.txt", authority=ADA)
    assert (run_sed.exit_code, run_sed.stdout, run_sed.stderr) == (0, "ALPHA\n", "")
    assert [(e.kind, e.severity) for e in run_sed.errors] == [(ErrorKind.unavailable, Severity.warning)]

    # cd with CDPATH skips absent entries and fails immediately on a refused stat.
    fs_cdpath, _ = await _work_fs_with_refused_stat(ErrorKind.timeout, refuse_paths=frozenset({"/sub"}))
    run_cdpath = await fs_cdpath.cli("CDPATH=/other:/work cd sub", authority=ADA)
    assert run_cdpath.exit_code == 1
    assert "Connection timed out" in run_cdpath.stderr
    assert [(e.kind, e.severity) for e in run_cdpath.errors] == [(ErrorKind.timeout, Severity.warning)]


def test_reason_keeps_detail_for_timeout_budget_and_truncation() -> None:
    assert invocation_module.host_error_code(ErrorKind.truncated) == "invalid"
    assert invocation_module.host_error_message(ErrorKind.truncated) == "Invalid argument"
    assert invocation_module.host_error_code(ErrorKind.timeout) == "timed_out"
    assert invocation_module.host_error_message(ErrorKind.timeout) == "Connection timed out"
    assert invocation_module.host_error_code(ErrorKind.budget_exhausted) == "temporarily_unavailable"
    assert invocation_module.host_error_message(ErrorKind.budget_exhausted) == "Resource temporarily unavailable"
    assert invocation_module.host_error_code(ErrorKind.authority_budget) == "temporarily_unavailable"
    assert invocation_module.host_error_message(ErrorKind.authority_budget) == "Resource temporarily unavailable"

    timeout_fact = classified(ErrorKind.timeout, Path("/bin/fail_deadline"), detail="deadline passed")
    budget_fact = classified(ErrorKind.budget_exhausted, Path("/big.sh"), detail="exec depth exceeded the budget of 16")
    truncated_fact = classified(ErrorKind.truncated, Path("/work"), detail="at the wall-time budget")
    assert invocation_module.reason(timeout_fact) == "deadline passed"
    assert invocation_module.reason(budget_fact) == "exec depth exceeded the budget of 16"
    assert invocation_module.reason(truncated_fact) == "the answer is incomplete: at the wall-time budget"


async def test_glob_with_refused_stat_stays_unexpanded_with_warning() -> None:
    # Refused ls leaves the glob literal with the warning kept.
    fs_ls, _ = await _work_fs_with_refused_stat(ErrorKind.unavailable, refuse_paths=frozenset(), refuse_ls=True)
    run_ls = await fs_ls.cli("echo /work/*.txt", authority=ADA)
    assert (run_ls.exit_code, run_ls.stdout, run_ls.stderr) == (0, "/work/*.txt\n", "")
    assert [(e.kind, e.severity) for e in run_ls.errors] == [(ErrorKind.unavailable, Severity.warning)]

    # Refused stat on a literal final segment (exists) or trailing slash (is_dir) stays literal with warning kept.
    fs_exists, _ = await _work_fs_with_refused_stat(ErrorKind.timeout, refuse_paths=frozenset({"/sub/nested.txt"}))
    run_exists = await fs_exists.cli("echo /work/*/nested.txt", authority=ADA)
    assert (run_exists.exit_code, run_exists.stdout, run_exists.stderr) == (0, "/work/*/nested.txt\n", "")
    assert [(e.kind, e.severity) for e in run_exists.errors] == [(ErrorKind.timeout, Severity.warning)]

    fs_dir, _ = await _work_fs_with_refused_stat(ErrorKind.budget_exhausted, refuse_paths=frozenset({"/sub"}))
    run_dir = await fs_dir.cli("echo /work/s*/", authority=ADA)
    assert (run_dir.exit_code, run_dir.stdout, run_dir.stderr) == (0, "/work/s*/\n", "")
    assert [(e.kind, e.severity) for e in run_dir.errors] == [(ErrorKind.budget_exhausted, Severity.warning)]
