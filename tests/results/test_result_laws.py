"""Laws of the Rows envelope: evidence in, verdict derived.

The algebra laws (L1-L5) pin ``|`` as a pure fold — associative,
idempotent over path-distinct rows, ``Rows[EntryRow]()`` identity, success a
homomorphism, rebase distributing over merge — and the wire round-trip
as value-preserving. The contract tests pin the kind vocabulary (retry
totality, prefix degradation, alias tombstones), severity semantics,
provenance stamping, overflow reconstruction, lenient parsing, boundary
rollup, and the zero-progress merge policy.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from vfs.exceptions import VFSError, exception_for_kind
from vfs.models import Change, EntryRow, GrepHit, SearchHit
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.results import (
    KIND_CONTRACTS,
    ErrorKind,
    Ranking,
    ResultError,
    RetryClass,
    Rows,
    Severity,
    classified,
    kind_family,
    refused,
)
from vfs.results.envelope import _QUARANTINE_CLIP, changed_since_read


def entry(path: str, **kwargs: object) -> EntryRow:
    return EntryRow.model_validate({"path": path, **kwargs})


def grep_hit(path: str, **kwargs: object) -> GrepHit:
    return GrepHit.model_validate({"path": path, **kwargs})


def search_hit(path: str, score: float, **kwargs: object) -> SearchHit:
    return SearchHit.model_validate({"path": path, "score": score, **kwargs})


def err(kind: ErrorKind | str = ErrorKind.timeout, message: str = "slow", **kwargs: object) -> ResultError:
    return ResultError.model_validate({"kind": kind, "message": message, **kwargs})


def err_multiset(errors: list[ResultError]) -> list[str]:
    """Order-insensitive value key — merge order may differ, facts may not."""
    return sorted(json.dumps(e.model_dump(mode="json"), sort_keys=True) for e in errors)


# A valid 1004-char local path; overflows once rebased under the 31-char mount.
DEEP_LOCAL = "/" + "/".join(["a" * 250] * 4)
LONG_MOUNT = "/" + "m" * 30


# ---------------------------------------------------------------------------
# Algebra laws — | is a pure fold; policy lives outside it
# ---------------------------------------------------------------------------


class TestAlgebraLaws:
    def test_l1_union_is_associative(self) -> None:
        # The fold joins one row type, so the middle answer holds search hits under another op's name.
        a = Ranking(ops=("search",), rows=[search_hit("/x.md", 0.9)], errors=[err(message="a down")])
        b = Rows[SearchHit](ops=("grep",), rows=[search_hit("/x.md", 0.1, size_bytes=42), search_hit("/y.md", 0.2)])
        c = Ranking(
            ops=("search",), rows=[search_hit("/z.md", 0.3)], errors=[err(kind=ErrorKind.not_found, message="gone")]
        )
        assert (a | b) | c == a | (b | c)
        assert ((a | b) | c).rows[0] == search_hit("/x.md", 0.9, size_bytes=42)

    def test_l2_union_is_idempotent_over_path_distinct_rows(self) -> None:
        a = Rows[EntryRow](ops=("ls",), rows=[entry("/a.md"), entry("/b.md")], errors=[err()])
        assert a | a == a

    def test_l2_empty_result_is_the_identity(self) -> None:
        a = Rows[GrepHit](ops=("grep",), rows=[grep_hit("/a.md", count=5), grep_hit("/a.md", count=1)], errors=[err()])
        assert Rows[GrepHit]() | a == a
        assert a | Rows[GrepHit]() == a

    def test_l3_success_is_a_homomorphism(self) -> None:
        ok = Rows[EntryRow](rows=[entry("/a.md")])
        warned = Rows[EntryRow](errors=[err(severity=Severity.warning)])
        failed = Rows[EntryRow](errors=[err(kind=ErrorKind.unavailable, message="down")])
        for left, right in [(ok, warned), (ok, failed), (failed, warned), (failed, failed)]:
            assert (left | right).success == (left.success and right.success)

    def test_l4_rebase_distributes_over_merge(self) -> None:
        a = Ranking(ops=("search",), rows=[search_hit("/x.md", 0.9)], errors=[err(message="a down")])
        b = Ranking(ops=("search",), rows=[search_hit("/x.md", 0.1, size_bytes=42), search_hit("/y.md", 0.2)])
        left = (a | b).with_mount("/m")
        right = a.with_mount("/m") | b.with_mount("/m")
        assert left.rows == right.rows
        assert left.success == right.success
        assert err_multiset(left.errors) == err_multiset(right.errors)

    def test_l4_rebase_distributes_including_overflow_rows(self) -> None:
        # The deep row rides both sides; its unaddressable warning must
        # collapse to one fact by value, not double as two.
        a = Rows[EntryRow](rows=[entry(DEEP_LOCAL), entry("/ok.py")])
        b = Rows[EntryRow](rows=[entry(DEEP_LOCAL)], errors=[err(message="b slow")])
        left = (a | b).with_mount(LONG_MOUNT)
        right = a.with_mount(LONG_MOUNT) | b.with_mount(LONG_MOUNT)
        assert left.rows == right.rows
        assert left.success == right.success
        assert err_multiset(left.errors) == err_multiset(right.errors)

    def test_l5_wire_round_trip_preserves_value(self) -> None:
        errors = [err(path="/a.md", source="/m", data={"retry_after_ms": 50})]
        r = Rows[GrepHit](ops=("grep",), rows=[grep_hit("/a.md", count=9)], errors=errors)
        assert Rows[GrepHit].from_payload(r.to_payload()) == r
        assert Rows[GrepHit].from_payload(r.to_payload(exclude_none=False)) == r
        # A score is a float, and it crosses the wire with its value too.
        ranked = Ranking(ops=("search",), rows=[search_hit("/a.md", 0.9)], errors=errors)
        assert Ranking.from_payload(ranked.to_payload()) == ranked
        assert Ranking.from_payload(ranked.to_payload(exclude_none=False)) == ranked

    def test_l5_diamond_dedup_survives_the_wire(self) -> None:
        # (a|b)&b in-process and across one hop must agree — value
        # identity, not id() identity, is the dedup key.
        a = refused("ls", err(kind=ErrorKind.not_found, message="a gone"))
        b = refused("ls", err(message="b slow"))
        union = a | b
        in_process = (union & b).errors
        hopped = (Rows[EntryRow].from_payload(union.to_payload()) & b).errors
        assert err_multiset(in_process) == err_multiset(hopped)
        assert len(hopped) == 2

    def test_identical_failures_from_two_mounts_stay_two_facts(self) -> None:
        # Equal kind/message, distinct source — provenance is what makes
        # equality-dedup lawful.
        dead_a = Rows[EntryRow](errors=[err(message="down")]).with_mount("/a")
        dead_b = Rows[EntryRow](errors=[err(message="down")]).with_mount("/b")
        assert len((dead_a | dead_b).errors) == 2


# ---------------------------------------------------------------------------
# Kind vocabulary — contract table, prefix dispatch, tombstones
# ---------------------------------------------------------------------------


class TestKindContracts:
    def test_contract_table_is_total_over_the_vocabulary(self) -> None:
        for kind in ErrorKind:
            contract = KIND_CONTRACTS[kind]
            assert isinstance(contract.retry_class, RetryClass)
            assert contract.hint
            assert contract.path_means

    def test_replayed_is_informational_and_survives_merge(self) -> None:
        """Breaks if a replay mark fails its call, invites a retry, or is lost or doubled by a merge."""
        assert ErrorKind.replayed == "vfs.replayed"
        assert KIND_CONTRACTS[ErrorKind.replayed].retry_class is RetryClass.never
        mark = classified(ErrorKind.replayed, severity=Severity.info, data={"first_at": "a", "expires_at": "b"})
        assert (mark.retryable, mark.path) == (False, None)
        alone = refused("write", mark)
        assert alone.success is True
        merged = Rows[Change].merge([alone, Rows[Change](ops=("write",))], op="write")
        assert merged.success is True
        assert [e.kind for e in merged.errors] == [ErrorKind.replayed]
        assert [e.kind for e in (alone | Rows[Change](ops=("write",))).errors] == [ErrorKind.replayed]

    def test_every_kind_is_its_own_family(self) -> None:
        for kind in ErrorKind:
            assert kind_family(kind) is kind

    def test_unknown_child_degrades_to_longest_known_prefix(self) -> None:
        assert kind_family("vfs.unavailable.dns") is ErrorKind.unavailable
        assert kind_family("vfs.unavailable.backend.tls") is ErrorKind.backend_unavailable
        assert err(kind="vfs.unavailable.dns").retry_class is RetryClass.transient

    def test_integrity_degrades_to_unavailable_and_is_never_retried(self) -> None:
        assert kind_family("vfs.unavailable.integrity") is ErrorKind.integrity
        assert kind_family("vfs.unavailable.parity") is ErrorKind.unavailable
        assert KIND_CONTRACTS[ErrorKind.integrity].retry_class is RetryClass.never
        assert exception_for_kind(ErrorKind.integrity) is VFSError

    def test_a_missing_program_degrades_to_unavailable_and_is_never_retried(self) -> None:
        """Guards the parent's word on a missing program: a retry cannot succeed until its host restores the files."""
        assert ErrorKind.program_unavailable == "vfs.unavailable.program"
        assert kind_family("vfs.unavailable.program") is ErrorKind.program_unavailable
        assert kind_family("vfs.unavailable.programme") is ErrorKind.unavailable
        contract = KIND_CONTRACTS[ErrorKind.program_unavailable]
        assert (contract.phrase, contract.retry_class) == ("Program unavailable", RetryClass.never)
        assert exception_for_kind(ErrorKind.program_unavailable) is VFSError

    def test_unknown_namespace_degrades_to_none_no_assumption(self) -> None:
        assert kind_family("x.acme.flaky") is None
        assert err(kind="x.acme.flaky").retry_class is None

    def test_retired_kind_string_parses_to_its_new_value(self) -> None:
        e = err(kind="vfs.backend_unavailable")
        assert e.kind is ErrorKind.backend_unavailable
        assert str(e.kind) == "vfs.unavailable.backend"
        assert kind_family("vfs.backend_unavailable") is ErrorKind.backend_unavailable

    def test_in_doubt_is_a_child_of_unavailable_whose_retry_class_is_refresh(self) -> None:
        """Guards the kind's place: a caller that knows only the family still reads ``vfs.unavailable``."""
        assert ErrorKind.in_doubt == "vfs.unavailable.in_doubt"
        contract = KIND_CONTRACTS[ErrorKind.in_doubt]
        assert (contract.phrase, contract.retry_class) == ("Outcome unknown", RetryClass.refresh)
        assert kind_family("vfs.unavailable.in_doubt.x") is ErrorKind.in_doubt
        assert exception_for_kind(ErrorKind.in_doubt) is VFSError

    def test_policy_denied_round_trips_and_degrades_under_permission_denied(self) -> None:
        assert ErrorKind.policy_denied == "vfs.permission_denied.policy"
        contract = KIND_CONTRACTS[ErrorKind.policy_denied]
        assert contract.retry_class is RetryClass.never
        error = classified(
            ErrorKind.policy_denied,
            Path("/contracts/acme.md"),
            detail="Contracts are frozen until Friday. (policy contracts_are_frozen)",
            data={"policy": "contracts_are_frozen"},
        )
        answer = refused("edit", error)
        assert Rows[Change].from_payload(answer.to_payload()) == answer
        assert exception_for_kind(ErrorKind.policy_denied).__name__ == "WriteConflictError"

    def test_changed_is_a_child_of_conflict_with_its_own_words(self) -> None:
        """Guards the one refusal of a session: its value, its words, and the family a newer child degrades to."""
        assert ErrorKind.changed == "vfs.conflict.changed"
        contract = KIND_CONTRACTS[ErrorKind.changed]
        assert (contract.phrase, contract.retry_class) == ("Changed since it was read", RetryClass.refresh)
        assert contract.hint == (
            "This file changed after it was last read in this conversation, so nothing was changed. "
            "Read it again, then make the change."
        )
        assert kind_family(ErrorKind.changed) is ErrorKind.changed
        assert kind_family("vfs.conflict.changed.again") is ErrorKind.changed
        assert kind_family("vfs.conflict.other") is ErrorKind.conflict
        assert exception_for_kind(ErrorKind.changed).__name__ == "WriteConflictError"
        error = changed_since_read(Path("/notes/a.md"))
        assert (error.kind, error.path, error.message) == (
            ErrorKind.changed,
            "/notes/a.md",
            "Changed since it was read",
        )
        assert (error.data, error.retryable, error.severity) == (None, False, Severity.error)

    def test_the_in_doubt_hint_tells_every_caller_to_read_first_and_names_no_argument(self) -> None:
        """Guards a hint that tells a caller to resend with its key, which no keyless caller may do safely."""
        hint = KIND_CONTRACTS[ErrorKind.in_doubt].hint
        assert hint == (
            "The commit did not answer, so the change may or may not have landed. "
            "Read the affected entries (stat, read) to see which before sending the call again."
        )
        assert "request_key" not in hint


