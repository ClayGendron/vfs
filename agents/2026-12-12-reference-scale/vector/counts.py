"""Check recorded plans and result invariants. Read the committed runs by default."""

from __future__ import annotations

import csv
import json
import sys
from itertools import product
from pathlib import Path
from typing import Any

import answer
from recall import DEPTH, SETTINGS, SHARES, K, N


def records(root: Path, name: str) -> list[dict[str, Any]]:
    return [json.loads(s) for s in (root / (name + ".jsonl")).read_text().splitlines()]


def recall_cells(rows: list[dict[str, Any]], schema: str, chunks: int) -> None:
    modes = {"exact", "current", "sqlite", *SETTINGS}
    assert len(rows) == len(modes) * len(SHARES)
    assert {(r["mode"], r["share"]) for r in rows} == {(m, f) for m in modes for f in SHARES}
    for cell in rows:
        assert cell["schema"] == schema
        assert cell["n"] == N
        assert 0 <= cell["under_ten"] <= cell["short_windows"] <= N
        low, mid, high = cell["window"]
        assert 0 <= low <= mid <= high <= DEPTH
        hist = {int(k): n for k, n in cell["entry_hist"].items()}
        assert all(0 <= k <= K for k in hist)
        assert sum(hist.values()) == N
        assert cell["entry"] == sum(k * n for k, n in hist.items())
        assert 0 <= cell["chunk"] <= K * N
        if cell["mode"] == "sqlite":
            expected = chunks * cell["share"] // 1000
            assert cell["cosines"] == expected
            assert cell["visits"] >= expected
            assert low == DEPTH
            continue
        graph = cell["plan"]["graph"]
        if cell["mode"] in SETTINGS:
            assert graph
        if cell["mode"] == "exact":
            assert not graph
        if not graph:
            assert cell["chunk"] == cell["entry"] == K * N
            assert low == DEPTH


def frozen_cells(rows: list[dict[str, Any]]) -> None:
    assert len(rows) == 2 * 2 * 2 * len(SHARES)
    assert len({r["vectors"] for r in rows}) == 1
    for share in SHARES:
        cells = [r for r in rows if r["share"] == share]
        assert len({r["paths"] for r in cells}) == 1
        assert {(r["engine"], r["mode"], r["files"]) for r in cells} == {
            (engine, mode, size)
            for engine in ("pg", "lite")
            for mode in ("current", "eligible")
            for size in (100_000, 1_000_000)
        }
        exact = [r for r in cells if r["engine"] == "lite" or r["mode"] == "eligible"]
        assert len({r["ordered_top10"] for r in exact}) == 1
        assert all(r["n"] == N and r["entry"] == r["chunk"] == N * K for r in exact)
        for engine in ("pg", "lite"):
            alternatives = [r for r in cells if r["engine"] == engine and r["mode"] == "eligible"]
            visible_files = 100_000 * share // 1000
            assert all(r["visits"] >= visible_files * 11 for r in alternatives)
            if engine == "lite":
                assert all(r["visits"] == visible_files * 12 for r in alternatives)
            else:
                assert not any(r["plan"]["graph"] for r in alternatives)


def prepared_cells(rows: list[dict[str, Any]]) -> None:
    assert len(rows) == 2 * 3 * len(SHARES)
    assert {(r["schema"], r["cache"], r["share"]) for r in rows} == {
        (graph, cache, share)
        for graph in ("vec1m", "vecmem")
        for cache in ("custom", "generic", "auto")
        for share in SHARES
    }
    for row in rows:
        assert row["custom"] + row["generic"] == row["n"]
        if row["cache"] == "auto":
            assert row["n"] == N
        else:
            assert row["n"] == row[row["cache"]] == 1
        if not row["plan"]["graph"] and row["cache"] != "auto":
            assert row["entry"] == row["chunk"] == K


def setting_cells(root: Path) -> None:
    sweep = records(root, "settings")
    samples = records(root, "contexts")
    modes = {f"ef{ef}_mb{mb}_tuples{limit}" for ef, mb, limit in product((40, 200), (4, 64), (20_000, 500_000))}
    walks = {(r["mode"], r["schema"], r["share"]): r for r in sweep}
    assert len(sweep) == len(walks) == 40
    assert set(walks) == {
        (mode, schema, share) for mode in modes for schema, share in [("vec1m", 1), *(("model", i) for i in SHARES)]
    }
    assert all(r["n"] == N and r["plan"]["graph"] for r in sweep)
    assert len(samples) == 24
    assert {(r["mode"], r["schema"], r["share"]) for r in samples} == {
        (mode, schema, share) for mode in modes for schema, share in (("vec1m", 1), ("model", 1), ("model", 100))
    }
    for r in samples:
        walk = walks[r["mode"], r["schema"], r["share"]]
        assert r["rows"] == walk["plan"]["scans"][0]["out"]
        assert r["samples"] == r["rows"] + 1
        assert 0 < r["high_used"] <= r["high_allocated"]
        assert r["last_used"] <= r["last_allocated"] <= r["high_allocated"]
        assert (r["first_fetch_over"] is not None) == (r["high_allocated"] > r["threshold"])


