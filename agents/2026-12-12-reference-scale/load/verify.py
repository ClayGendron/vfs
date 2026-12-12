"""Count and semantic checks on captured benchmark evidence. Run with uv run python verify.py."""

from __future__ import annotations

import csv
import json
import os
import unittest
from pathlib import Path

DATA = Path(os.environ.get("VFS_LOAD_EVIDENCE", Path(__file__).with_name("evidence")))
ENGINES = ("pg", "sqlite")
WINDOWS = {"control": 30, "bulk": 200, "bulk_refresh": 200, "after": 30}


def load(engine: str, name: str) -> dict:
    return json.loads((DATA / f"{engine}-{name}.json").read_text())


class Observations(unittest.TestCase):
    def test_mount_and_queue_sentinels(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                created = load(engine, "store")
                self.assertEqual(created["files"], 1_010_017)
                self.assertEqual(created["edges"] + 1, created["entries"])
                setup = load(engine, "ready")
                ready = setup["ready"]
                for field in ("files", "versions", "subjects", "texts"):
                    self.assertEqual(ready[field], 1_010_273)
                self.assertEqual(ready["chunks"], 1_021_273)
                self.assertEqual(ready["dirty"], 0)
                self.assertEqual(setup["reader"]["attempts"], 5)
                if engine == "pg":
                    self.assertGreater(setup["probe"]["acquired_ShareLock_transaction"], 0)
                    self.assertEqual(setup["reader"]["scopes_with_acquired_wait"], 0)
                else:
                    self.assertGreater(setup["probe"]["shm_attempts_busy"]["exclusive_offset_0"][1], 0)
                    self.assertEqual(setup["reader"]["shm_attempts_busy"]["exclusive_offset_0"], [0, 0])

    def test_scope_keeps_the_same_aggregate(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                narrow, wide = json.loads((DATA / "probes" / f"{engine}-aggregate.json").read_text())
                self.assertTrue(narrow["scope"])
                self.assertFalse(wide["scope"])
                self.assertGreater(narrow["visible_docs"], 1_000_000)
                for key in ("visible_docs", "sum_dl"):
                    self.assertEqual(narrow[key], wide[key])

    def test_lock_instrumentation(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                phases = list(load(engine, "traffic")["phases"].values())
                for role in ("read", "write"):
                    counters = [phase[role] for phase in phases]
                    retries = sum(r["retries"] for r in counters)
                    calls = sum(r["retry_scopes"] for r in counters)
                    self.assertEqual(calls, 6900 if role == "read" else 2300)
                    self.assertEqual(calls + retries, sum(r["attempts"] for r in counters))
                    if engine == "pg":
                        self.assertEqual(sum(r.get("unparsed", 0) for r in counters), 0)
                    else:
                        wal = [r["shm_attempts_busy"] for r in counters]
                        requests = sum(r.get("begin_requests", 0) for r in counters)
                        self.assertEqual(
                            requests,
                            sum(r["begin_immediate_foreground"][0] + r["begin_immediate_statistics"][0] for r in wal),
                        )
                        for r in wal:
                            for side in (0, 1):
                                self.assertEqual(
                                    r["other_exclusive"][side],
                                    r["exclusive_checkpoint"][side]
                                    + r["exclusive_recovery"][side]
                                    + r["exclusive_read_mark"][side],
                                )

    def test_traffic_counts_and_versions(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                data = load(engine, "traffic")
                self.assertGreater(data["before"]["files"], 1_000_000)
                self.assertFalse(data["barrier"])
                self.assertEqual([item["operation"] for item in data["work"]], ["batch", "batch", "refresh"])
                self.assertEqual([item["updated"] for item in data["work"][:2]], [10_000, 10_000])
                successful = 0
                for window, n in WINDOWS.items():
                    phase = data["phases"][window]
                    metrics = phase["by_verb"]
                    counts = {key: item["ok"] + item["records"].get("wrong_count", 0) for key, item in metrics.items()}
                    searches = 1 if n == 30 else 7
                    self.assertEqual(
                        counts, {"read": 9 * n - searches, "ls": 3 * n, "glob": 2 * n, "grep": n, "search": searches}
                    )
                    writes = phase["write_calls"]
                    self.assertEqual(
                        writes["ok"] + sum(v for k, v in writes["records"].items() if k.startswith("error/")), 5 * n
                    )
                    successful += writes["ok"]
                self.assertEqual(data["after"]["versions"] - data["before"]["versions"], successful + 20_000)
                self.assertEqual(
                    data["after"]["entries"] - data["before"]["entries"],
                    data["after"]["edges"] - data["before"]["edges"],
                )

    def test_matching_lock_records(self) -> None:
        notices = DATA / "pg-waits.tsv"
        if not notices.exists():
            self.skipTest("No private log extract supplied")
        with notices.open() as source:
            rows = list(csv.DictReader(source, delimiter="\t"))
        data = load("pg", "traffic")
        updates = [r for r in rows if "SET kind=" in r["statement_prefix"]]
        encodes = [r for r in rows if "SET encoded=" in r["statement_prefix"]]
        self.assertEqual(len(updates) + len(encodes), len(rows))
        self.assertEqual({r["blocker"] for r in updates}, {r["waiter"] for r in encodes})
        self.assertEqual(len(updates), sum(v["write"]["acquired_wait_ms"]["n"] for v in data["phases"].values()))
        maintenance = next(item for item in data["work"] if item["operation"] == "refresh")
        self.assertEqual(len(encodes), maintenance["locks"]["acquired_wait_ms"]["n"])

    def test_hot_directory(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                trials = load(engine, "hot")
                self.assertEqual(
                    {(r["lanes"], r["parents"]) for r in trials},
                    {(n, p) for n in (1, 2, 4, 8, 16) for p in ("one", "per-lane")},
                )
                for trial in trials:
                    counters = trial["locks"]
                    calls = trial["ok"] + sum(trial["errors"].values())
                    self.assertEqual(calls, 320)
                    self.assertEqual(counters["retry_scopes"], calls)
                    self.assertEqual(counters["attempts"], calls + counters["retries"])
                    if engine == "pg":
                        self.assertEqual(counters["bump_statements"], counters["attempts"])
                        self.assertEqual(counters.get("acquired_in_parent_bump", 0), counters["acquired_wait_ms"]["n"])
                    else:
                        requested, queued = counters["shm_attempts_busy"]["begin_immediate_foreground"]
                        self.assertEqual(requested, counters["attempts"])
                        self.assertLessEqual(queued, requested)
                if engine == "pg":
                    self.assertGreater(
                        sum(r["locks"].get("acquired_in_parent_bump", 0) for r in trials if r["parents"] == "one"), 0
                    )
                else:
                    self.assertGreater(sum(r["locks"]["shm_attempts_busy"]["exclusive_offset_0"][1] for r in trials), 0)

    def test_shared_parent_guard_and_counterexample(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                result = load(engine, "stripes")
                for key in ("prior_version_visible", "wrong_path_refused", "rollback_clean"):
                    self.assertEqual(result["guard"][key], 1)
                self.assertEqual(len(result["pairs"]), 8)
                for pair in result["pairs"]:
                    self.assertEqual(pair["ok"], pair["committed_version_step"])
                self.assertEqual(result["direct"]["returned"], result["direct"]["effective"])
                self.assertEqual(result["striped"]["returned"] + 1, result["striped"]["effective"])
                race = result["named_after_wait"]
                self.assertEqual(race["returned"], race["effective"])
                self.assertEqual(race["after_fold_stat"], race["effective"])
                self.assertEqual(race["before_fold_stat"] + 1, race["effective"])

    def test_stale_precondition_can_copy_a_new_child(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                checks = json.loads((DATA / "probes" / f"{engine}-vid.json").read_text())
                for mode in ("direct", "striped", "after_fold"):
                    result = checks[mode]
                    self.assertEqual(result["effective"], result["version_at_stat"] + 1)
                    self.assertEqual(result["accepted"], mode == "striped")
                    self.assertEqual(result["new_child_copied"], mode == "striped")
                    self.assertEqual(result["errors"], [] if mode == "striped" else ["vfs.conflict"])

    def test_stamp_maintenance(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                data = json.loads((DATA / "probes" / f"{engine}-stamp.json").read_text())
                self.assertEqual(data["uncommitted_residue"], 0)
                n = data["rows_per_trial"]
                self.assertEqual([t["input_slice"] for t in data["trials"]], [n, 256, 256, n])
                for trial in data["trials"]:
                    measured = trial["counters"]
                    self.assertEqual(measured["updated"], n)
                    if engine == "sqlite":
                        self.assertGreater(trial["vm_steps"], n)
                        self.assertTrue(any("ix_vfs_entries_entry_id" in node for node in trial["plan_nodes"]))
                        continue
                    self.assertEqual(trial["transaction"]["n_tup_upd"], n)
                    self.assertEqual(sum(r["records"] for r in trial["records"]), measured["whole_wal_records"])
                    self.assertLessEqual(measured["candidate_wal_records"], measured["whole_wal_records"])
                    self.assertEqual(trial["entry_scan_rows"], {"ix_vfs_entries_entry_id": n})
                    self.assertGreater(
                        sum(r["records"] for r in trial["records"] if r["resource_manager"] == "Btree"), 0
                    )

    def test_rss_components(self) -> None:
        samples = DATA / "probes" / "sqlite-rss.tsv"
        if not samples.exists():
            self.skipTest("No external RSS sampling supplied")
        with samples.open() as source:
            rows = list(csv.reader(source, delimiter="\t"))
        self.assertGreater(len(rows), 1)
        for row in rows[1:]:
            rss, anon, file, shared = map(int, row)
            self.assertEqual(rss, anon + file + shared)

    def test_full_rebuild(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine):
                run = load(engine, "full")
                full = run["rebuild"]
                before, after = run["before"], run["after"]
                self.assertTrue(full["success"])
                self.assertGreater(before["files"], 1_000_000)
                self.assertGreater(before["epochs"], 1)
                self.assertEqual(after["epochs"], 1)
                self.assertGreater(after["base"], before["base"])
                self.assertEqual(after["unreleased"], 0)
                self.assertEqual(after["docs"], after["index_docs"])
                quiet = run["quiet"]["refresh"]
                settled = run["settled"]
                self.assertTrue(quiet["success"])
                self.assertEqual(settled["dirty"], 0)
                self.assertEqual(settled["versions"], after["versions"])
                self.assertEqual(settled["docs"], settled["chunks"])
                self.assertEqual(settled["base"], after["base"])
                self.assertEqual(settled["index_docs"], after["docs"] + quiet["counts"].get("docs", 0))
                removals = sum(r["counts"].get("deleted", 0) for r in quiet["phases"] if r["phase"] == "publish_delta")
                self.assertEqual(settled["index_docs"] - settled["docs"], removals)
                self.assertEqual(after["samples"], 3)
                self.assertEqual(after["probes"], settled["probes"])
                self.assertEqual(sum(item["n"] for item in after["batch_shape"]), 10_000)
                self.assertEqual(len(after["batch_shape"]), len(after["probes"]))
                for item in after["probes"]:
                    self.assertEqual(item["grep"], [item["path"]])
                    self.assertEqual(item["search"], [item["path"]])
                phases = {r["phase"]: r["counts"] for r in full["phases"]}
                posted = phases["_post_epoch"]["posted"]
                self.assertGreaterEqual(posted, 1_000_000)
                self.assertEqual(phases["publish_epoch"]["entry_updates"], posted)
                self.assertEqual(phases["_fed"]["docs"], after["docs"])
                self.assertGreaterEqual(phases["reclaim_epochs"]["deleted"], before["docs"])
                for name in ("collect_segment_drift", "collect_edge_drift", "collect_flag_drift", "_signal_phase"):
                    self.assertIn(name, phases)
                if engine == "sqlite":
                    self.assertEqual(before["versions"], after["versions"])
                    self.assertEqual(after["dirty"], 0)
                    self.assertEqual(posted, before["files"])
                    continue
                traffic = run["foreground"]
                self.assertEqual(traffic["calls"], traffic["read"]["retry_scopes"] + traffic["write"]["retry_scopes"])
                self.assertEqual(traffic["calls"], traffic["write"]["retry_scopes"] * 4)
                writes = traffic["write_calls"]["ok"]
                for window in run["batch"]["windows"]:
                    writes += window["updated"]
                self.assertEqual(after["versions"] - before["versions"], writes)
                if "server_log" in run:
                    acquired = run["server_log"]["acquisitions"]
                    for role, meters in {
                        "rebuild": [full["locks"]],
                        "batch": [w["locks"] for w in run["batch"]["windows"]],
                        "write": [traffic["write"]],
                        "read": [traffic["read"]],
                    }.items():
                        startup = run["server_log"]["advisory"].get(role, 0)
                        self.assertEqual(
                            acquired.get(role, 0), startup + sum(m["acquired_wait_ms"]["n"] for m in meters)
                        )


if __name__ == "__main__":
    unittest.main()