# ---------------------------------------------------------------------------
# Severity — unknown is never silently downgraded
# ---------------------------------------------------------------------------


class TestSeverity:
    def test_default_severity_is_error_and_fatal(self) -> None:
        e = err()
        assert e.severity is Severity.error
        assert e.is_fatal

    def test_warning_and_info_do_not_fail_the_envelope(self) -> None:
        r = Rows[EntryRow](errors=[err(severity=Severity.warning), err(severity=Severity.info, message="skip")])
        assert r.success
        assert not r.failures
        assert len(r.warnings) == 1

    def test_unknown_severity_reads_as_error(self) -> None:
        e = err(severity="catastrophic")
        assert e.is_fatal
        assert not Rows[EntryRow](errors=[e]).success

    def test_unknown_severity_round_trips_as_its_raw_string(self) -> None:
        e = err(severity="catastrophic")
        restored = ResultError.model_validate(e.model_dump(mode="json"))
        assert restored.severity == "catastrophic"
        assert restored == e


# ---------------------------------------------------------------------------
# Provenance — the rebase seam stamps source, structurally
# ---------------------------------------------------------------------------


class TestProvenance:
    def test_with_mount_always_returns_a_copy(self) -> None:
        pathless = err()
        assert pathless.with_mount("/m") is not pathless
        assert pathless.with_mount("/m").source == "/m"

    def test_source_stamps_then_reroots_across_hops(self) -> None:
        e = err(path="/x").with_mount("/inner").with_mount("/outer")
        assert e.source == "/outer/inner"
        assert e.path == "/outer/inner/x"

    def test_root_mount_is_a_real_hop_for_provenance(self) -> None:
        assert err().with_mount("/").source == "/"
        r = Rows[EntryRow](rows=[entry("/a.md")], errors=[err()]).with_mount("/")
        assert r.errors[0].source == "/"
        assert r.paths == ("/a.md",)

    def test_without_mount_inverts_with_mount(self) -> None:
        e = err(path="/x")
        assert e.with_mount("/m").without_mount("/m") == e
        r = Rows[EntryRow](ops=("ls",), rows=[entry("/a.md")], errors=[err(path="/a.md")])
        assert r.with_mount("/m").without_mount("/m") == r

    def test_source_overflow_clamps_to_the_hop_mount(self) -> None:
        # The seam never raises; the nearest addressable locus wins.
        e = err(source=DEEP_LOCAL).with_mount(LONG_MOUNT)
        assert e.source == LONG_MOUNT


