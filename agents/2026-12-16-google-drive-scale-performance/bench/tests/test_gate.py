"""The gate's rules, shape checks and accepted entries, on hand-made result pairs."""

from __future__ import annotations

from typing import Any

import pytest

from ..accepted import Accepted
from ..gate import HARNESS_VERSION, RefusedError, Verdict, check_comparable, check_shapes, compare, failed, render


def _meta(**changes: Any) -> dict[str, Any]:
    meta = {
        "kernel_commit": "db76e4b3b",
        "scale": "small",
        "engine": "postgres",
        "harness_version": HARNESS_VERSION,
        "vfs_commit": "29591618",
    }
    meta.update(changes)
    return meta


def _result(meta: dict[str, Any], workloads: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"meta": meta, "workloads": workloads or []}


@pytest.mark.parametrize("field", ["kernel_commit", "scale", "engine", "harness_version"])
def test_refuses_files_that_measured_different_things(field: str) -> None:
    with pytest.raises(RefusedError, match=field):
        check_comparable(_result(_meta()), _result(_meta(**{field: "other"})))


def test_accepts_files_from_two_heads_of_the_same_corpus() -> None:
    check_comparable(_result(_meta()), _result(_meta(vfs_commit="1bc11eba")))


# ---------------------------------------------------------------------------
# Rules of the comparison
# ---------------------------------------------------------------------------

COUNTS = {
    "statements": 10,
    "round_trips": 10,
    "connections": 0,
    "ramp_round_trips": 0,
    "bytes_sent": 10_000,
    "bytes_received": 100_000,
    "largest_flight_sent": 5_000,
    "largest_flight_received": 50_000,
    "blocks": 1_000,
    "temp_blocks_written": 0,
    "wal_bytes": 0,
    "rows": 10,
}


def _workload(name: str = "w", status: str = "ok", fp: str = "f", **counts: Any) -> dict[str, Any]:
    merged = {**COUNTS, **counts}
    return {
        "name": name,
        "status": status,
        "counts": merged,
        "background": {"statements": counts.get("bg_statements", 0)},
        "fingerprint": fp,
        "ms": {"median": 1.0, "min": counts.get("best_ms", 1.0), "runs": [1.0]},
    }


