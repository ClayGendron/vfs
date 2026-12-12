"""Recheck stored observations without time, RSS, or throughput thresholds."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
RESULTS = HERE / "results"


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def compare_arms(records, keys):
    arms = defaultdict(dict)
    for r in records:
        arm = "pg" if r["engine"] == "postgres" else r["engine"]
        key = tuple(r[k] for k in keys)
        assert key not in arms[arm]
        arms[arm][key] = r
    assert set(arms) == {"pg", "sqlite"}
    assert arms["pg"].keys() == arms["sqlite"].keys()
    return [(r, arms["sqlite"][k]) for k, r in arms["pg"].items()]


def schedules():
    records = rows(RESULTS / "day.jsonl")
    assert len(records) == 6
    for pg, sqlite in compare_arms(records, ["mode"]):
        for field in ("peak", "sample", "clean_checks", "files_rewritten", "serialized_bytes", "rows_in", "rows_out"):
            assert pg[field] == sqlite[field]
        assert pg["clean_checks"] == 27
        runs = {"binary": 7, "none": 97, "rolling": 2}[pg["mode"]]
        assert pg["peak"][:2] == [runs, runs * 4]
        assert pg["peak"][2] <= runs * 3


def crash_and_reclaim():
    records = rows(RESULTS / "recover.jsonl") + rows(RESULTS / "pin.jsonl") + rows(RESULTS / "other-majors.jsonl")
    assert len(records) == 48
    trials = [r for r in records if "dead" in r]
    assert len(trials) == 6
    assert {r.get("server", "17.12") for r in trials if r["engine"] == "pg"} == {
        "15.20",
        "16.16",
        "17.12",
        "18.7",
        "19.0",
    }
    assert all(
        (r["dead"], r["kept"], r["replayed"], r["checked"], r["stale_published"]) == (42, 2, 1, 6, 0) for r in trials
    )
    assert len({r["digest"] for r in records if r.get("phase") == "fold"}) == 1
    phases = [r for r in records if "writes_blocked" in r]
    assert len(phases) == 6
    assert all(r["reads_completed"] == 3 and r["writes_blocked"]["stamping"] == 1 for r in phases)
    assert sum(r["writes_blocked"]["publish"] for r in phases) == 1
    for r in records:
        if "cycles" in r:
            assert r["missing_after_pointer"] == (r["engine"] == "pg")
            assert len(r["cycles"]) == 6
            assert all(c["fresh_read"] == 1 and c["write_blocked"] == int(r["engine"] == "sqlite") for c in r["cycles"])
    races = [r for r in records if "scenario" in r]
    assert len(races) == 18
    assert sum(r["answered"] for r in races) == 144
    assert sum(r["retire_deferred"] for r in races) == 40
    assert sum(r["retries"] for r in races) == 80


def visibility():
    records = rows(RESULTS / "route.jsonl")
    indexes = {(r["engine"], r["n"], r["kind"], r.get("visible")): r for r in records if "engine" in r}
    for engine, calls in (("pg", 6), ("sqlite", 34)):
        for n in (100000, 1000000):
            for shape in ("local", "spread"):
                row = indexes[engine, n, shape, None]
                assert row["visits"] == row["rows"] == 2500
                assert (row["sql"], row["keys"], row["bytes"]) == (calls, 5632, 659403)
            for pct in (1, 10, 100, 500):
                row = indexes[engine, n, "path", n * pct // 1000]
                pages = (row["visible"] + 999) // 1000
                assert row["grams"][0] == 4 * pages and row["terms"][0] == 2 * pages
            for count in (100, 1000, 10000, 50000):
                base = indexes[engine, 100000, "path", count]
                current = indexes[engine, n, "path", count]
                assert all(current[k] == base[k] for k in ("fences", "grams", "terms", "meta"))
            owner = indexes[engine, n, "owner", n // 1000]
            assert owner["grams"][0] == 4 * (n // 1000)
    assert any(r["kind"] == "rights" and r["checks"] == 16 for r in records)


def persistence():
    inv = rows(RESULTS / "invalidate.jsonl")
    assert len(inv) == 3
    assert {(r["engine"], r["foreign_keys"]) for r in inv} == {("pg", True), ("sqlite", True), ("sqlite", False)}
    for r in inv:
        assert r["stale"] == 0 and r["changed"] == 400 and r["original_calls"] == 4
        assert r["holes"] == 100 * int(r["foreign_keys"])
        assert r["marked"] == 300 + r["holes"]
        if r["engine"] == "sqlite":
            assert r["sqlite_total_changes"] == r["purged"] + r["holes"]
    ((pg, sq),) = compare_arms(rows(RESULTS / "durable.jsonl"), ["ticks"])
    for r in (pg, sq):
        assert r["ticks"] == 120 and r["views"] == 42 and r["tombstones"] == 995
        assert (r["rollbacks"], r["stale_rejected"], r["peak"], r["after_fold"]) == (1, 1, 7, 3)
        assert (r["mask"], r["roots"], r["mask_scan_bytes"]) == (49824, 4224, 2166216)
    for count, work in [(24, 68), (96, 368)]:
        assert sum(i & -i for i in range(1, count + 1)) == work
        assert max(i.bit_count() for i in range(count + 1)) == (4 if count == 24 else 6)


def pages():
    records = rows(RESULTS / "pages.jsonl")
    finals = [r for r in records if r["phase"] in ("cold", "fold")]
    assert len(finals) == 8
    for r in finals:
        r["scale"] = r["files"] if "files" in r else r["pages"] * 1000
    for pg, sq in compare_arms(finals, ["phase", "scale"]):
        assert pg["rows"] == sq["rows"] and pg["payload"] == sq["payload"]
        if pg["phase"] == "fold":
            assert pg["digest"] == sq["digest"]
            assert pg["clean_pages"] == sq["clean_pages"] == 4
        else:
            assert pg["chunks"] == sq["chunks"] == 10 * pg["files"]


def reference():
    runs = rows(RESULTS / "estate-pg.jsonl") + rows(RESULTS / "estate-sqlite.jsonl")
    assert len(runs) == 400
    expected = {(phase, group) for phase in ("cold", "folded") for group in range(1, 101)}
    assert {(r["phase"], r["group"]) for r in runs} == expected
    for a, b in compare_arms(runs, ["phase", "group"]):
        for key in ["framed_bytes", "rows", "digest", "files", "checks"]:
            assert a[key] == b[key]
        assert a["files"] == 100000 * a["group"] and a["checks"] == a["group"]
        assert a["calls"] == a["group"] * (505 if a["phase"] == "cold" else 513)
    folded = {r["group"]: r for r in runs if r["phase"] == "folded" and r["engine"] == "pg"}
    proof = rows(RESULTS / "checked.jsonl")
    assert len(proof) == 30
    assert {(r["source"], r["checks"]) for r in proof} == {
        (source, g) for source in ("sqlite", "pg", "direct") for g in range(10, 101, 10)
    }
    for r in proof:
        for key in ("files", "rows", "framed_bytes", "digest"):
            assert r[key] == folded[r["checks"]][key]
        assert r["pages"] == r["checks"] * 100
        assert r["chunks"] == 10 * r["files"]
    assert folded[100]["files"] == 10000000
    assert folded[100]["rows"] == 26211850


def vocabulary():
    observations = {}
    for file, widths in [("wide", {250, 1000, 2000}), ("spool", {250, 500, 1000, 2000})]:
        items = rows(RESULTS / (file + ".jsonl"))
        assert len(items) == 6 * len(widths)
        assert {r["width"] for r in items} == widths
        for a, b in compare_arms(items, ["width", "phase"]):
            assert a["files"] == b["files"] == 4000
            assert a["phase"] in {"cold", "fold", "checked"}
            keys = ("width", "phase", "digest", "keys", "pages", "bytes", "body_bytes")
            tag = tuple(a.get(k) for k in keys)
            assert tag == tuple(b.get(k) for k in keys)
            assert tag == observations.setdefault(tag[:2], tag)
            if a["phase"] == "cold":
                assert a["body_bytes"] == 26163136
            if a["phase"] == "checked":
                assert a["width"] * a["pages"] == 4000
    for measure in (3, 5):
        values = [observations[(width, "fold")][measure] for width in [250, 500, 1000, 2000]]
        assert all(a > b for a, b in zip(values[:-1], values[1:], strict=True))


def sides():
    paired = compare_arms(rows(HERE.parent / "side" / "visibility.jsonl"), ["measure"])
    assert len(paired) == 5
    for pg, sq in paired:
        for r in (pg, sq):
            assert not r["noop_diff"]
            assert bool(r["hidden_diff"]) == (r["measure"] != "NoneType")
            assert (r["before"] != r["after"]) == (r["measure"] in ("Katz", "PageRank", "InDegree"))
    pairs = compare_arms(rows(HERE.parent / "side" / "stream.jsonl"), ["n", "phase"])
    assert len(pairs) == 15
    for pg, sq in pairs:
        if "digest" in pg:
            assert pg["digest"] == sq["digest"]
            if pg["n"] == 10000:
                assert pg["matched"] == sq["matched"] == 10000
        if "drift" in pg:
            assert pg["drift"] == sq["drift"]
            assert pg["flags"] == sq["flags"] == 1


if __name__ == "__main__":
    schedules()
    crash_and_reclaim()
    visibility()
    pages()
    persistence()
    vocabulary()
    reference()
    sides()