# ---------------------------------------------------------------------------
# Rebase overflow — loss on record, never failure, locus reconstructible
# ---------------------------------------------------------------------------


class TestRebaseOverflow:
    def test_overflow_row_becomes_unaddressable_warning_and_rows_survive(self) -> None:
        rebased = Rows[EntryRow](ops=("glob",), rows=[entry(DEEP_LOCAL), entry("/ok.py")]).with_mount(LONG_MOUNT)
        assert rebased.success is True
        assert rebased.paths == (f"{LONG_MOUNT}/ok.py",)
        [warning] = rebased.errors
        assert warning.kind is ErrorKind.unaddressable
        assert warning.severity is Severity.warning
        assert warning.path is None
        assert warning.source == LONG_MOUNT
        assert str(MAX_PATH_LENGTH) in warning.message

    def test_row_at_exactly_the_limit_survives(self) -> None:
        mount = "/" + "m" * 19  # 20 + 1004 == 1024
        rebased = Rows[EntryRow](rows=[entry(DEEP_LOCAL)]).with_mount(mount)
        assert rebased.errors == []
        assert len(rebased.paths[0]) == MAX_PATH_LENGTH

    def test_fit_then_overflow_records_the_entry_local_truth(self) -> None:
        # A path that fits early hops and overflows later must still
        # record the producing frame's path, not an already-rebased one.
        local = "/" + "/".join(["p" * 220] * 4)  # 884 chars
        m1, m2 = "/" + "a" * 100, "/" + "b" * 100
        assert len(m1) + len(local) <= MAX_PATH_LENGTH
        assert len(m2) + len(m1) + len(local) > MAX_PATH_LENGTH
        e = err(kind=ErrorKind.not_found, message="x", path=local).with_mount(m1).with_mount(m2)
        assert e.path is None
        record = (e.data or {})["vfs.overflow"]
        assert record["local_path"] == local
        assert str(e.source) + record["local_path"] == m2 + m1 + local

    def test_overflow_locus_reconstructs_after_three_hops(self) -> None:
        e = err(kind=ErrorKind.not_found, message="missing", path=DEEP_LOCAL)
        hopped = e.with_mount(LONG_MOUNT).with_mount("/b").with_mount("/c")
        assert hopped.path is None
        assert hopped.source == "/c/b" + LONG_MOUNT
        record = (hopped.data or {})["vfs.overflow"]
        assert str(hopped.source) + record["local_path"] == "/c/b" + LONG_MOUNT + DEEP_LOCAL

    def test_overflow_record_is_append_once(self) -> None:
        # The first hop's entry-local path is the truth; later hops must
        # re-root source, never clobber the record.
        e = err(path=DEEP_LOCAL, data={"vfs.overflow": {"local_path": "/already/recorded"}})
        rebased = e.with_mount(LONG_MOUNT)
        assert (rebased.data or {})["vfs.overflow"] == {"local_path": "/already/recorded"}

    def test_row_overflow_warning_source_rebases_on_later_hops(self) -> None:
        first = Rows[EntryRow](rows=[entry(DEEP_LOCAL)]).with_mount(LONG_MOUNT)
        third = first.with_mount("/b").with_mount("/c")
        assert third.errors[0].source == "/c/b" + LONG_MOUNT
        assert third.success is True

    def test_rebase_is_pure(self) -> None:
        r = Rows[EntryRow](rows=[entry(DEEP_LOCAL)])
        r.with_mount(LONG_MOUNT)
        assert r.paths == (DEEP_LOCAL,)
        assert r.errors == []


