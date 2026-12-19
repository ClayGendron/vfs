"""The gate's rules, shape checks and accepted entries, on hand-made result pairs."""

from __future__ import annotations

from typing import Any

import pytest

from ..accepted import Accepted
from ..gate import (
    HARNESS_VERSION,
    SHAPES,
    RefusedError,
    Verdict,
    check_comparable,
    check_shapes,
    compare,
    failed,
    render,
    render_run_shapes,
)


def _meta(**changes: Any) -> dict[str, Any]:
    meta = {
        "kernel_commit": "db76e4b3b",
        "scale": "small",
        "engine": "postgres",
        "harness_version": HARNESS_VERSION,
        "vfs_commit": "29591618",
        "snapshot_id": "a",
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


def _workload(
    name: str = "w", status: str = "ok", fp: str = "f", background: dict[str, int] | None = None, **counts: Any
) -> dict[str, Any]:
    best = counts.pop("best_ms", 1.0)
    return {
        "name": name,
        "status": status,
        "counts": {**COUNTS, **counts},
        "background": background or {},
        "fingerprint": fp,
        "ms": {"median": 1.0, "min": best, "runs": [1.0]},
    }


def _counts(count: str, value: float) -> dict[str, Any]:
    return {count: value}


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
    ("count", "base", "value", "red"),
    [
        ("round_trips", 10, 11, True),
        ("statements", 10, 11, True),
        ("connections", 0, 1, True),
        ("ramp_round_trips", 0, 1, False),
        ("ramp_round_trips", 0, 2, True),
        # Relative rules: past the ratio but inside the floor is not red; past both is.
        ("bytes_sent", 10_000, 11_020, False),
        ("bytes_sent", 10_000, 11_025, True),
        ("bytes_sent", 1_000, 2_000, False),
        ("bytes_received", 100_000, 110_000, False),
        ("bytes_received", 100_000, 110_001, True),
        ("bytes_received", 1_000, 2_000, False),
        ("largest_flight_sent", 5_000, 6_000, False),
        ("largest_flight_sent", 5_000, 7_000, True),
        ("largest_flight_sent", 1_000, 2_000, False),
        ("largest_flight_received", 50_000, 56_000, True),
        ("largest_flight_received", 1_000, 2_000, False),
        ("blocks", 1_000, 1_199, False),
        ("blocks", 1_000, 1_260, True),
        ("blocks", 100, 299, False),
        ("blocks", 100, 301, True),
        ("vm_steps", 100, 2_100, False),
        ("vm_steps", 100, 2_200, True),
        ("vm_steps", 100_000, 125_000, False),
        ("vm_steps", 100_000, 125_100, True),
        ("wal_bytes", 0, 16_384, False),
        ("wal_bytes", 0, 16_385, True),
        ("wal_bytes", 100_000, 125_000, False),
        ("wal_bytes", 100_000, 125_001, True),
        ("temp_blocks_written", 0, 1, True),
        ("temp_blocks_written", 5, 6, False),
        ("rows", 10, 9, True),
    ],
)
def test_each_rule_has_its_own_threshold(count: str, base: int, value: int, red: bool) -> None:
    before = _result(_meta(), [_workload(**_counts(count, base))])
    after = _result(_meta(), [_workload(**_counts(count, value))])
    assert failed(compare(before, after)) is red


def test_a_different_answer_is_red() -> None:
    base, current = _result(_meta(), [_workload()]), _result(_meta(), [_workload(fp="g")])
    assert _kinds(compare(base, current)) == {("w", "fingerprint"): "regression"}


@pytest.mark.parametrize(
    ("count", "extra"),
    [("statements", 3), ("bytes_sent", 5_000), ("blocks", 1_000), ("vm_steps", 50_000), ("wal_bytes", 50_000)],
)
def test_background_work_is_gated_in_the_call_total(count: str, extra: int) -> None:
    base = _result(_meta(), [_workload(vm_steps=1_000, wal_bytes=1_000)])
    current = _result(_meta(), [_workload(vm_steps=1_000, wal_bytes=1_000, background={count: extra})])
    assert _kinds(compare(base, current)) == {("w", count): "regression"}


def test_work_that_moves_between_the_call_and_the_background_is_no_change() -> None:
    base = _result(_meta(), [_workload(statements=12)])
    current = _result(_meta(), [_workload(statements=9, background={"statements": 3})])
    assert compare(base, current) == []


def test_a_workload_that_became_slow_is_red_and_one_absent_is_reported_only() -> None:
    base = _result(_meta(), [_workload("a"), _workload("b")])
    current = _result(_meta(), [_workload("a", status="slow")])
    assert _kinds(compare(base, current)) == {("a", "status"): "regression", ("b", "status"): "absent"}


