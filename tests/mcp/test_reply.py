"""The wire adapter: an answer projected to one MCP reply, its text within the budget and a line's shown output.

A line runs on an in-memory file system where its status is what a shell gives it; a long line is built as a
``Run`` directly, since its size is the point. Every reply is checked against its revision by mcp-types' own
wire models, and the performance pin counts calls and lengths, never time.
"""

from __future__ import annotations

import base64
import importlib.util
import inspect
import itertools
import json
import re
import sys
import tomllib
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path as FilePath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, cast, get_args

import mcp_types
import pytest
from mcp_types import methods
from packaging.requirements import Requirement

import vfs.mcp.line_tool
import vfs.mcp.reply
import vfs.mcp.schemas
from vfs.base import AsyncVirtualFileSystem
from vfs.mcp.budgets import (
    MEDIA_BLOCK_BYTE_BUDGET,
    MIN_PAYLOAD_BYTE_BUDGET,
    PAYLOAD_BYTE_BUDGET,
    PAYLOAD_ERROR_BUDGET,
    WireBudgets,
)
from vfs.mcp.reply import (
    STRUCTURED_REVISIONS,
    TEXT_ONLY_REVISIONS,
    Revision,
    revision_of,
    to_call_tool_result,
)
from vfs.models import (
    Change,
    EdgeChange,
    EdgeRow,
    Entry,
    EntryRow,
    GrepHit,
    GrepLine,
    Node,
    SearchHit,
    SearchRegion,
    VersionRow,
)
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
    Versions,
    classified,
    refused,
)
from vfs.results.cut import RENDER_CHARACTER_BUDGET
from vfs.results.execution import LINE_HINT, SavedStream
from vfs.results.maintenance import EmbeddingReport, RenderingReport
from vfs.results.render import render_errors, render_placeholder

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Sequence

REPO = FilePath(__file__).resolve().parents[2]
MODERN = "2025-11-25"
"""A revision that carries a structured answer."""
_MARKER = re.compile(r"\[output truncated: (\d+) characters? removed, (\d+) rows? remaining(?:; ([^\]]+))?\]")
_ELIDED = "vfs.elided"
_CAT = "cat: /nope: No such file or directory\n"
_ALL_REVISIONS = tuple(sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS))
_TIGHT_PAYLOAD = WireBudgets(payload_bytes=MIN_PAYLOAD_BYTE_BUDGET)


# ---------------------------------------------------------------------------
# Shared builders, accessors, and fixtures
# ---------------------------------------------------------------------------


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


def _first_text(reply: mcp_types.CallToolResult) -> str:
    """The leading text block of a reply that may also carry media blocks."""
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


def _compact_size(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def _counted_errors(errors: list[dict[str, Any]]) -> int:
    return sum(
        e["data"]["vfs.rollup"]["count"] if isinstance(e.get("data"), dict) and "vfs.rollup" in e["data"] else 1
        for e in errors
    )


def _counted_error_groups(errors: list[dict[str, Any]]) -> int:
    return sum(
        e["data"]["vfs.rollup"].get("groups", 1) if isinstance(e.get("data"), dict) and "vfs.rollup" in e["data"] else 1
        for e in errors
    )


@pytest.fixture
async def notes_fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/notes/a.md", content="alpha\n", parents=True)
    try:
        yield fs
    finally:
        await fs.close()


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


def _empty_exiting_one_line() -> Run:
    return Run(ops=("cli",), exit_code=1)


def _listing(count: int, errors: list[ResultError] | None = None) -> Rows[EntryRow]:
    rows = [EntryRow(path=Path(f"/big/f{i:05d}.md"), kind="file") for i in range(count)]
    return Rows[EntryRow](ops=("ls",), rows=rows, errors=errors or [])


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


def _all_subclass_answers() -> list[Outcome]:
    return [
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


def _byte_bearing_answer() -> Rows[EntryRow]:
    row = EntryRow(path=Path("/img.png"), kind="file", source="bytes", data=b"\xfb\xff", size_bytes=2)
    err = ResultError(kind=ErrorKind.internal, message="bad", severity=Severity.warning, data={"raw": b"\xff\xfe"})
    return Rows[EntryRow](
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


def _mixed_severity_errors() -> Outcome:
    return Outcome(
        errors=[
            ResultError(kind="vfs.a", message="A" * 120, severity=Severity.error),
            ResultError(kind="vfs.b", message="B" * 40, severity=Severity.warning),
            ResultError(kind="vfs.c", message="C" * 40, severity=Severity.info),
        ]
    )


def _multibyte_paths() -> tuple[Path, Path, Path]:
    emoji_path = Path("/" + "/".join(["🎉" * 49] * 4))
    ascii_path = Path("/" + "a" * 204)
    quote_path = Path("/" + "/".join(['"' * 240] * 4))
    return ascii_path, emoji_path, quote_path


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


def _mixed_media_rows() -> list[EntryRow]:
    ts = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)
    return [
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


def _legacy_media_rows() -> list[EntryRow]:
    return [
        _bin_row("/a.png", mime_type="image/png", data=b"\xfb\xff", size_bytes=2, version=1),
        _bin_row("/b.mp3", mime_type="audio/mpeg", data=b"\x01\x02", size_bytes=2, version=1),
        _bin_row("/c.mp4", mime_type="video/mp4", data=b"\x03\x04", size_bytes=2, version=1),
        _bin_row("/.vfs/run/1/out.mp3", mime_type="audio/mpeg", data=b"\x01", size_bytes=1, version=1),
        _bin_row("/.vfs/run/1/out.png", mime_type="image/png", data=b"\x01", size_bytes=1, version=1),
    ]


def _terminal_png_row() -> EntryRow:
    return _bin_row("/pixel.png", mime_type="image/png", data=b"\xfb\xff", size_bytes=2, version=5)


# ---------------------------------------------------------------------------
# The verdict and the status line
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("line", ["false", "grep nomatch /notes/a.md"])
async def test_a_line_that_exits_one_is_not_a_tool_error(notes_fs: AsyncVirtualFileSystem, line: str) -> None:
    """Breaks if a non-zero command exit code flips is_error on a healthy run."""
    reply = to_call_tool_result(await notes_fs.cli(line), revision=MODERN)
    structured = _structured(reply)
    assert reply.is_error is False
    assert (structured["success"], structured["exit_code"], structured["statuses"]) == (True, 1, [[1]])


@pytest.mark.parametrize("line", ["false", "grep nomatch /notes/a.md"])
async def test_a_line_that_exits_one_prints_its_status_line(notes_fs: AsyncVirtualFileSystem, line: str) -> None:
    """Breaks if a line that exited 1 omits its status line."""
    reply = to_call_tool_result(await notes_fs.cli(line), revision=MODERN)
    assert _text(reply) == "[exit status: 1]"


async def test_a_line_that_does_not_parse_is_a_tool_error(notes_fs: AsyncVirtualFileSystem) -> None:
    answer = await notes_fs.cli("for x in a; do")
    reply = to_call_tool_result(answer, revision=MODERN)
    structured = _structured(reply)
    assert reply.is_error is True
    assert reply.is_error == (not structured["success"])
    assert structured["exit_code"] == 2
    own = str(answer)
    assert own and not own.endswith("\n")
    assert _text(reply) == f"{own}\n[exit status: 2]"


async def test_a_line_that_exits_zero_has_no_status_line(notes_fs: AsyncVirtualFileSystem) -> None:
    """Breaks if the status line is appended when the exit code is 0."""
    answer = await notes_fs.cli("cat /notes/a.md")
    reply = to_call_tool_result(answer, revision=MODERN)
    assert _text(reply) == "alpha\n" == str(answer)


# ---------------------------------------------------------------------------
# The cut, and the output the structured answer shows
# ---------------------------------------------------------------------------


def test_a_long_line_keeps_its_text_within_the_budget() -> None:
    """Breaks if the status line or errors are placed outside the text budget."""
    answer = _long_line()
    text = _text(to_call_tool_result(answer, revision=MODERN))
    assert len(text) <= RENDER_CHARACTER_BUDGET
    assert text.endswith(f"\n\n{render_errors([_cat_warning()])}\n[exit status: 1]")
    assert answer.stdout.count("\n") == 30_000


def test_a_long_line_clips_structured_streams_to_the_shown_head() -> None:
    """Breaks if the structured streams diverge from what the text displays, or a short stderr is dropped."""
    answer = _long_line()
    reply = to_call_tool_result(answer, revision=MODERN)
    structured = _structured(reply)
    head, _, rest = _text(reply).partition("[output truncated: ")
    assert head == structured["stdout"]
    assert answer.stdout.startswith(structured["stdout"])
    assert structured["stderr"] == answer.stderr
    assert rest.partition("]\n")[2].startswith(answer.stderr)


def test_a_long_line_records_an_elided_warning_matching_the_marker() -> None:
    """Breaks if the elided warning counts differ from the truncation marker."""
    answer = _long_line()
    reply = to_call_tool_result(answer, revision=MODERN)
    text = _text(reply)
    structured = _structured(reply)
    removed, rows = _marker_counts(text)
    warning = structured["errors"][-1]
    assert _elided(structured) == [warning]
    assert (warning["kind"], warning["severity"]) == (ErrorKind.truncated, Severity.warning)
    assert warning["data"][_ELIDED] == {"characters": removed, "rows": rows}
    assert removed == len(answer.stdout) - len(structured["stdout"])
    assert LINE_HINT in warning["message"]


def test_a_cut_cli_reply_says_nothing_was_saved() -> None:
    """Guards a model that reads a cut reply over MCP, where no session saves: it must be told nothing was kept."""
    reply = to_call_tool_result(_long_line(), revision=MODERN)
    (marker,) = [line for line in _text(reply).splitlines() if line.startswith("[output truncated: ")]
    assert marker.endswith("; nothing was saved: narrow the command or redirect it to a file]")
    assert _structured(reply)["saved"] == []


def test_a_cut_exec_reply_says_nothing_was_saved() -> None:
    answer = Run(ops=("exec",), stdout=_numbered(30_000), stderr="tool: 3 rows skipped\n")
    reply = to_call_tool_result(answer, revision=MODERN)
    (marker,) = [line for line in _text(reply).splitlines() if line.startswith("[output truncated: ")]
    assert marker.endswith("rows remaining; nothing was saved]")
    assert "tool: 3 rows skipped\n" in _text(reply)
    [warning] = _elided(_structured(reply))
    assert warning["message"] == "Truncated: nothing was saved"


def test_a_run_whose_facts_leave_room_for_one_marker_and_not_two_stays_within_the_text_budget() -> None:
    """Breaks if the floor counts one joined marker where the shares draw one for each stream."""
    warnings = [classified(ErrorKind.not_found, Path(f"/nope/{i}"), severity=Severity.warning) for i in range(4)]
    answer = Run(ops=("cli",), stdout=_numbered(60), stderr=_numbered(60, "err"), errors=warnings)
    whole = len(_text(to_call_tool_result(answer, revision=MODERN)))
    for text in range(120, whole + 2):
        drawn = _text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=text)))
        assert len(drawn) <= text, text


