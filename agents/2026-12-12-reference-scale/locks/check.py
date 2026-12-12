"""Count invariants for the lock experiments. Pass a directory with freshly collected evidence."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from waits import CASES

from vfs.storage.protocol import METHOD_ATOMICITY

READS = {
    "read",
    "stat",
    "versions",
    "ls",
    "tree",
    "traverse",
    "glob",
    "grep",
    "search",
    "grants",
    "holds",
    "lookup_replay",
    "admits",
    "open_postures",
    "historical",
    "blob_read",
    "resend",
}
SINGLE = {
    ("postgres", "create"): (26, 21),
    ("postgres", "overwrite"): (20, 17),
    ("sqlite", "create"): (25, 25),
    ("sqlite", "overwrite"): (23, 23),
}
BATCH = {
    ("postgres", "create"): (43, 56),
    ("postgres", "overwrite"): (24, 34),
    ("sqlite", "create"): (53, 50_044),
    ("sqlite", "overwrite"): (26, 50_018),
}


def check_inventory(data: dict[str, Any]) -> None:
    assert data.keys() == {"postgres", "sqlite"}
    assert data["postgres"]["calls"].keys() == data["sqlite"]["calls"].keys()
    for engine, record in data.items():
        traces = record["calls"]
        assert READS | set(METHOD_ATOMICITY) <= traces.keys()
        for name in READS:
            trace = traces[name]
            assert trace["count"] > 0
            assert trace["commit"] == 0
            if engine == "sqlite":
                assert trace["busy"] == 0
            else:
                assert any("AccessShareLock" in line for line in trace["locks"])
                assert all("AccessShareLock" in line or line.endswith(" rollback") for line in trace["locks"]), (
                    name,
                    trace,
                )
        for name in ("write", "overwrite", "edit", "delete", "keyed", "grant", "mkdir"):
            trace = traces[name]
            assert trace["commit"] == 1
            if engine == "sqlite":
                assert trace["busy"] > 0
        if engine == "sqlite":
            for name, trace in traces.items():
                if name not in READS and name != "install_extensions":
                    assert 0 < trace["busy"] <= trace["count"]
        assert traces["write"]["count"] > traces["overwrite"]["count"]
        assert traces["keyed"]["count"] > traces["write"]["count"] > traces["system"]["count"]
        if engine == "postgres":
            assert any("AccessShareLock vfs_blobs" in line for line in traces["blob_read"]["locks"])
            for verb, primitive in (
                ("write", "For Share"),
                ("delete", "vfs_lock"),
                ("grant", "vfs_meta"),
                ("set_posture", "ExclusiveLock vfs_principal_revisions"),
                ("edit", "For Update"),
            ):
                assert any(primitive in line for line in traces[verb]["locks"]), (verb, traces[verb]["locks"])
            assert all("vfs_lock" not in line for line in traces["edit"]["locks"])


def check_commands(records: dict[str, Any], traces: dict[str, Any]) -> None:
    assert records.keys() == {"postgres", "sqlite"}
    for engine, variants in records.items():
        postgres = engine == "postgres"
        assert variants["current"] == variants["router"]
        proof = variants["after_rollback"]
        assert proof["current"] == proof["guarded"] == {"first": 0, "primed": 0, "savepoint": 0}
        assert proof["unsafe"] == {"first": int(postgres), "primed": 0, "savepoint": 0}
        for op, verb in [("create", "write"), ("overwrite", "overwrite")]:
            ordinary = variants["current"][op]
            count = ordinary["calls"]
            assert count == len(ordinary["sequence"])
            assert ordinary["sequence"][-1] == "COMMIT"
            assert count == traces[engine]["calls"][verb]["count"] + 2
            assert variants["policy"][op]["calls"] == count + (6 if postgres else 7)
            copies = sum(x.startswith("COPY ") for x in ordinary["sequence"])
            assert copies == traces[engine]["calls"][verb].get("copies", 0)
            assert copies == ordinary["sequence"].count("SELECT literal")
            assert variants["insert"][op]["calls"] == count - copies
            assert variants["guarded"][op]["calls"] == count - copies
            assert variants["guarded"][op]["sequence"] == [v for v in ordinary["sequence"] if v != "SELECT literal"]
            assert (count, variants["insert"][op]["calls"]) == SINGLE[engine, op]


def check_batches(data: dict[str, Any]) -> None:
    assert data.keys() == {"postgres", "sqlite"}
    for engine, rows in data.items():
        assert rows.keys() == {"create", "overwrite", "guarded"}
        for name in ("create", "overwrite"):
            row = rows[name]
            commands = row["commands"]
            bulk = commands.copy()
            saved = bulk.pop("SELECT literal", 0)
            expected = {
                **row,
                "commands": bulk,
                "native": row["native"] - saved,
                "cursor_calls": row["cursor_calls"] - saved,
            }
            assert rows["guarded"][name] == expected
            assert row["listed"] == row["n"] + 2
            if row["n"] == 10_000:
                assert (row["cursor_calls"], row["native"]) == BATCH[engine, name]
            assert row["parent_increment"] == int(name == "create")
            assert row["native"] == sum(commands.values())
            assert commands["BEGIN"] == commands["COMMIT"] == 1
            if engine == "postgres":
                copies = sum(n for sql, n in commands.items() if sql.startswith("COPY "))
                assert row["native"] == row["cursor_calls"] + copies + 2
                assert commands["UPDATE vfs_entries"] > 0
                if name == "create":
                    assert commands["UPDATE vfs_entries"] == 1
            else:
                assert row["native"] >= row["cursor_calls"] + 2
                for table in ("vfs_content", "vfs_versions", "vfs_version_subjects"):
                    assert commands[f"INSERT {table}"] == row["n"]
                assert commands["UPDATE vfs_entries"] == (1 if name == "create" else row["n"])


def check_late(data: dict[str, Any]) -> None:
    assert data.keys() == {"postgres", "sqlite"}
    for engine, rows in data.items():
        current, late, race = rows["current"], rows["late"], rows["race"]
        assert current["cursor_statements"] == late["cursor_statements"]
        if current["batch"] == 10_000:
            assert current["cursor_statements"] == BATCH[engine, "create"][0]
        for row in (current, late):
            assert row["returned"] == row["observed"] == row["batch"] > 0
            assert row["bumps_attempted"] == 1
            assert not row["errors"]
        assert current["observed_under_parent"] == current["batch"]
        assert late["observed_under_parent"] == 0
        if engine == "postgres":
            assert race["returned"] == 0 and race["errors"] == ["vfs.not_found"] * race["batch"]
        else:
            assert race["returned"] == race["batch"] and race["bumps_attempted"] == 2


def check_overlap(data: dict[str, Any]) -> None:
    assert data.keys() == {"postgres", "sqlite"}
    for engine, result in data.items():
        assert result["committed"] == 2
        first, later = result["entries"], result["history"]
        assert first["old_bodies_returned"] == later["old_bodies_returned"] == 2
        if result["n"] == 10_000 and result["bytes_per_file"] == 4_096:
            assert result["update_calls"] == {"entries": 1 if engine == "sqlite" else 8, "history": 5}
            if engine == "postgres":
                assert first["entry_locks"] == {"No Key Update": 1_362}
        if engine == "sqlite":
            assert first["busy"] == later["busy"] == 1
            assert result["update_calls"]["entries"] == 1
        else:
            assert result["update_calls"]["entries"] > 1
            assert 0 < first["entry_locks"]["No Key Update"] < result["n"]
            assert later["entry_locks"]["No Key Update"] == result["n"]
            assert first["held_chmod"] == later["earlier_chmod_still_waiting"] == 1
            assert later["held_chmod"] == 2
            for phase in (first, later):
                assert phase["nonconflicting_chmod"] == 1
                assert phase["wait"]["wait_event"] == "transactionid"


def check_waits(results: dict[str, Any], engine: str) -> None:
    assert results.keys() == CASES.keys()
    for name, row in results.items():
        assert row["completed_before_release"] == 0
        assert row["reads"] == dict.fromkeys(("read", "ls", "glob", "grep", "search"), 3)
        assert row["after_release"][0] == "ok"
        allowed = {
            "posture": {"vfs.permission_denied"},
            "create:unique": {"vfs.exists"},
            "create:key": {"ok", "vfs.conflict"},
            "renew:key": {"ok", "vfs.conflict"},
            "lease": {"ok", "vfs.conflict"},
        }
        assert row["after_release"][1] in allowed.get(name, {"ok"}), (name, row)
        if engine == "sqlite":
            assert row["busy"] == 1 and row["blocked_sql"].startswith("BEGIN IMMEDIATE")
            continue
        event = {"create:share": "relation", "posture": "relation", "first_touch": "advisory"}
        assert row["wait"]["wait_event"] == event.get(name, "transactionid")
        modes = {"create:share": "ExclusiveLock", "posture": "RowShareLock", "first_touch": "ExclusiveLock"}
        assert row["wait"]["mode"] == modes.get(name, "ShareLock")
        assert CASES[name][1] in row["held_after"] or name in {"create:share", "edit:target", "edge:endpoints"}
        if name in ("posture", "create:share"):
            assert row["wait"]["relation"] == "vfs_principal_revisions"
        if name == "renew:key":
            assert row["skip_locked_statements"] == 2
        if name == "posture":
            assert row["edits"] == 3
            assert row["sibling"]["wait"]["wait_event"] == row["remote"]["wait"]["wait_event"] == "transactionid"
            assert "UPDATE vfs_entries SET version=" in row["sibling"]["blocked_sql"]
            assert "vfs_lock" in row["remote"]["blocked_sql"]
            assert row["after_release"][2:] == ["ok", "ok"]
    if engine == "postgres":
        assert sum(row.get("unrelated", 0) for row in results.values()) == 6


def digest(data: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def combine(base: Path, directories: list[Path], primary: dict[str, Any]) -> None:
    versions = {}
    for directory in directories:
        version = (directory / "versions").read_text().strip()
        pg = json.loads((directory / "waits.json").read_text())["postgres"]
        check_waits(pg, "postgres")
        versions[version] = {
            "sha256": digest(pg),
            "changed_cases": {key: entry for key, entry in pg.items() if entry != primary[key]},
        }
    (base / "servers.json").write_text(json.dumps(versions, indent=2) + "\n")


if __name__ == "__main__":
    base = Path(sys.argv[1])
    waits = json.loads((base / "waits.json").read_text())
    assert waits.keys() == {"postgres", "sqlite"}
    for engine, cases in waits.items():
        check_waits(cases, engine)
    if sys.argv[2:]:
        combine(base, [Path(p) for p in sys.argv[2:]], waits["postgres"])
    if (base / "servers.json").exists():
        servers = json.loads((base / "servers.json").read_text())
        assert {version.split(".")[0] for version in servers} == {"15", "16", "17", "18", "19"}
        for details in servers.values():
            restored = waits["postgres"] | details["changed_cases"]
            check_waits(restored, "postgres")
            assert digest(restored) == details["sha256"]
    traces = json.loads((base / "inventory.json").read_text())
    check_inventory(traces)
    check_commands(json.loads((base / "commands.json").read_text()), traces)
    check_batches(json.loads((base / "batches.json").read_text()))
    check_late(json.loads((base / "late.json").read_text()))
    check_overlap(json.loads((base / "overlap.json").read_text()))