# ---------------------------------------------------------------------------
# Wire leniency — per-item quarantine, reconciliation, open fields
# ---------------------------------------------------------------------------


class TestWireLeniency:
    def test_corrupt_observation_quarantines_as_warning_and_siblings_survive(self) -> None:
        r = Rows[EntryRow].from_payload(
            {
                "rows": [
                    {"path": "/good/row.txt", "kind": "file"},
                    {"path": "/bad/\x00row", "kind": "file"},
                ],
            }
        )
        assert r.paths == ("/good/row.txt",)
        assert r.success is True
        [quarantine] = r.errors
        assert quarantine.kind is ErrorKind.internal
        assert quarantine.severity is Severity.warning
        assert (quarantine.data or {})["vfs.quarantine"]["item"] == {"path": "/bad/\x00row", "kind": "file"}

    def test_corrupt_error_quarantines_at_error_severity(self) -> None:
        # An unreadable failure fact must not launder the envelope into
        # success.
        r = Rows[EntryRow].from_payload({"errors": [{"message": "kindless"}]})
        assert r.success is False
        [quarantine] = r.errors
        assert quarantine.kind is ErrorKind.internal
        assert quarantine.is_fatal

    def test_strict_restores_raise_on_invalid(self) -> None:
        payload = {"rows": [{"path": "/bad/\x00row", "kind": "file"}]}
        with pytest.raises(ValidationError):
            Rows[EntryRow].from_payload(payload, strict=True)

    def test_hopeless_payload_returns_fatal_internal_never_raises(self) -> None:
        for garbage in ("garbage", None, 42, ["not", "a", "mapping"]):
            r = Rows[EntryRow].from_payload(garbage)
            assert r.success is False
            assert r.errors[0].kind is ErrorKind.internal

    def test_hostile_mapping_is_hopeless_never_raises(self) -> None:
        # A Mapping whose iteration blows up reaches past the per-item
        # quarantine; the outer boundary still returns, never raises.
        class Hostile(Mapping):
            def __getitem__(self, key: object) -> object:
                raise RuntimeError("boom")

            def __iter__(self) -> Iterator[str]:
                raise RuntimeError("boom")

            def __len__(self) -> int:
                return 1

        r = Rows[EntryRow].from_payload(Hostile())
        assert r.success is False
        assert r.errors[0].kind is ErrorKind.internal
        assert "boom" in (r.errors[0].data or {})["vfs.quarantine"]["reason"]

    def test_single_item_payloads_are_wrapped_into_lists(self) -> None:
        r = Rows[EntryRow].from_payload(
            {
                "rows": {"path": "/one.txt", "kind": "file"},
                "errors": {"kind": "vfs.timeout", "message": "slow"},
            }
        )
        assert r.paths == ("/one.txt",)
        assert [e.kind for e in r.errors] == [ErrorKind.timeout]

    def test_oversized_string_item_quarantines_clipped(self) -> None:
        r = Rows[EntryRow].from_payload({"rows": ["x" * (2 * _QUARANTINE_CLIP)]})
        [quarantine] = r.errors
        kept = (quarantine.data or {})["vfs.quarantine"]["item"]
        assert kept.endswith("…")
        assert len(kept) == _QUARANTINE_CLIP + 1

    def test_oversized_unserializable_item_is_kept_as_clipped_repr(self) -> None:
        r = Rows[EntryRow].from_payload({"rows": [{"path": object(), "pad": "y" * (2 * _QUARANTINE_CLIP)}]})
        [quarantine] = r.errors
        kept = (quarantine.data or {})["vfs.quarantine"]["item"]
        assert isinstance(kept, str)
        assert "object object at" in kept
        assert kept.endswith("…")

    def test_small_unserializable_item_still_becomes_a_string_and_survives_the_wire(self) -> None:
        # Even under the clip budget, an unserializable item may not ride
        # raw — the quarantine record itself must stay JSON-serializable.
        r = Rows[EntryRow].from_payload({"rows": [{"path": object()}]})
        [quarantine] = r.errors
        kept = (quarantine.data or {})["vfs.quarantine"]["item"]
        assert isinstance(kept, str)
        assert "object object at" in kept
        assert not kept.endswith("…")
        wire = json.loads(r.to_json())
        assert wire["errors"][0]["data"]["vfs.quarantine"]["item"] == kept

    def test_reconciliation_synthesizes_the_missing_failure(self) -> None:
        r = Rows[EntryRow].from_payload({"success": False, "rows": [], "errors": []})
        assert r.success is False
        [synthesized] = r.errors
        assert synthesized.kind is ErrorKind.internal
        assert (synthesized.data or {})["vfs.claim"] == {"success": False}

    def test_reconciliation_skipped_when_a_fatal_error_survived(self) -> None:
        payload = {"success": False, "errors": [{"kind": "vfs.timeout", "message": "slow"}]}
        r = Rows[EntryRow].from_payload(payload)
        assert r.success is False
        assert len(r.errors) == 1

    def test_claimed_success_is_ignored_and_rederived(self) -> None:
        payload = {"success": True, "errors": [{"kind": "vfs.timeout", "message": "slow"}]}
        assert Rows[EntryRow].from_payload(payload).success is False

    def test_stored_success_is_unrepresentable_at_construction(self) -> None:
        # success= is no longer a field: the type checker rejects the
        # kwarg, and any dict form is stripped then re-derived.
        lying = Rows[EntryRow].model_validate(
            {"success": True, "errors": [err(kind=ErrorKind.not_found, message="gone")]}
        )
        assert lying.success is False

    def test_smuggled_success_extra_never_reaches_the_wire(self) -> None:
        # model_copy/model_construct bypass validation; the wire dict
        # must still carry only the derived verdict.
        r = Rows[EntryRow](errors=[err(kind=ErrorKind.not_found, message="gone")])
        for lying in (
            r.model_copy(update={"success": True}),
            Rows[EntryRow].model_construct(errors=r.errors, success=True),
        ):
            assert lying.success is False
            assert lying.to_payload()["success"] is False

    def test_oversized_quarantined_item_is_clipped(self) -> None:
        # Bound derives from the constant (+1 for the ellipsis) so the
        # clamp size can move without silently desyncing this pin.
        r = Rows[EntryRow].from_payload({"rows": [{"path": "/bad/\x00row", "junk": "Q" * 5000}]})
        item = (r.errors[0].data or {})["vfs.quarantine"]["item"]
        assert isinstance(item, str)
        assert len(item) <= _QUARANTINE_CLIP + 1

    def test_malformed_envelope_field_salvages_validated_items(self) -> None:
        r = Rows[EntryRow].from_payload(
            {
                "ops": "glob",
                "rows": [{"path": "/a.md"}, {"path": "/b.md"}],
                "errors": [{"kind": "vfs.timeout", "message": "slow"}],
            }
        )
        assert r.paths == ("/a.md", "/b.md")
        kinds = {str(e.kind) for e in r.errors}
        assert kinds == {"vfs.timeout", "vfs.internal"}
        assert r.success is False

    def test_novel_fields_survive_a_full_hop(self) -> None:
        payload = refused("read", err()).to_payload()
        payload["errors"][0]["trace_id"] = "abc"
        payload["peer_note"] = "from a newer peer"
        hopped = Rows[EntryRow].from_payload(payload).to_payload()
        assert hopped["errors"][0]["trace_id"] == "abc"
        assert hopped["peer_note"] == "from a newer peer"

    def test_payload_success_is_the_derived_verdict(self) -> None:
        assert Rows[EntryRow](errors=[err()]).to_payload()["success"] is False
        assert Rows[EntryRow](errors=[err(severity=Severity.warning)]).to_payload()["success"] is True