def _pair(**counts: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    return _result(_meta(), [_workload()]), _result(_meta(), [_workload(**counts)])


def _kinds(verdicts: list[Verdict]) -> dict[tuple[str, str], str]:
    return {(v.workload, v.count): v.kind for v in verdicts}


def test_a_rise_in_bytes_sent_alone_turns_the_gate_red() -> None:
    verdicts = compare(*_pair(bytes_sent=97_565))
    assert _kinds(verdicts) == {("w", "bytes_sent"): "regression"}
    assert failed(verdicts)


def test_a_fall_is_an_improvement_and_never_red() -> None:
    verdicts = compare(*_pair(bytes_sent=261, round_trips=4))
    assert _kinds(verdicts) == {("w", "bytes_sent"): "improvement", ("w", "round_trips"): "improvement"}
    assert not failed(verdicts)


@pytest.mark.parametrize(
    ("count", "value", "red"),
    [
        ("round_trips", 11, True),
        ("statements", 11, True),
        ("connections", 1, True),
        ("ramp_round_trips", 1, True),
        ("bytes_sent", 11_000, False),
        ("bytes_sent", 11_025, True),
        ("bytes_received", 100_900, False),
        ("largest_flight_received", 56_000, True),
        ("blocks", 1_199, False),
        ("blocks", 1_260, True),
        ("vm_steps", 1_000, False),
        ("temp_blocks_written", 1, True),
        ("wal_bytes", 16_384, False),
        ("wal_bytes", 16_385, True),
        ("rows", 9, True),
    ],
)
def test_each_rule_has_its_own_threshold(count: str, value: int, red: bool) -> None:
    assert failed(compare(*_pair(**{count: value}))) is red


def test_temporary_blocks_turn_red_only_from_zero() -> None:
    base = _result(_meta(), [_workload(temp_blocks_written=5)])
    current = _result(_meta(), [_workload(temp_blocks_written=6)])
    assert not failed(compare(base, current))


def test_steps_follow_their_own_floor() -> None:
    base = _result(_meta(), [_workload(vm_steps=100)])
    assert not failed(compare(base, _result(_meta(), [_workload(vm_steps=2_100)])))
    assert failed(compare(base, _result(_meta(), [_workload(vm_steps=2_200)])))


def test_a_different_answer_is_red() -> None:
    base, current = _result(_meta(), [_workload()]), _result(_meta(), [_workload(fp="g")])
    assert _kinds(compare(base, current)) == {("w", "fingerprint"): "regression"}


def test_background_work_is_gated_in_the_call_total() -> None:
    assert _kinds(compare(*_pair(bg_statements=3))) == {("w", "statements"): "regression"}


def test_work_that_moves_between_the_call_and_the_background_is_no_change() -> None:
    base = _result(_meta(), [_workload(statements=12, bg_statements=0)])
    current = _result(_meta(), [_workload(statements=9, bg_statements=3)])
    assert compare(base, current) == []


def test_a_workload_that_became_slow_is_red_and_one_absent_is_reported_only() -> None:
    base = _result(_meta(), [_workload("a"), _workload("b")])
    current = _result(_meta(), [_workload("a", status="slow")])
    assert _kinds(compare(base, current)) == {("a", "status"): "regression", ("b", "status"): "absent"}


def test_an_accepted_regression_is_printed_apart_and_passes() -> None:
    accepted = (Accepted("w", "bytes_sent", 100_000, "the caller's grants travel with each statement"),)
    verdicts = compare(*_pair(bytes_sent=97_565), accepted=accepted)
    assert _kinds(verdicts) == {("w", "bytes_sent"): "accepted"}
    assert not failed(verdicts)
    assert "accepted" in render(verdicts)


def test_an_acceptance_holds_only_up_to_its_bound() -> None:
    accepted = (Accepted("w", "bytes_sent", 50_000, "bounded"),)
    assert failed(compare(*_pair(bytes_sent=97_565), accepted=accepted))


def test_render_names_workload_count_values_and_ratio() -> None:
    line = render(compare(*_pair(bytes_sent=97_565)))
    assert "w" in line and "bytes_sent" in line and "10000" in line and "97565" in line and "9.76x" in line


# ---------------------------------------------------------------------------
# Shape checks
# ---------------------------------------------------------------------------


def _shaped(**pairs: dict[str, Any]) -> dict[str, Any]:
    return _result(_meta(), [_workload(name, **counts) for name, counts in pairs.items()])


def test_a_prefixed_glob_in_the_wide_directory_may_cost_three_times_the_narrow_one() -> None:
    within = _shaped(shapes_glob_prefix_wide={"blocks": 300}, shapes_glob_prefix_narrow={"blocks": 100})
    beyond = _shaped(shapes_glob_prefix_wide={"blocks": 6_008}, shapes_glob_prefix_narrow={"blocks": 1})
    assert _kinds(check_shapes(within))[("wide_glob_prefix", "engine_work")] == "pass"
    assert _kinds(check_shapes(beyond))[("wide_glob_prefix", "engine_work")] == "regression"


def test_engine_work_is_blocks_or_steps_by_engine() -> None:
    steps = _shaped(
        shapes_glob_prefix_wide={"blocks": None, "vm_steps": 600_800},
        shapes_glob_prefix_narrow={"blocks": None, "vm_steps": 100},
    )
    assert _kinds(check_shapes(steps))[("wide_glob_prefix", "engine_work")] == "regression"


def test_a_shape_with_a_missing_workload_is_absent() -> None:
    assert _kinds(check_shapes(_shaped()))[("wide_glob_prefix", "engine_work")] == "absent"


def test_the_hostile_check_compares_two_best_clocks() -> None:
    hostile = _shaped(hostile_refresh_2={"best_ms": 7_300.0}, control_refresh_2={"best_ms": 300.0})
    assert _kinds(check_shapes(hostile))[("hostile_tokens", "best_ms")] == "regression"


def test_a_search_past_eight_grants_spills_nothing() -> None:
    spilled = _shaped(ladder_search_vector_g00009_warm={"temp_blocks_written": 3})
    assert _kinds(check_shapes(spilled))[("search_9_grants_spills_nothing", "temp_blocks_written")] == "regression"


def test_an_accepted_shape_passes() -> None:
    beyond = _shaped(shapes_glob_prefix_wide={"blocks": 6_008}, shapes_glob_prefix_narrow={"blocks": 1})
    accepted = (Accepted("wide_glob_prefix", "engine_work", 10_000, "a bounded walk"),)
    verdicts = check_shapes(beyond, accepted=accepted)
    assert _kinds(verdicts)[("wide_glob_prefix", "engine_work")] == "accepted"
    assert not failed(verdicts)