def test_a_stream_a_session_already_cut_beside_a_fact_stays_within_the_text_budget() -> None:
    """Breaks if a share narrower than its marker is drawn past the room, and the facts do not give way."""
    path = "/tmp/ann/s/output/ff.txt"
    marker = f"[71883 characters removed, 710 rows remaining; whole output saved at {path}]\n"
    saved = SavedStream(stream="stdout", path=path, characters_removed=71_883, rows_remaining=710)
    warning = classified(ErrorKind.not_found, Path("/p"), detail="d" * 7, severity=Severity.warning)
    answer = Run(ops=("cli",), stdout="xxxx\n" * 4 + marker, errors=[warning], saved=(saved,))
    whole = len(_text(to_call_tool_result(answer, revision=MODERN)))
    for text in range(150, whole + 2):
        drawn = _text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=text)))
        assert len(drawn) <= text, text


def test_a_short_stream_kept_whole_beside_a_cut_one_stays_within_the_text_budget() -> None:
    """Breaks if the floor leaves out the stream the shares keep whole beside the one they cut."""
    warning = classified(ErrorKind.not_found, Path("/nope"), severity=Severity.warning)
    answer = Run(ops=("cli",), stdout=_numbered(12), stderr=_numbered(12, "err"), errors=[warning])
    for text in range(150, 420):
        drawn = _text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=text)))
        assert len(drawn) <= text, text
    for size in range(32_560, 32_680, 4):
        wide = classified(ErrorKind.unavailable, detail="x" * size, severity=Severity.warning)
        long = Run(
            ops=("cli",), stdout=_numbered(5_000), stderr="cat: /nope: No such file or directory\n", errors=[wide]
        )
        drawn = _text(to_call_tool_result(long, revision=MODERN))
        assert len(drawn) <= WireBudgets().text, size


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


def test_exec_says_nothing_was_saved_in_its_warning() -> None:
    answer = Run(ops=("exec",), stdout=_numbered(30_000))
    structured = _structured(to_call_tool_result(answer, revision=MODERN))
    [warning] = _elided(structured)
    assert warning["message"] == "Truncated: nothing was saved"


def test_tiny_text_budget_preserves_exit_status_line() -> None:
    tiny = _text(to_call_tool_result(_medium_line(), revision=MODERN, budgets=WireBudgets(text=1)))
    assert tiny.endswith("[exit status: 1]")


def test_the_text_bound_holds_at_every_budget() -> None:
    """Breaks if the status line is left out of the budget, or the streams stop being a head of the text."""
    answer = _medium_line()
    output = answer.stdout + answer.stderr
    unbudgeted = len(_text(to_call_tool_result(answer, revision=MODERN)))
    floor = len(_text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=200))))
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


@pytest.mark.parametrize("revision", sorted(TEXT_ONLY_REVISIONS))
@pytest.mark.parametrize("answer_factory", [_long_line, _medium_line, _empty_exiting_one_line])
def test_older_revision_matches_modern_text(revision: Revision, answer_factory: Callable[[], Run]) -> None:
    answer = answer_factory()
    modern = _text(to_call_tool_result(answer, revision=MODERN))
    reply = to_call_tool_result(answer, revision=revision)
    assert _text(reply) == modern


@pytest.mark.parametrize("revision", sorted(TEXT_ONLY_REVISIONS))
@pytest.mark.parametrize("answer_factory", [_long_line, _medium_line, _empty_exiting_one_line])
def test_older_revision_omits_structured_content(revision: Revision, answer_factory: Callable[[], Run]) -> None:
    reply = to_call_tool_result(answer_factory(), revision=revision)
    assert reply.structured_content is None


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


def test_every_known_revision_is_placed_in_one_set() -> None:
    """Breaks if a revision moves between the two sets, or a set loses one."""
    assert set(mcp_types.version.KNOWN_PROTOCOL_VERSIONS) == STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS
    assert not STRUCTURED_REVISIONS & TEXT_ONLY_REVISIONS
    assert {"2024-11-05", "2025-03-26"} == TEXT_ONLY_REVISIONS


def test_a_revision_is_one_of_the_placed_revisions() -> None:
    """Breaks if the type and the sets name different revisions, or a negotiated one is read loosely."""
    assert set(get_args(Revision)) == STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS
    for revision in get_args(Revision):
        assert revision_of(revision) == revision
    for unplaced in ("2099-01-01", "", "2025-11-25 ", "2025-11-25\n"):
        with pytest.raises(ValueError, match="unknown MCP protocol revision"):
            revision_of(unplaced)


def test_every_function_that_takes_a_revision_takes_a_revision_type() -> None:
    """Breaks if a public function goes back to a bare string revision."""
    takers = (
        vfs.mcp.reply.to_call_tool_result,
        vfs.mcp.schemas.output_schema,
        vfs.mcp.schemas.tool_annotations,
        vfs.mcp.schemas.tool_descriptor,
        vfs.mcp.schemas.verb_tools,
        vfs.mcp.line_tool.cli_tool_definition,
        vfs.mcp.line_tool.call_cli,
    )
    assert [inspect.signature(taker).parameters["revision"].annotation for taker in takers] == ["Revision"] * 7


def test_a_revision_that_is_not_text_raises_type_error() -> None:
    for wrong in (None, 20251125, b"2025-11-25"):
        with pytest.raises(TypeError, match="revision must be a str"):
            revision_of(cast("Any", wrong))
        with pytest.raises(TypeError, match="revision must be a str"):
            to_call_tool_result(Run(ops=("cli",)), revision=cast("Any", wrong))


def test_unknown_revision_raises_value_error() -> None:
    with pytest.raises(ValueError, match="2099-01-01"):
        to_call_tool_result(Run(ops=("cli",)), revision=cast("Revision", "2099-01-01"))


@pytest.mark.parametrize("revision", _ALL_REVISIONS)
def test_every_reply_passes_its_revisions_check(revision: Revision) -> None:
    expected = revision in STRUCTURED_REVISIONS
    for answer in _answers_of_every_type():
        reply = to_call_tool_result(answer, revision=revision)
        wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
        served = methods.serialize_server_result("tools/call", revision, wire)
        assert ("structuredContent" in served) == expected, (revision, type(answer).__name__)


@pytest.mark.parametrize("revision", _ALL_REVISIONS)
def test_every_answer_subclass_projects_structured_content_for_revision(revision: Revision) -> None:
    expected = revision in STRUCTURED_REVISIONS
    for answer in _all_subclass_answers():
        reply = to_call_tool_result(answer, revision=revision)
        wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
        served = methods.serialize_server_result("tools/call", revision, wire)
        assert ("structuredContent" in served) == expected


# ---------------------------------------------------------------------------
# Row answers, projections, budgets, and serialization costs
# ---------------------------------------------------------------------------


def test_row_listing_renders_budgeted_text() -> None:
    answer = _listing(10_000)
    reply = to_call_tool_result(answer, revision=MODERN)
    assert _text(reply) == answer.to_str(budget=32_768, max_errors=100)
    assert len(_text(reply)) <= RENDER_CHARACTER_BUDGET


def test_row_listing_truncates_structured_rows() -> None:
    reply = to_call_tool_result(_listing(10_000), revision=MODERN)
    structured = _structured(reply)
    assert structured["success"] is True
    assert len(structured["rows"]) < 10_000
    assert reply.is_error is False


def test_row_listing_with_fatal_error_sets_is_error() -> None:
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


@pytest.mark.parametrize("answer_factory", [lambda: Run(ops=("cli",), stdout="out\n"), lambda: _listing(3)])
def test_a_bad_projection_raises_on_every_answer(answer_factory: Callable[[], Outcome]) -> None:
    """Breaks if a ``Run``'s projection is no longer checked, since its text reads no projection of its own."""
    with pytest.raises(ValueError, match="unknown field 'nope'"):
        to_call_tool_result(answer_factory(), revision=MODERN, projection=("nope",))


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
    assert len(exact) == 212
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


@pytest.mark.parametrize("answer_factory", [_long_line, lambda: _listing(3)])
def test_the_projection_changes_nothing_of_the_answer(answer_factory: Callable[[], Outcome]) -> None:
    answer = answer_factory()
    before = answer.model_dump()
    to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=500))
    assert answer.model_dump() == before


def test_custom_text_budget_bounds_run_text() -> None:
    answer = Run(ops=("cli",), stdout=_numbered(200))
    assert len(_text(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=500)))) <= 500


def test_the_structured_answer_serializes_only_the_shown_streams(monkeypatch: pytest.MonkeyPatch) -> None:
    """Breaks if the whole line is serialized, or rendered twice, before the copy that holds its shown head."""
    answer = Run(ops=("cli",), stdout="twenty-eight characters ...\n" * 600_000, exit_code=1)
    assert len(answer.stdout) >= 16 * 1024 * 1024
    serialized: list[int] = []
    fitted: list[int] = []
    rendered: list[int] = []
    to_payload = Run.to_payload
    fit_run = vfs.mcp.reply.fit_run
    to_str = Run.to_str

    def counted(calls: list[int], real: Callable[..., Any]) -> Callable[..., Any]:
        def spy(run: Run, *args: Any, **kwargs: Any) -> Any:
            calls.append(len(run.stdout) + len(run.stderr))
            return real(run, *args, **kwargs)

        return spy

    monkeypatch.setattr(Run, "to_payload", counted(serialized, to_payload))
    monkeypatch.setattr(vfs.mcp.reply, "fit_run", counted(fitted, fit_run))
    monkeypatch.setattr(Run, "to_str", counted(rendered, to_str))
    to_call_tool_result(answer, revision=MODERN)
    assert len(serialized) == 1
    assert serialized[0] <= RENDER_CHARACTER_BUDGET
    assert len(fitted) == 1
    assert rendered == []


def test_the_reply_module_names_its_extra_when_mcp_types_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The module's source runs as a copy no other test can import, so ``vfs.mcp.reply`` itself stays whole."""
    monkeypatch.setitem(sys.modules, "mcp_types", None)
    spec = importlib.util.spec_from_file_location("vfs_mcp_reply_without_extra", vfs.mcp.reply.__file__)
    assert spec is not None and spec.loader is not None
    with pytest.raises(ImportError, match=r"install vfs-py\[mcp\]$") as raised:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert isinstance(raised.value.__cause__, ModuleNotFoundError)
    assert "vfs_mcp_reply_without_extra" not in sys.modules
    assert sys.modules["vfs.mcp.reply"] is vfs.mcp.reply