# ---------------------------------------------------------------------------
# Merge under the populated mask — fill by mask, version agree-or-null
# ---------------------------------------------------------------------------


def masked(path: str, populated: set[str], **kwargs: object) -> EntryRow:
    """A row with an explicit mask — fetched-and-null is representable."""
    return EntryRow.model_validate({"path": path, "populated": frozenset(populated) | {"path"}, **kwargs})


class TestMaskedMerge:
    def test_fill_is_mask_driven_never_null_driven(self) -> None:
        # Left fetched content and observed null — that is a fact, and the
        # right's value must not overwrite it.
        left = Rows[EntryRow](rows=[masked("/a.md", {"content", "version"}, version=5)])
        right = Rows[EntryRow](rows=[masked("/a.md", {"content", "version"}, content="ghost", version=5)])
        merged = (left | right).one()
        assert merged.content is None
        assert "content" in merged.populated

    def test_fill_adds_only_never_fetched_fields_and_unions_the_mask(self) -> None:
        left = Rows[EntryRow](rows=[masked("/a.md", {"kind", "version"}, kind="file", version=5)])
        right = Rows[EntryRow](
            rows=[masked("/a.md", {"content", "size_bytes", "version"}, content="x", size_bytes=1, version=5)]
        )
        merged = (left | right).one()
        assert merged.content == "x"
        assert merged.size_bytes == 1
        assert {"kind", "content", "size_bytes", "version"} <= merged.populated

    def test_merged_values_never_exceed_the_mask(self) -> None:
        # The conformance invariant, held by algebra-produced rows too.
        left = Rows[EntryRow](rows=[masked("/a.md", {"kind"}, kind="file")])
        right = Rows[EntryRow](rows=[masked("/a.md", {"content"}, content="x")])
        merged = (left | right).one()
        valued = {f for f in EntryRow.model_fields if f != "populated" and getattr(merged, f) is not None}
        assert valued <= merged.populated

    def test_same_revision_merge_keeps_the_revision(self) -> None:
        left = Rows[EntryRow](rows=[masked("/a.md", {"kind", "version"}, kind="file", version=7)])
        right = Rows[EntryRow](rows=[masked("/a.md", {"content", "version"}, content="x", version=7)])
        assert (left | right).one().version == 7

    def test_cross_revision_merge_nulls_the_revision_but_keeps_it_masked(self) -> None:
        # stat@5 | read@3 must not claim rev-3 content as the rev-5 state:
        # a composite of two snapshots carries no single coordinate.
        left = Rows[EntryRow](rows=[masked("/a.md", {"kind", "version"}, kind="file", version=5)])
        right = Rows[EntryRow](rows=[masked("/a.md", {"content", "version"}, content="x", version=3)])
        merged = (left | right).one()
        assert merged.content == "x"
        assert merged.version is None
        assert "version" in merged.populated

    def test_one_sided_revision_fills_normally(self) -> None:
        left = Rows[EntryRow](rows=[masked("/a.md", {"kind"}, kind="file")])
        right = Rows[EntryRow](rows=[masked("/a.md", {"version"}, version=3)])
        assert (left | right).one().version == 3

    def test_masked_merge_is_associative_across_revision_disagreement(self) -> None:
        a = Rows[EntryRow](rows=[masked("/a.md", {"kind", "version"}, kind="file", version=1)])
        b = Rows[EntryRow](rows=[masked("/a.md", {"content", "version"}, content="x", version=2)])
        c = Rows[EntryRow](rows=[masked("/a.md", {"size_bytes", "version"}, size_bytes=9, version=1)])
        assert ((a | b) | c).one() == (a | (b | c)).one()

    @pytest.mark.parametrize(
        ("left", "right", "version", "vid"),
        [
            pytest.param((5, "a" * 20), (5, "a" * 20), 5, "a" * 20, id="equal-vids-kept"),
            pytest.param((5, "a" * 20), (5, "b" * 20), None, None, id="equal-versions-differing-vids-nulled"),
            pytest.param((5, "a" * 20), (3, "b" * 20), None, None, id="differing-versions-null-both"),
            pytest.param((5, "a" * 20), (3, "a" * 20), None, None, id="a-nulled-version-nulls-the-vid"),
            pytest.param((5, "a" * 20), (None, None), 5, "a" * 20, id="one-sided-fills"),
            pytest.param((5, "a" * 20), (3, None), None, None, id="a-one-sided-vid-nulls-with-the-version"),
        ],
    )
    def test_a_merged_vid_agrees_or_is_null(
        self, left: tuple[int, str], right: tuple[int | None, str | None], version: int | None, vid: str | None
    ) -> None:
        """Mutation guarded: a merge that keeps the left vid where the two rows name two entries."""
        fields = {"kind", "version", "vid"}
        a = Rows[EntryRow](rows=[masked("/a.md", fields, kind="file", version=left[0], vid=left[1])])
        b_fields = {"kind", "version"} if right[1] is None and right[0] is not None else fields
        b_fields = b_fields if right[0] is not None else {"content"}
        b = Rows[EntryRow](rows=[masked("/a.md", b_fields, content="x", version=right[0], vid=right[1])])
        for merged in ((a | b).one(), (b | a).one(), ((a | b) | b).one()):
            assert (merged.version, merged.vid) == (version, vid)
            assert {"version", "vid"} <= merged.populated

    def test_bind_path_decoration_still_fills_across_unrelated_counters(self) -> None:
        # The router's seam: the owner's directory row and the mounted
        # root's row are the same entry from both sides — their counters
        # are unrelated, so the decorated row honestly claims no version.
        # (updated_at is the fill field: a directory lawfully carries it,
        # while the row's invariant nulls its content metrics.)
        stamp = datetime(2026, 7, 22, tzinfo=UTC)
        owner = Rows[EntryRow](rows=[masked("/data", {"kind", "version"}, kind="directory", version=41)])
        child_fields = {"kind", "updated_at", "version"}
        child_root = Rows[EntryRow](rows=[masked("/data", child_fields, kind="directory", updated_at=stamp, version=3)])
        decorated = Rows[EntryRow].merge([owner, child_root], op="ls").one()
        assert decorated.updated_at == stamp
        assert decorated.version is None
        assert {"kind", "updated_at", "version"} <= decorated.populated


