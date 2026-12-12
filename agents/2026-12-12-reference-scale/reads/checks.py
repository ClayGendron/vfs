"""Recheck the observed operations, complete answer deltas and both engines' outcomes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ENGINES = ("postgres", "sqlite")
DIRECT = ("read", "ls", "glob", "grep", "search")
PAIRED = (100, 1_000, 10_000, 50_000)
LARGE = (*PAIRED, 100_000, 500_000)
TRUNCATED = "vfs.budget_exhausted.truncated"
Row = dict[str, Any]


def check(directory: Path) -> None:
    cases = rows(directory, "postgres") + rows(directory, "sqlite")
    assert len(cases) == 2 * (2 * len(PAIRED) + len(LARGE)) * 7
    matrix = {(r["engine"], r["size"], r["visible"], r["call"]): r for r in cases}
    assert len(matrix) == len(cases)
    expected = {
        (engine, size, n, op)
        for engine in ENGINES
        for size, visible in [(50_000, PAIRED), (100_000, PAIRED), (1_000_000, LARGE)]
        for n in visible
        for op in (*DIRECT, "grep_all", "search_all")
    }
    assert set(matrix) == expected
    for (engine, size, n, op), item in matrix.items():
        assert item["visits"] == sum(item["by_stage"].values()), item
        if engine == "postgres":
            assert item["visits"] == item["seq"] + item["idx"]
        if op in ("read", "ls", "glob"):
            assert item["output"] == 1 and not item["errors"] and not item["bytes"]
        if op in ("ls", "glob") and size > 50_000:
            assert item["fetched"] >= size // 2 and item["visits"] >= size // 2
        if op == "grep":
            assert item["output"] == int(size == 50_000)
            assert (TRUNCATED in item["errors"]) == (size > 50_000)
        if op == "search":
            assert item["output"] == int(size == 50_000 or n <= 1_000)
            assert (TRUNCATED in item["errors"]) == (item["output"] == 0)
        if n in PAIRED and size > 50_000:
            if op in ("grep", "grep_all"):
                assert "rows" in item["changed"] and "errors" in item["changed"]
            if op == "search" and n >= 10_000:
                assert item["changed"] == ["errors", "legs", "rows"]
            if op == "search_all":
                assert not item["changed"]
        # Plans differ. Result fields and returned posting payloads must agree.
        peer = matrix[ENGINES[1 - ENGINES.index(engine)], size, n, op]
        for field in ("output", "errors", "changed", "bytes", "summary"):
            assert item[field] == peer[field], (item, peer)
    for engine in ENGINES:
        for n in PAIRED:
            for op in DIRECT:
                a = matrix[engine, 100_000, n, op]
                b = matrix[engine, 1_000_000, n, op]
                if op == "read":
                    assert (a["visits"], a["stmts"]) == (b["visits"], b["stmts"])
                else:
                    assert b["visits"] > a["visits"]
                if op in ("grep", "search"):
                    assert b["bytes"] > 9 * a["bytes"] > 0
        check_pairs(directory, engine)
        check_routes(directory, engine)
        check_forward(directory, engine)


def rows(directory: Path, name: str) -> list[Row]:
    return [json.loads(line) for line in (directory / f"{name}.jsonl").read_text().splitlines()]


def check_pairs(directory: Path, engine: str) -> None:
    data = [r for r in rows(directory, "pairs") if r["engine"] == engine]
    assert len(data) == 16
    for r in data:
        if r["mode"] == "price":
            assert r["allow"] == r["projected"] == 7
            missed = bool(r["hidden"] and not r["project_meta"])
            assert r["deferred"] == bool(r["changed"]) == missed
            assert len(r["rows"]) == int(not missed)
        elif r["mode"] in ("oracle", "default"):
            for world in ("indexed", "dirty", "destroyed"):
                assert not r[world]["changed"]
        else:
            assert r["destroyed"]["chunks"] == [5, 11]
            if r["op"] == "grep_scope":
                assert r["empty"]["deferred"] and not r["dirty"]["deferred"]
                assert r["dirty"]["changed"] == ["errors"]
            if r["op"] == "grep":
                assert not r["indexed"]["rows"] and not r["destroyed"]["rows"]
                assert len(r["empty"]["rows"]) == 2
            if r["op"] == "search_scope":
                assert r["dirty"]["changed"] == ["errors", "legs", "rows"]


def check_routes(directory: Path, engine: str) -> None:
    rights = [r for r in rows(directory, "rights") if r["engine"] == engine]
    assert len(rights) == 17
    for r in rights:
        if "change" in r:
            assert r["equal"] == 4
        else:
            assert bool(r["changed"]) == (r["stage"] != "deny" and r["state"] == "dirty")
    seeks = [r for r in rows(directory, "seeks") if r["engine"] == engine]
    assert len(seeks) == (45 if engine == "sqlite" else 31)
    for r in seeks:
        assert not r["changed"] and r["allowed"] == 1
        if r["call"] != "search":
            assert not r["bytes"]
            if r["free"]:
                assert r["visits"] > 9000
            else:
                assert r["visits"] * 100 < r["size"]
    plans = {(r["op"], r["statement"]): r["plan"] for r in rows(directory, "plans") if r["engine"] == engine}
    assert ("grep", "scope") in plans and ("search", "aggregate") in plans
    if engine == "sqlite":
        assert "ix_vfs_entries_owner_id" in str(plans["pin", "clipped"])
        assert "ix_vfs_entries_owner_id" not in str(plans["free", "clipped"])
    else:
        assert "ix_vfs_entries_owner_id" in str(plans["free", "clipped"])


def check_forward(directory: Path, engine: str) -> None:
    data = [r for r in rows(directory, "forward") if r["engine"] == engine]
    assert len(data) == 14
    cases = {(r["size"], r["visible"]): r for r in data}
    for size, cohort in [(50_000, PAIRED), (100_000, PAIRED), (1_000_000, LARGE)]:
        for n in cohort:
            r = cases[size, n]
            assert r["equal"] and r["bytes"] == r["summary"] == 0
            assert r["stmts"] == (11 if engine == "postgres" else 10)
            assert r["source_bytes"] == cases[50_000 if n in PAIRED else size, n]["source_bytes"]
            assert r["fetched"] == n + 8
            assert r["visits"] == sum(r["by_stage"].values())
            if n in PAIRED and size > 50_000:
                standard = next(
                    t
                    for t in rows(directory, engine)
                    if t["size"] == size and t["visible"] == n and t["call"] == "search"
                )
                assert r["visits"] < standard["visits"]
    assert cases[100_000, 100]["visits"] == cases[1_000_000, 100]["visits"]
    samples = cases[1_000_000, 100]["standard_join_profiles"]
    assert [(s["params"], s["executions"]) for s in samples] == [(32668, 15), (10998, 1), (103, 1)]
    if engine == "postgres":
        assert any(
            s.get("Relation Name") == "vfs_entries" and s["Node Type"] == "Seq Scan" and s["Actual Rows"] == 1000008
            for s in samples[0]["plan"]
        )
    else:
        assert all("SEARCH" in s for sample in samples for s in sample["plan"])


def summary(directory: Path) -> None:
    """Render the five main calls, retaining the exact full matrix in the input."""
    cases = rows(directory, "postgres") + rows(directory, "sqlite")
    for engine in ENGINES:
        for size in (100_000, 1_000_000):
            for n in sorted({r["visible"] for r in cases if r["size"] == size}):
                cells = []
                for op in DIRECT:
                    r = next(
                        r for r in cases if (r["engine"], r["size"], r["visible"], r["call"]) == (engine, size, n, op)
                    )
                    cells.append(f"{r['stmts']} / {r['visits']:,}")
                sys.stdout.write(f"| {engine} | {size:,} | {n:,} | " + " | ".join(cells) + " |\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--directory", type=Path, default=Path(__file__).with_name("evidence"))
    cli.add_argument("--summary", action="store_true")
    args = cli.parse_args()
    check(args.directory)
    if args.summary:
        summary(args.directory)