# ---------------------------------------------------------------------------
# Argument validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("answer_factory", "kwargs", "exc_type", "match"),
    [
        (Outcome, {"budgets": 100}, TypeError, "budgets"),
        (Outcome, {"pageable": "yes"}, TypeError, "pageable"),
        (lambda: Run(ops=("cli",)), {"terminal_row": "not-a-row"}, TypeError, "terminal_row"),
        (lambda: _listing(1), {"terminal_row": _bin_row("/a.png")}, ValueError, "terminal_row"),
    ],
)
def test_to_call_tool_result_rejects_invalid_arguments(
    answer_factory: Callable[[], Outcome],
    kwargs: dict[str, Any],
    exc_type: type[Exception],
    match: str,
) -> None:
    with pytest.raises(exc_type, match=match):
        to_call_tool_result(answer_factory(), revision=MODERN, **kwargs)


# ---------------------------------------------------------------------------
# Structured lockstep, whole-item cuts, and pagination cursors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("pageable", [False, True])
def test_ten_thousand_row_listing_keeps_text_rows_matching_structured_rows(pageable: bool) -> None:
    reply = to_call_tool_result(_listing(10_000), revision=MODERN, pageable=pageable)
    text = _text(reply)
    structured = _structured(reply)
    assert len(text) <= RENDER_CHARACTER_BUDGET
    assert _compact_size(structured) <= PAYLOAD_BYTE_BUDGET
    shown_lines = [line for line in text.split("\n") if line.startswith("/big/")]
    structured_paths = [row["path"] for row in structured["rows"]]
    assert structured_paths == shown_lines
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


@pytest.mark.parametrize("pageable", [False, True])
def test_ten_thousand_row_listing_serializes_only_kept_rows(
    monkeypatch: pytest.MonkeyPatch,
    pageable: bool,
) -> None:
    dump_calls = 0
    real_dump = EntryRow.model_dump_json

    def spy_dump(self: EntryRow, *args: Any, **kwargs: Any) -> str:
        nonlocal dump_calls
        dump_calls += 1
        return real_dump(self, *args, **kwargs)

    monkeypatch.setattr(EntryRow, "model_dump_json", spy_dump)
    reply = to_call_tool_result(_listing(10_000), revision=MODERN, pageable=pageable)
    structured_paths = [row["path"] for row in _structured(reply)["rows"]]
    assert dump_calls <= len(structured_paths) + 1


def test_multiline_read_cut_omits_partial_second_file() -> None:
    answer = Rows[EntryRow](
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
    reply = to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=140))
    assert "line1" not in _text(reply)
    assert [r["path"] for r in _structured(reply)["rows"]] == ["/a.txt"]
    assert _elided(_structured(reply))[0]["data"][_ELIDED] == {"rows": 1, "first": "/b.txt"}


def test_duplicate_paths_at_different_versions_both_cross_the_wire() -> None:
    dup = Rows[EntryRow](
        ops=("ls",),
        rows=[
            EntryRow(path=Path("/x.txt"), kind="file", version=1),
            EntryRow(path=Path("/x.txt"), kind="file", version=2),
        ],
    )
    structured = _structured(to_call_tool_result(dup, revision=MODERN))
    assert [r["version"] for r in structured["rows"]] == [1, 2]
    assert _elided(structured) == []


def _history(path: str, newest: int, oldest: int) -> list[VersionRow]:
    """The version rows of one file from *newest* down to *oldest*, each with a vid that spells its number."""
    return [
        VersionRow(path=Path(path), version=n, vid=f"{n:020d}", size_bytes=n) for n in range(newest, oldest - 1, -1)
    ]


@pytest.mark.parametrize(
    "budgets",
    [WireBudgets(), WireBudgets(payload_bytes=8_192), WireBudgets(text=600)],
    ids=["default", "payload_bytes", "text"],
)
def test_a_cut_versions_page_resumes_behind_the_last_version_on_the_wire(budgets: WireBudgets) -> None:
    stored_key = f"50.{50:020d}"
    answer = Versions(
        ops=("versions",), rows=_history("/log.txt", 450, 51), next_versions={Path("/log.txt"): stored_key}
    )
    structured = _structured(to_call_tool_result(answer, revision=MODERN, budgets=budgets))
    last = structured["rows"][-1]["version"]
    assert 51 < last < 450
    assert structured["next_versions"] == {"/log.txt": f"{last}.{last:020d}"}
    assert _elided(structured)[0]["data"][_ELIDED]["rows"] == last - 51


def test_a_cut_versions_batch_keeps_the_key_of_a_path_sent_whole() -> None:
    stored = {Path("/a.txt"): f"1.{1:020d}", Path("/b.txt"): f"1.{1:020d}", Path("/c.txt"): f"1.{1:020d}"}
    rows = [*_history("/a.txt", 3, 2), *_history("/b.txt", 400, 2), *_history("/c.txt", 3, 2)]
    answer = Versions(ops=("versions",), rows=rows, next_versions=stored)
    structured = _structured(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=2_000)))
    kept = [(row["path"], row["version"]) for row in structured["rows"]]
    assert kept[:2] == [("/a.txt", 3), ("/a.txt", 2)]
    path, last = kept[-1]
    assert path == "/b.txt" and 2 < last < 400
    assert structured["next_versions"] == {"/a.txt": f"1.{1:020d}", "/b.txt": f"{last}.{last:020d}"}


def test_a_whole_versions_page_keeps_the_keys_the_storage_gave() -> None:
    stored = {Path("/log.txt"): f"1.{1:020d}"}
    answer = Versions(ops=("versions",), rows=_history("/log.txt", 5, 2), next_versions=stored)
    structured = _structured(to_call_tool_result(answer, revision=MODERN))
    assert [row["version"] for row in structured["rows"]] == [5, 4, 3, 2]
    assert structured["next_versions"] == {"/log.txt": f"1.{1:020d}"}


def test_a_cut_versions_batch_named_against_path_order_keys_each_file_by_its_own_rows() -> None:
    stored = {Path("/a.txt"): f"1.{1:020d}", Path("/z.txt"): f"1.{1:020d}"}
    rows = [*_history("/z.txt", 3, 2), *_history("/a.txt", 400, 2)]
    answer = Versions(ops=("versions",), rows=rows, next_versions=stored)
    structured = _structured(to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(text=2_000)))
    kept = [(row["path"], row["version"]) for row in structured["rows"]]
    path, last = kept[-1]
    assert path == "/a.txt" and 2 < last < 400
    assert {row_path for row_path, _ in kept} == {"/a.txt"}
    assert structured["next_versions"] == {"/a.txt": f"{last}.{last:020d}"}


_PAGING_HISTORIES = MappingProxyType({"/a.txt": 40, "/b.txt": 3, "/c.txt": 40, "/d.txt": 3, "/e.txt": 40})
"""The versions each file of ``history_fs`` holds: a tight budget cuts a page of forty and none cuts one of three."""
_PAGING_BUDGETS = MappingProxyType(
    {
        "default": WireBudgets(),
        "payload_bytes": _TIGHT_PAYLOAD,
        "text": WireBudgets(text=1_200),
    }
)


@pytest.fixture
async def history_fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    fs = AsyncVirtualFileSystem()
    for n in range(1, max(_PAGING_HISTORIES.values()) + 1):
        # Each round writes version n of every file that has one.
        due = [Entry(path=path, content=f"{n}\n") for path, total in _PAGING_HISTORIES.items() if n <= total]
        assert (await fs.write(due)).success
    try:
        yield fs
    finally:
        await fs.close()


class _VersionsPage(NamedTuple):
    """What one projected ``versions`` reply shows: each row's path and version, the keys, and whether it was cut."""

    rows: list[tuple[str, int]]
    keys: dict[str, str]
    cut: bool


_VERSION_LINE = re.compile(r"^\| (/\S+)\s+\|\s+(\d+) \|", re.MULTILINE)
_MORE_LINE = re.compile(r"^more: (/\S+) after=(\S+)$", re.MULTILINE)


def _versions_page(reply: mcp_types.CallToolResult) -> _VersionsPage:
    """The page as a caller reads it: from the structured answer where there is one, else from the text alone."""
    if reply.structured_content is None:
        text = _text(reply)
        rows = [(path, int(number)) for path, number in _VERSION_LINE.findall(text)]
        return _VersionsPage(rows, dict(_MORE_LINE.findall(text)), _MARKER.search(text) is not None)
    structured = _structured(reply)
    rows = [(row["path"], row["version"]) for row in structured["rows"]]
    return _VersionsPage(rows, dict(structured.get("next_versions", {})), bool(_elided(structured)))


async def _paged_versions(
    fs: AsyncVirtualFileSystem, paths: Sequence[str], *, limit: int, budgets: WireBudgets, revision: Revision
) -> tuple[dict[str, list[int]], int]:
    """Every version a caller is shown of each file by following the keys to the end, and the pages that were cut.

    The batch page comes first. A file with a key is then read alone from that key, and a file a cut page
    showed no row of is read alone from its start, since a batch takes no key.
    """
    cut_pages = 0

    async def page(**call: Any) -> _VersionsPage:
        nonlocal cut_pages
        answer = await fs.versions(**call, limit=limit)
        shown = _versions_page(to_call_tool_result(answer, revision=revision, budgets=budgets))
        cut_pages += shown.cut
        return shown

    first = await page(paths=list(paths))
    seen: dict[str, list[int]] = {path: [] for path in paths}
    for row_path, number in first.rows:
        seen[row_path].append(number)
    for path in paths:
        key = first.keys.get(path)
        unseen = not seen[path] and first.cut
        while key is not None or unseen:
            shown = await page(path=path, after=key)
            assert shown.rows, f"a page of {path} after {key} shows no row"
            seen[path].extend(number for _, number in shown.rows)
            key, unseen = shown.keys.get(path), False
    return seen, cut_pages


@pytest.mark.parametrize("budget", list(_PAGING_BUDGETS))
@pytest.mark.parametrize("paths", [("/a.txt", "/c.txt"), ("/c.txt", "/a.txt")], ids=["in-path-order", "against-it"])
@pytest.mark.parametrize("limit", [1, 7, 33, 1_000])
async def test_a_versions_batch_of_two_files_pages_every_version_once_in_either_order(
    history_fs: AsyncVirtualFileSystem, budget: str, paths: tuple[str, str], limit: int
) -> None:
    seen, _ = await _paged_versions(history_fs, paths, limit=limit, budgets=_PAGING_BUDGETS[budget], revision=MODERN)
    assert seen == {path: list(range(_PAGING_HISTORIES[path], 0, -1)) for path in paths}


