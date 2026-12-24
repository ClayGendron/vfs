"""Tests for the Rows envelope: row access, algebra, rebasing, the wire."""

from __future__ import annotations

import base64
import json
import math
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

import vfs
import vfs.result_errors
import vfs.results.envelope
import vfs.results.kinds
from tests.support.vids import vid_in
from vfs.models import Change, Entry, EntryRow, GrepHit, GrepLine, Row, SearchHit, SearchRegion
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import ErrorKind, Outcome, Ranking, ResultError, Rows, Severity, refused, stale_vid, wrong_kind
from vfs.storage.backends.memory import InMemoryStorage


def grep_hit(path: str, **kwargs: Any) -> GrepHit:
    return GrepHit(path=Path(path), **kwargs)


def search_hit(path: str, score: float, **kwargs: Any) -> SearchHit:
    return SearchHit(path=Path(path), score=score, **kwargs)


def entry(path: str, **kwargs: Any) -> EntryRow:
    return EntryRow(path=Path(path), **kwargs)


# ---------------------------------------------------------------------------
# Structured errors
# ---------------------------------------------------------------------------


class TestResultError:
    def test_kind_serializes_to_namespaced_value(self) -> None:
        err = ResultError(kind=ErrorKind.not_found, message="no such path", path=Path("/a/b.md"))
        assert err.model_dump(mode="json")["kind"] == "vfs.not_found"

    def test_kind_parses_from_wire_value(self) -> None:
        err = ResultError.model_validate({"kind": "vfs.timeout", "message": "took too long"})
        assert err.kind is ErrorKind.timeout
        assert err.path is None

    def test_unknown_kind_from_newer_peer_is_preserved_as_string(self) -> None:
        err = ResultError.model_validate({"kind": "vfs.quota_exceeded", "message": "over quota"})
        assert err.kind == "vfs.quota_exceeded"
        assert not isinstance(err.kind, ErrorKind)
        restored = ResultError.model_validate(err.model_dump(mode="json"))
        assert restored == err

    def test_frozen(self) -> None:
        err = ResultError(kind=ErrorKind.invalid, message="bad")
        with pytest.raises(Exception, match="frozen"):
            err.message = "other"  # ty: ignore[invalid-assignment]

    def test_data_defaults_none(self) -> None:
        assert ResultError(kind=ErrorKind.invalid, message="x").data is None

    def test_data_round_trips_on_the_wire(self) -> None:
        err = ResultError(
            kind=ErrorKind.conflict,
            message="stale version",
            path=Path("/a.md"),
            data={"expected": 3, "actual": 5},
        )
        restored = ResultError.model_validate(err.model_dump(mode="json"))
        assert restored.data == {"expected": 3, "actual": 5}
        assert restored == err

    def test_mount_rebase_round_trip(self) -> None:
        err = ResultError(kind=ErrorKind.not_found, message="gone", path=Path("/docs/a.md"))
        rebased = err.with_mount("/data")
        assert rebased.path == "/data/docs/a.md"
        assert rebased.without_mount("/data") == err

    def test_mount_rebase_always_stamps_provenance(self) -> None:
        # with_mount is never the identity: the first hop stamps source and
        # every later hop re-roots it; without_mount inverts the round-trip.
        err = ResultError(kind=ErrorKind.unavailable, message="backend down")
        hop = err.with_mount("/data")
        assert hop is not err
        assert hop.source == "/data"
        assert hop.with_mount("/outer").source == "/outer/data"
        assert hop.without_mount("/data") == err

    def test_wrong_kind_names_the_occupant_kind_as_detail_and_field(self) -> None:
        edge = wrong_kind("edge", Path("/e"))
        assert (edge.kind, edge.message, edge.path) == (ErrorKind.wrong_kind, "Wrong kind: edge", "/e")
        assert edge.data == {"kind": "edge"}
        assert wrong_kind("file", Path("/f")).message == "Wrong kind: file"


# ---------------------------------------------------------------------------
# Row access and sequence protocol
# ---------------------------------------------------------------------------


