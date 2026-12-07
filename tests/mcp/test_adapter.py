"""The wire adapter: an answer projected to one MCP reply, its text within the budget and a line's shown output.

A line runs on an in-memory file system where its status is what a shell gives it; a long line is built as a
``Run`` directly, since its size is the point. Every reply is checked against its revision by mcp-types' own
wire models, and the performance pin counts calls and lengths, never time.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from importlib.metadata import version
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any

import mcp_types
import pytest
from mcp_types import methods
from packaging.requirements import Requirement

import vfs.mcp.adapter
from vfs.base import AsyncVirtualFileSystem
from vfs.mcp.adapter import (
    PAYLOAD_ERROR_BUDGET,
    STRUCTURED_REVISIONS,
    TEXT_ONLY_REVISIONS,
    to_call_tool_result,
)
from vfs.models import EntryRow, Node
from vfs.paths import Path
from vfs.results import (
    ErrorKind,
    Grant,
    Grants,
    Graph,
    Maintenance,
    Outcome,
    ResultError,
    Rows,
    Run,
    Severity,
    classified,
    refused,
)
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.results.execution import LINE_HINT
from vfs.results.render import render_errors

if TYPE_CHECKING:
    from collections.abc import Callable

REPO = FilePath(__file__).resolve().parents[2]
MODERN = "2025-11-25"
"""A revision that carries a structured answer."""
_MARKER = re.compile(r"\[output truncated: (\d+) characters? removed, (\d+) rows? remaining(?:; ([^\]]+))?\]")
_ELIDED = "vfs.elided"
_CAT = "cat: /nope: No such file or directory\n"


def _numbered(count: int, word: str = "line") -> str:
    return "".join(f"{word} {i}\n" for i in range(1, count + 1))


def _cat_warning() -> ResultError:
    return classified(ErrorKind.not_found, Path("/nope"), severity=Severity.warning)


def _text(reply: mcp_types.CallToolResult) -> str:
    """The reply's one block, which is a text block."""
    assert len(reply.content) == 1
    block = reply.content[0]
    assert isinstance(block, mcp_types.TextContent)
    return block.text


def _structured(reply: mcp_types.CallToolResult) -> dict[str, Any]:
    assert isinstance(reply.structured_content, dict)
    return reply.structured_content


def _elided(structured: dict[str, Any]) -> list[dict[str, Any]]:
    """The errors that carry the wire's mark of a cut line."""
    return [error for error in structured["errors"] if _ELIDED in error.get("data", {})]


def _marker_counts(text: str) -> tuple[int, int]:
    found = _MARKER.search(text)
    assert found is not None, text[-300:]
    return int(found.group(1)), int(found.group(2))


async def _notes() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/notes/a.md", content="alpha\n", parents=True)
    return fs


def _long_line() -> Run:
    """30,000 printed lines, one line of standard error, one warning, exit 1."""
    return Run(
        ops=("cli",),
        stdout=_numbered(30_000),
        stderr="cat: /nope: No such file\n",
        exit_code=1,
        statuses=((0, 1),),
        errors=[_cat_warning()],
    )


def _medium_line() -> Run:
    """200 printed lines, one warning, exit 1."""
    return Run(ops=("cli",), stdout=_numbered(200, "row"), exit_code=1, statuses=((1,),), errors=[_cat_warning()])


def _listing(count: int, errors: list[ResultError] | None = None) -> Rows[EntryRow]:
    rows = [EntryRow(path=Path(f"/big/f{i:05d}.md"), kind="file") for i in range(count)]
    return Rows[EntryRow](ops=("ls",), rows=rows, errors=errors or [])


# ---------------------------------------------------------------------------
# The verdict and the status line
# ---------------------------------------------------------------------------


async def test_a_line_that_exits_one_is_no_tool_error_and_says_its_status() -> None:
    """Breaks if the status sets the verdict, or if a line that exited 1 prints no status."""
    fs = await _notes()
    for line in ("false", "grep nomatch /notes/a.md"):
        reply = to_call_tool_result(await fs.cli(line), revision=MODERN)
        assert reply.is_error is False, line
        assert _text(reply) == "[exit status: 1]", line
        structured = _structured(reply)
        assert (structured["success"], structured["exit_code"], structured["statuses"]) == (True, 1, [[1]]), line


async def test_a_line_that_does_not_parse_is_a_tool_error() -> None:
    fs = await _notes()
    answer = await fs.cli("for x in a; do")
    reply = to_call_tool_result(answer, revision=MODERN)
    structured = _structured(reply)
    assert reply.is_error is True
    assert reply.is_error == (not structured["success"])
    assert structured["exit_code"] == 2
    own = str(answer)
    assert own and not own.endswith("\n")
    assert _text(reply) == f"{own}\n[exit status: 2]"