def test_only_common_leaves_out_workloads_absent_from_either_file() -> None:
    base = _result(_meta(), [_workload("a"), _workload("b")])
    current = _result(_meta(), [_workload("a"), _workload("c")])
    assert compare(base, current, only_common=True) == []


def test_an_evicted_statement_skips_the_engine_counts_with_a_line() -> None:
    base = _result(_meta(), [_workload()])
    evicted = {**_workload(blocks=9_000, wal_bytes=90_000, statements=11), "evicted": True}
    kinds = _kinds(compare(base, _result(_meta(), [evicted])))
    assert kinds == {("w", "statements"): "regression", ("w", "engine counts"): "skipped"}


def _passes(statistics: int | None, **counts: Any) -> dict[str, Any]:
    workload = _workload(**counts)
    if statistics is not None:
        workload["statistics_statements"] = statistics
    return _result(_meta(engine="sqlite"), [workload])


def test_statistics_passes_that_differ_skip_every_count_that_adds_up_with_a_line() -> None:
    rises = {"statements": 18, "vm_steps": 4_496_200, "bytes_sent": 90_000, "blocks": 9_000, "wal_bytes": 90_000}
    verdicts = compare(_passes(12, vm_steps=3_271_500), _passes(18, **rises))
    assert _kinds(verdicts) == {("w", "additive counts"): "skipped"}
    assert not failed(verdicts)
    assert "statistics passes differ: 12 against 18 statements" in render(verdicts)


def test_equal_statistics_passes_leave_the_gate_as_it_was() -> None:
    verdicts = compare(_passes(12), _passes(12, statements=11))
    assert _kinds(verdicts) == {("w", "statements"): "regression"}


def test_a_file_without_the_field_reads_as_no_statistics_work() -> None:
    assert _kinds(compare(_passes(None), _passes(0, statements=11))) == {("w", "statements"): "regression"}
    assert _kinds(compare(_passes(None), _passes(6, statements=16))) == {("w", "additive counts"): "skipped"}


def test_rows_and_fingerprint_are_still_gated_when_statistics_passes_differ() -> None:
    kinds = _kinds(compare(_passes(12), _passes(18, rows=9, fp="g")))
    assert kinds == {
        ("w", "additive counts"): "skipped",
        ("w", "rows"): "regression",
        ("w", "fingerprint"): "regression",
    }


def test_a_run_prints_one_line_for_the_shape_checks_its_workloads_left_out() -> None:
    lines = render_run_shapes(check_shapes(_wide(10.0))).splitlines()
    assert sum(line.startswith("red ") for line in lines) == 1
    assert lines[-1] == f"{len(SHAPES) - 1} shape checks need workloads this run left out or that errored"
    assert not any(line.startswith("absent") for line in lines)


def test_a_run_counts_apart_the_shape_checks_its_engine_does_not_measure() -> None:
    lines = render_run_shapes(check_shapes(_result(_meta(engine="sqlite")))).splitlines()
    spills = sum(1 for shape in SHAPES if shape.count == "temp_blocks_written")
    assert lines[-2:] == [
        f"{len(SHAPES) - spills} shape checks need workloads this run left out or that errored",
        f"{spills} shape checks read a count this engine does not measure",
    ]


def test_a_different_snapshot_marks_engine_work_of_an_index_workload() -> None:
    base = _result(_meta(), [_workload("search_x"), _workload("stat_x")])
    current = _result(_meta(snapshot_id="b"), [_workload("search_x", blocks=9_000), _workload("stat_x", blocks=9_000)])
    verdicts = compare(base, current)
    assert _kinds(verdicts) == {("search_x", "blocks"): "different_snapshot", ("stat_x", "blocks"): "regression"}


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
# Shape checks: one case per kind, each just inside and just past its bound
# ---------------------------------------------------------------------------


def _shaped(**named: dict[str, Any]) -> dict[str, Any]:
    return _result(_meta(), [_workload(name, **counts) for name, counts in named.items()])


def _shape(result: dict[str, Any], name: str, count: str, baseline: dict[str, Any] | None = None) -> str:
    return _kinds(check_shapes(result, baseline))[(name, count)]


def _two(top: str, bottom: str, count: str, high: float, low: float, **extra: Any) -> dict[str, Any]:
    key = "blocks" if count == "engine_work" else count
    return _shaped(**{top: {key: high, **extra}, bottom: {key: low, **extra}})