class TestRowAccess:
    def test_empty_result(self) -> None:
        # An answer has no truth: success says the call did not fail, len() what it found.
        result = Rows[EntryRow]()
        assert result.success is True
        assert len(result) == 0
        assert result.first() is None
        assert result.paths == ()
        assert list(result) == []

    def test_sequence_protocol(self) -> None:
        result = Rows[EntryRow](ops=("ls",), rows=[entry("/a.md"), entry("/b.md")])
        assert result.success is True
        assert len(result) == 2
        first, last = result[0], result[-1]
        # An int index always yields a single row; narrow the getitem union.
        assert isinstance(first, EntryRow)
        assert isinstance(last, EntryRow)
        assert first.path == "/a.md"
        assert last.path == "/b.md"
        assert result[0:2] == result.rows
        assert [o.path for o in result] == ["/a.md", "/b.md"]
        assert "/a.md" in result
        assert "/missing.md" not in result

    def test_first_and_one(self) -> None:
        single = Rows[EntryRow](rows=[entry("/a.md", content="hello")])
        assert single.first() is single.rows[0]
        assert single.one().content == "hello"

    def test_one_raises_on_zero_and_many(self) -> None:
        with pytest.raises(ValueError, match="got 0"):
            Rows[EntryRow](ops=("read",)).one()
        with pytest.raises(ValueError, match="got 2"):
            Rows[EntryRow](rows=[entry("/a.md"), entry("/b.md")]).one()

    def test_a_failed_result_with_rows_has_failed_and_has_a_length(self) -> None:
        result = Rows[EntryRow](
            rows=[entry("/a.md")],
            errors=[ResultError(kind=ErrorKind.unavailable, message="partial")],
        )
        assert (result.success, len(result)) == (False, 1)
        assert result.error_message == "partial"
        with pytest.raises(TypeError, match="ambiguous"):
            bool(result)


# ---------------------------------------------------------------------------
# Set algebra
# ---------------------------------------------------------------------------


class TestSetAlgebra:
    def test_intersection_keeps_common_paths(self) -> None:
        a = Rows[EntryRow](ops=("glob",), rows=[entry("/a.md"), entry("/b.md")])
        b = Rows[EntryRow](ops=("glob",), rows=[entry("/b.md"), entry("/c.md")])
        assert (a & b).paths == ("/b.md",)

    def test_union_left_wins_and_fills_nulls(self) -> None:
        # Both sides are one verb's rows: a join of two row types is refused.
        a = Ranking(ops=("search",), rows=[search_hit("/a.md", 0.9)])
        b = Ranking(ops=("search",), rows=[search_hit("/a.md", 0.1, size_bytes=42)])
        merged = (a | b).one()
        assert merged.score == 0.9  # left wins
        assert merged.size_bytes == 42  # right fills the null

    def test_cross_op_union_keeps_both_ops(self) -> None:
        # Ordered union, no in-band sentinel: both producing ops survive,
        # and .op reads None so renderers fall back to the generic shape.
        a = Rows[EntryRow](ops=("glob",), rows=[entry("/a.md")])
        b = Rows[EntryRow](ops=("ls",), rows=[entry("/b.md")])
        assert (a | b).ops == ("glob", "ls")
        assert (a | b).op is None
        assert (a | a).op == "glob"

    def test_difference(self) -> None:
        a = Rows[EntryRow](ops=("glob",), rows=[entry("/a.md"), entry("/b.md")])
        b = Rows[GrepHit](ops=("grep",), rows=[grep_hit("/b.md")])
        diff = a - b
        assert diff.paths == ("/a.md",)
        assert diff.op == "glob"

    def test_errors_and_success_propagate(self) -> None:
        err = ResultError(kind=ErrorKind.timeout, message="slow mount")
        a = Rows[EntryRow](rows=[entry("/a.md")])
        b = Rows[EntryRow](errors=[err])
        combined = a | b
        assert not combined.success
        assert combined.errors == [err]

    def test_union_with_empty_preserves_duplicate_paths(self) -> None:
        dup = Rows[GrepHit](ops=("grep",), rows=[grep_hit("/a.md", count=9), grep_hit("/a.md", count=1)])
        empty = Rows[GrepHit](ops=("grep",))
        assert (dup | empty).rows == dup.rows
        assert (empty | dup).rows == dup.rows

    def test_diamond_chains_do_not_duplicate_errors(self) -> None:
        err = ResultError(kind=ErrorKind.unavailable, message="mount down")
        a = Rows[EntryRow](rows=[entry("/a.md")])
        b = Rows[EntryRow](errors=[err], rows=[entry("/a.md")])
        assert ((a | b) & b).errors == [err]

    def test_merge_fills_the_right_rows_lines_as_a_tuple(self) -> None:
        right_row = grep_hit("/a.md", lines=[GrepLine(number=1, start=1, end=2, content="")])
        left = Rows[GrepHit](rows=[grep_hit("/a.md")])
        right = Rows[GrepHit](rows=[right_row])
        merged = (left | right).one()
        assert merged.lines == right_row.lines
        # The lines are a tuple, so the two frozen rows share nothing that can be changed.
        assert isinstance(merged.lines, tuple) and isinstance(right_row.lines, tuple)


