"""Tests for the Result envelope: row access, algebra, rebasing, the wire."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from typing import Any

import pytest

import vfs
import vfs.result_errors
import vfs.results.envelope
import vfs.results.kinds
from tests.support.vids import vid_in
from vfs.models import Entry, Match, Observation
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import ErrorKind, Result, ResultError, Severity, stale_vid, wrong_kind
from vfs.storage.backends.memory import InMemoryStorage


def obs(path: str, **kwargs: Any) -> Observation:
    return Observation(path=Path(path), **kwargs)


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
        result = Result()
        assert result.success is True
        assert len(result) == 0
        assert result.first() is None
        assert result.paths == ()
        assert list(result) == []

    def test_sequence_protocol(self) -> None:
        result = Result(ops=("ls",), observations=[obs("/a.md"), obs("/b.md")])
        assert result.success is True
        assert len(result) == 2
        first, last = result[0], result[-1]
        # An int index always yields a single row; narrow the getitem union.
        assert isinstance(first, Observation)
        assert isinstance(last, Observation)
        assert first.path == "/a.md"
        assert last.path == "/b.md"
        assert result[0:2] == result.observations
        assert [o.path for o in result] == ["/a.md", "/b.md"]
        assert "/a.md" in result
        assert "/missing.md" not in result

    def test_first_and_one(self) -> None:
        single = Result(observations=[obs("/a.md", content="hello")])
        assert single.first() is single.observations[0]
        assert single.one().content == "hello"

    def test_one_raises_on_zero_and_many(self) -> None:
        with pytest.raises(ValueError, match="got 0"):
            Result(ops=("read",)).one()
        with pytest.raises(ValueError, match="got 2"):
            Result(observations=[obs("/a.md"), obs("/b.md")]).one()

    def test_a_failed_result_with_rows_has_failed_and_has_a_length(self) -> None:
        result = Result(
            observations=[obs("/a.md")],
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
        a = Result(ops=("glob",), observations=[obs("/a.md"), obs("/b.md")])
        b = Result(ops=("glob",), observations=[obs("/b.md"), obs("/c.md")])
        assert (a & b).paths == ("/b.md",)

    def test_union_left_wins_and_fills_nulls(self) -> None:
        a = Result(ops=("search",), observations=[obs("/a.md", score=0.9)])
        b = Result(ops=("stat",), observations=[obs("/a.md", score=0.1, size_bytes=42)])
        merged = (a | b).one()
        assert merged.score == 0.9  # left wins
        assert merged.size_bytes == 42  # right fills the null

    def test_cross_op_union_keeps_both_ops(self) -> None:
        # Ordered union, no in-band sentinel: both producing ops survive,
        # and .op reads None so renderers fall back to the generic shape.
        a = Result(ops=("glob",), observations=[obs("/a.md")])
        b = Result(ops=("grep",), observations=[obs("/b.md")])
        assert (a | b).ops == ("glob", "grep")
        assert (a | b).op is None
        assert (a | a).op == "glob"

    def test_difference(self) -> None:
        a = Result(ops=("glob",), observations=[obs("/a.md"), obs("/b.md")])
        b = Result(ops=("grep",), observations=[obs("/b.md")])
        diff = a - b
        assert diff.paths == ("/a.md",)
        assert diff.op == "glob"

    def test_errors_and_success_propagate(self) -> None:
        err = ResultError(kind=ErrorKind.timeout, message="slow mount")
        a = Result(observations=[obs("/a.md")])
        b = Result(errors=[err])
        combined = a | b
        assert not combined.success
        assert combined.errors == [err]

    def test_union_with_empty_preserves_duplicate_paths(self) -> None:
        dup = Result(ops=("grep",), observations=[obs("/a.md", score=0.9), obs("/a.md", score=0.1)])
        empty = Result(ops=("grep",))
        assert (dup | empty).observations == dup.observations
        assert (empty | dup).observations == dup.observations

    def test_diamond_chains_do_not_duplicate_errors(self) -> None:
        err = ResultError(kind=ErrorKind.unavailable, message="mount down")
        a = Result(observations=[obs("/a.md")])
        b = Result(errors=[err], observations=[obs("/a.md")])
        assert ((a | b) & b).errors == [err]

    def test_merge_does_not_alias_the_right_rows_matches_list(self) -> None:
        right_row = obs("/a.md", matches=[Match(start=1, end=2)])
        left = Result(observations=[obs("/a.md")])
        right = Result(observations=[right_row])
        merged = (left | right).one()
        assert merged.matches == right_row.matches
        assert merged.matches is not right_row.matches


# ---------------------------------------------------------------------------
# Enrichment chains
# ---------------------------------------------------------------------------


class TestEnrichment:
    def test_sort_default_is_score_descending_none_last(self) -> None:
        result = Result(
            observations=[obs("/low.md", score=0.1), obs("/none.md"), obs("/high.md", score=0.9)],
        )
        assert result.sort().paths == ("/high.md", "/low.md", "/none.md")

    def test_top_sorts_then_slices(self) -> None:
        result = Result(
            ops=("search",),
            observations=[obs("/low.md", score=0.1), obs("/high.md", score=0.9)],
        )
        top = result.top(1)
        assert top.paths == ("/high.md",)
        assert top.op == "search"

    def test_top_rejects_non_positive_k(self) -> None:
        with pytest.raises(ValueError, match="k must be >= 1"):
            Result().top(0)

    def test_sort_honors_custom_key(self) -> None:
        result = Result(observations=[obs("/b.md"), obs("/a.md"), obs("/c.md")])
        ordered = result.sort(key=lambda o: o.path, reverse=False)
        assert ordered.paths == ("/a.md", "/b.md", "/c.md")

    def test_sort_treats_nan_score_as_lowest(self) -> None:
        # NaN compares false against everything; an unguarded key corrupts the
        # sort and top() drops the real leaders. NaN must sink like None.
        result = Result(
            ops=("search",),
            observations=[
                obs("/a.md", score=1.0),
                obs("/nan.md", score=float("nan")),
                obs("/b.md", score=5.0),
                obs("/c.md", score=4.0),
            ],
        )
        assert result.sort().paths == ("/b.md", "/c.md", "/a.md", "/nan.md")
        assert result.top(2).paths == ("/b.md", "/c.md")

    def test_filter_and_kinds(self) -> None:
        result = Result(
            observations=[obs("/a.md", kind="file"), obs("/docs", kind="directory")],
        )
        assert result.filter(lambda o: o.kind == "file").paths == ("/a.md",)
        assert result.kinds("directory").paths == ("/docs",)

    def test_chains_preserve_envelope(self) -> None:
        err = ResultError(kind=ErrorKind.unavailable, message="one mount down")
        result = Result(
            ops=("search",),
            observations=[obs("/a.md", score=0.5)],
            errors=[err],
        )
        chained = result.sort().filter(lambda o: True)
        assert chained.op == "search"
        assert chained.errors == [err]


# ---------------------------------------------------------------------------
# Mount rebasing
# ---------------------------------------------------------------------------


class TestMountRebasing:
    def test_with_mount_rebases_rows_and_error_paths(self) -> None:
        result = Result(
            ops=("ls",),
            observations=[obs("/a.md"), obs("/")],
            errors=[ResultError(kind=ErrorKind.not_found, message="gone", path=Path("/b.md"))],
        )
        rebased = result.with_mount("/data")
        assert rebased.paths == ("/data/a.md", "/data")
        assert rebased.errors[0].path == "/data/b.md"

    def test_without_mount_inverts_with_mount(self) -> None:
        result = Result(ops=("ls",), observations=[obs("/a.md")])
        assert result.with_mount("/data").without_mount("/data") == result

    def test_empty_mount_is_identity_and_root_is_a_real_hop(self) -> None:
        # "" is the identity; "/" is a real hop for provenance even though
        # row paths are unchanged — an errorless result stays equal.
        result = Result(observations=[obs("/a.md")])
        assert result.with_mount("") is result
        assert result.without_mount("/") is result
        rooted = result.with_mount("/")
        assert rooted.paths == ("/a.md",)
        assert rooted == result

    def test_rebase_is_pure(self) -> None:
        result = Result(observations=[obs("/a.md")])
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
        result = Result(ops=("glob",), observations=[obs(DEEP_LOCAL), obs("/ok.py")])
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
        rebased = Result(observations=[obs(DEEP_LOCAL)]).with_mount(mount)
        assert rebased.success is True
        assert rebased.errors == []
        assert len(rebased.paths[0]) == MAX_PATH_LENGTH

    def test_overflow_rebase_is_pure(self) -> None:
        result = Result(observations=[obs(DEEP_LOCAL)])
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
        result = Result(ops=("glob",), observations=[obs(MULTIBYTE_LOCAL)])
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


def rich_result() -> Result:
    return Result(
        ops=("grep",),
        observations=[
            obs(
                "/src/auth.py",
                kind="file",
                size_bytes=120,
                updated_at=datetime(2026, 6, 1, 12, 30, tzinfo=UTC),
                score=0.75,
                matches=[Match(start=3, end=5, match=4, content="a\nb\nc", score=0.9)],
            ),
            obs("/src/db.py", status="updated"),
        ],
        errors=[ResultError(kind=ErrorKind.permission_denied, message="read-only mount", path=Path("/ro/x.md"))],
    )


PNG = b"\x89PNG\r\n\x1a\nxyz"
PNG_VID = "d214a24130b57ef3d64b"


def bytes_result(**extra: Any) -> Result:
    """A read of a PNG carrying its bytes and a text row whose mask names an unfetched-null ``data``."""
    png = obs("/a.png", source="bytes", mime_type="image/png", size_bytes=11, version=3, vid=PNG_VID, data=PNG)
    text = Observation(path=Path("/b.md"), content="bee", populated=frozenset({"path", "content", "data"}))
    return Result(ops=("read",), observations=[png, text], **extra)


def without(row: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in keys}


class TestWireContract:
    def test_payload_round_trip_is_lossless(self) -> None:
        result = rich_result()
        assert Result.from_payload(result.to_payload()) == result

    def test_payload_round_trip_without_exclude_none(self) -> None:
        result = rich_result()
        assert Result.from_payload(result.to_payload(exclude_none=False)) == result

    def test_payload_is_json_safe(self) -> None:
        payload = rich_result().to_payload()
        row = payload["observations"][0]
        assert isinstance(row["path"], str)
        assert isinstance(row["updated_at"], str)
        assert payload["errors"][0]["kind"] == "vfs.permission_denied"

    def test_payload_paths_revalidate_through_the_gate(self) -> None:
        payload = rich_result().to_payload()
        payload["observations"][0]["path"] = "/a/../b.md"
        restored = Result.from_payload(payload)
        assert restored.observations[0].path == "/b.md"

    def test_exclude_none_drops_unpopulated_fields(self) -> None:
        payload = Result(observations=[obs("/a.md")]).to_payload()
        assert "score" not in payload["observations"][0]

    def test_to_json_matches_payload(self) -> None:
        result = rich_result()
        assert json.loads(result.to_json()) == result.to_payload()

    def test_non_finite_scores_are_json_safe_and_restore_as_none(self) -> None:
        result = Result(
            ops=("search",),
            observations=[obs("/a.md", score=float("nan")), obs("/b.md", score=float("inf"))],
        )
        payload = result.to_payload()
        json.dumps(payload, allow_nan=False)  # strict JSON must not raise
        assert json.loads(result.to_json()) == payload
        restored = Result.from_payload(payload)
        assert restored.observations[0].score is None
        assert restored.observations[1].score is None

    def test_payload_survives_an_actual_json_wire(self) -> None:
        result = rich_result()
        wire = json.loads(json.dumps(result.to_payload(), allow_nan=False))
        assert Result.from_payload(wire) == result

    def test_str_delegates_to_render(self) -> None:
        result = Result(ops=("glob",), observations=[obs("/b.md"), obs("/a.md")])
        assert str(result) == "/a.md\n/b.md"

    def test_the_default_payload_carries_no_bytes(self) -> None:
        result = bytes_result()
        rows = result.to_payload()["observations"]
        full = result.to_payload(include_bytes=True)["observations"]
        assert all("data" not in row and "data" not in row["populated"] for row in rows)
        for row, whole in zip(rows, full, strict=True):
            assert without(row, "populated") == without(whole, "data", "populated")
            assert set(row["populated"]) == set(whole["populated"]) - {"data"}
        assert rows[0]["vid"] == PNG_VID
        assert result.observations[0].data == PNG and "data" in result.observations[1].populated

    def test_the_default_payload_restores_rows_whose_data_was_not_fetched(self) -> None:
        result = bytes_result()
        unfetched = [o.model_copy(update={"data": None, "populated": o.populated - {"data"}}) for o in result]
        assert Result.from_payload(result.to_payload()) == Result(ops=("read",), observations=unfetched)
        assert [row["data"] for row in result.to_payload(exclude_none=False)["observations"]] == [None, None]

    def test_the_bytes_are_stripped_before_the_serializer_runs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        receivers: list[Result] = []
        serialize = Result.model_dump_json

        def spy(self: Result, **kwargs: Any) -> str:
            receivers.append(self)
            return serialize(self, **kwargs)

        monkeypatch.setattr(Result, "model_dump_json", spy)
        bytes_result().to_payload()
        plain = Result(ops=("read",), observations=[obs("/b.md", content="bee")])
        plain.to_payload()
        assert [o.data for o in receivers[0].observations] == [None, None]
        assert receivers[1] is plain

    @pytest.mark.parametrize("exclude_none", [True, False])
    def test_include_bytes_round_trips_with_equality(self, exclude_none: bool) -> None:
        result = bytes_result()
        assert Result.from_payload(result.to_payload(include_bytes=True, exclude_none=exclude_none)) == result

    @pytest.mark.slow
    def test_include_bytes_carries_every_body_of_a_ten_thousand_row_result(self) -> None:
        rows = [obs(f"/b/{i:05d}.bin", source="bytes", version=1, data=i.to_bytes(6, "big")) for i in range(10_000)]
        payload = Result(ops=("read",), observations=rows).to_payload(include_bytes=True)
        carried = payload["observations"]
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
        assert all("data" not in row for row in rolled["observations"])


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
        result = Result(
            ops=("write",),
            errors=[ResultError(kind=ErrorKind.conflict, message="rival writer", retryable=True)],
        )
        restored = Result.from_payload(json.loads(result.to_json()))
        assert restored.errors[0].retryable is True

    def test_never_renders(self) -> None:
        result = Result(
            ops=("read",),
            errors=[ResultError(kind=ErrorKind.conflict, message="rival writer", retryable=True)],
        )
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
    for name in ("TRASHED_KEY", "DELETED_AT_KEY", "TRASH_ROOT_KEY"):
        assert getattr(vfs.results.kinds, name) is getattr(vfs.result_errors, name), name
    for name in ("ResultError", "classified"):
        assert getattr(vfs.results.envelope, name) is getattr(vfs.result_errors, name), name
        assert getattr(vfs.results, name) is getattr(vfs.result_errors, name), name
    for name in ("ErrorKind", "ResultError", "RetryClass", "Severity"):
        assert getattr(vfs, name) is getattr(vfs.result_errors, name), name