SHAPE_CASES = [
    ("wide_glob_prefix", "engine_work", "shapes_glob_prefix_wide", "shapes_glob_prefix_narrow", 3),
    ("wide_ls_member", "engine_work", "shapes_ls_page_wide_member", "shapes_ls_page_narrow_member", 3),
    ("hub_neighborhood", "bytes_received", "graph_neighborhood_d2_l10_hub", "graph_neighborhood_d2_l10_star", 3),
    ("hub_neighborhood", "engine_work", "graph_neighborhood_d2_l10_hub", "graph_neighborhood_d2_l10_star", 3),
    ("meet_graph_size", "engine_work", "graph_meet_4_seeds_cluster_large", "graph_meet_4_seeds_cluster", 3),
    ("meet_graph_size", "bytes_received", "graph_meet_4_seeds_cluster_large", "graph_meet_4_seeds_cluster", 3),
    (
        "neighborhood_graph_size",
        "engine_work",
        "graph_neighborhood_d6_l10_cluster_large",
        "graph_neighborhood_d6_l10_cluster",
        3,
    ),
    (
        "neighborhood_graph_size",
        "bytes_received",
        "graph_neighborhood_d6_l10_cluster_large",
        "graph_neighborhood_d6_l10_cluster",
        3,
    ),
    ("ladder_glob_10_vs_1", "bytes_sent", "ladder_glob_g00010_warm", "ladder_glob_g00001_warm", 2),
    ("ladder_ls_1000_vs_100", "engine_work", "ladder_ls_g01000_warm", "ladder_ls_g00100_warm", 2),
    ("ladder_stat_10000_vs_1000", "bytes_sent", "ladder_stat_g10000_warm", "ladder_stat_g01000_warm", 2),
    (
        "ladder_search_vector_100_vs_10",
        "engine_work",
        "ladder_search_vector_g00100_warm",
        "ladder_search_vector_g00010_warm",
        2,
    ),
    (
        "aftersearch_overwrite_1000_lexical_g00001_vs_0",
        "engine_work",
        "aftersearch_overwrite_1000_lexical_g00001",
        "aftersearch_0_lexical_g00001",
        1.5,
    ),
    (
        "aftersearch_passes_32_lexical_g01000_vs_passes_1",
        "engine_work",
        "aftersearch_passes_32_lexical_g01000",
        "aftersearch_passes_1_lexical_g01000",
        1.5,
    ),
    (
        "aftersearch_move_1000_vector_g01000_vs_0",
        "engine_work",
        "aftersearch_move_1000_vector_g01000",
        "aftersearch_0_vector_g01000",
        1.5,
    ),
]


@pytest.mark.parametrize(("name", "count", "top", "bottom", "bound"), SHAPE_CASES)
def test_each_shape_check_holds_its_bound(name: str, count: str, top: str, bottom: str, bound: float) -> None:
    low = 100_000
    assert _shape(_two(top, bottom, count, low * bound * 0.99, low), name, count) == "pass"
    assert _shape(_two(top, bottom, count, low * bound * 1.01, low), name, count) == "red"


def test_every_ladder_verb_is_checked_on_every_adjacent_pair_for_bytes_and_work() -> None:
    names = {(s.name, s.count) for s in SHAPES}
    for verb in ("stat", "read", "ls", "glob", "grep", "search_vector", "search_lexical", "traverse"):
        for high, low in ((10, 1), (100, 10), (1_000, 100), (10_000, 1_000)):
            assert (f"ladder_{verb}_{high}_vs_{low}", "bytes_sent") in names
            assert (f"ladder_{verb}_{high}_vs_{low}", "engine_work") in names


def test_a_pair_that_returned_different_rows_is_not_comparable() -> None:
    result = _shaped(
        ladder_glob_g00010_warm={"bytes_sent": 900_000, "rows": 11},
        ladder_glob_g00001_warm={"bytes_sent": 1_000, "rows": 10},
    )
    assert _shape(result, "ladder_glob_10_vs_1", "bytes_sent") == "not_comparable"


def test_a_slow_call_fails_the_graph_size_check() -> None:
    result = _result(
        _meta(),
        [_workload("graph_meet_4_seeds_cluster_large", status="slow"), _workload("graph_meet_4_seeds_cluster")],
    )
    assert _shape(result, "meet_graph_size", "engine_work") == "red"


@pytest.mark.parametrize(
    ("verb", "rung"),
    [
        ("search_vector", "g00001"),
        ("search_lexical", "g10000"),
        ("search_vector", "group1000"),
        ("search_lexical", "scatter5000"),
    ],
)
def test_ranked_search_spills_nothing_at_any_rung(verb: str, rung: str) -> None:
    name = f"{verb}_spills_nothing_{rung}"
    clean = _shaped(**{f"ladder_{verb}_{rung}_warm": {"temp_blocks_written": 0}})
    spilled = _shaped(**{f"ladder_{verb}_{rung}_warm": {"temp_blocks_written": 1}})
    assert _shape(clean, name, "temp_blocks_written") == "pass"
    assert _shape(spilled, name, "temp_blocks_written") == "red"


def test_a_count_the_engine_never_measures_is_absent_even_when_the_call_was_slow() -> None:
    name = "ladder_search_vector_g10000_warm"
    result = _result(_meta(engine="sqlite"), [_workload(name, status="slow")])
    assert _shape(result, "search_vector_spills_nothing_g10000", "temp_blocks_written") == "absent"