# ---------------------------------------------------------------------------
# Boundary rollup — capped at the wire, never in the algebra
# ---------------------------------------------------------------------------


def outage(n: int) -> Rows[EntryRow]:
    merged = Rows[EntryRow]()
    for i in range(n):
        down = Rows[EntryRow](errors=[err(kind=ErrorKind.backend_unavailable, message="down")])
        merged = merged | down.with_mount(f"/m{i}")
    return merged


class TestRollup:
    def test_rollup_groups_by_kind_and_severity(self) -> None:
        r = outage(5) | Rows[EntryRow](errors=[err(severity=Severity.warning, message="slow")])
        payload = r.to_payload(max_errors=3)
        assert len(payload["errors"]) == 3  # outage head + rollup, warning group of one
        rollup = payload["errors"][1]
        assert rollup["data"]["vfs.rollup"]["count"] == 4
        assert len(rollup["data"]["vfs.rollup"]["sources"]) == 4

    def test_rollup_leaves_the_derived_verdict_invariant(self) -> None:
        r = outage(5)
        payload = r.to_payload(max_errors=2)
        assert payload["success"] == r.success
        assert Rows[EntryRow].from_payload(payload).success == r.success

    def test_under_the_cap_nothing_rolls(self) -> None:
        r = outage(3)
        assert len(r.to_payload(max_errors=3)["errors"]) == 3

    def test_rollup_carries_the_retryable_flag(self) -> None:
        # Same kind and severity, split by the transient signal: two
        # groups, and every rolled entry keeps its group's retryable.
        merged = Rows[EntryRow]()
        for i in range(3):
            transient = Rows[EntryRow](errors=[err(kind=ErrorKind.backend_unavailable, message="down", retryable=True)])
            merged = merged | transient.with_mount(f"/t{i}")
        for i in range(3):
            settled = Rows[EntryRow](errors=[err(kind=ErrorKind.backend_unavailable, message="down")])
            merged = merged | settled.with_mount(f"/s{i}")
        payload = merged.to_payload(max_errors=2)
        restored = Rows[EntryRow].from_payload(payload)
        retryable = [e for e in restored.errors if e.retryable]
        settled_back = [e for e in restored.errors if not e.retryable]
        assert len(retryable) == 2 and len(settled_back) == 2  # head + rollup per group
        assert sum(e.data["vfs.rollup"]["count"] for e in retryable if e.data and "vfs.rollup" in e.data) == 2
        assert sum(e.data["vfs.rollup"]["count"] for e in settled_back if e.data and "vfs.rollup" in e.data) == 2

    def test_in_process_nothing_is_ever_dropped(self) -> None:
        assert len(outage(5).errors) == 5