async def test_a_line_that_exits_zero_has_no_status_line() -> None:
    """Breaks if the status line is appended when the exit code is 0."""
    fs = await _notes()
    answer = await fs.cli("cat /notes/a.md")
    reply = to_call_tool_result(answer, revision=MODERN)
    assert _text(reply) == "alpha\n" == str(answer)


# ---------------------------------------------------------------------------
# The cut, and the output the structured answer shows
# ---------------------------------------------------------------------------


def test_a_long_line_keeps_its_text_within_the_budget_and_its_streams_to_what_the_text_shows() -> None:
    """Breaks if the status line is placed outside the budget, or the warning's counts are not the marker's."""
    answer = _long_line()
    reply = to_call_tool_result(answer, revision=MODERN)
    text = _text(reply)
    structured = _structured(reply)
    assert len(text) <= RENDER_CHARACTER_BUDGET
    assert text.endswith(f"\n\n{render_errors([_cat_warning()])}\n[exit status: 1]")
    assert text.partition("[output truncated: ")[0] == structured["stdout"]
    assert answer.stdout.startswith(structured["stdout"])
    assert structured["stderr"] == ""
    removed, rows = _marker_counts(text)
    warning = structured["errors"][-1]
    assert _elided(structured) == [warning]
    assert (warning["kind"], warning["severity"]) == (ErrorKind.truncated, Severity.warning)
    assert warning["data"][_ELIDED] == {"characters": removed, "rows": rows}
    assert removed == len(answer.stdout) + len(answer.stderr) - len(structured["stdout"])
    assert LINE_HINT in warning["message"]
    assert answer.stdout.count("\n") == 30_000


def test_a_cut_that_reaches_the_error_stream_splits_it_at_the_seam() -> None:
    """Breaks if the shown head is split between the streams anywhere but where standard output ends."""
    answer = Run(ops=("cli",), stdout=_numbered(3), stderr=_numbered(30_000, "err"), exit_code=1)
    reply = to_call_tool_result(answer, revision=MODERN)
    structured = _structured(reply)
    assert _text(reply).partition("[output truncated: ")[0] == structured["stdout"] + structured["stderr"]
    assert structured["stdout"] == answer.stdout
    assert answer.stderr.startswith(structured["stderr"])
    assert 0 < len(structured["stderr"]) < len(answer.stderr)
    assert (answer.stdout + answer.stderr).startswith(structured["stdout"] + structured["stderr"])


def test_a_line_that_fits_is_sent_whole_with_no_warning() -> None:
    """The line's own rollup of refusals not kept is a ``truncated`` warning too, and stays as it is."""
    rollup = classified(
        ErrorKind.truncated,
        detail="3 more refusals inside the line are not kept",
        data={"vfs.rollup": {"count": 3, "sources": []}},
        severity=Severity.warning,
    )
    answer = Run(ops=("cli",), stdout=_numbered(20), stderr=_CAT, exit_code=1, errors=[_cat_warning(), rollup])
    structured = _structured(to_call_tool_result(answer, revision=MODERN))
    assert (structured["stdout"], structured["stderr"]) == (answer.stdout, answer.stderr)
    assert _elided(structured) == []
    assert [error["kind"] for error in structured["errors"]] == [ErrorKind.not_found, ErrorKind.truncated]
    assert structured["errors"][-1]["data"] == {"vfs.rollup": {"count": 3, "sources": []}}


def test_exec_names_no_hint_in_its_warning() -> None:
    answer = Run(ops=("exec",), stdout=_numbered(30_000))
    structured = _structured(to_call_tool_result(answer, revision=MODERN))
    [warning] = _elided(structured)
    assert warning["message"] == "Truncated"


def test_the_text_bound_holds_at_every_budget() -> None:
    """Breaks if the status line is left out of the budget, or the streams stop being a head of the text."""
    answer = _medium_line()
    output = answer.stdout + answer.stderr
    unbudgeted = len(_text(to_call_tool_result(answer, revision=MODERN)))
    floor = len(_text(to_call_tool_result(answer, revision=MODERN, budget=1)))
    over = []
    for budget in range(200, unbudgeted + 30):
        reply = to_call_tool_result(answer, revision=MODERN, budget=budget)
        text = _text(reply)
        structured = _structured(reply)
        shown = structured["stdout"] + structured["stderr"]
        if len(text) > budget:
            over.append(budget)
        assert output.startswith(shown) and text.startswith(shown), budget
        assert text.endswith("[exit status: 1]"), budget
    assert over == list(range(200, floor))


def test_an_older_revision_gets_the_same_text_and_no_structured_answer() -> None:
    for answer in (_long_line(), _medium_line(), Run(ops=("cli",), exit_code=1)):
        modern = _text(to_call_tool_result(answer, revision=MODERN))
        for revision in ("2024-11-05", "2025-03-26"):
            reply = to_call_tool_result(answer, revision=revision)
            assert reply.structured_content is None
            assert _text(reply) == modern