# ---------------------------------------------------------------------------
# Enrichment chains
# ---------------------------------------------------------------------------


class TestEnrichment:
    def test_filter_keeps_the_rows_a_function_accepts(self) -> None:
        result = Rows[EntryRow](
            rows=[entry("/a.md", kind="file"), entry("/docs", kind="directory")],
        )
        assert result.filter(lambda o: o.kind == "file").paths == ("/a.md",)
        assert result.filter(lambda o: o.kind == "directory").paths == ("/docs",)

    def test_chains_preserve_envelope(self) -> None:
        err = ResultError(kind=ErrorKind.unavailable, message="one mount down")
        result = Ranking(
            ops=("search",),
            rows=[search_hit("/a.md", 0.5)],
            errors=[err],
        )
        chained = result.filter(lambda o: True).filter(lambda o: True)
        assert chained.op == "search"
        assert chained.errors == [err]


# ---------------------------------------------------------------------------
# Mount rebasing
# ---------------------------------------------------------------------------


class TestMountRebasing:
    def test_with_mount_rebases_rows_and_error_paths(self) -> None:
        result = Rows[EntryRow](
            ops=("ls",),
            rows=[entry("/a.md"), entry("/")],
            errors=[ResultError(kind=ErrorKind.not_found, message="gone", path=Path("/b.md"))],
        )
        rebased = result.with_mount("/data")
        assert rebased.paths == ("/data/a.md", "/data")
        assert rebased.errors[0].path == "/data/b.md"

    def test_without_mount_inverts_with_mount(self) -> None:
        result = Rows[EntryRow](ops=("ls",), rows=[entry("/a.md")])
        assert result.with_mount("/data").without_mount("/data") == result

    def test_empty_mount_is_identity_and_root_is_a_real_hop(self) -> None:
        # "" is the identity; "/" is a real hop for provenance even though
        # row paths are unchanged — an errorless result stays equal.
        result = Rows[EntryRow](rows=[entry("/a.md")])
        assert result.with_mount("") is result
        assert result.without_mount("/") is result
        # A face trash row is what "/" would unrebase to /.vfs/trash, so "" must hand back the result untouched.
        trash = Rows[EntryRow](rows=[entry("/trash/a.md")])
        assert trash.without_mount("") is trash
        rooted = result.with_mount("/")
        assert rooted.paths == ("/a.md",)
        assert rooted == result

    def test_rebase_is_pure(self) -> None:
        result = Rows[EntryRow](rows=[entry("/a.md")])
        result.with_mount("/data")
        assert result.paths == ("/a.md",)


# ---------------------------------------------------------------------------
# Rebase overflow classification — the router seam never raises
# ---------------------------------------------------------------------------

# A valid 1004-char local path; overflows once rebased under the 31-char mount.
DEEP_LOCAL = Path("/" + "/".join(["a" * 250] * 4))
LONG_MOUNT = "/" + "m" * 30


