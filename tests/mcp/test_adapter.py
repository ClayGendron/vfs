"""The wire adapter: an answer projected to one MCP reply, its text within the budget and a line's shown output.

A line runs on an in-memory file system where its status is what a shell gives it; a long line is built as a
``Run`` directly, since its size is the point. Every reply is checked against its revision by mcp-types' own
wire models, and the performance pin counts calls and lengths, never time.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import re
import sys
import tomllib
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path as FilePath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

import mcp_types
import pytest
from mcp_types import methods
from packaging.requirements import Requirement

import vfs.mcp.adapter
from vfs.base import AsyncVirtualFileSystem
from vfs.mcp.adapter import (
    DEFAULT_BUDGETS,
    LINK_BUDGET,
    MEDIA_BLOCK_BUDGET,
    MEDIA_BLOCK_BYTE_BUDGET,
    MEDIA_BYTE_BUDGET,
    MIN_PAYLOAD_BYTE_BUDGET,
    PAYLOAD_BYTE_BUDGET,
    PAYLOAD_ERROR_BUDGET,
    STRUCTURED_REVISIONS,
    TEXT_ONLY_REVISIONS,
    WireBudgets,
    to_call_tool_result,
)
from vfs.mcp.uri import vfs_uri
from vfs.models import Change, EdgeChange, EdgeRow, EntryRow, GrepHit, GrepLine, Node, SearchHit
from vfs.paths import Path
from vfs.results import (
    ErrorKind,
    Grant,
    Grants,
    Graph,
    Maintenance,
    Membership,
    Outcome,
    Ranking,
    RelabelReport,
    ResultError,
    Rows,
    Run,
    Severity,
    classified,
    refused,
)
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.results.execution import LINE_HINT
from vfs.results.maintenance import EmbeddingReport, RenderingReport
from vfs.results.render import render_errors, render_placeholder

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
    floor = len(_text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=200))))
    tiny = _text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=1)))
    assert tiny.endswith("[exit status: 1]")
    over = []
    for budget in range(200, unbudgeted + 30):
        reply = to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=budget))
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
            expected = revision in STRUCTURED_REVISIONS
            assert ("structuredContent" in served) == expected, (revision, type(answer).__name__)


# ---------------------------------------------------------------------------
# Every other answer, the errors and the budget
# ---------------------------------------------------------------------------


def test_an_answer_of_rows_is_its_budgeted_text_and_its_verdict() -> None:
    answer = _listing(10_000)
    reply = to_call_tool_result(answer, revision=MODERN)
    assert _text(reply) == answer.to_str(budget=32_768, max_errors=100)
    assert len(_text(reply)) <= RENDER_CHARACTER_BUDGET
    structured = _structured(reply)
    assert structured["success"] is True
    assert len(structured["rows"]) < 10_000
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
    reply = to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=1))
    structured = _structured(reply)
    assert _text(reply) == "a\nbb\n[exit status: 1]"
    assert (structured["stdout"], structured["stderr"]) == ("a\nbb\n", "")
    assert _elided(structured) == []


def test_the_newline_before_the_status_line_is_always_reserved() -> None:
    """A text that ends in a newline needs none before its status line, and is still cut at its exact length."""
    answer = Run(ops=("cli",), stdout="a\n" * 100, exit_code=1)
    whole = _text(to_call_tool_result(answer, revision=MODERN))
    assert len(whole) == 216
    assert _text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=217))) == whole
    exact = _text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=216)))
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
        to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=500))
        assert answer.model_dump() == before


def test_a_budget_is_a_positive_int_no_larger_than_the_declared_one() -> None:
    answer = Run(ops=("cli",), stdout=_numbered(200))
    for budget in (0, RENDER_CHARACTER_BUDGET + 1):
        with pytest.raises(ValueError, match="text"):
            WireBudgets(text=budget)
    for wrong in (True, None):
        with pytest.raises(TypeError, match="text"):
            WireBudgets(text=wrong)  # ty: ignore[invalid-argument-type]
    assert len(_text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=500)))) <= 500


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


# ---------------------------------------------------------------------------
# Landing 2: structured verb projection, byte budget, and wire error ceiling
# ---------------------------------------------------------------------------


def _compact_size(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def test_wire_budgets_validates_types_and_bounds() -> None:
    assert WireBudgets(RENDER_CHARACTER_BUDGET, PAYLOAD_BYTE_BUDGET, PAYLOAD_ERROR_BUDGET) == DEFAULT_BUDGETS
    for bad in (True, False, None, 1.5, "100"):
        with pytest.raises(TypeError, match="text"):
            WireBudgets(text=bad)  # ty: ignore[invalid-argument-type]
        with pytest.raises(TypeError, match="payload_bytes"):
            WireBudgets(payload_bytes=bad)  # ty: ignore[invalid-argument-type]
        with pytest.raises(TypeError, match="max_errors"):
            WireBudgets(max_errors=bad)  # ty: ignore[invalid-argument-type]
    for bad_text in (0, -1, RENDER_CHARACTER_BUDGET + 1):
        with pytest.raises(ValueError, match="text"):
            WireBudgets(text=bad_text)
    for bad_bytes in (MIN_PAYLOAD_BYTE_BUDGET - 1, PAYLOAD_BYTE_BUDGET + 1):
        with pytest.raises(ValueError, match="payload_bytes"):
            WireBudgets(payload_bytes=bad_bytes)
    for bad_err in (0, PAYLOAD_ERROR_BUDGET + 1):
        with pytest.raises(ValueError, match="max_errors"):
            WireBudgets(max_errors=bad_err)
    with pytest.raises(TypeError, match="budgets"):
        to_call_tool_result(Outcome(), revision=MODERN, budgets=100)  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="pageable"):
        to_call_tool_result(Outcome(), revision=MODERN, pageable="yes")  # ty: ignore[invalid-argument-type]


def test_ten_thousand_row_listing_keeps_text_and_structured_rows_in_lockstep(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = _listing(10_000)
    dump_calls = 0
    real_dump = EntryRow.model_dump_json

    def spy_dump(self: EntryRow, *args: Any, **kwargs: Any) -> str:
        nonlocal dump_calls
        dump_calls += 1
        return real_dump(self, *args, **kwargs)

    monkeypatch.setattr(EntryRow, "model_dump_json", spy_dump)

    for pageable in (False, True):
        dump_calls = 0
        reply = to_call_tool_result(answer, revision=MODERN, pageable=pageable)
        text = _text(reply)
        structured = _structured(reply)
        assert len(text) <= RENDER_CHARACTER_BUDGET
        assert _compact_size(structured) <= PAYLOAD_BYTE_BUDGET
        shown_lines = [line for line in text.split("\n") if line.startswith("/big/")]
        structured_paths = [row["path"] for row in structured["rows"]]
        assert structured_paths == shown_lines
        assert dump_calls <= len(structured_paths) + 1
        [warning] = _elided(structured)
        assert warning["data"][_ELIDED] == {
            "rows": 10_000 - len(structured_paths),
            "first": f"/big/f{len(structured_paths):05d}.md",
        }
        if pageable:
            assert structured["next_after"] == structured_paths[-1]
            assert f"more: after={structured_paths[-1]}" in text
        else:
            assert "next_after" not in structured
            assert "more: after=" not in text


def test_every_answer_subclass_projects_structured_content_on_all_five_revisions() -> None:
    answers: list[Outcome] = [
        _listing(2),
        Rows[Change](ops=("write",), rows=[Change(path=Path("/a.txt"), kind="file", status="created")]),
        Rows[Change](
            ops=("write",),
            rows=[Change(path=Path("/a.txt"), kind="file"), Change(path=Path("/b.txt"), kind="file")],
        ),
        Rows[EdgeChange](
            ops=("mkedge",),
            rows=[
                EdgeChange(
                    path=Path("/a.txt"), source=Path("/a.txt"), target=Path("/b.txt"), type="ref", status="created"
                )
            ],
        ),
        Rows[GrepHit](
            ops=("grep",),
            rows=[GrepHit(path=Path("/a.txt"), lines=(GrepLine(number=1, start=1, end=1, content="hit"),))],
        ),
        Ranking(
            ops=("search",),
            rows=[SearchHit(path=Path("/a.md"), score=0.9)],
            legs={"lexical": {"count": 1}},
            lexical_stats={"n_docs": 1},
        ),
        Graph(
            ops=("traverse",),
            nodes=(Node(path=Path("/a.md"), kind="file", depth=0), Node(path=Path("/b.md"), kind="file", depth=1)),
            edges=(EdgeRow(source=Path("/a.md"), target=Path("/b.md"), type="ref"),),
        ),
        Grants(
            ops=("set_posture",),
            grants=(Grant(principal_id="*", path_prefix="/", level="read"),),
            relabel=RelabelReport(rows=3, statements=1, transactions=1),
        ),
        Grants(ops=("add_member",), members=(Membership(group_id="group:a", principal_id="alice"),)),
        Maintenance(ops=("rebuild",)),
        Run(ops=("cli",), stdout="ok\n", exit_code=0, statuses=((0,),)),
        Outcome(errors=[_cat_warning()]),
    ]
    for revision in sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS):
        for answer in answers:
            reply = to_call_tool_result(answer, revision=revision)
            wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
            served = methods.serialize_server_result("tools/call", revision, wire)
            assert ("structuredContent" in served) == (revision in STRUCTURED_REVISIONS)


def test_only_whole_displayed_items_cross_the_wire() -> None:
    # 1. Multiline read cut at boundary: second file omitted completely from both channels.
    r_ans = Rows[EntryRow](
        ops=("read",),
        rows=[
            EntryRow(path=Path("/a.txt"), kind="file", content="one\ntwo"),
            EntryRow(
                path=Path("/b.txt"),
                kind="file",
                content="\n".join(f"line{i} {'x' * 25}" for i in range(1, 8)),
            ),
        ],
    )
    r_reply = to_call_tool_result(r_ans, revision=MODERN, budgets=WireBudgets(text=140))
    assert "line1" not in _text(r_reply)
    assert [r["path"] for r in _structured(r_reply)["rows"]] == ["/a.txt"]
    assert _elided(_structured(r_reply))[0]["data"][_ELIDED] == {"rows": 1, "first": "/b.txt"}

    # 2. Duplicate paths at different versions keep both rows.
    dup = Rows[EntryRow](
        ops=("ls",),
        rows=[
            EntryRow(path=Path("/x.txt"), kind="file", version=1),
            EntryRow(path=Path("/x.txt"), kind="file", version=2),
        ],
    )
    dup_s = _structured(to_call_tool_result(dup, revision=MODERN))
    assert [r["version"] for r in dup_s["rows"]] == [1, 2]
    assert _elided(dup_s) == []

    # 3. Tree with ancestors and non-path drawing order keeps input order + safe next_after.
    t_ans = Rows[EntryRow](
        ops=("tree",),
        rows=[
            EntryRow(path=Path("/t/a-c.md"), kind="file"),
            EntryRow(path=Path("/t/a"), kind="directory"),
            EntryRow(path=Path("/t/a/b.md"), kind="file"),
        ],
    )
    t_reply = to_call_tool_result(t_ans, revision=MODERN, pageable=True, budgets=WireBudgets(text=125))
    t_s = _structured(t_reply)
    if len(t_s["rows"]) == 2:
        assert [r["path"] for r in t_s["rows"]] == ["/t/a", "/t/a/b.md"]
        assert t_s["next_after"] == "/t/a"

    # 4. Grep with unrendered hit omits it with vfs.elided.
    g_ans = Rows[GrepHit](
        ops=("grep",),
        rows=[
            GrepHit(path=Path("/empty.txt"), lines=()),
            GrepHit(path=Path("/hit.txt"), lines=(GrepLine(number=1, start=1, end=1, content="ok"),)),
        ],
    )
    g_s = _structured(to_call_tool_result(g_ans, revision=MODERN, projection=("content",)))
    assert [r["path"] for r in g_s["rows"]] == ["/hit.txt"]
    assert _elided(g_s)[0]["data"][_ELIDED] == {"rows": 1, "first": "/empty.txt"}

    # 5. Graph child line finishes node+edge; orphan edge omitted with vfs.elided["edges"].
    graph = Graph(
        ops=("traverse",),
        nodes=(Node(path=Path("/a.md"), kind="file", depth=0), Node(path=Path("/b.md"), kind="file", depth=1)),
        edges=(
            EdgeRow(source=Path("/a.md"), target=Path("/b.md"), type="ref"),
            EdgeRow(source=Path("/ghost.md"), target=Path("/a.md"), type="ghost"),
        ),
    )
    gr_s = _structured(to_call_tool_result(graph, revision=MODERN))
    assert len(gr_s["nodes"]) == 2 and len(gr_s["edges"]) == 1
    assert _elided(gr_s)[0]["data"][_ELIDED] == {"edges": 1}

    # 6. Cut Grants table keeps relabel and reports vfs.elided["grants"].
    many_grants = Grants(
        ops=("set_posture",),
        grants=tuple(Grant(principal_id=f"u{i:03d}", path_prefix=f"/p/{i:03d}", level="read") for i in range(40)),
        relabel=RelabelReport(rows=10, statements=2, transactions=1),
    )
    gt_s = _structured(to_call_tool_result(many_grants, revision=MODERN, budgets=WireBudgets(text=300)))
    assert gt_s["relabel"] == {"rows": 10, "statements": 2, "transactions": 1}
    assert len(gt_s["grants"]) < 40
    assert _elided(gt_s)[0]["data"][_ELIDED]["grants"] == 40 - len(gt_s["grants"])

    # 7. Batch write and batch delete summaries report vfs.elided["rows"] and "first".
    bw = Rows[Change](
        ops=("write",),
        rows=[Change(path=Path("/a.txt"), kind="file"), Change(path=Path("/b.txt"), kind="file")],
    )
    bw_s = _structured(to_call_tool_result(bw, revision=MODERN))
    assert bw_s["rows"] == []
    assert _elided(bw_s)[0]["data"][_ELIDED] == {"rows": 2, "first": "/a.txt"}

    bd = Rows[Change](
        ops=("delete",),
        rows=[Change(path=Path("/x.txt"), kind="file"), Change(path=Path("/y.txt"), kind="file")],
    )
    bd_s = _structured(to_call_tool_result(bd, revision=MODERN))
    assert bd_s["rows"] == []
    assert _elided(bd_s)[0]["data"][_ELIDED] == {"rows": 2, "first": "/x.txt"}


def test_payload_byte_budget_bounds_large_unprojected_rows_escaped_json_and_extras() -> None:
    # 1. Four ls rows with 1.5 MiB content each (43 text chars, 6 MiB JSON) -> byte budget cuts to 2 rows.
    big_rows = [EntryRow(path=Path(f"/f{i}.txt"), kind="file", content="x" * 1_500_000) for i in range(4)]
    big_ans = Rows[EntryRow](ops=("ls",), rows=big_rows)
    big_reply = to_call_tool_result(big_ans, revision=MODERN)
    big_s = _structured(big_reply)
    assert _compact_size(big_s) <= PAYLOAD_BYTE_BUDGET
    assert len(big_s["rows"]) == 2
    assert [line for line in _text(big_reply).split("\n") if line.startswith("/f")] == ["/f0.txt", "/f1.txt"]
    assert _elided(big_s)[0]["data"][_ELIDED] == {"rows": 2, "first": "/f2.txt"}

    # 2. Escape-heavy \x01 content (6x JSON expansion) bounded under tight payload_bytes.
    esc_rows = [EntryRow(path=Path(f"/e{i}.txt"), kind="file", content="\x01" * 1_000) for i in range(4)]
    esc_reply = to_call_tool_result(
        Rows[EntryRow](ops=("ls",), rows=esc_rows),
        revision=MODERN,
        budgets=WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET),
    )
    assert _compact_size(_structured(esc_reply)) <= MIN_PAYLOAD_BYTE_BUDGET
    assert len(_structured(esc_reply)["rows"]) < 4

    # 3. Oversized open extras dropped in sorted-key order with vfs.elided["extras"].
    ex_ans = Outcome(ops=("holds",), a_small="ok", b_huge="x" * 20_000, c_small="ok2")
    ex_s = _structured(
        to_call_tool_result(ex_ans, revision=MODERN, budgets=WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET))
    )
    assert _compact_size(ex_s) <= MIN_PAYLOAD_BYTE_BUDGET
    assert ex_s["a_small"] == "ok" and ex_s["c_small"] == "ok2" and "b_huge" not in ex_s
    assert _elided(ex_s)[0]["data"][_ELIDED] == {"extras": 1}

    # 4. Run with oversized statuses counted in vfs.elided["statuses"].
    many_statuses = tuple((0,) * 200 for _ in range(100))
    run_s = _structured(
        to_call_tool_result(
            Run(ops=("cli",), stdout="hi\n", statuses=many_statuses),
            revision=MODERN,
            budgets=WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET),
        )
    )
    assert _compact_size(run_s) <= MIN_PAYLOAD_BYTE_BUDGET
    assert _elided(run_s)[0]["data"][_ELIDED]["statuses"] == 100 - len(run_s["statuses"])

    # 5. Ranking with oversized lexical_stats elides it into vfs.elided["extras"].
    ranked = Ranking(
        ops=("search",),
        rows=[SearchHit(path=Path("/a.md"), score=0.9)],
        legs={"lexical": {"hits": 1}},
        lexical_stats={"terms": {f"t{i}": i for i in range(2_000)}},
    )
    rk_s = _structured(
        to_call_tool_result(ranked, revision=MODERN, budgets=WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET))
    )
    assert _compact_size(rk_s) <= MIN_PAYLOAD_BYTE_BUDGET
    assert "legs" in rk_s and "lexical_stats" not in rk_s
    assert _elided(rk_s)[0]["data"][_ELIDED] == {"extras": 1}


def test_structured_answer_is_byte_free_including_errors_extras_and_raw_blocks() -> None:
    row = EntryRow(path=Path("/img.png"), kind="file", source="bytes", data=b"\xfb\xff", size_bytes=2)
    err = ResultError(kind=ErrorKind.internal, message="bad", severity=Severity.warning, data={"raw": b"\xff\xfe"})
    answer = Rows[EntryRow](
        ops=("ls",),
        rows=[row],
        errors=[err],
        extra_buf=bytearray(b"\x80"),
        **{
            "vfs.blocks": {
                "1": {"type": "image", "mimeType": "image/png", "data": "AAAA"},
                "2": {"type": "audio", "mimeType": "audio/wav", "data": "BBBB"},
                "3": {"type": "resource", "resource": {"uri": "vfs:///a", "mimeType": "text/plain", "blob": "CCCC"}},
                "4": {"type": "text", "text": "keep"},
            }
        },
    )
    structured = _structured(to_call_tool_result(answer, revision=MODERN))
    assert "data" not in structured["rows"][0]
    assert "data" not in structured["rows"][0].get("populated", [])
    assert structured["errors"][0]["data"] == {"raw": "[bytes 2B]"}
    assert structured["extra_buf"] == "[bytes 1B]"
    blocks = structured["vfs.blocks"]
    assert blocks["1"] == {"type": "image", "mimeType": "image/png"}
    assert blocks["2"] == {"type": "audio", "mimeType": "audio/wav"}
    assert blocks["3"] == {"type": "resource", "resource": {"uri": "vfs:///a", "mimeType": "text/plain"}}
    assert blocks["4"] == {"type": "text", "text": "keep"}


def test_wire_error_fold_and_text_ceiling_conserve_counts_and_verdict() -> None:
    # 1. 10,000 identical warnings with 10,000 distinct mount sources -> 2 entries, no sources list.
    same_kind = [
        classified(ErrorKind.not_found, source=Path(f"/m{i:05d}"), severity=Severity.warning) for i in range(10_000)
    ]
    ans1 = _listing(2, same_kind)
    r1 = to_call_tool_result(ans1, revision=MODERN)
    s1 = _structured(r1)
    assert len(s1["errors"]) == 2
    assert s1["errors"][1]["data"] == {"vfs.rollup": {"count": 9_999}}
    assert _text(r1) == ans1.to_str(budget=32_768, max_errors=100)

    # 2. 150 errors of 50 kinds -> text matches to_str(max_errors=100).
    fifty = [ResultError(kind=f"vfs.custom_{i % 50}", message=f"m{i}", severity=Severity.warning) for i in range(150)]
    ans2 = _listing(2, fifty)
    assert _text(to_call_tool_result(ans2, revision=MODERN)) == ans2.to_str(budget=32_768, max_errors=100)

    # 3. 10,000 distinct peer error kinds -> at most 103 entries, all 10,000 counted, text <= budget.
    ten_k = [
        ResultError(
            kind=f"vfs.k{i:05d}",
            message=f"err {i}",
            severity=Severity.error if i % 3 == 0 else Severity.warning if i % 3 == 1 else Severity.info,
        )
        for i in range(10_000)
    ]
    r3 = to_call_tool_result(Outcome(errors=ten_k), revision=MODERN)
    s3 = _structured(r3)
    assert len(s3["errors"]) <= 103
    assert len(_text(r3)) <= RENDER_CHARACTER_BUDGET
    assert r3.is_error is True and s3["success"] is False
    counted = sum(
        e["data"]["vfs.rollup"]["count"] if isinstance(e.get("data"), dict) and "vfs.rollup" in e["data"] else 1
        for e in s3["errors"]
    )
    assert counted == 10_000

    # 4. 40,000-char fatal message clipped to budgets.text with ellipsis; tight text=500 clips with footer.
    huge_err = ResultError(kind=ErrorKind.internal, message="Z" * 40_000, severity=Severity.error)
    r4 = to_call_tool_result(Outcome(errors=[huge_err]), revision=MODERN)
    assert len(_text(r4)) == RENDER_CHARACTER_BUDGET and _text(r4).endswith("…")
    assert r4.is_error is True and _structured(r4)["success"] is False

    many_distinct = [
        ResultError(kind=f"vfs.d{i}", message=f"detail message number {i}", severity=Severity.error) for i in range(20)
    ]
    r5 = to_call_tool_result(Outcome(errors=many_distinct), revision=MODERN, budgets=WireBudgets(text=500))
    t5 = _text(r5)
    assert len(t5) <= 500
    assert "[errors truncated:" in t5 and "omitted]" in t5
    assert len(_structured(r5)["errors"]) == 20
    assert r5.is_error == (not _structured(r5)["success"])


def test_error_byte_degradation_and_text_clipping_cover_all_tiers() -> None:
    tight = WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET)

    # Step 1: oversized data stripped (both preserving vfs.rollup and dropping plain data).
    with_rollup = ResultError(
        kind="vfs.e1",
        message="short",
        severity=Severity.warning,
        data={"vfs.rollup": {"count": 5}, "blob": "x" * 9_000},
    )
    without_rollup = ResultError(
        kind="vfs.e2",
        message="short",
        severity=Severity.info,
        data={"blob": "y" * 9_000},
    )
    s_strip = _structured(
        to_call_tool_result(Outcome(errors=[with_rollup, without_rollup]), revision=MODERN, budgets=tight)
    )
    assert s_strip["errors"][0]["data"] == {"vfs.rollup": {"count": 5}}
    assert "data" not in s_strip["errors"][1]
    assert len(json.dumps(s_strip, ensure_ascii=False, separators=(",", ":")).encode()) <= MIN_PAYLOAD_BYTE_BUDGET

    # Step 2: oversized message clipped with ellipsis.
    huge_msg = ResultError(kind="vfs.e3", message="M" * 9_500, severity=Severity.error)
    s_clip = _structured(to_call_tool_result(Outcome(errors=[huge_msg]), revision=MODERN, budgets=tight))
    assert s_clip["errors"][0]["message"].endswith("…")
    assert len(json.dumps(s_clip, ensure_ascii=False, separators=(",", ":")).encode()) <= MIN_PAYLOAD_BYTE_BUDGET

    # Step 3: byte overflow after filling the budget folds remaining errors (incl. rollup weights) into summaries.
    many_big = [
        ResultError(
            kind=f"vfs.k{i}",
            message="B" * 1_100,
            severity=Severity.error if i % 3 == 0 else Severity.warning if i % 3 == 1 else Severity.info,
            data={"vfs.rollup": {"count": 4}} if i == 10 else None,
        )
        for i in range(15)
    ]
    s_fold = _structured(to_call_tool_result(Outcome(errors=many_big), revision=MODERN, budgets=tight))
    assert any(
        e["kind"] == ErrorKind.truncated and "groups" in (e.get("data") or {}).get("vfs.rollup", {})
        for e in s_fold["errors"]
    )
    assert len(json.dumps(s_fold, ensure_ascii=False, separators=(",", ":")).encode()) <= MIN_PAYLOAD_BYTE_BUDGET

    # Empty message on an error that cannot fit skips clipping and folds cleanly.
    filler = [ResultError(kind=f"vfs.f{i}", message="F" * 1_200, severity=Severity.warning) for i in range(6)]
    long_path = Path("/" + "/".join(["p" * 100] * 8))
    empty_msg = ResultError(kind="vfs.empty", message="", severity=Severity.info, path=long_path)
    s_empty = _structured(to_call_tool_result(Outcome(errors=[*filler, empty_msg]), revision=MODERN, budgets=tight))
    assert len(json.dumps(s_empty, ensure_ascii=False, separators=(",", ":")).encode()) <= MIN_PAYLOAD_BYTE_BUDGET

    # Multi-line error text clipping exercises warning/info footer and tight allowance branches.
    mixed = [
        ResultError(kind="vfs.a", message="A" * 120, severity=Severity.error),
        ResultError(kind="vfs.b", message="B" * 40, severity=Severity.warning),
        ResultError(kind="vfs.c", message="C" * 40, severity=Severity.info),
    ]
    ans_mixed = Outcome(errors=mixed)
    # Fits clipped line 0 + footer.
    t_line0 = _text(to_call_tool_result(ans_mixed, revision=MODERN, budgets=WireBudgets(text=70)))
    assert len(t_line0) <= 70 and "warning" in t_line0 and "info" in t_line0
    # Fits footer alone, not line 0 + footer.
    t_footer = _text(to_call_tool_result(ans_mixed, revision=MODERN, budgets=WireBudgets(text=47)))
    assert len(t_footer) <= 47 and t_footer.startswith("[errors truncated:")
    # Smaller than footer: clips footer with ellipsis; text=1 yields "…".
    t_tiny = _text(to_call_tool_result(ans_mixed, revision=MODERN, budgets=WireBudgets(text=10)))
    assert len(t_tiny) == 10 and t_tiny.endswith("…")
    t_one = _text(to_call_tool_result(ans_mixed, revision=MODERN, budgets=WireBudgets(text=1)))
    assert t_one == "…"


def test_graph_grants_maintenance_run_refit_and_extras_edge_cases() -> None:
    tight = WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET)

    # Escape-heavy Run (\x00 -> \u0000 = 6 JSON bytes per char) triggers _refit_run_streams.
    esc_lines = "\n".join("\x00" * 40 for _ in range(100)) + "\n"
    esc_run = Run(ops=("cli",), stdout=esc_lines, stderr="err", exit_code=0)
    esc_reply = to_call_tool_result(esc_run, revision=MODERN, budgets=tight)
    esc_s = _structured(esc_reply)
    assert len(json.dumps(esc_s, ensure_ascii=False, separators=(",", ":")).encode()) <= MIN_PAYLOAD_BYTE_BUDGET
    assert _elided(esc_s)[0]["data"][_ELIDED]["characters"] > 0
    assert esc_run.stdout.startswith(esc_s["stdout"])

    # Graph byte-budget cut elides nodes and edges with exact first omitted node path.
    nodes = tuple(
        Node(
            path=Path(f"/g/{'n' * 180}/node_{i:02d}.md"),
            kind="file",
            depth=0 if i == 0 else 1,
            content="v" * 800,
        )
        for i in range(15)
    )
    edges = tuple(EdgeRow(source=nodes[0].path, target=nodes[i].path, type="ref") for i in range(1, 15))
    gr_s = _structured(
        to_call_tool_result(Graph(ops=("traverse",), nodes=nodes, edges=edges), revision=MODERN, budgets=tight)
    )
    assert len(gr_s["nodes"]) < 15
    assert _elided(gr_s)[0]["data"][_ELIDED]["nodes"] == 15 - len(gr_s["nodes"])
    assert _elided(gr_s)[0]["data"][_ELIDED]["edges"] == 14 - len(gr_s["edges"])

    # Grants byte-budget cut on grants and on members.
    grants = tuple(Grant(principal_id=f"u{i:03d}", path_prefix=f"/{'p' * 300}/{i}", level="read") for i in range(40))
    gs = _structured(to_call_tool_result(Grants(ops=("grants",), grants=grants), revision=MODERN, budgets=tight))
    assert len(gs["grants"]) < 40 and _elided(gs)[0]["data"][_ELIDED]["grants"] == 40 - len(gs["grants"])

    members = tuple(Membership(group_id=f"group:{'g' * 300}", principal_id=f"u{i:03d}") for i in range(40))
    ms = _structured(to_call_tool_result(Grants(ops=("members",), members=members), revision=MODERN, budgets=tight))
    assert len(ms["members"]) < 40 and _elided(ms)[0]["data"][_ELIDED]["members"] == 40 - len(ms["members"])

    # Maintenance carries rendering and embedding dicts when populated.
    maint = Maintenance(
        ops=("rebuild",),
        rendering=RenderingReport(rendered=2, failed=0, cached=1),
        embedding=EmbeddingReport(model="test-embed", embedded=3, cached=0),
    )
    maint_s = _structured(to_call_tool_result(maint, revision=MODERN))
    assert maint_s["rendering"]["rendered"] == 2 and maint_s["embedding"]["embedded"] == 3

    # Non-finite floats, tuples, non-mapping vfs.blocks, and non-mapping block entries are safely serialized.
    odd_extra = Outcome.model_validate(
        {
            "ops": ["noop"],
            "errors": [],
            "x_floats": [1.5, float("nan"), float("inf")],
            "vfs.blocks": "not-a-mapping",
        }
    )
    odd_s = _structured(to_call_tool_result(odd_extra, revision=MODERN))
    assert odd_s["x_floats"] == [1.5, None, None]
    assert odd_s["vfs.blocks"] == "not-a-mapping"

    mixed_blocks = Outcome.model_validate(
        {"ops": ["noop"], "errors": [], "vfs.blocks": {"raw": "plain", "txt": {"type": "text", "text": "hi"}}}
    )
    mb_s = _structured(to_call_tool_result(mixed_blocks, revision=MODERN))
    assert mb_s["vfs.blocks"] == {"raw": "plain", "txt": {"type": "text", "text": "hi"}}


def test_adversarial_byte_budget_error_conservation_text_caps_and_extras() -> None:
    tight = WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET)

    def _wire_bytes(obj: dict[str, Any]) -> int:
        return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))

    # H1: Multi-byte UTF-8 and JSON-escaped paths stay within budgets.payload_bytes on Rows and Graph.
    emoji_path = Path("/" + "/".join(["🎉" * 49] * 4))
    ascii_path = Path("/" + "a" * 204)
    quote_path = Path("/" + "/".join(['"' * 240] * 4))
    rows_h1 = [EntryRow(path=Path(f"/fill/item_{i:02d}.txt"), kind="file", content="c" * 600) for i in range(12)] + [
        EntryRow(path=ascii_path, kind="file", content="a" * 600),
        EntryRow(path=emoji_path, kind="file", content="e" * 600),
        EntryRow(path=quote_path, kind="file", content="q" * 600),
    ]
    r_h1 = _structured(
        to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=rows_h1), revision=MODERN, pageable=True, budgets=tight)
    )
    assert _wire_bytes(r_h1) <= MIN_PAYLOAD_BYTE_BUDGET

    g_nodes = (
        Node(path=Path("/g/root.md"), kind="file", depth=0, content="r" * 600),
        *[Node(path=Path(f"/g/n_{i:02d}.md"), kind="file", depth=1, content="x" * 700) for i in range(10)],
        Node(path=ascii_path, kind="file", depth=1, content="a" * 700),
        Node(path=emoji_path, kind="file", depth=1, content="e" * 700),
    )
    g_edges = tuple(EdgeRow(source=g_nodes[0].path, target=n.path, type="ref") for n in g_nodes[1:])
    g_h1 = _structured(
        to_call_tool_result(Graph(ops=("traverse",), nodes=g_nodes, edges=g_edges), revision=MODERN, budgets=tight)
    )
    assert _wire_bytes(g_h1) <= MIN_PAYLOAD_BYTE_BUDGET

    # H2: Three-severity byte overflow conserves all counts and groups; hostile rollup counts never drop fatal errors.
    distinct_300 = [
        ResultError(
            kind=f"vfs.kind_{i:03d}",
            message="E" * 200,
            severity=Severity.error if i < 100 else Severity.warning if i < 200 else Severity.info,
        )
        for i in range(300)
    ]
    s_300 = _structured(to_call_tool_result(Outcome(errors=distinct_300), revision=MODERN, budgets=tight))
    assert _wire_bytes(s_300) <= MIN_PAYLOAD_BYTE_BUDGET
    counted_300 = sum(
        e["data"]["vfs.rollup"]["count"] if isinstance(e.get("data"), dict) and "vfs.rollup" in e["data"] else 1
        for e in s_300["errors"]
    )
    groups_300 = sum(
        e["data"]["vfs.rollup"].get("groups", 1) if isinstance(e.get("data"), dict) and "vfs.rollup" in e["data"] else 1
        for e in s_300["errors"]
    )
    assert counted_300 == 300 and groups_300 == 300

    # Hostile vfs.rollup with count=0, count=-5, count=True must not drop fatal errors or emit negative counts.
    hostile_pad = [ResultError(kind=f"vfs.pad_{i}", message="P" * 1_100, severity=Severity.warning) for i in range(7)]
    hostile_zero = ResultError(
        kind="vfs.fatal_zero",
        message="boom",
        severity=Severity.error,
        data={"vfs.rollup": {"count": 0, "groups": 0}, "pad": "x" * 10_000},
    )
    hostile_neg = ResultError(
        kind="vfs.fatal_neg",
        message="boom",
        severity=Severity.error,
        data={"vfs.rollup": {"count": -5, "groups": True}, "pad": "y" * 10_000},
    )
    s_hostile = _structured(
        to_call_tool_result(Outcome(errors=[*hostile_pad, hostile_zero, hostile_neg]), revision=MODERN, budgets=tight)
    )
    assert s_hostile["success"] is False and len(s_hostile["errors"]) > 0
    assert all("-5" not in e["message"] and "0 more" not in e["message"] for e in s_hostile["errors"])
    assert any(e["severity"] == "error" for e in s_hostile["errors"])

    # H3: Hard budgets.text holds on ls, Graph, Grants, write, and Run even when errors fill budgets.text.
    big_warn = ResultError(kind=ErrorKind.unavailable, message="W" * 40_000, severity=Severity.warning)
    near_warn = ResultError(kind=ErrorKind.unavailable, message="W" * 32_730, severity=Severity.warning)
    ls_big = _listing(50, [big_warn])
    assert len(_text(to_call_tool_result(ls_big, revision=MODERN))) <= RENDER_CHARACTER_BUDGET
    assert len(_text(to_call_tool_result(ls_big, revision=MODERN, budgets=WireBudgets(text=20)))) <= 20

    gr_big = Graph(ops=("traverse",), nodes=(Node(path=Path("/a.md"), kind="file", depth=0),), errors=[big_warn])
    assert len(_text(to_call_tool_result(gr_big, revision=MODERN))) <= RENDER_CHARACTER_BUDGET

    gt_big = Grants(
        ops=("grants",),
        grants=(Grant(principal_id="ada", path_prefix="/docs", level="read"),),
        errors=[big_warn],
    )
    assert len(_text(to_call_tool_result(gt_big, revision=MODERN))) <= RENDER_CHARACTER_BUDGET

    wr_big = Rows[Change](
        ops=("write",), rows=[Change(path=Path("/a.txt"), kind="file", status="created")], errors=[near_warn]
    )
    assert len(_text(to_call_tool_result(wr_big, revision=MODERN))) <= RENDER_CHARACTER_BUDGET
    assert len(_text(to_call_tool_result(wr_big, revision=MODERN, budgets=WireBudgets(text=5)))) <= 5

    run_big_long = Run(ops=("cli",), stdout="a\n" * 200, exit_code=1, errors=[near_warn])
    assert len(_text(to_call_tool_result(run_big_long, revision=MODERN))) <= RENDER_CHARACTER_BUDGET
    run_big_short = Run(ops=("cli",), stdout="ok\n", exit_code=0, errors=[near_warn])
    assert len(_text(to_call_tool_result(run_big_short, revision=MODERN))) <= RENDER_CHARACTER_BUDGET
    run_esc_warn = Run(
        ops=("cli",),
        stdout="\n".join("\x01" * 40 for _ in range(80)) + "\n",
        exit_code=1,
        errors=[ResultError(kind=ErrorKind.unavailable, message="W" * 30_000, severity=Severity.warning)],
    )
    r_esc_warn = to_call_tool_result(run_esc_warn, revision=MODERN, budgets=tight)
    assert len(_text(r_esc_warn)) <= RENDER_CHARACTER_BUDGET
    assert _wire_bytes(_structured(r_esc_warn)) <= MIN_PAYLOAD_BYTE_BUDGET

    # H4: Stray bytes in ResultError.model_extra serialize safely without raising.
    err_extra_bytes = ResultError(kind="vfs.x", message="boom", extra_bin=b"\xff\xfe")
    s_eb = _structured(to_call_tool_result(Outcome(ops=("ls",), errors=[err_extra_bytes]), revision=MODERN))
    assert s_eb["errors"][0]["extra_bin"] == "[bytes 2B]"

    # M6: Pydantic-serializable extras (datetime, set, MappingProxyType) serialize cleanly.
    rich_extra = Outcome(
        ops=("noop",),
        ts=datetime(2026, 12, 10, tzinfo=UTC),
        tags={"a", "b"},
        proxy=MappingProxyType({"k": 1}),
    )
    s_re = _structured(to_call_tool_result(rich_extra, revision=MODERN))
    assert s_re["ts"] == "2026-12-10T00:00:00Z" and sorted(s_re["tags"]) == ["a", "b"] and s_re["proxy"] == {"k": 1}

    # L8: Maintenance with oversized EmbeddingReport.model clips cleanly to budgets.payload_bytes.
    huge_maint = Maintenance(ops=("rebuild",), embedding=EmbeddingReport(model="m" * 10_000))
    s_hm = _structured(to_call_tool_result(huge_maint, revision=MODERN, budgets=tight))
    assert _wire_bytes(s_hm) <= MIN_PAYLOAD_BYTE_BUDGET
    assert s_hm["embedding"]["model"].endswith("…")


def _bin_row(
    path: str,
    mime_type: str | None = "image/png",
    data: bytes | None = b"\xfb\xff",
    *,
    kind: Literal["file", "directory"] | None = "file",
    source: Literal["text", "bytes"] | None = "bytes",
    size_bytes: int | None = None,
    version: int | None = 1,
    updated_at: datetime | None = None,
    populated: frozenset[str] | None = None,
) -> EntryRow:
    pop = set(populated) if populated is not None else {"path", "kind", "source"}
    if populated is None:
        if mime_type is not None:
            pop.add("mime_type")
        if data is not None:
            pop.add("data")
        if size_bytes is not None:
            pop.add("size_bytes")
        if version is not None:
            pop.add("version")
        if updated_at is not None:
            pop.add("updated_at")
    return EntryRow(
        path=Path(path),
        kind=kind,
        source=source,
        mime_type=mime_type,
        data=data,
        size_bytes=size_bytes,
        version=version,
        updated_at=updated_at,
        populated=frozenset(pop),
    )


def test_wire_budgets_validates_media_and_link_bounds() -> None:
    zero = WireBudgets(media_blocks=0, media_block_bytes=0, media_bytes=0, links=0)
    assert (zero.media_blocks, zero.media_block_bytes, zero.media_bytes, zero.links) == (0, 0, 0, 0)
    full = WireBudgets(
        media_blocks=MEDIA_BLOCK_BUDGET,
        media_block_bytes=MEDIA_BLOCK_BYTE_BUDGET,
        media_bytes=MEDIA_BYTE_BUDGET,
        links=LINK_BUDGET,
    )
    assert full == DEFAULT_BUDGETS

    for field, ceiling in (
        ("media_blocks", MEDIA_BLOCK_BUDGET),
        ("media_block_bytes", MEDIA_BLOCK_BYTE_BUDGET),
        ("media_bytes", MEDIA_BYTE_BUDGET),
        ("links", LINK_BUDGET),
    ):
        for bad_type in (True, False, 1.5, None, "1"):
            bad_kwargs: dict[str, Any] = {field: bad_type}
            with pytest.raises(TypeError, match=field):
                WireBudgets(**bad_kwargs)
        for bad_val in (-1, ceiling + 1):
            with pytest.raises(ValueError, match=field):
                WireBudgets(**{field: bad_val})

    bad_row: Any = "not-a-row"
    with pytest.raises(TypeError, match="terminal_row"):
        to_call_tool_result(Run(ops=("cli",)), revision=MODERN, terminal_row=bad_row)
    with pytest.raises(ValueError, match="terminal_row"):
        to_call_tool_result(_listing(1), revision=MODERN, terminal_row=_bin_row("/a.png"))


def test_row_to_block_classification_and_standard_base64() -> None:
    ts = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)
    rows: list[EntryRow] = [
        EntryRow(path=Path("/text.txt"), kind="file", source="text", content="hi", mime_type="text/plain"),
        _bin_row("/unfetched.png", data=None),
        _bin_row("/nomime.bin", mime_type=None),
        _bin_row("/emptymime.bin", mime_type="; charset=utf-8"),
        _bin_row("/svg.svg", mime_type="image/svg+xml"),
        _bin_row("/txtbytes.txt", mime_type="text/plain; charset=utf-8"),
        _bin_row("/pic.png", mime_type="IMAGE/PNG; q=1", data=b"\xfb\xff", size_bytes=2, version=3),
        _bin_row("/empty.webp", mime_type="image/webp", data=b"", size_bytes=0, version=None),
        _bin_row("/clip.mp3", mime_type="audio/mpeg; rate=44100", data=b"\xfb\xff", size_bytes=2, version=2),
        _bin_row("/movie.mp4", mime_type="video/mp4", data=b"\x00\x01", size_bytes=999, version=4, updated_at=ts),
        _bin_row("/doc.pdf", mime_type="application/pdf", data=b"%PDF", size_bytes=4096, version=1),
        _bin_row("/raw.tiff", mime_type="image/tiff", data=b"II*", size_bytes=3, version=1),
        _bin_row("/dir", kind="directory", mime_type="image/png"),
        _bin_row("/", kind="file", mime_type="image/png"),
        _bin_row("/.vfs/trash/123", mime_type="image/png"),
        _bin_row("/.vfs/run/1/out.png", mime_type="image/png", data=b"\xfb\xff", version=1),
        _bin_row("/.vfs/run/1/out.mp4", mime_type="video/mp4", data=b"\x00", version=1),
        _bin_row("/textsrc.png", source="text", mime_type="image/png", data=b"\xfb\xff"),
    ]
    ans = Rows[EntryRow](ops=("read",), rows=rows)
    for rev in sorted(STRUCTURED_REVISIONS):
        reply = to_call_tool_result(ans, revision=rev)
        wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
        methods.serialize_server_result("tools/call", rev, wire)
        assert isinstance(reply.content[0], mcp_types.TextContent)
        extra = reply.content[1:]
        assert [type(b) for b in extra] == [
            mcp_types.ImageContent,
            mcp_types.ImageContent,
            mcp_types.AudioContent,
            mcp_types.ResourceLink,
            mcp_types.ResourceLink,
            mcp_types.ResourceLink,
            mcp_types.ImageContent,
        ]
        # Standard padded base64 (+/8=), never URL-safe (-_8=), and empty -> "".
        png_b, webp_b, mp3_b, mp4_b, pdf_b, tiff_b, run_png_b = extra
        assert isinstance(png_b, mcp_types.ImageContent)
        assert png_b.data == "+/8=" and base64.b64decode(png_b.data, validate=True) == b"\xfb\xff"
        assert png_b.mime_type == "IMAGE/PNG; q=1"
        assert png_b.meta == {"dev.vfs/path": "/pic.png", "dev.vfs/version": 3}

        assert isinstance(webp_b, mcp_types.ImageContent)
        assert webp_b.data == "" and webp_b.meta == {"dev.vfs/path": "/empty.webp"}

        assert isinstance(mp3_b, mcp_types.AudioContent)
        assert mp3_b.data == "+/8=" and mp3_b.mime_type == "audio/mpeg; rate=44100"
        assert mp3_b.meta == {"dev.vfs/path": "/clip.mp3", "dev.vfs/version": 2}

        assert isinstance(mp4_b, mcp_types.ResourceLink)
        assert mp4_b.uri == vfs_uri("/movie.mp4") and mp4_b.name == "movie.mp4"
        assert mp4_b.description == render_placeholder(rows[9])
        assert mp4_b.mime_type == "video/mp4" and mp4_b.size == 999
        assert mp4_b.annotations is not None and mp4_b.annotations.last_modified == ts.isoformat()
        assert mp4_b.meta == {"dev.vfs/path": "/movie.mp4", "dev.vfs/version": 4}
        assert isinstance(pdf_b, mcp_types.ResourceLink) and isinstance(tiff_b, mcp_types.ResourceLink)
        assert isinstance(run_png_b, mcp_types.ImageContent) and run_png_b.meta == {
            "dev.vfs/path": "/.vfs/run/1/out.png",
            "dev.vfs/version": 1,
        }

        structured = _structured(reply)
        assert all("data" not in r for r in structured["rows"])

    # Duplicate paths stamp dev.vfs/row with the kept row index.
    dup = Rows[EntryRow](
        ops=("read",),
        rows=[
            _bin_row("/dup.png", data=b"\x01", version=1),
            _bin_row("/dup.png", data=b"\x02", version=2),
        ],
    )
    dup_reply = to_call_tool_result(dup, revision=MODERN)
    assert [b.meta for b in dup_reply.content[1:]] == [
        {"dev.vfs/path": "/dup.png", "dev.vfs/version": 1, "dev.vfs/row": 0},
        {"dev.vfs/path": "/dup.png", "dev.vfs/version": 2, "dev.vfs/row": 1},
    ]

    # EdgeChange and Graph emit zero media/links.
    ec = Rows[EdgeChange](
        ops=("mkedge",),
        rows=[
            EdgeChange(path=Path("/a.png"), source=Path("/a.png"), target=Path("/b.png"), type="ref", status="created")
        ],
    )
    assert len(to_call_tool_result(ec, revision=MODERN).content) == 1
    gr = Graph(ops=("traverse",), nodes=(Node(path=Path("/a.png"), kind="file", depth=0, data=b"\x01"),))
    assert len(to_call_tool_result(gr, revision=MODERN).content) == 1


def test_first_fit_media_budgets_and_ten_thousand_image_batch(monkeypatch: pytest.MonkeyPatch) -> None:
    m = MEDIA_BLOCK_BYTE_BUDGET
    sizes = [m + 1, m, m, m, m - 3, 4, 3]
    rows = [_bin_row(f"/img/{i}.png", data=b"a" * sz, size_bytes=sz, version=1) for i, sz in enumerate(sizes)]

    encode_calls = 0
    real_b64 = base64.b64encode

    def spy_b64(buf: bytes) -> bytes:
        nonlocal encode_calls
        encode_calls += 1
        return real_b64(buf)

    monkeypatch.setattr(vfs.mcp.adapter.base64, "b64encode", spy_b64)
    reply = to_call_tool_result(Rows[EntryRow](ops=("read",), rows=rows), revision=MODERN)
    assert encode_calls == 5
    imgs = [b for b in reply.content[1:] if isinstance(b, mcp_types.ImageContent)]
    links = [b for b in reply.content[1:] if isinstance(b, mcp_types.ResourceLink)]
    assert len(imgs) == 5 and len(links) == 2
    assert [lk.uri for lk in links] == [vfs_uri("/img/0.png"), vfs_uri("/img/5.png")]
    assert _elided(_structured(reply))[0]["data"][_ELIDED] == {"media": 2}

    # 10,000-image listing: at most 8 images, 64 links, exactly 8 base64 encodes, merged vfs.elided.
    encode_calls = 0
    big_rows = [_bin_row(f"/b/{i:05d}.png", data=b"x", size_bytes=1, version=1) for i in range(10_000)]
    big_reply = to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=big_rows), revision=MODERN)
    assert encode_calls == 8
    assert sum(isinstance(b, mcp_types.ImageContent) for b in big_reply.content[1:]) == 8
    assert sum(isinstance(b, mcp_types.ResourceLink) for b in big_reply.content[1:]) == 64
    big_s = _structured(big_reply)
    elided_data = _elided(big_s)[0]["data"][_ELIDED]
    assert set(elided_data) == {"rows", "first", "media", "links"}
    assert len(json.dumps(big_s, ensure_ascii=False, separators=(",", ":")).encode()) <= PAYLOAD_BYTE_BUDGET

    # Zero media/link budgets disable their channels (including 0-byte images under zero byte budgets).
    empty_img = Rows[EntryRow](
        ops=("read",), rows=[_bin_row("/z.webp", mime_type="image/webp", data=b"", size_bytes=0)]
    )
    for zero_b in (
        WireBudgets(media_blocks=0),
        WireBudgets(media_block_bytes=0),
        WireBudgets(media_bytes=0),
    ):
        zr = to_call_tool_result(empty_img, revision=MODERN, budgets=zero_b)
        assert [type(b) for b in zr.content[1:]] == [mcp_types.ResourceLink]
        assert _elided(_structured(zr))[0]["data"][_ELIDED] == {"media": 1}

    no_links = to_call_tool_result(
        Rows[EntryRow](ops=("read",), rows=[_bin_row("/v.mp4", mime_type="video/mp4", data=b"\x01")]),
        revision=MODERN,
        budgets=WireBudgets(links=0),
    )
    assert len(no_links.content) == 1
    assert _elided(_structured(no_links))[0]["data"][_ELIDED] == {"links": 1}

    # Tight payload_bytes caps link metadata allowance independently without dropping text/rows.
    many_vids = [
        _bin_row(f"/v/{'d' * 180}/v{i:02d}.mp4", mime_type="video/mp4", data=b"\x01", size_bytes=1, version=1)
        for i in range(40)
    ]
    tight_meta = to_call_tool_result(
        Rows[EntryRow](ops=("read",), rows=many_vids),
        revision=MODERN,
        budgets=WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET),
    )
    assert len(tight_meta.content) < 41
    assert _elided(_structured(tight_meta))[0]["data"][_ELIDED].get("links", 0) > 0


def test_legacy_revisions_downgrade_audio_and_links_with_fallback_placeholders() -> None:
    def _first_text(reply: mcp_types.CallToolResult) -> str:
        block = reply.content[0]
        assert isinstance(block, mcp_types.TextContent)
        return block.text

    rows = [
        _bin_row("/a.png", mime_type="image/png", data=b"\xfb\xff", size_bytes=2, version=1),
        _bin_row("/b.mp3", mime_type="audio/mpeg", data=b"\x01\x02", size_bytes=2, version=1),
        _bin_row("/c.mp4", mime_type="video/mp4", data=b"\x03\x04", size_bytes=2, version=1),
        _bin_row("/.vfs/run/1/out.mp3", mime_type="audio/mpeg", data=b"\x01", size_bytes=1, version=1),
        _bin_row("/.vfs/run/1/out.png", mime_type="image/png", data=b"\x01", size_bytes=1, version=1),
    ]
    # 1. Placeholder-bearing arrangements (read default, ls with data) have identical text across all 5 revisions.
    for ans, proj in (
        (Rows[EntryRow](ops=("read",), rows=rows), None),
        (Rows[EntryRow](ops=("ls",), rows=rows), ("path", "data")),
    ):
        modern_text = _first_text(to_call_tool_result(ans, revision=MODERN, projection=proj))
        for rev in sorted(TEXT_ONLY_REVISIONS):
            reply = to_call_tool_result(ans, revision=rev, projection=proj)
            assert reply.structured_content is None
            assert _first_text(reply) == modern_text
            assert [type(b) for b in reply.content[1:]] == [mcp_types.ImageContent, mcp_types.ImageContent]
            assert reply.content[1].meta is None
            wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
            methods.serialize_server_result("tools/call", rev, wire)

    # 2. Non-placeholder arrangements (path-only ls, GFM table ls without data, stat without data) add fallback lines.
    ls_ans = Rows[EntryRow](ops=("ls",), rows=rows)
    for rev in sorted(TEXT_ONLY_REVISIONS):
        tbl_reply = to_call_tool_result(
            ls_ans, revision=rev, projection=("path", "kind"), pageable=True, budgets=WireBudgets(text=500)
        )
        t = _first_text(tbl_reply)
        assert len(t) <= 500
        assert "| path" in t and "| kind |" in t and "| ---" in t
        assert render_placeholder(rows[1]) in t and render_placeholder(rows[2]) in t
        assert render_placeholder(rows[0]) not in t  # inlined image needs no fallback
        assert render_placeholder(rows[3]) not in t  # /.vfs/run/ excluded from fallback

    # 3. Overflow images (>8) trigger at most one second pass and get fallback placeholders on legacy ls.
    ten_imgs = [_bin_row(f"/p/{i:02d}.png", data=b"x", size_bytes=1, version=1) for i in range(10)]
    ov_reply = to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=ten_imgs), revision="2024-11-05")
    assert sum(isinstance(b, mcp_types.ImageContent) for b in ov_reply.content[1:]) == 8
    assert render_placeholder(ten_imgs[8]) in _first_text(ov_reply)
    assert render_placeholder(ten_imgs[9]) in _first_text(ov_reply)
    assert render_placeholder(ten_imgs[0]) not in _first_text(ov_reply)

    # Oversized image (pre-suppressed) gets fallback in a single pass; /.vfs/run/ image under media_blocks=0 does not.
    big_img = [_bin_row("/huge.png", data=b"x" * (MEDIA_BLOCK_BYTE_BUDGET + 1), size_bytes=MEDIA_BLOCK_BYTE_BUDGET + 1)]
    big_leg = to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=big_img), revision="2025-03-26")
    assert len(big_leg.content) == 1
    assert render_placeholder(big_img[0]) in _first_text(big_leg)

    run_img = [_bin_row("/.vfs/run/1/x.png", data=b"x", size_bytes=1)]
    run_leg = to_call_tool_result(
        Rows[EntryRow](ops=("ls",), rows=run_img), revision="2024-11-05", budgets=WireBudgets(media_blocks=0)
    )
    assert len(run_leg.content) == 1 and render_placeholder(run_img[0]) not in _first_text(run_leg)

    # 4. Unsorted rows on legacy 2-pass keep exact 1:1 agreement between inlined images and fallback placeholders.
    unsorted_9 = [
        _bin_row("/zzzzzzzzzzzzzzzzzzzzzz00.png", data=b"0", size_bytes=1, version=1),
        *[
            _bin_row(f"/mmmmmmmmmmmmmmmmmmmmmm{i:02d}.png", data=bytes([i]), size_bytes=1, version=1)
            for i in range(1, 8)
        ],
        _bin_row("/aaaaaaaaaaaaaaaaaaaaaa08.png", data=b"8", size_bytes=1, version=1),
    ]
    u9_reply = to_call_tool_result(
        Rows[EntryRow](ops=("ls",), rows=unsorted_9), revision="2024-11-05", budgets=WireBudgets(text=280)
    )
    u9_text = _first_text(u9_reply)
    u9_inlined = {base64.b64decode(b.data) for b in u9_reply.content[1:] if isinstance(b, mcp_types.ImageContent)}
    assert b"8" not in u9_inlined and render_placeholder(unsorted_9[8]) in u9_text

    knapsack_3 = [
        _bin_row("/zzzzzzzzzzzzzzzzzzzzzz0.png", data=b"0" * 100, size_bytes=100, version=1),
        _bin_row("/a1.png", data=b"1" * 250, size_bytes=250, version=1),
        _bin_row("/b2.png", data=b"2" * 200, size_bytes=200, version=1),
    ]
    k3_reply = to_call_tool_result(
        Rows[EntryRow](ops=("ls",), rows=knapsack_3),
        revision="2024-11-05",
        budgets=WireBudgets(text=170, media_bytes=300),
    )
    k3_text = _first_text(k3_reply)
    k3_inlined = {base64.b64decode(b.data) for b in k3_reply.content[1:] if isinstance(b, mcp_types.ImageContent)}
    assert b"1" * 250 not in k3_inlined and render_placeholder(knapsack_3[1]) in k3_text
    assert b"2" * 200 in k3_inlined and render_placeholder(knapsack_3[2]) not in k3_text


def test_run_terminal_row_attaches_image_or_link_only_when_shown() -> None:
    png_row = _bin_row("/pixel.png", mime_type="image/png", data=b"\xfb\xff", size_bytes=2, version=5)
    run_ok = Run(ops=("cli",), stdout=render_placeholder(png_row) + "\n", exit_code=0)

    # 1. Inline PNG on structured revision carries standard base64 and _meta without dev.vfs/row.
    r1 = to_call_tool_result(run_ok, revision=MODERN, terminal_row=png_row)
    assert [type(b) for b in r1.content] == [mcp_types.TextContent, mcp_types.ImageContent]
    img = r1.content[1]
    assert isinstance(img, mcp_types.ImageContent)
    assert img.data == "+/8=" and img.meta == {"dev.vfs/path": "/pixel.png", "dev.vfs/version": 5}

    # On legacy revision, inline PNG carries meta=None.
    r1_leg = to_call_tool_result(run_ok, revision="2024-11-05", terminal_row=png_row)
    assert len(r1_leg.content) == 2 and r1_leg.content[1].meta is None

    # 2. Data-cleared oversized/unsupported video row emits ResourceLink on structured, suppressed on legacy.
    vid_cleared = _bin_row("/clip.mp4", mime_type="video/mp4", data=None, size_bytes=99_999, version=2)
    run_vid = Run(ops=("cli",), stdout=render_placeholder(vid_cleared) + "\n", exit_code=0)
    r2 = to_call_tool_result(run_vid, revision=MODERN, terminal_row=vid_cleared)
    assert [type(b) for b in r2.content] == [mcp_types.TextContent, mcp_types.ResourceLink]
    assert len(to_call_tool_result(run_vid, revision="2024-11-05", terminal_row=vid_cleared).content) == 1

    # 3. Cut stdout (len(fitted.stdout) < len(answer.stdout)) omits terminal_row completely.
    long_run = Run(ops=("cli",), stdout="line\n" * 200 + render_placeholder(png_row) + "\n", exit_code=0)
    r3 = to_call_tool_result(long_run, revision=MODERN, budgets=WireBudgets(text=200), terminal_row=png_row)
    assert len(r3.content) == 1

    # 4. media_blocks=0 falls back to ResourceLink and merges vfs.elided["media"]=1; links=0 adds links=1.
    r4 = to_call_tool_result(run_ok, revision=MODERN, budgets=WireBudgets(media_blocks=0), terminal_row=png_row)
    assert [type(b) for b in r4.content] == [mcp_types.TextContent, mcp_types.ResourceLink]
    assert _elided(_structured(r4))[0]["data"][_ELIDED] == {"media": 1}

    r5 = to_call_tool_result(
        run_ok, revision=MODERN, budgets=WireBudgets(media_blocks=0, links=0), terminal_row=png_row
    )
    assert len(r5.content) == 1
    assert _elided(_structured(r5))[0]["data"][_ELIDED] == {"media": 1, "links": 1}