# ---------------------------------------------------------------------------
# The revisions and the extra
# ---------------------------------------------------------------------------


def test_the_extra_admits_only_the_mcp_types_minor_whose_revisions_are_placed() -> None:
    """Breaks if the bound is widened past the minor whose revisions the two sets place."""
    extra = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["optional-dependencies"]["mcp"]
    requirements = [Requirement(line) for line in extra if Requirement(line).name == "mcp-types"]
    assert len(requirements) == 1
    [bound] = requirements
    assert bound.specifier.contains(version("mcp-types"))
    for later in ("2.4.0", "2.4.0a1", "3.0.0"):
        assert not bound.specifier.contains(later, prereleases=True), later


def test_every_known_revision_is_placed_and_an_unknown_one_raises() -> None:
    """Breaks if a revision moves between the two sets, or a set loses one."""
    assert set(mcp_types.version.KNOWN_PROTOCOL_VERSIONS) == STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS
    assert not STRUCTURED_REVISIONS & TEXT_ONLY_REVISIONS
    assert {"2024-11-05", "2025-03-26"} == TEXT_ONLY_REVISIONS
    with pytest.raises(ValueError, match="2099-01-01"):
        to_call_tool_result(Run(ops=("cli",)), revision="2099-01-01")


def _answers_of_every_type() -> list[Outcome]:
    node = Node(path=Path("/walk/a.md"), kind="file", depth=0)
    return [
        Run(ops=("cli",), stdout="out\n", exit_code=1, statuses=((1,),)),
        Run(ops=("cli",), exit_code=2, errors=[classified(ErrorKind.invalid, detail="syntax error")]),
        _listing(3),
        refused("ls", classified(ErrorKind.permission_denied, detail="no")),
        Graph(ops=("traverse",), nodes=(node,)),
        Grants(ops=("grants",), grants=(Grant(principal_id="ada", path_prefix="/docs", level="read"),)),
        Maintenance(ops=("rebuild",)),
        Outcome(errors=[_cat_warning()]),
    ]


def test_every_reply_passes_its_revisions_check() -> None:
    for revision in sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS):
        for answer in _answers_of_every_type():
            reply = to_call_tool_result(answer, revision=revision)
            wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
            served = methods.serialize_server_result("tools/call", revision, wire)
            expected = isinstance(answer, Run) and revision in STRUCTURED_REVISIONS
            assert ("structuredContent" in served) == expected, (revision, type(answer).__name__)


# ---------------------------------------------------------------------------
# Every other answer, the errors and the budget
# ---------------------------------------------------------------------------


def test_an_answer_of_rows_is_its_budgeted_text_and_its_verdict() -> None:
    answer = _listing(10_000)
    reply = to_call_tool_result(answer, revision=MODERN)
    assert _text(reply) == answer.to_str(budget=32_768, max_errors=100)
    assert len(_text(reply)) <= RENDER_CHARACTER_BUDGET
    assert reply.structured_content is None
    assert reply.is_error is False
    failed = _listing(10_000, [classified(ErrorKind.unavailable, Path("/big"))])
    assert to_call_tool_result(failed, revision=MODERN).is_error is True


def test_an_answer_of_rows_rolls_its_errors_past_the_error_budget() -> None:
    """Breaks if an answer other than a ``Run`` is drawn without the error budget, and so with every error."""
    warnings = [classified(ErrorKind.not_found, Path(f"/w{i:03}"), severity=Severity.warning) for i in range(150)]
    answer = _listing(3, warnings)
    rolled = answer.to_str(budget=32_768, max_errors=100)
    assert rolled != answer.to_str(budget=32_768)
    assert len(rolled.split("\n\n")[-1].split("\n")) == 2
    assert _text(to_call_tool_result(answer, revision=MODERN)) == rolled


def test_a_projection_reaches_the_text_of_an_answer_of_rows() -> None:
    """Breaks if the projection is dropped on the way to the text of an answer other than a ``Run``."""
    answer = _listing(3)
    projected = answer.to_str(projection=("path", "kind"), budget=32_768, max_errors=100)
    assert projected != answer.to_str(budget=32_768, max_errors=100)
    assert _text(to_call_tool_result(answer, revision=MODERN, projection=("path", "kind"))) == projected


def test_a_bad_projection_raises_on_every_answer() -> None:
    """Breaks if a ``Run``'s projection is no longer checked, since its text reads no projection of its own."""
    for answer in (Run(ops=("cli",), stdout="out\n"), _listing(3)):
        with pytest.raises(ValueError, match="unknown field 'nope'"):
            to_call_tool_result(answer, revision=MODERN, projection=("nope",))