# ---------------------------------------------------------------------------
# Merge policy — demotion only at the fan-out seam, zero-progress rule
# ---------------------------------------------------------------------------


class TestMergePolicy:
    def test_merge_is_the_plain_fold_no_demotion(self) -> None:
        live = Rows[GrepHit](rows=[grep_hit("/a.md")])
        dead = Rows[GrepHit](errors=[err(kind=ErrorKind.backend_unavailable, message="down")])
        merged = Rows[GrepHit].merge([live, dead], op="grep")
        assert merged.success is False
        assert merged.ops == ("grep",)

    def test_merge_branches_demotes_when_any_branch_progressed(self) -> None:
        live = Rows[GrepHit](rows=[grep_hit("/live/hit.txt")]).with_mount("/live")
        dead = Rows[GrepHit](errors=[err(kind=ErrorKind.backend_unavailable, message="down")]).with_mount("/dead")
        merged = Rows[GrepHit].merge_branches([live, dead], op="grep")
        assert merged.success is True
        assert merged.paths == ("/live/live/hit.txt",)
        [demoted] = merged.errors
        assert demoted.severity is Severity.warning
        assert demoted.kind is ErrorKind.backend_unavailable
        assert demoted.source == "/dead"
        assert demoted.retry_class is RetryClass.transient

    def test_merge_branches_stays_fatal_when_every_branch_failed(self) -> None:
        dead_a = Rows[GrepHit](errors=[err(kind=ErrorKind.backend_unavailable, message="down")]).with_mount("/a")
        dead_b = Rows[GrepHit](errors=[err(kind=ErrorKind.backend_unavailable, message="down")]).with_mount("/b")
        merged = Rows[GrepHit].merge_branches([dead_a, dead_b], op="grep")
        assert merged.success is False
        assert all(e.is_fatal for e in merged.errors)

    def test_merge_drops_a_repeated_error_and_keeps_the_first_order(self) -> None:
        a = err(message="a", path="/a")
        b = err(message="b", path="/b", data={"x": 1, "y": 2})
        b_again = err(message="b", path="/b", data={"y": 2, "x": 1})
        b_other = err(message="b", path="/b", data={"x": 9})
        merged = Rows[EntryRow].merge([Rows[EntryRow](errors=[a, b]), Rows[EntryRow](errors=[b_again, a, b_other])])
        assert merged.errors == [a, b, b_other]

    def test_merge_compares_errors_a_number_of_times_linear_in_their_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        compared = 0
        equal = ResultError.__eq__

        def counted(self: ResultError, other: object) -> bool:
            nonlocal compared
            compared += 1
            return equal(self, other)

        monkeypatch.setattr(ResultError, "__eq__", counted)

        def comparisons(n: int) -> int:
            nonlocal compared
            compared = 0
            batches = [Rows[EntryRow](errors=[err(message=f"m{i}", path=f"/p{i}") for i in range(n)]) for _ in range(2)]
            assert len(Rows[EntryRow].merge(batches).errors) == n
            return compared

        assert comparisons(400) <= 2 * comparisons(200) + 2

    def test_an_empty_successful_branch_counts_as_progress(self) -> None:
        empty = Rows[GrepHit](ops=("grep",))
        dead = Rows[GrepHit](errors=[err(kind=ErrorKind.backend_unavailable, message="down")])
        merged = Rows[GrepHit].merge_branches([empty, dead], op="grep")
        assert merged.success is True
        assert merged.errors[0].severity is Severity.warning


