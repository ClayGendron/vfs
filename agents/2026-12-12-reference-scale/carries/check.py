"""Compare the two engines to independent tick accounting, with no timing criteria."""

from __future__ import annotations

import json
from pathlib import Path


def cases(engine, start):
    rows = (Path(__file__).parent / f"{engine}-{start}.jsonl").read_text().splitlines()
    assert len(rows) == 96
    records = [json.loads(row) for row in rows]
    # Count the fresh id sets in the declared input, independently of the table generator.
    sizes = [45000 if start <= tick < start + 24 else 2500 for tick in range(1, 97)]
    assert sum(sizes) == 1260000
    stack = []
    for tick, r in enumerate(records, 1):
        assert (r["engine"], r["tick"], r["night_start"], r["bands"]) == (engine, tick, start, 45000)
        w = r["work"]
        n = sizes[tick - 1]
        assert w["fresh"] == n
        left, span = tick, 1
        inputs = []
        while stack and stack[-1][0] == span:
            _, previous = stack.pop()
            inputs.append(previous)
            left -= span
            span *= 2
        assert left == r["first"] and w["written"] == sum(sizes[left - 1 : tick])
        for key in ("pages", "keys", "docs"):
            assert w.get("input_" + key, 0) == sum(q["work"]["written" if key == "docs" else key] for q in inputs)
        assert w.get("decoded_docs", 0) - w.get("clipped_docs", 0) == w.get("input_docs", 0)
        assert w["pages"] * 1000 >= w["written"]
        stack.append((span, r))
        assert len(stack) == r["runs"] == tick.bit_count()
        assert sum(q["work"]["written"] for _, q in stack) == sum(sizes[:tick])
        assert r["single"]["g"] <= 4 * r["runs"] and r["single"]["t"] <= 3 * r["runs"]
        assert r["whole"]["g"] <= 4 * sum(q["work"]["pages"] for _, q in stack)
        assert r["whole"]["t"] <= 3 * sum(q["work"]["pages"] for _, q in stack)
        if tick < 96:
            assert r["checked"] == min(w["pages"], 2)
        else:
            assert r["checked_chunks"] == 12600000
            assert r["checked"] == sum(q["work"]["pages"] for _, q in stack)
    assert records[63]["work"]["written"] == 1180000
    assert max(r["runs"] for r in records) == 6
    assert sum(r["aggregated"] for r in records) == 11
    return records


def verify():
    keep = ("tick", "first", "work", "runs", "digest", "clean", "single", "whole", "checked", "checked_chunks")
    traces = {}
    for start in (1, 41):
        pg = cases("pg", start)
        other = cases("sqlite", start)
        for left, right in zip(pg, other, strict=True):
            for key in keep:
                assert left[key] == right[key], (start, left["tick"], key)
        traces[start] = pg
    assert sum(r["work"]["written"] for r in traces[1]) == 5850000
    assert sum(r["work"]["written"] for r in traces[41]) == 4150000
    for start, units in [(1, 68), (41, 124)]:
        rows = traces[start][start - 1 : start + 23]
        actual = sum(r["work"]["written"] for r in rows)
        assert sum(r["tick"] - r["first"] + 1 for r in rows) == units
        if start == 1:
            assert actual == 68 * 45000
        else:
            assert actual == sum(
                min(r["tick"] - 40, r["tick"] - r["first"] + 1) * 45000 + max(0, 41 - r["first"]) * 2500 for r in rows
            )


if __name__ == "__main__":
    verify()