def test_a_line_whose_cut_would_be_longer_is_sent_whole_with_no_warning() -> None:
    """Breaks if the shown head is read off a cut that was not taken, where the text is the whole output."""
    answer = Run(ops=("cli",), stdout="a\nbb\n", exit_code=1)
    reply = to_call_tool_result(answer, revision=MODERN, budget=1)
    structured = _structured(reply)
    assert _text(reply) == "a\nbb\n[exit status: 1]"
    assert (structured["stdout"], structured["stderr"]) == ("a\nbb\n", "")
    assert _elided(structured) == []


def test_the_newline_before_the_status_line_is_always_reserved() -> None:
    """A text that ends in a newline needs none before its status line, and is still cut at its exact length."""
    answer = Run(ops=("cli",), stdout="a\n" * 100, exit_code=1)
    whole = _text(to_call_tool_result(answer, revision=MODERN))
    assert len(whole) == 216
    assert _text(to_call_tool_result(answer, revision=MODERN, budget=217)) == whole
    exact = _text(to_call_tool_result(answer, revision=MODERN, budget=216))
    assert len(exact) == 213
    assert "[output truncated: " in exact


def test_ten_thousand_errors_of_one_kind_roll_alike_in_both_channels() -> None:
    warnings = [classified(ErrorKind.not_found, Path(f"/f{i:05}"), severity=Severity.warning) for i in range(10_000)]
    reply = to_call_tool_result(Run(ops=("cli",), stdout="x\n", errors=warnings), revision=MODERN)
    section = _text(reply).split("\n\n", 1)[1]
    assert len(section.split("\n")) == 2
    errors = _structured(reply)["errors"]
    assert len(errors) == 2
    assert errors[1]["data"]["vfs.rollup"]["count"] == 9_999
    assert PAYLOAD_ERROR_BUDGET == 100


def test_the_projection_changes_nothing_of_the_answer() -> None:
    for answer in (_long_line(), _listing(3)):
        before = answer.model_dump()
        to_call_tool_result(answer, revision=MODERN, budget=500)
        assert answer.model_dump() == before


def test_a_budget_is_a_positive_int_no_larger_than_the_declared_one() -> None:
    answer = Run(ops=("cli",), stdout=_numbered(200))
    for budget in (0, RENDER_CHARACTER_BUDGET + 1):
        with pytest.raises(ValueError, match="budget"):
            to_call_tool_result(answer, revision=MODERN, budget=budget)
    for wrong in (True, None):
        with pytest.raises(TypeError, match="budget"):
            to_call_tool_result(answer, revision=MODERN, budget=wrong)  # ty: ignore[invalid-argument-type]
    assert len(_text(to_call_tool_result(answer, revision=MODERN, budget=500))) <= 500


def test_the_structured_answer_serializes_only_the_shown_streams(monkeypatch: pytest.MonkeyPatch) -> None:
    """Breaks if the whole line is serialized, or rendered twice, before the copy that holds its shown head."""
    answer = Run(ops=("cli",), stdout="twenty-eight characters ...\n" * 600_000, exit_code=1)
    assert len(answer.stdout) >= 16 * 1024 * 1024
    serialized: list[int] = []
    fitted: list[int] = []
    rendered: list[int] = []
    to_payload = Run.to_payload
    fit_run = vfs.mcp.adapter.fit_run
    to_str = Run.to_str

    def counted(calls: list[int], real: Callable[..., Any]) -> Callable[..., Any]:
        def spy(run: Run, *args: Any, **kwargs: Any) -> Any:
            calls.append(len(run.stdout) + len(run.stderr))
            return real(run, *args, **kwargs)

        return spy

    monkeypatch.setattr(Run, "to_payload", counted(serialized, to_payload))
    monkeypatch.setattr(vfs.mcp.adapter, "fit_run", counted(fitted, fit_run))
    monkeypatch.setattr(Run, "to_str", counted(rendered, to_str))
    to_call_tool_result(answer, revision=MODERN)
    assert len(serialized) == 1
    assert serialized[0] <= RENDER_CHARACTER_BUDGET
    assert len(fitted) == 1
    assert rendered == []


def test_the_adapter_names_its_extra_when_mcp_types_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The module's source runs as a copy no other test can import, so ``vfs.mcp.adapter`` itself stays whole."""
    monkeypatch.setitem(sys.modules, "mcp_types", None)
    spec = importlib.util.spec_from_file_location("vfs_mcp_adapter_without_extra", vfs.mcp.adapter.__file__)
    assert spec is not None and spec.loader is not None
    with pytest.raises(ImportError, match=r"install vfs-py\[mcp\]$") as raised:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert isinstance(raised.value.__cause__, ModuleNotFoundError)
    assert "vfs_mcp_adapter_without_extra" not in sys.modules
    assert sys.modules["vfs.mcp.adapter"] is vfs.mcp.adapter
