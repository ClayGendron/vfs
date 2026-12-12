"""Executable operation and answer checks against one run of the paired probes."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "evidence"
RIVAL = {"winnerword": [1, 1], "loserword": [0, 0], "firstword": [0, 0]}


def rows(engine: str, task: str) -> list[dict[str, Any]]:
    path = ROOT / engine / f"{task}.jsonl"
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert records and all(r["engine"] == engine for r in records), path
    return records


def check_counters(engine: str) -> None:
    data = rows(engine, "counters")
    for trial in (1, 2):
        batch = [r for r in data if r.get("trial") == trial]
        assert [r["label"] for r in batch] == ["control", "seek", "filter"]
        assert [r["selected"] for r in batch] == [0, 1, 333]
        base = batch[0].get("visits", 0)
        assert [r.get("visits", 0) - base for r in batch] == [0, 1, 1000]


def check_rank(engine: str) -> None:
    by_name = {r["label"]: r for r in rows(engine, "inversion")}
    after, clean = by_name["delta_ranking"], by_name["clean_ranking"]
    assert after["grep"] == clean["grep"] == ["/a.txt"]
    assert after["warnings"] == clean["warnings"]
    assert after["rank"][0][0] in ("/b.txt", "/c.txt") and clean["rank"][0][0] == "/a.txt"
    assert dict(after["rank"]) == {"/a.txt": 0, "/b.txt": 1, "/c.txt": 1}
    assert dict(clean["rank"]) == {"/a.txt": 1, "/b.txt": 0, "/c.txt": 0}
    assert by_name["delta_rows"]["chunks_in_stats"] == 13
    assert by_name["clean_rows"]["chunks_in_stats"] == by_name["delta_rows"]["vfs_lex_docs"] == 8


def check_retired(engine: str) -> None:
    data = rows(engine, "retired")
    states = {r["stage"]: r for r in data if r["label"] == "state"}
    calls = {r["label"]: r for r in data if r["label"] != "state"}
    for action in ("after_delete", "after_destroy", "refresh"):
        assert calls[action].get("files_posted", 0) == 0
    for stage in ("deleted", "deleted_rebuilt", "destroyed", "destroyed_rebuilt", "refreshed"):
        r = states[stage]
        assert r["pointer"] == 1 and r["live"] == [1] and r["files"] == 3
        assert r["n_docs"] == r["mappings"] == 8
        assert r["chunks"] == (8 if stage.startswith("deleted") else 3)
        assert r["df"] == {"amber": 6, "violet": 2}
        assert dict(r["rank"]) == {"/a.txt": 0, "/b.txt": 1, "/c.txt": 1}
        assert r["grep"] == states["fresh"]["grep"] == ["/a.txt"]
    assert states["forced"]["pointer"] == 2 and states["forced"]["live"] == [2]
    for stage in ("forced", "fresh"):
        r = states[stage]
        assert calls[stage]["files_posted"] == r["n_docs"] == r["mappings"] == r["chunks"] == r["files"] == 3
        assert r["df"] == {"amber": 1, "violet": 2}
        assert r["rank"][0] == ["/a.txt", 1]
        assert r["rank"] == states["fresh"]["rank"]


def check_fanout(engine: str) -> None:
    data = rows(engine, "fanout")
    grep = [r for r in data if r["label"] == "grep"]
    search = [r for r in data if r["label"] == "search"]
    assert [r["deltas"] for r in grep] == [0, 1, 12, 32, 48, 64, 96, 0]
    for g, s in zip(grep, search, strict=True):
        segments = g["deltas"] + 1
        assert s["deltas"] == g["deltas"]
        assert g["results"] == s["results"] == 1
        assert g["meta_rows"] == 5 * segments and g["gram_rows"] == 4 * segments
        assert g["gram_bytes"] == 8 * segments
        assert s["block_rows"] == s["summary_rows"] == segments
        assert s["block_bytes"] + s["summary_bytes"] == 13 * segments
    for record in data:
        if record["label"].startswith("live_"):
            assert record["vfs_lex_docs"] == 1
            assert record["chunks_in_stats"] == 1 + int(record["label"].split("_")[1])
    writes = [(r["adapter"], r.get("copy", 0)) for r in data if r["label"] == "overwrite"]
    assert len(writes) == 3 and len(set(writes)) == 1


def check_boundaries(engine: str) -> None:
    data = rows(engine, "boundaries")
    hits = [r for r in data if "hits" in r]
    assert len(hits) == 9 and all(r["hits"] == RIVAL for r in hits)
    for r in hits:
        if r["label"] == "after_publish":
            assert not r["encoded"] and not r["chunked"]
        elif r["label"] == "after_refresh":
            assert r["encoded"] and r["chunked"]
    retried = {r["key"]: r.get("files_posted", 0) for r in data if r["label"] == "resumed"}
    assert retried == {"refresh:before-publish": 1, "rebuild:before-publish": 128, "rebuild:before-reclaim": 0}
    visible = {r["key"]: (r["epochs"], r["live"]) for r in data if r["label"] == "resumed_state"}
    assert visible["refresh:before-publish"] == ([1, 2, 3], [1, 3])
    assert visible["rebuild:before-reclaim"] == ([1, 2], [2])
    assert visible["rebuild:before-publish"] == ([3], [3])
    for record in data:
        if record["label"] == "forced_state":
            assert record["epochs"] == record["live"] and len(record["live"]) == 1


def check_scale(engine: str) -> None:
    adapter_calls = {}
    for task in ("refresh", "paged"):
        counts = []
        for n in (100000, 1000000):
            by_name = {r["label"]: r for r in rows(engine, f"{task}{n}")}
            for moment in ("padded", "refreshed"):
                assert by_name[moment]["vfs_chunks"] == by_name[moment]["vfs_lex_docs"] == n
            refresh = by_name[task]
            assert refresh["n"] == n
            assert refresh["files_posted"] == refresh["lexical_docs"] == 2500
            assert refresh["deleted"] == 5000 and by_name["quiet"]["files_posted"] == 0
            assert refresh["visits"] > 0
            counts.append((refresh["adapter"], refresh.get("copy", 0)))
        assert counts[0] == counts[1]
        adapter_calls[task] = counts[0][0]
    assert adapter_calls["paged"] - adapter_calls["refresh"] == 9
    if engine == "postgres":
        for case, expected_binds in (("trace", [5002]), ("paged", [514] * 9 + [394])):
            plans = [r for r in rows(engine, f"{case}100000") if r["label"] == "plan"]
            updates = [r for r in plans if r["sql"].startswith("UPDATE vfs_entries SET encoded")]
            assert [r["binds"] for r in updates] == expected_binds
            assert all(r["plans"] for r in updates)


def check_build(engine: str) -> None:
    for task in ("wide10000", "short100000"):
        data = rows(engine, task)
        if engine == "postgres" and task == "wide10000" and not any(r["label"] == "folded" for r in data):
            early = rows(engine, "early")
            retry = rows(engine, "retry")
            assert early[0]["lease_present"] and not early[2]["success"]
            assert early[1] == retry[1] and retry[1]["vfs_gram_epochs"] == 2
            data += retry
        by_name = {r["label"]: r for r in data}
        assert by_name["clean"].get("files_posted", 0) == 0
        for build, size in (("cold", "base"), ("fold_or_dirty", "folded")):
            assert by_name[build]["files_posted"] == by_name[build]["n"]
            assert by_name[build]["lexical_docs"] == by_name[size]["vfs_chunks"]
            assert by_name[size]["vfs_gram_epochs"] == 1
        if task == "wide10000":
            greps = [r for r in data if r["label"] == "suite"]
            assert len(greps) == 30
            for dirty, fresh in zip(greps[10:20], greps[20:], strict=True):
                assert dirty["pattern"] == fresh["pattern"]
                assert not dirty["warnings"] and not fresh["warnings"]
                assert dirty["results"] == fresh["results"]
        else:
            base = by_name["base"]
            epoch_rows = sum(v for k, v in base.items() if k.startswith("vfs_") and k != "vfs_chunks")
            assert by_name["clean"].get("deleted", 0) == 0
            assert by_name["fold_or_dirty"]["deleted"] == epoch_rows + 1


def check_space(engine: str) -> None:
    case = "short100000" if engine == "postgres" else "short100000-space"
    sample = {r["label"]: r for r in rows(engine, case)}
    for step in ("written", "base", "folded"):
        record = sample[step]
        if engine == "postgres":
            assert record["relations_bytes"] > 0
        else:
            assert record["main_bytes"] > 0 and record["wal_bytes"] >= 0
    if engine == "sqlite":
        first = {r["label"]: r for r in rows(engine, "short100000")}
        for step in ("base", "folded"):
            assert all(sample[step][key] == value for key, value in first[step].items())
        for pass_name in ("cold", "clean", "fold_or_dirty"):
            for field in ("files_posted", "lexical_docs", "deleted"):
                assert first[pass_name].get(field, 0) == sample[pass_name].get(field, 0)


def check_builder(engine: str) -> None:
    for n in (10000, 50000):
        by_name = {r["label"]: r for r in rows(engine, f"builder{n}")}
        query = by_name["keyset"]
        assert query["pages"] == (10 * n + 255) // 256 + 1
        assert query["returned"] == by_name["lexical"]["lexical_docs"] == 10 * n
        assert query["bindings"] == query["block_docs"] == 1599 * n // 10
        assert by_name["lexical_rows"]["chunks_in_stats"] == query["returned"]
        assert by_name["lexical"]["visits"] >= query["returned"]


if __name__ == "__main__":
    for db in ("sqlite", "postgres"):
        check_counters(db)
        check_rank(db)
        check_retired(db)
        check_fanout(db)
        check_boundaries(db)
        check_scale(db)
        check_build(db)
        check_space(db)
        check_builder(db)