class TestRebaseOverflow:
    def test_overflow_row_becomes_unaddressable_warning(self) -> None:
        result = Rows[EntryRow](ops=("glob",), rows=[entry(DEEP_LOCAL), entry("/ok.py")])
        rebased = result.with_mount(LONG_MOUNT)
        assert rebased.success is True  # loss on record, not failure
        assert rebased.paths == (f"{LONG_MOUNT}/ok.py",)  # sibling row survives
        [err] = rebased.errors
        assert err.kind is ErrorKind.unaddressable
        assert err.severity is Severity.warning
        assert err.path is None
        assert err.source == LONG_MOUNT
        assert str(MAX_PATH_LENGTH) in err.message
        assert err.data == {"vfs.overflow": {"local_path": DEEP_LOCAL}}

    def test_row_at_exactly_the_limit_survives(self) -> None:
        mount = "/" + "m" * 19  # 20 + 1004 == 1024
        rebased = Rows[EntryRow](rows=[entry(DEEP_LOCAL)]).with_mount(mount)
        assert rebased.success is True
        assert rebased.errors == []
        assert len(rebased.paths[0]) == MAX_PATH_LENGTH

    def test_overflow_rebase_is_pure(self) -> None:
        result = Rows[EntryRow](rows=[entry(DEEP_LOCAL)])
        result.with_mount(LONG_MOUNT)
        assert result.paths == (DEEP_LOCAL,)
        assert result.success is True
        assert result.errors == []

    def test_error_path_overflow_drops_to_none_and_keeps_location_in_data(self) -> None:
        err = ResultError(
            kind=ErrorKind.not_found,
            message="missing",
            path=DEEP_LOCAL,
            data={"attempt": 1},
        )
        rebased = err.with_mount(LONG_MOUNT)
        assert rebased.path is None
        assert rebased.kind is ErrorKind.not_found
        assert rebased.message == "missing"
        assert rebased.source == LONG_MOUNT
        assert rebased.data == {"attempt": 1, "vfs.overflow": {"local_path": DEEP_LOCAL}}

    def test_error_path_at_exactly_the_limit_rebases(self) -> None:
        mount = "/" + "m" * 19
        err = ResultError(kind=ErrorKind.not_found, message="missing", path=DEEP_LOCAL)
        rebased = err.with_mount(mount)
        assert rebased.path is not None
        assert len(rebased.path) == MAX_PATH_LENGTH

    def test_error_overflow_with_a_foreign_source_keeps_the_path_whole(self) -> None:
        # source is not a prefix of path: the local strip fails closed and
        # the overflow record carries the path unstripped.
        err = ResultError(kind=ErrorKind.not_found, message="missing", path=DEEP_LOCAL, source="/elsewhere")
        rebased = err.with_mount(LONG_MOUNT)
        assert rebased.path is None
        assert (rebased.data or {})["vfs.overflow"] == {"local_path": str(DEEP_LOCAL)}


# A multibyte twin of DEEP_LOCAL: 504 chars but 1,004 UTF-8 BYTES, so it
# overflows under LONG_MOUNT only when the seam measures bytes — a
# char-denominated regression sails through and these pins catch it.
MULTIBYTE_LOCAL = Path("/" + "/".join(["é" * 125] * 4))


class TestRebaseOverflowMeasuresBytes:
    def test_multibyte_row_overflow_warns_instead_of_raising(self) -> None:
        result = Rows[EntryRow](ops=("glob",), rows=[entry(MULTIBYTE_LOCAL)])
        rebased = result.with_mount(LONG_MOUNT)
        assert rebased.success is True  # loss on record — the seam never raises
        [err] = rebased.errors
        assert err.kind is ErrorKind.unaddressable
        assert err.severity is Severity.warning
        assert err.data == {"vfs.overflow": {"local_path": MULTIBYTE_LOCAL}}

    def test_multibyte_error_path_overflow_drops_to_none(self) -> None:
        err = ResultError(kind=ErrorKind.not_found, message="missing", path=MULTIBYTE_LOCAL)
        rebased = err.with_mount(LONG_MOUNT)
        assert rebased.path is None
        assert rebased.source == LONG_MOUNT
        assert (rebased.data or {})["vfs.overflow"] == {"local_path": str(MULTIBYTE_LOCAL)}

    def test_multibyte_source_overflow_clamps_to_mount(self) -> None:
        err = ResultError(kind=ErrorKind.not_found, message="missing", source=MULTIBYTE_LOCAL)
        rebased = err.with_mount(LONG_MOUNT)
        assert rebased.source == LONG_MOUNT


# ---------------------------------------------------------------------------
# Serialization — the wire contract
# ---------------------------------------------------------------------------