@pytest.mark.parametrize("budget", ["payload_bytes", "text"])
@pytest.mark.parametrize(
    "files",
    [("/a.txt", "/b.txt", "/d.txt"), ("/b.txt", "/c.txt", "/d.txt"), ("/b.txt", "/d.txt", "/e.txt")],
    ids=["cut-in-the-first", "cut-in-the-middle", "cut-in-the-last"],
)
async def test_a_versions_batch_of_three_files_pages_every_version_once_wherever_the_cut_falls(
    history_fs: AsyncVirtualFileSystem, budget: str, files: tuple[str, str, str]
) -> None:
    whole = {path: list(range(_PAGING_HISTORIES[path], 0, -1)) for path in files}
    for paths in itertools.permutations(files):
        for limit in (2, 33, 1_000):
            seen, cut_pages = await _paged_versions(
                history_fs, paths, limit=limit, budgets=_PAGING_BUDGETS[budget], revision=MODERN
            )
            assert seen == whole, f"paths={paths}, limit={limit}"
            assert cut_pages or limit == 2, f"no page was cut at paths={paths}, limit={limit}"


@pytest.mark.parametrize("revision", sorted(TEXT_ONLY_REVISIONS))
@pytest.mark.parametrize("budget", ["default", "text"])
@pytest.mark.parametrize("paths", [("/a.txt",), ("/c.txt", "/a.txt"), ("/e.txt", "/b.txt", "/c.txt")])
@pytest.mark.parametrize("limit", [7, 33, 1_000])
async def test_versions_page_every_version_once_by_the_keys_in_the_text_of_a_text_only_revision(
    history_fs: AsyncVirtualFileSystem, revision: Revision, budget: str, paths: tuple[str, ...], limit: int
) -> None:
    seen, cut_pages = await _paged_versions(
        history_fs, paths, limit=limit, budgets=_PAGING_BUDGETS[budget], revision=revision
    )
    assert seen == {path: list(range(_PAGING_HISTORIES[path], 0, -1)) for path in paths}
    assert cut_pages or budget == "default" or limit == 7


@pytest.mark.parametrize("revision", _ALL_REVISIONS)
def test_a_whole_versions_page_ends_its_text_with_one_more_line_for_each_key(revision: Revision) -> None:
    stored = {Path("/z.txt"): f"1.{1:020d}", Path("/a.txt"): f"4.{4:020d}"}
    answer = Versions(
        ops=("versions",), rows=[*_history("/z.txt", 3, 2), *_history("/a.txt", 6, 5)], next_versions=stored
    )
    text = _first_text(to_call_tool_result(answer, revision=revision))
    body, _, more = text.partition("\n\n")
    assert len(_VERSION_LINE.findall(body)) == 4
    assert more == f"more: /z.txt after=1.{1:020d}\nmore: /a.txt after=4.{4:020d}"


@pytest.mark.parametrize("revision", _ALL_REVISIONS)
def test_a_cut_versions_page_ends_its_text_with_the_key_behind_the_last_row_it_shows(revision: Revision) -> None:
    stored = {Path("/z.txt"): f"1.{1:020d}", Path("/a.txt"): f"1.{1:020d}"}
    rows = [*_history("/z.txt", 3, 2), *_history("/a.txt", 400, 2)]
    answer = Versions(ops=("versions",), rows=rows, next_versions=stored)
    budgets = WireBudgets(text=2_000)
    reply = to_call_tool_result(answer, revision=revision, budgets=budgets)
    text = _first_text(reply)
    assert len(text) <= budgets.text
    shown = _VERSION_LINE.findall(text)
    path, last = shown[-1]
    assert path == "/a.txt" and 2 < int(last) < 400
    assert _MARKER.search(text) is not None
    assert text.endswith(f"\n\nmore: /a.txt after={last}.{int(last):020d}")
    if revision in STRUCTURED_REVISIONS:
        structured = _structured(reply)
        assert [(row["path"], str(row["version"])) for row in structured["rows"]] == shown
        assert structured["next_versions"] == dict(_MORE_LINE.findall(text))


@pytest.mark.parametrize("revision", _ALL_REVISIONS)
def test_a_versions_batch_of_many_files_charges_each_key_line_with_the_row_that_brings_it(revision: Revision) -> None:
    files = [f"/batch/f{n:04d}.txt" for n in range(2_000)]
    rows = [row for path in files for row in _history(path, 2, 2)]
    answer = Versions(ops=("versions",), rows=rows, next_versions={Path(path): f"1.{1:020d}" for path in files})
    text = _first_text(to_call_tool_result(answer, revision=revision))
    assert len(text) <= RENDER_CHARACTER_BUDGET
    shown = [path for path, _ in _VERSION_LINE.findall(text)]
    # A reserve for every file's line would leave no room for a row; each row pays for its own line instead.
    assert len(shown) > 100
    assert _MORE_LINE.findall(text) == [(path, f"1.{1:020d}") for path in shown]


def test_tree_cut_preserves_input_order_with_safe_next_after() -> None:
    tree_answer = Rows[EntryRow](
        ops=("tree",),
        rows=[
            EntryRow(path=Path("/t/a-c.md"), kind="file"),
            EntryRow(path=Path("/t/a"), kind="directory"),
            EntryRow(path=Path("/t/a/b.md"), kind="file"),
        ],
    )
    reply = to_call_tool_result(tree_answer, revision=MODERN, pageable=True, budgets=WireBudgets(text=125))
    structured = _structured(reply)
    if len(structured["rows"]) == 2:
        assert [r["path"] for r in structured["rows"]] == ["/t/a", "/t/a/b.md"]
        assert structured["next_after"] == "/t/a"


def test_grep_omits_unrendered_empty_hit_with_elided_warning() -> None:
    grep_answer = Rows[GrepHit](
        ops=("grep",),
        rows=[
            GrepHit(path=Path("/empty.txt"), lines=()),
            GrepHit(path=Path("/hit.txt"), lines=(GrepLine(number=1, start=1, end=1, content="ok"),)),
        ],
    )
    structured = _structured(to_call_tool_result(grep_answer, revision=MODERN, projection=("content",)))
    assert [r["path"] for r in structured["rows"]] == ["/hit.txt"]
    assert _elided(structured)[0]["data"][_ELIDED] == {"rows": 1, "first": "/empty.txt"}


def test_graph_omits_orphan_edge_with_elided_warning() -> None:
    graph = Graph(
        ops=("traverse",),
        nodes=(Node(path=Path("/a.md"), kind="file", depth=0), Node(path=Path("/b.md"), kind="file", depth=1)),
        edges=(
            EdgeRow(source=Path("/a.md"), target=Path("/b.md"), type="ref"),
            EdgeRow(source=Path("/ghost.md"), target=Path("/a.md"), type="ghost"),
        ),
    )
    structured = _structured(to_call_tool_result(graph, revision=MODERN))
    assert len(structured["nodes"]) == 2 and len(structured["edges"]) == 1
    assert _elided(structured)[0]["data"][_ELIDED] == {"edges": 1}


def test_cut_grants_table_keeps_relabel_report() -> None:
    many_grants = Grants(
        ops=("set_posture",),
        grants=tuple(Grant(principal_id=f"u{i:03d}", path_prefix=f"/p/{i:03d}", level="read") for i in range(40)),
        relabel=RelabelReport(rows=10, statements=2, transactions=1),
    )
    structured = _structured(to_call_tool_result(many_grants, revision=MODERN, budgets=WireBudgets(text=300)))
    assert structured["relabel"] == {"rows": 10, "statements": 2, "transactions": 1}
    assert len(structured["grants"]) < 40
    assert _elided(structured)[0]["data"][_ELIDED]["grants"] == 40 - len(structured["grants"])


@pytest.mark.parametrize(("op", "paths"), [("write", ("/a.txt", "/b.txt")), ("delete", ("/x.txt", "/y.txt"))])
def test_batch_change_summary_reports_elided_rows(op: str, paths: tuple[str, str]) -> None:
    batch = Rows[Change](ops=(op,), rows=[Change(path=Path(p), kind="file") for p in paths])
    structured = _structured(to_call_tool_result(batch, revision=MODERN))
    assert structured["rows"] == []
    assert _elided(structured)[0]["data"][_ELIDED] == {"rows": 2, "first": paths[0]}


# ---------------------------------------------------------------------------
# A search answer loses regions before it loses a file
# ---------------------------------------------------------------------------


def _ranked(
    files: int, held: int, *, preview: int = 700, content: int = 0, count: int | None = None, errors: int = 0
) -> Ranking:
    """*files* hits of *held* regions each, best first, the scores of one file running between those of others."""
    rows: list[SearchHit] = []
    for file in range(files):
        top = 1.0 - file * 0.01
        regions = tuple(
            SearchRegion(
                start=10 * place + 1,
                end=10 * place + 9,
                score=round(top - place * (0.1 + 0.013 * (file % 3)), 6),
                content="c" * content or None,
                preview=f"r{file}.{place} ".ljust(preview, "w"),
                preview_start=10 * place + 1,
                preview_end=10 * place + 1,
            )
            for place in range(held)
        )
        rows.append(SearchHit(path=Path(f"/f{file:03}.md"), score=top, regions=regions, region_count=count))
    return Ranking(
        ops=("search",), rows=rows, errors=[classified(ErrorKind.truncated, detail=f"n{at}") for at in range(errors)]
    )


