"""The findings table calls a cost red only when the head made it red, and its notes cite computed values."""

from __future__ import annotations

from typing import Any

import pytest

from ..gate import HARNESS_VERSION
from ..report import Finding, comparisons, fill_note, finding_row


def _file(commit: str, **workloads: dict[str, Any]) -> dict[str, Any]:
    meta = {
        "kernel_commit": "k",
        "scale": "small",
        "engine": "postgres",
        "harness_version": HARNESS_VERSION,
        "vfs_commit": commit,
        "vfs_code_commit": commit,
        "snapshot_id": "s",
    }
    rows = [
        {"name": name, "status": "ok", "counts": {"rows": 1, **counts}, "fingerprint": "f", "ms": {"min": 1.0}}
        for name, counts in workloads.items()
    ]
    return {"meta": meta, "workloads": rows}


def _wide(commit: str, wide: int) -> dict[str, Any]:
    return _file(commit, shapes_glob_prefix_wide={"blocks": wide}, shapes_glob_prefix_narrow={"blocks": 1_000})


SHAPE = Finding("A prefixed glob walks every child", "bbbbbbbb", "postgres", "wide_glob_prefix", "engine_work", True)


@pytest.mark.parametrize(
    ("below", "head", "verdict"),
    [
        (1_000, 40_000, "red"),
        (40_000, 40_000, "red, also red below"),
        (40_000, 1_000, "not red, an improvement"),
        (1_000, 1_000, "not red"),
    ],
)
def test_a_shape_finding_is_red_only_when_the_head_made_it_red(below: int, head: int, verdict: str) -> None:
    row = finding_row(SHAPE, _wide("aaaaaaaa", below), _wide("bbbbbbbb", head))
    assert row.endswith(f"| {verdict} |")


def test_a_standing_shape_shows_both_values() -> None:
    row = finding_row(SHAPE, _wide("aaaaaaaa", 40_000), _wide("bbbbbbbb", 41_000))
    assert "| 40.00 | 41.00 |" in row


def test_a_workload_finding_reads_the_rule_against_the_head_below() -> None:
    finding = Finding("Bytes follow the grants", "bbbbbbbb", "postgres", "w", "bytes_sent")
    below, head = _file("aaaaaaaa", w={"bytes_sent": 400}), _file("bbbbbbbb", w={"bytes_sent": 33_000})
    assert finding_row(finding, below, head).endswith("| 400 | 33000 | red |")


def test_a_note_cites_values_computed_from_the_files() -> None:
    below, head = _file("aaaaaaaa", w={"blocks": 3_032}), _file("bbbbbbbb", w={"blocks": 61})
    note = "the call read {below:w:blocks} blocks below and {head:w:blocks} on the head"
    assert fill_note(note, below, head) == "the call read 3032 blocks below and 61 on the head"


def test_a_note_without_a_computed_value_is_refused() -> None:
    with pytest.raises(ValueError, match="cites no value"):
        fill_note("the review measured 38,478 entries", _file("a"), _file("b"))


def test_a_workload_finding_skipped_for_statistics_passes_says_so() -> None:
    finding = Finding("Bytes follow the grants", "bbbbbbbb", "postgres", "w", "bytes_sent")
    below, head = _file("aaaaaaaa", w={"bytes_sent": 400}), _file("bbbbbbbb", w={"bytes_sent": 33_000})
    head["workloads"][0]["statistics_statements"] = 6
    assert finding_row(finding, below, head).endswith("| skipped: statistics passes differ |")


def test_the_comparison_names_the_workloads_whose_statistics_passes_differ() -> None:
    below, head = _file("aaaaaaaa", w={"statements": 4}), _file("bbbbbbbb", w={"statements": 10})
    head["workloads"][0]["statistics_statements"] = 6
    lines = comparisons({"postgres": [below, head]})
    assert "Statistics passes differ on 1 workload, whose additive counts are not gated: `w`." in lines