def rich_result() -> Rows[GrepHit]:
    return Rows[GrepHit](
        ops=("grep",),
        rows=[
            grep_hit(
                "/src/auth.py",
                kind="file",
                size_bytes=120,
                updated_at=datetime(2026, 6, 1, 12, 30, tzinfo=UTC),
                lines=[GrepLine(number=4, start=3, end=5, content="a\nb\nc")],
            ),
            grep_hit("/src/db.py"),
        ],
        errors=[ResultError(kind=ErrorKind.permission_denied, message="read-only mount", path=Path("/ro/x.md"))],
    )


def ranked_result() -> Ranking:
    """The scored half of what a grep row once carried: a hit's score and its region's."""
    region = SearchRegion(start=3, end=5, score=0.9, content="a\nb\nc")
    return Ranking(ops=("search",), rows=[search_hit("/src/auth.py", 0.75, kind="file", regions=[region])])


PNG = b"\x89PNG\r\n\x1a\nxyz"
PNG_VID = "d214a24130b57ef3d64b"


def bytes_result(**extra: Any) -> Rows[EntryRow]:
    """A read of a PNG carrying its bytes and a text row whose mask names an unfetched-null ``data``."""
    png = entry("/a.png", source="bytes", mime_type="image/png", size_bytes=11, version=3, vid=PNG_VID, data=PNG)
    text = EntryRow(path=Path("/b.md"), content="bee", populated=frozenset({"path", "content", "data"}))
    return Rows[EntryRow](ops=("read",), rows=[png, text], **extra)


def without(row: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in keys}