@pytest.fixture
def fits(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The regions held by the answer of every fit a reply makes."""
    seen: list[int] = []
    real = vfs.mcp.reply.fit_result

    def counted(answer: Any, **kwargs: Any) -> Any:
        seen.append(sum(len(row.regions) for row in answer.rows))
        return real(answer, **kwargs)

    monkeypatch.setattr(vfs.mcp.reply, "fit_result", counted)
    return seen


def _locators(text: str) -> list[str]:
    return re.findall(r"^/f\d+\.md:\d+-\d+$", text, flags=re.MULTILINE)


def _spans(structured: dict[str, Any]) -> list[str]:
    return [
        f"{row['path']}:{region['start']}-{region['end']}" for row in structured["rows"] for region in row["regions"]
    ]


def test_a_search_reply_loses_regions_before_a_file(fits: list[int]) -> None:
    """Guards: a file left out of a reply that could have left out regions, and a loss the reply does not say."""
    answer = _ranked(10, 6, count=6)
    reply = to_call_tool_result(answer, revision=MODERN)
    text, structured = _text(reply), _structured(reply)
    assert len(text) <= RENDER_CHARACTER_BUDGET and _MARKER.search(text) is None
    assert [row["path"] for row in structured["rows"]] == [str(row.path) for row in answer.rows]
    held = [[region["score"] for region in row["regions"]] for row in structured["rows"]]
    whole = [[region.score for region in row.regions] for row in answer.rows]
    assert 10 < sum(map(len, held)) < 60 and all(
        all_of[: len(kept)] == kept for all_of, kept in zip(whole, held, strict=True)
    )
    lost = [score for all_of, kept in zip(whole, held, strict=True) for score in all_of[len(kept) :]]
    assert max(lost) <= min(score for kept in held for score in kept[1:])
    assert _locators(text) == _spans(structured)
    headers = [line for line in text.split("\n") if "#" in line]
    assert headers == [
        f"{row.path}  #{at}" + (f"  regions={len(kept)}/6" if len(kept) < 6 else "")
        for at, (row, kept) in enumerate(zip(answer.rows, held, strict=True), start=1)
    ]
    [warning] = _elided(structured)
    assert warning["data"][_ELIDED] == {"regions": 60 - sum(map(len, held))}
    assert "limit" not in warning["message"]
    assert 1 < len(fits) <= 4 and fits == sorted(fits, reverse=True)
    assert sum(len(row.regions) for row in answer.rows) == 60
    # The second fit's total is the first's by how far its text ran past the budget, not half of it.
    assert fits[:2] == [60, 45]


@pytest.mark.parametrize("payload_bytes", [8_338, 8_459, 8_488, 8_781, 8_888])
def test_a_shortened_search_reply_reserves_room_for_its_count_of_regions(payload_bytes: int) -> None:
    """Guards: a structured answer past its byte budget by the warning's count of the regions left out."""
    answer = _ranked(40, 6, preview=20, content=200, count=6).model_copy(
        update={"legs": {"lexical": "y" * 300}, "lexical_stats": {"n_docs": 3}}
    )
    reply = to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(payload_bytes=payload_bytes))
    structured = _structured(reply)
    assert _compact_size(structured) <= payload_bytes
    assert any("regions" in warning["data"][_ELIDED] for warning in _elided(structured))


def test_files_leave_from_the_end_only_when_one_region_each_does_not_fit() -> None:
    answer = _ranked(100, 3, count=3)
    reply = to_call_tool_result(answer, revision=MODERN)
    text, structured = _text(reply), _structured(reply)
    kept = [row["path"] for row in structured["rows"]]
    assert 0 < len(kept) < 100 and kept == [str(row.path) for row in answer.rows[: len(kept)]]
    assert all(len(row["regions"]) == 1 for row in structured["rows"])
    assert _marker_counts(text)[1] == 100 - len(kept)
    [warning] = _elided(structured)
    assert warning["data"][_ELIDED] == {
        "rows": 100 - len(kept),
        "first": f"/f{len(kept):03}.md",
        "regions": 2 * len(kept),
    }


@pytest.mark.parametrize("revision", ["2025-11-25", "2024-11-05"])
def test_a_search_reply_that_fits_is_fitted_once(fits: list[int], revision: Revision) -> None:
    answer = _ranked(10, 3, count=3)
    reply = to_call_tool_result(answer, revision=revision)
    assert fits == [30] and _text(reply) == str(answer)


def test_the_byte_budget_shortens_a_reply_whose_text_draws_no_regions() -> None:
    """Guards: a file left out for the bytes of regions the text never showed, or a loss nothing says."""
    answer = _ranked(10, 6, preview=100, content=600, count=6)
    budgets = WireBudgets(payload_bytes=20_000)
    reply = to_call_tool_result(answer, revision=MODERN, projection=("path", "score"), budgets=budgets)
    structured = _structured(reply)
    held = sum(len(row["regions"]) for row in structured["rows"])
    assert len(structured["rows"]) == 10 and 10 <= held < 60
    assert _compact_size(structured) <= 20_000
    assert _text(reply) == answer.to_str(projection=("path", "score"))
    [warning] = _elided(structured)
    assert warning["data"][_ELIDED] == {"regions": 60 - held}


def test_a_shortened_hit_with_no_count_is_given_the_number_it_held() -> None:
    reply = to_call_tool_result(_ranked(10, 6), revision=MODERN)
    rows = _structured(reply)["rows"]
    cut = [row for row in rows if len(row["regions"]) < 6]
    assert cut and all(row["region_count"] == 6 and "region_count" in row["populated"] for row in cut)
    assert all(row.get("region_count") is None for row in rows if len(row["regions"]) == 6)
    assert _text(reply).count("/6\n") == len(cut)


def test_a_text_only_reply_is_shortened_the_same_way(fits: list[int]) -> None:
    answer = _ranked(10, 6, count=6)
    modern, fitted = to_call_tool_result(answer, revision=MODERN), len(fits)
    older = to_call_tool_result(answer, revision="2024-11-05")
    assert older.structured_content is None
    assert _text(older) == _text(modern) and len(fits) == 2 * fitted


@pytest.mark.parametrize("revision", ["2025-11-25", "2024-11-05"])
def test_a_text_that_draws_no_regions_is_fitted_once(fits: list[int], revision: Revision) -> None:
    """Guards: regions taken from an answer whose text is as long without them."""
    answer = _ranked(1_500, 2, preview=10)
    reply = to_call_tool_result(answer, revision=revision, projection=("path", "score"))
    assert len(fits) == 1 and _marker_counts(_text(reply))[1] > 0
    if (structured := reply.structured_content) is not None:
        assert all(len(row["regions"]) == 2 for row in structured["rows"])
        assert "regions" not in _elided(structured)[0]["data"][_ELIDED]


def test_a_table_on_a_text_only_revision_is_not_shortened(fits: list[int]) -> None:
    """Guards: regions gone from a table, which has no header to count them on and no record beside it."""
    answer = _ranked(200, 40, preview=10)
    projection = ("path", "size_bytes", "regions")
    older = to_call_tool_result(answer, revision="2024-11-05", projection=projection)
    assert len(fits) == 1 and _marker_counts(_text(older))[1] > 0
    assert "391-399" in _text(older)
    modern = _structured(to_call_tool_result(answer, revision=MODERN, projection=projection))
    assert len(fits) > 2 and len(modern["rows"]) == 200
    assert _elided(modern)[0]["data"][_ELIDED].keys() == {"regions"}


def test_a_shortened_search_reply_keeps_both_budgets_beside_its_errors() -> None:
    """Guards: a later fit given the bytes the errors already took, or the text's room for them."""
    answer = _ranked(10, 30, content=2_000, count=30, errors=30)
    for payload_bytes in (40_000, 120_000):
        reply = to_call_tool_result(answer, revision=MODERN, budgets=WireBudgets(payload_bytes=payload_bytes))
        text, structured = _text(reply), _structured(reply)
        assert len(text) <= RENDER_CHARACTER_BUDGET and _compact_size(structured) <= payload_bytes
        assert len(structured["rows"]) == 10 and _locators(text) == _spans(structured)


# ---------------------------------------------------------------------------
# Payload byte budget and byte-free structured projection
# ---------------------------------------------------------------------------


def test_payload_byte_budget_cuts_large_unprojected_rows() -> None:
    big_rows = [EntryRow(path=Path(f"/f{i}.txt"), kind="file", content="x" * 1_500_000) for i in range(4)]
    reply = to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=big_rows), revision=MODERN)
    structured = _structured(reply)
    assert _compact_size(structured) <= PAYLOAD_BYTE_BUDGET
    assert len(structured["rows"]) == 2
    assert [line for line in _text(reply).split("\n") if line.startswith("/f")] == ["/f0.txt", "/f1.txt"]
    assert _elided(structured)[0]["data"][_ELIDED] == {"rows": 2, "first": "/f2.txt"}


def test_payload_byte_budget_bounds_escape_heavy_row_content() -> None:
    esc_rows = [EntryRow(path=Path(f"/e{i}.txt"), kind="file", content="\x01" * 1_000) for i in range(4)]
    reply = to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=esc_rows), revision=MODERN, budgets=_TIGHT_PAYLOAD)
    assert _compact_size(_structured(reply)) <= MIN_PAYLOAD_BYTE_BUDGET
    assert len(_structured(reply)["rows"]) < 4


def test_payload_byte_budget_drops_oversized_open_extras_in_sorted_order() -> None:
    answer = Outcome(ops=("holds",), a_small="ok", b_huge="x" * 20_000, c_small="ok2")
    structured = _structured(to_call_tool_result(answer, revision=MODERN, budgets=_TIGHT_PAYLOAD))
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET
    assert structured["a_small"] == "ok" and structured["c_small"] == "ok2" and "b_huge" not in structured
    assert _elided(structured)[0]["data"][_ELIDED] == {"extras": 1}


def test_payload_byte_budget_truncates_oversized_run_statuses() -> None:
    many_statuses = tuple((0,) * 200 for _ in range(100))
    structured = _structured(
        to_call_tool_result(
            Run(ops=("cli",), stdout="hi\n", statuses=many_statuses),
            revision=MODERN,
            budgets=_TIGHT_PAYLOAD,
        )
    )
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET
    assert _elided(structured)[0]["data"][_ELIDED]["statuses"] == 100 - len(structured["statuses"])


def test_payload_byte_budget_elides_oversized_ranking_lexical_stats() -> None:
    ranked = Ranking(
        ops=("search",),
        rows=[SearchHit(path=Path("/a.md"), score=0.9)],
        legs={"lexical": {"hits": 1}},
        lexical_stats={"terms": {f"t{i}": i for i in range(2_000)}},
    )
    structured = _structured(to_call_tool_result(ranked, revision=MODERN, budgets=_TIGHT_PAYLOAD))
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET
    assert "legs" in structured and "lexical_stats" not in structured
    assert _elided(structured)[0]["data"][_ELIDED] == {"extras": 1}


def test_structured_row_strips_binary_data_field() -> None:
    structured = _structured(to_call_tool_result(_byte_bearing_answer(), revision=MODERN))
    assert "data" not in structured["rows"][0]
    assert "data" not in structured["rows"][0].get("populated", [])


def test_structured_error_data_replaces_bytes_with_placeholder() -> None:
    structured = _structured(to_call_tool_result(_byte_bearing_answer(), revision=MODERN))
    assert structured["errors"][0]["data"] == {"raw": "[bytes 2B]"}


def test_structured_extra_replaces_bytearray_with_placeholder() -> None:
    structured = _structured(to_call_tool_result(_byte_bearing_answer(), revision=MODERN))
    assert structured["extra_buf"] == "[bytes 1B]"


def test_structured_raw_blocks_strip_binary_payloads() -> None:
    blocks = _structured(to_call_tool_result(_byte_bearing_answer(), revision=MODERN))["vfs.blocks"]
    assert blocks["1"] == {"type": "image", "mimeType": "image/png"}
    assert blocks["2"] == {"type": "audio", "mimeType": "audio/wav"}
    assert blocks["3"] == {"type": "resource", "resource": {"uri": "vfs:///a", "mimeType": "text/plain"}}
    assert blocks["4"] == {"type": "text", "text": "keep"}


