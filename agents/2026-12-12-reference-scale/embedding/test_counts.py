"""Count and equivalence checks over captured runs. A rerun makes the same checks in the driver."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
CASES = [json.loads(line) for line in (HERE / "cases.jsonl").read_text().splitlines()]


def test_account_for_every_vector() -> None:
    for case in CASES:
        report = case["reports"]
        assert sum(r["embedded"] for r in report) == case["answered"]
        assert sum(r["tokens"] for r in report) == 103 * case["answered"]
        assert sum(r["requests"] for r in report) == sum(case["batches_by_size"].values())
        assert sum(int(k) * n for k, n in case["batches_by_size"].items()) == case["answered"]
        assert sum(r["cached"] for r in report) == (499 if case["twins"] else 0)
        assert sum(r["unembedded"] for r in report) == case["null_rows"]
        assert case["null_rows"] + sum(r["embedded"] + r["cached"] for r in report) == 10 * case["files"]
        assert case["source_bytes"] == 412 * case["answered"]
        if case["pending"]:
            assert case["stages_s_and_counts"]["peak_known"] <= 4096
        if "waits" in case:
            assert case["waits"]["maintenance"]["landing_parameters"] == case["files"] * 10 - case["null_rows"]


def test_outage_recovery() -> None:
    recovered = [case for case in CASES if case["outage"]]
    assert {(r["engine"], r["pending"]) for r in recovered} == {
        (engine, pending) for engine in ("pg", "sqlite") for pending in (True, False)
    }
    for case in recovered:
        assert (case["answered"], case["failed"], case["null_rows"]) == (4096, 904, 904)
        filled = 904 if case["pending"] else 0
        assert case["refresh_recovery"] == {"filled": filled, "left": 904 - filled}
        assert case["rebuild_recovery"] == {"filled": 904 - filled, "left": 0}


def test_same_stored_floats() -> None:
    rows = [c for c in CASES if c["overwrite"] and c["files"] == 1000]
    assert {c["engine"] for c in rows} == {"pg", "sqlite"}
    assert len({r["hash_vector_sha256"] for r in rows}) == 1
    assert all(r["null_rows"] == 0 for r in rows)
    for engine in ("pg", "sqlite"):
        assert {r["pending"] for r in rows if r["engine"] == engine} == {False, True}


def test_provider_batching() -> None:
    digests = set()
    for path in ("kernel.json", "second-kernel.json"):
        data = json.loads((HERE / "observations" / path).read_text())
        assert data["chunks"] == 20_000
        assert {r["concurrency"] for r in data["runs"]} == {1, 4}
        digests.update(r["sha256"] for r in data["runs"])
        assert all(r["provider_requests"] == 10 for r in data["runs"])
        assert data["tail_pair"]["equal"] and not data["tail_pair"]["equal_without_cut"]
        assert data["tail_pair"]["vfs_truncated"] == 0
    assert len(digests) == 1


def test_snapshot_after_race() -> None:
    outcomes = [json.loads(line) for line in (HERE / "race.jsonl").read_text().splitlines()]
    assert {r["engine"] for r in outcomes} == {"pg", "sqlite"}
    assert len({tuple(p["sha256"] for p in r["probes"]) for r in outcomes}) == 1
    for result in outcomes:
        assert len(result["probes"]) == 18
        for probe in result["probes"]:
            assert probe["reader_returned"] and probe["reader_waits"] == 0
            assert bool(probe["producer_wait_events"]) != probe["producer_returned"]
            expected = (
                result["engine"] == "sqlite"
                or probe["phase"] == "publish_epoch"
                or (probe["target"] == "changed" and probe["phase"] in {"chunk_dirty", "publish_delta"})
            )
            assert bool(probe["producer_wait_events"]) == expected


def test_stream_progress_counts_committed_rows_separately() -> None:
    snapshots = [json.loads(line) for line in (HERE / "observations/stress.jsonl").read_text().splitlines()]
    assert any(row["committed"]["landed"] == 100_010 for row in snapshots)
    assert all(row["committed"]["landed"] <= row["committed"]["chunks"] for row in snapshots)
    assert all(row["pg_update"]["calls"] == row["pg_update"]["rows"] for row in snapshots)


def test_same_named_write_shape() -> None:
    cases = [json.loads(line) for line in (HERE / "observations/pin.jsonl").read_text().splitlines()]
    assert {(p["engine"], p["verb"]) for p in cases} == {
        (engine, verb) for engine in ("sqlite", "pg") for verb in ("create", "overwrite")
    }
    for case in cases:
        assert case["sqlalchemy"] == case["with_partial_index"] == len(case["verbs"])


def test_pair_consistency() -> None:
    profiled = [r for r in CASES if "trial" in r and "hash_vector_sha256" in r]
    for row in profiled:
        if "update_totals" in row:
            counts = row["update_totals"]
            assert counts["calls"] == counts["rows"] == row["files"] * 10
        assert row["stages_s_and_counts"]["pages"] == len(row["reports"]) * ((row["batch"] * 10 + 4095) // 4096)
        matching = [r for r in profiled if (r["files"], r["twins"]) == (row["files"], row["twins"])]
        assert len({x["hash_vector_sha256"] for x in matching}) == 1


def test_two_full_batches() -> None:
    burst = [case for case in CASES if case.get("trial") in ("burst-pending", "live-standard")]
    assert len(burst) == 4 and len({(case["trial"], case["engine"]) for case in burst}) == 4
    assert {r["engine"] for r in burst} == {"pg", "sqlite"}
    for case in burst:
        assert case["pending"] == (case["trial"] == "burst-pending")
        assert not case["deferred"] and not case["overwrite"]
        assert case["stages_s_and_counts"]["peak_known"] == (4096 if case["pending"] else 100000)
        assert case["batch"] == 10_000 and case["files"] == 20_000
        assert case["answered"] == 200_000 and case["null_rows"] == 0
        assert case["stages_s_and_counts"]["pages"] == 50
        assert [r["requests"] for r in case["reports"]] == [49, 49]
        assert [r["embedded"] for r in case["reports"]] == [100_000, 100_000]
        assert case["next_write_finished_inside_refresh"] == [True]


def test_repair_after_actual_interruption() -> None:
    blocked, retry, repaired = [
        json.loads(line) for line in (HERE / "observations/crash.jsonl").read_text().splitlines()
    ]
    assert blocked["status"] == ["conflict"] and not blocked["calls"]
    assert blocked["after"] == retry["before"]
    assert retry["success"] and not retry["calls"]
    assert retry["after"] == repaired["before"]
    missing = repaired["before"]["chunks"] - repaired["before"]["vectors"]
    assert repaired["verified"] == missing == sum(repaired["calls"])
    assert repaired["after"]["vectors"] == repaired["after"]["chunks"]
    assert blocked["pg_updates_before"]["rows"] - blocked["before"]["vectors"] < 4096