class TestWireContract:
    def test_payload_round_trip_is_lossless(self) -> None:
        result = rich_result()
        assert Rows[GrepHit].from_payload(result.to_payload()) == result
        ranked = ranked_result()
        assert Ranking.from_payload(ranked.to_payload()) == ranked
        changed = Rows[Change](ops=("write",), rows=[Change(path=Path("/src/db.py"), status="updated")])
        assert Rows[Change].from_payload(changed.to_payload()) == changed

    def test_payload_round_trip_without_exclude_none(self) -> None:
        result = rich_result()
        assert Rows[GrepHit].from_payload(result.to_payload(exclude_none=False)) == result
        ranked = ranked_result()
        assert Ranking.from_payload(ranked.to_payload(exclude_none=False)) == ranked

    def test_payload_is_json_safe(self) -> None:
        payload = rich_result().to_payload()
        row = payload["rows"][0]
        assert isinstance(row["path"], str)
        assert isinstance(row["updated_at"], str)
        assert payload["errors"][0]["kind"] == "vfs.permission_denied"

    def test_payload_paths_revalidate_through_the_gate(self) -> None:
        payload = rich_result().to_payload()
        payload["rows"][0]["path"] = "/a/../b.md"
        restored = Rows[GrepHit].from_payload(payload)
        assert restored.rows[0].path == "/b.md"

    def test_exclude_none_drops_unpopulated_fields(self) -> None:
        payload = Rows[GrepHit](rows=[grep_hit("/a.md")]).to_payload()
        assert "count" not in payload["rows"][0] and "lines" not in payload["rows"][0]

    def test_to_json_matches_payload(self) -> None:
        result = rich_result()
        assert json.loads(result.to_json()) == result.to_payload()

    def test_non_finite_scores_are_json_safe_and_restore_as_not_a_number(self) -> None:
        """Breaks if a hit whose score JSON cannot carry is dropped at the wire, or restores as a finite score."""
        region = SearchRegion(start=1, end=2, score=float("-inf"))
        result = Ranking(
            ops=("search",),
            rows=[search_hit("/a.md", float("nan")), search_hit("/b.md", float("inf"), regions=(region,))],
        )
        payload = result.to_payload()
        json.dumps(payload, allow_nan=False)  # strict JSON must not raise
        assert json.loads(result.to_json()) == payload
        for restored in (Ranking.from_payload(payload), Ranking.from_payload(result.to_payload(exclude_none=False))):
            assert restored.errors == []
            assert restored.paths == result.paths
            assert all(math.isnan(row.score) for row in restored.rows)
            assert math.isnan(restored.rows[1].regions[0].score)
            assert all("score" in row.populated for row in restored.rows)

    def test_bytes_in_an_error_or_an_extra_never_raise(self) -> None:
        raw_err = ResultError(
            kind=ErrorKind.internal,
            message="binary context",
            data={
                "bad": b"\xff\xfe",
                "ascii": b"abc",
                "buf": bytearray(b"\x80"),
                "view": memoryview(b"\x01\x02"),
                "nested": [{"list": [b"\x00\x01", (bytearray(b"\xaa"), memoryview(b"\xbb\xcc\xdd"))]}],
            },
        )
        ranking = Ranking(
            ops=("search",),
            errors=[raw_err],
            legs={"raw": b"\xff\xfe", "nest": [bytearray(b"\x80"), (memoryview(b"\x01\x02"),)]},
            lexical_stats={"digest": b"abc", "ok": 42},
            extra_blob=b"\xff\xfe",
            extra_nested={"arr": [bytearray(b"\x80"), (memoryview(b"\x01\x02"),)]},
        )
        payload = ranking.to_payload()
        assert json.loads(ranking.to_json()) == payload
        err_data = payload["errors"][0]["data"]
        assert err_data["bad"] == "[bytes 2B]"
        assert err_data["ascii"] == "[bytes 3B]"
        assert err_data["buf"] == "[bytes 1B]"
        assert err_data["view"] == "[bytes 2B]"
        assert err_data["nested"] == [{"list": ["[bytes 2B]", ["[bytes 1B]", "[bytes 3B]"]]}]
        assert payload["legs"] == {"raw": "[bytes 2B]", "nest": ["[bytes 1B]", ["[bytes 2B]"]]}
        assert payload["lexical_stats"] == {"digest": "[bytes 3B]", "ok": 42}
        assert payload["extra_blob"] == "[bytes 2B]"
        assert payload["extra_nested"] == {"arr": ["[bytes 1B]", ["[bytes 2B]"]]}

    def test_include_bytes_carries_bytes_outside_a_row_as_urlsafe_base64(self) -> None:
        raw_err = ResultError(
            kind=ErrorKind.internal,
            message="binary context",
            data={"raw": b"\xfb\xff", "buf": bytearray(b"\xfb\xff"), "view": memoryview(b"\xfb\xff")},
            extra_bin=b"\xfb\xff",
        )
        ranking = Ranking(
            ops=("search",),
            errors=[raw_err],
            legs={"sig": b"\xfb\xff"},
            lexical_stats={"sig": [bytearray(b"\xfb\xff"), (memoryview(b"\xfb\xff"),)]},
            extra_bytes=b"\xfb\xff",
        )
        payload = ranking.to_payload(include_bytes=True)
        assert json.loads(ranking.to_json(include_bytes=True)) == payload
        assert payload["errors"][0]["data"] == {"raw": "-_8=", "buf": "-_8=", "view": "-_8="}
        assert payload["errors"][0]["extra_bin"] == "-_8="
        assert payload["legs"] == {"sig": "-_8="}
        assert payload["lexical_stats"] == {"sig": ["-_8=", ["-_8="]]}
        assert payload["extra_bytes"] == "-_8="

    def test_error_open_extras_and_typed_or_zero_dim_memoryviews_sanitize_safely(self) -> None:
        typed_view = memoryview(b"\x01\x02\x03\x04\x05\x06\x07\x08").cast("I")
        zero_dim = memoryview(b"a").cast("B", ())
        err = ResultError(kind=ErrorKind.internal, message="boom", extra_bin=b"\xff\xfe", typed=typed_view)
        ans = Outcome(ops=("ls",), errors=[err], scalar_view=zero_dim)
        redacted = ans.to_payload()
        assert redacted["errors"][0]["extra_bin"] == "[bytes 2B]"
        assert redacted["errors"][0]["typed"] == "[bytes 8B]"
        assert redacted["scalar_view"] == "[bytes 1B]"
        carried = ans.to_payload(include_bytes=True)
        assert carried["errors"][0]["extra_bin"] == "__4="
        assert carried["scalar_view"] == "YQ=="

    def test_payload_survives_an_actual_json_wire(self) -> None:
        result = rich_result()
        wire = json.loads(json.dumps(result.to_payload(), allow_nan=False))
        assert Rows[GrepHit].from_payload(wire) == result
        ranked = ranked_result()
        assert Ranking.from_payload(json.loads(json.dumps(ranked.to_payload(), allow_nan=False))) == ranked

    def test_a_payload_of_the_old_shape_is_refused_by_name(self) -> None:
        old = {"ops": ["ls"], "observations": [{"path": "/a"}]}
        answer = Rows[EntryRow].from_payload(old)
        assert (answer.success, answer.rows) == (False, ())
        [error] = answer.errors
        assert (error.data or {})["vfs.quarantine"]["reason"] == vfs.results.envelope.OLD_SHAPE
        with pytest.raises(ValidationError):
            Rows[EntryRow].from_payload(old, strict=True)
        with pytest.raises(ValidationError):
            Rows[EntryRow](observations=[])

    def test_an_unparametrized_rows_reads_a_row_back_as_its_path_alone(self) -> None:
        # A payload is read by the verb's type: the bare type knows a row only as a path.
        answer = Rows[EntryRow](ops=("ls",), rows=[EntryRow(path=Path("/a"), kind="file")])
        payload = answer.to_payload()
        assert Rows[EntryRow].from_payload(payload) == answer
        [row] = Rows.from_payload(payload).rows
        assert type(row) is Row
        assert row.path == "/a"

    def test_str_delegates_to_render(self) -> None:
        result = Rows[EntryRow](ops=("glob",), rows=[entry("/b.md"), entry("/a.md")])
        assert str(result) == "/a.md\n/b.md"

    def test_the_default_payload_carries_no_bytes(self) -> None:
        result = bytes_result()
        rows = result.to_payload()["rows"]
        full = result.to_payload(include_bytes=True)["rows"]
        assert all("data" not in row and "data" not in row["populated"] for row in rows)
        for row, whole in zip(rows, full, strict=True):
            assert without(row, "populated") == without(whole, "data", "populated")
            assert set(row["populated"]) == set(whole["populated"]) - {"data"}
        assert rows[0]["vid"] == PNG_VID
        assert result.rows[0].data == PNG and "data" in result.rows[1].populated

    def test_the_default_payload_restores_rows_whose_data_was_not_fetched(self) -> None:
        result = bytes_result()
        unfetched = [o.model_copy(update={"data": None, "populated": o.populated - {"data"}}) for o in result]
        assert Rows[EntryRow].from_payload(result.to_payload()) == Rows[EntryRow](ops=("read",), rows=unfetched)
        assert [row["data"] for row in result.to_payload(exclude_none=False)["rows"]] == [None, None]

    def test_the_bytes_are_stripped_before_the_serializer_runs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        receivers: list[Rows[EntryRow]] = []
        serialize = Rows[EntryRow].model_dump_json

        def spy(self: Rows[EntryRow], **kwargs: Any) -> str:
            receivers.append(self)
            return serialize(self, **kwargs)

        monkeypatch.setattr(Rows[EntryRow], "model_dump_json", spy)
        bytes_result().to_payload()
        plain = Rows[EntryRow](ops=("read",), rows=[entry("/b.md", content="bee")])
        plain.to_payload()
        assert [o.data for o in receivers[0].rows] == [None, None]
        assert receivers[1] is plain

    @pytest.mark.parametrize("exclude_none", [True, False])
    def test_include_bytes_round_trips_with_equality(self, exclude_none: bool) -> None:
        result = bytes_result()
        assert Rows[EntryRow].from_payload(result.to_payload(include_bytes=True, exclude_none=exclude_none)) == result

    @pytest.mark.slow
    def test_include_bytes_carries_every_body_of_a_ten_thousand_row_result(self) -> None:
        rows = [entry(f"/b/{i:05d}.bin", source="bytes", version=1, data=i.to_bytes(6, "big")) for i in range(10_000)]
        payload = Rows[EntryRow](ops=("read",), rows=rows).to_payload(include_bytes=True)
        carried = payload["rows"]
        assert [row["data"] for row in carried] == [base64.urlsafe_b64encode(o.data or b"").decode() for o in rows]
        assert all("data" in row["populated"] for row in carried) and payload["errors"] == []

    def test_to_json_follows_to_payload_for_a_bytes_row(self) -> None:
        result = bytes_result()
        assert json.loads(result.to_json()) == result.to_payload()
        assert json.loads(result.to_json(include_bytes=True)) == result.to_payload(include_bytes=True)

    def test_the_strip_keeps_the_extras_and_composes_with_the_rollup(self) -> None:
        errors = [ResultError(kind=ErrorKind.timeout, message="slow", path=Path(f"/e{i}")) for i in range(5)]
        result = bytes_result(errors=errors, trace="t-1")
        assert result.to_payload()["trace"] == "t-1"
        rolled = result.to_payload(max_errors=2)
        assert rolled["trace"] == "t-1" and len(rolled["errors"]) == 2
        assert "vfs.rollup" in rolled["errors"][1]["data"]
        assert all("data" not in row for row in rolled["rows"])