def build_stats(root: Path) -> None:
    snapshots = []
    for tag in ("10m", "mem"):
        with (root / f"stat{tag}.csv").open() as source:
            (row,) = csv.DictReader(source)
        assert int(row["calls"]) == 1 and int(row["temp_blks_written"]) == 0
        snapshots.append(row)
    spill, fit = snapshots
    assert spill["query"] == fit["query"] and spill["queryid"] == fit["queryid"]
    for field in ("shared_blks_hit", "shared_blks_read"):
        assert int(spill[field]) > int(fit[field]) > 0


def check(root: Path) -> None:
    if root == Path(__file__).with_name("runs"):
        build_stats(root / "ddl")
    answer.check(records(root, "answer")[0])
    builds = records(root, "spill")
    assert [r["mb"] for r in builds] == [128, 16, 16, 128]
    assert all(r["n"] == 100_000 and r["bytes"] > 0 for r in builds)
    assert all(bool(r["messages"]) == (r["mb"] == 16) for r in builds)
    assert min(r["hits"] for r in builds if r["mb"] == 16) > max(r["hits"] for r in builds if r["mb"] == 128)

    recall_cells(records(root, "model"), "model", 100_000)
    for suffix, chunks in (("1m", 1_000_000), ("10m", 10_000_000)):
        schema = "vec" + suffix
        recall_cells(records(root, "gold" + suffix) + records(root, "search" + suffix), schema, chunks)
        alternatives = records(root, "eligible" + suffix)
        assert len(alternatives) == 2 * len(SHARES)
        for cell in alternatives:
            assert cell["schema"] == schema
            assert cell["chunk"] == cell["entry"] == K
            visible = chunks * cell["share"] // 1000
            assert cell["visits"] >= visible
            if cell["engine"] == "lite":
                assert cell["visits"] == visible + 2 * (visible // 10)
            else:
                assert not cell["plan"]["graph"]
    reused = records(root, "gold10m")
    for row in reused:
        row["schema"] = "vecmem"
    recall_cells(reused + records(root, "searchmem"), "vecmem", 10_000_000)
    precision = records(root, "precision")
    assert len(precision) == len(SHARES)
    assert all(r["sqlite_exact_checks"] == N for r in precision)
    for size in ("small", "large"):
        pairs = records(root, "pair-" + size)
        assert {(r["engine"], r["mode"]) for r in pairs} == {("pg", "current"), ("pg", "exact"), ("lite", "current")}
        for pair in pairs:
            if pair["mode"] == "current" and pair["engine"] == "pg" and size == "large":
                assert pair["graph"] == [True, True] and pair["errors"] == [0, 0]
                assert set(pair["different"]) == {"rows", "legs"} and pair["hits"] == [K, 0]
            if pair["mode"] == "exact" or pair["engine"] == "lite":
                assert pair["different"] == [] and pair["hits"] == [K, K]
                assert not any(pair["graph"])
    controls = root / "controls" if (root / "controls").is_dir() else root
    frozen_cells(records(controls, "frozen"))
    prepared_cells(records(controls, "prepared"))
    setting_cells(controls)
    fixed = records(controls, "fixed")
    assert len(fixed) == 15
    assert len({r["vector_digest"] for r in fixed if "schema" in r}) == 1
    exact = [r for r in fixed if "schema" in r and r["mode"] != "walk"]
    assert len(exact) == 6 and len({r["ordered_top10"] for r in exact}) == 1
    assert all(r["n"] == N and r["entry"] == r["chunk"] == N * K for r in exact)
    for r in fixed:
        if "schema" not in r and r["mode"] != "walk":
            assert r["different_top10"] == 0


def grades(root: Path) -> None:
    sys.stdout.write("fixture\tmode\tper_thousand\tentry_recall\tchunk_recall\tworst_entry_recall\tentry_bar\n")
    for name in ("model", "search1m", "search10m", "searchmem"):
        for r in records(root, name):
            if r["mode"] == "exact":
                continue
            hits = r["entry"]
            slots = r["n"] * K
            worst = min(int(n) for n in r["entry_hist"]) / K
            grade = "pass" if 100 * hits >= 95 * slots else "below 0.95"
            fields = [r["schema"], r["mode"], r["share"], hits / slots, r["chunk"] / slots, worst, grade]
            sys.stdout.write("\t".join(str(v) for v in fields) + "\n")


if __name__ == "__main__":
    path = Path(sys.argv[1]) if sys.argv[1:] else Path(__file__).with_name("runs")
    check(path)
    grades(path)