def _hostile(h2: float, h4: float, c2: float, c4: float) -> dict[str, Any]:
    return _shaped(
        hostile_refresh_2={"best_ms": h2},
        hostile_refresh_4={"best_ms": h4},
        control_refresh_2={"best_ms": c2},
        control_refresh_4={"best_ms": c4},
    )


def test_the_hostile_check_is_a_doubling_ratio_over_the_control() -> None:
    assert _shape(_hostile(1_000, 2_000, 100, 200), "hostile_tokens", "best_ms") == "pass"
    assert _shape(_hostile(1_000, 2_980, 100, 200), "hostile_tokens", "best_ms") == "pass"
    assert _shape(_hostile(1_000, 3_020, 100, 200), "hostile_tokens", "best_ms") == "red"
    assert _shape(_hostile(1_000, 4_000, 100, 400), "hostile_tokens", "best_ms") == "pass"


def test_engine_work_is_blocks_or_steps_by_engine() -> None:
    steps = _shaped(
        shapes_glob_prefix_wide={"blocks": None, "vm_steps": 600_800},
        shapes_glob_prefix_narrow={"blocks": None, "vm_steps": 100},
    )
    assert _shape(steps, "wide_glob_prefix", "engine_work") == "red"


def test_a_shape_with_a_missing_workload_is_absent() -> None:
    assert _shape(_shaped(), "wide_glob_prefix", "engine_work") == "absent"


# ---------------------------------------------------------------------------
# Shape checks against a baseline: only a change that made a check worse fails
# ---------------------------------------------------------------------------

_WIDE, _NARROW = "shapes_glob_prefix_wide", "shapes_glob_prefix_narrow"


def _wide(ratio: float) -> dict[str, Any]:
    return _two(_WIDE, _NARROW, "engine_work", 1_000 * ratio, 1_000)


@pytest.mark.parametrize(
    ("base", "current", "kind"),
    [
        (2.0, 2.5, "pass"),
        (2.0, 4.0, "regression"),
        (10.0, 12.4, "standing"),
        (10.0, 12.6, "regression"),
        (10.0, 2.0, "improvement"),
    ],
)
def test_a_shape_red_fails_only_when_the_change_made_it_worse(base: float, current: float, kind: str) -> None:
    assert _shape(_wide(current), "wide_glob_prefix", "engine_work", baseline=_wide(base)) == kind


def test_a_standing_red_and_a_red_without_baseline_leave_the_gate_green() -> None:
    assert not failed(check_shapes(_wide(10.0), _wide(10.0)))
    assert not failed(check_shapes(_wide(10.0)))
    assert failed(check_shapes(_wide(10.0), _wide(2.0)))


def test_a_check_the_baseline_could_not_measure_is_red_and_fails_nothing() -> None:
    unknown = _result(_meta(), [_workload(_WIDE, status="error"), _workload(_NARROW)])
    verdicts = check_shapes(_wide(10.0), unknown)
    assert _kinds(verdicts)[("wide_glob_prefix", "engine_work")] == "red"
    assert not failed(verdicts)


def test_an_accepted_shape_passes() -> None:
    accepted = (Accepted("wide_glob_prefix", "engine_work", 10_000, "a bounded walk"),)
    verdicts = check_shapes(_wide(9.0), _wide(1.0), accepted=accepted)
    assert _kinds(verdicts)[("wide_glob_prefix", "engine_work")] == "accepted"
    assert not failed(verdicts)


def test_every_search_after_writes_is_checked_against_the_same_search_after_none() -> None:
    shapes = {s.name: s for s in SHAPES}
    for change in ("overwrite_1000", "move_1000"):
        for search in ("lexical", "vector", "hybrid"):
            for rung in ("g00001", "g01000"):
                shape = shapes[f"aftersearch_{change}_{search}_{rung}_vs_0"]
                assert shape.top == (f"aftersearch_{change}_{search}_{rung}",)
                assert shape.bottom == (f"aftersearch_0_{search}_{rung}",)
                assert (shape.count, shape.bound) == ("engine_work", 1.5)


def test_every_search_after_32_partial_passes_is_checked_against_the_same_search_after_one() -> None:
    shapes = {s.name: s for s in SHAPES}
    for search in ("lexical", "vector", "hybrid"):
        for rung in ("g00001", "g01000"):
            shape = shapes[f"aftersearch_passes_32_{search}_{rung}_vs_passes_1"]
            assert shape.top == (f"aftersearch_passes_32_{search}_{rung}",)
            assert shape.bottom == (f"aftersearch_passes_1_{search}_{rung}",)
            assert (shape.count, shape.bound) == ("engine_work", 1.5)
