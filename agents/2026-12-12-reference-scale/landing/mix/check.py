"""Assert work cardinality and final answers on both engines without assuming a duration."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


def replay(engine):
    log = (Path(__file__).parent / f"{engine}.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in log]
    assert len(rows) == 7 and {r["engine"] for r in rows} == {engine}
    seed, *actions, foreground, final = rows
    assert (seed["kind"], foreground["kind"], final["kind"]) == ("seed", "foreground", "checked")
    before = seed["state"]
    assert before["files"] == before["texts"] == before["versions"] == 1010273
    assert before["chunks"] == 1021273 and before["dirty"] == before["missing"] == 0
    assert [x["revision"] for x in actions if x["kind"] == "write"] == [1, 2]
    assert [x["revision"] for x in actions if x["kind"] == "pass"] == [1, 2]
    assert all(x["files"] == 10000 for x in actions if x["kind"] == "write")
    for x in actions:
        if x["kind"] == "pass":
            assert not x["records"]
            report = x["vectors"]
            assert report["embedded"] == 100000 and not report["refused"] and not report["unembedded"]
    assert foreground["calls"] == 9200
    counts = Counter()
    for name, seconds in (("before", 30), ("first", 200), ("second", 200), ("after", 30)):
        phase = foreground["phases"][name]
        for kind, n in (("all_reads", 15), ("write_calls", 5)):
            assert phase[kind]["ok"] == n * seconds
            assert phase[kind]["latency_ms"]["n"] == n * seconds
        for verb, report in phase["by_verb"].items():
            counts[verb] += report["ok"]
    assert counts == dict(read=4124, ls=1380, glob=920, grep=460, search=16)
    for role, num in (("read", 6900), ("write", 2300)):
        work = foreground["locks"][role]
        assert work["retry_scopes"] == num
        assert work["attempts"] == num + work["retries"]
    after = final["state"]
    assert after["files"] == after["texts"] == before["files"] + 10230
    assert after["versions"] == before["versions"] + 22300
    assert after["dirty"] == after["missing"] == 0
    assert final["notebook_vectors"] == 100000 and len(final["digest"]) == 64
    for observation in (before, foreground["state"], after):
        assert not observation.get("graph")
        assert observation["edges"] == observation["entries"] - 1
    return final["digest"]


def full(engine):
    directory = Path(__file__).parent
    rows = list(map(json.loads, (directory / f"{engine}-full.jsonl").read_text().splitlines()))
    initial = json.loads((directory / f"{engine}.jsonl").read_text().splitlines()[-1])
    assert len(rows) == 7 and {r["engine"] for r in rows} == {engine}
    seed, *work, fg, final = rows
    assert fg["kind"] == "foreground" and final["kind"] == "checked" and seed["kind"] == "seed"
    before = seed["state"]
    for k, v in initial["state"].items():
        if k != "bytes":
            assert before[k] == v
    assert [x["revision"] for x in work if x["kind"] == "write"] == [3, 4]
    assert all(x["files"] == 10000 for x in work if x["kind"] == "write")
    assert [x["revision"] for x in work if x["kind"] == "pass"] == [3]
    (build,) = (x for x in work if x["kind"] == "rebuild")
    assert build["success"] and build["calls"]["posted"] == build["calls"]["entry_updates"]
    assert build["calls"]["posted"] >= 1000000 and build["calls"]["deleted"] >= 1000000
    assert fg["calls"] == 9200
    reads = sum(r["all_reads"]["ok"] for r in fg["phases"].values())
    writes = sum(r["write_calls"]["ok"] for r in fg["phases"].values())
    assert reads == 6900
    assert sum(r["write_calls"]["latency_ms"]["n"] for r in fg["phases"].values()) == 2300
    assert fg["locks"]["read"]["retries"] == 0
    if engine == "sqlite":
        errors = fg["phases"]["first"]["write_calls"]["records"]
        assert errors["error/vfs.unavailable"] == 60 and errors["error/vfs.conflict"] == 4
        assert writes == 2236 and fg["locks"]["write"]["retries"] == 289
    if engine == "pg":
        assert writes == 2300 and fg["locks"]["read"]["scopes_with_acquired_wait"] == 0
        waits = list(map(json.loads, (directory / "waits.jsonl").read_text().splitlines()))
        observed = fg["locks"]["write"]
        assert len(waits) == observed["scopes_with_acquired_wait"] == 8
        assert {w["statement"] for w in waits} == {"UPDATE vfs_entries"}
        pairs = Counter(w["lock"] for w in waits)
        assert pairs["ShareLock"] == observed["acquired_ShareLock_transaction"] == 7
        assert pairs["ExclusiveLock"] == observed["acquired_ExclusiveLock_extension"] == 1
        assert sorted(Counter(w["holder"] for w in waits).values()) == [3, 5]
        assert max(w["depth"] for w in waits) == 4
        assert len({w["tid"] for w in waits if "tid" in w}) == 7
    ending = fg["state"]
    done = final["state"]
    assert ending["epochs"] == 1 and done["epochs"] == 2
    assert ending["pending_notebooks"] == 10000 and not done["pending_notebooks"]
    assert ending["dirty"] >= 10000 and done["dirty"] == done["missing"] == 0
    assert ending["versions"] == done["versions"] == before["versions"] + 20000 + writes
    assert done["chunks"] == done["docs"] and done["index_docs"] > done["docs"]
    assert final["notebook_vectors"] == 100000 and len(final["digest"]) == 64
    assert final["drain"]["embedded"] >= 100000
    return final["digest"]


if __name__ == "__main__":
    assert replay("pg") == replay("sqlite")
    assert full("pg") == full("sqlite")
