"""End-to-end evidence from two batches, with equality checked outside the clock."""

from __future__ import annotations

import json
from collections import defaultdict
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


if __name__ == "__main__":
    base = Path(__file__).parent
    verify([json.loads(r) for r in (base / "trials.jsonl").read_text().splitlines()])