# ---------------------------------------------------------------------------
# Wire error folding, byte degradation, and text clipping
# ---------------------------------------------------------------------------


def test_ten_thousand_same_kind_warnings_roll_up_without_sources_list() -> None:
    same_kind = [
        classified(ErrorKind.not_found, source=Path(f"/m{i:05d}"), severity=Severity.warning) for i in range(10_000)
    ]
    answer = _listing(2, same_kind)
    reply = to_call_tool_result(answer, revision=MODERN)
    structured = _structured(reply)
    assert len(structured["errors"]) == 2
    assert structured["errors"][1]["data"] == {"vfs.rollup": {"count": 9_999}}
    assert _text(reply) == answer.to_str(budget=32_768, max_errors=100)


def test_many_warning_kinds_text_matches_to_str_error_budget() -> None:
    fifty = [ResultError(kind=f"vfs.custom_{i % 50}", message=f"m{i}", severity=Severity.warning) for i in range(150)]
    answer = _listing(2, fifty)
    assert _text(to_call_tool_result(answer, revision=MODERN)) == answer.to_str(budget=32_768, max_errors=100)


def test_ten_thousand_distinct_error_kinds_conserve_total_count() -> None:
    ten_k = [
        ResultError(
            kind=f"vfs.k{i:05d}",
            message=f"err {i}",
            severity=Severity.error if i % 3 == 0 else Severity.warning if i % 3 == 1 else Severity.info,
        )
        for i in range(10_000)
    ]
    reply = to_call_tool_result(Outcome(errors=ten_k), revision=MODERN)
    structured = _structured(reply)
    assert len(structured["errors"]) <= 103
    assert len(_text(reply)) <= RENDER_CHARACTER_BUDGET
    assert reply.is_error is True and structured["success"] is False
    assert _counted_errors(structured["errors"]) == 10_000


def test_oversized_fatal_error_message_clips_to_text_budget_with_ellipsis() -> None:
    huge_err = ResultError(kind=ErrorKind.internal, message="Z" * 40_000, severity=Severity.error)
    reply = to_call_tool_result(Outcome(errors=[huge_err]), revision=MODERN)
    assert len(_text(reply)) == RENDER_CHARACTER_BUDGET and _text(reply).endswith("…")
    assert reply.is_error is True and _structured(reply)["success"] is False


def test_tight_text_budget_clips_multiple_errors_with_truncation_footer() -> None:
    many_distinct = [
        ResultError(kind=f"vfs.d{i}", message=f"detail message number {i}", severity=Severity.error) for i in range(20)
    ]
    reply = to_call_tool_result(Outcome(errors=many_distinct), revision=MODERN, budgets=WireBudgets(text=500))
    text = _text(reply)
    assert len(text) <= 500
    assert "[errors truncated:" in text and "omitted]" in text
    assert len(_structured(reply)["errors"]) == 20
    assert reply.is_error == (not _structured(reply)["success"])


def test_error_byte_budget_strips_oversized_error_data() -> None:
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
    structured = _structured(
        to_call_tool_result(Outcome(errors=[with_rollup, without_rollup]), revision=MODERN, budgets=_TIGHT_PAYLOAD)
    )
    assert structured["errors"][0]["data"] == {"vfs.rollup": {"count": 5}}
    assert "data" not in structured["errors"][1]
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET


def test_error_byte_budget_clips_oversized_error_message() -> None:
    huge_msg = ResultError(kind="vfs.e3", message="M" * 9_500, severity=Severity.error)
    structured = _structured(to_call_tool_result(Outcome(errors=[huge_msg]), revision=MODERN, budgets=_TIGHT_PAYLOAD))
    assert structured["errors"][0]["message"].endswith("…")
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET


def test_error_byte_budget_folds_overflow_errors_into_summary_groups() -> None:
    many_big = [
        ResultError(
            kind=f"vfs.k{i}",
            message="B" * 1_100,
            severity=Severity.error if i % 3 == 0 else Severity.warning if i % 3 == 1 else Severity.info,
            data={"vfs.rollup": {"count": 4}} if i == 10 else None,
        )
        for i in range(15)
    ]
    structured = _structured(to_call_tool_result(Outcome(errors=many_big), revision=MODERN, budgets=_TIGHT_PAYLOAD))
    assert any(
        e["kind"] == ErrorKind.truncated and "groups" in (e.get("data") or {}).get("vfs.rollup", {})
        for e in structured["errors"]
    )
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET


def test_error_byte_budget_folds_overflow_error_with_empty_message() -> None:
    filler = [ResultError(kind=f"vfs.f{i}", message="F" * 1_200, severity=Severity.warning) for i in range(6)]
    long_path = Path("/" + "/".join(["p" * 100] * 8))
    empty_msg = ResultError(kind="vfs.empty", message="", severity=Severity.info, path=long_path)
    structured = _structured(
        to_call_tool_result(Outcome(errors=[*filler, empty_msg]), revision=MODERN, budgets=_TIGHT_PAYLOAD)
    )
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET


def test_error_text_clipping_keeps_first_line_with_severity_footer() -> None:
    text = _text(to_call_tool_result(_mixed_severity_errors(), revision=MODERN, budgets=WireBudgets(text=70)))
    assert len(text) <= 70 and "warning" in text and "info" in text


def test_error_text_clipping_falls_back_to_footer_only_when_first_line_overflows() -> None:
    text = _text(to_call_tool_result(_mixed_severity_errors(), revision=MODERN, budgets=WireBudgets(text=47)))
    assert len(text) <= 47 and text.startswith("[errors truncated:")


@pytest.mark.parametrize(("budget", "expected_len"), [(10, 10), (1, 1)])
def test_error_text_clipping_truncates_footer_with_ellipsis_below_footer_width(budget: int, expected_len: int) -> None:
    text = _text(to_call_tool_result(_mixed_severity_errors(), revision=MODERN, budgets=WireBudgets(text=budget)))
    assert len(text) == expected_len and text.endswith("…")


# ---------------------------------------------------------------------------
# Subclass byte refits, extras sanitization, and adversarial boundaries
# ---------------------------------------------------------------------------


def test_escape_heavy_run_refits_streams_within_payload_byte_budget() -> None:
    esc_lines = "\n".join("\x00" * 40 for _ in range(100)) + "\n"
    esc_run = Run(ops=("cli",), stdout=esc_lines, stderr="err", exit_code=0)
    structured = _structured(to_call_tool_result(esc_run, revision=MODERN, budgets=_TIGHT_PAYLOAD))
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET
    assert _elided(structured)[0]["data"][_ELIDED]["characters"] > 0
    assert esc_run.stdout.startswith(structured["stdout"])


def test_graph_byte_budget_cut_elides_nodes_with_matching_edges() -> None:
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
    structured = _structured(
        to_call_tool_result(Graph(ops=("traverse",), nodes=nodes, edges=edges), revision=MODERN, budgets=_TIGHT_PAYLOAD)
    )
    assert len(structured["nodes"]) < 15
    assert _elided(structured)[0]["data"][_ELIDED]["nodes"] == 15 - len(structured["nodes"])
    assert _elided(structured)[0]["data"][_ELIDED]["edges"] == 14 - len(structured["edges"])


def test_grants_byte_budget_cut_elides_grants_list() -> None:
    grants = tuple(Grant(principal_id=f"u{i:03d}", path_prefix=f"/{'p' * 300}/{i}", level="read") for i in range(40))
    structured = _structured(
        to_call_tool_result(Grants(ops=("grants",), grants=grants), revision=MODERN, budgets=_TIGHT_PAYLOAD)
    )
    assert len(structured["grants"]) < 40
    assert _elided(structured)[0]["data"][_ELIDED]["grants"] == 40 - len(structured["grants"])


def test_grants_byte_budget_cut_elides_members_list() -> None:
    members = tuple(Membership(group_id=f"group:{'g' * 300}", principal_id=f"u{i:03d}") for i in range(40))
    structured = _structured(
        to_call_tool_result(Grants(ops=("members",), members=members), revision=MODERN, budgets=_TIGHT_PAYLOAD)
    )
    assert len(structured["members"]) < 40
    assert _elided(structured)[0]["data"][_ELIDED]["members"] == 40 - len(structured["members"])


def test_maintenance_structured_content_carries_populated_reports() -> None:
    maint = Maintenance(
        ops=("rebuild",),
        rendering=RenderingReport(rendered=2, failed=0, cached=1),
        embedding=EmbeddingReport(model="test-embed", embedded=3, cached=0),
    )
    structured = _structured(to_call_tool_result(maint, revision=MODERN))
    assert structured["rendering"]["rendered"] == 2
    assert structured["embedding"]["embedded"] == 3


def test_non_finite_floats_in_extras_serialize_as_null() -> None:
    odd_extra = Outcome.model_validate({"ops": ["noop"], "errors": [], "x_floats": [1.5, float("nan"), float("inf")]})
    structured = _structured(to_call_tool_result(odd_extra, revision=MODERN))
    assert structured["x_floats"] == [1.5, None, None]


def test_non_mapping_vfs_blocks_extra_passes_through_unchanged() -> None:
    odd_extra = Outcome.model_validate({"ops": ["noop"], "errors": [], "vfs.blocks": "not-a-mapping"})
    structured = _structured(to_call_tool_result(odd_extra, revision=MODERN))
    assert structured["vfs.blocks"] == "not-a-mapping"


def test_mixed_mapping_vfs_blocks_preserves_non_dict_entries() -> None:
    mixed_blocks = Outcome.model_validate(
        {"ops": ["noop"], "errors": [], "vfs.blocks": {"raw": "plain", "txt": {"type": "text", "text": "hi"}}}
    )
    structured = _structured(to_call_tool_result(mixed_blocks, revision=MODERN))
    assert structured["vfs.blocks"] == {"raw": "plain", "txt": {"type": "text", "text": "hi"}}


def test_multibyte_utf8_paths_stay_within_payload_byte_budget_on_rows() -> None:
    ascii_path, emoji_path, quote_path = _multibyte_paths()
    rows = [EntryRow(path=Path(f"/fill/item_{i:02d}.txt"), kind="file", content="c" * 600) for i in range(12)] + [
        EntryRow(path=ascii_path, kind="file", content="a" * 600),
        EntryRow(path=emoji_path, kind="file", content="e" * 600),
        EntryRow(path=quote_path, kind="file", content="q" * 600),
    ]
    structured = _structured(
        to_call_tool_result(
            Rows[EntryRow](ops=("ls",), rows=rows), revision=MODERN, pageable=True, budgets=_TIGHT_PAYLOAD
        )
    )
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET


def test_multibyte_utf8_paths_stay_within_payload_byte_budget_on_graph() -> None:
    ascii_path, emoji_path, _ = _multibyte_paths()
    nodes = (
        Node(path=Path("/g/root.md"), kind="file", depth=0, content="r" * 600),
        *[Node(path=Path(f"/g/n_{i:02d}.md"), kind="file", depth=1, content="x" * 700) for i in range(10)],
        Node(path=ascii_path, kind="file", depth=1, content="a" * 700),
        Node(path=emoji_path, kind="file", depth=1, content="e" * 700),
    )
    edges = tuple(EdgeRow(source=nodes[0].path, target=n.path, type="ref") for n in nodes[1:])
    structured = _structured(
        to_call_tool_result(Graph(ops=("traverse",), nodes=nodes, edges=edges), revision=MODERN, budgets=_TIGHT_PAYLOAD)
    )
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET


def test_three_severity_error_overflow_conserves_counts_for_all_groups() -> None:
    distinct_300 = [
        ResultError(
            kind=f"vfs.kind_{i:03d}",
            message="E" * 200,
            severity=Severity.error if i < 100 else Severity.warning if i < 200 else Severity.info,
        )
        for i in range(300)
    ]
    structured = _structured(to_call_tool_result(Outcome(errors=distinct_300), revision=MODERN, budgets=_TIGHT_PAYLOAD))
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET
    assert _counted_errors(structured["errors"]) == 300
    assert _counted_error_groups(structured["errors"]) == 300


def test_hostile_rollup_counts_preserve_fatal_verdict_without_negative_counts() -> None:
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
    structured = _structured(
        to_call_tool_result(
            Outcome(errors=[*hostile_pad, hostile_zero, hostile_neg]), revision=MODERN, budgets=_TIGHT_PAYLOAD
        )
    )
    assert structured["success"] is False and len(structured["errors"]) > 0
    assert all("-5" not in e["message"] and "0 more" not in e["message"] for e in structured["errors"])
    assert any(e["severity"] == "error" for e in structured["errors"])


def _overflow_warning_cases() -> list[tuple[str, Callable[[], Outcome], int]]:
    big_warn = ResultError(kind=ErrorKind.unavailable, message="W" * 40_000, severity=Severity.warning)
    near_warn = ResultError(kind=ErrorKind.unavailable, message="W" * 32_730, severity=Severity.warning)
    return [
        ("ls_default", lambda: _listing(50, [big_warn]), RENDER_CHARACTER_BUDGET),
        ("ls_tiny", lambda: _listing(50, [big_warn]), 20),
        (
            "graph",
            lambda: Graph(
                ops=("traverse",), nodes=(Node(path=Path("/a.md"), kind="file", depth=0),), errors=[big_warn]
            ),
            RENDER_CHARACTER_BUDGET,
        ),
        (
            "grants",
            lambda: Grants(
                ops=("grants",),
                grants=(Grant(principal_id="ada", path_prefix="/docs", level="read"),),
                errors=[big_warn],
            ),
            RENDER_CHARACTER_BUDGET,
        ),
        (
            "write_default",
            lambda: Rows[Change](
                ops=("write",), rows=[Change(path=Path("/a.txt"), kind="file", status="created")], errors=[near_warn]
            ),
            RENDER_CHARACTER_BUDGET,
        ),
        (
            "write_tiny",
            lambda: Rows[Change](
                ops=("write",), rows=[Change(path=Path("/a.txt"), kind="file", status="created")], errors=[near_warn]
            ),
            5,
        ),
        (
            "run_long",
            lambda: Run(ops=("cli",), stdout="a\n" * 200, exit_code=1, errors=[near_warn]),
            RENDER_CHARACTER_BUDGET,
        ),
        (
            "run_short",
            lambda: Run(ops=("cli",), stdout="ok\n", exit_code=0, errors=[near_warn]),
            RENDER_CHARACTER_BUDGET,
        ),
    ]


@pytest.mark.parametrize(
    ("case_id", "answer_factory", "text_budget"),
    _overflow_warning_cases(),
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_hard_text_budget_holds_when_errors_fill_budget(
    case_id: str,
    answer_factory: Callable[[], Outcome],
    text_budget: int,
) -> None:
    reply = to_call_tool_result(answer_factory(), revision=MODERN, budgets=WireBudgets(text=text_budget))
    assert len(_text(reply)) <= text_budget, case_id


def test_escape_heavy_run_with_huge_warning_respects_both_budgets() -> None:
    run_esc_warn = Run(
        ops=("cli",),
        stdout="\n".join("\x01" * 40 for _ in range(80)) + "\n",
        exit_code=1,
        errors=[ResultError(kind=ErrorKind.unavailable, message="W" * 30_000, severity=Severity.warning)],
    )
    reply = to_call_tool_result(run_esc_warn, revision=MODERN, budgets=_TIGHT_PAYLOAD)
    assert len(_text(reply)) <= RENDER_CHARACTER_BUDGET
    assert _compact_size(_structured(reply)) <= MIN_PAYLOAD_BYTE_BUDGET


def test_stray_bytes_in_result_error_extra_serialize_as_placeholder() -> None:
    err_extra_bytes = ResultError(kind="vfs.x", message="boom", extra_bin=b"\xff\xfe")
    structured = _structured(to_call_tool_result(Outcome(ops=("ls",), errors=[err_extra_bytes]), revision=MODERN))
    assert structured["errors"][0]["extra_bin"] == "[bytes 2B]"


def test_pydantic_serializable_extras_serialize_cleanly() -> None:
    rich_extra = Outcome(
        ops=("noop",),
        ts=datetime(2026, 12, 10, tzinfo=UTC),
        tags={"a", "b"},
        proxy=MappingProxyType({"k": 1}),
    )
    structured = _structured(to_call_tool_result(rich_extra, revision=MODERN))
    assert structured["ts"] == "2026-12-10T00:00:00Z"
    assert sorted(structured["tags"]) == ["a", "b"]
    assert structured["proxy"] == {"k": 1}


def test_maintenance_oversized_embedding_model_clips_to_payload_byte_budget() -> None:
    huge_maint = Maintenance(ops=("rebuild",), embedding=EmbeddingReport(model="m" * 10_000))
    structured = _structured(to_call_tool_result(huge_maint, revision=MODERN, budgets=_TIGHT_PAYLOAD))
    assert _compact_size(structured) <= MIN_PAYLOAD_BYTE_BUDGET
    assert structured["embedding"]["model"].endswith("…")


# ---------------------------------------------------------------------------
# Inline media blocks, media budgets, legacy downgrades, and terminal_row
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("revision", sorted(STRUCTURED_REVISIONS))
def test_inline_media_block_classification_on_structured_revision(revision: Revision) -> None:
    rows = _mixed_media_rows()
    reply = to_call_tool_result(Rows[EntryRow](ops=("read",), rows=rows), revision=revision)
    wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
    methods.serialize_server_result("tools/call", revision, wire)
    assert isinstance(reply.content[0], mcp_types.TextContent)
    assert [type(b) for b in reply.content[1:]] == [
        mcp_types.ImageContent,
        mcp_types.ImageContent,
        mcp_types.AudioContent,
        mcp_types.ImageContent,
    ]
    assert render_placeholder(rows[9]) in reply.content[0].text
    assert render_placeholder(rows[10]) in reply.content[0].text
    assert not any(isinstance(b, mcp_types.ResourceLink) for b in reply.content)
    assert all("data" not in r for r in _structured(reply)["rows"])


def test_inline_media_blocks_use_standard_padded_base64_with_meta() -> None:
    reply = to_call_tool_result(Rows[EntryRow](ops=("read",), rows=_mixed_media_rows()), revision=MODERN)
    png_b, webp_b, mp3_b, run_png_b = reply.content[1:]

    assert isinstance(png_b, mcp_types.ImageContent)
    assert png_b.data == "+/8=" and base64.b64decode(png_b.data, validate=True) == b"\xfb\xff"
    assert png_b.mime_type == "IMAGE/PNG; q=1"
    assert png_b.meta == {"dev.vfs/path": "/pic.png", "dev.vfs/version": 3}

    assert isinstance(webp_b, mcp_types.ImageContent)
    assert webp_b.data == "" and webp_b.meta == {"dev.vfs/path": "/empty.webp"}

    assert isinstance(mp3_b, mcp_types.AudioContent)
    assert mp3_b.data == "+/8=" and mp3_b.mime_type == "audio/mpeg; rate=44100"
    assert mp3_b.meta == {"dev.vfs/path": "/clip.mp3", "dev.vfs/version": 2}

    assert isinstance(run_png_b, mcp_types.ImageContent)
    assert run_png_b.meta == {"dev.vfs/path": "/.vfs/run/1/out.png", "dev.vfs/version": 1}


def test_duplicate_binary_paths_stamp_row_index_in_meta() -> None:
    dup = Rows[EntryRow](
        ops=("read",),
        rows=[
            _bin_row("/dup.png", data=b"\x01", version=1),
            _bin_row("/dup.png", data=b"\x02", version=2),
        ],
    )
    reply = to_call_tool_result(dup, revision=MODERN)
    assert [b.meta for b in reply.content[1:]] == [
        {"dev.vfs/path": "/dup.png", "dev.vfs/version": 1, "dev.vfs/row": 0},
        {"dev.vfs/path": "/dup.png", "dev.vfs/version": 2, "dev.vfs/row": 1},
    ]


def test_edge_change_rows_emit_no_media_blocks() -> None:
    ec = Rows[EdgeChange](
        ops=("mkedge",),
        rows=[
            EdgeChange(path=Path("/a.png"), source=Path("/a.png"), target=Path("/b.png"), type="ref", status="created")
        ],
    )
    assert len(to_call_tool_result(ec, revision=MODERN).content) == 1


def test_graph_nodes_emit_no_media_blocks() -> None:
    gr = Graph(ops=("traverse",), nodes=(Node(path=Path("/a.png"), kind="file", depth=0, data=b"\x01"),))
    assert len(to_call_tool_result(gr, revision=MODERN).content) == 1


def test_first_fit_media_budgets_skip_over_budget_blocks_without_encoding(monkeypatch: pytest.MonkeyPatch) -> None:
    m = MEDIA_BLOCK_BYTE_BUDGET
    sizes = [m + 1, m, m, m, m - 3, 4, 3]
    rows = [_bin_row(f"/img/{i}.png", data=b"a" * sz, size_bytes=sz, version=1) for i, sz in enumerate(sizes)]

    encode_calls = 0
    real_b64 = base64.b64encode

    def spy_b64(buf: bytes) -> bytes:
        nonlocal encode_calls
        encode_calls += 1
        return real_b64(buf)

    monkeypatch.setattr(vfs.mcp.reply.base64, "b64encode", spy_b64)
    reply = to_call_tool_result(Rows[EntryRow](ops=("read",), rows=rows), revision=MODERN)
    assert encode_calls == 5
    imgs = [b for b in reply.content[1:] if isinstance(b, mcp_types.ImageContent)]
    assert len(imgs) == 5
    assert not any(isinstance(b, mcp_types.ResourceLink) for b in reply.content)
    assert render_placeholder(rows[0]) in _first_text(reply)
    assert render_placeholder(rows[5]) in _first_text(reply)
    assert _elided(_structured(reply))[0]["data"][_ELIDED] == {"media": 2}


def test_ten_thousand_image_listing_caps_inline_blocks_to_media_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    encode_calls = 0
    real_b64 = base64.b64encode

    def spy_b64(buf: bytes) -> bytes:
        nonlocal encode_calls
        encode_calls += 1
        return real_b64(buf)

    monkeypatch.setattr(vfs.mcp.reply.base64, "b64encode", spy_b64)
    big_rows = [_bin_row(f"/b/{i:05d}.png", data=b"x", size_bytes=1, version=1) for i in range(10_000)]
    reply = to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=big_rows), revision=MODERN)
    assert encode_calls == 8
    assert sum(isinstance(b, mcp_types.ImageContent) for b in reply.content[1:]) == 8
    assert not any(isinstance(b, mcp_types.ResourceLink) for b in reply.content)
    structured = _structured(reply)
    assert set(_elided(structured)[0]["data"][_ELIDED]) == {"rows", "first", "media"}
    assert _compact_size(structured) <= PAYLOAD_BYTE_BUDGET


