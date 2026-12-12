"""End-to-end evidence from two batches, with equality checked outside the clock."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path


def verify(trials):
    groups = defaultdict(set)
    modes = set()
    for row in trials:
        db, mode, c, size = row["engine"], row["mode"], row["confirmation"], row["batch"] * 10
        modes.add((db, mode))
        pages, tail = divmod(size, 4096)
        n = 2 * (pages + bool(tail))
        assert c["pages"] == n
        assert sum(r["embedded"] for r in row["reports"]) == c["rows"] == row["answered"] == 2 * size
        assert not row["null_rows"] and row["pending"]
        assert row["hash_vector_sha256"]
        groups[size].add(row["hash_vector_sha256"])
        if mode == "original":
            assert c["updates"] == 2 * size
        elif db == "pg":
            assert c["updates"] == c["copies"] == n == c["ddl"] // 2
            assert c["copy_bytes"] == 2 * size * 1046 + 21 * n
        else:
            assert c["updates"] == 2 * (pages * 11 + (tail + 399) // 400)
        if mode == "rollback":
            assert c["rollbacks"] == c["replays"] == n
    assert modes == {(db, m) for db in ("pg", "sqlite") for m in ("original", "rollback", "bulk")}
    assert all(len(digests) == 1 for digests in groups.values())


def cadence(base):
    reference = [json.loads(r) for r in (base.parent / "embedding/cases.jsonl").read_text().splitlines()]
    hashes = {r["hash_vector_sha256"] for r in reference if r.get("trial") == "live-standard"}
    assert len(hashes) == 1
    events = [json.loads(r) for r in (base / "cadence.jsonl").read_text().splitlines()]
    assert len(events) == 52
    late = [json.loads(r) for r in (base / "deferred.jsonl").read_text().splitlines()]
    for engine, rows in (
        ("pg", [r for r in events if r["engine"] == "pg"]),
        ("sqlite", [r for r in events if r["engine"] == "sqlite"]),
        ("deferred", late),
    ):
        assert len(rows) == 26
        seed, *middle, end = rows
        assert seed["kind"] == "seed" and end["kind"] == "drain"
        assert seed["cycles"] == 12 and seed["files"] == 10000
        for record in (seed, end):
            current = record["state"]
            assert current["chunks"] == current["docs"] == 200010 and current["nulls"] == 0
        assert end["files"] == 120000 and end["hash_vector_sha256"] in hashes
        incoming = completed = 0
        counts = Counter()
        for r in middle:
            if r["kind"] == "write":
                incoming += 1
                assert r["batch"] == incoming and r["cohort"] == (incoming - 1) % 2
                assert r["revision"] == (1 if incoming > 10 else (incoming - 1) // 2 + 2)
            else:
                completed += 1
                assert r["kind"] == "pass" and r["batch"] == completed <= incoming
                assert r["queued"] == incoming - completed
                assert not r["warnings"]
                assert r["stages"].get("peak_known", 0) <= 4096
                counts.update(r["result"])
        assert completed == incoming == 12
        assert all(counts[k] == v for k, v in end["totals"].items())
        assert counts["embedded"] == end["waits"][0]["landing_parameters"] == 1200000
        assert counts["cached"] == counts["truncated"] == counts["refused"] == counts["unembedded"] == 0
        assert seed["state"]["index_docs"] == 200010 and end["state"]["index_docs"] == 1400010
        assert end["state"]["dirty"] == 0
        if engine == "deferred":
            assert all(r["engine"] == "pg" for r in rows)
            assert end["state"]["graph_bytes"] == 0 and end["rebuilt"]["graph_bytes"] > 0
            assert end["rebuilt"]["chunks"] == end["rebuilt"]["docs"] == 200010
        if engine == "pg":
            assert seed["state"]["graph_bytes"] > 0 and end["state"]["graph_bytes"] > 0


if __name__ == "__main__":
    base = Path(__file__).parent
    verify([json.loads(r) for r in (base / "trials.jsonl").read_text().splitlines()])
    cadence(base)