class TestRetryableFlag:
    def test_defaults_false_and_is_orthogonal_to_retry_class(self) -> None:
        entry = ResultError(kind=ErrorKind.internal, message="boom")
        assert entry.retryable is False
        # The flag comes from the producing backend's classifier, never
        # from the kind's contract-table retry class.
        flagged = ResultError(kind=ErrorKind.internal, message="boom", retryable=True)
        assert flagged.retryable is True
        assert flagged.retry_class == entry.retry_class

    def test_round_trips_the_wire(self) -> None:
        result = refused("write", ResultError(kind=ErrorKind.conflict, message="rival writer", retryable=True))
        restored = Rows[Change].from_payload(json.loads(result.to_json()))
        assert restored.errors[0].retryable is True

    def test_never_renders(self) -> None:
        result = refused("read", ResultError(kind=ErrorKind.conflict, message="rival writer", retryable=True))
        assert "retryable" not in str(result).lower()


async def test_stale_vid_is_the_refusal_a_storage_gives() -> None:
    """Mutation guarded: a second spelling of the refusal, in the kernel or in a storage, that drifts from this one."""
    storage = InMemoryStorage()
    assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="one")])).success is True
    seen = vid_in(await storage.stat(path=Path("/a.txt")))
    assert (await storage.write(entries=[Entry(path=Path("/a.txt"), content="two")])).success is True
    refused = await storage.write(entries=[Entry(path=Path("/a.txt"), content="x")], if_vids={Path("/a.txt"): seen})
    now = (await storage.stat(path=Path("/a.txt"))).one()
    assert now.version is not None and now.vid is not None
    assert refused.errors == [stale_vid(Path("/a.txt"), now.version, now.vid)]
    await storage.close()