def test_merged_slice_bounds_stay_with_the_selected_body() -> None:
    """Merging whole and sliced rows keeps the first sliced operand's body and bounds as one atomic group."""
    whole_text = entry("/a.txt", content="WHOLE BODY", mime_type="text/plain", size_bytes=10, version=1)
    sliced_text = entry("/a.txt", content="WHO", range_start=0, range_length=3, size_bytes=10, version=1)
    sliced_data = entry("/a.txt", data=b"BIN", range_start=4, range_length=3, size_bytes=10, version=1)
    whole_data = entry("/a.txt", data=b"WHOLE_BYTES", mime_type="application/octet-stream", version=1)

    # Whole | sliced and sliced | whole both keep the slice's body + bounds, filling non-body metadata left-wins.
    ws = (Rows[EntryRow](rows=[whole_text]) | Rows[EntryRow](rows=[sliced_text])).one()
    assert (ws.content, ws.data, ws.range_start, ws.range_length, ws.mime_type) == ("WHO", None, 0, 3, "text/plain")
    sw = (Rows[EntryRow](rows=[sliced_text]) | Rows[EntryRow](rows=[whole_text])).one()
    assert (sw.content, sw.data, sw.range_start, sw.range_length, sw.mime_type) == ("WHO", None, 0, 3, "text/plain")

    # Whole text | sliced data drops whole content and excludes content from populated mask.
    wd = (Rows[EntryRow](rows=[whole_text]) | Rows[EntryRow](rows=[sliced_data])).one()
    assert (wd.content, wd.data, wd.range_start, wd.range_length, wd.mime_type) == (None, b"BIN", 4, 3, "text/plain")
    assert "content" not in wd.populated and {"data", "range_start", "range_length"} <= wd.populated

    # Sliced text | whole data keeps sliced text and never pulls in whole data.
    sd = (Rows[EntryRow](rows=[sliced_text]) | Rows[EntryRow](rows=[whole_data])).one()
    assert (sd.content, sd.data, sd.range_start, sd.range_length, sd.mime_type) == (
        "WHO",
        None,
        0,
        3,
        "application/octet-stream",
    )
    assert "data" not in sd.populated

    # Two differently cut slices: first sliced operand wins atomically (content vs data).
    t_then_d = (Rows[EntryRow](rows=[sliced_text]) | Rows[EntryRow](rows=[sliced_data])).one()
    assert (t_then_d.content, t_then_d.data, t_then_d.range_start, t_then_d.range_length) == ("WHO", None, 0, 3)
    d_then_t = (Rows[EntryRow](rows=[sliced_data]) | Rows[EntryRow](rows=[sliced_text])).one()
    assert (d_then_t.content, d_then_t.data, d_then_t.range_start, d_then_t.range_length) == (None, b"BIN", 4, 3)

    # Idempotence and three-row associativity across all whole/sliced triples.
    assert (Rows[EntryRow](rows=[sliced_text]) | Rows[EntryRow](rows=[sliced_text])).one() == sliced_text
    pool = [whole_text, whole_data, sliced_text, sliced_data]
    for a in pool:
        for b in pool:
            for c in pool:
                ra, rb, rc = Rows[EntryRow](rows=[a]), Rows[EntryRow](rows=[b]), Rows[EntryRow](rows=[c])
                assert ((ra | rb) | rc).one() == (ra | (rb | rc)).one()

    # Version mismatch nulls version and vid while preserving the slice group.
    v1_whole = entry("/a.txt", content="OLD", version=1, vid="a" * 20)
    v2_slice = entry("/a.txt", content="NEW", range_start=0, range_length=3, version=2, vid="b" * 20)
    conflicted = (Rows[EntryRow](rows=[v1_whole]) | Rows[EntryRow](rows=[v2_slice])).one()
    assert (conflicted.content, conflicted.range_start, conflicted.range_length) == ("NEW", 0, 3)
    assert conflicted.version is None and conflicted.vid is None
    assert {"version", "vid"} <= conflicted.populated

    # Wire round-trip for empty text slice (0, 0) and data slice (include_bytes=True).
    empty_slice = entry("/a.txt", content="", range_start=0, range_length=0, size_bytes=10, version=1)
    rt_text = Rows[EntryRow].from_payload(Rows[EntryRow](rows=[empty_slice]).to_payload()).one()
    assert rt_text == empty_slice
    rt_data = Rows[EntryRow].from_payload(Rows[EntryRow](rows=[sliced_data]).to_payload(include_bytes=True)).one()
    assert rt_data == sliced_data

    # Default to_payload(include_bytes=False) strips data AND range bounds so no bodiless ghost slice remains.
    stripped = Rows[EntryRow].from_payload(Rows[EntryRow](ops=("read",), rows=[sliced_data]).to_payload()).one()
    assert (stripped.data, stripped.range_start, stripped.range_length) == (None, None, None)
    assert not (stripped.populated & {"data", "range_start", "range_length"})
    merged_after_strip = (Rows[EntryRow](rows=[stripped]) | Rows[EntryRow](rows=[whole_data])).one()
    assert merged_after_strip.data == b"WHOLE_BYTES"

    # Fetched-and-null range bounds are not a slice and never wipe out real bodies or real slices.
    ghost = EntryRow.model_validate(
        {
            "path": "/a.txt",
            "range_start": None,
            "range_length": None,
            "populated": frozenset({"path", "range_start", "range_length"}),
        }
    )
    assert ghost.fused_with(whole_text).content == "WHOLE BODY"
    assert whole_text.fused_with(ghost).content == "WHOLE BODY"
    gw_slice = ghost.fused_with(sliced_text)
    assert (gw_slice.content, gw_slice.range_start, gw_slice.range_length) == ("WHO", 0, 3)


def test_a_slice_keeps_its_verification_on_merge_and_wire() -> None:
    """Equal-path slices keep their range_verified atomically on merge, wire round-trip, and mount rebase."""
    verified_slice = entry("/a.txt", content="WHO", range_start=0, range_length=3, range_verified=True, version=1)
    unverified_slice = entry("/a.txt", content="EXT", range_start=3, range_length=3, range_verified=False, version=1)
    whole = entry("/a.txt", content="WHOLE", mime_type="text/plain", version=1)

    # First sliced operand wins range_verified atomically with its body and bounds.
    v_first = (Rows[EntryRow](rows=[verified_slice]) | Rows[EntryRow](rows=[unverified_slice])).one()
    assert (v_first.content, v_first.range_start, v_first.range_length, v_first.range_verified) == ("WHO", 0, 3, True)
    u_first = (Rows[EntryRow](rows=[unverified_slice]) | Rows[EntryRow](rows=[verified_slice])).one()
    assert (u_first.content, u_first.range_start, u_first.range_length, u_first.range_verified) == ("EXT", 3, 3, False)
    w_then_u = (Rows[EntryRow](rows=[whole]) | Rows[EntryRow](rows=[unverified_slice])).one()
    assert (w_then_u.content, w_then_u.range_verified, w_then_u.mime_type) == ("EXT", False, "text/plain")

    # Explicit False survives wire payload round-trip and mount rebase.
    rebased = Rows[EntryRow](ops=("read",), rows=[unverified_slice]).with_mount("/m")
    restored = Rows[EntryRow].from_payload(rebased.to_payload()).one()
    assert restored.path == "/m/a.txt"
    assert restored.range_verified is False and "range_verified" in restored.populated

    # without_bytes clears range_verified beside range_start/range_length on sliced data rows.
    sliced_bin = entry("/b.bin", data=b"abc", range_start=0, range_length=3, range_verified=False, version=1)
    stripped = sliced_bin.without_bytes()
    assert (stripped.data, stripped.range_start, stripped.range_length, stripped.range_verified) == (
        None,
        None,
        None,
        None,
    )
    assert not (stripped.populated & {"data", "range_start", "range_length", "range_verified"})