@pytest.mark.parametrize(
    "zero_budgets",
    [
        WireBudgets(media_blocks=0),
        WireBudgets(media_block_bytes=0),
        WireBudgets(media_bytes=0),
    ],
)
def test_zero_media_budget_disables_even_empty_inline_images(zero_budgets: WireBudgets) -> None:
    empty_img = Rows[EntryRow](
        ops=("read",), rows=[_bin_row("/z.webp", mime_type="image/webp", data=b"", size_bytes=0)]
    )
    reply = to_call_tool_result(empty_img, revision=MODERN, budgets=zero_budgets)
    assert len(reply.content) == 1
    assert _elided(_structured(reply))[0]["data"][_ELIDED] == {"media": 1}


def test_tight_payload_bytes_caps_media_metadata_allowance() -> None:
    long_mime = f"image/png; note={'m' * 1100}"
    long_imgs = [
        _bin_row(f"/i/p{i:02d}.png", mime_type=long_mime, data=b"x", size_bytes=1, version=1) for i in range(8)
    ]
    reply = to_call_tool_result(
        Rows[EntryRow](ops=("read",), rows=long_imgs),
        revision="2024-11-05",
        budgets=_TIGHT_PAYLOAD,
    )
    assert sum(isinstance(b, mcp_types.ImageContent) for b in reply.content[1:]) < 8


@pytest.mark.parametrize("revision", sorted(TEXT_ONLY_REVISIONS))
@pytest.mark.parametrize(("op", "projection"), [("read", None), ("ls", ("path", "data"))])
def test_legacy_placeholder_arrangements_match_modern_text(
    revision: Revision,
    op: str,
    projection: tuple[str, ...] | None,
) -> None:
    answer = Rows[EntryRow](ops=(op,), rows=_legacy_media_rows())
    modern_text = _first_text(to_call_tool_result(answer, revision=MODERN, projection=projection))
    reply = to_call_tool_result(answer, revision=revision, projection=projection)
    assert reply.structured_content is None
    assert _first_text(reply) == modern_text
    assert [type(b) for b in reply.content[1:]] == [mcp_types.ImageContent, mcp_types.ImageContent]
    assert reply.content[1].meta is None
    wire = reply.model_dump(by_alias=True, mode="json", exclude_none=True)
    methods.serialize_server_result("tools/call", revision, wire)


@pytest.mark.parametrize("revision", sorted(TEXT_ONLY_REVISIONS))
def test_legacy_table_listing_adds_fallback_placeholders_for_non_inlined_media(revision: Revision) -> None:
    rows = _legacy_media_rows()
    reply = to_call_tool_result(
        Rows[EntryRow](ops=("ls",), rows=rows),
        revision=revision,
        projection=("path", "kind"),
        pageable=True,
        budgets=WireBudgets(text=500),
    )
    text = _first_text(reply)
    assert len(text) <= 500
    assert "| path" in text and "| kind |" in text and "| ---" in text
    assert render_placeholder(rows[1]) in text and render_placeholder(rows[2]) in text
    assert render_placeholder(rows[0]) not in text
    assert render_placeholder(rows[3]) not in text


def test_legacy_listing_overflow_images_get_fallback_placeholders() -> None:
    ten_imgs = [_bin_row(f"/p/{i:02d}.png", data=b"x", size_bytes=1, version=1) for i in range(10)]
    reply = to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=ten_imgs), revision="2024-11-05")
    assert sum(isinstance(b, mcp_types.ImageContent) for b in reply.content[1:]) == 8
    assert render_placeholder(ten_imgs[8]) in _first_text(reply)
    assert render_placeholder(ten_imgs[9]) in _first_text(reply)
    assert render_placeholder(ten_imgs[0]) not in _first_text(reply)


def test_legacy_listing_oversized_image_gets_fallback_placeholder() -> None:
    big_img = [_bin_row("/huge.png", data=b"x" * (MEDIA_BLOCK_BYTE_BUDGET + 1), size_bytes=MEDIA_BLOCK_BYTE_BUDGET + 1)]
    reply = to_call_tool_result(Rows[EntryRow](ops=("ls",), rows=big_img), revision="2025-03-26")
    assert len(reply.content) == 1
    assert render_placeholder(big_img[0]) in _first_text(reply)


def test_legacy_listing_run_scoped_image_skips_fallback_placeholder() -> None:
    run_img = [_bin_row("/.vfs/run/1/x.png", data=b"x", size_bytes=1)]
    reply = to_call_tool_result(
        Rows[EntryRow](ops=("ls",), rows=run_img), revision="2024-11-05", budgets=WireBudgets(media_blocks=0)
    )
    assert len(reply.content) == 1
    assert render_placeholder(run_img[0]) not in _first_text(reply)


def test_legacy_unsorted_overflow_listing_keeps_inlined_images_disjoint_from_fallbacks() -> None:
    unsorted_9 = [
        _bin_row("/zzzzzzzzzzzzzzzzzzzzzz00.png", data=b"0", size_bytes=1, version=1),
        *[
            _bin_row(f"/mmmmmmmmmmmmmmmmmmmmmm{i:02d}.png", data=bytes([i]), size_bytes=1, version=1)
            for i in range(1, 8)
        ],
        _bin_row("/aaaaaaaaaaaaaaaaaaaaaa08.png", data=b"8", size_bytes=1, version=1),
    ]
    reply = to_call_tool_result(
        Rows[EntryRow](ops=("ls",), rows=unsorted_9), revision="2024-11-05", budgets=WireBudgets(text=280)
    )
    inlined = {base64.b64decode(b.data) for b in reply.content[1:] if isinstance(b, mcp_types.ImageContent)}
    assert b"8" not in inlined and render_placeholder(unsorted_9[8]) in _first_text(reply)


def test_legacy_knapsack_media_budget_keeps_inlined_images_disjoint_from_fallbacks() -> None:
    knapsack_3 = [
        _bin_row("/zzzzzzzzzzzzzzzzzzzzzz0.png", data=b"0" * 100, size_bytes=100, version=1),
        _bin_row("/a1.png", data=b"1" * 250, size_bytes=250, version=1),
        _bin_row("/b2.png", data=b"2" * 200, size_bytes=200, version=1),
    ]
    reply = to_call_tool_result(
        Rows[EntryRow](ops=("ls",), rows=knapsack_3),
        revision="2024-11-05",
        budgets=WireBudgets(text=170, media_bytes=300),
    )
    text = _first_text(reply)
    inlined = {base64.b64decode(b.data) for b in reply.content[1:] if isinstance(b, mcp_types.ImageContent)}
    assert b"1" * 250 not in inlined and render_placeholder(knapsack_3[1]) in text
    assert b"2" * 200 in inlined and render_placeholder(knapsack_3[2]) not in text


def test_run_terminal_row_attaches_inline_png_on_structured_revision() -> None:
    png_row = _terminal_png_row()
    run_ok = Run(ops=("cli",), stdout=render_placeholder(png_row) + "\n", exit_code=0)
    reply = to_call_tool_result(run_ok, revision=MODERN, terminal_row=png_row)
    assert [type(b) for b in reply.content] == [mcp_types.TextContent, mcp_types.ImageContent]
    img = reply.content[1]
    assert isinstance(img, mcp_types.ImageContent)
    assert img.data == "+/8=" and img.meta == {"dev.vfs/path": "/pixel.png", "dev.vfs/version": 5}


def test_run_terminal_row_omits_meta_on_legacy_revision() -> None:
    png_row = _terminal_png_row()
    run_ok = Run(ops=("cli",), stdout=render_placeholder(png_row) + "\n", exit_code=0)
    reply = to_call_tool_result(run_ok, revision="2024-11-05", terminal_row=png_row)
    assert len(reply.content) == 2 and reply.content[1].meta is None


@pytest.mark.parametrize("revision", [MODERN, "2024-11-05"])
def test_run_terminal_row_data_cleared_video_keeps_placeholder_only(revision: Revision) -> None:
    vid_cleared = _bin_row("/clip.mp4", mime_type="video/mp4", data=None, size_bytes=99_999, version=2)
    run_vid = Run(ops=("cli",), stdout=render_placeholder(vid_cleared) + "\n", exit_code=0)
    reply = to_call_tool_result(run_vid, revision=revision, terminal_row=vid_cleared)
    assert [type(b) for b in reply.content] == [mcp_types.TextContent]


def test_run_terminal_row_omitted_when_stdout_is_truncated() -> None:
    png_row = _terminal_png_row()
    long_run = Run(ops=("cli",), stdout="line\n" * 200 + render_placeholder(png_row) + "\n", exit_code=0)
    reply = to_call_tool_result(long_run, revision=MODERN, budgets=WireBudgets(text=200), terminal_row=png_row)
    assert len(reply.content) == 1


def test_run_terminal_row_elides_image_under_zero_media_blocks() -> None:
    png_row = _terminal_png_row()
    run_ok = Run(ops=("cli",), stdout=render_placeholder(png_row) + "\n", exit_code=0)
    reply = to_call_tool_result(run_ok, revision=MODERN, budgets=WireBudgets(media_blocks=0), terminal_row=png_row)
    assert [type(b) for b in reply.content] == [mcp_types.TextContent]
    assert render_placeholder(png_row) in _first_text(reply)
    assert _elided(_structured(reply))[0]["data"][_ELIDED] == {"media": 1}