def test_reexported_error_objects_keep_their_identity() -> None:
    """Every old import path of the error vocabulary names the very object the extracted module defines."""
    moved = ("ErrorKind", "Severity", "RetryClass", "KindContract", "KIND_CONTRACTS", "kind_family")
    for name in moved:
        defined = getattr(vfs.result_errors, name)
        assert getattr(vfs.results.kinds, name) is defined, name
        assert getattr(vfs.results.envelope, name) is defined, name
        assert getattr(vfs.results, name) is defined, name
    for name in ("TRASHED_KEY", "DELETED_AT_KEY", "TRASH_ROOT_KEY", "TRASH_PATH_KEY"):
        assert getattr(vfs.results.kinds, name) is getattr(vfs.result_errors, name), name
    for name in ("ResultError", "classified"):
        assert getattr(vfs.results.envelope, name) is getattr(vfs.result_errors, name), name
        assert getattr(vfs.results, name) is getattr(vfs.result_errors, name), name
    for name in ("ErrorKind", "ResultError", "RetryClass", "Severity"):
        assert getattr(vfs, name) is getattr(vfs.result_errors, name), name


def test_an_item_answer_with_a_bad_envelope_field_still_salvages_its_rows_with_a_warning() -> None:
    """Item-bearing subclasses keep warning-severity envelope quarantine so valid rows survive."""
    ans = Rows[EntryRow].from_payload({"ops": ["ls"], "rows": [{"path": "/a.txt"}], "next_after": "/\x00bad"})
    assert ans.success is True
    assert [str(r.path) for r in ans.rows] == ["/a.txt"]
    assert len(ans.errors) == 1
    assert ans.errors[0].kind == ErrorKind.internal
    assert ans.errors[0].severity == Severity.warning
    assert "vfs.quarantine" in (ans.errors[0].data or {})
